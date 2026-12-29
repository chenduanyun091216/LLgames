"""Animate the whale's silhouette separately from the surrounding water."""
import math
from functools import lru_cache

import pygame


WAKE_RELEASES = (950, 1720)
TURN_END = .46


def ease(value):
    t = max(0., min(1., value))
    return t * t * (3 - 2 * t)


def wake_focus(age):
    if age is None:
        return 0.
    return ease(age / 840) * (1 - ease((age - WAKE_RELEASES[1]) / 580))


def jaw_open(progress):
    return ease((progress - TURN_END) / .33)


def suction(progress):
    pull = max(0., min(1., (progress - .48) / .52))
    return pull * pull


def _wake_stroke(age):
    first, second = WAKE_RELEASES
    beats = ((0, 0.), (first - 310, -.70), (first, 1.), (first + 250, .03),
             (second - 225, -.62), (second, .93), (second + 440, 0.))
    for (start, a), (end, b) in zip(beats, beats[1:]):
        if start <= age < end:
            return a + (b - a) * ease((age - start) / (end - start))
    return 0.


def cycles(elapsed):
    return math.tau * (elapsed % 2530) / 2530, math.tau * (elapsed % 2980) / 2980


def body_lift(u, tail_phase, wake_age, turn):
    reach = ease((u - .48) / .52)
    stroke = .092 * math.sin(tail_phase - 1.5 * reach)
    if wake_age is not None:
        beat = _wake_stroke(wake_age + (1 - reach) * 155)
        stroke = stroke * (1 - .65 * abs(beat)) + .15 * beat
    return reach * (stroke - .08 * turn) + .09 * turn * ease((.48 - u) / .48)


@lru_cache(maxsize=4)
def _body_columns(painting):
    width, height = painting.get_size()
    columns = []
    step = max(1, round(width / 128))
    # The pectoral fin flexes relative to the torso. Narrow bands along this
    # silhouette keep its painted edge continuous during a close camera pass.
    fin_step = max(1, round(width / 640))
    x = 0
    while x < width:
        span = fin_step if .31 * width <= x <= .69 * width else step
        column = painting.subsurface((x, 0, min(span, width - x), height))
        content = column.get_bounding_rect(min_alpha=4)
        if content:
            u = (x + content.centerx) / width
            fin = ease((u - .32) / .27) * (1 - ease((u - .61) / .07))
            columns.append((x + content.x, content.y, content.w, content.h, u, fin, column.subsurface(content)))
        x += span
    return tuple(columns)


@lru_cache(maxsize=4)
def _scaled_painting(painting, width, height):
    bounds = painting.get_bounding_rect(min_alpha=4)
    if not bounds:
        return None, 0, 0, 1.0, 1.0
    crop = painting.subsurface(bounds)
    sx = width / painting.get_width()
    sy = height / painting.get_height()
    tw = max(1, round(bounds.w * sx))
    th = max(1, round(bounds.h * sy))
    return pygame.transform.smoothscale(crop, (tw, th)), round(bounds.x * sx), round(bounds.y * sy), sx, sy


_LAST_SWIM_SIZE = None


def draw_swim(surface, painting, placement, phases, wake_age=None, turn=0., *, blit_flags=0):
    """Paint only the visible parts, even when the whale is larger than the viewport."""
    global _LAST_SWIM_SIZE
    pw, ph = painting.get_size()
    scale = placement.w / pw
    scaled_w = max(1, placement.w)
    scaled_h = max(1, round(ph * scale))
    fin_phase, tail_phase = phases
    w, h = surface.get_size()
    size_key = (id(painting), scaled_w, scaled_h)
    steady = size_key == _LAST_SWIM_SIZE
    _LAST_SWIM_SIZE = size_key
    strips = []

    if steady:
        scaled, off_x, off_y, _, _ = _scaled_painting(painting, scaled_w, scaled_h)
        if scaled is None:
            return None
        sw, sh = scaled.get_size()
        run = None
        for x, y, cw, ch, u, fin, _col in _body_columns(painting):
            src_left = round(x * scale) - off_x
            src_right = min(sw, round((x + cw) * scale) - off_x)
            left = placement.x + off_x + src_left
            right = placement.x + off_x + src_right
            if right <= max(0, left) or left >= w or src_right <= src_left or src_left < 0:
                continue
            top = placement.y + round(y * scale + placement.h * body_lift(u, tail_phase, wake_age, turn))
            src_top = min(sh - 1, max(0, round(y * scale) - off_y))
            src_h = max(1, min(sh - src_top, round(ch * scale)))
            flex = 1 + fin * (.17 * math.sin(fin_phase - 1.25 * fin) + .09 * turn)
            posed_h = max(1, round(src_h * flex))
            if top + posed_h <= 0 or top >= h:
                continue
            if (run is not None and run[1] == src_left and run[2] == top
                    and run[3] == src_top and run[4] == src_h and run[5] == posed_h):
                run[1] = src_right
            else:
                if run is not None:
                    rl, rr, rtop, rstop, rsh, rph = run
                    dx = placement.x + off_x + rl
                    if rph == rsh:
                        strips.append((scaled, (dx, rtop), (rl, rstop, rr - rl, rsh), blit_flags))
                    else:
                        sub = scaled.subsurface((rl, rstop, rr - rl, rsh))
                        strips.append((pygame.transform.scale(sub, (rr - rl, rph)), (dx, rtop), None, blit_flags))
                run = [src_left, src_right, top, src_top, src_h, posed_h]
        if run is not None:
            rl, rr, rtop, rstop, rsh, rph = run
            dx = placement.x + off_x + rl
            if rph == rsh:
                strips.append((scaled, (dx, rtop), (rl, rstop, rr - rl, rsh), blit_flags))
            else:
                sub = scaled.subsurface((rl, rstop, rr - rl, rsh))
                strips.append((pygame.transform.scale(sub, (rr - rl, rph)), (dx, rtop), None, blit_flags))
    else:
        # During transient zoom frames, merge consecutive visible columns that share the same
        # vertical shift & posed height and scale directly in a single pass without thrashing caches.
        run = None
        for x, y, cw, ch, u, fin, col in _body_columns(painting):
            left = placement.x + round(x * scale)
            right = placement.x + round((x + cw) * scale)
            if right <= max(0, left) or left >= w:
                continue
            top = placement.y + round(y * scale + placement.h * body_lift(u, tail_phase, wake_age, turn))
            height = max(1, round(ch * scale))
            flex = 1 + fin * (.17 * math.sin(fin_phase - 1.25 * fin) + .09 * turn)
            posed_h = max(1, round(height * flex))
            if top + posed_h <= 0 or top >= h:
                continue
            if (run is not None and run[1] == x and run[2] == y and run[3] == ch
                    and run[5] == top and run[6] == posed_h and run[7] == left):
                run[1] = x + cw
                run[8] = right
            else:
                if run is not None:
                    rx0, rx1, ry0, rch, _col, rtop, rph, rleft, rright = run
                    src = painting.subsurface((rx0, ry0, rx1 - rx0, rch))
                    strip = pygame.transform.smoothscale(src, (rright - rleft, rph))
                    strips.append((strip, (rleft, rtop), None, blit_flags))
                run = [x, x + cw, y, ch, col, top, posed_h, left, right]
        if run is not None:
            rx0, rx1, ry0, rch, _col, rtop, rph, rleft, rright = run
            src = painting.subsurface((rx0, ry0, rx1 - rx0, rch))
            strip = pygame.transform.smoothscale(src, (rright - rleft, rph))
            strips.append((strip, (rleft, rtop), None, blit_flags))
    if strips:
        drawn = surface.blits(strips)
        return drawn[0].unionall(drawn[1:])
    return None
