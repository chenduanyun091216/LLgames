"""The campaign's radiation abilities in the side-view world."""
import math
from types import SimpleNamespace

import pygame

from ...entities import RadiationLaser, SpinningDarts
from ...render import Draw
from ...visuals import draw_electric_arc


RADIATION_ACTIONS = {'laser': ('辐射激光', 'radiation_laser'), 'dart': ('飞镖', 'dart_shield')}


class RadiationSkills:
    def __init__(self, actor):
        self.actor = actor
        self.laser = None
        self.darts = None
        self.beam = None

    def cast(self, action):
        actor = self.actor
        if actor.player.character != 'radiation':
            return
        tick = actor.encounter.clock
        now = tick * 1000 // 60
        _, kind = RADIATION_ACTIONS[action]
        point = actor.x, actor.y - 30
        if action == 'laser' and self.laser is not None:
            self.laser.whip(now)
            actor.encounter.effect('laser', point)
            return
        if tick < actor.cast_ready.get(kind, 0):
            return
        actor.player.animation_skill = kind
        actor.player.animation_skill_at = now
        if action == 'laser':
            self.laser = RadiationLaser(actor, 4000)
            self.laser.spawn_time = now
            self.laser.damage_interval = 360
            self.beam = self.trace()
            actor.encounter.effect('laser', point)
            actor.cast_ready[kind] = tick + 18 * 60
        else:
            self.darts = SpinningDarts(actor, 3000)
            self.darts.spawn_time = now
            actor.encounter.effect('dart_cast', point)
            actor.cast_ready[kind] = tick + 14 * 60

    def step(self):
        actor = self.actor
        encounter = actor.encounter
        now = encounter.clock * 1000 // 60
        laser, darts = self.laser, self.darts
        if laser is not None and laser.is_expired(now):
            self.laser = laser = None
            self.beam = None
        if darts is not None:
            if not darts.released and darts.is_expired(now):
                darts.release(now)
                encounter.effect('dart_burst', (actor.x, actor.y - 30))
            darts.update(bounds=(actor.length, actor.HEIGHT))
            if darts.is_gone(now) or (darts.released and now - darts.release_time >= 1000):
                self.darts = darts = None
        if laser is None and darts is None:
            return
        self.beam = self.trace() if laser is not None else None
        for kind, target, box in actor.enemy_targets(actor.x, 800 if darts is not None else 515):
            damage = 0
            if self.beam is not None and box.inflate(18, 18).clipline(*self.beam) and laser.can_damage(target, now):
                damage += 1
            if darts is not None and darts.hits(box, now) and darts.can_damage(target, now):
                damage += .45
            if damage:
                apply_damage = encounter.damage if kind == 'unit' else actor.damage_crab
                apply_damage(target, damage, box.center, (172, 247, 124), 'radiation')
        if darts is not None:
            for shot in encounter.shots[:]:
                bx, by = shot[:2]
                if abs(bx - actor.x) < 730 and darts.hits(pygame.Rect(bx - 4, by - 4, 8, 8), now):
                    encounter.shots.remove(shot)
                    encounter.effect('cover', (bx, by), (205, 109, 246))

    def trace(self):
        actor = self.actor
        dx, dy = actor.aim_direction()
        scale = 480 / math.hypot(dx, dy)
        start = (actor.x + dx * 18, actor.y - 33 + dy * 10)
        end = (max(0, min(actor.length, start[0] + dx * scale)), start[1] + dy * scale)
        segments = (wall.clipline(start, end) for wall in actor.encounter.cover)
        hit = min((segment[0] for segment in segments if segment), key=lambda point: math.dist(start, point),
                  default=end)
        return start, hit

    def snapshot(self):
        laser, darts = self.laser, self.darts
        return (
            (laser.spawn_time, laser.duration, laser.last_whip_time, laser.swing_power,
             laser.swing_speed, self.beam) if laser else None,
            (darts.spawn_time, darts.duration, darts.released, darts._fly_discs) if darts else None,
        )


def draw_radiation(target, x, y, payload, tick):
    laser_data, dart_data = payload
    now = tick * 1000 // 60
    owner = SimpleNamespace(x=x, y=y)
    if laser_data is not None:
        if len(laser_data) > 5 and laser_data[5] is not None:
            start, end = laser_data[5]
            flare = 4 if laser_data[2] and now - laser_data[2] < 170 else 0
            Draw.line(target, (82, 47, 145), start, end, 16 + flare)
            Draw.line(target, (167, 114, 248), start, end, 8 + flare)
            Draw.line(target, (233, 224, 255), start, end, 3)
            draw_electric_arc(target, start, end, (183, 149, 249), 220, now, thickness=2)
            Draw.circle(target, (235, 233, 254), start, 9 + flare)
        else:
            laser = RadiationLaser(owner, laser_data[1])
            laser.spawn_time, _, laser.last_whip_time, laser.swing_power, laser.swing_speed = laser_data[:5]
            laser.draw(target, now=now)
    if dart_data is not None:
        darts = SpinningDarts(owner, dart_data[1])
        darts.spawn_time, _, darts.released, darts._fly_discs = dart_data
        darts.draw(target, now=now)
