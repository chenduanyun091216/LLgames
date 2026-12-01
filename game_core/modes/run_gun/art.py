"""Paint the evacuation route at the selected resolution."""
import math
from functools import lru_cache

import pygame

from ...arcade import flipped
from ...asset_loader import cover_image_asset, image_asset, image_variant, scale_surface_cached
from ...entities import draw_ice_status
from ...render import Draw, RenderSurface, trim_transparent
from ...visuals import draw_muzzle_flash
from . import BACKDROPS
from .controls import portrait_controls
from .encounter import BOSSES, WARNINGS, zone_bounds
from .feedback import draw_fire_shield, draw_round, draw_skill
from .hud import AMBER, DANGER, MINT, draw_hud, panel, text
from .pose import GUN_ART, armed_pose, gun_offset, hand_position, muzzle_position
from .radiation import draw_radiation
from .skills import CAST_POSE_MS
from .stage import CARGO_FLOOR, CARGO_X

DECK_COLORS = (((70, 70, 69), (207, 156, 92)), ((49, 68, 82), (164, 192, 184)),
               ((32, 69, 83), (99, 177, 170)))
RECOIL = {'pistol': 2, 'rifle': 2, 'shotgun': 4, 'sniper': 5}
ENEMY_ACTION_ART = {'jelly': 'animations/enemies/enemy_jellyfish_action.png',
                    'sentry': 'animations/enemies/enemy_mecha_crab_action.png'}


@lru_cache(maxsize=3)
def backdrop(stage, size, variant):
    return cover_image_asset('backgrounds/' + BACKDROPS[stage], (round(size[0] * 1.14), size[1]), variant=variant)


@lru_cache(maxsize=128)
def aimed_gun(image, width, height, native_flip, angle, facing):
    gun = scale_surface_cached(trim_transparent(image)[0], (width, height))
    if native_flip:
        gun = flipped(gun)
    if angle:
        gun = pygame.transform.rotate(gun, -angle)
    return flipped(gun) if facing < 0 else gun


def sprite(surface, art, x, y, w, h, reverse=False):
    if art is None:
        return None
    image = scale_surface_cached(art, (surface.length(w), surface.length(h)))
    if reverse:
        image = flipped(image)
    rect = image.get_rect(midbottom=surface.point((x, y)))
    surface.blit_pixels(image, rect)
    return image, rect


def atmosphere(surface, stage, camera, tick):
    for i in range(35):
        if stage != 2:
            drift = tick * (3.2 + i % 4 * .75)
            x, y = (i * 173 - camera * .34 - drift * .34) % 970, (i * 89 + drift) % 548
            tint = (83, 121, 150) if i % 5 == 0 else (51, 84, 111)
            Draw.line(surface, tint, (x, y), (x - 4, y + 12))
        else:
            x = (i * 137 - camera * .25 + 8 * math.sin(tick / 100 + i)) % 960
            y = (i * 83 - tick * (.24 + i % 3 * .1)) % 540
            Draw.circle(surface, (81, 143, 154), (x, y), 1 + i % 3, 1)


def draw_platforms(surface, actor, camera):
    base, lip = DECK_COLORS[actor.stage]
    for kind, wx, y, w, h in actor.props:
        x = wx - camera
        if x + w >= 0 and x <= 960:
            sprite(surface, image_asset(f'modes/run_gun/{kind}.png'), x + w / 2, y, w, h)
    deck = image_asset('props/dock.png')
    for platform in (*actor.platforms, actor.cargo()):
        x, y, w, h = platform.move(-camera, 0)
        if x + w < 0 or x > 960:
            continue
        if deck is None:
            Draw.rect(surface, base, (x, y, w, h))
        else:
            count = max(1, round(w / (h * 6)))
            for i in range(count):
                start, end = round(i * w / count), round((i + 1) * w / count)
                if x + end >= 0 and x + start <= 960:
                    sprite(surface, deck, x + (start + end) / 2, y + h, end - start, h)
        Draw.line(surface, lip, (x, y + 1), (x + w, y + 1), 2)
    for left, low, right, high in actor.ramps:
        if right < camera or left > camera + 960:
            continue
        Draw.line(surface, base, (left - camera, low + 8), (right - camera, high + 8), 11)
        Draw.line(surface, lip, (left - camera, low), (right - camera, high), 4)
        for x in range(left + 6, right, 25):
            y = low + (x - left) * (high - low) / (right - left)
            Draw.line(surface, (138, 127, 105), (x - camera, y + 1), (x - camera - 4, y + 8), 2)


def world_label(surface, x, y, value, color=AMBER, width=108):
    panel(surface, (x - width / 2, y, width, 24), color)
    text(surface, value, x, y + 3, 13, color, center=True)


def draw_landmarks(surface, actor, camera):
    for canister in actor.encounter.canisters:
        x, y, hp = canister
        if hp <= 0 or not camera - 30 < x < camera + 990:
            continue
        box = actor.encounter.canister_box(canister).move(-camera, 0)
        Draw.rect(surface, (104, 56, 42), box, border_radius=5)
        for offset in (6, 30):
            Draw.rect(surface, (179, 116, 78), (box.x - 2, box.y + offset, box.w + 4, 4), border_radius=2)
        cx = box.centerx
        Draw.polygon(surface, AMBER, ((cx, box.y + 14), (cx - 7, box.y + 26), (cx + 7, box.y + 26)))
        Draw.line(surface, (103, 58, 43), (cx, box.y + 17), (cx, box.y + 23), 2)
    for index, marker in enumerate(actor.markers):
        x = marker - camera
        if -30 < x < 990:
            y = actor.encounter.floor(marker).top
            tint = MINT if actor.marker_index > index else (163, 142, 103)
            Draw.line(surface, (51, 85, 97), (x, y), (x, y - 32), 5)
            Draw.circle(surface, tint, (x, y - 33), 4)
            Draw.circle(surface, tint, (x, y - 33), 7, 1)
    if actor.stage == 0:
        x = 2580 - camera
        if -70 < x < 1030:
            world_label(surface, x, 361, '甲板捷径')
            world_label(surface, x, 433, '货舱 · 物资')
        if not actor.mission.cargo and camera - 50 <= CARGO_X <= camera + 1010:
            x, y = CARGO_X - camera, CARGO_FLOOR
            sprite(surface, image_asset('modes/run_gun/crate.png'), x, y, 61, 48)
            Draw.rect(surface, AMBER, (x - 29, y - 44, 58, 40), 2, 4)
            if abs(actor.x - CARGO_X) < 148:
                world_label(surface, x, y - 83, '操作  回收物资' if actor.touch else 'F  回收物资')

    x = actor.EXIT - camera
    if x > 1150:
        return
    ready = actor.mission.ready(actor.encounter)
    marker_color = MINT if ready else AMBER
    for stripe in range(8):
        px = x + stripe * 12
        Draw.line(surface, marker_color, (px, 396), (px + 8, 396), 3)
    Draw.line(surface, marker_color, (x, 396), (x, 320), 2)
    Draw.polygon(surface, marker_color, [(x, 321), (x + 34, 329), (x, 338)])
    if ready:
        world_label(surface, x + 33, 299, '撤离区', MINT, 72)
    if actor.stage == 0:
        winch = actor.mission.winch_x - camera
        Draw.rect(surface, (50, 72, 80), (winch - 27, 369, 54, 31), border_radius=5)
        Draw.circle(surface, AMBER, (winch, 365), 17, 2)
        theta = actor.tick * .17 if actor.mission.winch_at is not None else .23
        for i in range(4):
            angle = theta + i * math.pi / 2
            Draw.line(surface, (211, 163, 100), (winch, 365), (winch + 15 * math.cos(angle), 365 + 15 * math.sin(angle)), 3)
        Draw.circle(surface, AMBER, (winch, 365), 4)
        if actor.encounter.boss['hp'] <= 0 and abs(actor.x - actor.mission.winch_x) < 185 and not ready:
            trigger = '操作  启动绞盘' if actor.touch else 'F  启动绞盘'
            world_label(surface, winch, 321, '绞盘运转中' if actor.mission.winch_at is not None else trigger)
    elif actor.stage == 1:
        for i, value in enumerate(actor.objectives):
            valve = x - 155 + i * 120
            tint = MINT if value >= 24 else AMBER
            Draw.circle(surface, (26, 52, 62), (valve, 346), 17)
            Draw.circle(surface, tint, (valve, 346), 15, 3)
            Draw.line(surface, tint, (valve - 10, 346), (valve + 10, 346), 2)
            if 0 < value < 24:
                Draw.line(surface, tint, (valve - 13, 368), (valve - 13 + 26 * value / 24, 368), 3)
    else:
        for i, value in enumerate(actor.objectives):
            if value < 10:
                core = actor.core_rect(i).move(-camera, 0)
                Draw.ellipse(surface, (24, 57, 72), core)
                Draw.ellipse(surface, AMBER, core, 3)
                Draw.circle(surface, (255, 229, 154), core.center, 5 + (actor.tick // 6) % 4)


def draw_hazards(surface, encounter, camera):
    for zone in encounter.zones:
        kind, _, _, start, _ = zone
        area = zone_bounds(zone).move(-camera, 0)
        if area.right < 0 or area.left > 960:
            continue
        if encounter.clock < start:
            color = (239, 171, 91)
            Draw.rect(surface, color, (area.x, area.y, area.w, area.h), 1, 5)
            Draw.line(surface, color, (area.left, area.bottom - 3), (area.right, area.bottom - 3), 3)
            world_label(surface, area.centerx, max(119, area.top - 29), WARNINGS[kind], color, 116)
            continue
        if kind == 'shockwave':
            asset = 'bosses/ancient_whale/effects/whale_reef_crescent.png'
        elif kind == 'geyser':
            asset = 'bosses/ancient_whale/effects/whale_breach_column.png'
        elif kind == 'drill':
            asset = 'bosses/mecha_lizard/effects/mecha_plasma_rail.png'
        else:
            for i in range(12):
                x = area.left + (i * 41 + encounter.clock * 2) % area.w
                y = area.bottom - (i * 29 + encounter.clock * 4) % area.h
                tint = (124, 203, 221) if kind == 'surge' else (171, 184, 186)
                Draw.line(surface, tint, (x, y), (min(area.right, x + 14), max(area.top, y - 16)), 3)
            Draw.rect(surface, DANGER if kind == 'steam' else (115, 205, 224), area, 2, 4)
            continue
        sprite(surface, image_asset(asset), area.centerx, area.bottom, area.w, area.h)


def draw_enemies(surface, actor, camera):
    world = actor.encounter
    _, boss_asset, _ = BOSSES[actor.stage]
    art = {'turret': 'modes/run_gun/turret_light.png' if actor.stage == 0 else 'modes/run_gun/turret.png',
           'jelly': 'enemies/enemy_jellyfish.png', 'sentry': 'enemies/enemy_mecha_crab.png',
           'boss': f'bosses/{boss_asset}.png'}
    for origin, hp in actor.crabs:
        if hp > 0 and camera - 70 < origin < camera + 1030:
            rect = actor.crab_rect(origin)
            sprite(surface, image_asset('enemies/enemy_crab.png'), rect.centerx - camera, rect.bottom + 3, 48, 37)
            if origin in world.frozen_crabs:
                draw_ice_status(surface, rect.centerx - camera, rect.centery, 40, 30,
                                world.clock, frozen=True, frozen_until=0)
    for unit in world.units:
        x, y = unit['x'] - camera, unit['y']
        if unit['hp'] <= 0 or not -110 < x < 1070:
            continue
        kind = unit['kind']
        hitbox = world.box(unit)
        width, height = hitbox.size if kind == 'turret' else (hitbox.w * 1.2, hitbox.h * 1.15)
        frozen = world.clock < unit.get('frozen_until', 0)
        recoil = max(0, 6 - (world.clock - unit.get('recoil', -20)))
        hit_age = world.clock - unit.get('hit', -1000)
        dashing = kind == 'jelly' and world.clock < unit.get('dash_until', 0)
        action_art = ENEMY_ACTION_ART.get(kind) if not frozen and (unit['fire'] or dashing or recoil) else None
        image = image_asset(action_art) if action_art else None
        sprite(surface, image or image_asset(art[kind]), x - unit['facing'] * (recoil * .66 + max(0, 4 - hit_age)),
               hitbox.bottom, width, height, unit['facing'] > 0)
        if world.clock < unit.get('arrives', 0):
            spread = 11 + (unit['arrives'] - world.clock) * .5
            Draw.circle(surface, DANGER, (x, y), spread, 2)
            world_label(surface, x, y - 58, '增援', DANGER, 48)
        if frozen:
            draw_ice_status(surface, x, y, width, height * .85, world.clock, frozen=True, frozen_until=0)
        if kind != 'boss' and unit['hp'] < unit['max_hp']:
            Draw.rect(surface, (33, 46, 54), (x - 18, hitbox.top - 8, 36, 4), border_radius=2)
            Draw.rect(surface, DANGER, (x - 18, hitbox.top - 8, 36 * unit['hp'] / unit['max_hp'], 4), border_radius=2)
        if unit['fire'] and not frozen:
            reach = 118 if kind == 'boss' else 77
            charge = max(0, min(1, 1 - (unit['fire'] - world.clock) / 52))
            end = x + reach * unit['dx'], y + reach * unit['dy']
            muzzle = x + unit['dx'] * 17, y + unit['dy'] * 12
            Draw.line(surface, DANGER, muzzle, end, 1 + charge)
            Draw.circle(surface, AMBER, end, 6 + charge * 3, 1)
            Draw.circle(surface, (255, 155, 87), muzzle, 3 + charge * 4)
        elif dashing:
            for i in (1, 2, 3):
                Draw.circle(surface, (153, 132, 220), (x - i * unit['dx'] * 10, y - i * unit['dy'] * 11), 5 - i, 1)
    for bx, by, dx, dy, _, strong in world.shots:
        x = bx - camera
        if -28 < x < 988:
            radius = 7 if strong else 5
            Draw.line(surface, (220, 86, 66), (x - dx * 4, by - dy * 4), (x, by), radius)
            Draw.circle(surface, (255, 191, 104), (x, by), radius)
            Draw.circle(surface, (255, 249, 209), (x, by), 3)


def draw_hero(surface, x, y, tick, character, facing, low, moving, grounded, weapon, cast, shot, aim, boost, alive):
    now = tick * 1000 // 60
    shot_age = now - shot
    firing = 0 <= shot_age < 90
    pose = armed_pose(tick, low, moving, grounded)
    if cast is not None and 0 <= now - cast < CAST_POSE_MS:
        pose = 'cast'
    if not alive:
        low, pose = True, 'low'
    art = image_asset('props/water_idle.png' if (character, pose) == ('water', 'idle')
                      else f"modes/run_gun/{character or 'fisher'}_{pose}.png")
    height = 43 if low else 65
    width = height * art.get_width() / art.get_height() if art else 52
    feet = y - (pose == 'run')
    Draw.ellipse(surface, (9, 18, 25), (x - 24, y - 3, 48, 9))
    if now < boost and alive:
        Draw.ellipse(surface, (109, 227, 222), (x - 30, y - 6, 60, 13), 2)
        for i in range(5):
            theta = tick * .12 + i * math.tau / 5
            Draw.circle(surface, (178, 246, 239), (x + math.sin(theta) * 30, y - 12 - (i * 19 + tick) % 46), 2)
    body = sprite(surface, art, x, feet, width, height, facing < 0)
    if pose == 'cast' or not alive:
        return
    gun = GUN_ART[weapon]
    image = image_asset(f'weapons/weapon_{gun.asset}.png')
    aim = aim or (facing, 0)
    hand = hand_position(x, feet, character, pose, facing)
    if image is not None:
        angle = round(math.degrees(math.atan2(aim[1], abs(aim[0]))))
        gun_image = aimed_gun(image, surface.length(gun.width), surface.length(gun.height), gun.flip, angle, facing)
        ox, oy = gun_offset(gun, (.5, .5), aim, facing)
        recoil = RECOIL[weapon] * (1 - shot_age / 90) if firing else 0
        center = surface.point((hand[0] + ox - aim[0] * recoil, hand[1] + oy - aim[1] * recoil))
        surface.blit_pixels(gun_image, gun_image.get_rect(center=center))
        if body is not None:
            body_image, body_rect = body
            grip = pygame.Rect(0, 0, surface.length(8), surface.length(6))
            grip.center = surface.point(hand)
            grip = grip.clip(body_rect)
            surface.surface.blit(body_image, grip, grip.move(-body_rect.x, -body_rect.y))
    if firing:
        draw_muzzle_flash(surface, muzzle_position(hand, gun, aim, facing), aim, weapon, 1 - shot_age / 90, scale=.62)


def draw_rescue(surface, x, y, progress, label):
    world_label(surface, x, y - 84, label, DANGER, 93)
    if progress:
        Draw.line(surface, MINT, (x - 32, y - 62), (x - 32 + 64 * progress / 72, y - 62), 3)


def draw_scene(actor, target, *, teammates=()):
    viewport = pygame.Rect(0, 0, 960, 540).fit(target.get_rect())
    viewport.center = target.get_rect().center
    portrait = actor.touch and portrait_controls(target.get_height(), viewport.h)
    if viewport.size != target.get_size():
        target.fill((7, 19, 30))
    pixels = target.subsurface(viewport)
    surface = RenderSurface(pixels, (960, 540), viewport.size, (0, 0), desktop_ui=True)
    camera, tick = int(actor.camera), actor.tick
    bg = backdrop(actor.stage, viewport.size, image_variant())
    if bg is None:
        pixels.fill((16, 46, 65))
    else:
        travel = max(0, min(1, camera / (actor.length - actor.WIDTH)))
        pixels.blit(bg, (-round((bg.get_width() - viewport.w) * travel), 0))

    atmosphere(surface, actor.stage, camera, tick)
    draw_platforms(surface, actor, camera)
    draw_landmarks(surface, actor, camera)
    draw_hazards(surface, actor.encounter, camera)
    draw_enemies(surface, actor, camera)

    player = actor.player
    now = tick * 1000 // 60
    alive = getattr(actor, 'view_alive', actor.state != 'lost')
    crouching = getattr(actor, 'crouching', False)
    if tick >= actor.safe_until or tick % 8 < 6 or not alive:
        draw_hero(surface, actor.x - camera, actor.y, tick, player.character, actor.facing,
                  crouching, abs(actor.vx) > 5, actor.grounded, player.current_weapon,
                  player.animation_skill_at, -1000 if now < actor.radiation.laser_until else player.last_shot_time,
                  getattr(actor, 'aim', None),
                  player.water_boost_until, alive)
    if alive and now < player.fire_shield_until and player.fire_shield_hits:
        draw_fire_shield(surface, actor.x - camera, actor.y, tick, crouching)
    if not alive and getattr(actor, 'view_party', False):
        draw_rescue(surface, actor.x - camera, actor.y, getattr(actor, 'rescue_progress', 0), '待救援')

    for mate in teammates:
        x, y = mate['x'] - camera, mate['y']
        if not -70 < x < 1030:
            continue
        shot = -1000 if now < mate.get('laser_until', 0) else mate.get('shot', -1000)
        draw_hero(surface, x, y, tick, mate.get('character'), mate['facing'], mate['crouching'], mate.get('moving'),
                  mate.get('grounded', True), mate.get('weapon', 'pistol'), mate.get('cast'), shot, mate.get('aim'),
                  mate.get('boost', 0), mate['alive'])
        if mate['alive']:
            deadline, hits = mate.get('shield', (0, 0))
            if now < deadline and hits:
                draw_fire_shield(surface, x, y, tick, mate['crouching'])
            world_label(surface, x, y - 87, f"P{mate['slot']}", MINT, 37)
        else:
            draw_rescue(surface, x, y, mate.get('rescue', 0), '操作救援' if actor.touch else '按 F 救援')

    world_layer = RenderSurface(pixels, (960, 540), viewport.size, surface.point((-camera, 0)), desktop_ui=True)
    for bullet in actor.bullets:
        if -46 < bullet.x - camera < 1010:
            draw_round(world_layer, bullet)
    for effect in actor.effects:
        draw_skill(surface, effect, camera, actor.encounter.clock)
    radiation = getattr(actor, 'radiation_view', None)
    if radiation is None:
        radiation = actor.radiation.snapshot()
    if any(radiation):
        draw_radiation(world_layer, actor.x, actor.y, radiation, actor.encounter.clock)
    for mate in teammates:
        radiation = mate.get('radiation', ())
        if any(radiation):
            draw_radiation(world_layer, mate['x'], mate['y'], radiation, actor.encounter.clock)
    actor.combat_feedback.draw(world_layer)

    control_surface = (RenderSurface(target, (960, 540), viewport.size, viewport.topleft, desktop_ui=True)
                       if portrait else surface)
    draw_hud(actor, surface, control_surface, portrait=portrait)
