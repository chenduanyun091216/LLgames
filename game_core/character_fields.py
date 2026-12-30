"""Timing and presentation shared by the character upgrade fields."""
import math
from functools import lru_cache

import pygame

from . import config
from .bosses.abyss import AbyssProjectile
from .render import Draw, RenderSurface, blit_effect, effect_layer
from .skill_art import _fade_cached, draw_region, draw_sprite, skill_image
from .bosses.special import NiuShieldShard, ReturningAxe
from .visuals import blit_label, panel_surface


# These clocks drive actor motion and casts. Detached projectiles keep world time.
_BOSS_CLOCKS = (
    'next_signature_time', 'next_death_laser_time', 'next_absorb_time',
    'laser_warning_start', 'next_hazard_time', 'next_revive_check',
    'next_fusion_time', 'fusion_started_at', 'fusion_until', 'side_head_at',
    'spawned_at', 'split_next_dive', 'split_last_update', 'swim_turn_at',
    'skill_end_at', 'recovery_at',
)


def delay_boss_actions(boss, elapsed):
    if boss.entered:
        boss.fight_start_time += elapsed
        boss.last_attack_time += elapsed
    boss.breath_start_time += elapsed
    for field in _BOSS_CLOCKS:
        stamp = getattr(boss, field, 0)
        if stamp:
            setattr(boss, field, stamp + elapsed)
    for field in ('animation_attack_at', 'axe_slam_start', 'crescent_started_at', 'split_regroup_at'):
        stamp = getattr(boss, field, None)
        if stamp is not None:
            setattr(boss, field, stamp + elapsed)
    if getattr(boss, 'current_skill', None):
        boss.skill_started_at += elapsed
    if getattr(boss, 'skill', None):
        boss.skill_at += elapsed
    if getattr(boss, 'split_charge_until', None):
        boss.split_charge_until[:] = [stamp + elapsed if stamp else 0 for stamp in boss.split_charge_until]
    if getattr(boss, 'axe_slam_impact', None):
        x, y, at = boss.axe_slam_impact
        boss.axe_slam_impact = (x, y, at + elapsed)
    if boss.signature:
        boss.signature.impact_at += elapsed
        boss.signature.end_at += elapsed
        if hasattr(boss.signature, 'next_fireball_at'):
            boss.signature.next_fireball_at += elapsed


def is_flying_enemy_shot(shot, now):
    if not getattr(shot, 'launched', True) or getattr(shot, 'detonate_at', 0):
        return False
    if isinstance(shot, (ReturningAxe, NiuShieldShard)):
        return shot.alive
    if isinstance(shot, AbyssProjectile):
        return shot.speed > 0 and shot.is_active(now)
    return shot.alive and shot.speed > 0


_FIELD_COLORS = {'ice': (173, 231, 255), 'water': (88, 255, 226),
                 'fire': (255, 171, 88), 'radiation': (212, 150, 255)}
FIELD_TIMER_SIZE = 16


def draw_swift_tide(surface, now, until):
    if now >= until:
        return
    if config.reduced_effects:
        width, height = surface.get_size()
        fade = min(1, (until - now) / 480)
        distance = math.hypot(width, height)
        sweep = math.radians(round(math.degrees(math.atan2(height, width)) * .88))
        dx, dy = math.cos(sweep), -math.sin(sweep)
        across = width * -dy + height * dx
        for lane, delay, opacity in ((-.34, 460, 170), (-.12, 1440, 115), (.14, 210, 115), (.35, 1170, 175)):
            phase = (now + delay) % 2280 / 2280
            alpha = round(opacity * fade * min(1, 10 * phase, 10 * (1 - phase)))
            if not alpha:
                continue
            along = distance * (phase - .5) * 1.15
            cross = across * (lane + .04 * math.sin(phase * math.tau))
            cx = width / 2 + along * dx - cross * dy
            cy = height / 2 + along * dy + cross * dx
            half = distance * .18
            start = (cx - dx * half, cy - dy * half)
            end = (cx + dx * half, cy + dy * half)
            Draw.line(surface, (76, 224, 245, alpha), start, end, 4)
            Draw.line(surface, (205, 252, 255, alpha),
                      (cx - dx * half * .6, cy - dy * half * .6),
                      (cx + dx * half * .6, cy + dy * half * .6), 2)
        return
    if (image := skill_image('swift-tide')) is None:
        return
    width, height = surface.get_size()
    rendered = isinstance(surface, RenderSurface)
    canvas = surface.surface if rendered else surface
    view = pygame.Rect(surface.rect((0, 0, width, height))) if rendered else canvas.get_rect()
    clip = view.clip(canvas.get_clip())
    distance = math.hypot(width, height)
    angle = round(math.degrees(math.atan2(height, width)) * .88)
    sweep = math.radians(angle)
    dx, dy = math.cos(sweep), -math.sin(sweep)
    across = width * -dy + height * dx
    fade = min(1, (until - now) / 480)

    # Let the brightest crests follow the edges, with fainter sheets crossing mid-field.
    for lane, delay, coverage, opacity in ((-.16, 1440, .92, 105), (0, 800, .92, 65), (.15, 210, .92, 113),
                                           (-.33, 460, 1.12, 203), (.34, 1170, 1.12, 211)):
        phase = (now + delay) % 2280 / 2280
        alpha = round(opacity * fade * min(1, 10 * phase, 10 * (1 - phase)))
        if not alpha:
            continue
        along = distance * (phase - .5) * 1.18
        cross = across * (lane + .044 * math.sin(phase * math.tau))
        x = width / 2 + along * dx - cross * dy
        y = height / 2 + along * dy + cross * dx
        center = surface.point((x, y)) if rendered else (round(x), round(y))
        wave_width = surface.length(distance * coverage) if rendered else round(distance * coverage)
        size, bands = _swift_tide_sprite(image, wave_width, angle)
        bounds = pygame.Rect((0, 0), size)
        bounds.center = center
        if not bounds.colliderect(clip):
            continue
        # Use the native alpha blitter only for the bands occupied by the wave.
        for art, area in bands:
            dest = area.move(bounds.x, bounds.y)
            visible = dest.clip(clip)
            if visible:
                src = art
                if alpha < 255:
                    src, blit_alpha = _fade_cached(art, alpha)
                    if src is None:
                        continue
                else:
                    blit_alpha = 255
                if blit_alpha < 255:
                    src.set_alpha(blit_alpha)
                changed = canvas.blit(src, visible.topleft, visible.move(-dest.x, -dest.y))
                if blit_alpha < 255:
                    src.set_alpha(None)
                if rendered:
                    surface.mark(changed)


_SWIFT_TIDE_TEXTURE_WIDTH = 1024


@lru_cache(maxsize=2)
def _swift_tide_texture(image, angle):
    bounds = image.get_bounding_rect(min_alpha=24).inflate(48, 48).clip(image.get_rect())
    height = round(1.24 * _SWIFT_TIDE_TEXTURE_WIDTH * bounds.h / bounds.w)
    wave = pygame.transform.smoothscale(image.subsurface(bounds), (_SWIFT_TIDE_TEXTURE_WIDTH, height))
    return pygame.transform.rotate(wave, angle)


@lru_cache(maxsize=4)
def _swift_tide_sprite(image, width, angle):
    wave = _swift_tide_texture(image, angle)
    zoom = width / _SWIFT_TIDE_TEXTURE_WIDTH
    bands = []
    for y in range(0, wave.get_height(), 32):
        strip = wave.subsurface((0, y, wave.get_width(), min(32, wave.get_height() - y)))
        bounds = strip.get_bounding_rect(min_alpha=10)
        if bounds:
            left, top, right, bottom = (round(edge * zoom) for edge in
                                       (bounds.left, bounds.top + y, bounds.right, bounds.bottom + y))
            area = pygame.Rect(left, top, right - left, bottom - top)
            if area:
                art = pygame.transform.smoothscale(strip.subsurface(bounds), area.size)
                bands.append((art, area))
    return tuple(round(edge * zoom) for edge in wave.get_size()), bands


def _field_radius(bounds, scale, fire=False):
    radius = max(28, round(max(bounds.size) * scale * .82))
    return round(radius * 1.2) if fire else radius


def draw_player_fire_armor(surface, bounds, scale, now, hits=2):
    _draw_fire_armor(surface, bounds.center, _field_radius(bounds, scale, fire=True), now, hits=hits)


def draw_player_fields(surface, player, bounds, scale, now, font, *, ice_until=0, obstacles=(),
                       badge_surface=None, badge_scale=1, queue_text=None):
    hits = getattr(player, 'fire_shield_hits', 0) if now < getattr(player, 'fire_shield_until', 0) else 0
    deadlines = (('ice', ice_until), ('water', getattr(player, 'swift_field_until', 0)),
                 ('fire', player.fire_shield_until if hits else 0),
                 ('radiation', getattr(player, 'radiation_field_until', 0)))
    active = {field: until - now for field, until in deadlines if until > now}
    if not active:
        return
    radius = _field_radius(bounds, scale, fire=bool(hits))
    swift = 'water' in active
    if swift or 'radiation' in active:
        water_radius = radius + (round(radius * .26) if hits else 0)
        radiation_radius = water_radius + (14 if swift else 0)
        if config.reduced_effects:
            if 'radiation' in active:
                Draw.circle(surface, (*_FIELD_COLORS['radiation'], 200), bounds.center, radiation_radius, 2)
            if swift:
                Draw.circle(surface, (*_FIELD_COLORS['water'], 200), bounds.center, water_radius, 2)
        else:
            extent = radiation_radius + 13
            layer = effect_layer(surface, (extent * 2 + 1, extent * 2 + 1))
            center = (extent, extent)
            if 'radiation' in active:
                _draw_aura(layer, center, radiation_radius, now, 'radiation')
            if swift:
                _draw_aura(layer, center, water_radius, now, 'water')
            blit_effect(surface, layer, (bounds.centerx - extent, bounds.centery - extent))
    if badge_surface is None:
        badge_surface = surface
    elif isinstance(surface, RenderSurface) and surface is not badge_surface:
        target_scale = badge_surface.scale if isinstance(badge_surface, RenderSurface) else 1
        radius = round(radius * surface.scale / target_scale)
    return _draw_field_badges(badge_surface, bounds.center, radius, active, hits, font, obstacles,
                              badge_scale, queue_text)


def _draw_fire_armor(surface, center, radius, now, hits=2):
    if config.reduced_effects:
        Draw.circle(surface, (255, 96, 48, 240), center, radius, 4)
        Draw.circle(surface, (255, 214, 148, 220), center, max(2, radius - 4), 2)
        return
    aura = skill_image('fire-aegis-aura')
    node = skill_image('fire-aegis-node')
    ring = skill_image('fire-armor-ring')
    pulse = .90 + .10 * math.sin(now * .013)
    count = max(1, int(hits))
    if ring is not None:
        ring_size = round(radius * 2.55)
        angle = now // 36 * 8 % 360
        draw_sprite(surface, ring, center, (ring_size, ring_size), angle=angle,
                    opacity=int(min(255, 205 + count * 24) * pulse))
    if aura is not None:
        size = round(radius * 2.75)
        draw_sprite(surface, aura, center, (size, size),
                    opacity=int(min(245, 165 + count * 35) * pulse))
    if node is not None and (aura is not None or ring is not None):
        orbit = radius * 1.22
        cx, cy = center
        node_h = max(18, round(radius * .46))
        node_w = max(13, round(node_h * .74))
        for n in range(count):
            a = now * .0054 + n * math.tau / count
            draw_sprite(surface, node, (cx + math.cos(a) * orbit, cy + math.sin(a) * orbit),
                        (node_w, node_h), opacity=252)
        return
    if aura is not None or ring is not None:
        return
    atlas = skill_image('fire-armor-frames')
    if atlas is not None:
        frames = _fire_armor_frames(atlas)
        frame = frames[now // 40 % len(frames)]
        size = round(radius * 192 / 72)
        draw_sprite(surface, frame, center, (size, size), opacity=255)
    else:
        Draw.circle(surface, _FIELD_COLORS['fire'], center, radius, 5)


@lru_cache(maxsize=1)
def _fire_armor_frames(atlas):
    width, height = atlas.get_width() // 6, atlas.get_height() // 4
    return tuple(atlas.subsurface((column * width, row * height, width, height))
                 for row in range(4) for column in range(6))


def _draw_aura(layer, center, radius, now, field):
    water = field == 'water'
    color = _FIELD_COLORS[field]
    glow = (22, 196, 219) if water else (129, 47, 255)
    core = (209, 255, 249) if water else (252, 222, 255)
    Draw.circle(layer, (*glow, 48), center, radius + 9, 18)
    Draw.circle(layer, (*glow, 120), center, radius + 5, 10)
    Draw.circle(layer, (*color, 225), center, radius + 1, 3)
    Draw.circle(layer, (*color, 96), center, radius - 7, 1)
    cx, cy = center
    ring = (cx - radius, cy - radius, radius * 2, radius * 2)
    count = 2 if water else 3
    for index in range(count):
        angle = (now * (.007 if water else -.005) + index * math.tau / count) % math.tau
        Draw.arc(layer, (*core, 255), ring, angle, angle + 1.15, 3)
        x = cx + radius * math.cos(angle + 1.12)
        y = cy - radius * math.sin(angle + 1.12)
        if water:
            Draw.circle(layer, (*color, 156), (x, y), 6)
            Draw.circle(layer, (*core, 255), (x, y), 3)
        else:
            Draw.polygon(layer, (*core, 250), ((x, y - 6), (x + 4, y), (x, y + 6), (x - 4, y)))


def _draw_field_badges(surface, center, radius, active, hits, font, obstacles, scale, queue_text):
    w, h, gap = (round(value * scale) for value in (58, 23, 3))
    cx, cy = center
    width, height = surface.get_size()
    base_x = max(4, min(width - w - 4, cx - round(radius * .42) - w))
    stack_height = h + (len(active) - 1) * (h + gap)
    base_top = max(6, cy - radius - stack_height)
    stack = pygame.Rect(base_x, base_top, w, stack_height)
    right_limit = min(cx, width - 4)
    while stack.right <= right_limit and (index := stack.collidelist(obstacles)) >= 0:
        stack.left = obstacles[index].right + gap
    if stack.right > right_limit:
        stack.left = base_x
        while (index := stack.collidelist(obstacles)) >= 0:
            stack.bottom = obstacles[index].top - gap
        if stack.top < 6:
            stack.top = base_top
            while (index := stack.collidelist(obstacles)) >= 0:
                stack.top = obstacles[index].bottom + gap
            if stack.bottom > height - 6:
                stack.top = base_top
    x = stack.x
    y = stack.bottom - h
    for field, remaining in active.items():
        color = _FIELD_COLORS[field]
        if isinstance(surface, RenderSurface):
            panel = panel_surface(surface.length(w), surface.length(h), color,
                                  (7, 16, 29), surface.length(6), 237)
            surface.blit_pixels(panel, surface.point((x, y)))
        else:
            surface.blit(panel_surface(w, h, color, (7, 16, 29), 6, 237), (x, y))
        _draw_field_icon(surface, field, x + round(11 * scale), y + h // 2, color)
        text = f'{math.ceil(remaining / 100) / 10:.1f}s'
        ink = (249, 251, 255)
        text_box = pygame.Rect(x + round(19 * scale), y, round(34 * scale),
                               h - (round(4 * scale) if field == 'fire' else 0))
        if queue_text is None or not queue_text(text, font, ink, text_box, 'center'):
            blit_label(surface, font, text, ink, text_box.center, round(FIELD_TIMER_SIZE * scale), face='number')
        if field == 'fire':
            for i in range(hits):
                Draw.circle(surface, color, (text_box.centerx + (2 * i - hits + 1) * 3, y + h - 4), 2)
        y -= h + gap
    return stack


def _draw_field_icon(surface, field, x, y, color):
    if field == 'ice':
        for dx, dy in ((6, 0), (3, 5), (-3, 5)):
            Draw.line(surface, color, (x - dx, y - dy), (x + dx, y + dy), 2)
    elif field == 'water':
        for shift in (-3, 2):
            Draw.lines(surface, color, False, ((x + shift - 2, y - 5), (x + shift + 2, y),
                                               (x + shift - 2, y + 5)), 2)
    elif field == 'fire':
        Draw.lines(surface, color, True, ((x - 5, y - 5), (x + 5, y - 5), (x + 4, y + 2),
                                          (x, y + 6), (x - 4, y + 2)), 2)
    else:
        Draw.polygon(surface, color, ((x + 1, y - 7), (x - 5, y + 1), (x, y + 1),
                                      (x - 1, y + 7), (x + 5, y - 2), (x + 1, y - 2)))


@lru_cache(maxsize=1)
def _wave_buffer(size):
    return pygame.Surface(size, pygame.SRCALPHA)


def _wave_bands(bounds, center, outer, inner):
    """Disjoint strips covering the ring; its transparent interior stays untouched."""
    if inner <= 0:
        yield bounds
        return
    cx, cy = center
    for top in range(bounds.top, bounds.bottom, 32):
        bottom = min(top + 32, bounds.bottom)
        nearest = max(0, top - cy, cy - bottom)
        if nearest > outer:
            continue
        span = math.isqrt(outer * outer - nearest * nearest) + 1
        left, right = max(bounds.left, cx - span), min(bounds.right, cx + span + 1)
        farthest = max(abs(top - cy), abs(bottom - cy))
        if farthest < inner:
            gap = math.isqrt(inner * inner - farthest * farthest)
            end = min(right, cx - gap)
            if left < end:
                yield pygame.Rect(left, top, end - left, bottom - top)
            left = max(left, cx + gap)
        if left < right:
            yield pygame.Rect(left, top, right - left, bottom - top)


def draw_air_wave(surface, wave, now):
    if wave is None:
        return
    px, py, started = wave
    progress = (now - started) / config.CHARACTER_FIELDS['radiation']['wave_ms']
    if not 0 <= progress < 1:
        return
    x, y = round(px), round(py)
    width, height = surface.get_size()
    reach = math.hypot(max(x, width - x), max(y, height - y))
    radius = round(23 + reach * progress ** .86)
    if config.reduced_effects:
        alpha = round(240 * (1 - progress) ** .65)
        Draw.circle(surface, (182, 130, 255, alpha), (x, y), radius, 5)
        Draw.circle(surface, (240, 248, 255, alpha), (x, y), max(2, radius - 4), 2)
        return
    image = skill_image('purge-wave')
    if image is not None:
        if not isinstance(surface, RenderSurface):
            surface = RenderSurface(surface, (width, height), (width, height), (0, 0))
        center = surface.point((x, y))
        outer = surface.length(radius + 14)
        inner = max(0, round(outer * .62) - 4)
        dest = pygame.Rect(center[0] - outer, center[1] - outer, 2 * outer, 2 * outer)
        bounds = dest.clip(surface.surface.get_clip())
        opacity = round(255 * (1 - progress) ** .62)
        draw_region(surface, image, dest, bounds, opacity=opacity,
                    clips=_wave_bands(bounds, center, round(outer * 1.035) + 3, inner))
        return
    extent = radius + 26
    visible = pygame.Rect(x - extent, y - extent, extent * 2 + 1, extent * 2 + 1)
    visible = visible.clip((0, 0, width, height))
    if not visible:
        return
    if not isinstance(surface, RenderSurface):
        surface = RenderSurface(surface, (width, height), (width, height), (0, 0))
    pixels = surface.length(visible.w), surface.length(visible.h)
    dest = surface.point(visible.topleft)
    bounds = pygame.Rect(dest, pixels).clip(surface.surface.get_clip())
    if not bounds:
        return
    # The ring expands every frame. A single viewport-sized scratch avoids an
    # allocation per radius and also clips zoomed effects to the actual display.
    buffer = _wave_buffer(surface.surface.get_size())
    buffer.set_clip(bounds)
    layer = RenderSurface(buffer, visible.size, pixels, dest)
    cx, cy = center = (x - visible.x, y - visible.y)
    fade = (1 - progress) ** .7
    if progress < .3:
        Draw.circle(layer, (222, 204, 255, round(104 * (1 - progress / .3))), center, max(4, radius // 3))
    for offset, color, alpha, stroke in (
            (12, (118, 59, 255), 62, 27), (5, (148, 102, 255), 142, 14),
            (0, (222, 200, 255), 245, 7), (-2, (246, 255, 255), 255, 3),
            (-24, (166, 124, 255), 184, 3), (-44, (131, 208, 255), 148, 2)):
        if radius + offset > 0:
            Draw.circle(layer, (*color, round(alpha * fade)), center, radius + offset, stroke)
    for i in range(24):
        angle = i * math.tau / 24 + progress * .32
        dx, dy = math.cos(angle), math.sin(angle)
        distance = radius + 9 + i % 4 * 4
        end = (cx + dx * distance, cy + dy * distance)
        trail = distance - 8 - i % 3 * 8
        Draw.line(layer, (195, 147, 255, round(160 * fade)),
                  (cx + dx * trail, cy + dy * trail), end, 2 + i % 2)
        Draw.circle(layer, (241, 248, 255, round(247 * fade)), end, 2 + i % 2)
    # The innermost stroke is at radius - 44. Early frames also have a central flash.
    inner = layer.length(max(0, radius - 48)) - 2 if progress >= .3 else 0
    for band in _wave_bands(bounds, layer.point(center), layer.length(radius + 26) + 2, inner):
        surface.blit_pixels(buffer, band.topleft, band)
        buffer.fill((0, 0, 0, 0), band)
