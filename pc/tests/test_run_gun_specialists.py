"""Counterplay and authority for the specialists and late campaign bosses."""
import json
import math
import unittest

import pygame

from game_core import config
from game_core.entities import Bullet
from game_core.modes.run_gun.boss_patterns import BOSSES, PHRASES
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round


class HostilePatternsTests(unittest.TestCase):
    def setUp(self):
        self.actor = RunGun(0)
        self.world = self.actor.encounter
        self.world.units.clear()
        self.world.cover.clear()
        self.world.hazards.clear()
        self.actor.crabs.clear()
        self.actor.x, self.actor.y = 235, 400

    def tick(self, count=1):
        for _ in range(count):
            self.world.advance((self.actor,))

    def shoot(self, point):
        x, y = point
        bullet = Bullet(x - 32, y, config.WEAPON_DEFS['pistol'], 'pistol')
        self.assertIsNotNone(self.actor.bullet_hit((x - 32, y), point, bullet))

    def test_charged_ray_is_interruptible_and_uses_the_warned_segment(self):
        emitter = self.world.spawn('prism', 357, floor=400, reinforcement=False)
        self.tick()
        ray, = self.world.rays
        target = pygame.Rect(226, 361, 18, 27)
        self.assertFalse(self.world.strikes(target))
        self.assertEqual(json.loads(json.dumps(self.world.snapshot(0)))['rays'][0][:6], ray[:6])
        self.shoot(self.world.box(emitter).center)
        self.assertFalse(self.world.rays)
        self.assertEqual(emitter['fire'], 0)
        self.world.cover = [pygame.Rect(206, 300, 23, 100)]
        self.tick(emitter['next'] - self.world.clock)
        ray, = self.world.rays
        self.assertAlmostEqual(ray[2], 228, delta=1)
        self.tick(ray[4] - self.world.clock)
        self.assertTrue(self.world.strikes(target))
        self.assertFalse(self.world.strikes(target.move(-95, 0)))
        self.tick(ray[5] - self.world.clock)
        self.assertFalse(self.world.strikes(target))

    def test_capsule_can_be_intercepted_before_it_forks(self):
        ray = self.world.spawn('skimmer', 395, floor=400, reinforcement=False)
        self.tick()
        self.tick(ray['fire'] - self.world.clock)
        self.world.units.clear()
        capsule, = self.world.shots
        self.assertEqual(capsule[5], Round.CAPSULE)
        copy = list(capsule)
        self.shoot(capsule[:2])
        self.assertFalse(self.world.shots)
        self.world.shots.append(copy)
        self.tick(copy[4] - self.world.clock)
        self.assertEqual([shot[5] for shot in self.world.shots], [Round.SHARD] * 3)
        directions = [math.atan2(s[3], s[2]) for s in self.world.shots]
        self.assertEqual(len(set(directions)), 3)

    def test_missed_stinger_dart_keeps_flying_past_its_old_deadline(self):
        self.actor.x = 480
        stinger = self.world.spawn('stinger', 750, floor=400, reinforcement=False)
        stinger.update(x=750, y=150, dx=-1, dy=0, facing=-1)
        self.world.fire(stinger)
        self.world.units.clear()
        dart = min(self.world.shots, key=lambda shot: shot[3])
        self.tick(117)
        self.assertIn(dart, self.world.shots)
        self.assertGreater(dart[0], 0)
        self.assertGreater(dart[1], 0)
        self.tick(180)
        self.assertNotIn(dart, self.world.shots)
        self.assertLess(dart[1], -48)

    def test_mine_bounces_then_lights_its_fuse_on_the_deck(self):
        self.world.shots.append([160., 345., .15, 1.5, 250, Round.MINE])
        sequence = []
        for _ in range(170):
            self.tick()
            if self.world.shots and (not sequence or sequence[-1] != self.world.shots[0][5]):
                sequence.append(self.world.shots[0][5])
                if sequence[-1] == Round.ARMED_MINE:
                    self.assertEqual(self.world.shots[0][1:4], [395, 0, 0])
                if sequence[-1] == Round.CINDER:
                    break
        self.assertEqual(sequence, [Round.MINE, Round.BOUNCED_MINE, Round.ARMED_MINE, Round.CINDER])
        self.assertEqual(len(self.world.shots), 5)

    def test_burrower_commits_to_a_location_and_leaves_a_punish_window(self):
        beast = self.world.spawn('burrower', 360, floor=400, reinforcement=False)
        self.tick()
        target, floor = beast['mark']
        self.assertAlmostEqual(target, self.actor.x, delta=2)
        self.actor.x += 100
        self.tick(beast['fire'] - self.world.clock - 1)
        self.assertFalse(self.world.strikes(self.world.box(beast)))
        self.tick()
        self.assertEqual(beast['x'], target)
        self.assertTrue(self.world.strikes(self.world.box(beast)))
        self.tick(20)
        self.assertLess(beast['y'], floor - 80)
        self.tick(25)
        self.assertNotIn('erupted', beast)
        self.assertGreater(beast['next'], self.world.clock)

    def test_bastion_turrets_alternate_the_opening_burst_and_local_ordnance(self):
        for stage, round_type in ((1, Round.CINDER), (3, Round.MINE), (4, Round.FROST),
                                  (5, Round.MINE), (6, Round.CAPSULE)):
            with self.subTest(stage=stage):
                self.actor = RunGun(stage)
                self.world = self.actor.encounter
                self.world.units.clear()
                self.world.cover.clear()
                self.world.hazards.clear()
                self.actor.x, self.actor.y = 200, 400
                turret = self.world.spawn('turret', 403, floor=400, reinforcement=False)
                for expected in (Round.PULSE, round_type):
                    self.tick(max(1, turret['next'] - self.world.clock))
                    self.assertEqual(turret['load'], expected)
                    self.world.shots.clear()
                    self.tick(turret['fire'] - self.world.clock)
                    self.assertTrue(self.world.shots)
                    self.assertEqual({s[5] for s in self.world.shots}, {expected})

    def test_final_lightning_crosses_over_the_deck_with_staggered_onsets(self):
        actor = RunGun(6)
        world = actor.encounter
        boss = world.boss
        world.units = [boss]
        actor.x, actor.y = actor.EXIT - 253, 400
        world.damage(boss, boss['max_hp'] / 2, world.box(boss).center, (229, 181, 98))
        for _ in range(380):
            world.advance((actor,))
            if boss.get('move') == '交叉雷':
                break
        first, second = world.rays
        self.assertGreater(second[4], first[4])
        self.assertLess(second[4], first[5])
        for x1, y1, x2, y2, *_ in (first, second):
            self.assertTrue(min(x1, x2) < actor.x < max(x1, x2))
            crossing_y = y1 + (actor.x - x1) * (y2 - y1) / (x2 - x1)
            self.assertTrue(actor.y - 110 < crossing_y < actor.y - 30)

    def test_all_arena_cycles_switch_at_half_health(self):
        for stage in range(len(BOSSES)):
            with self.subTest(stage=stage):
                actor = RunGun(stage)
                world = actor.encounter
                boss = world.boss
                world.units = [boss]
                self.assertFalse(list(actor.enemy_targets(boss['x'], 10)))
                actor.x, actor.y = actor.EXIT - 253, 400
                for phase in (1, 2):
                    seen = set()
                    for _ in range(760):
                        world.advance((actor,))
                        if boss['fire']:
                            seen.add(boss['move'])
                    self.assertEqual(seen, set(PHRASES[stage][phase - 1]))
                    self.assertTrue(boss['engaged'])
                    if phase == 1:
                        world.damage(boss, boss['max_hp'] / 2, world.box(boss).center, (229, 181, 98))
                        self.assertEqual(boss['phase'], 2)
