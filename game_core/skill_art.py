"""Texture helpers for skills whose positions and hit areas come from combat state."""
from functools import lru_cache
import math

import pygame

from .asset_loader import image_asset, scale_surface_cached
from .render import RenderSurface


def skill_image(name):
    return image_asset(f'effects/skills/{name}.png', shared_art=True)


def _target(surface):
    if isinstance(surface, RenderSurface):
        return surface.surface, surface.point, surface.length, surface.blit_pixels
    return surface, lambda point: tuple(map(round, point)), round, surface.blit


def _blit(blit, image, position, opacity, area=None):
    if opacity == 255:
        blit(image, position, area)
        return
    alpha = image.get_alpha()
    image.set_alpha(opacity)
    try:
        blit(image, position, area)
    finally:
        image.set_alpha(alpha)


@lru_cache(maxsize=96)
def _small_rotation(image, angle):
    return pygame.transform.rotate(image, angle)


def draw_sprite(surface, image, center, size, *, angle=0, opacity=255):
    if opacity <= 0 or min(size) <= 0:
        return
    canvas, point, length, blit = _target(surface)
    pixels = tuple(max(1, length(edge)) for edge in size)
    center = point(center)
    rect = pygame.Rect((0, 0), pixels)
    rect.center = center
    # Rotated sprites may extend beyond their original rectangle.
    if angle:
        radius = math.ceil(math.hypot(*pixels) / 2)
        bounds = pygame.Rect(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)
    else:
        bounds = rect
    if not canvas.get_clip().colliderect(bounds):
        return
    if not angle and pixels[0] * pixels[1] > canvas.get_width() * canvas.get_height():
        draw_region(surface, image, rect, bounds.clip(canvas.get_clip()), opacity=opacity)
        return
    art = scale_surface_cached(image, pixels)
    if angle:
        rotate = _small_rotation if max(pixels) <= 196 else pygame.transform.rotate
        art = rotate(art, angle)
    _blit(blit, art, art.get_rect(center=center).topleft, opacity)


def skill_sprite(surface, name, center, size, *, angle=0, opacity=255):
    image = skill_image(name)
    if image is None:
        return False
    draw_sprite(surface, image, center, size, angle=angle, opacity=opacity)
    return True


@lru_cache(maxsize=1)
def _radiation_turn(image):
    # These rows bracket a full turn of the helix with matching ends.
    height = image.get_height()
    top, bottom = round(height * 418 / 1024), round(height * 584 / 1024)
    return image.subsurface((0, top, image.get_width(), max(1, bottom - top)))


def draw_radiation_flow(surface, path, width, age, *, opacity=255):
    """Scroll a fixed-width beam along the top-to-muzzle path."""
    image = skill_image('radiation-beam')
    if image is None:
        return False
    canvas, point, length, blit = _target(surface)
    knots = [point(position) for position in path]
    bottom = knots[-1][1]
    clip = canvas.get_clip()
    if opacity <= 0 or bottom <= clip.top or knots[0][1] >= clip.bottom:
        return True
    pixels = max(1, length(width))
    period = max(1, length(112))
    tile = scale_surface_cached(_radiation_turn(image), (pixels, period))
    phase = length(age * .46) - bottom
    for (x, y), (next_x, next_y) in zip(knots, knots[1:]):
        row, stop = max(y, clip.top), min(next_y, clip.bottom)
        if row >= stop:
            continue
        dx, dy = next_x - x, next_y - y
        slope = dx / dy
        # Reuse the same texture rows. Group only rows that move at most a pixel horizontally.
        step = max(1, dy // abs(dx)) if dx else period
        while row < stop:
            source_y = (row + phase) % period
            depth = min(step, stop - row, period - source_y)
            left = round(x + (row + depth / 2 - y) * slope) - pixels // 2
            if left < clip.right and left + pixels > clip.left:
                _blit(blit, tile, (left, row), opacity, (0, source_y, pixels, depth))
            row += depth
    return True


def draw_region(surface, image, dest, visible, *, opacity=255, clips=None):
    """Sample just the visible portion of a large, axis-aligned image in pixel coordinates."""
    if not visible or opacity <= 0:
        return
    sx, sy = image.get_width() / dest.w, image.get_height() / dest.h
    left, top = int((visible.left - dest.left) * sx), int((visible.top - dest.top) * sy)
    right = min(image.get_width(), math.ceil((visible.right - dest.left) * sx))
    bottom = min(image.get_height(), math.ceil((visible.bottom - dest.top) * sy))
    patch = image.subsurface((left, top, max(1, right - left), max(1, bottom - top)))
    if not patch.get_bounding_rect():
        return
    art = pygame.transform.smoothscale(patch, visible.size)
    blit = surface.blit_pixels if isinstance(surface, RenderSurface) else surface.blit
    if clips is None:
        _blit(blit, art, visible.topleft, opacity)
        return
    # All clips sample the same raster. Moving between bands does not change the filtering.
    for clip in clips:
        area = clip.move(-visible.x, -visible.y)
        mask_bounds = art.subsurface(area).get_bounding_rect()
        if mask_bounds:
            _blit(blit, art, (clip.x + mask_bounds.x, clip.y + mask_bounds.y), opacity,
                  mask_bounds.move(area.x, area.y))


def skill_strip(surface, name, start, end, width, *, vertical=False, opacity=255):
    """Place a strip between two world positions. Vertical source images run top to bottom."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    angle = round(math.degrees(math.atan2(-dy, dx)))
    size = (width, length) if vertical else (length, width)
    if vertical:
        angle += 90
    center = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    return skill_sprite(surface, name, center, size, angle=angle % 360, opacity=opacity)


@lru_cache(maxsize=8)
def _ribbon_sections(image, count, vertical):
    if not vertical:
        image = pygame.transform.rotate(image, -90)
    height = image.get_height()
    sections = []
    for index in range(count):
        first, last = index * height // count, (index + 1) * height // count
        strip = image.subsurface((0, first, image.get_width(), last - first))
        bounds = strip.get_bounding_rect(min_alpha=8)
        if bounds:
            strip = strip.subsurface((bounds.x, 0, bounds.w, strip.get_height()))
        sections.append(strip)
    return sections


@lru_cache(maxsize=4)
def _straight_ribbon(image):
    """Center each row of the painted curve before mapping it to a live path."""
    width, height = image.get_size()
    texture = pygame.Surface((min(144, width), height), pygame.SRCALPHA)
    for y in range(height):
        row = image.subsurface((0, y, width, 1))
        bounds = row.get_bounding_rect(min_alpha=8)
        if bounds:
            bounds = bounds.inflate(4, 0).clip(row.get_rect())
            strip = pygame.transform.smoothscale(row.subsurface(bounds), (texture.get_width(), 1))
            texture.blit(strip, (0, y))
    return texture


def _draw_ribbon_rows(surface, image, points, opacity):
    canvas, point, length, blit = _target(surface)
    knots = [(*point((x, y)), length(radius)) for x, y, radius in points]
    top, bottom = knots[0][1], knots[-1][1]
    height = bottom - top
    if height <= 0 or opacity <= 0:
        return
    clip = canvas.get_clip()
    if bottom <= clip.top or top >= clip.bottom:
        return
    art = _straight_ribbon(image)
    texture = scale_surface_cached(art, (art.get_width(), height))
    for (x, y, radius), (nx, ny, next_radius) in zip(knots, knots[1:]):
        dy = ny - y
        first, stop = max(y, clip.top), min(ny, clip.bottom)
        if first >= stop:
            continue
        dx = nx - x
        step = max(1, min(4, int(4 / (1 + abs(dx) / dy))))
        for row in range(first, stop, step):
            depth = min(step, stop - row)
            progress = (row + depth / 2 - y) / dy
            width = max(1, round(2 * (radius + (next_radius - radius) * progress)))
            left = round(x + dx * progress) - width // 2
            if left >= clip.right or left + width <= clip.left:
                continue
            strip = texture.subsurface((0, row - top, texture.get_width(), depth))
            strip = pygame.transform.smoothscale(strip, (width, depth))
            _blit(blit, strip, (left, row), opacity)


def skill_ribbon(surface, name, points, *, vertical=True, opacity=255):
    """Bend a long texture along the same centerline used for contact tests."""
    image = skill_image(name)
    if image is None:
        return False
    if len(points) > 1 and vertical and all(a[1] < b[1] for a, b in zip(points, points[1:])):
        _draw_ribbon_rows(surface, image, points, opacity)
        return True
    for strip, start, end in zip(_ribbon_sections(image, len(points) - 1, vertical), points, points[1:]):
        x, y, radius = start
        nx, ny, next_radius = end
        distance = math.hypot(nx - x, ny - y)
        if distance:
            thickness = radius + next_radius
            angle = round(math.degrees(math.atan2(nx - x, ny - y)))
            # A little overlap keeps the joints closed as adjacent segments rotate.
            size = thickness, distance + min(5, thickness * .15)
            draw_sprite(surface, strip, ((x + nx) / 2, (y + ny) / 2), size,
                        angle=angle, opacity=opacity)
    return True


def skill_wall(surface, name, rect, gaps):
    image = skill_image(name)
    if image is None:
        return False
    canvas, point, length, blit = _target(surface)
    dest = pygame.Rect(point(rect.topleft), (length(rect.w), length(rect.h)))
    if not canvas.get_clip().colliderect(dest):
        return True
    art = scale_surface_cached(image, dest.size)
    left = 0
    # Each collision gap excludes its actual horizontal span, including overlaps.
    intervals = sorted((point((x - radius, 0))[0] - dest.x, point((x + radius, 0))[0] - dest.x)
                       for x, radius in gaps)
    for start, end in [*intervals, (dest.w, dest.w)]:
        stop = min(dest.w, start)
        if stop > left:
            area = pygame.Rect(left, 0, stop - left, dest.h)
            blit(art, (dest.x + left, dest.y), area)
        left = max(left, end)
    return True
