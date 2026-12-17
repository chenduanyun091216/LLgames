"""Skill slots, projectile physics and hit rules for the evacuation mode."""
import math

import pygame

from ... import config
from ...combat_stats import attack_credit
from . import FISHER_NAME
from .tactical import landing_point


CAST_POSE_MS = 165
GRENADE_GRAVITY, GRENADE_FUSE = .22, 84
ICE_WALL_SPEED, ICE_WALL_RADIUS, ICE_WALL_TICKS = 4.6, 25, 54
ICE_WALL_ANGLES = tuple(math.radians(angle) for angle in (-34, -17, 0, 17, 34))
FIRE_SHIELD_DURATION, FIRE_SHIELD_HITS = 3000, 2
WATER_BOOST_DURATION, WATER_MOVE_MULTIPLIER = 6000, 1.25
WATER_JUMP_MULTIPLIER = math.sqrt(1.20)

SKILL_VARIANTS = {
    None: (config.SkillDef(f'{FISHER_NAME}手雷', 4000, 'U', 'fisher_grenade'),),
    'fire': (config.SkillDef('火盾', config.CHARACTER_DEFS['fire'].skills[0].cooldown_ms, 'U', 'fire_shield'),
             config.CHARACTER_DEFS['fire'].skills[1]),
    'radiation': (config.SkillDef('激光模式', 18000, 'U', 'radiation_laser'),
                  config.SkillDef('飞镖护盾', 14000, 'I', 'dart_shield')),
}
CAST_SOUNDS = {'fisher_grenade': 'grenade', 'fire_shield': 'fire_cast', 'fireball': 'fire_cast',
               'ice_floor': 'ice_cast', 'ice_balls': 'ice_cast', 'water_heal': 'water_cast',
               'water_boost': 'water_cast', 'radiation_laser': 'laser', 'dart_shield': 'dart_cast'}
ELEMENT = {'grenade': None, 'fireball': 'fire', 'fire_rocket': 'fire', 'ice_floor': 'ice', 'ice_ball': 'ice'}
FLIGHT = {'grenade': 7.4, 'fireball': 8.5, 'fire_rocket': 8, 'ice_ball': 7.2}
FANS = {
    'fireball': (('fireball', -31), ('fire_rocket', -15), ('fireball', 0),
                 ('fire_rocket', 15), ('fireball', 31)),
    'ice_balls': tuple(('ice_ball', angle) for angle in (-49, -35, -21, -7, 7, 21, 35, 49)),
}


def skills_for(character):
    if character in SKILL_VARIANTS:
        return SKILL_VARIANTS[character]
    return config.CHARACTER_DEFS[character].skills


def cast_skill(actor, action):
    skills = skills_for(actor.player.character)
    slot = 0 if action == 'skill1' else 1
    if slot >= len(skills):
        return
    skill = skills[slot]
    kind, tick = skill.skill_type, actor.encounter.clock
    if tick < actor.cast_ready.get(kind, 0):
        if kind == 'fisher_grenade':
            grenade = next((effect for effect in actor.effects if effect[0] == 'grenade'), None)
            if grenade is not None and tick - grenade[5] >= 6:
                actor.effects.remove(grenade)
                explode(actor, grenade[1:3], 'grenade')
        return

    now = tick * 1000 // 60
    actor.cast_ready[kind] = tick + math.ceil(skill.cooldown_ms * .06)
    actor.player.animation_skill = kind
    actor.player.animation_skill_at = now
    x, y = actor.x, actor.y - 29
    actor.encounter.effect(CAST_SOUNDS[kind], (x, y))
    if kind in ('radiation_laser', 'dart_shield'):
        actor.radiation.cast(kind, now)
        return
    if kind == 'fire_shield':
        actor.player.fire_shield_until = now + FIRE_SHIELD_DURATION
        actor.player.fire_shield_hits = FIRE_SHIELD_HITS
        return
    if kind in ('water_heal', 'water_boost'):
        for ally in actor.party:
            if ally.state != 'playing':
                continue
            if kind == 'water_heal':
                ally.hp = min(3, ally.hp + 1)
                center = (ally.x, ally.y - 27)
                world = actor.encounter
                for shot in world.shots[:]:
                    if math.dist(center, shot[:2]) <= 90:
                        world.shots.remove(shot)
                        world.effect('cover', shot[:2], (124, 241, 224))
            else:
                ally.player.apply_fire_speed_buff('water_boost_until', now, WATER_BOOST_DURATION)
            actor.effects.append([kind, ally.x, ally.y - 28, 0, 0, tick])
        return

    ax, ay = actor.aim_direction()
    if kind == 'fisher_grenade':
        facing = ax or actor.facing
        dx = FLIGHT['grenade'] * (.75 if ay else 1) * facing
        dy = -5.9 + ay * 2.0
        actor.effects.append(['grenade', x + 17 * facing, y, dx, dy, tick])
    elif kind == 'ice_floor':
        actor.ice_wall_hits.clear()
        actor.effects.append([kind, x, y, ax, ay, tick])
    else:
        bearing = math.atan2(ay, ax)
        for projectile, angle in FANS[kind]:
            direction = bearing + math.radians(angle)
            dx = FLIGHT[projectile] * math.cos(direction)
            dy = FLIGHT[projectile] * math.sin(direction)
            actor.effects.append([projectile, x + 2 * dx, y, dx, dy, tick])


def ice_wall_blades(effect, age):
    _, x, y, ax, ay, _ = effect
    bearing = math.atan2(ay, ax)
    distance = 22 + age * ICE_WALL_SPEED
    for angle in ICE_WALL_ANGLES:
        dx, dy = math.cos(bearing + angle), math.sin(bearing + angle)
        yield x + distance * dx, y + distance * dy, dx, dy


def apply_hit(actor, kind, enemy, point, skill, *, credit=None):
    world = actor.encounter
    element = ELEMENT[skill]
    credit = credit or attack_credit(actor.player, element)
    color = config.CHARACTER_DEFS[element].color if element else (255, 176, 96)
    if skill in ('grenade', 'fireball', 'fire_rocket'):
        shatter_ice(actor, kind, enemy, point, credit=credit)
    if element == 'ice':
        duration = 65 if skill == 'ice_floor' else 27
        if kind == 'unit':
            world.freeze(enemy, duration)
        else:
            x = enemy[0]
            at, until = world.frozen_crabs.get(x, (world.clock, 0))
            world.frozen_crabs[x] = at, max(until, world.clock + duration)
    damage = .8 if skill == 'ice_floor' else config.SKILL_DAMAGE[skill]
    strike = world.damage if kind == 'unit' else actor.damage_crab
    strike(enemy, damage, point, color, element, credit=credit)


def near_point(box, point):
    return (max(box.left, min(point[0], box.right)), max(box.top, min(point[1], box.bottom)))


def shatter_ice(actor, kind, enemy, point, *, credit=None):
    """Heavy rounds and heat break a freeze into a short-range burst."""
    world = actor.encounter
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


def advance_ice_wall(actor, effect, age):
    world = actor.encounter
    centers = [(x, y) for x, y, _, _ in ice_wall_blades(effect, age)]
    reach = 22 + age * ICE_WALL_SPEED + ICE_WALL_RADIUS + 88
    for kind, enemy, box in actor.enemy_targets(effect[1], reach):
        if id(enemy) in actor.ice_wall_hits:
            continue
        for center in centers:
            contact = near_point(box, center)
            if math.dist(center, contact) <= ICE_WALL_RADIUS:
                actor.ice_wall_hits.add(id(enemy))
                apply_hit(actor, kind, enemy, contact, 'ice_floor')
                break
    for shot in world.shots[:]:
        point = shot[:2]
        if any(math.dist(point, center) <= ICE_WALL_RADIUS for center in centers):
            world.shots.remove(shot)
            world.effect('cover', point, (150, 226, 255), element='ice')


def advance_projectile(actor, effect, age):
    skill, x, y, dx, dy, _ = effect[:6]
    credit = effect[6] if len(effect) > 6 else None
    origin, end = (x, y), (x + dx, y + dy)
    effect[1:3] = end
    if skill == 'grenade':
        effect[4] += GRENADE_GRAVITY
    targets = []
    for kind, enemy, box in actor.bullet_targets(end[0]):
        area = box if kind == 'cover' else box.inflate(16, 16)
        segment = area.clipline(origin, end)
        if segment:
            targets.append((segment[0], kind, enemy, box))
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
        elif kind == 'ice_floor':
            expired = age >= ICE_WALL_TICKS
            if not expired:
                advance_ice_wall(actor, effect, age)
        elif kind in ('arc_link', 'ice_shatter', 'scatter_clear'):
            expired = age >= (18 if kind == 'ice_shatter' else 10)
        else:
            expired = age >= 42
        if expired:
            actor.effects.remove(effect)
