"""Compact center-upper skill highlight nameplate (Plan B pill with hero avatar)."""
from functools import lru_cache

import pygame

from . import boss_hud, config
from .render import RenderSurface
from .sprites import (make_fire_player_surface, make_ice_player_surface,
                      make_radiation_player_surface, make_water_player_surface)

NAMEPLATE_DURATION_MS = 2800
_ENTER_MS = 220
_EXIT_MS = 400
_SHEEN_MS = 720

NAMEPLATE_SPECS = {
    'water_k': {
        'char': 'water',
        'badge': '关键续航',
        'sub': '水人 · 全队水疗',
        'color': (70, 210, 230),
        'bg': (9, 44, 66),
    },
    'water_l': {
        'char': 'water',
        'badge': '疾潮增幅',
        'sub': '水人 · 攻速 +25%',
        'color': (88, 255, 226),
        'bg': (8, 48, 56),
    },
    'ice': {
        'char': 'ice',
        'badge': '绝对控场',
        'sub': '冰人 · 冻结全场',
        'color': (80, 180, 255),
        'bg': (10, 38, 76),
    },
    'fire': {
        'char': 'fire',
        'badge': '烈焰庇护',
        'sub': '火人 · 全队护盾',
        'color': (255, 120, 40),
        'bg': (54, 26, 16),
    },
    'radiation_airstrike': {
        'char': 'radiation',
        'badge': '空中打击',
        'sub': '辐射 · 轰炸机支援',
        'color': (192, 128, 255),
        'bg': (34, 16, 62),
    },
    'titan_mech': {
        'char': 'water',
        'badge': '泰坦机甲',
        'sub': '重装变身 · 地形破坏启动',
        'color': (96, 244, 255),
        'bg': (12, 34, 52),
    },
}

_SURFACE_BUILDERS = {
    'ice': make_ice_player_surface,
    'water': make_water_player_surface,
    'fire': make_fire_player_surface,
    'radiation': make_radiation_player_surface,
}


def record_nameplate(target_list, kind, player, now, *, sub=None, duration_ms=NAMEPLATE_DURATION_MS):
    spec = NAMEPLATE_SPECS.get(kind)
    if spec is None:
        return
    slot = int(getattr(player, 'slot', 1) or 1)
    char = spec['char']
    target_list[:] = [item for item in target_list if now < item['until']]
    target_list.append({
        'kind': kind,
        'char': char,
        'slot': slot,
        'sub': sub or spec['sub'],
        'start': int(now),
        'until': int(now + duration_ms),
    })
    if len(target_list) > 3:
        del target_list[:-3]


@lru_cache(maxsize=24)
def _cached_avatar(char_key, diameter):
    """Build a crisp circular portrait directly at target pixel diameter."""
    builder = _SURFACE_BUILDERS.get(char_key)
    if builder is None:
        return None
    raw = builder()
    if raw is None or raw.get_width() <= 0 or raw.get_height() <= 0:
        return None
    bounds = raw.get_bounding_rect(min_alpha=24)
    if bounds.width <= 0 or bounds.height <= 0:
        bounds = raw.get_rect()
    # Crop upper head & shoulders centered horizontally for a readable portrait.
    crop_size = max(1, min(bounds.width, round(bounds.height * 0.68)))
    crop_x = max(0, min(raw.get_width() - crop_size, bounds.centerx - crop_size // 2))
    crop_y = max(0, min(raw.get_height() - crop_size, bounds.top - 1))
    portrait = raw.subsurface(pygame.Rect(crop_x, crop_y, crop_size, crop_size)).copy()

    # Smoothscale portrait to target pixels and apply 2x supersampled circular mask.
    scaled = pygame.transform.smoothscale(portrait, (diameter, diameter)).convert_alpha()
    mask_hi = pygame.Surface((diameter * 2, diameter * 2), pygame.SRCALPHA)
    pygame.draw.circle(mask_hi, (255, 255, 255, 255), (diameter, diameter), diameter)
    mask = pygame.transform.smoothscale(mask_hi, (diameter, diameter))
    scaled.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return scaled


@lru_cache(maxsize=64)
def _cached_pill_chrome(w, h, bg, color, avatar_d, pad_left):
    """Render pill body, border, and avatar ring at 2x then smoothscale down for razor-sharp edges."""
    ss = 2
    sw, sh = w * ss, h * ss
    sr = sh // 2
    layer = pygame.Surface((sw, sh), pygame.SRCALPHA)
    rect = layer.get_rect()

    # Subtle vertical gradient fill clipped to rounded capsule.
    mask = pygame.Surface((sw, sh), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), rect, border_radius=sr)
    grad = pygame.Surface((1, sh), pygame.SRCALPHA)
    for row in range(sh):
        light = 1 - row / max(1, sh - 1)
        rgb = tuple(min(255, base + int((14 + tint * 0.10) * light)) for base, tint in zip(bg, color))
        grad.set_at((0, row), (*rgb, 232))
    body = pygame.transform.scale(grad, (sw, sh))
    body.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    layer.blit(body, (0, 0))

    # Crisp outer elemental border + faint inner highlight.
    stroke = max(2, round(ss * 1.25))
    pygame.draw.rect(layer, (*color, 230), rect, width=stroke, border_radius=sr)
    pygame.draw.rect(layer, (*color, 58), rect.inflate(-stroke * 2, -stroke * 2),
                     width=max(1, ss // 2), border_radius=max(1, sr - stroke))

    # Dark circular well for avatar.
    center = ((pad_left + avatar_d / 2) * ss, sh / 2)
    pygame.draw.circle(layer, (6, 20, 34, 255), center, avatar_d * ss / 2)
    pygame.draw.circle(layer, (*color, 52), center, avatar_d * ss / 2)
    return pygame.transform.smoothscale(layer, (w, h))


@lru_cache(maxsize=64)
def _cached_avatar_ring(diameter, color):
    ss = 2
    size = diameter * ss
    ring = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.circle(ring, (*color, 245), (size / 2, size / 2), size / 2, width=max(2, round(ss * 1.6)))
    return pygame.transform.smoothscale(ring, (diameter, diameter))


@lru_cache(maxsize=128)
def _cached_text(text, size_px, face, color):
    return config.make_font(size_px, face=face).render(text, True, color)


def _active_item(items, now):
    if not items:
        return None
    latest = None
    for item in items:
        if now < item.get('until', 0) and item.get('kind') in NAMEPLATE_SPECS:
            latest = item
    return latest


@lru_cache(maxsize=16)
def _cached_pill_mask(w, h):
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, w, h), border_radius=h // 2)
    return mask


@lru_cache(maxsize=32)
def _cached_assembled_pill(pill_w, pill_h, bg, color, avatar_d, pad_left, avatar_gap, slot_gap,
                           line_gap, char_key, avatar_inset, badge_text, slot_text, sub_text, badge_px, sub_px):
    layer = _cached_pill_chrome(pill_w, pill_h, bg, color, avatar_d, pad_left).copy()
    cx = pad_left + avatar_d // 2
    cy = pill_h // 2
    avatar = _cached_avatar(char_key, max(4, avatar_d - avatar_inset))
    if avatar is not None:
        layer.blit(avatar, (cx - avatar.get_width() // 2, cy - avatar.get_height() // 2))
    ring = _cached_avatar_ring(avatar_d, color)
    layer.blit(ring, (cx - ring.get_width() // 2, cy - ring.get_height() // 2))
    badge_surf = _cached_text(badge_text, badge_px, 'medium', (255, 255, 255))
    slot_surf = _cached_text(slot_text, sub_px, 'medium', color)
    sub_surf = _cached_text(sub_text, sub_px, 'regular', (226, 240, 248))
    tx = pad_left + avatar_d + avatar_gap
    top_h = max(badge_surf.get_height(), slot_surf.get_height())
    sub_h = sub_surf.get_height()
    block_y = (pill_h - (top_h + line_gap + sub_h)) // 2
    layer.blit(badge_surf, (tx, block_y + (top_h - badge_surf.get_height()) // 2))
    layer.blit(slot_surf, (tx + badge_surf.get_width() + slot_gap, block_y + (top_h - slot_surf.get_height()) // 2))
    layer.blit(sub_surf, (tx, block_y + top_h + line_gap))
    return layer


_SHEEN_SCRATCH = {}


def draw_nameplate(screen, items, now, *, has_boss_hud=False, font_badge=None, font_sub=None,
                   center_x=None, top_y=None):
    """Draw the latest active compact nameplate pill at center-upper position in native pixel resolution."""
    item = _active_item(items, now)
    if item is None or screen is None:
        return None

    spec = NAMEPLATE_SPECS[item['kind']]
    color = spec['color']
    bg = spec['bg']
    start = item['start']
    until = item['until']
    elapsed = max(0, now - start)
    remaining = max(0, until - now)

    # Smooth enter / exit opacity and subtle vertical settle.
    if elapsed < _ENTER_MS:
        t = elapsed / _ENTER_MS
        ease = 1 - (1 - t) ** 3
        alpha_factor = ease
        offset_y = round((1 - ease) * -8)
    elif remaining < _EXIT_MS:
        t = remaining / _EXIT_MS
        alpha_factor = t
        offset_y = round((1 - t) * -4)
    else:
        alpha_factor = 1.0
        offset_y = 0

    if alpha_factor <= 0.02:
        return None

    is_render = isinstance(screen, RenderSurface)
    scale = screen.scale if is_render else 1.0

    def px(value):
        return max(1, round(value * scale)) if value else 0

    badge_px = px(13)
    sub_px = px(11)
    badge_text = spec['badge']
    slot_text = f"P{item.get('slot', 1)}"
    sub_text = item.get('sub') or spec['sub']

    badge_surf = _cached_text(badge_text, badge_px, 'medium', (255, 255, 255))
    slot_surf = _cached_text(slot_text, sub_px, 'medium', color)
    sub_surf = _cached_text(sub_text, sub_px, 'regular', (226, 240, 248))

    pill_h = px(38)
    avatar_d = px(30)
    pad_left = px(4)
    avatar_gap = px(9)
    slot_gap = px(6)
    pad_right = px(14)
    line_gap = px(1)
    avatar_inset = px(2)

    top_row_w = badge_surf.get_width() + slot_gap + slot_surf.get_width()
    text_w = max(top_row_w, sub_surf.get_width())
    max_w = px(max(140, config.SCREEN_WIDTH - 24))
    pill_w = min(max_w, pad_left + avatar_d + avatar_gap + text_w + pad_right)

    in_sheen = not config.reduced_effects and 60 <= elapsed <= _SHEEN_MS
    if in_sheen:
        # Compose into a reusable scratch surface during the brief 660ms sheen sweep.
        scratch = _SHEEN_SCRATCH.get((pill_w, pill_h))
        if scratch is None:
            if len(_SHEEN_SCRATCH) >= 4:
                _SHEEN_SCRATCH.clear()
            scratch = (pygame.Surface((pill_w, pill_h), pygame.SRCALPHA),
                       pygame.Surface((pill_w, pill_h), pygame.SRCALPHA))
            _SHEEN_SCRATCH[(pill_w, pill_h)] = scratch
        layer, sheen = scratch
        layer.fill((0, 0, 0, 0))
        layer.blit(_cached_pill_chrome(pill_w, pill_h, bg, color, avatar_d, pad_left), (0, 0))
        sheen_t = (elapsed - 60) / (_SHEEN_MS - 60)
        sheen_w = px(22)
        slant = px(14)
        sheen_x = round(-sheen_w * 1.6 + sheen_t * (pill_w + sheen_w * 3.2))
        sheen.fill((0, 0, 0, 0))
        pygame.draw.polygon(
            sheen,
            (255, 255, 255, round(50 * (1 - abs(sheen_t - 0.5) * 2))),
            [(sheen_x, 0), (sheen_x + sheen_w, 0), (sheen_x + sheen_w - slant, pill_h), (sheen_x - slant, pill_h)],
        )
        sheen.blit(_cached_pill_mask(pill_w, pill_h), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        layer.blit(sheen, (0, 0))
        cx = pad_left + avatar_d // 2
        cy = pill_h // 2
        avatar = _cached_avatar(item['char'], max(4, avatar_d - avatar_inset))
        if avatar is not None:
            layer.blit(avatar, (cx - avatar.get_width() // 2, cy - avatar.get_height() // 2))
        ring = _cached_avatar_ring(avatar_d, color)
        layer.blit(ring, (cx - ring.get_width() // 2, cy - ring.get_height() // 2))
        tx = pad_left + avatar_d + avatar_gap
        top_h = max(badge_surf.get_height(), slot_surf.get_height())
        sub_h = sub_surf.get_height()
        block_y = (pill_h - (top_h + line_gap + sub_h)) // 2
        layer.blit(badge_surf, (tx, block_y + (top_h - badge_surf.get_height()) // 2))
        layer.blit(slot_surf, (tx + badge_surf.get_width() + slot_gap, block_y + (top_h - slot_surf.get_height()) // 2))
        layer.blit(sub_surf, (tx, block_y + top_h + line_gap))
    else:
        layer = _cached_assembled_pill(
            pill_w, pill_h, bg, color, avatar_d, pad_left, avatar_gap, slot_gap,
            line_gap, item['char'], avatar_inset, badge_text, slot_text, sub_text, badge_px, sub_px,
        )

    safe_top = config.WEB_SAFE_INSETS[1]
    base_y = top_y if top_y is not None else safe_top + (boss_hud.HEIGHT + 6 if has_boss_hud else 10)
    logical_w = pill_w / scale
    logical_h = pill_h / scale
    anchor_x = center_x if center_x is not None else config.SCREEN_WIDTH / 2
    logical_x = anchor_x - logical_w / 2
    logical_y = base_y + offset_y

    prev_alpha = layer.get_alpha()
    if alpha_factor < 0.999:
        layer.set_alpha(max(0, min(255, round(alpha_factor * 255))))
    elif prev_alpha is not None:
        layer.set_alpha(None)
    try:
        if is_render:
            screen.blit_pixels(layer, screen.point((logical_x, logical_y)))
        else:
            screen.blit(layer, (round(logical_x), round(logical_y)))
    finally:
        if not in_sheen and alpha_factor < 0.999:
            layer.set_alpha(prev_alpha)
    return pygame.Rect(round(logical_x), round(logical_y), round(logical_w), round(logical_h))
