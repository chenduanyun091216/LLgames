"""Translucent battle cues and effects for ocean minions."""
from functools import lru_cache
import math

import pygame

from .render import Draw, RenderSurface, blit_effect, effect_layer
from .skill_art import skill_sprite, skill_strip
from .visuals import draw_electric_arc


def _bounds(start, end, margin):
    left = math.floor(min(start[0], end[0])) - margin
    top = math.floor(min(start[1], end[1])) - margin
    right = math.ceil(max(start[0], end[0])) + margin + 1
    bottom = math.ceil(max(start[1], end[1])) + margin + 1
    return pygame.Rect(left, top, right - left, bottom - top)


def _highlight(color, alpha):
    return (*(round(channel + (255 - channel) * .72) for channel in color), alpha)


@lru_cache(maxsize=8)
def _charge_band(delta, width, color):
    """Cache the long static part of a route. Only its markers animate."""
    bounds = _bounds((0, 0), delta, width + 3)
    layer = pygame.Surface(bounds.size, pygame.SRCALPHA)
    start = -pygame.Vector2(bounds.topleft)
    end = start + delta
    normal = (end - start).normalize().rotate(90)
    for spread, alpha in ((1, 20), (.82, 39), (.58, 62)):
        fringe = normal * (width * spread)
        near, far = start.lerp(end, .14), start.lerp(end, .83)
        Draw.polygon(layer, (*color, alpha),
                     (start, near + fringe, far + fringe * .75, end,
                      far - fringe * .75, near - fringe))
    for side in (-1, 1):
        rail = normal * width * side
        Draw.lines(layer, (*color, 91), False,
                   (start.lerp(end, .035), start.lerp(end, .14) + rail * .82,
                    start.lerp(end, .83) + rail * .61, start.lerp(end, .97)))
    return layer, bounds.topleft


def _draw_chevron(surface, position, forward, color, opacity):
    radius = 12
    center = pygame.Vector2(radius, radius)
    normal = forward.rotate(90)
    points = (center - forward * 4 + normal * 6, center + forward * 4,
              center - forward * 4 - normal * 6)
    layer = effect_layer(surface, (2 * radius + 1, 2 * radius + 1))
    Draw.lines(layer, (*color, opacity // 3), False, points, 6)
    Draw.lines(layer, _highlight(color, opacity), False, points, 2)
    blit_effect(surface, layer, (position[0] - radius, position[1] - radius))


def _draw_destination(surface, position, width, color, progress):
    radius = round(max(11, width * .86))
    diameter = 2 * (radius + round(5 * (1 - progress)))
    if skill_sprite(surface, 'dash-destination', position, (diameter, diameter),
                    opacity=round(150 + 100 * progress)):
        x, y = position
        Draw.polygon(surface, _highlight(color, 190), ((x - 3, y), (x, y - 3), (x + 3, y), (x, y + 3)))
        return
    pad = max(18, width + 8)
    center = pygame.Vector2(pad, pad)
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    box = (pad - radius, pad - radius, radius * 2 + 1, radius * 2 + 1)
    Draw.circle(layer, (*color, 34), center, radius)
    Draw.arc(layer, (*color, 156), box, .35, 2.50, 2)
    Draw.arc(layer, (*color, 156), box, 3.49, 5.65, 2)
    pulse = radius + round(5 * (1 - progress))
    Draw.circle(layer, (*color, 75 + round(68 * progress)), center, pulse, 1)
    Draw.polygon(layer, _highlight(color, 125 + round(progress * 99)),
                 ((pad - 3, pad), (pad, pad - 3), (pad + 3, pad), (pad, pad + 3)))
    blit_effect(surface, layer, (position[0] - pad, position[1] - pad))


def draw_charge_path(surface, start, end, actor_width, color, progress):
    delta = round(end[0] - start[0]), round(end[1] - start[1])
    distance = math.hypot(*delta)
    width = min(18, max(10, round(actor_width * .19)))
    if distance > 5 and not skill_strip(surface, 'dash-trail', end, start, width * 2.2,
                                        vertical=True, opacity=round(145 + 100 * progress)):
        band, (x, y) = _charge_band(delta, width, color)
        anchor = start[0] + x, start[1] + y
        if isinstance(surface, RenderSurface):
            surface.blit(band, anchor, static=True)
        else:
            surface.blit(band, anchor)
        origin = pygame.Vector2(start)
        vector = pygame.Vector2(delta)
        forward = vector / distance
        count = min(4, max(1, int(distance / 54)))
        for index in range(count):
            phase = ((index + .25) / count + progress * .48) % 1
            opacity = round((135 + progress * 105) * min(1, phase * 6, (1 - phase) * 6))
            _draw_chevron(surface, origin + vector * (.08 + .84 * phase), forward, color, opacity)
    _draw_destination(surface, end, width, color, progress)


def draw_muzzle_cue(surface, origin, aim, spread, color, progress):
    """A small open arc indicates launch direction and width at the mouth."""
    radius = 24 + 8 * progress
    half_angle = math.radians(25 + min(42, spread) * .75)
    heading = math.radians(aim)
    focal = (origin[0] + math.sin(heading) * radius / 2, origin[1] + math.cos(heading) * radius / 2)
    size = (2 * radius * math.sin(half_angle), radius)
    if skill_sprite(surface, 'cast-charge', focal, size, angle=round(aim), opacity=round(135 + 106 * progress)):
        return
    pad = 38
    center = pygame.Vector2(pad, pad)
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    angles = (heading + half_angle * (i / 4 - 1) for i in range(9))
    points = [center + radius * pygame.Vector2(math.sin(rad), math.cos(rad)) for rad in angles]
    Draw.lines(layer, (*color, 75), False, points, 5)
    Draw.lines(layer, _highlight(color, round(135 + progress * 102)), False, points, 1)
    for point in (points[0], points[-1]):
        Draw.circle(layer, (*color, round(130 + progress * 104)), point, 2)
    blit_effect(surface, layer, (origin[0] - pad, origin[1] - pad))


def draw_cast_flash(surface, origin, aim, color, progress):
    if not 0 <= progress < 1:
        return
    pad = 35
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    angle = math.radians(aim)
    forward = pygame.Vector2(math.sin(angle), math.cos(angle))
    center = pygame.Vector2(pad, pad) + forward * 8
    opacity = round(220 * (1 - progress) ** 2)
    radius = round(6 + 14 * progress)
    Draw.circle(layer, (*color, opacity // 4), center, radius + 3)
    Draw.circle(layer, _highlight(color, opacity), center, radius, 2)
    for offset in (-50, -23, 0, 23, 50):
        tip = center + forward.rotate(offset) * (radius + 5)
        Draw.circle(layer, _highlight(color, opacity), tip, 2 if offset == 0 else 1)
    blit_effect(surface, layer, (origin[0] - pad, origin[1] - pad))


def draw_minion_ring(surface, center, radius, width, color, phase, opacity=255, *, electric=False):
    pad = radius + 7
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    local = pygame.Vector2(pad, pad)
    Draw.circle(layer, (*color, opacity // 6), local, radius + 3, width + 6)
    Draw.circle(layer, (*color, opacity * 2 // 3), local, radius, width)
    seam = radius - width // 2
    arc = (pad - seam, pad - seam, 2 * seam + 1, 2 * seam + 1)
    Draw.circle(layer, _highlight(color, opacity * 3 // 4), local, seam, 1)
    for i in range(6):
        angle = (phase + i * math.tau / 6) % math.tau
        Draw.arc(layer, _highlight(color, opacity), arc, angle, angle + .37, 2)
        direction = pygame.Vector2(math.cos(angle), -math.sin(angle))
        if electric:
            tangent = direction.rotate(90)
            Draw.lines(layer, _highlight(color, opacity), False,
                       (local + direction * (radius - 3), local + direction * (radius + 2) + tangent * 2,
                        local + direction * (radius + 5)), 1)
        else:
            chip = local + direction * seam
            Draw.circle(layer, _highlight(color, opacity), chip, 2)
    blit_effect(surface, layer, (center[0] - pad, center[1] - pad))


def draw_minion_burst(surface, center, radius, color, progress, *, sparks=8):
    """An expanding pressure ring and debris confined to the attack's visible footprint."""
    pad = radius + 4
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    local = pygame.Vector2(pad, pad)
    opacity = round(235 * max(0, 1 - progress) ** 1.5)
    ring = round(radius * (.58 + .42 * min(1, progress * 3)))
    Draw.circle(layer, (*color, opacity // 6), local, ring)
    Draw.circle(layer, (*color, opacity // 2), local, radius, 2)
    Draw.circle(layer, (*color, opacity // 2), local, ring, 5)
    Draw.circle(layer, _highlight(color, opacity), local, ring - 2, 1)
    for i in range(sparks):
        angle = i * math.tau / sparks + .24
        direction = pygame.Vector2(math.cos(angle), math.sin(angle))
        position = local + direction * ring * (.76 + .17 * (i % 2))
        Draw.line(layer, _highlight(color, opacity), position - direction * 5, position, 2)
    blit_effect(surface, layer, (center[0] - pad, center[1] - pad))


def draw_minion_wake(surface, tail, head, color, width, *, accent=None, phase=0):
    """Taper a moving attack's wake toward where it came from."""
    direction = pygame.Vector2(head) - tail
    if direction.length_squared() < 4:
        return
    forward = direction.normalize()
    normal = forward.rotate(90)
    bounds = _bounds(tail, head, math.ceil(width) + (5 if accent else 2))
    layer = effect_layer(surface, bounds.size)
    back = pygame.Vector2(tail) - bounds.topleft
    front = pygame.Vector2(head) - bounds.topleft
    wake_colors = ((1, 0, (*color, 45)), (.64, .16, (*color, 86)), (.28, .33, (*color, 153)))
    if accent == 'ember':
        wake_colors = ((1, 0, (255, 69, 38, 74)), (.64, .14, (255, 121, 44, 154)),
                       (.28, .37, (255, 199, 91, 221)))
    for spread, offset, ink in wake_colors:
        wing = normal * width * spread
        Draw.polygon(layer, ink,
                     (back.lerp(front, offset), back.lerp(front, .52) + wing,
                      front + wing * .55, front - wing * .55, back.lerp(front, .52) - wing))
    if accent not in ('ink', 'ember'):
        for side in (-1, 1):
            glint = normal * width * side
            Draw.lines(layer, _highlight(color, 158), False,
                       (back.lerp(front, .24) + glint * .37, back.lerp(front, .49) + glint * .77,
                        back.lerp(front, .75) + glint * .71))
    if accent:
        for index in range(4):
            drift = (phase + index / 4) % 1
            offset = normal * width * (1 if index % 2 else -1)
            point = back.lerp(front, .12 + drift * .59) + offset * (.38 + .62 * drift)
            alpha = round(235 * math.sin(math.pi * drift))
            if accent == 'foam':
                radius = 2 + index % 3
                Draw.circle(layer, (*color, alpha // 3), point, radius)
                Draw.circle(layer, _highlight(color, alpha), point, radius, 1)
            elif accent == 'ink':
                Draw.circle(layer, (*color, alpha * 2 // 3), point, 2 + index % 3)
                Draw.circle(layer, _highlight(color, alpha), point - forward, 1)
            elif accent == 'ember':
                Draw.line(layer, (255, 102, 44, alpha * 2 // 3), point - forward * 4, point, 3)
                Draw.line(layer, (255, 227, 144, alpha), point - forward * 2, point, 1)
            else:
                Draw.polygon(layer, _highlight(color, alpha),
                             (point + forward * 3, point + normal,
                              point - forward * 2, point - normal))
    blit_effect(surface, layer, bounds.topleft)


def draw_minion_arc(surface, start, end, color, now, seed=0, *, opacity=215):
    if math.dist(start, end) < 3:
        return
    bounds = _bounds(start, end, 18)
    layer = effect_layer(surface, bounds.size)
    origin = pygame.Vector2(bounds.topleft)
    draw_electric_arc(layer, pygame.Vector2(start) - origin, pygame.Vector2(end) - origin,
                      color, opacity, now, seed)
    blit_effect(surface, layer, bounds.topleft)


def draw_leak_warning(surface, left, right, bottom, now):
    width = right - left
    layer = effect_layer(surface, (width, 14))
    color = (255, 113, 82)
    opacity = round(197 + 30 * math.sin(now / 115))
    Draw.ellipse(layer, (*color, 84), (0, 5, width, 9))
    Draw.ellipse(layer, (*color, opacity), (2, 8, width - 4, 5))
    for x in (width * .29, width * .71):
        Draw.lines(layer, _highlight(color, opacity), False, ((x - 4, 4), (x, 8), (x + 4, 4)), 2)
    blit_effect(surface, layer, (left, bottom - 12))


def draw_minion_aura(surface, center, radius, color, progress, segments):
    pad = radius + 5
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    Draw.circle(layer, (*color, 55), (pad, pad), radius + 2, 5)
    Draw.circle(layer, (*color, 91), (pad, pad), radius, 1)
    arc = (pad - radius, pad - radius, 2 * radius + 1, 2 * radius + 1)
    span = math.tau / segments
    for i in range(segments):
        start = i * span + progress * .85
        Draw.arc(layer, _highlight(color, round(125 + progress * 94)), arc,
                 start, start + span * .59, 2)
    blit_effect(surface, layer, (center[0] - pad, center[1] - pad))


def draw_bubble(surface, center, radius, color, opacity=255):
    radius = max(3, round(radius))
    if skill_sprite(surface, 'goldfish-bubble', center, (radius * 2, radius * 2), opacity=opacity):
        return
    pad = radius + 5
    layer = effect_layer(surface, (pad * 2 + 1, pad * 2 + 1))
    local = (pad, pad)
    Draw.circle(layer, (*color, opacity // 9), local, radius)
    Draw.circle(layer, (*color, opacity // 4), local, radius + 2, 4)
    Draw.circle(layer, _highlight(color, opacity * 4 // 5), local, radius, 2)
    inset = radius - 2
    arc = (pad - inset, pad - inset, 2 * inset + 1, 2 * inset + 1)
    Draw.arc(layer, (234, 253, 255, opacity), arc, 1.66, 2.63, 2)
    Draw.arc(layer, (*color, opacity * 3 // 5), arc, 4.64, 5.71, 2)
    Draw.ellipse(layer, (238, 254, 255, opacity * 3 // 4),
                 (pad - radius * .60, pad - radius * .71, max(3, radius * .23), max(2, radius * .07)))
    blit_effect(surface, layer, (center[0] - pad, center[1] - pad))


def draw_minion_link(surface, start, end, color, now, phase=0, *, shield=False, art='puffer-link'):
    """Use a thin electric filament, with a visible blocking band for shields."""
    direction = pygame.Vector2(end) - start
    distance = direction.length()
    if distance < 3:
        return
    opacity = round(205 + 42 * math.sin(now / 95 + phase))
    if skill_strip(surface, 'crab-shield' if shield else art, start, end, 19 if shield else 8, opacity=opacity):
        return
    direction /= distance
    normal = direction.rotate(90)
    bounds = _bounds(start, end, 10)
    layer = effect_layer(surface, bounds.size)
    a = pygame.Vector2(start) - bounds.topleft
    b = pygame.Vector2(end) - bounds.topleft
    if shield:
        for offset, alpha in ((8, 24), (5, 82)):
            edge = normal * offset
            Draw.polygon(layer, (*color, alpha), (a + edge, b + edge, b - edge, a - edge))
        for side in (-1, 1):
            rail = normal * (5 * side)
            Draw.line(layer, _highlight(color, 133), a + rail, b + rail, 1)
        for offset in range(22, int(distance) - 8, 22):
            along = a + direction * offset
            Draw.line(layer, (*color, 90), along - normal * 3, along + normal * 3, 1)
    time = now / 103 + phase * 1.7
    amplitude = min(3.1, distance * .10)
    points = [a]
    for segment in range(1, 9):
        t = segment / 9
        wave = math.sin(13 * t - time) * math.sin(math.pi * t)
        points.append(a.lerp(b, t) + normal * (amplitude * wave))
    points.append(b)
    Draw.lines(layer, (*color, 69), False, points, 5)
    Draw.lines(layer, _highlight(color, 230 if shield else 193), False, points, 2 if shield else 1)
    if distance >= 17:
        for i in (0, 1):
            point = a.lerp(b, (now / 680 + phase * .17 + i * .5) % 1)
            Draw.circle(layer, (*color, 101), point, 3)
            Draw.circle(layer, _highlight(color, 211), point, 1)
    blit_effect(surface, layer, bounds.topleft)

