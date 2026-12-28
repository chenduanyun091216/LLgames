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
    """Derive exact transparent/opaque split rows directly from terrain.ground in O(1),
    eliminating three expensive full-chunk pixel/mask scans per chunk stream-in."""
    x0 = chunk_index * CHUNK_WIDTH
    x1 = x0 + CHUNK_WIDTH - 1
    ys = [terrain.floor_y(x0), terrain.floor_y(x1)]
    for gx, gy in terrain.ground:
        if x0 < gx < x1:
            ys.append(gy)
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
    'glacier_shelf': 0.031,
    'basalt_shelf': 0.012,
    'viaduct': 0.004,
    'train_car': 0.007,
    'walkway': 0.004,
    'deck_step': 0.0,
}

# Seamless 512x512 painted material textures used for unstretched 1:1-tiled pillars and bulkheads.
_TERRAIN_TEX = {
    'fungal_cap': 'terrain_fungus',
    'sky_deck': 'terrain_skyrock',
    'glacier_shelf': 'terrain_ice',
    'basalt_shelf': 'terrain_rock',
    'viaduct': 'terrain_masonry',
    'train_car': 'terrain_steel',
    'walkway': 'terrain_steel',
    'bulkhead_hatch': 'terrain_steel',
}

_SOLID_CAP_ARTS = frozenset(('fungal_cap', 'sky_deck', 'glacier_shelf', 'basalt_shelf'))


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


def draw_span(surface, span, terrain, camera, stage):
    x, y, width, style = span.x - camera, span.y, span.width, span.style
    if style == 'parapet' or x > surface.visible.right or x + width < surface.visible.left:
        return
    if style == 'step':
        if stage in (4, 10, 11) or style in (ROCK | FUNGUS | SKY | STONE):
            art = _span_art(style, stage)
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
    target_piece_w = 240 if art in _SOLID_CAP_ARTS else 190
    pieces = max(1, round(width / target_piece_w))
    if art in _SOLID_CAP_ARTS:
        # Draw one continuous seamless pillar under the whole span (zero internal vertical seams!).
        floor_max = max(terrain.floor_y(span.x + width * t) for t in (0.0, 0.25, 0.5, 0.75, 1.0))
        max_gap = max(0, floor_max - y + 3)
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
        floor = terrain.floor_y(span.x + (left + right) / 2)
        gap = max(0, floor - y + 3)
        if art in _SOLID_CAP_ARTS:
            cap_max = 68 if gap >= 64 else max(42, gap + 6)
            cap_min = min(50, cap_max)
            _draw_cap(surface, art, x + left, y, pw, max_cap_h=cap_max, min_cap_h=cap_min, crop_allowed=True)
        elif art == 'viaduct':
            cap_body = _draw_cap(surface, art, x + left, y, pw, max_cap_h=72, min_cap_h=46, crop_allowed=True)
            if gap > cap_body + 6:
                pier_w = max(18, min(32, round(pw * 0.19)))
                pier_y = y + cap_body - 4
                pier_h = floor - pier_y + 4
                if pier_h > 4:
                    _draw_tiled_pillar(surface, 'terrain_masonry', (x + left + 4, pier_y, pier_w, pier_h),
                                       side_shade=True, top_ao=True, tile_world=128)
                    _draw_tiled_pillar(surface, 'terrain_masonry', (x + left + pw - pier_w - 4, pier_y, pier_w, pier_h),
                                       side_shade=True, top_ao=True, tile_world=128)
        elif art == 'train_car':
            _draw_cap(surface, art, x + left, y, pw, max_cap_h=66, min_cap_h=48, crop_allowed=False)
        else:
            cap_body = _draw_cap(surface, art, x + left, y, pw, max_cap_h=62, min_cap_h=40, crop_allowed=True)
            if gap > cap_body + 10:
                leg_w = 12
                leg_y = y + cap_body - 4
                leg_h = floor - leg_y + 4
                if leg_h > 4:
                    _draw_tiled_pillar(surface, 'terrain_steel', (x + left + 12, leg_y, leg_w, leg_h),
                                       side_shade=True, top_ao=True, tile_world=110)
                    _draw_tiled_pillar(surface, 'terrain_steel', (x + left + pw - leg_w - 12, leg_y, leg_w, leg_h),
                                       side_shade=True, top_ao=True, tile_world=110)


def draw_bulkhead(surface, wall, stage, camera):
    x, y, w, h = wall.x - camera, wall.y, wall.w, wall.h
    if x > surface.visible.right or x + w < surface.visible.left:
        return
    if stage in (4, 10, 11):
        art = 'glacier_shelf' if stage == 4 else 'fungal_cap' if stage == 10 else 'sky_deck'
        tex_name = _TERRAIN_TEX[art]
        # Solid unstretched 1:1 tiled cliff/ice/fungus pillar body crowned with an overhanging natural cap.
        _draw_tiled_pillar(surface, tex_name, (x, y + 10, w, max(1, h - 10)),
                           side_shade=True, top_ao=True, tile_world=150)
        _draw_cap(surface, art, x - 9, y, w + 18, max_cap_h=56, min_cap_h=44, crop_allowed=True)
    else:
        hatch = image_asset('modes/run_gun/scenery/bulkhead_hatch.png')
        nat_ratio = hatch.get_width() / hatch.get_height() if hatch is not None else 0.65
        hatch_w = min(w, round(h * nat_ratio * 1.12))
        if w > hatch_w + 10:
            _draw_tiled_pillar(surface, 'terrain_steel', (x, y, w, h),
                               side_shade=True, top_ao=False, tile_world=140)
            scenery_sprite(surface, 'bulkhead_hatch', (x + (w - hatch_w) / 2, y, hatch_w, h))
        else:
            scenery_sprite(surface, 'bulkhead_hatch', (x, y, w, h))


def draw_mover(surface, stage, rect, camera):
    x, y, w = rect.x - camera, rect.y, rect.w
    if x + w < surface.visible.left or x > surface.visible.right:
        return
    if stage in (0, 1, 6, 7, 9):
        for end in (x + 7, x + w - 8):
            scenery_link(surface, 'cable', (end, surface.visible.top), (end, y + 3), 3)
        scenery_sprite(surface, 'rail_mover', (x, y - 4, w, 32))
    elif stage == 5:
        scenery_link(surface, 'pipe', (x - 155, y + 28), (x + w + 155, y + 28), 4)
        scenery_sprite(surface, 'rail_mover', (x, y - 4, w, 32))
    else:
        scenery_link(surface, 'cable', (x - 185, y - 81), (x + w + 185, y - 81), 3)
        for end in (x + 9, x + w - 9):
            scenery_link(surface, 'cable', (end, y + 1), (x + w / 2, y - 78), 3)
        scenery_sprite(surface, 'winch_wheel', (x + w / 2 - 6, y - 84, 12, 12))
        if stage in (4, 10, 11):
            art = 'glacier_shelf' if stage == 4 else 'fungal_cap' if stage == 10 else 'sky_deck'
            _draw_cap(surface, art, x, y, w, max_cap_h=34, min_cap_h=28, crop_allowed=True)
        else:
            scenery_sprite(surface, 'rail_mover', (x, y - 4, w, 32))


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


def clear_caches():
    ground_sheet.cache_clear()
    ground_cell.cache_clear()
    _ground_cell_bands.cache_clear()
    _depth_tile_opaque.cache_clear()
    _scaled_ground_tile.cache_clear()
    _crop_cap_surface.cache_clear()
    _pillar_block.cache_clear()
