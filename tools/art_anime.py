# SPDX-License-Identifier: MIT
"""ScreenDash • animate local illustrations into synchronized loops.
Supply your own .art/anime/<theme>.png (see docs/ARTWORK.md). Output: .art/local/.
All key points use a 1600 × 685.6 design space, not device pixels.
"""
from pathlib import Path
from math import sin, cos, pi, tau, exp
import argparse
import random
import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / '.art/anime'
OUT = ROOT / '.art/local'
ART = {
    # square framing (x,y,width), panoramic framing
    'sakura': ((1161,268,494),(800,336,1560)),
    'fenrir': ((821,240,466),(795,306,1552)),
    'kitsune': ((951,242,470),(800,305,1568)),
    'echo': ((464,291,555),(800,327,1560)),
    'whale': ((739,349,546),(800,308,1556)),
}

def ease(z):
    z=np.clip(z,0,1)
    return z*z*(3-2*z)


class Cut:
    def __init__(self,key,slot):
        self.key=key
        self.slot=slot
        portrait,wide=ART[key]
        with Image.open(SRC/f'{key}.png') as image:
            self.im=image.convert('RGB')
        self.cx,self.cy,span=portrait if slot=='square' else wide
        self.w,self.h=(480,480) if slot=='square' else (960,360)
        self.scale=self.w/span
        r=round(1600*self.scale*1.14)
        self.im=self.im.resize((r,round(r*3/7)),Image.Resampling.LANCZOS)
        self.size=(self.w,self.h)
        # Coarse distortion mesh, refined near the eyes. Inverse mapping uses
        # a single bicubic sample of the large plate, avoiding resize shimmer.
        def grid(n,k,eyes):
            return sorted(set(range(0,n,20))|{n}|{int((e-k)*self.scale+n/2)+i for e in eyes for i in range(-20,21,3) if 0<int((e-k)*self.scale+n/2)+i<n})
        eyes={'kitsune':[(890,197),(840,227)],'sakura':[(1107,196)],'echo':[(582,201),(677,264)]}.get(key,[])
        self.eyes=eyes
        xs=grid(self.w,self.cx,[p[0] for p in eyes]);ys=grid(self.h,self.cy,[p[1] for p in eyes])
        self.xx,self.yy=np.meshgrid(xs,ys)
        self.x=(self.xx-self.w/2)/self.scale+self.cx;self.y=(self.yy-self.h/2)/self.scale+self.cy
        self.rects=[(x,y,x2,y2) for y,y2 in zip(ys,ys[1:]) for x,x2 in zip(xs,xs[1:])]
        self.rand=random.Random(34912)
        self.flakes=[(self.rand.random(),self.rand.random(),self.rand.random(),self.rand.random(),self.rand.randrange(1,4)) for _ in range(160)]
        self.cache={}

    def mesh(self,t):
        x,y=self.x,self.y
        s=sin(t);c=cos(t)
        dx=-7*s-(x-self.cx)*.009*c;dy=-4*c-(y-self.cy)*.009*c
        def zone(a,b,w,h):return np.exp(-((x-a)/w)**2-((y-b)/h)**2)
        k=self.key
        if k=='whale':
            # Tail bends after the spine; both fins lag in opposite phase.
            body=zone(865,365,465,244); tail=zone(1277,128,223,167)
            dx+=body*20*s+tail*18*sin(t*2-.8)+zone(909,460,147,81)*23*sin(t*2)
            dy+=body*24*sin(t*2-.65)+tail*40*sin(t*2-2.6)+zone(999,466,141,75)*29*sin(t*2+1)
            dx+=12*np.sin(2*t+y*.011)*(1-body)*ease(x/220)*ease((1600-x)/220)
        elif k=='sakura':
            wind=zone(1330,269,110,84)+zone(1007,265,58,68)*.6
            dx+=wind*7*np.sin(t*3+y/35)+zone(923,499,140,75)*12*sin(2*t)
            dy+=wind*12*np.sin(t*2+x/60)+zone(899,500,113,67)*17*np.sin(x/80+t*3)
            dy+=zone(1181,295,171,336)*3*sin(2*t)
        elif k=='kitsune':
            wind=ease((x-1000)/410)*ease((y-80)/210)
            dy+=wind*(22*np.sin(2*t-x/120+y/173)+7*np.sin(4*t-x/75))
            dx+=wind*10*np.sin(3*t+y/51)+zone(844,380,67,143)*6*sin(t*3)
            dy+=zone(980,301,205,272)*4*sin(t*2+1)
        elif k=='echo':
            dy+=zone(480,282,330,320)*4*sin(4*t)+zone(747,142,101,120)*8*np.sin(t*3+x/42)
            dx+=zone(192,189,99,235)*5*np.sin(t*3+y/62)
        else:
            # Heavy pistons ease up and settle. The crane lights stay fixed.
            node=zone(790,207,327,298)
            dy+=node*13*sin(t+.7);dx+=node*7*cos(t+.2)
        blink=max(0,1-abs(t-1.78)/.13,1-abs(t-5.16)/.12)
        if blink:
            for a,b in self.eyes:
                w,h=(22,17) if a>800 else (39,24)
                if a in (840,677):w*=.56;h*=.75
                u=x+dx-a;v=y+dy-b+(.3 if k=='kitsune' else -.28 if k=='echo' else 0)*u
                dy+=blink*np.tanh(v*.35)*h*.87*np.exp(-(u/(w*.86))**4-(v/(h*1.33))**2)
        scale=self.im.width/1600
        cx=np.clip((x+dx)*scale,0,self.im.width-1);cy=np.clip((y+dy)*scale,0,self.im.height-1)
        self.mx,self.my=dx,dy
        points=np.stack([cx,cy],axis=-1)
        quads=np.stack([points[:-1,:-1],points[1:,:-1],points[1:,1:],points[:-1,1:]],axis=2).reshape(-1,8)
        return self.im.transform(self.size,Image.Transform.MESH,list(zip(self.rects,quads.tolist())),Image.Resampling.BICUBIC)

    def pos(self,x,y):
        j,i=np.unravel_index(np.argmin((self.x-x)**2+(self.y-y)**2),self.x.shape)
        return ((x-self.mx[j,i]-self.cx)*self.scale+self.w/2,(y-self.my[j,i]-self.cy)*self.scale+self.h/2)

    def render(self,n):
        f=n/192;t=f*tau;k=self.key
        base=self.mesh(t)
        layer=Image.new('RGBA',self.size);d=ImageDraw.Draw(layer)
        def light(x,y,w,h,rgb,p):
            x,y=self.pos(x,y); w,h=round(w*self.scale),round(h*self.scale)
            if x+w<0 or x-w>self.w or y+h<0 or y-h>self.h:return
            tag=w,h,rgb
            if not tag in self.cache:
                u,v=np.ogrid[-1:1:h*2j,-1:1:w*2j];a=Image.fromarray(np.uint8(255*np.maximum(0,1-u*u-v*v)**3))
                g=Image.new('RGBA',a.size,rgb);g.putalpha(a);self.cache[tag]=g
            g=self.cache[tag].copy();g.putalpha(g.getchannel('A').point(lambda z:z*min(1,max(0,p))))
            layer.alpha_composite(g,(round(x-w),round(y-h)))
        if k=='fenrir':
            pulse=(.5+.5*cos(2*t))**4
            light(736,238,116,71,(0,255,249),.11+.42*pulse)
            light(738,238,410,6,(103,255,255),.62*pulse)
            light(738,238,160,2,(225,255,255),.9*pulse)
            light(260,510,95,86,(255,167,72),.7*(.5+.5*sin(31*t+cos(t*7))))
            light(228,177,122,101,(255,212,123),.34+.14*sin(t*3))
        if k=='echo':
            beat=(.5+.5*cos(t*12))**4
            light(327,197,158,156,(255,15,203),.1+.31*beat)
            light(1091,46,36,38,(255,10,70),(.5+.5*cos(t*4))**8)
            # Chasing light on the earcup follows its tilted elliptical rim.
            for i in range(16):
                u=t*4-i*.039;a=61*cos(u);b=76*sin(u)
                xx,yy=self.pos(325+a*.96-b*.26,191+b*.96+a*.26)
                r=self.scale*(6-i*.29)
                d.ellipse((xx-r,yy-r,xx+r,yy+r),(255,239,255,250-i*12))
            for i in range(7):
                x=635+((f+i*.13)%1)*1130
                if x<710:continue
                y=544-(x-800)*.046
                a,b=self.pos(x,y);d.line((a-60,b+3,a,b),(255,200,251,155),2)
            light(1100,512,411,41,(198,144,255),.14+.22*cos(t*3)**2)
        if k=='kitsune':
            for a,b,r in [(54,346,145),(211,372,88),(294,379,62),(699,394,64),(1311,145,131),(1453,336,128)]:
                light(a,b,r,r*1.2,(255,139,36),.16+.18*(sin(t*3+a)*.6+cos(t*5+b)*.4))
            light(889,197,31,22,(255,164,53),.18+.13*sin(t*3))
            light(519,92,145,143,(209,225,255),.22+.12*sin(2*t))
        if k=='sakura':
            light(1014,223,227,223,(255,233,161),.16+.14*sin(t*2))
            light(578,393,384,32,(252,248,194),.18+.12*sin(t*3))
        if k=='whale':
            for j,(a,b) in enumerate([(899,319),(865,287),(962,449),(1027,280),(727,337),(1112,214),(955,278)]):
                fac=(.5+.5*cos(t*(2+j%3)+j*5.38))**5
                x,y=self.pos(a,b);r=self.scale*fac*22
                light(a,b,51,51,(255,225,141),fac*.55)
                if r>1:
                    for u,v in ((r*.75,0),(0,r)):
                        d.line((x-u,y-v,x+u,y+v),(255,255,229,210),1)
        # Layered depth of field. All trajectories wrap outside the viewport.
        fog=Image.new('RGBA',self.size);blur=ImageDraw.Draw(fog)
        for i,(a,b,z,l,m) in enumerate(self.flakes):
            x=((a-f*(1 if z>.73 else 0))%1)*(self.w+62)-31
            y=((b+f*m)%1)*(self.h+62)-31
            if k=='sakura':
                if i>42:break
                x+=16*sin(2*t+i);y=((b+f*(1+int(z>.85)))%1)*(self.h+68)-34+12*cos(i+t*3)
                r=(1.9+10*z**4);q=3*t+i
                pts=[(x+u*r*cos(q)-v*r*sin(q),y+u*r*sin(q)+v*r*cos(q)) for u,v in [(-1,0),(-.5,-.38),(.23,-.5),(1,0),(.67,.31),(-.3,.44)]]
                (blur if z>.83 else d).polygon(pts,(255,182+int(l*42),213+int(l*38),184+int(l*60)))
            elif k=='kitsune':
                x+=15*cos(i+2*t);r=.58+z**5*5.2
                (blur if z>.76 else d).ellipse((x-r,y-r,x+r,y+r),(240,246,255,65+int(l*157)))
            elif k=='fenrir':
                if i>=66:break
                phase=(b+f*m*2)%1
                if i<33:
                    x,y=self.pos(260+(a-.5)*phase*275,510-(1-phase)*phase*420*z+phase**2*67)
                else:
                    x=a*(self.w+70)-35+phase*50;y=self.h*(1.06-phase*.87)
                r=1+phase*8*l
                (blur if z>.87 else d).line((x,y,x+r*(a-.5),y-r),(255,148+int(l*90),70,int(245*sin(pi*phase))),1+int(z>.81))
            else:
                if i>72:break
                x=((a+f*(1 if k=='echo' else -1))%1)*(self.w+62)-31
                y=b*self.h+sin(t*2+i)*7
                r=.8+z**5*3.6;alpha=int((100+95*l)*(.5+.5*sin(t*m+i)))
                col=(199,164,255,alpha) if k=='echo' else (255,248,191,alpha)
                (blur if z>.78 else d).ellipse((x-r,y-r,x+r,y+r),col)
        layer.alpha_composite(fog.convert('RGBa').filter(ImageFilter.GaussianBlur(2.3)).convert('RGBA'))
        return Image.alpha_composite(base.convert('RGBA'),layer).convert('RGB')

    def encode(self,draft):
        stem=f'{self.key}-{self.slot}'
        self.render(0).save(OUT/(stem+'.jpg'),quality=95,subsampling=0)
        if draft:return
        with av.open(str(OUT/(stem+'.mp4')),'w',options={'movflags':'+faststart'}) as mux:
            stream=mux.add_stream('libx264',rate=24)
            stream.width,stream.height=self.size;stream.pix_fmt='yuv420p'
            stream.options={'preset':'fast','crf':'16','threads':'3','g':'48','sc_threshold':'0'}
            for i in range(192):
                for packet in stream.encode(av.VideoFrame.from_image(self.render(i))):mux.mux(packet)
            for packet in stream.encode():mux.mux(packet)
        print(stem,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--draft',action='store_true',help='write only the two JPEG posters')
    ap.add_argument('themes',nargs='*',metavar='THEME',help=', '.join(ART))
    args=ap.parse_args()
    themes=args.themes or ART
    for key in themes:
        if key not in ART:
            ap.error(f'Unknown theme: {key}')
        if not (SRC/f'{key}.png').is_file():
            ap.error(f'Missing .art/anime/{key}.png; see docs/ARTWORK.md')
    OUT.mkdir(parents=True,exist_ok=True)
    for key in themes:
        for slot in ('square','tall'):Cut(key,slot).encode(args.draft)
