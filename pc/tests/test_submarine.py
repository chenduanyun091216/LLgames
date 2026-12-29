import math
import unittest
from unittest.mock import patch

import pygame

from game_core import config
from game_core.entities import Bullet, Enemy, GiftBox
from game_core.game import Game, GameState
from game_core.render import RenderSurface
from game_core.submarine import Sonar, Submarine, Torpedo
from online.adapters.core_adapter import OnlineGame
from online.adapters.presentation import Presentation


class SubmarineTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((600, 840))
        config.update_mobile_view((600, 840))
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)

    def break_chest(self, game, now, roll):
        box = GiftBox(300, y=280)
        box.kind = 'haste'
        bullet = Bullet(box.x, box.y, config.WEAPON_DEFS['pistol'], 'pistol')
        game.gift_boxes.append(box)
        game.bullets.append(bullet)
        with patch('game_core.game.random.random', return_value=roll):
            self.assertTrue(game._handle_bullet_gift_hit(bullet, now))
        self.assertNotIn(box, game.gift_boxes)
        self.assertNotIn(bullet, game.bullets)

    @staticmethod
    def board(game, player, now):
        hull = game.submarine
        player.x, player.y = hull.x, hull.y
        game._update_submarine(now)
        game._update_submarine(now + 1000)
        return hull

    @staticmethod
    def enemy(x, y, hp):
        enemy = Enemy(config.NORMAL_ENEMIES[0])
        enemy.x, enemy.y = x, y
        enemy.max_hp = hp
        return enemy

    def test_supply_drop_waits_for_continuous_boarding_in_both_modes(self):
        for infinite in (False, True):
            with self.subTest(infinite=infinite):
                game = Game()
                if infinite:
                    game._begin_infinite_run()
                else:
                    game._start_game('medium')
                self.break_chest(game, 100, .9)
                self.assertIsNone(game.submarine)
                self.break_chest(game, 200, .1)
                hull = game.submarine
                self.assertEqual((hull.x, hull.y), (config.battle_center_x(), config.SCREEN_HEIGHT / 2))
                game.player.x, game.player.y = hull.x, hull.y
                game._update_submarine(200)
                game._update_submarine(1199)
                self.assertIsNone(hull.pilot)
                game.player.y += 250
                game._update_submarine(1200)
                self.assertIs(self.board(game, game.player, 1400), hull)
                self.assertIs(hull.pilot, game.player)
                self.assertEqual(hull.expires_at, 62400)
                self.assertEqual(hull.hits_left, 3)

    def test_three_hits_or_time_limit_ends_protection(self):
        for hits, last in ((3, 4500), (1, 62000)):
            with self.subTest(hits=hits, clock=last):
                game = Game()
                game._start_game('medium')
                game.submarine = Submarine()
                game.player.character = 'fire'
                loadout = game.player.current_weapon, game.player.character
                hull = self.board(game, game.player, 1000)
                with patch.object(config, 'game_ticks', return_value=2200):
                    game._shoot(2200)
                    game._handle_skill_key(game.player, pygame.K_k, pygame.K_k, pygame.K_l)
                self.assertEqual(game.bullets[0].weapon_name, loadout[0])
                self.assertIs(game.fire_walls[0].owner, game.player)
                health = game.player_hp
                for index in range(hits):
                    game._damage_player(2500 + 1000 * index, 1, 'test')
                    self.assertEqual(game.player_hp, health)
                    self.assertEqual(hull.hits_left, 2 - index)
                game._update_submarine(last)
                self.assertIsNone(game.submarine)
                self.assertEqual((game.player.current_weapon, game.player.character), loadout)
                game._damage_player(last + 1000, 1, 'test')
                self.assertEqual(game.player_hp, health - 1)

    def test_torpedo_waits_then_homes_and_explodes_in_an_area(self):
        game = Game()
        game._start_game('medium')
        game.submarine = Submarine()
        self.board(game, game.player, 1000)
        game._update_submarine(4999)
        self.assertFalse(game.submarine_torpedoes)
        game._update_submarine(5000)
        self.assertEqual(len(game.submarine_torpedoes), 2)
        left, right = game.submarine_torpedoes
        center_x, center_y = game.player.rect().center
        self.assertLess(left.x, center_x)
        self.assertGreater(right.x, center_x)
        self.assertAlmostEqual(center_x - left.x, right.x - center_x)
        self.assertEqual(Torpedo.SPEED, 10)
        self.assertLess(left.visual_scale(5000), left.visual_scale(5500))
        self.assertLess(left.visual_scale(5500), left.visual_scale(5999))
        self.assertEqual(left.visual_scale(6000), 1.0)
        self.assertEqual(right.visual_scale(6000), 1.0)

        enemy = self.enemy(center_x + 75, center_y - 160, 10)
        nearby = self.enemy(center_x + 125, center_y - 170, 10)
        game.enemies[:] = [enemy, nearby]
        game.player.x -= 160
        game.player.y += 40
        moved_x, moved_y = game.player.rect().center
        game._update_submarine(5999)
        self.assertEqual((left.x, left.y), (moved_x - 32, max(20, moved_y - 52)))
        self.assertEqual((right.x, right.y), (moved_x + 32, max(20, moved_y - 52)))
        self.assertFalse(left.trail)
        self.assertFalse(right.trail)
        before = [(s.x, s.y) for s in (left, right)]
        game._update_submarine(6000)
        for shot, start in zip((left, right), before):
            self.assertLessEqual(math.dist((shot.x, shot.y), start), Torpedo.SPEED + 0.01)
            self.assertGreater(shot.x, start[0])
            self.assertLess(shot.y, start[1])
            self.assertEqual(shot.trail[0], tuple(map(round, start)))
            self.assertEqual(shot.trail[-1], (round(shot.x), round(shot.y)))
        for now in range(6017, 6600, 17):
            game._update_submarine(now)
        self.assertFalse(game.enemies)
        surviving = len(game.submarine_torpedoes)
        self.assertLess(surviving, 2)
        ready = game.submarine.next_torpedo
        self.assertEqual(ready, 8000)
        game._update_submarine(ready - 1)
        self.assertEqual(len(game.submarine_torpedoes), surviving)
        game._update_submarine(ready)
        self.assertEqual(len(game.submarine_torpedoes), surviving + 2)
        blasts = [e for e in game.explosions if e.element == 'torpedo']
        self.assertTrue(blasts)
        self.assertTrue(all(b.shockwave_radius == Torpedo.BLAST_RADIUS for b in blasts))

    def test_torpedo_scales_when_drawn_during_charge(self):
        shot = Torpedo((100, 120), 0, None, offset=(-32, -52))
        pixels = pygame.Surface((400, 400), pygame.SRCALPHA)
        surface = RenderSurface(pixels, (200, 200), (400, 400), (0, 0))
        shot.draw(surface, 0)
        shot.draw(surface, Torpedo.ARM_MS // 2)
        shot.draw(surface, Torpedo.ARM_MS)
        self.assertGreater(pixels.get_at(surface.point((100, 120))).a, 0)

    def test_two_torpedoes_split_targets_unless_only_one_enemy_exists(self):
        game = Game()
        game._start_game('medium')
        game.submarine = Submarine()
        self.board(game, game.player, 1000)
        game._update_submarine(5000)
        left, right = game.submarine_torpedoes
        center_x, center_y = game.player.rect().center
        near = self.enemy(center_x, center_y - 160, 1000)
        far = self.enemy(center_x + 220, center_y - 160, 1000)
        game.enemies[:] = [near, far]
        right_start_x = right.x
        game._update_submarine(6000)
        self.assertIsNot(left.target, right.target)
        self.assertEqual({left.target, right.target}, {near, far})
        far_shot = left if left.target is far else right
        far_start_x = left.x if far_shot is left else right_start_x
        if far_shot is left:
            far_start_x = center_x - 32
        self.assertGreater(far_shot.x, far_start_x)

        solo_game = Game()
        solo_game._start_game('medium')
        solo_game.submarine = Submarine()
        self.board(solo_game, solo_game.player, 1000)
        solo_game._update_submarine(5000)
        solo_left, solo_right = solo_game.submarine_torpedoes
        solo_x, solo_y = solo_game.player.rect().center
        single = self.enemy(solo_x, solo_y - 200, 1000)
        solo_game.enemies[:] = [single]
        solo_game._update_submarine(6000)
        self.assertIs(solo_left.target, single)
        self.assertIs(solo_right.target, single)

    def test_torpedo_damage_uses_base_6_and_inherits_all_damage_multipliers(self):
        game = Game()
        game._start_game('medium', 2)
        game._trigger_boss()
        game.boss.entered = True
        game.boss.y = 120
        game.boss.max_hp = 1000
        game.boss.hp = 1000
        enemy = self.enemy(game.boss.rect().centerx, game.boss.rect().centery, 1000)
        game.enemies[:] = [enemy]
        now = 5000
        shot = Torpedo(game.boss.rect().center, now - Torpedo.ARM_MS, None, owner=game.player)

        game._explode_submarine_torpedo(shot, now)
        self.assertAlmostEqual(enemy.remaining_health('pistol'), 994)
        self.assertAlmostEqual(game.boss.hp, 994)

        game.damage_bonus_percent = 50
        game.gift_fire_until = now + 5000
        game.enemy_freeze_until = now + 5000
        game._ice_field_damage_multiplier = 1.2
        game.player.radiation_field_until = now + 5000
        game.player.radiation_field_damage_multiplier = 1.25
        expected = 6 * 1.5 * 1.25 * 1.2 * 1.25
        enemy_hp_before = enemy.remaining_health('pistol')
        boss_hp_before = game.boss.hp

        game._explode_submarine_torpedo(shot, now)
        self.assertAlmostEqual(enemy_hp_before - enemy.remaining_health('pistol'), expected)
        self.assertAlmostEqual(boss_hp_before - game.boss.hp, expected)

    def test_torpedo_blast_survives_the_boss_defeat_transition(self):
        game = Game()
        game._start_game('medium', 2)
        game._trigger_boss()
        game.boss.entered = True
        game.boss.y = 120
        game.boss.hp = 1
        shot = Torpedo(game.boss.rect().center, 0, None)
        self.assertTrue(game._explode_submarine_torpedo(shot))
        self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
        self.assertEqual([effect.element for effect in game.explosions], ['torpedo'])

    def test_sonar_kills_enemies_above_and_hits_boss_once(self):
        game = Game()
        game._start_game('medium', 2)
        game._trigger_boss()
        game.submarine = Submarine()
        hull = self.board(game, game.player, 1000)
        hull.next_torpedo = 99999
        boss = game.boss
        boss.y = 120
        boss.entered = True
        boss.x = game.player.x
        above = self.enemy(boss.x + 80, 200, 100000)
        below = self.enemy(boss.x, game.player.y + 90, 100000)
        game.enemies[:] = [above, below]
        game._update_submarine(11999)
        self.assertFalse(game.submarine_sonars)
        game._update_submarine(12000)
        self.assertEqual(len(game.submarine_sonars), 1)
        health = boss.hp
        game._update_submarine(12300)
        game._update_submarine(12400)
        self.assertEqual(game.enemies, [below])
        self.assertAlmostEqual(boss.hp, health - (10 + boss.max_hp * .15))
        self.assertEqual([e.element for e in game.explosions].count('sonar_break'), 1)
        self.assertEqual([e.element for e in game.explosions].count('sonar_hit'), 1)

    def test_sonar_follows_moving_submarine(self):
        game = Game()
        game._start_game('medium')
        game.submarine = Submarine()
        hull = self.board(game, game.player, 1000)
        hull.next_torpedo = 99999
        game._update_submarine(12000)
        wave, = game.submarine_sonars
        game.player.x -= 120
        game.player.y += 60
        moved_x, moved_y = game.player.rect().center
        expected = (moved_x, moved_y - 112 // 2)
        target = self.enemy(expected[0], expected[1] - 120, 100000)
        game.enemies[:] = [target]
        game._update_submarine(12300)
        self.assertEqual((wave.x, wave.y), expected)
        self.assertFalse(game.enemies)

    def test_sonar_render_matches_its_sector_on_scaled_displays(self):
        wave = Sonar((100, 150), 0, None)
        wave.reach = 200
        pixels = pygame.Surface((400, 400), pygame.SRCALPHA)
        surface = RenderSurface(pixels, (200, 200), (400, 400), (0, 0))
        wave.draw(surface, Sonar.TRAVEL_MS // 2)
        self.assertGreater(pixels.get_at(surface.point((100, 50))).a, 200)
        self.assertGreater(pixels.get_at(surface.point((100, 90))).a, 0)
        self.assertEqual(pixels.get_at(surface.point((100, 185))).a, 0)

    def test_online_pilot_and_attacks_reach_the_remote_renderer(self):
        game = OnlineGame('medium')
        game.submarine = Submarine()
        first, pilot = game.all_players
        first.y = 730
        hull = self.board(game, pilot, 1000)
        game._damage_target = pilot
        game._damage_player(3000, 1, 'test')
        self.assertEqual(hull.hits_left, 2)
        self.assertEqual(pilot.hp, pilot.max_hp)
        game._update_submarine(12000)
        config.campaign_time_ms = 12020
        presentation = Presentation(pygame.Surface(game.world_size))
        presentation.apply(game.snapshot(), 2)
        self.assertEqual(presentation.view.submarine.pilot.slot, 2)
        self.assertEqual(presentation.view.submarine.hits_left, 2)
        self.assertEqual(len(presentation.view.submarine_torpedoes), 2)
        self.assertEqual(len(presentation.view.submarine_sonars), 1)
        presentation.draw()

        for now in range(13000, 13100, 17):
            game._update_submarine(now)
        config.campaign_time_ms = 13100
        presentation.apply(game.snapshot(), 2)
        self.assertEqual(len(presentation.view.submarine_torpedoes), 2)
        for authoritative, remote in zip(game.submarine_torpedoes, presentation.view.submarine_torpedoes):
            self.assertEqual([tuple(point) for point in remote.trail], authoritative.trail)
        presentation.draw()

    def test_hit_grants_half_second_invincibility_and_blinks_player_and_submarine(self):
        from game_core.game import HIT_INVINCIBILITY_MS, INVINCIBLE_BLINK_MS

        game = Game()
        game._start_game('medium')
        game.level_title_until = 0
        game._damage_player(1920, 1, 'test')
        self.assertEqual(game.player_invincible_until, 1920 + HIT_INVINCIBILITY_MS)
        self.assertEqual(HIT_INVINCIBILITY_MS, 500)
        hp_after_hit = game.player_hp
        game._damage_player(2419, 1, 'test')
        self.assertEqual(game.player_hp, hp_after_hit)

        with patch.object(game.player, 'draw') as draw_player:
            config.campaign_time_ms = 1920
            game.draw()
            self.assertEqual(draw_player.call_count, 1)
            config.campaign_time_ms = 1920 + INVINCIBLE_BLINK_MS
            game.draw()
            self.assertEqual(draw_player.call_count, 1)
            config.campaign_time_ms = 1920 + 2 * INVINCIBLE_BLINK_MS
            game.draw()
            self.assertEqual(draw_player.call_count, 2)

        game.player_invincible_until = 0
        game.submarine = Submarine()
        hull = self.board(game, game.player, 3000)
        game._damage_player(4000, 1, 'test')
        self.assertEqual(hull.hits_left, 2)
        self.assertEqual(game.player_invincible_until, 4500)
        game._damage_player(4499, 1, 'test')
        self.assertEqual(hull.hits_left, 2)
        with patch.object(hull, 'draw') as draw_sub:
            config.campaign_time_ms = 4000
            game.draw()
            self.assertEqual(draw_sub.call_count, 1)
            config.campaign_time_ms = 4000 + INVINCIBLE_BLINK_MS
            game.draw()
            self.assertEqual(draw_sub.call_count, 1)
            config.campaign_time_ms = 4500
            game.draw()
            self.assertEqual(draw_sub.call_count, 2)
        game._damage_player(4500, 1, 'test')
        self.assertEqual(hull.hits_left, 1)

    def test_pilot_avatar_renders_for_all_roles_and_caches(self):
        from game_core import submarine
        for role in ('fire', 'ice', 'water', 'radiation', 'fisher', 'unknown'):
            avatar = submarine.pilot_avatar(role)
            self.assertIsInstance(avatar, pygame.Surface)
            self.assertEqual(avatar.get_size(), (64, 64))
            self.assertIs(avatar, submarine.pilot_avatar(role))

        game = Game()
        game._start_game('medium')
        game.submarine = Submarine()
        hull = self.board(game, game.player, 1000)
        game.player.character = 'fire'
        config.campaign_time_ms = 2000
        with patch.object(submarine, 'pilot_avatar', wraps=submarine.pilot_avatar) as avatar_spy:
            game.draw()
            avatar_spy.assert_called_with('fire')
        # Non-piloting player does not request a pilot avatar.
        hull.pilot = None
        with patch.object(submarine, 'pilot_avatar', wraps=submarine.pilot_avatar) as avatar_spy:
            game.draw()
            avatar_spy.assert_not_called()

    def test_sonar_dial_renders_and_syncs_in_snapshots(self):
        from online.adapters import snapshot
        self.assertIn('next_sonar', snapshot.SCHEMA['Submarine'])

        game = Game()
        game._start_game('medium')
        game.submarine = Submarine()
        hull = self.board(game, game.player, 1000)
        hull.next_sonar = 11000
        with patch.object(hull, '_draw_sonar_dial', wraps=hull._draw_sonar_dial) as dial_spy:
            config.campaign_time_ms = 5000
            game.draw()
            dial_spy.assert_called_once()
        # Unboarded submarine does not draw the sonar dial.
        hull.pilot = None
        with patch.object(hull, '_draw_sonar_dial', wraps=hull._draw_sonar_dial) as dial_spy:
            config.campaign_time_ms = 5000
            game.draw()
            dial_spy.assert_not_called()

    def test_purchase_cost_steps_up_and_caps_at_100(self):
        for infinite in (False, True):
            with self.subTest(infinite=infinite):
                game = Game()
                if infinite:
                    game._begin_infinite_run()
                else:
                    game._start_game('medium')
                expected_costs = (25, 50, 75, 100, 100)
                game.player.gold = sum(expected_costs)

                # Drop does not count as a purchase.
                self.break_chest(game, 200, .1)
                self.assertIsNotNone(game.submarine)
                self.assertEqual(game._submarine_cost(), 25)
                # Cannot buy while a submarine is already active.
                gold_before = game.player.gold
                game._buy_submarine()
                self.assertEqual(game.player.gold, gold_before)
                self.assertEqual(game.submarine_purchases, 0)
                game._reset_submarine()

                for index, expected in enumerate(expected_costs):
                    self.assertEqual(game._submarine_cost(), expected)
                    gold_before = game.player.gold
                    game._buy_submarine()
                    self.assertEqual(game.player.gold, gold_before - expected)
                    self.assertEqual(game.submarine_purchases, index + 1)
                    self.assertIsNotNone(game.submarine)
                    game._reset_submarine()

                # Insufficient gold does not advance purchase count or cost.
                game.player.gold = 99
                game._buy_submarine()
                self.assertIsNone(game.submarine)
                self.assertEqual(game.player.gold, 99)
                self.assertEqual(game.submarine_purchases, len(expected_costs))
                self.assertEqual(game._submarine_cost(), 100)

                # New run resets submarine purchase count.
                if infinite:
                    game._begin_infinite_run()
                else:
                    game._begin_run()
                self.assertEqual(game.submarine_purchases, 0)
                self.assertEqual(game._submarine_cost(), 25)

    def test_retry_level_restores_submarine_purchases_checkpoint(self):
        game = Game()
        game._start_game('medium')
        game.player.gold = 200
        game._buy_submarine()
        self.assertEqual((game.submarine_purchases, game._submarine_cost()), (1, 50))
        game._reset_submarine()
        game._save_level_checkpoint(1000)

        game._buy_submarine()
        self.assertEqual((game.submarine_purchases, game._submarine_cost()), (2, 75))
        game._retry_level()
        self.assertEqual((game.submarine_purchases, game._submarine_cost()), (1, 50))
