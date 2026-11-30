"""Camera framing and effects for the campaign whale. Positions match the painted plates."""
import math
from functools import lru_cache

import pygame

from .. import asset_loader, config
from ..render import Draw
from ..visuals import draw_glow


# Each marking has a position on the painting and a reachable position in the arena.
# Interpolating both together keeps the illuminated target on the passing whale.
SWIM_MARKS = ((.182, .455, .45, .52), (.50, .52, .57, .52), (.847, .334, .59, .37))
MOUTH = (.625, .30, .5, .32)
PANORAMA_SIZE = (2172, 724)
EYE_PATCH = pygame.Rect(224, 126, 270, 188)
BLINK_ART = 'bosses/ancient_whale/whale-blink.png'


def swim_mark(elapsed):
    # A return pass has the same position and velocity at both ends of the loop.
    t = elapsed % 22000
    travel = min(1., max(0., (min(t, 22000 - t) - 1650) / 8400))
    position = (1 - math.cos(math.pi * travel))
    segment = min(1, int(position))
    blend = position - segment
    return tuple(a + (b - a) * blend for a, b in zip(SWIM_MARKS[segment], SWIM_MARKS[segment + 1]))


def arena_point(mark):
    return mark[2] * config.SCREEN_WIDTH, mark[3] * config.SCREEN_HEIGHT


def _camera_scale(source_size, size, arena, mark):
    """Cover all four viewport edges while pinning this landmark to its room coordinate."""
    u, v, x, y = mark
    anchor_x, anchor_y = arena.x + x * arena.w, arena.y + y * arena.h
    sw, sh = source_size
    return max(anchor_x / (u * sw), (size[0] - anchor_x) / ((1 - u) * sw),
               anchor_y / (v * sh), (size[1] - anchor_y) / ((1 - v) * sh))


def _crop(size, arena, mark, image_size):
    u, v, x, y = mark
    left = round(u * image_size[0] - (arena.x + x * arena.w))
    top = round(v * image_size[1] - (arena.y + y * arena.h))
    return pygame.Rect(left, top, *size).clamp((0, 0, *image_size))


@lru_cache(maxsize=2)
def _swim_panorama(size, room_size, variant):
    arena = pygame.Rect(0, 0, *room_size).fit((0, 0, *size))
    scale = max(_camera_scale(PANORAMA_SIZE, size, arena, mark) for mark in SWIM_MARKS)
    height = math.ceil(PANORAMA_SIZE[1] * scale)
    source = asset_loader.load_background_source('backgrounds/whale-swim', variant)
    return arena, pygame.transform.smoothscale(source, (height * 3, height)) if source is not None else None


def blink_frame(elapsed):
    age = (elapsed - 1120) % 3620
    if age >= 450:
        return 0
    return min(6, math.ceil(min(age / 145, (450 - age) / 200) * 6))


@lru_cache(maxsize=1)
def _swim_frame(panorama, bounds, blink):
    frame = panorama.subsurface(bounds)
    if blink:
        sheet = asset_loader.image_asset(BLINK_ART)
        scale = panorama.get_width() / PANORAMA_SIZE[0]
        eye = pygame.Rect(*(round(value * scale) for value in EYE_PATCH)).move(-bounds[0], -bounds[1])
        if sheet is not None and frame.get_rect().colliderect(eye):
            cell = sheet.get_width() // 3, sheet.get_height() // 2
            col, row = (blink - 1) % 3, (blink - 1) // 3
            lid = sheet.subsurface((col * cell[0], row * cell[1], *cell))
            frame = frame.copy()
            frame.blit(pygame.transform.smoothscale(lid, eye.size), eye)
    return frame


@lru_cache(maxsize=6)
def _interior_plate(name, size, room_size, variant):
    source = asset_loader.load_background_source(f'backgrounds/whale-{name}', variant)
    if source is None:
        return None
    arena = pygame.Rect(0, 0, *room_size).fit((0, 0, *size))
    mark = MOUTH if name == 'mouth' else (.5, .5, .5, .5)
    scale = _camera_scale(source.get_size(), size, arena, mark)
    crop = pygame.Rect(0, 0, max(1, round(size[0] / scale)), max(1, round(size[1] / scale)))
    crop.x = round(mark[0] * source.get_width() - (arena.x + mark[2] * arena.w) / scale)
    crop.y = round(mark[1] * source.get_height() - (arena.y + mark[3] * arena.h) / scale)
    crop.clamp_ip(source.get_rect())
    return pygame.transform.smoothscale(source.subsurface(crop), size)


def background(phase, size, variant=None, *, elapsed=0, room_size=None):
    size, room_size = tuple(size), tuple(room_size or size)
    variant = asset_loader.image_variant() if variant is None else variant
    if phase != 'outside':
        name = 'mouth' if phase == 'inhaling' else 'belly'
        return _interior_plate(name, size, room_size, variant)
    arena, panorama = _swim_panorama(size, room_size, variant)
    if panorama is None:
        return None
    crop = _crop(size, arena, swim_mark(elapsed), panorama.get_size())
    return _swim_frame(panorama, tuple(crop), blink_frame(elapsed))


def draw_weak_spot(surface, rect, now):
    pulse = (1 + math.sin(now / 405)) / 2
    draw_glow(surface, rect.center, max(1, rect.w // 2), (255, 152, 54), round(44 + 38 * pulse))
    def point(x, y):
        return rect.x + rect.w * x, rect.y + rect.h * y
    points = [point(x, y) for x, y in
              ((0, .75), (.20, .67), (.32, .43), (.46, .53), (.65, .29), (.77, .33), (1, .12))]
    for branch in ((points[2], point(.24, .28), point(.16, .25)),
                   (points[4], point(.70, .55), point(.81, .60))):
        Draw.lines(surface, (237, 173, 87), False, branch, max(1, rect.h // 18))
    Draw.lines(surface, (177, 99, 47), False, points, max(3, rect.h // 7))
    Draw.lines(surface, (255, 212 + int(31 * pulse), 152), False, points, max(1, rect.h // 14))
    x, y = points[3]
    Draw.circle(surface, (255, 242, 195), (x, y), 2 + round(pulse))


def draw_water(surface, whale, now):
    w, h = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
    if whale.phase == 'outside':
        # A school passing between the jaw and the player establishes scale.
        for i in range(11):
            fx = (i * .018 * w - now * w / 24000) % (w * 1.3) - w * .12
            fy = h * (.57 + .017 * math.sin(i * 2.3) + .014 * math.sin(now / 980 + i * .47))
            Draw.lines(surface, (93, 153, 156), False,
                       [(fx + 4, fy - 2), (fx, fy), (fx + 5, fy + 1)], 1)
    elif whale.phase == 'inhaling':
        x, y = arena_point(MOUTH)
        def point(angle, distance):
            a = angle + distance * .58
            return x + math.cos(a) * w * distance, y + math.sin(a) * h * distance
        for i in range(32):
            angle = i * 2.4
            d = (i * .127 - now / 930) % 1
            Draw.lines(surface, (87 + i % 47, 160 + i % 36, 174 + i % 39), False,
                       (point(angle, d), point(angle, d + .025), point(angle, d + .062)), 1 + (i % 5 == 0))
    else:
        beat = (.5 + .5 * math.sin(now / 420)) ** 3
        for side in (-1, 1):
            for i in range(3):
                edge = w * (.5 + side * (.46 - .025 * math.sin(i * 1.7)))
                height = h * (.27 + i * .24 + .007 * beat)
                draw_glow(surface, (edge, height), max(1, round(w * (.035 + beat * .009))),
                          (232, 104, 67), round(30 + 65 * beat))
