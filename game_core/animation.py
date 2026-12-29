"""Small sprite-sheet helper for character and boss animations."""
from functools import lru_cache

import pygame

from .asset_loader import image_asset, image_variant, sprite_sheet_path, web_atlas_frame
from .config import CHARACTER_DEFS
from .bosses.skills import BITE_REPEAT_MS, CHASE_MS, CLAW_DELAY_MS, LASH_MS, TRIDENT_INTERVAL_MS

DOWNWARD_LASER_POSES = {
    'boss_crab': (0, .50, .57),
    'boss_octopus': (1, .50, .64),
    'boss_shark': (1, .70, .74),
    'boss_dragon': (1, .62, .32),
    'boss': (1, .68, .77),
}
# Mouth positions in the replacement art, separate from the gameplay beam origins.
LASER_ART_MOUTHS = {
    'boss_crab': (.50, .54),
    'boss_octopus': (.52, .54),
    'boss_shark': (.53, .76),
    'boss_dragon': (.67, .38),
}

# Left and right edge travel as a fraction of sprite height. Keep the
# central body still and let the claws, tentacles or fins carry the motion.
IDLE_BODY_TRAVEL = {
    'boss_lobster': (-.075, .075),
    'boss_crab': (-.065, .065),
    'boss_octopus': (-.085, .080),
    'boss_shark': (-.11, .025),
    'boss_dragon': (-.075, -.065),
    'boss': (-.095, .035),
}
_IDLE_SWING = (0, .55, 1, .45, -.45, -1)
_ATTACK_POSES = ((2, 1), (2, .65), (2, .25), (3, .60),
                 (3, .35), (3, -.20), (0, -.15), (0, 0))


@lru_cache(maxsize=128)
def _body_pose(sprite, name, swing):
    if not swing:
        return sprite
    width, height = sprite.get_size()
    left, right = IDLE_BODY_TRAVEL[name]
    result = pygame.Surface((width, height), pygame.SRCALPHA)
    # The canvas and body center stay fixed so the pose cannot move the hitbox.
    start, shift = 0, 0
    for x in range(width):
        edge = (2 * x - width + 1) / width
        travel = left if edge < 0 else right
        offset = round(height * travel * swing * edge ** 2)
        if offset != shift:
            if x > start:
                result.blit(sprite, (start, shift), (start, 0, x - start, height))
            start, shift = x, offset
    result.blit(sprite, (start, shift), (start, 0, width - start, height))
    return result


def boss_idle_frame(name, sprite, elapsed):
    if name not in IDLE_BODY_TRAVEL:
        return sprite
    return _body_pose(sprite, name, _IDLE_SWING[elapsed // 135 % len(_IDLE_SWING)])


def _signature_pose(signature, now):
    age = now - signature.impact_at
    if age < 0:
        return 1, -.75
    if signature.key == 'boss':
        if age >= BITE_REPEAT_MS:
            age -= BITE_REPEAT_MS
        return (2, 1) if age < CHASE_MS else (3, .35)
    if signature.key == 'boss_octopus':
        phase = age % LASH_MS / LASH_MS
        return (1, -.75) if phase < .23 else (2, 1) if phase < .72 else (3, .35)
    if signature.key == 'boss_lobster':
        if age < CLAW_DELAY_MS:
            return (2, 1) if age < 135 else (1, -.65)
        age -= CLAW_DELAY_MS
    if signature.key == 'boss_shark':
        if age < 2 * TRIDENT_INTERVAL_MS:
            phase = age % TRIDENT_INTERVAL_MS
            return (2, 1) if phase < 90 else (3, .35) if phase < 155 else (1, -.75)
        age -= 2 * TRIDENT_INTERVAL_MS
    return _ATTACK_POSES[min(7, age // 75)]


_FRAME_CACHE = {}


def frame(name, index):
    key = (name, index, image_variant())
    cached = _FRAME_CACHE.get(key)
    if cached is not None:
        return cached
    path = sprite_sheet_path(name)
    if name.startswith(('enemy_trench_', 'player')):
        pose = web_atlas_frame(path, index % 4 if name.startswith('player') else index)
        if pose is not None:
            if len(_FRAME_CACHE) >= 256:
                _FRAME_CACHE.clear()
            _FRAME_CACHE[key] = pose
            return pose
    sheet = image_asset(path)
    if sheet is None:
        return None
    size = sheet.get_height()
    count = sheet.get_width() // size
    if not count:
        return None
    result = square_frame(sheet, index % count, size)
    if len(_FRAME_CACHE) >= 256:
        _FRAME_CACHE.clear()
    _FRAME_CACHE[key] = result
    return result


@lru_cache(maxsize=192)
def square_frame(sheet, index, size, *, row=0):
    return sheet.subsurface((index * size, row * size, size, size))


@lru_cache(maxsize=128)
def _visible_height_ratio(sprite):
    return sprite.get_bounding_rect(min_alpha=33).height / sprite.get_height()


def clear_sprite_cache():
    _FRAME_CACHE.clear()
    square_frame.cache_clear()
    _visible_height_ratio.cache_clear()
    _body_pose.cache_clear()


def boss_action_size(sprite, idle, size):
    """Compensate for frame padding while limiting changes from pose to pose."""
    visible = _visible_height_ratio(sprite)
    idle_visible = _visible_height_ratio(idle)
    if not visible or not idle_visible:
        return size
    scale = max(.85, min(1.30, idle_visible / visible))
    return tuple(max(1, round(value * scale)) for value in size)


def action_frame(start, now):
    if start is None:
        return None
    elapsed = now - start
    return min(3, elapsed // 150) if 0 <= elapsed < 600 else None


def player_combat_sheets(character):
    if character not in CHARACTER_DEFS:
        return ('player1_attack', 'player1_fisher_grenade')
    actions = ['attack', 'hurt', *(skill.skill_type for skill in CHARACTER_DEFS[character].skills)]
    if character == 'radiation':
        actions.extend(('radiation_laser', 'dart_shield'))
    return tuple(f'player_{character}_{action}' for action in actions)


def player_frame(player, name, now, downed_age=None):
    moving = player.animation_move_at is not None and 0 <= now - player.animation_move_at < 150
    custom = player.character in CHARACTER_DEFS
    if custom:
        if downed_age is not None:
            return frame(name + '_down', min(3, max(0, downed_age) // 120)) or frame(name + '_back', 0)
        if player.animation_hit_at is not None:
            elapsed = now - player.animation_hit_at
            if 0 <= elapsed < 240:
                sprite = frame(name + '_hurt', elapsed // 60)
                if sprite is not None:
                    return sprite

    index = action_frame(player.animation_skill_at, now)
    if index is not None and player.animation_skill:
        sprite = frame(name + '_' + player.animation_skill, index) or frame(name + '_cast', index)
        if sprite is not None:
            return sprite

    if custom or name == 'player1':
        elapsed = now - player.last_shot_time
        if player.last_shot_time > 0 and 0 <= elapsed < 180:
            sprite = frame(name + '_attack', elapsed // 45)
            if sprite is not None:
                return sprite
        if not moving:
            return (frame(name + '_run', now // 400 % 4)
                    or frame(name + '_idle', now // 240 % 4)
                    or frame(name + '_back', 0))

    frame_ms = 120 if moving else 480
    return frame(name + '_run', now // frame_ms % 4) or frame(name + '_back', 0)


def boss_frame(boss, now):
    mode = getattr(boss, 'fusion_mode', None)
    if boss.bdef['key'] == 'boss_zongzong' and mode:
        index = action_frame(getattr(boss, 'fusion_started_at', None), now)
        if index is not None:
            sprite = frame('boss_zongzong_' + ('rage' if mode == 'rage' else 'fusion'), index)
            if sprite is not None:
                return sprite
    warning = getattr(boss, 'laser_warning_start', 0)
    laser_active = now < getattr(boss, 'laser_active_until', 0)
    if warning or laser_active:
        pose = DOWNWARD_LASER_POSES.get(boss.bdef['key'])
        if laser_active and pose and 1 <= boss.bdef.get('campaign_level', 0) <= 6:
            sprite = frame(boss.bdef['key'] + '_laser', pose[0])
            if sprite is not None:
                return sprite
        index = 1 if laser_active else min(1, max(0, (now - warning) // 250))
        name = boss.bdef['key']
        sprite = frame(name + '_laser', index) or frame(name + '_attack', index)
        if sprite is not None:
            return sprite
    start = getattr(boss, 'animation_attack_at', None)
    name = boss.bdef['key']
    if name in IDLE_BODY_TRAVEL:
        signature = getattr(boss, 'signature', None)
        if signature and now < signature.end_at:
            if name == 'boss_dragon':
                # The shot starts at animation age 300; wind up again before the next one.
                elapsed = now - start if start is not None else 0
                if now < signature.impact_at or elapsed >= 600:
                    index, swing = 1, -.75
                elif elapsed < 450:
                    index, swing = 2, 1
                else:
                    index, swing = 3, .35
            else:
                index, swing = _signature_pose(signature, now)
        elif start is not None and 0 <= now - start < 600:
            index, swing = _ATTACK_POSES[(now - start) // 75]
        else:
            return None
        sprite = frame(name + '_attack', index)
        return _body_pose(sprite, name, swing) if sprite is not None else None
    index = action_frame(start, now)
    if index is None:
        return None
    if name == 'boss_zongzong':
        action = 'bomb' if getattr(boss, 'attack_phase', 1) % 2 else 'wave'
        result = frame(name + '_' + action, index)
        if result is not None:
            return result
    return frame(name + '_attack', index)
