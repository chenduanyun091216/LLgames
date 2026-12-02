"""Reef specialists: tunnelling, aerial interception, mines and interruptible beams."""
from dataclasses import dataclass
import math

from .hostile_fire import Round, aim_ray, mine, spread


@dataclass(frozen=True)
class Specialist:
    hp: int
    size: tuple
    art: str
    tell: str
    reach: int
    warning: int
    cycle: int


SPECIALISTS = {
    'burrower': Specialist(4, (62, 39), 'ancient_worm', '破土点', 320, 52, 175),
    'skimmer': Specialist(3, (68, 43), 'mecha_ray', '分裂电团', 510, 33, 176),
    'sapper': Specialist(4, (55, 49), 'puffer', '跳雷 · 射击排雷', 435, 37, 180),
    'prism': Specialist(4, (54, 56), 'ancient_scallop', '棱镜蓄能 · 射击打断', 580, 57, 194),
}


def move_specialist(world, unit, target):
    kind, clock = unit['kind'], world.clock
    if kind == 'skimmer':
        phase = clock / 72 + unit['id']
        unit['x'] = unit['home_x'] + 82 * math.sin(phase)
        unit['y'] = unit['home_y'] + 38 * math.sin(2 * phase)
    elif kind == 'burrower':
        erupted = unit.get('erupted')
        if erupted is not None:
            age = clock - erupted
            unit['y'] = unit['mark'][1] - 20 - 80 * math.sin(math.pi * min(1, age / 43))
            if age >= 43:
                del unit['erupted']
            return age < 43
        if abs(target.x - unit['x']) > 85:
            stride = min(unit['right'], max(unit['left'], unit['x'] + unit['facing'] * .6))
            unit['x'] = stride
    elif kind == 'sapper':
        unit['x'] += max(-.7, min(.7, unit['home_x'] + 40 * math.sin(clock / 68 + unit['id']) - unit['x']))
        unit['x'] = max(unit['left'], min(unit['right'], unit['x']))
    return False


def prepare_specialist(world, unit, target):
    kind = unit['kind']
    attack = SPECIALISTS[kind]
    mark_x = target.x
    if kind == 'burrower':
        mark_x = min(unit['right'], max(unit['left'], target.x))
        unit['dig_from'] = unit['x'], unit['y']
        # Emerge on the same supporting surface even when the victim jumps.
        mark_y = world.floor(mark_x, unit['home_y'] + 22).top
        unit['mark'] = (mark_x, mark_y)
        unit['dig_at'] = world.clock
    else:
        unit['mark'] = (mark_x, target.y - 26)
    if kind == 'prism':
        origin = (unit['x'] + unit['facing'] * 17, unit['y'] - 3)
        aim_ray(world, unit, origin, unit['mark'], world.clock + attack.warning, 21,
                (245, 141, 192), attack.reach + 35)
    return attack.cycle, attack.warning


def dig(world, unit):
    elapsed = world.clock - unit['dig_at']
    start_x, start_y = unit['dig_from']
    mark_x, floor = unit['mark']
    t = min(1, max(0, (elapsed - 8) / 35))
    unit['x'] = start_x + (mark_x - start_x) * t
    unit['y'] = start_y + (floor + 7 - start_y) * min(1, elapsed / 10)


def fire_specialist(world, unit):
    kind = unit['kind']
    origin = (unit['x'] + unit['facing'] * 20, unit['y'] - 3)
    if kind == 'skimmer':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (0,), 3.4,
               world.clock + 41, Round.CAPSULE)
    elif kind == 'sapper':
        mine(world, origin, unit['mark'][0])
    elif kind == 'burrower':
        unit['x'], floor = unit['mark']
        unit['y'] = floor - 20
        unit['erupted'] = world.clock
        world.effect('evac_mortar_impact', (unit['x'], floor - 3), (238, 174, 106))
        return
    world.effect('evac_enemy_shot', origin)
