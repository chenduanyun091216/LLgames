"""Foreground machinery, firing feedback and work signals for the vehicle sorties."""
import math

from ...asset_loader import image_asset
from ...render import Draw
from .art import sprite
from .hud import AMBER, DANGER, MINT, panel, text
from .pose import hero_asset
from .vehicle_sorties import (GUN_BARGES, HARBOR_EXIT, LANDING_DX, LANDING_DY, LIFE_RAFTS, LIFTS,
                              LOCKS, NETS, ROOFS, TRAIN_EXIT, WATER_MINES, YARDS, clamp)

IRON = (43, 50, 54)
PLATE = (112, 103, 79)
EDGE = (187, 177, 142)
RUST = (157, 84, 43)
SIGNAL = (249, 182, 63)


def pic(s, name, x, floor, width, height, reverse=False):
    sprite(s, image_asset('modes/run_gun/' + name + '.png'), x, floor, width, height, reverse)


def sign(s, x, y, label, color=AMBER):
    width = len(label) * 14 + 18
    panel(s, (x-width/2, y, width, 23), color)
    text(s, label, x, y + 2, 13, color, center=True)


def gear(s, health, maximum, coin, label):
    panel(s, (18, 75, 140, 30), coin)
    text(s, label, 26, 80, 14, coin)
    for i in range(maximum):
        Draw.rect(s, coin if i < health else IRON, (83+i*12, 83, 9, 11), border_radius=2)


def girder(s, x, y, width, height=18, tint=PLATE):
    Draw.rect(s, IRON, (x, y, width, height))
    for dx in range(2, int(width) - 2, 24):
        Draw.line(s, tint, (x+dx,y+height-2), (x+min(width-2,dx+15),y+2), 3)
    Draw.rect(s, EDGE, (x, y, width, 3))
    Draw.rect(s, tint, (x, y+height-3, width, 3))


def stripe(s, x, y, w, h):
    Draw.rect(s, IRON, (x, y, w, h))
    for d in range(2, int(w)-7, 14):
        Draw.polygon(s, SIGNAL, ((x+d,y+h-1),(x+d+5,y+h-1),(x+d+11,y+1),(x+d+6,y+1)))


def beacon(s, x, y, tint, t):
    Draw.line(s, IRON, (x,y+1), (x,y+12), 4)
    Draw.circle(s, tint, (x,y), 5)
    if (t//15)%2 == 0:
        Draw.circle(s, tint, (x,y), 9, 1)


def aimpoint(s, x, y, hp, color=DANGER):
    Draw.circle(s, IRON, (x, y), 17)
    Draw.circle(s, color, (x, y), 14, 3)
    Draw.line(s, color, (x-21,y), (x-9,y), 2)
    Draw.line(s, color, (x+9,y), (x+21,y), 2)
    for i in range(hp):
        Draw.rect(s, color, (x - (hp*5)/2+i*5, y+22, 4, 3))


def ordnance(s, episode, cam):
    for x, y, _ in episode.shells:
        x -= cam
        Draw.line(s, (210,115,39), (x-25,y), (x,y), 5)
        Draw.line(s, (255,223,131), (x-11,y), (x+5,y), 4)
    x,y,t = episode.spark
    age = episode.clock - t
    if age < 24:
        radius = 8 + age*1.6
        Draw.circle(s, SIGNAL, (x-cam,y), radius, 2)
        for i in range(9):
            angle = i * .698 + .2
            p = (math.cos(angle),math.sin(angle))
            Draw.line(s, (252,211,128), (x-cam+p[0]*radius,y+p[1]*radius),
                      (x-cam+p[0]*(radius+8),y+p[1]*(radius+8)), 2)


def avatar(s, episode, x, y, facing=1):
    pose = 'run' if episode.clock//9%2 else 'idle'
    image = image_asset(hero_asset(getattr(episode, 'operator', None), pose))
    sprite(s, image, x, y, 55, 69, facing<0)


def water(s, cam, t):
    scroll = (cam*.26 + t*.11) % 1040
    for x in (520-scroll,1560-scroll):
        if -520 < x < 1480:
            pic(s,'sortie_water',x,564,1040,405)
    for i in range(28):
        y = 173 + (i*47)%363
        x = (i*127 - cam*.66 + math.sin(t/48+i)*14) % 1010 - 24
        col = (84,130,131) if i%3 else (122,161,153)
        Draw.line(s, col, (x,y),(x+10+i%18,y-1),1+i%2)
    girder(s, 0, 159, 960, 10)
    for i in range(-1, 8):
        x = i*174 - cam%174
        Draw.rect(s, (73,75,71), (x,152,6,28))
        Draw.circle(s, (37,47,47), (x+3,175), 8, 3)


def launch(s, e):
    if e.phase == 'dock':
        water(s, 0, e.clock)
        girder(s, 0, 449, 820, 53)
        pic(s,'sortie_boat',815,459,237,106)
        pic(s,'crate',68,450,84,78)
        Draw.rect(s, IRON, (353,375,66,74), 4)
        if not e.pilot:
            pic(s,'water_low',385,448,41,52)
        else:
            pic(s,'water_run',max(385, e.x-44),449,40,53)
        if e.lock_hp:
            for x in range(359,416,13):
                Draw.line(s,PLATE,(x,377),(x,447),4)
            aimpoint(s,384,412,e.lock_hp)
        sign(s,385,341,'驾驶员' if e.lock_hp else '驾驶员已获救' if e.pilot else '交互救援',
             MINT if not e.lock_hp else AMBER)
        sign(s,794,314,'装甲巡逻艇', MINT if e.pilot else AMBER)
        avatar(s,e,e.x,449,e.facing)
        if e.lock_hp < 3 and e.clock-e.shot_at < 7:
            Draw.line(s,AMBER,(e.x+22*e.facing,414),(384,412),2)
        ordnance(s,e,0)
        return

    cam = clamp(e.x-244,0,HARBOR_EXIT-750)
    water(s,cam,e.clock)
    for wx,gap in NETS:
        x = wx-cam
        if -22 < x < 980:
            for a,b in ((169,gap-54),(gap+54,480)):
                Draw.line(s, (181,145,105), (x,a),(x,b),3)
                for y in range(int(a),int(b),14):
                    Draw.line(s, (99,107,92), (x-5,y),(x+5,min(b,y+8)),2)
                    Draw.circle(s, RUST, (x,y),4)
            for y in (gap-54,gap+54):
                beacon(s,x,y,MINT,e.clock)
    for i,(wx,wy) in enumerate(WATER_MINES):
        x = wx-cam
        if not -25 < x < 985 or i in e.cleared_mines:
            continue
        y = wy+2*math.sin(e.clock/12+i)
        Draw.ellipse(s, (29,44,47), (x-18,y+4,35,11))
        for n in range(6):
            dx,dy = math.cos(n*math.pi/3),math.sin(n*math.pi/3)
            Draw.line(s, EDGE,(x+dx*7,y+dy*7),(x+dx*15,y+dy*15),3)
        Draw.circle(s,IRON,(x,y),10)
        Draw.circle(s,DANGER,(x-2,y-3),3)
    for i,(wx,wy) in enumerate(LIFE_RAFTS):
        x = wx-cam
        if i not in e.rescued and -55 < x < 1015:
            Draw.ellipse(s,RUST,(x-27,wy-5,54,14))
            pic(s,'water_low',x,wy+1,26,31)
            sign(s,x,wy-59,'交互救援',MINT)
    for i,(wx,wy) in enumerate(GUN_BARGES):
        x=wx-cam
        if -65 < x < 1025 and e.barge_hp[i]:
            Draw.polygon(s,IRON,((x-55,wy+7),(x+56,wy+7),(x+40,wy+22),(x-36,wy+22)))
            stripe(s,x-45,wy+4,88,9)
            pic(s,'turret',x,wy+7,64,47,True)
            if (e.clock+i*39)%138 > 105:
                beacon(s,x-24,wy-15,DANGER,e.clock)
    for x,y,dx,dy,_ in e.incoming:
        Draw.line(s,DANGER,(x-cam-dx*3,y-dy*3),(x-cam,y),4)
    if e.lock < len(LOCKS):
        wx,pins = LOCKS[e.lock]
        x = wx-cam
        if -30 < x < 1020 and pins:
            for y in range(170,468,43):
                Draw.rect(s, PLATE, (x-12,y,27,40),border_radius=3)
                Draw.line(s, EDGE, (x-8,y+4),(x+10,y+4),2)
            for i,y in enumerate(pins):
                if e.bolts[i]:
                    aimpoint(s,x,y,e.bolts[i])
                else:
                    Draw.line(s, MINT,(x-7,y),(x+7,y),3)
        elif not pins:
            if x-81<1000:
                buoy_x,buoy_y = x-130,388
                if e.tow:
                    buoy_x,buoy_y = e.x-cam+98,e.y+8
                    Draw.line(s, EDGE,(e.x-cam+46,e.y+9),(buoy_x,buoy_y),3)
                Draw.polygon(s, RUST, ((buoy_x-50,buoy_y-6),(buoy_x+48,buoy_y-8),
                                        (buoy_x+30,buoy_y+12),(buoy_x-39,buoy_y+12)))
                beacon(s,buoy_x,buoy_y-17,AMBER,e.clock)
                if not e.tow:
                    sign(s,buoy_x,buoy_y-61,'交互挂缆')
            bollard = x-595
            if -30 < bollard < 1000:
                Draw.rect(s, RUST,(bollard-15,226,30,18),border_radius=4)
                beacon(s,bollard,217,AMBER,e.clock)
                sign(s,bollard,185,'系缆柱')
    if e.lock == len(LOCKS):
        beacon(s,HARBOR_EXIT-cam,292,MINT,e.clock)
    bx,by = e.x-cam,e.y
    for i in range(3):
        Draw.line(s,(126,171,170),(bx-28,by+14+i*4),(bx-75-i*11,by+15+i*6),2)
    if not e.hurt or e.clock%7 < 5:
        pic(s,'sortie_boat',bx,by+19+math.sin(e.clock/13)*1.5,157,70)
    ordnance(s,e,cam)
    gear(s,e.hull,5,MINT,'船体')
    sign(s,850,78,f'水闸 {e.lock} / 3',MINT)


def truss_load(s,x,y,kind,carrying=False):
    if kind == 1:
        Draw.polygon(s,RUST,((x-38,y+23),(x-32,y+6),(x-13,y+14),(x-8,y+2),
                               (x+7,y+16),(x+32,y+8),(x+43,y+27)))
    else:
        girder(s,x-49,y+15,98,18 if kind!=2 else 25)
    Draw.line(s,EDGE,(x-28,y+16),(x,y),2)
    Draw.line(s,EDGE,(x,y),(x+28,y+16),2)
    Draw.circle(s, MINT if carrying else AMBER,(x,y),7,2)


def crane(s,e):
    # Columns hang from a single continuous rail. The hoist and its load cast
    # shadows down into the open industrial well.
    if e.phase in ('repair','service','cross'):
        girder(s,0,427 if e.phase=='service' else 432,960,39)
        if e.phase == 'repair':
            for i,(x,name) in enumerate(((548,'工具架'),(194,'配电箱'),(832,'操纵台'))):
                Draw.rect(s, IRON,(x-24,389,49,43),border_radius=4)
                stripe(s,x-22,417,44,8)
                beacon(s,x,380,MINT if i < e.repair else SIGNAL,e.clock)
                sign(s,x,342,name,MINT if i == e.repair else AMBER)
            pic(s,'sortie_hoist',844,333,151,96)
        else:
            service = e.phase=='service'
            upper = 304 if service else 306
            girder(s,36,upper,865,18)
            for lx in ((218,753) if service else (186,767)):
                for ex in (-11,11):
                    Draw.line(s,PLATE,(lx+ex,upper-9),(lx+ex,430),4)
                for y in range(upper-3,430,14):
                    Draw.line(s,EDGE,(lx-10,y),(lx+10,y),3)
            if service:
                # The amber main pipe links all three repair stations.
                Draw.line(s,PLATE,(118,410),(118,351),9)
                Draw.line(s,PLATE,(118,351),(835,351),9)
                Draw.line(s,PLATE,(519,351),(519,288),8)
                Draw.line(s,PLATE,(835,351),(835,412),8)
                for i,(x,y,name) in enumerate(((118,427,'阀芯箱'),(519,304,'液压泵'),(835,427,'回油阀'))):
                    col=MINT if i<=e.service else EDGE
                    Draw.rect(s,IRON,(x-19,y-28,38,28),border_radius=4)
                    Draw.circle(s,col,(x,y-24),11,3)
                    Draw.line(s,col,(x-8,y-30),(x+8,y-18),2)
                    sign(s,x,y-69,name,col)
            else:
                for i,x in enumerate((398,699)):
                    color = MINT if e.jacks[i] else AMBER
                    Draw.line(s,color,(x-8,299),(x+(10 if e.jacks[i] else -14),276),5)
                    sign(s,x,243,'已锁紧' if e.jacks[i] else '承重销',color)
                for x in (258,620):
                    Draw.line(s,EDGE,(x,322),(x-45,431),3)
                    Draw.line(s,EDGE,(x,322),(x+46,431),3)
                pic(s,'rail_cart',e.cart,433,88,42)
                sign(s,e.cart,367,'满载试车',MINT)
                beacon(s,895,396,MINT,e.clock)
        avatar(s,e,e.x,e.y)
        return
    px,py,tx,ty,mast,clearance,name = LIFTS[e.lift]
    for x in (160,480,800):
        pic(s,'terrain_steel',x,548,322,107)
    girder(s,0,117,960,22)
    for x in (36,912):
        Draw.rect(s, PLATE,(x,136,12,316))
        for y in range(145,445,35):
            Draw.line(s,EDGE,(x-5,y),(x+15,y+18),3)
    for x,y in ((px,py),(tx,ty)):
        Draw.rect(s,IRON,(x-66,y+34,132,454-y))
        pic(s,'terrain_steel',x,462,127,max(26,430-y))
        girder(s,x-68,y+30,136)
    Draw.rect(s,PLATE,(mast-21,clearance+38,42,450-clearance-38))
    pic(s,'terrain_steel',mast,449,40,450-clearance-38)
    stripe(s,mast-28,clearance+34,56,11)
    for x in range(mast-70,mast+76,19):
        Draw.line(s,AMBER,(x,clearance),(x+8,clearance),1)
    if e.lift == 1:
        Draw.polygon(s, RUST,((tx-58,ty+7),(tx+61,ty+7),(tx+32,ty+44),(tx-29,ty+44)))
    if not e.carry:
        sign(s,tx,ty+56,'废料斗' if e.lift==1 else '桥台定位',MINT)
    if not e.carry:
        truss_load(s,px,py,e.lift)
        sign(s,px,py-40,name)
    Draw.line(s,EDGE,(e.x-3,149),(e.x-3,e.y-2),2)
    Draw.line(s,IRON,(e.x+3,149),(e.x+3,e.y-2),2)
    pic(s,'sortie_hoist',e.x,158,103,66)
    Draw.circle(s,SIGNAL,(e.x,e.y-1),8,3)
    if e.carry:
        truss_load(s,e.x,e.y,e.lift,True)
        ready = e.at_landing()
        Draw.rect(s,MINT,(tx-LANDING_DX,ty-LANDING_DY,LANDING_DX*2,LANDING_DY*2),3 if ready else 1,3)
        Draw.line(s,MINT,(tx-7,ty),(tx+7,ty),2)
        Draw.line(s,MINT,(tx,ty-7),(tx,ty+7),2)
        sign(s,tx,ty+56,'交互 · 落钩' if ready else '吊钩对准十字',MINT)
    sign(s,850,76,f'吊装 {e.lift+1} / 4',MINT)


def train(s,e):
    if e.phase=='roofs':
        cam=clamp(e.x-230,0,325)
        for i,(a,b) in enumerate(ROOFS):
            l,r=a-cam,b-cam
            if l > 970 or r < -20:
                continue
            Draw.rect(s, RUST if i%2 else PLATE,(l,352,b-a,80),border_radius=7)
            pic(s,'terrain_steel',(l+r)/2,429,b-a-4,74)
            girder(s,l,351,b-a,13)
            for x in range(a+35,b-20,66):
                Draw.rect(s,IRON,(x-cam,376,25,19),border_radius=3)
                Draw.circle(s,IRON,(x-cam+8,435),17)
                Draw.circle(s,PLATE,(x-cam+8,435),10,3)
        pic(s,'sortie_engine',1074-cam,356,164,75)
        sign(s,1050-cam,246,'夺取驾驶室',MINT if not e.cab_hp else AMBER)
        if e.cab_hp:
            aimpoint(s,1050-cam,319,e.cab_hp)
        avatar(s,e,e.x-cam,e.y)
        girder(s,0,454,960,17)
        return
    cam=clamp(e.x-238,0,TRAIN_EXIT-758)
    for i in range(-1,6):
        x=i*246-cam%246
        pic(s,'terrain_masonry',x,542,49,228)
        girder(s,x-125,327,248,21)
        girder(s,x-125,431,248,17)
        Draw.line(s,PLATE,(x-117,348),(x-14,395),5)
        Draw.line(s,PLATE,(x+117,348),(x+14,395),5)
    for i in range(-1,6):
        x=i*264-cam%264
        pic(s,'terrain_rock',x+132,546,266,76)
    for y in (299,405):
        for i in range(-1,32):
            x=i*35-cam%35
            Draw.line(s,(103,78,55),(x-3,y+18),(x+6,y+34),6)
        for ry in (y+19,y+29):
            Draw.line(s, IRON,(0,ry+2),(960,ry+2),5)
            Draw.line(s, EDGE,(0,ry),(960,ry),2)
    if e.yard<len(YARDS):
        gate,name=YARDS[e.yard]
        g=gate-cam
        j=g-700
        if -460 < j < 1000:
            for dy in (18,28):
                Draw.line(s,EDGE,(j,299+dy),(j+330,405+dy),3)
                Draw.line(s,EDGE,(j,405+dy),(j+330,299+dy),3)
            beacon(s,j+14,272,SIGNAL,e.clock)
            sign(s,j+109,225,'道岔   ↑  上轨   ↓  下轨')
        if -165<g<1025:
            pic(s,'rail_cart',g+69,322,156,69)
            aimpoint(s,g,286,max(0,4-e.hit))
            lower = e.x-cam+77 if e.hitched else g-12
            Draw.rect(s, RUST,(lower-15,381,43,42),border_radius=4)
            stripe(s,lower-16,383,45,12)
            if e.hitched:
                Draw.line(s,SIGNAL,(e.x-cam+42,404),(lower,397),3)
            beacon(s,g-12,350,DANGER if not e.hitched else MINT,e.clock)
        if e.lane==0 and gate-780<e.x<gate-170:
            sx=g-60-(e.clock%156)*6
            Draw.line(s,DANGER,(sx,285),(sx+23,285),4)
    bx=e.x-cam
    if not e.hurt or e.clock%7<5:
        pic(s,'sortie_engine',bx,e.y+22,158,72)
        if e.shielded:
            Draw.polygon(s,PLATE,((bx+47,e.y+9),(bx+69,e.y+7),(bx+64,e.y-29),(bx+52,e.y-20)))
            Draw.line(s,MINT,(bx+64,e.y-29),(bx+69,e.y+7),3)
    if e.fast:
        for i in range(3):
            Draw.line(s,SIGNAL,(bx-45-i*8,e.y+16+i*2),(bx-67-i*9,e.y+15+i*2),2)
    ordnance(s,e,cam)
    gear(s,e.armor,4,AMBER,'装甲')
    sign(s,846,78,f'编组 {e.yard} / 4',MINT)
