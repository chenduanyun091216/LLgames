"""Cached artwork for Web controls and effects; no game or input state."""
import math
import random
from functools import lru_cache

import pygame

from . import config
from .config import WEAPON_DEFS, make_font
from .skill_art import skill_sprite
from .render import Draw, RenderSurface, blit_effect, effect_layer


def draw_muzzle_flash(target, origin, direction, weapon, strength, *, scale=1):
    width, depth = {'pistol': (11, 24), 'rifle': (9, 30), 'shotgun': (22, 24), 'sniper': (12, 44)}[weapon]
    width, depth = (round(width * strength) + 4) * scale, (round(depth * strength) + 6) * scale
    color = WEAPON_DEFS[weapon].color
    alpha = round(245 * strength)
    x, y = origin
    dx, dy = direction
    length = math.hypot(dx, dy)
    dx, dy = dx / length, dy / length

    def point(side, back):
        return x - dy * side - dx * back, y + dx * side - dy * back

    if config.reduced_effects:
        Draw.polygon(target, (255, 245, 190, alpha), [point(0, -depth * .72),
                     point(-width * .55, 2 * scale), point(width * .55, 2 * scale)])
        return
    draw_glow(target, tuple(map(round, point(0, -depth / 3))), round(28 * scale), color, alpha)
    Draw.polygon(target, (*color, alpha), [point(0, -depth), point(-width, 3 * scale),
                 point(0, 7 * scale), point(width, 3 * scale)])
    Draw.polygon(target, (255, 245, 190, alpha), [point(0, -depth * .68),
                 point(-width * .42, 2 * scale), point(width * .42, 2 * scale)])
    for side in (-1, 1):
        Draw.line(target, (*color, alpha * 2 // 3), point(side * width, -4 * scale),
                  point(side * (width + 7 * scale), -depth * .62), 2)


def draw_missile_trail(surf, trail, width, *, blue=False):
    if len(trail) < 2:
        return
    xs, ys = zip(*trail)
    left, top = min(xs) - 5, min(ys) - 5
    layer = effect_layer(surf, (max(xs) - left + 6, max(ys) - top + 6))
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(trail, trail[1:]), 1):
        strength = i / (len(trail) - 1)
        color = ((55, round(105 + 100 * strength), 255) if blue
                 else (255, round(100 + 125 * strength), 65))
        Draw.line(layer, (*color, round(190 * strength)),
                  (x1 - left, y1 - top), (x2 - left, y2 - top),
                  max(1, round(width * strength)))
    blit_effect(surf, layer, (left, top))


@lru_cache(maxsize=96)
def panel_surface(w, h, accent, fill, radius, alpha, stroke=1):
    # Draw the contour at 2× so rounded edges survive narrow-screen scaling.
    size = (w * 2, h * 2)
    mask = pygame.Surface(size, pygame.SRCALPHA)
    gradient = pygame.Surface((1, size[1]), pygame.SRCALPHA)
    radius *= 2
    pygame.draw.rect(mask, 'white', mask.get_rect(), border_radius=radius)
    for row in range(size[1]):
        light = 1 - row / max(1, size[1] - 1)
        rgb = tuple(min(255, base + int((16 + tint * 0.13) * light))
                    for base, tint in zip(fill, accent))
        gradient.set_at((0, row), (*rgb, alpha))
    panel = pygame.transform.scale(gradient, size)
    panel.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    pygame.draw.rect(panel, (*accent, 216), panel.get_rect(), 2 * stroke, border_radius=radius)
    pygame.draw.rect(panel, (*accent, 54), panel.get_rect().inflate(-4 * stroke, -4 * stroke),
                     2, border_radius=max(1, radius - 2 * stroke))
    return pygame.transform.smoothscale(panel, (w, h))


@lru_cache(maxsize=256)
def _native_label(text, size, face, color):
    return make_font(size, face=face).render(text, True, color)


def blit_label(target, font, text, color, center, size, *, bold=False, face=None, alpha=255):
    if isinstance(target, RenderSurface):
        image = _native_label(text, target.length(size), face or ('medium' if bold else 'regular'), color)
        center = target.point(center)
        blit = target.blit_pixels
    else:
        image = font.render(text, True, color)
        blit = target.blit
    if alpha != 255:
        prev_alpha = image.get_alpha()
        image.set_alpha(alpha)
        try:
            blit(image, image.get_rect(center=center))
        finally:
            image.set_alpha(prev_alpha)
        return
    blit(image, image.get_rect(center=center))


@lru_cache(maxsize=256)
def _glow(radius, color):
    size = radius * 2 + 1
    glow = pygame.Surface((size, size), pygame.SRCALPHA)
    for ring in range(radius, 0, -1):
        alpha = round(180 * (1 - ring / (radius + 1)) ** 2)
        pygame.draw.circle(glow, (*color, alpha), (radius, radius), ring)
    return glow


@lru_cache(maxsize=256)
def _scaled_glow(glow, diameter):
    return pygame.transform.smoothscale(glow, (diameter, diameter))


def draw_glow(surface, center, radius, color, opacity=255):
    alpha = max(0, min(255, opacity))
    if radius <= 0:
        return
    glow = _glow(radius, tuple(color[:3]))
    position = glow.get_rect(center=center)
    if isinstance(surface, RenderSurface):
        diameter = surface.length(glow.get_width())
        dest = surface.point(position.topleft)
        if not surface.surface.get_clip().colliderect((*dest, diameter, diameter)):
            return
        if diameter != glow.get_width():
            glow = _scaled_glow(glow, diameter)
        glow.set_alpha(None if alpha == 255 else alpha)
        surface.blit_pixels(glow, dest)
    else:
        glow.set_alpha(None if alpha == 255 else alpha)
        surface.blit(glow, position)


def draw_sniper_wake(surface, trail, child):
    if len(trail) < 2:
        return
    if config.reduced_effects:
        Draw.lines(surface, (95, 210, 255, 210), False, trail, 2 if child else 3)
        return
    # The bright filament sits inside a wider blue halo along the actual turn.
    width = 6 if child else 10
    xs, ys = zip(*trail)
    left, top = min(xs) - width, min(ys) - width
    layer = effect_layer(surface, (max(xs) - left + width + 1, max(ys) - top + width + 1))
    points = [(x - left, y - top) for x, y in trail]
    for scale, color, alpha in ((1.8, (38, 88, 255), 72), (.85, (35, 155, 255), 175),
                                (.29, (159, 233, 255), 252)):
        for index, (start, end) in enumerate(zip(points, points[1:]), 1):
            t = index / (len(points) - 1)
            Draw.line(layer, (*color, round(alpha * t)), start, end, max(1, round(width * scale * t)))
    blit_effect(surface, layer, (left, top))
    draw_glow(surface, trail[-1], 11 if child else 20, (58, 189, 255), 220)


def draw_sniper_blast(surface, origin, radius, progress, sparks):
    fade = 1 - progress
    wave = round(radius * (.25 + .95 * (1 - fade ** 4)))
    if config.reduced_effects:
        alpha = round(235 * fade)
        Draw.circle(surface, (60, 175, 255, alpha), origin, wave, 3)
        Draw.circle(surface, (205, 250, 255, alpha), origin, max(2, wave - 4), 1)
        return
    pad = radius + 32
    layer = effect_layer(surface, (pad * 2, pad * 2))
    center = (pad, pad)
    Draw.circle(layer, (38, 124, 255, round(120 * fade)), center, wave, 5)
    Draw.circle(layer, (186, 250, 255, round(245 * fade)), center, wave, 1)
    if progress < .23:
        flash = round(255 * (1 - progress / .23))
        Draw.line(layer, (244, 255, 255, flash), (pad - wave, pad), (pad + wave, pad), 2)
    for index, spark in enumerate(sparks):
        dx, dy = spark['x'] - origin[0], spark['y'] - origin[1]
        tip = (pad + dx * 1.43, pad + dy * 1.43)
        tail = (pad + dx * 1.17, pad + dy * 1.17)
        color = (255, 188, 69) if index % 3 == 0 else (149, 236, 255)
        Draw.line(layer, (*color, round(250 * fade)), tail, tip, max(1, round(spark['size'] * fade * .65)))
    # Composite vector rings first, then draw pre-alpha sprite/glow directly onto surface (avoiding double-blit).
    diameter = radius * (.55 + 1.58 * (1 - fade ** 6))
    skill_sprite(surface, 'sniper-plasma', origin, (diameter, diameter),
                 opacity=round(255 * min(1, fade * 1.55) ** 2))
    if progress < .23:
        draw_glow(surface, origin, 37, (225, 252, 255), round(255 * (1 - progress / .23)))
    blit_effect(surface, layer, (origin[0] - pad, origin[1] - pad))


def draw_torpedo_blast(surface, origin, radius, progress, sparks):
    fade = 1 - progress
    alpha = round(245 * fade)
    wave = round(radius * (.18 + .82 * min(1, progress * 1.9)))
    if config.reduced_effects:
        Draw.circle(surface, (255, 174, 61, alpha), origin, wave, 4)
        Draw.circle(surface, (255, 240, 182, alpha), origin, max(2, wave - 4), 2)
        return
    pad = radius + 7
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    cx, cy = origin
    center = (pad, pad)
    Draw.circle(layer, (255, 164, 54, alpha // 7), center, wave)
    Draw.circle(layer, (255, 174, 61, alpha // 2), center, wave, 6)
    Draw.circle(layer, (255, 240, 182, alpha), center, wave, 2)
    for spark in sparks:
        dx, dy = spark['x'] - cx, spark['y'] - cy
        tip = (pad + dx * 1.7, pad + dy * 1.7)
        Draw.line(layer, (255, 218, 100, alpha), (pad + dx * 1.55, pad + dy * 1.55), tip,
                  max(1, round(spark['size'] * fade)))
    blit_effect(surface, layer, (cx - pad, cy - pad))
    draw_glow(surface, origin, 67, (255, 129, 32), round(255 * fade ** 2))
    diameter = radius * (.36 + 1.24 * min(1, progress * 3))
    skill_sprite(surface, 'torpedo-blast', origin, (diameter, diameter),
                 opacity=round(255 * min(1, fade * 2) ** 2))


def draw_sonar_impact(surface, origin, progress, sparks, *, boss=False):
    fade = 1 - progress
    alpha = round(255 * fade)
    if config.reduced_effects:
        radius = round((22 if boss else 14) + (28 if boss else 18) * progress)
        Draw.circle(surface, (72, 245, 236, alpha), origin, radius, 2)
        return
    draw_glow(surface, origin, 49 if boss else 30, (72, 245, 236), alpha)
    pad = 92
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    cx, cy = origin
    for i, spark in enumerate(sparks):
        size = max(1, round(spark['size'] * fade))
        x = pad + spark['x'] - cx
        y = pad + spark['y'] - cy
        color = (167, 255, 248) if i % 3 == 0 else (63, 220, 228)
        Draw.rect(layer, (*color, alpha), (x - size, y - size, size * 2, size * 2))
    if boss:
        reach = round(12 + 32 * fade)
        flash = (217, 255, 250, round(255 * fade ** 2))
        for index in range(4):
            angle = index * math.tau / 8
            dx = math.cos(angle) * reach
            dy = math.sin(angle) * reach
            Draw.line(layer, flash, (pad - dx, pad - dy), (pad + dx, pad + dy), 2)
    blit_effect(surface, layer, (cx - pad, cy - pad))


def draw_player_impact(surface, position, progress, color):
    fade = 1 - progress
    radius = round(25 + 68 * progress)
    if config.reduced_effects:
        Draw.circle(surface, (*color, round(240 * fade)), position, radius, max(1, round(5 * fade)))
        return
    extent = radius + 24
    impact = effect_layer(surface, (2 * extent + 1, 2 * extent + 1))
    center = extent, extent
    if progress < .25:
        Draw.circle(impact, (255, 240, 210, round(170 * (1 - 4 * progress))), center, 27)
    Draw.circle(impact, (*color, round(240 * fade)), center, radius, max(1, round(7 * fade)))
    for index in range(8):
        angle = (index + .5) * math.tau / 8
        dx, dy = math.cos(angle), math.sin(angle)
        inner = radius * .75
        outer = radius + 22 * fade
        Draw.line(impact, (255, 205, 130, round(255 * fade)),
                  (int(extent + dx * inner), int(extent + dy * inner)),
                  (int(extent + dx * outer), int(extent + dy * outer)), 3)
    blit_effect(surface, impact, (position[0] - extent, position[1] - extent))


def draw_water_heal(surface, center, progress):
    if config.reduced_effects:
        cx, cy = center
        lift = min(1, progress * 1.35)
        y = cy - 44 - 37 * lift
        alpha = round(255 * (1 - lift) ** .62)
        Draw.circle(surface, (83, 255, 198, round(200 * (1 - progress))), center, round(20 + 26 * progress), 2)
        Draw.line(surface, (83, 255, 198, alpha), (cx - 9, y), (cx + 9, y), 4)
        Draw.line(surface, (83, 255, 198, alpha), (cx, y - 9), (cx, y + 9), 4)
        return
    cx, cy = 72, 101
    layer = effect_layer(surface, (2 * cx, 172))
    draw_glow(layer, (cx, cy), 38, (106, 255, 220), round(240 * (1 - progress)))
    for index in range(8):
        phase = min(1, progress + index * .04)
        angle = index * math.tau / 8 + 2.4 * phase
        dx, dy = math.cos(angle), math.sin(angle)
        radius = 12 + 47 * (1 - phase)
        x, y = cx + dx * radius, cy + dy * radius
        alpha = round(245 * (1 - phase) ** .7)
        Draw.line(layer, (68, 218, 234, alpha), (x, y), (x + dx * 10, y + dy * 10), 4)
        Draw.circle(layer, (211, 255, 243, alpha), (x, y), 3)

    lift = min(1, progress * 1.35)
    y = cy - 44 - 37 * lift
    alpha = round(255 * (1 - lift) ** .62)
    draw_glow(layer, (cx, round(y)), 15, (83, 255, 198), alpha)
    Draw.line(layer, (42, 196, 161, alpha), (cx - 10, y), (cx + 10, y), 7)
    Draw.line(layer, (42, 196, 161, alpha), (cx, y - 10), (cx, y + 10), 7)
    Draw.line(layer, (227, 255, 244, alpha), (cx - 9, y), (cx + 9, y), 3)
    Draw.line(layer, (227, 255, 244, alpha), (cx, y - 9), (cx, y + 9), 3)
    blit_effect(surface, layer, (center[0] - cx, center[1] - cy))


def draw_tidal_surge(surface, center, progress):
    if config.reduced_effects:
        spread = 1 - (1 - progress) ** 2
        rx, ry = 38 + 59 * spread, 18 + 30 * spread
        cx, cy = center
        y = cy - 9 * progress
        alpha = round(245 * (1 - progress) ** .72)
        Draw.ellipse(surface, (66, 212, 254, alpha), (cx - rx, y - ry, 2 * rx, 2 * ry), 3)
        return
    cx, cy = 112, 65
    layer = effect_layer(surface, (2 * cx, 2 * cy))
    spread = 1 - (1 - progress) ** 2
    rx, ry = 38 + 59 * spread, 18 + 30 * spread
    y = cy - 9 * progress
    ellipse = (cx - rx, y - ry, 2 * rx, 2 * ry)
    alpha = round(255 * (1 - progress) ** .72)
    for side in range(2):
        angle = side * math.pi - .46 + .66 * progress
        Draw.arc(layer, (19, 107, 187, alpha * 2 // 3), ellipse, angle, angle + 1.34, 14)
        Draw.arc(layer, (66, 212, 254, alpha), ellipse, angle + .12, angle + 1.34, 8)
        Draw.arc(layer, (222, 254, 255, alpha), ellipse, angle + .49, angle + 1.32, 3)
        for index in range(3):
            tip = angle + 1.03 + .17 * index
            reach = (4 + index * 3) * (1 + spread * .55)
            point = (cx + (rx + reach) * math.cos(tip), y - (ry + reach * .55) * math.sin(tip))
            Draw.circle(layer, (165, 249, 255, alpha), point, 3 - index // 2)
    blit_effect(surface, layer, (center[0] - cx, center[1] - cy))


@lru_cache(maxsize=48)
def _bubble(radius, opacity):
    bubble = pygame.Surface((radius * 2 + 2, radius * 2 + 2), pygame.SRCALPHA)
    center = (radius + 1, radius + 1)
    pygame.draw.circle(bubble, (187, 235, 249, round(154 * opacity / 8)), center, radius, 1)
    pygame.draw.circle(bubble, (239, 252, 255, round(225 * opacity / 8)),
                       (center[0] - radius // 3, center[1] - radius // 2),
                       2 if radius >= 6 else 1)
    return bubble


@lru_cache(maxsize=48)
def _scaled_bubble(radius, opacity, diameter):
    bubble = _bubble(radius, opacity)
    if diameter == bubble.get_width():
        return bubble
    return pygame.transform.smoothscale(bubble, (diameter, diameter))


@lru_cache(maxsize=16)
def _water_drift_table(width, height, reduced):
    radii = (3, 4, 6, 8)
    margin = max(radii) + 2
    layers = ((height, 12, 0),) if reduced else ((height, 30, 0), (max(1, height // 3), 16, 30))
    rows = []
    for rise, count, seed in layers:
        travel = rise + 2 * margin
        inv_fade = 8.0 / (rise * 0.45)
        y_base = height - rise
        for index in range(count):
            i = index + seed
            radius = radii[0] if seed else radii[i % len(radii)]
            speed = 0.025 + (radius - 3) * 0.006 + (i % 4) * 0.002
            base_x = width * (0.06 + 0.88 * ((i * 47 + 13) % 97) / 97)
            rows.append((i, radius, speed, travel, travel * index / count, margin,
                         inv_fade, y_base, base_x, radius + 4, radius + 1))
    return tuple(rows)


def draw_water_drift(surface, now):
    width, height = surface.get_size()
    rendered = isinstance(surface, RenderSurface)
    rows = _water_drift_table(width, height, config.reduced_effects)
    if rendered:
        diameters = {r: surface.length(r * 2 + 2) for r in (3, 4, 6, 8)}
        point = surface.point
        blit_pixels = surface.blit_pixels
        for i, radius, speed, travel, start_pos, margin, inv_fade, y_base, base_x, sway_amp, offset_r in rows:
            distance = now * speed
            pos_y = (start_pos - distance) % travel - margin
            if pos_y <= 0:
                continue
            opacity = round(pos_y * inv_fade)
            if opacity <= 0:
                continue
            if opacity > 8:
                opacity = 8
            x = base_x + math.sin(distance * 0.045 + i) * sway_amp
            bubble = _scaled_bubble(radius, opacity, diameters[radius])
            blit_pixels(bubble, point((round(x) - offset_r, round(y_base + pos_y) - offset_r)))
    else:
        blit = surface.blit
        for i, radius, speed, travel, start_pos, margin, inv_fade, y_base, base_x, sway_amp, offset_r in rows:
            distance = now * speed
            pos_y = (start_pos - distance) % travel - margin
            if pos_y <= 0:
                continue
            opacity = round(pos_y * inv_fade)
            if opacity <= 0:
                continue
            if opacity > 8:
                opacity = 8
            x = base_x + math.sin(distance * 0.045 + i) * sway_amp
            blit(_bubble(radius, opacity), (round(x) - offset_r, round(y_base + pos_y) - offset_r))


@lru_cache(maxsize=128)
def _arc_offsets(seed):
    rng = random.Random(seed)
    return tuple(rng.random() for _ in range(5))


def draw_electric_arc(surface, start, end, color, alpha, now, seed=0, thickness=2, *, visual_scale=1):
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    distance = math.hypot(dx, dy)
    if distance < 3:
        return
    jitter = min(14, distance * 0.22) * visual_scale
    nx, ny = -dy / distance, dx / distance
    points = [start]
    for i, sample in enumerate(_arc_offsets((now // 55) * 7919 + seed), 1):
        t = i / 6
        offset = -jitter + 2 * jitter * sample
        points.append((x + dx * t + nx * offset, y + dy * t + ny * offset))
    points.append(end)
    strokes = ((*color, alpha // 4), (*color, alpha), (242, 255, 255, alpha))
    widths = [max(1, round(w * visual_scale)) for w in (thickness + 5, thickness + 1, 1)]
    if isinstance(surface, RenderSurface):
        # All three strokes share a path; the widest already covers their dirty tiles.
        s = surface.scale
        ox, oy = surface._ox, surface._oy
        px_pts = [(round(px * s) + ox, round(py * s) + oy) for px, py in points]
        raw = surface.surface
        surface.mark(pygame.draw.lines(raw, strokes[0], False, px_pts, max(1, round(widths[0] * s))))
        pygame.draw.lines(raw, strokes[1], False, px_pts, max(1, round(widths[1] * s)))
        pygame.draw.lines(raw, strokes[2], False, px_pts, max(1, round(widths[2] * s)))
    else:
        for ink, width in zip(strokes, widths):
            pygame.draw.lines(surface, ink, False, points, width)
