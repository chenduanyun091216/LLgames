"""Side-view skill casts, collisions and their shared presentation rows."""
import math

import pygame

from ... import config


CAST_POSE_MS = 165
CAST_SOUNDS = {'fisher_grenade': 'grenade', 'fire_wall': 'fire_cast', 'fireball': 'fire_cast',
               'ice_floor': 'ice_cast', 'ice_balls': 'ice_cast', 'water_heal': 'water_cast',
               'water_boost': 'water_cast', 'lightning': 'lightning', 'magnetic_storm': 'storm'}
ELEMENT = {'grenade': None, 'fireball': 'fire', 'fire_rocket': 'fire', 'fire_wall': 'fire',
           'ice_floor': 'ice', 'ice_ball': 'ice', 'magnetic_storm': 'radiation', 'lightning': 'radiation'}
FLIGHT = {'grenade': 6.2, 'fireball': 8.5, 'fire_rocket': 8, 'ice_ball': 7.2}
FIELDS = {'fire_wall': (84, 150, 25), 'ice_floor': (69, 112, 21), 'magnetic_storm': (124, 144, 29)}
LIFETIME = {'water_heal': 42, 'water_boost': 42, 'lightning': 16, 'lightning_link': 16}


def cast_skill(actor, action):
    character = config.CHARACTER_DEFS.get(actor.player.character)
    if character is not None:
        skill = character.skills[0 if action == 'skill1' else 1]
        kind, cooldown = skill.skill_type, skill.cooldown_ms
    elif action == 'skill1':
        kind, cooldown = 'fisher_grenade', 4000
    else:
        return
    tick = actor.encounter.clock
    if tick < actor.cast_ready.get(kind, 0):
        return

    actor.cast_ready[kind] = tick + math.ceil(cooldown * .06)
    actor.player.animation_skill = kind
    actor.player.animation_skill_at = tick * 1000 // 60
    x, y = actor.x, actor.y - 29
    actor.encounter.effect(CAST_SOUNDS[kind], (x, y))
    if kind in ('water_heal', 'water_boost'):
        for ally in actor.party:
            if ally.state != 'playing':
                continue
            if kind == 'water_heal':
                ally.hp = min(3, ally.hp + 1)
            else:
                ally.player.apply_fire_speed_buff('water_boost_until', tick * 1000 // 60, 6000)
            actor.effects.append([kind, ally.x, ally.y - 28, 0, 0, tick])
    elif kind == 'lightning':
        cast_lightning(actor, x, y, tick)
    elif kind in FIELDS:
        if kind == 'ice_floor':
            actor.effects.append([kind, x + actor.facing * 30, y, actor.facing * 3.1, 0, tick])
        else:
            shift = 88 if kind == 'fire_wall' else 110
            actor.effects.append([kind, x + actor.facing * shift, y, 0, 0, tick])
    else:
        patterns = {'fisher_grenade': (('grenade', 0),),
                    'fireball': (('fireball', -31), ('fire_rocket', -15), ('fireball', 0),
                                 ('fire_rocket', 15), ('fireball', 31)),
                    'ice_balls': tuple(('ice_ball', angle) for angle in (-49, -35, -21, -7, 7, 21, 35, 49))}
        ax, ay = actor.aim_direction()
        bearing = math.atan2(ay, ax)
        for projectile, angle in patterns[kind]:
            direction = bearing + math.radians(angle)
            dx = FLIGHT[projectile] * math.cos(direction)
            dy = FLIGHT[projectile] * math.sin(direction) - (2.5 if projectile == 'grenade' else 0)
            actor.effects.append([projectile, x + 2 * dx, y, dx, dy, tick])


def cast_lightning(actor, x, y, tick):
    origin = (x, y)
    targets = [(kind, enemy, box) for kind, enemy, box in actor.enemy_targets(x, 288)
               if math.dist(origin, box.center) <= 278]
    actor.effects.append(['lightning', x, y, 0, 0, tick])
    for _ in range(min(5, len(targets))):
        closest = min(targets, key=lambda entry: math.dist(origin, entry[2].center))
        targets.remove(closest)
        kind, enemy, box = closest
        if math.dist(origin, box.center) > 278:
            break
        actor.effects.append(['lightning_link', *origin, *box.center, tick])
        apply_hit(actor, kind, enemy, box.center, 'lightning')
        origin = box.center


def apply_hit(actor, kind, enemy, point, skill):
    world = actor.encounter
    element = ELEMENT[skill]
    color = config.CHARACTER_DEFS[element].color if element else (255, 176, 96)
    if element == 'ice':
        duration = 65 if skill == 'ice_floor' else 27
        if kind == 'unit':
            world.freeze(enemy, duration)
        else:
            x = enemy[0]
            at, until = world.frozen_crabs.get(x, (world.clock, 0))
            world.frozen_crabs[x] = at, max(until, world.clock + duration)
    damage = config.SKILL_DAMAGE.get(skill, .8 if skill == 'ice_floor' else 1.25)
    if skill == 'magnetic_storm':
        damage = 1.6
    strike = world.damage if kind == 'unit' else actor.damage_crab
    strike(enemy, damage, point, color, element)


def near_point(box, point):
    return (max(box.left, min(point[0], box.right)), max(box.top, min(point[1], box.bottom)))


def damage_area(actor, skill, point, radius):
    for kind, enemy, box in actor.enemy_targets(point[0], radius + 88):
        contact = near_point(box, point)
        if math.dist(point, contact) <= radius:
            apply_hit(actor, kind, enemy, contact, skill)
    if skill in ('grenade', 'fire_rocket', 'fire_wall'):
        for canister in actor.encounter.canisters:
            if canister[2] > 0 and math.dist(point, actor.encounter.canister_box(canister).center) <= radius:
                actor.encounter.damage_canister(canister, 2)


def advance_projectile(actor, effect, age):
    skill, x, y, dx, dy, _ = effect
    origin, end = (x, y), (x + dx, y + dy)
    effect[1:3] = end
    if skill == 'grenade':
        effect[4] += .15
    targets = []
    for kind, enemy, box in actor.enemy_targets(end[0], 115):
        segment = box.inflate(16, 16).clipline(origin, end)
        if segment:
            targets.append((segment[0], kind, enemy))
    for wall in actor.encounter.cover:
        segment = wall.clipline(origin, end)
        if segment:
            targets.append((segment[0], 'cover', None))
    if dy > 0:
        for platform in (*actor.platforms, actor.cargo()):
            if y <= platform.top <= end[1] and platform.left <= end[0] < platform.right:
                targets.append(((end[0], platform.top), 'cover', None))

    expired = age >= (62 if skill == 'grenade' else 130)
    if targets or (expired and skill == 'grenade'):
        point, kind, enemy = min(targets, key=lambda hit: math.dist(origin, hit[0])) if targets else (end, 'cover', None)
        if skill in ('grenade', 'fire_rocket'):
            radius = 85 if skill == 'grenade' else 46
            actor.encounter.effect('evac_blast' if skill == 'grenade' else 'evac_rocket', point,
                                   (255, 158, 68), heavy=skill == 'grenade', element=ELEMENT[skill])
            damage_area(actor, skill, point, radius)
        elif kind != 'cover':
            apply_hit(actor, kind, enemy, point, skill)
        else:
            actor.encounter.effect('cover', point, (145, 219, 255) if skill == 'ice_ball' else (248, 167, 91))
        return True
    return expired or not (0 <= end[0] <= actor.length and -48 <= end[1] <= actor.HEIGHT + 38)


def advance_effects(actor):
    world = actor.encounter
    for effect in actor.effects[:]:
        kind, x, y, dx, _, start = effect
        age = world.clock - start
        if kind in FLIGHT:
            expired = advance_projectile(actor, effect, age)
        elif kind in FIELDS:
            radius, duration, interval = FIELDS[kind]
            expired = age >= duration
            if not expired:
                effect[1] = x = max(20, min(actor.length - 20, x + dx))
                if (age - 1) % interval == 0:
                    damage_area(actor, kind, (x, y), radius)
                if kind == 'ice_floor':
                    shield = pygame.Rect(x - radius, y - 36, radius * 2, 62)
                    for shot in world.shots[:]:
                        if shield.collidepoint(shot[0], shot[1]):
                            world.shots.remove(shot)
                            world.effect('cover', shot[:2], (150, 226, 255), element='ice')
        else:
            expired = age >= LIFETIME[kind]
        if expired:
            actor.effects.remove(effect)
