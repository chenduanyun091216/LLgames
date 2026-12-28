"""
游戏全局配置：常量、颜色、武器/角色/敌人数据定义、字体工具。
"""
import os
import math
import sys
from functools import lru_cache
from io import BytesIO

import pygame

# ── 屏幕 ─────────────────────────────────────────────────────────────────────
BASE_SCREEN_WIDTH = 960
BASE_SCREEN_HEIGHT = 720
SCREEN_WIDTH = BASE_SCREEN_WIDTH
SCREEN_HEIGHT = BASE_SCREEN_HEIGHT
FPS = 60
BOSS_OPENING_DELAY_MS = 3000
BEACH_HEIGHT = 60
GAME_AREA_BOTTOM = SCREEN_HEIGHT - BEACH_HEIGHT
GAME_AREA_LEFT = 0
GAME_AREA_RIGHT = SCREEN_WIDTH
MOBILE_LANDSCAPE_VIEW = False
MOBILE_LANDSCAPE_ENTITY_SCALE = 0.64
MOBILE_LANDSCAPE_BOSS_SCALE = 0.48
MOBILE_PORTRAIT_ENTITY_SCALE = 0.8
ACTOR_BASE_SCALE = 1.25
PLAYER_BOTTOM_MARGIN = 10
EXIT_HOLD_MS = 1000

# 游戏入口以固定步长推进战斗时钟；单独运行游戏对象时使用实时时钟。
campaign_time_ms = None
# 本地渲染选项：开启后简化粒子、光晕和全屏叠加特效，不改变任何碰撞或玩法规则。
reduced_effects = False
# 画面色彩风格：default（默认）、vivid（更绚丽）、fresh（更清爽）。
VISUAL_STYLES = ('default', 'vivid', 'fresh')
VISUAL_STYLE_LABELS = {'default': '画风:默认', 'vivid': '画风:绚丽', 'fresh': '画风:清爽'}
visual_style = 'default'


def set_reduced_effects(enabled):
    global reduced_effects
    reduced_effects = bool(enabled)
    try:
        import platform
        browser_window = getattr(platform, 'window', None)
        storage = getattr(browser_window, 'localStorage', None) if browser_window is not None else None
        if storage is not None:
            storage.setItem('ttgames-reduced-effects', '1' if reduced_effects else '0')
    except Exception:
        pass
    return reduced_effects


def set_visual_style(style):
    global visual_style
    if style not in VISUAL_STYLES:
        style = 'default'
    visual_style = style
    try:
        import platform
        browser_window = getattr(platform, 'window', None)
        if browser_window is not None:
            storage = getattr(browser_window, 'localStorage', None)
            if storage is not None:
                storage.setItem('ttgames-visual-style', visual_style)
            apply_style = getattr(browser_window, 'ttgamesSetVisualStyle', None)
            if apply_style is not None:
                apply_style(visual_style)
    except Exception:
        pass
    return visual_style


def cycle_visual_style():
    idx = VISUAL_STYLES.index(visual_style) if visual_style in VISUAL_STYLES else 0
    return set_visual_style(VISUAL_STYLES[(idx + 1) % len(VISUAL_STYLES)])


def game_ticks():
    return pygame.time.get_ticks() if campaign_time_ms is None else campaign_time_ms


# ── 游戏参数 ─────────────────────────────────────────────────────────────────
WEAPON_SWITCH_COOLDOWN = 200

# ── 颜色 ─────────────────────────────────────────────────────────────────────
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
OCEAN_BLUE = (15, 65, 145)
SAND_COLOR = (220, 200, 150)
SAND_DARK = (180, 160, 110)
GOLD_COLOR = (255, 215, 0)
HEALTH_GREEN = (50, 220, 50)
HEALTH_RED = (220, 50, 50)
PLAYER_HP_GREEN = (50, 200, 50)
# ── 渐变辅助色 ─────────────────────────────────────────────────────────────────
OCEAN_SURFACE = (25, 130, 200)
OCEAN_MID = (15, 85, 155)
OCEAN_DEEP = (8, 45, 100)
WAVE_COLOR = (40, 150, 220, 60)
BUBBLE = (200, 230, 255, 80)
SEAWEED_GREEN = (30, 120, 60)
SEAWEED_LIGHT = (50, 150, 80)
CORAL = (220, 120, 80)
ROCK_GRAY = (60, 70, 85)

# ── 全局屏幕引用 ────────────────────────────────────────────────────────────
SCR = None
VIEW_SCALE = 1.0
VIEW_OFFSET = (0, 0)
VIEW_SIZE = (SCREEN_WIDTH, SCREEN_HEIGHT)
WEB_SAFE_INSETS = (0, 0, 0, 0)


def default_battle_bounds(width, landscape):
    left = width * 3 // 16 if landscape else 0
    return left, width - left


def battle_center_x():
    return (GAME_AREA_LEFT + GAME_AREA_RIGHT) // 2


def update_mobile_view(window_size, layout_size=None, *, render_size=None):
    global SCREEN_WIDTH, SCREEN_HEIGHT, GAME_AREA_BOTTOM, GAME_AREA_LEFT, GAME_AREA_RIGHT, SCR
    global VIEW_SCALE, VIEW_OFFSET, VIEW_SIZE, MOBILE_LANDSCAPE_VIEW
    ww, wh = max(1, window_size[0]), max(1, window_size[1])
    lw, lh = layout_size or (ww, wh)
    MOBILE_LANDSCAPE_VIEW = lw >= lh
    SCREEN_WIDTH = BASE_SCREEN_WIDTH if MOBILE_LANDSCAPE_VIEW else 480
    SCREEN_HEIGHT = max(1, int(round(SCREEN_WIDTH * lh / lw)))
    VIEW_SCALE = ww / SCREEN_WIDTH
    # The browser canvas already fits its CSS viewport. Rounding the logical
    # height back to pixels can invent a margin and force a full-screen clear.
    view_height = wh if layout_size is not None else min(wh, max(1, round(SCREEN_HEIGHT * VIEW_SCALE)))
    VIEW_SIZE = render_size or (ww, view_height)
    VIEW_OFFSET = (0, (wh - view_height) // 2)
    control_space = min(150, max(80, int(SCREEN_HEIGHT * 0.18)))
    GAME_AREA_BOTTOM = SCREEN_HEIGHT - control_space
    GAME_AREA_LEFT, GAME_AREA_RIGHT = default_battle_bounds(SCREEN_WIDTH, MOBILE_LANDSCAPE_VIEW)
    # The composed scene is opaque, even when the native window has an alpha channel.
    SCR = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), depth=32)


def window_to_game(pos):
    ox, oy = VIEW_OFFSET
    x, y = pos
    if VIEW_SCALE <= 0:
        return pos
    gx = int((x - ox) / VIEW_SCALE)
    gy = int((y - oy) / VIEW_SCALE)
    return gx, gy


def lerp(a, b, t):
    return a + (b - a) * t

def lerp_color(ca, cb, t):
    return tuple(int(lerp(ca[i], cb[i], t)) for i in range(3))

import random

def random_variation(base, delta=10):
    return tuple(max(0, min(255, c + random.randint(-delta, delta))) for c in base)



# ═══════════════════════════════════════════════════════════════════════════════
#  武器 / 敌人 / 角色 数据定义
# ═══════════════════════════════════════════════════════════════════════════════

class WeaponDef:
    __slots__ = ('name', 'cost', 'normal_shots', 'large_shots', 'nick', 'color', 'fire_rate', 'speed')
    def __init__(self, name, cost, normal_shots, large_shots, nick, color, fire_rate, speed):
        self.name = name
        self.cost = cost
        self.normal_shots = normal_shots
        self.large_shots = large_shots
        self.nick = nick
        self.color = color
        self.fire_rate = fire_rate
        self.speed = speed

WEAPON_DEFS = {
    'pistol':  WeaponDef('手枪',  0,  3, 10, '手枪', (255, 220, 80),  450, 10),
    'rifle':   WeaponDef('步枪', 10,  2,  5, '步枪', (100, 180, 255), 250, 14),
    'shotgun': WeaponDef('散弹枪', 15, 2, 5, '散弹', (110, 235, 180), 500, 12),
    'sniper':  WeaponDef('狙击枪', 20,  1,  3, '狙击枪', (255, 100, 100), 750, 20),
}
_WEAPON_KEYS_ORDERED = ['pistol', 'rifle', 'shotgun', 'sniper']


class SkillDef:
    __slots__ = ('name', 'cooldown_ms', 'key_name', 'skill_type')
    def __init__(self, name, cooldown_ms, key_name, skill_type):
        self.name = name
        self.cooldown_ms = cooldown_ms
        self.key_name = key_name
        self.skill_type = skill_type

class CharacterDef:
    __slots__ = ('name', 'cost', 'skills', 'color', 'nick')
    def __init__(self, name, cost, skills, color, nick):
        self.name = name
        self.cost = cost
        self.skills = skills
        self.color = color
        self.nick = nick

CHARACTER_DEFS = {
    'fire': CharacterDef('火人', 40, [
        SkillDef('火墙', 5000, 'K', 'fire_wall'),
        SkillDef('火球', 10000, 'L', 'fireball'),
    ], (255, 120, 40), '火人'),
    'ice': CharacterDef('冰人', 30, [
        SkillDef('冰墙', 5000, 'K', 'ice_floor'),
        SkillDef('冰球', 10000, 'L', 'ice_balls'),
    ], (80, 180, 255), '冰人'),
    'water': CharacterDef('水人', 45, [
        SkillDef('水疗', 8000, 'K', 'water_heal'),
        SkillDef('潮汐强化', 12000, 'L', 'water_boost'),
    ], (70, 210, 230), '水人'),
    'radiation': CharacterDef('辐射工程师', 50, [
        SkillDef('闪电链', 5000, 'K', 'lightning'),
        SkillDef('磁暴', 10000, 'L', 'magnetic_storm'),
    ], (180, 80, 255), '辐射'),
}
_CHAR_KEYS_ORDERED = ['ice', 'water', 'fire', 'radiation']

CHARACTER_FIELDS = {
    'ice': {'name': '冰冻结界', 'chance': 0.50, 'duration_ms': (1000, 1500, 2000),
            'detail': '冻结敌人和首领，受伤 +20/25/30%', 'damage': (1.20, 1.25, 1.30)},
    'water': {'name': '迅猛结界', 'chance': 0.30, 'duration_ms': (5000, 6000, 7000),
              'detail': '全队移速 +15%，攻速 +25%', 'move_speed': 1.15, 'fire_speed_bonus': 0.25},
    'fire': {'name': '火甲结界', 'chance': 0.50, 'duration_ms': (8000, 8000, 8000),
             'detail': '每人抵挡 2/3/4 次伤害', 'hits': (2, 3, 4)},
    'radiation': {'name': '强化结界', 'chance': 0.25, 'duration_ms': (8000, 8000, 8000),
                  'detail': '全队伤害 +40/55/70%，到期清除飞行敌弹',
                  'damage': (1.40, 1.55, 1.70), 'wave_ms': 500},
}

TRENCH_ENEMIES = (
    ('trench_hermit', '骨钳寄居蟹', 0.34, 5),
    ('trench_angler', '幽灯鮟鱇', 0.37, 4),
    ('trench_urchin', '刺冠海胆', 0.28, 4),
    ('trench_ammonite', '裂壳菊石', 0.3, 6),
    ('trench_jelly', '骨伞水母', 0.38, 3),
    ('trench_worm', '钻骨海虫', 0.57, 3),
    ('trench_anomalocaris', '骨翼奇虾', 0.54, 4),
    ('trench_tubeworm', '针冠管虫', 0.3, 3),
    ('trench_comb', '灯囊栉水母', 0.42, 3),
    ('trench_clam', '裂口古贝', 0.31, 5),
    ('trench_brittle', '碎骨海蛇尾', 0.39, 4),
    ('trench_dragon', '刃脊海龙', 0.46, 3),
)
TRENCH_ENEMY_KEYS = [key for key, _, _, _ in TRENCH_ENEMIES]
# The first rotation introduces each of the twelve species once.
TRENCH_WAVES = (
    ('trench_hermit', 'trench_angler', 'trench_comb', 'trench_tubeworm'),
    ('trench_worm', 'trench_anomalocaris', 'trench_urchin', 'trench_dragon'),
    ('trench_clam', 'trench_brittle', 'trench_jelly', 'trench_ammonite'),
)
TRENCH_CANNON = {'opening': 3000, 'interval': 4000, 'warning': 750, 'freeze': 1400,
                 'speed': 4.5,
                 'campaign_trench_interval': (5200, 4400, 3800),
                 'campaign_whale_outside_interval': (8400, 7400, 6400),
                 'campaign_whale_inside_interval': (7200, 6200, 5200),
                 'whale_outside_opening': 6400, 'whale_outside_interval': 7000,
                 'infinite_min_interval': 3400, 'infinite_whale_outside_min_interval': 5400,
                 'angles': {'portrait': (2, 9, 16, 23, 30, 37),
                            'wide': (14, 24, 34, 44, 54, 64)},
                 'colors': {'fire': (255, 48, 42), 'ice': (57, 155, 255)},
                 'mouth_size': {'portrait': (.041, .035), 'wide': (.029, .057)},
                 'muzzles': {'portrait': ((.247, .150), (.790, .150)),
                             'wide': ((.226, .129), (.779, .129))}}
TRENCH_ROLL_TIMING = (1000, 420, 900)
TRENCH_BOLT_RADIUS = {'bone': 24, 'armor': 18, 'fire': 12, 'ice': 11}

TRENCH_ATTACKS = {
    'trench_hermit': (500, 3.1, False),
    'trench_angler': (650, 2.8, True),
    'trench_urchin': (550, 3.5, False),
    'trench_ammonite': (600, 3.4, False),
    'trench_jelly': (650, 2.1, False),
    'trench_worm': (550, 4.4, True),
    'trench_anomalocaris': (450, 4.1, True),
    'trench_tubeworm': (450, 3.8, False),
    'trench_comb': (600, 2.4, False),
    'trench_clam': (600, 4.0, False),
    'trench_brittle': (550, 4.5, False),
    'trench_dragon': (500, 4.2, True),
}

ENEMY_DEFS = [
    {'key': 'lobster',  'name': '龙虾',   'is_large': False, 'base_speed': 0.4,   'gold': 1},
    {'key': 'crab',     'name': '螃蟹',   'is_large': False, 'base_speed': 0.26,  'gold': 1},
    {'key': 'goldfish', 'name': '小金鱼', 'is_large': False, 'base_speed': 0.7,   'gold': 1},
    {'key': 'crab_red', 'name': '红蟹',   'is_large': False, 'base_speed': 0.26,  'gold': 1},
    {'key': 'jellyfish', 'name': '水母',   'is_large': False, 'base_speed': 0.32,  'gold': 1},
    {'key': 'octopus_pink', 'name': '粉章鱼', 'is_large': False, 'base_speed': 0.3, 'gold': 1},
    {'key': 'seahorse', 'name': '海马',   'is_large': False, 'base_speed': 0.52,  'gold': 1},
    {'key': 'starfish', 'name': '海星',   'is_large': False, 'base_speed': 0.36,  'gold': 1},
    {'key': 'turtle',   'name': '海龟',   'is_large': False, 'base_speed': 0.22,  'gold': 1},
    {'key': 'puffer', 'name': '泡泡河豚', 'is_large': False, 'base_speed': 0.34, 'gold': 1},
    {'key': 'scallop', 'name': '珍珠扇贝', 'is_large': False, 'base_speed': 0.28, 'gold': 1},
    {'key': 'mantis_shrimp', 'name': '拳拳皮皮虾', 'is_large': False, 'base_speed': 0.46, 'gold': 1},
    {'key': 'nudibranch', 'name': '花瓣海蛞蝓', 'is_large': False, 'base_speed': 0.24, 'gold': 1},
    {'key': 'flounder', 'name': '拖鞋比目鱼', 'is_large': False, 'base_speed': 0.42, 'gold': 1},
    {'key': 'anglerfish', 'name': '灯笼鮟鱇', 'is_large': False, 'base_speed': 0.35, 'gold': 1},
    {'key': 'sea_cucumber', 'name': '暖炉海参', 'is_large': False, 'base_speed': 0.24, 'gold': 1},
    {'key': 'cuttlefish', 'name': '糯糯墨鱼', 'is_large': False, 'base_speed': 0.40, 'gold': 1},
    {'key': 'zongzong', 'name': '小棕棕', 'is_large': False, 'base_speed': 0.28,  'gold': 3,
     'health_mult': 3, 'zongzong': True},
    {'key': 'mecha_crab', 'name': '铁钳巡卫', 'is_large': False, 'base_speed': 0.29, 'gold': 2,
     'campaign_hp': 6},
    {'key': 'mecha_ray', 'name': '涡轮机鳐', 'is_large': False, 'base_speed': 0.54, 'gold': 2,
     'campaign_hp': 3},
    {'key': 'mecha_jelly', 'name': '电核水母', 'is_large': False, 'base_speed': 0.36, 'gold': 2,
     'campaign_hp': 3},
    {'key': 'mecha_drill', 'name': '液压钻蟹', 'is_large': False, 'base_speed': 0.32, 'gold': 2,
     'campaign_hp': 4},
    {'key': 'mecha_eel', 'name': '电缆机鳗', 'is_large': False, 'base_speed': 0.53, 'gold': 2,
     'campaign_hp': 3},
    {'key': 'mecha_forge', 'name': '熔炉河豚', 'is_large': False, 'base_speed': 0.28, 'gold': 2,
     'campaign_hp': 5},
    {'key': 'ancient_nautilus', 'name': '符纹鹦鹉螺', 'is_large': False, 'base_speed': 0.28, 'gold': 2,
     'campaign_hp': 5},
    {'key': 'ancient_trilobite', 'name': '遗迹三叶虫', 'is_large': False, 'base_speed': 0.39, 'gold': 2,
     'campaign_hp': 4},
    {'key': 'ancient_ray', 'name': '圣殿古鳐', 'is_large': False, 'base_speed': 0.57, 'gold': 2,
     'campaign_hp': 3},
    {'key': 'ancient_turtle', 'name': '镇殿石龟', 'is_large': False, 'base_speed': 0.27, 'gold': 2,
     'campaign_hp': 6},
    {'key': 'ancient_seahorse', 'name': '玉冠海马', 'is_large': False, 'base_speed': 0.49, 'gold': 2,
     'campaign_hp': 3},
    {'key': 'ancient_scallop', 'name': '藏珠灵贝', 'is_large': False, 'base_speed': 0.36, 'gold': 2,
     'campaign_hp': 4},
    {'key': 'octopus',  'name': '章鱼',   'is_large': True,  'base_speed': 0.25,  'gold': 3,
     'size': (100, 87), 'sprite_asset': 'enemies/enemy_octopus.png'},
    {'key': 'shark',    'name': '鲨鱼',   'is_large': True,  'base_speed': 0.35,  'gold': 3},
] + [
    {'key': key, 'name': name, 'is_large': False, 'base_speed': speed, 'gold': 2,
     'campaign_hp': hp}
    for key, name, speed, hp in TRENCH_ENEMIES
]

OCEAN_ENEMY_KEYS = [
    'puffer', 'scallop', 'mantis_shrimp', 'nudibranch',
    'flounder', 'anglerfish', 'sea_cucumber', 'cuttlefish',
]
NEW_ENEMY_KEYS = ['crab_red', 'jellyfish', 'octopus_pink', 'seahorse', 'starfish', 'turtle'] + OCEAN_ENEMY_KEYS
SPECIAL_ENEMY_KEYS = ['zongzong']
FACTORY_ENEMY_KEYS = ['mecha_crab', 'mecha_ray', 'mecha_jelly', 'mecha_drill', 'mecha_eel', 'mecha_forge']
TEMPLE_ENEMY_KEYS = [
    'ancient_nautilus', 'ancient_trilobite', 'ancient_ray',
    'ancient_turtle', 'ancient_seahorse', 'ancient_scallop',
]
ENEMY_ACTION_KEYS = frozenset(NEW_ENEMY_KEYS + FACTORY_ENEMY_KEYS + TEMPLE_ENEMY_KEYS + [
    'lobster', 'crab', 'goldfish', 'octopus', 'shark', 'ancient_worm',
])
NORMAL_ENEMIES = [e for e in ENEMY_DEFS if not e['is_large']]
LARGE_ENEMIES  = [e for e in ENEMY_DEFS if e['is_large']]


# ═══════════════════════════════════════════════════════════════════════════════
#  难度系统
# ═══════════════════════════════════════════════════════════════════════════════

class DifficultyConfig:
    __slots__ = ('name', 'spawn_interval_start', 'spawn_interval_min',
                 'spawn_decrease', 'enemy_speed_mult', 'weapon_cost_mult',
                 'character_cost_mult', 'skill_cd_mult', 'bullet_cost_rifle',
                 'bullet_cost_shotgun', 'bullet_cost_sniper', 'boss_hp_mult',
                 'enemy_attack_interval_min', 'enemy_attack_interval_max',
                 'boss_attack_mult', 'boss_homing_mult')
    def __init__(self, name, spawn_interval_start, spawn_interval_min,
                 spawn_decrease, enemy_speed_mult, weapon_cost_mult,
                 character_cost_mult, skill_cd_mult, bullet_cost_rifle,
                 bullet_cost_shotgun, bullet_cost_sniper, boss_hp_mult,
                 enemy_attack_interval_min, enemy_attack_interval_max,
                 boss_attack_mult, boss_homing_mult):
        self.name = name
        self.spawn_interval_start = spawn_interval_start
        self.spawn_interval_min = spawn_interval_min
        self.spawn_decrease = spawn_decrease
        self.enemy_speed_mult = enemy_speed_mult
        self.weapon_cost_mult = weapon_cost_mult
        self.character_cost_mult = character_cost_mult
        self.skill_cd_mult = skill_cd_mult
        self.bullet_cost_rifle = bullet_cost_rifle
        self.bullet_cost_shotgun = bullet_cost_shotgun
        self.bullet_cost_sniper = bullet_cost_sniper
        self.boss_hp_mult = boss_hp_mult
        self.enemy_attack_interval_min = enemy_attack_interval_min
        self.enemy_attack_interval_max = enemy_attack_interval_max
        self.boss_attack_mult = boss_attack_mult
        self.boss_homing_mult = boss_homing_mult

DIFFICULTY_PRESETS = {
    'easy':   DifficultyConfig('简单', 2800, 1450, 2, 0.78, 0.70, 0.95, 0.90, 0, 0, 0, 0.62, 9000, 14000, 1.45, 0.85),
    'medium': DifficultyConfig('中等', 2300, 1000, 3, 0.93, 0.95, 1.00, 0.95, 0, 0, 1, 0.82, 7000, 11000, 1.18, 0.95),
    'hard':   DifficultyConfig('困难', 2100, 850, 3, 1.03, 1.08, 1.00, 1.45, 1, 2, 2, 1.25, 5800, 9500, 0.92, 1.25),
}


# ═══════════════════════════════════════════════════════════════════════════════
#  Boss 定义
# ═══════════════════════════════════════════════════════════════════════════════

BOSS_DEFS = [
    {'key': 'boss_lobster',  'name': '赤甲龙虾·断钳', 'enemy_key': 'lobster',
     'base_hp': 10, 'speed': 0.6,  'attack_interval': 3300, 'projectile_count': 2, 'homing_chance': 0.16},
    {'key': 'boss_crab',     'name': '铁甲巨蟹·镇城', 'enemy_key': 'crab',
     'base_hp': 15, 'speed': 0.68, 'attack_interval': 3150, 'projectile_count': 3, 'homing_chance': 0.18,
     'laser_chance': 0.012},
    {'key': 'boss_octopus',  'name': '深海章王·墨潮', 'enemy_key': 'octopus',
     'base_hp': 23, 'speed': 0.5,  'attack_interval': 2950, 'projectile_count': 3, 'homing_chance': 0.20,
     'laser_chance': 0.015},
    {'key': 'boss_shark',    'name': '裂浪巨鲨·碎礁', 'enemy_key': 'shark',
     'base_hp': 34, 'speed': 0.76, 'attack_interval': 2650, 'projectile_count': 4, 'homing_chance': 0.23,
     'laser_chance': 0.018},
    {'key': 'boss_dragon',   'name': '覆海蛟龙·沉舟', 'enemy_key': 'shark',
     'base_hp': 50, 'speed': 0.92, 'attack_interval': 2350, 'projectile_count': 4, 'homing_chance': 0.25,
     'laser_chance': 0.022},
    {'key': 'boss',          'name': '深渊之主·蚀夜', 'enemy_key': 'shark',
     'base_hp': 78, 'speed': 1.08, 'attack_interval': 1900, 'projectile_count': 6,
     'homing_chance': 0.28, 'laser_chance': 0.035, 'final_boss': True, 'size': (180, 160)},
    {'key': 'boss_niu',      'name': '烈焰牛魔·焚岳', 'enemy_key': 'shark',
     'base_hp': 105, 'fixed_hp': 300, 'speed': 1.05, 'attack_interval': 3000, 'projectile_count': 6,
     'size': (196, 175)},
    {'key': 'boss_zongzong', 'name': '双粽统帅·粽粽', 'enemy_key': 'zongzong',
     'base_hp': 150, 'fixed_hp': 400, 'speed': 1.18, 'attack_interval': 1900, 'projectile_count': 6,
     'size': (128, 118), 'sprite_asset': 'bosses/zongzong.png', 'sprite_key': 'zongzong'},
    {'key': 'boss_mecha_lizard', 'name': '机械蜥蜴·熔芯', 'enemy_key': 'mecha_crab',
     'base_hp': 160, 'speed': 0.72, 'attack_interval': 3400, 'projectile_count': 5,
     'size': (290, 215)},
    {'key': 'boss_ancient_whale', 'name': '远古巨鲸·溯潮', 'enemy_key': 'ancient_ray',
     'base_hp': 170, 'speed': 0.52, 'attack_interval': 3600, 'projectile_count': 5,
     'size': (340, 230)},
    {'key': 'boss_shieldfish', 'name': '远古盾鱼·断颚', 'enemy_key': 'trench_anomalocaris',
     'base_hp': 175, 'speed': 0.62, 'attack_interval': 4400, 'projectile_count': 7,
     'size': (350, 272)},
    {'key': 'boss_orochi', 'name': '八岐大蛇·祸津', 'enemy_key': 'shark',
     'base_hp': 175, 'speed': 0.65, 'attack_interval': 3400, 'projectile_count': 8,
     'size': (360, 240)},
]


# ═══════════════════════════════════════════════════════════════════════════════
#  关卡配置
# ═══════════════════════════════════════════════════════════════════════════════

LEVEL_CONFIGS = [
    {'level': 1, 'title': '温柔浅滩', 'kills_needed': 14, 'boss_idx': 0, 'gold_reward': 14,
     'enemy_pool': ['lobster', 'crab', 'goldfish'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 2, 'title': '迷失城堡', 'kills_needed': 18, 'boss_idx': 1, 'gold_reward': 24,
     'enemy_pool': ['lobster', 'crab', 'goldfish', 'octopus'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 3, 'title': '海底激战', 'kills_needed': 22, 'boss_idx': 2, 'gold_reward': 36,
     'enemy_pool': ['crab', 'goldfish', 'octopus', 'shark'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 4, 'title': '珊瑚礁岛', 'kills_needed': 26, 'boss_idx': 3, 'gold_reward': 48,
     'enemy_pool': ['lobster', 'octopus', 'shark'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 5, 'title': '沉船迷航', 'kills_needed': 30, 'boss_idx': 4, 'gold_reward': 62,
     'enemy_pool': ['octopus', 'shark'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 6, 'title': '黑暗森林', 'kills_needed': 0, 'boss_idx': 5, 'gold_reward': 0,
     'enemy_pool': ['crab', 'goldfish', 'octopus', 'shark'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS, 'boss_on_start': True},
    {'level': 7, 'title': '死亡火山', 'kills_needed': 36, 'boss_idx': 6, 'gold_reward': 85,
     'enemy_pool': ['crab', 'octopus', 'shark'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 8, 'title': '粽子基地', 'kills_needed': 42, 'boss_idx': 7, 'gold_reward': 110,
     'enemy_pool': ['lobster', 'goldfish', 'octopus', 'shark'] + NEW_ENEMY_KEYS + SPECIAL_ENEMY_KEYS},
    {'level': 9, 'title': '机房重地', 'kills_needed': 32, 'boss_idx': 8, 'gold_reward': 34,
     'enemy_pool': FACTORY_ENEMY_KEYS},
    {'level': 10, 'title': '远古神庙', 'kills_needed': 34, 'boss_idx': 11, 'gold_reward': 38,
     'enemy_pool': TEMPLE_ENEMY_KEYS},
    {'level': 11, 'title': '沉骨海沟', 'kills_needed': 32, 'boss_idx': 10, 'gold_reward': 40,
     'enemy_pool': TRENCH_ENEMY_KEYS},
    {'level': 12, 'title': '吞天之鲸', 'kills_needed': 0, 'boss_idx': 9, 'gold_reward': 0,
     'enemy_pool': ['jellyfish', 'cuttlefish', 'anglerfish', 'ancient_ray'], 'boss_on_start': True, 'boss_art': 'ui/leviathan.png'},
]


def coop_enemy_hp_multiplier(player_count):
    return 1 + (player_count - 1) * 0.3


def round_enemy_hp(amount):
    return max(1, math.floor(amount + .5))


def round_boss_hp(amount):
    hp = max(1, math.floor(amount + .5))
    if hp < 50:
        return hp
    if hp >= 500:
        step = 100 if hp >= 1000 else 50
        rounded = (hp + step // 2) // step * step
        # Large steps can otherwise absorb an entire endless chapter's increase.
        if abs(hp - rounded) < 10:
            return rounded
    return (hp + 5) // 10 * 10


def wave_enemy_hp(definition):
    if 'campaign_hp' in definition:
        return definition['campaign_hp']
    if definition.get('zongzong'):
        return WAVE_ENEMY_HP['zongzong']
    return WAVE_ENEMY_HP['large' if definition['is_large'] else 'normal']


def get_level_enemy_defs(level_config):
    pool = level_config['enemy_pool']
    return [e for e in ENEMY_DEFS if e['key'] in pool]


# ═══════════════════════════════════════════════════════════════════════════════
#  字体
# ═══════════════════════════════════════════════════════════════════════════════

_FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'assets', 'fonts')
_FONT_FILES = {
    'regular': 'NotoSansSC-Regular.otf',
    'medium': 'NotoSansSC-Medium.otf',
    'bold': 'GlowSansSC-Normal-Bold.otf',
    'title': 'GlowSansSC-Normal-Heavy.otf',
    'number': 'TTgamesNumbers-SemiBold.ttf',
}


@lru_cache(maxsize=len(_FONT_FILES))
def _font_bytes(path):
    with open(path, 'rb') as font_file:
        return font_file.read()


_FONT_CACHE = {}
_FONT_CACHE_LIMIT = 96
_FONT_QUIT_REGISTERED = False
_ORIG_FONT_QUIT = pygame.font.quit


def _clear_font_cache():
    global _FONT_QUIT_REGISTERED
    _FONT_CACHE.clear()
    _FONT_QUIT_REGISTERED = False


def _tracked_font_quit():
    _clear_font_cache()
    return _ORIG_FONT_QUIT()


pygame.font.quit = _tracked_font_quit


def make_font(size, bold=False, *, face=None):
    global _FONT_QUIT_REGISTERED
    if face is None:
        face = 'medium' if bold else 'regular'
    if face not in _FONT_FILES:
        face = 'regular'
    size = max(1, int(size))
    if not pygame.font.get_init():
        _clear_font_cache()
        pygame.font.init()
    if not _FONT_QUIT_REGISTERED and hasattr(pygame, 'register_quit'):
        pygame.register_quit(_clear_font_cache)
        _FONT_QUIT_REGISTERED = True
    key = (size, face)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    path = os.path.join(_FONT_DIR, _FONT_FILES[face])
    if sys.platform == 'win32':
        # FreeType seeks repeatedly when opening CJK fonts at a new size.
        font = pygame.font.Font(BytesIO(_font_bytes(path)), size)
    else:
        font = pygame.font.Font(path, size)
    if len(_FONT_CACHE) >= _FONT_CACHE_LIMIT:
        _FONT_CACHE.pop(next(iter(_FONT_CACHE)))
    _FONT_CACHE[key] = font
    return font

# PC、Web 与联机共用的权威战役数值。三元组按简单、中等、困难排列。
CAMPAIGN_KILLS = ((12, 14, 15), (15, 17, 18), (17, 20, 21), (19, 22, 24),
                  (21, 24, 26), (0, 0, 0), (23, 27, 29), (22, 26, 29), (22, 27, 30), (23, 28, 31), (24, 29, 32), (0, 0, 0))
# 后段物种血量和招式同时增长，刷新间隔小幅留出余量；三档与多人共用此表。
CAMPAIGN_SPAWN_MS = ((2700, 2300, 2050), (2550, 2150, 1950), (2450, 2050, 1850),
                     (2400, 1950, 1750), (2300, 1850, 1650), (0, 0, 0),
                     (2250, 1800, 1600), (2150, 1700, 1500), (2250, 1800, 1600),
                     (2200, 1750, 1550), (2200, 1800, 1600), (0, 0, 0))
CAMPAIGN_ENEMY_CAP = ((4, 5, 6), (4, 6, 7), (5, 6, 7), (5, 7, 8),
                      (5, 7, 8), (0, 0, 0), (6, 7, 9), (6, 8, 10),
                      (5, 6, 7), (5, 6, 7), (5, 6, 7), (0, 0, 0))
WAVE_ENEMY_HP = {'normal': 3, 'large': 7, 'zongzong': 6}
# Add to species HP. The dense whale waves use the same HP as the trench's light enemies.
CAMPAIGN_ENEMY_HP_BONUS = (
    (-1, 0, 1), (-1, 0, 1), (0, 1, 2), (1, 2, 3),
    (1, 2, 4), (2, 3, 5), (2, 4, 6), (3, 5, 7),
    (4, 6, 8), (5, 7, 10), (6, 9, 12), (6, 9, 12),
)
CAMPAIGN_MOVE_MULT = (1.05, 1.20, 1.38)
CAMPAIGN_ENEMY_MOVE_BOOST = {'lobster': 1.12, 'seahorse': 1.15, 'mantis_shrimp': 1.18,
                             'mecha_eel': 1.15, 'ancient_trilobite': 1.16, 'trench_dragon': 1.15}
CAMPAIGN_ENEMY_HASTE = {'chance': (.05, .08, .12), 'progress': .25, 'duration_ms': 1400, 'speed': 2}
CAMPAIGN_ELITE_FANS = {'octopus': (-14, 0, 14), 'shark': (-22, 0, 22)}


def _ocean_skill(level, motion, warning_ms, speed, color, *, shape, forward_only=False,
                 angles=(0,), reach=None, size=(1., 1.), burst=None, retarget=False, effect=None, action=None,
                 homing_ms=0):
    return dict(level=level, motion=motion, warning_ms=warning_ms, speed=speed, color=color,
                shape=shape, forward_only=forward_only, angles=angles, reach=reach,
                size=size, burst=burst, retarget=retarget, effect=effect, action=action, homing_ms=homing_ms)


# One cast replaces an ordinary volley. A burst keeps its own spacing after the warning.
OCEAN_WAVE_SKILLS = {
    'seahorse':     _ocean_skill(2, 'straight', 950, 6.3, (113, 229, 255), shape='arrow',
                                size=(1.36, 1.42), burst=(3, 150)),
    'crab':         _ocean_skill(2, 'straight', 850, 4.8, (255, 163, 104), shape='blade',
                                forward_only=True, size=(1.16, 1.18), burst=(2, 150), retarget=True),
    'goldfish':     _ocean_skill(2, 'straight', 950, 8.6, (114, 230, 255), shape='bubble',
                                forward_only=True, effect='bubble'),
    'lobster':      _ocean_skill(3, 'straight', 1150, 4.5, (255, 107, 86), shape='blade',
                                reach=465, size=(1.2, 1.2), burst=(2, 240)),
    'jellyfish':    _ocean_skill(3, 'grow', 1050, 4.0, (151, 223, 255), shape='pearl', reach=365),
    'turtle':       _ocean_skill(3, 'straight', 1100, 4.3, (101, 231, 211), shape='ripple',
                                reach=400, size=(2.45, .69)),
    'octopus_pink': _ocean_skill(3, 'ink', 1000, 5.7, (235, 158, 236), shape='ink', reach=370,
                                size=(1.46, 1.4), effect='pink_ink'),
    'scallop':      _ocean_skill(4, 'pearl', 1000, 4.9, (255, 224, 180), shape='pearl',
                                size=(1.18, 1.18), effect='shatter'),
    'flounder':     _ocean_skill(4, 'straight', 1100, 4.8, (232, 203, 143), shape='blade',
                                forward_only=True, angles=(-22, 22), reach=380, size=(1.17, 1.22)),
    'crab_red':     _ocean_skill(4, 'punch', 950, 5.6, (255, 129, 103), shape='blade',
                                forward_only=True, reach=350, size=(1.16, 1.18), burst=(2, 150), retarget=True),
    'nudibranch':   _ocean_skill(4, 'straight', 1100, 3.8, (215, 244, 143), shape='ink', reach=375,
                                size=(1.18, 1.15), effect='slime'),
    'mantis_shrimp': _ocean_skill(5, 'punch', 1000, 5.8, (152, 255, 198), shape='fist',
                                reach=370, size=(1.16, 1.18), burst=(2, 200), retarget=True),
    'starfish':     _ocean_skill(5, 'straight', 950, 3.6, (255, 174, 123), shape='star',
                                forward_only=True, angles=(-32, 0, 32), size=(1.2, 1.2)),
    'sea_cucumber': _ocean_skill(5, 'ember', 900, 4.2, (255, 161, 98), shape='ember',
                                forward_only=True, size=(1.24, 1.2)),
    'cuttlefish':   _ocean_skill(5, 'ink', 1000, 6.1, (165, 178, 255), shape='ink', reach=390,
                                size=(1.58, 1.46), effect='blind'),
}
OCEAN_SKILL_OPENING_MS = (2000, 1750, 1500)
OCEAN_SKILL_GAP_MS = (2100, 1750, 1500)

CAMPAIGN_SPECIAL_ENEMY_ATTACKS = {
    **OCEAN_WAVE_SKILLS,
    'puffer': {'level': 3, 'opening_ms': 2400, 'warning_ms': 850, 'angles': (-42, -21, 0, 21, 42),
               'speed': 3.7, 'forward_only': True, 'shape': 'spine', 'color': (255, 180, 99),
               'size': (1.21, 1.16), 'effect': 'chain'},
    'anglerfish': {'level': 4, 'opening_ms': 2300, 'warning_ms': 900, 'angles': (0,),
                   'speed': 6.1, 'shape': 'lure', 'color': (123, 241, 194), 'size': (1.55, 1.38), 'homing_ms': 400},
}

ELITE_MINION_SKILLS = {
    'octopus': _ocean_skill(0, 'strike', 1000, 12, (255, 164, 90), shape='tentacle',
                            reach=435, action='rush'),
    'shark': _ocean_skill(0, 'strike', 1000, 15, (139, 224, 255), shape='bite',
                          reach=465, action='rush'),
}

TEMPLE_MINION_SKILLS = {
    'ancient_nautilus': _ocean_skill(0, 'straight', 900, 12, (82, 232, 216), shape='shell',
                                      forward_only=True, action='dive'),
    'ancient_trilobite': _ocean_skill(0, 'straight', 700, 4.5, (249, 192, 114), shape='armor_shard',
                                       forward_only=True, angles=(-28, 0, 28), size=(1.15, 1.14)),
    'ancient_ray': _ocean_skill(0, 'straight', 800, 5.4, (100, 230, 237), shape='rune_blade',
                                 burst=(3, 150), forward_only=True),
    'ancient_turtle': _ocean_skill(0, 'grow', 700, 0, (115, 240, 179), shape='bone_ring', action='guard'),
    'ancient_seahorse': _ocean_skill(0, 'straight', 850, 5.0, (254, 219, 109), shape='trident',
                                      size=(1.17, 1.1), burst=(3, 160), retarget=True),
    'ancient_scallop': _ocean_skill(0, 'pearl', 800, 5.8, (255, 232, 171), shape='pearl',
                                     size=(1.35, 1.35), homing_ms=500),
}

TRENCH_MINION_SKILLS = {
    'trench_urchin': _ocean_skill(0, 'straight', 800, 4.3, (219, 183, 255), shape='spine',
                                   angles=(-64, -43, -21, 0, 21, 43, 64), forward_only=True, size=(1.21, 1.16)),
    'trench_ammonite': _ocean_skill(0, 'wave', 800, 4.0, (255, 177, 106), shape='shell',
                                     size=(1.27, 1.27)),
    'trench_jelly': _ocean_skill(0, 'grow', 800, 3.3, (189, 191, 255), shape='bone_ring',
                                  forward_only=True),
    'trench_anomalocaris': _ocean_skill(0, 'sweep', 800, 5.0, (255, 151, 116), shape='rune_blade',
                                         angles=(-24, 24), forward_only=True),
    'trench_tubeworm': _ocean_skill(0, 'straight', 650, 12, (141, 239, 252), shape='tube_copy',
                                     forward_only=True, size=(1.18, 1.08)),
    'trench_comb': _ocean_skill(0, 'straight', 750, 0, (162, 247, 235), shape='bone_ring', action='divide'),
    'trench_clam': _ocean_skill(0, 'straight', 850, 4.2, (255, 220, 171), shape='shell_half',
                                 forward_only=True, angles=(-33, 33), burst=(2, 230)),
    'trench_brittle': _ocean_skill(0, 'wave', 750, 4.2, (238, 203, 154), shape='bone_needle',
                                    forward_only=True, angles=(-39, -13, 13, 39), size=(1.24, 1.12)),
    'trench_dragon': _ocean_skill(0, 'straight', 850, 6.2, (118, 254, 218), shape='rune_blade',
                                   angles=(-18, 18), size=(1.24, 1.52)),
}

REGIONAL_MINION_SKILLS = {**ELITE_MINION_SKILLS, **TEMPLE_MINION_SKILLS, **TRENCH_MINION_SKILLS}

CAMPAIGN_ENEMY_ATTACK_MS = ((10500, 14500), (7500, 10500), (5500, 8200))
INFINITE_ENEMY_ATTACK_MS = (4800, 7400)
CAMPAIGN_TEMPLE_FAN_ENEMIES = ('ancient_ray', 'ancient_seahorse')
CAMPAIGN_TEMPLE_FAN_ANGLES = ((0,), (-9, 9), (-16, 0, 16))
TEMPLE_RIFT_HP_RATIO = 2
TEMPLE_WORM_HP_RATIO = .30
TRENCH_FAN_ANGLES = ((-16, 16), (-20, 0, 20), (-24, -8, 8, 24))
CAMPAIGN_BOSS_SKILL_DAMAGE = {'abyss_rush': (2, 3, 4), 'niu_slam': (1, 1, 2),
                              'orochi_hazard': (1, 2, 2)}
CAMPAIGN_OROCHI_SIDE_INTERVAL_MS = (22000, 15000, 9500)
CAMPAIGN_BOSS_HP = ((20, 30, 40), (30, 40, 60), (40, 60, 80), (60, 80, 110),
                    (80, 110, 140), (100, 140, 180), (120, 170, 220), (140, 200, 260),
                    (160, 230, 300), (180, 260, 340), (200, 280, 370), (220, 300, 400))
WHALE_MINIONS = {
    'damage_ratio': (1.0, .85, .70),
    'infinite_damage_ratio': 1.25,
    'spawn_ms': (2300, 2000, 1750),
    'batch_steps_ms': (2000, 14000, 30000),
    'alive_cap': (5, 7, 9),
    'crossing_ms': (6700, 6200, 6300),
    'campaign_speed_mult': .64,
    'opening_ms': (2200, 1850, 1550),
    'attack_ms': ((3500, 4400), (3000, 3850), (2550, 3350)),
    'skill_gap_ms': (2000, 1650, 1350),
    'volley_cap': (1, 1, 1),
    'trial_spawn_ms': 4600,
    'trial_alive_cap': 2,
}
CAMPAIGN_WHALE_INTERRUPT_CAP = (8, 10, 12)
CAMPAIGN_BOSS_ATTACK_MS = ((5400, 4500, 3900), (5200, 4300, 3700), (5000, 4100, 3500),
                           (4800, 3900, 3300), (4600, 3700, 3100), (4400, 3500, 3000),
                           (6800, 5500, 4500), (5000, 3900, 3100), (5900, 4700, 3600),
                           (6100, 4900, 3800), (5900, 4800, 3800), (6800, 5800, 4800))
CAMPAIGN_REINFORCEMENT_MS = ((0, 0, 0), (5500, 5000, 4600), (5100, 4600, 4100),
                             (4800, 4300, 3900), (4500, 4000, 3600), (4800, 4200, 3700),
                             (4800, 4300, 3800), (5200, 4600, 4000), (6800, 5800, 4800), (7200, 6200, 5100), (0, 0, 0), (0, 0, 0))
CAMPAIGN_REINFORCEMENT_CAP = ((0, 0, 0), (1, 1, 2), (1, 2, 2), (1, 2, 2),
                              (2, 2, 3), (2, 2, 3), (2, 2, 3), (1, 2, 2), (1, 1, 2), (1, 1, 2), (0, 0, 0), (0, 0, 0))
CAMPAIGN_LARGE_CHANCE = (0, 0.08, 0.12, 0.14, 0.16, 0.16, 0.18, 0.18, 0, 0, 0, 0)
CAMPAIGN_SPEED = (1.00, 1.03, 1.06, 1.09, 1.12, 1.15, 1.18, 1.20, 1.21, 1.22, 1.23, 1.20)
CAMPAIGN_REWARDS = (8, 12, 16, 20, 24, 24, 30, 0, 34, 38, 40, 0)
CAMPAIGN_WEAPON_PRICES = {'pistol': (0, 0, 0), 'rifle': (8, 10, 12),
                          'shotgun': (12, 14, 16), 'sniper': (16, 18, 20)}
CAMPAIGN_CHARACTER_PRICES = {'ice': (22, 26, 30), 'fire': (26, 30, 34),
                             'water': (28, 32, 36), 'radiation': (30, 34, 38)}
# 所有模式共用裸装武器伤害，散弹为每颗伤害。基础射击间隔为 WEAPON_DEFS.fire_rate（ms）。
CAMPAIGN_BULLET_DAMAGE = {'pistol': 1, 'rifle': 1, 'shotgun': 1, 'sniper': 3}
CAMPAIGN_BULLET_SPEED_MULT = 0.9
SKILL_DAMAGE = {'grenade': 3, 'grenade_boss': 3, 'fireball': 3, 'fire_rocket': 2,
                'ice_ball': 2, 'lightning': 2, 'magnetic_storm': 3, 'infinite_storm': 3}
CAMPAIGN_CAST_DAMAGE_CAP = {'fireball': 5, 'ice_ball': 5}
DAMAGE_UPGRADE_COST = 200
DAMAGE_UPGRADE_PERCENT = 10
SUBMARINE_PURCHASE_COSTS = (25, 50, 75, 100)
SUBMARINE_BASE_COST = SUBMARINE_PURCHASE_COSTS[0]
CHARACTER_SKILL_DAMAGE_PER_LEVEL = 0.20
WEAPON_UPGRADE_LIMIT = 3
PISTOL_SPEED_BONUS = 0.20
PISTOL_DAMAGE_BONUS = 0.20
PISTOL_DUAL_SHOT_DAMAGE_MULT = 0.80
RIFLE_DAMAGE_PER_LEVEL = 0.10
RIFLE_SPEED_PER_LEVEL = 0.10
RIFLE_RED_CHANCES = (0.10, 0.15, 0.20)
RIFLE_BLAST_RADIUS = 100
SHOTGUN_DAMAGE_PER_LEVEL = 0.25
SHOTGUN_EXTRA_CHANCES = (0.20, 0.25, 0.30)
SHOTGUN_MAX_CENTER_DAMAGE_SHARE = 0.60
SNIPER_DAMAGE_PER_LEVEL = 1
SNIPER_MISSILE_INTERVAL = 4
SNIPER_MISSILE_DAMAGE = (4, 5, 6)
SNIPER_MISSILE_RADIUS = 64
SNIPER_SUBMISSILE_DAMAGE_MULT = 0.20
SNIPER_RETURN_DAMAGE_MULT = 0.50
PISTOL_TEAM_UPGRADE_DESCRIPTIONS = (
    '继承队伍其他武器的最高强化等级',
    f'Lv.1 攻速 +{PISTOL_SPEED_BONUS:.0%}',
    f'Lv.2 伤害 +{PISTOL_DAMAGE_BONUS:.0%}',
    f'Lv.3 纵向双发，每发为 Lv.2 伤害的 {PISTOL_DUAL_SHOT_DAMAGE_MULT:.0%}',
)
WEAPON_UPGRADE_DESCRIPTIONS = {
    'pistol': ('手枪不可强化',),
    'rifle': (
        f'每级伤害 +{RIFLE_DAMAGE_PER_LEVEL:.0%}、射速 +{RIFLE_SPEED_PER_LEVEL:.0%}',
        '各级爆炸红弹概率 ' + '/'.join(f'{chance:.0%}' for chance in RIFLE_RED_CHANCES),
    ),
    'shotgun': (
        f'每级散射伤害 +{SHOTGUN_DAMAGE_PER_LEVEL:.0%}，强化会集中中央弹丸伤害',
        '各级四发散射概率 ' + '/'.join(f'{chance:.0%}' for chance in SHOTGUN_EXTRA_CHANCES),
    ),
    'sniper': (
        f'每级普弹伤害 +{SNIPER_DAMAGE_PER_LEVEL:g}',
        f'每 {SNIPER_MISSILE_INTERVAL} 发一枚追踪导弹，分裂导弹回中原目标时伤害较低',
        '导弹基础伤害 ' + '/'.join(f'{damage:g}' for damage in SNIPER_MISSILE_DAMAGE),
    ),
}

# 无限模式首轮首领参数，按关卡顺序排列。巨鲸的数值为外场本体的最大生命。
INFINITE_BOSS_HP = (70, 100, 150, 200, 260, 340, 400, 460, 540, 620, 700, 800)
INFINITE_BOSS_ATTACK_MS = (4200, 4000, 3800, 3600, 3500, 3450, 3400, 3350, 3300, 3200, 3100, 3100)
# 补偿首领体型、可持续命中的时间与回轮招式的差异。
INFINITE_BOSS_DAMAGE_TAKEN = {
    'boss_zongzong': .95, 'boss_mecha_lizard': .85,
    'boss_shieldfish': .95, 'boss_orochi': .95,
}
INFINITE_RETURN_BOSS_DAMAGE_TAKEN = {
    'boss_lobster': .80, 'boss_crab': .75, 'boss_octopus': .85, 'boss_shark': .80,
    'boss_dragon': .85, 'boss': .90, 'boss_niu': .90, 'boss_zongzong': .95,
    'boss_mecha_lizard': .75, 'boss_shieldfish': .85, 'boss_orochi': .90,
}
INFINITE_LATE_BOSS_DAMAGE_TAKEN = {'boss_lobster': .85, 'boss_crab': .80}
INFINITE_BOSS_AIMED_FANS = {
    'boss_lobster': (4.8, (-16, 0, 16)),
    'boss_crab': (5.0, (-18, 0, 18)),
    'boss_shark': (5.1, (-22, 0, 22)),
    'boss_dragon': (5.1, (-22, 0, 22)),
    'boss_niu': (4.8, (-19, 0, 19)),
}
INFINITE_REINFORCEMENT_MS = (4400, 4150, 3850, 3650, 3450, 3450, 3500, 3600, 4000, 0, 0, 0)
INFINITE_REINFORCEMENT_CAP = (2, 2, 2, 3, 3, 3, 3, 3, 2, 0, 0, 0)
INFINITE_PROGRESSION = {
    'boss_hp_repeat_bonus': 50,
    'boss_hp_per_chapter': 50,
    'boss_attack_step_ms': 20,
    'boss_attack_min_ms': 1950,
    'boss_signature_repeat_ms': 9400,
    'boss_signature_step_ms': 80,
    'boss_signature_min_ms': 7200,
    'classic_boss_move_start': 0.60,
    'classic_boss_move_per_chapter': 0.02,
    'classic_boss_move_max': 0.96,
    'orochi_head_health_cap': 420,
    'orochi_head_health_per_round': 50,
    'orochi_head_health_max': 560,
    'reinforcement_step_ms': 30,
    'reinforcement_repeat_ms': 3600,
    'reinforcement_min_ms': 2100,
    'reinforcement_extra_cap': 2,
    'enemy_hp_start_bonus': 1,
    'enemy_hp_first_round_every': 2,
    'enemy_hp_later_every': 4,
    'enemy_attack_step_ms': 25,
    'enemy_attack_max_reduction_ms': 600,
    'enemy_special_opening_reduction_ms': 200,
    'enemy_move_start': 1.20,
    'enemy_move_per_chapter': 0.01,
    'enemy_move_max': 1.45,
    'zong_spawn_chance': 0.05,
    'large_spawn_chance': 0.16,
    'fast_spawn_chance': 0.12,
    'wave_spawn_start_ms': 1150,
    'wave_spawn_step_ms': 30,
    'wave_spawn_min_ms': 600,
}
