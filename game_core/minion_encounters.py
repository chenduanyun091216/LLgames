"""Movement and group attacks for campaign and infinite-mode minions."""
from dataclasses import dataclass
import math

from . import config
from .entities import Enemy
from .ocean_skills import OceanSkillShot, rush_strike_pose


def rush_destination(enemy, skill, target, *, player_bounds=None):
    """Lock a dodgeable destination when the charge is advertised."""
    if skill['action'] == 'dive':
        return enemy.x, min(config.GAME_AREA_BOTTOM - enemy.h, enemy.y + config.SCREEN_HEIGHT * .47)
    x, y = enemy.rect().center
    target_box = target.rect()
    dx, dy = target_box.centerx - x, target_box.centery - y
    distance = max(1, math.hypot(dx, dy))
    horizontal_contact = (enemy.w + target_box.w) * .5 / max(.001, abs(dx / distance))
    vertical_contact = (enemy.h + target_box.h) * .5 / max(.001, abs(dy / distance))
    # A diagonal approach needs room for both rectangular hitboxes.
    separation = min(horizontal_contact, vertical_contact) + 9
    travel = max(0, distance - separation)
    left, right = enemy.horizontal_limits(player_bounds)
    return (max(left, min(right, enemy.x + dx * travel / distance)),
            max(enemy.ENTRY_END_Y, min(config.GAME_AREA_BOTTOM - enemy.h, enemy.y + dy * travel / distance)))


def start_rush(enemy, skill, now):
    x, y = enemy.ocean_dash_target
    travel = math.dist((enemy.x, enemy.y), (x, y))
    duration = max(115, math.ceil(travel / skill['speed'] * 1000 / config.FPS))
    enemy.ocean_dash = (enemy.x, enemy.y, x, y, now, now + duration)
    enemy.ocean_dash_target = None


def advance_rush(enemy, now):
    sx, sy, tx, ty, start, end = enemy.ocean_dash
    progress = min(1., (now - start) / (end - start))
    enemy.x = sx + (tx - sx) * progress
    enemy.y = sy + (ty - sy) * progress
    if now < end:
        return ()
    enemy.ocean_dash = None
    enemy.ocean_action_until = now + 550
    skill = config.REGIONAL_MINION_SKILLS[enemy.edef['key']]
    if skill['action'] == 'dive':
        return ()
    (x, y), size = rush_strike_pose(enemy, enemy.rect().center, skill['shape'])
    shot = OceanSkillShot(x, y, enemy.special_aim, 0, 'strike', skill['shape'], skill['color'], size=size)
    return (shot,)


def spawn_hermit_partner(enemy, now, *, player_bounds=None):
    partner = Enemy(enemy.edef)
    partner.max_hp = enemy.max_hp
    partner.speed = enemy.speed
    partner.last_attack_time = enemy.last_attack_time
    partner.attack_interval = enemy.attack_interval + 560
    partner.attack_interval_min = enemy.attack_interval_min
    partner.attack_interval_max = enemy.attack_interval_max
    partner.haste_pending = enemy.haste_pending = False
    left, right = enemy.horizontal_limits(player_bounds)
    gap = min(enemy.w * 2.06, (right - left) * .78)
    center = max(left + gap / 2, min(right - gap / 2, enemy.x))
    enemy.x, partner.x = center - gap / 2, center + gap / 2
    partner.y = enemy.y
    enemy.trench_guard_until = partner.trench_guard_until = now + 3600
    enemy.trench_partner, partner.trench_partner = partner, enemy
    return partner


@dataclass
class TrenchCombGroup:
    gold: int
    rewarded: bool = False
    leaked: bool = False


def divide_trench_comb(enemy, now, *, player_bounds=None):
    # The first defeated copy advances the wave once and drops the group's single coin.
    group = TrenchCombGroup(enemy.gold_value)
    left, right = enemy.horizontal_limits(player_bounds)
    gap = min(enemy.w * 1.06, (right - left) * .42)
    center = max(left + gap, min(right - gap, enemy.x))
    enemy.x = center
    enemy.trench_comb_group = group
    enemy.attack_interval = 820
    clones = []
    for lane, offset in ((-1, 1360), (1, 1900)):
        clone = Enemy(enemy.edef)
        clone.trench_comb_group = group
        clone.set_size_scale(enemy.size_scale)
        clone.breath_start_time = enemy.breath_start_time
        clone.max_hp = enemy.max_hp
        clone.damage_taken = enemy.damage_taken + enemy.burn_hits
        clone.speed = enemy.speed
        clone.x, clone.y = center + lane * gap, enemy.y
        clone.last_attack_time = now
        clone.attack_interval = offset
        clone.attack_interval_min = enemy.attack_interval_min
        clone.attack_interval_max = enemy.attack_interval_max
        clones.append(clone)
    return clones


def trench_shield_links(enemies, now):
    for enemy in enemies:
        partner = getattr(enemy, 'trench_partner', None)
        if partner is not None and enemy.x < partner.x and enemy.trench_shielded(now):
            yield enemy.rect().center, partner.rect().center


def hits_trench_shield(enemies, shot, start, now, *, links=None):
    if links is None:
        links = tuple(trench_shield_links(enemies, now))
    if not links:
        return False
    coverage = shot.rect()
    previous = coverage.copy()
    previous.center = round(start[0]), round(start[1])
    swept = coverage.union(previous).inflate(10, 10)
    return any(swept.clipline(left, right) for left, right in links)

