"""PNG skins for evacuation instruments and shared widgets shown over its scenes."""
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

import pygame

from .asset_loader import ASSET_DIR, scale_surface_cached
from .render import Draw, RenderSurface


evacuation_menu = ContextVar('evacuation_menu', default=False)
_SKIN = Path(ASSET_DIR) / 'modes/run_gun/skin'


@lru_cache(maxsize=64)
def _load_skin(name, converted):
    image = pygame.image.load(str(_SKIN / f'{name}.png'))
    if converted:
        try:
            return image.convert_alpha()
        except pygame.error:
            return image
    return image


def source(name):
    return _load_skin(name, pygame.display.get_surface() is not None)


@lru_cache(maxsize=256)
def tinted(image, color):
    ink = image.copy()
    ink.fill(color, special_flags=pygame.BLEND_RGBA_MULT)
    return ink


@lru_cache(maxsize=6)
def _large_scrim(size, color, converted):
    art = _load_skin('scrim', converted)
    if color is not None:
        art = tinted(art, color)
    return pygame.transform.smoothscale(art, size)


def pixels(target, rect):
    if isinstance(target, RenderSurface):
        return pygame.Rect(target.rect(rect)), target.blit_pixels
    return pygame.Rect(rect), target.blit


def stamp(target, name, rect, color=None):
    box, blit = pixels(target, rect)
    if min(box.size) <= 0:
        return
    if name == 'scrim' and box.w * box.h > 65536:
        key_color = tuple(color) if color is not None else None
        blit(_large_scrim(box.size, key_color, pygame.display.get_surface() is not None), box)
        return
    art = source(name)
    if color is not None:
        art = tinted(art, tuple(color))
    blit(scale_surface_cached(art, box.size), box)


def badge(target, name, center, size, color):
    x, y = center
    stamp(target, name, (x-size/2, y-size/2, size, size), color)


def rule(target, color, start, end):
    x, y = start
    ex, ey = end
    stamp(target, 'rule', (min(x, ex), min(y, ey), abs(ex-x) or 1, abs(ey-y) or 1), color)


@lru_cache(maxsize=256)
def nine_slice(name, size, radius, color):
    src = tinted(source(name), tuple(color))
    w, h = size
    pad = min(max(1, radius), w//2, h//2)
    side = src.get_width()
    # The three columns and rows keep the corner radius independent of the widget's aspect.
    cuts = (0, 12, side-12, side)
    dx, dy = (0, pad, w-pad, w), (0, pad, h-pad, h)
    image = pygame.Surface(size, pygame.SRCALPHA)
    for j in range(3):
        for i in range(3):
            patch = src.subsurface((cuts[i], cuts[j], cuts[i+1]-cuts[i], cuts[j+1]-cuts[j]))
            dims = dx[i+1]-dx[i], dy[j+1]-dy[j]
            if min(dims) > 0:
                image.blit(pygame.transform.smoothscale(patch, dims), (dx[i], dy[j]))
    if pygame.display.get_surface() is not None:
        try:
            return image.convert_alpha()
        except pygame.error:
            pass
    return image


@lru_cache(maxsize=144)
def panel_image(w, h, edge, fill, radius, alpha, stroke=1):
    size = w, h
    image = nine_slice('panel_face', size, radius, (*fill[:3], alpha)).copy()
    highlight = scale_surface_cached(source('panel_highlight'), size).copy()
    highlight.blit(image, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    image.blit(highlight, (0, 0))
    image.blit(nine_slice('panel_edge', size, radius, edge), (0, 0))
    if pygame.display.get_surface() is not None:
        try:
            return image.convert_alpha()
        except pygame.error:
            pass
    return image


def plate(target, rect, color, *, edge=None, radius=6):
    box, blit = pixels(target, rect)
    if min(box.size) <= 0:
        return
    r = target.length(radius) if isinstance(target, RenderSurface) else radius
    image = (panel_image(*box.size, edge, color, r, 255) if edge is not None
             else nine_slice('panel_face', box.size, r, color))
    blit(image, box)


def frame(target, rect, color, radius=5):
    box, blit = pixels(target, rect)
    if min(box.size) > 0:
        r = target.length(radius) if isinstance(target, RenderSurface) else radius
        blit(nine_slice('panel_edge', box.size, r, color), box)


@lru_cache(maxsize=196)
def ring_frame(step, reverse=False):
    sheet = source('progress_ring')
    side = sheet.get_width() // 12
    frame = sheet.subsurface((step % 12 * side, step // 12 * side, side, side))
    return pygame.transform.flip(frame, True, False) if reverse else frame


def progress_ring(target, rect, track, color, progress, *, reverse=False):
    box, blit = pixels(target, rect)
    if min(box.size) <= 0:
        return
    # Quantize to 32 ring steps (every 3 frames of the 96-frame atlas) to cut cache churn by 3x.
    filled = round(32 * min(1, max(0, progress))) * 3
    for step, tint in ((96, track), (filled, color)):
        if step:
            art = tinted(ring_frame(step, reverse), tint)
            blit(scale_surface_cached(art, box.size), box)


def clear_caches():
    _load_skin.cache_clear()
    tinted.cache_clear()
    _large_scrim.cache_clear()
    nine_slice.cache_clear()
    panel_image.cache_clear()
    ring_frame.cache_clear()


def dialog_rule(target, color, start, end):
    if evacuation_menu.get():
        rule(target, color, start, end)
    else:
        Draw.line(target, color, start, end)


def dialog_cell(target, color, rect, *, radius=0, outline=False):
    if not evacuation_menu.get():
        Draw.rect(target, color, rect, width=int(outline), border_radius=radius)
    elif outline:
        frame(target, rect, color, radius)
    elif radius:
        plate(target, rect, color, radius=radius)
    else:
        stamp(target, 'scrim', rect, color)
