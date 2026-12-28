"""Reef & Contra-style specialists: tunnelling, aerial interception, hanging snipers, rollers, splitters & elites."""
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
    'rusher': Specialist(3, (56, 35), 'lobster', '突进', 150, 31, 152),
    'stinger': Specialist(2, (45, 43), 'mecha_jelly', '俯射', 375, 35, 176),
    'spitter': Specialist(3, (52, 42), 'cuttlefish', '抛射', 420, 39, 188),
    # 5 new Contra-style mob archetypes showcasing the full Campaign/Endless enemy roster:
    'hanger': Specialist(3, (52, 46), 'trench_angler', '高空伏击', 470, 36, 172),
    'roller': Specialist(4, (54, 42), 'trench_ammonite', '滚壳突袭', 290, 30, 158),
    'splitter': Specialist(3, (52, 48), 'trench_comb', '分裂弹幕', 460, 36, 182),
    'sniper': Specialist(3, (50, 44), 'trench_tubeworm', '瞄准狙击', 610, 46, 196),
    'heavy': Specialist(6, (76, 60), 'shark', '重火力压制', 520, 40, 188),
}

# Stage-themed ground walker skins (replaces uniform harbor crab across all 12 stages)
STAGE_CRAB_SKINS = (
    'crab',              # S01 港口货轮
    'crab_red',          # S02 钻井平台
    'crab',              # S03 海底隧道
    'crab_red',          # S04 潮蚀船坞
    'starfish',          # S05 极光冰峡
    'crab_red',          # S06 熔炉列车
    'crab',              # S07 风暴灯塔
    'crab_red',          # S08 地热裂谷
    'ancient_trilobite', # S09 珊瑚神殿
    'trench_urchin',     # S10 深渊升降站
    'nudibranch',        # S11 荧光菌林
    'ancient_trilobite', # S12 云端浮岛
)

# Curated 12-stage enemy visual rosters integrating all 45 Campaign/Endless species into Run-Gun.
STAGE_ENEMY_SKINS = (
    # S01 港口货轮: 近海港湾
    {'sentry': 'crab_red', 'bulwark': 'mecha_crab', 'mortar': 'puffer', 'jelly': 'goldfish',
     'burrower': 'flounder', 'skimmer': 'seahorse', 'sapper': 'puffer', 'prism': 'scallop',
     'rusher': 'lobster', 'stinger': 'jellyfish', 'spitter': 'octopus_pink',
     'hanger': 'octopus_pink', 'roller': 'turtle', 'splitter': 'starfish',
     'sniper': 'seahorse', 'heavy': 'octopus'},
    # S02 钻井平台: 机械工厂
    {'sentry': 'mecha_crab', 'bulwark': 'mecha_drill', 'mortar': 'mecha_forge', 'jelly': 'mecha_jelly',
     'burrower': 'mecha_drill', 'skimmer': 'mecha_ray', 'sapper': 'puffer', 'prism': 'mecha_eel',
     'rusher': 'mecha_crab', 'stinger': 'mecha_jelly', 'spitter': 'mecha_forge',
     'hanger': 'mecha_ray', 'roller': 'mecha_drill', 'splitter': 'mecha_jelly',
     'sniper': 'mecha_eel', 'heavy': 'mecha_forge'},
    # S03 海底隧道: 浅海生物
    {'sentry': 'mantis_shrimp', 'bulwark': 'turtle', 'mortar': 'sea_cucumber', 'jelly': 'jellyfish',
     'burrower': 'flounder', 'skimmer': 'goldfish', 'sapper': 'puffer', 'prism': 'scallop',
     'rusher': 'mantis_shrimp', 'stinger': 'anglerfish', 'spitter': 'cuttlefish',
     'hanger': 'anglerfish', 'roller': 'turtle', 'splitter': 'nudibranch',
     'sniper': 'seahorse', 'heavy': 'octopus'},
    # S04 潮蚀船坞: 沉船海怪
    {'sentry': 'lobster', 'bulwark': 'mecha_drill', 'mortar': 'sea_cucumber', 'jelly': 'octopus_pink',
     'burrower': 'flounder', 'skimmer': 'mecha_ray', 'sapper': 'puffer', 'prism': 'scallop',
     'rusher': 'lobster', 'stinger': 'starfish', 'spitter': 'cuttlefish',
     'hanger': 'octopus_pink', 'roller': 'crab_red', 'splitter': 'starfish',
     'sniper': 'mecha_eel', 'heavy': 'shark'},
    # S05 极光冰峡: 极地深寒
    {'sentry': 'mantis_shrimp', 'bulwark': 'turtle', 'mortar': 'scallop', 'jelly': 'trench_jelly',
     'burrower': 'flounder', 'skimmer': 'ancient_ray', 'sapper': 'puffer', 'prism': 'ancient_scallop',
     'rusher': 'mantis_shrimp', 'stinger': 'jellyfish', 'spitter': 'cuttlefish',
     'hanger': 'trench_jelly', 'roller': 'ancient_nautilus', 'splitter': 'starfish',
     'sniper': 'seahorse', 'heavy': 'shark'},
    # S06 熔炉列车: 重装机甲
    {'sentry': 'mecha_crab', 'bulwark': 'mecha_drill', 'mortar': 'mecha_forge', 'jelly': 'mecha_jelly',
     'burrower': 'mecha_drill', 'skimmer': 'mecha_ray', 'sapper': 'mecha_forge', 'prism': 'mecha_eel',
     'rusher': 'mecha_crab', 'stinger': 'mecha_jelly', 'spitter': 'sea_cucumber',
     'hanger': 'mecha_ray', 'roller': 'mecha_drill', 'splitter': 'mecha_jelly',
     'sniper': 'mecha_eel', 'heavy': 'mecha_forge'},
    # S07 风暴灯塔: 雷暴海空
    {'sentry': 'mecha_crab', 'bulwark': 'mecha_drill', 'mortar': 'puffer', 'jelly': 'mecha_jelly',
     'burrower': 'ancient_worm', 'skimmer': 'mecha_ray', 'sapper': 'puffer', 'prism': 'mecha_eel',
     'rusher': 'goldfish', 'stinger': 'seahorse', 'spitter': 'cuttlefish',
     'hanger': 'ancient_ray', 'roller': 'starfish', 'splitter': 'mecha_jelly',
     'sniper': 'mecha_eel', 'heavy': 'shark'},
    # S08 地热裂谷: 熔岩甲壳
    {'sentry': 'lobster', 'bulwark': 'trench_hermit', 'mortar': 'mecha_forge', 'jelly': 'trench_urchin',
     'burrower': 'trench_worm', 'skimmer': 'mecha_ray', 'sapper': 'sea_cucumber', 'prism': 'trench_clam',
     'rusher': 'mantis_shrimp', 'stinger': 'trench_urchin', 'spitter': 'sea_cucumber',
     'hanger': 'trench_angler', 'roller': 'trench_ammonite', 'splitter': 'nudibranch',
     'sniper': 'trench_tubeworm', 'heavy': 'trench_dragon'},
    # S09 珊瑚神殿: 远古神殿
    {'sentry': 'ancient_trilobite', 'bulwark': 'ancient_turtle', 'mortar': 'ancient_nautilus', 'jelly': 'ancient_ray',
     'burrower': 'ancient_worm', 'skimmer': 'ancient_ray', 'sapper': 'nudibranch', 'prism': 'ancient_scallop',
     'rusher': 'ancient_trilobite', 'stinger': 'ancient_seahorse', 'spitter': 'ancient_nautilus',
     'hanger': 'ancient_ray', 'roller': 'ancient_turtle', 'splitter': 'ancient_scallop',
     'sniper': 'ancient_seahorse', 'heavy': 'ancient_turtle'},
    # S10 深渊升降站: 深渊海沟 (全 12 种海沟怪齐聚)
    {'sentry': 'trench_hermit', 'bulwark': 'trench_clam', 'mortar': 'trench_urchin', 'jelly': 'trench_jelly',
     'burrower': 'trench_worm', 'skimmer': 'trench_anomalocaris', 'sapper': 'trench_brittle', 'prism': 'trench_clam',
     'rusher': 'trench_anomalocaris', 'stinger': 'trench_angler', 'spitter': 'trench_brittle',
     'hanger': 'trench_angler', 'roller': 'trench_ammonite', 'splitter': 'trench_comb',
     'sniper': 'trench_tubeworm', 'heavy': 'trench_dragon'},
    # S11 荧光菌林: 荧光深海
    {'sentry': 'trench_brittle', 'bulwark': 'trench_clam', 'mortar': 'sea_cucumber', 'jelly': 'trench_comb',
     'burrower': 'trench_worm', 'skimmer': 'trench_jelly', 'sapper': 'nudibranch', 'prism': 'trench_angler',
     'rusher': 'trench_anomalocaris', 'stinger': 'anglerfish', 'spitter': 'cuttlefish',
     'hanger': 'trench_angler', 'roller': 'trench_ammonite', 'splitter': 'trench_comb',
     'sniper': 'trench_tubeworm', 'heavy': 'octopus'},
    # S12 云端浮岛: 天穹决战
    {'sentry': 'zongzong', 'bulwark': 'ancient_turtle', 'mortar': 'mecha_forge', 'jelly': 'ancient_ray',
     'burrower': 'trench_worm', 'skimmer': 'mecha_ray', 'sapper': 'zongzong', 'prism': 'ancient_scallop',
     'rusher': 'trench_anomalocaris', 'stinger': 'ancient_seahorse', 'spitter': 'trench_brittle',
     'hanger': 'zongzong', 'roller': 'trench_ammonite', 'splitter': 'trench_comb',
     'sniper': 'trench_tubeworm', 'heavy': 'trench_dragon'},
)


def stage_skin_for(stage, kind):
    if 0 <= stage < len(STAGE_ENEMY_SKINS):
        return STAGE_ENEMY_SKINS[stage].get(kind)
    return None


def move_specialist(world, unit, target):
    kind, clock = unit['kind'], world.clock
    if kind == 'skimmer':
        phase = clock / 72 + unit['id']
        unit['x'] = unit['home_x'] + 82 * math.sin(phase)
        unit['y'] = unit['home_y'] + 38 * math.sin(2 * phase)
    elif kind == 'hanger':
        # Swoops high along the ceiling/upper sky lane like Contra overhead ambushers
        phase = clock / 58 + unit['id']
        unit['x'] = unit['home_x'] + 64 * math.sin(phase)
        unit['y'] = max(108.0, min(230.0, unit['home_y'] + 16 * math.cos(phase * 1.4)))
    elif kind == 'splitter':
        phase = clock / 50 + unit['id']
        unit['x'] = unit['home_x'] + 54 * math.sin(phase)
        unit['y'] = unit['home_y'] + 28 * math.sin(phase * 1.5)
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
    elif kind in ('rusher', 'roller'):
        if clock < unit['dash_until']:
            speed = 6.2 if kind == 'roller' else 5.6
            world.move_ground(unit, unit['dx'] * speed)
            return True
        same_level = abs(target.y - unit['y']) < 58
        if same_level and abs(target.x - unit['x']) > 58:
            world.move_ground(unit, unit['facing'] * (1.75 if kind == 'roller' else 1.55))
        return not same_level
    elif kind == 'stinger':
        phase = clock / 63 + unit['id']
        unit['x'] = unit['home_x'] + 50 * math.sin(phase)
        altitude = min(unit['home_y'] + 68, target.y - 89)
        unit['y'] += max(-1.45, min(1.45, altitude + 14 * math.sin(phase) - unit['y']))
    elif kind == 'sniper':
        # Holds vantage position with subtle pacing
        unit['x'] += max(-.5, min(.5, unit['home_x'] + 24 * math.sin(clock / 80 + unit['id']) - unit['x']))
        unit['x'] = max(unit['left'], min(unit['right'], unit['x']))
    elif kind == 'heavy':
        # Advances steadily toward player within its patrol lane
        if abs(target.x - unit['x']) > 120:
            world.move_ground(unit, unit['facing'] * 0.95)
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
    elif kind == 'sniper':
        origin = (unit['x'] + unit['facing'] * 18, unit['y'] - 4)
        aim_ray(world, unit, origin, unit['mark'], world.clock + attack.warning, 14,
                (255, 118, 92), attack.reach + 40)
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
    elif kind in ('rusher', 'roller'):
        unit['dx'] = unit['facing']
        unit['dash_until'] = world.clock + (32 if kind == 'roller' else 26)
        return
    elif kind == 'stinger':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-11, 11), 3.8, None, Round.SHARD)
    elif kind == 'hanger':
        spread(world.shots, (unit['x'], unit['y'] + 16), math.atan2(unit['dy'], unit['dx']),
               (-14, 0, 14), 3.9, None, Round.SHARD)
    elif kind == 'splitter':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-22, 0, 22), 3.2,
               world.clock + 46, Round.CAPSULE)
    elif kind == 'sniper':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (0,), 6.2,
               world.clock + 140, Round.HEAVY)
    elif kind == 'heavy':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-15, 0, 15), 4.1,
               world.clock + 160, Round.HEAVY)
    elif kind == 'spitter':
        dx, dy = unit['mark'][0] - origin[0], unit['mark'][1] - origin[1]
        flight = max(26, abs(dx) / 4.8)
        world.shots.append([*origin, dx / flight, dy / flight - .055 * (flight - 1) / 2, None, Round.CINDER])
    elif kind == 'burrower':
        unit['x'], floor = unit['mark']
        unit['y'] = floor - 20
        unit['erupted'] = world.clock
        world.effect('evac_mortar_impact', (unit['x'], floor - 3), (238, 174, 106))
        return
    world.effect('evac_enemy_shot', origin)
