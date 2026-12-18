# SPDX-License-Identifier: MIT
"""ScreenDash • three hand-pixelled diptychs. Render with the project Python and -B.

Usage: python -B tools/art_pixel.py [mocha isle byte] [--proof] [--check]
All coordinates are in source pixels. Animation phases are turns on a circle;
travel beyond either edge wraps off-stage. No fonts, imported art or audio.
"""
from functools import lru_cache
from math import sin, cos, tau, pi, hypot
from pathlib import Path
import random
import argparse

import av
import numpy as np
from PIL import Image, ImageColor, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'src/web/collection'
WORK = ROOT / '.art/pixel'
N = 192


def s(a):
    return sin(tau*a)


def c(a):
    return cos(tau*a)


@lru_cache(None)
def color(k):
    return ImageColor.getrgb('#'+k) if isinstance(k, str) else k


def mix(a, b, f):
    f = min(1, max(0, f))
    return tuple(round(i+(j-i)*f) for i,j in zip(color(a),color(b)))


def init(w, h):
    global im,d,W,H
    W,H = w,h
    im = Image.new('RGB',(w,h))
    d = ImageDraw.Draw(im)


def box(k,x,y,u,v,r=0):
    a,b,e,f = round(x),round(y),round(u),round(v)
    if a>e or b>f: return
    if r: d.rounded_rectangle((a,b,e,f),r,color(k))
    else: d.rectangle((a,b,e,f),color(k))


def oval(k,x,y,a,b=None):
    if b is None: b=a
    d.ellipse((round(x-a),round(y-b),round(x+a),round(y+b)),color(k))


def line(k,*pts,w=1):
    d.line(tuple(map(round,pts)),color(k),w)


def poly(k,*pts):
    d.polygon(tuple(map(round,pts)),color(k))


def grad(a,b,y1,y2):
    for y in range(y1,y2+1): box(mix(a,b,(y-y1)/(y2-y1)),0,y,W,y)


def glow(k,x,y,r,power=.5):
    a,b = round(x-r),round(y-r)
    v,u = np.ogrid[-r:r+1,-r:r+1]
    mask = np.maximum(0,1-np.sqrt(v*v+u*u)/r)**2
    im.paste(color(k),(a,b,a+2*r+1,b+2*r+1),Image.fromarray(np.uint8(mask*255*power)))


def star(k,x,y,a=3):
    line(k,x-a,y,x+a,y);line(k,x,y-a,x,y+a)
    if a>=3: box(k,x-1,y-1,x+1,y+1)
    if a>=5: box(k,x-1,y-2,x+1,y+2);box(k,x-2,y-1,x+2,y+1)


def heart(k,x,y,r=1):
    poly(k,*[p*r+(x if i%2==0 else y) for i,p in enumerate((-4,-2,-3,-3,-1,-3,0,-2,1,-3,3,-3,4,-2,4,0,0,4,-4,0))])


# Amber • rainy bakery window
ink='482536'; wood='804135'; jam='c7673c'; sun='ffb75c'; cream='fff4ce'
fur='ffdfa2'; shadow='f2a562'; toast='e37c34'; dark='993b26'


def window(t,y):
    rng=random.Random(711)
    grad('203457','608b97',0,y-22);grad('608b97','eeac7d',y-22,y)
    moon=W*.27 if W==160 else 87
    oval('ffe4a3',moon,34,14);oval('456584',moon+6,29,13)
    glow('ffedb4',moon-5,34,37,.3)
    for _ in range(W//3):
        x,z=rng.randrange(W),rng.randrange(y//2)
        star(mix('5b7d96','ffe7af',.55+.45*s(t*2+x)),x,z,int(rng.random()*1.4))
    for layer in range(2):
        x=-4
        while x<W:
            z=y-rng.randint(18,50)+layer*14; width=rng.randrange(11,26)
            col=['506176','333c56'][layer]
            box(col,x,z,x+width,y); box(col,x+2,z-3,x+6,z)
            poly(col,x-2,z,x+width//2,z-9,x+width+2,z)
            line('87939d',x-2,z,x+width//2,z-9)
            for i in range(x+2,x+width-2,5):
                for j in range(z+3,y,8):
                    k=rng.choice(['30435b','707382','ed9868','ffcf75','52465e'])
                    box(k,i,j,i+2,j+4);line(col,i,j+2,i+2,j+2)
            x+=width+1
    for i in range(W):
        x,z=rng.randrange(W),rng.randrange(y)
        z=(z+t*y*rng.randint(1,3))%y
        if i%3==0:
            oval('4d6986',x,z,1,2);line('aacfd0',x-1,z-1,x-1,z);line('89a8bb',x,z+1,x,z+4)
        else: line('7398ae',x,z,x-1,z+rng.randrange(2,6))
    for x in [-1,W//2,W-1]+([64,256] if W>160 else []):
        box(ink,x-5,0,x+5,y);box(wood,x-4,0,x+3,y);box('b25a3d',x-4,0,x-2,y);box('623140',x+1,0,x+3,y)
    for z in [9,y-17,y-3]:
        box(ink,0,z-3,W,z+5);box(wood,0,z-2,W,z+2);box(jam,0,z-2,W,z-2)
    grad('d97940','773438',y,H)
    for i in range(110):
        x,z=rng.randrange(W),rng.randrange(y,H)
        line(rng.choice([jam,wood,'ae4631','ffae54']),x,z,x+rng.randrange(4,22),z)
    for z in range(y,H,14): line(ink,0,z,W,z);line('ec8941',0,z+1,W,z+1)
    for x in range(-10,W,80):
        pts=[]
        for i in range(81): pts.extend((x+i,round(-2+22*s(i/160))))
        line(ink,*pts,w=2)
        for i in range(10,80,15):
            a=x+i;b=round(1+22*s(i/160)); box(ink,a-1,b-3,a+1,b)
            oval(sun,a,b+2,2,3);oval('fffbc2',a,b+2,1,2);glow('ffac28',a,b+2,17,.6+.2*c(t*2+i+x))
    for x,L in [(4,51),(13,34),(20,18),(W-5,53),(W-13,30),(W-19,21)]:
        for i in range(0,L,5):
            side=1 if i%2 else -1
            z=x+round(s(t+i*.024+x)*1.5)
            line('473741',z,i,z,i+6,w=2)
            leaf(z,i,side*6,7)


def leaf(x,y,a,b):
    poly('26363b',x,y,x+a,y+1,x+a*1.25,y+b,x+1,y+b*.68)
    poly('43755a',x,y,x+a*.8,y+1,x+a,y+b-1,x,y+b*.45)
    line('99b64b',x,y,x+a*.7,y+b*.57)


def flowers(x,y,t):
    for i,dx in enumerate([-14,-8,3,12,-3]):
        a=x+dx+round(2*c(t+i*.3));b=y-35+(i*7)%13
        line('234143',x,y-6,a,b,w=2);leaf((x+a)/2,b+8,8*(-1)**i,7)
        for j in range(6): oval(['ffb328','ffdd85','fe844b'][i%3],a+4*c(j/6),b+4*s(j/6),3)
        oval(wood,a,b,3);oval('f69c38',a-1,b-1,1)
    oval(ink,x,y,17,3);box(ink,x-12,y-16,x+12,y,5);box('90423a',x-10,y-15,x+10,y-2,3)
    box('ee7937',x-8,y-13,x+7,y-3,3);box(sun,x-6,y-11,x-4,y-6)
    box(ink,x-14,y-19,x+14,y-13,2);box('e87f40',x-12,y-18,x+12,y-15,1);line('ffd66d',x-11,y-18,x+6,y-18)
    for i in [-4,2,8]: star('ffcc60',x+i,y-8,1)


def cup(x,y,a,b,t):
    # Glazed celadon, pooled blue shadows and gilt flecks
    j=x+a;z=y-b*.65
    for k,h in [(ink,.30),('369286',.25),(ink,.16),(wood,.11)]: oval(k,j,z,a*h,b*h*1.34)
    line('ace8a1',j,z-b*.32,j+a*.17,z-b*.32,j+a*.21,z-b*.26,w=2)
    for k,r in [(ink,0),('33837e',2),('15505c',4),('226165',6)]:
        oval(k,x,y+1,a*1.25-r,b*.22-r*.56)
    line('a5e6af',x-a*1.16,y,x-a*1.11,y-2,x-a*.97,y-4)
    box(ink,x-a*.56,y-7,x+a*.56,y+1,2);line('e3a45b',x-a*.49,y-1,x+a*.49,y-1)
    for k,i in [(ink,0),('144552',2),('247472',4),('3f9b81',6)]:
        u=a-i
        poly(k,x-u,y-b,x-u*.97,y-b*.54,x-u*.85,y-b*.31,x-u*.65,y-b*.13,x-u*.42,y-2-i*.7,x+u*.5-i,y-2-i*.7,x+u*.7-i,y-b*.14-i*.44,x+u*.91-i,y-b*.4,x+u-i,y-b*.72,x+u-i,y-b)
    for k,i in [(ink,0),(sun,2),('854033',4),('ffdf97',6)]: oval(k,x,y-b,a-i,b*.19-i*.65)
    for i in range(-3,4):
        u=x+i*a*.218;z=y-b*.44-(i*i*.45)
        if not i:
            oval('ffcf65',u,z,b*.19);oval('3f9b81',u+b*.065,z-b*.052,b*.146)
        else: star('ffdb7b',u,z,1 if i%2 else round(b*.075))
    line('b7eda7',x-a*.81,y-b*.69,x-a*.78,y-b*.53,x-a*.72,y-b*.4,w=2)
    star(cream,x-a*.82,y-b*.7,2+round(c(2*t)))


def tail(x,y,t,flip=1):
    for k,r in [(ink,9),(toast,7)]:
        for i in range(29):
            a=x+flip*(i*1.15+9*s(i/40+t*2)*(i/28)); b=y-i*.67+9*s(i/36)+4*c(t*2)*(i/28)
            oval(k if k==ink else (fur if i>23 else dark if i in [9,10,11,16,17,18] else toast),a,b,r)


def kitten(x,y,t,sleep=False):
    x,y=round(x),round(y)
    for sign in [-1,1]:
        def ear(k,*pts): poly(k,*[y+p if i%2 else x+p*sign for i,p in enumerate(pts)])
        tw=round(5*max(0,c(t*3+.08*sign))**12)
        ear(ink,6,-19,24,-35+tw,31,-37+tw,34,-34+tw,35,-6)
        ear(toast,9,-19,25,-33+tw,31,-35+tw,32,-33+tw,33,-6)
        ear('cd5351',16,-19,29,-30+tw,31,-12)
        ear('ff9990',18,-18,28,-26+tw,28,-11)
    for k,a,b,j in [(ink,37,26,0),(shadow,35,24,0),(fur,34,22,-2)]: oval(k,x,y+j,a,b)
    poly(toast,x-32,y-11,x-24,y-19,x-14,y-22,x-5,y-23,x+10,y-23,x+23,y-19,x+32,y-11,x+28,y-8,x+17,y-5,x+7,y-9,x,y-7,x-12,y-5,x-23,y-3)
    for i in [-1,0,1]:
        z=y-22+abs(i);u=x+10*i
        poly('b34b2c',u-3,z,u+3,z,u-i+1,z+8-abs(i)*3,u-i-1,z+8-abs(i)*3)
    for i in [-1,1]:
        for z in [-3,3]: poly(toast,x+i*34,y+z-2,x+i*26,y+z,x+i*34,y+z+2)
        u=x+i*16;z=y+1
        if sleep or c(t*3)>.982:
            line(ink,u-5,z-1,u-3,z+1,u+3,z+1,u+5,z-1,w=2)
        elif .56<t<.68:
            line(ink,u-5,z+1,u-2,z-2,u+2,z-2,u+5,z+1,w=2)
        else:
            u+=round(c(t)*1.6)
            oval(ink,u,z,4,5);oval(cream,u-1,z-2,1);line(jam,u,z+3,u+1,z+3)
        oval('fb987d',x+i*23,y+8,5,3)
        for j in [-1,2]: line('e76559',x+i*23+j,y+7,x+i*23+j-1,y+9)
        for j in [-1,1]: line(ink,x+i*29,y+8+j*2,x+i*41,y+8+j*5)
        oval(cream,x+i*6,y+10,8,6)
    if .53<t<.72 and not sleep:
        oval(ink,x,y+10,4,4);oval('ff8491',x,y+12,2,1)
    line(ink,x-6,y+7,x-5,y+8,x-2,y+8,x,y+6,x+2,y+8,x+5,y+8,x+6,y+7,w=2)
    poly('7a3740',x-3,y+3,x+3,y+3,x,y+6)


def paw(x,y,wave=0):
    oval(ink,x,y,10,8+wave);oval(shadow,x,y,8,6+wave);oval(fur,x,y-1,8,5+wave)
    if wave>1:
        oval('e47869',x,y+1,4,3)
        for i in [-1,0,1]: oval('ed8a70',x+i*4,y-4+abs(i),1)
    else:
        for i in [-3,2]: line('be693e',x+i,y+2,x+i,y+5)


def steam(x,y,t):
    for i in range(3):
        f=(t*2+i/3)%1; a=x+round(s(f+i*.25)*4);b=y-round(f*47)
        k=mix('ffdea3','fff8cd',s(f*.5))
        if i==1: heart(k,a,b,s(f*.5)*1.45)
        else: oval(k,a,b,s(f*.5)*2,s(f*.5)*3)
        if .22<f<.68: star(cream,a+6,b+5,1)


def bread(x,y):
    oval(ink,x,y,29,6);oval('d07546',x,y-1,27,5);oval(cream,x,y-2,26,4)
    for i in [-2,2,-1,1,0]:
        a=x+i*9;b=y-11+abs(i)*3
        oval('773334',a,b,7,11-abs(i)*2);oval('d55728',a,b-1,6,9-abs(i)*2)
        oval('f99d34',a,b-3,5,7-abs(i)*2);oval('ffda72',a-1,b-5,4,4-abs(i))
        line(cream,a-2,b-7,a,b-7)


def mocha(t,wide):
    if not wide:
        window(t,116);flowers(10,127,t)
        tail(113,102,t)
        cup(76,142,49,45,t);steam(130,84,t)
        box(shadow,55,84,97,99,8)
        kitten(75+s(t)*2,75+2*c(t*3),t)
        paw(52,98+c(t*3));a=round(12*max(0,-c(t*2))**2)
        paw(99+2*s(6*t),98+c(t*3)-a,a*.34)
        bread(8,156);glow('ffb34e',25,48,50,.16)
    else:
        window(t,83);flowers(26,101,t);bread(252,107)
        for y,x,k in [(99,300,'377165'),(87,294,'a34335'),(74,303,'356079')]:
            box(ink,x-24,y-11,x+22,y,3);box(k,x-22,y-10,x+20,y-2,2);box('eab776',x-19,y-8,x+10,y-4,1)
            line('ac6744',x-18,y-6,x+8,y-6);star(sun,x+15,y-6,2)
        flowers(304,65,t)
        for k,j in [(ink,0),('933441',2),('dd5641',4),('f98a53',8)]: oval(k,155,91-j*.4,74-j,19-j*.6)
        for i in range(16): line(sun,94+i*8,98+4*s(i/30),97+i*8,98+4*s(i/30))
        a=round(c(t*4)*1.3)
        for k,r in [(ink,0),(toast,2),(shadow,5)]: oval(k,172,69,46-r,25+a-r)
        for j in range(4):
            x=164+12*j;y=45-a+j*j*.5
            poly(toast,x-6,y+2,x+4,y+2,x+3,y+14,x-2,y+22)
        tail(190,80,t);kitten(131,65+a,t,True);paw(112,86);paw(150,86)
        oval('8c4533',67,106,35,5);cup(65,104,23,30,t);steam(64,72,t)
        glow('ffb854',64,60,44,.19)
        oval('864135',207,111,7,3);line('d2743a',202,112,211,110)
        oval('643038',222,105,5,3);line('e59544',219,104,224,106)


# Zephyr • a windmill and the migration of a garden whale
blue='305375'; pool='397ea0'; ivory='fffbd7'; rose='ff7e7a'; lilac='b6c9e8'


def sky(t):
    rng=random.Random(412)
    grad('2287cc','7cdeef',0,H//2);grad('7cdeef','ffddb4',H//2,H)
    x,y=W*.78,H*.21
    glow('fffac1',x,y,55,.76);oval('fffedb',x,y,16)
    for _ in range(W//2):
        u=rng.randrange(W);v=rng.randrange(H)
        if hypot(u-x,v-y)>19: star(mix('9ae2ef',ivory,.6+.4*c(3*t+v)),u,v,round(max(0,s(t*2+u))**10))
    # Irregular cumulus banks with a warm, thin rim of reflected sunlight.
    for i in range(3):
        base=round(H*(.51+i*.26)); dx=round((3+2*i)*c(t+.23*i))
        bank=[]
        for a in range(-33,W+30,10):
            b=base+round(5*s(2*t+a*.003+i)+8*c(a/93)+4*s(a/47))
            r=rng.randrange(8,20)+i*2
            bank.append((a+dx,b,r))
        for j in range(3):
            col=[['ddfbff','b0e8f4','a1deef'],['fff3e1','efdcf1','daceed'],['fffddd','ffe8c5','ffdac2']][i][j]
            for a,b,r in bank: oval(col,a-j*2,b+j*4,r,r*.81)
            box(col,0,base+5+j*3,W,H)
        for a,b,r in bank[::3]: line(col,a-r,b,a+r*2,b)
    for i in range(16):
        a=round((rng.randrange(W+50)-t*(W+50))%(W+50)-25)
        b=rng.randrange(10,H)
        line('fff8d8' if i%3 else 'a0e9ef',a,b,a+rng.randrange(3,14),b)


def birds(t,x,y):
    for i,j in [(0,0),(11,6),(20,-2),(28,4)]:
        a=round(x+i+7*c(t));b=round(y+j+3*s(2*t+i));f=round(3*c(t*6+i*.18))
        line(blue,a-4,b-f,a-2,b-1,a,b+1,a+2,b-1,a+4,b-f)


def crystal(x,y,r):
    poly(blue,x-r,y+2,x-r,y-r,x,y-r*2-2,x+r,y-r,x+r,y+3)
    poly('ca8def',x-r+1,y+1,x-r+1,y-r,x,y-r*2,x+r-1,y-r,x+r-2,y+2)
    poly('85f5fb',x-r+1,y+1,x-r+1,y-r,x,y-r*2,x+1,y+1)
    line(ivory,x-r+1,y-r,x,y-r*2,x+2,y-r*2+2)


def rock(x,y,r,t):
    rng=random.Random(809)
    def p(k,*pts): poly(k,*[(x if i%2==0 else y)+r*q/50 for i,q in enumerate(pts)])
    p(blue,-50,0,-43,17,-34,20,-31,29,-21,30,-18,38,-6,41,1,47,12,36,23,34,29,23,40,19,50,0)
    p('685672',-48,0,-41,15,-32,19,-30,27,-19,28,-16,36,-5,38,1,44,11,34,22,32,27,21,38,17,48,0)
    p('ae6c6b',-45,1,-35,17,-30,25,-22,26,-26,7,-20,10,-15,34,-8,36,-9,9,-4,9,1,41,10,31,15,10,28,6,23,18,36,16,46,0)
    p('f8a46b',12,11,19,10,11,26,9,24);p('804960',-17,14,-11,15,-9,31)
    p('d88164',-4,12,7,9,1,36);p('ed9866',-36,9,-29,10,-26,22)
    for i in range(33):
        a=rng.uniform(-.76,.76);b=rng.uniform(.14,.72-abs(a)*.52)
        box(rng.choice(['685572','64455f','d89071']),x+a*r,y+b*r,x+a*r+r*.05,y+b*r+1)
    for k,h in [(blue,5),('24746b',3),('68ad45',0),('acd74a',-3),('e8ef75',-5)]:
        oval(k,x,y+h*r*.02,r-abs(h)*.28,r*.2)
    for i in range(int(r*1.4)):
        a=rng.uniform(-1,1);b=(1-a*a)**.5
        u=x+r*a;v=y+r*(.15*b+rng.uniform(-.045,.07))
        oval(rng.choice(['448c40','579d46','93c937','c3df4d']),u,v,r*.055,r*.045)
        if i%5==0:
            for j in range(int(r*rng.uniform(.02,.27))):
                line('2c7263',u,v+j,u+1,v+j)
                if j%3==0: oval('aace41',u+c(j/6),v+j,1)
    for i in range(int(r*.7)):
        a=rng.uniform(-.94,.94);b=rng.uniform(-.12,.06)
        box(rng.choice(['dbeb54','8ab539','fff7a5']),x+a*r,y+b*r,x+a*r+2,y+b*r)
    for offset in [-.48,.48]:
        a=round(x+r*offset);b=round(y+r*.1);w=round(r*(.061 if offset<0 else .1))
        h=round(r*(.74 if offset<0 else .97))
        oval('4fc8d1',a,b-2,w+2,3)
        for j in range(h):
            q=round(1.2*s(j*.032-4*t)) if j>h/2 else 0
            z=a+q;v=b+j
            for i,k in [(-w,'39a0ce'),(-w*.6,'53ecec'),(.25*w,'aefff9'),(.66*w,'fffeec')]:
                line(mix(k,'d4eeef',(j/h)**3),z+i,v,z+w,v)
        for i in range(16):
            f=(i/16+3*t)%1
            u=a+round(w*.85*c(i*.153));v=b+round(f*h)
            line(ivory,u,v,u,v+round(3*s(.5*f)))
            if i%3==0: oval(ivory,u+round(s(i)*3)+round(3*c(i*.4)),v+4,1)
        for j in range(6): oval('efffff',a+round(w*c(j*.31)),b+h+2*s(j*.17+t*4),w*.59,w*.6)


def pine(x,y,h):
    box('71515a',x-1,y-h/2,x+1,y)
    for i,k in [(0,'306767'),(1,'27866c'),(2,'52ae5b')]:
        a=h*(.26-i*.045);b=y-4-h*i*.2
        poly(k,x-a,b,x,b-h*.45,x+a,b)
        poly('9bcf42',x,b-h*.45,x+a,b,x+1,b-3)


def blossom(x,y,r):
    rng=random.Random(x)
    line('5a4553',x,y,x+1,y-r,x-4,y-r*1.6,w=4)
    line('5a4553',x,y-5,x+r*.6,y-r,w=2);line('d67855',x+2,y-3,x+3,y-r)
    for u,v,a in [(0,1.22,.64),(.63,1.28,.5),(-.64,1.36,.54),(.4,1.81,.51),(-.22,1.83,.6)]:
        for k,i,j in [('aa4973',0,0),('ed6484',1,1),('ff97a5',2,2),('ffd0bc',3,3)]:
            if r*a>=j: oval(k,x+r*u+i*.55,y-r*v-i,r*a-j,r*a-j)
        for _ in range(20):
            b=rng.uniform(-.47,.5);f=rng.uniform(-.5,.42)
            oval(rng.choice([ivory,'ff7b8f','ffada9']),x+r*(u+b),y-r*(v+f),rng.choice([0,1]))


def flag(x,y,t):
    line(blue,x,y,x,y-15,w=2);oval('ffbf3f',x,y-15,1)
    for i in range(18):
        b=y-13+round(1.5*s(i/15-t*4));h=round(7-.32*i)
        line('c93648',x+i+1,b,x+i+1,b+h);line('ff7248',x+i+1,b,x+i+1,b+h-2)
        if i in [3,4]: line(ivory,x+i+1,b,x+i+1,b+h-1)


def windmill(x,y,t):
    flag(x,y-48,t)
    for k,a in [(blue,0),('b7837e',2),(ivory,4)]:
        poly(k,x-21+a,y-a,x-13+a,y-39,x+14-a,y-39,x+22-a,y-a)
    for i,j in [(-15,-8),(8,-19),(-12,-25),(13,-6),(2,-14),(-15,-4),(11,-23)]:
        line('ebb37e',x+i,y+j,x+i+3,y+j)
    box('794453',x-5,y-14,x+6,y,4);box('be6442',x-3,y-12,x+4,y,3)
    line('96443c',x,y-10,x,y);oval('fff09b',x+2,y-5,1)
    for a in [-11,11]:
        box('944655',x+a-3,y-21,x+a+3,y-14,2);box('6fc6cf',x+a-2,y-20,x+a+2,y-15,1)
        line('774454',x+a,y-20,x+a,y-15);line('774454',x+a-2,y-17,x+a+2,y-17)
    for k,i in [(blue,0),('a9384a',2),('ea4644',4),('ff8051',7)]:
        poly(k,x-21+i,y-32-i*.5,x,y-56+i*.55,x+21-i,y-32-i*.5)
    for i in range(3): line('ffb966',x+3,y-49+i*5,x+5+i*4,y-46+i*5)
    y-=34
    for a in range(4):
        u,v=c(t+a*.25),s(t+a*.25)
        def sail(k,*pts):
            flat=[]
            for g,h in zip(pts[::2],pts[1::2]): flat.extend((x+u*g-v*h,y+v*g+u*h))
            poly(k,*flat)
        sail('70404b',0,-1,35,-1,35,9,11,7,10,1,0,1)
        sail(ivory,11,1,34,1,34,7,12,6)
        for j in [16,22,28]: sail('eca469',j,0,j+1,0,j+1,7,j,7)
    for k,r in [(blue,5),('d9663d',4),('ffc151',3),(ivory,1)]: oval(k,x,y,r)


def meadow(x,y,r,t):
    rng=random.Random(182)
    for i in range(int(r)):
        u=x+r*rng.uniform(-.96,.96);v=y+r*rng.uniform(-.15,.03)
        if abs(x-u)<.22*r: continue
        line('4e9253',u,v,u,v-3)
        oval(rng.choice(['ff5842','ffffee','ff9f21','ff7d87']),u,v-3,1);box(ivory,u,v-4,u,v-4)
    for i in range(13):
        f=(i/13+t*2)%1;u=x+r*.65-f*r*1.1;v=y-r*.6+f*r*.55+5*s(f+i*.7)
        oval('ff8a99',u,v,1,round(abs(c(f*4))));box('ffe8bb',u,v,u,v)


def wings(x,y,t,sign):
    f=round(7*s(t*5))
    for i in range(3):
        a=x+sign*(16-3*i);b=y+f+i*5-8
        line('599bc6',x,y+i*3,a,b,w=7);oval('599bc6',a,b,3)
        line(ivory,x,y+i*3-1,a,b-1,w=5);oval(ivory,a,b-1,2)


def puff(x,y,t):
    wings(x-11,y,t,-1);wings(x+11,y,t,1)
    for k,a in [(blue,0),('a0dee8',1),('fbfff1',3)]: oval(k,x,y-a*.55,15-a,12-a)
    for i in [-1,1]:
        if c(t*2)<.93: oval(blue,x+i*6,y-1,1,2)
        else: line(blue,x+i*6-2,y,x+i*6+2,y)
        oval('ff8e89',x+i*9,y+3,2,1)
    line(blue,x-2,y+1,x,y+3,x+2,y+1)
    for sign in [-1,1]:
        poly('307c65',x,y-15,x+sign*3,y-19,x+sign*8,y-19,x+sign*6,y-14,x+sign*2,y-14)
        line('bee651',x+sign*2,y-16,x+sign*5,y-18,x+sign*7,y-18,w=2)
    line('328258',x,y-15,x,y-12)


def whale(x,y,t):
    # Broad blue sky-cetacean with ridged belly, twin tail flukes and feather fins.
    v=round(s(3*t)*7)
    def body(k,*pts): poly(k,*[(x if i%2==0 else y)+p for i,p in enumerate(pts)])
    body(blue,30,-4,49,-5,58,-18+v,71,-24+v,82,-23+v,77,-13+v,66,-4+v,78,-2+v,87,7+v,73,9+v,60,7+v,40,12)
    body('41a5c9',30,-2,50,-4,60,-17+v,71,-22+v,80,-22+v,75,-14+v,61,-4+v,77,0+v,84,6+v,69,7+v,54,5+v,40,10)
    body('99f9ed',51,-4,60,-17+v,71,-22+v,80,-22+v,68,-18+v)
    for k,a in [(blue,0),('48b7dc',2),('85e8eb',5)]:
        oval(k,x-9,y-a*.47,54-a,30-a)
    body('49aed4',-58,-4,-54,-11,-47,-12,-37,-8,-20,-6,-12,-9,0,-12,17,-12,33,-8,44,-4,55,-3+v,51,7,25,17,0,21,-44,17,-56,12)
    body('367cb5',-59,9,-55,7,-43,10,-39,9,-28,12,-19,9,-10,8,12,9,44,2,55,1+v,46,9,23,18,-9,26,-44,19)
    oval('c2eae5',x-12,y+16,37,11)
    body(ivory,-59,8,-51,9,-47,7,-32,10,-11,13,17,12,40,7,31,13,15,19,-3,22,-31,22,-47,18,-56,13)
    for i in range(7): line('84b9d3',x-44+i*8,y+12+i%2,x-40+i*8,y+18,x-35+i*8,y+22)
    for i,j in [(-47,-11),(-43,-14),(-34,-10),(8,-7),(17,-4),(22,-9),(28,-5),(37,-2),(56,-7+v)]:
        star('aff9ea',x+i,y+j,1+(i%3==1))
    u=x-29
    if c(2*t)>.94: line(blue,u-5,y,u-3,y-3,u+3,y-3,u+5,y,w=2)
    else:
        oval('2c385e',u,y-1,4,5);oval('ffffff',u-1,y-3,1);line('89d3e6',u,y+2,u+1,y+2)
    oval('ff9287',u+7,y+6,6,2);line('e36970',u+5,y+5,u+4,y+7);line('e36970',u+8,y+5,u+7,y+7)
    line(blue,x-59,y+7,x-54,y+8,x-47,y+7,x-43,y+4,w=2)
    wings(x+3,y+3,t*.6,1)
    oval('2f7e99',x+2,y+6,9,7);oval('8ce8e7',x+1,y+4,9,7)
    for i in range(3): line(ivory,x+3+i*3,y+2,x+3+i*3,y+5)
    # The village is drawn directly on the whale, not pasted onto a background island.
    u,v=x-7,y-23
    oval('32785a',u,v,40,6);oval('bbe24a',u,v-3,38,5)
    for i in [-29,-20,16,29]: pine(u+i,v-4,16+i%11)
    blossom(u+19,v-1,11)
    box(blue,u-17,v-19,u+7,v-2);box(ivory,u-15,v-18,u+5,v-3)
    flag(u-5,v-30,t)
    poly(blue,u-22,v-16,u-5,v-34,u+12,v-16)
    poly('ce3d46',u-19,v-17,u-5,v-32,u+10,v-17)
    poly('ff7e48',u-10,v-26,u-5,v-32,u+10,v-17,u+1,v-17)
    oval('8e4054',u-5,v-22,4);oval('ffbe4c',u-5,v-22,3)
    line('8e4054',u-5,v-25,u-5,v-19);line('8e4054',u-8,v-22,u-2,v-22)
    line('ed9763',u-15,v-15,u+5,v-15)
    for j in [-12,-5,2]:
        box('8e4f57',u+j-2,v-13,u+j+2,v-7,2);box('ffbd46',u+j-1,v-12,u+j+1,v-9)
    meadow(u,v,35,t)


def isle(t,wide):
    sky(t)
    if wide:
        for x,y,r in [(34,46,28),(290,67,27),(82,72,13)]:
            y+=round(s(t+x*.07)*3)
            rock(x,y,r,t);pine(x-4,y-2,r);pine(x+5,y,r*.8);blossom(x-11,y,round(r*.31))
            crystal(x+11,y-2,4)
        birds(t,65,21);birds(t,268,24)
        whale(157+round(6*c(t)),74+round(4*s(2*t)),t)
        puff(66+round(c(t)*5),95+round(s(t*3)*5),t)
        puff(253+round(6*s(t)),49+round(5*c(t*2)),t+.2)
    else:
        y=91+round(c(t*2)*2)
        rock(79,y,58,t);pine(39,y-8,31);pine(47,y-10,40);pine(121,y-9,29)
        birds(t,110,23);blossom(111,y-5,16)
        flag(31,y-5,t);windmill(74,y-5,t)
        for j in range(5): oval('f1bd74',74+j*3,y-5+j*2,6+j,1)
        crystal(119,y-1,6);crystal(126,y,4);crystal(34,y,5)
        meadow(79,y,56,t)
        puff(40+round(11*c(t)),126+round(6*s(2*t)),t)
        for x,v in [(140,112),(17,69),(78,145),(125,130),(132,61),(24,32)]: star(ivory,x,v,2+round(1.5*c(t*3+x*.1)))


# Byte • the pocket-console courier and the night shift
jet='100e30';shell='fff1db';steel='a78abf';hot='f23882';gum='ff8999'
neon='39f7ff';spark='ecffff';violet='7044db';orange='ffba30'


def neoncity(t,wide):
    rng=random.Random(735)
    h=H-30
    grad('110d34','42217b',0,h//2);grad('42217b','fa478e',h//2,h)
    x,y=(243,35) if wide else (120,31)
    glow('f762cf',x,y,56,.54)
    for i in range(-24,25):
        a=(576-i*i)**.5
        if i<0 or i%5 not in [1,2]: line(mix('ffdd89','f32c93',(i+24)/48),x-a,y+i,x+a,y+i)
    for i in range(56):
        a=rng.randrange(W);b=rng.randrange(6,h-20)
        if hypot(a-x,b-y)>25:
            star(mix('46278c',neon,.51+.49*s(t*3+i)),a,b,round(2*max(0,s(3*t+i))**7))
    for layer,k in enumerate(['482684','281961','17133c']):
        a=-4
        while a<W:
            b=h-rng.randint(20,48)-round(abs(a-W/2)*.21)+layer*11
            r=rng.randint(11,26)
            box(k,a,b,a+r,h);box(k,a+1,b-4,a+r//2,b)
            line(k,a+4,b-15,a+4,b)
            if layer>0:
                oval(hot,a+4,b-15,1);glow(hot,a+4,b-15,6,.2+.18*c(4*t+a))
            edge=['8c49bf','9b40dc','5440a0'][layer]
            line(edge,a,b,a+r,b,a+r,h)
            for u in range(a+2,a+r-1,4):
                for v in range(b+3,h-2,6):
                    q=rng.choice([edge,k,k,'ff558c','6147c7','358eda'])
                    box(q,u,v,u+1,v+rng.choice([1,3]))
            if r>16:
                q=rng.choice([neon,hot,'ba64ff'])
                box(k,a+3,b+5,a+8,b+26);box(q,a+4,b+6,a+6,b+25)
                for j in range(3): line(k,a+4,b+10+j*5,a+6,b+10+j*5)
            a+=r+rng.randint(1,4)
    # Near rail runs faster than the arcades, in the opposite direction to the board.
    grad('271759','0b0c29',h,H)
    for j,k in [(0,jet),(2,'7130b6'),(3,hot),(7,jet),(10,'39329c'),(18,'57319c'),(26,'5130a0')]:
        line(k,0,h+j,W,h+j)
    for i in range(-3,W//32+4):
        u=round(32*(i+3*t))
        line('39247d',u,h+9,u+19,H,w=2)
        box('1e1452',u,h-2,u+3,h+6);line('9356ef',u+1,h-1,u+1,h+4)
    if wide:
        for i in range(30):
            a=round((rng.randrange(W+52)+(W+52)*t*(1+i%2))%(W+52)-50);b=rng.randrange(25,H)
            line(['9349d9','f458a9','427cce'][i%3],a,b,a+rng.randrange(6,42),b)
    else:
        for i in range(22):
            a=rng.randrange(W);b=round((rng.randrange(H)-H*t)%H)
            star([neon,hot,orange][i%3],a,b,round(2*max(0,c(t*2+i))))
        for sign in [1,-1]:
            x=0 if sign==1 else W-1
            for a,b in [(25,42),(35,19),(15,33)]:
                pts=[]
                for i in range(46): pts.extend((x+i*sign,b-i*.84+a*.58*s(i/90)))
                line(jet,*pts,w=2)


def hover(x,y,t,r,wide):
    if wide:
        for i,q in enumerate([hot,'8c57ff',neon]):
            line(q,x+5,y+i*3,x+r+round((1+.3*c(t*6+i))*r),y+i*3,w=2)
            line(spark,x+9,y+i*3,x+r,y+i*3)
        glow('6d60ff',x+r,y,24,.85)
    for k,h,w in [(jet,2,1),('6933b4',2,.94),('d457f7',1,.9),(spark,0,.84)]:
        oval(k,x,y+h,r*w,r*.12*w)
    for i in [-1,1]:
        a=x+i*round(r*.57)
        box(jet,a-r*.18,y-1,a+r*.18,y+8,3);box('4d3e99',a-r*.13,y+1,a+r*.13,y+6,1)
        z=round(r*((.21 if wide else .26)+.06*s(8*t+i)))
        poly(neon,a-5,y+6,a+5,y+6,a,y+6+z)
        poly(spark,a-3,y+6,a+3,y+6,a,y+3+z)
        glow(neon,a,y+7,round(.3*r),.64)
    box(jet,x-r*.31,y+1,x+r*.31,y+7,3)
    for j in range(5):
        a=x+round((j-2)*r*.1)
        box(mix('503594',neon,.55+.45*s(t*4-j/5)),a-1,y+3,a+1,y+5)


def earbot(x,y,t,sign,wide):
    lift=round(4*s(t*3+.1*sign))
    if wide:
        a=x+(26 if sign>0 else 10); b=y-13+round(lift*.48)
    else:
        a=x+sign*(10+round(6*c(t*2+.18*sign)));b=y-34+lift+(6 if sign>0 else 0)
    for q,i in [(jet,11),('744398',9),(shell,8),('ffffff',6)]:
        line(q,x,y,a,b,w=2*i);oval(q,a,b,i)
    for col,r,offset in [('d1407a',5,0),(gum,4,-1)]:
        for i in range(13):
            f=i*.04+.48
            u=x+(a-x)*f;v=y+(b-y)*f
            oval(col,u,v+offset,r)
    line('ffd0ad',a-2,b-3,a,b-4,a+2,b-4,w=2)
    if sign<0:
        for i in [0,4]:
            box(jet,a-11,b+3+i,a-5,b+6+i,1);line(orange,a-10,b+4+i,a-6,b+4+i)


def pixel_face(x,y,t):
    for sign in [-1,1]:
        a=x+sign*15;b=y
        if c(t*3)>.98 or (.49<t<.6 and sign==1):
            line(neon,a-6,b-4,a+2,b,a-6,b+3,w=3) if sign==1 else line(neon,a-5,b,a+5,b,w=3)
        elif .65<t<.82:
            heart(hot,a,b,1.65);heart(gum,a,b,1.15);line(shell,a-3,b-2,a-2,b-2)
        else:
            a+=round(2*s(t*2))
            box('255db1',a-5,b-8,a+5,b+6,5);box(neon,a-4,b-7,a+4,b+5,4)
            box(spark,a-2,b-6,a+1,b-3,1);line('3198e3',a-2,b+4,a+2,b+4)
            glow(neon,a,b,16,.32)
        for j in range(3):
            u=x+sign*22+3*j-3
            line(hot,u,b+7,u-1,b+10,w=2)
    if .21<t<.45:
        oval(neon,x,y+6,4);oval(jet,x,y+6,2);line(hot,x-1,y+8,x+1,y+8)
    else: line(neon,x-5,y+4,x-4,y+6,x-2,y+6,x,y+4,x+2,y+6,x+4,y+6,x+5,y+4,w=2)


def helmet(x,y,t,wide):
    for i in [1,-1]: earbot(x+17*i,y-17,t,i,wide)
    for k,a,b in [(jet,0,0),('57458f',3,1),(steel,4,3),(shell,5,5),('fffcf0',6,8)]:
        box(k,x-42+a,y-28+a//2,x+42-a,y+27-b,19-a//2)
    line('e3bad0',x-16,y-22,x-11,y-26,x+13,y-26,x+17,y-22)
    box(jet,x-8,y-25,x+8,y-22,1);line(hot,x-5,y-24,x+4,y-24)
    for i in [-1,1]:
        a=x+i*39
        for k,r in [(jet,0),('5b3695',2),(hot,4),(gum,6)]: box(k,a-10+r,y-13+r,a+10-r,y+14-r,8-r)
        box(jet,a-3,y-6,a+3,y+7,2);line(neon,a,y-4,a,y+4,w=2)
        line(orange,a-3,y-9,a+3,y-9)
    for k,a in [(steel,0),('553481',1),(jet,3),('1b1d49',5),('0c1435',6)]:
        box(k,x-36+a,y-21+a,x+36-a,y+21-a,16-a)
    for i in range(-12,14,3): line('181d44',x-27,y+i,x+27,y+i)
    line('6975b7',x-29,y-10,x-25,y-14,x-17,y-14,w=2)
    line('6a4084',x+19,y+14,x+26,y+14,x+29,y+11)
    pixel_face(x-4 if wide else x,y,t)


def sneakers(x,y,t):
    for k,i,j in [(jet,0,0),('9c518a',2,2),(gum,3,4),(shell,4,6)]:
        box(k,x-11+i,y-11+i,x+11-i,y+5-j,5-i//2)
    line(neon,x-7,y+2,x+7,y+2,w=2)
    box(jet,x-4,y-7,x+4,y-4,1);line(orange,x-2,y-6,x+2,y-6)


def bunny(x,y,t,wide):
    # The controller is its body; no status text or overlays are drawn on the display.
    by=y+(29 if wide else 36)
    for sign in [-1,1]:
        a=x+sign*14
        line(jet,a,by,a,by+18,w=10);line(violet,a,by,a,by+18,w=5)
        sneakers(a,by+18,t)
        u=x+sign*30;v=by+3+round(s(3*t)*2)
        if not wide and sign==1:
            q=max(0,c(2*t))**2;u+=round(7*q);v-=round(q*14)
        line(jet,x+sign*17,by,u,v,w=11);oval(jet,u,v,8);oval(steel,u,v,6);oval(shell,u,v-2,5)
        if sign==1 and not wide and c(t*2)>.7: oval(hot,u,v-1,3)
    for k,i in [(jet,0),('753b8e',2),(hot,4),(gum,6)]:
        box(k,x-25+i,by-16+i,x+25-i,by+13-i,10-i)
    a=x-11;b=by+1
    box(jet,a-6,b-2,a+6,b+2,1);box(jet,a-2,b-6,a+2,b+6,1)
    line('585496',a-4,b-1,a+3,b-1);line('585496',a,b-4,a,b+2)
    for j,k in [(-1,neon),(1,orange)]:
        a=x+11+j*4;b=by+1-j*2
        oval(jet,a,b,4);oval(k,a,b-1,2);line(spark,a-1,b-2,a,b-2)
    helmet(x,y,t,wide)


def drone(x,y,t,k,cat=False):
    if cat:
        for i in [-1,1]:
            poly(jet,x+i*5,y-9,x+i*19,y-26,x+i*21,y)
            poly(k,x+i*8,y-8,x+i*18,y-22,x+i*19,y)
            poly(gum,x+i*12,y-10,x+i*17,y-18,x+i*17,y-10)
    else:
        line(jet,x,y-13,x,y-22,w=3);oval(jet,x,y-23,6);oval(k,x,y-23,4);oval(spark,x-1,y-24,1)
    for i in [-1,1]:
        oval(jet,x+i*21,y+2,6,8);oval(k,x+i*21,y+2,4,5)
        oval(jet,x+i*9,y+16,6,7);oval(shell,x+i*9,y+16,4,4)
    for q,r in [(jet,0),(k,2),(spark,5),(jet,7)]: box(q,x-23+r,y-17+r,x+23-r,y+17-r,13-r)
    for i in [-1,1]:
        a=x+i*8-1
        if c(t*3)>.66: line(k,a-3,y,a,y-3,a+3,y,w=2)
        else: oval(k,a,y-1,2,4);oval(spark,a,y-2,1)
        line(gum,a-2,y+5,a+1,y+5,w=2)
    line(k,x-3,y+2,x-1,y+4,x+1,y+2)


def byte(t,wide):
    neoncity(t,wide)
    if not wide:
        x=80+round(3*s(t));y=72+round(3*c(2*t))
        glow('ac53ff',x,y,83,.43)
        hover(x,y+62,t,52,False)
        bunny(x,y,t,False)
        for i in range(4):
            f=(2*t+i*.25)%1;u=(17 if i%2 else 141)+round(6*s(f));v=131-round(105*f)
            r=s(f/2)
            if i%2: heart(hot,u,v,1.7*r);heart(gum,u,v,1.1*r)
            else: star('ffcf47',u,v,round(r*6));star(spark,u,v,round(r*3))
            glow('ff3796' if i%2 else orange,u,v,15,.44*r)
    else:
        for i,x in enumerate([48,157,260]):
            u=x+round(10*c(t+.21*i));v=round((3 if i==1 else 5)*s(t*2+i*.37))
            if i==1:
                for j in range(65):
                    b=round(61+v+s(j*.025-4*t)*j*.1-j*.14)
                    line('b12879',u+j,b,u+j,b+10);line(hot,u+j,b+1,u+j,b+7)
                    if j in (55,56,60,61): line(shell,u+j,b+1,u+j,b+7)
                hover(u,v+99,t,48,True);bunny(u,v+46,t,True)
            else:
                y=v+(57 if not i else 50)
                hover(u,y+25,t,29,True);drone(u,y,t+i*.14,orange if not i else neon,bool(i))
                heart(gum,u-23,y-22,1+.23*c(t*3));glow(hot,u-23,y-22,14,.28)


def frame(name,wide,n):
    init(320 if wide else 160,120 if wide else 160)
    globals()[name](n/N,wide)
    return im.resize((W*3,H*3), Image.Resampling.NEAREST)


def encode(name,wide,base):
    with av.open(str(base.with_suffix('.mp4')),'w',options={'movflags':'+faststart'}) as dest:
        st=dest.add_stream('libx264',rate=24)
        st.width,st.height=(960,360) if wide else (480,480)
        st.pix_fmt='yuv420p'; st.gop_size=48; st.thread_count=3
        st.options={'preset':'slow','crf':'14','tune':'animation','sc_threshold':'0'}
        for n in range(N):
            f=av.VideoFrame.from_image(frame(name,wide,n)); f.pts=n
            for pkt in st.encode(f): dest.mux(pkt)
        for pkt in st.encode(): dest.mux(pkt)


def check(name,wide,base):
    mp=base.with_suffix('.mp4'); jpg=Image.open(base.with_suffix('.jpg'))
    assert not np.any(np.asarray(frame(name,wide,0))!=np.asarray(frame(name,wide,N)))
    data=mp.read_bytes(); assert data.index(b'moov')<data.index(b'mdat')
    with av.open(str(mp)) as f:
        st=f.streams.video[0]
        assert len(f.streams)==1 and st.name=='h264' and st.pix_fmt=='yuv420p'
        assert st.duration*st.time_base==8 and st.average_rate==24 and st.frames==N
        assert jpg.size==(st.width,st.height)==((960,360) if wide else (480,480))
        keys=[]; motion=[]; prev=None
        for n,a in enumerate(f.decode(video=0)):
            assert a.pts*st.time_base*24==n
            if a.key_frame: keys.append(n)
            arr=a.to_ndarray(format='gray').astype(np.int16)
            if prev is not None: motion.append(np.abs(arr-prev).mean())
            else: first=arr
            prev=arr
        assert n+1==N and max(np.diff(keys+[N]))<=48
        print(base.name,jpg.size,round(len(data)/1e6,3),'MB',keys,'motion mean/max/seam',np.round([np.mean(motion),max(motion),np.abs(prev-first).mean()],2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--proof',action='store_true',help='write preview PNGs to .art/pixel/')
    modes.add_argument('--check',action='store_true',help='check existing videos without rendering')
    parser.add_argument('themes',nargs='*',metavar='THEME',help='mocha, isle, byte')
    args=parser.parse_args()
    available=('mocha','isle','byte')
    if not set(args.themes).issubset(available):
        parser.error('Choose from: '+', '.join(available))
    if args.proof:
        WORK.mkdir(parents=True,exist_ok=True)
    elif not args.check:
        OUT.mkdir(parents=True,exist_ok=True)
    for theme in args.themes or available:
        for wide in (False,True):
            base=OUT/(theme+('-tall' if wide else '-square'))
            if args.proof:
                frame(theme,wide,26).save(WORK/(base.name+'.png'))
                frame(theme,wide,113).save(WORK/(base.name+'-b.png'))
            else:
                if not args.check:
                    frame(theme,wide,26).save(base.with_suffix('.jpg'),quality=97,subsampling=0)
                    encode(theme,wide,base)
                check(theme,wide,base)
