"""Cached artwork for Web controls and effects; no game or input state."""
import math
import random
from functools import lru_cache

import pygame

from .config import WEAPON_DEFS, make_font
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


@lru_cache(maxsize=128)
def _native_label(text, size, bold, color):
    return make_font(size, bold=bold).render(text, True, color)


@lru_cache(maxsize=256)
def small_desktop_label(font, text, color, size, *, alpha=255):
    # Average the coverage of a 2× glyph raster at the final pixel size.
    image = pygame.transform.smoothscale(font.render(text, True, color), size)
    if alpha != 255:
        image.set_alpha(alpha)
    return image


def blit_label(target, font, text, color, center, size, *, bold=False, alpha=255):
    native = isinstance(target, RenderSurface) and target.desktop_ui
    if native:
        image = _native_label(text, target.length(size), bold, color)
        center = target.point(center)
        blit = target.blit_pixels
    else:
        image = font.render(text, True, color)
        blit = target.blit
    if alpha != 255:
        image = image.copy()
        image.set_alpha(alpha)
    blit(image, image.get_rect(center=center))


@lru_cache(maxsize=32)
def _glow(radius, color):
    size = radius * 2 + 1
    glow = pygame.Surface((size, size), pygame.SRCALPHA)
    for ring in range(radius, 0, -1):
        alpha = round(180 * (1 - ring / (radius + 1)) ** 2)
        pygame.draw.circle(glow, (*color, alpha), (radius, radius), ring)
    return glow


@lru_cache(maxsize=16)
def _scaled_glow(glow, diameter):
    return pygame.transform.smoothscale(glow, (diameter, diameter))


def draw_glow(surface, center, radius, color, opacity=255):
    glow = _glow(radius, tuple(color[:3]))
    position = glow.get_rect(center=center)
    alpha = max(0, min(255, opacity))
    if isinstance(surface, RenderSurface):
        diameter = surface.length(glow.get_width())
        if diameter != glow.get_width():
            glow = _scaled_glow(glow, diameter)
        glow.set_alpha(alpha)
        surface.blit_pixels(glow, surface.point(position.topleft))
    else:
        glow.set_alpha(alpha)
        surface.blit(glow, position)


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


def draw_water_drift(surface, now):
    width, height = surface.get_size()
    rendered = isinstance(surface, RenderSurface)
    radii = (3, 4, 6, 8)
    if rendered:
        diameters = {radius: surface.length(radius * 2 + 2) for radius in radii}
    margin = max(radii) + 2  # Wrap fully outside the visible area.
    for rise, count, seed in ((height, 30, 0), (max(1, height // 3), 16, 30)):
        travel = rise + 2 * margin
        for index in range(count):
            i = index + seed
            radius = radii[0] if seed else radii[i % len(radii)]
            speed = 0.025 + (radius - 3) * 0.006 + (i % 4) * 0.002
            distance = now * speed
            position = (travel * index / count - distance) % travel - margin
            opacity = round(8 * max(0, min(1, position / (rise * 0.45))))
            if opacity == 0:
                continue
            y = height - rise + position
            x = width * (0.06 + 0.88 * ((i * 47 + 13) % 97) / 97)
            x += math.sin(distance * 0.045 + i) * (radius + 4)
            position = (round(x) - radius - 1, round(y) - radius - 1)
            if rendered:
                bubble = _scaled_bubble(radius, opacity, diameters[radius])
                surface.blit_pixels(bubble, surface.point(position))
            else:
                surface.blit(_bubble(radius, opacity), position)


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
        points = [surface.point(p) for p in points]
        surface.mark(pygame.draw.lines(surface.surface, strokes[0], False, points, surface.length(widths[0])))
        for ink, width in zip(strokes[1:], widths[1:]):
            pygame.draw.lines(surface.surface, ink, False, points, surface.length(width))
    else:
        for ink, width in zip(strokes, widths):
            pygame.draw.lines(surface, ink, False, points, width)
