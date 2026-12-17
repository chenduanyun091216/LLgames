"""Special rescue ammunition, simulated by the solo game or the room host."""
import math
from dataclasses import dataclass, field

import pygame
from ...combat_stats import attack_credit
from .hostile_fire import Round


ARC = (108, 229, 245)
SAW = (152, 211, 255)
MAGNET = (255, 154, 73)
SWARM = (226, 202, 107)
SPEED = {'arc_bolt': 16., 'return_saw': 11., 'magnet_shell': 9., 'swarm_pod': 8.5}


def clear_scatter_cone(actor, muzzle, bearing):
    heading = math.radians(bearing)
    ax, ay = math.sin(heading), -math.cos(heading)
    world = actor.encounter
    cleared = False
    for shot in world.shots[:]:
        if shot[5] not in (Round.PULSE, Round.SHARD, Round.FROST, Round.CINDER):
            continue
        dx, dy = shot[0] - muzzle[0], shot[1] - muzzle[1]
        forward = ax * dx + ay * dy
        if 0 <= forward <= 104 and abs(ax * dy - ay * dx) <= 7 + forward * .46:
            if not any(wall.clipline(muzzle, shot[:2]) for wall in world.cover):
                world.shots.remove(shot)
                world.effect('cover', shot[:2], (255, 218, 142))
                cleared = True
    if cleared:
        actor.effects.append(['scatter_clear', *muzzle, ax, ay, actor.tick])


def suppress(world, unit, point):
    last = unit.get('rifle_at', -1000)
    unit['rifle_at'] = world.clock
    if (world.clock - last <= 23 and unit['fire'] and unit['hp'] > 0 and
            unit['kind'] in ('turret', 'sentry', 'bulwark', 'mortar', 'skimmer', 'sapper')):
        unit.update(fire=0, next=world.clock + 61, interrupted=world.clock)
        world.effect('evac_shield_break', point, (255, 204, 127))


@dataclass(eq=False, slots=True)
class TacticalRound:
    kind: str
    x: float
    y: float
    dx: float
    dy: float
    born: int
    combat_credit: tuple | None = None
    spent: bool = False
    returning: bool = False
    hit: set = field(default_factory=set)
    attached: tuple | None = None

    def visual(self):
        return [self.kind, self.x, self.y, self.dx, self.dy, self.born]

    def charge_box(self):
        return pygame.Rect(round(self.x) - 11, round(self.y) - 11, 22, 22)


def launch(actor, kind, origin, bearing):
    radians = math.radians(bearing)
    speed = SPEED[kind]
    credit = attack_credit(actor.player, actor.player.character)
    shot = TacticalRound(kind, *origin, speed * math.sin(radians), -speed * math.cos(radians), actor.tick,
                         combat_credit=credit)
    if kind == 'magnet_shell':
        shot.dy -= 1.2
    actor.tactical_rounds.append(shot)


def contacts(actor, start, end, padding):
    found = []
    for kind, target, box in actor.bullet_targets(end[0]):
        if kind == 'charge':
            continue
        line = box.inflate(padding, padding).clipline(start, end)
        if line:
            found.append((math.dist(start, line[0]), line[0], kind, target, box))
    return sorted(found, key=lambda contact: contact[0])


def landing_point(actor, start, end):
    """The first one-way platform or ramp crossed from above during this step."""
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    ground = actor.terrain.ground_contact(start, end)
    hits = [ground] if ground else []
    if dy > 0:
        for deck in (*actor.platforms, *actor.moving_decks(actor.tick)):
            if y <= deck.top <= end[1]:
                t = (deck.top - y) / dy
                if deck.left <= x + t * dx < deck.right:
                    hits.append((x + t * dx, deck.top))
    for left, y1, right, y2 in actor.ramps:
        if max(x, end[0]) < left or min(x, end[0]) > right:
            continue
        slope = (y2 - y1) / (right - left)
        relative_dy = dy - slope * dx
        if relative_dy > 0:
            t = (y1 + (x - left) * slope - y) / relative_dy
            if 0 <= t <= 1 and left <= x + t * dx <= right:
                hits.append((x + t * dx, y + t * dy))
    return min(hits, key=lambda p: math.dist(start, p), default=None)


def chain_arc(actor, first, credit):
    """Each new conductor must be in sight and in range of the last one struck."""
    _, point, kind, target, box = first
    visited = set()
    for index, power in enumerate((1.65, 1.3, 1.0, .8)):
        visited.add(id(target))
        actor.apply_shot_hit(kind, target, box, point, power, ARC, 'radiation', credit=credit)
        if index == 3:
            break
        options = []
        for other_kind, other, other_box in actor.bullet_targets(point[0], 228):
            if other_kind not in ('unit', 'crab', 'canister') or id(other) in visited:
                continue
            center = other_box.center
            distance = math.dist(center, point)
            if distance <= 146 and not any(wall.clipline(point, center) for wall in actor.encounter.cover):
                options.append((distance, other_kind, other, other_box))
        if not options:
            break
        _, kind, target, box = min(options, key=lambda option: option[0])
        end = box.center
        actor.effects.append(['arc_link', *point, *end, actor.tick])
        point = end


def trigger_charge(actor, charge):
    # A charge can be on a teammate's target. Mark it spent before looking for neighbours.
    waiting = [charge]
    while waiting:
        current = waiting.pop()
        if current.spent:
            continue
        current.spent = True
        point = current.x, current.y
        actor.encounter.effect('evac_grenade_blast', point, MAGNET, heavy=True, element='fire')
        for kind, target, box in list(actor.bullet_targets(point[0], 200)):
            nearest = (max(box.left, min(point[0], box.right - 1)), max(box.top, min(point[1], box.bottom - 1)))
            if math.dist(point, nearest) > 83:
                continue
            if kind == 'charge':
                waiting.append(target)
            elif kind != 'cover':
                actor.apply_shot_hit(kind, target, box, nearest, 3, MAGNET, 'fire', credit=current.combat_credit)


def advance_saw(actor, shot, age, start, end, hits):
    if not shot.returning and (age >= 32 or any(h[2] == 'cover' for h in hits) or landing_point(actor, start, end)):
        shot.returning = True
        shot.hit.clear()
        actor.encounter.effect('cover', start, SAW)
    if shot.returning:
        hand = (actor.x, actor.y - 30)
        distance = math.dist(start, hand)
        if distance < 19:
            return True
        shot.dx, shot.dy = (hand[0] - shot.x) * 14 / distance, (hand[1] - shot.y) * 14 / distance
        end = shot.x + shot.dx, shot.y + shot.dy
        hits = contacts(actor, start, end, 18)
    for _, point, kind, target, box in hits:
        if kind != 'cover' and id(target) not in shot.hit:
            shot.hit.add(id(target))
            actor.apply_shot_hit(kind, target, box, point, 1.35, SAW, None, credit=shot.combat_credit)
    shot.x, shot.y = end
    return age >= 122


def advance_magnet(actor, shot, age, start, end, hits):
    floor = landing_point(actor, start, end)
    if hits and (floor is None or hits[0][0] < math.dist(start, floor)):
        _, point, kind, target, box = hits[0]
        if kind in ('crab', 'unit'):
            shot.attached = (kind, target, point[0] - box.centerx, point[1] - box.centery)
    elif floor:
        point = floor
    else:
        shot.x, shot.y = end
        shot.dy += .14
        return age > 100 or shot.y > actor.HEIGHT + 12
    shot.x, shot.y = point
    shot.kind, shot.born = 'magnet_charge', actor.tick
    shot.dx = shot.dy = 0.
    actor.encounter.effect('cover', point, MAGNET)
    return False


def advance_interceptor(actor, shot, age):
    world = actor.encounter
    point = shot.x, shot.y
    pellets = [p for p in world.shots if math.dist(point, p[:2]) < 148]
    pellet = min(pellets, key=lambda p: math.dist(point, p[:2]), default=None)
    if pellet is not None:
        destination = pellet[:2]
    else:
        choices = (box.center for kind, target, box in actor.bullet_targets(shot.x, 290)
                   if kind not in ('charge', 'cover', 'canister') and math.dist(point, box.center) < 245)
        destination = min(choices, key=lambda p: math.dist(point, p), default=None)
    if destination:
        desired = math.atan2(destination[1] - shot.y, destination[0] - shot.x)
        heading = math.atan2(shot.dy, shot.dx)
        change = (desired - heading + math.pi) % math.tau - math.pi
        heading += max(-.22, min(.22, change))
        shot.dx, shot.dy = 9.6 * math.cos(heading), 9.6 * math.sin(heading)
    end = shot.x + shot.dx, shot.y + shot.dy
    hits = contacts(actor, point, end, 10)
    if pellet is not None and math.dist(end, pellet[:2]) <= 13 and not hits:
        world.shots.remove(pellet)
        world.effect('cover', pellet[:2], SWARM)
        return True
    if hits:
        _, impact, kind, target, box = hits[0]
        actor.apply_shot_hit(kind, target, box, impact, 1.2, SWARM, None, credit=shot.combat_credit)
        return True
    shot.x, shot.y = end
    return age >= 61


def advance(actor, shot):
    age = actor.tick - shot.born
    if shot.kind == 'magnet_charge':
        if shot.attached is not None:
            kind, target, ox, oy = shot.attached
            box = actor.encounter.box(target) if kind == 'unit' else actor.crab_rect(target[0])
            shot.x, shot.y = box.centerx + ox, box.centery + oy
        if age >= 59:
            trigger_charge(actor, shot)
        return shot.spent
    if shot.kind == 'interceptor':
        return advance_interceptor(actor, shot, age)
    start = shot.x, shot.y
    end = shot.x + shot.dx, shot.y + shot.dy
    hits = contacts(actor, start, end, 12)
    if shot.kind == 'return_saw':
        return advance_saw(actor, shot, age, start, end, hits)
    if shot.kind == 'magnet_shell':
        return advance_magnet(actor, shot, age, start, end, hits)
    if shot.kind == 'swarm_pod' and (age >= 15 or hits):
        direction = math.atan2(shot.dy, shot.dx)
        for offset in (-.68, 0, .68):
            angle = direction + offset
            actor.tactical_rounds.append(TacticalRound('interceptor', *start, 9.6 * math.cos(angle),
                                                        9.6 * math.sin(angle), actor.tick,
                                                        combat_credit=shot.combat_credit))
        actor.encounter.effect('evac_warning', start, SWARM)
        return True
    if hits:
        hit = hits[0]
        if hit[2] == 'cover':
            actor.encounter.effect('cover', hit[1], ARC)
        else:
            chain_arc(actor, hit, shot.combat_credit)
        return True
    shot.x, shot.y = end
    return age >= 66 or not -20 < shot.y < actor.HEIGHT + 20
