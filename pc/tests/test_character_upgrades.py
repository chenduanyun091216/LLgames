import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.bosses.abyss import AbyssProjectile
from game_core.character_fields import draw_air_wave, draw_player_fields
from game_core.entities import BossProjectile, Enemy, Lightning, SkillProjectile
from game_core.game import Game
from game_core.render import RenderSurface
from game_core.bosses.trench import TrenchSpire


class CharacterUpgradeTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((960, 720))
        self.addCleanup(pygame.quit)
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        self.now = config.campaign_time_ms = 10000

    def game(self, *, desktop=True, size=(960, 720), level=1):
        config.update_mobile_view(size)
        game = Game(desktop_controls=desktop, web=not desktop, mobile_web=not desktop)
        game._start_game('medium', level)
        game.mobile_controls.auto_fire = False
        return game

    def equip(self, game, key, level):
        if key not in game.player.owned_characters:
            game.player.owned_characters.append(key)
        self.assertTrue(game.try_switch_character(key))
        game.player.character_upgrades[key] = level

    def cast(self, game, value):
        with patch('game_core.game.random.random', return_value=value) as roll:
            if game.player.character == 'radiation':
                game._activate_radiation_laser(game.player)
            else:
                game._handle_mobile_action('skill1')
        return roll

    def test_shop_charges_purchase_price_at_every_level_and_caps_it(self):
        for desktop, size, endless in ((True, (960, 720), False), (False, (390, 844), True),
                                       (False, (844, 390), False)):
            game = self.game(desktop=desktop, size=size)
            if endless:
                game._begin_infinite_run()
            game._open_shop()
            for key, definition in config.CHARACTER_DEFS.items():
                target = f'character_upgrade:{key}'
                cost = game._character_cost(definition)
                with self.subTest(size=size, key=key):
                    if not endless:
                        rects = game._mobile_shop_rects()
                        self.assertNotIn(target, rects)
                        game.player.gold = cost
                        game._handle_click(rects[f'character:{key}'].center)
                        self.assertEqual(game.player.gold, 0)
                    for level in (1, 2, 3):
                        self.assertEqual(game._character_upgrade_cost(key), cost)
                        rect = game._mobile_shop_rects()[target]
                        self.assertTrue(config.SCR.get_rect().contains(rect))
                        game.player.gold = cost - 1
                        game._handle_click(rect.center)
                        self.assertIn('金币不足', game.shop_notice)
                        self.assertEqual(game.player.character_upgrades.get(key, 0), level - 1)
                        game.player.gold = cost
                        game._handle_click(rect.center)
                        self.assertEqual(game.player.gold, 0)
                        self.assertEqual(game.player.character_upgrades[key], level)
                    self.assertNotIn(target, game._mobile_shop_rects())
                    game.draw()

    def test_checkpoints_keep_upgrades_and_refund_progress_after_checkpoint(self):
        game = self.game()
        self.equip(game, 'water', 1)
        game.player.gold = 100
        game._start_level(2)
        self.assertEqual(game.player.character_upgrades['water'], 1)
        game._open_shop()
        game._handle_click(game._mobile_shop_rects()['character_upgrade:water'].center)
        self.assertEqual(game.player.character_upgrades['water'], 2)
        self.assertLess(game.player.gold, 100)
        game._retry_level()
        self.assertEqual(game.player.character_upgrades, {'water': 1})
        self.assertEqual(game.player.gold, 100)

    def test_successful_cast_rolls_once_with_exact_boundary_and_durations(self):
        cases = (
            ('ice', 'enemy_freeze_until', .50, (1000, 1500, 2000)),
            ('water', 'swift_field_until', .30, (5000, 6000, 7000)),
            ('fire', 'fire_shield_until', .50, (8000, 8000, 8000)),
            ('radiation', 'radiation_field_until', .25, (8000, 8000, 8000)),
        )
        for key, attr, chance, durations in cases:
            for level, duration in enumerate(durations, 1):
                with self.subTest(key=key, level=level):
                    game = self.game()
                    self.equip(game, key, level)
                    owner = game if key == 'ice' else game.player
                    self.cast(game, chance).assert_called_once_with()
                    self.assertEqual(getattr(owner, attr), 0)
                    self.cast(game, .0).assert_not_called()
                    game = self.game()
                    self.equip(game, key, level)
                    owner = game if key == 'ice' else game.player
                    self.cast(game, chance - .001).assert_called_once_with()
                    self.assertEqual(getattr(owner, attr), self.now + duration)
        game = self.game()
        self.equip(game, 'ice', 0)
        self.cast(game, .0).assert_not_called()
        self.assertEqual(game.enemy_freeze_until, 0)

    def test_ice_freezes_small_enemy_and_orochi_windup_while_inflight_shot_moves(self):
        game = self.game(level=10)
        game._trigger_boss()
        self.equip(game, 'ice', 3)
        boss = game.boss
        boss.entered, boss.y, boss.fight_start_time = True, 100, self.now - 1000
        boss.side_head, boss.side_head_at = -1, self.now - 500
        enemy = Enemy(next(definition for definition in config.ENEMY_DEFS if definition.get('zongzong')))
        enemy.y = 210
        game.enemies = [enemy]
        shot = BossProjectile(60, 240, 0, 3)
        game.boss_projectiles = [shot]
        self.cast(game, .0)
        original_x = boss.x
        for now in (self.now + 17, self.now + 1999):
            config.campaign_time_ms = now
            game.update()
            self.assertEqual((boss.x, enemy.y), (original_x, 210))
            self.assertEqual(game.boss_projectiles, [shot])
        self.assertGreater(shot.y, 240)
        config.campaign_time_ms = self.now + 2000
        game.update()
        self.assertNotEqual(boss.x, original_x)
        self.assertGreater(enemy.y, 210)
        self.assertEqual(game.boss_projectiles, [shot])
        config.campaign_time_ms = self.now + 2400
        game.update()
        self.assertEqual(len(game.boss_projectiles), 7)

    def test_water_speed_and_fire_shield_expire_at_deadline(self):
        game = self.game()
        self.equip(game, 'water', 1)
        self.cast(game, .0)
        game.player.last_shot_time = self.now
        self.assertFalse(game.player.can_shoot(self.now + 359))
        self.assertTrue(game.player.can_shoot(self.now + 360))
        self.assertAlmostEqual(game._player_speed(game.player, self.now + 4999), 5.2 * 1.15)
        self.assertAlmostEqual(game._player_speed(game.player, self.now + 5000), 5.2)
        game.player.last_shot_time = self.now + 5000
        self.assertFalse(game.player.can_shoot(self.now + 5449))
        self.assertTrue(game.player.can_shoot(self.now + 5450))
        with patch('game_core.game.random.random', return_value=.30):
            game._handle_mobile_action('skill2')
        game.player.last_shot_time = self.now
        self.assertFalse(game.player.can_shoot(self.now + 333))
        self.assertTrue(game.player.can_shoot(self.now + 334))

        for level, hits in enumerate((2, 3, 4), 1):
            with self.subTest(level=level):
                game = self.game()
                self.equip(game, 'fire', level)
                self.cast(game, .0)
                hp = game.player_hp
                game.player_invincible_until = self.now + 1
                game._damage_player(self.now, 2, 'test')
                self.assertEqual(game.player.fire_shield_hits, hits)
                for i in range(1, hits + 1):
                    game._damage_player(self.now + i, 100, 'test')
                    self.assertEqual(game.player_hp, hp)
                    self.assertEqual(game.player.fire_shield_hits, hits - i)
                game._damage_player(self.now + hits + 1, 1, 'test')
                self.assertEqual(game.player_hp, hp - 1)
                game = self.game()
                self.equip(game, 'fire', level)
                self.cast(game, .0)
                game._damage_player(self.now + 7999, 1, 'test')
                self.assertEqual(game.player_hp, hp)
                game._damage_player(self.now + 8000, 1, 'test')
                self.assertEqual(game.player_hp, hp - 1)

    def test_fire_armor_shows_projectile_impact_on_every_charge(self):
        game = self.game()
        self.equip(game, 'fire', 1)
        self.cast(game, .0)
        hp = game.player_hp
        invincible_until = game.player_invincible_until
        center = game.player.rect().center
        with patch('game_core.game.play_sound') as sound:
            for index, remaining in enumerate((1, 0), start=1):
                now = self.now + 16 * index
                game.enemy_projectiles.append(BossProjectile(*center, 0, 0))
                self.assertFalse(game._update_enemy_projectiles(now, ()))
                self.assertEqual(game.player_hp, hp)
                self.assertEqual(game.player.fire_shield_hits, remaining)
                self.assertEqual(game.player.animation_hit_at, now)
                self.assertEqual(game.player_invincible_until, invincible_until)
                impact = game.explosions[-1]
                self.assertEqual((impact.element, impact.x, impact.y), ('fire_shield', *center))
                self.assertEqual(sound.call_count, index)
                sound.assert_called_with('player_hit')

            game.enemy_projectiles.append(BossProjectile(*center, 0, 0))
            game._update_enemy_projectiles(self.now + 48, ())
            self.assertEqual(game.player_hp, hp - 1)
            self.assertEqual(len(game.explosions), 2)
            self.assertEqual(game.player_hit_impact[1], center)

    def test_ice_field_boosts_enemy_and_boss_damage_until_deadline(self):
        for level, (duration, ice_boost) in enumerate(((1000, 1.20), (1500, 1.25), (2000, 1.30)), 1):
            with self.subTest(level=level):
                config.campaign_time_ms = self.now
                game = self.game()
                game._trigger_boss()
                game.boss.entered, game.boss.y = True, 100
                self.equip(game, 'ice', level)
                self.cast(game, .0)
                game._shoot(self.now)
                bullet = game.bullets[0]
                enemy = Enemy(config.ENEMY_DEFS[0])
                enemy.y, enemy.max_hp = 210, 100
                for offset, multiplier in ((duration - 1, ice_boost), (duration, 1.0)):
                    config.campaign_time_ms = self.now + offset
                    damage_before = enemy.damage_taken
                    game._apply_bullet_passive(enemy, bullet, config.game_ticks())
                    self.assertAlmostEqual(enemy.damage_taken - damage_before, multiplier * bullet.damage)
                    shot = SkillProjectile(game.boss.x, 100, 0, 6, 'fireball', owner=game.player)
                    shot.damage = 1
                    hp = game.boss.hp
                    game._hit_boss_with_fireball(shot)
                    self.assertAlmostEqual(hp - game.boss.hp, multiplier)
                    hp = game.boss.hp
                    bolt = Lightning(480, 320, [game.boss], 3, gift=True)
                    bolt.spawn_time -= bolt.TRAVEL_MS
                    game.lightnings.append(bolt)
                    game._update_lightnings(config.game_ticks())
                    self.assertAlmostEqual(hp - game.boss.hp, 2 * multiplier)

    def test_ice_field_boosts_burn_damage(self):
        game = self.game()
        game._begin_infinite_run()
        self.equip(game, 'ice', 1)
        self.cast(game, .0)
        enemy = Enemy(config.ENEMY_DEFS[0])
        enemy.y, enemy.max_hp = 210, 100
        enemy.burning = enemy.burn_damage = True
        enemy.burn_start = enemy.last_burn_tick = self.now
        enemy.burn_duration = 3000
        game.enemies = [enemy]
        config.campaign_time_ms = self.now + 500
        game._update_enemies(config.game_ticks(), [])
        self.assertAlmostEqual(enemy.burn_hits, 1.2)
        config.campaign_time_ms = self.now + 1000
        game._update_enemies(config.game_ticks(), [])
        self.assertAlmostEqual(enemy.burn_hits, 2.2)
        config.campaign_time_ms = self.now + 1500
        game._update_enemies(config.game_ticks(), [])
        self.assertAlmostEqual(enemy.burn_hits, 3.2)

    def test_field_timer_stays_near_the_character_when_it_can_clear_a_button_to_the_side(self):
        game = self.game()
        logical = (480, 1039)
        pixels = (960, 2078)
        surface = pygame.Surface(pixels, pygame.SRCALPHA)
        target = RenderSurface(surface, logical, pixels, (0, 0))
        bounds = pygame.Rect(0, 0, 56, 66)
        bounds.center = (240, 875)
        button = pygame.Rect(106, 739, 60, 60)
        with patch.object(target, 'blit_pixels', wraps=target.blit_pixels) as blit:
            badge = draw_player_fields(target, game.player, bounds, 1.18, self.now, game.font_countdown,
                                       ice_until=self.now + 1000, obstacles=(button,))
        digits = blit.call_args.args[0]
        expected = config.make_font(32, face='number').render('1.0s', True, (249, 251, 255))
        self.assertEqual(pygame.image.tobytes(digits, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))
        self.assertTrue(surface.get_bounding_rect())
        self.assertLessEqual(badge.right, bounds.centerx)
        self.assertFalse(badge.colliderect(button))
        self.assertLess(bounds.top - badge.bottom, 55)

    def test_air_wave_can_expand_into_the_view_after_resizing(self):
        size = (480, 720)
        surface = pygame.Surface(size, pygame.SRCALPHA)
        target = RenderSurface(surface, size, size, (0, 0))
        wave = (800, 460, self.now)
        draw_air_wave(target, wave, self.now)
        self.assertFalse(surface.get_bounding_rect())
        draw_air_wave(target, wave, self.now + 300)
        self.assertTrue(surface.get_bounding_rect())

    def test_radiation_boosts_hits_and_all_levels_clear_only_flying_shots_once(self):
        for level, multiplier in enumerate((1.40, 1.55, 1.70), 1):
            with self.subTest(level=level):
                config.campaign_time_ms = self.now
                game = self.game()
                self.equip(game, 'radiation', level)
                with patch('game_core.game.random.random', return_value=0) as roll:
                    game._handle_mobile_action('dart')
                    roll.assert_called_once_with()
                game._shoot(self.now)
                bullet = game.bullets[0]
                enemy = Enemy(config.ENEMY_DEFS[0])
                enemy.y = 150
                enemy.max_hp = 100
                game.enemies.append(enemy)
                end = game.player.radiation_field_until
                self.assertEqual(end, self.now + 8000)
                game._apply_bullet_passive(enemy, bullet, end - 1)
                self.assertAlmostEqual(enemy.damage_taken, multiplier * bullet.damage)
                game._apply_bullet_passive(enemy, bullet, end)
                self.assertAlmostEqual(enemy.damage_taken, (multiplier + 1) * bullet.damage)

                aimed = AbyssProjectile('guided_missile', 150, 180, speed=3, warning_ms=0, active_ms=20000)
                queued = AbyssProjectile('guided_missile', 150, 180, speed=3, warning_ms=12000)
                ground = TrenchSpire(150, 400, 25, 40, 6000)
                game.boss_projectiles = [aimed, queued, ground]
                game.enemy_projectiles = [BossProjectile(50, 180, 0, 3)]
                game._update_character_fields(end - 1)
                self.assertEqual(len(game.boss_projectiles), 3)
                game._update_character_fields(end)
                self.assertEqual(game.bullets, [bullet])
                self.assertEqual(game.boss_projectiles, [queued, ground])
                self.assertFalse(game.enemy_projectiles)
                self.assertEqual(game.enemies, [enemy])
                self.assertEqual(game.radiation_wave, (game.player.x, game.player.y, end))
                game.enemy_projectiles.append(BossProjectile(80, 180, 0, 3))
                game._update_character_fields(end + 500)
                self.assertEqual(len(game.enemy_projectiles), 1)
                self.assertIsNone(game.radiation_wave)
