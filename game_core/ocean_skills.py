"""Minion projectiles, telegraphs and per-player ocean effects."""
import math
from functools import lru_cache

import pygame

from . import config
from .asset_loader import image_asset, scale_surface_cached
from .entities import BossProjectile
from .minion_warning_art import (draw_bubble, draw_cast_flash, draw_charge_path, draw_minion_arc, draw_minion_aura,
                                 draw_minion_burst, draw_minion_link, draw_minion_ring, draw_minion_wake,
                                 draw_muzzle_cue)
from .render import Draw, RenderSurface, blit_effect, effect_layer
from .skill_art import _fade_cached, draw_sprite, skill_image, skill_sprite
from .visuals import draw_electric_arc, draw_glow


_HOMING_TURN_PER_SECOND = 48
_SHOT_SIZE = 1.76
_SHOT_CONTACT_SIZE = 1.55
_SHOT_CIRCLES = {'pearl': 8, 'electric_ring': 12, 'bubble': 10, 'shell': 10, 'bone_ring': 11}
_SHOT_RINGS = ('electric_ring', 'bone_ring')
_WAKES = {
    'arrow': (4, 'foam'), 'bubble': (5, 'foam'), 'ripple': (6, 'foam'), 'water_wave': (7, 'foam'),
    'lure': (5, 'foam'), 'tube_copy': (5, 'foam'),
    'ink': (7, 'ink'), 'slime_glob': (6, 'ink'), 'ember': (6, 'ember'),
    'blade': (5, 'spark'), 'claw_wave': (5, 'spark'), 'lobster_claw': (6, 'spark'),
    'fist': (6, 'spark'), 'sand_wave': (6, 'spark'), 'star': (4, 'spark'), 'spine': (3, 'spark'),
    'armor_shard': (5, 'spark'), 'rune_blade': (5, 'spark'), 'pearl': (5, 'spark'),
    'pearl_shard': (4, 'spark'), 'trident': (5, 'spark'), 'bone_needle': (4, 'spark'),
    'shell': (5, 'spark'), 'shell_half': (5, 'spark'),
}
_MAX_WAKE_LENGTH = 70
_NACRE_SHARD = 'bosses/ancient_whale/effects/whale_nacre_shard.png'
_SHOT_DETAILS = {'bubble': '水泡', 'pink_ink': '粉色墨团', 'slime': '黏液团', 'blind': '墨团'}
OCEAN_GRIP_MS = {'bubble': 2000, 'pink_ink': 3000}
OCEAN_BLIND_MS = 3000
OCEAN_GRIP_GRACE_MS = 1100
STRIKE_MS = 260
_STAR_POINTS = tuple((math.sin(i * math.tau / 10) * radius, math.cos(i * math.tau / 10) * radius)
                     for i, radius in enumerate((9, 4) * 5))
# Local collision coordinates use (across, forward).
_SHOT_OUTLINES = {
    'arrow': ((0, 12), (5, 4), (2, 4), (2, -6), (4, -10), (-4, -10), (-2, -6), (-2, 4), (-5, 4)),
    'blade': ((-10, -4), (-7, 2), (-3, 6), (2, 7), (10, 1), (3, 2), (-2, 0), (-5, -4)),
    'ripple': ((-9, -3), (-6, 2), (-2, 5), (3, 5), (9, 1), (7, 6), (2, 8), (-4, 7), (-8, 3)),
    'fist': ((-9, -6), (-10, 0), (-7, 6), (-3, 8), (4, 8), (8, 5), (10, 0), (9, -5),
             (5, -2), (0, -1), (-5, -2)),
    'ink': ((-9, -1), (-7, 5), (-3, 8), (2, 9), (7, 5), (10, 2), (9, -4), (5, -6),
            (3, -10), (-1, -7), (-7, -8)),
    'star': _STAR_POINTS,
    'ember': ((-7, 1), (-5, 6), (-1, 9), (4, 7), (7, 3), (5, -3), (2, -9), (0, -5), (-4, -6)),
    'spine': ((0, 11), (5, -5), (2, -9), (-2, -9), (-5, -5)),
    'lure': ((0, 12), (4, 2), (3, -2), (0, -10), (-3, -2), (-4, 2)),
    'slime_glob': ((0, -14), (2, -7), (5, -2), (8, 4), (8, 9), (6, 13), (2, 15), (-2, 15),
                  (-6, 13), (-8, 9), (-8, 4), (-5, -2), (-2, -7)),
    'claw_wave': ((-14, -1), (-11, -5), (-6, -6), (0, -3), (6, -6), (11, -5), (14, -1), (13, 4),
                  (8, 6), (3, 5), (0, 2), (-3, 5), (-8, 6), (-13, 4)),
    'lobster_claw': ((-13, -6), (-11, -10), (-6, -12), (-2, -12), (4, -8), (10, -3), (13, 3),
                     (13, 7), (10, 12), (7, 7), (3, 2), (-2, 1), (-2, 5), (1, 11), (-1, 12),
                     (-6, 10), (-10, 6), (-13, 1)),
    'water_wave': ((-16, 0), (-12, -5), (-7, -8), (7, -8), (12, -5), (16, 0), (13, 5), (8, 8),
                   (-8, 8), (-13, 5)),
    'armor_shard': ((0, 12), (-9, 4), (-8, -5), (1, -10), (10, -4), (7, 5)),
    'rune_blade': ((-12, -6), (-9, 4), (-2, 8), (7, 8), (13, 0), (4, 3), (-4, 1)),
    'trident': ((-7, 10), (-4, 4), (-1, 5), (0, 14), (2, 4), (5, 4), (8, 10),
                (7, 1), (2, -2), (2, -11), (-2, -11), (-2, -2), (-7, 1)),
    'pearl_shard': ((0, 11), (5, 2), (3, -7), (-4, -8), (-6, 1)),
    'shell_half': ((0, 13), (-8, 11), (-12, 2), (-4, -8), (2, -9), (9, -2)),
    'bone_needle': ((0, 15), (-4, 2), (-5, -8), (2, -11), (4, 1)),
    'tube_copy': ((0, 14), (-7, 11), (-9, 0), (-6, -13), (6, -13), (9, 0), (7, 11)),
    'tentacle': ((0, 23), (-6, 14), (-11, 1), (-8, -18), (7, -18), (6, -5), (11, 8), (7, 19)),
    'bite': ((0, 16), (-14, 12), (-19, 3), (-16, -10), (-8, -14), (10, -14), (19, -4), (15, 10)),
    'sand_wave': ((-11, 1), (-9, -1), (-5, -4), (-2, -7), (2, -6), (6, -4), (10, -1), (11, 1),
                  (9, 5), (4, 7), (-4, 7), (-9, 5)),
}
_OUTLINE_BASE_RADIUS = {name: max(math.hypot(x, y) for x, y in pts) for name, pts in _SHOT_OUTLINES.items()}
_SHOT_TEXTURES = {
    'arrow': 'water_arrow', 'blade': 'claw_blade', 'ripple': 'tail_ripple', 'fist': 'mantis_wave',
    'ink': 'octopus_ink', 'star': 'star_spine', 'ember': 'sea_cucumber_ember', 'pearl': 'pearl',
    'spine': 'puffer_spine', 'lure': 'lure_dart', 'trident': 'effects/boss_trident_gold.png',
    'shell': 'ammonite_shell', 'tube_copy': 'enemies/enemy_trench_tubeworm.png',
    'tentacle': 'octopus_tentacle', 'pearl_shard': _NACRE_SHARD,
}
_SKILL_SHOT_ART = {
    'bite': 'shark-bite', 'armor_shard': 'trilobite-fragment', 'rune_blade': 'rune-blade',
    'shell_half': 'shell-fragment', 'bone_needle': 'bone-needle',
}
# Base shapes remain readable by earlier LAN clients. The tint selects distinct artwork and contact geometry.
_SHOT_VARIANTS = {
    (config.OCEAN_WAVE_SKILLS[key]['shape'], config.OCEAN_WAVE_SKILLS[key]['color']): (texture, outline)
    for key, texture, outline in (
        ('crab_red', 'red_claw_blade', 'blade'),
        ('cuttlefish', 'cuttlefish_ink', 'ink'),
        ('jellyfish', 'jellyfish_discharge', 'electric_ring'),
        ('nudibranch', 'nudibranch_glob', 'slime_glob'),
        ('lobster', 'lobster_claws_open', 'lobster_claw'),
        ('turtle', 'turtle_water_wave_wide', 'water_wave'),
        ('flounder', 'flounder_sand_wave', 'sand_wave'),
    )
}
_SHOT_VARIANTS[('spine', config.TRENCH_MINION_SKILLS['trench_urchin']['color'])] = ('urchin_spine', 'spine')
# Older hosts sent the paired claw under this shape and tint.
_SHOT_VARIANTS[('fist', (255, 142, 131))] = ('lobster_claws_closed', 'claw_wave')
_LEGACY_AREA_TEXTURES = {'shock': 'jellyfish_discharge', 'slime': 'nudibranch_slime', 'claws': 'lobster_claws_closed'}
_SHOT_DEFEAT_REASONS = {
    'electric_ring': '被水母电击击败！',
    'slime_glob': '被海蛞蝓黏液击败！',
    'claw_wave': '被龙虾钳击击败！',
    'lobster_claw': '被龙虾钳击击败！',
    'water_wave': '被海龟的水浪击败！',
    'sand_wave': '被比目鱼的沙浪击败！',
}


def _texture_path(stem):
    return stem if '/' in stem else f'effects/ocean/{stem}.png'


OCEAN_EFFECT_IMAGES = tuple(map(_texture_path, dict.fromkeys((
    *_SHOT_TEXTURES.values(), *(texture for texture, _ in _SHOT_VARIANTS.values()),
    'ancient_nautilus_tucked', 'trench_bone_ring', *_LEGACY_AREA_TEXTURES.values(),
))))


def _wave_offset(travel):
    return 10 * math.sin(travel / 27)


def _step_length(motion, speed, travel, reach):
    if motion == 'ink':
        return speed * max(.4, 1 - travel / reach)
    if motion == 'pearl':
        return speed * min(1, .55 + travel / 190)
    if motion == 'ember':
        return speed * min(1.75, .44 + travel / 148)
    return speed


def ocean_skill_origin(enemy):
    return enemy.x, enemy.y + enemy.h - 8


def _launches(enemy, skill):
    x, y = ocean_skill_origin(enemy)
    for angle in skill['angles']:
        yield x, y, enemy.special_aim + angle


def _turned_points(center, angle, points, scale=1.0):
    x, y = center
    angle = math.radians(angle)
    dx, dy = math.sin(angle), math.cos(angle)
    width, length = (scale, scale) if isinstance(scale, (int, float)) else scale
    return [(round(x + side * width * dy + front * length * dx),
             round(y + front * length * dy - side * width * dx)) for side, front in points]


@lru_cache(maxsize=256)
def _oriented_image(image, size, angle):
    fitted = scale_surface_cached(image, size)
    return pygame.transform.rotate(fitted, angle) if angle else fitted


@lru_cache(maxsize=3)
def _lobster_claw_image(pair):
    claw = pair.subsurface((0, 0, pair.get_width() // 2, pair.get_height()))
    # Aim the opening down for a shot with a heading of zero.
    return pygame.transform.rotate(claw.subsurface(claw.get_bounding_rect(min_alpha=128)), -90)


@lru_cache(maxsize=3)
def _downward_nacre_shard(image):
    # The whale also uses this shard. Its point is painted toward the upper right.
    aligned = pygame.transform.rotate(image, -151)
    return aligned.subsurface(aligned.get_bounding_rect(min_alpha=16))


def _blit_ocean_image(surface, stem, center, size, angle=0, opacity=255):
    if stem is None:
        return False
    image = image_asset(_texture_path(stem))
    if image is None:
        return False
    if stem == 'lobster_claws_open':
        image = _lobster_claw_image(image)
    elif stem == _NACRE_SHARD:
        image = _downward_nacre_shard(image)
    rendered = isinstance(surface, RenderSurface)
    if rendered:
        center = surface.point(center)
        size = tuple(surface.length(length) for length in size)
    fitted = _oriented_image(image, size, round(angle) % 360)
    blit = surface.blit_pixels if rendered else surface.blit
    pos = fitted.get_rect(center=center).topleft
    if opacity < 255:
        if opacity <= 0:
            return True
        if fitted.get_width() * fitted.get_height() >= 2048:
            faded, blit_alpha = _fade_cached(fitted, opacity)
            if faded is None:
                return True
            if blit_alpha >= 255:
                blit(faded, pos)
                return True
        prev_alpha = fitted.get_alpha()
        fitted.set_alpha(opacity)
        try:
            blit(fitted, pos)
        finally:
            fitted.set_alpha(prev_alpha)
    else:
        blit(fitted, pos)
    return True


@lru_cache(maxsize=20)
def _shot_art_bounds(outline):
    if outline in _SHOT_CIRCLES:
        radius = round(_SHOT_CIRCLES[outline] * _SHOT_SIZE)
        return pygame.Rect(-radius, -radius, 2 * radius + 1, 2 * radius + 1)
    xs, ys = zip(*_SHOT_OUTLINES[outline])
    left, top = round(min(xs) * _SHOT_SIZE), round(min(ys) * _SHOT_SIZE)
    return pygame.Rect(left, top, round(max(xs) * _SHOT_SIZE) - left + 1,
                       round(max(ys) * _SHOT_SIZE) - top + 1)


def _shot_style(shape, color):
    return _SHOT_VARIANTS.get((shape, tuple(color)), (_SHOT_TEXTURES.get(shape), shape))


def _ring_width(radius):
    return max(4, round(radius * .29))


def _draw_shot_ring(surface, center, radius, outline, color, phase, opacity=255, *, live_at=None):
    electric = outline == 'electric_ring'
    image = skill_image('jellyfish-ring') if electric else image_asset('effects/ocean/trench_bone_ring.png')
    if image is not None:
        live_electric = electric and live_at is not None
        pad = radius + (19 if live_electric else 2)
        layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
        local = (pad, pad)
        # Keep the active rim readable even between the bright forks in the texture.
        rim_width = min(4, radius - 1) if electric else _ring_width(radius)
        Draw.circle(layer, (*color, opacity * 47 // 100), local, radius - 1, rim_width)
        draw_sprite(layer, image, local, (radius * 2, radius * 2),
                    angle=round(math.degrees(phase) / 8) % 45 * 8, opacity=opacity)
        if live_electric:
            anchor = pygame.Vector2(local)
            for index in range(3):
                angle = phase * .64 + index * math.tau / 3
                radial = pygame.Vector2(math.cos(angle), math.sin(angle))
                pulse = .5 + .5 * math.sin(live_at / 68 + index * 2)
                start = anchor + radial * (radius - 3)
                end = anchor + radial.rotate(18) * (radius + 8 + 5 * pulse)
                draw_electric_arc(layer, start, end, (93, 202, 255),
                                  round(150 + pulse * 85), live_at, index)
                Draw.circle(layer, (212, 250, 255, round(115 + 128 * pulse)), end, 2)
        blit_effect(surface, layer, (center[0] - pad, center[1] - pad))
        return
    draw_minion_ring(surface, center, radius, _ring_width(radius), color, phase, opacity, electric=electric)


def rush_strike_pose(enemy, center, shape):
    reach = enemy.w * .83
    position, = _turned_points(center, enemy.special_aim, ((0, reach),))
    size = (1.52, 2.1) if shape == 'tentacle' else (1.6, 1.55)
    return position, tuple(value * enemy.size_scale for value in size)


def make_ocean_shots(enemy, skill):
    linked = skill.get('effect') == 'chain'
    homing_ms = skill.get('homing_ms', 0)
    homing_target = enemy.special_target if homing_ms else None
    shots = []
    for index, (x, y, angle) in enumerate(_launches(enemy, skill)):
        side = -1 if index == 0 else 1
        shot = OceanSkillShot(x, y, angle, skill['speed'], skill.get('motion', 'straight'),
                              skill['shape'], skill['color'], reach=skill.get('reach'),
                              size=skill.get('size', (1., 1.)), effect=skill.get('effect'), side=side,
                              homing_ms=homing_ms, homing_target=homing_target)
        if linked:
            shot.chain_key = (x, y, config.game_ticks())
            shot.chain_index = index
        shots.append(shot)
    return shots


def draw_linked_needles(surface, shots, now):
    groups = {}
    for shot in shots:
        if getattr(shot, 'chain_key', None) is not None:
            groups.setdefault(tuple(shot.chain_key), []).append(shot)
    for group in groups.values():
        group.sort(key=lambda shot: shot.chain_index)
        for left, right in zip(group, group[1:]):
            if right.chain_index - left.chain_index == 1:
                draw_minion_arc(surface, (left.x, left.y), (right.x, right.y),
                                (255, 181, 75), now, left.chain_index, opacity=194)


class OceanHazard:
    """Area effect provided by older LAN hosts."""

    def draw(self, surface):
        center = self.x, self.y
        rx, ry = self.radii
        size = 2 * rx + 1, 2 * ry + 1
        if not _blit_ocean_image(surface, _LEGACY_AREA_TEXTURES[self.shape], center, size, self.angle):
            points = [(rx * math.cos(i * math.tau / 20), ry * math.sin(i * math.tau / 20)) for i in range(20)]
            Draw.polygon(surface, self.tint, _turned_points(center, self.angle, points))


def _draw_spell_shape(surface, center, angle, outline, color, size, opacity=255, *, texture=None, spin=0):
    across, length = size
    if texture is not None and outline not in _SHOT_RINGS:
        bounds = _shot_art_bounds(outline)
        art_center, = _turned_points(center, angle, (bounds.center,), size)
        pixels = (max(2, round(bounds.w * across)), max(2, round(bounds.h * length)))
        # A tube copy travels plume-first in both the muzzle preview and the flying pose.
        turn = 180 if outline == 'tube_copy' else spin
        if _blit_ocean_image(surface, texture, art_center, pixels, angle + turn, opacity):
            return
    if outline == 'bubble':
        draw_bubble(surface, center, across * 19, color, opacity)
        return
    if outline in _SHOT_RINGS:
        radius = max(6, round(_SHOT_CIRCLES[outline] * _SHOT_CONTACT_SIZE * max(size)))
        _draw_shot_ring(surface, center, radius, outline, color, math.radians(angle), opacity)
        return
    if outline in _SHOT_CIRCLES:
        radius = max(3, round(_SHOT_CIRCLES[outline] * _SHOT_SIZE * max(size)))
        draw_glow(surface, center, radius + 4, color, opacity // 3)
        Draw.circle(surface, (*color, opacity * 4 // 5), center, radius, 3)
        Draw.circle(surface, (240, 251, 255, opacity * 3 // 4), center, max(2, radius - 2), 1)
        return
    if name := _SKILL_SHOT_ART.get(outline):
        bounds = _shot_art_bounds(outline)
        art_center, = _turned_points(center, angle, (bounds.center,), size)
        if skill_sprite(surface, name, art_center, (bounds.w * across, bounds.h * length),
                        angle=round(angle), opacity=opacity):
            return
    points = _turned_points(center, angle, _SHOT_OUTLINES[outline], (across * _SHOT_SIZE, length * _SHOT_SIZE))
    xs, ys = zip(*points)
    left, top = min(xs) - 4, min(ys) - 4
    layer = effect_layer(surface, (max(xs) - left + 5, max(ys) - top + 5))
    anchor = pygame.Vector2(center) - (left, top)
    local = [pygame.Vector2(x - left, y - top) for x, y in points]
    shade = tuple(round(value * .43) for value in color)
    edge = tuple(round(value * .6 + 102) for value in color)
    Draw.lines(layer, (*color, opacity // 4), True, local, 5)
    Draw.polygon(layer, (*shade, opacity * 9 // 10), local)
    Draw.polygon(layer, (*color, opacity * 4 // 5), [anchor.lerp(point, .74) for point in local])
    Draw.polygon(layer, (*edge, opacity * 9 // 10), local, 1)
    heading = math.radians(angle)
    forward = pygame.Vector2(math.sin(heading), math.cos(heading))
    crest = max(local, key=lambda point: (point - anchor).dot(forward))
    Draw.line(layer, (*edge, opacity * 3 // 4), anchor.lerp(crest, .23), anchor.lerp(crest, .84), 2)
    if outline == 'bite':
        mouth = _turned_points(anchor, angle, ((0, 13), (-11, 8), (-13, -3), (-7, -10),
                                              (7, -10), (13, -3), (11, 8)),
                               (across * _SHOT_SIZE, length * _SHOT_SIZE))
        Draw.polygon(layer, (16, 41, 65, opacity), mouth)
        for side in (-1, 1):
            for front in (-7, 0, 7):
                teeth = _turned_points(anchor, angle,
                                       ((side * 14, front - 2), (side * 14, front + 3), (side * 7, front)),
                                       (across * _SHOT_SIZE, length * _SHOT_SIZE))
                Draw.polygon(layer, (242, 252, 255, opacity), teeth)
    blit_effect(surface, layer, (left, top))


def draw_ocean_release(surface, enemy, skill, now):
    action = skill.get('action')
    duration = 550 if action == 'dive' else 260
    age = now + duration - enemy.ocean_action_until
    if action is None and 0 <= age < 145:
        draw_cast_flash(surface, ocean_skill_origin(enemy), enemy.special_aim, skill['color'], age / 145)
    elif action in ('dive', 'divide') and not enemy.ocean_dash and 0 <= age < 240:
        anchor = enemy.rect().midbottom if action == 'dive' else enemy.rect().center
        progress = age / 240
        width = enemy.w * (1 + progress)
        if action == 'divide' and skill_sprite(surface, 'comb-split', anchor, (width, width * .72),
                                              opacity=round(255 * (1 - progress))):
            return
        draw_minion_burst(surface, anchor, round(enemy.w * .74), skill['color'], progress,
                          sparks=6 if action == 'dive' else 3)


def draw_legacy_minion_windups(surface, shots, now):
    groups = {}
    for shot in shots:
        kind = getattr(shot, 'skill', None)
        if kind in ('guided_missile', 'pearl_fragment') and now < shot.spawn_time + shot.warning_ms:
            key = kind, shot.spawn_time, shot.origin_x, shot.origin_y
            groups.setdefault(key, []).append(shot)
    for (kind, started, x, y), group in groups.items():
        left, right = min(shot.angle for shot in group), max(shot.angle for shot in group)
        color = (255, 147, 75) if kind == 'guided_missile' else (237, 210, 159)
        progress = max(0, (now - started) / group[0].warning_ms)
        draw_muzzle_cue(surface, (x, y), (left + right) / 2, (right - left) / 2, color, progress)


def draw_ocean_warning(surface, enemy, skill, now):
    progress = max(0, min(1, 1 - (enemy.special_attack_at - now) / skill['warning_ms']))
    color = skill['color']
    action = skill.get('action')
    if action in ('rush', 'dive'):
        origin = enemy.rect().center
        target = getattr(enemy, 'ocean_dash_target', None)
        if target is not None:
            arrival = pygame.Rect(int(target[0] - enemy.w // 2), int(target[1]), enemy.w, enemy.h)
            draw_charge_path(surface, origin, arrival.center, enemy.w, color, progress)
            if action == 'rush' and progress > .18:
                center, size = rush_strike_pose(enemy, arrival.center, skill['shape'])
                texture, outline = _shot_style(skill['shape'], color)
                _draw_spell_shape(surface, center, enemy.special_aim, outline, color, size,
                                  round(105 * progress), texture=texture)
        draw_glow(surface, origin, max(10, enemy.w // 2), color, round(85 + progress * 85))
        return
    if action in ('guard', 'divide'):
        center = enemy.rect().center
        draw_glow(surface, center, max(10, enemy.w // 2), color, round(65 + progress * 100))
        draw_minion_aura(surface, center, round(enemy.w * (.57 + progress * .13)), color,
                         progress, 2 if action == 'guard' else 3)
        return
    texture, outline = _shot_style(skill['shape'], color)
    factor = .55 + progress * .25
    across, length = skill.get('size', (1., 1.))
    aspect = (1 + (across - 1) * .5, 1 + (length - 1) * .5)
    size = aspect[0] * factor, aspect[1] * factor
    distance = (20 if len(skill['angles']) > 1 else 7) + 5 * progress
    opacity = 120 + round(progress * 100)
    launches = tuple(_launches(enemy, skill))
    x, y, first = launches[0]
    last = launches[-1][2]
    draw_muzzle_cue(surface, (x, y), (first + last) / 2, abs(last - first) / 2, color, progress)
    centers = []
    for x, y, angle in launches:
        center, = _turned_points((x, y), angle, ((0, distance),))
        centers.append(center)
        _draw_spell_shape(surface, center, angle, outline, color, size, opacity, texture=texture)
    if skill.get('effect') == 'chain':
        for i, (left, right) in enumerate(zip(centers, centers[1:])):
            draw_minion_link(surface, left, right, (255, 209, 140), now, i)


class OceanSkillShot(BossProjectile):
    def __init__(self, x, y, angle, speed, motion, shape, color, *, reach=None, size=(1., 1.),
                 effect=None, side=1, homing_ms=0, homing_target=None):
        super().__init__(x, y, angle, speed, homing=bool(homing_ms))
        self.homing_duration = homing_ms or None
        self.homing_target = homing_target
        self.motion = motion
        self.shape = shape
        self.max_lifetime = STRIKE_MS if motion == 'strike' else None
        self.tint = color
        self.travel = 0.
        self.reach = reach
        if size != (1., 1.):
            self.size = size
        if effect:
            self.effect = effect
        if motion == 'sweep':
            self.side = side
        self._update_radius()

    def _scale(self):
        across, length = getattr(self, 'size', (1., 1.))
        if self.motion == 'grow':
            growth = 1 + .95 * min(1., self.travel / 285)
            return across * growth, length * growth
        return across, length

    def _update_radius(self):
        _, outline = _shot_style(self.shape, self.tint)
        radius = _SHOT_CIRCLES.get(outline)
        if radius is None:
            radius = _OUTLINE_BASE_RADIUS.get(outline)
            if radius is None:
                radius = max(math.hypot(x, y) for x, y in _SHOT_OUTLINES[outline])
                _OUTLINE_BASE_RADIUS[outline] = radius
        self.r = round(radius * _SHOT_CONTACT_SIZE * max(self._scale()))

    def update(self, target_x=None, target_y=None):
        age = config.game_ticks() - self.spawn_time
        if self._expired(age):
            self.alive = False
            return
        if self.motion == 'strike':
            return
        step = _step_length(self.motion, self.speed, self.travel, self.reach)
        distance = self.travel + step
        sway = 0
        if self.motion == 'wave':
            sway = _wave_offset(distance) - _wave_offset(self.travel)
        elif self.motion == 'sweep':
            sway = self.side * 3.2 * math.cos(distance / 47)
        self.prev_x, self.prev_y = self.x, self.y
        self.travel = distance
        if self.motion == 'grow':
            self._update_radius()
        if self.homing:
            if age >= self.homing_duration or target_x is None or target_y is None:
                self.homing = False
                self.homing_target = None
            else:
                desired = math.degrees(math.atan2(target_x - self.x, target_y - self.y))
                delta = (desired - self.angle + 180) % 360 - 180
                turn = _HOMING_TURN_PER_SECOND / config.FPS
                self.angle += max(-turn, min(turn, delta))
        rad = math.radians(self.angle)
        dx, dy = math.sin(rad), math.cos(rad)
        self.x += dx * step + dy * sway
        self.y += dy * step - dx * sway
        # Include the painted silhouette and the longest wake when leaving the viewport.
        if self._outside_screen(max(self.r * _SHOT_SIZE / _SHOT_CONTACT_SIZE + 20, _MAX_WAKE_LENGTH + 10)):
            self.alive = False

    def shatter_near(self, target):
        if getattr(self, 'effect', None) != 'shatter' or self.travel < 24:
            return ()
        if math.dist((self.x, self.y), target.rect().center) > 82:
            return ()
        angle = self._heading()
        children = []
        for offset in (-63, -23, 23, 63):
            x, y = _turned_points((self.x, self.y), angle + offset, ((0, 11),))[0]
            children.append(OceanSkillShot(x, y, angle + offset, 5.1, 'straight',
                                          'pearl_shard', (255, 217, 153), size=(1.2, 1.14)))
        return children

    def _heading(self):
        dx, dy = self.x - self.prev_x, self.y - self.prev_y
        return math.degrees(math.atan2(dx, dy)) if dx or dy else self.angle

    @property
    def defeat_reason(self):
        effect = getattr(self, 'effect', None)
        if effect in _SHOT_DETAILS:
            return f'被{_SHOT_DETAILS[effect]}击败！'
        _, outline = _shot_style(self.shape, self.tint)
        return _SHOT_DEFEAT_REASONS.get(outline, '被怪物技能击败！')

    def hits_rect(self, rect):
        if getattr(self, 'strike_spent', False):
            return False
        center = (round(self.x), round(self.y))
        dx = max(rect.left - center[0], center[0] - (rect.right - 1), 0)
        dy = max(rect.top - center[1], center[1] - (rect.bottom - 1), 0)
        if dx * dx + dy * dy > self.r * self.r:
            return False
        _, outline = _shot_style(self.shape, self.tint)
        if outline in _SHOT_CIRCLES:
            if outline not in _SHOT_RINGS:
                return True
            outer_x = max(abs(rect.left - center[0]), abs(rect.right - 1 - center[0]))
            outer_y = max(abs(rect.top - center[1]), abs(rect.bottom - 1 - center[1]))
            inner_radius = self.r - _ring_width(self.r)
            return outer_x * outer_x + outer_y * outer_y >= inner_radius * inner_radius
        scale = tuple(k * _SHOT_CONTACT_SIZE for k in self._scale())
        points = _turned_points(center, self._heading(), _SHOT_OUTLINES[outline], scale)
        # Edge intersections and a rect fully enclosed by the silhouette both count.
        x, y = rect.center
        inside = False
        ax, ay = points[-1]
        for bx, by in points:
            if rect.clipline((ax, ay), (bx, by)):
                return True
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                inside = not inside
            ax, ay = bx, by
        return inside

    def draw(self, surface):
        center = (round(self.x), round(self.y))
        shape = getattr(self, 'shape', None)  # Older host snapshots omit the silhouette.
        if shape is None:
            super().draw(surface)
            return
        texture, outline = _shot_style(shape, self.tint)
        if outline in _SHOT_RINGS:
            _draw_shot_ring(surface, center, self.r, outline, self.tint, self.travel / 17,
                            live_at=config.game_ticks())
            return
        angle = self._heading()
        across, length = self._scale()
        opacity = 255
        if self.motion == 'strike':
            opacity = max(0, 255 - round(165 * (config.game_ticks() - self.spawn_time) / STRIKE_MS))
        if outline in _WAKES and self.travel > 2:
            width, accent = _WAKES[outline]
            tracking = getattr(self, 'homing', False)
            distance = min(self.travel, _MAX_WAKE_LENGTH, 27 + self.r * 1.2 + 12 * tracking)
            rad = math.radians(angle)
            dx, dy = math.sin(rad), math.cos(rad)
            tail = center[0] - dx * distance, center[1] - dy * distance
            draw_minion_wake(surface, tail, center, self.tint, width + 2 * tracking,
                             accent=accent, phase=self.travel / 62)
            if outline in ('ripple', 'water_wave'):
                for side in (-1, 1):
                    offset = self.r * .54 * side
                    crest = (center[0] + dy * offset, center[1] - dx * offset)
                    wake = (crest[0] - dx * distance * .6, crest[1] - dy * distance * .6)
                    draw_minion_wake(surface, wake, crest, self.tint, 4,
                                     accent='foam', phase=self.travel / 62 + side * .12)
            elif outline == 'ember':
                draw_glow(surface, center, self.r + 8, (255, 126, 54), 206)
        if getattr(self, 'effect', None) == 'shatter':
            radius = self.r + 6 + round(2 * math.sin(self.travel / 10))
            draw_minion_ring(surface, center, radius, 3, (255, 209, 139), self.travel / 14, 150)
        _draw_spell_shape(surface, center, angle, outline, self.tint, (across, length), opacity,
                          texture=texture, spin=self.travel * 2 if outline == 'shell' else 0)


def draw_player_ocean_stain(surface, player, now, scale=1):
    grip = getattr(player, 'ocean_grip', None)
    if grip not in ('pink_ink', 'slime') or not player.ocean_move_locked(now):
        return
    radius = max(8, round(player.rect().w * .67 * scale))
    color = (241, 133, 224) if grip == 'pink_ink' else (183, 235, 101)
    stem = 'octopus_ink' if grip == 'pink_ink' else 'nudibranch_glob'
    center = player.x, min(player.y, player.bottom_limit(scale)) + radius * .42
    if grip == 'slime' and player.ocean_push:
        dx, dy = player.ocean_push
        draw_minion_wake(surface, (center[0] - dx * 5, center[1] - dy * 5), center, color, radius * .74)
    _blit_ocean_image(surface, stem, center, (2 * radius, round(radius * 1.45)), opacity=144)
    pad = radius + 4
    layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
    oval = (pad - radius, pad - radius * .48, radius * 2, radius * .96)
    Draw.ellipse(layer, (*color, 66), oval, 4)
    Draw.arc(layer, (*color, 199), oval, math.pi + .3, math.tau - .3, 2)
    for i in range(3):
        angle = now / 120 + i * math.tau / 3
        point = pad + radius * .82 * math.cos(angle), pad + radius * .43 * math.sin(angle)
        Draw.circle(layer, (*color, 194), point, 2)
    blit_effect(surface, layer, (center[0] - pad, center[1] - pad))


@lru_cache(maxsize=1)
def _ink_screen():
    ink = pygame.Surface((320, 240), pygame.SRCALPHA)
    blooms = ((86, 129, 219, 146), (166, 83, 210, 123), (167, 145, 225, 173),
              (246, 121, 174, 133), (101, 61, 97, 63), (245, 58, 103, 67),
              (66, 177, 96, 68), (228, 185, 113, 57), (284, 177, 63, 65),
              (31, 64, 24, 21), (292, 41, 21, 16), (25, 216, 30, 19))
    for step in range(32):
        progress = step / 31
        scale = 1.05 - progress * .396
        alpha = round(248 * math.sin(progress * math.pi / 2) ** 1.35)
        color = (round(19 - 11 * progress), round(10 - 5 * progress), round(34 - 22 * progress), alpha)
        for x, y, w, h in blooms:
            pygame.draw.ellipse(ink, color, (x - w * scale / 2, y - h * scale / 2, w * scale, h * scale))
    return ink


def draw_ocean_blindness(surface, player, now):
    remaining = getattr(player, 'ocean_blind_until', 0) - now
    if remaining <= 0:
        return
    bounds = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
    opacity = round(255 * min(1, remaining / 260))
    center = tuple(edge / 2 for edge in bounds)
    if skill_sprite(surface, 'ink-overlay', center, bounds, opacity=opacity):
        return
    ink = _ink_screen()
    if remaining < 260:
        ink = ink.copy()
        ink.set_alpha(round(255 * remaining / 260))
    if isinstance(surface, RenderSurface):
        surface.blit(ink, (0, 0), logical_size=bounds, static=True)
    else:
        surface.blit(scale_surface_cached(ink, bounds), (0, 0))
