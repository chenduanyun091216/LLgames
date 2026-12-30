"""PNG sprites for evacuation effects in either screen or world coordinates."""
from collections import OrderedDict
from functools import lru_cache
import math
import sys
from typing import NamedTuple

import pygame

from ...asset_loader import image_asset, scale_surface_cached


_BROWSER = sys.platform in ('emscripten', 'wasi')
_EFFECT_CACHE_LIMIT = 24 * 1024 ** 2 if _BROWSER else 96 * 1024 ** 2


class _CacheInfo(NamedTuple):
    hits: int
    misses: int
    maxsize: int
    currsize: int


class _ByteLRU:
    """Byte-budgeted LRU cache for Pygame surfaces (prevents 2K/4K/Web OOM)."""

    def __init__(self, byte_limit):
        self._limit = byte_limit
        self._data = OrderedDict()
        self._bytes = 0
        self._hits = 0
        self._misses = 0

    def get(self, key):
        val = self._data.get(key)
        if val is not None:
            self._hits += 1
            self._data.move_to_end(key)
            return val
        self._misses += 1
        return None

    def put(self, key, val, cost):
        if cost > self._limit:
            return val
        old_entry = self._data.pop(key, None)
        if old_entry is not None:
            self._bytes -= old_entry[1]
        while self._bytes + cost > self._limit and self._data:
            _, (_, evicted_cost) = self._data.popitem(last=False)
            self._bytes -= evicted_cost
        self._data[key] = (val, cost)
        self._bytes += cost
        return val

    def cache_info(self):
        return _CacheInfo(self._hits, self._misses, self._limit, len(self._data))

    def cache_clear(self):
        self._data.clear()
        self._bytes = 0
        self._hits = 0
        self._misses = 0


def _surf_bytes(surf):
    return surf.get_pitch() * surf.get_height()


_ROT_TRIM_CACHE = _ByteLRU(11 * 1024 ** 2 if _BROWSER else _EFFECT_CACHE_LIMIT // 2)
_ALPHA_CACHE = _ByteLRU(10 * 1024 ** 2 if _BROWSER else _EFFECT_CACHE_LIMIT // 2)
_BEAM_SLICE_CACHE = _ByteLRU(3 * 1024 ** 2 if _BROWSER else _EFFECT_CACHE_LIMIT // 6)


@lru_cache(maxsize=256)
def tinted_sprite(image, tint):
    colored = image.copy()
    colored.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
    return colored


@lru_cache(maxsize=256)
def rotated_sprite(image, angle):
    return pygame.transform.rotate(image, angle)


def _rotated_trimmed_sprite(image, angle):
    key = (image, angle)
    hit = _ROT_TRIM_CACHE.get(key)
    if hit is not None:
        return hit[0]
    rotated = pygame.transform.rotate(image, angle)
    iw, ih = image.get_size()
    # Only scan pixels to trim empty corners for large elongated sprites (beams/bolts);
    # for circular or nearly-square sprites, get_bounding_rect() + copy() wastes CPU for negligible gain.
    max_d, min_d = (iw, ih) if iw >= ih else (ih, iw)
    if max_d > 64 and max_d * 5 >= min_d * 9:
        bounds = rotated.get_bounding_rect()
        if bounds and bounds.size != rotated.get_size():
            trimmed = rotated.subsurface(bounds).copy()
            res = (trimmed, bounds.x - rotated.get_width() // 2, bounds.y - rotated.get_height() // 2)
        else:
            res = (rotated, -rotated.get_width() // 2, -rotated.get_height() // 2)
    else:
        res = (rotated, -rotated.get_width() // 2, -rotated.get_height() // 2)
    _ROT_TRIM_CACHE.put(key, res, _surf_bytes(res[0]))
    return res


def _modulate_sprite(image, tint, alpha_bucket):
    """Apply tint and/or per-pixel opacity in a single BLEND_RGBA_MULT pass."""
    if tint is None and alpha_bucket >= 255:
        return image
    key = (image, tint, alpha_bucket)
    hit = _ALPHA_CACHE.get(key)
    if hit is not None:
        return hit[0]
    mod = image.copy()
    if tint is None:
        mod.fill((255, 255, 255, alpha_bucket), special_flags=pygame.BLEND_RGBA_MULT)
    elif alpha_bucket >= 255:
        mod.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
    else:
        mod.fill((tint[0], tint[1], tint[2], alpha_bucket), special_flags=pygame.BLEND_RGBA_MULT)
    _ALPHA_CACHE.put(key, mod, _surf_bytes(mod))
    return mod


def _alpha_sprite(image, alpha_bucket):
    # Bake opacity into per-pixel alpha so SDL2 stays on its SIMD blitter instead of
    # falling back to scalar blending on combined SRCALPHA + surface alpha.
    return _modulate_sprite(image, None, alpha_bucket)


_alpha_sprite.cache_info = _ALPHA_CACHE.cache_info
_alpha_sprite.cache_clear = _ALPHA_CACHE.cache_clear


def _rotated_beam_slices(image, angle, segments):
    """Rotate a long horizontal beam in small overlapping slices to avoid giant empty canvases."""
    key = (image, angle, segments)
    hit = _BEAM_SLICE_CACHE.get(key)
    if hit is not None:
        return hit[0]
    src_w, src_h = image.get_size()
    overlap = 2
    slices = []
    cost = 0
    for i in range(segments):
        first = min(src_w - 1, max(0, i * src_w // segments - (overlap if i else 0)))
        last = min(src_w, max(first + 1, (i + 1) * src_w // segments + (overlap if i < segments - 1 else 0)))
        slice_surf = image.subsurface((first, 0, last - first, src_h))
        rot = pygame.transform.rotate(slice_surf, angle)
        cost += _surf_bytes(rot)
        slices.append(rot)
    res = tuple(slices)
    _BEAM_SLICE_CACHE.put(key, res, cost)
    return res


def clear_caches():
    tinted_sprite.cache_clear()
    rotated_sprite.cache_clear()
    _ROT_TRIM_CACHE.cache_clear()
    _ALPHA_CACHE.cache_clear()
    _BEAM_SLICE_CACHE.cache_clear()


def _quantize_dim(value):
    if value <= 48:
        return max(1, (value + 1) // 2 * 2)
    if value <= 160:
        return max(2, (value + 2) // 4 * 4)
    if value <= 320:
        return max(8, (value + 8) // 16 * 16)
    if value <= 576:
        return max(16, (value + 16) // 32 * 32)
    return max(32, (value + 32) // 64 * 64)


def _quantize_alpha(opacity):
    if opacity >= 240:
        return 255
    return max(42, min(212, round(opacity / 42.5) * 42))


def _resolve_raw_image(name):
    if isinstance(name, pygame.Surface):
        return name
    path = name if name.endswith('.png') else f'modes/run_gun/effects/{name}.png'
    return image_asset(path)


def _resolve_image(name, tint):
    image = _resolve_raw_image(name)
    if image is None:
        return None
    if tint is not None:
        image = tinted_sprite(image, tuple(tint))
    return image


def _scale_and_modulate(image, width, height, tint_key, alpha_bucket):
    """Scale and apply tint/alpha in whichever order touches fewer pixels.
    Linear scaling commutes with constant per-channel RGBA multiplication."""
    sw, sh = image.get_size()
    dst_area = width * height
    src_area = sw * sh
    fast_up = (dst_area > 65536 and dst_area > src_area) if _BROWSER else (dst_area > 262144 and dst_area > src_area * 2)
    if tint_key is None and alpha_bucket >= 255:
        return scale_surface_cached(image, (width, height), smooth=not fast_up)
    if dst_area > src_area:
        # Upscaling: bake tint+alpha on the small source ONCE (shared across all large sizes!),
        # avoiding multi-megapixel copy+BLEND_RGBA_MULT and _ALPHA_CACHE thrashing.
        mod = _modulate_sprite(image, tint_key, alpha_bucket)
        return scale_surface_cached(mod, (width, height), smooth=not fast_up)
    # Downscaling: scale the untinted full-alpha source FIRST (shared across all tints & alphas!),
    # then tint+fade the small target surface in one pass.
    scaled = scale_surface_cached(image, (width, height))
    return _modulate_sprite(scaled, tint_key, alpha_bucket)


def effect_sprite(target, name, x, y, w, h, *, angle=0, opacity=255, tint=None):
    if opacity <= 0:
        return
    width, height = _quantize_dim(target.length(w)), _quantize_dim(target.length(h))
    px, py = target.point((x, y))
    radius = math.hypot(width, height) / 2 if angle else max(width, height) / 2
    if not (-radius <= px <= target.surface.get_width() + radius and
            -radius <= py <= target.surface.get_height() + radius):
        return
    image = _resolve_raw_image(name)
    if image is None:
        return
    tint_key = tuple(tint) if tint is not None else None
    alpha_bucket = _quantize_alpha(opacity)
    image = _scale_and_modulate(image, width, height, tint_key, alpha_bucket)
    if angle:
        max_dim = width if width >= height else height
        step = 10 if max_dim <= 48 else (6 if max_dim <= 160 else 5)
        angle = (step * round((angle % 360) / step)) % 360
        if angle:
            if angle % 90 == 0 or max_dim <= 1280:
                trimmed, dx, dy = _rotated_trimmed_sprite(image, angle)
                target.blit_pixels(trimmed, (px + dx, py + dy))
                return
            image = pygame.transform.rotate(image, angle)
    target.blit_pixels(image, image.get_rect(center=(px, py)))


_REPEATABLE_BEAMS = frozenset(('beam', 'effects/skills/ice-link.png', 'effects/skills/lightning-chain.png'))


def effect_beam(target, name, start, end, height, *, opacity=255, tint=None):
    if opacity <= 0:
        return
    dx, dy = end[0] - start[0], end[1] - start[1]
    distance = math.hypot(dx, dy)
    if distance < 1:
        return
    angle = (3 * round((-math.degrees(math.atan2(dy, dx)) % 360) / 3)) % 360
    px_w = _quantize_dim(target.length(distance))
    px_h = _quantize_dim(target.length(height))
    # For long angled beams, reuse compact tiled or sliced segments so rotated bounding boxes
    # hug the beam tightly instead of allocating/blitting multi-megapixel empty rectangles.
    if angle % 90 != 0 and px_w > 180 and px_w > px_h * 2:
        p0 = target.point(start)
        p1 = target.point(end)
        clip = target.surface.get_clip()
        pad = max(px_h, 32)
        if (max(p0[0], p1[0]) + pad < clip.left or min(p0[0], p1[0]) - pad > clip.right or
                max(p0[1], p1[1]) + pad < clip.top or min(p0[1], p1[1]) - pad > clip.bottom):
            return
        image = _resolve_raw_image(name)
        if image is None:
            return
        tint_key = tuple(tint) if tint is not None else None
        alpha_bucket = _quantize_alpha(opacity)
        if isinstance(name, str) and name in _REPEATABLE_BEAMS:
            # Stamp one fixed-length rotated tile along the segment: O(1) cache entry regardless of length!
            tile_len = _quantize_dim(max(64, min(192, px_h * 5)))
            segments = max(2, min(20, math.ceil(px_w / max(32, tile_len - 8))))
            art = _scale_and_modulate(image, tile_len, px_h, tint_key, alpha_bucket)
            rotated, rdx, rdy = _rotated_trimmed_sprite(art, angle)
            rw, rh = rotated.get_size()
            ux = (p1[0] - p0[0]) / segments
            uy = (p1[1] - p0[1]) / segments
            for i in range(segments):
                cx = round(p0[0] + ux * (i + 0.5))
                cy = round(p0[1] + uy * (i + 0.5))
                left, top = cx + rdx, cy + rdy
                if left + rw > clip.left and left < clip.right and top + rh > clip.top and top < clip.bottom:
                    target.blit_pixels(rotated, (left, top))
            return
        segments = max(2, min(14, math.ceil(px_w / max(96, px_h * 3))))
        # Cap horizontal texture width before slicing to keep cache keys compact at 2K/4K.
        scaled_w = max(segments * 16, min(px_w, max(256, px_h * 12)))
        art = _scale_and_modulate(image, scaled_w, px_h, tint_key, alpha_bucket)
        slices = _rotated_beam_slices(art, angle, segments)
        ux = (p1[0] - p0[0]) / segments
        uy = (p1[1] - p0[1]) / segments
        for i, rotated in enumerate(slices):
            cx = round(p0[0] + ux * (i + 0.5))
            cy = round(p0[1] + uy * (i + 0.5))
            rw, rh = rotated.get_size()
            left, top = cx - rw // 2, cy - rh // 2
            if left + rw > clip.left and left < clip.right and top + rh > clip.top and top < clip.bottom:
                target.blit_pixels(rotated, (left, top))
        return
    effect_sprite(target, name, start[0] + dx / 2, start[1] + dy / 2, distance, height,
                  angle=angle, opacity=opacity, tint=tint)


def effect_trail(target, name, x, y, dx, dy, length, height, *, tint=None):
    speed = math.hypot(dx, dy)
    if speed:
        # Anchor the bright leading edge at the projectile, with most of the art behind it.
        x -= dx / speed * length * .33
        y -= dy / speed * length * .33
    angle = 5 * round(math.degrees(math.atan2(-dy, dx)) / 5)
    effect_sprite(target, name, x, y, length, height, angle=angle, tint=tint)


def draw_steam(target, x, floor, w, h, tick, *, active):
    # Several soft clouds rise at staggered intervals instead of stretching one
    # plume. Keep the animation discrete to reuse the effect scaling caches.
    step = (tick // 3) * 3
    height = h if active else min(42, h * .38)
    strength = 1 if active else .62
    effect_sprite(target, 'steam_puff', x, floor - height * .09,
                  w * .40 * strength, height * .22, opacity=180 if active else 112)
    count = 5 if active else 3
    for i in range(count):
        phase = ((step + i * (60 // count)) % 60) / 60
        width = w * (.30 + .52 * phase) * strength
        puff_height = min(height * .40, width * .68)
        drift = math.sin(i * 2.1 + step * .07) * w * .045 * phase
        opacity = (200 if active else 132) * min(1, (1 - phase) * 3)
        effect_sprite(target, 'steam_puff', x + drift, floor - height * (.15 + .64 * phase),
                      width, puff_height, opacity=opacity)
