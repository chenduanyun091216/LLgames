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
    # 22 stage-signature animated enemies (2 per stage, excluding S10 深渊升降站 which uses Contra mechanical traps):
    # Tuned as durable stage-defining elites so they survive casual bursts and reliably showcase their signature attacks.
    # S01 港口货轮 (Industrial Harbor Mecha)
    'harbor_welder': Specialist(10, (58, 56), 'harbor_welder', '电弧焊击', 440, 30, 128),
    'cargo_drone': Specialist(8, (58, 48), 'cargo_drone', '旋翼俯射', 510, 30, 124),
    # S02 钻井平台 (Oil Rig Heavy Mecha)
    'rig_piston': Specialist(13, (62, 60), 'rig_piston', '液压重锤', 370, 28, 118),
    'flare_wasp': Specialist(8, (56, 48), 'flare_wasp', '燃塔火针', 505, 30, 126),
    # S03 海底隧道 (Subsea Robots & Robodog)
    'sub_robodog': Specialist(10, (64, 42), 'sub_robodog', '机器犬扑击', 360, 26, 112),
    'tunnel_bot': Specialist(11, (56, 58), 'tunnel_bot', '脉冲三连射', 520, 31, 130),
    # S04 潮蚀船坞 (Dockyard Rusty Mecha)
    'barnacle_walker': Specialist(14, (62, 54), 'barnacle_walker', '重锚砸击', 460, 32, 132),
    'dock_sawfly': Specialist(9, (58, 46), 'dock_sawfly', '锯翼扫射', 515, 30, 122),
    # S05 极光冰峡 (Arctic Polar Bear & Penguin)
    'polar_bear': Specialist(16, (72, 58), 'polar_bear', '寒冰重爪', 385, 30, 122),
    'ice_penguin': Specialist(9, (52, 48), 'ice_penguin', '冰梭滑冲', 420, 26, 114),
    # S06 熔炉列车 (Volcanic Magma Lizards)
    'magma_lizard': Specialist(14, (68, 46), 'magma_lizard', '熔岩火球', 495, 32, 128),
    'ember_drake': Specialist(11, (64, 52), 'ember_drake', '炽翼吐息', 535, 32, 130),
    # S07 风暴灯塔 (Purple Lightning Jellyfish & Storm Manta)
    'volt_jelly': Specialist(11, (56, 56), 'volt_jelly', '紫电雷爆', 520, 32, 128),
    'storm_manta': Specialist(11, (66, 48), 'storm_manta', '雷鳐疾镖', 545, 30, 124),
    # S08 地热裂谷 (Geothermal Lava Lizards)
    'basalt_gecko': Specialist(15, (68, 48), 'basalt_gecko', '熔柱喷射', 505, 34, 134),
    'cinder_wyvern': Specialist(12, (64, 52), 'cinder_wyvern', '硫磺爆弹', 540, 32, 128),
    # S09 珊瑚神殿 (Ancient Prehistoric Beasts)
    'ancient_raptor': Specialist(14, (66, 54), 'ancient_raptor', '古龙突袭', 380, 26, 114),
    'relic_ptero': Specialist(12, (66, 50), 'relic_ptero', '远古符弹', 555, 31, 126),
    # S11 荧光菌林 (Fantasy Bioluminescent Mushrooms)
    'spore_shroom': Specialist(11, (58, 56), 'spore_shroom', '荧光孢爆', 485, 31, 126),
    'fairy_cap': Specialist(9, (54, 52), 'fairy_cap', '菌灵光针', 530, 30, 122),
    # S12 云端浮岛 (Flying Sky Elf Archers)
    'sky_elf_archer': Specialist(12, (56, 58), 'sky_elf_archer', '天穹光箭', 620, 34, 130),
    'gale_pixie': Specialist(10, (54, 54), 'gale_pixie', '疾风三连箭', 565, 30, 122),
}

SIGNATURE_SPECIALISTS = frozenset((
    'harbor_welder', 'cargo_drone',
    'rig_piston', 'flare_wasp',
    'sub_robodog', 'tunnel_bot',
    'barnacle_walker', 'dock_sawfly',
    'polar_bear', 'ice_penguin',
    'magma_lizard', 'ember_drake',
    'volt_jelly', 'storm_manta',
    'basalt_gecko', 'cinder_wyvern',
    'ancient_raptor', 'relic_ptero',
    'spore_shroom', 'fairy_cap',
    'sky_elf_archer', 'gale_pixie',
))

FLYING_SPECIALISTS = frozenset((
    'skimmer', 'stinger', 'hanger', 'splitter',
    'cargo_drone', 'flare_wasp', 'dock_sawfly', 'ember_drake',
    'volt_jelly', 'storm_manta', 'cinder_wyvern', 'relic_ptero',
    'fairy_cap', 'sky_elf_archer', 'gale_pixie',
))

DASH_SPECIALISTS = frozenset((
    'rusher', 'roller', 'rig_piston', 'sub_robodog',
    'polar_bear', 'ice_penguin', 'ancient_raptor',
))

GROUND_SPECIALISTS = frozenset(SPECIALISTS) - FLYING_SPECIALISTS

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
    elif kind in ('cargo_drone', 'flare_wasp', 'dock_sawfly', 'ember_drake',
                  'storm_manta', 'cinder_wyvern', 'relic_ptero'):
        # Winged aerial hunters swoop in figure-8 / sinusoidal flight lanes
        phase = clock / 58 + unit['id']
        unit['x'] = unit['home_x'] + 74 * math.sin(phase)
        unit['y'] = max(106.0, min(285.0, unit['home_y'] + 32 * math.sin(2 * phase)))
    elif kind in ('volt_jelly', 'fairy_cap', 'sky_elf_archer', 'gale_pixie'):
        # Hovering storm/fantasy/elf flyers pace at mid-high vantage and track player height gently
        phase = clock / 54 + unit['id']
        unit['x'] = unit['home_x'] + 62 * math.sin(phase)
        altitude = max(104.0, min(unit['home_y'] + 54, target.y - 108))
        unit['y'] += max(-1.35, min(1.35, altitude + 18 * math.sin(phase * 1.4) - unit['y']))
    elif kind in ('rig_piston', 'sub_robodog', 'polar_bear', 'ice_penguin', 'ancient_raptor'):
        # Ground chargers: sprint/lunge during dash_until, otherwise stalk along deck
        if clock < unit['dash_until']:
            speed = 6.4 if kind in ('sub_robodog', 'ice_penguin', 'ancient_raptor') else 5.4
            world.move_ground(unit, unit['dx'] * speed)
            return True
        same_level = abs(target.y - unit['y']) < 68
        if same_level and abs(target.x - unit['x']) > 64:
            stride = 1.85 if kind in ('sub_robodog', 'ancient_raptor') else 1.35
            world.move_ground(unit, unit['facing'] * stride)
        else:
            world.move_ground(unit, unit['facing'] * 0.65)
    elif kind in ('harbor_welder', 'tunnel_bot', 'barnacle_walker', 'magma_lizard',
                  'basalt_gecko', 'spore_shroom'):
        # Ground walkers march/hop actively within patrol bounds
        if abs(target.x - unit['x']) > 105:
            stride = 1.15 if kind in ('magma_lizard', 'spore_shroom') else 0.95
            world.move_ground(unit, unit['facing'] * stride)
        else:
            drift = max(-.65, min(.65, unit['home_x'] + 34 * math.sin(clock / 64 + unit['id']) - unit['x']))
            world.move_ground(unit, drift)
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
    elif kind in ('cargo_drone', 'dock_sawfly', 'storm_manta'):
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-11, 0, 11), 4.4, None, Round.SHARD)
    elif kind in ('flare_wasp', 'ember_drake', 'cinder_wyvern'):
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-15, -5, 5, 15), 3.9, None, Round.CINDER)
    elif kind in ('volt_jelly', 'relic_ptero'):
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-22, 0, 22), 3.7,
               world.clock + 52, Round.CAPSULE)
    elif kind in ('fairy_cap', 'gale_pixie'):
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-18, -6, 6, 18), 4.6, None, Round.SHARD)
    elif kind == 'sky_elf_archer':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-8, 0, 8), 6.8,
               world.clock + 135, Round.HEAVY)
    elif kind == 'harbor_welder':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-9, 0, 9), 4.2, None, Round.CINDER)
    elif kind == 'tunnel_bot':
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-12, 0, 12), 4.1,
               world.clock + 60, Round.CAPSULE)
    elif kind in ('barnacle_walker', 'basalt_gecko'):
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), (-12, 0, 12), 4.8,
               world.clock + 140, Round.HEAVY)
    elif kind == 'magma_lizard':
        dx, dy = unit['mark'][0] - origin[0], unit['mark'][1] - origin[1]
        for lead in (0.86, 1.12):
            flight = max(24, abs(dx * lead) / 5.0)
            world.shots.append([*origin, (dx * lead) / flight, dy / flight - .055 * (flight - 1) / 2, None, Round.CINDER])
    elif kind == 'spore_shroom':
        spread(world.shots, (unit['x'], unit['y'] - 10), math.atan2(unit['dy'], unit['dx']),
               (-32, -11, 11, 32), 3.5, world.clock + 58, Round.CAPSULE)
    elif kind in ('rig_piston', 'sub_robodog', 'polar_bear', 'ice_penguin', 'ancient_raptor'):
        unit['dx'] = unit['facing']
        unit['dash_until'] = world.clock + (32 if kind in ('sub_robodog', 'ice_penguin') else 28)
        proj = Round.FROST if kind in ('polar_bear', 'ice_penguin') else (
            Round.SHARD if kind == 'ancient_raptor' else Round.CAPSULE)
        angles = (-12, 0, 12) if kind in ('polar_bear', 'rig_piston', 'ancient_raptor') else (-8, 8)
        spread(world.shots, origin, math.atan2(unit['dy'], unit['dx']), angles, 4.4,
               world.clock + 48, proj)
    world.effect('evac_enemy_shot', origin)
