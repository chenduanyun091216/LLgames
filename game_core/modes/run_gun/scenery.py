"""Position and tile the PNG foreground artwork in scene coordinates."""
from functools import lru_cache
import math
from pathlib import Path

import pygame

from ...asset_loader import ASSET_DIR, image_asset, scale_surface_cached
from .effect_art import effect_beam, effect_sprite


SCENERY = 'modes/run_gun/scenery'


def scenery_sprite(surface, name, rect, *, tint=None, angle=0):
    x, y, width, height = rect
    effect_sprite(surface, f'{SCENERY}/{name}.png', x + width / 2, y + height / 2,
                  width, height, tint=tint, angle=angle)


def scenery_strip(surface, name, rect, pitch):
    """Repeat a tile from the strip's own edge, including as it scrolls on screen."""
    x, y, width, height = rect
    first = max(0, math.floor((surface.visible.left - x) / pitch))
    stop = math.ceil(min(width, surface.visible.right - x) / pitch)
    if first >= stop:
        return
    source = image_asset(f'{SCENERY}/{name}.png')
    if source is None:
        return
    end, py = surface.point((x + width, y))
    pixel_height = surface.point((x, y + height))[1] - py
    if pixel_height <= 0:
        return
    left = surface.point((x + first * pitch, y))[0]
    for index in range(first, stop):
        right = surface.point((x + (index + 1) * pitch, y))[0]
        tile = scale_surface_cached(source, (right - left, pixel_height))
        surface.blit_pixels(tile, (left, py), (0, 0, min(right, end) - left, pixel_height))
        left = right


def scenery_link(surface, name, start, end, width, *, tint=None):
    """Stretch a horizontal cable, rail or brace PNG between its physical anchors."""
    effect_beam(surface, f'{SCENERY}/{name}.png', start, end, width, tint=tint)


def status_lamp(surface, center, size, color):
    x, y = center
    scenery_sprite(surface, 'status_lamp', (x-size/2, y-size/2, size, size), tint=color)


@lru_cache(maxsize=2)
def _load_fallback_panorama(converted):
    root = Path(ASSET_DIR)
    harbor = root / 'backgrounds/evacuation-harbor.png'
    image = pygame.image.load(str(harbor if harbor.is_file() else root / SCENERY / 'harbor_panorama.png'))
    if converted:
        try:
            return image.convert()
        except pygame.error:
            return image
    return image


def fallback_panorama():
    return _load_fallback_panorama(pygame.display.get_surface() is not None)
