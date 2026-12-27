"""Authored attack cycles, arena movement and signature mechanics for all 12 evacuation bosses."""
import math

from .hostile_fire import Round, aim_ray, mine, spread


# Equal-tier fast-paced boss HP pool (~25-35s solo fights), tuned around mobility/armor rather than stage index.
BOSSES = (
    ('铁钳船长', 'boss_crab', 125),
    ('熔炉守卫', 'boss_mecha_lizard', 128),
    ('深渊巨鲸', 'boss_ancient_whale', 130),
    ('潮锚章王', 'boss_octopus', 115),
    ('霜脊猎鲨', 'boss_shark', 112),
    ('铸轨牛王', 'boss_niu', 125),
    ('风眼雷龙', 'boss_dragon', 116),
    ('熔甲龙虾', 'boss_lobster', 120),
    ('潮印大蛇', 'boss_orochi', 120),
    ('深渊盾鱼', 'boss_shieldfish', 120),
    ('沧龙潜王', 'boss', 115),
    ('天穹粽皇', 'zongzong', 124),
)

# Phase 2 takes over at 55% HP with faster telegraphs, vertical deck pressure and signature combos.
PHRASES = (
    # S01 铁钳船长: 重甲钳防 + 地面/高台错层压迫
    (('横扫钳浪', '货箱抛砸', '钉弹'), ('双钳夹击', '破浪冲钳', '货箱抛砸')),
    # S02 熔炉守卫: 钻柱 + 扫射 + 熔岩封地 + 过热易伤
    (('追踪钻柱', '热能扫射', '熔渣'), ('熔渣地毯', '连续钻柱', '过载热切')),
    # S03 深渊巨鲸: 双水柱 + 鲸吸落雷 + 巨浪逼上高台
    (('双水柱', '深海鲸吸', '声呐泡'), ('巨浪翻涌', '深海鲸吸', '回流水柱', '溯潮光环')),
    # S04 潮锚章王: 锚链砸落 + 斜向系缆 + 墨雾瞬移奇袭
    (('锚链夹击', '系缆', '潮眼'), ('墨雾奇袭', '锚链追击', '系缆')),
    # S05 霜脊猎鲨: 高速跨屏突袭 + 冰棱雨 + 低/高折返双猎
    (('冰鳍突袭', '冰棱雨', '冰鳍突袭'), ('折返双猎', '冰棱雨', '极寒霜爆')),
    # S06 铸轨牛王: 刮轨重斩(可打断) + 轨道跳雷 + 车顶热切 + 铁牛暴走
    (('刮轨重斩', '轨道跳雷'), ('车顶切割', '铁牛暴走', '轨道跳雷')),
    # S07 风眼雷龙: 高空巡航 + 雷环 + 落雷 + 交叉雷 + 暴风推力
    (('雷环缺口', '落雷', '风眼'), ('暴风双环', '交叉雷', '落雷')),
    # S08 熔甲龙虾: 熔脉迸发 + 炽钳双波 + 赤钳合击 + 火山喷发
    (('熔脉迸发', '双钳浪', '熔渣'), ('赤钳合击', '熔脉迸发', '火山喷发')),
    # S09 潮印大蛇: 祭潮四柱 + 多头潮眼 + 潮印灵珠(可击破反噬) + 交叉光束
    (('祭潮四柱', '潮眼', '潮印灵珠'), ('潮印灵珠', '祭坛光束', '祭潮四柱', '潮汐环')),
    # S10 深渊盾鱼: 正面骨盾 + 断层重撞(绕背输出) + 压舱射线 + 错位双环
    (('断层重撞', '压舱射线', '深压环'), ('双重冲撞', '压舱射线', '错位双环')),
    # S11 沧龙潜王: 荧光孢囊(可射爆反伤) + 沧浪突袭 + 深渊吐息 + 蚀夜潮汐
    (('沧浪突袭', '荧光孢囊', '深渊吐息'), ('双沧突袭', '荧光孢囊', '深渊吐息', '蚀夜潮汐')),
    # S12 天穹粽皇: 粽叶回旋镖(双层往返) + 粽弹连投 + 天降巨粽 + 双粽雷环
    (('粽叶回旋', '粽弹连投', '风眼'), ('粽叶回旋', '天降巨粽', '双雷环', '双重冲撞')),
)

PILLAR_ATTACKS = {
    '追踪钻柱': ('drill', ((0, 0), (-98, 22))),
    '连续钻柱': ('drill', ((0, 0), (-96, 20), (-192, 40))),
    '双水柱': ('geyser', ((-94, 0), (94, 0))),
    '回流水柱': ('geyser', ((-108, 0), (108, 0), (0, 38))),
    '锚链夹击': ('anchor', ((-115, 0), (115, 0), (0, 36))),
    '锚链追击': ('anchor', ((96, 0), (0, 22), (-96, 44), (-192, 66))),
    '熔脉迸发': ('drill', ((0, 0), (-105, 22), (105, 22))),
    '祭潮四柱': ('geyser', ((-152, 0), (152, 0), (-64, 30), (64, 30))),
    '蚀夜潮汐': ('geyser', ((-158, 0), (158, 0), (-72, 28), (72, 28))),
    '天降巨粽': ('anchor', ((-128, 0), (0, 20), (128, 40))),
}

DASH_SWEEPS = {
    '破浪冲钳': 1,
    '冰鳍突袭': 1,
    '折返双猎': 2,
    '铁牛暴走': 1,
    '断层重撞': 1,
    '双重冲撞': 2,
    '沧浪突袭': 1,
    '双沧突袭': 2,
}

# Interruptible heavy windups (S06 牛王): dealing >= 8 dmg while charging cancels the move!
INTERRUPTIBLE_MOVES = {'刮轨重斩', '铁牛暴走'}
BOSS_LIFT = (6, 10, 36, 24, 32, 7, 34, 12, 26, 16, 30, 26)
AERIAL_STAGES = {4, 6, 10, 11}  # Shark, Dragon, Mosasaur, Zongzong patrol higher & wider


def pillar(world, kind, x, target_y, onset, duration):
    floor = world.landing_floor(x, target_y - 3)
    world.zones.append([kind, x, floor, onset, onset + duration])


def _spawn_shockwave(world, x, floor, onset, duration, direction=-1, *, kind='shockwave', speed=6.2):
    world.zones.append([kind, x, floor, onset, onset + duration, direction * speed])


def prepare_boss(world, boss, target):
    clock = world.clock
    stage = world.stage
    phrase = PHRASES[stage][boss['phase'] - 1]
    move = phrase[(boss['attack'] - 1) % len(phrase)]
    boss['move'] = move
    boss['mark'] = (target.x, target.y - 25)
    boss['charge_dmg'] = 0.0
    charged = boss['phase'] == 2
    windup = 36 if charged else 44
    if move in INTERRUPTIBLE_MOVES:
        windup = 48 if not charged else 42
    release = clock + windup
    x, y = boss['x'], boss['y']
    px, feet = target.x, target.y
    side = boss['facing']
    floor = world.landing_floor(px, feet - 3)

    # S02 Mecha Lizard overheat cycle: every 2nd attack exposes glowing core after recovery
    if stage == 1 and boss['attack'] % 2 == 0:
        boss['overheat_until'] = release + 68

    # S01 Crab / S06 Niu / S08 Lobster wave attacks
    if move in ('横扫钳浪', '双钳夹击', '双钳浪', '刮轨重斩'):
        delays = (0, 38) if move in ('双钳夹击', '双钳浪') else (0,)
        for delay in delays:
            _spawn_shockwave(world, x + side * 32, 400, release + delay, 130, side,
                             speed=6.8 if charged else 5.8)
    elif move == '巨浪翻涌':
        # Tall floor wave that sweeps the entire bottom deck -> jump onto the elevated platforms!
        _spawn_shockwave(world, x + side * 36, 400, release, 140, side, kind='wave', speed=6.4)
        pillar(world, 'geyser', px, 316, release + 34, 28)
    elif move == '熔渣地毯':
        # 4 lingering lava pools on the main deck, forcing players onto the elevated decks
        for offset in (-170, -55, 60, 175):
            lx = max(world.exit - 740, min(world.exit - 170, px + offset))
            world.zones.append(['lava', lx, 400, release + 10, release + 132])
    elif move in PILLAR_ATTACKS:
        kind, pattern = PILLAR_ATTACKS[move]
        for offset, delay in pattern:
            pillar(world, kind, px + offset, feet, release + delay, 28)
    elif move in ('热能扫射', '过载热切', '系缆', '车顶切割', '压舱射线', '深渊吐息'):
        if move == '过载热切':
            # Two parallel beams covering upper deck edge and mid-ground, leaving a crouchable gap
            aim_ray(world, boss, (x, 302), (x + side * 690, 302), release, 32, (255, 148, 72), 695)
            aim_ray(world, boss, (x, 356), (x + side * 690, 356), release, 32, (255, 112, 64), 695)
        elif move == '车顶切割':
            # Sweeps across the elevated platforms, followed by a low ground wave
            aim_ray(world, boss, (x, 296), (x + side * 690, 296), release, 32, (255, 156, 76), 695)
            _spawn_shockwave(world, x + side * 32, 400, release + 24, 125, side, speed=6.4)
        elif move == '热能扫射':
            # Dual staggered beams stepping from high deck down to ground deck
            aim_ray(world, boss, (x, 312), (px, 312), release, 24, (255, 168, 78), 695)
            aim_ray(world, boss, (x, 372), (px, 372), release + 20, 26, (255, 118, 64), 695)
        else:
            beam_y = floor - (31 if move in ('压舱射线', '深渊吐息') else 68)
            color = (112, 244, 218) if move == '深渊吐息' else (
                (154, 198, 255) if move == '压舱射线' else (105, 230, 202))
            aim_ray(world, boss, (x, beam_y), (px, beam_y if move != '系缆' else floor - 15),
                    release, 32, color, 695)
    elif move == '赤钳合击':
        # Twin converging lobster claw beams pinching player's X from left and right -> jump up!
        aim_ray(world, boss, (px - 240, 370), (px + 20, 370), release, 26, (255, 108, 78), 260)
        aim_ray(world, boss, (px + 240, 370), (px - 20, 370), release, 26, (255, 108, 78), 260)
    elif move == '祭坛光束':
        for i, end_x in enumerate((px - 92, px + 92)):
            aim_ray(world, boss, (x, y - 64 + i * 16), (end_x, floor),
                    release + 20 * i, 26, (151, 239, 205), 695)
    elif move in ('落雷', '交叉雷'):
        paths = ((-75, -75), (0, 0), (75, 75)) if move == '落雷' else ((-226, 74), (226, -74))
        for i, (sky, deck) in enumerate(paths):
            aim_ray(world, boss, (px + sky, 126), (px + deck, floor),
                    release + i * 16, 23, (199, 163, 255), 548)
    elif move == '墨雾奇袭':
        # S04 Octopus teleports behind/opposite side of player with a clear warning swirl!
        target_side = -1 if px > world.exit - 380 else 1
        dest_x = world.exit - (560 if target_side < 0 else 58)
        boss['blink_target'] = (dest_x, 345)
        world.effect('evac_warning', (dest_x, 345), (192, 118, 255), heavy=True)
    elif move in DASH_SWEEPS:
        # Cross-arena dash path: low sweep, and for 折返双猎 a high-deck reverse sweep!
        dest_x = world.exit - 600 if x > world.exit - 340 else world.exit - 55
        dash_y = 356 if move in ('破浪冲钳', '铁牛暴走', '断层重撞', '双重冲撞') else min(358, max(275, floor - 42))
        boss['dash_path'] = (x, y, dest_x, dash_y)

    recovery = windup + (48 if charged else 62)
    if DASH_SWEEPS.get(move) == 2 or move in ('锚链追击', '回流水柱', '深海鲸吸', '蚀夜潮汐'):
        recovery += 34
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
        spread(world.shots, origin, bearing, (-18, -6, 6, 18) if charged else (-14, 0, 14),
               4.5, clock + 185, Round.HEAVY)
    elif move in ('横扫钳浪', '双钳夹击'):
        # Follow up shockwave with elevated deck pressure shots
        elev_bearing = math.atan2(292 - origin[1], px - origin[0])
        spread(world.shots, origin, elev_bearing, (-10, 0, 10), 4.4, clock + 170, Round.HEAVY)
    elif move == '熔渣':
        angles = (-62, -46, -30, -14) if boss['facing'] > 0 else (-166, -150, -134, -118)
        spread(world.shots, origin, 0, angles, 5.9, clock + 210, Round.CINDER)
    elif move == '火山喷发':
        for angle in (-155, -135, -115, -65, -45, -25):
            spread(world.shots, origin, 0, (angle,), 6.1, clock + 220, Round.CINDER)
    elif move in ('声呐泡', '潮眼', '风眼'):
        angles = (-18, 0, 18) if charged else (-12, 12)
        spread(world.shots, origin, bearing, angles, 3.4, clock + 52, Round.CAPSULE)
        if move == '风眼':
            boss['wind_until'] = clock + 72
            boss['wind_dir'] = boss['facing']
    elif move == '深海鲸吸':
        # Pull player toward whale while dropping breakable sea mines that can counter-blast the whale!
        boss['pull_until'] = clock + 78
        boss['pull_dir'] = 1 if boss['x'] >= px else -1
        for ox in (-160, -40, 80):
            mx = max(world.exit - 680, min(world.exit - 160, px + ox))
            world.shots.append([mx, 148.0, boss['pull_dir'] * 0.5, 1.4, clock + 220, Round.MINE])
    elif move in ('跳雷', '货箱抛砸', '轨道跳雷', '粽弹连投'):
        targets = (px - 105, px, px + 105) if move in ('轨道跳雷', '粽弹连投') else (px - 72, px + 72)
        for tx in targets:
            mine(world, origin, tx)
    elif move == '墨雾奇袭':
        dest = boss.pop('blink_target', None)
        if dest is not None:
            boss['x'], boss['y'] = dest
            boss['facing'] = 1 if px > boss['x'] else -1
            world.effect('evac_boss_phase', dest, (192, 118, 255), heavy=True)
            _spawn_shockwave(world, boss['x'] + boss['facing'] * 30, 400, clock + 8, 120,
                             boss['facing'], speed=6.5)
    elif move == '冰棱雨':
        count = 7 if charged else 6
        for i in range(count):
            world.shots.append([px - (count // 2 - i) * 64 + 32, 146, -1.1, 2.8,
                                clock + 120, Round.FROST])
    elif move == '极寒霜爆':
        spread(world.shots, origin, bearing, range(-48, 49, 16), 4.2, clock + 180, Round.FROST)
        for i in range(5):
            world.shots.append([px - (2 - i) * 76, 146, -0.8, 3.0, clock + 120, Round.FROST])
    elif move in ('雷环缺口', '双雷环', '暴风双环', '潮汐环', '溯潮光环', '深压环', '错位双环'):
        double = move in ('双雷环', '暴风双环', '错位双环')
        rings = ((3.4, -10), (2.3, 14)) if double else ((3.1, 0),)
        for speed, offset in rings:
            spread(world.shots, origin, bearing + math.radians(offset), range(30, 341, 22),
                   speed, clock + 225, Round.HALO)
        if move == '暴风双环':
            boss['wind_until'] = clock + 84
            boss['wind_dir'] = boss['facing']
            spread(world.shots, origin, bearing, (-18, 18), 3.3, clock + 52, Round.CAPSULE)
    elif move == '潮印灵珠':
        # Summon breakable tidal orb that shields Orochi (-25% dmg) and backlashes for 12 dmg when shot!
        active_orbs = sum(1 for s in world.shots if s[5] == Round.ORB)
        if active_orbs < 2:
            ox = max(world.exit - 540, min(world.exit - 210, px + 80))
            world.shots.append([ox, 245.0, -0.6, 0.0, clock + 260, Round.ORB])
        spread(world.shots, origin, bearing, (-16, 16), 3.5, clock + 54, Round.CAPSULE)
    elif move == '荧光孢囊':
        # Spawn 2 floating breakable spore pods; shooting them near Boss blasts Boss for 8 dmg!
        for ox, oy in ((-120, 295.0), (-250, 345.0)):
            sx = max(world.exit - 650, min(world.exit - 170, boss['x'] + ox))
            world.shots.append([sx, oy, -0.4, 0.0, clock + 185, Round.SPORE])
    elif move == '蚀夜潮汐':
        spread(world.shots, origin, bearing, range(30, 341, 24), 2.9, clock + 210, Round.HALO)
    elif move == '粽叶回旋':
        # Two boomerang blades: sweep lower deck left, then curve up and return across elevated deck!
        for i, delay_vx in enumerate((-6.2, -5.0)):
            world.shots.append([origin[0], 376.0 - i * 18, delay_vx, 0.0,
                                clock + 72 + i * 14, Round.BOOMERANG])
    elif move == '天降巨粽':
        boss['wind_until'] = clock + 60
        boss['wind_dir'] = -1
    elif move in DASH_SWEEPS:
        boss.update(dash_at=clock, dash_sweeps=DASH_SWEEPS[move], dash_move=move)
        # S10 Shieldfish drops bone shield during/after charge -> reward dodging behind it!
        if world.stage == 9:
            boss['shield_broken_until'] = max(boss.get('shield_broken_until', 0), clock + 100)
        # S01 Crab exposes back after lunge
        if world.stage == 0:
            boss['vulnerable_until'] = max(boss.get('vulnerable_until', 0), clock + 105)
    world.effect('evac_enemy_shot', origin)


def move_boss(world, boss):
    clock = world.clock
    start = boss.get('dash_at')
    if start is not None:
        sweeps = boss['dash_sweeps']
        dash_move = boss.get('dash_move', '')
        duration = 76 if sweeps == 2 else 54
        age = clock - start
        if age <= duration:
            x, y, end_x, end_y = boss['dash_path']
            phase = age / duration
            if dash_move == '折返双猎':
                # First half: low floor sweep left; second half: high platform sweep back right!
                if phase < 0.5:
                    t = phase * 2.0
                    boss['x'] = x + (end_x - x) * t
                    boss['y'] = 360.0
                else:
                    t = (phase - 0.5) * 2.0
                    boss['x'] = end_x + (x - end_x) * t
                    boss['y'] = 282.0
            else:
                t = math.sin(sweeps * math.pi * phase) ** 2
                boss['x'] = x + (end_x - x) * t
                boss['y'] = y + (end_y - y) * t - 22 * math.sin(phase * 2 * math.pi)
            # S11 Mosasaur drops a spore mid-dash; S06 Niu drops cinders on impact
            if world.stage == 10 and age == duration // 2:
                world.shots.append([boss['x'], boss['y'], 0.0, 0.0, clock + 185, Round.SPORE])
            return
        # On dash completion, S06 Niu scatters slag, S10 Shieldfish emits a landing shockwave
        if dash_move == '铁牛暴走':
            spread(world.shots, (boss['x'], boss['y']), 0, (-145, -90, -35), 5.2, clock + 180, Round.CINDER)
        elif dash_move in ('断层重撞', '双重冲撞'):
            _spawn_shockwave(world, boss['x'], 400, clock + 2, 115, boss['facing'], speed=6.2)
        del boss['dash_at']
        del boss['dash_sweeps']
        boss.pop('dash_move', None)

    stage = world.stage
    lift = BOSS_LIFT[stage]
    phase2 = boss['phase'] == 2
    if stage in AERIAL_STAGES:
        # Aerial bosses patrol smoothly across mid-right arena heights
        patrol_amp = 155 if phase2 else 95
        center_x = world.exit - (230 if phase2 else 145)
        home_x = center_x + patrol_amp * math.sin(clock / 68)
        base_y = 258 if stage in (6, 11) else 296
        home_y = base_y + lift * math.sin(clock / 41)
        speed_x, speed_y = 2.6, 2.1
    elif stage == 3:
        # S04 Octopus holds whichever side it blinked to
        on_left = boss['x'] < world.exit - 340
        home_x = world.exit - (550 if on_left else 58)
        home_y = 342 + lift * math.sin(clock / 46)
        speed_x, speed_y = 2.2, 1.8
    elif stage in (0, 5, 7):
        # S01 Crab, S06 Niu, S08 Lobster step forward aggressively to pressure the main deck
        pressure = phase2 and boss['attack'] % 2
        home_x = world.exit - (165 if pressure else 62)
        home_y = 352 + lift * math.sin(clock / 44)
        speed_x, speed_y = 2.2, 1.6
    else:
        pressure = phase2 and boss['attack'] % 2
        home_x = world.exit - (110 if pressure else 42)
        home_y = 345 + lift * math.sin(clock / 47)
        speed_x, speed_y = 2.0, 1.7
    boss['x'] += max(-speed_x, min(speed_x, home_x - boss['x']))
    boss['y'] += max(-speed_y, min(speed_y, home_y - boss['y']))


def apply_boss_forces(world, alive):
    """Apply active boss arena environmental forces (S03 whale suction, S07/S12 wind push)."""
    boss = world.boss
    if boss['hp'] <= 0 or not boss.get('engaged'):
        return
    clock = world.clock
    if clock < boss.get('pull_until', 0):
        pull = boss.get('pull_dir', 1) * 1.55
        for actor in alive:
            if actor.dodge_ticks <= 0:
                actor.x = max(14.0, min(actor.EXIT - 135.0, actor.x + pull))
    if clock < boss.get('wind_until', 0):
        wind = boss.get('wind_dir', -1) * 1.35
        for actor in alive:
            if actor.dodge_ticks <= 0:
                actor.x = max(14.0, min(actor.EXIT - 135.0, actor.x + wind))


def summon_boss_escorts(world, boss):
    """S12 天穹粽皇 summons 2 flying escorts at 75% and 40% HP that drop pickups on defeat."""
    if world.stage != 11 or boss['hp'] <= 0:
        return
    ratio = boss['hp'] / max(1, boss['max_hp'])
    called = boss.setdefault('escorts_called', 0)
    if (called == 0 and ratio <= 0.75) or (called == 1 and ratio <= 0.40):
        boss['escorts_called'] = called + 1
        for offset in (-260, -130):
            ex = max(world.exit - 640, min(world.exit - 180, boss['x'] + offset))
            escort = world.spawn('stinger', ex, floor=316, reinforcement=True)
            escort['hp'] = escort['max_hp'] = 5
            escort['boss_escort'] = True
        world.effect('evac_wave', (boss['x'], boss['y'] - 30), (255, 224, 118), heavy=True)
