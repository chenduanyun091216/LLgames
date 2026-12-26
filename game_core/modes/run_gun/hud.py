"""Evacuation objectives, life, cooldowns and touch controls."""
from functools import lru_cache
import math
import sys
from typing import NamedTuple

import pygame

from ... import bitmap_ui, config, keycaps
from ...arcade import font_at
from ...asset_loader import scale_surface_cached
from ...controls import key_name
from ...render import trim_transparent
from . import FISHER_NAME
from .controls import INTERACT, sortie_actions, web_stick_area
from .encounter import BOSSES
from .mission import (CORE_DAMAGE, REVIVE_REACH, SIGNAL_REACH, SIGNAL_STAGES, SIGNAL_TICKS, SUPPLY_REACH,
                      VALVE_REACH, VALVE_STAGES, VALVE_TICKS, WINCH_REACH, WINCH_TICKS)
from .skills import skills_for
from .stage import CARGO_FLOOR, CARGO_X, SECTORS
from .supplies import CREW_SUPPLIES
from .touch_icons import action_icon, draw_pad, draw_web_buttons


PANEL = (10, 26, 39)
RIM = (58, 87, 103)
TEXT = (236, 241, 239)
MUTED = (165, 195, 200)
AMBER = (239, 193, 115)
MINT = (124, 231, 195)
DANGER = (254, 137, 101)


@lru_cache(maxsize=128)
def label_image(value, size, color, bold, face=None):
    return font_at(size, bold, face).render(value, True, color)


def text(surface, value, x, y, size=16, color=TEXT, bold=False, *, center=False, face=None):
    image = label_image(value, surface.length(size), color, bold, face)
    point = surface.point((x, y))
    if center:
        point = image.get_rect(midtop=point).topleft
    surface.blit_pixels(image, point)


def panel(surface, rect, edge=RIM):
    bitmap_ui.plate(surface, rect, PANEL, edge=edge, radius=8)


def bar(surface, rect, fraction, color):
    bitmap_ui.stamp(surface, 'meter', rect, (39,56,66))
    if fraction > 0:
        bitmap_ui.stamp(surface, 'meter', (*rect[:2], rect[2]*min(1,fraction), rect[3]), color)


def skill_slots(character):
    return [(f'skill{i}', skill.name, skill.skill_type) for i, skill in enumerate(skills_for(character), 1)]


def skill_remaining(actor, kind):
    return max(0, math.ceil((actor.cast_ready.get(kind, 0) - actor.tick) / 60))


def combat_status(actor):
    now = actor.tick * 1000 // 60
    player = actor.player
    laser = actor.radiation.laser_until - now
    if laser > 0:
        return '激光', f'{math.ceil(laser / 1000)}s', (211, 182, 254)
    if player.fire_shield_until > now and player.fire_shield_hits:
        return '火盾', f'×{player.fire_shield_hits}', AMBER
    if player.water_boost_until > now:
        return '潮汐强化', '', MINT
    return '积分', str(actor.score), AMBER


def draw_combat_status(actor, surface, x, y, size, *, bold=False):
    label, value, color = combat_status(actor)
    pixels = surface.length(size)
    image = label_image(label, pixels, color, bold)
    rect = image.get_rect(topleft=surface.point((x, y)))
    surface.blit_pixels(image, rect.topleft)
    if value:
        number = label_image(value, pixels, color, False, 'number')
        surface.blit_pixels(number, number.get_rect(midleft=(rect.right + surface.length(3), rect.centery)))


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
    if sortie.finished_at is not None and world.clock - sortie.finished_at < 125:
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
    image = trim_transparent(label_image(value, surface.length(size), color, bold))[0]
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
        label = trim_transparent(label_image(task, surface.length(size), color, True))[0]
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

def draw_hud(actor, surface, control_surface, *, portrait, interaction=None):
    character = actor.player.character
    mission, world = actor.mission, actor.encounter
    sector = next(label for x, label in reversed(SECTORS[actor.stage]) if actor.x >= x)
    task, color = objective(actor, interaction)
    icon = action_icon(actor, 'use', interaction=interaction) if actor.web_controls and actor.touch and interaction else None
    if portrait:
        draw_portrait_hud(actor, control_surface, sector, task, color, icon=icon)
        return
    panel(surface, (14, 13, 228, 57))
    bitmap_ui.stamp(surface, 'meter', (14,22,3,38), AMBER)
    text(surface, actor.title, 27, 18, 22, bold=True)
    text(surface, sector, 28, 45, 13, MUTED)

    panel(surface, (312, 13, 325, 57), color)
    _draw_objective(surface, task, pygame.Rect(320, 20, 309, 24), 18, color, center=True, icon=icon)
    detail = '物资已收集 · 撤离后结算' if mission.cargo else ''
    if mission.operations.active:
        detail = mission.operations.current.title
    if mission.winch_at is not None and mission.elapsed < WINCH_TICKS:
        bar(surface, (335, 54, 279, 4), mission.elapsed / WINCH_TICKS, AMBER)
        text(surface, '救援艇靠岸中', 474, 42, 11, MUTED, center=True)
    elif detail:
        text(surface, detail, 474, 45, 13, MUTED, center=True)
    else:
        progress = min(1, actor.x / actor.EXIT)
        bar(surface, (335, 53, 279, 4), progress, AMBER)
        for position, _ in SECTORS[actor.stage][1:]:
            x = 335 + 279 * position / actor.EXIT
            bitmap_ui.stamp(surface, 'rule', (x,52,1,6), MUTED)

    panel(surface, (674, 13, 272, 57))
    text(surface, '生命', 688, 21, 14, MUTED)
    for i in range(3):
        bitmap_ui.stamp(surface, 'pip', (728+i*18,24,14,11), (233,114,91) if actor.hp > i else (68,49,56))
    nick = config.CHARACTER_DEFS[character].nick if character else FISHER_NAME
    text(surface, f'{nick} · {config.WEAPON_DEFS[actor.player.current_weapon].name}', 688, 45, 14)
    draw_combat_status(actor, surface, 854, 23, 14, bold=True)
    if actor.support_ammo:
        supply = CREW_SUPPLIES[actor.stage]
        text(surface, f'{supply.ammo} ×{actor.support_ammo}', 854, 45, 13, supply.color)

    boss = world.boss
    if boss['hp'] > 0 and boss['x'] - actor.camera < 1070:
        phase = boss.get('phase', 1)
        color = DANGER if phase == 2 else AMBER
        panel(surface, (312, 79, 325, 36), color)
        text(surface, BOSSES[actor.stage][0], 326, 83, 15, TEXT, True)
        text(surface, '狂暴' if phase == 2 else '阶段一', 579, 84, 13, color)
        bar(surface, (326, 105, 297, 4), boss['hp'] / boss['max_hp'], color)

    if actor.touch:
        return
    bottom_row = surface.get_size()[1] - 41 if actor.web_controls else 499
    for i, (action, name, kind) in enumerate(skill_slots(character)):
        x = 14 + i * 147
        remaining = skill_remaining(actor, kind)
        panel(surface, (x, bottom_row, 138, 29))
        key = key_name(actor.web_shortcut(action) or actor.bindings[action])
        keycaps.draw_key_hints(surface, pygame.Rect(x + 8, bottom_row + 2, 105, 25), ((key,), name),
                               color=MUTED if remaining else AMBER, bitmap=True, palette=keycaps.BATTLE_KEYS)
        if remaining:
            text(surface, str(remaining), x + 117, bottom_row + 6, 12, TEXT, face='number')
    left = 615
    if actor.web_controls:
        left = 590 - (62 if len(actor.player.owned_weapons) > 1 else 0) - (60 if actor.player.owned_characters else 0)
    panel(surface, (left, bottom_row, 946 - left, 29))
    jump = key_name(actor.web_shortcut('jump') or actor.bindings['jump'])
    shoot = '左键'
    commands = [(jump,), '跳跃', (shoot,), '射击', (key_name(INTERACT),), '交互']
    if actor.web_controls:
        commands.extend((('T',), '连射开' if actor.auto_fire else '连射关'))
    if len(actor.player.owned_weapons) > 1:
        weapons = ('滚轮',) if actor.web_controls else tuple(key_name(actor.bindings[action])
                                                          for action in ('weapon_prev', 'weapon_next'))
        commands.extend((weapons, '换枪'))
    if actor.player.owned_characters:
        commands.extend((('C',), '换人'))
    if actor.web_controls:
        commands.extend((('Esc',), '暂停'))
    keycaps.draw_key_hints(surface, pygame.Rect(left + 12, bottom_row + 2, 922 - left, 25), tuple(commands),
                           color=MUTED, bitmap=True, palette=keycaps.BATTLE_KEYS)


def draw_portrait_hud(actor, surface, sector, task, color, *, icon=None):
    right = surface.get_size()[0] - 18 if actor.web_controls else 942
    panel(surface, (18, -233, right - 18 if actor.web_controls else 744, 87))
    text(surface, actor.title, 34, -225, 39, bold=True)
    text(surface, sector, 35, -178, 24, MUTED)
    if actor.support_ammo:
        supply = CREW_SUPPLIES[actor.stage]
        text(surface, f'{supply.ammo} ×{actor.support_ammo}', 253, -216, 23, supply.color)
    player = actor.player
    nick = config.CHARACTER_DEFS[player.character].nick if player.character else FISHER_NAME
    tool = config.WEAPON_DEFS[player.current_weapon].name
    text(surface, f'{nick} · {tool}', 430, -180, 25, MUTED)
    text(surface, '生命', 430, -216, 26)
    for index in range(3):
        bitmap_ui.stamp(surface, 'pip', (515+index*31,-207,23,13), (233,114,91) if actor.hp > index else (68,49,56))

    panel(surface, (18, -135, right - 18, 78), color)
    status_x = right - 196
    _draw_objective(surface, task, pygame.Rect(35, -127, status_x - 46, 42), 31, color, icon=icon,
                    fit=actor.web_controls)
    draw_combat_status(actor, surface, status_x, -121, 26)
    if actor.mission.winch_at is not None:
        progress = actor.mission.elapsed / WINCH_TICKS
    else:
        progress = actor.x / actor.EXIT
    bar(surface, (36, -72, right - 54, 5), min(1, progress), color)
    boss = actor.encounter.boss
    if boss['hp'] > 0 and boss['x'] - actor.camera < 1070:
        boss_color = DANGER if boss.get('phase', 1) == 2 else AMBER
        text(surface, BOSSES[actor.stage][0], 24, -46, 25, boss_color, True)
        bar(surface, (194, -26, right - 201, 6), boss['hp'] / boss['max_hp'], boss_color)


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
    names = {'shoot': '射击', 'jump': '跳跃', 'use': '操作', 'pause': '暂停', 'weapon': '换枪', 'hero': '换人',
             'auto_fire': '连射开' if actor.auto_fire else '连射关'}
    cooldowns = {}
    episode = actor.mission.sortie.episode
    if episode is None:
        for action, name, kind in skill_slots(actor.player.character):
            names[action] = name.removeprefix(FISHER_NAME)
            cooldowns[action] = skill_remaining(actor, kind)
    else:
        names.update(sortie_actions(episode))
        if episode.phase == 'canal':
            cooldowns['jump'] = episode.missile_cooldown

    for action, rect in buttons.items():
        if action == 'move':
            continue
        active = actor.auto_fire if action == 'auto_fire' else action in actor.touches.values()
        style = 'attack' if action == 'shoot' else action
        remaining = cooldowns.get(action, 0)
        draw_pad(target, rect, action, active, accent=style == 'attack')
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
