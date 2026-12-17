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
            columns.append((x + content.x, content.y, u, fin, column.subsurface(content)))
        x += span
    return columns


@lru_cache(maxsize=384)
def _scaled_column(column, width, height):
    return pygame.transform.smoothscale(column, (width, height))


def draw_swim(surface, painting, placement, phases, wake_age=None, turn=0., *, blit_flags=0):
    """Paint only the visible parts, even when the whale is larger than the viewport."""
    scale = placement.w / painting.get_width()
    fin_phase, tail_phase = phases
    w, h = surface.get_size()
    strips = []
    for x, y, u, fin, column in _body_columns(painting):
        left = placement.x + round(x * scale)
        right = placement.x + round((x + column.get_width()) * scale)
        if right <= max(0, left) or left >= w:
            continue
        top = placement.y + round(y * scale + placement.h * body_lift(u, tail_phase, wake_age, turn))
        height = max(1, round(column.get_height() * scale))
        flex = 1 + fin * (.17 * math.sin(fin_phase - 1.25 * fin) + .09 * turn)
        posed_h = max(1, round(height * flex))
        if top + posed_h <= 0 or top >= h:
            continue
        strip = _scaled_column(column, right - left, height)
        if posed_h != height:
            strip = pygame.transform.scale(strip, (right - left, posed_h))
        strips.append((strip, (left, top), None, blit_flags))
    if strips:
        drawn = surface.blits(strips)
        return drawn[0].unionall(drawn[1:])
    return None
