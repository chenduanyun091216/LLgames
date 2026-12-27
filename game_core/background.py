"""
海洋背景：深度渐变海洋、水底光柱、波浪、气泡、海草、珊瑚、沙滩 —— 优化版。
"""
import random, math
from pathlib import Path
from functools import lru_cache
from weakref import WeakValueDictionary
import pygame
from . import asset_loader, config
from .asset_loader import cover_image_asset, image_asset, image_variant
from .config import (
    OCEAN_BLUE, SAND_COLOR, SAND_DARK, BEACH_HEIGHT,
    OCEAN_SURFACE, OCEAN_MID, OCEAN_DEEP,
    lerp_color, random_variation, ROCK_GRAY,
    SEAWEED_GREEN, SEAWEED_LIGHT, CORAL, WAVE_COLOR, BUBBLE,
)
from .sprites import _circle, _ellipse, _aaline, _polygon, _line, _rect

_bg_surf = {}
_prepared_panorama = None
_web_panoramas = WeakValueDictionary()
_web_reduction = None


def clear_background_cache():
    global _prepared_panorama, _web_reduction
    _prepared_panorama = _web_reduction = None
    _web_panoramas.clear()
    _bg_surf.clear()
    background_art.cache_clear()
    trench_boss_art.cache_clear()
    _panorama_frame.cache_clear()
    _filtered_rows.cache_clear()
    load_panorama.cache_clear()


def _gradient_line(surf, y, color_top, color_bottom, h):
    t = max(0, min(1, y / max(1, h)))
    c = lerp_color(color_top, color_bottom, t)
    pygame.draw.line(surf, c, (0, y), (config.SCREEN_WIDTH, y))


def _draw_water_ripple(surf, y_base, amplitude, color, alpha=80, frequency=0.02):
    pts = []
    for x in range(0, config.SCREEN_WIDTH + 2, 3):
        y = y_base + int(math.sin(x * frequency + y_base * 0.008) * amplitude)
        pts.append((x, y))
    if len(pts) >= 2:
        pygame.draw.lines(surf, (*color[:3], alpha), False, pts, 1)


def _background_veil_rgba():
    if not asset_loader._BROWSER:
        if config.visual_style == 'vivid':
            return (10, 22, 52, 52)
        if config.visual_style == 'fresh':
            return (155, 228, 238, 28)
    return (20, 39, 48, 76)


@lru_cache(maxsize=4)
def background_art(level, size):
    for stem in (f'bg{level}', 'background'):
        image = cover_image_asset(f'backgrounds/{stem}', size)
        if image is not None:
            fade = pygame.Surface(size, pygame.SRCALPHA)
            fade.fill(_background_veil_rgba())
            image.blit(fade, (0, 0))
            return image.convert()
    return None


def trench_boss_image(size):
    layout = 'wide' if size[0] >= size[1] else 'portrait'
    return f'backgrounds/trench-boss-{layout}'


@lru_cache(maxsize=4)
def trench_boss_art(size):
    # The painted openings and their gameplay anchors both use viewport fractions.
    art = image_asset(trench_boss_image(size), size)
    return art.convert(32) if art is not None else None


def prepare_web_panorama(level, size, variant):
    """Build only one band per step. Publish the surface once all rows are ready."""
    global _prepared_panorama
    key = level, size, variant
    if _prepared_panorama is not None and _prepared_panorama[0] == key:
        return
    scrolling = level != 12
    name = f'bg{level}' if scrolling else 'whale-water'
    image_root = Path(asset_loader.ASSET_DIR)
    directory = (image_root.with_name(variant) if variant else image_root) / 'backgrounds' / f'{name}-bands'
    metadata = directory / 'size.txt'
    if not metadata.is_file():
        return
    width, height, band_height = map(int, metadata.read_text().split())
    if scrolling:
        scale = max(size[0] / width, 1.5 * size[1] / height)
        dest_height = round(height * scale)
        crop_width = min(width, max(1, round(size[0] / scale)))
        crop_height = height
    else:
        # Match the centered crop of the whale's static water background.
        dest_height = size[1]
        crop_width = min(width, max(1, round(height * size[0] / size[1])))
        crop_height = min(height, max(1, round(width * size[1] / size[0])))
    crop_left, crop_top = (width - crop_width) // 2, (height - crop_height) // 2
    crop_bottom = crop_top + crop_height
    panorama = pygame.Surface((size[0], dest_height), depth=32)
    shade = None
    if scrolling:
        shade = pygame.Surface((size[0], math.ceil(band_height * dest_height / height) + 1), pygame.SRCALPHA)
        shade.fill((20, 39, 48, 76))
    for top in range(crop_top // band_height * band_height, crop_bottom, band_height):
        # smoothscale writes channels in source order, so both surfaces must use the same masks.
        band = pygame.image.load(str(directory / f'{top}.jpg')).convert(panorama)
        start, end = max(crop_top, top), min(crop_bottom, top + band.get_height())
        source = band.subsurface((crop_left, start - top, crop_width, end - start))
        y = round((start - crop_top) * dest_height / crop_height)
        h = round((end - crop_top) * dest_height / crop_height) - y
        if h:
            dest = panorama.subsurface((0, y, size[0], h))
            pygame.transform.smoothscale(source, dest.get_size(), dest)
            if shade is not None:
                dest.blit(shade, (0, 0))
        if end == crop_bottom:
            _prepared_panorama = key, panorama
            _web_panoramas[key] = panorama
        yield


def set_web_panorama_reduction(previous_size, reduced_size):
    """Let the next draw at this size reuse an already resident panorama for the same level and pack."""
    global _web_reduction
    _web_reduction = (previous_size, reduced_size) if previous_size else None


def is_web_panorama_reduction(previous, requested):
    """An in-progress banded panorama can finish at the original size after an automatic reduction."""
    return (previous is not None and previous[0] == requested[0] and previous[2] == requested[2]
            and _web_reduction == (previous[1], requested[1]))


@lru_cache(maxsize=3)
def load_panorama(level, size, variant):
    key = level, size, variant
    if _prepared_panorama is not None and _prepared_panorama[0] == key:
        panorama = _prepared_panorama[1]
    elif (_web_reduction and size == _web_reduction[1] and
          (previous := _web_panoramas.get((level, _web_reduction[0], variant))) is not None):
        height = round(previous.get_height() * size[1] / _web_reduction[0][1])
        panorama = pygame.transform.smoothscale(previous, (size[0], height))
    elif level == 12:
        panorama = cover_image_asset('backgrounds/whale-water', size, variant=variant)
    else:
        panorama = _load_shaded_panorama(level, size, variant)
    if asset_loader._BROWSER and panorama is not None:
        # The LRU and the displayed frame own the pixels. This index never prolongs their lifetime.
        _web_panoramas[key] = panorama
    return panorama


def _load_shaded_panorama(level, size, variant):
    panorama = cover_image_asset(f'backgrounds/bg{level}', size, panorama=True, variant=variant)
    if panorama is not None:
        width, height = panorama.get_size()
        fade = pygame.Surface((width, min(128, height)), pygame.SRCALPHA)
        fade.fill(_background_veil_rgba())
        for y in range(0, height, fade.get_height()):
            panorama.blit(fade, (0, y))
    return panorama


def _background_panorama(level, size):
    return load_panorama(level, size, image_variant())


@lru_cache(maxsize=4)
def _panorama_frame(panorama, size, y):
    return panorama.subsurface((0, y, *size))


def scrolling_background_art(level, size, progress):
    panorama = _background_panorama(level, size)
    if panorama is not None:
        y = round((panorama.get_height() - size[1]) * (1 - progress))
        return _panorama_frame(panorama, size, y)
    return None


@lru_cache(maxsize=32)
def _filtered_rows(panorama, top, strip_height, phase):
    width = panorama.get_width()
    height = min(strip_height, panorama.get_height() - top - 1)
    strip = panorama.subsurface((0, top, width, height)).copy()
    adjacent = panorama.subsurface((0, top + 1, width, height))
    adjacent.set_alpha(phase * 64)
    strip.blit(adjacent, (0, 0), special_flags=pygame.BLEND_ALPHA_SDL2)
    return strip


def draw_scrolling_background_art(target, offset, level, size, progress):
    panorama = _background_panorama(level, size)
    if panorama is None:
        return False
    position = (panorama.get_height() - size[1]) * (1 - max(0, min(1, progress)))
    y, phase = divmod(round(position * 4), 4)
    if not phase:
        target.blit(_panorama_frame(panorama, size, y), offset)
        return True
    # Cache only visible strips and their three fractional positions.
    width, height = size
    strip_height = (height + 7) // 8
    for top in range(y - y % strip_height, y + height, strip_height):
        strip = _filtered_rows(panorama, top, strip_height, phase)
        start, end = max(y, top), min(y + height, top + strip.get_height())
        target.blit(strip, (offset[0], offset[1] + start - y), (0, start - top, width, end - start))
    return True


def restore_scrolling_background_art(target, offset, areas, level, size, progress, margin_color='black'):
    """Restore only dirty regions of an unchanged scrolling background frame."""
    panorama = _background_panorama(level, size)
    if panorama is None:
        return False
    position = (panorama.get_height() - size[1]) * (1 - max(0, min(1, progress)))
    y, phase = divmod(round(position * 4), 4)
    bounds = pygame.Rect(offset, size)
    if not phase:
        frame = _panorama_frame(panorama, size, y)
        for area in areas:
            if not bounds.contains(area):
                target.fill(margin_color, area)
            visible = area.clip(bounds)
            if visible:
                target.blit(frame, visible.topleft, visible.move(-bounds.x, -bounds.y))
        return True
    strip_height = (size[1] + 7) // 8
    for area in areas:
        if not bounds.contains(area):
            target.fill(margin_color, area)
        visible = area.clip(bounds)
        if not visible:
            continue
        rel_x = visible.x - bounds.x
        y0 = y + visible.y - bounds.y
        y1 = y0 + visible.h
        for top in range(y0 - y0 % strip_height, y1, strip_height):
            strip = _filtered_rows(panorama, top, strip_height, phase)
            start = max(y0, top)
            end = min(y1, top + strip.get_height())
            if end > start:
                target.blit(strip, (visible.x, bounds.y + start - y),
                            (rel_x, start - top, visible.w, end - start))
    return True


def make_background(level=1, *, art_size=None, scrolling=False):
    cache_key = (level, config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
    # Prepare the display-sized art even if a logical surface survived a previous visit.
    image = None
    if art_size is not None:
        image = (scrolling_background_art(level, art_size, .5) if scrolling
                 else background_art(level, art_size))
    if cache_key in _bg_surf:
        return _bg_surf[cache_key]
    if art_size is None:
        image = background_art(level, cache_key[1:])
    if image is not None:
        if image.get_size() != cache_key[1:]:
            image = pygame.transform.smoothscale(image, cache_key[1:])
        _bg_surf[cache_key] = image
        return image
    surf = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT))

    game_h = config.GAME_AREA_BOTTOM

    # ── 1. 海洋深度渐变 ──
    surface_color = (18, 115, 185)   # 浅水蓝
    mid_color = (10, 75, 150)         # 中水蓝
    deep_color = (5, 30, 80)          # 深水蓝
    abyss_color = (3, 12, 45)         # 深渊

    mid_point = game_h * 0.4
    deep_point = game_h * 0.75
    for y in range(game_h):
        if y < mid_point:
            _gradient_line(surf, y, surface_color, mid_color, mid_point)
        elif y < deep_point:
            _gradient_line(surf, y, mid_color, deep_color, mid_point)
        else:
            _gradient_line(surf, y, deep_color, abyss_color, game_h)

    # ── 2. 水面焦散线 ──
    caustic_surf = pygame.Surface((config.SCREEN_WIDTH, game_h), pygame.SRCALPHA)
    for i in range(20):
        base_y = random.randint(10, 80)
        for j in range(5):
            py = base_y + j * random.randint(6, 14)
            _draw_water_ripple(caustic_surf, py, random.uniform(2, 6),
                               (200, 235, 255), alpha=random.randint(15, 45),
                               frequency=random.uniform(0.015, 0.035))
    surf.blit(caustic_surf, (0, 0))

    # ── 3. 水底光柱 ──
    light_sources = [
        (120, -5, 50), (280, -15, 70), (450, 8, 55), (600, -3, 65), (780, -10, 48), (900, 5, 45),
    ]
    ray_surf = pygame.Surface((config.SCREEN_WIDTH, game_h), pygame.SRCALPHA)
    for rx, angle_offset, ray_width in light_sources:
        ray_wave = random.uniform(3, 8)
        for i in range(ray_width):
            alpha = max(0, int(16 - i * 0.22))
            if alpha <= 0:
                break
            x0 = rx - i * 5 + int(angle_offset * i * 0.12) + int(math.sin(i * 0.5) * ray_wave)
            x1 = rx + i * 5 + int(angle_offset * i * 0.12) + int(math.sin(i * 0.5) * ray_wave)
            if x0 < 0 and x1 < 0 or x0 > config.SCREEN_WIDTH and x1 > config.SCREEN_WIDTH:
                continue
            _polygon(ray_surf, (180, 220, 255, alpha),
                     [(int(x0), 0), (int(x1), 0), (int(rx + angle_offset * 1.8), game_h)])
    surf.blit(ray_surf, (0, 0))

    # ── 4. 浮游微粒和气泡 ──
    for _ in range(20):
        bx = random.randint(20, config.SCREEN_WIDTH - 20)
        by = random.randint(20, game_h - 40)
        br = random.randint(2, 5)
        alpha = random.randint(40, 100)
        _circle(surf, (170, 215, 255, alpha), (bx, by), br, 1)
        _circle(surf, (230, 245, 255, alpha), (bx - 1, by - 1), max(1, br // 2))
    # 悬浮微粒
    for _ in range(50):
        px = random.randint(5, config.SCREEN_WIDTH - 5)
        py = random.randint(5, game_h - 5)
        ps = random.randint(1, 2)
        _circle(surf, (200, 230, 255, random.randint(10, 40)), (px, py), ps)

    # ── 5. 水体波纹 ──
    wave_surf = pygame.Surface((config.SCREEN_WIDTH, game_h), pygame.SRCALPHA)
    for i in range(12):
        wy = random.randint(50, game_h - 100)
        amp = random.randint(4, 20)
        _draw_water_ripple(wave_surf, wy, amp, (120, 180, 230),
                           alpha=random.randint(10, 30), frequency=random.uniform(0.01, 0.04))
    surf.blit(wave_surf, (0, 0))

    # ── 6. 远景鱼群剪影 ──
    for _ in range(3):
        school_x = random.randint(100, config.SCREEN_WIDTH - 200)
        school_y = random.randint(60, game_h - 160)
        school_count = random.randint(3, 6)
        for si in range(school_count):
            sx = school_x + si * random.randint(10, 20)
            sy = school_y + random.randint(-8, 8)
            alpha = random.randint(10, 30)
            _ellipse(surf, (80, 140, 200, alpha), (sx - 4, sy - 2, 10, 5))
            _polygon(surf, (80, 140, 200, alpha), [(sx + 3, sy - 2), (sx + 8, sy - 5), (sx + 6, sy)])

    # ── 7. 海草 ──
    sand_top = game_h
    for sx in (30, 100, 180, 800, 870, 940):
        for stem_idx in range(random.randint(2, 4)):
            stem_x = sx + random.randint(-12, 12)
            stem_height = random.randint(40, 90)
            top_y = sand_top - stem_height
            control_x = stem_x + random.randint(-15, 15)
            # 海草主茎
            pts = [(stem_x, sand_top)]
            for seg in range(5):
                t = (seg + 1) / 5
                sx2 = stem_x + (control_x - stem_x) * t + math.sin(t * math.pi) * (control_x - stem_x) * 0.5
                sy2 = sand_top - stem_height * t
                pts.append((int(sx2), int(sy2)))
            if len(pts) >= 2:
                for pi in range(len(pts) - 1):
                    color = lerp_color((15, 80, 30), (40, 150, 60), pi / max(1, len(pts) - 1))
                    _line(surf, color, pts[pi], pts[pi + 1], 3)
            # 叶片
            mid_pt = pts[len(pts) // 2]
            leaf_h = random.randint(10, 18)
            leaf_w = random.randint(5, 9)
            for leaf_dir in [-1, 1]:
                lx = mid_pt[0] + leaf_dir * leaf_w
                ly = mid_pt[1] + leaf_h
                _ellipse(surf, random_variation((SEAWEED_LIGHT[0], SEAWEED_LIGHT[1], SEAWEED_LIGHT[2], 160), 15),
                         (lx - leaf_w, ly - leaf_h, leaf_w * 2, leaf_h * 2))

    # ── 8. 珊瑚 ──
    coral_positions = [(80, sand_top - 45), (150, sand_top - 35), (820, sand_top - 50), (890, sand_top - 40)]
    for cx, cy in coral_positions:
        # 橙色珊瑚
        for branch in range(4):
            bx = cx + branch * random.randint(3, 6)
            by = cy - branch * random.randint(3, 8)
            if by < sand_top - 60:
                break
            br = random.randint(4, 8)
            _circle(surf, random_variation((CORAL[0], CORAL[1], CORAL[2]), 30), (bx, by), br)
            # 高光
            _circle(surf, (255, 180, 140, 80), (bx - 1, by - 1), max(1, br - 3))

    # ── 9. 岩石 ──
    rock_positions = [(200, sand_top - 25), (760, sand_top - 30), (config.SCREEN_WIDTH // 2 - 30, sand_top - 20)]
    for rx, ry in rock_positions:
        rr = random.randint(12, 30)
        _ellipse(surf, random_variation(ROCK_GRAY, 15), (rx - rr, ry - rr // 2, rr * 2, rr))
        _ellipse(surf, random_variation((80, 90, 105), 15), (rx - rr + 3, ry - rr // 2 + 2, rr * 2 - 6, rr - 4))
        # 岩石高光边缘
        _ellipse(surf, (100, 110, 125, 60),
                 (rx - rr // 2, ry - rr // 3, rr, rr // 3))

    # ── 10. 沙滩 ──
    sand_height = config.SCREEN_HEIGHT - sand_top
    for y in range(sand_top, config.SCREEN_HEIGHT):
        t = (y - sand_top) / max(1, sand_height)
        # 从深渊色渐变到沙滩色
        base = lerp_color(abyss_color, SAND_COLOR, t)
        surf.set_at((0, y), base)
        # 行像素
        for x in range(1, config.SCREEN_WIDTH):
            var = random_variation(base, 6)
            surf.set_at((x, y), var)

    # 沙滩纹理带
    for y_off in range(8, BEACH_HEIGHT - 2, 5):
        y = sand_top + y_off
        for x in range(0, config.SCREEN_WIDTH, 3):
            if random.random() < 0.3:
                surf.set_at((x, y), random_variation(SAND_DARK, 15))

    # 沙滩上的贝壳
    for _ in range(6):
        bx = random.randint(30, config.SCREEN_WIDTH - 30)
        by = sand_top + random.randint(6, BEACH_HEIGHT - 12)
        # 贝壳
        _ellipse(surf, random_variation((240, 225, 200), 20), (bx - 4, by - 2, 8, 5))
        _ellipse(surf, random_variation((255, 240, 220), 15), (bx - 3, by - 2, 6, 4))
        _line(surf, random_variation((180, 160, 120), 20), (bx, by - 1), (bx, by + 3), 1)

    # 沙滩上的鹅卵石
    for _ in range(10):
        sx = random.randint(15, config.SCREEN_WIDTH - 15)
        sy = sand_top + random.randint(3, BEACH_HEIGHT - 6)
        sr = random.randint(2, 6)
        _ellipse(surf, random_variation(ROCK_GRAY, 25), (sx - sr, sy - sr // 2, sr * 2, sr))
        _ellipse(surf, (100, 110, 120, 60), (sx - sr + 1, sy - sr // 2, sr, sr // 2))

    # 沙滩上的海星
    for _ in range(3):
        sx = random.randint(40, config.SCREEN_WIDTH - 40)
        sy = sand_top + random.randint(10, BEACH_HEIGHT - 20)
        for a in range(0, 360, 72):
            rad = a * math.pi / 180
            ex = sx + int(math.cos(rad) * 6)
            ey = sy + int(math.sin(rad) * 4)
            _aaline(surf, random_variation((220, 160, 100), 30), (sx, sy), (ex, ey))

    _bg_surf[cache_key] = surf
    return surf
