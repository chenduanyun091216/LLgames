import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame

from game_core import config, ocean_skills
from game_core.entities import Enemy, MagneticStorm
from game_core.game import Game
from game_core.ocean_skills import draw_ocean_warning, make_ocean_shots
from game_core.render import RenderSurface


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
        self.game.player.x, self.game.player.y = 440, 545

    def wind_up(self, key, *, y=230):
        definition = next(row for row in config.ENEMY_DEFS if row['key'] == key)
        enemy = Enemy(definition)
        enemy.x, enemy.y, enemy.max_hp = 440, y, 9
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        self.game.enemies[:] = [enemy]
        self.assertFalse(self.game._enemy_can_attack(enemy, config.game_ticks()))
        self.assertGreater(enemy.special_attack_at, config.game_ticks())
        return enemy

    def test_magnetic_blast_cancels_a_warning_one_millisecond_before_release(self):
        enemy = self.wind_up('turtle')
        start_x = enemy.x
        deadline = enemy.special_attack_at
        config.campaign_time_ms = deadline - 1
        self.game._explode_magnetic_storm(MagneticStorm(enemy.x - 25, enemy.rect().centery))
        self.assertGreater(enemy.x, start_x)
        self.assertEqual(enemy.special_attack_at, 0)
        self.assertFalse(self.game._enemy_can_attack(enemy, deadline))
        self.assertFalse(self.game.enemy_projectiles)
        self.game.player.x = enemy.x
        ready = config.campaign_time_ms + enemy.attack_interval
        self.assertFalse(self.game._enemy_can_attack(enemy, ready))
        self.assertEqual(enemy.special_attack_at, ready + config.OCEAN_WAVE_SKILLS['turtle']['warning_ms'])

    def test_pull_interrupts_the_sand_wave_windup_once(self):
        enemy = self.wind_up('flounder')
        release = enemy.special_attack_at
        storm = MagneticStorm(enemy.x, enemy.rect().centery)
        self.game.magnetic_storms[:] = [storm]
        self.game._update_magnetic_storms(config.game_ticks())
        self.assertEqual(enemy.special_attack_at, release)
        storm.x -= 35
        config.campaign_time_ms += 16
        self.game._update_magnetic_storms(config.game_ticks())
        self.assertEqual(enemy.special_attack_at, 0)
        interrupted_at = config.game_ticks()
        self.assertEqual(enemy.last_attack_time, interrupted_at)
        self.game._update_magnetic_storms(interrupted_at + 16)
        self.assertEqual(enemy.last_attack_time, interrupted_at)

    def test_fire_wall_reposition_cancels_the_old_windup(self):
        enemy = self.wind_up('seahorse')
        self.game._block_enemy_with_fire_walls(enemy, [enemy.rect().move(0, 12)])
        self.assertEqual(enemy.special_attack_at, 0)
        self.assertFalse(enemy.should_attack(config.game_ticks() + 1))

    def test_laser_push_past_the_entry_line_releases_the_skill_and_movement(self):
        for key in ('octopus', 'shark', 'ancient_nautilus', 'seahorse'):
            with self.subTest(key=key):
                config.campaign_time_ms = 1000
                self.game._start_game('medium', start_level=7)
                self.game.player.x, self.game.player.y = 440, 340
                self.game.player.character = 'radiation'
                enemy = self.wind_up(key, y=Enemy.ENTRY_END_Y + 8)
                deadline = enemy.special_attack_at
                enemy.entry_steps_left = 0

                config.campaign_time_ms = deadline - 120
                self.game._activate_radiation_laser(self.game.player)
                self.game.update()
                pushed_y = enemy.y
                self.assertLess(pushed_y, Enemy.ENTRY_END_Y)
                self.assertEqual(enemy.special_attack_at, 0)
                self.assertIsNone(enemy.ocean_dash_target)

                self.game.player.x += 180  # Move the live beam off the enemy.
                for frame in range(1, 18):
                    config.campaign_time_ms = deadline - 120 + frame * 17
                    self.game.update()
                self.assertGreater(enemy.y, Enemy.ENTRY_END_Y)
                self.assertIsNone(enemy.ocean_dash)
                self.assertFalse(self.game.enemy_projectiles)

    def test_out_of_position_warning_does_not_block_the_next_enemy(self):
        self.game.player.y = 340
        caster = self.wind_up('shark', y=Enemy.ENTRY_END_Y + 1)
        caster.entry_steps_left = 0
        caster.y = Enemy.ENTRY_END_Y - 1
        follower = Enemy(next(row for row in config.ENEMY_DEFS if row['key'] == 'octopus'))
        follower.x, follower.y = 440, 230
        follower.last_attack_time, follower.attack_interval = 0, 1000
        self.game.enemies.append(follower)

        self.game.update()

        self.assertGreater(caster.y, Enemy.ENTRY_END_Y - 1)
        self.assertEqual(caster.special_attack_at, 0)
        self.assertIsNone(caster.ocean_dash_target)
        self.assertGreater(follower.special_attack_at, config.game_ticks())

    def test_laser_and_ice_interrupt_a_rush_without_a_leftover_recovery(self):
        for interruption in ('laser', 'ice'):
            with self.subTest(interruption=interruption):
                config.campaign_time_ms = 1000
                self.game._start_game('medium', start_level=7)
                self.game.player.x, self.game.player.y = 440, 545
                enemy = self.wind_up('shark')
                release = config.campaign_time_ms = enemy.special_attack_at
                self.game._update_enemies(release, [])
                self.assertIsNotNone(enemy.ocean_dash)
                self.assertGreater(enemy.ocean_action_until, release)

                config.campaign_time_ms = release + 17
                if interruption == 'laser':
                    self.game.player.character = 'radiation'
                    self.game._activate_radiation_laser()
                else:
                    self.game.player.character = 'ice'
                    self.game.player.character_upgrades['ice'] = 1
                    with patch('game_core.game.random.random', return_value=0):
                        self.game._roll_character_field(self.game.player, config.game_ticks())
                self.game.update()

                self.assertIsNone(enemy.ocean_dash)
                self.assertEqual(enemy.ocean_action_until, 0)
                self.assertFalse(self.game.enemy_projectiles)

    def test_laser_damages_a_temple_rift_at_its_fixed_position(self):
        self.game._start_game('medium', start_level=10)
        now = config.game_ticks()
        self.game._spawn_temple_rift(now, -1)
        rift, = self.game.enemies
        position = rift.x, rift.y
        self.game.player.x, self.game.player.y = rift.x, 540
        self.game.player.character = 'radiation'
        self.game._activate_radiation_laser()

        self.game._update_radiation_lasers(now)

        self.assertGreater(rift.damage_taken, 0)
        self.assertEqual((rift.x, rift.y), position)

    def test_lobster_single_claw_rotates_its_art_and_contact_area(self):
        enemy = self.wind_up('lobster')
        skill = config.OCEAN_WAVE_SKILLS['lobster']
        for angle, body, opening, far_edge in (
            (0, (0, -12), (7, 16), (60, 0)),
            (90, (-12, 0), (16, -7), (0, -60)),
        ):
            with self.subTest(angle=angle):
                enemy.special_aim = angle
                shot, = make_ocean_shots(enemy, skill)
                x, y = round(shot.x), round(shot.y)
                inside = (x + body[0], y + body[1])
                canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
                shot.draw(canvas)
                pixel = canvas.get_at(inside)
                self.assertGreater(pixel.a, 200)
                self.assertGreater(pixel.r, max(pixel.g, pixel.b))
                self.assertTrue(shot.hits_rect(pygame.Rect(*inside, 1, 1)))
                for dx, dy in (opening, far_edge):
                    outside = (x + dx, y + dy)
                    self.assertEqual(canvas.get_at(outside).a, 0)
                    self.assertFalse(shot.hits_rect(pygame.Rect(*outside, 1, 1)))

    def test_tube_and_tentacle_previews_use_the_flying_sprite_and_heading(self):
        canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
        for key, offset in (('trench_tubeworm', 180), ('octopus', 0)):
            skill = config.REGIONAL_MINION_SKILLS[key]
            enemy = Enemy(next(row for row in config.ENEMY_DEFS if row['key'] == key))
            enemy.x, enemy.y = 440, 230
            enemy.special_attack_at = config.game_ticks() + 60
            enemy.ocean_dash_target = (470, 315)
            for heading in (0, 67):
                with self.subTest(key=key, heading=heading):
                    enemy.special_aim = heading
                    shot, = make_ocean_shots(enemy, skill)
                    with patch.object(ocean_skills, '_oriented_image',
                                      wraps=ocean_skills._oriented_image) as oriented:
                        draw_ocean_warning(canvas, enemy, skill, config.game_ticks())
                        oriented.assert_called_once()
                        preview = oriented.call_args
                        oriented.reset_mock()
                        shot.draw(canvas)
                        oriented.assert_called_once()
                        flying = oriented.call_args
                    self.assertIs(preview.args[0], flying.args[0])
                    self.assertEqual(preview.args[2], (heading + offset) % 360)
                    self.assertEqual(flying.args[2], preview.args[2])

    def test_rush_marker_uses_the_center_of_the_stop_pose_at_both_render_scales(self):
        cases = (('octopus', 440), ('shark', 607), ('ancient_nautilus', 440))
        for key, player_x in cases:
            self.game.player.x = player_x
            enemy = self.wind_up(key)
            target = enemy.ocean_dash_target
            with patch.multiple(enemy, x=target[0], y=target[1]):
                arrival = enemy.rect()
            deadline = enemy.special_attack_at
            skill = config.REGIONAL_MINION_SKILLS[key]
            for scale in (1, 2):
                with self.subTest(key=key, scale=scale):
                    canvas = pygame.Surface((960 * scale, 720 * scale), pygame.SRCALPHA)
                    surface = RenderSurface(canvas, (960, 720), canvas.get_size(), (0, 0), track_damage=True)
                    draw_ocean_warning(surface, enemy, skill, deadline - 120)
                    self.assertGreater(canvas.get_at(surface.point(arrival.center)).a, 125)
                    self.assertGreater(len(surface.collect_damage()), 0)
                    self.assertEqual(enemy.ocean_dash_target, target)
                    self.assertEqual(enemy.special_attack_at, deadline)

    def test_ranged_skills_charge_only_near_the_muzzle(self):
        for key in ('starfish', 'goldfish', 'seahorse', 'jellyfish', 'nudibranch', 'lobster', 'turtle', 'flounder'):
            with self.subTest(key=key):
                enemy = self.wind_up(key)
                skill = config.OCEAN_WAVE_SKILLS[key]
                enemy.x, enemy.y = 480, 195
                canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
                draw_ocean_warning(canvas, enemy, skill, config.game_ticks())
                bounds = canvas.get_bounding_rect()
                self.assertGreater(bounds.width, 0)
                muzzle = (round(enemy.x), round(enemy.y + enemy.h - 8))
                self.assertTrue(pygame.Rect(muzzle[0] - 45, muzzle[1] - 45, 90, 90).contains(bounds))
