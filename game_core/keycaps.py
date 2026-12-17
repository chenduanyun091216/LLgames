"""Keyboard badges for menus and in-game hints."""
from functools import lru_cache

import pygame

from . import bitmap_ui
from .config import make_font
from .menu_style import BRASS, GOLD, MUTED, PAPER
from .render import RenderSurface, trim_transparent
from .visuals import panel_surface


MENU_KEYS = (PAPER, BRASS, GOLD)
PRIMARY_KEYS = ((152, 109, 60), (178, 134, 71), PAPER)
BATTLE_KEYS = ((8, 23, 36), (109, 167, 190), (221, 240, 250))
ARROWS = ('↑', '↓', '←', '→')
MOVEMENT_KEYS = (ARROWS, '/', ('W', 'A', 'S', 'D'))
_CIRCLED_DIGITS = dict(zip('0123456789', '⓿➊➋➌➍➎➏➐➑➒'))


def _glyph(text, size, color, *, bold=False):
    return trim_transparent(make_font(size, bold=bold).render(text, True, color))[0]


def _smaller_font(size, image, rect):
    fit = min(rect.w / max(1, image.get_width()), rect.h / max(1, image.get_height()))
    return max(1, min(size - 1, int(size * fit)))


@lru_cache(maxsize=128)
def key_width(hint, size):
    label = _CIRCLED_DIGITS.get(hint.removeprefix('数字'), hint)
    return max(size + 4, make_font(size, bold=True).size(label)[0] + max(4, size // 2))


@lru_cache(maxsize=192)
def _badge(hint, dimensions, size, palette, bitmap):
    fill, edge, ink = palette
    circled = _CIRCLED_DIGITS.get(hint.removeprefix('数字'))
    if circled:
        image = pygame.Surface(dimensions, pygame.SRCALPHA)
        padding_x, padding_y = 2, 2
    else:
        radius = max(2, dimensions[1] // 5)
        make_panel = bitmap_ui.panel_image if bitmap else panel_surface
        image = make_panel(*dimensions, edge, fill, radius, 248).copy()
        padding_x, padding_y = max(2, size // 3), max(2, size // 4)
    bounds = image.get_rect()
    inner = pygame.Rect(0, 0, max(1, bounds.w - padding_x), max(1, bounds.h - padding_y))
    glyph = _glyph(circled or hint, size, ink, bold=not circled)
    while size > 1 and not inner.contains(glyph.get_rect()):
        size = _smaller_font(size, glyph, inner)
        glyph = _glyph(circled or hint, size, ink, bold=not circled)
    image.blit(glyph, glyph.get_rect(center=bounds.center))
    return image


def _join(images, gap):
    width = sum(image.get_width() for image in images) + gap * (len(images) - 1)
    height = max(image.get_height() for image in images)
    row = pygame.Surface((width, height), pygame.SRCALPHA)
    x = 0
    for image in images:
        row.blit(image, image.get_rect(midleft=(x, height // 2)))
        x += image.get_width() + gap
    return row


@lru_cache(maxsize=128)
def _hint_row(parts, size, color, palette, bold, bitmap):
    images = []
    height = size + max(4, size // 3)
    for part in parts:
        if isinstance(part, tuple):
            keys = [_badge(key, (key_width(key, size), height), size, palette, bitmap) for key in part]
            images.append(_join(keys, max(2, size // 6)))
        elif part:
            images.append(_glyph(part, size, color, bold=bold))
    return _join(images, max(3, size // 3))


def draw_keycap(target, hint, rect, *, size=13, palette=MENU_KEYS):
    if rect.w <= 0 or rect.h <= 0 or not hint:
        return
    bitmap = bitmap_ui.evacuation_menu.get()
    if isinstance(target, RenderSurface):
        pixels = pygame.Rect(target.rect(rect))
        target.blit_pixels(_badge(hint, pixels.size, target.length(size), palette, bitmap), pixels.topleft)
    else:
        target.blit(_badge(hint, rect.size, size, palette, bitmap), rect.topleft)


def draw_key_hints(target, rect, parts, *, size=13, color=MUTED, palette=MENU_KEYS,
                   align='left', bold=False, bitmap=False):
    if rect.w <= 0 or rect.h <= 0:
        return
    if isinstance(target, RenderSurface):
        rect = pygame.Rect(target.rect(rect))
        size = target.length(size)
        blit = target.blit_pixels
    else:
        blit = target.blit
    bitmap = bitmap or bitmap_ui.evacuation_menu.get()
    image = _hint_row(parts, size, color, palette, bold, bitmap)
    while size > 1 and (image.get_width() > rect.w or image.get_height() > rect.h):
        size = _smaller_font(size, image, rect)
        image = _hint_row(parts, size, color, palette, bold, bitmap)
    if image.get_width() > rect.w or image.get_height() > rect.h:
        return
    anchor = {'left': 'midleft', 'center': 'center', 'right': 'midright'}[align]
    blit(image, image.get_rect(**{anchor: getattr(rect, anchor)}))
