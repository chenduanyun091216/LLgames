"""PNG sprites for evacuation effects in either screen or world coordinates."""
from functools import lru_cache
import math

import pygame

from ...asset_loader import image_asset, scale_surface_cached


@lru_cache(maxsize=192)
def tinted_sprite(image, tint):
    colored = image.copy()
    colored.fill(tint, special_flags=pygame.BLEND_RGB_MULT)
    return colored


@lru_cache(maxsize=768)
def rotated_sprite(image, angle):
    return pygame.transform.rotate(image, angle)


@lru_cache(maxsize=768)
def _rotated_trimmed_sprite(image, angle):
    rotated = pygame.transform.rotate(image, angle)
    bounds = rotated.get_bounding_rect()
    if bounds and bounds.size != rotated.get_size():
        trimmed = rotated.subsurface(bounds).copy()
        return trimmed, bounds.x - rotated.get_width() // 2, bounds.y - rotated.get_height() // 2
    return rotated, -rotated.get_width() // 2, -rotated.get_height() // 2


@lru_cache(maxsize=768)
def _alpha_sprite(image, alpha_bucket):
    # Bake opacity into per-pixel alpha so SDL2 stays on its SIMD blitter instead of
    # falling back to scalar blending on combined SRCALPHA + surface alpha.
    faded = image.copy()
    faded.fill((255, 255, 255, alpha_bucket), special_flags=pygame.BLEND_RGBA_MULT)
    return faded


@lru_cache(maxsize=256)
def _rotated_beam_slices(image, angle, segments):
    """Rotate a long horizontal beam in small overlapping slices to avoid giant empty canvases."""
    src_w, src_h = image.get_size()
    overlap = 2
    slices = []
    for i in range(segments):
        first = min(src_w - 1, max(0, i * src_w // segments - (overlap if i else 0)))
        last = min(src_w, max(first + 1, (i + 1) * src_w // segments + (overlap if i < segments - 1 else 0)))
        slice_surf = image.subsurface((first, 0, last - first, src_h))
        slices.append(pygame.transform.rotate(slice_surf, angle))
    return tuple(slices)


def _quantize_dim(value):
    if value <= 48:
        return max(1, (value + 1) // 2 * 2)
    if value <= 160:
        return max(2, (value + 2) // 4 * 4)
    return max(4, (value + 4) // 8 * 8)


def _resolve_image(name, tint):
    if isinstance(name, pygame.Surface):
        image = name
    else:
        path = name if name.endswith('.png') else f'modes/run_gun/effects/{name}.png'
        image = image_asset(path)
    if image is None:
        return None
    if tint is not None:
        image = tinted_sprite(image, tuple(tint))
    return image


def effect_sprite(target, name, x, y, w, h, *, angle=0, opacity=255, tint=None):
    if opacity <= 0:
        return
    width, height = _quantize_dim(target.length(w)), _quantize_dim(target.length(h))
    px, py = target.point((x, y))
    radius = math.hypot(width, height) / 2 if angle else max(width, height) / 2
    if not (-radius <= px <= target.surface.get_width() + radius and
            -radius <= py <= target.surface.get_height() + radius):
        return
    image = _resolve_image(name, tint)
    if image is None:
        return
    image = scale_surface_cached(image, (width, height))
    if opacity < 248:
        alpha_bucket = max(16, min(240, round(opacity / 16) * 16))
        # Fade before rotating for medium/large sprites so spinning effects (fire shield,
        # prism aura) fade once per size instead of once per rotated angle.
        if not angle or max(width, height) >= 64:
            image = _alpha_sprite(image, alpha_bucket)
            alpha_bucket = 255
    else:
        alpha_bucket = 255
    if angle:
        angle = (3 * round((angle % 360) / 3)) % 360
        if angle:
            if angle % 90 == 0 or max(width, height) <= 640:
                if alpha_bucket == 255:
                    trimmed, dx, dy = _rotated_trimmed_sprite(image, angle)
                    target.blit_pixels(trimmed, (px + dx, py + dy))
                    return
                image = rotated_sprite(image, angle)
            else:
                image = pygame.transform.rotate(image, angle)
    if alpha_bucket < 255:
        image = _alpha_sprite(image, alpha_bucket)
    target.blit_pixels(image, image.get_rect(center=(px, py)))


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
    # For long angled beams, slice into compact cached segments so rotated bounding boxes
    # hug the beam tightly instead of allocating/blitting multi-megapixel empty rectangles.
    if angle % 90 != 0 and px_w > 240 and px_w > px_h * 3:
        p0 = target.point(start)
        p1 = target.point(end)
        clip = target.surface.get_clip()
        pad = max(px_h, 32)
        if (max(p0[0], p1[0]) + pad < clip.left or min(p0[0], p1[0]) - pad > clip.right or
                max(p0[1], p1[1]) + pad < clip.top or min(p0[1], p1[1]) - pad > clip.bottom):
            return
        image = _resolve_image(name, tint)
        if image is None:
            return
        base_len = min(px_w, max(160, px_h * 6))
        segments = max(2, min(16, math.ceil(px_w / max(96, px_h * 3))))
        # Scale the beam to a compact horizontal length (preserving endcaps & texture)
        # only when slices are smaller than the full beam; otherwise scale to px_w.
        scaled_w = max(segments * 16, min(px_w, max(px_w, base_len)))
        art = scale_surface_cached(image, (scaled_w, px_h))
        if opacity < 248:
            alpha_bucket = max(16, min(240, round(opacity / 16) * 16))
            art = _alpha_sprite(art, alpha_bucket)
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
    step = (tick // 3) * 3
    swell = .92 + .08 * math.sin(step * .18)
    height = h * swell if active else min(42, h * .38) * swell
    width = w * (.96 + .06 * math.sin(step * .23)) if active else w * .48
    if active:
        drift = 4 * math.sin(step * .15)
        effect_sprite(target, 'steam', x + drift, floor - height * .52, width, height, opacity=228)
        effect_sprite(target, 'steam', x - drift * .6, floor - height * .28, width * 1.08, height * .46, opacity=155)
    else:
        effect_sprite(target, 'steam', x, floor - height * .5, width, height, opacity=152)
