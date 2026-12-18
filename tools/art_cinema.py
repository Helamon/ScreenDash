# SPDX-License-Identifier: MIT
"""ScreenDash's film loops. See docs/ARTWORK.md for source JPEGs in .art/cinema/.
Run: python -B tools/art_cinema.py [--proof] [ronin noir drive keep].
By default rebuild only the three public pairs; keep is local-only.
"""
from pathlib import Path
import argparse
from math import sin, cos, tau, pi, exp
import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SRC, OUT = ROOT / '.art/cinema', ROOT / 'src/web/collection'
FRAMES = 192
LZ = Image.Resampling.LANCZOS


def arr(x):
    return np.asarray(x, np.float32)


def img(x):
    return Image.fromarray(np.clip(x, 0, 255).astype('uint8'))


def sat(x):
    return np.clip(x, 0, 1)


def mix(a, b, k):
    return arr(a) + (arr(b) - arr(a)) * k[..., None]


def source(name, size):
    with Image.open(SRC / (name+'.jpg')) as im:
        return im.convert('RGB').resize(size, LZ)


def blur(im, r):
    return im.filter(ImageFilter.GaussianBlur(r))


def grid(w, h):
    return np.meshgrid(np.arange(w, dtype='f'), np.arange(h, dtype='f'))


def clouds(w, h, seed=3, scale=1):
    rng = np.random.default_rng(seed)
    field = np.zeros((h, w), 'f')
    for i in range(7):
        v = int(5*2**i * scale)
        f = Image.fromarray(rng.standard_normal((v, max(3, int(v*w/h*.46))), dtype='f'))
        field += arr(f.resize((w, h), Image.Resampling.BICUBIC)) * .64**i
    return field


def glow(x, y, cx, cy, sx, sy=None):
    return np.exp(-((x-cx)/sx)**2 - ((y-cy)/(sy or sx))**2)


def sprite(size, scale=2):
    im = Image.new('RGBA', (int(size[0]*scale),int(size[1]*scale)))
    d = ImageDraw.Draw(im)
    def pts(points):
        return [(round(x*scale), round(y*scale)) for x,y in points]
    def poly(color, *p):
        d.polygon(pts(p),color)
    def line(color, width, *p):
        d.line(pts(p),color,max(1,round(width*scale)),joint='curve')
    def oval(color,x,y,rx,ry):
        d.ellipse(pts([(x-rx,y-ry),(x+rx,y+ry)]),color)
    return im,poly,line,oval


def stamp(canvas, obj, x=0, y=0):
    canvas.paste(obj,(round(x),round(y)),obj)


def flock(im,t,origin,extent,color,n=8,scale=1):
    # Every flock clears both borders before the phase wraps.
    ox, oy = origin
    d=ImageDraw.Draw(im)
    for i in range(n):
        z=(t + .32 + i*.021)%1
        x=ox+extent*z
        y=oy+25*sin(i*32.7)+15*cos(t*tau+i*.6)-40*z
        r=(4.4+1.9*sin(i*95))*scale
        f=sin(tau*(t*(9+i%5)+i*.34))
        d.polygon([(x-r*1.25,y+r*f),(x-r*.55,y-r*.26),(x,y),(x+r*.57,y-r*.35),(x+r*1.34,y+r*f-r*.22),(x+r*.52,y),(x,y+r*.35),(x-r*.5,y)],color)


def pines(im,yline,count,base,spread,c,seed):
    rng=np.random.default_rng(seed)
    d=ImageDraw.Draw(im)
    for _ in range(count):
        x=rng.integers(0,im.width)
        y=yline[x]
        s=base+rng.random()*spread
        d.line((x,y,x,y-s),c,1)
        for j in range(1,10):
            r=s*(.02+j*.015)*rng.uniform(.7,1.22)
            b=y-s*(1-j/10)
            d.polygon([(x,b-.17*s),(x-r,b+.02*s),(x-.2*r,b),(x,b+.06*s),(x+r,b+.06*s)],c)


def swordsman(t):
    s,p,l,e=sprite((385,292),3)
    ink='#131821'
    # Knotted scarf streams downwind, with delayed, overlapping silk folds.
    for i in range(2):
        u=np.linspace(0,1,100)
        x=133+(227-55*i)*u
        a=sin(t*tau+i)*.3
        y=66+u*(15*i-25)+u**.7*(14*np.sin(t*tau*2-u*9+i*.5)+5*np.sin(t*tau*3-u*16+a))
        r=(1-u)**.72*(6-i*2+2*np.sin(t*tau*3-u*15))
        p(['#b31720','#781423'][i], *zip(x,y-r), *list(zip(x,y+r))[::-1])
        l('#ef5144',.85,*zip(x,y-r))
    # Drawn steel, guard and wrapped handle.
    l(ink,5,(110,131),(72,156)); l(ink,3,(66,147),(81,165))
    p('#1a2736',(74,153),(20,199),(2,211),(23,204),(77,157))
    l('#eff7fa',1.6,(3,211),(22,203),(76,156))
    p(ink,(106,169),(96,236),(86,263),(67,272),(68,277),(104,276),(106,267),(130,208),(157,238),(169,272),(185,273),(182,243),(176,171))
    p('#30333a',(107,183),(101,252),(127,197),(150,226),(170,235),(175,175))
    p(ink,(115,36),(115,50),(110,54),(115,56),(117,64),(128,65),(118,73),(101,80),(89,109),(81,146),(87,154),(100,150),(86,197),(71,226),(89,222),(85,230),(131,220),(132,210),(146,225),(177,228),(211,222),(202,219),(233,220),(208,200),(189,168),(221,182),(207,165),(201,138),(173,83),(148,64),(149,36))
    p('#3d3d40',(105,82),(133,71),(112,106),(103,135),(97,109))
    p('#242934',(148,75),(171,87),(196,149),(162,130),(176,158),(154,143),(146,113),(158,84))
    p('#242934',(102,151),(124,143),(104,207),(90,214),(112,169),(116,163))
    p('#292932',(126,146),(147,146),(171,213),(143,188),(133,201))
    p('#34363d',(161,154),(181,177),(207,212),(187,205))
    l('#52606a',1,(158,75),(171,86),(187,114),(202,157))
    for k in range(5): l('#555459',.85,(100+k*.7,251-k*6),(113+k*2,254-k*6))
    l('#ab2425',4,(103,136),(135,134),(158,130))
    l('#2a1a21',7,(123,138),(187,112),(239,94)); l('#8c7258',1,(130,136),(187,112),(239,94))
    p('#0a1018',(99,104),(111,117),(104,141),(89,145),(80,140))
    p('#413738',(86,140),(96,140),(99,145),(91,152),(87,151))
    l('#967b69',.9,(86,140),(89,151),(92,150))
    l('#59606a',1,(95,98),(86,131),(95,132))
    p('#881624',(111,58),(154,54),(159,68),(131,76),(108,67))
    p('#d72d2b',(111,58),(133,64),(152,59),(134,69),(114,68))
    l('#c9c4ac',1,(117,49),(113,53),(116,54))
    # Reed hat with offset brim and fine ribs.
    e('#0d131b',132,40,56,6)
    p('#23262a',(74,39),(98,30),(128,10),(140,12),(169,31),(192,39),(152,43),(113,42))
    p('#505153',(75,39),(100,29),(127,10),(134,11),(115,33))
    for j in range(24):
        x=80+j*4.5
        l('#77756b' if j%3==1 else '#33373a',.6,(131+(x-130)*.12,13),(x*.72+36,32),(x,40))
    l('#c3bdae',1,(75,39),(105,42),(158,42),(191,39))
    return s


def gate():
    im,p,l,e=sprite((230,185),3)
    for x in [48,166]:
        p('#641821',(x,24),(x+16,24),(x+20,185),(x-5,185))
        p('#b43227',(x,24),(x+7,24),(x+6,185),(x-4,185))
        l('#222032',6,(x-4,33),(x+19,33)); l('#1d2331',25,(x+7,154),(x+7,185))
    p('#85252a',(13,18),(117,27),(219,18),(210,31),(115,38),(17,30))
    l('#ad2824',10,(22,63),(205,63)); l('#641821',12,(112,30),(112,63))
    p('#202130',(3,7),(64,15),(174,15),(226,7),(217,21),(173,27),(63,27),(10,20))
    l('#fff6ef',4,(3,7),(64,15),(174,15),(226,7))
    for j in range(5):
        x=71+j*21; y=71+9*sin(j*pi/4)
        l('#3c3838',1,(x,y),(x+4,y+6),(x+1,y+9),(x+5,y+12))
    l('#382e2a',2,*[(x,64+16*sin((x-55)*pi/117)) for x in range(55,174)])
    return im


def ronin(w,h,wide):
    X,Y=grid(w,h); rng=np.random.default_rng(560)
    paper=clouds(w,h,5)+rng.normal(0,.75,(h,w)).astype('f')
    mx,my,r=(328,96,65) if wide else (182,142,105)
    bg=mix((226,222,210),(108,129,138),sat(.39+paper*.072-Y/h*.62))
    disk=sat(r+.7+paper*.36-np.hypot(X-mx,Y-my))
    bg=mix(bg,mix((199,31,30),(233,68,41),sat((Y-my)/r*.53+.51+paper*.07)), disk)
    # Ink-wash mountains recede through layers of wind-blown snow.
    mountain=source('fuji',(1600,1192)).convert('L')
    m=mountain.crop((0,0,1600,875)).resize((w+120,270 if wide else 355), LZ)
    m=arr(m)[:,(60 if wide else 110):][:,:w]
    y0=54 if wide else 101
    data=arr(Image.fromarray(m).resize((w,h-y0)))
    a=sat((249-data)/158)*sat((Y[y0:]-y0)/28)
    bg[y0:]=mix(bg[y0:],(35,54,69),a*.91)
    bg=mix(bg,(229,227,215),sat(.83-abs(Y/h-.64)*4+paper*.15))
    bg=img(bg)
    front=Image.new('RGBA',(w,h)); d=ImageDraw.Draw(front)
    for i in range(3):
        yy=h*(.65+.078*i)+h*(.055*np.sin(X[0]/100+2*i)+.036*paper[i*10])
        ink=['#839196','#60757c','#394e5b'][i]
        ImageDraw.Draw(bg).polygon([(0,h),*enumerate(yy),(w,h)],ink)
        pines(bg, yy+4, w//2,3,16+5*i,ink,42+i)
    rock=clouds(w,h,6,3.1)
    ground=h*(.855 if wide else .872)+13*np.sin(X[0]/84+.9)+paper[10]*1.2
    ground+=np.maximum(0,(X[0]-w*.63)*.12)
    colors=mix((9,17,25),(76,83,88),sat(.3+rock*.24))
    colors=mix(colors,(211,222,219),sat(1.1-(Y-ground)/22+rock*.56))
    colors=mix(colors,(244,243,234),sat(1.3-(Y-ground)/6+rock*.1))
    fg=img(colors); fg.putalpha(img(sat(Y-ground+1)*255)); stamp(front,fg)
    if wide:
        stamp(front,gate().resize((218,177),LZ),605,149)
        stamp(front,fg)
        # Near pines on either side frame the snow pass.
        for x0 in [0,785]:
            grp=Image.new('RGBA',(205,h))
            shape=np.linspace(1,0,205)**1.3
            if x0: shape=shape[::-1]
            shift=0 if not x0 else 755
            pines(grp,ground[shift:shift+205]+8+245*(1-shape),48,42,135,'#192e38',x0+7)
            stamp(front,grp,shift)
    else:
        for i in range(42):
            x=int(rng.choice([rng.integers(0,130),rng.integers(305,w)])); y=ground[x]+2
            d.line((x,y,x+rng.uniform(-14,4),y-rng.uniform(4,27)), '#182831',1)
    snow=rng.random((485 if wide else 379,5))
    mist=img(95*sat(.55+clouds(w+130,h,9)*.39)*np.exp(-((np.arange(h)[:,None]/h-.74)/.19)**2))
    def frame(t):
        a=t*tau; im=bg.copy(); flock(im,t,(-48,116 if wide else 111),w+100,'#303237',10 if wide else 6)
        xx=round(63+60*sin(a)); im.paste((237,242,238),(0,0,w,h),mist.crop((xx,0,w+xx,h)))
        stamp(im,front)
        if not wide:
            stamp(im,swordsman(t).resize((377,286),LZ),96,151)
            stamp(im,fg)
        for layer in [0,1]:
            flakes=Image.new('L',(w*2,h*2)); d=ImageDraw.Draw(flakes)
            for x0,y0,depth,phase,light in snow:
                if (depth>.86)!=layer: continue
                x=((x0-t+.016*sin(a*2+phase*24))%1)*(w+40)-20
                y=((y0+t*(1+(depth>.68))+.032*sin(a+phase*42))%1)*(h+40)-20
                r=1.2+depth**3*4.5
                d.line((2*x,2*y,2*x-r,2*y+.6*r),int(90+155*light),int(r))
            flakes=flakes.resize((w,h),LZ)
            im.paste((255,255,248),(0,0,w,h),blur(flakes,1.2) if layer else flakes)
        return im
    return frame


def wyvern(t, span):
    # The leading edges, membrane fingers and tail run at different phases.
    im,p,l,e=sprite((250,187),2)
    a=t*tau; b=cos(a*4); c=cos(a*4-.3)
    ink='#07122a'
    for j in [-1,1]:
        dx=19*j
        h=75-35*b-8*j; tip=73-59*c+6*j
        k=.33+.67*c
        p(ink,(140,98),(122+dx,h),(83+dx,tip+4*k),(33+dx,tip-6*k),
          (64+dx,tip+15*k),(70+dx,tip+27*k),(57+dx,tip+36*k),
          (81+dx,tip+35*k),(89+dx,h+20*k),(80+dx,h+37*k),
          (104+dx,h+30*k),(119,99),(128,103))
        l('#254063',1.2,(138,94),(122+dx,h),(83+dx,tip+4*k),(32+dx,tip-6*k))
        l('#152c49',1,(122+dx,h),(62+dx,tip+35*k))
    tail=[(123-i,99+11*sin(i/23)*cos(a+i/33)+i*.27) for i in range(0,117,3)]
    for i,(s,f) in enumerate(zip(tail,tail[1:])): l(ink,12*(1-i/39)**2+1,s,f)
    p(ink,(87,104),(116,89),(140,88),(155,95),(167,92),(184,78),(188,70),(194,77),(210,81),(215,87),(201,87),(197,91),(184,88),(167,101),(144,102),(136,111),(116,111))
    for j in range(4): p(ink,(180+j*3,87-j*2),(161+j*4,74-j*3),(186+j*3,82-j*2))
    for j in [108,124,143]: l(ink,4,(j,105),(j+3,116),(j-10,122),(j-9,126))
    e('#f2b64f',198,82,1.5,1.1)
    return im.resize((span,round(span*187/250)),LZ)


def keep(w,h,wide):
    X,Y=grid(w,h); rng=np.random.default_rng(625)
    cx,cy,r=(297,142,113) if wide else (317,154,117)
    neb=clouds(w,h,11,.82)
    bg=mix((3,8,31),(85,155,181),sat(.05+Y/h*.74+neb*.079))
    bg+=glow(X,Y,cx,cy,r*1.62)[...,None]*arr([38,97,98])
    bg+=glow(X,Y,cx,cy,r*1.08)[...,None]*arr([41,50,53])
    bg=img(bg); d=ImageDraw.Draw(bg)
    for i in range(365):
        x,y=rng.integers(0,w),rng.integers(0,h*.6)
        if (x-cx)**2+(y-cy)**2>r**2:
            v=rng.integers(75,228); d.point((x,y),(v-24,v,min(255,v+56)))
    m=source('moon',(730,730)).crop((53,53,677,677)).resize((r*2,r*2),LZ)
    moon=img(mix((88,162,196),(255,253,221),sat((arr(m.convert('L'))-11)/190)))
    moon.putalpha(img(sat((arr(m.convert('L'))-14)/66)*245)); stamp(bg,moon,cx-r,cy-r)
    # Cut the spires out of their daytime sky by luminance, preserve roof details.
    cw,ch=(342,330) if wide else (558,540)
    castle=source('castle',(1200,1600)).crop((0,0,1200,1160)).resize((cw,ch),LZ)
    castle_lum=arr(castle.convert('L'))
    sx,sy=grid(cw,ch)
    windows=Image.new('RGB',(cw,ch)); d=ImageDraw.Draw(windows)
    for x,y,rx,ry in [(351,603,3,9),(362,603,3,9),(373,603,3,9),(425,520,3,9),(437,520,3,9),(449,520,3,9),(498,602,3,8),(508,602,3,8),(520,602,3,8),(426,602,3,9),(438,602,3,9),(449,602,3,9),(403,267,3,8),(578,502,2,6),(531,798,3,10),(452,665,6,15),(478,666,6,15),(377,666,6,15),(526,736,3,9),(536,736,3,9),(589,609,2,8),(604,617,2,8),(623,615,2,8),(586,666,2,9),(630,672,2,8),(725,656,2,10)]:
        d.ellipse(tuple(round(i*cw/1200) for i in (x-rx,y-ry,x+rx,y+ry)),(255,196,88))
    alpha=sat((213-castle_lum)/22)
    alpha=np.maximum(alpha,sat((sy/ch-.6)/.04))
    if wide: alpha*=sat((1.01-abs(sx/cw-.5)*2)*3+sat((sy/ch-.86)/.12))
    cols=mix((2,8,22),(47,85,120),sat(castle_lum/192)**1.35)
    cols+=glow(sx,sy,cw*.36,ch*.49,cw*.20,ch*.4)[...,None]*arr([33,22,22])
    cols+=sat((arr(blur(img(castle_lum),1.4))-castle_lum)/45)[...,None]*arr([7,21,31])
    lit=arr(windows)+arr(blur(windows,2))*.67+arr(blur(windows,8))*1.45+arr(blur(windows,22))*2
    lit*=arr([1.15,.77,.28]); cols+=lit
    castle=img(cols);castle.putalpha(img(alpha*255))
    px,py=(548,24) if wide else (-33,2)
    mountains=Image.new('RGBA',(w,h)); ridge=ImageDraw.Draw(mountains)
    for i in range(3):
        yy=h*(.60+.097*i)+44*np.sin(X[0]/113+1.7*i)+neb[70*i]*5
        ink=['#285571','#18395a','#0d2544'][i]
        ridge.polygon([(0,h),*enumerate(yy),(w,h)],ink)
        pines(mountains, yy+4,w//2,4,15+i*3,ink,94+i)
    stamp(mountains,castle,px,py)
    fore=Image.new('RGBA',(w,h)); d=ImageDraw.Draw(fore)
    for i in range(2):
        yy=h*(1.02+i*.09)-h*(.32-i*.02)*(abs(X[0]/w-.49)*2)**2.5+neb[70*i]*4
        ink=['#0a1d31','#050e20'][i]
        d.polygon([(0,h),*enumerate(yy),(w,h)],ink)
        pines(fore,yy+2,120,9,38+i*47,ink,69+i)
    # Sliding FBM fields, different directions, the upper one goes over the moon.
    sky=img(115*sat(.33+clouds(w+320,h,21,2)*.48)*sat(Y[:,:1]/h*2+.25))
    fog=img(178*sat(.6+clouds(w+220,h,7,1.4)*.33)*np.exp(-((Y[:,:1]/h-.825)/.152)**2))
    fireflies=rng.random((118 if wide else 94,5))
    def frame(t):
        a=t*tau; im=bg.copy(); xx=round(160+157*sin(a+.8))
        im.paste((19,47,87),(0,0,w,h),sky.crop((xx,0,w+xx,h)))
        if wide:
            span=173+round(19*sin(a))
            stamp(im,wyvern(t,span),((t+.362)%1)*(w+368)-260,67+31*sin(a))
        else: flock(im,t,(-65,142),w+150,'#0c223b',12,1.22)
        stamp(im,mountains)
        x=round(109+105*sin(a+pi)); im.paste((75,139,161),(0,0,w,h),fog.crop((x,0,w+x,h)))
        stamp(im,fore)
        lights=Image.new('RGB',(w,h));d=ImageDraw.Draw(lights)
        for u,v,s,phase,speed in fireflies:
            pp=phase*tau
            z=(v+t)%1
            x=u*w+18*sin(a*2+pp)+30*cos(a+pp);y=h*(1.11-.65*z)+8*sin(pp+a*2)
            l=sin(pi*z)**.75*(.58+.42*sin(a*(2+int(speed*3))+pp))
            c=(int(241*l),int(159*l),int(43*l));size=1.9*s*s+.35
            d.ellipse((x-size,y-size,x+size,y+size),c)
        rays=ImageChops.add(blur(lights,2.5),blur(lights,7),.23)
        return ImageChops.add(im,ImageChops.add(rays,lights))
    return frame


def umbrella():
    im,p,l,e=sprite((290,298),3)
    ink='#050619'; edge='#13758e'
    p(ink,(139,61),(151,61),(145,103),(140,103))
    p(ink,(124,119),(110,127),(99,153),(96,189),(110,196),(101,227),(108,226),(110,298),(124,298),(135,230),(142,269),(150,298),(164,298),(159,229),(178,230),(164,182),(165,153),(189,154),(194,144),(173,136),(159,113),(141,108))
    p('#0c1127',(121,126),(142,117),(165,151),(151,141),(149,169),(165,221),(137,213),(114,224),(128,166))
    l('#1f2946',2,(113,168),(117,140),(137,121));l('#174263',1.3,(142,127),(157,136),(167,162))
    l(edge,2,(164,229),(173,228),(161,181),(165,148))
    l('#ad245a',2,(120,117),(104,135),(96,175),(101,193))
    e(ink,136,99,19,24); p(ink,(123,95),(105,121),(105,148),(118,132),(139,126),(159,138),(158,109),(144,90))
    l('#a3295e',1.9,(111,137),(115,121),(117,94),(126,83))
    l('#227899',1.6,(145,84),(155,97),(154,111),(158,127))
    l('#09273b',3,(184,145),(184,66));l('#9b6095',1,(185,141),(185,70))
    e('#101023',184,144,7,6)
    # Curved umbrella canopy, luminous panels and a waterline at the seam.
    l('#db91b6',2,(143,13),(143,2));e('#fff5f5',143,2,1,2)
    for j,(x0,x1) in enumerate(zip([7,53,114,184,249],[53,114,184,249,282])):
        u=np.linspace(0,1,43)
        def rib(x):
            return list(zip(143+(x-143)*(u*1.61-.61*u*u),11+(71+abs(x-145)*.046)*(u**2*.87+.13*u)))
        edgepts=list(zip(x0+u*(x1-x0),82+np.abs(x0+u*(x1-x0)-145)*.046-7*np.sin(u*pi)))
        p(['#59164d','#b10c62','#ef185b','#c21462','#741b62'][j],*rib(x0),*edgepts,*rib(x1)[::-1])
        l('#ff6e9e',1.1,*rib(x0));l('#ffc0cc',1.3,*edgepts)
        for k in range(4):
            x=x0+(x1-x0)*(.15+.23*k)
            l('#ed5886',.43,*rib(x)[k:20+k*2])
    l('#ff839d',1.3,*rib(282))
    e('#ffcdd7',143,11,6,2)
    return im.resize((290,298),LZ)


def noir(w,h,wide):
    rng=np.random.default_rng(741)
    y0=239 if wide else 343
    # A second reversed fragment fills the west end of the harbour panorama.
    pic=source('city',(round(1.6*y0),round(1.063*y0))).crop((0,0,round(1.6*y0),y0))
    raw=Image.new('RGB',(w,y0));raw.paste(pic)
    if wide:
        raw=source('city',(1074,714)).crop((0,424,960,663))
        other=ImageOps.mirror(pic.crop((0,0,410,y0)))
        mask=img(np.tile(sat(np.arange(410)/122)*255,(y0,1)))
        raw.paste(other,(550,0),mask)
    X,Y=grid(w,y0)
    a=arr(raw.convert('L'))/255
    detail=a-arr(blur(raw.convert('L'),3))/255
    city=sat((a-.31)*1.3+detail*1.8)**1.7
    fog=clouds(w,y0,19,.8)
    shade=glow(X,Y,w*.36,y0*.24,w*.36,y0*.66)
    bg=mix((4,5,23),(11,44,92),sat(.07+a*.14+shade*.65+fog*.093))
    m=sat(.35+.55*np.sin(X/49+Y/316)+.21*np.sin(X/23)+.043*fog)
    neon=mix((253,15,106),(2,206,254),m)
    bg+=neon*city[...,None]+sat((city-.56)*2)[...,None]*arr([94,51,72])
    bg+=glow(X,Y,w*.74,y0*.78,114,105)[...,None]*arr([79,1,34])
    bg+=glow(X,Y,w*.22,y0*.83,98,125)[...,None]*arr([8,62,57])
    bg=img(bg+arr(blur(img(city[...,None]*neon),4))*.85)
    # Glowing navigation lights and distant skybridges.
    ink=Image.new('RGB',(w,y0)); d=ImageDraw.Draw(ink)
    for x,y in ([(131,117),(399,146),(543,87),(811,58)] if wide else [(190,98),(217,27),(284,214)]):
        d.ellipse((x-1,y-1,x+1,y+1),'#ff1d6d')
    if wide:
        d.line([(0,136),(200,180),(450,171),(565,159),(758,170),(960,141)],'#884798',2)
    else:
        for x in [190,213,232]: d.line((x,37,x,198),'#045976',1)
    bg=ImageChops.add(bg,ImageChops.add(ink,blur(ink,3),.65))
    decor=Image.new('RGBA',(w,h));d=ImageDraw.Draw(decor)
    rail=305 if wide else 399
    for y in [rail,rail+41]:
        d.rectangle((0,y,w,y+7),'#050519'); d.line((0,y,w,y),'#2b80a3')
        d.line((0,y+1,w*.38,y+1),'#ae2165')
    for x in range(21,w+20,100):
        d.rectangle((x,rail-1,x+8,h),'#060b1a');d.line((x,rail,x,h),'#192c53')
    if not wide: stamp(decor,umbrella(),157,203)
    else:
        # A cantilever truss in the close foreground.
        for x in (0,835):
            d.polygon([(x,0),(x+14,0),(x+126,h),(x+100,h)],'#030714')
            d.line((x+14,0,x+126,h),'#245272',2)
        for j in range(3):
            pts=[(x,-24+12*j+47*np.sin(x/310)) for x in range(w)]
            d.line(pts,'#070c24',2)
    # Spectral glints in the rippling water.
    X,Y=grid(w,h-y0)
    refl=arr(blur(bg,1.15))[::-1]
    z=Y/(h-y0)
    row=(z**.67*min(210,y0-3)).astype(int)
    sea=refl[row, X.astype(int)]*(1-.7*z[...,None])
    sea+=arr(blur(img(sea),5))*.45
    waves=clouds(w,h-y0,23,4)
    drop=rng.random((650 if wide else 422,5))
    # Smooth rain in three focus ranges; draw low-contrast streaks additively.
    def frame(t):
        a=tau*t; im=Image.new('RGB',(w,h));im.paste(bg)
        wind=np.sin(26*Y+X*.05+5*a+waves)+np.cos(Y*1.31+4*a+waves*.8)
        sx=(X+wind*(4+5*z)).astype(int)%w
        sy=np.clip((Y+wind*4).astype(int),0,h-y0-1)
        im.paste(img(sea[sy,sx]*(.63+.27*wind[...,None])),(0,y0))
        moving=Image.new('RGB',(w,h)); d=ImageDraw.Draw(moving)
        for j in range(9 if wide else 5):
            x=(t*(1+(j%2))+j*.2383)%1*(w+175)-25
            y=y0-7-j%3*9
            color=['#ff3366','#44edff','#8766ff'][j%3]
            d.line((x-61,y,x,y),color,1); d.line((x-3,y,x,y),'#ddf6fe',2)
            if wide: d.line((x-58,y+3,x-6,y+3),color,1)
        im=ImageChops.add(im,ImageChops.add(moving,blur(moving,3),.49))
        stamp(im,decor)
        rain=Image.new('RGB',(w,h)); d=ImageDraw.Draw(rain)
        for x0,y,depth,seed,c in drop:
            length=5+depth**2*26
            yy=((y+t*(5+int(depth*5)))%1)*(h+80)-40
            xx=((x0-t+sin(a+seed*23)*.008)%1)*(w+40)-17
            k=int(16+c*44); col=(k//2,k,k+9)
            d.line((xx,yy,xx-length*.19,yy+length),col,1+(depth>.965))
        return ImageChops.add(im,blur(rain,.58))
    return frame


def coupe(rear):
    im,p,l,e=sprite((340,148),3)
    black='#100b19'; mid='#352130'; gold='#ffab59'; red='#ef431f'
    if rear:
        e('#120e19',170,124,155,12)
        for x in [45,246]:
            p(black,(x,71),(x+48,71),(x+48,133),(x,133))
        p(black,(31,76),(43,54),(66,42),(98,14),(118,11),(220,11),(242,14),(272,42),(299,55),(309,76),(303,109),(281,119),(64,119),(37,109))
        p('#7e2725',(43,58),(99,15),(119,11),(224,11),(242,14),(301,58),(298,79),(45,79))
        p('#221628',(63,50),(105,17),(234,17),(278,50))
        p('#632736',(86,48),(127,17),(227,17),(238,34),(155,42))
        for i in range(6):
            y=22+i*5
            l('#180e21',2,(106-6*i,y),(233+6*i,y))
        l(gold,2,(64,40),(100,14),(235,14),(272,41))
        p('#ac2f1c',(37,55),(79,51),(259,51),(302,56),(296,71),(35,71))
        l('#ff7636',2,(46,56),(294,56))
        p(black,(34,44),(44,42),(293,42),(306,44),(302,51),(284,51),(279,60),(267,60),(267,51),(73,51),(73,60),(61,60),(56,51),(37,51))
        l(gold,1,(35,44),(305,44))
        p('#211425',(32,65),(308,65),(302,93),(38,93))
        l('#c65a36',1.8,(35,65),(305,65));l('#683035',3,(36,94),(304,94))
        for x in [49,208]:
            p('#651623',(x,70),(x+83,70),(x+83,89),(x,89))
            for i in range(4):
                xx=x+3+20*i
                p('#f3311b',(xx,72),(xx+16,72),(xx+16,87),(xx,87))
                l('#ffac5d',2,(xx+1,75),(xx+15,75))
                l('#ff6235',1,(xx+1,84),(xx+15,84))
        for x in [69,257]:
            e('#704043',x,112,15,7); e('#080713',x,112,11,5)
        for x in [25,283]:
            p(black,(x,44),(x+28,45),(x+28,51),(x+6,52),(x,49))
            l('#f27032',1,(x,44),(x+27,44))
        l('#352631',2,(86,107),(254,107))
        for x in range(146,201,6): l('#602432',1,(x,83),(x+3,77))
    else:
        e('#120e19',169,121,161,9)
        p(black,(6,75),(16,68),(55,66),(111,43),(141,38),(188,39),(245,66),(308,75),(326,86),(330,108),(316,113),(20,113),(10,103))
        p('#882524',(7,75),(54,66),(112,43),(142,38),(188,39),(245,66),(308,75),(325,87),(20,91))
        p('#221624',(74,67),(119,44),(187,43),(233,67))
        p('#5f2935',(117,63),(144,44),(186,44),(221,65))
        l(gold,1.4,(16,69),(53,66),(109,43),(141,38),(188,39),(245,66),(309,75))
        l('#431821',5,(135,43),(131,68));l('#371421',3,(196,49),(210,68))
        p('#291829',(9,90),(323,84),(327,99),(22,110))
        p('#572132',(88,100),(221,93),(200,104),(108,105))
        l('#eb6028',1.4,(17,75),(196,72),(309,80))
        l('#ff9a37',2,(17,109),(321,105))
        p('#251323',(6,61),(47,62),(51,66),(11,66))
        l('#f7a745',1,(5,61),(47,62));l(red,5,(10,80),(34,79));l('#ffe794',5,(302,84),(323,86))
        l(black,1,(119,74),(114,104),(209,103),(222,78)); l('#ff9b47',1,(125,77),(142,77))
        p(black,(202,66),(213,61),(224,61),(224,66),(204,69))
        for x in [68,266]:
            e(black,x,105,29,29); e(mid,x,105,20,20);e('#aa634b',x,105,18,18)
            e(black,x,105,16,16); e(mid,x,105,13,13);e(black,x,105,11,11); e('#b76039',x,105,5,5)
    return im.resize((340,148),LZ)


def drive(w,h,wide):
    rng=np.random.default_rng(442); X,Y=grid(w,h)
    y0=237 if wide else 270
    cx,cy,r=(535,147,91) if wide else (219,198,99)
    texture=clouds(w,h,27,1.3)
    grade=mix((42,13,51),(232,61,31),sat((Y+texture*13)/cy)**.83)
    grade+=glow(X,Y,cx,cy,r*2.7,r*1.3)[...,None]*arr([93,84,20])
    grade+=glow(X,Y,cx,cy,r*1.33)[...,None]*arr([120,68,43])
    sun=mix((255,246,161),(255,108,24),sat((Y-cy+r)/r*.63))
    grade=mix(grade,sun,sat(r+.5-np.hypot(X-cx,Y-cy)))
    # Re-project the stone spires from the panorama below a new sunset sky.
    x1,x2=(0,1320) if wide else (315,892)
    ph=source('desert',(3200,886)).crop((x1*2,0,x2*2,886))
    data=arr(ph.resize((w,434 if wide else 480), LZ))
    horizon=round(231*data.shape[0]/443)
    rows=np.clip(np.arange(h)+horizon-y0,0,len(data)-1)
    data=data[rows]; bright=data.mean(2)
    rock=sat((data[:,:,0]-data[:,:,2]-1)/22+.38)*sat((197-bright)/46)
    rock*=sat((Y-y0+90)/15); rock=np.maximum(rock,sat((Y-y0+4)/6))
    red=mix((32,13,35),(160,47,25),sat((bright-4)/177))
    red+=glow(X,Y,cx,y0,180,68)[...,None]*arr([83,34,5])
    grade=mix(grade,red,rock)
    grade*=1-.34*sat((Y[...,None]-y0-19)/42)
    grade+=rng.normal(0,1.9,(h,w,1)).astype('f')
    back=img(grade)
    car=coupe(not wide)
    if not wide: car=car.resize((237,103),LZ)
    # Streaks cross the frame in parallel on the side view, and flow outwards
    # from a single vanishing point in the rear tracking shot.
    marks=rng.random((215,3)); dust=rng.random((103,4))
    if wide:
        d=ImageDraw.Draw(back);d.rectangle((0,299,w,h),'#190e21')
        for y,c,size in [(300,'#b65230',3),(304,'#f98838',1),(334,'#431c26',2),(349,'#62202d',3)]:d.line((0,y,w,y),c,size)
    else:
        z=sat((Y-y0-1)/(h-y0))
        x=abs(X-cx)
        road=sat(z*490-x+1)*sat(Y-y0)
        asphalt=mix((83,28,45),(18,13,33),z**.62)
        asphalt+=glow(X,Y,cx,y0,73,100)[...,None]*arr([60,20,3])
        asphalt+=rng.normal(0,2.7,(h,w,1)).astype('f')
        back=img(mix(arr(back),asphalt,road)); d=ImageDraw.Draw(back)
        for side in [-1,1]:
            d.polygon([(cx,y0),(cx+side*463,h),(cx+side*450,h)],'#e17a46')
    def frame(t):
        a=t*tau; im=back.copy(); d=ImageDraw.Draw(im)
        if wide:
            for u,v,s in marks:
                x=((u-t*(1+int(v*2)))%1)*(w+180)-35; y=262+99*v
                d.line((x-14-72*s,y,x,y),'#361528' if y>299 else '#42172a',1+int(s*1.2))
            xx=(t*2+.28)%1
            for i in range(5):
                x=(i-xx)*348
                d.line((x,124,x,288),'#251026',5);d.line((x-15,133,x+15,133),'#251026',4)
                for oy in [0,7]:
                    d.line([(x+j,128+oy+36*sin(j/348*pi)) for j in range(349)],'#391630',1)
            x=435+104*sin(a+.43);y=182+1.5*cos(a*8)
        else:
            for u,v,s in marks:
                z=((v+t*3)%1)**2.9; x=cx+(u-.5)*1250*z; y=y0+215*z
                if abs(x-cx)>z*490: color='#301022'
                else: color='#3c1e34' if s>.5 else '#301328'
                d.line((x,y,x+(x-cx)*.094,y+20*z),color,1)
            # Phase in reciprocal distance creates acceleration at the camera.
            for j in range(32):
                k=(t*16)%1; z=1.8/(j+1.06-k); zb=1.8/(j+1.43-k)
                for dx in [-9,9]:
                    d.polygon([(cx+(dx-4)*f,y0+210*f) for f in (z,zb)]+[(cx+(dx+4)*f,y0+210*f) for f in (zb,z)],'#ffb14d')
            for side in [-1,1]:
                anchors=[]
                for j in range(21):
                    z=1/(j+1.05-(t*5)%1); xp=cx+side*537*z;yp=y0+195*z
                    d.line((xp,yp,xp,yp-434*z),'#261327',max(1,round(12*z)))
                    d.line((xp-43*z,yp-409*z,xp+43*z,yp-409*z),'#211124',max(1,round(9*z)))
                    anchors.append((xp,yp-413*z))
                d.line(anchors,'#281229')
            x=183+14*cos(a);y=302+5*sin(a)+1*cos(a*8)
        lights=Image.new('RGB',(w,h));d=ImageDraw.Draw(lights)
        for u,v,s,j in dust:
            k=(u+t*(2+int(v*2)))%1
            if wide: dx=x+55-384*k;dy=y+106-(v-.42)*81*k
            else: dx=x+115+(j-.5)*(136+350*k);dy=y+83+110*k*v
            radius=s*k*8; b=sin(k*pi)*.66
            d.ellipse((dx-radius,dy-radius*.42,dx+radius,dy+radius*.42),(int(200*b),int(61*b),int(19*b)))
        im=ImageChops.add(im,blur(lights,2.7));stamp(im,car,x,y)
        lights=Image.new('RGB',(w,h));d=ImageDraw.Draw(lights)
        if wide:
            d.line((x+8,y+80,x+35,y+79),'#ff2710',6)
            d.line((x+307,y+85,x+350,y+84),'#ff8c32',5)
        else:
            for k in (35,146): d.line((x+k,y+55,x+k+55,y+55),'#ff2204',10)
        return ImageChops.add(im,ImageChops.add(blur(lights,6),blur(lights,16),.92))
    return frame


def render(name, wide, proof):
    kind='tall' if wide else 'square'
    stem=name+'-'+kind
    w,h=(960,360) if wide else (480,480)
    frame=globals()[name](w,h,wide)
    if proof:
        frame(0).save(SRC/(stem+'.jpg'),quality=97,subsampling=0)
        return
    assert np.abs(arr(frame(0))-arr(frame(1))).mean()<.01,stem
    out=ROOT/'.art/local' if name=='keep' else OUT
    out.mkdir(parents=True,exist_ok=True)
    with av.open(str(out/(stem+'.mp4')),mode='w',options={'movflags':'+faststart'}) as mux:
        stream=mux.add_stream('libx264',rate=24)
        stream.width,stream.height=w,h
        stream.pix_fmt='yuv420p';stream.gop_size=48;stream.thread_count=4
        stream.options={'crf':'21' if name=='noir' else '17','preset':'medium','x264-params':'scenecut=0'}
        for i in range(FRAMES):
            im=frame(i/FRAMES)
            if i==0: im.save(out/(stem+'.jpg'),quality=96,subsampling=0)
            fr=av.VideoFrame.from_image(im); fr.pts=i
            mux.mux(stream.encode(fr))
        mux.mux(stream.encode(None))
    print(stem,(out/(stem+'.mp4')).stat().st_size,flush=True)


if __name__=='__main__':
    inputs={'ronin':['fuji'],'noir':['city'],'drive':['desert'],'keep':['castle','moon']}
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proof',action='store_true',help='write previews to .art/cinema/')
    parser.add_argument('themes',nargs='*',metavar='THEME',help=', '.join(inputs))
    args=parser.parse_args()
    names=args.themes or ['ronin','noir','drive']
    for name in names:
        if name not in inputs:
            parser.error(f'Unknown theme: {name}')
        for key in inputs[name]:
            if not (SRC/f'{key}.jpg').is_file():
                parser.error(f'Missing .art/cinema/{key}.jpg; see docs/ARTWORK.md')
    for name in names:
        for wide in [False,True]: render(name,wide,args.proof)
