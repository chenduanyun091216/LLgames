"""Telegraphed attacks used by ordinary ocean enemies."""
import math
from functools import lru_cache

import pygame

from . import config
from .entities import BossProjectile
from .render import Draw


OCEAN_SHOT_RANGE = {'ink': 260, 'punch': 230}
_LIFETIME_MS = 6500


def _wave_offset(travel):
    return 10 * math.sin(travel / 27)


def _step_length(motion, speed, travel):
    if motion == 'ink':
        return speed * max(.4, 1 - travel / OCEAN_SHOT_RANGE['ink'])
    if motion == 'pearl':
        return speed * min(1, .55 + travel / 190)
    return speed


@lru_cache(maxsize=32)
def _shot_reach(motion, speed):
    if motion in OCEAN_SHOT_RANGE:
        return OCEAN_SHOT_RANGE[motion]
    ticks = config.FPS * _LIFETIME_MS // 1000
    if motion == 'pearl':
        travel = 0.
        for _ in range(ticks):
            travel += _step_length(motion, speed, travel)
        return travel
    return ticks * speed


def _launches(enemy, skill):
    for angle in skill['angles']:
        yield enemy.x, enemy.y + enemy.h - 8, enemy.special_aim + angle


def rush_endpoint(enemy, angle, distance, *, player_bounds=None):
    x, y = enemy.rect().center
    rad = math.radians(angle)
    x += math.sin(rad) * distance
    y += math.cos(rad) * distance
    left, right = enemy.horizontal_limits(player_bounds)
    return (max(left, min(right, round(x))),
            max(enemy.h // 2, min(config.GAME_AREA_BOTTOM - (enemy.h + 1) // 2 - 12, round(y))))


def make_ocean_shots(enemy, skill):
    shots = []
    for x, y, angle in _launches(enemy, skill):
        if 'motion' in skill:
            shot = OceanSkillShot(x, y, angle, skill['speed'], skill['motion'], skill['color'])
        else:
            shot = BossProjectile(x, y, angle, skill['speed'])
            shot.tint = skill['color']
        shots.append(shot)
    return shots


def draw_ocean_warning(surface, enemy, skill, now, *, player_bounds=None):
    motion = skill.get('motion', 'straight')
    color = skill['color']
    if motion == 'rush':
        body = enemy.rect()
        end = rush_endpoint(enemy, enemy.special_aim, skill['rush_distance'], player_bounds=player_bounds)
        Draw.line(surface, (30, 63, 72), body.center, end, 4)
        Draw.line(surface, color, body.center, end, 2)
        # Contact uses the entire rectangle, including its corners.
        body.center = end
        Draw.rect(surface, (30, 63, 72), body, 3)
        Draw.rect(surface, color, body, 2)
        return
    # Players can move onto the beach below GAME_AREA_BOTTOM. Keep the lanes
    # visible there too, and out of the side panels on a landscape phone.
    # Leave one pixel for the contrasting border of each stroke.
    arena = pygame.Rect(config.GAME_AREA_LEFT + 1, 0,
                        config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT - 2, config.SCREEN_HEIGHT)
    reach = _shot_reach(motion, skill['speed'])
    remaining = max(0, min(1, (enemy.special_attack_at - now) / skill['warning_ms']))
    radius = round(5 + remaining * enemy.w * .14)
    Draw.circle(surface, (*color, 235), (round(enemy.x), round(enemy.y + enemy.h - 8)), radius, 2)
    for x, y, angle in _launches(enemy, skill):
        rad = math.radians(angle)
        dx, dy = math.sin(rad), math.cos(rad)
        # Limit work to the visible ray. A wave may stray 10 px to either side.
        padding = 10 if motion == 'wave' else 0
        visible = arena.inflate(2 * padding, 2 * padding).clipline(
            (x, y), (x + dx * reach, y + dy * reach))
        if not visible:
            continue
        length = min(reach, math.ceil(math.dist((x, y), visible[1])) + 1)
        # Spread distant marks out to keep multi-lane attacks readable.
        spacing = 40 if length > 340 else 28
        for start in range(12, math.ceil(length), spacing):
            end = min(start + 14, length)
            sway1 = _wave_offset(start) if motion == 'wave' else 0
            sway2 = _wave_offset(end) if motion == 'wave' else 0
            a = (x + dx * start + dy * sway1, y + dy * start - dx * sway1)
            b = (x + dx * end + dy * sway2, y + dy * end - dx * sway2)
            dash = arena.clipline(a, b)
            if dash:
                Draw.line(surface, (30, 63, 72), *dash, 3)
                Draw.line(surface, color, *dash, 2)


class OceanSkillShot(BossProjectile):
    def __init__(self, x, y, angle, speed, motion, color):
        super().__init__(x, y, angle, speed)
        self.motion = motion
        self.max_lifetime = _LIFETIME_MS
        self.tint = color
        self.travel = 0.
        self.r = {'ink': 10, 'punch': 10, 'wave': 7}.get(motion, 8)

    def update(self, target_x=None, target_y=None):
        if config.game_ticks() - self.spawn_time >= self.max_lifetime:
            self.alive = False
            return
        step = _step_length(self.motion, self.speed, self.travel)
        distance = self.travel + step
        if self.motion in OCEAN_SHOT_RANGE and distance > OCEAN_SHOT_RANGE[self.motion]:
            self.alive = False
            return
        sway = _wave_offset(distance) - _wave_offset(self.travel) if self.motion == 'wave' else 0
        self.prev_x, self.prev_y = self.x, self.y
        self.travel = distance
        rad = math.radians(self.angle)
        dx, dy = math.sin(rad), math.cos(rad)
        self.x += dx * step + dy * sway
        self.y += dy * step - dx * sway
        if not (-self.r <= self.x <= config.SCREEN_WIDTH + self.r
                and -self.r <= self.y <= config.SCREEN_HEIGHT + self.r):
            self.alive = False

    def draw(self, surface):
        if self.motion == 'straight':
            super().draw(surface)
            return
        center = pygame.Vector2(self.x, self.y)
        forward = pygame.Vector2(0, 1).rotate(-self.angle)
        side = pygame.Vector2(forward.y, -forward.x)
        radius, color = self.r, self.tint
        if self.motion == 'ink':
            Draw.circle(surface, color, center, radius)
            Draw.circle(surface, (56, 34, 77), center, radius - 2)
            Draw.circle(surface, color, center - forward * 5 + side * 3, 3)
            Draw.circle(surface, color, center - forward * 13 - side * 3, 2)
        elif self.motion == 'pearl':
            Draw.circle(surface, (76, 68, 97), center, radius + 1)
            Draw.circle(surface, color, center, radius)
            Draw.circle(surface, (255, 254, 236), center + (-2, -3), 3)
        elif self.motion == 'punch':
            Draw.lines(surface, color, False, (center - forward * 5 - side * radius,
                       center + forward * 6, center - forward * 5 + side * radius), 4)
            Draw.lines(surface, (253, 242, 191), False, (center - forward * 8 - side * 5,
                       center - forward * 2, center - forward * 8 + side * 5), 2)
        else:  # A bright core inside the rippling outline of a wave.
            Draw.circle(surface, color, center, radius, 2)
            Draw.circle(surface, (255, 247, 213), center, 3)
            Draw.line(surface, color, center - side * 4, center + side * 4, 2)
