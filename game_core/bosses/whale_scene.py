"""Camera framing and effects for the campaign whale. Positions match the painted plates."""
import math
import sys
from functools import lru_cache

import pygame

from .. import asset_loader, config
from ..background import load_panorama
from ..render import Draw, RenderSurface
from ..skill_art import draw_sprite, skill_image
from ..visuals import draw_glow
from . import whale_motion


# Each landmark ties the full-body painting to the whale's position in the arena.
SWIM_MARKS = ((.245, .454, .45, .52), (.48, .59, .57, .52), (.84, .372, .59, .37))
MOUTH = (.625, .30, .5, .32)
OVERVIEW_CENTER_Y = .40
CAMERA_PERIOD_MS = 11000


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


def _wide_amount(elapsed, swallow):
    t = elapsed % CAMERA_PERIOD_MS
    approach = whale_motion.ease((t - 1600) / 1850)
    retreat = whale_motion.ease((t - 7600) / 2000)
    return (1 - approach + retreat) * (1 - whale_motion.ease(swallow / .36))


def actor_scale(whale, now):
    if whale is None or whale.phase not in ('outside', 'inhaling'):
        return 1.
    swallow = whale.swallow_progress(now) if whale.swallowing else 0.
    return 1 - .24 * _wide_amount(whale.swim_time(now), swallow)


def _camera_scale(source_size, size, arena, mark):
    """Cover all four viewport edges while pinning this landmark to its room coordinate."""
    u, v, x, y = mark
    anchor_x, anchor_y = arena.x + x * arena.w, arena.y + y * arena.h
    sw, sh = source_size
    return max(anchor_x / (u * sw), (size[0] - anchor_x) / ((1 - u) * sw),
               anchor_y / (v * sh), (size[1] - anchor_y) / ((1 - v) * sh))


def _swim_placement(size, room_size, painting_size, elapsed, phases, wake_age, swallow, turn):
    arena = pygame.Rect(0, 0, *room_size).fit((0, 0, *size))
    u, v, x, y = swim_mark(elapsed, wake_age)
    if swallow:
        head = whale_motion.ease(swallow / whale_motion.TURN_END)
        u, v, x, y = (a + (b - a) * head for a, b in zip((u, v, x, y), SWIM_MARKS[0]))
    w, h = size
    aspect = painting_size[1] / painting_size[0]
    wide = _wide_amount(elapsed, swallow)
    wide_web_controls = w >= h and sys.platform in ('emscripten', 'wasi')
    far_span = .60 if wide_web_controls else .75 if w >= h else .79
    far_width = min(w * far_span, h * 1.9)
    close_width = max(w * 2.05, h * 2.55)
    far_sway = -w * (.018 if wide_web_controls else .036) * math.sin(math.tau * elapsed / CAMERA_PERIOD_MS)
    far_bob = h * .015 * math.sin(math.tau * elapsed / 6300)
    far_left = (w - far_width) / 2 + far_sway
    far_top = h * OVERVIEW_CENTER_Y - far_width * aspect / 2 + far_bob
    posed_v = v + whale_motion.body_lift(u, phases[1], wake_age, turn)
    close_left = arena.x + x * arena.w - u * close_width
    close_top = arena.y + y * arena.h - posed_v * close_width * aspect
    width = max(1, round(close_width + (far_width - close_width) * wide))
    return pygame.Rect(round(close_left + (far_left - close_left) * wide),
                       round(close_top + (far_top - close_top) * wide), width, max(1, round(width * aspect)))


def draw_motion(target, whale, *, room_size=None, blank_layer=False):
    if whale is None or whale.phase not in ('outside', 'inhaling'):
        return
    now = config.game_ticks()
    elapsed = whale.swim_time(now)
    wake_age = whale.wake_age(now)
    progress = whale.swallow_progress(now) if whale.swallowing else 0.
    if isinstance(target, RenderSurface):
        surface = target.surface.subsurface((target.point((0, 0)), target.view_size))
    else:
        surface = target
    size = surface.get_size()
    room_size = tuple(room_size or size)
    variant = asset_loader.image_variant()
    drawn = None
    if progress >= whale_motion.TURN_END:
        gape = whale_motion.jaw_open(progress)
        if gape < 1 and _draw_jaws(surface, size, room_size, variant, gape):
            drawn = surface.get_rect()
    else:
        painting = asset_loader.image_asset('ui/leviathan.png')
        if painting is not None:
            phases = whale_motion.cycles(elapsed)
            turn = math.sin(math.pi * whale_motion.ease(progress / whale_motion.TURN_END))
            placement = _swim_placement(size, room_size, painting.get_size(), elapsed, phases, wake_age, progress, turn)
            # On a clear foreground the columns can copy RGBA without blending with water.
            flags = pygame.BLEND_RGBA_MAX if blank_layer else 0
            drawn = whale_motion.draw_swim(surface, painting, placement, phases, wake_age, turn, blit_flags=flags)
        if progress > .16:
            jaws = jaw_layers(size, room_size, variant)
            if jaws:
                closed = jaws[0]
                closed.set_alpha(round(255 * whale_motion.ease((progress - .16) / (whale_motion.TURN_END - .16))))
                drawn = surface.blit(closed, (0, 0))
    if drawn and isinstance(target, RenderSurface):
        target.mark(drawn.move(target.point((0, 0))))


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


def background(phase, size, variant=None, *, room_size=None, swallow=1., gate=1):
    size, room_size = tuple(size), tuple(room_size or size)
    variant = asset_loader.image_variant() if variant is None else variant
    if phase in ('intro', 'outside') or (phase == 'inhaling' and swallow < whale_motion.TURN_END):
        return load_panorama(12, size, variant)
    name = 'mouth' if phase == 'inhaling' else 'belly'
    return _interior_plate(name, size, room_size, variant, max(1, gate) if name == 'belly' else 1)


@lru_cache(maxsize=2)
def _inward_currents(image):
    return pygame.transform.flip(image, False, True)


def draw_suction_currents(surface, mouth, strength, *, travel=0.):
    image = skill_image('whale-suction-flow')
    if image is None:
        return False
    width, height = surface.get_size()
    # Gently pull the backing current sheet inward and narrow it toward the throat.
    zoom = 1.08 - .36 * travel
    span, reach = round(width * zoom), round(height * .82 * (1 - .28 * travel))
    x, y = mouth
    draw_sprite(surface, _inward_currents(image), (x, y + reach * (.42 - .26 * travel)), (span, reach),
                opacity=round(168 * strength))
    return True


def _draw_suction_bubble(surface, center, radius, alpha):
    if radius < 1.5 or alpha <= 0:
        return
    r = round(radius)
    cx, cy = center
    Draw.circle(surface, (118, 224, 242, round(alpha * .26)), (cx, cy), r)
    Draw.circle(surface, (195, 248, 255, round(alpha * .82)), (cx, cy), r, 1)
    if r >= 4:
        hx, hy = cx - r * .33, cy - r * .33
        Draw.circle(surface, (242, 254, 255, round(alpha * .92)), (hx, hy), max(1, round(r * .28)))


def _draw_inward_vortex(surface, mouth, w, h, progress, strength, now):
    mx, my = mouth
    max_r = math.hypot(w, h) * .62
    reduced = config.reduced_effects

    # Pulsing mouth funnel glow and contracting rings rushing into the throat.
    draw_glow(surface, mouth, max(12, round(w * (.11 + .05 * strength))),
              (86, 224, 246), round(140 * strength))
    draw_glow(surface, mouth, max(8, round(w * (.055 + .02 * strength))),
              (205, 250, 255), round(155 * strength))
    ring_count = 3 if reduced else 5
    for i in range(ring_count):
        phase = (now / 620 + progress * 1.4 + i / ring_count) % 1.0
        dist = (1.0 - phase) ** 1.35
        rx = max(4, round(w * (.04 + .46 * dist)))
        ry = max(3, round(rx * .42))
        alpha = round(145 * strength * math.sin(phase * math.pi))
        if alpha > 2:
            rect = (round(mx - rx), round(my - ry), rx * 2, ry * 2)
            Draw.ellipse(surface, (132, 232, 250, alpha), rect, 2 if dist > .2 else 1)

    # Spiraling curved water current ribbons accelerating toward the mouth.
    def swirl_point(base_angle, dist):
        spiral = base_angle + (dist ** 1.08) * (.85 if int(base_angle * 10) % 2 == 0 else -.72)
        return mx + math.cos(spiral) * w * dist * .86, my + math.sin(spiral) * h * dist * .95

    stream_count = 12 if reduced else 26
    for i in range(stream_count):
        lane = i / stream_count
        # Concentrate currents below and around the whale's open jaw.
        base_angle = math.radians(-20 + 220 * lane) + .18 * math.sin(i * 3.7)
        speed = 1.0 + (i % 4) * .24
        head = (i * .137 - progress * 2.2 * speed - now / (920 / speed)) % 1.0
        head_d = max(.02, head ** 1.12)
        tail_d = min(1.05, head_d + (.085 + .115 * head_d) * strength)
        if tail_d <= head_d + .01:
            continue
        fade = math.sin(min(1.0, head) * math.pi) ** .65
        alpha = round((125 + (i % 3) * 32) * strength * fade)
        if alpha <= 4:
            continue
        pts = [swirl_point(base_angle, head_d + (tail_d - head_d) * t / 4) for t in range(5)]
        outer_color = (72 + i % 34, 194 + i % 36, 224 + i % 26, round(alpha * .45))
        core_color = (188 + i % 42, 244 + i % 11, 255, alpha)
        Draw.lines(surface, outer_color, False, pts, 3 if (i % 3 == 0 and not reduced) else 2)
        if not reduced:
            Draw.lines(surface, core_color, False, pts[:4], 1)

    # Inward-rushing translucent bubbles spiraling and shrinking into the throat.
    bubble_count = 14 if reduced else 34
    for i in range(bubble_count):
        seed = i * 2.39996
        base_angle = math.radians(-12 + 204 * ((i * .618034) % 1.0))
        speed = .85 + (i % 5) * .17
        phase = (i * .193 - progress * 2.5 * speed - now / (1100 / speed)) % 1.0
        d = max(.015, phase ** 1.18)
        angle = base_angle + (d ** 1.15) * (.68 if i % 2 == 0 else -.68)
        bx = mx + math.cos(angle) * w * d * .82 + math.sin(now / 160 + seed) * 6 * d
        by = my + math.sin(angle) * h * d * .92
        radius = (2.5 + (i % 5) * 1.9) * (.32 + .92 * d) * strength
        alpha = round(215 * strength * min(1.0, phase * 4.5, (1.0 - phase) * 5.0))
        _draw_suction_bubble(surface, (bx, by), radius, alpha)

    # Fine spray droplets accelerating straight into the opening.
    if not reduced:
        for i in range(22):
            base_angle = math.radians(-8 + 196 * ((i * .381966) % 1.0))
            phase = (i * .271 - progress * 3.1 - now / 640) % 1.0
            d = max(.02, phase ** 1.25)
            p1 = (mx + math.cos(base_angle) * max_r * d * .78,
                  my + math.sin(base_angle) * max_r * d * .78)
            p2 = (mx + math.cos(base_angle) * max_r * (d + .035) * .78,
                  my + math.sin(base_angle) * max_r * (d + .035) * .78)
            alpha = round(165 * strength * min(1.0, phase * 5.0, (1.0 - phase) * 4.0))
            if alpha > 4:
                Draw.line(surface, (214, 250, 255, alpha), p1, p2, 1)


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
        mouth = arena_point(MOUTH)
        travel = whale_motion.suction(progress)
        draw_suction_currents(surface, mouth, strength, travel=travel)
        _draw_inward_vortex(surface, mouth, w, h, progress, strength, now)
    else:
        beat = (.5 + .5 * math.sin(now / 420)) ** 3
        for side in (-1, 1):
            for i in range(3):
                edge = w * (.5 + side * (.46 - .025 * math.sin(i * 1.7)))
                height = h * (.27 + i * .24 + .007 * beat)
                draw_glow(surface, (edge, height), max(1, round(w * (.035 + beat * .009))),
                          (232, 104, 67), round(30 + 65 * beat))
