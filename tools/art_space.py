# SPDX-License-Identifier: MIT
"""Render the ScreenDash astronomy collection using numpy, Pillow and PyAV.

Place source photographs in .art/space (see docs/ARTWORK.md). Output: .art/local/.
Example: python -B tools/art_space.py orbit corona --preview 0 48 96
Omit --preview to render the complete loops. No runtime network dependencies.
"""
import argparse
from pathlib import Path
from math import pi, tau, cos, sin
import time
import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / '.art' / 'space'
OUT = ROOT / '.art/local'
F = np.float32
N = 192


def sat(x):
    return np.clip(x, 0, 1)


def smooth(t):
    t = sat(t)
    return t*t*(3-2*t)


def img(v):
    return Image.fromarray(np.clip(v, 0, 255).astype(np.uint8))


def rgb(*v):
    return np.array(v, F)


def col(m, *c):
    return m[..., None]*rgb(*c)


def load(name, size=None):
    with Image.open(ART/(name+'.jpg')) as im:
        if size:
            im = im.resize(size, Image.Resampling.LANCZOS)
        return np.asarray(im.convert('RGB'), F)


def sample(a, x, y):
    """Bilinear texture lookup, keeping edges clamped."""
    h, w = a.shape[:2]
    x = np.clip(x, 0, w-1.01).astype(F, copy=False)
    y = np.clip(y, 0, h-1.01).astype(F, copy=False)
    i, j = x.astype(np.int32), y.astype(np.int32)
    fx, fy = x-i.astype(F), y-j.astype(F)
    if a.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    lo = a[j, i]*(1-fx) + a[j, i+1]*fx
    hi = a[j+1, i]*(1-fx) + a[j+1, i+1]*fx
    return lo*(1-fy) + hi*fy


def field(w, h, size, seed, stretch=1, layers=6):
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), F)
    for _ in range(layers):
        a = rng.standard_normal((max(2, int(h/size)), max(2, int(w/size/stretch))), dtype=F)
        out += np.asarray(Image.fromarray(a).resize((w, h), Image.Resampling.BICUBIC)) * size**.73
        size /= 2
    return (out-out.mean()) / out.std()


def starfield(w, h, seed, density=1):
    rng = np.random.default_rng(seed)
    a = np.zeros((h, w, 3), F)
    for _ in range(int(w*h*density/230)):
        x, y = rng.integers(0, w), rng.integers(0, h)
        size = .3 + rng.random()**7 * .73
        r = int(8*size)+1
        ys, xs = slice(max(0, y-r), y+r+1), slice(max(0, x-r), x+r+1)
        yy, xx = np.mgrid[max(0, y-r):min(h, y+r+1), max(0, x-r):min(w, x+r+1)]
        d = ((xx-x)**2+(yy-y)**2)/size**2
        tint = rgb(1, .79, .54) if rng.random() < .18 else rgb(.49, .74, 1)
        a[ys, xs] += col(np.exp(-d*.75)+.16*np.exp(-d*.044), *tint)*size**2*218
    return a


def flare(x, y, length=190):
    return (np.exp(-np.abs(y)*.55-np.abs(x)/length)*.55 +
            3/(1+(x*x+y*y)*.009) + .22*np.exp(-(x*x+y*y)*.00012))


def grade(a, bloom=.23):
    if bloom:
        bright = img(np.maximum(0, a-140)*1.6)
        w, h = bright.size
        spread = bright.resize((w//4, h//4)).filter(ImageFilter.GaussianBlur(3.5))
        a = a + np.asarray(spread.resize((w, h)), F)*bloom
    return img(a)


def orbit(x, y, wide):
    h, w = x.shape
    bg = starfield(w, h, 17, .45 if wide else .85)
    if wide:
        cx, cy, radius, tilt = 566, 1188, 1100, -.45
    else:
        cx, cy, radius, tilt = 237, 242, 184, -.32
    dx, dy = (x-cx)/radius, (y-cy)/radius
    dist = np.sqrt(dx*dx+dy*dy)
    edge = (dist-1)*radius
    z = np.sqrt(sat(1-dist*dist))
    u = dx*cos(tilt)+dy*sin(tilt)
    v = dy*cos(tilt)-dx*sin(tilt)
    lat = -.54 if wide else .29
    lon_map = np.arctan2(u, z*cos(lat)+v*sin(lat))/tau + .5
    lat_map = .5+np.arcsin(np.clip(v*cos(lat)-z*sin(lat), -1, 1))/pi
    size = None if wide else (1580, 790)
    base = load('all_BlueMarble_ShadedRelief_Bathymetry', size)
    viirs = load('all_VIIRS_SNPP_CorrectedReflectance_TrueColor', size)
    nightlights = load('all_VIIRS_CityLights_2012', size)
    cloud = smooth((viirs[..., 2]-55)/195) * .78
    day = (base*rgb(.58, .82, 1.24)+rgb(2, 13, 26))*(1-cloud[..., None]) + col(cloud, 219, 236, 252)
    night = col(sat((nightlights[..., 0]-12)/150)**.7, 255, 164, 67)+day*rgb(.038, .09, .19)
    side = (sat(.68-.4*dy-.48*dx)**1.6)
    planet = sat(.5-edge)[..., None]
    scale = 1.6 if wide else .67
    air = (np.exp(-np.abs(edge)/(22*scale))*.43 + np.exp(-np.abs(edge)/(5*scale))*.83)*side
    airglow = col(air, 20, 115, 245) + col(np.exp(-np.abs(edge)/(1.4*scale))*side, 159, 255, 255)
    sky = bg+col(np.exp(-np.abs(edge)/(76*scale))*side, 4, 17, 51)+rgb(1, 2, 7)
    shade = .38+sat(z)*.55
    def render(t):
        a = t*tau
        lon = (.112 + .064*sin(a-.53)) if wide else .115-t
        u = ((lon_map+lon)%1)*day.shape[1]
        v = lat_map*(day.shape[0]-1)
        if wide:
            dot = -.82*dx-.28*dy-.44*z + .145*sin(a-.4)
            sx = cx-90+235*sin(a)
            sy = cy-np.sqrt(radius**2-(sx-cx)**2)-4-7*cos(a)
        else:
            dot = -.76*dx-.53*dy + (.16+.2*sin(a))*z
            sx, sy = cx-radius*cos(.8+.26*sin(a)), cy-radius*sin(.8+.26*sin(a))
        light = smooth(.51+dot*2.9)
        illum = (.55+.52*np.sqrt(sat(dot))) * light
        globe = sample(day, u, v)*illum[..., None]+sample(night, u, v)*(1-light[..., None])
        globe += col((1-shade)*(.26+.75*light), 9, 51, 98)
        scene = sky*(1-planet)+globe*planet+airglow
        intensity = .57+.29*cos(a)
        scene += col(flare(x-sx, y-sy, 230 if wide else 97)*intensity, 215, 212, 183)
        if wide:
            scene += col(np.exp(-((x-sx)/170)**2-((y-sy)/41)**2)*intensity, 130, 64, 25)
            scene += col(np.exp(-np.abs(edge+12)*.076)*np.exp(-((x-sx)/239)**2)*intensity, 147, 79, 27)
        return grade(scene)
    return render


def corona(x, y, wide):
    h, w = x.shape
    sun = np.array(Image.open(ART/'today.jpg').filter(ImageFilter.GaussianBlur(.6 if wide else 1.9)), F)
    sun = (sun[..., 0]*.83+sun[..., 1]*.76+sun[..., 2]*.15)/206
    sun[1910:] = 0
    if wide:
        cx, cy, r = 255, 1005, 870
    else:
        cx, cy, r = 240, 239, 164
    dx, dy = x-cx, y-cy
    radius = np.sqrt(dx*dx+dy*dy)
    theta = np.arctan2(dy, dx)
    edge = radius-r
    turbulence = [field(w, h, k, k*3) for k in (27, 32, 11, 10)]
    nd, ns, nx, ny = turbulence
    wind = sat((edge+20)/42)
    rays = np.zeros_like(x)
    for i, freq in enumerate([20, 44, 81, 150, 267, 342]):
        rays += np.cos(theta*freq+1.1*i+nd*.12)/(i+1)
    diffuse = np.exp(-np.abs(edge)/68)
    fringe = np.exp(-np.abs(edge)/14)
    def render(t):
        a = tau*t
        # Sheared flows of the active regions, decoupled from the coronal wind.
        b = theta*9 + nd*.44 - 2*a
        ripples = (np.sin(b+edge*.13)*.7 + np.cos(theta*13+edge*.06-3*a))
        tx = nd*sin(a)+ns*cos(a)+.78*nx*cos(3*a)+.58*ny*sin(2*a)
        ty = ns*sin(a)-nd*cos(a)+.68*ny*sin(3*a)+.5*nx*cos(2*a)
        d = edge-(ripples*3+ty*2)*(wind+.35)
        spin = .042*sin(a) if wide else .15*sin(a)
        u = 1024+828*(dx*cos(spin)-dy*sin(spin))/(radius+.0001)*(1+d/r)
        v = 1024+828*(dy*cos(spin)+dx*sin(spin))/(radius+.0001)*(1+d/r)
        power = sample(sun, u+tx*5, v+ty*5)
        power *= (1+.18*np.sin(nd*2+ns-3*a)+.08*tx)
        energy = np.maximum(power, 0)*(.86 if wide else 1)
        scene = col(np.minimum(energy*1.42, 1.2), 244, 38, 3)
        scene += col(energy**1.75, 43, 124, 20) + col(energy**3, 5, 17, 35)
        scene += col(diffuse*(.6+.21*rays+.1*tx)+fringe*(.63+.24*ripples+.14*tx), 133, 38, 5)
        scene += col(np.exp(-np.abs(d)/2.2)*(.8+.33*ripples), 245, 137, 57)
        if wide:
            # Nested magnetic field lines rise from separate pairs of footpoints.
            for xx, ww, hh, phase in ((586, 153, 131, .3), (654, 84, 89, 2.2), (153, 102, 68, 1.7), (823, 54, 48, 4.8)):
                z = (x-xx-ty*3)/ww
                height = (hh+hh*.25*sin(a+phase))
                q = (edge+tx*2+24)/height
                n = (z-.35*q)**2+q**2
                along = np.arctan2(q, z-.35*q)
                intensity = (.73+.29*sin(a+phase)) * smooth(edge/18+.8)
                lines = (1.05+.7*np.sin(n*46+nd*2-a*2)+.37*np.cos(20*n+ty+4*a))
                blobs = 1+.5*np.sin(along*8+phase*2+tx*.27-a*5)
                scene += col(np.exp(-np.abs(n-1)*4.7)*lines*intensity*blobs, 253, 92, 17)
                scene += col(np.exp(-np.abs(n-1)*1.35)*intensity, 58, 13, 4)
        else:
            # The occulting body hides the disk but not the plasma around it.
            mx, my = cx+37*sin(a+.45), cy+17*cos(a+.45)
            oc = np.sqrt((x-mx)**2+(y-my)**2)-144
            scene = scene*sat(oc+.55)[..., None]+rgb(4, 1, 4)
            scene += col(np.exp(-np.abs(oc)/4)*(.68+.27*np.cos(theta*2-a)), 122, 28, 5)
            sx, sy = cx-161*cos(.4+.61*sin(a)), cy-161*sin(.4+.61*sin(a))
            scene += col(flare(x-sx, y-sy, 98)*(.74+.51*sin(a+.45)), 231, 128, 37)
        return grade(scene, .44).filter(ImageFilter.GaussianBlur(.46))
    return render


def nebula(x, y, wide):
    h, w = x.shape
    neb = load('helix', (1392, 1158))
    # Retain the knots, holes and dark lanes while remapping the infrared bands.
    red, green, blue = neb.transpose(2, 0, 1)
    neb = np.stack((red*.96+blue*.47, green*.49+red*.18, blue*.95+green*.58+red*.53), axis=2)
    stars = starfield(w, h, 56, 1.34)
    cx, cy = (325, 177) if wide else (240, 240)
    dx, dy = x-cx, y-cy
    d = np.sqrt(dx*dx+dy*dy)
    phi = np.arctan2(dy, dx)
    gas = field(w, h, 23, 210)
    arc = field(w, h, 76, 921, 1.65)
    if wide:
        # An off-axis, orbiting companion star transfers gas into a tilted torus.
        u, v = dx*.978-dy*.207, dy*.978+dx*.207
        base = sample(neb, 695+(x-435)*1.29, 568+(y-154)*1.5)
        base *= rgb(.7, .44, .7)
        base += col(sat(.5+arc*.28)*np.exp(-np.abs(y-166)/92), 14, 2, 26)
        fac = smooth((d-62)/7)
        purple = np.exp(-np.abs(d-64)*.093)
    else:
        q = np.exp(-d*.009)
        texture = 1+.074*gas+.095*arc
        caustic = np.exp(-np.abs(d-92)*.022)
        beams = 1+.24*np.sin(31*phi+gas)+.2*np.sin(76*phi+arc)+.12*np.sin(147*phi)

    def render(t):
        a = tau*t
        if wide:
            scene = base*(.85+.14*sin(a))+stars+rgb(3, 1, 10)
            # A pulsing star and a curved, narrow stream feed the disk.
            sx, sy = 745+41*cos(a), 130+44*sin(a)
            ds = np.sqrt((x-sx)**2+(y-sy)**2)
            p = sat((sx-x)/(sx-396))
            line = sy+(177-sy)*p+np.sin(p*pi)*(62+18*cos(a))
            spread = 11+34*p
            curl = (y-line)/spread
            knots = np.sin(p*34-5*a+gas*.3)
            tail = np.exp(-(curl**2)*1.45)*smooth(p*15)*smooth(7*(1-p))
            scene += col(tail*(.8+.25*knots+.11*gas), 157, 74, 179)
            scene += col(np.exp(-np.abs(curl-.14*knots-.08*gas)*6)*smooth(p*8)*smooth((1-p)*4), 135, 87, 158)
            sun = 19+2.5*cos(2*a)
            scene += col(np.exp(-np.abs(ds-sun)/29)*(1+.14*arc+.14*gas), 146, 93, 235)
            scene += col(sat(sun-ds+1)+flare(x-sx, y-sy, 120)*.51, 230, 255, 254)
            scene += col(purple, 182, 76, 191)
            scene *= fac[..., None]
            # Inclined elliptic orbits. Foreground clouds cross the silhouette.
            ry = .265+.038*sin(a)
            radius = np.sqrt(u*u+(v/ry)**2)
            theta = np.arctan2(v/ry, u)
            turn = theta-a*2+.022*radius
            phase = radius*.094+turn*3+.45*np.sin(theta*5-a*3)
            streaks = 1+.32*np.sin(phase)+.28*np.cos(2*phase+a+gas*.32)+.17*np.cos(.63*radius+2*turn)
            thickness = np.exp(-np.abs(radius-126)*.016)*smooth((radius-74)*.052)
            disk = thickness*streaks*(.9+.24*np.sin(turn+1.4))
            show = np.where(v > 0, 1, fac)
            scene += col(disk*show, 198, 81, 44)+col(disk*show*sat((255-radius)*.011), 89, 65, 84)
            scene += col(np.exp(-np.abs(d-63.5)*.87)*(1+.48*np.sin(2*phi-a)), 255, 203, 226)
            scene += col(np.exp(-np.abs(d-69)*.35)*(.88+.5*np.sin(phi-a)), 124, 45, 64)
            scene += col(np.exp(-np.abs(v-14)/16-np.abs(u)/190), 60, 20, 46)
        else:
            # Two differently sheared fields move through one another. Since the
            # rotations are integral, the flow has no reset point in the loop.
            wave = 2*a-d*.036+arc*.28
            zoom = 2.05 + .16*np.cos(wave)
            turn = phi-a+.71*np.exp(-d*.004)+.3*np.sin(wave)*q
            k = d*zoom
            n1 = sample(neb, 696+k*np.cos(turn), 579+k*np.sin(turn))
            turn = phi+a-.008*d+.22*np.cos(2*a+d*.016)
            n2 = sample(neb, 696+d*2.47*np.cos(turn), 579+d*2.47*np.sin(turn))
            scene = n1*rgb(.83, .97, .83)+n2*rgb(.51, .29, .39)*smooth((224-d)/32)[..., None]
            scene *= (smooth((252-d)/66)*(.86+.19*np.cos(wave)))[..., None]
            scene += stars*.82+rgb(4, 1, 13)
            scene += col(caustic*beams*texture*(1+.44*np.cos(wave)), 42, 8, 47)
            pulse = (.5+.5*np.cos(wave))**9*sat((171-d)/100)
            scene += col(pulse*beams*texture, 24, 67, 98)
            scene += col(np.exp(-d/34)*beams*(1+.47*cos(2*a)), 89, 73, 215)
            scene += col(flare(dx, dy, 77)*(.71+.18*cos(2*a)), 210, 242, 255)
            scene += col(np.exp(-np.abs(dx)*.83-np.abs(dy)/29), 129, 186, 236)
        return grade(scene, .36)
    return render


def ship(scene, x, y, scale, angle, a):
    """An original faceted long-range glider with two underslung drives."""
    size = 4
    tile = Image.new('RGBA', (320*size, 122*size))
    pencil = ImageDraw.Draw(tile)
    def patch(color, *points):
        pencil.polygon([((px+213)*size, (py+61)*size) for px, py in points], fill='#'+color)
    # The far wing and both rudders sit behind the cockpit.
    patch('2d1a20', (-20, -2), (-44, -30), (-38, -30), (26, -6))
    patch('be6e4a', (-44, -30), (-37, -30), (26, -6), (3, -12))
    patch('180e14', (-48, -2), (-59, -25), (-51, -26), (-26, -5))
    patch('e09e65', (-50, -25), (-24, -6), (-33, -9))
    patch('281419', (-57, -5), (-13, -12), (27, -10), (69, 0), (22, 9), (-51, 9))
    patch('a35339', (-53, -5), (-13, -12), (25, -9), (69, 0), (7, -1))
    patch('392128', (7, -1), (69, 0), (34, 5), (-21, 4))
    patch('efaa67', (-30, -9), (-13, -12), (26, -10), (65, -1), (12, -7))
    patch('0b1721', (-12, -9), (-3, -14), (15, -13), (27, -8))
    patch('83e2df', (-4, -13), (13, -13), (20, -10), (0, -11))
    patch('130f18', (-44, 3), (-66, 26), (-48, 27), (26, 2))
    patch('40252a', (-61, 24), (-23, 0), (13, 0), (-47, 22))
    patch('ca7953', (-57, 23), (-9, 2), (14, 1), (-37, 18))
    patch('f7b072', (-16, 9), (24, 0), (11, 3))
    patch('c13b1e', (-52, 18), (-48, 16), (-35, 19), (-41, 21))
    patch('170f15', (-63, 9), (-33, 8), (-20, 12), (-39, 16), (-63, 15))
    patch('714037', (-63, 9), (-34, 8), (-23, 11), (-55, 11))
    for sy in (0, 12):
        patch('5bfcfc', (-63, sy-2), (-59, sy-2), (-60, sy+3), (-64, sy+3))
        patch('eaffff', (-65, sy), (-60, sy-1), (-61, sy+2), (-65, sy+2))
    tile = tile.rotate(-angle, resample=Image.Resampling.BICUBIC, center=(213*size, 61*size))
    tile = tile.resize((round(scale*320), round(scale*122)), Image.Resampling.LANCZOS)
    a1 = angle*pi/180
    x0, y0 = round(x-213*scale), round(y-61*scale)
    scene.paste(tile, (x0, y0), tile)
    oy, ox = np.indices((tile.height, tile.width), dtype=F)
    ox, oy = ox/scale-213, oy/scale-61
    tx, ty = -ox*cos(a1)-oy*sin(a1)-61, -ox*sin(a1)+oy*cos(a1)
    light = 0
    for sy in (0, 12):
        l = np.maximum(tx, 0)
        ly = ty-sy+.25*np.sin(l*.2-a*6)
        light += np.exp(-np.abs(ly)/(1.5+.024*l)-np.abs(tx)/(39+6*sin(a*7)))*smooth((tx+4)/6)
        light += .7*np.exp(-ly*ly/82-tx*tx/540)
    crop = scene.crop((x0, y0, x0+tile.width, y0+tile.height))
    scene.paste(img(np.asarray(crop, F)+col(light, 92, 219, 250)), (x0, y0))


def atlas(x, y, wide):
    h, w = x.shape
    # Separate the near ground, mesa silhouettes and distant massif. Each camera
    # plane moves independently; the rover panorama's mosaic edges are excluded.
    mesas = load('PIA20841', (4800, 1002))
    peak = load('mars', (3200, 443))
    rocks = load('PIA20842', (3200, 461))
    def layer(tex, u, v, mask, shade):
        data = sample(tex, u, v)
        alpha = mask(data)
        top = np.maximum.accumulate(alpha, axis=0)
        # Grade the basalt into amber ridges and ink-black lee slopes.
        lum = data[..., 1]/178
        tone = col(lum**1.5, 148, 56, 25)+col(lum**3, 42, 31, 7)+rgb(16, 10, 18)
        return np.dstack((tone*shade, top))
    mount = layer(peak, (x*.85+132)*2, (y-h*.48)*2.2,
                  lambda p: smooth((p[..., 0]-p[..., 2]+11)/24), .82)
    def mesa(u, v, ridge, shade):
        trace = np.interp(u, *zip(*ridge)).astype(F)
        def key(p):
            near = smooth((v-trace+7)/3)
            dark = smooth((174-p[..., 1])/27)
            return near*np.maximum(dark, smooth((v-trace-2)/4))
        return layer(mesas, u*3, v*3, key, shade)
    ridge = [(64, 169), (71, 153), (94, 145), (152, 151), (177, 159), (217, 159),
             (258, 171), (272, 177), (277, 191), (292, 199), (302, 213), (337, 230),
             (369, 242), (407, 248), (453, 227), (517, 203)]
    if wide:
        left = mesa(x*.82+128, y*.68+36, ridge, .78)
        left[..., 3] *= smooth((330-x)/71)
        right = mesa(x*1.32+126, y-107,
                     [(478, 237), (705, 179), (758, 134), (845, 106),
                      (936, 96), (1083, 74), (1164, 68), (1199, 50), (1292, 43),
                      (1307, 55), (1310, 101), (1380, 148), (1424, 155)], .78)
        right[..., 3] *= smooth((x-420)/119)
        terrain = np.where((x < 390)[..., None], left, right)
        gx = (x*.65+94)*2
        gh = 299+19*np.sin(x*.006+.2)+5*np.sin(x*.019)
        px, py, pr = 332, 122, 95
        sx, sy = 520, 198
    else:
        terrain = mesa(x*.68+92, y*.53+22, ridge, .73)
        gx = (x*.93+231)*2
        gh = 398+23*np.sin(x*.008-1.6)+4*np.sin(x*.036)
        px, py, pr = 266, 168, 136
        sx, sy = 385, 292
    ground = sample(rocks, gx, (y-gh)*1.45+174)
    noise = field(w, h, 27, 101)
    gate = smooth((y-gh+noise*3+(ground[..., 1]-86)*.124)/5)
    level = (ground[..., 1]/176)**1.7
    front = np.dstack((col(level, 103, 34, 13)+rgb(10, 6, 13), gate))
    dust = field(w*2, h, 31, 861, 3.6)
    # Crossfade neighbouring noise tiles into a single advecting periodic strip.
    dust = dust[:, :w]*smooth(x/w)+dust[:, w:]*(1-smooth(x/w))
    clouds = field(w, h, 46, 810, 2.9)
    sky = rgb(5, 20, 32)+starfield(w, h, 95, .65)*.58
    height = sat(y/(h*.67))
    sky += col(height, 100, 25, 9)+col(height**2, 131, 66, 9)
    sky += col((clouds+.5*noise)*.85, 9, 6, 5)
    wind = smooth((y/h-.07)*1.6)
    bands = field(w, h, 8, 971, 8)
    def render(t):
        a = tau*t
        # The giant and its inclined rings have different parallax baselines.
        dx, dy = x-px-14*sin(a-.8), y-py-9*cos(a)
        u, v = (dx*.955-dy*.296)/pr, (dy*.955+dx*.296)/pr
        d = np.sqrt(u*u+v*v)
        z = np.sqrt(sat(1-d*d))
        bright = sat(.75*u+.42*v-.38*z+.17)
        thick = smooth((1-d)*pr+.5)
        curls = v+.1*z+.02*noise+.017*np.cos(12*u+a*2)
        stripes = np.sin(curls*24)+.43*np.sin(curls*65)+.41*bands
        surface = rgb(18, 25, 36)+col(bright**.69*(1+.09*stripes), 196, 120, 71)
        surface += col((1-z)**2*(.16+.84*bright), 126, 97, 70)
        scene = sky*(1-thick[..., None])+surface*thick[..., None]
        scene += col(np.exp(-np.abs(d-1)*pr*.43)*(.2+.8*bright), 198, 140, 78)
        r = np.sqrt(u*u+(v/(.182+.027*sin(a)))**2)
        ring = smooth((r-1.22)*21)*smooth((1.96-r)*43)*(1-.91*smooth((r-1.68)*200)*smooth((1.72-r)*200))
        ring *= np.where(v > 0, 1, 1-thick)*(.48+.14*np.cos(r*38)+.13*np.sin(r*23))
        scene += col(ring*(.72+.25*bright+.1*stripes), 166, 110, 69)
        scene += col(np.exp(-np.abs(r-2.05)*156), 87, 51, 23)*np.where(v > 0, 1, 1-thick)[..., None]
        scene += col(height**2, 75, 28, 9)
        lx, ly = x-sx-24*sin(a+.4), y-sy+8*sin(a)
        dist = np.sqrt(lx*lx+ly*ly)
        scene += col(np.exp(-dist/124), 200, 91, 21)+col(np.exp(-dist/38), 244, 146, 66)
        scene += col(smooth((26-dist)/2)+flare(lx, ly, 141)*.42, 255, 228, 139)
        swept = np.roll(dust, int(t*w), axis=1)
        veil = sat((swept+.62*clouds)*.18+.31)*wind
        scene += col(veil, 59, 48, 36)
        for plane, shift, fog in ((mount, 4, .68), (terrain, 15, .18), (front, 27, .01)):
            p = sample(plane, x+(1-2*x/w)*shift+shift*sin(a), y+(1-2*y/h)*shift*.22+shift*.22*cos(a))
            layer_rgb = p[..., :3]+col((1+.27*noise+.24*swept)*fog, 182, 69, 24)
            mix = p[..., 3:]
            scene = scene*(1-mix)+layer_rgb*mix
            scene += col(veil*np.exp(-np.abs(y-h*.77)/64), 49, 27, 11)
        scene += col(np.exp(-dist/130), 87, 33, 5)
        view = grade(scene, .19)
        if wide:
            # Two wingmen and a leader in a low, long pass over the valley.
            fx, fy = ((t+.53)%1)*1570-260, 167+37*sin(a-.86)
            ship(view, fx-146, fy-24, .39, -7+4*cos(a), a)
            ship(view, fx-78, fy+26, .47, -8+5*cos(a), a)
            ship(view, fx, fy, .77, -6+7*cos(a), a)
        else:
            ship(view, 241+104*sin(a), 216+33*sin(a*2-.41), 1.12+.18*cos(a), -6+5*sin(a-.5), a)
        return view
    return render


def run(name, wide, preview):
    w, h = (960, 360) if wide else (480, 480)
    y, x = np.indices((h, w), dtype=F)
    base = name+('-tall' if wide else '-square')
    start = time.perf_counter()
    render = globals()[name](x, y, wide)
    offset = 40 if name == 'nebula' and wide else 0
    if preview:
        for i in preview:
            render(((i+offset) % N)/N).save(ART/f'{base}-{i}.jpg', quality=96, subsampling=0)
    else:
        OUT.mkdir(parents=True,exist_ok=True)
        with av.open(str(OUT/(base+'.mp4')), 'w', options={'movflags': '+faststart'}) as container:
            stream = container.add_stream('libx264', rate=24)
            stream.width, stream.height = w, h
            stream.pix_fmt = 'yuv420p'
            stream.gop_size = 48
            stream.thread_count = 3
            crf = '20' if (name == 'corona' and wide) or (name == 'nebula' and not wide) else '17'
            stream.options = {'preset': 'medium', 'crf': crf, 'sc_threshold': '0'}
            if name == 'nebula' and wide:
                # Limit texture shifts from rate control on the dense star field.
                stream.options = {**stream.options, 'x264-params': 'ipratio=1.08:qcomp=0.82'}
            for i in range(N):
                frame = render(((i+offset) % N)/N)
                if not i:
                    frame.save(OUT/(base+'.jpg'), quality=96, subsampling=0, optimize=True)
                container.mux(stream.encode(av.VideoFrame.from_image(frame)))
            container.mux(stream.encode())
    print(base, round(time.perf_counter()-start, 2), 'seconds', flush=True)


if __name__ == '__main__':
    inputs = {'atlas': ['mars', 'PIA20841', 'PIA20842'], 'corona': ['today'], 'nebula': ['helix'],
              'orbit': ['all_BlueMarble_ShadedRelief_Bathymetry',
                        'all_VIIRS_SNPP_CorrectedReflectance_TrueColor', 'all_VIIRS_CityLights_2012']}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('themes', nargs='+', choices=inputs)
    parser.add_argument('--preview', type=int, nargs='+')
    parser.add_argument('--side', choices=['square', 'tall'])
    args = parser.parse_args()
    for theme in args.themes:
        for key in inputs[theme]:
            if not (ART/f'{key}.jpg').is_file():
                parser.error(f'Missing .art/space/{key}.jpg; see docs/ARTWORK.md')
    for theme in args.themes:
        for wide in ([args.side == 'tall'] if args.side else [False, True]):
            run(theme, wide, args.preview)
