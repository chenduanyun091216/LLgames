"""Evacuation objectives, life, cooldowns and touch controls."""
from functools import lru_cache
import math

import pygame

from ... import config
from ...arcade import font_at
from ...controls import key_name
from ...render import Draw
from .controls import SPACE
from .encounter import BOSSES
from .mission import WINCH_TICKS
from .radiation import RADIATION_ACTIONS
from .stage import CARGO_X, SECTORS


PANEL = (10, 26, 39)
RIM = (58, 87, 103)
TEXT = (236, 241, 239)
MUTED = (165, 195, 200)
AMBER = (239, 193, 115)
MINT = (124, 231, 195)
DANGER = (254, 137, 101)


def text(surface, value, x, y, size=16, color=TEXT, bold=False, *, center=False):
    face = font_at(surface.length(size), bold)
    image = face.render(value, True, color)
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
    if character is None:
        return [('skill1', '渔夫手雷', 'fisher_grenade')]
    slots = [(f'skill{i}', skill.name, skill.skill_type)
             for i, skill in enumerate(config.CHARACTER_DEFS[character].skills, 1)]
    if character == 'radiation':
        slots.extend((action, name, kind) for action, (name, kind) in RADIATION_ACTIONS.items())
    return slots


def objective(actor):
    mission, world = actor.mission, actor.encounter
    use = '操作' if actor.touch else 'F'
    if mission.ready(world):
        return ('进入撤离区' if len(actor.party) == 1 and not getattr(actor, 'view_party', False)
                else '存活队员进入撤离区'), MINT
    if actor.stage == 0:
        if mission.winch_at is not None:
            remaining = math.ceil((WINCH_TICKS - mission.elapsed) / 60)
            return f'守住船尾    {remaining:02} 秒', DANGER
        if world.boss['hp'] <= 0:
            return f'{use}  启动绞盘呼叫救援艇', AMBER
        if 2400 < actor.x < CARGO_X + 480:
            return ('物资在手 · 护送至船尾' if mission.cargo else '上甲板捷径  /  下货舱搜物资'), AMBER
        return '前往船尾 · 找到救援艇', AMBER
    if actor.stage == 1:
        done = sum(value >= 24 for value in mission.objectives)
        return (f'{use}  开启泄压阀   {done} / 2' if world.boss['hp'] <= 0
                else '借升降台跨越 · 避开蒸汽'), AMBER
    done = sum(value >= 10 for value in mission.objectives)
    return (f'射击高低阀芯   {done} / 2' if world.boss['hp'] <= 0 else '沿检修通道前进 · 倒灌时上高台'), AMBER


def draw_hud(actor, surface, control_surface, *, portrait):
    character = actor.player.character
    now = actor.tick * 1000 // 60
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
    text(surface, task, 474, 20, 18, color, True, center=True)
    detail = '物资已收集 · 撤离后结算' if mission.cargo else ''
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
    nick = config.CHARACTER_DEFS[character].nick if character else '渔夫'
    text(surface, f'{nick} · {config.WEAPON_DEFS[actor.player.current_weapon].name}', 688, 45, 14)
    if actor.player.water_boost_until > now:
        text(surface, '潮汐强化', 859, 23, 14, MINT, True)
    else:
        text(surface, f'积分 {actor.score}', 854, 23, 14, AMBER)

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
        binding = actor.bindings[action]
        key = 'Shift+空格' if action == 'laser' and binding == SPACE else key_name(binding)
        name = '激光' if action == 'laser' else name
        text(surface, f'{key}  {name}', x + 8, 504, 13, MUTED if remaining else AMBER)
        if remaining:
            text(surface, str(remaining), x + 117, 505, 12, TEXT)
    panel(surface, (615, 499, 331, 29))
    shoot = key_name(actor.bindings['shoot'])
    weapons = '/'.join(key_name(actor.bindings[action]) for action in ('weapon_prev', 'weapon_next'))
    text(surface, f'空格 跳跃     {shoot} 射击     F 交互     {weapons} 换枪', 631, 504, 13, MUTED)


def draw_portrait_hud(actor, surface, sector, task, color):
    panel(surface, (18, -233, 924, 87))
    text(surface, actor.title, 34, -225, 39, bold=True)
    text(surface, sector, 35, -178, 24, MUTED)
    player = actor.player
    nick = config.CHARACTER_DEFS[player.character].nick if player.character else '渔夫'
    tool = config.WEAPON_DEFS[player.current_weapon].name
    text(surface, f'{nick} · {tool}', 430, -180, 25, MUTED)
    text(surface, '生命', 430, -216, 26)
    for index in range(3):
        Draw.rect(surface, (233, 114, 91) if actor.hp > index else (68, 49, 56),
                  (515 + index * 31, -207, 23, 13), border_radius=3)

    panel(surface, (18, -135, 924, 78), color)
    text(surface, task, 35, -127, 31, color, True)
    text(surface, f'积分 {actor.score}', 746, -121, 26, AMBER)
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


@lru_cache(maxsize=36)
def touch_tile(size, active, primary):
    image = pygame.Surface(size, pygame.SRCALPHA)
    rect = image.get_rect()
    pygame.draw.rect(image, (45, 84, 102, 224) if active else (10, 27, 39, 213), rect, border_radius=9)
    pygame.draw.rect(image, AMBER if primary or active else RIM, rect, 2 if primary else 1, border_radius=9)
    return image


def draw_touch(actor, target, portrait, cooldowns, skills):
    names = {'up': '上', 'down': '下', 'left': '左', 'right': '右', 'shoot': '射击',
             'jump': '跳跃', 'use': '操作', 'pause': '暂停', 'laser': '激光',
             'dart': '飞镖', 'weapon': '换枪', 'hero': '角色',
             'auto_fire': '连射 开' if actor.auto_fire else '连射 关', **skills}
    names.update(laser='激光', dart='飞镖')
    for action, rect in actor.buttons(portrait).items():
        active = action in actor.touches.values()
        primary = action in ('shoot', 'jump', 'use')
        size = target.length(rect.w), target.length(rect.h)
        target.blit_pixels(touch_tile(size, active, primary), target.point(rect.topleft))
        remaining = cooldowns.get(action, 0)
        title = f'{remaining}s' if remaining else names[action]
        size = 29 if portrait else 17
        if len(title) > 4:
            size = 24 if portrait else 15
        y = rect.centery - size * .72
        text(target, title, rect.centerx, y, size, MUTED if remaining else TEXT, True, center=True)
