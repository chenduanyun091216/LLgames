"""Texture helpers for skills whose positions and hit areas come from combat state."""
from collections import OrderedDict
from functools import lru_cache
import math
import sys

import pygame

from .asset_loader import image_asset, scale_surface_cached
from .render import RenderSurface, trim_transparent


_BROWSER = sys.platform in ('emscripten', 'wasi')


def skill_image(name):
    return image_asset(f'effects/skills/{name}.png', shared_art=True)


def _target(surface):
    if isinstance(surface, RenderSurface):
        return surface.surface, surface.point, surface.length, surface.blit_pixels
    return surface, lambda point: tuple(map(round, point)), round, surface.blit


def _blit(blit, image, position, opacity, area=None):
    if opacity >= 255:
        blit(image, position, area)
        return
    if opacity <= 0:
        return
    alpha = image.get_alpha()
    image.set_alpha(opacity)
    try:
        blit(image, position, area)
    finally:
        image.set_alpha(alpha)


_ROTATE_CACHE_LIMIT = (32 if _BROWSER else 128) * 1024 ** 2
_ROTATED_CACHE = OrderedDict()
_rotated_cache_bytes = 0

_FADE_CACHE_LIMIT = (32 if _BROWSER else 96) * 1024 ** 2
_FADED_CACHE = OrderedDict()
_faded_cache_bytes = 0


def _quantize_opacity(opacity):
    if opacity >= 248:
        return 255
    return max(0, round(opacity / 16) * 16)


def _fade_cached(image, opacity):
    global _faded_cache_bytes
    q_opacity = _quantize_opacity(opacity)
    if q_opacity >= 255:
        return image, 255
    if q_opacity <= 0:
        return None, 0
    key = (image, q_opacity)
    cached = _FADED_CACHE.get(key)
    if cached is not None:
        _FADED_CACHE.move_to_end(key)
        return cached, 255
    faded = _pre_fade(image, q_opacity)
    cost = faded.get_pitch() * faded.get_height()
    if cost <= _FADE_CACHE_LIMIT:
        while _faded_cache_bytes + cost > _FADE_CACHE_LIMIT:
            _, old = _FADED_CACHE.popitem(last=False)
            _faded_cache_bytes -= old.get_pitch() * old.get_height()
        _FADED_CACHE[key] = faded
        _faded_cache_bytes += cost
    return faded, 255


def _store_rotated(key, value, cost):
    global _rotated_cache_bytes
    if cost <= _ROTATE_CACHE_LIMIT:
        while _rotated_cache_bytes + cost > _ROTATE_CACHE_LIMIT:
            _, (old_val, old_cost) = _ROTATED_CACHE.popitem(last=False)
            _rotated_cache_bytes -= old_cost
        _ROTATED_CACHE[key] = (value, cost)
        _rotated_cache_bytes += cost
    return value


def _rotate_cached(image, angle):
    key = ('s', image, angle)
    entry = _ROTATED_CACHE.get(key)
    if entry is not None:
        _ROTATED_CACHE.move_to_end(key)
        return entry[0]
    rotated = pygame.transform.rotate(image, angle)
    cost = rotated.get_pitch() * rotated.get_height()
    return _store_rotated(key, rotated, cost)


def _rotate_trimmed_cached(image, angle):
    """Rotate and crop dead transparent corners (up to 50% smaller on circular art)."""
    key = ('t', image, angle)
    entry = _ROTATED_CACHE.get(key)
    if entry is not None:
        _ROTATED_CACHE.move_to_end(key)
        return entry[0]
    rotated = pygame.transform.rotate(image, angle)
    bounds = rotated.get_bounding_rect()
    if bounds and bounds.size != rotated.get_size():
        trimmed = rotated.subsurface(bounds).copy()
        dx = bounds.x - rotated.get_width() // 2
        dy = bounds.y - rotated.get_height() // 2
    else:
        trimmed = rotated
        dx = -rotated.get_width() // 2
        dy = -rotated.get_height() // 2
    cost = trimmed.get_pitch() * trimmed.get_height()
    return _store_rotated(key, (trimmed, dx, dy), cost)


def _rotate_strip_slices_cached(image, angle, segments, vertical):
    key = ('slices', image, angle, segments, vertical)
    entry = _ROTATED_CACHE.get(key)
    if entry is not None:
        _ROTATED_CACHE.move_to_end(key)
        return entry[0]
    src_w, src_h = image.get_size()
    overlap = 2
    slices = []
    cost = 0
    for i in range(segments):
        if vertical:
            first = min(src_h - 1, max(0, i * src_h // segments - (overlap if i else 0)))
            last = min(src_h, max(first + 1, (i + 1) * src_h // segments + (overlap if i < segments - 1 else 0)))
            slice_surf = image.subsurface((0, first, src_w, last - first))
        else:
            first = min(src_w - 1, max(0, i * src_w // segments - (overlap if i else 0)))
            last = min(src_w, max(first + 1, (i + 1) * src_w // segments + (overlap if i < segments - 1 else 0)))
            slice_surf = image.subsurface((first, 0, last - first, src_h))
        rotated = pygame.transform.rotate(slice_surf, angle)
        cost += rotated.get_pitch() * rotated.get_height()
        slices.append(rotated)
    return _store_rotated(key, tuple(slices), cost)


def _pre_fade(image, opacity):
    faded = image.copy()
    faded.fill((255, 255, 255, opacity), special_flags=pygame.BLEND_RGBA_MULT)
    return faded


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
    if 0 < opacity < 248 and pixels[0] * pixels[1] >= 4096:
        # Fade the smaller unrotated base before rotating so constant-opacity spinning
        # sprites (fire armor, magnetic vortex) run _pre_fade once instead of 30-40x.
        faded, opacity = _fade_cached(art, opacity)
        if faded is None:
            return
        art = faded
    if angle:
        if max(pixels) <= 1024:
            art, dx, dy = _rotate_trimmed_cached(art, angle)
            _blit(blit, art, (center[0] + dx, center[1] + dy), opacity)
            return
        art = pygame.transform.rotate(art, angle)
        _blit(blit, art, art.get_rect(center=center).topleft, opacity)
        return
    trimmed, dx, dy = trim_transparent(art)
    if trimmed.get_width() and trimmed.get_height():
        _blit(blit, trimmed, (center[0] + dx, center[1] + dy), opacity)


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
    rendered = isinstance(surface, RenderSurface)
    knots = [point(position) for position in path]
    bottom = knots[-1][1]
    clip = canvas.get_clip()
    if opacity <= 0 or bottom <= clip.top or knots[0][1] >= clip.bottom:
        return True
    pixels = max(1, length(width))
    period = max(1, length(112))
    tile = scale_surface_cached(_radiation_turn(image), (pixels, period))
    blit_opacity = 255
    if opacity < 255:
        tile, blit_opacity = _fade_cached(tile, opacity)
        if tile is None:
            return True
    phase = length(age * .46) - bottom
    prev_alpha = tile.get_alpha()
    if blit_opacity != 255:
        tile.set_alpha(blit_opacity)
    blit_flags = surface.blit_flags if rendered else 0
    raw_blit = canvas.blit
    try:
        for (x, y), (next_x, next_y) in zip(knots, knots[1:]):
            row, stop = max(y, clip.top), min(next_y, clip.bottom)
            if row >= stop:
                continue
            dx, dy = next_x - x, next_y - y
            slope = dx / dy
            # Reuse the same texture rows. Group only rows that move at most a pixel horizontally.
            step = max(1, dy // abs(dx)) if dx else period
            min_left = clip.right
            max_right = clip.left
            seg_top = row
            while row < stop:
                source_y = (row + phase) % period
                depth = min(step, stop - row, period - source_y)
                left = round(x + (row + depth / 2 - y) * slope) - pixels // 2
                if left < clip.right and left + pixels > clip.left:
                    if rendered:
                        raw_blit(tile, (left, row), (0, source_y, pixels, depth), special_flags=blit_flags)
                        if left < min_left:
                            min_left = left
                        if left + pixels > max_right:
                            max_right = left + pixels
                    else:
                        blit(tile, (left, row), (0, source_y, pixels, depth))
                row += depth
            if rendered and min_left < max_right:
                bounds = pygame.Rect(min_left, seg_top, max_right - min_left, stop - seg_top).clip(clip)
                if bounds:
                    surface.mark(bounds)
    finally:
        if blit_opacity != 255:
            tile.set_alpha(prev_alpha)
    return True


def draw_region(surface, image, dest, visible, *, opacity=255, clips=None):
    """Sample just the visible portion of a large, axis-aligned image in pixel coordinates."""
    if not visible or opacity <= 0 or dest.w <= 0 or dest.h <= 0:
        return
    img_w, img_h = image.get_size()
    if img_w <= 0 or img_h <= 0:
        return
    sx, sy = img_w / dest.w, img_h / dest.h
    blit = surface.blit_pixels if isinstance(surface, RenderSurface) else surface.blit
    # On large 2K/4K waves with ring clips, scale only the clip strips instead of the empty interior.
    if clips is not None and visible.w * visible.h > 500_000:
        for clip in clips:
            if not clip:
                continue
            c_left = max(0, int((clip.left - dest.left) * sx))
            c_top = max(0, int((clip.top - dest.top) * sy))
            c_right = min(img_w, math.ceil((clip.right - dest.left) * sx))
            c_bottom = min(img_h, math.ceil((clip.bottom - dest.top) * sy))
            if c_right <= c_left or c_bottom <= c_top:
                continue
            sub = image.subsurface((c_left, c_top, c_right - c_left, c_bottom - c_top))
            if not sub.get_bounding_rect():
                continue
            use_fast = clip.w > sub.get_width() * 1.25 or clip.h > sub.get_height() * 1.25
            art = (pygame.transform.scale(sub, clip.size) if use_fast
                   else pygame.transform.smoothscale(sub, clip.size))
            _blit(blit, art, clip.topleft, opacity)
        return
    left = max(0, min(img_w - 1, int((visible.left - dest.left) * sx)))
    top = max(0, min(img_h - 1, int((visible.top - dest.top) * sy)))
    right = max(left + 1, min(img_w, math.ceil((visible.right - dest.left) * sx)))
    bottom = max(top + 1, min(img_h, math.ceil((visible.bottom - dest.top) * sy)))
    patch = image.subsurface((left, top, right - left, bottom - top))
    if not patch.get_bounding_rect():
        return
    art = pygame.transform.smoothscale(patch, visible.size)
    if clips is None:
        _blit(blit, art, visible.topleft, opacity)
        return
    # All clips sample the same raster. Moving between bands does not change the filtering.
    art_rect = art.get_rect()
    for clip in clips:
        area = clip.move(-visible.x, -visible.y).clip(art_rect)
        if not area:
            continue
        mask_bounds = art.subsurface(area).get_bounding_rect()
        if mask_bounds:
            _blit(blit, art, (visible.x + area.x + mask_bounds.x, visible.y + area.y + mask_bounds.y), opacity,
                  mask_bounds.move(area.x, area.y))


_REPEATABLE_STRIPS = frozenset((
    'emp-link', 'lightning-chain', 'ice-link', 'mecha-link', 'puffer-link', 'crab-shield', 'dash-trail',
))


def skill_strip(surface, name, start, end, width, *, vertical=False, opacity=255):
    """Place a strip between two world positions. Vertical source images run top to bottom."""
    if opacity <= 0 or width <= 0:
        return True
    image = skill_image(name)
    if image is None:
        return False
    dx, dy = end[0] - start[0], end[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist <= 0:
        return True
    angle_step = 2
    angle = round(math.degrees(math.atan2(-dy, dx)) / angle_step) * angle_step
    if vertical:
        angle += 90
    angle %= 360
    dist_step = 16
    width_step = 6 if width > 16 else 4
    q_dist = max(8, round(dist / dist_step) * dist_step)
    q_width = max(4, round(width / width_step) * width_step)
    size = (q_width, q_dist) if vertical else (q_dist, q_width)
    center = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    # Cache full-opacity rotated tiles independent of opacity and target distance so
    # bolts track smoothly without angle/opacity popping or rotation cache spikes.
    if angle and dist > width * 2:
        canvas, point, length, blit = _target(surface)
        pixels = tuple(max(1, length(edge)) for edge in size)
        pos = point(center)
        radius = math.ceil(math.hypot(*pixels) / 2)
        bounds = pygame.Rect(pos[0] - radius, pos[1] - radius, 2 * radius, 2 * radius)
        clip = canvas.get_clip()
        if not clip.colliderect(bounds):
            return True
        major = pixels[1] if vertical else pixels[0]
        diagonal = abs(math.sin(math.radians(angle * 2))) > 0.18
        if diagonal and major > 256 and name in _REPEATABLE_STRIPS:
            tile_len = max(32, round(q_width * 2.0 / 8) * 8)
            tile_px = (max(1, length(q_width)), max(2, length(tile_len * 2))) if vertical else (max(2, length(tile_len * 2)), max(1, length(q_width)))
            tile_art = scale_surface_cached(image, tile_px)
            slices = _rotate_strip_slices_cached(tile_art, angle, 2, vertical)
            blit_opacity = opacity
            if 0 < opacity < 248:
                faded_slices = []
                for s_img in slices:
                    f_img, blit_opacity = _fade_cached(s_img, opacity)
                    if f_img is None:
                        return True
                    faded_slices.append(f_img)
                slices = tuple(faded_slices)
            p0, p1 = point(start), point(end)
            pdx, pdy = p1[0] - p0[0], p1[1] - p0[1]
            pdist = math.hypot(pdx, pdy)
            if pdist <= 0:
                return True
            ux, uy = pdx / pdist, pdy / pdist
            stride = max(1, length(tile_len))
            half = stride * 0.5
            # Stamp at fixed world stride from start, anchoring the last tile cleanly at end.
            offset = half
            index = 0
            last_center = pdist - half
            while offset < last_center:
                rotated = slices[index & 1]
                cx = round(p0[0] + ux * offset)
                cy = round(p0[1] + uy * offset)
                rw, rh = rotated.get_size()
                left, top = cx - rw // 2, cy - rh // 2
                if left + rw > clip.left and left < clip.right and top + rh > clip.top and top < clip.bottom:
                    _blit(blit, rotated, (left, top), blit_opacity)
                offset += stride
                index += 1
            rotated = slices[index & 1]
            end_offset = max(half, last_center)
            cx = round(p0[0] + ux * end_offset)
            cy = round(p0[1] + uy * end_offset)
            rw, rh = rotated.get_size()
            left, top = cx - rw // 2, cy - rh // 2
            if left + rw > clip.left and left < clip.right and top + rh > clip.top and top < clip.bottom:
                _blit(blit, rotated, (left, top), blit_opacity)
            return True
        art = scale_surface_cached(image, pixels)
        segments = max(2, min(8, math.ceil(dist / 120))) if (diagonal and major > 256) else 1
        if segments == 1:
            rotated = _rotate_cached(art, angle)
            blit_opacity = opacity
            if 0 < opacity < 248 and rotated.get_width() * rotated.get_height() >= 4096:
                rotated, blit_opacity = _fade_cached(rotated, opacity)
                if rotated is None:
                    return True
            _blit(blit, rotated, rotated.get_rect(center=pos).topleft, blit_opacity)
            return True
        p0, p1 = point(start), point(end)
        ux, uy = (p1[0] - p0[0]) / segments, (p1[1] - p0[1]) / segments
        slices = _rotate_strip_slices_cached(art, angle, segments, vertical)
        blit_opacity = opacity
        if 0 < opacity < 248:
            faded_slices = []
            for s_img in slices:
                f_img, blit_opacity = _fade_cached(s_img, opacity)
                if f_img is None:
                    return True
                faded_slices.append(f_img)
            slices = tuple(faded_slices)
        for i, rotated in enumerate(slices):
            cx = round(p0[0] + ux * (i + 0.5))
            cy = round(p0[1] + uy * (i + 0.5))
            rw, rh = rotated.get_size()
            left, top = cx - rw // 2, cy - rh // 2
            if left + rw <= clip.left or left >= clip.right or top + rh <= clip.top or top >= clip.bottom:
                continue
            _blit(blit, rotated, (left, top), blit_opacity)
        return True
    draw_sprite(surface, image, center, size, angle=angle, opacity=opacity)
    return True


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


@lru_cache(maxsize=24)
def _tapered_ribbon(art, height, profile):
    """Pre-render a tapered vertical ribbon once per (texture, height, radius profile)."""
    max_w = max(1, max(w for _, w in profile))
    tapered = pygame.Surface((max_w, height), pygame.SRCALPHA)
    texture = scale_surface_cached(art, (art.get_width(), height))
    tex_w = texture.get_width()
    for (y0, w0), (y1, w1) in zip(profile, profile[1:]):
        dy = y1 - y0
        if dy <= 0:
            continue
        if w0 == w1:
            strip = pygame.transform.smoothscale(texture.subsurface((0, y0, tex_w, dy)), (w0, dy))
            tapered.blit(strip, ((max_w - w0) // 2, y0))
        else:
            step = 2
            for row in range(y0, y1, step):
                depth = min(step, y1 - row)
                progress = (row + depth / 2 - y0) / dy
                width = max(1, round(w0 + (w1 - w0) * progress))
                strip = pygame.transform.smoothscale(texture.subsurface((0, row, tex_w, depth)), (width, depth))
                tapered.blit(strip, ((max_w - width) // 2, row))
    return tapered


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
    rendered = isinstance(surface, RenderSurface)
    raw_blit = canvas.blit
    blit_flags = surface.blit_flags if rendered else 0
    widths = [max(1, 2 * radius) for _, _, radius in knots]
    constant_w = widths[0] if all(w == widths[0] for w in widths) else None
    if constant_w is not None:
        source_tex = scale_surface_cached(art, (constant_w, height))
        tex_center_w = constant_w
    else:
        profile = tuple((y - top, w) for (_, y, _), w in zip(knots, widths))
        source_tex = _tapered_ribbon(art, height, profile)
        tex_center_w = source_tex.get_width()
    blit_opacity = opacity
    if 0 < opacity < 248:
        faded, blit_opacity = _fade_cached(source_tex, opacity)
        if faded is None:
            return
        source_tex = faded
    prev_alpha = source_tex.get_alpha()
    if blit_opacity < 255:
        source_tex.set_alpha(blit_opacity)
    try:
        for (x, y, radius), (nx, ny, next_radius) in zip(knots, knots[1:]):
            dy = ny - y
            first, stop = max(y, clip.top), min(ny, clip.bottom)
            if first >= stop:
                continue
            dx = nx - x
            step = max(1, min(4, int(4 / (1 + abs(dx) / dy))))
            min_left = clip.right
            max_right = clip.left
            for row in range(first, stop, step):
                depth = min(step, stop - row)
                progress = (row + depth / 2 - y) / dy
                width = constant_w if constant_w is not None else max(1, round(2 * (radius + (next_radius - radius) * progress)))
                left = round(x + dx * progress) - width // 2
                if left >= clip.right or left + width <= clip.left:
                    continue
                src_x = (tex_center_w - width) // 2
                if rendered:
                    raw_blit(source_tex, (left, row), (src_x, row - top, width, depth), special_flags=blit_flags)
                    if left < min_left:
                        min_left = left
                    if left + width > max_right:
                        max_right = left + width
                else:
                    raw_blit(source_tex, (left, row), (src_x, row - top, width, depth))
            if rendered and min_left < max_right:
                bounds = pygame.Rect(min_left, first, max_right - min_left, stop - first).clip(clip)
                if bounds:
                    surface.mark(bounds)
    finally:
        if blit_opacity < 255:
            source_tex.set_alpha(prev_alpha)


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
