"""Illustrated handover environments and the few moving pieces the crew operates."""
from functools import lru_cache
import math

import pygame

from ...asset_loader import image_asset, image_variant, load_background_source
from ... import bitmap_ui
from . import BACKDROPS
from .art import sprite
from .effect_art import effect_beam, effect_sprite, effect_trail
from .hud import AMBER, DANGER, MINT, bar, panel, text
from .pose import hero_asset
from .scenery import fallback_panorama
from .rescue_scenes import ARRIVAL_TICKS, VALVE_TICKS


@lru_cache(maxsize=2)
def backdrop(stage, size, scene_rect, variant):
    source = load_background_source(f'backgrounds/{BACKDROPS[stage]}-rescue.png', variant)
    if source is None:
        source = fallback_panorama()
    scene = pygame.Rect(scene_rect)
    picture = pygame.transform.smoothscale(source, scene.size)
    if scene.size == size:
        return picture
    # Keep the playable image intact. On a phone the surrounding painting sits behind the controls.
    small = pygame.transform.smoothscale(source, (80, 45))
    crop = pygame.Rect((0, 0), size).fit(small.get_rect())
    crop.size = max(1, crop.w), max(1, crop.h)
    small.fill((51, 65, 77), special_flags=pygame.BLEND_RGB_MULT)
    background = pygame.transform.smoothscale(small.subsurface(crop), size)
    background.blit(picture, scene)
    return background


def piece(surface, name, x, foot, w, h, *, left=False):
    sprite(surface, image_asset(f'modes/run_gun/{name}.png'), x, foot, w, h, left)


def crew(surface, role, x, foot, *, moving=False, left=False, height=67):
    pose = 'run' if moving else 'idle'
    image = image_asset(hero_asset(role, pose))
    if image is not None:
        sprite(surface, image, x, foot, height * image.get_width() / image.get_height(), height, left)


def marker(surface, x, y, label, ready):
    color = MINT if ready else AMBER
    width = max(57, len(label) * 16 + 18)
    panel(surface, (x - width / 2, y - 27, width, 25), color)
    text(surface, label, x, y - 25, 15, color, center=True)
    bitmap_ui.badge(surface, 'pointer', (x,y+3), 13, color)


def boat(surface, x, y, scene):
    bob = 2 * math.sin(scene.clock / 13)
    if scene.moving or scene.arrival:
        piece(surface, 'harbor/wake', x - scene.facing * 62, y + 30 + bob, 105, 26,
              left=scene.facing > 0)
    piece(surface, 'sortie_boat', x, y + 21 + bob, 138, 62, left=scene.facing < 0)


def harbor(surface, scene, finish):
    x, y = scene.plan.marks[0]
    lowered = min(1, (scene.clock - scene.impact[2]) / 24) if scene.mark else 0
    if lowered < 1:
        waterline = surface.surface.get_clip()
        surface.surface.set_clip(waterline.clip(surface.rect((x - 110, y - 47, 220, 79))))
        piece(surface, 'rescue/canal_gate', x, y + 32 + 66 * lowered, 210, 64)
        surface.surface.set_clip(waterline)
    if scene.mark:
        piece(surface, 'harbor/buoy', x - 10, y + 36, 30, 52)
        if not scene.arrival:
            marker(surface, x + 75, y - 23, '出港 →', True)
    else:
        piece(surface, 'harbor/red_lock', x, y + 18, 34, 37)
        marker(surface, x, y - 36, '闸锁', False)
    boat(surface, scene.x + finish * 42, scene.y, scene)


def gantry(surface, scene, finish):
    tx = scene.plan.marks[0][0]
    x, y = scene.x + (tx - scene.x) * finish, scene.y
    for column in (tx - 69, tx + 69):
        piece(surface, 'rescue/bridge_pier', column, 446, 56, 88)
    # The beam descends onto the two visible piers when released.
    beam_y = y + 44 + finish * 86
    piece(surface, 'sortie_hoist', x, 151, 111, 68)
    for offset in (-38, 38):
        effect_beam(surface, 'modes/run_gun/harbor/tow_chain.png',
                    (x + offset * .5, 144), (x + offset, beam_y - 11), 5)
    piece(surface, 'rescue/steel_span', x, beam_y, 172, 21)
    if not scene.arrival:
        marker(surface, tx, 333, '桥座', scene.near_target())


def tunnel(surface, scene, finish):
    tx, ty = scene.plan.marks[0]
    x, y = scene.x, scene.y - finish * 55 + math.sin(scene.clock / 17) * 2
    if scene.arrival:
        effect_beam(surface, 'modes/run_gun/harbor/tow_chain.png', (x, y + 17),
                    (tx, ty - finish * 32 - 10), 5)
    piece(surface, 'escape_capsule', tx, ty + 23 - finish * 32, 68, 55)
    if not scene.arrival:
        marker(surface, tx, ty - 46, '救生舱', scene.near_target())
    piece(surface, 'sortie_sub', x, y + 26, 122, 66, left=scene.facing < 0)


def drydock(surface, scene, finish):
    tx, ty = scene.plan.marks[0]
    piece(surface, 'crane', tx + 67, ty, 179, 160)
    piece(surface, 'cooling_valve', tx, ty, 42, 62)
    by = ty - 58 + finish * 58
    for x in (tx + 83, tx + 139):
        effect_beam(surface, 'modes/run_gun/harbor/tow_chain.png', (x, ty - 116), (x, by - 17), 4)
    piece(surface, 'sortie_boat', tx + 112, by, 103, 46)
    if not scene.arrival:
        marker(surface, tx, ty - 72, '放艇绞盘', scene.near_target())
    operator(surface, scene)


def operator(surface, scene):
    crew(surface, scene.operator, scene.x, scene.y, moving=scene.moving and scene.clock // 8 % 2 == 0,
         left=scene.facing < 0)


def glacier(surface, scene, finish):
    tx, ty = scene.plan.marks[0]
    x = scene.x + finish * 75
    piece(surface, 'scenery/exit_flag', tx + 23, ty, 29, 66)
    if not scene.arrival:
        crew(surface, 'ice', tx, ty, height=59)
        marker(surface, tx, ty - 74, '侦察员', scene.near_target())
    else:
        crew(surface, 'ice', x - 26, ty - 12, height=45)
    piece(surface, 'sortie_sled', x, scene.y + 2, 135, 60, left=scene.facing < 0)


def railway(surface, scene, finish):
    tx, ty = scene.plan.marks[0]
    coupling = min(1, finish * 3)
    roll = max(0, finish - 1 / 3) * 84
    x = scene.x + (tx - scene.x) * coupling - roll
    car_x = tx + 118 - roll
    for offset in (-25, 21):
        piece(surface, 'crate', car_x + offset, ty - 17, 45, 47)
    piece(surface, 'rail_cart', car_x, ty, 130, 31)
    piece(surface, 'sortie_engine', x, scene.y, 148, 67)
    if not scene.arrival:
        marker(surface, tx + 54, ty - 71, '补给车钩', scene.near_target())


def lighthouse(surface, scene, finish):
    for i, (x, y) in enumerate(scene.plan.marks):
        bob = 2.5 * math.sin(scene.clock / 18 + i)
        piece(surface, 'harbor/buoy', x, y + 14 + bob, 30, 48)
        if i == scene.mark:
            marker(surface, x, y - 48, f'航标 {i + 1}', True)
    boat(surface, scene.x + finish * 56, scene.y, scene)


def pump(surface, scene, finish):
    x, y = scene.plan.marks[0]
    piece(surface, 'cooling_valve', x, y, 61, 93)
    if not scene.arrival:
        marker(surface, x, y - 110, '冷却主阀', scene.near_target())
    bar(surface, (x - 37, y - 101, 74, 6), 1 if finish else scene.work / VALVE_TICKS, MINT)
    operator(surface, scene)


def temple(surface, scene, finish):
    piece(surface, 'tide_door', 822, scene.y - finish * 32, 92, 140)
    for i, (x, y) in enumerate(scene.plan.marks):
        piece(surface, 'rescue/tide_seal', x, y, 47, 80)
        if i < scene.mark:
            effect_sprite(surface, 'water_aura', x, y - 54, 45, 45, opacity=150)
        elif i == scene.mark:
            marker(surface, x, y - 90, f'潮印 {i + 1}', scene.near_target())
    operator(surface, scene)


def lift(surface, scene, finish):
    for side in (119, 841):
        for i in range(3):
            y = 80 + (i * 158 + scene.height * 1.8) % 474
            piece(surface, 'power_relay', side, y, 15, 28)
    floor = scene.y + 2 - finish * 20
    piece(surface, 'rescue/steel_span', 480, floor + 43, 742, 47)
    crew(surface, scene.operator, scene.x, floor, left=scene.facing < 0,
         moving=scene.moving and scene.clock // 8 % 2 == 0)
    for _, x, y, warning in scene.rocks():
        if warning:
            marker(surface, x, 136, '落石', False)
            bitmap_ui.stamp(surface, 'meter', (x-22,floor-1,44,3), DANGER)
        else:
            effect_sprite(surface, 'debris', x, y, 53, 52, angle=8 * (scene.clock // 3 % 45))


def mycelium(surface, scene, finish):
    for i, (x, y) in enumerate(scene.plan.marks):
        piece(surface, 'rescue/spore_canister', x, y, 46, 66)
        if i < scene.mark:
            effect_sprite(surface, 'water_aura', x, y - 46, 52, 52, opacity=165)
        elif i == scene.mark:
            marker(surface, x, y - 82, f'孢囊 {i + 1}', scene.near_target())
    if scene.arrival:
        effect_sprite(surface, 'water_aura', scene.x, scene.y - 30, 84 + finish * 40, 84 + finish * 40, opacity=150)
    operator(surface, scene)


def skyisland(surface, scene, finish):
    for i, (x, y) in enumerate(scene.plan.marks):
        bob = 3 * math.sin(scene.clock / 16 + i)
        color = MINT if i < scene.mark else AMBER
        effect_sprite(surface, 'modes/run_gun/rescue/wind_ring.png', x, y + bob, 84, 84, tint=color)
        if i == scene.mark:
            marker(surface, x, y - 62 + bob, f'风环 {i + 1}', True)
    bob = 2.5 * math.sin(scene.clock / 14)
    piece(surface, 'sortie_bomber', scene.x + finish * 64, scene.y + 24 + bob, 146, 62, left=scene.facing < 0)


PAINTERS = (harbor, gantry, tunnel, drydock, glacier, railway, lighthouse, pump, temple, lift,
            mycelium, skyisland)


def draw_rescue(surface, scene):
    size = surface.surface.get_size()
    rect = surface.rect((0, 0, 960, 540))
    # Key backdrop on the unshaken centered viewport so camera shake shifts the cached image instead of re-decoding.
    base_rect = ((size[0] - rect[2]) // 2, (size[1] - rect[3]) // 2, rect[2], rect[3])
    picture = backdrop(scene.stage, size, base_rect, image_variant())
    dx, dy = rect[0] - base_rect[0], rect[1] - base_rect[1]
    if dx or dy:
        surface.surface.fill((7, 19, 30))
    surface.blit_pixels(picture, (dx, dy))
    PAINTERS[scene.stage](surface, scene, scene.arrival / ARRIVAL_TICKS)
    for x, y, dx, dy in scene.shells:
        effect_trail(surface, 'amber_bolt', x, y, dx, dy, 36, 11)
    if scene.impact:
        x, y, when = scene.impact
        age = scene.clock - when
        if age < 15:
            effect_sprite(surface, 'blast', x, y, 40 + age * 3, 40 + age * 3, opacity=255 - age * 16)
