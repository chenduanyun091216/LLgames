"""Cross-sections, bridges and landmarks aligned to the actual walkable surfaces."""
import math
from functools import lru_cache
from pathlib import Path

import pygame

from ...asset_loader import ASSET_DIR, image_asset, image_variant, scale_surface_cached
from .effect_art import effect_sprite
from .mech_art import draw_destructible_terrain_overlays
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
    count = round(26 * width / 960)
    if stage in (2, 3, 8, 9):
        src = image_asset('modes/run_gun/scenery/bubble.png')
        if src is None:
            return
        sprites = tuple(scale_surface_cached(src, (max(1, surface.length(s)), max(1, surface.length(s))))
                        for s in (4, 6, 8))
        for i in range(count):
            y = (i * 83 - tick * (.24 + i % 3 * .1)) % 540
            if stage == 3 and y <= 370:
                continue
            x = (i * 137 - camera * .25 + 8 * math.sin(tick / 100 + i)) % width
            img = sprites[i % 3]
            px, py = surface.point((x + (2 + i % 3), y + (2 + i % 3)))
            surface.blit_pixels(img, (px - img.get_width() // 2, py - img.get_height() // 2))
    elif stage == 4:
        src = image_asset('modes/run_gun/scenery/snowflake.png')
        if src is None:
            return
        sprites = tuple(scale_surface_cached(src, (max(1, surface.length(s)), max(1, surface.length(s))))
                        for s in (3, 4, 5))
        for i in range(count):
            x = (i * 131 - camera * .21 - tick * .7 + 8 * math.sin(i + tick / 55)) % width
            y = (i * 87 + tick * (.65 + i % 3 * .3)) % 540
            img = sprites[i % 3]
            s = 3 + i % 3
            px, py = surface.point((x + s * .5, y + s * .5))
            surface.blit_pixels(img, (px - img.get_width() // 2, py - img.get_height() // 2))
    elif stage == 10:
        from .effect_art import tinted_sprite
        src = image_asset('modes/run_gun/scenery/spore.png')
        if src is None:
            return
        t_a = tinted_sprite(src, (102, 250, 214))
        t_b = tinted_sprite(src, (228, 132, 255))
        sprites_a = tuple(scale_surface_cached(t_a, (max(1, surface.length(s)), max(1, surface.length(s))))
                          for s in (6, 8, 10, 12))
        sprites_b = tuple(scale_surface_cached(t_b, (max(1, surface.length(s)), max(1, surface.length(s))))
                          for s in (6, 8, 10, 12))
        for i in range(count):
            x = (i * 139 - camera * .22 + 16 * math.sin(tick / 68 + i * .7)) % width
            y = (i * 79 - tick * (.32 + i % 3 * .14)) % 540
            size = 6 + i % 4 * 2
            img = (sprites_a if i % 3 else sprites_b)[i % 4]
            px, py = surface.point((x + size * .5, y + size * .5))
            surface.blit_pixels(img, (px - img.get_width() // 2, py - img.get_height() // 2))
    elif stage == 11:
        src = image_asset('modes/run_gun/scenery/wind_streak.png')
        if src is None:
            return
        h_px = max(1, surface.length(5))
        sprites = tuple(scale_surface_cached(src, (max(1, surface.length(w)), h_px))
                        for w in (34, 48, 62))
        for i in range(count):
            x = (i * 197 - camera * .32 - tick * (3.6 + i % 3 * 1.1)) % (width + 64) - 32
            y = (i * 73 + 6 * math.sin(tick / 60 + i)) % 440 + 20
            w = 34 + i % 3 * 14
            img = sprites[i % 3]
            px, py = surface.point((x + w * .5, y + 2.5))
            surface.blit_pixels(img, (px - img.get_width() // 2, py - img.get_height() // 2))
    elif stage in (5, 7):
        for i in range(count):
            x = (i * 173 - camera * .25 - tick * (1.7 + i % 2)) % width
            effect_sprite(surface, 'muzzle', x, 514 - (i * 67 + tick * .65) % 252, 7, 3, opacity=145)
    else:
        src = image_asset('modes/run_gun/scenery/rain.png')
        if src is None:
            return
        rw = 12 if stage == 6 else 5
        img = scale_surface_cached(src, (max(1, surface.length(rw)), max(1, surface.length(13))))
        hw, hh = img.get_width() // 2, img.get_height() // 2
        for i in range(count):
            drift = tick * (3.2 + i % 4 * .75)
            x, y = (i * 173 - camera * .34 - drift * .34) % (width + 10), (i * 89 + drift) % 548
            px, py = surface.point((x + rw * .5, y + 6.5))
            surface.blit_pixels(img, (px - hw, py - hh))


@lru_cache(maxsize=3)
def ground_sheet(stage, name, variant=''):
    # Keep the indexed atlas packed and only expand visible cells to RGBA.
    relative = Path('modes/run_gun/ground') / f'{name}_{stage+1:02}.png'
    root = Path(ASSET_DIR)
    alternate = root.with_name(variant) / relative if variant else root / relative
    return pygame.image.load(str(alternate if alternate.is_file() else root / relative))


@lru_cache(maxsize=24)
def ground_cell(sheet, column, row, height):
    columns = COLUMNS if height == SEAM - GROUND_TOP else 1
    scale = sheet.get_width() // (CHUNK_WIDTH * columns)
    width, height = CHUNK_WIDTH * scale, height * scale
    cell = pygame.Surface((width, height), pygame.SRCALPHA)
    cell.blit(sheet, (0, 0), (column * width, row * height, width, height))
    return cell


@lru_cache(maxsize=24)
def _ground_cell_bands(sheet, column, row, height, converted):
    """Split each ground cell into a minimal transparent top contour and a fast opaque solid body."""
    cell = ground_cell(sheet, column, row, height)
    w, full_h = cell.get_size()
    bounds = cell.get_bounding_rect()
    if not bounds:
        return None, 0, 0, None, 0, 0, full_h
    # Find the lowest row containing any pixel with alpha < 255 via a single C mask pass.
    inv_mask = pygame.mask.from_surface(cell, 254)
    inv_mask.invert()
    trans_rects = inv_mask.get_bounding_rects()
    opaque_top = max((r.bottom for r in trans_rects), default=bounds.y)
    opaque_top = max(bounds.y, min(bounds.bottom, opaque_top))
    alpha_band = None
    alpha_y = alpha_bottom = 0
    if opaque_top > bounds.y:
        alpha_y, alpha_bottom = bounds.y, opaque_top
        alpha_band = cell.subsurface((0, alpha_y, w, alpha_bottom - alpha_y)).copy()
        if converted:
            try:
                alpha_band = alpha_band.convert_alpha()
            except pygame.error:
                pass
    solid_band = None
    solid_y = solid_bottom = 0
    if bounds.bottom > opaque_top:
        solid_y, solid_bottom = opaque_top, bounds.bottom
        solid_band = pygame.Surface((w, solid_bottom - solid_y))
        solid_band.blit(cell, (0, 0), (0, solid_y, w, solid_bottom - solid_y))
        if converted:
            try:
                solid_band = solid_band.convert()
            except pygame.error:
                pass
    return alpha_band, alpha_y, alpha_bottom, solid_band, solid_y, solid_bottom, full_h


@lru_cache(maxsize=4)
def _depth_tile_opaque(sheet, converted):
    scale = sheet.get_width() // CHUNK_WIDTH
    width, height = CHUNK_WIDTH * scale, 240 * scale
    tile = pygame.Surface((width, height))
    tile.blit(sheet, (0, 0), (0, 0, width, height))
    if converted:
        try:
            return tile.convert()
        except pygame.error:
            return tile
    return tile


@lru_cache(maxsize=24)
def _scaled_ground_tile(tile, size):
    if tile.get_size() == size:
        return tile
    return pygame.transform.smoothscale(tile, size)


def ground_face(surface, terrain, stage, camera):
    floor = ground_sheet(stage, 'floor', image_variant())
    start = math.floor((camera + surface.visible.left) / CHUNK_WIDTH)
    stop = math.ceil((camera + surface.visible.right + 1) / CHUNK_WIDTH)
    height = SEAM - GROUND_TOP
    last = math.ceil(terrain.ground[-1][0] / CHUNK_WIDTH)
    seam = surface.point((0, SEAM))[1]
    top = surface.point((0, GROUND_TOP))[1]
    # Use a fixed pixel width (+1px seam overlap) so subpixel scrolling never thrashes _SCALED_CACHE.
    tile_w = surface.length(CHUNK_WIDTH) + 1
    tile_h = seam - top
    depth_h = surface.length(240) + 1
    converted = pygame.display.get_surface() is not None
    depth_sheet = ground_sheet(stage, 'depth', image_variant()) if surface.visible.bottom > SEAM else None
    depth_tile = _depth_tile_opaque(depth_sheet, converted) if depth_sheet is not None else None
    scaled_depth = _scaled_ground_tile(depth_tile, (tile_w, depth_h)) if depth_tile is not None else None
    for i in range(start, stop):
        index = min(last, max(0, i))
        x = surface.point((i * CHUNK_WIDTH - camera, 0))[0]
        alpha_band, ay, ab, solid_band, sy, sb, full_h = _ground_cell_bands(
            floor, index % COLUMNS, index // COLUMNS, height, converted)
        if alpha_band is not None:
            dest_top = top + round(ay * tile_h / full_h)
            dest_bottom = top + round(ab * tile_h / full_h)
            band_h = max(1, dest_bottom - dest_top)
            surface.blit_pixels(_scaled_ground_tile(alpha_band, (tile_w, band_h)), (x, dest_top))
        if solid_band is not None:
            dest_top = top + round(sy * tile_h / full_h)
            dest_bottom = top + round(sb * tile_h / full_h)
            band_h = max(1, dest_bottom - dest_top)
            surface.blit_pixels(_scaled_ground_tile(solid_band, (tile_w, band_h)), (x, dest_top))
        if scaled_depth is not None:
            for y in range(SEAM, surface.visible.bottom + 1, 240):
                py = surface.point((0, y))[1]
                surface.blit_pixels(scaled_depth, (x, py))


def draw_span(surface, span, terrain, camera, stage):
    x, y, width, style = span.x - camera, span.y, span.width, span.style
    if style == 'parapet' or x > surface.visible.right or x + width < surface.visible.left:
        return
    if style == 'step':
        scenery_sprite(surface, 'deck_step', (x, y, width, 32))
        return
    art = ('fungal_cap' if style in FUNGUS or stage == 10
           else 'sky_deck' if style in SKY or stage == 11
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
        top = y - depth * .12 if style in TRAIN or art in ('fungal_cap', 'sky_deck') else y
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
    dt = getattr(actor.encounter, 'destructible_terrain', None)
    width = surface.get_size()[0]
    for index, (start, end, style) in enumerate(terrain.sections):
        if end < camera - 420 or start > camera + width + 400:
            continue
        name, w, h = LANDMARK[style]
        for ordinal, anchor in enumerate((start + 460, start + (end - start) * .62)):
            if dt is not None and not dt.is_landmark_intact(index, ordinal):
                continue
            if not -10 - w / 2 <= anchor - camera <= width + 10 + w / 2:
                continue
            scale = 1 if ordinal == 0 else .68
            image = image_asset(f'modes/run_gun/{name}.png')
            if image is None:
                continue
            fit = min(w / image.get_width(), h / image.get_height()) * scale
            sprite(surface, image, anchor - camera, terrain.floor_y(anchor) + 7,
                   image.get_width() * fit, image.get_height() * fit, bool(index % 2 and ordinal))
    destructible_boxes = {
        (c[0].x, c[0].bottom, c[0].w, c[0].h): c for c in getattr(actor.encounter, 'destructibles', ())
    }
    for prop_idx, (kind, wx, y, w, h) in enumerate(actor.props):
        if dt is not None and not dt.is_prop_intact(prop_idx):
            continue
        x = wx - camera
        if kind != 'ladder' and x + w >= 0 and x <= width:
            if kind == 'crate':
                entry = destructible_boxes.get((wx, y, w, h))
                if entry is not None and entry[1] <= 0:
                    continue
            sprite(surface, image_asset(f'modes/run_gun/{kind}.png'), x + w / 2, y, w, h)
    for idx, deck in enumerate(terrain.spans):
        if dt is not None and not dt.is_span_intact(idx):
            continue
        draw_span(surface, deck, terrain, camera, actor.stage)
    for wall in terrain.barriers:
        draw_bulkhead(surface, wall, actor.stage, camera)
    ground_face(surface, terrain, actor.stage, camera)
    draw_destructible_terrain_overlays(surface, actor.encounter, terrain, camera)
    for left, low, right, high in actor.ramps:
        if left <= camera + width and right >= camera:
            a, b = left - camera, right - camera
            scenery_link(surface, 'deck_lip', (a, low+5), (b, high+5), 11)
    for kind, wx, y, w, h in actor.props:
        if kind == 'ladder' and camera - w < wx < camera + width and h > 0:
            sprite(surface, image_asset('modes/run_gun/ladder.png'), wx + w / 2 - camera, y, w, h)
    for rect in actor.moving_decks(actor.tick):
        draw_mover(surface, actor.stage, rect, camera)
