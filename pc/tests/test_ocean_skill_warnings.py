import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame

from game_core import config
from game_core.entities import Enemy, MagneticStorm
from game_core.game import Game
from game_core.ocean_skills import draw_ocean_warning, make_ocean_shots, rush_endpoint


class OceanWarningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def setUp(self):
        self.enterContext(patch.multiple(
            config, campaign_time_ms=1000, SCREEN_WIDTH=960, SCREEN_HEIGHT=720,
            GAME_AREA_LEFT=0, GAME_AREA_RIGHT=960, GAME_AREA_BOTTOM=660,
            MOBILE_LANDSCAPE_VIEW=False, SCR=pygame.Surface((960, 720)),
        ))
        self.game = Game()
        self.game._start_game('medium', start_level=7)
        self.game.player.x, self.game.player.y = 440, 345

    def wind_up(self, key):
        definition = next(row for row in config.ENEMY_DEFS if row['key'] == key)
        enemy = Enemy(definition)
        enemy.x, enemy.y, enemy.max_hp = 440, 230, 9
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        self.game.enemies[:] = [enemy]
        self.assertFalse(self.game._enemy_can_attack(enemy, config.game_ticks()))
        self.assertGreater(enemy.special_attack_at, config.game_ticks())
        return enemy

    def test_magnetic_blast_cancels_a_warning_one_millisecond_before_release(self):
        enemy = self.wind_up('turtle')
        deadline = enemy.special_attack_at
        config.campaign_time_ms = deadline - 1
        self.game._explode_magnetic_storm(MagneticStorm(enemy.x - 25, enemy.rect().centery))
        self.assertGreater(enemy.x, 540)
        self.assertEqual(enemy.special_attack_at, 0)
        self.assertFalse(self.game._enemy_can_attack(enemy, deadline))
        self.assertIsNone(enemy.rush_target)
        self.game.player.x = enemy.x
        ready = config.campaign_time_ms + enemy.attack_interval
        self.assertFalse(self.game._enemy_can_attack(enemy, ready))
        self.assertEqual(enemy.special_attack_at, ready + config.OCEAN_WAVE_SKILLS['turtle']['warning_ms'])

    def test_pull_stops_an_active_rush_and_only_interrupts_once(self):
        enemy = self.wind_up('flounder')
        config.campaign_time_ms = enemy.special_attack_at
        self.game._enemy_shots(enemy, config.game_ticks())
        self.assertIsNotNone(enemy.rush_target)
        storm = MagneticStorm(enemy.x, enemy.rect().centery)
        self.game.magnetic_storms[:] = [storm]
        self.game._update_magnetic_storms(config.game_ticks())
        self.assertIsNotNone(enemy.rush_target)  # A centered storm did not move it.
        storm.x -= 35
        config.campaign_time_ms += 16
        self.game._update_magnetic_storms(config.game_ticks())
        self.assertIsNone(enemy.rush_target)
        interrupted_at = config.game_ticks()
        self.assertEqual(enemy.last_attack_time, interrupted_at)
        self.game._update_magnetic_storms(interrupted_at + 16)
        self.assertEqual(enemy.last_attack_time, interrupted_at)

    def test_fire_wall_reposition_cancels_the_old_aim_line(self):
        enemy = self.wind_up('seahorse')
        self.game._block_enemy_with_fire_walls(enemy, [enemy.rect().move(0, 12)])
        self.assertEqual(enemy.special_attack_at, 0)
        self.assertFalse(enemy.should_attack(config.game_ticks() + 1))

    def test_rush_marks_all_four_corners_of_its_final_contact_box(self):
        enemy = self.wind_up('turtle')
        skill = config.OCEAN_WAVE_SKILLS['turtle']
        # A diagonal rush also exercises the conversion from pixels to a rect center.
        enemy.special_aim = 22.5
        end = rush_endpoint(enemy, enemy.special_aim, skill['rush_distance'])
        canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
        draw_ocean_warning(canvas, enemy, skill, config.game_ticks())
        config.campaign_time_ms = enemy.special_attack_at
        self.game._enemy_shots(enemy, config.game_ticks())
        for _ in range(60):
            if enemy.rush_target is None:
                break
            self.game._step_ocean_rush(enemy, skill, config.game_ticks(), [])
        self.assertEqual(enemy.rect().center, end)
        rect = enemy.rect()
        for x in (rect.left, rect.right - 1):
            for y in (rect.top, rect.bottom - 1):
                self.assertNotEqual(canvas.get_at((x, y)).a, 0)

    def test_fan_and_wave_dashes_match_distant_live_projectiles_on_the_beach(self):
        for key in ('starfish', 'jellyfish'):
            with self.subTest(key=key):
                enemy = self.wind_up(key)
                skill = config.OCEAN_WAVE_SKILLS[key]
                enemy.x, enemy.y = 480, 195
                canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
                draw_ocean_warning(canvas, enemy, skill, config.game_ticks())
                for shot in make_ocean_shots(enemy, skill):
                    # The dashes at 532 and 572 px cross the beach for the
                    # outer rays; the center ray reaches it earlier.
                    marked_on_beach = False
                    while shot.alive and shot.y < 717:
                        shot.update()
                        if shot.y > config.GAME_AREA_BOTTOM:
                            point = round(shot.x), round(shot.y)
                            if 0 <= point[0] < 960 and point[1] < 720 and canvas.get_at(point).a:
                                marked_on_beach = True
                                break
                    self.assertTrue(marked_on_beach, (key, shot.angle))

    def test_fan_stops_at_the_landscape_side_panel(self):
        config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT, config.SCREEN_HEIGHT = 180, 780, 440
        enemy = self.wind_up('starfish')
        enemy.x, enemy.y = 220, 75
        canvas = pygame.Surface((960, 440), pygame.SRCALPHA)
        draw_ocean_warning(canvas, enemy, config.OCEAN_WAVE_SKILLS['starfish'], config.game_ticks())
        bounds = canvas.get_bounding_rect()
        self.assertGreaterEqual(bounds.left, 180)
        self.assertLessEqual(bounds.left, 183)
        self.assertGreater(bounds.bottom, 420)
