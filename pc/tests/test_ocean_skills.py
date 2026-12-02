"""Playable-wave checks for the ocean enemies' telegraphed attacks."""
import math
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame

from game_core import config
from game_core.entities import Enemy
from game_core.game import Game, GameState
from game_core.ocean_skills import make_ocean_shots


DEFINITIONS = {enemy['key']: enemy for enemy in config.ENEMY_DEFS}


class OceanSkillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def setUp(self):
        self.enterContext(patch.multiple(
            config, campaign_time_ms=10000, SCREEN_WIDTH=960, SCREEN_HEIGHT=720,
            GAME_AREA_LEFT=0, GAME_AREA_RIGHT=960, GAME_AREA_BOTTOM=660,
            MOBILE_LANDSCAPE_VIEW=False, SCR=pygame.Surface((960, 720)),
        ))

    def wave(self, chapter, *, infinite=False):
        game = Game()
        if infinite:
            game._begin_infinite_run(chapter)
        else:
            game._start_game('medium', start_level=chapter)
        game.mobile_controls.auto_fire = False
        game.last_spawn_time = 100000  # Isolate this encounter from unrelated spawns.
        return game

    def ready_enemy(self, game, key):
        enemy = Enemy(DEFINITIONS[key])
        enemy.x, enemy.y = game.player.x, 160
        enemy.speed = 0
        enemy.last_attack_time = 0
        enemy.attack_interval = 1000
        game.enemies.append(enemy)
        return enemy

    def test_new_attacks_use_regular_spawn_cooldowns(self):
        for infinite in (False, True):
            with self.subTest(infinite=infinite):
                game = self.wave(2, infinite=infinite)
                game.level_enemy_defs = [DEFINITIONS['seahorse']]
                enemy = game.spawn_enemy()
                if infinite:
                    reduction = config.INFINITE_PROGRESSION['enemy_attack_step_ms']
                    low, high = config.INFINITE_ENEMY_ATTACK_MS
                    self.assertGreaterEqual(enemy.attack_interval, low - reduction)
                    self.assertLessEqual(enemy.attack_interval, high - reduction)
                else:
                    entry_ms = math.ceil(enemy.h / enemy.speed * 1000 / config.FPS)
                    self.assertEqual(enemy.attack_interval, 3800 + entry_ms)

    def test_first_wave_and_boss_helpers_keep_their_regular_volley(self):
        now = config.game_ticks()
        for chapter, infinite, boss in ((1, False, False), (1, True, False),
                                        (2, False, True), (2, True, True)):
            with self.subTest(chapter=chapter, infinite=infinite, boss=boss):
                game = self.wave(chapter, infinite=infinite)
                if boss:
                    if infinite:
                        game._trigger_infinite_boss()
                    else:
                        game._trigger_boss()
                    self.assertEqual(game.state, GameState.BOSS_FIGHT)
                enemy = self.ready_enemy(game, 'seahorse')
                self.assertTrue(game._enemy_can_attack(enemy, now))
                self.assertEqual(enemy.special_attack_at, 0)
                self.assertEqual(len(game._enemy_shots(enemy, now)), 1)

    def test_busy_wave_obeys_both_warning_and_volley_limits(self):
        game = self.wave(14, infinite=True)  # Second lap, background number two.
        enemies = [self.ready_enemy(game, 'seahorse') for _ in range(4)]
        start = config.game_ticks()
        release_times = []
        saw_warning = False
        for elapsed in range(0, 1401, 17):
            now = config.campaign_time_ms = start + elapsed
            for enemy in enemies:
                if game._enemy_can_attack(enemy, now):
                    game._enemy_shots(enemy, now)
                    release_times.append(now)
            active = sum(bool(enemy.special_attack_at) for enemy in enemies)
            self.assertLessEqual(active, 1)
            saw_warning |= bool(active)
            self.assertLessEqual(sum(now - t < 1000 for t in release_times), 2)
        self.assertTrue(saw_warning)
        self.assertTrue(release_times)

    def test_ink_and_punch_expire_before_crossing_the_playfield(self):
        start = config.game_ticks()
        for key in ('octopus_pink', 'mantis_shrimp'):
            with self.subTest(key=key):
                config.campaign_time_ms = start
                enemy = Enemy(DEFINITIONS[key])
                enemy.x, enemy.y = 480, 100
                shot, = make_ocean_shots(enemy, config.OCEAN_WAVE_SKILLS[key])
                muzzle_y = shot.y
                for frame in range(1, 301):
                    config.campaign_time_ms = start + round(frame * 1000 / config.FPS)
                    shot.update()
                    if not shot.alive:
                        break
                self.assertFalse(shot.alive)
                self.assertGreater(shot.y - muzzle_y, 100)
                self.assertLess(shot.y - muzzle_y, 300)
                self.assertEqual(shot.damage, 1)

    def test_aimed_shot_can_hit_a_player_above_the_enemy(self):
        for key in ('seahorse', 'mantis_shrimp'):
            with self.subTest(key=key):
                game = self.wave(5)
                enemy = self.ready_enemy(game, key)
                enemy.y, game.player.y = 300, 210
                hp = game.player_hp
                game.update()
                self.assertGreater(enemy.special_attack_at, config.game_ticks())
                self.assertAlmostEqual(abs(enemy.special_aim), 180)
                release = enemy.special_attack_at
                for frame in range(90):
                    config.campaign_time_ms = release + round(frame * 1000 / config.FPS)
                    game.update()
                    if game.player_hp < hp:
                        break
                self.assertEqual(game.player_hp, hp - 1)

    def test_forward_only_enemy_leaves_skill_slot_free_when_player_is_behind(self):
        game = self.wave(4)
        enemy = self.ready_enemy(game, 'crab_red')
        enemy.y, game.player.y = 300, 210
        game.update()
        self.assertEqual(enemy.special_attack_at, 0)
        self.assertTrue(game.enemy_projectiles)  # The regular attack still uses its turn.

    def test_skill_gap_starts_at_release_even_if_a_warning_was_delayed(self):
        game = self.wave(2)
        first = self.ready_enemy(game, 'seahorse')
        start = config.game_ticks()
        self.assertFalse(game._enemy_can_attack(first, start))
        # The ice field can keep the whole wave frozen past its original release time.
        release = first.special_attack_at + 6000
        self.assertTrue(game._enemy_can_attack(first, release))
        game._enemy_shots(first, release)
        next_enemy = self.ready_enemy(game, 'seahorse')
        gap = config.OCEAN_SKILL_GAP_MS[1]
        self.assertTrue(game._enemy_can_attack(next_enemy, release + gap - 1))
        self.assertEqual(next_enemy.special_attack_at, 0)
        game._enemy_shots(next_enemy, release + gap - 1)
        third = self.ready_enemy(game, 'seahorse')
        self.assertFalse(game._enemy_can_attack(third, release + gap))
        self.assertGreater(third.special_attack_at, release + gap)

    def test_pearl_accelerates_only_to_its_configured_speed(self):
        enemy = Enemy(DEFINITIONS['scallop'])
        enemy.x, enemy.y = 480, 100
        skill = config.OCEAN_WAVE_SKILLS['scallop']
        shot, = make_ocean_shots(enemy, skill)
        steps = []
        for _ in range(60):
            before = shot.y
            shot.update()
            steps.append(shot.y - before)
        self.assertLess(steps[0], steps[-1])
        self.assertAlmostEqual(max(steps), skill['speed'])
        self.assertTrue(shot.alive)

    def test_turtle_rush_has_a_fixed_endpoint_and_no_simultaneous_shot(self):
        for dodge in (False, True):
            with self.subTest(dodge=dodge):
                game = self.wave(3)
                enemy = self.ready_enemy(game, 'turtle')
                skill = config.OCEAN_WAVE_SKILLS['turtle']
                origin = enemy.rect().center
                game.player.y = origin[1] + skill['rush_distance']
                initial_hp = game.player_hp
                start = config.game_ticks()
                game.update()
                self.assertGreater(enemy.special_attack_at, start)
                for elapsed in range(17, skill['warning_ms'] + 701, 17):
                    config.campaign_time_ms = start + elapsed
                    game.mobile_controls.axis = (int(dodge and 300 <= elapsed < 720), 0)
                    game.update()
                    self.assertFalse(game.enemy_projectiles)
                    if elapsed < skill['warning_ms']:
                        self.assertEqual(enemy.rect().center, origin)
                        self.assertEqual(game.player_hp, initial_hp)
                self.assertIsNone(enemy.rush_target)
                self.assertEqual(enemy.rect().centerx, origin[0])
                self.assertAlmostEqual(enemy.rect().centery - origin[1], skill['rush_distance'], delta=1)
                self.assertEqual(game.player_hp, initial_hp if dodge else initial_hp - 1)

    def test_seahorse_hits_stationary_target_but_allows_a_delayed_sidestep(self):
        for dodge in (False, True):
            with self.subTest(dodge=dodge):
                game = self.wave(2)
                enemy = self.ready_enemy(game, 'seahorse')
                game.player.y = 420
                hp = game.player_hp
                start = config.game_ticks()
                game.update()
                self.assertGreater(enemy.special_attack_at, start)
                release = enemy.special_attack_at
                self.assertFalse(game.enemy_projectiles)
                saw_shot = False
                for elapsed in range(17, 3001, 17):
                    config.campaign_time_ms = start + elapsed
                    game.mobile_controls.axis = (int(dodge and 300 <= elapsed < 720), 0)
                    game.update()
                    if config.game_ticks() < release:
                        self.assertEqual(game.player_hp, hp)
                        self.assertFalse(game.enemy_projectiles)
                    saw_shot |= bool(game.enemy_projectiles)
                self.assertTrue(saw_shot)
                self.assertEqual(game.player_hp, hp if dodge else hp - 1)
