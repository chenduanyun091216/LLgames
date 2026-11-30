"""Bend the painted fins in place. All rig measurements are in panorama pixels."""
import math
from functools import lru_cache

import pygame


WAKE_RELEASES = (950, 1720)
TURN_END = .46
# x, upper contour, lower contour, pinned water/skin above and below the limb.
# Where the two limbs overlap in x their pinned intervals are disjoint.
PECTORAL = (
    (660, 235, 327, 173, 404), (780, 226, 403, 164, 478),
    (950, 257, 477, 175, 562), (1120, 320, 523, 225, 619),
    (1290, 391, 551, 307, 645), (1430, 454, 566, 382, 640),
    (1530, 495, 558, 396, 630), (1598, 523, 533, 409, 625),
    (1690, 524, 532, 411, 611),
)
FLUKES = (
    (1240, 25, 290, 0, 302), (1400, 104, 296, 0, 347),
    (1560, 175, 305, 64, 386), (1680, 186, 305, 68, 399),
    (1800, 114, 370, 20, 473), (1940, 46, 438, 0, 546),
    (2070, 17, 469, 0, 545), (2172, 12, 480, 0, 515),
)
HEAD = ((0, 121, 397, 0, 504), (240, 84, 397, 0, 542),
        (415, 85, 366, 0, 486), (660, 130, 339, 38, 437))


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


def _section(rig, x):
    for left, right in zip(rig, rig[1:]):
        if left[0] <= x <= right[0]:
            f = (x - left[0]) / (right[0] - left[0])
            top, bottom, outer_top, outer_bottom = (
                a + (b - a) * f for a, b in zip(left[1:], right[1:]))
            if rig is PECTORAL:
                reach = min(1., (x - rig[0][0]) / (1598 - rig[0][0]))
                weight = reach ** 1.35 * (1 - ease((x - 1598) / 92))
            elif rig is FLUKES:
                reach = (x - rig[0][0]) / (rig[-1][0] - rig[0][0])
                weight = reach ** 1.28
            else:
                reach = 1 - x / rig[-1][0]
                weight = ease(reach)
            return (outer_top, top, bottom, outer_bottom), weight, reach
    return None


def _offsets(rig, section, phase, wake_age, turn=0.):
    (lo, top, bottom, hi), weight, reach = section
    # Propagate the stroke from its joint; the trailing edge turns later.
    if rig is PECTORAL:
        upper = 69 * math.sin(phase - .95 * reach) + 55 * turn
        lower = 79 * math.sin(phase - 1.13 * reach) + 65 * turn
    elif rig is FLUKES:
        upper = 60 * math.sin(phase - 1.28 * reach) - 74 * turn
        lower = 73 * math.sin(phase - 1.52 * reach) - 90 * turn
        if wake_age is not None:
            beat = _wake_stroke(wake_age + (1 - reach) * 155)
            upper = upper * (1 - .65 * abs(beat)) + 91 * beat
            lower = lower * (1 - .65 * abs(beat)) + 106 * beat
    else:
        upper, lower = 60 * turn, 83 * turn
    # Keep a strip of the original sea between the flukes and the reef.
    upper = min(.86 * (hi - top), max(-.86 * (top - lo), upper * weight))
    lower *= weight
    # Both sides meet at the pointed tip of the pectoral fin.
    twist = min(1., (bottom - top) / 45)
    lower = upper + twist * (lower - upper)
    # A hard turn can fold the very tip onto itself. Keep both tapered edges
    # ordered and inside the pinned band even at maximum deflection.
    lower = min(.86 * (hi - bottom), max(upper - .75 * (bottom - top), lower))
    return upper, lower


def cycles(elapsed):
    return math.tau * (elapsed % 2530) / 2530, math.tau * (elapsed % 2980) / 2980


def landmark_y(x, y, phases, wake_age):
    for rig, phase in zip((PECTORAL, FLUKES), phases):
        section = _section(rig, x)
        if section is None:
            continue
        knots = section[0]
        if knots[0] < y < knots[-1]:
            offsets = (0., *_offsets(rig, section, phase, wake_age), 0.)
            for a, b, da, db in zip(knots, knots[1:], offsets, offsets[1:]):
                if y <= b:
                    return y + da + (db - da) * (y - a) / (b - a)
    return y


@lru_cache(maxsize=8)
def _columns(rig, scale):
    # Narrow columns preserve the tapered silhouette. Interpolate in native output
    # pixels so the unmoving edges use exactly the pixels of the underlying plate.
    start, end = round(rig[0][0] * scale), round(rig[-1][0] * scale)
    step = max(2, round(8 * scale))
    columns = []
    for x in range(start, end, step):
        width = min(step, end - x)
        section = _section(rig, min(rig[-1][0], max(rig[0][0], (x + width / 2) / scale)))
        knots = tuple(round(y * scale) for y in section[0])
        columns.append((x, width, section, knots))
    return columns


def draw_fins(surface, panorama, crop, phases, wake_age, turn=0.):
    scale = panorama.get_width() / 2172
    drawn = None
    parts = ((PECTORAL, phases[0]), (FLUKES, phases[1]))
    if turn:
        parts += ((HEAD, 0.),)
    for rig, phase in parts:
        if crop.right <= rig[0][0] * scale or crop.left >= rig[-1][0] * scale:
            continue
        strips = []
        for x, width, section, knots in _columns(rig, scale):
            if x + width <= crop.left or x >= crop.right or knots[-1] <= crop.top or knots[0] >= crop.bottom:
                continue
            upper, lower = _offsets(rig, section, phase, wake_age, turn)
            upper, lower = round(upper * scale), round(lower * scale)
            if not (upper or lower):
                continue
            posed = (knots[0], knots[1] + upper, knots[2] + lower, knots[3])
            for y, bottom, dest_y, dest_bottom in zip(knots, knots[1:], posed, posed[1:]):
                h, dh = bottom - y, dest_bottom - dest_y
                if dest_bottom <= crop.top or dest_y >= crop.bottom or min(h, dh) <= 0:
                    continue
                dest = (x - crop.x, dest_y - crop.y)
                area = (x, y, width, h)
                if h == dh:
                    strips.append((panorama, dest, area))
                else:
                    strip = pygame.transform.scale(panorama.subsurface(area), (width, dh))
                    strips.append((strip, dest))
        if strips:
            box = surface.blits(strips, True)
            bounds = box[0].unionall(box)
            drawn = bounds if drawn is None else drawn.union(bounds)
    return drawn
