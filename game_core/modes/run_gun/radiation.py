"""The campaign's radiation abilities in the side-view world."""
from types import SimpleNamespace

import pygame

from ...entities import RadiationLaser, SpinningDarts


RADIATION_ACTIONS = {'laser': ('辐射激光', 'radiation_laser'), 'dart': ('飞镖', 'dart_shield')}


class RadiationSkills:
    def __init__(self, actor):
        self.actor = actor
        self.laser = None
        self.darts = None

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
        actor.player.animation_skill_at = actor.tick * 1000 // 60
        if action == 'laser':
            self.laser = RadiationLaser(actor, 4000)
            self.laser.spawn_time = now
            self.laser.damage_interval = 500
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
        if darts is not None:
            if not darts.released and darts.is_expired(now):
                darts.release(now)
                encounter.effect('dart_burst', (actor.x, actor.y - 30))
            darts.update(bounds=(actor.length, actor.HEIGHT))
            if darts.is_gone(now) or (darts.released and now - darts.release_time >= 1000):
                self.darts = darts = None
        if laser is None and darts is None:
            return
        beam = laser.rect() if laser is not None else None
        for kind, target, box in actor.enemy_targets(actor.x, 800 if darts is not None else 150):
            damage = 0
            if beam is not None and beam.colliderect(box) and laser.can_damage(target, now):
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

    def snapshot(self):
        laser, darts = self.laser, self.darts
        return (
            (laser.spawn_time, laser.duration, laser.last_whip_time, laser.swing_power, laser.swing_speed) if laser else None,
            (darts.spawn_time, darts.duration, darts.released, darts._fly_discs) if darts else None,
        )


def draw_radiation(target, x, y, payload, tick):
    laser_data, dart_data = payload
    now = tick * 1000 // 60
    owner = SimpleNamespace(x=x, y=y)
    if laser_data is not None:
        laser = RadiationLaser(owner, laser_data[1])
        laser.spawn_time, _, laser.last_whip_time, laser.swing_power, laser.swing_speed = laser_data
        laser.draw(target, now=now)
    if dart_data is not None:
        darts = SpinningDarts(owner, dart_data[1])
        darts.spawn_time, _, darts.released, darts._fly_discs = dart_data
        darts.draw(target, now=now)
