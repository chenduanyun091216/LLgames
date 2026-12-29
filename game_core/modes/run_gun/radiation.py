"""Overhead following laser turret and orbiting dart shield for the evacuation mode."""
import math
from types import SimpleNamespace

import pygame

from ...combat_stats import attack_credit
from ...entities import RadiationLaser, SpinningDarts
from .effect_art import effect_beam, effect_sprite


TURRET_SHOTS = 3
TURRET_MAX_TARGETS = 3
TURRET_INTERVAL_MS = 950
TURRET_FIRST_DELAY_MS = 180
TURRET_MAX_DURATION = 6500
TURRET_AFTERGLOW_MS = 420
TURRET_BEAM_MS = 280
TURRET_RANGE = 520
TURRET_DAMAGE = 2.6
LASER_TINT = (196, 134, 255)


class RadiationSkills:
    def __init__(self, actor):
        self.actor = actor
        self.clear()

    def clear(self):
        self.active_until = 0
        self.turret_shots = 0
        self.turret_next_fire = 0
        self.turret_beams = []
        self.darts = None
        self.beam = None
        self.charge = 0

    @property
    def laser_until(self):
        return self.active_until if self.actor.player.character == 'radiation' else 0

    def cast(self, kind, now):
        if kind == 'radiation_laser':
            self.turret_shots = TURRET_SHOTS
            self.turret_next_fire = now + TURRET_FIRST_DELAY_MS
            self.active_until = now + TURRET_MAX_DURATION
            self.turret_beams = []
        else:
            self.charge = 0
            self.darts = SpinningDarts(self.actor, 3000)
            self.darts.spawn_time = now

    def step(self, now, laser_muzzle=None):
        actor = self.actor
        if getattr(actor, 'mech', None) is not None:
            self.clear()
            return
        encounter = actor.encounter
        self.beam = None
        if self.turret_beams:
            self.turret_beams = [b for b in self.turret_beams if now - b[2] < TURRET_BEAM_MS]
        if actor.player.character != 'radiation':
            self.turret_shots = 0
            self.active_until = 0
        elif self.turret_shots > 0 and now < self.active_until and now >= self.turret_next_fire:
            origin = (actor.x, actor.y - 76)
            candidates = []
            for kind, target, box in actor.enemy_targets(actor.x, TURRET_RANGE):
                if kind == 'unit' and target.get('arrives', 0) > encounter.clock:
                    continue
                dist = math.dist(origin, box.center)
                if dist <= TURRET_RANGE:
                    candidates.append((dist, kind, target, box))
            if candidates:
                candidates.sort(key=lambda item: item[0])
                credit = attack_credit(actor.player, 'radiation')
                encounter.effect('laser', origin)
                for _, kind, target, box in candidates[:TURRET_MAX_TARGETS]:
                    tx, ty = box.center
                    self.turret_beams.append((tx, ty, now))
                    actor.apply_shot_hit(kind, target, box, (tx, ty), TURRET_DAMAGE,
                                         LASER_TINT, 'radiation', credit=credit)
                self.turret_shots -= 1
                if self.turret_shots > 0:
                    self.turret_next_fire = now + TURRET_INTERVAL_MS
                else:
                    self.active_until = now + TURRET_AFTERGLOW_MS
        elif self.turret_shots > 0 and now >= self.active_until:
            self.turret_shots = 0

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

    def snapshot(self):
        darts = self.darts
        now = self.actor.tick * 1000 // 60
        turret = None
        if self.actor.player.character == 'radiation' and (now < self.active_until or self.turret_beams):
            turret = ('turret', self.turret_shots, self.active_until,
                      [(round(ex, 1), round(ey, 1), at) for ex, ey, at in self.turret_beams])
        return (
            turret,
            (darts.spawn_time, darts.duration, darts.released, darts._fly_discs,
             darts.release_time if darts.released else 0) if darts else None,
        )


_DART_RENDER_CACHE = {}


def draw_radiation(target, x, y, payload, tick, charge=0):
    laser_data, dart_data = payload
    now = tick * 1000 // 60
    owner = SimpleNamespace(x=x, y=y)
    if laser_data is not None:
        if len(laser_data) >= 4 and laser_data[0] == 'turret':
            _, shots_left, until, beams = laser_data
            if now < until or beams:
                bob = math.sin(tick * 0.18) * 3.2
                tx, ty = x, y - 76 + bob
                pulse = 0.85 + 0.15 * math.sin(tick * 0.25)
                # Overhead following laser cannon pod + glowing violet plasma core + remaining shot pips.
                effect_sprite(target, 'modes/run_gun/supply/meteor_beacon.png', tx, ty, 38, 30,
                              tint=(204, 152, 255), opacity=int(235 * pulse))
                effect_sprite(target, 'muzzle', tx, ty + 2, 20 * pulse, 20 * pulse,
                              tint=(214, 165, 255), opacity=210)
                for i in range(max(0, min(TURRET_SHOTS, shots_left))):
                    px = tx + (i - (shots_left - 1) / 2) * 9
                    effect_sprite(target, 'muzzle', px, ty - 17, 7, 7,
                                  tint=(232, 196, 255), opacity=240)
                for ex, ey, fired_at in beams:
                    age_ms = now - fired_at
                    if 0 <= age_ms < TURRET_BEAM_MS:
                        fade = 1.0 - age_ms / TURRET_BEAM_MS
                        effect_beam(target, 'beam', (tx, ty + 2), (ex, ey), 16,
                                    tint=(192, 128, 255), opacity=240 * fade)
                        effect_beam(target, 'beam', (tx, ty + 2), (ex, ey), 6,
                                    tint=(246, 238, 255), opacity=255 * fade)
                        effect_sprite(target, 'muzzle', ex, ey, 28, 28,
                                      tint=(214, 158, 255), opacity=240 * fade)
        elif len(laser_data) > 5:
            if laser_data[5] is not None:
                start, end = laser_data[5]
                effect_beam(target, 'beam', start, end, 24 + tick % 3 * 2)
        else:
            laser = RadiationLaser(owner, laser_data[1])
            laser.spawn_time, _, laser.last_whip_time, laser.swing_power, laser.swing_speed = laser_data
            outer_x = x + math.sin(now * laser.swing_speed) * laser._swing_at(now)
            effect_beam(target, 'beam', (x, laser.rect(now).bottom), (outer_x, 0), 26)
    if dart_data is not None:
        key = (dart_data[0], dart_data[1])
        darts = _DART_RENDER_CACHE.get(key)
        if darts is None:
            if len(_DART_RENDER_CACHE) >= 8:
                _DART_RENDER_CACHE.clear()
            darts = SpinningDarts(owner, dart_data[1])
            _DART_RENDER_CACHE[key] = darts
        darts.owner = owner
        darts.spawn_time, _, darts.released, darts._fly_discs = dart_data[:4]
        if darts.released:
            darts.release_time = dart_data[4] if len(dart_data) > 4 and dart_data[4] else dart_data[0] + dart_data[1]
        darts.draw(target, visual_scale=0.85, now=now)
        for i in range(charge):
            phase = tick * .065 + i * math.tau / 3
            effect_sprite(target, 'capsule', x + 42 * math.cos(phase), y - 30 + 26 * math.sin(phase), 15, 11)
