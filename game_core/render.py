"""Draw in game coordinates on a higher resolution browser surface."""
from collections import OrderedDict
from functools import lru_cache
import sys

import pygame

from .asset_loader import scale_surface_cached


def scale_rect(rect, scale):
    resized = pygame.Rect(0, 0, round(rect.w * scale), round(rect.h * scale))
    resized.center = rect.center
    return resized


def scaled_surface(target, anchor, scale):
    """Scale one object's drawing around its unchanged world position."""
    if scale == 1:
        return target
    if not isinstance(target, RenderSurface):
        target = RenderSurface(target, target.get_size(), target.get_size(), (0, 0))
    pixels = target.point(anchor)
    factor = target.scale * scale
    view = RenderSurface(target.surface, target.logical_size,
                         (target.logical_size[0] * factor, target.logical_size[1] * factor),
                         (pixels[0] - round(anchor[0] * factor), pixels[1] - round(anchor[1] * factor)),
                         desktop_ui=target.desktop_ui, blit_flags=target.blit_flags)
    view._dirty_rows = target._dirty_rows
    view.tile = target.tile
    view._max_row = target._max_row
    view._max_col = target._max_col
    return view


def _scaled_static_image(image, size):
    return scale_surface_cached(image, size)


@lru_cache(maxsize=512)
def trim_transparent(image):
    bounds = image.get_bounding_rect()
    return (image.subsurface(bounds), bounds.x - image.get_width() // 2,
            bounds.y - image.get_height() // 2)


class RenderSurface:
    TILE = 48

    def __init__(self, surface, logical_size, view_size, offset, *, track_damage=False, desktop_ui=False,
                 blit_flags=0):
        self.surface = surface
        self.logical_size = logical_size
        self.view_size = view_size
        self.scale = view_size[0] / logical_size[0]
        self.offset = offset
        self._ox, self._oy = offset
        self.desktop_ui = desktop_ui
        self.blit_flags = blit_flags
        self.tile = 32 if not desktop_ui else self.TILE
        self._dirty_rows = ([0] * ((surface.get_height() + self.tile - 1) // self.tile)
                            if track_damage else None)
        self._max_row = (len(self._dirty_rows) - 1) if self._dirty_rows is not None else -1
        self._max_col = (surface.get_width() - 1) // self.tile
        self._previous_areas = []

    def get_size(self):
        return self.logical_size

    def project(self, viewport):
        target = RenderSurface(self.surface, self.logical_size, viewport.size, viewport.topleft,
                               desktop_ui=self.desktop_ui, blit_flags=self.blit_flags)
        target._dirty_rows = self._dirty_rows
        target.tile = self.tile
        target._max_row = self._max_row
        target._max_col = self._max_col
        return target

    def point(self, position):
        s = self.scale
        return round(position[0] * s) + self._ox, round(position[1] * s) + self._oy

    def length(self, value):
        return max(1, round(value * self.scale)) if value else 0

    def rect(self, rect):
        s = self.scale
        w, h = rect[2], rect[3]
        return (round(rect[0] * s) + self._ox, round(rect[1] * s) + self._oy,
                max(1, round(w * s)) if w else 0, max(1, round(h * s)) if h else 0)

    def blit(self, image, position, *, static=False, logical_size=None):
        width, height = logical_size or image.get_size()
        size = self.length(width), self.length(height)
        if min(size) == 0:
            return
        destination = self.point(position[:2])
        if not self.desktop_ui and not self.surface.get_clip().colliderect((*destination, *size)):
            return
        if size != image.get_size():
            image = (_scaled_static_image(image, size) if static
                     else pygame.transform.smoothscale(image, size))
        self.blit_pixels(image, destination)

    def mark(self, rect):
        rows = self._dirty_rows
        if rows is not None and rect:
            tile = self.tile
            left = rect.left // tile
            right = (rect.right - 1) // tile
            top = rect.top // tile
            bottom = (rect.bottom - 1) // tile
            max_row = self._max_row
            max_col = self._max_col
            if right < 0 or bottom < 0 or top > max_row or left > max_col:
                return rect
            if left < 0:
                left = 0
            if top < 0:
                top = 0
            if bottom > max_row:
                bottom = max_row
            if right > max_col:
                right = max_col
            mask = ((1 << (right - left + 1)) - 1) << left
            if top == bottom:
                rows[top] |= mask
            else:
                for row in range(top, bottom + 1):
                    rows[row] |= mask
        return rect

    def blit_pixels(self, image, position, area=None):
        self.mark(self.surface.blit(image, position, area, special_flags=self.blit_flags))

    def restore_background(self, target, background, margin_color='black'):
        bounds = background.get_rect(topleft=self.offset)
        if bounds == target.get_rect():
            for area in self._previous_areas:
                target.blit(background, area.topleft, area)
            return
        for area in self._previous_areas:
            if not bounds.contains(area):
                target.fill(margin_color, area)
            visible = area.clip(bounds)
            if visible:
                target.blit(background, visible.topleft, visible.move(-bounds.x, -bounds.y))

    def collect_damage(self):
        """Consume this frame's dirty tiles and retain the areas for restoration."""
        tile = self.tile
        bounds = self.surface.get_rect()
        self._previous_areas.clear()
        for row, mask in enumerate(self._dirty_rows):
            height = tile
            if mask:
                # Identical rows cover exactly the same pixels; merge their SDL calls.
                next_row = row + 1
                while next_row < len(self._dirty_rows) and self._dirty_rows[next_row] == mask:
                    self._dirty_rows[next_row] = 0
                    height += tile
                    next_row += 1
            while mask:
                low = mask & -mask
                left = low.bit_length() - 1
                shifted = mask >> left
                run = (~shifted & -~shifted).bit_length() - 1
                mask ^= ((1 << run) - 1) << left
                area = pygame.Rect(left * tile, row * tile, run * tile, height).clip(bounds)
                self._previous_areas.append(area)
            self._dirty_rows[row] = 0
        return self._previous_areas

    def composite_onto(self, target, *, offset=(0, 0), blit_flags=pygame.BLEND_ALPHA_SDL2):
        """Blend only touched tiles, then clear them for the next frame."""
        for area in self.collect_damage():
            destination = (area.x + offset[0], area.y + offset[1])
            target.blit(self.surface, destination, area, special_flags=blit_flags)
            self.surface.fill((0, 0, 0, 0), area)


class Draw:
    @staticmethod
    def circle(surface, color, position, radius, width=0):
        if isinstance(surface, RenderSurface):
            position, radius, width = surface.point(position), surface.length(radius), surface.length(width)
            return surface.mark(pygame.draw.circle(surface.surface, color, position, radius, width))
        return pygame.draw.circle(surface, color, position, radius, width)

    @staticmethod
    def rect(surface, color, rect, width=0, border_radius=0):
        if isinstance(surface, RenderSurface):
            rect, width = surface.rect(rect), surface.length(width)
            border_radius = surface.length(border_radius)
            return surface.mark(pygame.draw.rect(surface.surface, color, rect, width, border_radius))
        return pygame.draw.rect(surface, color, rect, width, border_radius)

    @staticmethod
    def ellipse(surface, color, rect, width=0):
        if isinstance(surface, RenderSurface):
            rect, width = surface.rect(rect), surface.length(width)
            return surface.mark(pygame.draw.ellipse(surface.surface, color, rect, width))
        return pygame.draw.ellipse(surface, color, rect, width)

    @staticmethod
    def polygon(surface, color, points, width=0):
        if isinstance(surface, RenderSurface):
            points, width = [surface.point(point) for point in points], surface.length(width)
            return surface.mark(pygame.draw.polygon(surface.surface, color, points, width))
        return pygame.draw.polygon(surface, color, points, width)

    @staticmethod
    def line(surface, color, start, end, width=1):
        if isinstance(surface, RenderSurface):
            start, end, width = surface.point(start), surface.point(end), surface.length(width)
            return surface.mark(pygame.draw.line(surface.surface, color, start, end, width))
        return pygame.draw.line(surface, color, start, end, width)

    @staticmethod
    def lines(surface, color, closed, points, width=1):
        if isinstance(surface, RenderSurface):
            points, width = [surface.point(point) for point in points], surface.length(width)
            return surface.mark(pygame.draw.lines(surface.surface, color, closed, points, width))
        return pygame.draw.lines(surface, color, closed, points, width)

    @staticmethod
    def arc(surface, color, rect, start, end, width=1):
        if isinstance(surface, RenderSurface):
            rect, width = surface.rect(rect), surface.length(width)
            return surface.mark(pygame.draw.arc(surface.surface, color, rect, start, end, width))
        return pygame.draw.arc(surface, color, rect, start, end, width)

    @staticmethod
    def aaline(surface, color, start, end):
        if isinstance(surface, RenderSurface):
            return Draw.line(surface, color, start, end)
        return pygame.draw.aaline(surface, color, start, end)


_EFFECT_BUFFER_LIMIT = 16 * 1024 ** 2 if sys.platform in ('emscripten', 'wasi') else 64 * 1024 ** 2
_EFFECT_BUFFERS = OrderedDict()
_effect_buffer_bytes = 0
_clean_effect_buffers = set()
_active_effect_buffers = set()


def _effect_buffer(size):
    global _effect_buffer_bytes
    cached = _EFFECT_BUFFERS.get(size)
    if cached is not None:
        _EFFECT_BUFFERS.move_to_end(size)
        return cached
    surf = pygame.Surface(size, pygame.SRCALPHA)
    if pygame.display.get_surface() is not None:
        try:
            surf = surf.convert_alpha()
        except pygame.error:
            pass
    cost = surf.get_pitch() * surf.get_height()
    if cost <= _EFFECT_BUFFER_LIMIT:
        while _effect_buffer_bytes + cost > _EFFECT_BUFFER_LIMIT and _EFFECT_BUFFERS:
            old_key, old = _EFFECT_BUFFERS.popitem(last=False)
            if id(old) in _active_effect_buffers:
                _EFFECT_BUFFERS[old_key] = old
                break
            _effect_buffer_bytes -= old.get_pitch() * old.get_height()
            _clean_effect_buffers.discard(id(old))
        _EFFECT_BUFFERS[size] = surf
        _effect_buffer_bytes += cost
    return surf


def _bucket_size(pixels):
    # Bucket backing dimensions to multiples of 64 px so pulsing/varying effects reuse buffers.
    return tuple(((max(1, edge) + 63) & ~63) for edge in pixels)


def effect_layer(target, size, *, capacity=None):
    """Keep effect coordinates logical while drawing into physical pixels."""
    size = (max(1, size[0]), max(1, size[1]))
    if not isinstance(target, RenderSurface):
        return pygame.Surface((round(size[0]), round(size[1])), pygame.SRCALPHA)
    pixels = tuple(max(1, target.length(value)) for value in size)
    if capacity is None:
        bucket = _bucket_size(pixels)
        backing = _effect_buffer(bucket)
    else:
        # Pulsing effects use only their current rectangle of a stable backing surface.
        cap_pixels = tuple(max(pixel, target.length(value)) for pixel, value in zip(pixels, capacity))
        backing = _effect_buffer(cap_pixels)
    key = id(backing)
    sparse = pixels[0] * pixels[1] >= 128 * 128
    if key in _active_effect_buffers:
        buffer = pygame.Surface(pixels, pygame.SRCALPHA)
        backing_key = None
    else:
        buffer = backing if backing.get_size() == pixels else backing.subsurface((0, 0, *pixels))
        backing_key = key
        if sparse:
            _active_effect_buffers.add(key)
            if key not in _clean_effect_buffers:
                backing.fill((0, 0, 0, 0))
            _clean_effect_buffers.discard(key)
        else:
            buffer.fill((0, 0, 0, 0))
            _clean_effect_buffers.discard(key)
    layer = RenderSurface(buffer, size, pixels, (0, 0), track_damage=sparse)
    layer._effect_backing_key = backing_key
    return layer


def blit_effects(target, layer, positions):
    positions = tuple(positions)
    if isinstance(layer, RenderSurface):
        backing_key = getattr(layer, '_effect_backing_key', None)
        if layer._dirty_rows is not None:
            clip = target.surface.get_clip()
            areas = layer.collect_damage()
            for position in positions:
                dest_x, dest_y = target.point(position)
                for area in areas:
                    dx, dy = dest_x + area.x, dest_y + area.y
                    if clip.colliderect(dx, dy, area.w, area.h):
                        target.blit_pixels(layer.surface, (dx, dy), area)
            for area in areas:
                layer.surface.fill((0, 0, 0, 0), area)
            if backing_key is not None:
                _active_effect_buffers.discard(backing_key)
                _clean_effect_buffers.add(backing_key)
        else:
            for position in positions:
                target.blit_pixels(layer.surface, target.point(position))
            if backing_key is not None:
                _active_effect_buffers.discard(backing_key)
    else:
        for position in positions:
            target.blit(layer, position)


def blit_effect(target, layer, position):
    blit_effects(target, layer, (position,))
