"""Foreground and instruments for the flooded pressure tunnel and the drydock cutaway."""
import math
from functools import lru_cache

import pygame

from ...asset_loader import cover_image_asset, image_asset, image_variant, scale_surface_cached
from ...render import Draw
from .breach_sorties import (BELLS, CASES, CRADLE, CRANES, DAVIT, DOCK_END, FANS, FUSE_TICKS,
                             GAPS, LOWER, MINES, SALVAGE_SILLS, SILLS, SUB_END, UPPER, VENTS,
                             WORKER, clamp)
from .hud import AMBER, DANGER, MINT, bar, panel, text
from .pose import hero_asset


STEEL, EDGE, WATER, SIGNAL = (49, 72, 83), (144, 171, 174), (63, 168, 185), (253, 206, 109)
INK, RUST = (24, 43, 53), (131, 83, 61)


@lru_cache(maxsize=14)
def reflected(image):
    return pygame.transform.flip(image, True, False)


@lru_cache(maxsize=8)
def swim_frame(role, w, h, reverse):
    actor = image_asset(f'modes/run_gun/{role}_low.png')
    if actor is None:
        return None
    image = pygame.transform.rotate(scale_surface_cached(actor, (w,h)), -64)
    return reflected(image) if reverse else image


def pic(s, asset, x, y, w, h, reverse=False):
    art = image_asset(asset)
    if art is None:
        return
    scaled = scale_surface_cached(art, (s.length(w), s.length(h)))
    if reverse:
        scaled = reflected(scaled)
    s.blit_pixels(scaled, scaled.get_rect(center=s.point((x, y))))


def tag(s, x, y, label, tint, w):
    if not -w < x < 960 + w:
        return
    panel(s, (x - w / 2, y, w, 24), tint)
    text(s, label, x, y + 3, 13, tint, center=True)


def platform(s, a, b, y, thick=22):
    a, b = max(-12, a), min(972, b)
    if a >= b:
        return
    Draw.rect(s, INK, (a, y, b-a, thick))
    Draw.line(s, EDGE, (a, y), (b, y), 4)
    Draw.line(s, RUST, (a, y+7), (b, y+7), 3)
    for x in range(round(a)+9, round(b)-5, 37):
        Draw.polygon(s, STEEL, ((x, y+10), (min(x+28,b), y+10), (x, y+thick)))
        Draw.circle(s, EDGE, (x, y+4), 2)


def ladder(s, x, top, bottom):
    Draw.line(s, RUST, (x-14, top), (x-14, bottom), 5)
    Draw.line(s, AMBER, (x+14, top), (x+14, bottom), 4)
    for y in range(top+6, bottom, 15):
        Draw.line(s, AMBER, (x-13, y), (x+13, y), 3)


def flash(s, x, y, age):
    if 0 <= age < 23 and -85 < x < 1030:
        for i in range(11):
            angle = i / 11 * math.tau
            r = 8 + age * 2.6
            start = (x + math.cos(angle) * r * .6, y + math.sin(angle) * r * .6)
            end = (x + math.cos(angle) * r, y + math.sin(angle) * r)
            Draw.line(s, AMBER if i % 2 else DANGER, start, end, 3)


@lru_cache(maxsize=4)
def water_glass(dimensions):
    glaze = pygame.Surface(dimensions, pygame.SRCALPHA)
    glaze.fill((8, 69, 82, 141))
    return glaze


@lru_cache(maxsize=2)
def flooded_cavern(size, variant):
    return cover_image_asset('backgrounds/sortie-flooded', size, variant=variant)


def gauge(s, value, max_value, label, tint):
    panel(s, (14, 71, 130, 30), tint)
    text(s, label, 23, 77, 13, tint)
    for i in range(max_value):
        Draw.rect(s, tint if i < value else STEEL, (85+i*12, 82, 8, 9), border_radius=2)


def worker(s, e, x, swimming=False):
    if swimming:
        frame = swim_frame(getattr(e, 'operator', 'fisher'), s.length(29), s.length(36), e.facing<0)
        if frame is not None:
            s.blit_pixels(frame, frame.get_rect(center=s.point((x, e.y-9))))
        for i in range(3):
            dist = (e.tick + 12*i) % 44
            Draw.circle(s,(134,214,222),(x-e.facing*(18+dist),e.y-5-dist*.35),2,1)
        return
    pose = 'low' if e.riding >= 0 else 'run' if e.tick // 8 % 2 else 'idle'
    pic(s, hero_asset(getattr(e, 'operator', None), pose), x, e.y-22, 36, 45, e.facing < 0)


def sub(s, x, y, tick, face=1):
    # Running lights, wash and cavitation remain animated independently of the hull.
    for i in range(5):
        distance = (tick * 2 + i*15) % 78
        by = y + 4 + 9 * math.sin((tick+i*11)/8) - distance / 9
        Draw.circle(s, (117, 204, 216), (x - face * (44+distance), by), 2 + i%3, 1)
    pic(s, 'modes/run_gun/sortie_sub.png', x, y, 116, 66, face < 0)
    Draw.circle(s, (255, 222, 143), (x+face*47, y+6), 3)


def pressure_sill(s, x, gap, seam, health):
    openings = sorted(((gap-54, gap+54), (seam-49, seam+49)))
    y = 79
    for upper, lower in (*openings, (474, 474)):
        if upper > y:
            Draw.polygon(s, INK, ((x-27,y),(x+24,y),(x+29,min(upper,y+42)),(x+18,upper),
                                  (x-23,upper),(x-34,max(y,upper-27))))
            Draw.line(s, (81, 126, 138), (x-25,y+3),(x-24,upper-3),4)
            Draw.line(s, EDGE,(x-26,upper),(x+18,upper),3)
            for yy in range(round(y)+10,round(upper)-5,21):
                Draw.line(s, STEEL,(x-18,yy),(x+12,yy-6),3)
        y = lower
    if health:
        Draw.rect(s, RUST, (x-13, seam-47, 26, 94))
        for yy in range(seam-40, seam+39, 17):
            Draw.line(s, AMBER, (x-12,yy+8),(x+12,yy),4)
        Draw.lines(s, INK, False, [(x+5,seam-44),(x-7,seam-19),(x+3,seam-3),
                                   (x-8,seam+20),(x+2,seam+43)],3)
        Draw.circle(s, SIGNAL, (x-2,seam), health+3)
    Draw.circle(s, MINT, (x-24,gap-50), 4)
    Draw.circle(s, MINT, (x-24,gap+50), 4)


def mine(s, x, y, tick):
    Draw.line(s, STEEL, (x,y+12),(x-4,470),2)
    for i in range(8):
        a = i*math.tau/8
        Draw.line(s, RUST,(x+9*math.cos(a),y+9*math.sin(a)),(x+18*math.cos(a),y+18*math.sin(a)),4)
    Draw.circle(s, INK,(x,y),13)
    Draw.circle(s, EDGE,(x,y),13,2)
    Draw.circle(s, DANGER if tick%45<28 else RUST,(x-3,y-3),4)


def draw_tunnel(s, e):
    if e.phase == 'pier':
        platform(s,-30,624,405,52)
        Draw.rect(s, (20, 70, 84), (0,463,960,77))
        Draw.line(s,WATER,(0,463),(960,463),3)
        pic(s,'modes/run_gun/tunnel.png',365,267,288,187)
        sub(s,739,390+3*math.sin(e.tick/35),e.tick)
        if e.lock:
            Draw.line(s, EDGE, (450,175),(475,393),7)
            Draw.line(s, EDGE, (499,174),(465,387),5)
            Draw.rect(s, RUST,(453,356,31,40),border_radius=5)
            Draw.rect(s, AMBER,(456,360,24,25),3,3)
            tag(s,468,302,f'锁扣  {e.lock}/4',AMBER,85)
        else:
            Draw.line(s, EDGE,(450,178),(436,240),6)
            platform(s,622,713,405,12)
            tag(s,739,320,'交互 · 登艇',MINT,91)
        pic(s,f"modes/run_gun/{getattr(e, 'operator', 'fisher')}_run.png",e.x,378,37,54,e.facing<0)
        if e.pier_trace and e.tick-e.last_shot < 5:
            start_x, end_x = e.pier_trace
            Draw.line(s,SIGNAL,(start_x,377),(end_x,378),2)
        flash(s,e.blast[1],e.blast[2],e.tick-e.blast[0])
        return
    cam = clamp(e.x-305,0,SUB_END-690)
    scene=flooded_cavern((s.length(1088),s.length(574)), image_variant())
    if scene is not None:
        offset=round(128*cam/(SUB_END-690))
        s.blit_pixels(scene,s.point((-offset,-16)))
    # Close foreground rock lips and pressure ribs reveal the tube's motion against the background.
    for ceiling in (True,False):
        base = 78 if ceiling else 489
        edge = -1 if ceiling else 1
        pts=[]
        start=int(cam//63)*63
        for wx in range(start-63,start+1100,63):
            h=base + edge*(11*math.sin(wx/155)+7*math.sin(wx/44))
            pts.append((wx-cam,h))
        Draw.polygon(s,(22,50,61),[*pts,(pts[-1][0],0 if ceiling else 540),(pts[0][0],0 if ceiling else 540)])
        Draw.lines(s,(66,107,115),False,pts,3)
    for start,end,direction in VENTS:
        if end < cam-20 or start > cam+960:
            continue
        for wx in range(start,end,50):
            xx=wx-cam
            Draw.rect(s,STEEL,(xx-10,470 if direction<0 else 85,20,9))
            for k in range(2):
                yy=140+(e.tick*direction*2+wx+k*87)%304
                Draw.lines(s,(98,194,204),False,[(xx-4,yy-5*direction),(xx,yy),(xx+4,yy-5*direction)],2)
    for i,(wx,gap,seam) in enumerate(SILLS):
        xx=wx-cam
        if -55<xx<1010:
            pressure_sill(s,xx,gap,seam,e.shells[i])
            if 0 <= e.tick-e.sonar < 65:
                tag(s,xx,gap-18,'通航',MINT,54)
                if e.shells[i]:
                    tag(s,xx,seam+19,'脆裂舱板',AMBER,76)
    for i,(wx,_) in enumerate(MINES):
        if e.mines[i] and -35<wx-cam<998:
            mine(s,wx-cam,e.mine_y(i,e.tick),e.tick)
    for i,hp in enumerate(e.eels):
        wx, wy=e.eel_position(i)
        xx=wx-cam
        if hp and -80<xx<1020:
            pic(s,'enemies/enemy_mecha_eel.png',xx,wy,74,42,e.x>wx)
            age=e.tick-e.pulse[i]
            if age<0:
                Draw.circle(s,MINT,(xx,wy),28,2)
            elif 0 <= age < 46:
                radius=32+age*2 if age<32 else 108
                Draw.circle(s,AMBER if age<32 else DANGER,(xx,wy),radius,2 if age<32 else 4)
                if age<32:
                    tag(s,xx,wy-60,'放电 · 声呐干扰',AMBER,109)
    for i,idx in enumerate(SALVAGE_SILLS):
        wall,_,seam=SILLS[idx]
        xx=wall+78-cam
        if not e.relics[i] and -50<xx<1010:
            pic(s,'modes/run_gun/crate.png',xx,seam,33,29)
            if e.shells[idx]==0 or (e.sonar and e.tick-e.sonar<64):
                tag(s,xx,seam-54,'舱内物资',MINT,72)
    for i,(wx,wy) in enumerate(BELLS):
        xx=wx-cam
        gate=xx+193
        if -35 < gate < 995:
            elapsed=e.tick-e.beam if i==e.bell-1 else 55
            shift=clamp(elapsed,0,36)*5.2 if i<e.bell else 0
            for y,edge in ((87,268-shift),(475,290+shift)):
                lo,hi=sorted((y,edge))
                if hi-lo<5:
                    continue
                Draw.rect(s,INK,(gate-10,lo,20,hi-lo))
                for yy in range(int(lo)+5,int(hi)-6,22):
                    Draw.line(s,RUST,(gate-9,yy+5),(gate+9,yy-1),4)
                Draw.line(s,EDGE,(gate-10,lo),(gate-10,hi),3)
            if i>=e.bell:
                tag(s,gate,265,'拖救解锁',AMBER,78)
        if -65<xx<1020:
            if i < e.bell:
                Draw.circle(s,MINT,(xx,wy),13,2)
                Draw.lines(s,MINT,False,[(xx-8,wy),(xx-2,wy+5),(xx+8,wy-6)],3)
            else:
                Draw.line(s,EDGE,(xx,wy+21),(xx-2,472),2)
                pic(s,'modes/run_gun/lift.png',xx,wy,53,62)
                pic(s,'modes/run_gun/ice_low.png',xx,wy+3,22,28)
                tag(s,xx,wy-60,'交互 · 拖救潜钟',MINT,116)
                if i == e.bell and e.cable:
                    Draw.line(s,MINT,(e.x-cam,e.y),(xx,wy),2)
    if SUB_END-cam<990:
        xx=SUB_END-cam
        for offset in (-57,57):
            Draw.line(s,EDGE,(xx+offset,95),(xx+offset,252),5)
        tag(s,xx,146,'交互 · 上浮',MINT,96)
    for x,y,direction,_ in e.torpedoes:
        Draw.line(s,AMBER,(x-direction*20,y),(x,y),5)
        Draw.line(s,MINT,(x-direction*31,y),(x-direction*21,y),2)
    if e.sonar and 0 <= e.tick-e.sonar < 52:
        Draw.circle(s,(93,202,188),(e.x-cam,e.y),8+(e.tick-e.sonar)*4,2)
    if e.tick>=e.safe or e.tick//5%2:
        sub(s,e.x-cam,e.y,e.tick,e.facing)
    flash(s,e.blast[1]-cam,e.blast[2],e.tick-e.blast[0])
    gauge(s,e.hull,4,'耐压艇壳',MINT)
    if e.bell < len(BELLS):
        wx,wy=BELLS[e.bell]
        delta=round((wx-e.x)/10)
        tag(s,838,73,f'潜钟 {abs(delta)} m   '+('▼' if wy>e.y+25 else '▲' if wy<e.y-25 else '◆'),MINT,147)


def fan(s, x, y, radius, stopped, tick):
    Draw.circle(s,INK,(x,y),radius+5)
    Draw.circle(s,EDGE,(x,y),radius+4,4)
    for i in range(5):
        a = i*math.tau/5 + (0 if stopped else tick*.08)
        pts=[(x+math.cos(a+t)*r,y+math.sin(a+t)*r) for t,r in ((0,7),(.14,radius),(.65,radius-3),(.77,11))]
        Draw.polygon(s,STEEL if stopped else RUST,pts)
    Draw.circle(s,MINT if stopped else DANGER,(x,y),8)


def draw_davit(s,e,cam):
    base=DAVIT-cam
    if base < -500 or base > 1000:
        return
    pic(s,'modes/run_gun/crane.png',base+20,UPPER-73,168,146)
    Draw.line(s,EDGE,(base+6,103),(base+475,103),8)
    Draw.line(s,AMBER,(base+6,101),(base+475,101),3)
    Draw.line(s,EDGE,(base+5,139),(base+130,107),4)
    hx,hy=e.hook
    hx-=cam
    Draw.rect(s,RUST,(hx-15,98,30,17),border_radius=4)
    Draw.line(s,EDGE,(hx-4,115),(hx-4,hy-4),2)
    Draw.line(s,AMBER,(hx+3,115),(hx+3,hy),2)
    Draw.arc(s,SIGNAL,(hx-9,hy-11,17,18),math.pi,math.tau,4)
    if not e.saved:
        wx,wy=(hx,hy+12) if e.lifted else (WORKER[0]-cam, WORKER[1])
        pic(s,'modes/run_gun/fire_low.png',wx,wy-5,34,39)
        Draw.ellipse(s,AMBER,(wx-24,wy,48,14),3)
    cx,cy=CRADLE[0]-cam,CRADLE[1]
    Draw.lines(s,MINT,False,[(cx-28,cy-12),(cx-21,cy+7),(cx+20,cy+7),(cx+28,cy-12)],4)
    Draw.rect(s,STEEL,(base+275,300,39,169))
    for yy in range(312,459,26):
        Draw.line(s,RUST,(base+276,yy+10),(base+311,yy),5)
    if e.phase=='davit':
        tag(s,cx,cy-64,'救生担架',MINT,79)
        if not e.lifted:
            tag(s,WORKER[0]-cam,WORKER[1]-66,'遇险焊工',AMBER,80)
    elif not e.saved:
        tag(s,base+2,202,'交互 · 救生吊臂',AMBER,114)


def draw_dock(s,e):
    cam=clamp(e.x-303,0,DOCK_END-695)
    sx=e.x-cam
    if e.route=='lower' and e.phase=='passage':
        s.blit_pixels(water_glass((s.length(960),s.length(164))),s.point((0,309)))
        for n in range(19):
            xx=(n*163-cam*.65+7*math.sin(e.tick/23+n)) % 977
            yy=469-(n*41+e.tick*(1+n%2))%152
            Draw.circle(s,(113,183,186),(xx,yy),2+n%3,1)
    if cam < 780:
        platform(s,-cam,700-cam,UPPER)
        platform(s,-cam,770-cam,LOWER)
        ladder(s,347-cam,UPPER,LOWER)
        for i,(wy,route,name) in enumerate(((UPPER,'upper','吊索 · 快速穿越'),(LOWER,'lower','舱闸 · 打捞物资'))):
            xx=597-cam
            shut=e.phase in ('armed','wire') or e.route!=route
            if shut:
                Draw.rect(s,INK,(xx,wy-100,34,100))
                Draw.rect(s,EDGE,(xx,wy-100,34,100),2)
                for yy in range(wy-91,wy-12,20):
                    Draw.line(s,RUST,(xx+2,yy+12),(xx+31,yy-2),5)
                Draw.circle(s,DANGER if e.phase=='armed' and e.route==route else SIGNAL,(xx-4,wy-26),7)
            else:
                Draw.lines(s,EDGE,False,[(xx,wy-98),(xx+20,wy-79),(xx+34,wy-91)],4)
                age=min(40,e.tick-e.flash)
                t=clamp(age/40,0,1)
                # The cut slab tips into a gangway above, or sinks beneath the flooded sill.
                dx=88*math.sin(t*math.pi/2)
                dy=-86*math.cos(t*math.pi/2)
                if route=='lower':
                    dy+=31*t
                slab=[(xx,wy),(xx+dx,wy+dy),(xx+dx+12,wy+dy+8),(xx+12,wy+8)]
                Draw.polygon(s,RUST,slab)
                Draw.line(s,AMBER,slab[0],slab[1],3)
            if e.phase in ('armed','wire'):
                tag(s,xx-19,wy-136,name,AMBER,120)
                if e.phase == 'wire' and e.x >= 525 and e.y == wy:
                    tag(s,xx-33,wy-85,'装药中' if e.arm else '按住交互装药',AMBER,98)
                    bar(s,(xx-77,wy-65,88,5),e.arm/FUSE_TICKS,AMBER)
        if e.phase=='armed':
            Draw.line(s,AMBER,(399-cam,UPPER+8),(399-cam,LOWER-4),2)
            tag(s,338-cam,LOWER-121,'左侧安全线',AMBER,99)
    if e.route and e.phase not in ('wire','armed'):
        # Flag both routes on the entrance cross-section; the chosen branch continues on screen.
        for wx in range(int((cam-240)//435)*435, int(cam+1200),435):
            if wx<730:
                continue
            xx=wx-cam
            Draw.line(s,STEEL,(xx,133),(xx+35,484),8)
            Draw.line(s,(91,106,105),(xx-112,193),(xx+6,253),4)
            Draw.circle(s,AMBER,(xx+7,214),3)
        if e.route=='upper':
            last=592
            for a,b in (*GAPS,(DOCK_END+100,DOCK_END+100)):
                platform(s,last-cam,a-cam,UPPER,28)
                last=b
            for i,idx in enumerate(CRANES):
                a,b=GAPS[idx]
                if b<cam or a>cam+1000:
                    continue
                Draw.line(s,INK,(a-89-cam,107),(b+87-cam,107),11)
                Draw.line(s,AMBER,(a-89-cam,104),(b+87-cam,104),3)
                pic(s,'modes/run_gun/crane.png',a-64-cam,UPPER-62,152,124)
                xx=e.trolleys[i]-cam
                Draw.rect(s,RUST,(xx-18,98,36,18),border_radius=3)
                Draw.line(s,EDGE,(xx,115),(xx,211),4)
                Draw.arc(s,AMBER,(xx-11,198,20,25),math.pi,math.tau,4)
                if e.riding!=i:
                    tag(s,xx,151,'射击抓钩',AMBER,80)
            draw_davit(s,e,cam)
            for a,b in GAPS:
                if a-55 < e.x < a+125 and b-a<160:
                    tag(s,a-cam,188,'跳跃',MINT,53)
            if e.phase!='merge':
                Draw.rect(s,(26,64,70),(0,482,960,58))
                Draw.line(s,WATER,(0,482),(960,482),3)
        else:
            platform(s,594-cam,DOCK_END+97-cam,309,12)
            platform(s,594-cam,DOCK_END+97-cam,472,34)
            for i,(wx,wy) in enumerate(FANS):
                xx=wx-cam
                if -100<xx<1100:
                    fan(s,xx,393,66,e.fans[i],e.tick)
                    Draw.line(s,STEEL,(xx-17,393),(xx-105,wy),6)
                    fan(s,xx-105,wy,12,e.fans[i],0)
                    if not e.fans[i]:
                        tag(s,xx-105,wy-48,'交互 · 关阀',AMBER,97)
            for i,(wx,wy) in enumerate(CASES):
                if -40<wx-cam<995 and not e.cases[i]:
                    pic(s,'modes/run_gun/crate.png',wx-cam,wy,38,33)
                    Draw.rect(s,MINT,(wx-cam-17,wy-15,34,30),2,3)
                    tag(s,wx-cam,wy-58,'交互 · 打捞',MINT,91)
            for wx,wy in e.wreckage():
                if -30<wx-cam<990:
                    pic(s,'modes/run_gun/crate.png',wx-cam,wy,45,31)
                    Draw.line(s,DANGER,(wx-cam-17,wy+5),(wx-cam+8,wy-10),3)
            gauge(s,e.oxygen,3,'呼吸器',MINT)
    if e.phase=='merge' or DOCK_END-cam<990:
        platform(s,DOCK_END-455-cam,DOCK_END+123-cam,LOWER,30)
        pic(s,'effects/lightning_reactor.png',DOCK_END-cam,LOWER-32,63,63)
        tag(s,DOCK_END-cam,LOWER-104,'交互 · 启动泵站',MINT,121)
    if e.tick >= e.safe or e.tick//5%2:
        worker(s,e,sx,e.route=='lower' and e.phase=='passage')
    if e.phase=='passage' and e.tick-e.flash<23:
        flash(s,600-cam,UPPER-30 if e.route=='upper' else LOWER-30,e.tick-e.flash)
