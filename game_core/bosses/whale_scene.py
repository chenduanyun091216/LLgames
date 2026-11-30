"""Camera framing and effects for the campaign whale. Positions match the painted plates."""
import math
from functools import lru_cache

import pygame

from .. import asset_loader, config
from ..render import Draw, RenderSurface
from ..visuals import draw_glow
from . import whale_motion


# Each marking has a position on the painting and a reachable position in the arena.
# Interpolating both together keeps the illuminated target on the passing whale.
SWIM_MARKS = ((.182, .455, .45, .52), (.50, .52, .57, .52), (.847, .334, .59, .37))
MOUTH = (.625, .30, .5, .32)
PANORAMA_SIZE = (2172, 724)
EYE_PATCH = pygame.Rect(224, 126, 270, 188)
BLINK_ART = 'bosses/ancient_whale/whale-blink.png'


def swim_mark(elapsed, wake_age=None):
    # A return pass has the same position and velocity at both ends of the loop.
    t = elapsed % 22000
    travel = min(1., max(0., (min(t, 22000 - t) - 1650) / 8400))
    position = 1 - math.cos(math.pi * travel)
    segment = min(1, int(position))
    blend = position - segment
    mark = tuple(a + (b - a) * blend for a, b in zip(SWIM_MARKS[segment], SWIM_MARKS[segment + 1]))
    focus = whale_motion.wake_focus(wake_age)
    if focus:
        mark = tuple(a + (b - a) * focus for a, b in zip(mark, SWIM_MARKS[-1]))
    return mark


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


@lru_cache(maxsize=12)
def _swim_layout(size, room_size):
    arena = pygame.Rect(0, 0, *room_size).fit((0, 0, *size))
    scale = max(_camera_scale(PANORAMA_SIZE, size, arena, mark) for mark in SWIM_MARKS)
    height = math.ceil(PANORAMA_SIZE[1] * scale)
    return arena, (height * 3, height)


@lru_cache(maxsize=2)
def _swim_panorama(image_size, variant):
    source = asset_loader.load_background_source('backgrounds/whale-swim', variant)
    return pygame.transform.smoothscale(source, image_size) if source is not None else None


def blink_frame(elapsed):
    age = (elapsed - 1120) % 3620
    if age >= 450:
        return 0
    return min(6, math.ceil(min(age / 145, (450 - age) / 200) * 6))


@lru_cache(maxsize=1)
def _swim_frame(panorama, bounds):
    return panorama.subsurface(bounds)


def _swim_crop(size, arena, image_size, elapsed, wake_age, swallow=0.):
    u, v, x, y = swim_mark(elapsed, wake_age)
    if swallow:
        turn = whale_motion.ease(swallow / whale_motion.TURN_END)
        u, v, x, y = (a + (b - a) * turn for a, b in zip((u, v, x, y), SWIM_MARKS[0]))
    # Keep the painted marking under the same reticle as the fin flexes.
    art_w, art_h = PANORAMA_SIZE
    posed_y = whale_motion.landmark_y(u * art_w, v * art_h, whale_motion.cycles(elapsed), wake_age)
    return _crop(size, arena, (u, posed_y / art_h, x, y), image_size)


@lru_cache(maxsize=12)
def _eyelid(sheet, blink):
    w, h = sheet.get_width() // 3, sheet.get_height() // 2
    col, row = (blink - 1) % 3, (blink - 1) // 3
    return sheet.subsurface((col * w, row * h, w, h))


def draw_motion(target, whale, *, room_size=None):
    if whale is None or whale.phase not in ('outside', 'inhaling'):
        return
    now = config.game_ticks()
    elapsed = whale.swim_time(now)
    wake_age = whale.wake_age(now)
    swallowing = whale.phase == 'inhaling'
    progress = whale.swallow_progress(now) if swallowing else 0.
    if isinstance(target, RenderSurface):
        surface = target.surface.subsurface((target.point((0, 0)), target.view_size))
    else:
        surface = target
    size = surface.get_size()
    room_size = tuple(room_size or size)
    variant = asset_loader.image_variant()
    if progress >= whale_motion.TURN_END:
        gape = whale_motion.jaw_open(progress)
        if gape < 1 and _draw_jaws(surface, size, room_size, variant, gape):
            if isinstance(target, RenderSurface):
                target.mark(surface.get_rect(topleft=target.point((0, 0))))
        return
    arena, image_size = _swim_layout(size, room_size)
    panorama = _swim_panorama(image_size, variant)
    if panorama is None:
        return
    crop = _swim_crop(size, arena, image_size, elapsed, wake_age, progress)
    turn = math.sin(math.pi * whale_motion.ease(progress / whale_motion.TURN_END))
    drawn = whale_motion.draw_fins(surface, panorama, crop, whale_motion.cycles(elapsed), wake_age, turn)
    if drawn and isinstance(target, RenderSurface):
        target.mark(drawn.move(target.point((0, 0))))
    if swallowing and progress > .16:
        jaws = jaw_layers(size, room_size, variant)
        if jaws:
            closed = jaws[0]
            alpha = round(255 * whale_motion.ease((progress - .16) / (whale_motion.TURN_END - .16)))
            closed.set_alpha(alpha)
            surface.blit(closed, (0, 0))
            if isinstance(target, RenderSurface):
                target.mark(surface.get_rect(topleft=target.point((0, 0))))
        return
    blink = 0 if turn else blink_frame(elapsed)
    if not blink:
        return
    scale = image_size[0] / PANORAMA_SIZE[0]
    eye = pygame.Rect(*(round(value * scale) for value in EYE_PATCH))
    if eye.colliderect(crop):
        sheet = asset_loader.image_asset(BLINK_ART)
        if sheet is not None:
            lid = _eyelid(sheet, blink)
            eye.move_ip(-crop.x, -crop.y)
            area = surface.blit(asset_loader.scale_surface_cached(lid, eye.size), eye)
            if isinstance(target, RenderSurface):
                target.mark(area.move(target.point((0, 0))))


def _plate_crop(source_size, size, room_size, mark):
    arena = pygame.Rect(0, 0, *room_size).fit((0, 0, *size))
    scale = _camera_scale(source_size, size, arena, mark)
    crop = pygame.Rect(0, 0, max(1, round(size[0] / scale)), max(1, round(size[1] / scale)))
    crop.x = round(mark[0] * source_size[0] - (arena.x + mark[2] * arena.w) / scale)
    crop.y = round(mark[1] * source_size[1] - (arena.y + mark[3] * arena.h) / scale)
    crop.clamp_ip((0, 0, *source_size))
    return crop


@lru_cache(maxsize=8)
def _interior_plate(name, size, room_size, variant, gate=1):
    source = asset_loader.load_background_source(f'backgrounds/whale-{name}', variant)
    if source is None:
        return None
    mark = MOUTH if name.startswith('mouth') else (.5, .5, .5, .5)
    crop = _plate_crop(source.get_size(), size, room_size, mark)
    if name == 'belly' and gate > 1:
        zoom, anchor, tint = ((.91, .29, (172, 229, 255)), (.81, .72, (255, 185, 144)),
                              (.70, .48, (255, 141, 185)))[gate - 2]
        crop = pygame.Rect(crop.x + round(crop.w * (1 - zoom) * anchor),
                           crop.y + round(crop.h * (1 - zoom) * .52),
                           max(1, round(crop.w * zoom)), max(1, round(crop.h * zoom)))
        plate = pygame.transform.smoothscale(source.subsurface(crop), size)
        if gate in (2, 4):
            plate = pygame.transform.flip(plate, True, False)
        plate.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
        return plate
    return pygame.transform.smoothscale(source.subsurface(crop), size)


@lru_cache(maxsize=2)
def jaw_layers(size, room_size, variant):
    closed = _interior_plate('mouth-closed', size, room_size, variant)
    if closed is None:
        return None
    # Trace the lip seam in the closed painting, before viewport cropping.
    seam = ((0, 414), (140, 383), (365, 345), (615, 306), (834, 282), (1045, 274),
            (1174, 278), (1320, 294), (1470, 329), (1600, 367), (1672, 392))
    crop = _plate_crop((1672, 941), size, room_size, MOUTH)
    w, h = size
    lip = [(round((x - crop.x) * w / crop.w), round((y - crop.y) * h / crop.h)) for x, y in seam]
    upper, lower = closed.convert_alpha(), closed.convert_alpha()
    pygame.draw.polygon(upper, (0, 0, 0, 0), [*lip, (lip[-1][0], h), (lip[0][0], h)])
    pygame.draw.polygon(lower, (0, 0, 0, 0), [*lip, (lip[-1][0], 0), (lip[0][0], 0)])
    return closed.copy(), upper.subsurface(upper.get_bounding_rect()), lower.subsurface(lower.get_bounding_rect())


def _draw_jaws(surface, size, room_size, variant, gape):
    jaws = jaw_layers(size, room_size, variant)
    if not jaws:
        return False
    # The lips part over the baleen and throat. Anchor the top and bottom of
    # the frame so the sea surface and foreground reef stay in view.
    alpha = round(255 * (1 - whale_motion.ease((gape - .38) / .62)))
    for jaw, travel, lower in ((jaws[1], .70, False), (jaws[2], .75, True)):
        height = max(1, round(jaw.get_height() * (1 - travel * gape)))
        layer = pygame.transform.smoothscale(jaw, (size[0], height))
        layer.set_alpha(alpha)
        surface.blit(layer, (0, size[1] - height if lower else 0))
    return True


def background(phase, size, variant=None, *, elapsed=0, room_size=None, wake_age=None, swallow=1., gate=1):
    size, room_size = tuple(size), tuple(room_size or size)
    variant = asset_loader.image_variant() if variant is None else variant
    if phase != 'outside' and not (phase == 'inhaling' and swallow < whale_motion.TURN_END):
        name = 'mouth' if phase == 'inhaling' else 'belly'
        return _interior_plate(name, size, room_size, variant, max(1, gate) if name == 'belly' else 1)
    arena, image_size = _swim_layout(size, room_size)
    panorama = _swim_panorama(image_size, variant)
    if panorama is None:
        return None
    crop = _swim_crop(size, arena, image_size, elapsed, wake_age, swallow if phase == 'inhaling' else 0.)
    return _swim_frame(panorama, tuple(crop))


@lru_cache(maxsize=14)
def _rift_eye_frame(sheet, blink):
    w, h = sheet.get_width() // 4, sheet.get_height() // 2
    return sheet.subsurface((blink % 4 * w, blink // 4 * h, w, h))


def draw_rift_eye(surface, rect, openness):
    blink = 6 if not openness else min(5, round((8 - openness) * 6 / 8))
    sheet = asset_loader.image_asset('bosses/ancient_whale/whale-rift-eye.png')
    if sheet is None:
        if openness:
            Draw.ellipse(surface, (136, 27, 43), rect)
            Draw.circle(surface, (29, 8, 20), rect.center, max(1, rect.h // 4))
        else:
            Draw.line(surface, (80, 48, 52), rect.midleft, rect.midright, 2)
        return
    eye = _rift_eye_frame(sheet, blink)
    bounds = rect.inflate(0, round(rect.h * .36))
    if isinstance(surface, RenderSurface):
        surface.blit(eye, bounds.topleft, static=True, logical_size=bounds.size)
    else:
        surface.blit(asset_loader.scale_surface_cached(eye, bounds.size), bounds)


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
        progress = whale.swallow_progress(now)
        strength = whale_motion.jaw_open(progress)
        if not strength:
            return
        x, y = arena_point(MOUTH)
        def point(angle, distance):
            a = angle + distance * .58
            return x + math.cos(a) * w * distance, y + math.sin(a) * h * distance
        for i in range(round(36 * strength)):
            angle = i * 2.4
            d = (i * .127 - progress * progress * 2.4) % 1
            Draw.lines(surface, (87 + i % 47, 160 + i % 36, 174 + i % 39), False,
                       (point(angle, d), point(angle, d + .025 * strength),
                        point(angle, d + .075 * strength)), 1 + (i % 5 == 0))
    else:
        beat = (.5 + .5 * math.sin(now / 420)) ** 3
        for side in (-1, 1):
            for i in range(3):
                edge = w * (.5 + side * (.46 - .025 * math.sin(i * 1.7)))
                height = h * (.27 + i * .24 + .007 * beat)
                draw_glow(surface, (edge, height), max(1, round(w * (.035 + beat * .009))),
                          (232, 104, 67), round(30 + 65 * beat))
