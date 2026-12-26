"""Cross-sections, bridges and landmarks aligned to the actual walkable surfaces."""
import math
from functools import lru_cache
from pathlib import Path

import pygame

from ...asset_loader import ASSET_DIR, image_asset, scale_surface_cached
from .effect_art import effect_sprite
from .scenery import scenery_link, scenery_sprite


STONE = {'culvert', 'bastion', 'spiral', 'beacon', 'cascade', 'sanctum'}
ROCK = {'reef', 'rift', 'ridge', 'grotto', 'vent'}
TRAIN = {'freight', 'hopper', 'boiler'}
FUNGUS = {'canopy', 'mycelia'}
SKY = {'skybridge', 'citadel'}
LANDMARK = {
    'cantilever': ('crane', 320, 225), 'cascade': ('tunnel', 271, 176),
    'hull': ('route_wreck', 420, 224), 'hold': ('crane', 280, 210),
    'slip': ('route_wreck', 470, 270), 'basin': ('route_wreck', 347, 196),
    'truss': ('crane', 250, 190), 'gantry': ('lift', 209, 261),
    'culvert': ('tunnel', 329, 202), 'reef': ('tunnel', 251, 140),
    'rift': ('route_glacier', 391, 279), 'ridge': ('route_glacier', 479, 339),
    'grotto': ('route_glacier', 313, 206), 'freight': ('route_locomotive', 306, 172),
    'hopper': ('route_locomotive', 270, 139), 'boiler': ('route_locomotive', 446, 229),
    'bastion': ('route_lighthouse', 205, 249), 'spiral': ('route_lighthouse', 235, 296),
    'beacon': ('route_lighthouse', 290, 343),
    'vent': ('lift', 182, 231), 'sanctum': ('tunnel', 362, 225),
    'caisson': ('crane', 280, 262),
    'canopy': ('route_mushroom', 360, 275), 'mycelia': ('route_mushroom', 300, 230),
    'skybridge': ('route_windmill', 330, 270), 'citadel': ('route_windmill', 390, 315),
}


CHUNK_WIDTH, GROUND_TOP, SEAM, COLUMNS = 480, 358, 542, 4


def draw_weather(surface, stage, camera, tick):
    width = surface.get_size()[0]
    for i in range(round(26 * width / 960)):
        if stage in (2, 3, 8, 9):
            x = (i * 137 - camera * .25 + 8 * math.sin(tick / 100 + i)) % width
            y = (i * 83 - tick * (.24 + i % 3 * .1)) % 540
            if stage != 3 or y > 370:
                size = 4 + i % 3 * 2
                scenery_sprite(surface, 'bubble', (x, y, size, size))
        elif stage == 4:
            x = (i * 131 - camera * .21 - tick * .7 + 8 * math.sin(i + tick / 55)) % width
            y = (i * 87 + tick * (.65 + i % 3 * .3)) % 540
            size = 3 + i % 3
            scenery_sprite(surface, 'snowflake', (x, y, size, size))
        elif stage == 10:
            x = (i * 139 - camera * .22 + 16 * math.sin(tick / 68 + i * .7)) % width
            y = (i * 79 - tick * (.32 + i % 3 * .14)) % 540
            size = 6 + i % 4 * 2
            tint = (102, 250, 214) if i % 3 else (228, 132, 255)
            scenery_sprite(surface, 'spore', (x, y, size, size), tint=tint)
        elif stage == 11:
            x = (i * 197 - camera * .32 - tick * (3.6 + i % 3 * 1.1)) % (width + 64) - 32
            y = (i * 73 + 6 * math.sin(tick / 60 + i)) % 440 + 20
            w = 34 + i % 3 * 14
            scenery_sprite(surface, 'wind_streak', (x, y, w, 5))
        elif stage in (5, 7):
            x = (i * 173 - camera * .25 - tick * (1.7 + i % 2)) % width
            effect_sprite(surface, 'muzzle', x, 514 - (i * 67 + tick * .65) % 252, 7, 3, opacity=145)
        else:
            drift = tick * (3.2 + i % 4 * .75)
            x, y = (i * 173 - camera * .34 - drift * .34) % (width + 10), (i * 89 + drift) % 548
            scenery_sprite(surface, 'rain', (x, y, 12 if stage == 6 else 5, 13))


@lru_cache(maxsize=3)
def ground_sheet(stage, name):
    # Packed paletted PNGs stay indexed. Only the few visible cells need RGBA scaling.
    return pygame.image.load(str(Path(ASSET_DIR) / 'modes/run_gun/ground' / f'{name}_{stage+1:02}.png'))


@lru_cache(maxsize=24)
def ground_cell(sheet, column, row, height):
    cell = pygame.Surface((CHUNK_WIDTH, height), pygame.SRCALPHA)
    cell.blit(sheet, (0, 0), (column * CHUNK_WIDTH, row * height, CHUNK_WIDTH, height))
    return cell


def ground_face(surface, terrain, stage, camera):
    floor = ground_sheet(stage, 'floor')
    start = math.floor((camera + surface.visible.left) / CHUNK_WIDTH)
    stop = math.ceil((camera + surface.visible.right + 1) / CHUNK_WIDTH)
    height = SEAM - GROUND_TOP
    last = math.ceil(terrain.ground[-1][0] / CHUNK_WIDTH)
    seam = surface.point((0, SEAM))[1]
    top = surface.point((0, GROUND_TOP))[1]
    for i in range(start, stop):
        index = min(last, max(0, i))
        x = surface.point((i * CHUNK_WIDTH - camera, 0))[0]
        right = surface.point(((i + 1) * CHUNK_WIDTH - camera, 0))[0]
        tile = ground_cell(floor, index % COLUMNS, index // COLUMNS, height)
        surface.blit_pixels(scale_surface_cached(tile, (right-x, seam-top)), (x, top))
        if surface.visible.bottom > SEAM:
            depth = ground_cell(ground_sheet(stage, 'depth'), 0, 0, 240)
            for y in range(SEAM, surface.visible.bottom + 1, 240):
                py = surface.point((0, y))[1]
                ph = surface.point((0, y+240))[1] - py
                surface.blit_pixels(scale_surface_cached(depth, (right-x, ph)), (x, py))


def draw_span(surface, span, terrain, camera, stage):
    x, y, width, style = span.x - camera, span.y, span.width, span.style
    if style == 'parapet' or x > surface.visible.right or x + width < surface.visible.left:
        return
    if style == 'step':
        scenery_sprite(surface, 'deck_step', (x, y, width, 32))
        return
    art = ('fungal_cap' if style in FUNGUS or (stage == 10 and style == 'grotto')
           else 'sky_deck' if style in SKY or (stage == 11 and style in ('cantilever', 'beacon'))
           else 'viaduct' if style in STONE else 'glacier_shelf' if style in ROCK and stage == 4
           else 'basalt_shelf' if style in ROCK else 'train_car' if style in TRAIN else 'walkway')
    pieces = max(1, round(width / (220 if style in (ROCK | FUNGUS | SKY) else 170)))
    for i in range(pieces):
        left, right = round(i * width / pieces), round((i+1) * width / pieces)
        if x + right < surface.visible.left or x + left > surface.visible.right:
            continue
        floor = terrain.floor_y(span.x + (left + right) / 2)
        depth = (54 if style in TRAIN else min(68, max(38, floor-y+2)) if art == 'walkway'
                 else max(38, floor-y+3))
        top = y - depth * .12 if style in TRAIN else y
        scenery_sprite(surface, art, (x+left, top, right-left+1, depth))


def draw_bulkhead(surface, wall, stage, camera):
    x, y, w, h = wall.x-camera, wall.y, wall.w, wall.h
    if x > surface.visible.right or x + w < surface.visible.left:
        return
    if stage == 4:
        scenery_sprite(surface, 'glacier_shelf', (x, y, w, h))
    elif stage == 10:
        scenery_sprite(surface, 'fungal_cap', (x, y, w, h))
    elif stage == 11:
        scenery_sprite(surface, 'sky_deck', (x, y, w, h))
    else:
        scenery_sprite(surface, 'bulkhead_hatch', (x, y, w, h))


def draw_mover(surface, stage, rect, camera):
    x, y, w = rect.x-camera, rect.y, rect.w
    if x + w < surface.visible.left or x > surface.visible.right:
        return
    if stage in (0, 1, 6, 7, 9):
        for end in (x+7, x+w-8):
            scenery_link(surface, 'cable', (end, surface.visible.top), (end, y+3), 3)
        scenery_sprite(surface, 'rail_mover', (x, y-4, w, 32))
    elif stage == 5:
        scenery_link(surface, 'pipe', (x-155,y+28), (x+w+155,y+28), 4)
        scenery_sprite(surface, 'rail_mover', (x, y-4, w, 32))
    else:
        scenery_link(surface, 'cable', (x-185, y-81), (x+w+185, y-81), 3)
        for end in (x+9, x+w-9):
            scenery_link(surface, 'cable', (end,y+1), (x+w/2,y-78), 3)
        scenery_sprite(surface, 'winch_wheel', (x+w/2-6, y-84, 12, 12))
        if stage == 4:
            scenery_sprite(surface, 'glacier_shelf', (x, y, w, 26))
        elif stage == 10:
            scenery_sprite(surface, 'fungal_cap', (x, y, w, 28))
        elif stage == 11:
            scenery_sprite(surface, 'sky_deck', (x, y, w, 28))
        else:
            scenery_sprite(surface, 'rail_mover', (x, y-4, w, 32))


def draw_route(surface, actor, camera, sprite):
    terrain = actor.terrain
    width = surface.get_size()[0]
    for index, (start, end, style) in enumerate(terrain.sections):
        if end < camera - 420 or start > camera + width + 400:
            continue
        name, w, h = LANDMARK[style]
        for ordinal, anchor in enumerate((start + 460, start + (end - start) * .62)):
            if not -10 - w / 2 <= anchor - camera <= width + 10 + w / 2:
                continue
            scale = 1 if ordinal == 0 else .68
            sprite(surface, image_asset(f'modes/run_gun/{name}.png'), anchor - camera,
                   terrain.floor_y(anchor) + 7, w * scale, h * scale, bool(index % 2 and ordinal))
    for kind, wx, y, w, h in actor.props:
        x = wx - camera
        if kind != 'ladder' and x + w >= 0 and x <= width:
            sprite(surface, image_asset(f'modes/run_gun/{kind}.png'), x + w / 2, y, w, h)
    for deck in terrain.spans:
        draw_span(surface, deck, terrain, camera, actor.stage)
    for wall in terrain.barriers:
        draw_bulkhead(surface, wall, actor.stage, camera)
    ground_face(surface, terrain, actor.stage, camera)
    for left, low, right, high in actor.ramps:
        if left <= camera + width and right >= camera:
            a, b = left - camera, right - camera
            scenery_link(surface, 'deck_lip', (a, low+5), (b, high+5), 11)
    for kind, wx, y, w, h in actor.props:
        if kind == 'ladder' and camera - w < wx < camera + width and h > 0:
            sprite(surface, image_asset('modes/run_gun/ladder.png'), wx + w / 2 - camera, y, w, h)
    for rect in actor.moving_decks(actor.tick):
        draw_mover(surface, actor.stage, rect, camera)
