"""Campaign control artwork and pictograms for the evacuation touch HUD and guide."""
from functools import lru_cache
import math
import os

import pygame

from ... import bitmap_ui, config
from ...asset_loader import ASSET_DIR, image_asset, scale_surface_cached
from ...mobile_controls import _CHAR_ASSETS, _WEAPON_ASSETS, _character_portrait
from ...render import trim_transparent
from .controls import SKILLS, sortie_actions
from .effect_art import effect_sprite, tinted_sprite
from .skills import grenade_status, skills_for
from .vehicle_sorties import LAUNCH_MISSILE_RELOAD


ICONS = 'modes/run_gun/ui'


_INTERACTION_ICONS = {
    '救援': 'rescue', '进入': 'enter', '拾取': 'cargo', '回收': 'cargo', '接通': 'plug',
    '拆除': 'repair', '启动': 'power', '操作': 'valve',
}
_SORTIE_ICONS = {
    '导弹': 'rocket', '鱼雷': 'rocket', '引爆': 'burst', '举盾': 'shield',
    '救援 / 登艇': 'rescue', '救援 / 挂缆': 'hook', '救援 / 登车': 'rescue', '吊救': 'hook',
    '起吊 / 落钩': 'hook', '操作吊臂': 'hook', '抓索': 'hook', '牵引': 'hook',
    '检修': 'repair', '检修 / 搜索': 'repair', '登艇': 'enter',
    '登车': 'enter', '会合': 'enter', '声呐 / 拖救': 'beacon', '辨认呼号': 'beacon',
    '装药': 'burst', '补给': 'cargo', '设航点': 'waypoint', '扳阀': 'valve', '点亮潮纹': 'rune',
    '落梁': 'hook', '挂缆': 'hook', '放艇': 'hook', '接人': 'rescue', '接驳': 'hook',
}
_INK = {'shoot': (255, 161, 133), 'auto_fire': (125, 232, 177), 'jump': (152, 237, 205),
        'dodge': (156, 222, 255), 'use': (255, 207, 133), 'pause': (201, 225, 239)}


@lru_cache(maxsize=64)
def _cd_badge_text(value, size, color):
    return trim_transparent(config.make_font(size, face='number').render(value, True, color))[0]


@lru_cache(maxsize=8)
def _dodge_glyph(color):
    surf = pygame.Surface((80, 80), pygame.SRCALPHA)
    # Crisp double-chevron dash icon for touch dodge button.
    for offset in (-12, 10):
        pts = [(26 + offset, 18), (50 + offset, 40), (26 + offset, 62),
               (36 + offset, 40)]
        pygame.draw.polygon(surf, (*color, 245), pts)
    return surf


@lru_cache(maxsize=24)
def _slot_icon(source, is_hero=False):
    icon = pygame.Surface((80, 80), pygame.SRCALPHA)
    if source is None:
        return icon
    art = _character_portrait(source) if is_hero else source
    art = trim_transparent(art)[0]
    box = art.get_rect().fit((0, 0, 72, 68) if is_hero else (0, 0, 74, 58))
    box.center = (40, 40)
    icon.blit(scale_surface_cached(art, box.size), box)
    return icon


@lru_cache(maxsize=96)
def _load_icon_art(kind, converted):
    # The shared PNGs already contain alpha and can also be drawn to an off-screen HUD.
    image = pygame.image.load(os.path.join(ASSET_DIR, ICONS, f'{kind}.png'))
    if converted:
        try:
            return image.convert_alpha()
        except pygame.error:
            return image
    return image


def _icon_art(kind):
    return _load_icon_art(kind, pygame.display.get_surface() is not None)


def _glyph(kind, color):
    image = _icon_art(kind)
    return image if kind == 'move' else tinted_sprite(image, color)


@lru_cache(maxsize=24)
def _equipment_icon(source, action):
    icon = pygame.Surface((80, 80), pygame.SRCALPHA)
    art = trim_transparent(source)[0] if source is not None else _glyph(action, (205, 231, 240))
    box = art.get_rect().fit((0, 0, 76, 65))
    box.center = (40, 36)
    icon.blit(scale_surface_cached(art, box.size), box)
    icon.blit(_icon_art('cycle_badge'), (0, 0))
    return icon


@lru_cache(maxsize=16)
def _cooldown_icon(source):
    icon = source.copy()
    icon.fill((155, 155, 155, 255), special_flags=pygame.BLEND_RGBA_MULT)
    return icon


def action_icon(actor, action, *, interaction=None):
    """Return the transparent square icon used for this action in the current scene."""
    player = actor.player
    if action.startswith('weapon:'):
        key = action.split(':', 1)[1]
        return _slot_icon(image_asset(_WEAPON_ASSETS[key], shared_art=True), is_hero=False)
    if action.startswith('hero:'):
        tag = action.split(':', 1)[1]
        asset = _CHAR_ASSETS.get(tag) if tag != 'fisher' else 'modes/run_gun/fisher_idle.png'
        return _slot_icon(image_asset(asset), is_hero=True)
    if action == 'weapon':
        return _equipment_icon(image_asset(_WEAPON_ASSETS[player.current_weapon]), action)
    if action == 'hero':
        return _equipment_icon(image_asset(_CHAR_ASSETS.get(player.character, player.sprite_asset)), action)
    if action == 'dodge':
        return _dodge_glyph(_INK['dodge'])
    if action in SKILLS:
        mech = getattr(actor, 'mech', None)
        if mech is not None and SKILLS.index(action) < 2:
            kind = 'radiation_laser' if action == 'skill1' else 'burst'
            return _glyph(kind, (96, 244, 255))
        skills = skills_for(player.character)
        idx = SKILLS.index(action)
        if idx >= len(skills):
            return _glyph('burst', (200, 220, 232))
        skill = skills[idx]
        ink = config.CHARACTER_DEFS[player.character].color if player.character else (255, 207, 128)
        return _glyph('burst' if skill.skill_type == 'airstrike' else skill.skill_type, ink)
    kind = action
    episode = actor.mission.sortie.episode
    if episode is not None and action in ('shoot', 'jump', 'use'):
        kind = _SORTIE_ICONS.get(sortie_actions(episode).get(action), action)
    elif action == 'use' and interaction is not None:
        kind = _INTERACTION_ICONS.get(interaction.label, action)
    return _glyph(kind, _INK.get(action, (123, 189, 207)))


def draw_web_buttons(actor, target, buttons, interaction):
    episode = actor.mission.sortie.episode
    cooling = {}
    cd_seconds = {}
    skill1_charges = None
    if episode is None:
        mech = getattr(actor, 'mech', None)
        if mech is not None:
            if mech.variant == 'dualcore':
                ready_count, next_ready = mech.rail_status(actor.tick)
                skill1_charges = ready_count
                rail_rem = 0 if ready_count > 0 else max(0, next_ready - actor.tick)
            else:
                rail_rem = max(0, mech.rail_ready - actor.tick)
            for action, remaining, cd_ticks in (
                    ('skill1', rail_rem, mech.rail_cooldown_ticks()),
                    ('skill2', max(0, mech.quake_ready - actor.tick), mech.quake_cooldown_ticks())):
                if remaining > 0:
                    cooling[action] = min(1, remaining / max(1, cd_ticks))
                    cd_seconds[action] = math.ceil(remaining / 60)
            if mech.ram_cd > 0:
                cooling['dodge'] = min(1, mech.ram_cd / 90)
                cd_seconds['dodge'] = math.ceil(mech.ram_cd / 60)
        else:
            for action, skill in zip(SKILLS, skills_for(actor.player.character)):
                if skill.skill_type == 'fisher_grenade':
                    ready_count, next_ready = grenade_status(actor)
                    skill1_charges = ready_count
                    remaining = 0 if ready_count > 0 else max(0, next_ready - actor.tick)
                else:
                    remaining = max(0, actor.cast_ready.get(skill.skill_type, 0) - actor.tick)
                if remaining > 0:
                    cooling[action] = min(1, remaining / max(1, math.ceil(skill.cooldown_ms * .06)))
                    cd_seconds[action] = math.ceil(remaining / 60)
            if getattr(actor, 'dodge_cd', 0) > 0:
                cooling['dodge'] = min(1, actor.dodge_cd / max(1, getattr(actor, 'DODGE_COOLDOWN', 48)))
    elif episode.phase == 'canal' and episode.missile_cooldown:
        cooling['jump'] = (episode.missile_ready_at - episode.clock) / LAUNCH_MISSILE_RELOAD
        cd_seconds['jump'] = episode.missile_cooldown

    for action, rect in buttons.items():
        if action == 'move':
            continue
        is_weapon = action.startswith('weapon:')
        is_hero = action.startswith('hero:')
        dimmed = False
        if is_weapon:
            key = action.split(':', 1)[1]
            owned = key in actor.player.owned_weapons
            active = key == actor.player.current_weapon
            dimmed = not owned
        elif is_hero:
            tag = action.split(':', 1)[1]
            role = None if tag == 'fisher' else tag
            unlocked = role is None or role in actor.player.owned_characters
            active = role == actor.player.character
            dimmed = not unlocked
        else:
            active = actor.auto_fire if action == 'auto_fire' else action in actor.touches.values()
        style = 'attack' if action == 'shoot' or (action == 'use' and interaction) else action
        source = action_icon(actor, action, interaction=interaction)
        if dimmed or (action in cooling and (action != 'skill1' or actor.player.character is not None)):
            source = _cooldown_icon(source)
        round_button = action in ('shoot', 'jump', 'dodge', 'use', 'auto_fire', *SKILLS)
        width = target.length(rect.w * (.84 if (is_weapon or is_hero or action in ('weapon', 'hero')) else .62))
        pad_action = 'auto_fire' if action == 'auto_fire' else ('jump' if action == 'dodge' else action)
        draw_pad(target, rect, pad_action, active, circular=round_button, accent=style == 'attack',
                 icon=source, icon_width=width)
        if active and (is_weapon or is_hero):
            if is_weapon:
                rim = config.WEAPON_DEFS[action.split(':', 1)[1]].color
            else:
                tag = action.split(':', 1)[1]
                rim = config.CHARACTER_DEFS[tag].color if tag != 'fisher' else (239, 193, 115)
            box = pygame.Rect(target.rect(rect)).inflate(-2, -2)
            pygame.draw.rect(target.surface, (*rim, 235), box, width=max(2, target.length(2)),
                             border_radius=max(6, target.length(10)))
        if action in cooling:
            bitmap_ui.progress_ring(target, rect.inflate(-6, -6), (50, 82, 101), (125, 225, 241),
                                    cooling[action], reverse=True)
        # Render clear numeric CD countdown directly on skill buttons (and grenade charges when ready).
        if action in cd_seconds:
            label = _cd_badge_text(f'{cd_seconds[action]}s', max(12, target.length(rect.w * .36)), (255, 224, 130))
            center = target.point(rect.center)
            target.blit_pixels(label, label.get_rect(center=center))
        elif action == 'skill1' and skill1_charges is not None and episode is None:
            badge = _cd_badge_text(f'×{skill1_charges}', max(10, target.length(rect.w * .26)),
                                   (124, 231, 195) if skill1_charges >= 2 else (239, 193, 115))
            cx, cy = target.point(rect.center)
            target.blit_pixels(badge, badge.get_rect(center=(cx, cy + target.length(rect.h * .26))))
        if action == 'shoot' and episode is None and actor.touch_aim and actor.manual_aim:
            direction = pygame.Vector2(actor.manual_aim).normalize()
            edge = pygame.Vector2(rect.center) + direction * rect.w * .40
            angle = 90 - math.degrees(math.atan2(direction.y, direction.x))
            effect_sprite(target, 'modes/run_gun/skin/pointer.png', *edge, rect.w * .17, rect.w * .15,
                          angle=angle, tint=_INK['shoot'])


@lru_cache(maxsize=48)
def button_frame(action, active, circular, accent):
    row = {'shoot': 1, 'jump': 2, 'use': 3, 'auto_fire': 4, 'pause': 5}.get(action, 0)
    column = int(bool(active)) + 2 * int(circular) + 4 * int(bool(accent))
    sheet = bitmap_ui.source('buttons')
    side = sheet.get_width() // 8
    return sheet.subsurface((column*side, row*side, side, side))


def draw_pad(target, rect, action, active, *, circular=False, accent=False, icon=None, icon_width=0):
    tile = button_frame(action, active, circular, accent)
    # Each 160-pixel atlas cell contains a 120-pixel touch face and its outer shadow.
    size = target.length(rect.w * 160 / 120)
    image = scale_surface_cached(tile, (size, size))
    center = target.point(rect.center)
    target.blit_pixels(image, image.get_rect(center=center))
    if icon is not None:
        fit = icon.get_rect().fit((0, 0, icon_width, icon_width))
        target.blit_pixels(scale_surface_cached(icon, fit.size), fit.move(center[0]-icon_width//2, center[1]-icon_width//2))
