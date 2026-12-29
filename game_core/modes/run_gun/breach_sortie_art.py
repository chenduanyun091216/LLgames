"""Foreground and instruments for the flooded pressure tunnel and the drydock cutaway."""
import math
from functools import lru_cache

import pygame

from ...asset_loader import cover_image_asset, image_asset, image_variant, scale_surface_cached
from ... import bitmap_ui
from .art import fit_size
from .breach_sorties import (BELLS, CASES, CRADLE, CRANES, DAVIT, DOCK_END, FANS, FUSE_TICKS,
                             GAPS, LOWER, MINES, SALVAGE_SILLS, SILLS, SUB_END, UPPER, VENTS,
                             WORKER, clamp)
from .effect_art import effect_beam, effect_sprite, effect_trail
from .hud import AMBER, DANGER, MINT, bar, panel, text
from .pose import climb_pose, hero_asset
from .scenery import scenery_link, scenery_sprite, scenery_strip, status_lamp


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
    fw, fh = fit_size(actor, w, h)
    image = pygame.transform.rotate(scale_surface_cached(actor, (round(fw), round(fh))), -64)
    return reflected(image) if reverse else image


def pic(s, asset, x, y, w, h, reverse=False, *, keep_aspect=False):
    art = image_asset(asset)
    if art is None:
        return
    if keep_aspect:
        w, h = fit_size(art, w, h)
    scaled = scale_surface_cached(art, (s.length(w), s.length(h)))
    if reverse:
        scaled = reflected(scaled)
    s.blit_pixels(scaled, scaled.get_rect(center=s.point((x, y))))


def tag(s, x, y, label, tint, w):
    if not s.visible.left - w < x < s.visible.right + w:
        return
    panel(s, (x - w / 2, y, w, 24), tint)
    text(s, label, x, y + 3, 13, tint, center=True)


def platform(s, a, b, y, thick=22):
    scenery_strip(s, 'dock_platform', (a, y - 2, b - a, thick + 3), 37)


def ladder(s, x, top, bottom):
    pic(s, 'modes/run_gun/ladder.png', x, (top + bottom) / 2, 28, bottom - top)


def flash(s, x, y, age):
    if 0 <= age < 23 and s.visible.left - 85 < x < s.visible.right + 70:
        size = 36 + age * 4
        effect_sprite(s, 'blast', x, y, size, size, opacity=250 - age * 10)


def waterline(s, y):
    bounds = s.visible
    scenery_sprite(s, 'water_glass', (bounds.left, y, bounds.w, max(540, bounds.bottom)-y))
    scenery_strip(s, 'scratch', (bounds.left, y-1, bounds.w, 4), 46)


@lru_cache(maxsize=8)
def flooded_cavern(size, variant):
    return cover_image_asset('backgrounds/sortie-flooded.png', size, variant=variant)


def gauge(s, value, max_value, label, tint):
    panel(s, (14, 71, 130, 30), tint)
    text(s, label, 23, 77, 13, tint)
    for i in range(max_value):
        bitmap_ui.stamp(s, 'pip', (85 + i * 12, 82, 8, 9), tint if i < value else STEEL)


def worker(s, e, x, swimming=False):
    if swimming:
        frame = swim_frame(getattr(e, 'operator', 'fisher'), s.length(29), s.length(36), e.facing<0)
        if frame is not None:
            s.blit_pixels(frame, frame.get_rect(center=s.point((x, e.y-9))))
        for i in range(3):
            dist = (e.tick + 12*i) % 44
            scenery_sprite(s, 'bubble', (x-e.facing*(18+dist)-2,e.y-7-dist*.35,5,5))
        return
    climbing = e.phase in ('wire', 'armed') and UPPER < e.y < LOWER
    pose = (climb_pose(e.y) if climbing else 'low' if e.riding >= 0
            else 'run' if e.tick // 8 % 2 else 'idle')
    asset = hero_asset(getattr(e, 'operator', None), pose)
    art = image_asset(asset)
    h = 55 if climbing else 45
    w = h * art.get_width() / art.get_height() if art is not None else (39 if climbing else 36)
    pic(s, asset, x, e.y - (26 if climbing else 22), w, h, e.facing < 0)


def sub(s, x, y, tick, face=1):
    # Running lights, wash and cavitation remain animated independently of the hull.
    for i in range(5):
        distance = (tick * 2 + i*15) % 78
        by = y + 4 + 9 * math.sin((tick+i*11)/8) - distance / 9
        scenery_sprite(s, 'bubble', (x-face*(44+distance)-3,by-3,5+i%3*2,5+i%3*2))
    pic(s, 'modes/run_gun/sortie_sub.png', x, y, 116, 66, face < 0)
    status_lamp(s, (x + face * 47, y + 6), 6, (255, 222, 143))


def pressure_sill(s, x, gap, seam, health):
    openings = sorted(((gap-54, gap+54), (seam-49, seam+49)))
    y = 79
    for upper, lower in (*openings, (474, 474)):
        if upper > y:
            scenery_sprite(s, 'pressure_wall', (x - 34, y, 64, upper - y + 1))
        y = lower
    if health:
        scenery_sprite(s, 'pressure_plate', (x - 13, seam - 47, 26, 94))
        status_lamp(s, (x - 2, seam), 2 * (health + 3), SIGNAL)
    status_lamp(s, (x - 24, gap - 50), 8, MINT)
    status_lamp(s, (x - 24, gap + 50), 8, MINT)


def mine(s, x, y, tick):
    scenery_link(s, 'cable', (x, y + 12), (x - 4, 470), 2)
    effect_sprite(s, 'mine', x, y, 36, 27, opacity=230 if tick % 45 < 28 else 172)


def draw_tunnel(s, e):
    if e.phase == 'pier':
        platform(s, s.visible.left - 30, 624, 405, 52)
        waterline(s, 463)
        pic(s,'modes/run_gun/tunnel.png',365,267,288,187)
        sub(s,739,390+3*math.sin(e.tick/35),e.tick)
        if e.lock:
            scenery_link(s, 'cable', (450, 175), (475, 393), 7)
            scenery_link(s, 'cable', (499, 174), (465, 387), 5)
            pic(s, 'modes/run_gun/harbor/red_lock.png', 469,376,38,44)
            tag(s,468,302,f'锁扣  {e.lock}/4',AMBER,85)
        else:
            scenery_link(s, 'cable', (450, 178), (436, 240), 6)
            platform(s,622,713,405,12)
            tag(s,739,320,'交互 · 登艇',MINT,91)
        op_asset = f"modes/run_gun/{getattr(e, 'operator', 'fisher')}_run.png"
        op_art = image_asset(op_asset)
        op_w = 54 * op_art.get_width() / op_art.get_height() if op_art is not None else 44
        pic(s, op_asset, e.x, 378, op_w, 54, e.facing < 0)
        if e.pier_trace and e.tick-e.last_shot < 5:
            start_x, end_x = e.pier_trace
            effect_beam(s, 'amber_bolt', (start_x, 377), (end_x, 378), 12)
        flash(s,e.blast[1],e.blast[2],e.tick-e.blast[0])
        return
    cam = clamp(e.x-305,0,SUB_END-690)
    scene = flooded_cavern((s.length(s.visible.w + 128) + 1, s.length(s.visible.h + 34) + 1), image_variant())
    if scene is not None:
        offset=round(128*cam/(SUB_END-690))
        s.blit_pixels(scene, s.point((s.visible.left - offset, s.visible.top - 16)))
    # Close foreground rock lips and pressure ribs reveal the tube's motion against the background.
    for ceiling in (True, False):
        start = math.floor((cam + s.visible.left) / 220) * 220
        for wx in range(start, math.ceil(cam+s.visible.right), 220):
            depth = 76 + 12 * math.sin(wx / 155)
            y = 0 if ceiling else 540-depth
            scenery_sprite(s, 'basalt_shelf', (wx-cam, y, 222, depth), angle=180 if ceiling else 0)
    for start,end,direction in VENTS:
        if end < cam + s.visible.left - 20 or start > cam + s.visible.right:
            continue
        for wx in range(start,end,50):
            xx=wx-cam
            scenery_sprite(s, 'cooling_vent', (xx - 10, 470 if direction < 0 else 85, 20, 9))
            for k in range(2):
                yy=140+(e.tick*direction*2+wx+k*87)%304
                effect_sprite(s, 'surge', xx, yy, 27, 14, angle=-90 * direction, opacity=130)
    for i,(wx,gap,seam) in enumerate(SILLS):
        xx=wx-cam
        if s.visible.left - 55 < xx < s.visible.right + 50:
            pressure_sill(s,xx,gap,seam,e.shells[i])
            if 0 <= e.tick-e.sonar < 65:
                tag(s,xx,gap-18,'通航',MINT,54)
                if e.shells[i]:
                    tag(s,xx,seam+19,'脆裂舱板',AMBER,76)
    for i,(wx,_) in enumerate(MINES):
        if e.mines[i] and s.visible.left - 35 < wx - cam < s.visible.right + 38:
            mine(s,wx-cam,e.mine_y(i,e.tick),e.tick)
    for i,hp in enumerate(e.eels):
        wx, wy=e.eel_position(i)
        xx=wx-cam
        if hp and s.visible.left - 80 < xx < s.visible.right + 60:
            pic(s, 'enemies/enemy_mecha_eel.png', xx, wy, 74, 56, e.x > wx, keep_aspect=True)
            age=e.tick-e.pulse[i]
            if age < 0:
                effect_sprite(s, 'energy_shield', xx, wy, 62, 45, opacity=124)
            elif age < 32:
                effect_sprite(s, 'cyan_bolt', xx, wy, 27 + age / 2, 19, opacity=195)
                tag(s,xx,wy-60,'放电 · 声呐干扰',AMBER,109)
            elif 32 <= age < 46:
                effect_sprite(s, 'energy_shield', xx, wy, 216, 216, opacity=228 - (age - 32) * 12)
    for i,idx in enumerate(SALVAGE_SILLS):
        wall,_,seam=SILLS[idx]
        xx=wall+78-cam
        if not e.relics[i] and s.visible.left - 50 < xx < s.visible.right + 50:
            pic(s,'modes/run_gun/crate.png',xx,seam,33,29)
            if e.shells[idx]==0 or (e.sonar and e.tick-e.sonar<64):
                tag(s,xx,seam-54,'舱内物资',MINT,72)
    for i,(wx,wy) in enumerate(BELLS):
        xx=wx-cam
        gate=xx+193
        if s.visible.left - 35 < gate < s.visible.right + 35:
            elapsed=e.tick-e.beam if i==e.bell-1 else 55
            shift=clamp(elapsed,0,36)*5.2 if i<e.bell else 0
            for y,edge in ((87,268-shift),(475,290+shift)):
                lo,hi=sorted((y,edge))
                if hi-lo<5:
                    continue
                scenery_sprite(s, 'pressure_wall', (gate-10,lo,20,hi-lo))
            if i>=e.bell:
                tag(s,gate,265,'拖救解锁',AMBER,78)
        if s.visible.left - 65 < xx < s.visible.right + 60:
            if i < e.bell:
                bitmap_ui.badge(s, 'check', (xx,wy), 26, MINT)
            else:
                scenery_link(s, 'cable', (xx, wy + 21), (xx - 2, 472), 2)
                pic(s,'modes/run_gun/lift.png',xx,wy,53,62)
                pic(s, 'modes/run_gun/ice_low.png', xx, wy + 3, 26, 28, keep_aspect=True)
                tag(s,xx,wy-60,'交互 · 拖救潜钟',MINT,116)
                if i == e.bell and e.cable:
                    scenery_link(s, 'cable', (e.x - cam, e.y), (xx, wy), 2)
    if SUB_END - cam < s.visible.right + 30:
        xx=SUB_END-cam
        for offset in (-57,57):
            scenery_link(s, 'pipe', (xx + offset, 95), (xx + offset, 252), 5)
        tag(s,xx,146,'交互 · 上浮',MINT,96)
    for x,y,direction,_ in e.torpedoes:
        effect_trail(s, 'modes/run_gun/harbor/torpedo.png', x - cam, y, direction, 0, 49, 17)
    if e.sonar and 0 <= e.tick-e.sonar < 52:
        age = e.tick - e.sonar
        size = 32 + age * 6
        effect_sprite(s, 'water_aura', e.x - cam, e.y, size, size, opacity=175 - age * 3)
    if e.tick>=e.safe or e.tick//5%2:
        sub(s,e.x-cam,e.y,e.tick,e.facing)
    flash(s,e.blast[1]-cam,e.blast[2],e.tick-e.blast[0])
    gauge(s,e.hull,4,'耐压艇壳',MINT)
    if e.bell < len(BELLS):
        wx,wy=BELLS[e.bell]
        delta=round((wx-e.x)/10)
        tag(s,838,73,f'潜钟 {abs(delta)} m   '+('▼' if wy>e.y+25 else '▲' if wy<e.y-25 else '◆'),MINT,147)


def fan(s, x, y, radius, stopped, tick):
    housing = radius + 6
    scenery_sprite(s, 'vent_fan_housing', (x - housing, y - housing, 2 * housing, 2 * housing))
    rotor = radius + 2
    angle = 0 if stopped else -5 * round(math.degrees(tick * .08) / 5)
    scenery_sprite(s, 'vent_fan_rotor', (x - rotor, y - rotor, 2 * rotor, 2 * rotor),
                   tint=STEEL if stopped else RUST, angle=angle)
    status_lamp(s, (x, y), 16, MINT if stopped else DANGER)


def draw_davit(s,e,cam):
    base=DAVIT-cam
    if base < -500 or base > 1000:
        return
    pic(s,'modes/run_gun/crane.png',base+20,UPPER-73,168,146)
    scenery_link(s, 'deck_lip', (base+6,103),(base+475,103),10)
    scenery_link(s, 'brace', (base + 5, 139), (base + 130, 107), 4)
    hx,hy=e.hook
    hx-=cam
    scenery_sprite(s, 'winch_base', (hx - 15, 98, 30, 17))
    scenery_link(s, 'cable', (hx - 4, 115), (hx - 4, hy - 4), 2)
    scenery_link(s, 'cable', (hx + 3, 115), (hx + 3, hy), 2)
    scenery_sprite(s, 'dock_hook',(hx-11,hy-12,22,26))
    if not e.saved:
        wx,wy=(hx,hy+12) if e.lifted else (WORKER[0]-cam, WORKER[1])
        pic(s, 'modes/run_gun/fire_low.png', wx, wy - 5, 34, 39, keep_aspect=True)
        bitmap_ui.stamp(s, 'ring', (wx-24,wy,48,14), AMBER)
    cx,cy=CRADLE[0]-cam,CRADLE[1]
    scenery_sprite(s, 'crane_truss',(cx-28,cy-12,56,23))
    scenery_sprite(s, 'lift_rail',(base+275,300,39,169))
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
        scenery_sprite(s, 'water_glass', (s.visible.left, 309, s.visible.w, 164))
        for n in range(19):
            xx=(n*163-cam*.65+7*math.sin(e.tick/23+n)) % 977
            yy=469-(n*41+e.tick*(1+n%2))%152
            scenery_sprite(s, 'bubble', (xx-3,yy-3,5+n%3*2,5+n%3*2))
    if cam + s.visible.left < 780:
        platform(s,-cam,700-cam,UPPER)
        platform(s,-cam,770-cam,LOWER)
        ladder(s,347-cam,UPPER,LOWER)
        for i,(wy,route,name) in enumerate(((UPPER,'upper','吊索 · 快速穿越'),(LOWER,'lower','舱闸 · 打捞物资'))):
            xx=597-cam
            shut=e.phase in ('armed','wire') or e.route!=route
            if shut:
                scenery_sprite(s, 'dock_gate', (xx, wy - 100, 34, 100))
                status_lamp(s, (xx - 4, wy - 26), 14, DANGER if e.phase == 'armed' and e.route == route else SIGNAL)
            else:
                scenery_sprite(s, 'dock_hook', (xx-2,wy-98,38,24))
                age=min(40,e.tick-e.flash)
                t=clamp(age/40,0,1)
                # The cut slab tips into a gangway above, or sinks beneath the flooded sill.
                dx=88*math.sin(t*math.pi/2)
                dy=-86*math.cos(t*math.pi/2)
                if route=='lower':
                    dy+=31*t
                scenery_link(s, 'deck_lip', (xx, wy), (xx+dx, wy+dy), 13)
            if e.phase in ('armed','wire'):
                tag(s,xx-19,wy-136,name,AMBER,120)
                if e.phase == 'wire' and e.x >= 525 and e.y == wy:
                    tag(s,xx-33,wy-85,'装药中' if e.arm else '按住交互装药',AMBER,98)
                    bar(s,(xx-77,wy-65,88,5),e.arm/FUSE_TICKS,AMBER)
        if e.phase=='armed':
            scenery_link(s, 'cable', (399 - cam, UPPER + 8), (399 - cam, LOWER - 4), 2)
            tag(s,338-cam,LOWER-121,'左侧安全线',AMBER,99)
    if e.route and e.phase not in ('wire','armed'):
        # Flag both routes on the entrance cross-section; the chosen branch continues on screen.
        for wx in range(int((cam + s.visible.left - 240) // 435) * 435, int(cam + s.visible.right + 240), 435):
            if wx<730:
                continue
            xx=wx-cam
            scenery_link(s, 'brace', (xx, 133), (xx + 35, 484), 8)
            scenery_link(s, 'brace', (xx - 112, 193), (xx + 6, 253), 4)
            status_lamp(s, (xx + 7, 214), 6, AMBER)
        if e.route=='upper':
            last=592
            for a,b in (*GAPS,(DOCK_END+100,DOCK_END+100)):
                platform(s,last-cam,a-cam,UPPER,28)
                last=b
            for i,idx in enumerate(CRANES):
                a,b=GAPS[idx]
                if b < cam + s.visible.left - 90 or a > cam + s.visible.right + 90:
                    continue
                scenery_link(s, 'deck_lip', (a-89-cam,107),(b+87-cam,107),12)
                pic(s,'modes/run_gun/crane.png',a-64-cam,UPPER-62,152,124)
                xx=e.trolleys[i]-cam
                scenery_sprite(s, 'dock_hook', (xx - 18, 98, 36, 125))
                if e.riding!=i:
                    tag(s,xx,151,'射击抓钩',AMBER,80)
            draw_davit(s,e,cam)
            for a,b in GAPS:
                if a-55 < e.x < a+125 and b-a<160:
                    tag(s,a-cam,188,'跳跃',MINT,53)
            if e.phase!='merge':
                waterline(s, 482)
        else:
            platform(s,594-cam,DOCK_END+97-cam,309,12)
            platform(s,594-cam,DOCK_END+97-cam,472,34)
            for i,(wx,wy) in enumerate(FANS):
                xx=wx-cam
                if s.visible.left - 100 < xx < s.visible.right + 140:
                    fan(s,xx,393,66,e.fans[i],e.tick)
                    scenery_link(s, 'brace', (xx - 17, 393), (xx - 105, wy), 6)
                    fan(s,xx-105,wy,12,e.fans[i],0)
                    if not e.fans[i]:
                        tag(s,xx-105,wy-48,'交互 · 关阀',AMBER,97)
            for i,(wx,wy) in enumerate(CASES):
                if s.visible.left - 40 < wx - cam < s.visible.right + 35 and not e.cases[i]:
                    pic(s,'modes/run_gun/crate.png',wx-cam,wy,38,33)
                    bitmap_ui.frame(s,(wx-cam-17,wy-15,34,30),MINT)
                    tag(s,wx-cam,wy-58,'交互 · 打捞',MINT,91)
            for wx,wy in e.wreckage():
                if s.visible.left - 30 < wx - cam < s.visible.right + 30:
                    pic(s,'modes/run_gun/crate.png',wx-cam,wy,45,31)
                    bitmap_ui.badge(s, 'pointer', (wx-cam,wy), 17, DANGER)
            gauge(s,e.oxygen,3,'呼吸器',MINT)
    if e.phase == 'merge' or DOCK_END - cam < s.visible.right + 30:
        platform(s,DOCK_END-455-cam,DOCK_END+123-cam,LOWER,30)
        pic(s,'effects/lightning_reactor.png',DOCK_END-cam,LOWER-32,63,63)
        tag(s,DOCK_END-cam,LOWER-104,'交互 · 启动泵站',MINT,121)
    if e.tick >= e.safe or e.tick//5%2:
        worker(s,e,sx,e.route=='lower' and e.phase=='passage')
    if e.phase=='passage' and e.tick-e.flash<23:
        flash(s,600-cam,UPPER-30 if e.route=='upper' else LOWER-30,e.tick-e.flash)
