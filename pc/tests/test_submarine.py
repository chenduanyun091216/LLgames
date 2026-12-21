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
        shot, = game.submarine_torpedoes
        start = shot.x, shot.y
        enemy = self.enemy(shot.x + 75, shot.y - 100, 10)
        nearby = self.enemy(shot.x + 125, shot.y - 110, 10)
        game.enemies[:] = [enemy, nearby]
        game.player.x -= 160
        game._update_submarine(5999)
        self.assertEqual((shot.x, shot.y), start)
        self.assertFalse(shot.trail)
        game._update_submarine(6000)
        self.assertGreater(shot.x, start[0])
        self.assertLess(shot.y, start[1])
        self.assertEqual(shot.trail[0], start)
        self.assertEqual(shot.trail[-1], (round(shot.x), round(shot.y)))
        for now in range(6017, 6300, 17):
            game._update_submarine(now)
        self.assertFalse(game.enemies)
        self.assertFalse(game.submarine_torpedoes)
        ready = game.submarine.next_torpedo
        self.assertGreater(ready, 9000)
        game._update_submarine(ready - 1)
        self.assertFalse(game.submarine_torpedoes)
        game._update_submarine(ready)
        self.assertEqual(len(game.submarine_torpedoes), 1)
        blast, = (e for e in game.explosions if e.element == 'torpedo')
        self.assertEqual(blast.shockwave_radius, Torpedo.BLAST_RADIUS)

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
        self.assertAlmostEqual(boss.hp, health - boss.max_hp * .40)
        self.assertEqual([e.element for e in game.explosions].count('sonar_break'), 1)
        self.assertEqual([e.element for e in game.explosions].count('sonar_hit'), 1)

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
        self.assertEqual(len(presentation.view.submarine_torpedoes), 1)
        self.assertEqual(len(presentation.view.submarine_sonars), 1)
        presentation.draw()

        for now in range(13000, 13100, 17):
            game._update_submarine(now)
        config.campaign_time_ms = 13100
        presentation.apply(game.snapshot(), 2)
        authoritative, = game.submarine_torpedoes
        remote, = presentation.view.submarine_torpedoes
        self.assertEqual([tuple(point) for point in remote.trail], authoritative.trail)
        presentation.draw()
