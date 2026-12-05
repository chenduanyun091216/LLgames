"""Evacuation objectives, life, cooldowns and touch controls."""
from functools import lru_cache
import math
import sys

import pygame

from ... import config, keycaps
from ...arcade import font_at
from ...controls import key_name
from ...render import Draw
from . import FISHER_NAME
from .controls import INTERACT, sortie_actions
from .encounter import BOSSES
from .mission import CORE_DAMAGE, SIGNAL_STAGES, SIGNAL_TICKS, VALVE_STAGES, VALVE_TICKS, WINCH_TICKS
from .skills import skills_for
from .stage import CARGO_X, SECTORS
from .supplies import CREW_SUPPLIES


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
    Draw.rect(surface, PANEL, rect, border_radius=8)
    Draw.rect(surface, edge, rect, width=1, border_radius=8)


def bar(surface, rect, fraction, color):
    Draw.rect(surface, (39, 56, 66), rect, border_radius=2)
    if fraction > 0:
        Draw.rect(surface, color, (*rect[:2], rect[2] * min(1, fraction), rect[3]), border_radius=2)


def skill_slots(character):
    return [(f'skill{i}', skill.name, skill.skill_type) for i, skill in enumerate(skills_for(character), 1)]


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


def objective(actor):
    mission, world = actor.mission, actor.encounter
    use = '操作' if actor.touch else key_name(INTERACT)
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
        }[actor.stage]
        done = sum(value >= VALVE_TICKS for value in mission.objectives)
        return (f'{use}  {action}   {done} / 2' if world.boss['hp'] <= 0 else approach), AMBER
    if actor.stage == 4:
        return '穿越极冰峡谷 · 击败霜脊猎鲨', AMBER
    if actor.stage in SIGNAL_STAGES:
        action, approach = (('点亮主灯', '登上塔冠 · 击败风眼雷龙') if actor.stage == 6
                            else ('呼叫撤离舱', '夺回发射台 · 击败深渊盾鱼'))
        return (f'按住 {use} {action}   {mission.objectives[0] * 100 // SIGNAL_TICKS}%'
                if world.boss['hp'] <= 0 else approach), AMBER
    done = sum(value >= CORE_DAMAGE for value in mission.objectives)
    label, approach = {
        2: ('射击高低阀芯', '倒灌时登上高台'),
        5: ('射断车钩', '夺取机车 · 击败铸轨牛王'),
        8: ('打碎高低潮印', '穿过祭台 · 击败潮印大蛇'),
    }[actor.stage]
    return (f'{label}   {done} / 2' if world.boss['hp'] <= 0 else approach), AMBER


def _draw_objective(surface, task, rect, size, color, *, center=False):
    interact = key_name(INTERACT)
    before, shortcut, after = task.partition(f'{interact} ')
    if shortcut:
        keycaps.draw_key_hints(surface, rect, (before.rstrip(), (interact,), after.lstrip()),
                               size=size, color=color, palette=keycaps.BATTLE_KEYS,
                               align='center' if center else 'left', bold=True)
    else:
        text(surface, task, rect.centerx if center else rect.x, rect.y, size, color, True, center=center)


def draw_sortie_hud(actor, surface, controls, portrait):
    sortie = actor.mission.sortie
    phase, order = sortie.episode.brief()
    if not actor.touch:
        bindings = actor.bindings | {'use': INTERACT}
        hints = [keycaps.ARROWS, '移动']
        for action, name in sortie_actions(sortie.episode).items():
            hints.extend(((key_name(bindings[action]),), name))
        hints = tuple(hints)
    if portrait:
        panel(controls, (18, -224, 924, 164 if actor.touch else 192), MINT)
        text(controls, actor.title, 38, -210, 26, MUTED)
        text(controls, phase, 38, -174, 35, AMBER, True)
        text(controls, order, 38, -126 if not actor.touch else -114, 27)
        if not actor.touch:
            keycaps.draw_key_hints(controls, pygame.Rect(38, -84, 898, 38), hints,
                                   size=24, color=MUTED, palette=keycaps.BATTLE_KEYS)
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
                                   color=MUTED, palette=keycaps.BATTLE_KEYS, align='right')
    if actor.touch:
        cooldowns = {'jump': sortie.episode.missile_cooldown} if sortie.episode.phase == 'canal' else {}
        draw_touch(actor, controls, portrait, cooldowns, {'use': '交互'})


def draw_hud(actor, surface, control_surface, *, portrait):
    character = actor.player.character
    mission, world = actor.mission, actor.encounter
    sector = next(label for x, label in reversed(SECTORS[actor.stage]) if actor.x >= x)
    task, color = objective(actor)
    slots = skill_slots(character)
    cooldowns = {action: max(0, math.ceil((actor.cast_ready.get(kind, 0) - actor.tick) / 60))
                 for action, _, kind in slots}
    skill_names = {action: name for action, name, _ in slots}
    if portrait:
        draw_portrait_hud(actor, control_surface, sector, task, color)
        draw_touch(actor, control_surface, True, cooldowns, skill_names)
        return
    panel(surface, (14, 13, 228, 57))
    Draw.rect(surface, AMBER, (14, 22, 3, 38), border_radius=2)
    text(surface, actor.title, 27, 18, 22, bold=True)
    text(surface, sector, 28, 45, 13, MUTED)

    panel(surface, (312, 13, 325, 57), color)
    _draw_objective(surface, task, pygame.Rect(320, 20, 309, 24), 18, color, center=True)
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
            Draw.line(surface, MUTED, (x, 52), (x, 58), 1)

    panel(surface, (674, 13, 272, 57))
    text(surface, '生命', 688, 21, 14, MUTED)
    for i in range(3):
        Draw.rect(surface, (233, 114, 91) if actor.hp > i else (68, 49, 56),
                  (728 + i * 18, 24, 14, 11), border_radius=3)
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
        draw_touch(actor, control_surface, False, cooldowns, skill_names)
        return
    for i, (action, name, _) in enumerate(slots):
        x = 14 + i * 147
        remaining = cooldowns[action]
        panel(surface, (x, 499, 138, 29))
        key = key_name(actor.bindings[action])
        keycaps.draw_key_hints(surface, pygame.Rect(x + 8, 501, 105, 25), ((key,), name),
                               color=MUTED if remaining else AMBER, palette=keycaps.BATTLE_KEYS)
        if remaining:
            text(surface, str(remaining), x + 117, 505, 12, TEXT, face='number')
    panel(surface, (615, 499, 331, 29))
    jump = key_name(actor.bindings['jump'])
    shoot = key_name(actor.bindings['shoot'])
    commands = [(jump,), '跳跃', (shoot,), '射击', (key_name(INTERACT),), '交互']
    if len(actor.player.owned_weapons) > 1:
        weapons = tuple(key_name(actor.bindings[action]) for action in ('weapon_prev', 'weapon_next'))
        commands.extend((weapons, '换枪'))
    if actor.player.owned_characters:
        commands.extend((('C',), '换人'))
    keycaps.draw_key_hints(surface, pygame.Rect(627, 501, 307, 25), tuple(commands),
                           color=MUTED, palette=keycaps.BATTLE_KEYS)


def draw_portrait_hud(actor, surface, sector, task, color):
    panel(surface, (18, -233, 924, 87))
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
        Draw.rect(surface, (233, 114, 91) if actor.hp > index else (68, 49, 56),
                  (515 + index * 31, -207, 23, 13), border_radius=3)

    panel(surface, (18, -135, 924, 78), color)
    _draw_objective(surface, task, pygame.Rect(35, -127, 700, 42), 31, color)
    draw_combat_status(actor, surface, 746, -121, 26)
    if actor.mission.winch_at is not None:
        progress = actor.mission.elapsed / WINCH_TICKS
    else:
        progress = actor.x / actor.EXIT
    bar(surface, (36, -72, 888, 5), min(1, progress), color)
    boss = actor.encounter.boss
    if boss['hp'] > 0 and boss['x'] - actor.camera < 1070:
        boss_color = DANGER if boss.get('phase', 1) == 2 else AMBER
        text(surface, BOSSES[actor.stage][0], 24, -46, 25, boss_color, True)
        bar(surface, (194, -26, 741, 6), boss['hp'] / boss['max_hp'], boss_color)


@lru_cache(maxsize=48)
def stick_tile(size, dx, dy, held):
    image = pygame.Surface((size, size), pygame.SRCALPHA)
    center = size // 2
    radius = center - 1
    pygame.draw.circle(image, (10, 27, 39, 153), (center, center), radius)
    pygame.draw.circle(image, (112, 157, 172, 217), (center, center), radius, max(1, size // 80))
    for ax, ay in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        distance, breadth = size * .34, size * .053
        x, y = center + ax * distance, center + ay * distance
        color = AMBER if (ax and ax == dx) or (ay and ay == dy) else MUTED
        pygame.draw.polygon(image, color, [(x + ax*breadth, y + ay*breadth),
                        (x-ax*breadth-ay*breadth, y-ay*breadth+ax*breadth),
                        (x-ax*breadth+ay*breadth, y-ay*breadth-ax*breadth)])
    distance = size * (.18 if dx and dy else .23)
    knob = round(center + dx*distance), round(center + dy*distance)
    pygame.draw.circle(image, (68, 105, 119, 220) if held else (45, 73, 85, 200), knob, max(4, size // 6))
    pygame.draw.circle(image, AMBER if held else MUTED, knob, max(4, size // 6), max(1, size // 80))
    return image


@lru_cache(maxsize=64)
def touch_tile(size, active, primary, portrait):
    image = pygame.Surface(size, pygame.SRCALPHA)
    rect = image.get_rect()
    alpha = 222 if active or portrait else 151
    pygame.draw.rect(image, (45, 84, 102, alpha) if active else (10, 27, 39, alpha), rect, border_radius=9)
    pygame.draw.rect(image, AMBER if primary or active else RIM, rect, 2 if primary else 1, border_radius=9)
    return image


def draw_touch(actor, target, portrait, cooldowns, skills):
    names = {'shoot': '射击', 'jump': '跳跃', 'use': '操作', 'pause': '暂停', 'weapon': '换枪', 'hero': '角色',
             'auto_fire': '连射 开' if actor.auto_fire else '连射 关', **skills}
    if actor.mission.sortie.episode is not None:
        names.update(sortie_actions(actor.mission.sortie.episode))
    for action, rect in actor.buttons(portrait).items():
        if action == 'move':
            target.blit_pixels(stick_tile(target.length(rect.w), *actor.thumb_direction, actor.move_pointer is not None),
                               target.point(rect.topleft))
            continue
        active = action in actor.touches.values()
        primary = action in ('shoot', 'jump', 'use')
        size = target.length(rect.w), target.length(rect.h)
        target.blit_pixels(touch_tile(size, active, primary, portrait), target.point(rect.topleft))
        remaining = cooldowns.get(action, 0)
        title = f'{remaining}s' if remaining else names[action]
        size = 29 if portrait else 17
        if len(title) > 4:
            size = 24 if portrait else 15
        y = rect.centery - size * .72
        text(target, title, rect.centerx, y, size, MUTED if remaining else TEXT, True,
             center=True, face='number' if remaining else None)
