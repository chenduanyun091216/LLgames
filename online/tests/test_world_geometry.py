"""Both renderer seats use the host-selected logical geometry, never device pixels."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import pygame
from game_core import config
from game_core.entities import Player
from game_core.game import Game
from game_core.render import RenderSurface
from online.adapters.core_adapter import OnlineGame
from online.adapters.presentation import Presentation
from online.client.integrated import LAN
from online.shared.world import WORLD_SIZES


class WorldGeometryTests(unittest.TestCase):
    def test_both_clients_use_identical_room_world_on_all_new_stages(self):
        for orientation, size in WORLD_SIZES.items():
            for level in (9, 10, 11):
                with self.subTest(orientation=orientation, level=level):
                    game = OnlineGame(orientation=orientation)
                    game._start_level(level)
                    if not game.boss:
                        game._trigger_boss()
                    self.assertEqual((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), size)
                    for player in game.all_players:
                        self.assertGreaterEqual(player.rect().left, 0)
                        self.assertLessEqual(player.rect().right, size[0])
                    snapshot = json.loads(json.dumps(game.snapshot()))
                    self.assertEqual(snapshot['world_size'], list(size))
                    for slot in (1, 2):
                        view = Presentation(pygame.Surface((960, 720)))
                        view.apply(snapshot, slot)
                        view.draw()
                        self.assertEqual(view.surface.get_size(), size)
                        self.assertEqual((config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT),
                                         (180, 780) if orientation == 'landscape' else (0, 480))
                        self.assertEqual(config.GAME_AREA_BOTTOM, 591)
                        self.assertEqual(view.view.boss.x, game.boss.x)
                        self.assertEqual(view.view.player.slot, slot)
                    game.step()
                    self.assertEqual((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), size)

    def test_two_players_can_reach_the_expanded_landscape_edges(self):
        game = OnlineGame()
        game.set_input(1, -1, 0, False)
        game.set_input(2, 1, 0, False)
        for _ in range(80):
            game.step()
        left, right = (player.rect() for player in game.all_players)
        self.assertEqual((left.left, right.right), (180, 780))

    def test_landscape_client_fits_room_player_art_between_its_own_hud_columns(self):
        with patch.dict(vars(config)):
            host = OnlineGame()
            host.set_input(1, -1, 0, False)
            host.set_input(2, 1, 0, False)
            for _ in range(80):
                host.step()
            positions = tuple(player.x for player in host.all_players)
            state = dict(host.snapshot(), match_id='fit-to-hud', mode='campaign')
            window = pygame.display.set_mode((960, 720))
            config.update_mobile_view(window.get_size())
            config.WEB_SAFE_INSETS = (66, 0, 100, 0)
            game = Game(web=True, mobile_web=True)
            game.fit_battlefield()
            left, right = config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT
            client = LAN(SimpleNamespace(slot=1, error='', send=lambda message: None))
            offsets = []
            composite = RenderSurface.composite_onto

            def draw(surface, target, *, offset, blit_flags):
                offsets.append(offset)
                composite(surface, target, offset=offset, blit_flags=blit_flags)

            with patch.object(RenderSurface, 'composite_onto', draw):
                client.battle(game, state, [], False, None, window)

            offset, = offsets
            drawn = [client.world_target.point((x, 0))[0] + offset[0] for x in positions]
            radius = Player.sprite_half_width(config.ACTOR_BASE_SCALE)
            self.assertGreaterEqual(drawn[0] - radius, left)
            self.assertLessEqual(drawn[1] + radius, right)
            self.assertEqual(tuple(player.x for player in client.presentation.view.all_players), positions)
            self.assertEqual(tuple(player.x for player in host.all_players), positions)

    def test_orientation_changes_geometry_not_damage_speed_or_hp(self):
        landscape = OnlineGame('hard', orientation='landscape')
        portrait = OnlineGame('hard', orientation='portrait')
        for game in (landscape, portrait):
            before = game.player.x
            game.set_input(1, 1, 0, False)
            game.step()
            self.assertAlmostEqual(game.player.x - before, 5.2)
            game._damage_target = game.player
            game._damage_player(100, 2, 'fixture')
            self.assertEqual(game.player.hp, 2)
            self.assertEqual(game.player.invincible_until, 650)
        self.assertRaises(ValueError, OnlineGame, orientation='upside_down')

    def test_revive_spawns_inside_portrait_world(self):
        game = OnlineGame(orientation='portrait')
        p = game.all_players[1]
        game._damage_target = p
        game._damage_player(0, p.hp, 'fixture')
        self.assertFalse(p.alive)
        for _ in range(180):
            game.step()
        self.assertTrue(p.alive)
        self.assertLess(p.rect().right, 480)
        self.assertGreater(p.rect().left, 0)

    def test_reject_inconsistent_geometry_from_snapshot(self):
        game = OnlineGame()
        snapshot = game.snapshot()
        snapshot['world_size'] = [999, 999]
        view = Presentation(pygame.Surface((960, 720)))
        self.assertRaises(ValueError, view.apply, snapshot)


if __name__ == '__main__':
    unittest.main()
