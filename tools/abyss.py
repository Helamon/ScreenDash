# SPDX-License-Identifier: MIT
r"""潮汐之下 / Below the Tide. Offline procedural art for the two ScreenDash displays.

Run .\.venv\Scripts\python.exe -B tools/abyss.py --render to rebuild the JPEGs and MP4s.
Without --render only the posters are generated. No assets or network required.
The geometry is in units of bell radii. Each tissue emits its own light; the
projected sample density implements caustics on the folds and silhouette.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from time import perf_counter

import av
import numpy as np
from numpy import cos, exp, sin, pi, sqrt
from PIL import Image, ImageFilter

OUTPUT = Path(__file__).resolve().parents[1] / 'src' / 'web' / 'abyss'
FPS = 30
SECONDS = 8
TAU = 2 * pi


def samples(n):
    return (np.arange(n, dtype='f') + 0.5) / n


def blur(im, r):
    return im.filter(ImageFilter.GaussianBlur(r))


def rgb(x):
    return np.array(x, dtype='f')


def unit(x):
    return np.clip(x, 0, 1)


def image(a):
    return Image.fromarray(np.uint8(np.clip(a + 0.5, 0, 255)))


def tint(a, b, s):
    return rgb(a) + s[..., None] * (rgb(b) - rgb(a))


class Light:
    """Add linear radiance using bilinear splats in the visible region."""
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.a = np.zeros((h, w, 3), dtype='f')

    def emit(self, x, y, e, color):
        x, y = np.broadcast_arrays(x, y)
        energy = np.broadcast_to(e, x.shape)
        ok = (x >= 0) & (x < self.w - 1) & (y >= 0) & (y < self.h - 1) & (energy > .00001)
        if not ok.any():
            return
        x, y, e = x[ok], y[ok], energy[ok]
        c = rgb(color)
        if c.ndim > 1:
            c = np.broadcast_to(c, (*ok.shape, 3))[ok]
        ix, iy = x.astype(np.int32), y.astype(np.int32)
        fx, fy = x - ix.astype('f'), y - iy.astype('f')
        x0, y0 = ix.min(), iy.min()
        x1, y1 = ix.max() + 2, iy.max() + 2
        w, h = x1 - x0, y1 - y0
        p = ((iy - y0) * w + ix - x0)
        ix = np.concatenate((p, p+1, p+w, p+w+1))
        weights = np.concatenate(((1-fx)*(1-fy), fx*(1-fy), (1-fx)*fy, fx*fy))
        if c.ndim == 1:
            v = np.bincount(ix, weights * np.tile(e, 4), minlength=w*h).reshape(h, w)
            self.a[y0:y1, x0:x1] += v[..., None] * c
        else:
            for i in range(3):
                v = np.bincount(ix, weights * np.tile(e * c[:, i], 4), minlength=w*h)
                self.a[y0:y1, x0:x1, i] += v.reshape(h, w)


class Water:
    def __init__(self, w, h):
        self.w, self.h = w, h
        rng = np.random.default_rng(123 + w)
        X, Y = np.meshgrid(samples(w), samples(h))
        # Turbid water, cool absorption toward the depths, shafts of grazing light.
        a = X + (Y-.2)*.24*h/w - (.68 if w == 480 else .74)
        self.ray_x = a*w/h
        self.ray_y = Y
        self.base = (rgb([.004,.028,.069]) +
                     exp(-4*self.ray_x**2 - 3.8*Y)[...,None]*rgb([.01,.42,.44]) +
                     exp(-6*(X-.25)**2 - 5*(Y-.52)**2)[...,None]*rgb([.001,.067,.14]))
        self.base *= (.42 + .58*unit(1.45 - 4*(X-.5)**2-2*(Y-.46)**2))[...,None]
        cloud = np.zeros((h,w), 'f')
        for i in range(2,9):
            tex = rng.normal(size=(2**i, int(w/h*2**i))).astype('f')
            cloud += np.asarray(Image.fromarray(tex).resize((w,h),Image.Resampling.BICUBIC)) / (2**(.56*i))
        self.base *= (1 + .19*cloud[...,None])
        self.dust = []
        for n,radius,intensity in [(1600,.42,.62),(340,1.1,.88),(75,2.8,.57),(23,6.2,.44),(8,16,.18)]:
            p = rng.random((6,n,1), dtype=np.float32)
            d = int(math.ceil(radius*2))
            xx,yy = np.meshgrid(np.arange(-d,d+1,dtype='f'),np.arange(-d,d+1,dtype='f'))
            r = sqrt(xx.reshape(-1)**2 + yy.reshape(-1)**2)/(radius*(.64+.46*p[4]))
            # Out of focus plankton acquires a soft halo on the edge of its disc.
            shape = exp(-1.22*r**(2 if radius<2 else 4))
            if radius > 2:
                shape += .28*exp(-24*(r-.81)**2)
            self.dust.append((p,xx.reshape(-1),yy.reshape(-1),shape*intensity,radius))
        self.grain = rng.normal(size=(h,w,1)).astype('f')*.7

    def frame(self, t):
        x,y = self.ray_x, self.ray_y
        phase = x+.015*sin(3*x+t)+.003*sin(21*x-t)
        rays = (.42+.22*cos(28*phase+.24*sin(t))+.14*sin(62*phase-t)+.08*cos(114*phase)+.035*sin(211*phase))
        light = Light(self.w, self.h)
        light.a[:] = self.base*.64 + (rays*exp(-4*y-3*x*x))[...,None]*rgb([.05,.37,.29])
        for p,xx,yy,e,rad in self.dust:
            phase = TAU*p[2]
            u = p[0]*(self.w+80) - 40 + sin(phase+t)*(11+rad) + 3*sin(2*t+phase)
            v = p[1]*(self.h+80) - 40 + (rad+12)*cos(phase+t) + 3*sin(2*t+phase)
            bright = (.2+.8*p[3]**3)*(.78+.22*cos(3*t+TAU*p[5]))
            color = tint([.04,.44,1],[.48,1,.86],p[5])
            light.emit(u+xx,v+yy,e*bright,color)
        return light


class Medusa:
    def __init__(self, x, y, radius, angle, seed, opacity=1., defocus=0.):
        self.x, self.y, self.r, self.angle = x, y, radius, angle
        self.seed, self.opacity, self.defocus = seed, opacity, defocus
        self.q = max(.23, radius/130)

    def frame(self, canvas, t):
        self.rng = np.random.default_rng(self.seed)
        self.t = t = t+self.seed*1.73
        self.beat = 3*t + .3*sin(t)
        self.w = 1+.076*cos(self.beat)-.018*cos(2*self.beat)
        self.h = 1-.062*cos(self.beat)
        self.cx = self.x + self.r*(.102*sin(t)+.032*cos(2*t))
        self.cy = self.y + self.r*(.074*cos(t)+.065*sin(self.beat-.8))
        angle = self.angle+.082*sin(t+.2)+.021*cos(self.beat)
        self.ca, self.sa = cos(angle), sin(angle)
        self.tilt = .228+.056*sin(t-.6)
        self.depth = sqrt(1-self.tilt**2)
        self.light = Light(canvas.w,canvas.h)
        self.bell()
        self.veins()
        self.fringe()
        self.arms()
        self.stingers()
        if self.defocus:
            im = image(self.light.a*125)
            canvas.a += np.asarray(blur(im,self.defocus))*(self.opacity/125)
        else:
            canvas.a += self.light.a*self.opacity

    def emit(self, x, y, z, e, color):
        y = y*self.depth - z*self.tilt
        u = self.cx + self.r*(x*self.ca-y*self.sa)
        v = self.cy + self.r*(x*self.sa+y*self.ca)
        self.light.emit(u,v,e,color)

    def surface(self,u,p):
        # Fluted transparent umbrella. Phase at the hem lags the dome contraction.
        s = u*pi*.5
        v = p+.048*sin(3*p+1.8*u+self.t)+.1*sin(self.t)+.056*cos(5*u+p)
        ripple = sin(8*v+.28*sin(3*v))+ .45*cos(16*v+.4)+.23*sin(24*v+u*4)
        r = self.w * sin(s) * (1 + .011*ripple*u + .016*sin(3*v+u)*u)
        r *= 1-.09*u**7 + .043*u**4*sin(self.beat-1)
        y = -.89*self.h*cos(s)**1.14 + .02*sin(3*v)*u
        y += u**4*(.041*ripple+.03*sin(5*v+self.t)+.019*sin(2*v-self.beat))
        return r*cos(p), y, r*sin(p), v

    def bell(self):
        a,b = int(320*self.q),int(1750*self.q)
        u,p = samples(a)[:,None], TAU*samples(b)[None,:]
        x,y,z,v = self.surface(u,p)
        l = sin(u*pi*.5)
        caustic = (1-unit(abs(z/self.w*.97 + cos(u*pi*.5)*self.tilt)))**5
        # Iridescence and reflections roll around the moving outer surface.
        ref = unit(.5+.37*sin(5*y+z*3+.5*sin(self.t))+.15*cos(8*v+4*u))
        m = unit(.5+.28*x-.39*y+.2*z+.25*sin(v*3+u*5))
        etch = .45+.3*sin(58*v+4*sin(7*v+u*8)+5*sin(u*3)+2*sin(v*3))+.22*cos(110*v+15*sin(u*5+v))
        color = tint([.068,.16,1.04],[.06,1,.78],m)
        color *= (1+.55*etch[...,None]*u[...,None])
        striae = (.5+.5*cos(16*v+1.6*sin(3*v+u*4)))**6
        power = l * (.71+.63*ref+2.1*caustic) * self.r**2/(a*b)
        power *= .66+.55*striae+.24*etch+.16*cos(7*v+u*4)
        self.emit(x,y,z,power,color)
        self.emit(x*.969,y*.93+.007,z*.969,power*.28,[.13,.52,.97])
        # Delicate luminescent freckles suspended in the dome.
        n = int(3600*self.q**2)
        u,p = self.rng.uniform(.04,.98,(2,n)).astype('f')
        x,y,z,v = self.surface(u,p*TAU)
        e = self.rng.random(n,dtype='f')**5 * (1.7+.32*sin(40*u+self.beat))
        self.emit(x,y,z,e,[.62,1,1])

    def veins(self):
        n = 32
        p0 = (samples(n)[:,None]*TAU)
        u = samples(int(320*self.q))[None,:]
        p = p0 + .054*sin(self.t+2*u+p0) + .024*sin(9*u+3*p0)+.012*sin(17*u+p0)
        p += .004*sin(49*u+p0*5)+.002*sin(100*u+3*p0)
        x,y,z,v = self.surface(u,p)
        strength = (.2+.8*((np.arange(n)[:,None]%4)==0))*(.23+.77*u)
        e = strength * (.82+.38*cos(9*u-self.beat+3*p0)) * self.r/u.size
        self.emit(x,y,z,e,[.41,1,.92])
        for sign in [-1,1]:
            off = sign*(.01+.032*sin(4*u)**2+.016*sin(18*u+p0)+.004*sin(51*u+2*p0))
            x,y,z,v = self.surface(u,p+off)
            self.emit(x,y,z,e*.49,[.12,.78,1])
        # Inner luminous canals, shorter than the main umbrella.
        for k in range(4):
            s = samples(24)[:,None]*TAU
            u = samples(int(240*self.q))[None,:]
            phi = s+.12*sin(8*u+s*4+self.t)+.04*sin(19*u+5*s+k)+.03*k
            x,y,z,v = self.surface(u,phi)
            scale = .43+.086*k
            col = tint([1,.22,.032],[.41,.065,1],unit(u*1.6-.61))
            e = (.4+.6*cos(2*s+u)**4)*(.065+.78*sin(pi*u)**2)*self.r/u.size
            self.emit(scale*x,y*(.68+.03*k)+.035,scale*z,e,col)
        # A loose rosette of folded, coral-colored organs suspended within the cap.
        u = samples(19)[:,None]
        p = TAU*samples(int(1450*self.q))[None,:]
        phi = p + .12*cos(self.t)
        r = .17 + .115*cos(5*phi) + .074*u + .018*cos(35*phi+4*u)
        y = -.30 + .067*cos(5*phi)+.056*sin(3*p+self.beat)+.025*sin(20*p+6*u) + .06*u
        self.emit(r*cos(p),y,r*sin(p),self.r/p.size*.28,[1,.19,.025])

    def fringe(self):
        # Silk edge, with small folds propagating through several skirts.
        p = TAU*samples(int(2550*self.q))[None,:]
        u = samples(23)[:,None]
        x,y,z,v = self.surface(1.,p)
        f = v+.04*sin(p*3+2*self.t)
        fold = sin(23*f)+.53*cos(41*f)+.25*sin(78*f+u*3)
        r = 1+u*.023*fold - u*.036+.01*sin(u*4+p*12)
        dy = .082*u + u*(.014*fold+.014*cos(p*8)+.01*sin(44*f+u*7))
        e = self.r * TAU / p.size
        self.emit(r*x,y+dy,r*z,e*(.15+.35*cos(8*p)**4)/u.size,[.11,.83,1])
        for i in [0,5,18,22]:
            self.emit(r[i]*x,y+dy[i],r[i]*z,e*(.38+.38*sin(7*p+self.t)**2),[.28,1,.95])
        # Travelling bioluminescent sparks around the margin.
        p = TAU*samples(208)
        x,y,z,v = self.surface(1.,p)
        self.emit(x,y+.041,z,(.35+cos(p*13)**8*3)*self.q,[.62,1,.87])

    def drift(self, u):
        return (.204*u*sin(2.37*u-self.t+.6) + .10*u*sin(3*u+2*self.t)+.071*u*u*cos(self.t+.6))

    def arms(self):
        # Six oral arms unfurl into translucent, ruffled sheets of living tissue.
        for i in range(6):
            a,b = int(530*self.q),int(56*self.q)
            u = samples(a)[:,None]
            v = (samples(b)[None,:]-.5)*2
            theta = i*TAU/6 + .17*sin(self.t)
            length = [.98,1.63,1.31,1.71,1.43,1.16][i]
            p = theta+1.63*u+.44*sin(7*u+theta-self.t)
            r = (.15+.24*u+.065*sin(11*u+theta*3+self.t))
            w = (.129+.054*cos(13*u-self.t+theta))*(1-u**2)**.6
            y = -.22+u*length+.054*cos(theta+self.beat-u*5)
            wave = (u*24+1.1*sin(16*u+theta)+theta-2*self.t)
            roll = wave + .55*sin(wave*3+v)+.8*sin(v*4+u*6)
            fold = (sin(4*wave+v*4)+.46*cos(9*wave+v*8)+.21*sin(24*wave+v*21))
            y = y + w*(.34*fold*v*v+.31*cos(roll)*v)
            x = r*cos(p)+w*v*(cos(roll)+fold*.24) + self.drift(u*length)*.54
            z = r*sin(p)+w*v*(sin(roll)+fold*.24)
            e = length*self.r**2/(a*b)*w*(.85+.78*v**4)*(.2+sin(pi*u)**.55)
            color = tint([1,.08,.18],[.38,.075,1],unit(2.4*u-.18+.24*cos(roll)))
            color += (rgb([.06,.92,.86])-color)*unit(1.8*u-.65+.12*fold)[...,None]
            self.emit(x,y,z,e,color)
            for j in [0,-1]:
                self.emit(x[:,j],y[:,j],z[:,j],self.r/a*.41*(1-u[:,0]),color[:,j]*1.7)

    def stingers(self):
        n,m = 82,int(1050*self.q)
        p = TAU*samples(n)[:,None]
        k = samples(m)[None,:]
        a,b,c,d = self.rng.random((4,n,1),dtype='f')
        x,y,z,v = self.surface(1.,p)
        length = .36+3.06*a**1.38
        s = k*length
        curl = b*TAU + (6+5*d)*s - 2*self.t
        q = (.58+.42*exp(-s*2)+.036*sin(curl)*s)
        sway = self.drift(s)*.57 + s*(.14*cos(p*4)+.2*(c-.5))
        x = x*q + sway + (.069*sin(curl)+.016*sin(2*curl))*(1-exp(-3*s))
        y = y+s+.052*cos(curl)*(1-exp(-4*s))+.036*sin(4*s-self.beat)*s
        z = z*q+.071*sin(curl+3)*s
        color = tint([.05,.48,1],[.35,.98,.88],d)
        color = np.where(c[...,None]>.91,rgb([1,.18,.42]),color)
        e = (1-k)**.51*(.42+.44*b)*length*self.r/m*(.71+.29*cos(15*s+b*TAU+self.beat))
        self.emit(x,y,z,e,color)
        self.emit(x+.006*sin(26*s+4*b),y+.009*cos(23*s+4*b),z,e*.49,color)


def develop(scene):
    a = scene.a
    soft = image(197*unit(a*.54))
    light = np.asarray(blur(soft,2),dtype='f')*.003 + np.asarray(blur(soft,10),dtype='f')*.0037
    fog = blur(soft.resize((scene.w//4,scene.h//4),Image.Resampling.BOX),9)
    light += np.asarray(fog.resize((scene.w,scene.h), Image.Resampling.BILINEAR))*.0033
    # A gentle shoulder preserves color in bright folds, bloom bridges the fine filaments.
    return 255*(1-exp(-a-light))**1.15


class Ocean:
    def __init__(self, name):
        self.name = name
        if name == 'square':
            self.water = Water(480,480)
            self.cast = [Medusa(224,202,147,.24,4)]
        else:
            self.water = Water(960,360)
            self.cast = [Medusa(82,220,27,.5,6,.37,1.45), Medusa(231,84,21,.45,5,.29,1.64),
                         Medusa(864,250,41,.55,8,.63,.65), Medusa(810,67,16,.35,7,.21,1.87),
                         Medusa(302,168,56,.64,3,.83), Medusa(586,155,119,.87,4)]

    def frame(self, t):
        canvas = self.water.frame(t)
        for jelly in self.cast:
            jelly.frame(canvas,t)
        return image(develop(canvas)+self.water.grain)

    def save(self, folder, render):
        start = perf_counter()
        poster = self.frame(0.)
        poster.save(folder/f'tide-{self.name}.jpg', quality=95, subsampling=0)
        print(self.name,'poster:',round(perf_counter()-start,2),'s',flush=True)
        if not render:
            return
        with av.open(str(folder/f'tide-{self.name}.mp4'), 'w', options={'movflags':'+faststart'}) as out:
            st = out.add_stream('libx264',rate=FPS)
            st.width,st.height = poster.size
            st.pix_fmt = 'yuv420p'
            st.options = {'crf':'16','preset':'slow', 'threads':'3'}
            for i in range(FPS*SECONDS):
                im = self.frame(i*TAU/(FPS*SECONDS)) if i else poster
                for packet in st.encode(av.VideoFrame.from_image(im)):
                    out.mux(packet)
                if i%30 == 29:
                    print(self.name, i+1, round(perf_counter()-start,2), 's',flush=True)
            for packet in st.encode():
                out.mux(packet)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Procedurally render the paired Tide wallpapers')
    parser.add_argument('--render',action='store_true',help='also encode seamless 8 s H.264 loops')
    parser.add_argument('--canvas',choices=['square','tall'])
    parser.add_argument('--output',type=Path, default=OUTPUT)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    for name in [args.canvas] if args.canvas else ['square','tall']:
        Ocean(name).save(args.output,args.render)
