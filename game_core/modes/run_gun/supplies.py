"""Crew rescue sites and the limited auxiliary fire issued on each route."""
import math
from dataclasses import dataclass

from ... import config
from ...combat_stats import attack_credit
from ...entities import Bullet
from .skills import FLIGHT
from .stage import RESCUE_BERTHS
from .tactical import ARC, MAGNET, SAW, SWARM, launch


@dataclass(frozen=True)
class CrewSupply:
    crew: str
    ammo: str
    charges: int
    sites: tuple
    character: str
    color: tuple
    special: str | None = None


CREW_SUPPLIES = (
    CrewSupply('船员', '扇射弹', 12, RESCUE_BERTHS[0], 'fisher', (255, 189, 82)),
    CrewSupply('技师', '穿甲弹', 8, RESCUE_BERTHS[1], 'fire', (110, 241, 218)),
    CrewSupply('潜水员', '爆破弹', 8, RESCUE_BERTHS[2], 'ice', (255, 150, 91)),
    CrewSupply('船坞电工', '导链电钉', 10, RESCUE_BERTHS[3], 'radiation', ARC, 'arc_bolt'),
    CrewSupply('冰壁斥候', '回旋锯', 8, RESCUE_BERTHS[4], 'ice', SAW, 'return_saw'),
    CrewSupply('司炉员', '磁吸爆弹', 8, RESCUE_BERTHS[5], 'fire', MAGNET, 'magnet_shell'),
    CrewSupply('灯塔守望员', '蜂群拦截弹', 8, RESCUE_BERTHS[6], 'fisher', SWARM, 'swarm_pod'),
    CrewSupply('泵站技师', '磁吸爆弹', 8, RESCUE_BERTHS[7], 'fire', MAGNET, 'magnet_shell'),
    CrewSupply('神殿勘探员', '导链电钉', 10, RESCUE_BERTHS[8], 'water', ARC, 'arc_bolt'),
    CrewSupply('升降站调度员', '蜂群拦截弹', 8, RESCUE_BERTHS[9], 'radiation', SWARM, 'swarm_pod'),
    CrewSupply('菌林采样员', '回旋锯', 8, RESCUE_BERTHS[10], 'water', SAW, 'return_saw'),
    CrewSupply('云端领航员', '蜂群拦截弹', 10, RESCUE_BERTHS[11], 'fire', SWARM, 'swarm_pod'),
)


def fire_support(actor, muzzle, bearing, now):
    """Spend one charge per trigger, regardless of how many pellets the base gun fires."""
    if not actor.support_ammo:
        return
    actor.support_ammo -= 1
    supply = CREW_SUPPLIES[actor.stage]
    credit = attack_credit(actor.player, actor.player.character)
    if supply.special:
        launch(actor, supply.special, muzzle, bearing)
        return
    if actor.stage == 2:
        heading = math.radians(bearing)
        speed = FLIGHT['fire_rocket']
        actor.effects.append(['fire_rocket', *muzzle, math.sin(heading) * speed,
                              -math.cos(heading) * speed, actor.tick, credit])
        return

    if actor.stage == 0:
        weapon, offsets, damage, speed, lifetime = 'shotgun', (-13, 13), 1, 14, 800
    else:
        weapon, offsets, damage, speed, lifetime = 'sniper', (0,), 2, 21, 1250
    for offset in offsets:
        shot = Bullet(*muzzle, config.WEAPON_DEFS[weapon], weapon, angle=bearing + offset)
        shot.pierces_one_enemy = actor.stage == 1
        shot.combat_credit = credit
        shot.damage, shot.speed = damage, speed
        shot.color, shot.radius = CREW_SUPPLIES[actor.stage].color, 6
        shot.spawn_time, shot.max_lifetime = now, lifetime
        actor.bullets.append(shot)
