"""Authored attack cycles, Contra-style arena topologies and signature mechanics for all 12 evacuation bosses."""
import math

from .hostile_fire import Round, aim_ray, mine, spread


# Smooth base boss HP (~98-104) tuned around mobility/armor; stage_hp_ramp drives gradual 1-12 scaling.
BOSSES = (
    ('铁钳船长', 'boss_crab', 100),
    ('熔炉守卫', 'boss_mecha_lizard', 102),
    ('深渊巨鲸', 'boss_ancient_whale', 103),
    ('潮锚章王', 'boss_octopus', 99),
    ('霜脊猎鲨', 'boss_shark', 98),
    ('铸轨牛王', 'boss_niu', 103),
    ('风眼雷龙', 'boss_dragon', 99),
    ('熔甲龙虾', 'boss_lobster', 101),
    ('潮印大蛇', 'boss_orochi', 101),
    ('深渊盾鱼', 'boss_shieldfish', 102),
    ('沧龙潜王', 'boss', 100),
    ('天穹粽皇', 'zongzong', 104),
)

# 5 distinct Contra-inspired boss arena topologies:
# - 'right_fortress': right-edge juggernaut / elevating wall (S01 Crab, S02 Lizard, S08 Lobster)
# - 'ceiling': top-mounted / high-sky boss; full ground width unlocked (S04 Octopus, S07 Dragon, S12 Zongzong)
# - 'bottom_submerge': lurks beneath waterline / mist & breaches upward (S03 Whale, S11 Mosasaur)
# - 'dual_roam': high-speed edge-to-edge striker across full locked arena (S05 Shark, S06 Niu)
# - 'center_bg': coiled in center-top shrine background; players run freely underneath (S09 Orochi)
# - 'mid_roam': mid-arena armored rammer encouraging jump-over / back-flank (S10 Shieldfish)
BOSS_ARENA_MODES = (
    'right_fortress',   # S01 铁钳船长
    'right_fortress',   # S02 熔炉守卫
    'bottom_submerge',  # S03 深渊巨鲸
    'ceiling',          # S04 潮锚章王
    'dual_roam',        # S05 霜脊猎鲨
    'dual_roam',        # S06 铸轨牛王
    'ceiling',          # S07 风眼雷龙
    'right_fortress',   # S08 熔甲龙虾
    'center_bg',        # S09 潮印大蛇
    'mid_roam',         # S10 深渊盾鱼
    'bottom_submerge',  # S11 沧龙潜王
    'ceiling',          # S12 天穹粽皇
)

BOSS_MODE_LABELS = {
    'right_fortress': '右侧要塞',
    'ceiling': '顶部压制',
    'bottom_submerge': '底层潜袭',
    'dual_roam': '双侧穿屏',
    'center_bg': '中央神坛',
    'mid_roam': '中场突防',
}


def boss_arena_camera(length, width=960):
    """Fixed camera X once the boss fight locks the screen."""
    return float(max(0.0, length - width))


def boss_arena_bounds(stage, length, exit_x, width=960):
    """Return (left_x, right_x) walkable bounds inside the locked boss arena."""
    left_x = boss_arena_camera(length, width) + 22.0
    mode = BOSS_ARENA_MODES[stage]
    right_x = float(exit_x - 135) if mode == 'right_fortress' else float(length - 28)
    return left_x, right_x


def boss_arena_locked(world):
    """True while the boss is alive and engaged — screen & left boundary are locked."""
    boss = world.boss
    return boss['hp'] > 0 and bool(boss.get('engaged'))


def boss_spawn_pos(stage, exit_x):
    """Initial Contra-style resting coordinates for each boss."""
    mode = BOSS_ARENA_MODES[stage]
    if mode == 'ceiling':
        base_y = 142.0 if stage == 6 else (156.0 if stage == 11 else 138.0)
        return float(exit_x - 410), base_y
    if mode == 'bottom_submerge':
        return float(exit_x - 360), (454.0 if stage == 2 else 442.0)
    if mode == 'center_bg':
        return float(exit_x - 420), 186.0
    if mode == 'dual_roam':
        return float(exit_x - 68), (296.0 if stage == 4 else 350.0)
    if mode == 'mid_roam':
        return float(exit_x - 175), 346.0
    return float(exit_x - 36), 346.0


def boss_contact_enabled(stage, boss):
    """Background shrine bosses and deeply submerged bosses do not deal unfair passive body contact."""
    mode = BOSS_ARENA_MODES[stage]
    if mode == 'center_bg':
        return False
    if mode == 'bottom_submerge' and boss.get('dash_at') is None and boss['y'] > 414:
        return False
    return True


# Phase 2 takes over at 55% HP with faster telegraphs, vertical deck pressure and signature combos.
PHRASES = (
    # S01 铁钳船长 (右侧要塞): 重甲钳防 + 步步推进 + 高台/绕背破防
    (('横扫钳浪', '货箱抛砸', '钉弹'), ('双钳夹击', '破浪冲钳', '货箱抛砸')),
    # S02 熔炉守卫 (右侧升降要塞): 升降激光 + 钻柱 + 熔岩封地 + 过热核心1.5x易伤
    (('追踪钻柱', '热能扫射', '熔渣'), ('熔渣地毯', '连续钻柱', '过载热切')),
    # S03 深渊巨鲸 (水底潜伏): 底部游弋 + 破水跃击 + 巨浪逼上高台 + 鲸吸反伤雷
    (('巨浪翻涌', '深海鲸吸', '双水柱'), ('破水跃击', '深海鲸吸', '回流水柱', '溯潮光环')),
    # S04 潮锚章王 (顶部倒挂): 顶棚滑行 + 垂直铁锚 + 向下扇形墨弹 + 顶棚瞬移奇袭
    (('锚链夹击', '墨潮散射', '系缆'), ('墨雾奇袭', '锚链追击', '垂吊扫荡')),
    # S05 霜脊猎鲨 (双侧穿屏): 左右高速跨屏突袭 + 顶空冰棱雨 + Z字低高折返双猎
    (('冰鳍突袭', '冰棱雨', '冰鳍突袭'), ('折返双猎', '冰棱雨', '极寒霜爆')),
    # S06 铸轨牛王 (双侧轨道): 刮轨重斩(可打断) + 轨道跳雷 + 车顶热切 + 全屏铁牛暴走
    (('刮轨重斩', '轨道跳雷', '铁牛暴走'), ('车顶切割', '铁牛暴走', '轨道跳雷')),
    # S07 风眼雷龙 (顶部高空): 高空巡航 + 落雷 + 雷环 + 交叉雷 + 二阶段俯冲掠台
    (('落雷', '雷环缺口', '风眼'), ('雷龙俯冲', '交叉雷', '暴风双环')),
    # S08 熔甲龙虾 (右侧岩壁): 跃起砸地熔脉 + 炽钳双波 + 赤钳激光夹击 + 火山熔渣雨
    (('熔脉迸发', '双钳浪', '火山喷发'), ('赤钳合击', '熔脉迸发', '火山喷发')),
    # S09 潮印大蛇 (中央背景神坛): 居中悬浮(脚下可穿行) + 祭潮四柱 + 潮印灵珠(反噬) + 双向祭坛光束
    (('祭潮四柱', '潮印灵珠', '祭坛光束'), ('潮印灵珠', '祭坛光束', '祭潮四柱', '潮汐环')),
    # S10 深渊盾鱼 (中场游猎): 正面骨盾 + 断层重撞(绕背输出) + 压舱射线 + 错位双环
    (('断层重撞', '压舱射线', '深压环'), ('双重冲撞', '压舱射线', '错位双环')),
    # S11 沧龙潜王 (底层孢雾潜袭): 底部潜行 + 斜向破雾扑咬 + 荧光孢囊(射爆反伤) + 深渊吐息
    (('沧浪突袭', '荧光孢囊', '深渊吐息'), ('双沧突袭', '荧光孢囊', '深渊吐息', '蚀夜潮汐')),
    # S12 天穹粽皇 (顶部空天霸主): 顶空巡航 + 天降巨粽 + 双层回旋镖 + 召唤护卫 + 天穹俯冲
    (('天降巨粽', '粽叶回旋', '粽弹连投'), ('粽叶回旋', '天降巨粽', '双雷环', '天穹俯冲')),
)

PILLAR_ATTACKS = {
    '追踪钻柱': ('drill', ((0, 0), (-98, 22))),
    '连续钻柱': ('drill', ((0, 0), (-96, 20), (-192, 40))),
    '双水柱': ('geyser', ((-110, 0), (110, 0))),
    '回流水柱': ('geyser', ((-124, 0), (124, 0), (0, 34))),
    '锚链夹击': ('anchor', ((-125, 0), (125, 0), (0, 32))),
    '锚链追击': ('anchor', ((108, 0), (0, 20), (-108, 40), (-216, 60))),
    '熔脉迸发': ('drill', ((0, 0), (-110, 22), (110, 22))),
    '祭潮四柱': ('geyser', ((-175, 0), (175, 0), (-72, 28), (72, 28))),
    '蚀夜潮汐': ('geyser', ((-168, 0), (168, 0), (-74, 28), (74, 28))),
    '天降巨粽': ('anchor', ((-145, 0), (0, 18), (145, 36))),
}

DASH_SWEEPS = {
    '破浪冲钳': 1,
    '破水跃击': 1,
    '冰鳍突袭': 1,
    '折返双猎': 2,
    '铁牛暴走': 1,
    '雷龙俯冲': 1,
    '断层重撞': 1,
    '双重冲撞': 2,
    '沧浪突袭': 1,
    '双沧突袭': 2,
    '天穹俯冲': 1,
}

# Interruptible heavy windups (S06 牛王): dealing >= 8 dmg while charging cancels the move!
INTERRUPTIBLE_MOVES = {'刮轨重斩', '铁牛暴走'}
BOSS_LIFT = (6, 12, 18, 12, 24, 7, 14, 14, 16, 14, 16, 14)


def pillar(world, kind, x, target_y, onset, duration):
    left_x, right_x = boss_arena_bounds(world.stage, world.exit + 110, world.exit)
    clamped_x = max(left_x + 24, min(right_x - 24, x))
    floor = world.landing_floor(clamped_x, target_y - 3)
    world.zones.append([kind, clamped_x, floor, onset, onset + duration])


def _spawn_shockwave(world, x, floor, onset, duration, direction=-1, *, kind='shockwave', speed=6.2):
    world.zones.append([kind, x, floor, onset, onset + duration, direction * speed])


def prepare_boss(world, boss, target):
    clock = world.clock
    stage = world.stage
    mode = BOSS_ARENA_MODES[stage]
    phrase = PHRASES[stage][boss['phase'] - 1]
    move = phrase[(boss['attack'] - 1) % len(phrase)]
    boss['move'] = move
    boss['mark'] = (target.x, target.y - 25)
    boss['charge_dmg'] = 0.0
    charged = boss['phase'] == 2
    windup = 40 if charged else 48
    if move in INTERRUPTIBLE_MOVES:
        windup = 52 if not charged else 46
    release = clock + windup
    x, y = boss['x'], boss['y']
    px, feet = target.x, target.y
    side = boss['facing']
    floor = world.landing_floor(px, feet - 3)
    arena_left, arena_right = boss_arena_bounds(stage, world.exit + 110, world.exit)

    # S02 Mecha Lizard overheat cycle: every 2nd attack exposes glowing core after recovery (1.5x dmg!)
    if stage == 1 and boss['attack'] % 2 == 0:
        boss['overheat_until'] = release + 78
        world.effect('evac_wave', (x, y - 16), (255, 206, 92))

    # S01 Crab / S06 Niu / S08 Lobster wave attacks
    if move in ('横扫钳浪', '双钳夹击', '双钳浪', '刮轨重斩'):
        delays = (0, 38) if move in ('双钳夹击', '双钳浪') else (0,)
        for delay in delays:
            _spawn_shockwave(world, x + side * 32, 400, release + delay, 130, side,
                             speed=5.8 if charged else 5.0)
    elif move == '巨浪翻涌':
        # S03 Whale breaches at edge and sends a towering floor wave across the bottom deck -> jump onto platforms!
        wave_dir = 1 if x < px else -1
        _spawn_shockwave(world, x + wave_dir * 36, 400, release, 150, wave_dir, kind='wave', speed=5.5)
        pillar(world, 'geyser', px, 316, release + 32, 26)
    elif move == '熔渣地毯':
        # 4 lingering lava pools on the main deck, forcing players onto the elevated decks
        for offset in (-170, -55, 60, 175):
            lx = max(arena_left + 40, min(arena_right - 40, px + offset))
            world.zones.append(['lava', lx, 400, release + 10, release + 132])
    elif move in PILLAR_ATTACKS:
        kind, pattern = PILLAR_ATTACKS[move]
        for offset, delay in pattern:
            pillar(world, kind, px + offset, feet, release + delay, 28)
    elif move in ('热能扫射', '过载热切', '系缆', '垂吊扫荡', '车顶切割', '压舱射线', '深渊吐息'):
        if move == '过载热切':
            # Two parallel beams covering upper deck edge and mid-ground, leaving a crouchable gap
            aim_ray(world, boss, (x, 302), (x + side * 760, 302), release, 32, (255, 148, 72), 765)
            aim_ray(world, boss, (x, 356), (x + side * 760, 356), release, 32, (255, 112, 64), 765)
        elif move == '车顶切割':
            # Sweeps across the elevated platforms, followed by a low ground wave
            aim_ray(world, boss, (x, 296), (x + side * 760, 296), release, 30, (255, 156, 76), 765)
            _spawn_shockwave(world, x + side * 32, 400, release + 28, 125, side, speed=5.5)
        elif move == '热能扫射':
            # Dual staggered beams stepping from high deck down to ground deck
            aim_ray(world, boss, (x, 312), (px, 312), release, 24, (255, 168, 78), 765)
            aim_ray(world, boss, (x, 372), (px, 372), release + 20, 26, (255, 118, 64), 765)
        elif move == '垂吊扫荡':
            # S04 Ceiling Octopus sweeps two converging diagonal tentacle beams from the ceiling!
            aim_ray(world, boss, (x - 48, y + 26), (px - 110, 400), release, 26, (186, 128, 255), 520)
            aim_ray(world, boss, (x + 48, y + 26), (px + 110, 400), release + 14, 26, (124, 232, 212), 520)
        elif move == '系缆':
            # Ceiling cable beam aimed diagonally toward player's deck
            aim_ray(world, boss, (x, y + 24), (px, floor - 14), release, 30, (105, 230, 202), 620)
        else:
            beam_y = floor - (31 if move in ('压舱射线', '深渊吐息') else 68)
            color = (112, 244, 218) if move == '深渊吐息' else (154, 198, 255)
            aim_ray(world, boss, (x, beam_y), (px, beam_y), release, 32, color, 740)
    elif move == '赤钳合击':
        # Twin converging lobster claw beams pinching player's X from left and right -> jump up!
        pinch_x = max(arena_left + 120, min(arena_right - 120, px))
        aim_ray(world, boss, (pinch_x - 220, 370), (pinch_x + 20, 370), release, 26, (255, 108, 78), 240)
        aim_ray(world, boss, (pinch_x + 220, 370), (pinch_x - 20, 370), release, 26, (255, 108, 78), 240)
        pillar(world, 'drill', pinch_x, floor, release + 24, 24)
    elif move == '祭坛光束':
        # S09 Center-background Orochi sweeps twin outward shrine beams to left & right of player!
        for i, end_x in enumerate((px - 105, px + 105)):
            aim_ray(world, boss, (x + (-36 if i == 0 else 36), y + 22), (end_x, floor),
                    release + 18 * i, 26, (151, 239, 205), 620)
    elif move in ('落雷', '交叉雷'):
        paths = ((-82, -82), (0, 0), (82, 82)) if move == '落雷' else ((-226, 74), (226, -74))
        for i, (sky, deck) in enumerate(paths):
            aim_ray(world, boss, (px + sky, 126), (px + deck, floor),
                    release + i * 16, 23, (199, 163, 255), 548)
    elif move == '墨雾奇袭':
        # S04 Ceiling Octopus blinks to the opposite side of the ceiling with a clear warning swirl!
        center = (arena_left + arena_right) * 0.5
        dest_x = arena_left + 145 if x > center else arena_right - 145
        boss['blink_target'] = (dest_x, 142.0)
        world.effect('evac_warning', (dest_x, 142.0), (192, 118, 255), heavy=True)
    elif move in DASH_SWEEPS:
        center = (arena_left + arena_right) * 0.5
        if move == '破水跃击':
            # S03 Whale breaches from underneath near player X, arching high then splashing down!
            start_x = max(arena_left + 90, min(arena_right - 90, px - 140 if px > center else px + 140))
            end_x = max(arena_left + 90, min(arena_right - 90, px + 150 if px > center else px - 150))
            boss['dash_path'] = (start_x, 454.0, end_x, 224.0)
            world.effect('evac_warning', (start_x, 396.0), (116, 236, 255), heavy=True)
            world.rays.append([start_x, 404.0, end_x, 250.0, release, release, boss['id'], (116, 236, 255)])
        elif move in ('雷龙俯冲', '天穹俯冲'):
            # Ceiling bosses swoop down across the elevated platforms and climb back up to the sky!
            end_x = arena_left + 85 if x > center else arena_right - 85
            boss['dash_path'] = (x, y, end_x, 294.0)
            tint = (199, 163, 255) if move == '雷龙俯冲' else (255, 214, 102)
            world.rays.append([x, y + 18, end_x, 294.0, release, release, boss['id'], tint])
        elif move in ('沧浪突袭', '双沧突袭'):
            # S11 Mosasaur lunges diagonally upward from the lower spore mist through the player's zone!
            end_x = arena_left + 85 if x > center else arena_right - 85
            boss['dash_path'] = (x, 438.0, end_x, 268.0)
            world.rays.append([x, 412.0, end_x, 268.0, release, release, boss['id'], (132, 248, 206)])
        else:
            # Cross-arena dash path: low sweep, and for 折返双猎 a high-deck reverse sweep!
            end_x = arena_left + 72 if x > center else arena_right - 72
            dash_y = 356.0 if move in ('破浪冲钳', '铁牛暴走', '断层重撞', '双重冲撞') else min(358.0, max(275.0, floor - 42))
            boss['dash_path'] = (x, y, end_x, dash_y)
            # Non-damaging telegraph sightline (duration=0) shows the exact sweep lane before dash starts.
            world.rays.append([x, dash_y, end_x, dash_y, release, release, boss['id'], (255, 162, 92)])
            if move == '折返双猎':
                world.rays.append([end_x, 282.0, x, 282.0, release, release, boss['id'], (142, 217, 255)])

    recovery = windup + (58 if charged else 72)
    if DASH_SWEEPS.get(move) == 2 or move in ('锚链追击', '回流水柱', '深海鲸吸', '蚀夜潮汐', '破水跃击'):
        recovery += 30
    warn_pos = (x, y + 36) if mode == 'ceiling' else (x + side * 27, y - 20)
    world.effect('evac_warning', warn_pos, (241, 171, 106))
    return recovery, windup


def fire_boss(world, boss):
    move = boss['move']
    charged = boss['phase'] == 2
    clock = world.clock
    stage = world.stage
    mode = BOSS_ARENA_MODES[stage]
    bearing = math.atan2(boss['dy'], boss['dx'])
    if mode == 'ceiling':
        origin = (boss['x'], boss['y'] + 32)
    elif mode == 'center_bg':
        origin = (boss['x'], boss['y'] + 22)
    else:
        origin = (boss['x'] + boss['facing'] * 34, boss['y'] - 4)
    px, _ = boss['mark']
    arena_left, arena_right = boss_arena_bounds(stage, world.exit + 110, world.exit)

    if move == '钉弹':
        spread(world.shots, origin, bearing, (-22, -11, 0, 11, 22) if charged else (-14, 0, 14),
               4.6, clock + 185, Round.HEAVY)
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
    elif move == '墨潮散射':
        # S04 Ceiling Octopus sprays downward fan of ink capsules across the arena!
        down_bearing = math.atan2(380 - origin[1], px - origin[0])
        spread(world.shots, origin, down_bearing, (-34, -12, 12, 34) if charged else (-24, 0, 24),
               3.6, clock + 52, Round.CAPSULE)
    elif move in ('声呐泡', '潮眼', '风眼'):
        angles = (-18, 0, 18) if charged else (-12, 12)
        spread(world.shots, origin, bearing, angles, 3.4, clock + 52, Round.CAPSULE)
        if move == '风眼':
            boss['wind_until'] = clock + 72
            boss['wind_dir'] = 1 if px > boss['x'] else -1
    elif move == '深海鲸吸':
        # S03 Whale surfaces slightly and pulls player toward it while dropping counter-blast sea mines!
        boss['pull_until'] = clock + 78
        boss['pull_dir'] = 1 if boss['x'] >= px else -1
        for ox in (-160, -35, 90):
            mx = max(arena_left + 48, min(arena_right - 48, px + ox))
            world.shots.append([mx, 148.0, boss['pull_dir'] * 0.5, 1.4, clock + 220, Round.MINE])
    elif move in ('跳雷', '货箱抛砸', '轨道跳雷', '粽弹连投'):
        targets = (px - 110, px, px + 110) if move in ('轨道跳雷', '粽弹连投') else (px - 72, px + 72)
        for tx in targets:
            mine(world, origin, max(arena_left + 32, min(arena_right - 32, tx)))
    elif move == '墨雾奇袭':
        dest = boss.pop('blink_target', None)
        if dest is not None:
            boss['x'], boss['y'] = dest
            boss['facing'] = 1 if px > boss['x'] else -1
            world.effect('evac_boss_phase', dest, (192, 118, 255), heavy=True)
            # Drop dual outward shockwaves and a readable downward ink fan from the new ceiling anchor.
            _spawn_shockwave(world, boss['x'], 400, clock + 14, 115, -1, speed=5.2)
            _spawn_shockwave(world, boss['x'], 400, clock + 14, 115, 1, speed=5.2)
            down = math.atan2(380 - (boss['y'] + 28), px - boss['x'])
            spread(world.shots, (boss['x'], boss['y'] + 28), down, (-20, 0, 20), 3.7, clock + 150, Round.SHARD)
    elif move == '冰棱雨':
        count = 6 if charged else 5
        for i in range(count):
            sx = max(arena_left + 24, min(arena_right - 24, px - (count // 2 - i) * 72 + 32))
            world.shots.append([sx, 142.0, -0.7 if boss['facing'] < 0 else 0.7, 2.5,
                                clock + 135, Round.FROST])
    elif move == '极寒霜爆':
        spread(world.shots, origin, bearing, range(-45, 46, 18), 3.8, clock + 180, Round.FROST)
        for i in range(4):
            sx = max(arena_left + 24, min(arena_right - 24, px - (1.5 - i) * 86))
            world.shots.append([sx, 142.0, -0.5, 2.6, clock + 135, Round.FROST])
    elif move in ('雷环缺口', '双雷环', '暴风双环', '潮汐环', '溯潮光环', '深压环', '错位双环'):
        double = move in ('双雷环', '暴风双环', '错位双环')
        flip = 1 if boss['attack'] % 2 == 0 else -1
        rings = ((2.9, -10 * flip), (2.0, 14 * flip)) if double else ((2.7, 0),)
        for speed, offset in rings:
            spread(world.shots, origin, bearing + math.radians(offset), range(36, 336, 26),
                   speed, clock + 235, Round.HALO)
        if move == '暴风双环':
            boss['wind_until'] = clock + 84
            boss['wind_dir'] = -1 if px > boss['x'] else 1
            spread(world.shots, origin, bearing, (-18, 18), 3.3, clock + 52, Round.CAPSULE)
    elif move == '深渊吐息':
        # Pair the breath beam with 2 breakable flank spores for active counterplay.
        for ox in (-135, 135):
            sx = max(arena_left + 64, min(arena_right - 64, boss['x'] + ox))
            world.shots.append([sx, 312.0, -0.25 if ox > 0 else 0.25, 0.0, clock + 185, Round.SPORE])
    elif move == '潮印灵珠':
        # Summon breakable tidal orb that shields Orochi (-25% dmg) and backlashes for 12 dmg when shot!
        active_orbs = sum(1 for s in world.shots if s[5] == Round.ORB)
        if active_orbs < 2:
            ox = max(arena_left + 120, min(arena_right - 120, px + (-110 if px > boss['x'] else 110)))
            world.shots.append([ox, 252.0, 0.0, 0.0, clock + 260, Round.ORB])
        spread(world.shots, origin, bearing, (-18, 18), 3.5, clock + 54, Round.CAPSULE)
    elif move == '荧光孢囊':
        # Spawn 2 floating breakable spore pods; shooting them near Boss blasts Boss for 8 dmg!
        for ox, oy in ((-120, 292.0), (120, 336.0)):
            sx = max(arena_left + 64, min(arena_right - 64, boss['x'] + ox))
            world.shots.append([sx, oy, -0.35 if ox > 0 else 0.35, 0.0, clock + 185, Round.SPORE])
    elif move == '蚀夜潮汐':
        spread(world.shots, origin, bearing, range(30, 341, 24), 2.9, clock + 210, Round.HALO)
    elif move == '粽叶回旋':
        # Two boomerang blades launched from top/side: sweep lower deck, then curve up and return across elevated deck!
        vx_dir = -1.0 if boss['x'] >= px else 1.0
        for i, speed in enumerate((6.0, 4.9)):
            world.shots.append([origin[0], 376.0 - i * 18, vx_dir * speed, 0.0,
                                clock + 72 + i * 14, Round.BOOMERANG])
    elif move == '天降巨粽':
        boss['wind_until'] = clock + 52
        boss['wind_dir'] = -1 if px > boss['x'] else 1
        # Also release twin ground shockwaves from directly below the giant drop!
        _spawn_shockwave(world, boss['x'], 400, clock + 28, 110, -1, speed=4.8)
        _spawn_shockwave(world, boss['x'], 400, clock + 28, 110, 1, speed=4.8)
    elif move in DASH_SWEEPS:
        boss.update(dash_at=clock, dash_sweeps=DASH_SWEEPS[move], dash_move=move)
        # S10 Shieldfish drops bone shield during/after charge -> reward dodging behind it!
        if stage == 9:
            boss['shield_broken_until'] = max(boss.get('shield_broken_until', 0), clock + 105)
        # S01 Crab exposes back after lunge
        if stage == 0:
            boss['vulnerable_until'] = max(boss.get('vulnerable_until', 0), clock + 105)
    world.effect('evac_enemy_shot', origin)


def move_boss(world, boss):
    clock = world.clock
    stage = world.stage
    mode = BOSS_ARENA_MODES[stage]
    arena_left, arena_right = boss_arena_bounds(stage, world.exit + 110, world.exit)
    center_x = (arena_left + arena_right) * 0.5

    start = boss.get('dash_at')
    if start is not None:
        sweeps = boss['dash_sweeps']
        dash_move = boss.get('dash_move', '')
        duration = 76 if sweeps == 2 else (62 if dash_move in ('破水跃击', '雷龙俯冲', '天穹俯冲') else 54)
        age = clock - start
        if age <= duration:
            x, y, end_x, end_y = boss['dash_path']
            phase = age / duration
            if dash_move == '折返双猎':
                # First half: low floor sweep; second half: high platform reverse sweep!
                if phase < 0.5:
                    t = phase * 2.0
                    boss['x'] = x + (end_x - x) * t
                    boss['y'] = 360.0
                else:
                    t = (phase - 0.5) * 2.0
                    boss['x'] = end_x + (x - end_x) * t
                    boss['y'] = 282.0
                if age == duration // 2:
                    for ox in (-60, 60):
                        fx = max(arena_left + 32, min(arena_right - 32, boss['x'] + ox))
                        world.shots.append([fx, 150.0, 0.0, 2.7, clock + 135, Round.FROST])
            elif dash_move == '破水跃击':
                # Parabolic breach arc out of bottom water high into the air and back down!
                boss['x'] = x + (end_x - x) * phase
                boss['y'] = 454.0 - (454.0 - end_y) * math.sin(math.pi * phase)
                if age == duration // 2:
                    world.effect('evac_wave', (boss['x'], 396.0), (116, 236, 255), heavy=True)
                    spread(world.shots, (boss['x'], boss['y']), math.pi / 2, (-45, -15, 15, 45),
                           3.6, clock + 140, Round.SHARD)
            elif dash_move in ('雷龙俯冲', '天穹俯冲'):
                # U-shaped swoop from ceiling down across elevated decks and back to sky!
                boss['x'] = x + (end_x - x) * phase
                boss['y'] = y + (end_y - y) * math.sin(math.pi * phase)
                if dash_move == '雷龙俯冲' and age in (duration // 3, duration // 2, (2 * duration) // 3):
                    world.shots.append([boss['x'], boss['y'] + 22, 0.0, 2.8, clock + 140, Round.HALO])
                elif dash_move == '天穹俯冲' and age == duration // 2:
                    spread(world.shots, (boss['x'], boss['y']), math.pi / 2, (-60, -25, 25, 60),
                           3.2, clock + 185, Round.HALO)
            elif dash_move in ('沧浪突袭', '双沧突袭'):
                # Diagonal upward breach from lower mist through the mid-deck!
                t = math.sin(sweeps * math.pi * phase) ** 2
                boss['x'] = x + (end_x - x) * t
                boss['y'] = 438.0 - (438.0 - end_y) * abs(math.sin(sweeps * math.pi * phase))
                if age == duration // 2:
                    world.shots.append([boss['x'], boss['y'], 0.0, 0.0, clock + 185, Round.SPORE])
            else:
                t = math.sin(sweeps * math.pi * phase) ** 2
                boss['x'] = x + (end_x - x) * t
                boss['y'] = y + (end_y - y) * t - 22 * math.sin(phase * 2 * math.pi)
            return
        # On dash completion, signature impact payoffs!
        if dash_move == '铁牛暴走':
            spread(world.shots, (boss['x'], boss['y']), 0, (-145, -90, -35), 5.2, clock + 180, Round.CINDER)
        elif dash_move in ('断层重撞', '双重冲撞'):
            _spawn_shockwave(world, boss['x'], 400, clock + 4, 115, boss['facing'], speed=5.4)
        elif dash_move == '破水跃击':
            _spawn_shockwave(world, boss['x'], 400, clock + 4, 120, -1, kind='wave', speed=5.0)
            _spawn_shockwave(world, boss['x'], 400, clock + 4, 120, 1, kind='wave', speed=5.0)
        del boss['dash_at']
        del boss['dash_sweeps']
        boss.pop('dash_move', None)

    lift = BOSS_LIFT[stage]
    phase2 = boss['phase'] == 2
    if mode == 'ceiling':
        # S04 Octopus, S07 Dragon, S12 Zongzong glide across the top ceiling / upper sky!
        amp = 270 if phase2 else 210
        base_y = 142.0 if stage == 6 else (156.0 if stage == 11 else 138.0)
        if stage == 3:
            # S04 Octopus holds whichever ceiling quadrant it blinked to with gentle sway
            on_left = boss['x'] < center_x
            anchor = arena_left + 175 if on_left else arena_right - 175
            home_x = anchor + 75 * math.sin(clock / 54)
        else:
            home_x = center_x + amp * math.sin(clock / (62 if phase2 else 74))
        home_y = base_y + lift * math.sin(clock / 38)
        speed_x, speed_y = 2.8, 2.2
    elif mode == 'bottom_submerge':
        # S03 Whale & S11 Mosasaur patrol submerged at waterline, rising up during suction / breath!
        amp = 260 if phase2 else 210
        home_x = center_x + amp * math.sin(clock / (64 if phase2 else 78))
        surfacing = (clock < boss.get('pull_until', 0)
                     or boss.get('move') in ('深海鲸吸', '溯潮光环', '深渊吐息', '蚀夜潮汐'))
        if surfacing:
            home_y = 338.0 + lift * 0.5 * math.sin(clock / 32)
        else:
            home_y = (452.0 if stage == 2 else 438.0) + 10.0 * math.sin(clock / 42)
        speed_x, speed_y = 2.6, 2.8
    elif mode == 'center_bg':
        # S09 Orochi coils majestically in center-top shrine background so players run underneath!
        home_x = center_x + (70 if phase2 else 45) * math.sin(clock / 72)
        home_y = 186.0 + lift * math.sin(clock / 44)
        speed_x, speed_y = 1.6, 1.4
    elif mode == 'dual_roam':
        # S05 Shark & S06 Niu hold whichever arena edge they dashed to!
        on_left = boss['x'] < center_x
        home_x = (arena_left + 84) if on_left else (arena_right - 84)
        if stage == 4:
            # S05 Shark hovers higher when preparing Ice Rain
            home_y = (210.0 if boss.get('move') == '冰棱雨' else 296.0) + lift * math.sin(clock / 40)
        else:
            home_y = 350.0 + lift * math.sin(clock / 44)
        speed_x, speed_y = 2.6, 2.2
    elif mode == 'mid_roam':
        # S10 Shieldfish pressures the mid-arena deck
        amp = 155 if phase2 else 105
        home_x = center_x + 70 + amp * math.sin(clock / 66)
        home_y = 346.0 + lift * math.sin(clock / 45)
        speed_x, speed_y = 2.2, 1.7
    else:
        # 'right_fortress': S01 Crab, S02 Mecha Lizard (elevates up/down!), S08 Lobster
        if stage == 1:
            # S02 Mecha Lizard elevates between upper & lower firing bays
            bay_y = 282.0 if (boss['attack'] % 2 == 0) else 356.0
            home_x = world.exit - (88 if phase2 else 46)
            home_y = bay_y + lift * math.sin(clock / 40)
        elif stage == 7:
            # S08 Lobster leaps upward slightly when triggering molten fissures
            leaping = boss.get('move') == '熔脉迸发' and boss['fire'] > clock
            home_x = world.exit - (135 if (phase2 and boss['attack'] % 2) else 56)
            home_y = (274.0 if leaping else 350.0) + lift * math.sin(clock / 42)
        else:
            # S01 Crab marches forward aggressively to compress the deck
            pressure = phase2 and boss['attack'] % 2
            home_x = world.exit - (175 if pressure else 62)
            home_y = 352.0 + lift * math.sin(clock / 44)
        speed_x, speed_y = 2.2, 2.0
    boss['x'] += max(-speed_x, min(speed_x, home_x - boss['x']))
    boss['y'] += max(-speed_y, min(speed_y, home_y - boss['y']))


def apply_boss_forces(world, alive):
    """Apply active boss arena environmental forces (S03 whale suction, S07/S12 wind push)."""
    boss = world.boss
    if boss['hp'] <= 0 or not boss.get('engaged'):
        return
    clock = world.clock
    left_x, right_x = boss_arena_bounds(world.stage, world.exit + 110, world.exit)
    if clock < boss.get('pull_until', 0):
        pull = boss.get('pull_dir', 1) * 1.20
        for actor in alive:
            if actor.dodge_ticks <= 0:
                actor.x = max(left_x, min(right_x, actor.x + pull))
    if clock < boss.get('wind_until', 0):
        wind = boss.get('wind_dir', -1) * 1.05
        for actor in alive:
            if actor.dodge_ticks <= 0:
                actor.x = max(left_x, min(right_x, actor.x + wind))


def summon_boss_escorts(world, boss):
    """S12 天穹粽皇 summons 2 flying escorts at 75% and 40% HP that drop pickups on defeat."""
    if world.stage != 11 or boss['hp'] <= 0:
        return
    ratio = boss['hp'] / max(1, boss['max_hp'])
    called = boss.setdefault('escorts_called', 0)
    if (called == 0 and ratio <= 0.75) or (called == 1 and ratio <= 0.40):
        boss['escorts_called'] = called + 1
        left_x, right_x = boss_arena_bounds(world.stage, world.exit + 110, world.exit)
        for offset in (-180, 180):
            ex = max(left_x + 70, min(right_x - 70, boss['x'] + offset))
            escort = world.spawn('stinger', ex, floor=316, reinforcement=True)
            escort['hp'] = escort['max_hp'] = 5
            escort['boss_escort'] = True
            escort['skin'] = 'zongzong'
        world.effect('evac_wave', (boss['x'], boss['y'] - 30), (255, 224, 118), heavy=True)
