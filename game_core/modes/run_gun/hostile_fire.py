"""Specialist ordnance. The six numbers per round also travel in room snapshots."""
import math
from enum import IntEnum

from ...render import Draw
from ...visuals import draw_electric_arc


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
    # The warning line and the damaging segment both stop at the same crate.
    contacts = (line[0] for wall in world.cover if (line := wall.clipline(start, end)))
    end = min(contacts, key=lambda p: math.dist(p, start), default=end)
    world.rays.append([*start, *end, fire_at, fire_at + duration, source['id'], tint])


def ray_hits(ray, body):
    return bool(body.inflate(9, 9).clipline(ray[:2], ray[2:4]))


def advance_special(world, shot, previous_y, children):
    """Return true when the parent round was spent."""
    x, y, vx, vy, expires, kind = shot
    left = expires - world.clock
    if kind == Round.CAPSULE and left <= 0:
        spread(children, (x, y), math.atan2(vy, vx), (-28, 0, 28), 3.9,
               world.clock + 134, Round.SHARD)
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
    elif kind == Round.ARMED_MINE and left <= 0:
        spread(children, (x, y - 2), -math.pi / 2, (-71, -32, 0, 32, 71), 4.,
               world.clock + 82, Round.CINDER)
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
    if not -30 < x < 990:
        return
    if kind in (Round.PULSE, Round.HEAVY):
        radius = 7 if kind else 5
        Draw.line(surface, (220, 86, 66), (x - dx * 4, y - dy * 4), (x, y), radius)
        Draw.circle(surface, (255, 191, 104), (x, y), radius)
        Draw.circle(surface, (255, 249, 209), (x, y), 3)
        return
    tint = SHOT_TINT[kind]
    if kind in BREAKABLE:
        radius = BREAKABLE[kind] - 2
        Draw.circle(surface, (28, 48, 60), (x, y), radius)
        Draw.circle(surface, tint, (x, y), radius, 2)
        for i in range(4):
            a = clock * .08 + i * math.pi / 2
            c, s = math.cos(a), math.sin(a)
            Draw.line(surface, tint, (x + c * (radius - 3), y + s * (radius - 3)),
                      (x + c * (radius + 3), y + s * (radius + 3)), 2)
        if kind == Round.CAPSULE:
            for i in range(3):
                theta = clock * .12 + i * math.tau / 3
                Draw.circle(surface, (214, 255, 244), (x + 6 * math.cos(theta), y + 6 * math.sin(theta)), 2)
        blink = kind == Round.ARMED_MINE or kind == Round.CAPSULE and end - clock < 13
        Draw.circle(surface, (255, 243, 214) if blink and clock % 8 < 4 else tint, (x, y), 4)
        return
    if kind == Round.HALO:
        Draw.circle(surface, (87, 65, 159), (x - dx * 2, y - dy * 2), 7, 2)
        Draw.circle(surface, tint, (x, y), 7, 3)
        return
    length = max(1, math.hypot(dx, dy))
    ux, uy = dx / length, dy / length
    w = 5 if kind == Round.FROST else 3
    Draw.polygon(surface, tint, ((x + ux * 5, y + uy * 5), (x - uy * w, y + ux * w),
                                 (x - ux * 13, y - uy * 13), (x + uy * w, y - ux * w)))
    Draw.line(surface, (252, 245, 222), (x, y), (x - ux * 7, y - uy * 7), 2)


def draw_rays(surface, rays, camera, clock):
    for x1, y1, x2, y2, start, _, source, tint in rays:
        if max(x1, x2) < camera or min(x1, x2) > camera + 960:
            continue
        x1, x2 = x1 - camera, x2 - camera
        if clock < start:
            distance = math.hypot(x2 - x1, y2 - y1)
            segments = max(1, math.ceil(distance / 22))
            for i in range(segments):
                a, b = i / segments, (i + .55) / segments
                Draw.line(surface, tint, (x1 + (x2 - x1) * a, y1 + (y2 - y1) * a),
                          (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b), 2)
            Draw.circle(surface, tint, (x1, y1), 5 + (start - clock) % 9, 2)
        else:
            Draw.line(surface, tuple(n // 2 for n in tint), (x1, y1), (x2, y2), 12)
            Draw.line(surface, tint, (x1, y1), (x2, y2), 7)
            if tint[2] > tint[0] and tint[2] > tint[1]:
                draw_electric_arc(surface, (x1, y1), (x2, y2), tuple(tint), 240,
                                  clock * 1000 // 60, seed=source, thickness=2)
            else:
                Draw.line(surface, (255, 249, 240), (x1, y1), (x2, y2), 2)
