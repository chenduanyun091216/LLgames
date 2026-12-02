"""Local scene layers for the glacier passage and the lighthouse chart."""
import math
from functools import lru_cache

import pygame

from ...asset_loader import image_asset
from ...arcade import flipped
from ...render import Draw
from .hud import AMBER, DANGER, MINT, TEXT, bar, panel, text
from .summit_sorties import (CALLS, CHANNELS, CONFIRM_TICKS, FINISH, FORKS, GATE_X, HARBOR,
                             LANES, SCOUTS, SIGNAL_RADIUS, SLED, cave_floor)


ICE = (154, 230, 248)
SNOW = (221, 241, 241)
NIGHT = (23, 50, 75)


def placed(surface, path, x, foot, w, h, reverse=False):
    asset = 'props/water_idle.png' if path == 'water_idle' else f'modes/run_gun/{path}.png'
    image = image_asset(asset, (surface.length(w), surface.length(h)))
    if image is not None:
        if reverse:
            image = flipped(image)
        surface.blit_pixels(image, image.get_rect(midbottom=surface.point((x, foot))))
    return image is not None


def ridge(surface, points, bottom=540):
    Draw.polygon(surface, (53, 101, 146), [*points, (points[-1][0], bottom), (points[0][0], bottom)])
    Draw.lines(surface, ICE, False, points, 5)


@lru_cache(maxsize=16)
def ice_sheet(w, h, cave):
    # Compress the pack-ice texture in perspective and glaze it with snow.
    tile = image_asset('modes/run_gun/terrain_ice.png', (w,h))
    if tile is None:
        return None
    tile = tile.copy()
    glaze = pygame.Surface((w,h),pygame.SRCALPHA)
    glaze.fill((115,163,177,118) if cave else (203,228,235,149))
    tile.blit(glaze,(0,0))
    return tile


@lru_cache(maxsize=64)
def icy_outcrop(width, height, lit):
    shape = pygame.Surface((width,height),pygame.SRCALPHA)
    outline = [(0,height-1),(width*.08,height*.71),(width*.28,height*.45),
               (width*.54,1),(width*.65,height*.14),(width*.82,height*.57),(width-1,height-1)]
    pygame.draw.polygon(shape,'white',outline)
    name = 'terrain_ice' if lit else 'terrain_rock'
    grain = image_asset('modes/run_gun/'+name+'.png',(width,height))
    if grain is not None:
        shape.blit(grain,(0,0),special_flags=pygame.BLEND_RGBA_MULT)
    pygame.draw.lines(shape,ICE if lit else (151,187,201),False,outline[:5],max(1,width//21))
    return shape


@lru_cache(maxsize=12)
def icicle(width,height):
    return pygame.transform.flip(icy_outcrop(width,height,True),False,True)


def shard(surface, x, y, size, lit=False):
    width, height = surface.length(2*size), surface.length(size*1.65)
    block = icy_outcrop(width,height,lit)
    surface.blit_pixels(block,block.get_rect(midbottom=surface.point((x,y))))


def seated(surface, role, x, seat, width, height):
    rider = image_asset(f'modes/run_gun/{role}_low.png', (surface.length(width),surface.length(height)))
    if rider is not None:
        upper = rider.subsurface((0,0,rider.get_width(),round(rider.get_height()*.86)))
        surface.blit_pixels(upper,upper.get_rect(midbottom=surface.point((x,seat))))


def sled(surface, x, y, crew, driver=None):
    if crew == 2:
        # The second rescued scout travels in a canvas rescue pulk behind the hitch.
        Draw.lines(surface,(192,165,114),False,((x-56,y-6),(x-65,y-3),(x-75,y-6)),2)
        Draw.lines(surface,SNOW,False,((x-126,y+2),(x-85,y+2),(x-72,y-3)),3)
        Draw.polygon(surface,(156,80,43),((x-125,y-13),(x-78,y-12),(x-72,y-18),(x-80,y-1),(x-121,y-1)))
        seated(surface,'ice',x-98,y-9,25,30)
        Draw.line(surface,AMBER,(x-118,y-8),(x-80,y-7),2)
    if not placed(surface, 'sortie_sled', x, y+7, 132, 59):
        Draw.polygon(surface,(105,52,42),((x-54,y-22),(x+28,y-26),(x+56,y-12),(x+47,y),(x-47,y)))
        Draw.polygon(surface,(229,144,64),((x-52,y-22),(x+31,y-35),(x+52,y-20),(x-32,y-10)))
        Draw.lines(surface,SNOW,False,((x-58,y+5),(x+46,y+5),(x+65,y-4)),4)
    if crew:
        seated(surface,'ice',x-40,y-36,28,34)
    if driver:
        seated(surface,driver,x-19,y-27,34,43)


def status(surface, message):
    width = min(420, max(152, len(message)*17+30))
    panel(surface, (480-width/2, 82, width, 28), MINT)
    text(surface, message, 480, 86, 15, MINT, center=True)


def ice_rescue(surface, scene):
    cam = max(0, min(SLED-620, scene.x-285))
    placed(surface,'route_glacier',650-cam*.62,407,370,278)
    points = [(x, cave_floor(x+cam)) for x in range(-20, 991, 38)]
    ridge(surface, points)
    for i in range(9):
        px = (i*197+23 - cam*.52) % 1100 - 75
        shard(surface, px, 503+(i%3)*8, 18+i%4*6)
    for i, site in enumerate(SCOUTS):
        px, y = site - cam, cave_floor(site)
        if not -80 < px < 1040:
            continue
        if scene.saved[i]:
            Draw.line(surface, MINT, (px-11,y-12), (px-2,y-4), 3)
            Draw.line(surface, MINT, (px-2,y-4), (px+16,y-25), 3)
            continue
        placed(surface, 'ice_low', px, y, 41, 55)
        if scene.shells[i]:
            shard(surface, px-21, y, 29, True)
            shard(surface, px+19, y, 30, True)
            for n in range((3,4)[i] - scene.shells[i] + 1):
                dx = -20 + n*12
                Draw.lines(surface, NIGHT, False, ((px+dx,y-32),(px+dx+7,y-23),(px+dx-3,y-12)), 2)
            bar(surface, (px-27,y-88,54,5), scene.shells[i]/(3,4)[i], ICE)
        text(surface, 'SOS' if scene.shells[i] else '交互救出', px, y-81, 14, AMBER, center=True)
    sled(surface, SLED-cam, cave_floor(SLED), sum(scene.saved))
    if all(scene.saved):
        text(surface, '交互上车', SLED-cam, cave_floor(SLED)-69, 16, AMBER, center=True)
    px, y = scene.x-cam, cave_floor(scene.x)-scene.z
    operator = getattr(scene,'operator','fisher')
    pose = 'run' if scene.clock//12%2 else 'idle'
    placed(surface, f'{operator}_{pose}', px, y, 49, 61, scene.facing<0)
    if scene.recoil:
        target = next((site for i,site in enumerate(SCOUTS) if not scene.saved[i]
                       and -19 < (site-scene.x)*scene.facing < 132), None)
        end = (target-cam,cave_floor(target)-33) if target is not None else (px+scene.facing*127,y-27)
        Draw.line(surface, AMBER, (px+scene.facing*13,y-27), end, 2)


def snow_run(surface, scene):
    # The upper/lower passages use distinct formations after each signed fork.
    cave = scene.forks[1] if scene.distance > FORKS[1] else scene.forks[0]
    track = (86, 134, 161) if cave == 1 else (123,169,194)
    if cave == 1:
        # Ice buttresses sweep past at a slower speed deep in the lower gorge.
        px = 765-(scene.distance*.29)%1060
        for dx in (0,1060):
            placed(surface,'route_glacier',px+dx,290,314,219)
    Draw.rect(surface,track,(0,282,960,258))
    sheet = ice_sheet(surface.length(456),surface.length(258),cave == 1)
    if sheet is not None:
        offset = -int(scene.distance)%456
        for x in range(offset-456,960,456):
            surface.blit_pixels(sheet,surface.point((x,282)))
    for i,y in enumerate(LANES):
        for j in range(11):
            px = (j*104-scene.distance*(.45+.18*i))%1050-46
            Draw.line(surface,(177,215,225),(px,y+21+i*2),(px+34,y+20+i*2),2)
        for j in range(10):
            px = (j*141 - scene.distance)%1280 - 135
            Draw.lines(surface,(206,231,236),False,
                       ((px,y+12),(px+16,y+9),(px+54,y+7),(px+81,y+8)),2)
    front = [(x,489+9*math.sin((x+scene.distance*.92)/89)+6*math.sin((x+scene.distance*.92)/39))
             for x in range(-24,991,27)]
    ridge(surface,front)
    for i in range(12):
        px = (i*93-scene.distance*1.14)%1100-70
        Draw.line(surface,(101,160,188),(px,518),(px+22,510),3)
    if cave == 1:
        roof = [(x,73+12*math.sin((x+scene.distance*.3)/96)+5*math.sin((x+scene.distance*.3)/27))
                for x in range(-25,995,25)]
        Draw.polygon(surface,(44,84,111),[(-25,0),(975,0),*roof[::-1]])
        Draw.lines(surface,(157,206,217),False,roof,2)
    for i in range(9):
        px = (i*135-scene.distance*.3)%1120-75
        if cave == 1:
            top=68+12*math.sin((px+scene.distance*.3)/96)+5*math.sin((px+scene.distance*.3)/27)
            hanging=icicle(surface.length(25+4*(i%3)),surface.length(36+12*(i%4)))
            surface.blit_pixels(hanging,hanging.get_rect(midtop=surface.point((px,top))))
        else:
            shard(surface, px, 285, 11+(i%3)*4)
    for marker in FORKS:
        px = 184+marker-scene.distance
        if -130 < px < 998:
            Draw.line(surface, AMBER, (px,255), (px,426), 3)
            text(surface,'上 · 崖脊',px,242,14,SNOW,center=True)
            text(surface,'下 · 冰洞',px,436,14,AMBER,center=True)
    for x, lanes, kind in scene.obstacles():
        px = 184+x-scene.distance
        if not -65 < px < 1025 or x in scene.broken:
            continue
        for lane in lanes:
            y = LANES[lane]
            if kind == 'gap':
                Draw.polygon(surface, (12,40,66), ((px-19,y-9),(px+28,y-10),(px+20,y+4),
                             (px+30,y+10),(px+10,y+18),(px-34,y+18),(px-14,y+2)))
                Draw.lines(surface, SNOW, False, ((px-34,y+18),(px-14,y+2),(px-19,y-9)),3)
            elif kind == 'wall':
                shard(surface,px,y+3,22,True)
                Draw.lines(surface,NIGHT,False,((px+3,y-30),(px-4,y-21),(px+6,y-15),(px,y-6)),2)
            elif kind == 'rock':
                shard(surface,px,y+4,24)
            else:
                Draw.rect(surface,(65,81,72),(px-15,y-23,31,22),border_radius=3)
                Draw.rect(surface,AMBER,(px-15,y-23,31,22),2,3)
                Draw.line(surface,MINT,(px-6,y-12),(px+6,y-12),3)
                Draw.line(surface,MINT,(px,y-18),(px,y-6),3)
                text(surface,'减速取箱',px,y-43,12,AMBER,center=True)
    dark = (202, 230, 237)
    for i in range(21):
        px = (i*89-scene.clock*(4+i%4))%1020-30
        py = 142+(i*67+scene.clock//6)%290
        Draw.line(surface,dark,(px,py),(px-13,py+4),1)
    y = scene.lane_y
    Draw.ellipse(surface,(74,116,145),(134,y+2,96,10))
    if not scene.stumble or scene.clock//6%2:
        sled(surface,184,y-scene.z,2,driver=getattr(scene,'operator','fisher'))
    if scene.recoil:
        Draw.line(surface, AMBER, (222,y-scene.z-19),(340+scene.recoil*8,y-scene.z-20), 3)
    text(surface, f'滑橇 {scene.hp}/3   ·   {int(scene.speed*18)} km/h', 21, 83, 16, SNOW, True)
    bar(surface,(22,109,152,6),scene.distance/FINISH,ICE)


def glacier(surface, scene):
    if scene.phase == 'rescue':
        ice_rescue(surface,scene)
    else:
        snow_run(surface,scene)
    if scene.clock < scene.notice_until:
        status(surface,scene.notice)


def vessel(surface, x, y, idx, heading=0., moving=False):
    cosine, sine = math.cos(heading), math.sin(heading)

    def point(dx, dy):
        return x + dx*cosine - dy*sine, y + dx*sine + dy*cosine

    tint = ((186, 158, 108), (179, 205, 194), (156, 174, 198))[idx]
    if moving:
        for dy in (-7, 7):
            Draw.line(surface,(88,156,168),point(-20,dy),point(-43,dy*1.85),2)
    Draw.polygon(surface, (22,43,54), (point(-22,-9),point(12,-10),point(29,0),point(12,10),point(-22,9)))
    Draw.polygon(surface, tint, (point(-20,-7),point(11,-8),point(24,0),point(11,8),point(-20,7)))
    Draw.polygon(surface,(55,83,99),(point(-8,-5),point(4,-5),point(4,5),point(-8,5)))
    Draw.line(surface,AMBER,point(-6,-4),point(1,-4),2)
    for i in range(idx+1):
        Draw.circle(surface,SNOW,point(-16+i*6,2),2)


def reef(surface,x,base,tip,seed):
    n=max(3,int(abs(tip-base)/13))
    left,right=[],[]
    for i in range(n+1):
        t=i/n
        y=base+(tip-base)*t
        middle=x+11*math.sin(t*8+seed)*(1-t)
        breadth=(34+13*math.sin(t*12+seed*2))*(1-t)**.48+2
        left.append((middle-breadth+4*math.sin(i*3+seed),y))
        right.append((middle+breadth,y))
    outline=left+right[::-1]
    Draw.polygon(surface,(59,115,126),[(px+(4 if px>x else -4),py) for px,py in outline])
    Draw.polygon(surface,(57,77,87),outline)
    Draw.polygon(surface,(88,107,111),left+[(x+(px-x)*.22,py) for px,py in left[::-1]])
    Draw.lines(surface,(133,157,153),False,left,2)
    for i in range(1,n,2):
        px,py=left[i]
        Draw.lines(surface,(41,64,77),False,((px+3,py),(x,py-6),(right[i][0]-5,py+3)),1)


def beacon(surface, scene):
    # A chart fills the operator's table while a strip of the real tower stays visible.
    Draw.rect(surface,(22,37,49),(22,92,916,368),border_radius=8)
    for i in range(21):
        Draw.rect(surface,(21+i//2,61+i,78+i),(30,101+16*i,900,16))
    for i in range(18):
        x=38+51*i
        Draw.line(surface,(45,92,103),(x,103),(x,439),1)
    for i in range(7):
        Draw.line(surface,(45,92,103),(30,114+i*50),(929,114+i*50),1)
    light=(909,113)
    dx, dy = scene.cx-light[0], scene.cy-light[1]
    length=max(1,math.hypot(dx,dy))
    px, py = -dy/length*36, dx/length*36
    Draw.polygon(surface,(51,99,109),(light,(scene.cx+px,scene.cy+py),(scene.cx-px,scene.cy-py)))
    Draw.circle(surface,(70,123,130),(scene.cx,scene.cy),SIGNAL_RADIUS)
    Draw.circle(surface,(141,194,179),(scene.cx,scene.cy),SIGNAL_RADIUS,2)
    for i in range(34):
        x=(i*59-scene.clock*.18)%875+42
        y=130+(i*77)%289
        Draw.line(surface,(70,119,131),(x,y),(x+9,y-1),1)
    contact, depths, width, _ = CHANNELS[scene.ship]
    for i,(x,centre) in enumerate(zip(GATE_X,depths)):
        reef(surface,x,102,centre-width-10,i+scene.ship)
        reef(surface,x,438,centre+width+10,i+7-scene.ship)
        for direction,color in ((-1,DANGER),(1,MINT)):
            y=centre+width*direction
            Draw.ellipse(surface,(18,50,62),(x-9,y-2,18,8))
            Draw.line(surface,TEXT,(x,y+1),(x,y-8),2)
            Draw.circle(surface,color,(x,y-9),4)
        if scene.phase == 'guide' and i==scene.gates:
            Draw.line(surface,(110,169,156),(x,centre-width+9),(x,centre+width-13),1)
    hx,hy = HARBOR
    Draw.lines(surface,AMBER,False,((hx-6,hy-22),(hx+17,hy-22),(hx+27,hy),(hx+17,hy+22),(hx-6,hy+22)),3)
    port_open = scene.phase == 'guide' and scene.gates == len(GATE_X)
    if port_open:
        Draw.circle(surface,MINT,(hx,hy),24,2)
    text(surface,'引船入港' if port_open else '避风港',hx,hy+28,13,MINT if port_open else AMBER,center=True)
    if scene.phase == 'search':
        for i,(x,y) in enumerate(scene.contacts()):
            near = math.hypot(x-scene.cx,y-scene.cy)<SIGNAL_RADIUS
            pulse = (scene.clock//13)%(9+(i%2))
            if near:
                vessel(surface,x,y,i)
                name = CALLS[next(k for k,spec in enumerate(CHANNELS) if spec[0]==i)]
                text(surface,name,x,y-33,14,MINT if i == contact else AMBER,center=True)
                if i == contact:
                    bar(surface,(x-20,y+16,40,5),scene.verified/CONFIRM_TICKS,MINT)
            else:
                Draw.circle(surface,(79,126,139),(x,y),5,1)
                if pulse < (i+1)*2 and not pulse%2:
                    Draw.circle(surface,SNOW,(x,y),3)
                    Draw.circle(surface,(112,165,171),(x,y),10,1)
    else:
        for _,x,y in scene.mines():
            Draw.circle(surface,(76,47,63),(x,y),8)
            for j in range(4):
                a=j*math.pi/2+.4
                Draw.line(surface,DANGER,(x+7*math.cos(a),y+7*math.sin(a)),(x+12*math.cos(a),y+12*math.sin(a)),2)
            Draw.circle(surface,AMBER,(x-2,y-2),2)
        Draw.line(surface,(133,174,150),(scene.sx,scene.sy),(scene.tx,scene.ty),1)
        Draw.circle(surface,AMBER,(scene.tx,scene.ty),8,2)
        moving = math.hypot(scene.tx-scene.sx,scene.ty-scene.sy) > .01
        vessel(surface,scene.sx,scene.sy,contact,scene.heading,moving)
        bar(surface,(scene.sx-16,scene.sy+17,32,3),scene.hp/3,MINT)
    if scene.clock-scene.last_flash < 7:
        Draw.line(surface,AMBER,light,(scene.shot_x,scene.shot_y),3)
    Draw.circle(surface,NIGHT,light,12)
    Draw.circle(surface,AMBER,light,6)
    for off in (-1,1):
        Draw.line(surface,SNOW,(scene.cx+off*15,scene.cy),(scene.cx+off*7,scene.cy),2)
        Draw.line(surface,SNOW,(scene.cx,scene.cy+off*15),(scene.cx,scene.cy+off*7),2)
    panel(surface,(32,70,220,26))
    text(surface,f'船队 {scene.ship+1}/3   ·   呼号「{CALLS[scene.ship]}」',43,74,14,TEXT)
    if scene.clock < scene.notice_until:
        status(surface,scene.notice)
