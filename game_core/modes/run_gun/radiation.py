"""Directional laser fire and the orbiting dart shield for the evacuation mode."""
import math
from types import SimpleNamespace

import pygame

from ...entities import RadiationLaser, SpinningDarts
from ...render import Draw
from ...visuals import draw_electric_arc


LASER_DURATION = 4000
LASER_REACH = 480
LASER_TINT = (180, 137, 249)


class RadiationSkills:
    def __init__(self, actor):
        self.actor = actor
        self.clear()

    def clear(self):
        self.active_until = 0
        self.darts = None
        self.beam = None

    @property
    def laser_until(self):
        return self.active_until if self.actor.player.character == 'radiation' else 0

    def cast(self, kind, now):
        if kind == 'radiation_laser':
            self.active_until = now + LASER_DURATION
        else:
            self.darts = SpinningDarts(self.actor, 3000)
            self.darts.spawn_time = now

    def step(self, now, laser_muzzle):
        actor = self.actor
        encounter = actor.encounter
        self.beam = None
        if laser_muzzle is not None:
            self.beam = self.trace(laser_muzzle, actor.aim)
            if actor.player.can_shoot(now, interval_multiplier=.7):
                actor.player.last_shot_time = now
                encounter.effect('laser_hit', laser_muzzle)
                for kind, target, box in actor.bullet_targets(laser_muzzle[0], LASER_REACH + 92):
                    if kind != 'cover' and (hit := box.inflate(8, 8).clipline(*self.beam)):
                        actor.apply_shot_hit(kind, target, box, hit[0], 1.45, LASER_TINT, 'radiation')

        darts = self.darts
        if darts is None:
            return
        if not darts.released and darts.is_expired(now):
            darts.release(now)
            encounter.effect('dart_burst', (actor.x, actor.y - 30))
        darts.update(bounds=(actor.length, actor.HEIGHT))
        if darts.is_gone(now) or (darts.released and now - darts.release_time >= 1000):
            self.darts = None
            return
        for kind, target, box in actor.enemy_targets(actor.x, 800):
            if darts.hits(box, now) and darts.can_damage(target, now):
                actor.apply_shot_hit(kind, target, box, box.center, .45, (172, 247, 124), 'radiation')
        for shot in encounter.shots[:]:
            bx, by = shot[:2]
            if abs(bx - actor.x) < 730 and darts.hits(pygame.Rect(bx - 4, by - 4, 8, 8), now):
                encounter.shots.remove(shot)
                encounter.effect('cover', (bx, by), (205, 109, 246))

    def trace(self, start, aim):
        dx, dy = aim
        scale = LASER_REACH / math.hypot(dx, dy)
        end = start[0] + dx * scale, start[1] + dy * scale
        segments = (wall.clipline(start, end) for wall in self.actor.encounter.cover)
        impact = min((segment[0] for segment in segments if segment), key=lambda point: math.dist(start, point),
                     default=end)
        return start, impact

    def snapshot(self):
        darts = self.darts
        return (
            (self.active_until - LASER_DURATION, LASER_DURATION, 0, 0, 0, self.beam) if self.beam else None,
            (darts.spawn_time, darts.duration, darts.released, darts._fly_discs) if darts else None,
        )


def draw_radiation(target, x, y, payload, tick):
    laser_data, dart_data = payload
    now = tick * 1000 // 60
    owner = SimpleNamespace(x=x, y=y)
    if laser_data is not None:
        if len(laser_data) > 5:
            if laser_data[5] is not None:
                start, end = laser_data[5]
                Draw.line(target, (82, 47, 145), start, end, 16)
                Draw.line(target, LASER_TINT, start, end, 8)
                Draw.line(target, (239, 228, 255), start, end, 3)
                draw_electric_arc(target, start, end, (192, 157, 249), 220, now, thickness=2)
                Draw.circle(target, (235, 233, 254), start, 8)
        else:
            laser = RadiationLaser(owner, laser_data[1])
            laser.spawn_time, _, laser.last_whip_time, laser.swing_power, laser.swing_speed = laser_data
            laser.draw(target, now=now)
    if dart_data is not None:
        darts = SpinningDarts(owner, dart_data[1])
        darts.spawn_time, _, darts.released, darts._fly_discs = dart_data
        darts.draw(target, now=now)
