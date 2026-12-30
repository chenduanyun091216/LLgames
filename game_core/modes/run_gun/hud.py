"""Evacuation objectives, life, cooldowns and touch controls."""
from functools import lru_cache
import math
import sys
from typing import NamedTuple

import pygame

from ... import bitmap_ui, config, keycaps
from ...arcade import font_at
from ...asset_loader import image_asset, scale_surface_cached
from ...controls import DESKTOP_WEAPON_KEYS, key_name
from ...mobile_controls import _CHAR_ASSETS, _WEAPON_ASSETS, _character_portrait
from ...render import trim_transparent
from . import FISHER_NAME
from .controls import INTERACT, SKILLS, sortie_actions, web_stick_area
from .encounter import BOSSES
from .mission import (CORE_DAMAGE, REVIVE_REACH, SIGNAL_REACH, SIGNAL_STAGES, SIGNAL_TICKS, SUPPLY_REACH,
                      VALVE_REACH, VALVE_STAGES, VALVE_TICKS, WINCH_REACH, WINCH_TICKS)
from .mech import (DUALCORE_FLIGHT_COOLDOWN, DUALCORE_RAIL_COOLDOWN,
                   MECH_MISSILE_INTERVAL, MECH_QUAKE_COOLDOWN, MECH_RAIL_COOLDOWN)
from .skills import grenade_status, skills_for
from .stage import CARGO_FLOOR, CARGO_X, SECTORS
from .stage_mechanics import AIR_BUFFS, HEAVY_WEAPONS, stage_mechanic
from .supplies import CREW_SUPPLIES
from .touch_icons import action_icon, draw_pad, draw_web_buttons


PANEL = (10, 26, 39)
RIM = (58, 87, 103)
TEXT = (236, 241, 239)
MUTED = (165, 195, 200)
AMBER = (239, 193, 115)
MINT = (124, 231, 195)
DANGER = (254, 137, 101)
FPS_COLOR = (180, 220, 232)


@lru_cache(maxsize=512)
def label_image(value, size, color, bold, face=None):
    return font_at(size, bold, face).render(value, True, color)


def _blit_digits(surface, value, x, cy, size, color):
    # Render numeric counters per-digit so unbounded score/timer values never churn label_image.
    cursor = x
    for ch in value:
        glyph = label_image(ch, size, color, False, 'number')
        surface.blit_pixels(glyph, (cursor, cy - glyph.get_height() // 2))
        cursor += glyph.get_width()


def text(surface, value, x, y, size=16, color=TEXT, bold=False, *, center=False, face=None):
    image = label_image(value, surface.length(size), color, bold, face)
    point = surface.point((x, y))
    if center:
        point = image.get_rect(midtop=point).topleft
    surface.blit_pixels(image, point)


def panel(surface, rect, edge=RIM):
    bitmap_ui.plate(surface, rect, PANEL, edge=edge, radius=8)


@lru_cache(maxsize=256)
def _trim_label(image):
    """Dedicated trim cache for HUD text so dynamic labels never evict static sprites from render.trim_transparent."""
    bounds = image.get_bounding_rect()
    return image.subsurface(bounds) if bounds else image


def bar(surface, rect, fraction, color):
    # Cache only the FULL bar size (O(1) entries) and clip blit area to fill_w (zero smoothscale thrashing!).
    box, blit = bitmap_ui.pixels(surface, rect)
    if box.w <= 0 or box.h <= 0:
        return
    track = scale_surface_cached(bitmap_ui.tinted(bitmap_ui.source('meter'), (39, 56, 66)), box.size)
    blit(track, box.topleft)
    frac = min(1.0, max(0.0, fraction))
    fill_w = round(box.w * frac)
    if fill_w > 0:
        fill = scale_surface_cached(bitmap_ui.tinted(bitmap_ui.source('meter'), tuple(color)), box.size)
        blit(fill, box.topleft, (0, 0, fill_w, box.h))


def _mech_skills(mech=None):
    if getattr(mech, 'variant', 'titan') == 'dualcore':
        return (
            config.SkillDef('双核贯星炮', DUALCORE_RAIL_COOLDOWN * 1000 // 60, 'U', 'mech_rail'),
            config.SkillDef('极光飞行', DUALCORE_FLIGHT_COOLDOWN * 1000 // 60, 'I', 'mech_quake'),
        )
    return (
        config.SkillDef('裂地重炮', MECH_RAIL_COOLDOWN * 1000 // 60, 'U', 'mech_rail'),
        config.SkillDef('震地过载', MECH_QUAKE_COOLDOWN * 1000 // 60, 'I', 'mech_quake'),
    )


def skill_slots(character, mech=None):
    skills = _mech_skills(mech) if mech is not None else skills_for(character)
    return [(f'skill{i}', skill.name, skill.skill_type) for i, skill in enumerate(skills, 1)]


def skill_remaining(actor, kind):
    if kind == 'mech_rail':
        mech = getattr(actor, 'mech', None)
        if mech is None:
            return 0
        ready_count, next_ready = mech.rail_status(actor.tick)
        return 0 if ready_count > 0 else max(0, math.ceil((next_ready - actor.tick) / 60))
    if kind == 'mech_quake':
        mech = getattr(actor, 'mech', None)
        return 0 if mech is None else max(0, math.ceil((mech.quake_ready - actor.tick) / 60))
    if kind == 'fisher_grenade':
        ready_count, next_ready = grenade_status(actor)
        return 0 if ready_count > 0 else max(0, math.ceil((next_ready - actor.tick) / 60))
    return max(0, math.ceil((actor.cast_ready.get(kind, 0) - actor.tick) / 60))


def active_buffs(actor):
    """Return all currently active buffs without hiding score or colliding with each other."""
    now = actor.tick * 1000 // 60
    player = actor.player
    buffs = []
    laser = actor.radiation.laser_until - now
    if laser > 0 and getattr(actor.radiation, 'turret_shots', 0) > 0:
        buffs.append((f'激光炮 ×{actor.radiation.turret_shots}', (211, 182, 254)))
    elif laser > 0:
        buffs.append((f'激光炮 {math.ceil(laser / 1000)}s', (211, 182, 254)))
    if player.fire_shield_until > now and player.fire_shield_hits:
        buffs.append((f'火盾 ×{player.fire_shield_hits}', AMBER))
    if player.water_boost_until > now:
        buffs.append((f'潮汐 {math.ceil((player.water_boost_until - now) / 1000)}s', MINT))
    air_code = getattr(actor, 'air_buff', None)
    air_rem = getattr(actor, 'air_buff_until', 0) - now
    if air_code in AIR_BUFFS and air_rem > 0:
        spec = AIR_BUFFS[air_code]
        detail = f'{spec.short} ×{getattr(actor, "air_shield", 0)}' if air_code == 'AEGIS' else f'{spec.short} {math.ceil(air_rem / 1000)}s'
        buffs.append((detail, spec.color))
    heavy = getattr(actor, 'heavy_weapon', None)
    heavy_ammo = getattr(actor, 'heavy_ammo', 0)
    if heavy and heavy_ammo > 0:
        hspec = HEAVY_WEAPONS.get(heavy)
        hlabel = f'{hspec.name[:2]} ×{heavy_ammo}' if hspec else f'{heavy} ×{heavy_ammo}'
        buffs.append((hlabel, hspec.color if hspec else (255, 206, 102)))
    mech = getattr(actor, 'mech', None)
    if mech is not None and mech.is_piloted:
        rem = max(0, math.ceil((mech.energy_until - actor.tick) / 60))
        buffs.append((f'泰坦机甲 {rem}s · 甲×{mech.armor}', (96, 244, 255)))
    if getattr(actor, 'dodge_cd', 0) > 0:
        buffs.append((f'闪避 {math.ceil(actor.dodge_cd / 60)}s', MUTED))
    return buffs


def combat_status(actor):
    return '积分', str(actor.score), AMBER


def draw_combat_status(actor, surface, x, y, size, *, bold=False):
    label, value, color = combat_status(actor)
    pixels = surface.length(size)
    image = label_image(label, pixels, color, bold)
    rect = image.get_rect(topleft=surface.point((x, y)))
    surface.blit_pixels(image, rect.topleft)
    if value:
        _blit_digits(surface, value, rect.right + surface.length(3), rect.centery, pixels, color)


def draw_fps(actor, surface, right_x, y, size):
    fps = getattr(actor, 'displayed_fps', None)
    value = str(fps) if fps else '--'
    pixels = surface.length(size)
    prefix = label_image('FPS ', pixels, FPS_COLOR, False)
    if fps:
        glyphs = [label_image(ch, pixels, FPS_COLOR, False, 'number') for ch in value]
    else:
        glyphs = [label_image(value, pixels, FPS_COLOR, False)]
    total_width = prefix.get_width() + sum(glyph.get_width() for glyph in glyphs)
    rx, py = surface.point((right_x, y))
    cursor = rx - total_width
    surface.blit_pixels(prefix, (cursor, py))
    cy = py + prefix.get_height() // 2
    cursor += prefix.get_width()
    for glyph in glyphs:
        surface.blit_pixels(glyph, (cursor, cy - glyph.get_height() // 2))
        cursor += glyph.get_width()


class InteractionHint(NamedTuple):
    label: str
    detail: str
    hold: bool = False


def nearby_interaction(actor, teammates=()):
    mission = actor.mission
    if mission.sortie.episode is not None or not getattr(actor, 'view_alive', actor.state == 'playing'):
        return None
    for mate in teammates:
        if not mate['alive'] and math.hypot(mate['x'] - actor.x, mate['y'] - actor.y) < REVIVE_REACH:
            return InteractionHint('救援', f"扶起 P{mate['slot']}", True)
    sortie = mission.sortie
    if sortie.finished_at is None and abs(actor.x - sortie.station.x) <= sortie.BOARD_REACH:
        return InteractionHint('进入', sortie.station.name)
    ops = mission.operations
    if ops.active and ops.current.task == 'recover' and ops.cell:
        if ops.carrier is None and ops.by_cell(actor):
            return InteractionHint('拾取', '拾取电芯')
        if ops.carrier == actor.slot and ops.by_socket(actor, actor.terrain):
            return InteractionHint('接通', '接通电源')
    if not actor.grounded:
        return None
    if ops.active and ops.current.task == 'breach' and any(r[2] and ops.by_relay(actor, r) for r in ops.relays):
        return InteractionHint('拆除', '拆除联锁', True)
    supply = CREW_SUPPLIES[actor.stage]
    for site, released, recruit in zip(supply.sites, mission.crew_released, mission.crew_recruits):
        if released is None and mission.operated((actor,), *site, SUPPLY_REACH):
            name = config.CHARACTER_DEFS[recruit].name if recruit else supply.crew
            return InteractionHint('救援', f'救出{name}')
    if actor.stage == 0 and not mission.cargo and mission.operated((actor,), CARGO_X, CARGO_FLOOR, SUPPLY_REACH):
        return InteractionHint('回收', '回收物资')
    if actor.encounter.boss['hp'] > 0:
        return None
    if actor.stage == 0 and mission.winch_at is None and mission.operated((actor,), mission.winch_x, 400, WINCH_REACH):
        return InteractionHint('启动', '启动绞盘')
    if actor.stage in VALVE_STAGES:
        for i, value in enumerate(mission.objectives):
            if value < VALVE_TICKS and mission.operated((actor,), actor.EXIT - 155 + i * 120, 400, VALVE_REACH):
                name = {1: '泄压阀', 3: '落桥绞盘', 7: '地热阀', 10: '排风阀'}[actor.stage]
                return InteractionHint('操作', f'{name} {value * 100 // VALVE_TICKS}%', True)
    if (actor.stage in SIGNAL_STAGES and mission.objectives[0] < SIGNAL_TICKS and
            mission.operated((actor,), actor.EXIT - 130, 400, SIGNAL_REACH)):
        task = {6: '点亮主灯', 9: '呼叫撤离舱', 11: '呼叫空运艇'}[actor.stage]
        return InteractionHint('启动', f'{task} {mission.objectives[0] * 100 // SIGNAL_TICKS}%', True)
    return None


def objective(actor, interaction=None):
    mission, world = actor.mission, actor.encounter
    use = '操作' if actor.touch else key_name(INTERACT)
    if interaction:
        if actor.web_controls and actor.touch:
            return ('按住 · ' if interaction.hold else '') + interaction.detail, MINT
        gesture = '按住' if interaction.hold else '轻点'
        control = f'「{interaction.label}」' if actor.touch else f' {use}'
        return f'{gesture}{control} · {interaction.detail}', MINT
    ops = mission.operations
    sortie = mission.sortie
    if ops.active:
        return ops.order(use), DANGER
    if sortie.finished_at is not None and sortie.finished_at > 0 and world.clock - sortie.finished_at < 125:
        return f'回到主线 · 特殊弹 +{sortie.bonus}', MINT
    if world.clock - ops.cleared_at < 120:
        return '封锁解除 · 生命 +1 / 特殊弹 +3', MINT
    if mission.ready(world):
        return ('进入撤离区' if len(actor.party) == 1 and not getattr(actor, 'view_party', False)
                else '存活队员进入撤离区'), MINT
    if sortie.finished_at is None and (not ops.current or sortie.station.x < ops.current.gate):
        if abs(sortie.station.x - actor.x) <= sortie.BOARD_REACH:
            return f'{use} 进入{sortie.station.name}', MINT
        return f'前往{sortie.station.name}', AMBER
    if actor.stage == 0:
        if mission.winch_at is not None:
            remaining = math.ceil((WINCH_TICKS - mission.elapsed) / 60)
            return f'守住船尾    {remaining:02} 秒', DANGER
        if world.boss['hp'] <= 0:
            return f'{use}  启动绞盘呼叫救援艇', AMBER
        if 2400 < actor.x < CARGO_X + 480:
            return ('物资在手 · 护送至船尾' if mission.cargo else '上甲板捷径  /  下货舱搜物资'), AMBER
    if actor.stage == 1:
        cart = world.rail_cart
        if cart and cart.x < cart.END and abs(actor.x - cart.deck.centerx) < 300:
            if abs(actor.y - cart.TOP) < 3 and cart.deck.left - 14 < actor.x < cart.deck.right + 14:
                return '车上可射击 · 跳起避蒸汽', AMBER
            return '跳上轨道车  /  走上层栈桥', AMBER
    if ops.current:
        return f'前往{ops.current.title}', AMBER
    if actor.stage == 0:
        return '前往船尾 · 找到救援艇', AMBER
    if actor.stage in VALVE_STAGES:
        action, approach = {
            1: ('开启泄压阀', '借升降台跨越 · 避开蒸汽'),
            3: ('操作落桥绞盘', '突破船坞 · 击败潮锚章王'),
            7: ('关闭地热阀', '夺回总闸 · 击败熔甲龙虾'),
            10: ('关闭排风阀', '穿越菌林 · 击败沧龙潜王'),
        }[actor.stage]
        done = sum(value >= VALVE_TICKS for value in mission.objectives)
        return (f'{use}  {action}   {done} / 2' if world.boss['hp'] <= 0 else approach), AMBER
    if actor.stage == 4:
        return '穿越极冰峡谷 · 击败霜脊猎鲨', AMBER
    if actor.stage in SIGNAL_STAGES:
        action, approach = {
            6: ('点亮主灯', '登上塔冠 · 击败风眼雷龙'),
            9: ('呼叫撤离舱', '夺回发射台 · 击败深渊盾鱼'),
            11: ('呼叫空运艇', '登上云巅 · 击败天穹粽皇'),
        }[actor.stage]
        return (f'按住 {use} {action}   {mission.objectives[0] * 100 // SIGNAL_TICKS}%'
                if world.boss['hp'] <= 0 else approach), AMBER
    done = sum(value >= CORE_DAMAGE for value in mission.objectives)
    label, approach = {
        2: ('射击高低阀芯', '倒灌时登上高台'),
        5: ('射断车钩', '夺取机车 · 击败铸轨牛王'),
        8: ('打碎高低潮印', '穿过祭台 · 击败潮印大蛇'),
    }[actor.stage]
    return (f'{label}   {done} / 2' if world.boss['hp'] <= 0 else approach), AMBER


def _fit_hud_text(surface, value, rect, size, color, *, bold=False):
    box = pygame.Rect(surface.rect(rect))
    image = _trim_label(label_image(value, surface.length(size), color, bold))
    ink = image.get_rect()
    if ink.w > box.w or ink.h > box.h:
        ink = ink.fit(box)
        image = scale_surface_cached(image, ink.size)
    ink.midleft = box.midleft
    surface.blit_pixels(image, ink)


def _draw_objective(surface, task, rect, size, color, *, center=False, icon=None, fit=False):
    if icon is not None:
        box = pygame.Rect(surface.rect(rect))
        side = min(box.h, surface.length(size + 4))
        icon_rect = icon.get_rect().fit((0, 0, side, side))
        label = _trim_label(label_image(task, surface.length(size), color, True))
        gap = surface.length(5)
        label_rect = label.get_rect()
        available = pygame.Rect(0, 0, box.w - icon_rect.w - gap, box.h)
        if not available.contains(label_rect):
            label_rect = label_rect.fit(available)
        width = icon_rect.w + gap + label_rect.w
        icon_rect.midleft = (box.centerx - width // 2 if center else box.left, box.centery)
        label_rect.midleft = (icon_rect.right + gap, box.centery)
        surface.blit_pixels(scale_surface_cached(icon, icon_rect.size), icon_rect)
        surface.blit_pixels(scale_surface_cached(label, label_rect.size), label_rect)
        return
    interact = key_name(INTERACT)
    before, shortcut, after = task.partition(f'{interact} ')
    if shortcut:
        keycaps.draw_key_hints(surface, rect, (before.rstrip(), (interact,), after.lstrip()),
                               size=size, color=color, bitmap=True, palette=keycaps.BATTLE_KEYS,
                               align='center' if center else 'left', bold=True)
    elif fit:
        _fit_hud_text(surface, task, rect, size, color, bold=True)
    else:
        text(surface, task, rect.centerx if center else rect.x, rect.y, size, color, True, center=center)


def draw_sortie_hud(actor, surface, controls, portrait):
    sortie = actor.mission.sortie
    phase, order = sortie.episode.brief()
    if not actor.touch:
        bindings = actor.bindings | {'use': INTERACT}
        hints = [keycaps.ARROWS, '移动']
        for action, name in sortie_actions(sortie.episode).items():
            hint = key_name(actor.web_shortcut(action) or bindings[action])
            if action == 'shoot':
                hint = '左键'
            hints.extend(((hint,), name))
        hints = tuple(hints)
    if portrait:
        panel_width = controls.get_size()[0] - 36 if actor.web_controls else (744 if actor.touch else 924)
        panel(controls, (18, -224, panel_width, 164 if actor.touch else 192), MINT)
        text(controls, actor.title, 38, -210, 26, MUTED)
        draw_fps(actor, controls, panel_width, -210, 22)
        text(controls, phase, 38, -174, 35, AMBER, True)
        if actor.web_controls:
            _fit_hud_text(controls, order, (38, -114 if actor.touch else -126, panel_width - 40, 39), 27, TEXT)
        else:
            text(controls, order, 38, -126 if not actor.touch else -114, 27)
        if not actor.touch:
            keycaps.draw_key_hints(controls, pygame.Rect(38, -84, panel_width - 26, 38), hints,
                                   size=24, color=MUTED, bitmap=True, palette=keycaps.BATTLE_KEYS)
    else:
        panel(surface, (10, 5, 205, 53))
        text(surface, actor.title, 22, 8, 13, MINT)
        draw_fps(actor, surface, 207, 8, 12)
        text(surface, sortie.station.name, 22, 27, 19, bold=True)
        panel(surface, (222, 5, 728, 53), MINT)
        text(surface, phase, 236, 8, 17, AMBER, True)
        text(surface, order, 236, 32, 16)
        if not actor.touch:
            phase_width = math.ceil(label_image(phase, surface.length(17), AMBER, True).get_width() / surface.scale)
            hint_left = 248 + phase_width
            hint_right = 910 if sys.platform == 'emscripten' else 938
            keycaps.draw_key_hints(surface, pygame.Rect(hint_left, 7, hint_right - hint_left, 23), hints,
                                   color=MUTED, bitmap=True, palette=keycaps.BATTLE_KEYS, align='right')

_HERO_ROSTER = (None, *config._CHAR_KEYS_ORDERED)
_SLOT_SIZE = 38
_SLOT_STEP = 44
_WEAPON_COL_X = 14
_WEAPON_COL_Y = 92
_HERO_COL_X = 908
_HERO_COL_Y = 12
_SKILL_PANEL_X = 786
_SKILL_PANEL_W = 160
_SKILL_ROW_H = 24


@lru_cache(maxsize=24)
def _dimmed_art(surface):
    copy = surface.copy()
    copy.fill((110, 120, 130, 155), special_flags=pygame.BLEND_RGBA_MULT)
    return copy


def _hero_portrait(role):
    asset = _CHAR_ASSETS.get(role) if role else 'modes/run_gun/fisher_idle.png'
    source = image_asset(asset)
    if source is None:
        return None
    return trim_transparent(_character_portrait(source))[0]


def _weapon_icon(key):
    source = image_asset(_WEAPON_ASSETS[key], shared_art=True)
    if source is None:
        return None
    return trim_transparent(source)[0]


def _draw_slot_art(surface, art, rect, pad, *, dimmed=False):
    if art is None:
        return False
    if dimmed:
        art = _dimmed_art(art)
    box = pygame.Rect(surface.rect(rect)).inflate(-surface.length(pad * 2), -surface.length(pad * 2))
    if box.w <= 0 or box.h <= 0:
        return False
    fit = art.get_rect().fit(box)
    surface.blit_pixels(scale_surface_cached(art, fit.size), fit)
    return True


def _skill_cd_ratio(actor, kind, cooldown_ms):
    if kind == 'mech_rail':
        mech = getattr(actor, 'mech', None)
        if mech is None:
            return 0.0
        ready_count, next_ready = mech.rail_status(actor.tick)
        if ready_count > 0:
            return 0.0
        remaining_ticks = max(0, next_ready - actor.tick)
    elif kind == 'mech_quake':
        mech = getattr(actor, 'mech', None)
        remaining_ticks = 0 if mech is None else max(0, mech.quake_ready - actor.tick)
    elif kind == 'fisher_grenade':
        ready_count, next_ready = grenade_status(actor)
        if ready_count > 0:
            return 0.0
        remaining_ticks = max(0, next_ready - actor.tick)
    else:
        remaining_ticks = max(0, actor.cast_ready.get(kind, 0) - actor.tick)
    if remaining_ticks <= 0:
        return 0.0
    total_ticks = max(1, math.ceil(cooldown_ms * .06))
    return min(1.0, remaining_ticks / total_ticks)


def desktop_hud_slots(actor):
    """Clickable logical 960x540 HUD rects for PC / Web-desktop weapon, hero, and skill slots."""
    slots = {}
    for index, key in enumerate(config._WEAPON_KEYS_ORDERED):
        slots[f'weapon:{key}'] = pygame.Rect(_WEAPON_COL_X, _WEAPON_COL_Y + index * _SLOT_STEP, _SLOT_SIZE, _SLOT_SIZE)
    for index, role in enumerate(_HERO_ROSTER):
        tag = role or 'fisher'
        slots[f'hero:{tag}'] = pygame.Rect(_HERO_COL_X, _HERO_COL_Y + index * _SLOT_STEP, _SLOT_SIZE, _SLOT_SIZE)
    skill_top = _HERO_COL_Y + len(_HERO_ROSTER) * _SLOT_STEP + 6
    for index, (action, _, _) in enumerate(skill_slots(actor.player.character, getattr(actor, 'mech', None))):
        slots[action] = pygame.Rect(_SKILL_PANEL_X + 6, skill_top + 5 + index * _SKILL_ROW_H,
                                    _SKILL_PANEL_W - 12, _SKILL_ROW_H - 2)
    return slots


def _short_key_label(key):
    label = key_name(key)
    if label.startswith('数字'):
        return label[2:]
    if len(label) <= 3 and label.isascii():
        return label.upper()
    return label


def _draw_keycap_badge(surface, label, center_x, center_y, size=11):
    width = min(44, max(16, keycaps.key_width(label, size)))
    rect = pygame.Rect(0, 0, width, 16)
    rect.center = (round(center_x), round(center_y))
    keycaps.draw_keycap(surface, label, rect, size=size, palette=keycaps.BATTLE_KEYS)


def draw_hud(actor, surface, control_surface, *, portrait, interaction=None):
    character = actor.player.character
    mission, world = actor.mission, actor.encounter
    sector = next(label for x, label in reversed(SECTORS[actor.stage]) if actor.x >= x)
    task, color = objective(actor, interaction)
    icon = action_icon(actor, 'use', interaction=interaction) if actor.web_controls and actor.touch and interaction else None
    if portrait:
        draw_portrait_hud(actor, control_surface, sector, task, color, icon=icon)
        return

    # Top-left status card (Campaign/Endless diagnostics style: stage, HP, lives, score, support ammo).
    crit_pulse = actor.hp <= 1 and (config.reduced_effects or (actor.tick // 12) % 2 == 0)
    panel(surface, (14, 12, 168, 72), DANGER if crit_pulse else RIM)
    bitmap_ui.stamp(surface, 'meter', (14, 20, 3, 56), DANGER if actor.hp <= 1 else AMBER)
    text(surface, actor.title, 24, 16, 15, bold=True)
    draw_fps(actor, surface, 174, 17, 11)
    max_hp = getattr(actor, 'MAX_HP', 5)
    pip_step = 11 if max_hp > 5 else 12
    for i in range(max_hp):
        bitmap_ui.stamp(surface, 'pip', (24 + i * pip_step, 39, 9 if max_hp > 5 else 10, 10),
                        (233, 114, 91) if actor.hp > i else (68, 49, 56))
    retries_x = max(92, 24 + max_hp * pip_step + 4)
    text(surface, f'命×{actor.retries}', retries_x, 37, 12, MINT if actor.retries > 0 else DANGER, bold=True)
    diff_key = getattr(actor, 'difficulty', 'medium')
    if diff_key != 'medium':
        d_label = '简' if diff_key == 'easy' else '难'
        d_color = MINT if diff_key == 'easy' else DANGER
        text(surface, d_label, 166, 37, 11, d_color, bold=True)
    bitmap_ui.stamp(surface, 'rule', (22, 55, 152, 1), RIM)
    draw_combat_status(actor, surface, 24, 60, 12, bold=True)
    if actor.support_ammo:
        supply = CREW_SUPPLIES[actor.stage]
        label = f'{supply.ammo}×{actor.support_ammo}'
        _fit_hud_text(surface, label, (104, 59, 70, 16), 11, supply.color, bold=True)
    else:
        _fit_hud_text(surface, sector, (104, 59, 70, 16), 11, MUTED)

    boss = world.boss
    boss_visible = boss['hp'] > 0 and boss['x'] - actor.camera < 1070
    boss_hint = False
    if boss_visible:
        # Replace the full stage progress bar with the Boss HP bar at the top edge
        # so ceiling bosses have maximum vertical clearance and zero face occlusion.
        phase = boss.get('phase', 1)
        bcolor = DANGER if phase == 2 else AMBER
        panel(surface, (312, 12, 336, 36), bcolor)
        text(surface, BOSSES[actor.stage][0], 326, 15, 14, TEXT, True)
        hp_txt = f"{'狂暴' if phase == 2 else 'P1'} {math.ceil(boss['hp'])}/{math.ceil(max(1, boss['max_hp']))}"
        hp_img = label_image(hp_txt, surface.length(12), bcolor, True)
        surface.blit_pixels(hp_img, hp_img.get_rect(topright=surface.point((634, 16))))
        bar(surface, (326, 35, 308, 7), boss['hp'] / max(1, boss['max_hp']), bcolor)
        # Phase-2 threshold marker at 55% HP
        bitmap_ui.stamp(surface, 'rule', (326 + round(308 * 0.55), 34, 2, 9), TEXT)
        if interaction or mission.operations.active:
            boss_hint = True
            panel(surface, (336, 53, 288, 22), color)
            _draw_objective(surface, task, pygame.Rect(344, 55, 272, 18), 13, color, center=True, icon=icon, fit=True)
    else:
        # Top-center mission objective & progress bar.
        panel(surface, (312, 12, 336, 54), color)
        _draw_objective(surface, task, pygame.Rect(320, 18, 320, 22), 17, color, center=True, icon=icon)
        detail = '物资已收集 · 撤离后结算' if mission.cargo else ''
        if mission.operations.active:
            detail = mission.operations.current.title
        if mission.winch_at is not None and mission.elapsed < WINCH_TICKS:
            bar(surface, (338, 52, 284, 4), mission.elapsed / WINCH_TICKS, AMBER)
            text(surface, '救援艇靠岸中', 480, 40, 11, MUTED, center=True)
        elif detail:
            text(surface, detail, 480, 42, 12, MUTED, center=True)
        else:
            progress = min(1, actor.x / actor.EXIT)
            bar(surface, (338, 52, 284, 4), progress, AMBER)
            for position, _ in SECTORS[actor.stage][1:]:
                x = 338 + 284 * position / actor.EXIT
                bitmap_ui.stamp(surface, 'rule', (x, 51, 1, 6), MUTED)

        if boss['hp'] > 0 and boss.get('engaged') and boss['x'] - actor.camera >= 960:
            panel(surface, (702, 250, 76, 28), DANGER)
            text(surface, 'BOSS ▶', 740, 256, 13, DANGER, True, center=True)

    buffs = active_buffs(actor)
    if actor.touch:
        # On Web touch, weapons/heroes/skills live in draw_touch; keep buffs centered below objective/boss.
        if buffs:
            buff_y = (80 if boss_hint else 54) if boss_visible else 72
            widths = [max(58, len(lbl) * 9 + 12) for lbl, _ in buffs]
            total_w = sum(widths) + 6 * (len(widths) - 1)
            bx = 480 - total_w / 2
            for (label_txt, bcolor), bw in zip(buffs, widths):
                panel(surface, (bx, buff_y, bw, 20), bcolor)
                text(surface, label_txt, bx + bw / 2, buff_y + 3, 11, bcolor, True, center=True)
                bx += bw + 6
        return

    # PC / Web-desktop Left Column: vertical weapon icon slots (Campaign/Endless style).
    slots = desktop_hud_slots(actor)
    for key in config._WEAPON_KEYS_ORDERED:
        rect = slots[f'weapon:{key}']
        wdef = config.WEAPON_DEFS[key]
        owned = key in actor.player.owned_weapons
        selected = key == actor.player.current_weapon
        edge = wdef.color if selected else (RIM if owned else (36, 54, 66))
        panel(surface, rect, edge)
        if not _draw_slot_art(surface, _weapon_icon(key), rect, 4, dimmed=not owned):
            text(surface, wdef.nick[:2], rect.centerx, rect.y + 11, 11,
                 wdef.color if owned else MUTED, selected, center=True)
        upgrade_lv = actor.player.weapon_upgrades.get(key, 0)
        if owned and upgrade_lv > 0:
            text(surface, f'+{upgrade_lv}', rect.right - 9, rect.y + 2, 10, AMBER, True, center=True)
        if key == 'sniper' and selected:
            shots = actor.player.sniper_shots % config.SNIPER_MISSILE_INTERVAL
            ready = shots == config.SNIPER_MISSILE_INTERVAL - 1
            for i in range(config.SNIPER_MISSILE_INTERVAL):
                filled = i <= shots
                pip_color = (113, 226, 255) if (ready and filled) else (AMBER if filled else (48, 66, 78))
                bitmap_ui.stamp(surface, 'pip', (rect.x + 4 + i * 8, rect.bottom - 7, 6, 4), pip_color)
        cap_label = _short_key_label(DESKTOP_WEAPON_KEYS[key])
        cap_w = min(44, max(16, keycaps.key_width(cap_label, 10)))
        _draw_keycap_badge(surface, cap_label, rect.right + 5 + cap_w / 2, rect.centery, size=10)

    cycle_hint = ('滚轮 切枪' if actor.web_controls else
                  f"{_short_key_label(actor.bindings['weapon_prev'])}/{_short_key_label(actor.bindings['weapon_next'])} 切枪")
    hint_y = _WEAPON_COL_Y + len(config._WEAPON_KEYS_ORDERED) * _SLOT_STEP
    panel(surface, (_WEAPON_COL_X, hint_y, 70, 18))
    text(surface, cycle_hint, _WEAPON_COL_X + 35, hint_y + 2, 10, TEXT, center=True)

    # PC / Web-desktop Right Column: vertical character avatar slots (Campaign/Endless style).
    for role in _HERO_ROSTER:
        tag = role or 'fisher'
        rect = slots[f'hero:{tag}']
        unlocked = role is None or role in actor.player.owned_characters
        selected = role == character
        hero_color = config.CHARACTER_DEFS[role].color if role else AMBER
        edge = hero_color if selected else (RIM if unlocked else (36, 54, 66))
        panel(surface, rect, edge)
        if not _draw_slot_art(surface, _hero_portrait(role), rect, 3, dimmed=not unlocked):
            nick = config.CHARACTER_DEFS[role].nick if role else FISHER_NAME
            text(surface, nick[:2], rect.centerx, rect.y + 11, 11,
                 hero_color if unlocked else MUTED, selected, center=True)
        char_lv = actor.player.character_upgrades.get(role, 0) if role else 0
        if unlocked and char_lv > 0:
            text(surface, f'+{char_lv}', rect.right - 9, rect.y + 2, 10, AMBER, True, center=True)
        cap_label = 'C' if role is None else _short_key_label(actor.bindings[f'char_{role}'])
        cap_w = min(44, max(16, keycaps.key_width(cap_label, 10)))
        _draw_keycap_badge(surface, cap_label, rect.left - 5 - cap_w / 2, rect.centery, size=10)

    # PC / Web-desktop Right Skill CD Panel (directly below character avatars, Campaign style).
    mech = getattr(actor, 'mech', None)
    skills = _mech_skills(mech) if mech is not None else skills_for(character)
    skill_top = _HERO_COL_Y + len(_HERO_ROSTER) * _SLOT_STEP + 6
    skill_rows = len(skills) + (1 if mech is not None else 0)
    skill_h = 10 + _SKILL_ROW_H * skill_rows
    panel(surface, (_SKILL_PANEL_X, skill_top, _SKILL_PANEL_W, skill_h))
    for i, skill in enumerate(skills):
        action = f'skill{i + 1}'
        kind = skill.skill_type
        row_y = skill_top + 5 + i * _SKILL_ROW_H
        remaining = skill_remaining(actor, kind)
        ratio = _skill_cd_ratio(actor, kind, skill.cooldown_ms)
        if ratio > 0:
            bar(surface, (_SKILL_PANEL_X + 6, row_y + _SKILL_ROW_H - 4, _SKILL_PANEL_W - 12, 2), ratio, AMBER)
        _fit_hud_text(surface, skill.name, (_SKILL_PANEL_X + 8, row_y + 1, 68, 18), 12,
                      MUTED if remaining else TEXT, bold=not remaining)
        key_label = key_name(actor.web_shortcut(action) or actor.bindings[action])
        _draw_keycap_badge(surface, key_label, _SKILL_PANEL_X + 96, row_y + 10, size=10)
        if remaining:
            status_txt, status_col = f'{remaining}s', AMBER
        elif kind == 'fisher_grenade':
            charges, _ = grenade_status(actor)
            status_txt, status_col = f'×{charges}', MINT if charges >= 2 else AMBER
        elif kind == 'mech_rail' and mech is not None and mech.variant == 'dualcore':
            charges, _ = mech.rail_status(actor.tick)
            status_txt, status_col = f'×{charges}', MINT if charges >= 2 else AMBER
        else:
            status_txt, status_col = '就绪', MINT
        _fit_hud_text(surface, status_txt, (_SKILL_PANEL_X + 114, row_y + 1, 40, 18), 12,
                      status_col, bold=True)
    if mech is not None:
        row_y = skill_top + 5 + len(skills) * _SKILL_ROW_H
        rem_ticks = max(0, getattr(mech, 'next_missile_tick', 0) - actor.tick)
        progress = max(0.0, min(1.0, 1.0 - rem_ticks / max(1, MECH_MISSILE_INTERVAL)))
        bar(surface, (_SKILL_PANEL_X + 6, row_y + _SKILL_ROW_H - 4, _SKILL_PANEL_W - 12, 2), progress, MINT)
        _fit_hud_text(surface, '双核共鸣' if mech.variant == 'dualcore' else '跟踪导弹', (_SKILL_PANEL_X + 8, row_y + 1, 68, 18), 12, TEXT, bold=True)
        _draw_keycap_badge(surface, '被动', _SKILL_PANEL_X + 96, row_y + 10, size=10)
        rem_sec = math.ceil(rem_ticks / 60)
        status_txt = (f'{rem_sec}s' if rem_sec > 0 else
                      f'{mech.resonance_hits}/4' if mech.variant == 'dualcore' else '发射')
        _fit_hud_text(surface, status_txt, (_SKILL_PANEL_X + 114, row_y + 1, 40, 18), 12, MINT, bold=True)

    # Active Buffs Strip directly below the skill CD panel (right-aligned, measured text width so no clipping).
    if buffs:
        buff_y = skill_top + skill_h + 6
        bx = 946
        px_size = surface.length(12)
        for label_txt, bcolor in reversed(buffs):
            img = label_image(label_txt, px_size, bcolor, True)
            bw = max(58, math.ceil(img.get_width() / surface.scale) + 14)
            bx -= bw
            panel(surface, (bx, buff_y, bw, 22), bcolor)
            surface.blit_pixels(img, img.get_rect(midtop=surface.point((bx + bw / 2, buff_y + 4))))
            bx -= 6

    # Bottom-Center Key Hints Bar (compact centered pill).
    bottom_row = surface.get_size()[1] - 36 if actor.web_controls else 504
    jump = key_name(actor.web_shortcut('jump') or actor.bindings['jump'])
    commands = [(jump,), '跳跃', ('Shift',), '闪避', ('左键',), '射击', (key_name(INTERACT),), '交互']
    if actor.web_controls:
        commands.extend((('T',), '连射开' if actor.auto_fire else '连射关', ('Esc',), '暂停'))
    bar_w = 508 if actor.web_controls else 360
    bar_x = (960 - bar_w) // 2
    panel(surface, (bar_x, bottom_row, bar_w, 27))
    keycaps.draw_key_hints(surface, pygame.Rect(bar_x + 10, bottom_row + 1, bar_w - 20, 25), tuple(commands),
                           color=MUTED, bitmap=True, palette=keycaps.BATTLE_KEYS, align='center')


def draw_portrait_hud(actor, surface, sector, task, color, *, icon=None):
    right = surface.get_size()[0] - 18 if actor.web_controls else 942
    top_width = right - 18 if actor.web_controls else 744
    panel(surface, (18, -233, top_width, 87))
    text(surface, actor.title, 34, -225, 39, bold=True)
    draw_fps(actor, surface, 18 + top_width - 16, -216, 22)
    text(surface, sector, 35, -178, 24, MUTED)
    if actor.support_ammo:
        supply = CREW_SUPPLIES[actor.stage]
        text(surface, f'{supply.ammo} ×{actor.support_ammo}', 253, -216, 23, supply.color)
    player = actor.player
    nick = config.CHARACTER_DEFS[player.character].nick if player.character else FISHER_NAME
    tool = config.WEAPON_DEFS[player.current_weapon].name
    text(surface, f'{nick} · {tool}', 430, -180, 25, MUTED)
    text(surface, '生命', 430, -216, 26)
    for index in range(getattr(actor, 'MAX_HP', 5)):
        bitmap_ui.stamp(surface, 'pip', (515+index*24,-207,19,13), (233,114,91) if actor.hp > index else (68,49,56))

    boss = actor.encounter.boss
    boss_visible = boss['hp'] > 0 and boss['x'] - actor.camera < 1070
    status_x = right - 196
    if boss_visible:
        boss_color = DANGER if boss.get('phase', 1) == 2 else AMBER
        panel(surface, (18, -135, right - 18, 78), boss_color)
        text(surface, BOSSES[actor.stage][0], 35, -125, 31, TEXT, True)
        hp_txt = f"{'狂暴' if boss.get('phase', 1) == 2 else 'P1'} {math.ceil(boss['hp'])}/{math.ceil(max(1, boss['max_hp']))}"
        hp_img = label_image(hp_txt, surface.length(24), boss_color, True)
        surface.blit_pixels(hp_img, hp_img.get_rect(topright=surface.point((status_x - 16, -121))))
        draw_combat_status(actor, surface, status_x, -121, 26)
        bar(surface, (36, -78, right - 54, 8), boss['hp'] / max(1, boss['max_hp']), boss_color)
        bitmap_ui.stamp(surface, 'rule', (36 + round((right - 54) * 0.55), -80, 2, 12), TEXT)
    else:
        panel(surface, (18, -135, right - 18, 78), color)
        _draw_objective(surface, task, pygame.Rect(35, -127, status_x - 46, 42), 31, color, icon=icon,
                        fit=actor.web_controls)
        draw_combat_status(actor, surface, status_x, -121, 26)
        if actor.mission.winch_at is not None:
            progress = actor.mission.elapsed / WINCH_TICKS
        else:
            progress = actor.x / actor.EXIT
        bar(surface, (36, -72, right - 54, 5), min(1, progress), color)


def draw_touch_stick(actor, target, rect):
    center = rect.center
    radius = rect.w // 2
    held = actor.move_origin is not None
    if held and actor.web_controls:
        # Keep the art inside the pad while input measures from the actual touch.
        floating = rect.copy()
        floating.center = actor.move_origin
        center = floating.clamp(web_stick_area(config.SCR, rect)).center
    elif held:
        shift = radius // 5
        center = tuple(max(rest - shift, min(rest + shift, contact))
                       for rest, contact in zip(center, actor.move_origin))
    state = 'held' if held else 'idle'
    bitmap_ui.stamp(target, 'stick_'+state, (center[0]-radius,center[1]-radius,radius*2,radius*2))
    grip = round(radius*.37)
    x, y = (pos + axis*(radius-grip-4) for pos,axis in zip(center,actor.thumb_axis))
    bitmap_ui.stamp(target, 'grip_'+state, (x-grip,y-grip,grip*2,grip*2))


def draw_touch(actor, target, buttons, interaction=None):
    draw_touch_stick(actor, target, buttons['move'])
    if actor.web_controls:
        draw_web_buttons(actor, target, buttons, interaction)
        return
    names = {'shoot': '射击', 'jump': '跳跃', 'dodge': '闪避', 'use': '交互', 'pause': '暂停',
             'weapon': '换枪', 'hero': '换人', 'auto_fire': '自动开' if actor.auto_fire else '自动关'}
    for wkey, wdef in config.WEAPON_DEFS.items():
        names[f'weapon:{wkey}'] = wdef.nick
    names['hero:fisher'] = FISHER_NAME
    for rkey, cdef in config.CHARACTER_DEFS.items():
        names[f'hero:{rkey}'] = cdef.nick
    cooldowns = {}
    episode = actor.mission.sortie.episode
    if episode is None:
        mech = getattr(actor, 'mech', None)
        for action, name, kind in skill_slots(actor.player.character, mech):
            names[action] = name.removeprefix(FISHER_NAME)
            cooldowns[action] = skill_remaining(actor, kind)
        if mech is not None and mech.ram_cd > 0:
            cooldowns['dodge'] = math.ceil(mech.ram_cd / 60)
        elif getattr(actor, 'dodge_cd', 0) > 0:
            cooldowns['dodge'] = math.ceil(actor.dodge_cd / 60)
    else:
        names.update(sortie_actions(episode))
        if episode.phase == 'canal':
            cooldowns['jump'] = episode.missile_cooldown

    for action, rect in buttons.items():
        if action == 'move':
            continue
        is_weapon = action.startswith('weapon:')
        is_hero = action.startswith('hero:')
        if is_weapon:
            wkey = action.split(':', 1)[1]
            active = wkey == actor.player.current_weapon
            dimmed = wkey not in actor.player.owned_weapons
            icon = action_icon(actor, action)
            if dimmed:
                icon = _dimmed_art(icon)
            draw_pad(target, rect, 'weapon', active, icon=icon, icon_width=target.length(rect.w * .82))
            continue
        if is_hero:
            tag = action.split(':', 1)[1]
            role = None if tag == 'fisher' else tag
            active = role == actor.player.character
            dimmed = role is not None and role not in actor.player.owned_characters
            icon = action_icon(actor, action)
            if dimmed:
                icon = _dimmed_art(icon)
            draw_pad(target, rect, 'hero', active, icon=icon, icon_width=target.length(rect.w * .82))
            continue
        active = actor.auto_fire if action == 'auto_fire' else action in actor.touches.values()
        style = 'attack' if action == 'shoot' else action
        remaining = cooldowns.get(action, 0)
        pad_action = 'jump' if action == 'dodge' else action
        draw_pad(target, rect, pad_action, active, circular=action in ('shoot', 'jump', 'dodge', 'use', 'auto_fire', *SKILLS),
                 accent=style == 'attack')
        center = target.point(rect.center)

        rows = names[action].split(' / ')
        size = max(1, min(20, (rect.w - 10) / max(2, *map(len, rows))))
        images = [trim_transparent(label_image(row, target.length(size), MUTED if remaining else TEXT, True))[0]
                  for row in rows]
        if remaining:
            images.append(trim_transparent(label_image(f'{remaining}s', target.length(14), AMBER, True, 'number'))[0])
        gap = target.length(4)
        height = sum(image.get_height() for image in images) + gap * (len(images) - 1)
        y = center[1] - height // 2 - (target.length(4) if action == 'auto_fire' else 0)
        for image in images:
            target.blit_pixels(image, image.get_rect(midtop=(center[0], y)))
            y += image.get_height() + gap
