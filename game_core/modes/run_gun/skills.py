"""Skill slots, projectile physics and hit rules for the evacuation mode."""
import math
import random

import pygame

from ... import config
from ...combat_stats import attack_credit
from ...nameplate_hud import record_nameplate
from . import FISHER_NAME
from .controls import SKILLS
from .tactical import landing_point


CAST_POSE_MS = 165
GRENADE_GRAVITY, GRENADE_FUSE = .22, 84
GRENADE_SLOTS = ('fisher_grenade_0', 'fisher_grenade_1', 'fisher_grenade_2')
GRENADE_CHAIN_GAP_TICKS = 8
MAX_UPGRADE_LEVEL = 3
ICE_FREEZE_TICKS, ICE_FREEZE_UPGRADE_TICKS, BOSS_FREEZE_TICKS = 90, 20, 30
FIRE_SHIELD_DURATION, FIRE_SHIELD_MAX_BONUS_MS, FIRE_SHIELD_HITS = 2000, 1000, 2
WATER_UPGRADE_HEAL_CHANCE = 0.10
RADIATION_UPGRADE_AIRSTRIKE_CHANCE = 0.15
WATER_BOOST_DURATION, WATER_MOVE_MULTIPLIER = 6000, 1.25
WATER_JUMP_MULTIPLIER = math.sqrt(1.20)
BOMB_RADIUS, BOMB_DAMAGE = 85, 4
GLOBAL_SKILL_GAP_TICKS = 22

SKILL_VARIANTS = {
    None: (config.SkillDef(f'{FISHER_NAME}手雷', 4200, 'U', 'fisher_grenade'),),
    'fire': (config.SkillDef('火盾', 7500, 'U', 'fire_shield'),
             config.CHARACTER_DEFS['fire'].skills[1]),
    'ice': (config.SkillDef('冰球', 10000, 'U', 'ice_balls'),
            config.SkillDef('全场冰冻', 8000, 'I', 'ice_freeze')),
    'water': (config.SkillDef('水疗', 11000, 'U', 'water_heal'),
              config.CHARACTER_DEFS['water'].skills[1]),
    'radiation': (config.SkillDef('飞镖护盾', 14000, 'U', 'dart_shield'),
                  config.SkillDef('激光炮', 16000, 'I', 'radiation_laser'),
                  config.SkillDef('轰炸支援', 24000, 'O', 'airstrike')),
}
CAST_SOUNDS = {'fisher_grenade': 'grenade', 'fire_shield': 'fire_cast', 'fireball': 'fire_cast',
               'ice_freeze': 'ice_cast', 'ice_balls': 'ice_cast', 'water_heal': 'water_cast',
               'water_boost': 'water_cast', 'radiation_laser': 'laser', 'dart_shield': 'dart_cast',
               'airstrike': 'evac_airstrike_arrival'}
ELEMENT = {'grenade': None, 'fireball': 'fire', 'fire_rocket': 'fire', 'ice_ball': 'ice'}
FLIGHT = {'grenade': 5.8, 'fireball': 7.5, 'fire_rocket': 7.2, 'ice_ball': 10.8}
FANS = {
    'fireball': (('fireball', -31), ('fire_rocket', -15), ('fireball', 0),
                 ('fire_rocket', 15), ('fireball', 31)),
    'ice_balls': tuple(('ice_ball', angle) for angle in (-26, -18.5, -11, -3.5, 3.5, 11, 18.5, 26)),
}
SKILL_NAMEPLATE_MS = 2200


def ice_freeze_ticks(level):
    """Default 1.5s (90 ticks), +0.33s (+20 ticks) per upgrade up to Lv3 = 2.5s (150 ticks)."""
    lv = max(0, min(MAX_UPGRADE_LEVEL, int(level or 0)))
    return ICE_FREEZE_TICKS + ICE_FREEZE_UPGRADE_TICKS * lv


def fire_shield_duration_ms(level):
    """Default 2.0s (2000ms), +0.33s per upgrade up to Lv3 = 3.0s (3000ms)."""
    lv = max(0, min(MAX_UPGRADE_LEVEL, int(level or 0)))
    return FIRE_SHIELD_DURATION + round(FIRE_SHIELD_MAX_BONUS_MS * lv / MAX_UPGRADE_LEVEL)


def water_upgrade_heal_chance(level):
    """10% per upgrade (up to Lv3 = 30%) to heal all present allies & self by +1 HP on skill cast."""
    lv = max(0, min(MAX_UPGRADE_LEVEL, int(level or 0)))
    return round(WATER_UPGRADE_HEAL_CHANCE * lv, 4)


def radiation_upgrade_airstrike_chance(level):
    """15% per upgrade (up to Lv3 = 45%) to summon a bomber airstrike on skill cast."""
    lv = max(0, min(MAX_UPGRADE_LEVEL, int(level or 0)))
    return round(RADIATION_UPGRADE_AIRSTRIKE_CHANCE * lv, 4)


def _maybe_water_upgrade_heal(actor, tick):
    level = actor.player.character_upgrades.get('water', 0)
    chance = water_upgrade_heal_chance(level)
    if chance <= 0 or random.random() >= chance:
        return False
    for ally in actor.party:
        if ally.state != 'playing' or getattr(ally, 'mech', None) is not None:
            continue
        ally.hp = min(getattr(ally, 'MAX_HP', 5), ally.hp + 1)
        actor.effects.append(['water_heal', ally.x, ally.y - 28, 0, 0, tick])
        actor.encounter.effect('evac_objective', (ally.x, ally.y - 36), (124, 241, 224))
    return True


def _maybe_radiation_upgrade_airstrike(actor, now, *, offset_ticks=0):
    level = actor.player.character_upgrades.get('radiation', 0)
    chance = radiation_upgrade_airstrike_chance(level)
    if chance <= 0 or random.random() >= chance:
        return False
    strike = Airstrike(actor)
    if offset_ticks:
        strike.start += offset_ticks
    actor.encounter.skill_airstrikes.append(strike)
    actor.encounter.effect('evac_airstrike_arrival', (actor.x, actor.y - 29))
    _push_nameplate(actor, 'radiation_airstrike', now, '辐射升级 · 额外轰炸机支援')
    return True


def skills_for(character):
    if character in SKILL_VARIANTS:
        return SKILL_VARIANTS[character]
    return config.CHARACTER_DEFS[character].skills


def grenade_status(actor):
    """Return (ready_count, next_ready_tick) for fisher's three independent grenade charges."""
    tick = actor.tick
    ready_ticks = [actor.cast_ready.get(slot, 0) for slot in GRENADE_SLOTS]
    ready_count = sum(1 for ready_at in ready_ticks if ready_at <= tick)
    return ready_count, min(ready_ticks)


def cast_skill(actor, action):
    skills = skills_for(actor.player.character)
    slot = SKILLS.index(action)
    if slot >= len(skills):
        return
    skill = skills[slot]
    kind, tick = skill.skill_type, actor.encounter.clock
    if kind == 'fisher_grenade':
        ready_ticks = [actor.cast_ready.get(slot_key, 0) for slot_key in GRENADE_SLOTS]
        open_slot = next((slot_key for slot_key, ready_at in zip(GRENADE_SLOTS, ready_ticks) if ready_at <= tick), None)
        if open_slot is None:
            grenade = next((effect for effect in actor.effects if effect[0] == 'grenade'), None)
            if grenade is not None and tick - grenade[5] >= 6:
                actor.effects.remove(grenade)
                explode(actor, grenade[1:3], 'grenade')
            return
        if tick < getattr(actor, 'global_skill_ready', 0):
            return
        now = tick * 1000 // 60
        actor.cast_ready[open_slot] = tick + math.ceil(skill.cooldown_ms * .06)
        actor.cast_ready[kind] = min(actor.cast_ready.get(slot_key, 0) for slot_key in GRENADE_SLOTS)
        actor.global_skill_ready = tick + GRENADE_CHAIN_GAP_TICKS
    else:
        if tick < actor.cast_ready.get(kind, 0):
            return
        if tick < getattr(actor, 'global_skill_ready', 0):
            return
        now = tick * 1000 // 60
        actor.cast_ready[kind] = tick + math.ceil(skill.cooldown_ms * .06)
        actor.global_skill_ready = tick + GLOBAL_SKILL_GAP_TICKS
    actor.player.animation_skill = kind
    actor.player.animation_skill_at = now
    x, y = actor.x, actor.y - 29
    actor.encounter.effect(CAST_SOUNDS[kind], (x, y))
    if kind == 'airstrike':
        actor.encounter.skill_airstrikes.append(Airstrike(actor))
        _push_nameplate(actor, 'radiation_airstrike', now, '辐射 · 轰炸机支援')
        _maybe_radiation_upgrade_airstrike(actor, now, offset_ticks=12)
        return
    if kind in ('radiation_laser', 'dart_shield'):
        actor.radiation.cast(kind, now)
        _maybe_radiation_upgrade_airstrike(actor, now)
        return
    if kind == 'fire_shield':
        duration = fire_shield_duration_ms(actor.player.character_upgrades.get('fire', 0))
        for ally in actor.party:
            if ally.state == 'playing' and getattr(ally, 'mech', None) is None:
                ally.player.fire_shield_until = now + duration
                ally.player.fire_shield_hits = FIRE_SHIELD_HITS
        _push_nameplate(actor, 'fire', now, '火人 · 全队火盾')
        return
    if kind == 'ice_freeze':
        freeze_field(actor)
        actor.effects.append([kind, x, y, 0, 0, tick])
        _push_nameplate(actor, 'ice', now, '冰人 · 冻结敌方单位')
        return
    if kind in ('water_heal', 'water_boost'):
        for ally in actor.party:
            if ally.state != 'playing' or getattr(ally, 'mech', None) is not None:
                continue
            if kind == 'water_heal':
                ally.hp = min(getattr(ally, 'MAX_HP', 5), ally.hp + 1)
                center = (ally.x, ally.y - 27)
                world = actor.encounter
                for shot in world.shots[:]:
                    if math.dist(center, shot[:2]) <= 90:
                        world.shots.remove(shot)
                        world.effect('cover', shot[:2], (124, 241, 224))
            else:
                ally.player.apply_fire_speed_buff('water_boost_until', now, WATER_BOOST_DURATION)
            actor.effects.append([kind, ally.x, ally.y - 28, 0, 0, tick])
        bonus_healed = _maybe_water_upgrade_heal(actor, tick)
        if kind == 'water_heal':
            sub = '水人 · 生命恢复 +1 (触发额外+1)' if bonus_healed else '水人 · 生命恢复 +1'
            _push_nameplate(actor, 'water_k', now, sub)
        else:
            sub = '水人 · 强化 + 全队生命+1' if bonus_healed else '水人 · 射速/移速/跳跃提升'
            _push_nameplate(actor, 'water_l', now, sub)
        return

    ax, ay = actor.aim_direction()
    if kind == 'fisher_grenade':
        facing = ax or actor.facing
        dx = FLIGHT['grenade'] * (.75 if ay else 1) * facing
        dy = -5.1 + ay * 1.8
        actor.effects.append(['grenade', x + 17 * facing, y, dx, dy, tick])
    else:
        bearing = math.atan2(ay, ax)
        for projectile, angle in FANS[kind]:
            direction = bearing + math.radians(angle)
            dx = FLIGHT[projectile] * math.cos(direction)
            dy = FLIGHT[projectile] * math.sin(direction)
            actor.effects.append([projectile, x + 2 * dx, y, dx, dy, tick])


def _push_nameplate(actor, kind, now, sub):
    for ally in getattr(actor, 'party', (actor,)):
        plates = getattr(ally, 'skill_nameplates', None)
        if plates is not None:
            record_nameplate(plates, kind, actor.player, now, sub=sub, duration_ms=SKILL_NAMEPLATE_MS)


def freeze_crab(world, crab, duration):
    x = crab[0]
    at, until = world.frozen_crabs.get(x, (world.clock, 0))
    world.frozen_crabs[x] = at, max(until, world.clock + duration)


def freeze_field(actor):
    world = actor.encounter
    origin_x, origin_y = actor.x, actor.y - 30
    view_left = actor.camera - 40
    view_right = actor.camera + actor.WIDTH + 40
    freeze_ticks = ice_freeze_ticks(actor.player.character_upgrades.get('ice', 0))
    link_targets = []
    for kind, enemy, box in actor.enemy_targets(actor.x, actor.length + 1):
        frozen_now = False
        if kind == 'unit':
            if world.clock >= enemy['arrives']:
                duration = BOSS_FREEZE_TICKS if enemy['kind'] == 'boss' else freeze_ticks
                world.freeze(enemy, duration, field=True)
                frozen_now = True
        else:
            freeze_crab(world, enemy, freeze_ticks)
            world.freeze_locks['crab', enemy[0]] = world.clock + freeze_ticks
            frozen_now = True
        if frozen_now and view_left <= box.centerx <= view_right:
            link_targets.append((math.dist((origin_x, origin_y), box.center), box.centerx, box.centery))
    link_targets.sort(key=lambda item: item[0])
    for _, ex, ey in link_targets[:8]:
        actor.effects.append(['ice_freeze_link', origin_x, origin_y, ex, ey, world.clock])


def apply_hit(actor, kind, enemy, point, skill, *, credit=None):
    world = actor.encounter
    element = ELEMENT[skill]
    credit = credit or attack_credit(actor.player, element)
    color = config.CHARACTER_DEFS[element].color if element else (255, 176, 96)
    if skill in ('grenade', 'fireball', 'fire_rocket'):
        shatter_ice(actor, kind, enemy, point, credit=credit)
    if element == 'ice':
        if kind == 'unit':
            world.freeze(enemy, 27)
        else:
            freeze_crab(world, enemy, 27)
    damage = config.SKILL_DAMAGE[skill]
    strike = world.damage if kind == 'unit' else actor.damage_crab
    strike(enemy, damage, point, color, element, credit=credit)


def near_point(box, point):
    return (max(box.left, min(point[0], box.right)), max(box.top, min(point[1], box.bottom)))


class Airstrike:
    DROP_TIMES = (16, 38, 60, 82, 104)
    FALL_TICKS = 32
    FLIGHT_TICKS = 128
    ALTITUDE = 128

    def __init__(self, actor):
        self.actor = actor
        self.credit = attack_credit(actor.player, 'radiation')
        self.start = actor.encounter.clock
        self.width = actor.WIDTH
        self.left = max(0, min(actor.length - self.width, actor.x - self.width / 2))
        self.bombs = []
        self._drop_index = 0

    def position(self, age):
        left = self.actor.camera
        x = left - 120 + (self.width + 240) * age / self.FLIGHT_TICKS
        return x, self.ALTITUDE + 3 * math.sin(age * .12)

    def advance(self, clock):
        actor, world = self.actor, self.actor.encounter
        age = clock - self.start
        if age in self.DROP_TIMES:
            plane_x, plane_y = self.position(age)
            origin = plane_x + 44, plane_y + 30
            candidates = [box.center for kind, enemy, box in
                          actor.enemy_targets(self.left + self.width / 2, self.width / 2)
                          if kind == 'crab' or enemy['arrives'] <= clock]
            x = min(actor.length - 20, max(20, origin[0] + 55))
            if candidates:
                point = candidates[self._drop_index % len(candidates)]
            else:
                point = (x, world.landing_floor(x, origin[1]))
            self._drop_index += 1
            self.bombs.append((clock, origin, point))
        remaining_bombs = []
        for bomb in self.bombs:
            if clock - bomb[0] == self.FALL_TICKS:
                point = bomb[2]
                color = (255, 158, 68)
                world.effect('evac_airstrike_impact', point, color, heavy=True)
                for kind, enemy, box in actor.enemy_targets(point[0], BOMB_RADIUS + 88):
                    contact = near_point(box, point)
                    if math.dist(point, contact) <= BOMB_RADIUS:
                        strike = world.damage if kind == 'unit' else actor.damage_crab
                        strike(enemy, BOMB_DAMAGE, contact, color, 'radiation', credit=self.credit)
            else:
                remaining_bombs.append(bomb)
        self.bombs = remaining_bombs
        return age < self.DROP_TIMES[-1] + self.FALL_TICKS

    def visuals(self, clock):
        age = clock - self.start
        if age <= self.FLIGHT_TICKS:
            yield ('airstrike_plane', *self.position(age), self.actor.camera, 0, self.start)
        for start, (x, y), (end_x, end_y) in self.bombs:
            progress = (clock - start) / self.FALL_TICKS
            # Carry forward out of the bay, then steer toward the chosen impact point.
            remaining = 1 - progress
            steer = progress ** 2 * (3 - 2 * progress)
            drift = 88 * progress * remaining
            dx, dy = end_x - x, end_y - y
            velocity_x = 6 * dx * progress * remaining + 88 * (1 - 2 * progress)
            yield ('airstrike_bomb', x + dx * steer + drift, y + dy * progress ** 2,
                   velocity_x, 2 * dy * progress, start)


def shatter_ice(actor, kind, enemy, point, *, credit=None):
    """Heavy rounds and heat break a freeze into a short-range burst."""
    world = actor.encounter
    key = (kind, enemy['id'] if kind == 'unit' else enemy[0])
    if world.freeze_locks.get(key, 0) > world.clock:
        return
    if kind == 'unit' and enemy['frozen_until'] > world.clock:
        enemy['frozen_until'] = world.clock
    elif kind == 'crab' and enemy[0] in world.frozen_crabs:
        del world.frozen_crabs[enemy[0]]
    else:
        return
    color = (161, 233, 255)
    actor.effects.append(['ice_shatter', *point, 0, 0, world.clock])
    world.effect('cover', point, color, element='ice')
    for other_kind, other, box in actor.enemy_targets(point[0], 156):
        contact = near_point(box, point)
        if math.dist(point, contact) <= 70:
            actor.apply_shot_hit(other_kind, other, box, contact, 1.1, color, 'ice', credit=credit)


def explode(actor, point, skill, *, credit=None):
    grenade = skill == 'grenade'
    actor.encounter.effect('evac_grenade_blast' if grenade else 'evac_rocket',
                           point, (255, 158, 68), heavy=grenade, element=ELEMENT[skill])
    damage_area(actor, skill, point, 85 if grenade else 46, credit=credit)


def damage_area(actor, skill, point, radius, *, credit=None):
    # Snapshot candidates before detonating. Destroyed ordnance leaves the host's list immediately.
    for kind, enemy, box in list(actor.bullet_targets(point[0], radius + 88)):
        if kind == 'cover':
            continue
        contact = near_point(box, point)
        if math.dist(point, contact) <= radius:
            hit_projectile_target(actor, kind, enemy, box, contact, skill, credit=credit)


def hit_projectile_target(actor, kind, target, box, point, skill, *, credit=None):
    if kind in ('unit', 'crab'):
        apply_hit(actor, kind, target, point, skill, credit=credit)
    elif kind != 'ordnance' or target in actor.encounter.shots:
        element = ELEMENT[skill]
        color = config.CHARACTER_DEFS[element].color if element else (255, 176, 96)
        amount = 2 if kind == 'canister' else config.SKILL_DAMAGE[skill]
        actor.apply_shot_hit(kind, target, box, point, amount, color, element, credit=credit)


def advance_projectile(actor, effect, age):
    skill, x, y, dx, dy, _ = effect[:6]
    credit = effect[6] if len(effect) > 6 else None
    origin, end = (x, y), (x + dx, y + dy)
    effect[1:3] = end
    if skill == 'grenade':
        effect[4] += GRENADE_GRAVITY
    targets = []
    pass_terrain = skill == 'ice_ball'
    for kind, enemy, box in actor.bullet_targets(end[0]):
        if pass_terrain and kind == 'cover':
            continue
        area = box if kind == 'cover' else box.inflate(16, 16)
        segment = area.clipline(origin, end)
        if segment:
            targets.append((segment[0], kind, enemy, box))
    if not pass_terrain:
        floor = landing_point(actor, origin, end)
        if floor is not None:
            targets.append((floor, 'cover', None, None))

    grenade_finished = skill == 'grenade' and (age >= GRENADE_FUSE or not 0 <= end[0] <= actor.length or
                                               end[1] > actor.HEIGHT + 22)
    if targets or grenade_finished:
        point, kind, enemy, box = min(targets, key=lambda hit: math.dist(origin, hit[0]), default=(end, 'cover', None, None))
        if skill in ('grenade', 'fire_rocket'):
            explode(actor, point, skill, credit=credit)
        elif kind != 'cover':
            hit_projectile_target(actor, kind, enemy, box, point, skill, credit=credit)
        else:
            actor.encounter.effect('cover', point, (145, 219, 255) if skill == 'ice_ball' else (248, 167, 91))
        return True
    return skill != 'grenade' and (age >= 130 or not (0 <= end[0] <= actor.length and
                                                      -48 <= end[1] <= actor.HEIGHT + 38))


def advance_effects(actor):
    for effect in actor.effects[:]:
        kind, _, _, _, _, start = effect[:6]
        age = actor.encounter.clock - start
        if kind in FLIGHT:
            expired = advance_projectile(actor, effect, age)
        elif kind in ('arc_link', 'ice_shatter', 'scatter_clear', 'ice_freeze_link'):
            expired = age >= (22 if kind == 'ice_freeze_link' else 18 if kind == 'ice_shatter' else 10)
        else:
            expired = age >= 42
        if expired:
            actor.effects.remove(effect)
