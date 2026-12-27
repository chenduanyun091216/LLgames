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


STAGE_MECHANICS = (
    StageMechanic('甲板重炮战', '破坏货箱 · 两栖炮车', '两栖炮车', (12100, 15100)),
    StageMechanic('轨道爆破战', '连锁油桶 · 轨道车', '冲锋轨道车', (2758, 4430)),
    StageMechanic('暗流突围战', '暗流涌动 · 潜航甲', '潜航装甲', (13500, 16600), event_kind='surge_current'),
    StageMechanic('潮蚀高台战', '涨潮导电 · 高台路线', None, None, event_kind='surge_current'),
    StageMechanic('极寒滑行战', '冰面惯性 · 雪地战车', '雪地战车', (15200, 18500), friction_scale=0.38),
    StageMechanic('列车顶棚战', '高速风压 · 装甲机车', '装甲机车', (16800, 20400), wind_vx=28.0),
    StageMechanic('雷暴灯塔战', '落雷预警 · 引雷轰敌', None, None, event_kind='lightning'),
    StageMechanic('地热熔岩战', '高温火伤+25% · 岩浆', None, None, fire_damage_mult=1.25),
    StageMechanic('神殿低重战', '低重力浮空 · 立体战', None, None, gravity_scale=0.82),
    StageMechanic('深渊落石战', '射碎落石 · 破甲机甲', '破甲机甲', (21200, 24600), event_kind='rockfall'),
    StageMechanic('菌林弹跳战', '弹跳菌伞 · 孢子连爆', None, None, event_kind='bounce_pad'),
    StageMechanic('云端气流战', '上升气流 · 浮空强袭', '浮空强袭艇', (23400, 27000), gravity_scale=0.86, event_kind='updraft'),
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


def step_stage_environment(actor, *, cooperative=False):
    """Apply stage-specific physics/environmental events directly on the mainline."""
    mech = stage_mechanic(actor.stage)
    tick = actor.tick
    # Stage 2/3: periodic tidal current push
    if mech.event_kind == 'surge_current':
        phase = (tick // 180) % 2
        if phase == 1 and actor.y > 385:
            actor.x = max(14, min(actor.length - 14, actor.x + (1.35 if actor.stage == 2 else -0.85)))
    # Stage 5: train roof slipstream
    if mech.wind_vx and not actor.grounded and not actor.climbing:
        actor.x = max(14, min(actor.length - 14, actor.x + mech.wind_vx / 60))
    # Stage 10: bouncy fungal caps when landing on upper spans
    if mech.event_kind == 'bounce_pad' and actor.grounded and actor.support is not None and actor.pressed('jump'):
        actor.vy = -720.0
        actor.grounded = False
        actor.encounter.effect('evac_wave', (actor.x, actor.y), (118, 250, 208))
    # Stage 11: periodic updraft lift while airborne
    if mech.event_kind == 'updraft' and not actor.grounded and not actor.climbing:
        if (tick // 150) % 2 == 1 and actor.vy > -120:
            actor.vy -= 14.0
    # Stage 6: periodic lightning strike telegraphs (damages enemies too!)
    if not cooperative and mech.event_kind == 'lightning' and tick > 180 and tick % 210 == 0:
        strike_x = max(200, min(actor.EXIT - 120, actor.x + 140 * actor.facing))
        floor_y = actor.terrain.floor_y(strike_x)
        actor.encounter.zones.append(['mortar', strike_x, floor_y, tick + 54, tick + 74, strike_x, 0])
        actor.encounter.effect('evac_warning', (strike_x, floor_y - 24), (255, 224, 110))
    # Stage 9: periodic falling rocks from ceiling (shootable or dodgeable)
    if not cooperative and mech.event_kind == 'rockfall' and tick > 160 and tick % 175 == 0:
        drop_x = max(200, min(actor.EXIT - 120, actor.x + 180))
        actor.encounter.shots.append([drop_x, 12.0, -0.4, 3.6, tick + 150, 2])  # Round.CAPSULE (breakable!)
