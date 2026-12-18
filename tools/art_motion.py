# SPDX-License-Identifier: MIT
"""ScreenDash moving prints. Offline only; requires numpy, Pillow and PyAV.

    python -B tools/art_motion.py --preview .art/motion
    python -B tools/art_motion.py              # all three pairs
    python -B tools/art_motion.py --theme silk --panel tall

All textures, silhouettes and motion are made from seeded geometry here. The
parameter t is radians around a closed trajectory; never encode its last sample.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'src' / 'web' / 'collection'
SIZES = {'square': (480, 480), 'tall': (960, 360)}
FPS, SECONDS = 24, 8
TAU = math.tau
sin, cos, exp, sqrt = np.sin, np.cos, np.exp, np.sqrt


def vec(*a):
    return np.asarray(a, np.float32)


def sat(x):
    return np.clip(x, 0, 1)


def smooth(x):
    x = sat(x)
    return x * x * (3 - 2 * x)


def color(a, c):
    return a[..., None] * vec(*c)


def mix(a, b, m):
    return a + (b - a) * m


def rgb(a):
    return Image.fromarray(np.clip(a, 0, 255).astype('uint8'))


def blur(a, r):
    return np.asarray(a.filter(ImageFilter.GaussianBlur(r)), dtype='f')


def ramp(x, stops):
    v, c = zip(*stops)
    return np.stack([np.interp(x, v, ys).astype('f') for ys in zip(*c)], axis=-1)


def field(w, h, cell_w, cell_h, rng):
    size = max(2, round(h / cell_h)), max(2, round(w / cell_w))
    small = Image.fromarray(rng.standard_normal(size, dtype='f'))
    return np.array(small.resize((w, h), Image.Resampling.BICUBIC))


def coords(w, h):
    y, x = np.indices((h, w), dtype='f')
    return x + .5, y + .5


def periodic_noise(rng, a, b, w, h):
    """Map a toroidal grid to a curved surface for a seamless texture."""
    g = rng.standard_normal((h, w), dtype='f')
    u = a * w
    v = b * h
    i, j = np.floor(u).astype('i'), np.floor(v).astype('i')
    tx, ty = smooth(u - i.astype('f')), smooth(v - j.astype('f'))
    return mix(mix(g[j % h, i % w], g[j % h, (i + 1) % w], tx),
               mix(g[(j + 1) % h, i % w], g[(j + 1) % h, (i + 1) % w], tx), ty)


def spark(a, x, y, r, tint):
    x0, y0 = int(x), int(y)
    m = int(r * 9 + 2)
    h, w = a.shape[:2]
    xx, yy = slice(max(0, x0 - m), min(w, x0 + m)), slice(max(0, y0 - m), min(h, y0 + m))
    if x0 + m < 0 or y0 + m < 0 or x0 - m >= w or y0 - m >= h:
        return
    yp, xp = np.mgrid[yy, xx].astype('f')
    dx, dy = abs(xp - x) / r, abs(yp - y) / r
    a[yy, xx] += color(exp(-dx*dx - dy*dy) + .27 * exp(-.54*(dx+dy)-5*dx*dy), tint)


def cosmos(w, h, rng):
    x, y = coords(w, h)
    noise = sum(field(w, h, 110/2**k, 65/2**k, rng) * .75**k for k in range(7))
    distance = abs(y + x * .52 - w * .41 - 19 * noise) / h
    a = vec(1.5, 2, 6) + color(exp(-distance*4.6) * (.4 + abs(noise)**1.45 * .2), (22, 41, 65))
    a += color(exp(-distance*2.8) * sat(noise * .23 + .3), (39, 28, 43))
    for _ in range(w*h//160):
        radius = rng.uniform(.27, .8)
        spark(a, rng.uniform(0, w), rng.uniform(0, h), radius, vec(197, 213, 255) * rng.uniform(.17, 1.1))
    return a


def moon(a, cx, cy, radius, seed, angle):
    rng = np.random.default_rng(seed)
    h, w = a.shape[:2]
    x, y = coords(w, h)
    x, y = (x - cx) / radius, (y - cy) / radius
    r = np.hypot(x, y)
    z = sqrt(sat(1 - r*r))
    diffuse = sat((x*math.cos(angle) + y*math.sin(angle)) * .64 - z*.77)
    rim = exp(-abs(r-1)*36)
    u = np.arctan2(x, z) / TAU
    v = np.arcsin(np.clip(.86*y-.51*x, -1, 1)) / TAU
    noise = sum(periodic_noise(rng, u, v, 7*2**k, 26*2**k)*.62**k for k in range(5))
    stone = vec(2, 3, 8) + color((diffuse*1.7)**1.32 * (1 + noise * .27), (217, 146, 86))
    stone += color(rim * (.24 + diffuse*2), (154, 210, 255))
    a[:] = mix(a, stone, sat((1-r)*radius+.5)[..., None])
    a += color(exp(-abs(r-1)*8) * (.1 + diffuse), (94, 77, 72))


class Disk:
    """A sheared polar FBM map. Two oppositely lensed views share the texture."""
    def __init__(self, radius, angle, weight):
        self.mask = weight > .002
        d = radius[self.mask]
        self.weight = weight[self.mask]
        self.shape = weight.shape
        self.texture = []
        rng = np.random.default_rng(392)
        # Integral scroll speeds close the orbit exactly, without stopping.
        for i, speed in enumerate((1, 2, 3)):
            y = np.arange(1024, dtype='f')[:, None] / 1024
            x = np.arange(512, dtype='f')[None, :] / 512
            data = sum(periodic_noise(rng, x, y, 5*2**k, 32*2**k)*.62**k for k in range(5))
            u = ((angle[self.mask] / TAU - .38*np.log(d+.2)) % 1) * 512
            v = np.clip((d - 1.1) * 170, 0, 1022)
            factor = (1 - sat(abs((2.8 - d*1.21) - i))) if i == 1 else (
                sat(d*1.21 - 1.8) if i == 0 else sat(1.8 - d*1.21))
            self.texture.append((data, u, v.astype('i'), factor, speed))

    def light(self, t):
        result = np.zeros(self.shape, dtype='f')
        density = 0
        for data, u, v, factor, speed in self.texture:
            a = u + (speed*t/TAU % 1) * 512
            x = a.astype('i')
            density += factor * mix(data[v, x % 512], data[v, (x+1) % 512], a - x.astype('f'))
        result[self.mask] = self.weight * exp(density*.45)
        return result


def horizon(w, h):
    rng = np.random.default_rng(762)
    wide = w > h
    sky = cosmos(w, h, rng)
    x, y = coords(w, h)
    scale = h * (.287 if wide else .298)
    x = (x - w*(.606 if wide else .495)) / scale
    y = (y - h*(.458 if wide else .483)) / scale
    tilt = .162 if wide else .285
    x, y = x*math.cos(tilt)-y*math.sin(tilt), y*math.cos(tilt)+x*math.sin(tilt)
    d = np.hypot(x, y)
    angle = np.arctan2(y, x)
    alt = abs(y) / (d+.001)
    k = np.where(y < 0, 6.6, 14.5).astype('f')
    r = 1 + np.maximum(d-1, 0) * (1 + k * alt**1.85)
    shadow = smooth((d-.965)*36)
    sky *= shadow[..., None]
    # A slightly asymmetric Doppler boost plus two relativistic ghost rings.
    hot = 1 - .51 * x / np.maximum(1, d)
    rim = (.84*exp(-abs(d-1)*137) + .25*exp(-abs(d-1)*29) + .55*exp(-abs(d-1.027)*195)) * hot
    energy = smooth((r-1.21)*8) * exp(-abs(r-1.33)*.85) * hot
    energy *= (.71 + .67*smooth(.5-y*4)) * (.48+.52*alt)
    energy *= .95+.095*sin(90*r)+.054*sin(172*r)
    arc = Disk(r, angle, energy)
    # The near side crosses the shadow. Its center lies just below the equator.
    ay = y - .035
    rf = sqrt(x*x + (ay / .141)**2)
    wisp = smooth((rf-1.04)*5) * exp(-abs(rf-1.19)*.73) * (1 - .48*x/np.maximum(1, rf))
    wisp *= smooth(ay*10+.5) * (1.55 + .17*sin(64*rf) + .1*sin(147*rf))
    front = Disk(rf, np.arctan2(ay/.141, x), wisp)
    jet = exp(-abs(y-.211)*20 - abs(x+.5)*.51)
    air = exp(-abs(d-1)*3.4) * (.15+.11*hot) + .11*jet
    sky += color(exp(-abs(y-.198)*90 - abs(x+.6)*.33), (120, 76, 47))
    sky += color(exp(-abs(y-.198)*18 - abs(x+.6)*.55), (92, 53, 31))
    if wide:
        foreground = np.zeros_like(sky)
        moon(foreground, 131, 350, 98, 42, -.96)
        px, py = coords(w, h)
        mask = sat(np.hypot(px-131, py-350)-97.5)[...,None]
        moon(sky, 345, 95, 15, 194, .35)
    else:
        moon(sky, 411, 402, 18, 42, -2.21)
    stars = [(rng.uniform(0,w), rng.uniform(0,h), rng.random()*TAU) for _ in range(39)]

    def frame(t):
        linear = rim + .72 * arc.light(t) + .8 * front.light(t)
        # Filmic rolloff from copper shadows to a white-hot center.
        light = 255 * (1-exp(-color(linear, (2.6, 1.03, .44))))
        light += color(linear**1.4, (0, 9, 18))
        image = rgb(light)
        out = sky + light + blur(image, 4)*.2 + blur(image, 19)*.32 + color(air, (128, 61, 37))
        for sx, sy, p in stars:
            if d[int(sy), int(sx)] > 1.55:
                spark(out, sx, sy, .98, vec(131, 186, 246)*(.58 + .52*math.cos(p+t)))
        if wide:
            out = out*mask + foreground
        return rgb(out)
    return frame


def silk(w, h):
    """Project luminous threads. Folds collect light along their silhouettes."""
    rng = np.random.default_rng(530)
    wide = w > h
    px, py = coords(w, h)
    if wide:
        phase = np.arange(w, dtype='f')[None, :] * (TAU / w)
        angle = px * TAU / w + 1.22 * py / h
    else:
        phase = np.arange(1420, dtype='f')[None, :] * (TAU / 1420)
        angle = np.arctan2(py-h/2, px-w/2)
    # Backlight, bright candy, and shadow are colored separately.
    gradient = [(0, (3, 227, 182)), (.18, (10, 87, 255)), (.36, (104, 26, 253)),
                (.5, (253, 25, 140)), (.62, (255, 115, 54)), (.75, (147, 49, 236)),
                (.88, (27, 121, 237)), (1, (3, 227, 182))]
    count = 782
    s = np.linspace(-1, 1, count, dtype='f')[:, None]
    spun = (.42 + .58*rng.random((count, 1), dtype='f')) * (1 + rng.exponential(.42, (count, 1)).astype('f')**3)
    spun[::36] += 2
    spun *= .48 + .52*cos(6*s+1)**2
    spun *= (1 - .86*s**4)
    haze = field(w, h, 72, 41, rng)
    dust = [(rng.uniform(0,w), rng.uniform(0,h), rng.random()*TAU, rng.uniform(.35, 1.4)) for _ in range(185)]

    def project(x, y, luminosity):
        y = np.clip(y, -2, h+1) + 3
        j = y.astype('i')
        dy = y - j.astype('f')
        if wide:
            index = j*w + np.arange(w, dtype='i')
            weighted = ((index, luminosity),)
        else:
            luminosity = luminosity * ((x >= 0) & (x < w-1))
            x = np.clip(x, 0, w-2)
            i = x.astype('i')
            dx = x - i.astype('f')
            index = j*w + i
            weighted = ((index, luminosity*(1-dx)), (index+1, luminosity*dx))
        pixels = np.zeros((h+6)*w, dtype='f')
        for base, power in weighted:
            for off, coeff in ((0,1-dy),(w,dy)):
                pixels += np.bincount((base+off).ravel(), (power*coeff).ravel(), minlength=pixels.size)
        return pixels.reshape((-1,w))[3:-3]

    def frame(t):
        raw = np.zeros((h,w,3), dtype='f')
        for layer in range(2):
            a = phase + layer*2.32
            offset = t + layer*2.55
            if wide:
                # Far and near ribbons follow distinct paths through the same wind.
                mid = (.495 + .199*sin(a+offset+.45) + .058*sin(2*a-offset-.2))
                fold = (.203*cos(1.5*a-offset+1.33)*s + .116*sin(2.5*s+a*2+t+.23)
                        + .048*cos(4*s+3*a-offset) + .04*sin(s*8+2*a+t))
                y = h*(mid + fold)
                x = None
            else:
                mid = .308 + .044*sin(3*a+offset) + .026*cos(5*a-offset)
                fold = (.109*cos(2*a-offset+1.44)*s + .055*sin(2.5*s+3*a+offset)
                        + .031*cos(4*s+a+offset) + .015*sin(s*8+2*a-t))
                r = h * (mid + fold)
                x = w/2 + r*cos(a)
                y = h/2 + r*sin(a)
            brightness = (.51 + .49*cos(a*2+s*1.53-offset-.75)**2)*spun
            glow = project(x, y, brightness) * (.074 if wide else .035)
            tone = ramp(((angle + .27*sin(t) - 1.26*layer + (.39 if wide else 2.1))/TAU) % 1, gradient)
            raw += glow[...,None] * tone * (1 if layer == 0 else .48)
        # Soft scatter on black velvet, with a nearly white iridescent highlight.
        bloom = rgb(raw)
        scattered = blur(bloom, 3)*.48 + blur(bloom, 20)*.81
        out = raw + scattered + vec(3, 4, 13) + color(haze, (1.3, 1.2, 1.7))
        out = 268*(1-exp(-out/228))
        for sx, sy, p, radius in dust:
            spark(out, sx+9*math.sin(p+t), sy+13*math.cos(p+t), radius,
                  vec(132, 178, 229)*(.51+.47*math.sin(4*p+t)))
        return rgb(out)
    return frame


class Print:
    """Pine and architecture cut from overlapping blocks of flat ink."""
    def __init__(self, image, seed):
        self.draw = ImageDraw.Draw(image)
        self.rng = np.random.default_rng(seed)

    def pine(self, x, y, r, ink):
        rng = self.rng
        def branch(x, y, a, length, depth):
            dx, dy = length*math.cos(a), length*math.sin(a)
            bend = rng.uniform(-.18, .18)
            u, v = x+dx, y+dy
            self.draw.line([(x, y), (x+.52*dx+dy*bend, y+.52*dy-dx*bend), (u, v)],
                           fill=ink, width=max(1, int(.122*length)), joint='curve')
            if depth:
                for angle in (-.82, .1, .91):
                    branch(u, v, a*.65-.55+angle+rng.uniform(-.31,.31),
                           length*rng.uniform(.5,.81), depth-1)
            else:
                for _ in range(21):
                    cx = u + rng.normal(0,.77)*length
                    cy = v + rng.normal(0,.24)*length
                    d = rng.uniform(.1,.63)*length
                    self.draw.ellipse((cx-d, cy-d*.47, cx+d, cy+d*.47), fill=ink)
        branch(x, y, -1.54+rng.uniform(-.4,.4), r*.41, 3)

    def torii(self, x, y, size):
        c = size/100
        black, red, side, gold = '#130e23', '#be211c', '#5c1523', '#ff8637'
        def poly(points, fill):
            self.draw.polygon([(x+c*u,y+c*v) for u, v in points], fill)
        for sign in (-1, 1):
            def post(points, fill):
                poly([(sign*u,v) for u,v in points], fill)
            post([(25,-70),(32,-70),(37,0),(28,0)], black)
            post([(25.5,-69),(31,-69),(35,-14),(28,-14)], side)
            post([(25.5,-69),(29,-69),(33,-14),(28,-14)], red)
            post([(25.4,-69),(26.1,-69),(28.5,-14),(27.7,-14)], gold)
            post([(27,-16),(37,-16),(37,-13),(27,-13)], black)
            post([(27,0),(27,-4),(39,-4),(39,0)], black)
            post([(23,-65),(34,-65),(34,-62),(23,-62)], black)
            post([(36,-55),(40,-56),(39,-51),(35,-51)], side)
        poly([(-40,-56),(40,-56),(40,-51),(-40,-51)], side)
        poly([(-40,-56),(40,-56),(40,-53),(-40,-53)], red)
        poly([(-44,-70),(44,-70),(41,-65),(-41,-65)], red)
        poly([(-44,-70),(44,-70),(43,-68),(-43,-68)], side)
        poly([(-3,-67),(3,-67),(3,-54),(-3,-54)], side)
        poly([(-4,-65),(4,-65),(4,-56),(-4,-56)], black)
        poly([(-3,-64),(3,-64),(3,-57),(-3,-57)], '#491c1b')
        roof = [(i, -71-6*(i/50)**6) for i in range(-50,51)]
        poly(roof + [(47,-71),(37,-68),(-37,-68),(-47,-71)], black)
        self.draw.line([(x+c*u, y+c*(v-.3)) for u,v in roof], fill=gold, width=max(1,int(c*.4)))
        rope = [(i, -44-5*(i/27)**2) for i in range(-27,28)]
        self.draw.line([(x+c*u, y+c*v) for u,v in rope], fill=side, width=max(1,int(c*.66)))
        for u,v in rope[7::8]:
            poly([(u-1,v),(u+1,v),(u,v+2),(u+1,v+3),(u-1,v+6),(u-1.5,v+3)], '#fff2c1')

    def tower(self, x, y, r, ink):
        self.draw.line([(x,y), (x,y-r*1.36)], ink, width=3)
        for i in range(8):
            u = (.036-.002*i)*r
            v = y-(1.1+.023*i)*r
            self.draw.line([(x-u,v), (x+u,v)], ink, width=3)
        for i in range(5):
            a, b = (.36-i*.034)*r, y-r*.195*i
            self.draw.rectangle((x-.55*a,b-.115*r,x+.55*a,b+.008*r), ink)
            for j in range(-3,4):
                xx = x+.145*a*j
                self.draw.rectangle((xx,b-.09*r,xx+.045*a,b-.054*r), '#ffc261')
            roof = [(x+a*u/30, b-r*(.109+.118*(1-abs(u/30))**2+.037*(u/30)**8)) for u in range(-30,31)]
            self.draw.polygon(roof + [(x+.81*a,b-.1*r),(x+.53*a,b-.085*r),
                                      (x-.53*a,b-.085*r),(x-.81*a,b-.1*r)], ink)
            self.draw.line(roof, '#ff8855', width=1)


def vermilion(w, h):
    # Compose a double-resolution key plate before reflecting it into the sea.
    width, height = w*2, h*2
    wide = w > h
    rng = np.random.default_rng(8194)
    x, y = coords(width, height)
    u, v = x/width, y/height
    cx, cy = (.673,.318) if wide else (.504,.316)
    horizon_y = .642
    d = np.hypot((u-cx)*w/h, v-cy)
    sky = ramp(v, [(0,(108,30,62)),(.19,(225,57,50)),(.4,(255,120,59)),(.63,(255,211,129))])
    sky += color(exp(-3.7*d), (112, 53, 29))
    clouds = sum(field(width,height,280/2**k,42/2**k,rng)*.7**k for k in range(6))
    sky += color(smooth((clouds-.5)*1.2), (29,28,11)) - color(smooth((-clouds-.5)*1.2), (23,11,1))
    sun = .216 if wide else .218
    sky = mix(sky, vec(255,246,168) - color(v,(0,46,93)), sat((sun-d)*height)[...,None])
    wisps = smooth((field(width,height,160,6,rng) + .5*clouds-1.07)*3) * smooth((v-.27)*9)
    sky = mix(sky, vec(249,125,51), (wisps*.6)[...,None])
    # Snow lies on radial ridges; warm slopes catch the last light.
    pos, top = (.422,.149) if wide else (.091,.354)
    dx = (u-pos)*w/h
    dy = v-top
    ridge = top + .62*np.maximum(0, abs(dx)-.051)**.86 - .155*dx*dx
    ridge += (sum(field(width,1,100/2**k,1,rng)*.72**k for k in range(6))) * .003
    slope = dx / (.067+abs(dy))
    streaks = sum(periodic_noise(rng, slope*.16, v, 26*2**k, 4*2**k)*.66**k for k in range(4))
    snow = smooth((.122 + .017*streaks + .023*abs(slope) - dy)*280)*sat(1.4-abs(slope)*.23)
    facing = smooth((slope + .74*streaks + .12)*1.7)
    rock = mix(vec(47,47,91), vec(145,67,92), facing[...,None])
    ice = mix(vec(186,137,144), vec(255,204,131), facing[...,None])
    mountain = mix(rock, ice, snow[...,None])
    mountain = mix(mountain, vec(229,111,82), (.88*smooth(dy*2.37))[...,None])
    sky = mix(sky, mountain, sat((v-ridge)*height)[...,None])
    for layer, ink in enumerate(((170,78,91),(107,62,95),(65,49,84),(35,34,63))):
        far = abs((u-(.622 if wide else .52)))
        center = .542+.041*layer
        line = center - (.164+.066*layer)*far + .041*sin(14*u+1.76*layer)
        line += sum(field(width,1,172/2**k,1,rng)*.67**k for k in range(7))*.012
        band = vec(*ink) + color(smooth((v-line)*12), (50,26,18))
        sky = mix(sky,band,sat((v-line)*height)[...,None])
    image = rgb(sky)
    blocks = Print(image, 95)
    ink = '#15162c'
    def shore(cx, rx, cy, ry):
        xs = np.linspace(-1, 1, 150)
        ys = cy - ry*sqrt(sat(1-xs*xs)) + rng.normal(0,.003,len(xs))
        contour = [((cx+rx*xx)*width,yy*height) for xx,yy in zip(xs,ys)]
        blocks.draw.polygon(contour, ink)
        for _ in range(14):
            xx,yy = contour[rng.integers(0, len(xs))]
            blocks.pine(xx, yy+height*.014, rng.uniform(.033,.102)*height, ink)
        return contour
    if wide:
        shore(.071,.183,.643,.092)
        blocks.tower(.144*width,.558*height,.243*height,ink)
        blocks.pine(.052*width,.58*height,.301*height,ink)
        shore(.98,.134,.645,.048)
        blocks.pine(.971*width,.624*height,.173*height,ink)
    else:
        shore(.01,.23,.646,.047)
        shore(.97,.191,.645,.065)
        blocks.pine(.943*width,.62*height,.144*height,ink)
    backdrop = np.array(image.resize((w,h),Image.Resampling.LANCZOS),dtype='f')
    if wide:
        blocks.torii(.678*width,.665*height,.314*height)
    else:
        blocks.torii(.5*width,.683*height,.591*height)
    plate = np.array(image.resize((w,h),Image.Resampling.LANCZOS),dtype='f')
    line = round((.667 if wide else .684) * h)
    x, y = coords(w,h)
    gate = np.any(abs(plate-backdrop)>2,axis=-1)
    grain = rng.normal(0,3.3,(h,w)).astype('f') + field(w,h,3,2,rng)*1.5
    sea_y = round(h*horizon_y)
    a, b = coords(w,h-sea_y)
    z = b/(h-sea_y)
    base = ramp(z, [(0,(255,144,73)),(.29,(213,80,58)),(.69,(95,42,58)),(1,(26,24,47))])
    reflection = exp(-((a-cx*w)/((.068+.13*z)*h))**2)
    ripples = [field(w,h-sea_y,12,1.29,rng)+.64*field(w,h-sea_y,28,4,rng) for _ in range(4)]
    birds = [(-.053,.037,.66),(.023,-.008,.76),(.069,.018,1),(.118,.069,.7),(.149,.037,.53)]
    petals = [(rng.random(),rng.random(),rng.uniform(.35,1.28),rng.uniform(0,TAU)) for _ in range(21)]

    def frame(t):
        out = plate.copy()
        ripple = ripples[0]*math.sin(2*t)+ripples[1]*math.cos(2*t)
        ripple += .45*(ripples[2]*math.sin(3*t)+ripples[3]*math.cos(3*t))
        ripple += .5*sin(z**.7*89-3*t+sin(a/25))
        ref_x = a + (1.3+8*z)*ripple
        origin = line-sea_y
        ref_y = np.minimum(sea_y-.5, sea_y - b*1.74 + (1.8 + 10*z)*ripple)
        columns = np.clip(ref_x,0,w-1).astype('i')
        sample = backdrop[np.clip(ref_y,0,line-1).astype('i'),columns]
        gate_y = sea_y + origin - abs(b-origin)*1.74 + (1.8 + 10*z)*ripple
        gate_rows = np.clip(gate_y,0,line-1).astype('i')
        reflected = gate[gate_rows,columns] & (b>origin)
        sample = np.where(reflected[...,None],plate[gate_rows,columns],sample)
        sea = mix(sample,base,(.22+.49*z)[...,None])
        sea += color(ripple, (9,6,3)) + color(reflection*smooth(ripple+.19), (105,101,36))
        sea += color(reflection*smooth((ripple-1.2)*2), (62,71,62))
        out[sea_y:] = np.where(gate[sea_y:, :,None], plate[sea_y:], sea)
        out += color(grain,(1,.9,.7))
        art = rgb(out)
        flock = Image.new('RGBA',(width,height))
        draw = ImageDraw.Draw(flock)
        for index, (xx, yy, size) in enumerate(birds):
            u = ((t/TAU+.578)%1)*1.48 - .24
            bx = (u+xx)*width
            by = ((.207 if wide else .142) + yy + .021*math.sin(t+index*.61))*height
            r = size*height*.029
            flap = math.sin(6*t+index*1.52)
            for side in (-1,1):
                pts = [(0,0),(.32,-.26),(.68,-.37-.32*flap),(1,-.32-.53*flap),
                       (.61,-.22-.29*flap),(.32,-.11),(0,.13)]
                draw.polygon([(bx+side*r*dx,by+r*dy) for dx,dy in pts],fill='#29152b')
        for i, (ix, iy, depth, phase) in enumerate(petals):
            cx = ((ix+t/TAU)%1*1.1-.05)*width
            cy = (iy+.081*math.sin(t+phase)+.027*math.sin(3*t+phase))*height
            angle = 2*t+phase+.5*math.cos(3*t+phase)
            dx, dy = 8*depth*math.cos(angle),8*depth*math.sin(angle)
            spread = .36+.24*math.sin(4*t+phase)
            draw.polygon([(cx+dx,cy+dy),(cx+.2*dx-dy*spread,cy+.2*dy+dx*spread),
                          (cx-dx,cy-dy),(cx+.24*dx+dy*spread,cy+.24*dy-dx*spread)],
                         fill=('#ffb37b','#ff8a71','#ffd6a6')[i%3])
        flock = flock.resize((w,h),Image.Resampling.LANCZOS)
        art.paste(flock,(0,0),flock)
        return art
    return frame


THEMES = {'horizon': horizon, 'silk': silk, 'vermilion': vermilion}


def render(name, panel, preview=None):
    w, h = SIZES[panel]
    frame = THEMES[name](w, h)
    stem = f'{name}-{panel}'
    if preview:
        preview.mkdir(exist_ok=True, parents=True)
        frame(0).save(preview / (stem + '.png'))
        return
    OUTPUT.mkdir(exist_ok=True, parents=True)
    target = OUTPUT / (stem + '.mp4')
    with av.open(str(target), 'w', options={'movflags': '+faststart'}) as container:
        stream = container.add_stream('libx264', rate=FPS)
        stream.width, stream.height, stream.pix_fmt = w, h, 'yuv420p'
        stream.options = {'crf': '19' if name == 'silk' else '17', 'preset': 'slow', 'g': str(FPS * 2), 'threads': '4'}
        for n in range(FPS*SECONDS):
            image = frame(TAU*n/(FPS*SECONDS))
            if n == 0:
                image.save(target.with_suffix('.jpg'), quality=94, subsampling=0, optimize=True)
            video = av.VideoFrame.from_image(image)
            video.pts = n
            for packet in stream.encode(video):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    print(stem, target.stat().st_size, flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--theme', choices=THEMES)
    cli.add_argument('--panel', choices=SIZES)
    cli.add_argument('--preview', type=Path, help='save only the first frame to this folder')
    args = cli.parse_args()
    for theme in [args.theme] if args.theme else THEMES:
        for panel in [args.panel] if args.panel else SIZES:
            render(theme, panel, args.preview)
