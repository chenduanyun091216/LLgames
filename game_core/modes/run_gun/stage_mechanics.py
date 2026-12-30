"""Distinct mainline gameplay mechanics and Heavy Weapon definitions for all 12 stages."""
from dataclasses import dataclass
import math

import pygame

from ... import config
from ...combat_stats import attack_credit
from ...entities import Bullet


@dataclass(frozen=True)
class StageMechanic:
    name: str
    badge: str
    vehicle_name: str | None = None
    vehicle_span: tuple[int, int] | None = None
    gravity_scale: float = 1.0
    friction_scale: float = 1.0
    wind_vx: float = 0.0
    fire_damage_mult: float = 1.0
    event_kind: str | None = None  # 'surge_current', 'lightning', 'rockfall', 'updraft', 'bounce_pad'


@dataclass(frozen=True)
class DifficultySpec:
    key: str
    label: str
    max_hp: int
    retries: int
    hurt_iframes: int
    mob_hp_mult: float
    boss_hp_mult: float
    stage_hp_ramp: float
    fire_cycle_mult: float
    keep_weapons_on_death: bool
    checkpoint_heal: bool
    score_mult: float
    stage_fire_ramp: float = 0.008
    boss_med_interval: tuple[int, int] = (540, 840)


# Smooth industrial-grade difficulty curve across Stages 1-12 (no sudden spikes):
# - Easy:   +2.8% HP/stage & -0.5% fire interval/stage -> ~+38% total pressure by Stage 12 (~3.0%/stage)
# - Medium: +3.5% HP/stage & -0.8% fire interval/stage -> ~+52% total pressure by Stage 12 (~3.9%/stage)
# - Hard:   +4.0% HP/stage & -1.0% fire interval/stage -> ~+62% total pressure by Stage 12 (~4.5%/stage)
RUN_GUN_DIFFICULTY = {
    'easy': DifficultySpec(
        'easy', '简单', max_hp=6, retries=5, hurt_iframes=84,
        mob_hp_mult=0.82, boss_hp_mult=0.80, stage_hp_ramp=0.028,
        fire_cycle_mult=1.18, keep_weapons_on_death=True,
        checkpoint_heal=True, score_mult=0.85,
        stage_fire_ramp=0.005, boss_med_interval=(420, 660),
    ),
    'medium': DifficultySpec(
        'medium', '标准', max_hp=5, retries=4, hurt_iframes=72,
        mob_hp_mult=1.00, boss_hp_mult=1.00, stage_hp_ramp=0.035,
        fire_cycle_mult=1.00, keep_weapons_on_death=False,
        checkpoint_heal=True, score_mult=1.00,
        stage_fire_ramp=0.008, boss_med_interval=(540, 840),
    ),
    'hard': DifficultySpec(
        'hard', '困难', max_hp=4, retries=3, hurt_iframes=58,
        mob_hp_mult=1.18, boss_hp_mult=1.20, stage_hp_ramp=0.040,
        fire_cycle_mult=0.88, keep_weapons_on_death=False,
        checkpoint_heal=False, score_mult=1.35,
        stage_fire_ramp=0.010, boss_med_interval=(660, 960),
    ),
}
DIFFICULTY_ORDER = ('easy', 'medium', 'hard')
EXTRA_LIFE_SCORE = 5000


def difficulty_spec(name):
    return RUN_GUN_DIFFICULTY.get(name, RUN_GUN_DIFFICULTY['medium'])


STAGE_MECHANICS = (
    StageMechanic('甲板重炮战', '破坏货箱 · 两栖炮车', '两栖炮车', (9800, 11600)),
    StageMechanic('轨道爆破战', '连锁油桶 · 轨道车', '冲锋轨道车', (2758, 4430)),
    StageMechanic('暗流突围战', '暗流涌动 · 潜航甲', '潜航装甲', (11100, 12900), event_kind='surge_current'),
    StageMechanic('潮蚀高台战', '涨潮导电 · 高台路线', None, None, event_kind='surge_current'),
    StageMechanic('极寒滑行战', '冰面惯性 · 雪地战车', '雪地战车', (10500, 12750), friction_scale=0.78),
    StageMechanic('列车顶棚战', '高速驰骋 · 装甲机车', '装甲机车', (11450, 13850), wind_vx=0.0),
    StageMechanic('雷暴灯塔战', '落雷预警 · 引雷轰敌', None, None, event_kind='lightning'),
    StageMechanic('地热熔岩战', '火山爆发 · 地震裂缝 · 岩浆坑', None, None, fire_damage_mult=1.25),
    StageMechanic('神殿沙遗战', '流沙脆桥 · 滚石裂缝 · 深水潭', None, None, gravity_scale=0.82),
    StageMechanic('深渊机关战', '机械盾牌 · 机械钩爪 · 射击开关', '破甲机甲', (13500, 15650), event_kind='rockfall'),
    StageMechanic('菌林丛林战', '弹跳菌伞 · 深潭泥沼 · 荆棘藤梯', None, None, event_kind='bounce_pad'),
    StageMechanic('云端沙岩战', '断崖脆桥 · 上升气流 · 浮空强袭', '浮空强袭艇', (14650, 16950), gravity_scale=0.86, event_kind='updraft'),
)


@dataclass(frozen=True)
class HeavyWeaponDef:
    code: str
    name: str
    ammo: int
    color: tuple[int, int, int]
    cooldown_ms: int
    damage: float
    speed: float
    spread: tuple[float, ...]
    explosive: bool = False
    pierce: bool = False


HEAVY_WEAPONS = {
    'H': HeavyWeaponDef('H', '连发核心[H]', 42, (255, 214, 96), 115, 1.0, 15.0, (-8, 8)),
    'R': HeavyWeaponDef('R', '高爆弹头[R]', 16, (255, 122, 74), 340, 2.8, 11.5, (0,), explosive=True),
    'F': HeavyWeaponDef('F', '烈焰改装[F]', 28, (255, 152, 68), 180, 1.4, 10.5, (-13, 13), explosive=True),
    'L': HeavyWeaponDef('L', '贯穿增幅[L]', 20, (124, 232, 255), 210, 2.2, 19.5, (0,), pierce=True),
}

LOOT_ORDER = ('H', 'R', 'F', 'L', 'MED', 'GOLD')


@dataclass(frozen=True)
class AirBuffDef:
    code: str
    name: str
    short: str
    duration_ms: int
    color: tuple[int, int, int]
    accent: tuple[int, int, int]


AIR_BUFFS = {
    'NOVA': AirBuffDef('NOVA', '星穹双翼', '星翼', 10000, (112, 224, 255), (192, 132, 255)),
    'PRISM': AirBuffDef('PRISM', '棱镜折光', '棱镜', 10000, (108, 252, 224), (255, 224, 128)),
    'OVERDRIVE': AirBuffDef('OVERDRIVE', '量子超频', '超频', 10000, (255, 206, 92), (210, 118, 255)),
    'AEGIS': AirBuffDef('AEGIS', '星盾力场', '星盾', 12000, (114, 248, 196), (220, 255, 246)),
    'METEOR': AirBuffDef('METEOR', '轨道陨星', '陨星', 10000, (255, 118, 82), (255, 222, 126)),
}
AIR_BUFF_ORDER = ('NOVA', 'PRISM', 'OVERDRIVE', 'AEGIS', 'METEOR')


def stage_mechanic(stage):
    return STAGE_MECHANICS[stage % len(STAGE_MECHANICS)]


def active_air_buff(actor, now):
    code = getattr(actor, 'air_buff', None)
    if code in AIR_BUFFS and now < getattr(actor, 'air_buff_until', 0):
        return code
    return None


def weapon_fire_rate_bonus(actor, now):
    """Combined additive fire-rate multiplier from heavy core [H] and aerial OVERDRIVE."""
    mult = 1.0
    if getattr(actor, 'heavy_weapon', None) == 'H' and getattr(actor, 'heavy_ammo', 0) > 0:
        mult *= 1.20
    if active_air_buff(actor, now) == 'OVERDRIVE':
        mult *= 1.30
    return mult


def apply_heavy_augmentation(actor, muzzle, bearing, base_shots, now):
    """Augment the player's current weapon instead of replacing it. Returns True if consumed."""
    code = getattr(actor, 'heavy_weapon', None)
    ammo = getattr(actor, 'heavy_ammo', 0)
    if not code or ammo <= 0 or code not in HEAVY_WEAPONS:
        return False
    spec = HEAVY_WEAPONS[code]
    actor.heavy_ammo -= 1
    if actor.heavy_ammo <= 0:
        actor.heavy_weapon = None
    credit = attack_credit(actor.player, actor.player.character)
    mech = stage_mechanic(actor.stage)
    dmg = spec.damage * (mech.fire_damage_mult if code in ('R', 'F') else 1.0)
    # Enhance the base weapon's own rounds so shotgun/sniper/rifle keep all their identity and get stronger.
    for shot in base_shots:
        if code == 'R':
            shot.damage *= 1.25
        elif code == 'F':
            shot.rifle_explosive = True
            shot.shatters_ice = True
        elif code == 'L':
            shot.pierces_one_enemy = True
            shot.shatters_ice = True
            shot.speed *= 1.15
    # Layer extra signature projectiles on top of the base weapon.
    for offset in spec.spread:
        extra = Bullet(*muzzle, config.WEAPON_DEFS['rifle'], 'rifle', actor.player.character, angle=bearing + offset)
        extra.x, extra.y = muzzle
        extra.speed = spec.speed
        extra.damage = dmg
        extra.color = spec.color
        extra.radius = 11 if spec.explosive else (9 if spec.pierce else 6)
        extra.rifle_explosive = spec.explosive
        extra.pierces_one_enemy = spec.pierce
        extra.shatters_ice = code in ('R', 'F', 'L')
        extra.combat_credit = credit
        extra.spawn_time = now
        extra.max_lifetime = 1400
        actor.bullets.append(extra)
    return True


def fire_heavy_weapon(actor, muzzle, bearing, now):
    """Backward-compatible helper retained for external callers."""
    return apply_heavy_augmentation(actor, muzzle, bearing, (), now)


def apply_air_buff_fire(actor, muzzle, bearing, base_shots, now):
    """Apply Contra-style aerial supply pod effects on top of every normal shot."""
    code = active_air_buff(actor, now)
    if not code:
        return
    spec = AIR_BUFFS[code]
    credit = attack_credit(actor.player, actor.player.character)
    if code == 'AEGIS':
        for shot in base_shots:
            shot.damage *= 1.15
        return
    if code == 'NOVA':
        # Twin orbital drones fire homing plasma bolts alongside the base weapon.
        phase = actor.tick * 0.14
        for sign in (-1, 1):
            ox = actor.x + math.cos(phase + (0 if sign > 0 else math.pi)) * 28
            oy = actor.y - 42 + math.sin(phase * 2 + (0 if sign > 0 else math.pi)) * 10
            bolt = Bullet(ox, oy, config.WEAPON_DEFS['sniper'], 'sniper', actor.player.character,
                          angle=bearing + sign * 8)
            bolt.x, bolt.y = ox, oy
            bolt.speed = 11.5
            bolt.damage = 0.9
            bolt.color = spec.color if sign > 0 else spec.accent
            bolt.radius = 8
            bolt.sniper_missile = True
            bolt.shatters_ice = True
            bolt.combat_credit = credit
            bolt.spawn_time = now
            bolt.max_lifetime = 1500
            bolt.air_art = code
            actor.bullets.append(bolt)
        return
    if code == 'PRISM':
        # Refract two extra piercing prismatic beams on every shot and boost base rounds.
        for shot in base_shots:
            shot.pierces_one_enemy = True
        for idx, offset in enumerate((-11, 11)):
            beam = Bullet(*muzzle, config.WEAPON_DEFS['rifle'], 'rifle', actor.player.character,
                          angle=bearing + offset)
            beam.x, beam.y = muzzle
            beam.speed = 17.5
            beam.damage = 0.85
            beam.color = spec.color if idx == 0 else spec.accent
            beam.radius = 8
            beam.pierces_one_enemy = True
            beam.shatters_ice = True
            beam.combat_credit = credit
            beam.spawn_time = now
            beam.max_lifetime = 1350
            beam.air_art = code
            actor.bullets.append(beam)
        return
    if code == 'OVERDRIVE':
        # Add a crackling high-velocity piercing arc round on every trigger.
        arc = Bullet(*muzzle, config.WEAPON_DEFS['rifle'], 'rifle', actor.player.character, angle=bearing)
        arc.x, arc.y = muzzle
        arc.speed = 21.0
        arc.damage = 0.8
        arc.color = spec.accent
        arc.radius = 8
        arc.pierces_one_enemy = True
        arc.combat_credit = credit
        arc.spawn_time = now
        arc.max_lifetime = 1100
        arc.air_art = code
        actor.bullets.append(arc)
        return
    if code == 'METEOR':
        actor.air_shot_count = getattr(actor, 'air_shot_count', 0) + 1
        if actor.air_shot_count % 4 != 0:
            return
        # Call down a fiery orbital plasma meteor onto the nearest visible enemy (or ahead of player).
        targets = [box for _, _, box in actor.enemy_targets(actor.x + actor.facing * 240, 420)]
        target_box = min(targets, key=lambda b: abs(b.centerx - actor.x), default=None)
        tx = float(target_box.centerx) if target_box is not None else max(40.0, min(actor.length - 40.0, actor.x + actor.facing * 260))
        ty = float(target_box.centery) if target_box is not None else float(actor.terrain.floor_y(tx))
        start_x = tx - actor.facing * 120.0
        start_y = 14.0
        dx, dy = tx - start_x, ty - start_y
        dist = max(1.0, math.hypot(dx, dy))
        meteor = Bullet(start_x, start_y, config.WEAPON_DEFS['sniper'], 'sniper', 'fire',
                        angle=math.degrees(math.atan2(dx, -dy)))
        meteor.x, meteor.y = start_x, start_y
        meteor.speed = 19.0
        meteor.damage = 2.4
        meteor.color = spec.color
        meteor.radius = 15
        meteor.rifle_explosive = True
        meteor.shatters_ice = True
        meteor.combat_credit = credit
        meteor.spawn_time = now
        meteor.max_lifetime = max(400, int(dist / 19.0 * 1000 / 60) + 350)
        meteor.air_art = code
        actor.bullets.append(meteor)


def _push_actor_x(actor, delta):
    """Horizontally displace an actor while respecting solid cover walls, gates, and bounds."""
    if not delta:
        return
    old_x = actor.x
    new_x = max(14.0, min(actor.length - 14.0, old_x + delta))
    crouching = getattr(actor, 'crouching', False) and actor.grounded
    height = (54 if crouching else 84) if actor.mech is not None else (26 if crouching else 54)
    half_w = 24 if actor.mech is not None else 14
    for wall in actor.encounter.cover:
        if actor.y <= wall.top or actor.y - height >= wall.bottom:
            continue
        if old_x + half_w <= wall.left < new_x + half_w:
            new_x = float(wall.left - half_w)
        elif old_x - half_w >= wall.right > new_x - half_w:
            new_x = float(wall.right + half_w)
    operation = actor.mission.operations.current
    if operation is not None and old_x <= operation.gate - 18 and new_x > operation.gate - 18:
        new_x = float(operation.gate - 18)
    actor.x = new_x


def step_stage_environment(actor, *, cooperative=False):
    """Apply stage-specific physics/environmental events directly on the mainline."""
    mech = stage_mechanic(actor.stage)
    tick = actor.tick
    # Stage 2/3: periodic tidal current push ONLY while actually swimming in water (never slide on dry ground)
    if mech.event_kind == 'surge_current':
        phase = (tick // 180) % 2
        if phase == 1 and getattr(actor, 'in_water', False) and not actor.on_ramp:
            _push_actor_x(actor, 0.85 if actor.stage == 2 else -0.65)
    # Stage 5: train roof slipstream
    if mech.wind_vx and not actor.grounded and not actor.climbing:
        _push_actor_x(actor, mech.wind_vx / 60)
    # Stage 10: bouncy fungal caps when landing on upper spans
    if mech.event_kind == 'bounce_pad' and actor.grounded and actor.support is not None and actor.pressed('jump'):
        actor.vy = -720.0
        actor.grounded = False
        actor.encounter.effect('evac_wave', (actor.x, actor.y), (118, 250, 208))
    # Stage 11: periodic updraft lift while airborne
    if mech.event_kind == 'updraft' and not actor.grounded and not actor.climbing:
        if (tick // 150) % 2 == 1 and actor.vy > -120:
            actor.vy -= 14.0
    # Note: Stage 6 lightning & Stage 9 rockfall are driven centrally by Encounter.advance()
    # so they trigger consistently in both solo and cooperative play and damage enemies too.
