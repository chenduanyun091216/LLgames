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
from game_core.ocean_skills import OceanSkillShot, make_ocean_shots


DEFINITIONS = {enemy['key']: enemy for enemy in config.ENEMY_DEFS}
RANGED_REPLACEMENTS = ('jellyfish', 'nudibranch', 'lobster', 'turtle', 'flounder')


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

    def test_early_skill_spends_the_first_ordinary_attack(self):
        for infinite in (False, True):
            with self.subTest(infinite=infinite):
                start = config.campaign_time_ms = 10000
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
                ordinary_at = enemy.last_attack_time + enemy.attack_interval
                opens = start + config.OCEAN_SKILL_OPENING_MS[1]
                self.assertEqual(enemy.ocean_opening_at, opens)
                enemy.x, enemy.y = game.player.x, 160
                self.assertFalse(game._enemy_can_attack(enemy, opens - 1))
                self.assertEqual(enemy.special_attack_at, 0)
                self.assertFalse(game._enemy_can_attack(enemy, opens))
                release = opens + config.OCEAN_WAVE_SKILLS['seahorse']['warning_ms']
                self.assertEqual(enemy.special_attack_at, release)
                self.assertLess(release, ordinary_at)
                self.assertTrue(game._enemy_can_attack(enemy, release))
                with patch('game_core.game.random.randint', return_value=enemy.attack_interval_min):
                    shot, = game._enemy_shots(enemy, release)
                self.assertEqual(shot.shape, 'arrow')
                self.assertEqual(enemy.ocean_opening_at, 0)
                self.assertFalse(enemy.should_attack(ordinary_at + enemy.attack_interval_min - 1))
                self.assertTrue(enemy.should_attack(ordinary_at + enemy.attack_interval_min))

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

    def test_missed_shots_outlast_the_original_range_and_exit_the_viewport(self):
        start = config.game_ticks()
        for width, height in ((960, 720), (480, 1120)):
            with patch.multiple(config, SCREEN_WIDTH=width, SCREEN_HEIGHT=height, GAME_AREA_RIGHT=width):
                for key in ('octopus_pink', 'mantis_shrimp', *RANGED_REPLACEMENTS):
                    with self.subTest(key=key, size=(width, height)):
                        config.campaign_time_ms = start
                        enemy = Enemy(DEFINITIONS[key])
                        enemy.x, enemy.y = width / 2, 100
                        skill = config.OCEAN_WAVE_SKILLS[key]
                        shot = make_ocean_shots(enemy, skill)[0]
                        direction = shot.angle
                        for frame in range(1, 650):
                            config.campaign_time_ms = start + round(frame * 1000 / config.FPS)
                            shot.update()
                            if not shot.alive:
                                break
                        self.assertFalse(shot.alive)
                        self.assertGreater(shot.travel, skill['reach'])
                        self.assertTrue(shot.y - shot.r > height or shot.x + shot.r < 0)
                        self.assertEqual(shot.angle, direction)
                        self.assertEqual(shot.damage, 1)
                        if key == 'octopus_pink' and height == 1120:
                            self.assertGreater(config.game_ticks() - start, 6500)

    def test_aimed_shot_can_hit_a_player_above_the_enemy(self):
        for key in ('seahorse', 'mantis_shrimp', 'anglerfish'):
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

    def test_fan_and_tubeworm_warnings_follow_a_moving_target(self):
        for key, level in (('flounder', 4), ('trench_tubeworm', 11)):
            with self.subTest(key=key):
                config.campaign_time_ms = 10000
                game = self.wave(level)
                enemy = self.ready_enemy(game, key)
                game.player.x, game.player.y = enemy.x - 120, 400
                game.update()
                deadline = enemy.special_attack_at
                self.assertGreater(deadline, config.game_ticks())
                initial_aim = enemy.special_aim
                game.player.x += 240
                config.campaign_time_ms = deadline - 17
                game.update()
                self.assertGreater(enemy.special_aim, initial_aim)
                self.assertFalse(game.enemy_projectiles)
                game.player.x -= 60
                config.campaign_time_ms = deadline
                game.update()
                shot = game.enemy_projectiles[-1]
                px, py = game.player.rect().center
                aim = math.degrees(math.atan2(px - shot.prev_x, py - shot.prev_y))
                self.assertAlmostEqual(shot.angle, aim)

    def test_fans_and_waves_hit_a_stationary_player_off_axis(self):
        for key in ('crab', 'crab_red', 'flounder', 'goldfish', 'starfish', 'sea_cucumber', 'puffer'):
            with self.subTest(key=key):
                start = config.campaign_time_ms = 10000
                game = self.wave(5)
                enemy = self.ready_enemy(game, key)
                enemy.speed = 1.5
                game.player.x, game.player.y = enemy.x - 200, enemy.y + enemy.h + 145
                hp = game.player_hp
                game.update()
                self.assertGreater(enemy.special_attack_at, start)
                self.assertFalse(game.enemy_projectiles)
                released = False
                for frame in range(1, 180):
                    config.campaign_time_ms = start + round(frame * 1000 / config.FPS)
                    game.update()
                    if not released and game.enemy_projectiles:
                        self.assertTrue(all(isinstance(shot, OceanSkillShot) for shot in game.enemy_projectiles))
                        released = True
                    if game.player_hp < hp:
                        break
                self.assertTrue(released)
                self.assertEqual(game.player_hp, hp - 1)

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

    def test_minions_do_not_wind_up_for_players_beyond_their_cast_range(self):
        for key in RANGED_REPLACEMENTS:
            with self.subTest(key=key):
                game = self.wave(4)
                enemy = self.ready_enemy(game, key)
                game.player.x = enemy.x + 420
                game.player.y = 420
                game.update()
                self.assertEqual(enemy.special_attack_at, 0)
                self.assertFalse(any(isinstance(shot, OceanSkillShot) for shot in game.enemy_projectiles))

    def test_replacements_hit_from_far_away_and_allow_a_delayed_sidestep(self):
        for key in RANGED_REPLACEMENTS:
            for infinite in (False, True):
                for dodge in (False, True):
                    with self.subTest(key=key, infinite=infinite, dodge=dodge):
                        start = config.campaign_time_ms = 10000
                        game = self.wave(4, infinite=infinite)
                        enemy = self.ready_enemy(game, key)
                        skill = config.OCEAN_WAVE_SKILLS[key]
                        launch_height = enemy.y + enemy.h - 8
                        game.player.y = launch_height + 240
                        game.player.x = enemy.x + 240 * math.tan(math.radians(skill['angles'][-1]))
                        hp, origin = game.player_hp, enemy.rect().center
                        game.update()
                        deadline = start + skill['warning_ms']
                        self.assertEqual(enemy.special_attack_at, deadline)
                        self.assertFalse(game.enemy_projectiles)
                        released = False
                        for frame in range(1, 330):
                            elapsed = round(frame * 1000 / config.FPS)
                            now = config.campaign_time_ms = start + elapsed
                            game.mobile_controls.axis = (int(dodge and 100 <= now - deadline < 520), 0)
                            game.update()
                            if now < deadline:
                                self.assertFalse(game.enemy_projectiles)
                                self.assertEqual(game.player_hp, hp)
                            elif not released:
                                self.assertEqual(len(game.enemy_projectiles), len(skill['angles']))
                                self.assertTrue(all(isinstance(shot, OceanSkillShot) for shot in game.enemy_projectiles))
                                self.assertEqual(game.player_hp, hp)
                                released = True
                                enemy.attack_interval = 100000
                            elif not game.enemy_projectiles and not enemy.ocean_burst_left:
                                break
                        self.assertTrue(released)
                        self.assertFalse(game.enemy_projectiles)
                        self.assertEqual(enemy.rect().center, origin)
                        self.assertEqual(game.player_hp, hp if dodge else hp - 1)

    def test_water_arrow_rotates_and_only_its_silhouette_hits(self):
        enemy = Enemy(DEFINITIONS['seahorse'])
        enemy.x, enemy.y = 480, 160
        for angle in (0, 90):
            with self.subTest(angle=angle):
                enemy.special_aim = angle
                shot, = make_ocean_shots(enemy, config.OCEAN_WAVE_SKILLS['seahorse'])
                x, y = round(shot.x), round(shot.y)
                tip = (x, y + 17) if angle == 0 else (x + 17, y)
                beyond_shaft = (x + 9, y - 2) if angle == 0 else (x - 2, y + 9)
                canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
                shot.draw(canvas)
                self.assertNotEqual(canvas.get_at(tip).a, 0)
                self.assertEqual(canvas.get_at(beyond_shaft).a, 0)
                self.assertTrue(shot.hits_rect(pygame.Rect(*tip, 1, 1)))
                self.assertFalse(shot.hits_rect(pygame.Rect(*beyond_shaft, 1, 1)))

    def test_seahorse_targets_the_release_position_and_can_be_dodged_in_flight(self):
        for sidestep in ('charge', 'flight'):
            with self.subTest(sidestep=sidestep):
                start = config.campaign_time_ms = 10000
                game = self.wave(2)
                enemy = self.ready_enemy(game, 'seahorse')
                game.player.y = 420
                hp = game.player_hp
                game.update()
                self.assertGreater(enemy.special_attack_at, start)
                release = enemy.special_attack_at
                move_at = start + 300 if sidestep == 'charge' else release + 100
                self.assertFalse(game.enemy_projectiles)
                saw_shot = False
                for elapsed in range(17, 3001, 17):
                    now = config.campaign_time_ms = start + elapsed
                    game.mobile_controls.axis = (int(move_at <= now < move_at + 420), 0)
                    game.update()
                    if now < release:
                        self.assertEqual(game.player_hp, hp)
                        self.assertFalse(game.enemy_projectiles)
                    elif not saw_shot:
                        shot, = game.enemy_projectiles
                        px, py = game.player.rect().center
                        aim = math.degrees(math.atan2(px - shot.prev_x, py - shot.prev_y))
                        self.assertAlmostEqual(shot.angle, aim)
                        saw_shot = True
                self.assertTrue(saw_shot)
                self.assertEqual(game.player_hp, hp - 1 if sidestep == 'charge' else hp)

    def test_lure_and_temple_pearl_turn_briefly_and_allow_a_sidestep(self):
        for key, level, maximum_ms in (('anglerfish', 5, 400), ('ancient_scallop', 10, 500)):
            with self.subTest(key=key):
                config.campaign_time_ms = 10000
                game = self.wave(level)
                game.temple_rifts_at = math.inf
                enemy = self.ready_enemy(game, key)
                game.player.y = 445
                hp = game.player_hp
                game.update()
                release = enemy.special_attack_at
                config.campaign_time_ms = release
                game.update()
                shot, = game.enemy_projectiles
                self.assertTrue(shot.homing)
                launch_angle = shot.angle
                for frame in range(1, 101):
                    elapsed = round(frame * 1000 / config.FPS)
                    config.campaign_time_ms = release + elapsed
                    game.mobile_controls.axis = (int(130 <= elapsed < 640), 0)
                    before = shot.angle
                    game.update()
                    self.assertLessEqual(abs(shot.angle - before), 1)
                    if elapsed < maximum_ms:
                        self.assertTrue(shot.homing)
                    else:
                        self.assertFalse(shot.homing)
                        self.assertEqual(shot.angle, before)
                self.assertGreater(shot.angle - launch_angle, 5)
                self.assertLessEqual(shot.angle - launch_angle, 25)
                self.assertEqual(game.player_hp, hp)
