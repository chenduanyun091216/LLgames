"""PNG sprites for evacuation effects in either screen or world coordinates."""
from functools import lru_cache
import math

import pygame

from ...asset_loader import image_asset, scale_surface_cached


@lru_cache(maxsize=32)
def tinted_sprite(image, tint):
    colored = image.copy()
    colored.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
    return colored


@lru_cache(maxsize=96)
def rotated_sprite(image, angle):
    return pygame.transform.rotate(image, angle)


def effect_sprite(target, name, x, y, w, h, *, angle=0, opacity=255, tint=None):
    if opacity <= 0:
        return
    width, height = target.length(w), target.length(h)
    px, py = target.point((x, y))
    radius = math.hypot(width, height) / 2 if angle else max(width, height) / 2
    if not (-radius <= px <= target.surface.get_width() + radius and
            -radius <= py <= target.surface.get_height() + radius):
        return
    if isinstance(name, pygame.Surface):
        image = name
    else:
        path = name if name.endswith('.png') else f'modes/run_gun/effects/{name}.png'
        image = image_asset(path)
    if image is None:
        return
    if tint is not None:
        image = tinted_sprite(image, tuple(tint))
    image = scale_surface_cached(image, (width, height))
    if angle:
        angle %= 360
        if max(width, height) <= 256:
            image = rotated_sprite(image, angle)
        else:
            image = pygame.transform.rotate(image, angle)
    if opacity < 255:
        image = image.copy()
        image.set_alpha(round(opacity))
    target.blit_pixels(image, image.get_rect(center=(px, py)))


def effect_beam(target, name, start, end, height, *, opacity=255, tint=None):
    dx, dy = end[0] - start[0], end[1] - start[1]
    distance = math.hypot(dx, dy)
    if distance >= 1:
        effect_sprite(target, name, start[0] + dx / 2, start[1] + dy / 2, distance, height,
                      angle=-math.degrees(math.atan2(dy, dx)), opacity=opacity, tint=tint)


def effect_trail(target, name, x, y, dx, dy, length, height, *, tint=None):
    speed = math.hypot(dx, dy)
    if speed:
        # Anchor the bright leading edge at the projectile, with most of the art behind it.
        x -= dx / speed * length * .33
        y -= dy / speed * length * .33
    angle = 5 * round(math.degrees(math.atan2(-dy, dx)) / 5)
    effect_sprite(target, name, x, y, length, height, angle=angle, tint=tint)


def draw_steam(target, x, floor, w, h, tick, *, active):
    swell = .92 + .08 * math.sin(tick * .18)
    height = h * swell if active else min(42, h * .38) * swell
    width = w * (.96 + .06 * math.sin(tick * .23)) if active else w * .48
    if active:
        drift = 4 * math.sin(tick * .15)
        effect_sprite(target, 'steam', x + drift, floor - height * .52, width, height, opacity=228)
        effect_sprite(target, 'steam', x - drift * .6, floor - height * .28, width * 1.08, height * .46, opacity=155)
    else:
        effect_sprite(target, 'steam', x, floor - height * .5, width, height, opacity=152)
