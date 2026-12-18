# SPDX-License-Identifier: MIT
"""Offline production of four ScreenDash diptychs. No network access at runtime.

Place the selected source JPEGs in .art/museum (see docs/ARTWORK.md) and run
  python -B tools/art_museum.py preview
  python -B tools/art_museum.py render [wave cypress grove aurora]
  python -B tools/art_museum.py check
Defaults to wave and cypress. The two nature pairs render to .art/local/.
Each scene uses source-space control points. One revolution is 8 s; frame 192
is a validation sample, not an extra frame in the encoded motion loop.
"""
from __future__ import annotations

from math import cos, sin, tau
from pathlib import Path
import argparse
import time

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / '.art/museum'
OUT = ROOT / 'src/web/collection'
N = 192
F = np.float32


def sat(x):
    return np.clip(x, 0, 1)


def smooth(x):
    u = sat(x)
    return u * u * (3 - 2 * u)


def rgb(x):
    return Image.fromarray(np.clip(x, 0, 255).astype('uint8'))


def tint(a, factor, color):
    for n, c in enumerate(color):
        a[..., n] += factor * c


def remap(a, points):
    cols = np.asarray(points).T
    for n, c in enumerate(cols[1:]):
        a[..., n] = np.interp(a[..., n], cols[0], c)
    return a


def spot(x, y, u, v, rx, ry=None):
    return np.exp(-(((x-u)/rx)**2 + ((y-v)/(ry or rx))**2))


def poly(size, points, blur=0):
    mask = Image.new('L', size)
    ImageDraw.Draw(mask).polygon(points, fill=255)
    if blur:
        mask = mask.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(mask, F)/255


class View:
    """A common coordinate frame for a detail crop and its padded deformation mesh."""

    def __init__(self, wide, source, design_width, left, top, span, step=10):
        self.wide = wide
        self.w, self.h = self.size = (960, 360) if wide else (480, 480)
        self.left, self.top, self.scale = left, top, span/self.w
        self.X, self.Y = np.meshgrid(left+(np.arange(self.w, dtype=F)+.5)*self.scale,
                                     top+(np.arange(self.h, dtype=F)+.5)*self.scale)
        self.x, self.y = np.meshgrid(left+np.arange(0, self.w+1, step, dtype=F)*self.scale,
                                     top+np.arange(0, self.h+1, step, dtype=F)*self.scale)
        self.boxes = [(i, j, i+step, j+step) for j in range(0, self.h, step)
                      for i in range(0, self.w, step)]
        with Image.open(ART/(source+'.jpg')) as im:
            im.draft('RGB', (int(design_width*1.1), 800))
            w = round(design_width/self.scale*1.4)
            self.paint = im.convert('RGB').resize((w, round(im.height*w/im.width)), Image.Resampling.LANCZOS)
            self.k = w/design_width

    def mask(self, pts, blur=0):
        return poly(self.size, [((x-self.left)/self.scale, (y-self.top)/self.scale)
                                for x,y in pts], blur)

    def warp(self, dx=0, dy=0, source=None):
        im = self.paint if source is None else source
        x = np.clip((self.x+dx)*self.k, 1, im.width-1)
        y = np.clip((self.y+dy)*self.k, 1, im.height-1)
        coords = np.stack((x,y), -1)
        corners = np.concatenate([coords[:-1,:-1], coords[1:,:-1],
                                  coords[1:,1:], coords[:-1,1:]], -1).reshape(-1,8)
        mesh = list(zip(self.boxes, corners.tolist()))
        return im.transform(self.size, Image.Transform.MESH, mesh, Image.Resampling.BILINEAR)


class Night(View):
    def __init__(self, wide):
        super().__init__(wide, 'night', 1920, *((40, 27, 1845) if wide else (72, 26, 1464)), step=8)
        a = np.asarray(self.paint, F)
        remap(a, [(0,3,6,12), (34,15,22,32), (95,61,88,115),
                  (164,158,174,181), (218,234,226,219), (255,255,252,244)])
        r,g,b = a.transpose(2,0,1)
        tint(a, smooth((r-b+8)/90), (36,17,-30))
        self.paint = rgb(a)
        x,y = self.x,self.y
        self.sky = smooth((990-y)/420)*smooth((x-405)/160)
        self.vortices, self.halos = [], []
        # Counter-winding curls at the two painted cloud centres.
        for u,v,rx,ry,speed in [(1005,505,304,285,-.55),(1308,737,157,119,.66),
                                  (1748,263,215,220,.24), (676,808,152,135,-.42),
                                  (206,68,92,96,.54),(456,267,74,70,.52),
                                  (1172,129,112,100,.51),(1354,355,104,99,-.55),
                                  (663,62,80,70,-.49),(254,729,73,78,.45)]:
            dx,dy = (x-u)/rx, (y-v)/ry
            d = dx**2+dy**2
            amp = speed*np.exp(-1.15*d)
            self.vortices.append((dx*rx,dy*ry,amp,d*(1.06 if rx>200 else .44)+u*.016))
        for u,v,r in [(205,68,70),(454,268,53),(443,52,30),(665,62,50),(787,102,38),
                      (1174,128,74),(1355,354,62),(1742,271,164),(622,491,41),
                      (87,688,32),(254,730,51),(681,809,89), (931,1304,21),
                      (1312,1304,23),(1167,1411,28),(1474,1331,19),(1517,1323,18)]:
            box = tuple(slice(max(0,int((p-o-2.7*r)/self.scale)), max(0,int((p-o+2.7*r)/self.scale)))
                        for p,o in [(v,self.top),(u,self.left)])
            d = ((self.X[box]-u)**2+(self.Y[box]-v)**2)/r**2
            self.halos.append((box, np.exp(-d*.56)+.84*np.exp(-d*5), u*.03, 2 if v<1200 else 3))

    def frame(self,t):
        x,y = self.x,self.y
        dx = self.sky*(12*np.sin(2*t+y/128)+5*np.cos(3*t-x/108))
        dy = self.sky*11*np.cos(t*2-x/183+y/140)
        for u,v,weight,phase in self.vortices:
            angle = weight*(np.sin(t+phase)+.30*np.cos(2*t-.34*phase))
            c,s = np.cos(angle)-1, np.sin(angle)
            dx += u*c-v*s
            dy += v*c+u*s
        dx += spot(x,y,372,245,56,400)*(10*sin(t)+4*cos(3*t))
        a = np.asarray(self.warp(dx,dy),F)
        for box,halo,phase,freq in self.halos:
            k = .65+.36*sin(t*freq+phase)+.11*cos(5*t-phase)
            tint(a[box], halo*k, (49,33,8) if freq==2 else (88,54,12))
        return rgb(a)


class Wave(View):
    def __init__(self, wide):
        super().__init__(wide, 'wave', 1600, *((27,480,1544) if wide else (183,28,1032)))
        a = np.asarray(self.paint,F)
        remap(a, [(0,2,5,20),(46,14,36,74),(100,37,100,130),(158,129,168,158),
                  (185,202,193,166),(223,255,235,198),(255,255,255,245)])
        self.paint = rgb(a)
        X,Y = self.X,self.Y
        # Reserve the shape of Mount Fuji in front of the setting sun.
        if wide:
            self.open = self.mask([(700,430),(1420,430),(1395,615),(1200,738),(1150,774),
                                   (1116,759),(1090,741),(1065,717),(1042,691),(1033,691),
                                   (1001,722),(977,741),(947,758),(905,745),(716,615)], .6)
            u,v,r = 1037,677,153
        else:
            self.open = self.mask([(650,0),(650,86),(806,153),(819,338),
                                   (859,518),(1305,524),(1305,0)], 4)
            u,v,r = 1046,204,135
        d = np.hypot(X-u,Y-v)
        self.sun = sat((r-d)*1.75)*self.open
        self.outline = sat(1.2-abs(d-r-8)/1.2)*self.open
        self.ember = np.exp(-((d-r)/140)**2)*self.open
        x,y = self.x,self.y
        self.roll = spot(x,y,761,292,293,238)
        self.crest = spot(x,y,742,283,425,309)
        self.wavelet = spot(x,y,535,715,250,175)
        self.front = smooth((y-736)/174)+spot(x,y,229,591,327,134)
        self.bow = spot(x,y,1347,737,234,108)
        rng = np.random.default_rng(789)
        self.drops = []
        for u,v,count in ([(580,635,75),(220,808,86),(1390,701,33)] if wide else
                          [(770,232,105),(894,343,86),(491,192,59),(580,638,42)]):
            for _ in range(count):
                self.drops.append((u+rng.normal()*63,v+rng.normal()*32,rng.random(),
                                   rng.uniform(70,306), rng.uniform(24,155),rng.uniform(1.2,4.6)))

    def frame(self,t):
        x,y = self.x,self.y
        k = sin(2*t-.7)+.28*sin(4*t+.9)
        roll = .165*self.roll*(k+.24*np.cos(3*t-.012*y))
        dx = -roll*(y-421)-self.crest*34*sin(2*t)+self.crest*8*np.sin(x*.025-3*t)
        dy = roll*(x-699)+self.crest*23*cos(2*t)+self.roll*12*np.cos(x*.025-4*t)
        dx += self.front*18*np.sin(3*t-x/150+y/94)+self.wavelet*16*sin(3*t+1)
        dy += self.front*(16*np.cos(3*t-x/122)+6*np.sin(5*t+x/40))+self.wavelet*25*cos(3*t+1)
        dy += self.bow*15*cos(3*t+.2)
        a = np.asarray(self.warp(dx,dy), F)
        # Reserve indigo foam contour and pinprick white spray when overprinting vermilion.
        red,green,blue = a.transpose(2,0,1)
        sky = smooth((red-blue+8)/27)*smooth((237-green)/14) if not self.wide else 1
        disk = self.sun*sky
        grain = np.asarray(rgb(a).convert('L'),F)
        fine = grain - np.asarray(Image.fromarray(grain.astype('uint8')).filter(ImageFilter.BoxBlur(2)),F)
        tint(a,self.ember*sky,(13,4,-4))
        for i,col in enumerate((237,79,42)):
            a[...,i] += (col+fine*1.4+(self.Y-262)*.018-a[...,i])*disk*.97
        tint(a,self.outline*sky,(25,-19,-24))
        frame = rgb(a)
        layer = Image.new('RGBA',(self.w*2,self.h*2))
        pen = ImageDraw.Draw(layer)
        for x0,y0,phase,reach,arc,r in self.drops:
            p = (phase+t*3/tau)%1
            m = sin(p*tau*.5)
            u = (x0+reach*p-self.left)*2/self.scale
            v = (y0-arc*4*p*(1-p)+p*p*184-self.top)*2/self.scale
            rr = r*2/self.scale*(.5+.5*m)
            pen.ellipse((u-rr,v-rr,u+rr,v+1.18*rr),fill=(255,247,211,round(238*m**.7)))
        if self.wide:
            for i in range(5):
                u = 1380+i*62+43*sin(t+i*.26)
                v = 151+i*9+28*cos(t+i*.43)-54*(i%2)
                s = 8-i*.6
                rise = s*(.64+.57*sin(5*t+i*.28))
                pen.line([(u-2*s,v-rise),(u-s,v-rise*.84),(u,v),(u+s,v-rise),(u+2*s,v-rise-2)],
                         fill=(19,48,64,224),width=3)
        frame.paste(layer.resize(self.size,Image.Resampling.LANCZOS),(0,0),layer.getchannel('A').resize(self.size, Image.Resampling.LANCZOS))
        return frame


class Aurora(View):
    def __init__(self, wide):
        if wide:
            super().__init__(wide, 'lagoon', 1536, 20, 427, 1496, step=6)
            horizon = [(0,741),(201,772),(370,779),(544,800),(611,812),(906,812),
                       (1210,792),(1333,794),(1502,735),(1540,736)]
            self.shallows = smooth((self.y-862)/72)
        else:
            super().__init__(wide, 'fjord', 1066, 8, 324, 1050, step=6)
            horizon = [(0,1066),(69,1085),(97,1074),(163,1118),(274,1076),(291,1090),
                       (323,1042),(348,1038),(422,974),(444,959),(469,969),(550,901),
                       (594,903),(626,974),(706,1003),(735,988),(801,1005),(864,1044),
                       (894,1059),(919,1103),(976,1081),(1056,1013)]
            self.shallows = smooth((self.y-1210)/60)*smooth((710-self.x)/170)
        self.sky = self.mask([(0,0)] + horizon + [(1600,0)], 3)
        self.gate = smooth((np.interp(self.x,*zip(*horizon)).astype(F)-self.y-18)/172)
        design_width = 1536 if wide else 1066
        self.gate *= smooth(self.x/133)*smooth((design_width-self.x)/133)
        a = np.asarray(self.paint,F)
        r,g,b = a.transpose(2,0,1)
        if wide:
            # Split the almost monochromatic green exposure into ice blue, teal and lilac.
            light = smooth((g-12)/200)
            a = np.stack([r*.62+g*.08+6, g*.86+r*.11+5,
                          b*.62+g*.57+35+light*23],-1)
        else:
            remap(a, [(0,2,5,16),(58,14,25,62),(95,34,63,108),
                      (160,114,156,196),(237,237,240,249),(255,255,255,255)])
        self.paint = rgb(a)
        skyonly = self.paint.filter(ImageFilter.GaussianBlur(2.8))
        frame = np.asarray(self.warp(),F)
        high = frame-np.asarray(self.warp(source=skyonly),F)
        self.stars = np.maximum(high-3,0)*self.sky[:,:,None]
        self.plain = skyonly
        self.sky_rgb = self.sky[:,:,None]
        self.water = smooth((self.Y-(854 if wide else 1210))/60)
        if not wide:
            self.water *= smooth((716-self.X)/152)
        self.u, self.v = (self.X-self.left)/self.scale/self.w, (self.Y-self.top)/self.scale/self.h
        self.tint = spot(self.u,self.v,.65,.04,.47,.48)*self.sky

    def frame(self,t):
        x,y = self.x,self.y
        wind = 2*t-x/189+y/311
        dx = (48*np.sin(wind)+19*np.sin(3*t+x/82-y/124)+13*np.cos(t+x/140))*self.gate
        dy = (31*np.cos(wind)+14*np.sin(x/82-3*t)+9*np.sin(4*t+x/61-y/118))*self.gate
        sky = np.asarray(self.warp(dx,dy,self.plain),F)
        dx = self.shallows*(4*np.cos(y/5-8*t)+1.8*np.sin(y/4+5*t+x/14))
        dy = self.shallows*2*np.sin(y/7-9*t+x/22)
        a = np.asarray(self.warp(dx,dy),F)
        a += self.sky_rgb*(sky-a)
        a += self.stars*(1.42+.14*sin(3*t))
        u,v = self.u,self.v
        # Folded field lines: a luminous lower rim and a fainter magenta upper curtain.
        q = u + (v-.55)*(.18-u*.34)+.037*np.sin(tau*(u*2+.19*v)-2*t)+.038*sin(t)
        bend = .058*np.sin(13*q-2*t)+.018*np.sin(27*q-3*t)
        height = (.57-.54*u if self.wide else .28+.05*np.sin(7*q+t)) + bend
        d = height-v
        beam = .54+.15*np.sin(78*q+2*t)+.07*np.cos(185*q+5*t)+.05*np.sin(321*q-3*t)
        intensity = (.76+.22*np.sin(14*u-t*3))*self.sky
        folds = np.exp(-np.abs(d)*6)*smooth(1+d*19)*intensity*beam
        tint(a,folds,(9,127,93))
        tint(a,self.tint*(.65+.26*cos(t))+(folds*smooth(d*7)),(64,2,69))
        # Low-amplitude water caustics and chromatic reflection of the sky.
        stripes = np.sin(self.Y/3.45-9*t+.6*np.sin(self.X*.035-3*t)+self.X*.009)
        tint(a, self.water*(.72+.22*np.sin(12*u-3*t)+.24*stripes), (6,18,30))
        return rgb(a)


def swallowtail(a, u, v, scale, angle, phase):
    """Draw two pairs of independently foreshortened, translucent veined wings."""
    r = int(1.8*scale)+3
    tile = Image.new('RGBA',(r*8,r*8))
    pen = ImageDraw.Draw(tile)
    for j in [-1,1]:
        opening = .6+.37*cos(phase+j*.43)
        def point(x,y):
            x *= j*opening
            return (4*(r+scale*(x*cos(angle)-y*sin(angle))),
                    4*(r+scale*(x*sin(angle)+y*cos(angle))))
        wing = [(.03,.0),(.24,-.31),(.66,-.63),(.94,-.68),(.99,-.59),
                (.94,-.22),(.8,-.04),(.64,.06),(.72,.19),(.69,.31),
                (.55,.45),(.57,.69),(.41,.48),(.29,.53),(.08,.42)]
        pen.polygon([point(x,y) for x,y in wing],fill=(255,246,183,232),outline=(245,176,71,232),width=2)
        for x,y in [(1,-.66),(.82,-.08),(.61,.07),(.54,.45)]:
            pen.line([point(0,.02),point(.34,y*.3),point(x,y)],(240,177,79,192),width=1)
        pen.line([point(0,-.16),point(.13,-.39)],(255,255,232,255),width=2)
    pen.line([point(0,-.2),point(0,.43)],(199,145,66,255),width=3)
    x0,y0 = int(u)-r,int(v)-r
    if x0<0 or y0<0 or x0+2*r>a.shape[1] or y0+2*r>a.shape[0]:
        return
    tile = tile.resize((2*r,2*r), Image.Resampling.LANCZOS)
    lights = np.asarray(tile.getchannel('A').filter(ImageFilter.GaussianBlur(r/4)),F)
    patch = a[y0:y0+2*r,x0:x0+2*r]
    tint(patch,lights,(1,.72,.11))
    leaf = np.asarray(tile,F)
    patch += (leaf[:,:,:3]-patch)*leaf[:,:,3:]/255


class Grove(View):
    def __init__(self, wide):
        if wide:
            super().__init__(wide, 'rill', 1200, 12, 609, 1176, step=6)
            river = [(764,799),(853,789),(809,822),(954,856),(1159,871),(1082,925),
                     (1011,957),(996,1012),(947,1037),(968,1061),(431,1061),
                     (532,1041),(658,988),(772,955),(803,925),(760,896),(861,889),(848,849),(780,847)]
            self.river = self.mask(river,4)
            self.river *= 1-self.mask([(779,803),(938,799),(943,821),(777,825)],3)
            self.current = smooth((self.y-810)/158)
            self.vx = 21*np.sin((self.y-753)*.016)-14*self.current
            self.vy = 7+10*self.current
            self.vx *= 1+.28*np.sin(self.x/11+self.y/8)
            self.vy *= 1+.26*np.cos(self.x/6-self.y/10)
            src = np.asarray(self.paint,F)
            remap(src, [(0,2,10,16),(34,6,36,39),(82,45,100,83),
                        (159,133,174,141),(206,217,222,178),(255,255,248,222)])
            self.sun = .638,-.34
        else:
            super().__init__(wide, 'green', 1600, 423, 14, 1024)
            src = np.asarray(self.paint,F)
            remap(src, [(0,1,8,16),(51,3,38,28),(80,17,89,66),
                        (119,76,144,104),(173,169,198,135),(255,255,253,217)])
            self.sun = .81,.26
        self.paint = rgb(src)
        self.foliage = smooth((self.y-355)/420) if not wide else smooth((795-self.y)/114)
        light = np.asarray(self.warp().convert('L'),F)/255
        self.occ = .23+.77*smooth((light-.03)/.44)
        u = (self.X-self.left)/self.scale/self.w
        v = (self.Y-self.top)/self.scale/self.h
        sx,sy = self.sun
        self.radius = np.hypot(u-sx,(v-sy)*self.h/self.w)
        self.rays = np.arctan2(sx-u,(v-sy)*self.h/self.w)
        self.strength = smooth((.79-self.radius)/.62)*smooth((v-sy+.095)/.21)*self.occ
        self.glow = np.exp(-self.radius*5)
        self.lens = 1-.32*sat((u-.5)**2*2.5+(v-.4)**2*2.6)
        self.xx,self.yy = u,v
        rng = np.random.default_rng(3577)
        self.sparks = [(rng.uniform(.015,.985),rng.uniform(.14,.87),rng.uniform(.7,2.8),
                        rng.random()*tau,rng.uniform(10,39)) for _ in range(44 if wide else 35)]

    def frame(self,t):
        x,y = self.x,self.y
        move = np.sin(x/57+y/91-2*t)+np.cos(y/42-x/60-t)*.35
        dx = self.foliage*(move*2.6+1.3*np.sin(x/17+3*t+y/32))
        dy = self.foliage*np.cos(x/28+y/47-3*t)*1.85
        a = np.asarray(self.warp(dx,dy),F)
        if self.wide:
            # Crossfade two half-period-staggered samples as the water flows downstream.
            a *= 1-self.river[:,:,None]
            for k in (0,.5):
                p = (t*8/tau+k)%1
                w = self.river*sin(p*tau*.5)**2
                current = np.asarray(self.warp((.5-p)*self.vx,(.5-p)*self.vy),F)
                a += w[:,:,None]*current
            tint(a,self.river*np.sin(self.Y/3+self.X/14-t*11),(11,13,16))
        a *= self.lens[:,:,None]
        theta = self.rays+.056*sin(t)+.013*sin(3*t)
        shafts = (.5+.25*np.sin(18*theta-t)+.16*np.sin(48*theta+2*t)+.09*np.cos(129*theta))**2
        haze = .6+.18*np.sin(19*self.xx+3*self.yy-2*t)+.18*np.cos(11*self.yy+3*self.xx+t)
        tint(a,self.strength*shafts,(121,101,43))
        tint(a,self.glow*(.74+.22*sin(2*t))+(self.occ*.18)*haze,(130,91,33))
        tint(a,haze*spot(self.xx,self.yy,.45,.63,.6,.19)*self.occ,(9,31,18))
        # Floating pollen is drawn in a small local kernel with a luminous falloff.
        for u,v,s,p,reach in self.sparks:
            x0 = u*self.w+reach*cos(t+p)+5*sin(3*t+p)
            y0 = v*self.h+.65*reach*sin(t+p)+6*cos(2*t-p)
            amp = (.5+.5*sin(2*t+p))**2*(.46+.26*cos(3*t-p))
            x1,y1 = max(int(x0)-18,0),max(int(y0)-18,0)
            x2,y2 = min(int(x0)+19,self.w),min(int(y0)+19,self.h)
            if x2<=x1 or y2<=y1:
                continue
            r2 = ((np.arange(x1,x2,dtype=F)-x0)**2+(np.arange(y1,y2,dtype=F)[:,None]-y0)**2)/s**2
            tint(a[y1:y2,x1:x2],amp*(np.exp(-r2*1.7)+.21*np.exp(-r2*.08)),(362,309,82))
        stars = [(.31,.55,14,.1),(.37,.42,8,1.1),(.18,.67,7,2.3)] if self.wide else [(.30,.54,21,.3),(.20,.44,12,1.9)]
        for u,v,s,p in stars:
            xx = u*self.w+48*sin(t+p)+11*sin(3*t-p)
            yy = v*self.h+26*cos(2*t+p)+5*sin(5*t+p)
            swallowtail(a,xx,yy,s,.48*cos(t+p)+.28*sin(3*t+p),t*22+p)
        return rgb(a)


def render(view, name, crf, out=OUT):
    start = time.monotonic()
    out.mkdir(parents=True,exist_ok=True)
    path = out/(name+'.mp4')
    with av.open(str(path), 'w', options={'movflags': '+faststart'}) as video:
        stream = video.add_stream('libx264', rate=24)
        stream.width,stream.height = view.size
        stream.pix_fmt = 'yuv420p'
        stream.codec_context.thread_count = 3
        stream.options = {'preset':'medium','crf':str(crf),'g':'48','sc_threshold':'0'}
        for i in range(N):
            image = view.frame(i*tau/N)
            if i == 0:
                image.save(path.with_suffix('.jpg'),quality=96,subsampling=0,optimize=True)
            frame = av.VideoFrame.from_image(image)
            frame.pts = i
            for pkt in stream.encode(frame):
                video.mux(pkt)
        for pkt in stream.encode():
            video.mux(pkt)
    print(f'{name}: {path.stat().st_size/1e6:.2f} MB, {time.monotonic()-start:.1f}s', flush=True)


def check(name, size, out=OUT):
    path = out/(name+'.mp4')
    data = path.read_bytes()
    assert 0 < data.index(b'moov') < data.index(b'mdat')
    with av.open(str(path)) as video:
        assert len(video.streams)==1
        s = video.streams.video[0]
        assert (s.width,s.height)==size and s.codec_context.name=='h264'
        assert s.pix_fmt=='yuv420p' and s.average_rate==24 and s.frames==192
        assert s.duration*s.time_base==8
        frames,keys,deltas = 0,[],[]
        for frame in video.decode(s):
            assert frame.pts*frame.time_base*24==frames
            if frame.key_frame:
                keys.append(frames)
            plane = frame.to_ndarray(format='gray').astype(F)
            if not frames:
                first = plane
            else:
                deltas.append(abs(plane-prev).mean())
            prev = plane
            frames += 1
        seam = abs(prev-first).mean()
        assert keys==[0,48,96,144] and frames==192
        assert .1<np.mean(deltas) and seam<max(deltas)*1.5
    with Image.open(path.with_suffix('.jpg')) as cover:
        assert cover.size==size and cover.format=='JPEG'
        cover.verify()
    print(f'{name}: {len(data)/1e6:.2f} MB; luma delta avg={np.mean(deltas):.2f}, max={max(deltas):.2f}, seam={seam:.2f}')


if __name__=='__main__':
    scenes = {'wave':(Wave,18), 'cypress':(Night,18), 'grove':(Grove,18), 'aurora':(Aurora,16)}
    inputs = {'wave':['wave'], 'cypress':['night'], 'grove':['green','rill'], 'aurora':['fjord','lagoon']}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', choices=['preview','render','check'], default='preview')
    parser.add_argument('themes', nargs='*', metavar='THEME', help=', '.join(scenes))
    args = parser.parse_args()
    action = args.action
    themes = args.themes or ['wave','cypress']
    for tag in themes:
        if tag not in inputs:
            parser.error(f'Unknown theme: {tag}')
        if action != 'check':
            for key in inputs[tag]:
                if not (ART/f'{key}.jpg').is_file():
                    parser.error(f'Missing .art/museum/{key}.jpg; see docs/ARTWORK.md')
    for tag in themes:
        out = ROOT/'.art/local' if tag in ('grove','aurora') else OUT
        factory,quality = scenes[tag]
        for wide,suffix,size in [(False,'-square',(480,480)),(True,'-tall',(960,360))]:
            name = tag+suffix
            if action=='check':
                check(name,size,out)
            elif action=='render':
                render(factory(wide),name,{'wave-tall':20,'cypress-tall':22,'grove-tall':19}.get(name,quality),out)
            elif action=='preview':
                scene = factory(wide)
                for number in (0,51,93,147):
                    scene.frame(tau*number/N).save(ART/f'{name}-{number}.png')
            else:
                raise ValueError(action)
