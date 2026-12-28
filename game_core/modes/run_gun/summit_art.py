"""Local scene layers for the glacier passage and the lighthouse chart."""
import math

from ...asset_loader import image_asset, scale_surface_cached
from ...arcade import flipped
from ... import bitmap_ui
from .art import fit_size
from .effect_art import effect_beam, effect_sprite
from .hud import AMBER, DANGER, MINT, TEXT, bar, panel, text
from .scenery import scenery_link, scenery_sprite, scenery_strip, status_lamp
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



def shard(surface, x, y, size, lit=False):
    effect_sprite(surface, 'ice_blades' if lit else 'debris', x, y - size * .82, size * 1.65, size * 2,
                  angle=90 if lit else 0)


def seated(surface, role, x, seat, width, height):
    raw = image_asset(f'modes/run_gun/{role}_low.png')
    if raw is not None:
        fw, fh = fit_size(raw, width, height)
        rider = scale_surface_cached(raw, (surface.length(fw), surface.length(fh)))
        upper = rider.subsurface((0, 0, rider.get_width(), round(rider.get_height() * .86)))
        surface.blit_pixels(upper, upper.get_rect(midbottom=surface.point((x, seat))))


def sled(surface, x, y, crew, driver=None):
    if crew == 2:
        # The second rescued scout travels in a canvas rescue pulk behind the hitch.
        scenery_sprite(surface, 'rescue_pulk', (x - 128, y - 23, 74, 28))
        seated(surface,'ice',x-98,y-9,25,30)
        scenery_link(surface, 'cable', (x - 118, y - 8), (x - 80, y - 7), 2)
    placed(surface, 'sortie_sled', x, y+7, 132, 59)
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
    bounds = surface.visible
    placed(surface,'route_glacier',650-cam*.62,407,370,278)
    # This 1:1 painted strip follows cave_floor across the entire rescue approach.
    scenery_sprite(surface, 'rescue_cave_floor', (-cam, 340, 1920, 200))
    for left, right, y in ((bounds.left, -cam, cave_floor(0)), (1920-cam, bounds.right, cave_floor(1920))):
        if right > left:
            cap_h = min(72, 540 - y)
            if 540 - y > cap_h + 4:
                from .terrain_art import _draw_tiled_pillar
                _draw_tiled_pillar(surface, 'terrain_ice', (left, y + 12, right - left, 540 - y - 12),
                                   side_shade=False, top_ao=True, tile_world=148)
            scenery_strip(surface, 'glacier_shelf', (left, y, right - left, cap_h), 220)
    for i in range(9):
        px = (i*197+23 - cam*.52) % 1100 - 75
        shard(surface, px, 503+(i%3)*8, 18+i%4*6)
    for i, site in enumerate(SCOUTS):
        px, y = site - cam, cave_floor(site)
        if not bounds.left - 80 < px < bounds.right + 80:
            continue
        if scene.saved[i]:
            bitmap_ui.badge(surface, 'check', (px,y-15), 31, MINT)
            continue
        scout_art = image_asset('modes/run_gun/ice_low.png')
        scout_w = 55 * scout_art.get_width() / scout_art.get_height() if scout_art is not None else 50
        placed(surface, 'ice_low', px, y, scout_w, 55)
        if scene.shells[i]:
            shard(surface, px-21, y, 29, True)
            shard(surface, px+19, y, 30, True)
            for n in range((3,4)[i] - scene.shells[i] + 1):
                dx = -20 + n*12
                scenery_sprite(surface, 'crack', (px+dx-3,y-33,14,24))
            bar(surface, (px-27,y-88,54,5), scene.shells[i]/(3,4)[i], ICE)
        text(surface, 'SOS' if scene.shells[i] else '交互救出', px, y-81, 14, AMBER, center=True)
    sled(surface, SLED-cam, cave_floor(SLED), sum(scene.saved))
    if all(scene.saved):
        text(surface, '交互上车', SLED-cam, cave_floor(SLED)-69, 16, AMBER, center=True)
    px, y = scene.x-cam, cave_floor(scene.x)-scene.z
    operator = getattr(scene,'operator','fisher')
    pose = 'run' if scene.clock//12%2 else 'idle'
    op_path = f'{operator}_{pose}'
    op_asset = 'props/water_idle.png' if op_path == 'water_idle' else f'modes/run_gun/{op_path}.png'
    op_art = image_asset(op_asset)
    op_w = 61 * op_art.get_width() / op_art.get_height() if op_art is not None else 49
    placed(surface, op_path, px, y, op_w, 61, scene.facing<0)
    if scene.recoil:
        effect_beam(surface, 'muzzle', (px + scene.facing * 13, y - 27),
                    (px + scene.facing * 44, y - 27), 21, opacity=140 + scene.recoil * 15)


def snow_run(surface, scene):
    # The upper/lower passages use distinct formations after each signed fork.
    bounds = surface.visible
    cave = scene.forks[1] if scene.distance > FORKS[1] else scene.forks[0]
    if cave == 1:
        # Ice buttresses sweep past at a slower speed deep in the lower gorge.
        px = 765-(scene.distance*.29)%1060
        for dx in (0,1060):
            placed(surface,'route_glacier',px+dx,290,314,219)
    offset = -int(scene.distance) % 456
    left = offset + (bounds.left - offset) // 456 * 456
    scenery_strip(surface, 'snow_track_cave' if cave == 1 else 'snow_track',
                  (left, 282, bounds.right - left, 258), 456)
    for i,y in enumerate(LANES):
        for j in range(11):
            px = (j*104-scene.distance*(.45+.18*i))%1050-46
            scenery_sprite(surface, 'scratch', (px, y+18+i*2, 38, 7))
    front = scene.distance * .92
    left = math.floor((bounds.left+front)/210)*210-front
    scenery_strip(surface, 'glacier_shelf', (left,488,bounds.right-left,70),210)
    if cave == 1:
        roof = scene.distance*.3
        left = math.floor((bounds.left+roof)/210)*210-roof
        for x in range(math.floor(left), bounds.right, 210):
            scenery_sprite(surface, 'glacier_shelf', (x,-3,211,85), angle=180)
    for i in range(9):
        px = (i*135-scene.distance*.3)%1120-75
        if cave == 1:
            top=68+12*math.sin((px+scene.distance*.3)/96)+5*math.sin((px+scene.distance*.3)/27)
            height = 36 + 12 * (i % 4)
            effect_sprite(surface, 'ice_blades', px, top + height / 2, height, 25 + 4 * (i % 3), angle=-90)
        else:
            shard(surface, px, 285, 11+(i%3)*4)
    for marker in FORKS:
        px = 184+marker-scene.distance
        if bounds.left - 130 < px < bounds.right + 38:
            scenery_link(surface, 'pipe', (px, 255), (px, 426), 3)
            text(surface,'上 · 崖脊',px,242,14,SNOW,center=True)
            text(surface,'下 · 冰洞',px,436,14,AMBER,center=True)
    for x, lanes, kind in scene.obstacles():
        px = 184+x-scene.distance
        if not bounds.left - 65 < px < bounds.right + 65 or x in scene.broken:
            continue
        for lane in lanes:
            y = LANES[lane]
            if kind == 'gap':
                scenery_sprite(surface, 'snow_gap', (px - 36, y - 11, 68, 31))
            elif kind == 'wall':
                shard(surface,px,y+3,22,True)
                scenery_sprite(surface, 'crack', (px-6,y-30,15,26))
            elif kind == 'rock':
                shard(surface,px,y+4,24)
            else:
                scenery_sprite(surface, 'snow_supply', (px - 15, y - 23, 31, 22))
                text(surface,'减速取箱',px,y-43,12,AMBER,center=True)
    for i in range(21):
        px = (i*89-scene.clock*(4+i%4))%1020-30
        py = 142+(i*67+scene.clock//6)%290
        scenery_sprite(surface, 'rain', (px-7,py,10,5))
    y = scene.lane_y
    scenery_sprite(surface, 'contact_shadow', (134, y + 2, 96, 10))
    if not scene.stumble or scene.clock//6%2:
        sled(surface,184,y-scene.z,2,driver=getattr(scene,'operator','fisher'))
    if scene.recoil:
        shot_y = y - scene.z - 19
        effect_beam(surface, 'muzzle', (222, shot_y), (261, shot_y), 21, opacity=140 + scene.recoil * 15)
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
    angle = -5 * round(math.degrees(heading) / 5)
    if moving:
        effect_sprite(surface, 'modes/run_gun/harbor/wake.png', x - 34 * math.cos(heading),
                      y - 34 * math.sin(heading), 34, 25, angle=angle, opacity=170)
    scenery_sprite(surface, f'chart_vessel_{idx}', (x - 32, y - 12, 64, 24), angle=angle)


def reef(surface,x,base,tip,seed):
    scenery_sprite(surface, f'chart_reef_{seed % 3}', (x - 56, min(base, tip), 112, abs(tip - base)),
                   angle=180 if tip < base else 0)


def beacon(surface, scene):
    # A chart fills the operator's table while a strip of the real tower stays visible.
    scenery_sprite(surface, 'beacon_chart', (22, 92, 916, 368))
    light=(909,113)
    scenery_link(surface, 'search_cone', light, (scene.cx,scene.cy), SIGNAL_RADIUS*2)
    bitmap_ui.badge(surface, 'ring', (scene.cx,scene.cy), SIGNAL_RADIUS*2, (141,194,179))
    for i in range(34):
        x=(i*59-scene.clock*.18)%875+42
        y=130+(i*77)%289
        scenery_sprite(surface, 'scratch', (x,y,12,3))
    contact, depths, width, _ = CHANNELS[scene.ship]
    for i,(x,centre) in enumerate(zip(GATE_X,depths)):
        reef(surface,x,102,centre-width-10,i+scene.ship)
        reef(surface,x,438,centre+width+10,i+7-scene.ship)
        for direction,color in ((-1,DANGER),(1,MINT)):
            y=centre+width*direction
            effect_sprite(surface, 'modes/run_gun/harbor/buoy.png', x, y-3, 13, 19)
            status_lamp(surface, (x,y-10), 6, color)
        if scene.phase == 'guide' and i==scene.gates:
            scenery_link(surface, 'cable', (x, centre - width + 9), (x, centre + width - 13), 1)
    hx,hy = HARBOR
    bitmap_ui.badge(surface, 'reticle', (hx,hy), 48, AMBER)
    port_open = scene.phase == 'guide' and scene.gates == len(GATE_X)
    if port_open:
        bitmap_ui.badge(surface, 'ring', (hx, hy), 48, MINT)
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
                bitmap_ui.badge(surface, 'ring', (x, y), 10, (79, 126, 139))
                if pulse < (i+1)*2 and not pulse%2:
                    status_lamp(surface, (x, y), 6, SNOW)
                    bitmap_ui.badge(surface, 'ring', (x, y), 20, (112, 165, 171))
    else:
        for _,x,y in scene.mines():
            effect_sprite(surface, 'mine', x, y, 23, 17)
        scenery_link(surface, 'cable', (scene.sx, scene.sy), (scene.tx, scene.ty), 1)
        bitmap_ui.badge(surface, 'reticle', (scene.tx, scene.ty), 16, AMBER)
        moving = math.hypot(scene.tx-scene.sx,scene.ty-scene.sy) > .01
        vessel(surface,scene.sx,scene.sy,contact,scene.heading,moving)
        bar(surface,(scene.sx-16,scene.sy+17,32,3),scene.hp/3,MINT)
    if scene.clock-scene.last_flash < 7:
        effect_beam(surface, 'amber_bolt', light, (scene.shot_x, scene.shot_y), 11)
    status_lamp(surface, light, 24, AMBER)
    bitmap_ui.badge(surface, 'reticle', (scene.cx,scene.cy), 33, SNOW)
    panel(surface,(32,70,220,26))
    text(surface,f'船队 {scene.ship+1}/3   ·   呼号「{CALLS[scene.ship]}」',43,74,14,TEXT)
    if scene.clock < scene.notice_until:
        status(surface,scene.notice)
