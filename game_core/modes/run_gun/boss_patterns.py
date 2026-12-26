"""Authored attack cycles for the evacuation arenas."""
import math

from .hostile_fire import Round, aim_ray, mine, spread


BOSSES = (
    ('铁钳船长', 'boss_crab', 24),
    ('熔炉守卫', 'boss_mecha_lizard', 32),
    ('深渊巨鲸', 'boss_ancient_whale', 40),
    ('潮锚章王', 'boss_octopus', 48),
    ('霜脊猎鲨', 'boss_shark', 52),
    ('铸轨牛王', 'boss_niu', 58),
    ('风眼雷龙', 'boss_dragon', 64),
    ('熔甲龙虾', 'boss_lobster', 70),
    ('潮印大蛇', 'boss_orochi', 76),
    ('深渊盾鱼', 'boss_shieldfish', 84),
    ('沧龙潜王', 'boss', 90),
    ('天穹粽皇', 'zongzong', 96),
)

# The second phrase takes over at half health. Each attack declares the tell up
# front; even consecutive attacks in a phrase leave a recovery for counterfire.
PHRASES = (
    (('钳浪', '钉弹'), ('双钳浪', '跳雷', '钉弹')),
    (('钻柱', '熔渣'), ('连续钻柱', '熔渣', '热切割')),
    (('双水柱', '声呐泡'), ('回流水柱', '声呐泡', '潮汐环')),
    (('锚链夹击', '潮眼'), ('锚链追击', '系缆', '潮眼')),
    (('冰鳍突袭', '冰棱雨'), ('冰鳍突袭', '冰棱雨', '裂冰双袭')),
    (('轨道跳雷', '刮轨'), ('轨道跳雷', '车顶切割', '刮轨')),
    (('雷环缺口', '落雷', '风眼'), ('双雷环', '交叉雷', '风眼', '落雷')),
    (('熔脉迸发', '熔渣'), ('熔脉迸发', '热切割', '熔渣', '双钳浪')),
    (('祭潮四柱', '潮眼'), ('祭潮四柱', '潮汐环', '祭坛光束')),
    (('断层冲撞', '压舱射线', '深压环'), ('双重冲撞', '压舱射线', '错位双环', '回流水柱')),
    (('沧浪突袭', '声呐泡', '锚链夹击'), ('双沧突袭', '潮汐环', '深渊吐息', '祭潮四柱')),
    (('粽弹连投', '风眼', '双钳浪'), ('双雷环', '粽弹连投', '交叉雷', '双重冲撞')),
)

PILLAR_ATTACKS = {
    '钻柱': ('drill', ((0, 0),)),
    '连续钻柱': ('drill', ((0, 0), (-92, 23), (-184, 46))),
    '双水柱': ('geyser', ((-88, 0), (88, 0))),
    '回流水柱': ('geyser', ((-92, 0), (92, 0), (0, 48))),
    '锚链夹击': ('anchor', ((-115, 0), (115, 0), (0, 42))),
    '锚链追击': ('anchor', ((99, 0), (0, 28), (-99, 56), (-198, 84))),
    '熔脉迸发': ('drill', ((0, 0), (-110, 28), (110, 28))),
    '祭潮四柱': ('geyser', ((-148, 0), (148, 0), (-65, 34), (65, 34))),
}
DASH_SWEEPS = {'冰鳍突袭': 1, '裂冰双袭': 2, '断层冲撞': 1, '双重冲撞': 2, '沧浪突袭': 1, '双沧突袭': 2}
BOSS_LIFT = (6, 12, 43, 23, 28, 7, 38, 10, 26, 18, 30, 24)


def pillar(world, kind, x, target_y, onset, duration):
    floor = world.landing_floor(x, target_y - 3)
    world.zones.append([kind, x, floor, onset, onset + duration])


def prepare_boss(world, boss, target):
    clock = world.clock
    phrase = PHRASES[world.stage][boss['phase'] - 1]
    move = phrase[(boss['attack'] - 1) % len(phrase)]
    boss['move'] = move
    boss['mark'] = (target.x, target.y - 25)
    charged = boss['phase'] == 2
    windup = 45 if charged else 55
    release = clock + windup
    x, y = boss['x'], boss['y']
    px, feet = target.x, target.y
    side = boss['facing']
    floor = world.landing_floor(px, feet - 3)
    if move in ('钳浪', '双钳浪', '刮轨'):
        for delay in ((0, 56) if move == '双钳浪' else (0,)):
            # The wave starts on the player's deck, not below its collision plane.
            world.zones.append(['shockwave', x - 35, floor, release + delay, release + delay + 152])
    elif move in PILLAR_ATTACKS:
        kind, pattern = PILLAR_ATTACKS[move]
        for offset, delay in pattern:
            pillar(world, kind, px + offset, feet, release + delay, 29)
    elif move in ('热切割', '系缆', '车顶切割', '压舱射线', '深渊吐息'):
        beam_y = floor - (31 if move in ('热切割', '压舱射线', '深渊吐息') else 68)
        color = (112, 244, 218) if move == '深渊吐息' else (
            (154, 198, 255) if move == '压舱射线' else (
                (105, 230, 202) if move == '系缆' else (255, 152, 77)))
        aim_ray(world, boss, (x, beam_y), (px, beam_y if move != '系缆' else floor - 15),
                release, 34, color, 695)
    elif move in DASH_SWEEPS:
        boss['dash_path'] = (x, y, max(world.exit - 530, min(world.exit - 155, px - 37)), floor - 42)
    elif move == '祭坛光束':
        for i, end_x in enumerate((px - 88, px + 88)):
            aim_ray(world, boss, (x, y - 64 + i * 16), (end_x, floor),
                    release + 22 * i, 25, (151, 239, 205), 695)
    elif move in ('落雷', '交叉雷'):
        paths = ((0, 0),) if move == '落雷' else ((-226, 74), (226, -74))
        for i, (sky, deck) in enumerate(paths):
            aim_ray(world, boss, (px + sky, 126), (px + deck, floor),
                    release + i * 17, 23, (199, 163, 255), 548)

    recovery = windup + (62 if charged else 83)
    if DASH_SWEEPS.get(move) == 2 or move in ('锚链追击', '回流水柱'):
        recovery += 50
    world.effect('evac_warning', (x + side * 27, y - 20), (241, 171, 106))
    return recovery, windup


def fire_boss(world, boss):
    move = boss['move']
    charged = boss['phase'] == 2
    clock = world.clock
    bearing = math.atan2(boss['dy'], boss['dx'])
    origin = (boss['x'] + boss['facing'] * 34, boss['y'] - 4)
    px, _ = boss['mark']
    if move == '钉弹':
        spread(world.shots, origin, bearing, (-15, 0, 15), 4.2, clock + 185, Round.HEAVY)
    elif move == '熔渣':
        angles = (-60, -45, -30, -15) if boss['facing'] > 0 else (-165, -150, -135, -120)
        spread(world.shots, origin, 0, angles, 5.9, clock + 210, Round.CINDER)
    elif move in ('声呐泡', '潮眼', '风眼'):
        angles = (-16, 16) if charged else (0,)
        spread(world.shots, origin, bearing, angles, 3.35, clock + 48, Round.CAPSULE)
    elif move in ('跳雷', '轨道跳雷', '粽弹连投'):
        targets = (px - 86, px + 86) if move in ('轨道跳雷', '粽弹连投') else (px,)
        for tx in targets:
            mine(world, origin, tx)
    elif move == '冰棱雨':
        count = 7 if charged else 5
        for i in range(count):
            # Spawn over the marked span. The shearing motion leaves lanes between shards.
            world.shots.append([px - (count // 2 - i) * 66 + 38, 152, -1.1, 2.7,
                                clock + 117, Round.FROST])
    elif move in ('雷环缺口', '双雷环', '潮汐环', '深压环', '错位双环'):
        # Leave a two-spoke opening near the player's bearing; on the second ring it shifts one spoke.
        rings = ((3.3, -10), (2.2, 14)) if move in ('双雷环', '错位双环') else ((3., 0),)
        for speed, offset in rings:
            spread(world.shots, origin, bearing + math.radians(offset), range(30, 341, 22),
                   speed, clock + 225, Round.HALO)
    elif move in DASH_SWEEPS:
        boss.update(dash_at=clock, dash_sweeps=DASH_SWEEPS[move])
    world.effect('evac_enemy_shot', origin)


def move_boss(world, boss):
    start = boss.get('dash_at')
    if start is not None:
        sweeps = boss['dash_sweeps']
        duration = 83 if sweeps == 2 else 62
        age = world.clock - start
        if age <= duration:
            x, y, end_x, end_y = boss['dash_path']
            phase = age / duration
            t = math.sin(sweeps * math.pi * phase) ** 2
            boss['x'] = x + (end_x - x) * t
            boss['y'] = y + (end_y - y) * t - 22 * math.sin(phase * 2 * math.pi)
            return
        del boss['dash_at']
        del boss['dash_sweeps']
    lift = BOSS_LIFT[world.stage]
    pressure = boss['phase'] == 2 and boss['attack'] % 2
    home_x = world.exit - (83 if pressure else 29)
    home_y = 355 + lift * math.sin(world.clock / 47)
    boss['x'] += max(-1.8, min(1.8, home_x - boss['x']))
    boss['y'] += max(-1.6, min(1.6, home_y - boss['y']))
