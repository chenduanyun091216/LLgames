import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame

from game_core import config
from game_core.entities import Enemy
from game_core.game import Game


class OceanSkillTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def setUp(self):
        self.start = 10000
        self.enterContext(patch.multiple(
            config, campaign_time_ms=self.start, SCREEN_WIDTH=960, SCREEN_HEIGHT=720,
            GAME_AREA_LEFT=0, GAME_AREA_RIGHT=960, GAME_AREA_BOTTOM=660,
            MOBILE_LANDSCAPE_VIEW=False, SCR=pygame.Surface((960, 720)),
        ))

    def add_enemy(self, game, key, x, due):
        definition = next(e for e in config.ENEMY_DEFS if e['key'] == key)
        enemy = Enemy(definition)
        enemy.x, enemy.y = x, 160
        enemy.speed = 0
        enemy.attack_interval_min, enemy.attack_interval_max = config.CAMPAIGN_ENEMY_ATTACK_MS[2]
        enemy.attack_interval = enemy.attack_interval_min
        enemy.last_attack_time = self.start + due - enemy.attack_interval
        game.enemies.append(enemy)
        return enemy

    def wave(self, level):
        config.campaign_time_ms = self.start
        game = Game()
        game._start_game('hard', start_level=level)
        game.mobile_controls.auto_fire = False
        game.last_spawn_time = self.start + 10000
        game.player.y = 420
        return game

    def test_warning_keeps_its_slot_in_a_crowded_wave_and_through_ice(self):
        for ice in (False, True):
            with self.subTest(ice=ice):
                game = self.wave(8)
                for index in range(8):
                    self.add_enemy(game, 'goldfish', 65 + 22 * index, 833 + 1000 * (index // 2))
                caster = self.add_enemy(game, 'seahorse', game.player.x, 0)
                hp = game.player_hp
                first_hit = None
                release = config.OCEAN_WAVE_SKILLS['seahorse']['warning_ms']
                with patch.object(game, '_enemy_shots', wraps=game._enemy_shots) as fire:
                    for frame in range(240):
                        elapsed = round(frame * 1000 / config.FPS)
                        now = config.campaign_time_ms = self.start + elapsed
                        if ice and frame == 24:
                            game.player.character = 'ice'
                            game.player.character_upgrades['ice'] = 1
                            with patch('game_core.game.random.random', return_value=0):
                                game._roll_character_field(game.player, now)
                            release += game.enemy_freeze_until - now
                        game.update()
                        if frame == 0:
                            self.assertEqual(caster.special_attack_at, self.start + release)
                        if first_hit is None and game.player_hp < hp:
                            first_hit = elapsed
                volleys = [(enemy, now - self.start) for (enemy, now), _ in fire.call_args_list]
                self.assertEqual([time for enemy, time in volleys if enemy is caster], [release])
                self.assertTrue(any(enemy is not caster and time < release for enemy, time in volleys))
                for _, now in volleys:
                    self.assertLessEqual(sum(now - 1000 < time <= now for _, time in volleys), 2)
                self.assertIsNotNone(first_hit)
                self.assertGreater(first_hit, release)
                self.assertLess(first_hit, release + 1000)
                self.assertEqual(game.player_hp, hp - 1)

    def test_already_fired_volleys_are_included_in_the_announced_deadline(self):
        game = self.wave(2)
        self.add_enemy(game, 'lobster', 80, 0)
        self.add_enemy(game, 'lobster', 110, 0)
        caster = self.add_enemy(game, 'seahorse', game.player.x, 0)
        game.update()
        self.assertEqual(game.enemy_volley_times, [self.start, self.start])
        self.assertEqual(caster.special_attack_at, self.start + 1000)
        for frame in range(1, 61):
            config.campaign_time_ms = self.start + round(frame * 1000 / config.FPS)
            game.update()
        self.assertEqual(caster.last_attack_time, self.start + 1000)
        self.assertEqual(caster.special_attack_at, 0)

    def test_windup_halves_direct_and_burn_damage_until_release(self):
        game = self.wave(7)
        caster = self.add_enemy(game, 'octopus', game.player.x, 0)
        caster.max_hp = 20
        caster.hit_by('pistol', 2)
        self.assertEqual(caster.damage_taken, 2)
        game.update()
        release = caster.special_attack_at
        self.assertGreater(release, self.start)

        caster.burning = caster.burn_damage = True
        caster.burn_start = caster.last_burn_tick = self.start
        config.campaign_time_ms = release - 1
        caster.hit_by('pistol', 2)
        game.update()
        self.assertEqual(caster.damage_taken, 3)
        self.assertEqual(caster.burn_hits, .5)

        config.campaign_time_ms = release
        game.update()
        self.assertIsNotNone(caster.ocean_dash)
        caster.hit_by('pistol', 2)
        self.assertEqual(caster.damage_taken, 5)
        config.campaign_time_ms = release + 500
        game.update()
        self.assertEqual(caster.burn_hits, 1.5)
