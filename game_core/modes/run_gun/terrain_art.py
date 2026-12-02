"""Cross-sections, bridges and landmarks aligned to the actual walkable surfaces."""
import math
from functools import lru_cache

import pygame

from ...asset_loader import image_asset, scale_surface_cached
from ...render import Draw


# Deep recess, main material, lit edge, and a small contrasting detail.
PALETTES = (
    ((35, 36, 42), (90, 72, 66), (194, 158, 102), (226, 172, 90)),
    ((25, 43, 50), (61, 88, 87), (147, 168, 143), (227, 158, 66)),
    ((24, 44, 53), (48, 79, 82), (119, 157, 148), (109, 204, 204)),
    ((38, 43, 41), (89, 87, 70), (163, 151, 113), (201, 127, 63)),
    ((25, 54, 75), (50, 105, 134), (162, 217, 226), (218, 244, 241)),
    ((44, 37, 42), (99, 67, 61), (178, 141, 101), (255, 158, 55)),
    ((29, 39, 51), (72, 82, 93), (153, 164, 163), (240, 195, 109)),
    ((42, 31, 36), (99, 58, 54), (195, 122, 82), (241, 164, 78)),
    ((28, 47, 51), (73, 103, 93), (146, 184, 158), (138, 223, 193)),
    ((31, 35, 56), (68, 79, 114), (130, 162, 186), (232, 182, 102)),
)
STONE = {'culvert', 'bastion', 'spiral', 'beacon', 'cascade', 'sanctum'}
ROCK = {'reef', 'rift', 'ridge', 'grotto', 'vent'}
TRAIN = {'freight', 'hopper', 'boiler'}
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
}


def draw_weather(surface, stage, camera, tick):
    for i in range(26):
        if stage in (2, 3, 8, 9):
            x = (i * 137 - camera * .25 + 8 * math.sin(tick / 100 + i)) % 960
            y = (i * 83 - tick * (.24 + i % 3 * .1)) % 540
            if stage != 3 or y > 370:
                Draw.circle(surface, (90, 144, 150), (x, y), 1 + i % 3, 1)
        elif stage == 4:
            x = (i * 131 - camera * .21 - tick * .7 + 8 * math.sin(i + tick / 55)) % 960
            Draw.circle(surface, (182, 212, 218), (x, (i * 87 + tick * (.65 + i % 3 * .3)) % 540), 1 + i % 2)
        elif stage in (5, 7):
            x = (i * 173 - camera * .25 - tick * (1.7 + i % 2)) % 960
            y = 514 - (i * 67 + tick * .65) % 252
            Draw.line(surface, (190, 111, 57), (x, y), (x + 3, y + 2), 1)
        else:
            drift = tick * (3.2 + i % 4 * .75)
            x, y = (i * 173 - camera * .34 - drift * .34) % 970, (i * 89 + drift) % 548
            wind = 11 if stage == 6 else 4
            Draw.line(surface, (69, 97, 122), (x, y), (x - wind, y + 12))


MATERIAL = ('steel', 'steel', 'rock', 'masonry', 'ice', 'steel', 'masonry', 'rock', 'masonry', 'steel')
GROUND_TONES = ((175, 182, 183), (155, 185, 182), (134, 174, 179), (181, 179, 164),
                (178, 214, 230), (215, 153, 121), (154, 165, 190), (214, 148, 127),
                (145, 188, 160), (146, 166, 207))
CHUNK_WIDTH, GROUND_TOP = 480, 358


@lru_cache(maxsize=28)
def ground_chunk(terrain, stage, start, density, texture):
    # A texture cut to the same polygon as the walkable ground. Cache the nearby
    # half-screen strips to keep both 4K rendering and offscreen geometry cheap.
    height = 542 - GROUND_TOP
    size = CHUNK_WIDTH * density, height * density
    image = pygame.Surface(size, pygame.SRCALPHA)
    dark, body, lip, _ = PALETTES[stage]
    if texture is None:
        image.fill(body)
    else:
        tile_size = 240 * density
        tile = scale_surface_cached(texture, (tile_size, tile_size))
        mirrored = pygame.transform.flip(tile, True, False)
        for i in range(2):
            image.blit(tile if (start // CHUNK_WIDTH + i) % 2 else mirrored, (i * tile_size, 0))
        image.fill(GROUND_TONES[stage], special_flags=pygame.BLEND_RGB_MULT)
    end = start + CHUNK_WIDTH
    profile = [(start, terrain.floor_y(start)), *((x,y) for x,y in terrain.ground if start < x < end),
               (end, terrain.floor_y(end))]
    rim = [((x-start)*density, (y-GROUND_TOP)*density) for x,y in profile]
    mask = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.polygon(mask, (255,255,255), [*rim, (size[0],size[1]), (0,size[1])])
    image.blit(mask, (0,0), special_flags=pygame.BLEND_RGBA_MULT)
    pygame.draw.lines(image, dark, False, [(x,y+3*density) for x,y in rim], 5*density)
    pygame.draw.lines(image, lip, False, rim, 3*density)
    if stage == 4:
        pygame.draw.lines(image, (220, 243, 240), False, rim, density)
    return image


def ground_face(surface, terrain, stage, camera):
    texture = image_asset('modes/run_gun/terrain_' + MATERIAL[stage] + '.png')
    density = min(2, max(1, round(surface.length(96) / 96)))
    start = int(camera) // CHUNK_WIDTH * CHUNK_WIDTH
    for wx in range(start, int(camera) + 961, CHUNK_WIDTH):
        strip = ground_chunk(terrain, stage, wx, density, texture)
        size = surface.length(CHUNK_WIDTH), surface.length(542 - GROUND_TOP)
        surface.blit_pixels(scale_surface_cached(strip, size), surface.point((wx - camera, GROUND_TOP)))


@lru_cache(maxsize=56)
def cut_material(texture, points, density):
    w = max(x for x, _ in points) + 1
    h = max(y for _, y in points) + 1
    size = w * density, h * density
    ink = pygame.Surface(size, pygame.SRCALPHA)
    ink.blit(scale_surface_cached(texture, size), (0, 0))
    mask = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.polygon(mask, (255, 255, 255), [(x*density,y*density) for x,y in points])
    ink.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return ink


def material_shape(surface, x, y, points, texture, fallback):
    if texture is None:
        Draw.polygon(surface, fallback, [(x + px, y + py) for px, py in points])
        return
    density = min(2, max(1, round(surface.length(96) / 96)))
    ink = cut_material(texture, points, density)
    size = surface.length(ink.get_width() / density), surface.length(ink.get_height() / density)
    surface.blit_pixels(scale_surface_cached(ink, size), surface.point((x, y)))


def arch(surface, x, y, width, bottom, colors):
    dark, body, lip, _ = colors
    height = max(30, bottom - y - 10)
    rx, ry = width / 2 - 7, min(height - 7, width * .40)
    center_x, spring = x + width / 2, y + 8 + ry
    Draw.rect(surface, dark, (x, y + 4, width, 10))
    for side in (x, x + width - 13):
        Draw.rect(surface, body, (side, spring - 3, 13, max(8, bottom - spring + 4)))
        Draw.line(surface, lip, (side + 3, spring), (side + 3, bottom), 1)
    # Individual voussoirs leave the passage beneath the bridge open.
    for i in range(10):
        a, b = math.pi * i / 10, math.pi * (i + 1) / 10
        def point(angle, inset):
            return center_x + (rx - inset) * math.cos(angle), spring - (ry - inset) * math.sin(angle)
        corners = (point(a, -5), point(b, -5), point(b, 6), point(a, 6))
        Draw.polygon(surface, body if i % 3 else lip, corners)
        Draw.line(surface, dark, corners[0], corners[-1], 2)


def draw_span(surface, span, terrain, camera, colors):
    dark, body, lip, detail = colors
    x, y, w, style = span.x - camera, span.y, span.width, span.style
    if x > 970 or x + w < -10:
        return
    if style == 'parapet':  # Drawn with its solid collision wall below.
        return
    floor = terrain.floor_y(span.x + w / 2)
    pieces = max(1, round(w / 155))
    pitch = w / pieces
    if style == 'step':
        # Brackets attach the two jump landings to the bulkhead.
        Draw.polygon(surface, body, ((x, y), (x + w, y), (x + w - 5, y + 30), (x + 9, y + 10)))
        Draw.line(surface, lip, (x + 8, y + 8), (x + w - 8, y + 25), 2)
        Draw.rect(surface, dark, (x + w - 17, y + 7, 10, max(18, floor - y - 6)))
    elif style in STONE:
        for i in range(pieces):
            arch(surface, x + i * pitch, y, pitch, max(y + 38, floor), colors)
    elif style in ROCK:
        texture = image_asset('modes/run_gun/terrain_ice.png' if colors == PALETTES[4]
                              else 'modes/run_gun/terrain_rock.png')
        for offset in (0, w * .72):
            anchor = x + offset
            foot = terrain.floor_y(span.x + offset)
            height = max(25, foot-y+3)
            shape = ((5,6), (int(w*.2),11), (int(w*.15),int(height*.57)),
                     (int(w*.23),height), (0,height), (int(w*.04),int(height*.65)))
            material_shape(surface, anchor - 5, y, shape, texture, dark)
        for i in range(pieces * 3):
            size = pitch / 3
            a = x + i * size
            tip = y + 21 + (span.x // 7 + i * 23) % 40
            shape = ((0, 0), (round(size)+1, 0), (max(2,round(size)-5),21),
                     (round(size*.37),int(tip-y)), (2,15))
            material_shape(surface, a, y, shape, texture, body)
            Draw.polygon(surface, dark, [(a + size * .63, y + 10), (a + size - 5, y + 21),
                                         (a + size * .37, tip)])
            Draw.line(surface, lip, (a + size * .39, y + 9), (a + size * .37, tip - 5), 1)
    elif style in TRAIN:
        for i in range(pieces):
            a = x + i * pitch
            Draw.polygon(surface, dark, ((a, y + 3), (a + pitch - 3, y + 3),
                         (a + pitch - 8, y + 42), (a + 12, y + 42)))
            Draw.rect(surface, body, (a + 7, y + 7, pitch - 18, 23), border_radius=3)
            for j in range(3):
                p = a + 18 + j * (pitch - 39) / 3
                Draw.rect(surface, dark, (p, y + 11, 15, 11), border_radius=2)
                Draw.line(surface, detail, (p + 2, y + 18), (p + 11, y + 18), 2)
            for axle in (a + 17, a + pitch - 23):
                Draw.circle(surface, dark, (axle, y + 42), 10)
                Draw.circle(surface, lip, (axle, y + 42), 6, 2)
    elif style in ('truss', 'gantry', 'cantilever'):
        depth = min(34, max(18, floor - y - 12))
        Draw.line(surface, body, (x + 2, y + depth), (x + w - 2, y + depth), 5)
        for i in range(pieces * 3):
            a, b = x + i * pitch / 3, x + (i + 1) * pitch / 3
            Draw.lines(surface, lip if i % 3 == 0 else body, False,
                       ((a, y + 3), ((a + b) / 2, y + depth), (b, y + 3)), 3)
        for p in (x + 9, x + w - 14):
            Draw.line(surface, body, (p, y), (p, y - 30), 4)
            base = terrain.floor_y(camera + p)
            Draw.line(surface, dark, (p, y + depth), (p - 5, base), 8)
            Draw.line(surface, body, (p + 15, y + depth + 2), (p, min(y + depth + 35, base)), 3)
        Draw.lines(surface, lip, False, ((x + 9, y - 28), (x + w * .28, y - 12),
                                         (x + w * .72, y - 12), (x + w - 14, y - 28)), 1)
    else:
        for p in (x + w * .14, x + w * .81):
            base = terrain.floor_y(camera + p)
            Draw.line(surface, dark, (p, y + 24), (p - 4, base), 8)
            Draw.line(surface, body, (p - 4, base), (p + 27, y + 31), 4)
        Draw.polygon(surface, body, ((x, y + 2), (x + w, y + 2), (x + w - 21, y + 31),
                                     (x + w * .38, y + 43), (x + 18, y + 32)))
        Draw.lines(surface, dark, False, ((x + 13, y + 24), (x + w * .45, y + 32),
                                          (x + w - 18, y + 21)), 3)
        for i in range(pieces * 2):
            p = x + (i + .5) * pitch / 2
            Draw.circle(surface, dark, (p, y + 15), 6)
            Draw.circle(surface, lip, (p, y + 15), 6, 1)
    Draw.line(surface, dark, (x, y + 3), (x + w, y + 3), 6)
    Draw.line(surface, lip, (x, y), (x + w, y), 3)


def draw_bulkhead(surface, wall, stage, camera):
    x, y, w, h = wall.x - camera, wall.y, wall.w, wall.h
    if x > 972 or x + w < -12:
        return
    dark, body, lip, accent = PALETTES[stage]
    texture = image_asset(f'modes/run_gun/terrain_{MATERIAL[stage]}.png')
    if stage == 4:
        # Buttresses join the jump shelves on the left; the flat crown is the
        # walkable lip of the ice cliff. The far face fractures as it descends.
        contour = ((99, 0), (99+w, 0), (105+w, 28), (100+w, 55),
                   (118+w, h//2), (150+w, h), (0,h), (16, h-49),
                   (43, h-58), (51, h-82), (81, h-96), (85, 36))
        material_shape(surface, x-99, y, contour, texture, body)
    else:
        material_shape(surface, x, y, ((0,0),(w,0),(w,h),(0,h)), texture, body)
    Draw.line(surface, dark, (x, y + 5), (x + w, y + 5), 9)
    Draw.line(surface, lip, (x, y), (x + w, y), 4)
    if stage != 4:
        for edge in (x + 4, x + w - 5):
            Draw.line(surface, body, (edge, y + 4), (edge, y + h), 6)
    if stage == 4:
        for i in range(3):
            a = x + 18 + i * 36
            Draw.lines(surface, lip, False, ((a + 7, y + 5), (a - 5, y + 31), (a + 2, y + 39),
                                              (a - 8, y + 65 + i * 7)), 2)
    else:
        door = pygame.Rect(x + w * .28, y + 33, w * .42, h - 25)
        Draw.rect(surface, dark, door, border_radius=13)
        Draw.rect(surface, body, door.inflate(-10, -10), border_radius=10)
        Draw.rect(surface, lip, door.inflate(-9, -9), 1, 10)
        center = (door.centerx, y + 78)
        Draw.circle(surface, dark, center, 14)
        Draw.circle(surface, accent, center, 10, 2)
        Draw.line(surface, lip, (center[0] - 7, center[1] + 7), (center[0] + 7, center[1] - 7), 2)


def draw_mover(surface, stage, rect, camera, colors):
    x, y, w = rect.x - camera, rect.y, rect.w
    if x < -w or x > 960:
        return
    dark, body, lip, detail = colors
    if stage in (0, 1, 6, 7, 9):
        for end in (x + 7, x + w - 8):
            Draw.line(surface, dark, (end, -2), (end, y), 3)
            Draw.line(surface, lip, (end + 1, 0), (end + 1, y), 1)
            Draw.circle(surface, body, (end, y + 5), 6)
        Draw.rect(surface, body, (x, y + 3, w, 22), border_radius=3)
        for off in range(8, w - 8, 20):
            Draw.line(surface, dark, (x + off, y + 6), (x + off, y + 19), 3)
    elif stage == 4:
        shape = ((0,0), (w,0), (w-11,16), (round(w*.65),24), (round(w*.41),19), (15,27))
        material_shape(surface, x, y, shape, image_asset('modes/run_gun/terrain_ice.png'), body)
        for off in (18,48,79):
            Draw.line(surface, lip, (x+off,y+3), (x+off+5,y+15), 2)
    elif stage == 5:
        Draw.rect(surface, body, (x+3, y+4, w-6, 15), border_radius=3)
        for off in (17,w-17):
            Draw.circle(surface, dark, (x+off,y+19), 8)
            Draw.circle(surface, lip, (x+off,y+19), 5, 2)
        Draw.line(surface, dark, (x-155,y+28), (x+w+155,y+28), 3)
    else:
        Draw.polygon(surface, dark, ((x,y),(x+w,y),(x+w-15,y+22),(x+17,y+22)))
        Draw.line(surface, detail, (x+13,y+12), (x+w-16,y+12), 3)
        for off in (12,w-12):
            Draw.circle(surface, body, (x+off,y+11), 7)
    if stage in (2, 3, 4, 8):
        # Cable ferries hang from their guide rather than floating above a dry floor.
        Draw.line(surface, body, (x-185, y-81), (x+w+185, y-81), 2)
        for off in (9,w-9):
            Draw.line(surface, dark, (x+off,y), (x+w/2,y-76), 2)
        Draw.circle(surface, lip, (x+w/2,y-78), 5, 2)
    Draw.line(surface, lip, (x,y), (x+w,y), 3)


def draw_route(surface, actor, camera, sprite):
    terrain = actor.terrain
    colors = PALETTES[actor.stage]
    for index, (start, end, style) in enumerate(terrain.sections):
        if end < camera - 420 or start > camera + 1360:
            continue
        name, w, h = LANDMARK[style]
        for ordinal, anchor in enumerate((start + 460, start + (end - start) * .62)):
            if abs(anchor - camera - 480) > 490 + w / 2:
                continue
            scale = 1 if ordinal == 0 else .68
            sprite(surface, image_asset(f'modes/run_gun/{name}.png'), anchor - camera,
                   terrain.floor_y(anchor) + 7, w * scale, h * scale, bool(index % 2 and ordinal))
    for kind, wx, y, w, h in actor.props:
        x = wx - camera
        if kind != 'ladder' and x + w >= 0 and x <= 960:
            sprite(surface, image_asset(f'modes/run_gun/{kind}.png'), x + w / 2, y, w, h)
    for deck in terrain.spans:
        draw_span(surface, deck, terrain, camera, colors)
    for wall in terrain.barriers:
        draw_bulkhead(surface, wall, actor.stage, camera)
    ground_face(surface, terrain, actor.stage, camera)
    for left, low, right, high in actor.ramps:
        if left <= camera + 960 and right >= camera:
            a, b = left - camera, right - camera
            Draw.polygon(surface, colors[1], ((a, low), (b, high), (b, high + 11), (a, low + 11)))
            Draw.line(surface, colors[2], (a, low), (b, high), 3)
            for wx in range(left + 8, right, 29):
                py = low + (high - low) * (wx - left) / (right - left)
                Draw.line(surface, colors[0], (wx - camera, py + 2), (wx - camera - 3, py + 8), 2)
    for kind, wx, y, w, h in actor.props:
        if kind == 'ladder' and camera - w < wx < camera + 960 and h > 0:
            sprite(surface, image_asset('modes/run_gun/ladder.png'), wx + w / 2 - camera, y, w, h)
    for rect in actor.moving_decks(actor.tick):
        draw_mover(surface, actor.stage, rect, camera, colors)
