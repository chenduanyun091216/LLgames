"""Cross-sections, bridges and landmarks aligned to the actual walkable surfaces."""
import math
from functools import lru_cache
from pathlib import Path

import pygame

from ...asset_loader import ASSET_DIR, image_asset, image_variant, scale_surface_cached
from .effect_art import _alpha_sprite, effect_sprite, tinted_sprite
from .mech_art import draw_destructible_terrain_overlays
from .scenery import scenery_link, scenery_sprite


STONE = {'culvert', 'bastion', 'spiral', 'beacon', 'cascade', 'sanctum'}
ROCK = {'reef', 'rift', 'ridge', 'grotto', 'vent'}
TRAIN = {'freight', 'hopper', 'boiler'}
FUNGUS = {'canopy', 'mycelia'}
SKY = {'skybridge', 'citadel'}
JUNGLE = {'jungle_canopy', 'jungle_swamp'}
DESERT = {'desert_dune', 'desert_ruin'}
NATURAL_STAGES = frozenset((4, 7, 8, 10, 11))
NATURAL_CRATE_STAGES = frozenset((4, 8, 10, 11))
VINE_LADDER_STAGES = frozenset((10,))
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
    'jungle_canopy': ('route_jungle', 370, 260), 'jungle_swamp': ('route_jungle', 330, 235),
    'desert_dune': ('route_desert', 370, 260), 'desert_ruin': ('route_desert', 350, 248),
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
        src = image_asset('modes/run_gun/effects/muzzle.png')
        if src is None:
            return
        ember = scale_surface_cached(src, (max(1, surface.length(7)), max(1, surface.length(3))))
        ember = _alpha_sprite(ember, 160)
        hw, hh = ember.get_width() // 2, ember.get_height() // 2
        for i in range(count):
            x = (i * 173 - camera * .25 - tick * (1.7 + i % 2)) % width
            y = 514 - (i * 67 + tick * .65) % 252
            px, py = surface.point((x, y))
            surface.blit_pixels(ember, (px - hw, py - hh))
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


@lru_cache(maxsize=2)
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


def _chunk_contour_rows(terrain, chunk_index, full_h, scale):
    """Derive exact transparent/opaque split rows directly from terrain.ground + pits/pools."""
    x0 = chunk_index * CHUNK_WIDTH
    x1 = x0 + CHUNK_WIDTH - 1
    ys = [terrain.visual_floor_y(x0), terrain.visual_floor_y(x1)]
    for gx, gy in terrain.ground:
        if x0 < gx < x1:
            ys.append(gy)
    # Include pit or water cutouts inside this chunk so transparent regions are never skipped
    for p in getattr(terrain, 'pits', ()):
        if p.x1 >= x0 and p.x0 <= x1:
            ys.append(575)
    for wp in getattr(terrain, 'water_pools', ()):
        if wp.x1 >= x0 and wp.x0 <= x1:
            ys.append(wp.bottom_y)
    for qs in getattr(terrain, 'quicksands', ()):
        if qs.x1 >= x0 and qs.x0 <= x1:
            ys.append(min(534, qs.surface_y + qs.max_sink))
    top_y = max(0, min(full_h, (min(ys) - GROUND_TOP) * scale))
    opaque_top = max(top_y, min(full_h, (max(ys) - GROUND_TOP) * scale))
    return top_y, opaque_top


@lru_cache(maxsize=24)
def _ground_cell_bands(sheet, column, row, height, converted, top_y, opaque_top):
    """Split each ground cell into a minimal transparent top contour and a fast opaque solid body."""
    cell = ground_cell(sheet, column, row, height)
    w, full_h = cell.get_size()
    if top_y >= full_h:
        return None, 0, 0, None, 0, 0, full_h
    alpha_band = None
    alpha_y = alpha_bottom = 0
    if opaque_top > top_y:
        alpha_y, alpha_bottom = top_y, opaque_top
        alpha_band = cell.subsurface((0, alpha_y, w, alpha_bottom - alpha_y)).copy()
        if converted:
            try:
                alpha_band = alpha_band.convert_alpha()
            except pygame.error:
                pass
    solid_band = None
    solid_y = solid_bottom = 0
    if full_h > opaque_top:
        solid_y, solid_bottom = opaque_top, full_h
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
    cell_scale = max(1, floor.get_width() // (CHUNK_WIDTH * COLUMNS))
    cell_full_h = height * cell_scale
    for i in range(start, stop):
        index = min(last, max(0, i))
        x = surface.point((i * CHUNK_WIDTH - camera, 0))[0]
        top_y, opaque_top = _chunk_contour_rows(terrain, index, cell_full_h, cell_scale)
        alpha_band, ay, ab, solid_band, sy, sb, full_h = _ground_cell_bands(
            floor, index % COLUMNS, index // COLUMNS, height, converted, top_y, opaque_top)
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


# Exact measured fraction from sprite top to the flat walkable surface (mid 60% median),
# so feet, ladders and moving decks rest flush on the painted ledge with zero floating.
_CAP_INSET = {
    'fungal_cap': 0.124,
    'sky_deck': 0.156,
    'jungle_deck': 0.103,
    'desert_deck': 0.1557,
    'volcano_deck': 0.0134,
    'crumble_bridge': 0.1543,
    'glacier_shelf': 0.031,
    'basalt_shelf': 0.012,
    'viaduct': 0.004,
    'train_car': 0.007,
    'walkway': 0.004,
    'deck_step': 0.0,
}

# Seamless painted material textures used for unstretched 1:1-tiled pillars and bulkheads.
_TERRAIN_TEX = {
    'fungal_cap': 'terrain_fungus',
    'sky_deck': 'terrain_skyrock',
    'jungle_deck': 'terrain_jungle',
    'desert_deck': 'terrain_desert',
    'volcano_deck': 'terrain_volcano',
    'crumble_bridge': 'terrain_desert',
    'glacier_shelf': 'terrain_ice',
    'basalt_shelf': 'terrain_rock',
    'viaduct': 'terrain_masonry',
    'train_car': 'terrain_steel',
    'walkway': 'terrain_steel',
    'bulkhead_hatch': 'terrain_steel',
}

_SOLID_CAP_ARTS = frozenset(('fungal_cap', 'sky_deck', 'jungle_deck', 'desert_deck',
                             'volcano_deck', 'glacier_shelf', 'basalt_shelf'))


@lru_cache(maxsize=64)
def _crop_cap_surface(src, crop_w):
    """Take a clean centered horizontal crop of a wide shelf sprite to preserve crisp 1:1 detail."""
    sw, sh = src.get_size()
    cw = max(1, min(sw, int(crop_w)))
    if cw >= sw:
        return src
    x0 = (sw - cw) // 2
    return src.subsurface((x0, 0, cw, sh)).copy()


@lru_cache(maxsize=64)
def _pillar_block(tex_name, px_w, px_h, side_shade=True, top_ao=True, tile_px=160):
    """Build an unstretched, 1:1 seamlessly tiled rock/ice/fungus/masonry/steel pillar surface
    with subtle side bevels and top ambient occlusion so it reads as solid 3D foreground geometry."""
    tex = image_asset(f'modes/run_gun/{tex_name}.png')
    surf = pygame.Surface((max(1, px_w), max(1, px_h)), pygame.SRCALPHA)
    if tex is not None:
        tile_s = max(32, int(tile_px))
        tile = scale_surface_cached(tex, (tile_s, tile_s))
        for ty in range(0, px_h, tile_s):
            for tx in range(0, px_w, tile_s):
                surf.blit(tile, (tx, ty))
    else:
        surf.fill((62, 74, 82, 255))
    if side_shade and px_w >= 8:
        edge_w = min(14, max(3, px_w // 8))
        shade = pygame.Surface((px_w, px_h), pygame.SRCALPHA)
        for i in range(edge_w):
            t = 1.0 - i / edge_w
            alpha = round(128 * (t ** 1.45))
            shade.fill((6, 10, 16, alpha), (i, 0, 1, px_h))
            shade.fill((6, 10, 16, alpha), (px_w - 1 - i, 0, 1, px_h))
        # Subtle warm/cool inner rim light on upper-left chamfer for painted depth
        shade.fill((210, 232, 240, 42), (1, 0, 1, px_h))
        surf.blit(shade, (0, 0))
    if top_ao and px_h >= 10:
        ao_h = min(38, max(8, px_h // 3))
        ao = pygame.Surface((px_w, ao_h), pygame.SRCALPHA)
        for y in range(ao_h):
            t = 1.0 - y / ao_h
            alpha = round(148 * (t ** 1.6))
            ao.fill((5, 8, 14, alpha), (0, y, px_w, 1))
        surf.blit(ao, (0, 0))
    return surf


def _draw_tiled_pillar(surface, tex_name, rect, *, side_shade=True, top_ao=True, tile_world=148):
    x, y, w, h = rect
    if w <= 0 or h <= 0:
        return
    px_x, px_y = surface.point((x, y))
    px_r, px_b = surface.point((x + w, y + h))
    pw, ph = max(1, px_r - px_x), max(1, px_b - px_y)
    tile_px = max(48, surface.length(tile_world))
    block = _pillar_block(tex_name, pw, ph, side_shade, top_ao, tile_px)
    surface.blit_pixels(block, (px_x, px_y))


def _draw_cap(surface, art, x, y, width, *, max_cap_h=72, min_cap_h=34, crop_allowed=True):
    """Draw a horizontal shelf/cap sprite at natural (unstretched) aspect ratio with its
    flat walkable surface aligned flush to world y."""
    src = image_asset(f'modes/run_gun/scenery/{art}.png')
    if src is None:
        return 0.0
    sw, sh = src.get_size()
    nat_h = width * sh / sw
    if crop_allowed and nat_h < min_cap_h:
        # Narrow ledge: crop a centered section of the wide sprite instead of shrinking or stretching.
        cap_h = min(max_cap_h, min_cap_h)
        desired_ratio = width / cap_h
        crop_w = max(sh, round(sh * desired_ratio))
        draw_src = _crop_cap_surface(src, crop_w)
    elif nat_h > max_cap_h:
        cap_h = max_cap_h
        draw_src = src
    else:
        cap_h = nat_h
        draw_src = src
    inset = _CAP_INSET.get(art, 0.0)
    top = y - cap_h * inset
    px_x, px_y = surface.point((x, top))
    pw = max(1, surface.length(width))
    ph = max(1, surface.length(cap_h))
    scaled = scale_surface_cached(draw_src, (pw, ph))
    surface.blit_pixels(scaled, (px_x, px_y))
    # Return visible body depth below walkable y
    return max(1.0, cap_h * (1.0 - inset))


def _span_art(style, stage):
    if style in JUNGLE:
        return 'jungle_deck'
    if style in DESERT:
        return 'desert_deck'
    if stage == 7:
        return 'volcano_deck'
    if style in FUNGUS or stage == 10:
        return 'fungal_cap'
    if style in SKY or stage == 11:
        return 'sky_deck'
    if stage == 4 or (style in ROCK and stage == 4):
        return 'glacier_shelf'
    if style in STONE:
        return 'viaduct'
    if style in ROCK:
        return 'basalt_shelf'
    if style in TRAIN:
        return 'train_car'
    return 'walkway'


def _stage_natural_cap(stage):
    return {
        4: 'glacier_shelf',
        7: 'volcano_deck',
        8: 'desert_deck',
        10: 'jungle_deck',
        11: 'sky_deck',
    }.get(stage, 'basalt_shelf')


def _cap_body_height(art, width, *, max_cap_h=72, min_cap_h=34, crop_allowed=True):
    """Return the visible body depth below walkable y for a cap sprite without drawing it."""
    src = image_asset(f'modes/run_gun/scenery/{art}.png')
    if src is None:
        return 0.0
    sw, sh = src.get_size()
    nat_h = width * sh / sw
    if crop_allowed and nat_h < min_cap_h:
        cap_h = min(max_cap_h, min_cap_h)
    elif nat_h > max_cap_h:
        cap_h = max_cap_h
    else:
        cap_h = nat_h
    inset = _CAP_INSET.get(art, 0.0)
    return max(1.0, cap_h * (1.0 - inset))


# Exact measured normalized (left_frac, right_frac) pier/leg footprints at the bottom of
# uncropped bridge/arch sprites so supporting pillars align pixel-flush with the painted masonry/steel.
_SPAN_PIER_FRACS = {
    'viaduct': ((0.032, 0.282), (0.677, 0.955)),
    'walkway': ((0.115, 0.265), (0.735, 0.885)),
    'train_car': ((0.110, 0.275), (0.725, 0.890)),
}


def _draw_aligned_piers(surface, terrain, tex_name, world_left, screen_left, y, pw, cap_body, pier_fracs, tile_world):
    """Draw supporting piers BEHIND the bridge cap, aligned to the sprite's exact pier footprints
    and grounded independently at each pier's own sloped floor_y (masked cleanly by ground_face)."""
    pier_y = y + max(4.0, cap_body - 8.0)
    for f0, f1 in pier_fracs:
        px_off = pw * f0
        pier_w = max(12.0, pw * (f1 - f0))
        wl = world_left + px_off
        wr = wl + pier_w
        pier_floor = max(terrain.floor_y(wl), terrain.floor_y((wl + wr) * 0.5), terrain.floor_y(wr))
        pier_h = pier_floor - pier_y + 16.0
        if pier_h > 4.0:
            _draw_tiled_pillar(surface, tex_name, (screen_left + px_off, pier_y, pier_w, pier_h),
                               side_shade=True, top_ao=True, tile_world=tile_world)


def draw_span(surface, span, terrain, camera, stage):
    x, y, width, style = span.x - camera, span.y, span.width, span.style
    if style == 'parapet' or x > surface.visible.right or x + width < surface.visible.left:
        return
    if style == 'step':
        if stage in NATURAL_STAGES or style in (ROCK | FUNGUS | SKY | STONE | JUNGLE | DESERT):
            art = _stage_natural_cap(stage) if stage in NATURAL_STAGES else _span_art(style, stage)
            _draw_cap(surface, art, x, y, width, max_cap_h=34, min_cap_h=28, crop_allowed=True)
        else:
            src = image_asset('modes/run_gun/scenery/deck_step.png')
            if src is not None:
                sw, sh = src.get_size()
                step_h = min(38, max(24, width * sh / sw))
                scenery_sprite(surface, 'deck_step', (x, y, width, step_h))
        return
    art = _span_art(style, stage)
    tex_name = _TERRAIN_TEX.get(art, 'terrain_steel')
    # Choose piece count so each shelf piece stays near its painted proportions without squishing.
    target_piece_w = 240 if art in _SOLID_CAP_ARTS else 210
    pieces = max(1, round(width / target_piece_w))
    if art in _SOLID_CAP_ARTS:
        # Draw one continuous seamless pillar under the whole span (extended into sloped ground).
        floor_max = max(terrain.floor_y(span.x + width * t) for t in (0.0, 0.25, 0.5, 0.75, 1.0))
        max_gap = max(0, floor_max - y + 16)
        cap_max = 68 if max_gap >= 64 else max(42, max_gap + 6)
        cap_min = min(50, cap_max)
        if max_gap > cap_min * 1.18:
            col_x = x + 10
            col_w = max(8, width - 20)
            _draw_tiled_pillar(surface, tex_name, (col_x, y + 12, col_w, max_gap - 10),
                               side_shade=True, top_ao=True, tile_world=148)
    for i in range(pieces):
        left, right = round(i * width / pieces), round((i + 1) * width / pieces)
        if x + right < surface.visible.left or x + left > surface.visible.right:
            continue
        pw = right - left + 1
        world_left = span.x + left
        floor = max(terrain.floor_y(world_left), terrain.floor_y(world_left + pw * 0.5),
                    terrain.floor_y(world_left + pw))
        gap = max(0, floor - y + 3)
        if art in _SOLID_CAP_ARTS:
            cap_max = 68 if gap >= 64 else max(42, gap + 6)
            cap_min = min(50, cap_max)
            _draw_cap(surface, art, x + left, y, pw, max_cap_h=cap_max, min_cap_h=cap_min, crop_allowed=True)
        elif art == 'viaduct':
            cap_body = _cap_body_height(art, pw, max_cap_h=76, min_cap_h=46, crop_allowed=False)
            if gap > cap_body + 2:
                _draw_aligned_piers(surface, terrain, 'terrain_masonry', world_left, x + left, y, pw,
                                    cap_body, _SPAN_PIER_FRACS['viaduct'], tile_world=128)
            _draw_cap(surface, art, x + left, y, pw, max_cap_h=76, min_cap_h=46, crop_allowed=False)
        elif art == 'train_car':
            cap_body = _cap_body_height(art, pw, max_cap_h=66, min_cap_h=48, crop_allowed=False)
            if gap > cap_body + 4:
                _draw_aligned_piers(surface, terrain, 'terrain_steel', world_left, x + left, y, pw,
                                    cap_body, _SPAN_PIER_FRACS['train_car'], tile_world=116)
            _draw_cap(surface, art, x + left, y, pw, max_cap_h=66, min_cap_h=48, crop_allowed=False)
        else:
            cap_body = _cap_body_height(art, pw, max_cap_h=66, min_cap_h=40, crop_allowed=False)
            if gap > cap_body + 4:
                _draw_aligned_piers(surface, terrain, 'terrain_steel', world_left, x + left, y, pw,
                                    cap_body, _SPAN_PIER_FRACS['walkway'], tile_world=110)
            _draw_cap(surface, art, x + left, y, pw, max_cap_h=66, min_cap_h=40, crop_allowed=False)


def draw_bulkhead(surface, wall, stage, camera):
    x, y, w, h = wall.x - camera, wall.y, wall.w, wall.h
    if x > surface.visible.right or x + w < surface.visible.left:
        return
    # Extend bottom slightly into sloped ground (cleanly masked by ground_face drawn right after).
    draw_h = h + 12
    if stage in NATURAL_STAGES:
        art = _stage_natural_cap(stage)
        tex_name = _TERRAIN_TEX[art]
        # Solid unstretched 1:1 tiled cliff/ice/fungus/jungle/desert/volcano pillar crowned with natural cap.
        _draw_tiled_pillar(surface, tex_name, (x, y + 10, w, max(1, draw_h - 10)),
                           side_shade=True, top_ao=True, tile_world=150)
        _draw_cap(surface, art, x - 9, y, w + 18, max_cap_h=56, min_cap_h=44, crop_allowed=True)
    else:
        hatch = image_asset('modes/run_gun/scenery/bulkhead_hatch.png')
        nat_ratio = hatch.get_width() / hatch.get_height() if hatch is not None else 0.65
        hatch_w = min(w, round(h * nat_ratio * 1.12))
        if w > hatch_w + 10:
            _draw_tiled_pillar(surface, 'terrain_steel', (x, y, w, draw_h),
                               side_shade=True, top_ao=False, tile_world=140)
            scenery_sprite(surface, 'bulkhead_hatch', (x + (w - hatch_w) / 2, y, hatch_w, draw_h))
        else:
            scenery_sprite(surface, 'bulkhead_hatch', (x, y, w, draw_h))


def draw_mover(surface, stage, rect, camera):
    x, y, w = rect.x - camera, rect.y, rect.w
    if x + w < surface.visible.left or x > surface.visible.right:
        return
    sky_top = surface.visible.top - 12
    if stage in (0, 1, 5, 6, 9):
        for end in (x + 7, x + w - 8):
            scenery_link(surface, 'cable', (end, sky_top), (end, y + 3), 3)
        scenery_sprite(surface, 'rail_mover', (x, y - 4, w, 32))
    else:
        pulley_x, pulley_y = x + w / 2, y - 78
        # Long vertical hoist cable extending cleanly past the top of the screen (no floating horizontal wire).
        scenery_link(surface, 'cable', (pulley_x, sky_top), (pulley_x, pulley_y), 3)
        for end in (x + 9, x + w - 9):
            scenery_link(surface, 'cable', (end, y + 1), (pulley_x, pulley_y), 3)
        scenery_sprite(surface, 'winch_wheel', (pulley_x - 6, pulley_y - 6, 12, 12))
        if stage in NATURAL_STAGES:
            art = _stage_natural_cap(stage)
            _draw_cap(surface, art, x, y, w, max_cap_h=34, min_cap_h=28, crop_allowed=True)
        else:
            scenery_sprite(surface, 'rail_mover', (x, y - 4, w, 32))


_WATER_TINT = {
    2: (155, 224, 242),
    3: (162, 226, 232),
    8: (146, 246, 238),
    10: (132, 252, 218),
    12: (158, 244, 212),
}


def _draw_strip_tiled(surface, art_name, x, y, width, height, scroll_x=0.0, tint=None):
    """Horizontally tile a wide liquid/sand surface strip at natural aspect ratio (zero stretching)."""
    src = image_asset(f'modes/run_gun/scenery/{art_name}.png')
    if src is None or width <= 0 or height <= 0:
        return
    if tint is not None:
        src = tinted_sprite(src, tint)
    sw, sh = src.get_size()
    tile_world_w = max(48.0, height * sw / sh)
    px_x, px_y = surface.point((x, y))
    px_r, px_b = surface.point((x + width, y + height))
    pw, ph = max(1, px_r - px_x), max(1, px_b - px_y)
    tw = max(8, surface.length(tile_world_w))
    tile = scale_surface_cached(src, (tw, ph))
    offset = round(surface.length(scroll_x)) % tw
    drawn = 0
    while drawn < pw:
        src_x = (offset + drawn) % tw
        seg_w = min(tw - src_x, pw - drawn)
        if seg_w <= 0:
            break
        surface.blit_pixels(tile, (px_x + drawn, px_y), area=(src_x, 0, seg_w, ph))
        drawn += seg_w


def _draw_rotated_circle_sprite(surface, art_name, cx, cy, diameter, angle_deg):
    """Draw a 1:1 circular sprite rotated smoothly around its center (zero stretching)."""
    src = image_asset(f'modes/run_gun/scenery/{art_name}.png')
    if src is None:
        return
    px_d = max(4, surface.length(diameter))
    base = scale_surface_cached(src, (px_d, px_d))
    rot = pygame.transform.rotate(base, round(angle_deg / 3) * 3)
    px, py = surface.point((cx, cy))
    surface.blit_pixels(rot, rot.get_rect(center=(px, py)))


_CHASM_PALETTE = {
    4: ((6, 16, 30), (132, 218, 255), (86, 178, 232)),     # S05 极光冰峡: 寒冰深渊
    7: ((24, 6, 4), (255, 136, 56), (255, 96, 38)),        # S08 地热裂谷: 熔岩深坑
    9: ((5, 8, 18), (118, 176, 224), (72, 136, 198)),      # S10 深渊升降站: 机械深井
    10: ((4, 16, 18), (94, 238, 192), (56, 196, 158)),     # S11 荧光菌林: 幽暗菌渊
    11: ((12, 24, 44), (178, 224, 255), (124, 186, 236)),  # S12 云端浮岛: 云海断崖
}


@lru_cache(maxsize=64)
def _chasm_well_surface(w_px, h_px, left_drop_px, right_drop_px, base_rgb, rim_rgb, is_lava):
    """Pre-baked abyssal chasm depth gradient that follows sloped left/right bank heights seamlessly."""
    w, h = max(4, int(w_px)), max(8, int(h_px))
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    br, bg, bb = base_rgb
    # 1. Vertical abyss gradient: soft 8px top feather then rapid darkening to mask backdrop roads/floors.
    feather = max(4, min(10, h // 10))
    for row in range(h):
        t = row / max(1, h - 1)
        if row < feather:
            alpha = round(214 * ((row + 1) / feather) ** 0.7)
        else:
            ft = (row - feather) / max(1, h - 1 - feather)
            alpha = min(252, round(214 + 38 * (ft ** 0.55)))
        if is_lava and t > 0.56:
            lt = (t - 0.56) / 0.44
            col = (
                min(255, round(br + (235 - br) * lt)),
                min(255, round(bg + (92 - bg) * lt)),
                min(255, round(bb + (26 - bb) * lt)),
                alpha,
            )
        else:
            dark = 1.0 - 0.55 * t
            col = (round(br * dark), round(bg * dark), round(bb * dark), alpha)
        pygame.draw.line(surf, col, (0, row), (w - 1, row))
    # 2. Inner vertical cliff-wall drop shadows on both left & right sides for strong 3D recess depth.
    wall_w = max(4, min(22, w // 6))
    for i in range(wall_w):
        shade = round(145 * (1.0 - i / wall_w) ** 1.4)
        pygame.draw.line(surf, (0, 0, 0, shade), (i, 0), (i, h - 1))
        pygame.draw.line(surf, (0, 0, 0, shade), (w - 1 - i, 0), (w - 1 - i, h - 1))
    # 3. Trim above the sloped line connecting left bank -> right bank so uneven cliffs never show floating dark corners.
    if left_drop_px > 0 or right_drop_px > 0:
        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        mask.fill((255, 255, 255, 255))
        poly = [(0, 0), (w - 1, 0), (w - 1, min(h - 1, right_drop_px)), (0, min(h - 1, left_drop_px))]
        pygame.draw.polygon(mask, (0, 0, 0, 0), poly)
        surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return surf


def draw_terrain_basins(surface, actor, camera, sprite):
    """Draw back water layer, underwater kelp, rising bubbles, and abyssal pit wells behind the carved ground face."""
    terrain = actor.terrain
    clock = actor.encounter.clock
    vis_l, vis_r = surface.visible.left, surface.visible.right
    base_rgb, rim_rgb, mist_rgb = _CHASM_PALETTE.get(actor.stage, ((6, 12, 22), (168, 210, 236), (92, 152, 196)))
    for idx, p in enumerate(getattr(terrain, 'pits', ())):
        sx = p.x0 - camera
        pw = p.x1 - p.x0
        if sx > vis_r + 24 or sx + pw < vis_l - 24:
            continue
        left_y = terrain.floor_y(p.x0 - 10)
        right_y = terrain.floor_y(p.x1 + 10)
        lip_y = min(left_y, right_y)
        max_lip = max(left_y, right_y)
        well_h = max(48, 560 - lip_y)
        # Bleed 14px horizontally behind the carved ground edges so sloped cutoffs never show thin seams.
        box = pygame.Rect(surface.rect((sx - 14, lip_y, pw + 28, well_h)))
        if box.w > 0 and box.h > 0:
            left_drop = 2 * round(surface.length(max(0.0, left_y - lip_y)) / 2)
            right_drop = 2 * round(surface.length(max(0.0, right_y - lip_y)) / 2)
            well = _chasm_well_surface(box.w, box.h, left_drop, right_drop, base_rgb, rim_rgb, p.kind == 'lava')
            surface.blit_pixels(well, box.topleft)
        # Glowing cliff-edge vertical markers + top takeoff ledge trims flush with each real bank height.
        for edge_x, edge_y, trim_dir in ((sx, left_y, -1), (sx + pw, right_y, 1)):
            eb = pygame.Rect(surface.rect((edge_x - 1.5, edge_y, 3.0, max(24, 550 - edge_y))))
            if eb.w > 0 and eb.h > 0:
                pygame.draw.rect(surface.surface, (*rim_rgb, 225), eb)
            tx = edge_x - 14.0 if trim_dir < 0 else edge_x
            tb = pygame.Rect(surface.rect((tx, edge_y - 1.0, 14.0, 3.5)))
            if tb.w > 0 and tb.h > 0:
                pygame.draw.rect(surface.surface, (*rim_rgb, 230), tb)
        # Rising abyssal mist / updraft wisps inside the chasm for immediate motion-based hazard readability
        mist_y = min(528.0, max_lip + 54.0) + math.sin(clock * 0.08 + idx) * 4.0
        effect_sprite(surface, 'steam', sx + pw * 0.35, mist_y - 10, pw * 0.82, 46,
                      opacity=120, tint=mist_rgb)
        effect_sprite(surface, 'steam', sx + pw * 0.68, mist_y - 2, pw * 0.78, 42,
                      opacity=105, tint=mist_rgb)
        if p.kind == 'lava':
            lava_y = min(522.0, max_lip + 46.0)
            effect_sprite(surface, 'effects/skills/fire-impact.png', sx + pw / 2, lava_y, pw * 1.15, 58,
                          opacity=225 + round(28 * math.sin(clock * 0.14)))
            for frac in (0.28, 0.52, 0.74):
                ey = lava_y - 4 - ((clock * 0.9 + idx * 13 + frac * 40) % 34)
                effect_sprite(surface, 'muzzle', sx + pw * frac, ey, 14, 14,
                              opacity=195, tint=(255, 168, 56))
        else:
            # Subtle pulsing downward danger chevrons / edge markers near the drop-off lip
            pulse = 140 + round(65 * (0.5 + 0.5 * math.sin(clock * 0.12 + idx)))
            for frac in (0.28, 0.5, 0.72):
                span_top = left_y + (right_y - left_y) * frac
                ay = span_top + 18 + ((clock * 0.65 + idx * 11 + frac * 30) % 28)
                effect_sprite(surface, 'cyan_bolt', sx + pw * frac, ay, 14, 5, angle=-90,
                              opacity=pulse, tint=rim_rgb)
    tint = _WATER_TINT.get(actor.stage)
    kelp_img = image_asset('modes/run_gun/scenery/water_kelp.png')
    bubble_img = image_asset('modes/run_gun/scenery/bubble.png')
    for idx, wp in enumerate(getattr(terrain, 'water_pools', ())):
        sx = wp.x0 - camera
        pw = wp.x1 - wp.x0
        if sx > vis_r + 40 or sx + pw < vis_l - 40:
            continue
        depth = max(36, wp.bottom_y - wp.surface_y + 26)
        wave_y = wp.surface_y - 4 + math.sin(clock * 0.06 + idx) * 1.6
        # Back-layer translucent water body (framed by the carved wet-earth banks in ground_face)
        _draw_strip_tiled(surface, 'water_surface', sx - 16, wave_y, pw + 32, depth,
                          scroll_x=clock * 0.34, tint=tint)
        # Gently swaying underwater kelp & pebbles rooted along the pool bed
        if kelp_img is not None:
            for k, frac in enumerate((0.28, 0.56, 0.76)):
                kx = sx + pw * frac + math.sin(clock * 0.045 + k * 1.7 + idx) * 2.5
                kh = min(depth * 0.72, 46.0 + (k % 2) * 10.0)
                kw = kh * kelp_img.get_width() / kelp_img.get_height()
                sprite(surface, kelp_img, kx, wp.bottom_y + 4, kw, kh, bool((k + idx) % 2))
        # Animated rising underwater bubbles
        if bubble_img is not None:
            span_h = max(16.0, wp.bottom_y - wp.surface_y - 8)
            for b in range(5):
                prog = ((clock * (0.35 + (b % 3) * 0.14) + b * 23 + idx * 17) % span_h) / span_h
                bx = sx + 38 + (pw - 76) * ((b + 0.5) / 5.0) + math.sin(clock * 0.09 + b * 1.9) * 5.0
                by = wp.bottom_y - 6 - prog * span_h
                bs = 4.0 + (b % 3) * 1.8
                sprite(surface, bubble_img, bx, by, bs, bs)
    # Swirling desert/swamp quicksand basins (drawn behind carved ground banks so banks frame them naturally!)
    qs_tint = (122, 106, 82) if actor.stage == 10 else None
    for idx, qs in enumerate(getattr(terrain, 'quicksands', ())):
        sx = qs.x0 - camera
        qw = qs.x1 - qs.x0
        if sx > vis_r + 30 or sx + qw < vis_l - 30:
            continue
        _draw_strip_tiled(surface, 'quicksand_surface', sx - 12, qs.surface_y - 4, qw + 24, qs.max_sink + 24,
                          scroll_x=clock * 0.32 * (1 if idx % 2 == 0 else -1), tint=qs_tint)


def draw_water_foreground(surface, actor, camera, sprite):
    """Draw foreground shimmering water crest over swimming players plus natural mossy shoreline reeds."""
    terrain = actor.terrain
    tr = getattr(actor.encounter, 'terrain_runtime', None)
    clock = actor.encounter.clock
    vis_l, vis_r = surface.visible.left, surface.visible.right
    tint = _WATER_TINT.get(actor.stage)
    reeds_img = image_asset('modes/run_gun/scenery/shore_reeds.png')
    for idx, wp in enumerate(getattr(terrain, 'water_pools', ())):
        sx = wp.x0 - camera
        pw = wp.x1 - wp.x0
        if sx > vis_r + 60 or sx + pw < vis_l - 60:
            continue
        # Inner span strictly inside the carved banks so foreground water never overlaps dry land
        inset = min(22.0, pw * 0.12)
        inner_x = sx + inset
        inner_w = max(16.0, pw - inset * 2)
        depth = max(32, wp.bottom_y - wp.surface_y + 6)
        wave_y = wp.surface_y - 5 + math.sin(clock * 0.075 + idx + 1.3) * 1.8
        _draw_strip_tiled(surface, 'water_crest', inner_x, wave_y, inner_w, depth,
                          scroll_x=-clock * 0.24, tint=tint)
        # Ice-hero frozen surface bridge
        if tr is not None and clock < tr.pool_frozen_until[idx]:
            _draw_cap(surface, 'glacier_shelf', sx + 4, wp.surface_y - 2, pw - 8,
                      max_cap_h=28, min_cap_h=20, crop_allowed=True)
        # Mossy riverbank stones, ferns & cattail reeds naturally anchoring BOTH shorelines
        if reeds_img is not None and actor.stage in (3, 8, 10):
            rh = 42.0 if actor.stage == 10 else 34.0
            rw = rh * reeds_img.get_width() / reeds_img.get_height()
            left_fy = terrain.floor_y(wp.x0 - 8)
            right_fy = terrain.floor_y(wp.x1 + 8)
            sprite(surface, reeds_img, sx - 2, left_fy + 6, rw, rh, False)
            sprite(surface, reeds_img, sx + pw + 2, right_fy + 6, rw, rh, True)
    # Foreground quicksand/swamp mud lip so sinking players' legs are genuinely submerged in silt
    qs_tint = (122, 106, 82) if actor.stage == 10 else None
    for idx, qs in enumerate(getattr(terrain, 'quicksands', ())):
        sx = qs.x0 - camera
        qw = qs.x1 - qs.x0
        if sx > vis_r + 30 or sx + qw < vis_l - 30:
            continue
        inset = min(30.0, qw * 0.15)
        _draw_strip_tiled(surface, 'quicksand_surface', sx + inset, qs.surface_y + 4, max(16.0, qw - inset * 2),
                          qs.max_sink + 6, scroll_x=-clock * 0.22 * (1 if idx % 2 == 0 else -1), tint=qs_tint)


def draw_terrain_features(surface, actor, camera, sprite):
    """Draw crumbling bridges, mushrooms, thorn walls, quicksand, boulders, fissures & lava bombs."""
    terrain = actor.terrain
    tr = getattr(actor.encounter, 'terrain_runtime', None)
    clock = actor.encounter.clock
    vis_l, vis_r = surface.visible.left, surface.visible.right

    # 1. Crumbling sandstone/timber bridges (natural aspect ratio via _draw_cap!)
    for idx, c in enumerate(getattr(terrain, 'crumbles', ())):
        sx = c.x - camera
        if sx > vis_r or sx + c.width < vis_l:
            continue
        if tr is not None and not tr.is_crumble_solid(idx, clock):
            continue
        shake_x = 0.0
        if tr is not None and tr.crumble_state[idx][0] > 0:
            shake_x = math.sin(clock * 1.8) * 3.5
        _draw_cap(surface, 'crumble_bridge', sx + shake_x, c.y, c.width, max_cap_h=44, min_cap_h=30, crop_allowed=True)

    # 3. Bounce & Toxic Mushrooms (preserve exact natural aspect ratio!)
    for idx, m in enumerate(getattr(terrain, 'mushrooms', ())):
        sx = m.x - camera
        if sx + m.width < vis_l or sx - m.width > vis_r:
            continue
        if m.kind == 'toxic' and tr is not None:
            cloud_until, regrow_at = tr.mushroom_toxic_state[idx]
            if clock < cloud_until:
                pulse = 1.0 + 0.12 * math.sin(clock * 0.25)
                effect_sprite(surface, 'water_aura', sx, m.y - 34, 155 * pulse, 92 * pulse,
                              opacity=175, tint=(218, 96, 255))
            if clock < regrow_at:
                continue
        art = m.art or ('bounce_mushroom' if m.kind == 'bounce' else 'toxic_mushroom')
        img = image_asset(f'modes/run_gun/scenery/{art}.png')
        if img is None:
            continue
        squash_x = squash_y = 1.0
        if m.kind == 'bounce' and tr is not None:
            age = clock - tr.mushroom_bounce_tick[idx]
            if 0 <= age < 18:
                s = math.sin(age / 18.0 * math.pi * 2.0) * math.exp(-age * 0.14)
                squash_x = 1.0 + 0.18 * s
                squash_y = 1.0 - 0.16 * s
        nat_w = m.height * img.get_width() / img.get_height()
        sprite(surface, img, sx, m.y + 4, nat_w * squash_x, m.height * squash_y)

    # 3b. Fantasy glowing trees & mushroom clusters (Stage 11 荧光菌林)
    for fp in getattr(terrain, 'fantasy_props', ()):
        sx = fp.x - camera
        if sx + fp.height < vis_l or sx - fp.height > vis_r:
            continue
        fp_img = image_asset(f'modes/run_gun/scenery/{fp.art}.png')
        if fp_img is not None:
            nat_w = fp.height * fp_img.get_width() / fp_img.get_height()
            sprite(surface, fp_img, sx, fp.y + 6, nat_w, fp.height, fp.flip)

    # 3c. Stage 10 Contra-style rhythmic mechanical shield gates, overhead claws & switches
    if tr is not None and getattr(terrain, 'mech_traps', ()):
        sw_active = image_asset('modes/run_gun/scenery/mech_switch_active.png')
        sw_jammed = image_asset('modes/run_gun/scenery/mech_switch_jammed.png')
        sh_base = image_asset('modes/run_gun/scenery/mech_shield_base.png')
        sh_plate = image_asset('modes/run_gun/scenery/mech_shield_plate.png')
        cl_mount = image_asset('modes/run_gun/scenery/mech_claw_mount.png')
        cl_arm = image_asset('modes/run_gun/scenery/mech_claw_arm.png')
        cl_open = image_asset('modes/run_gun/scenery/mech_claw_open.png')
        cl_closed = image_asset('modes/run_gun/scenery/mech_claw_closed.png')
        for idx, trap in enumerate(terrain.mech_traps):
            sx = trap.x - camera
            if sx + 140 < vis_l or sx - 140 > vis_r:
                continue
            ext, active_hazard, jammed, clamped = tr.mech_trap_state(idx, clock)
            # Draw shootable override switch
            sw_img = sw_jammed if jammed else sw_active
            if sw_img is not None:
                sprite(surface, sw_img, trap.switch_x - camera, trap.switch_y + 18, 36, 36)
            if trap.kind == 'shield_gate':
                if ext > 0.04 and sh_plate is not None:
                    h_draw = max(14.0, 108.0 * ext)
                    sprite(surface, sh_plate, sx, trap.floor_y - 10, 62, h_draw)
                if sh_base is not None:
                    sprite(surface, sh_base, sx, trap.floor_y + 4, 82, 32)
            else:
                mount_y = trap.floor_y - 196
                claw_y = trap.floor_y - 164 + 122.0 * ext
                arm_h = max(12.0, claw_y - mount_y)
                if cl_arm is not None:
                    sprite(surface, cl_arm, sx, claw_y - 10, 22, arm_h)
                if cl_mount is not None:
                    sprite(surface, cl_mount, sx, mount_y + 32, 78, 36)
                claw_img = cl_closed if clamped else cl_open
                if claw_img is not None:
                    sprite(surface, claw_img, sx, claw_y + 34, 72, 64)

    # 4. Destructible jungle thorn barriers (preserve natural aspect ratio)
    if tr is not None:
        t_img = image_asset('modes/run_gun/scenery/thorn_barrier.png')
        for idx, t in enumerate(getattr(terrain, 'thorns', ())):
            if tr.thorn_hp[idx] <= 0:
                continue
            sx = t.x - camera
            if sx > vis_r or sx + t.width < vis_l:
                continue
            if t_img is not None:
                nat_w = t.height * t_img.get_width() / t_img.get_height()
                sprite(surface, t_img, sx + t.width / 2, t.y + 4, max(t.width, nat_w), t.height)

    if tr is None:
        return

    # 7. Seismic Fissures (pulsing ground crack telegraph -> smooth erupting AI-painted magma fissure)
    fis_img = image_asset('modes/run_gun/scenery/seismic_fissure.png')
    for fx, fy, onset, end in tr.fissures:
        sx = fx - camera
        if sx < vis_l - 120 or sx > vis_r + 120:
            continue
        if clock < onset:
            prog = max(0.0, min(1.0, 1.0 - (onset - clock) / 70.0))
            pulse = 135 + round(105 * math.sin(clock * 0.48))
            effect_sprite(surface, 'water_aura', sx, fy - 3, 72 + 34 * prog, 16, opacity=pulse, tint=(255, 102, 42))
            if fis_img is not None:
                # Subtle emerging glowing crack base during final 25 ticks of telegraph
                if onset - clock < 25:
                    h_pre = 22.0 * (1.0 - (onset - clock) / 25.0)
                    w_pre = 86.0
                    sprite(surface, fis_img, sx, fy + 4, w_pre, max(6.0, h_pre))
        elif fis_img is not None:
            age = clock - onset
            rem = end - clock
            grow = min(1.0, (age + 2) / 10.0)
            fade = min(1.0, rem / 14.0)
            scale_h = grow * (0.45 + 0.55 * fade)
            h_draw = 104.0 * scale_h
            w_draw = 104.0 * fis_img.get_width() / fis_img.get_height()
            sprite(surface, fis_img, sx, fy + 8, w_draw, max(8.0, h_draw))

    # 8. Rolling Boulders (1:1 rotated circular rock with grounded contact shadow, zero stretching!)
    for bx, by, _, radius, angle, *_ in tr.boulders:
        sx = bx - camera
        if sx < vis_l - 80 or sx > vis_r + 80:
            continue
        scenery_sprite(surface, 'contact_shadow', (sx - radius * 0.9, by + radius - 5, radius * 1.8, 10))
        _draw_rotated_circle_sprite(surface, 'rolling_boulder', sx, by, radius * 2.1, angle)

    # 9. Volcanic Eruption Lava Bombs
    for lx, ly, _, _, radius, born in tr.lava_bombs:
        sx = lx - camera
        if sx < vis_l - 60 or sx > vis_r + 60:
            continue
        _draw_rotated_circle_sprite(surface, 'lava_bomb', sx, ly, radius * 2.2, (clock - born) * 6.0)


def draw_route(surface, actor, camera, sprite):
    terrain = actor.terrain
    dt = getattr(actor.encounter, 'destructible_terrain', None)
    width = surface.get_size()[0]
    from .mech import safe_landmark_anchor
    for index, (start, end, style) in enumerate(terrain.sections):
        if end < camera - 420 or start > camera + width + 400:
            continue
        name, w, h = LANDMARK[style]
        for ordinal in (0, 1):
            if dt is not None and not dt.is_landmark_intact(index, ordinal):
                continue
            anchor = (dt._landmark_anchors.get((index, ordinal))
                      if dt is not None and hasattr(dt, '_landmark_anchors')
                      else safe_landmark_anchor(terrain, start, end, ordinal, actor.length))
            if anchor is None:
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
    destructibles = getattr(actor.encounter, 'destructibles', ())
    destructible_boxes = (
        {(c[0].x, c[0].bottom, c[0].w, c[0].h): c for c in destructibles}
        if destructibles else None
    )
    vis_left, vis_right = surface.visible.left, surface.visible.right
    cam_left, cam_right = camera + vis_left, camera + vis_right
    for prop_idx, (kind, wx, y, w, h) in enumerate(actor.props):
        if kind == 'ladder' or wx + w < camera or wx > camera + width:
            continue
        if dt is not None and not dt.is_prop_intact(prop_idx):
            continue
        if kind == 'crate' and destructible_boxes is not None:
            entry = destructible_boxes.get((wx, y, w, h))
            if entry is not None and entry[1] <= 0:
                continue
        if kind == 'crate' and actor.stage in NATURAL_CRATE_STAGES:
            crate_img = image_asset('modes/run_gun/scenery/natural_crate.png') or image_asset('modes/run_gun/crate.png')
            side = min(w, h) if crate_img is not None else w
            sprite(surface, crate_img, wx - camera + w / 2, y, side, side)
        else:
            sprite(surface, image_asset(f'modes/run_gun/{kind}.png'), wx - camera + w / 2, y, w, h)
    for idx, deck in enumerate(terrain.spans):
        if deck.x > cam_right or deck.x + deck.width < cam_left or deck.style == 'parapet':
            continue
        if dt is not None and not dt.is_span_intact(idx):
            continue
        draw_span(surface, deck, terrain, camera, actor.stage)
    for wall in terrain.barriers:
        if wall.x <= cam_right and wall.right >= cam_left:
            draw_bulkhead(surface, wall, actor.stage, camera)
    draw_terrain_basins(surface, actor, camera, sprite)
    ground_face(surface, terrain, actor.stage, camera)
    draw_terrain_features(surface, actor, camera, sprite)
    draw_destructible_terrain_overlays(surface, actor.encounter, terrain, camera)
    for left, low, right, high in actor.ramps:
        if left <= camera + width and right >= camera:
            a, b = left - camera, right - camera
            scenery_link(surface, 'deck_lip', (a, low+5), (b, high+5), 11)
    vine_img = image_asset('modes/run_gun/scenery/vine_ladder.png')
    metal_img = image_asset('modes/run_gun/ladder.png')
    for kind, wx, y, w, h in actor.props:
        if kind == 'ladder' and camera - w < wx < camera + width and h > 0:
            sec_style = next((st for s0, s1, st in terrain.sections if s0 <= wx < s1), '')
            if actor.stage in VINE_LADDER_STAGES and sec_style in JUNGLE and vine_img is not None:
                # Tile vine ladder segments vertically at natural aspect ratio (zero stretching!)
                seg_h = max(32.0, w * vine_img.get_height() / vine_img.get_width())
                top_y = y - h
                cur = y
                while cur > top_y + 1:
                    draw_h = min(seg_h, cur - top_y)
                    sprite(surface, vine_img, wx + w / 2 - camera, cur, w, draw_h)
                    cur -= draw_h
            else:
                sprite(surface, metal_img, wx + w / 2 - camera, y, w, h)
    for rect in actor.moving_decks(actor.tick):
        draw_mover(surface, actor.stage, rect, camera)


def clear_caches():
    ground_sheet.cache_clear()
    ground_cell.cache_clear()
    _ground_cell_bands.cache_clear()
    _depth_tile_opaque.cache_clear()
    _scaled_ground_tile.cache_clear()
    _crop_cap_surface.cache_clear()
    _pillar_block.cache_clear()
    _chasm_well_surface.cache_clear()
