"""Specialist ordnance. The six fields per round also travel in room snapshots."""
import math
from enum import IntEnum

from .effect_art import effect_beam, effect_sprite, effect_trail


class Round(IntEnum):
    PULSE = 0
    HEAVY = 1
    CAPSULE = 2
    SHARD = 3
    MINE = 4
    BOUNCED_MINE = 5
    ARMED_MINE = 6
    FROST = 7
    CINDER = 8
    HALO = 9


BREAKABLE = {Round.CAPSULE: 12, Round.MINE: 10, Round.BOUNCED_MINE: 10, Round.ARMED_MINE: 12}
SHOT_TINT = {Round.CAPSULE: (120, 246, 227), Round.SHARD: (98, 236, 211),
             Round.MINE: (252, 174, 80), Round.BOUNCED_MINE: (252, 174, 80),
             Round.ARMED_MINE: (255, 139, 70), Round.FROST: (142, 217, 255),
             Round.CINDER: (255, 130, 70), Round.HALO: (201, 163, 255)}


def spread(shots, point, bearing, angles, speed, expires, kind):
    for offset in angles:
        angle = bearing + math.radians(offset)
        shots.append([*point, math.cos(angle) * speed, math.sin(angle) * speed, expires, kind])


def mine(world, origin, target_x):
    speed_x = max(-5.2, min(5.2, (target_x - origin[0]) / 56))
    world.shots.append([*origin, speed_x, -5.4, world.clock + 225, Round.MINE])


def aim_ray(world, source, start, target, fire_at, duration, tint, reach):
    dx, dy = target[0] - start[0], target[1] - start[1]
    length = max(1, math.hypot(dx, dy))
    end = start[0] + dx * reach / length, start[1] + dy * reach / length
    # Cover truncates the damaging segment before the attack resolves.
    contacts = (line[0] for wall in world.cover if (line := wall.clipline(start, end)))
    end = min(contacts, key=lambda p: math.dist(p, start), default=end)
    world.rays.append([*start, *end, fire_at, fire_at + duration, source['id'], tint])


def ray_hits(ray, body):
    return bool(body.inflate(9, 9).clipline(ray[:2], ray[2:4]))


def advance_special(world, shot, previous_y, children):
    """Return true when the parent round was spent."""
    x, y, vx, vy, expires, kind = shot
    if kind == Round.CAPSULE and world.clock >= expires:
        spread(children, (x, y), math.atan2(vy, vx), (-28, 0, 28), 3.9, None, Round.SHARD)
        world.effect('cover', (x, y), SHOT_TINT[kind])
        return True
    if kind in (Round.MINE, Round.BOUNCED_MINE):
        shot[3] += .19
        if vy >= 0:
            landing = world.landing_floor(x, previous_y + 5)
            if landing is not None and previous_y + 4 <= landing <= y + 5:
                shot[1] = landing - 5
                if kind == Round.MINE:
                    shot[2:4] = [vx * .63, -max(2.2, vy * .52)]
                    shot[5] = Round.BOUNCED_MINE
                else:
                    shot[2:] = [0, 0, world.clock + 44, Round.ARMED_MINE]
    elif kind == Round.ARMED_MINE and world.clock >= expires:
        spread(children, (x, y - 2), -math.pi / 2, (-71, -32, 0, 32, 71), 4., None, Round.CINDER)
        world.effect('evac_mortar_impact', (x, y), SHOT_TINT[kind])
        return True
    elif kind == Round.CINDER:
        shot[3] += .055
    elif kind == Round.FROST:
        shot[3] = min(6., vy + .06)
        landing = world.landing_floor(x, previous_y)
        if landing is not None and previous_y <= landing <= y:
            world.effect('cover', (x, landing), SHOT_TINT[kind], element='ice')
            return True
    return False


def draw_round(surface, shot, camera, clock):
    bx, y, dx, dy, end, kind = shot
    x = bx - camera
    if not -48 < x < surface.get_size()[0] + 48:
        return
    if kind in (Round.PULSE, Round.HEAVY):
        w, h = (30, 18) if kind == Round.HEAVY else (27, 15)
        effect_trail(surface, 'amber_bolt', x, y, dx, dy, w, h)
    elif kind == Round.CAPSULE:
        speed = math.hypot(dx, dy)
        charging = end - clock < 13
        if speed:
            ux, uy = dx / speed, dy / speed
            tail = x - ux * 39, y - uy * 39
            effect_beam(surface, 'effects/skills/ice-link.png', tail, (x, y), 16,
                        opacity=225 if charging else 160)
        effect_sprite(surface, 'capsule', x, y, 33, 25, angle=clock // 3 * 10)
    elif kind in BREAKABLE:
        armed = kind == Round.ARMED_MINE
        if armed:
            size = 27 + 7 * (clock % 16) / 16
            effect_sprite(surface, 'energy_shield', x, y, size, size,
                          opacity=110 + clock % 8 * 14, tint=(255, 147, 76))
        effect_sprite(surface, 'mine', x, y, 28, 22, angle=0 if armed else clock // 3 * 12)
    elif kind == Round.HALO:
        effect_sprite(surface, 'energy_shield', x, y, 19, 19, tint=(222, 166, 255))
    else:
        art = {Round.FROST: 'ice_blades', Round.CINDER: 'amber_bolt', Round.SHARD: 'cyan_bolt'}[kind]
        effect_trail(surface, art, x, y, dx, dy, 32, 16)


def draw_rays(surface, rays, camera, clock):
    for x1, y1, x2, y2, start, end, _, tint in rays:
        if max(x1, x2) < camera or min(x1, x2) > camera + surface.get_size()[0]:
            continue
        x1, x2 = x1 - camera, x2 - camera
        if clock < start:
            size = 15 + (start - clock) % 7
            effect_sprite(surface, 'muzzle', x1, y1, size, size, opacity=186, tint=tint)
        elif clock < end:
            effect_beam(surface, 'beam', (x1, y1), (x2, y2), 23 + clock % 3 * 2, tint=tint)
