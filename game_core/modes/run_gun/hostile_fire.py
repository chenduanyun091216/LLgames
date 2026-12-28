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
    BOOMERANG = 10
    SPORE = 11
    ORB = 12


BREAKABLE = {Round.CAPSULE: 12, Round.MINE: 10, Round.BOUNCED_MINE: 10, Round.ARMED_MINE: 12,
             Round.SPORE: 16, Round.ORB: 18}
SHOT_TINT = {Round.CAPSULE: (120, 246, 227), Round.SHARD: (98, 236, 211),
             Round.MINE: (252, 174, 80), Round.BOUNCED_MINE: (252, 174, 80),
             Round.ARMED_MINE: (255, 139, 70), Round.FROST: (142, 217, 255),
             Round.CINDER: (255, 130, 70), Round.HALO: (201, 163, 255),
             Round.BOOMERANG: (132, 244, 156), Round.SPORE: (146, 255, 198),
             Round.ORB: (116, 236, 255)}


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
    return bool(body.inflate(2, 2).clipline(ray[:2], ray[2:4]))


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
    elif kind == Round.BOOMERANG:
        # Flies forward on the lower deck, then curves up and returns across the elevated deck!
        if expires is not None and world.clock >= expires and not getattr(shot, '_returning', False):
            # Support both leftward (vx < 0) and rightward (vx > 0) boomerangs.
            if abs(shot[2]) > 0.1 and shot[1] > 305.0:
                shot[2] = -shot[2] * 1.12
                shot[3] = 0.0
                shot[1] = min(shot[1], 296.0)
                shot[4] = world.clock + 115
                world.effect('evac_wave', (x, y), SHOT_TINT[kind])
        elif expires is not None and world.clock < expires and shot[1] > 305.0 and expires - world.clock < 16:
            shot[3] = -4.5
    elif kind == Round.SPORE:
        # Drifts gently and bursts into 5 shards if not shot down by the player.
        shot[2] *= 0.96
        shot[3] = math.sin(world.clock * 0.12 + x * 0.05) * 0.45
        if expires is not None and world.clock >= expires:
            spread(children, (x, y), 0.0, (0, 72, 144, 216, 288), 3.4, world.clock + 150, Round.SHARD)
            world.effect('evac_mortar_impact', (x, y), SHOT_TINT[kind])
            return True
    elif kind == Round.ORB:
        # Hovers in mid-air shielding the Boss until broken or expired.
        shot[2] *= 0.92
        shot[3] = math.sin(world.clock * 0.10 + x * 0.04) * 0.55
        if expires is not None and world.clock >= expires:
            spread(children, (x, y), math.pi, (-24, 0, 24), 3.8, world.clock + 140, Round.SHARD)
            world.effect('cover', (x, y), SHOT_TINT[kind])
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
    elif kind == Round.SPORE:
        pulse = 26 + 5 * math.sin(clock * 0.22)
        effect_sprite(surface, 'energy_shield', x, y, pulse + 8, pulse + 8,
                      opacity=125, tint=SHOT_TINT[kind])
        effect_sprite(surface, 'capsule', x, y, pulse, pulse * 0.85,
                      angle=(clock * 4) % 360, tint=SHOT_TINT[kind])
    elif kind == Round.ORB:
        pulse = 30 + 6 * math.sin(clock * 0.18)
        effect_sprite(surface, 'energy_shield', x, y, pulse + 10, pulse + 10,
                      opacity=165, tint=SHOT_TINT[kind])
        effect_sprite(surface, 'muzzle', x, y, pulse * 0.8, pulse * 0.8,
                      opacity=235, tint=(210, 250, 255))
    elif kind in (Round.MINE, Round.BOUNCED_MINE, Round.ARMED_MINE):
        armed = kind == Round.ARMED_MINE
        if armed:
            size = 27 + 7 * (clock % 16) / 16
            effect_sprite(surface, 'energy_shield', x, y, size, size,
                          opacity=110 + clock % 8 * 14, tint=(255, 147, 76))
        effect_sprite(surface, 'mine', x, y, 28, 22, angle=0 if armed else clock // 3 * 12)
    elif kind == Round.HALO:
        effect_sprite(surface, 'energy_shield', x, y, 19, 19, tint=(222, 166, 255))
    elif kind == Round.BOOMERANG:
        effect_sprite(surface, 'ice_blades', x, y, 36, 22, angle=(clock * 18) % 360,
                      tint=SHOT_TINT[kind])
    else:
        art = {Round.FROST: 'ice_blades', Round.CINDER: 'amber_bolt', Round.SHARD: 'cyan_bolt'}[kind]
        effect_trail(surface, art, x, y, dx, dy, 32, 16)


def draw_rays(surface, rays, camera, clock):
    for x1, y1, x2, y2, start, end, _, tint in rays:
        if max(x1, x2) < camera or min(x1, x2) > camera + surface.get_size()[0]:
            continue
        x1, x2 = x1 - camera, x2 - camera
        if clock < start:
            # Pulsing laser sightline telegraph so angled beams are clearly readable before firing.
            remaining = max(1, start - clock)
            pulse = 110 + (125 if remaining < 18 and (clock // 2) % 2 == 0 else (clock % 8) * 10)
            warn_tint = (255, 92, 92) if remaining < 18 else tint
            effect_beam(surface, 'beam', (x1, y1), (x2, y2), 3 if remaining >= 18 else 5,
                        opacity=min(235, pulse), tint=warn_tint)
            size = 15 + (start - clock) % 7
            effect_sprite(surface, 'muzzle', x1, y1, size, size, opacity=210, tint=warn_tint)
        elif clock < end:
            effect_beam(surface, 'beam', (x1, y1), (x2, y2), 23 + clock % 3 * 2, tint=tint)
