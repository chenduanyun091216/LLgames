"""Directional laser fire and the orbiting dart shield for the evacuation mode."""
import math
from types import SimpleNamespace

import pygame

from ...entities import RadiationLaser, SpinningDarts
from .effect_art import effect_beam, effect_sprite
from .supplies import fire_support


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
        self.charge = 0

    @property
    def laser_until(self):
        return self.active_until if self.actor.player.character == 'radiation' else 0

    def cast(self, kind, now):
        if kind == 'radiation_laser':
            self.active_until = now + LASER_DURATION
        else:
            self.charge = 0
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
                ax, ay = actor.aim
                fire_support(actor, laser_muzzle, math.degrees(math.atan2(ax, -ay)), now)
                for kind, target, box in list(actor.bullet_targets(laser_muzzle[0], LASER_REACH + 92)):
                    if kind == 'ordnance' and target not in encounter.shots:
                        continue
                    if kind != 'cover' and (hit := box.inflate(8, 8).clipline(*self.beam)):
                        actor.apply_shot_hit(kind, target, box, hit[0], 1.45, LASER_TINT, 'radiation')

        darts = self.darts
        if darts is None:
            return
        if not darts.released and darts.is_expired(now):
            darts.release(now)
            encounter.effect('dart_burst', (actor.x, actor.y - 30))
            self.discharge()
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
                if not darts.released:
                    self.charge = min(3, self.charge + 1)

    def discharge(self):
        if not self.charge:
            return
        actor = self.actor
        center = (actor.x, actor.y - 30)
        targets = []
        for kind, target, box in actor.enemy_targets(actor.x, 320):
            distance = math.dist(center, box.center)
            if distance <= 247 and not any(wall.clipline(center, box.center) for wall in actor.encounter.cover):
                targets.append((distance, kind, target, box))
        for _, kind, target, box in sorted(targets, key=lambda hit: hit[0])[:self.charge]:
            actor.effects.append(['arc_link', *center, *box.center, actor.tick])
            actor.apply_shot_hit(kind, target, box, box.center, 1.55, LASER_TINT, 'radiation')
        self.charge = 0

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


def draw_radiation(target, x, y, payload, tick, charge=0):
    laser_data, dart_data = payload
    now = tick * 1000 // 60
    owner = SimpleNamespace(x=x, y=y)
    if laser_data is not None:
        if len(laser_data) > 5:
            if laser_data[5] is not None:
                start, end = laser_data[5]
                effect_beam(target, 'beam', start, end, 24 + tick % 3 * 2)
        else:
            laser = RadiationLaser(owner, laser_data[1])
            laser.spawn_time, _, laser.last_whip_time, laser.swing_power, laser.swing_speed = laser_data
            outer_x = x + math.sin(now * laser.swing_speed) * laser._swing_at(now)
            effect_beam(target, 'beam', (x, laser.rect(now).bottom), (outer_x, 0), 26)
    if dart_data is not None:
        darts = SpinningDarts(owner, dart_data[1])
        darts.spawn_time, _, darts.released, darts._fly_discs = dart_data
        flashing = not darts.released and now - darts.spawn_time > darts.duration * .75 and now // 120 % 2 == 0
        for i, ((dx, dy), spin) in enumerate(darts.dart_positions(now)):
            angle = 10 * round((math.degrees(spin) + now * .65) / 10)
            effect_sprite(target, 'dart', dx, dy, 50, 50, angle=angle, opacity=174 if flashing else 255,
                          tint=(255, 184, 160) if i % 2 else None)
        for i in range(charge):
            phase = tick * .065 + i * math.tau / 3
            effect_sprite(target, 'capsule', x + 30 * math.cos(phase), y - 27 + 20 * math.sin(phase), 15, 11)
