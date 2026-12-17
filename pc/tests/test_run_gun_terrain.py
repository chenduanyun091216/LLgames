"""A character arriving from the lower road can climb each mandatory crossing."""
import unittest

import pygame

from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round
from game_core.modes.run_gun.pose import CLIMB_POSES, armed_pose
from game_core.modes.run_gun.stage import STAGES


class TerrainCrossingsTests(unittest.TestCase):
    def test_jump_pressed_before_landing_uses_the_full_buffer_window(self):
        for landing_tick, distance in ((8, 22), (9, 26)):
            with self.subTest(landing_tick=landing_tick):
                game = RunGun(auto_fire=False)
                game.y -= distance
                game.vy, game.grounded, game.support = 55, False, None
                game.keys.add(pygame.K_SPACE)
                game.command('jump')
                for _ in range(landing_tick - 1):
                    game.step()
                    self.assertFalse(game.grounded)
                game.step()
                self.assertTrue(game.grounded)
                game.step()
                self.assertEqual(game.vy < 0, landing_tick == 8)

    def test_fall_clears_a_buffered_jump_before_returning_to_the_checkpoint(self):
        game = RunGun(auto_fire=False)
        game.y, game.grounded, game.support = 595, False, None
        game.keys.add(pygame.K_SPACE)
        game.command('jump')
        game.step()
        self.assertEqual((game.x, game.y), game.checkpoint)
        for _ in range(2):
            game.step()
            self.assertTrue(game.grounded)
            self.assertEqual(game.y, game.checkpoint[1])

    def test_ladder_can_be_climbed_held_and_descended_while_shooting(self):
        game = RunGun()
        game.x, game.y = 728, 474
        game.support = None
        game.safe_until = 1000
        game.keys = {pygame.K_w, pygame.K_j}
        poses = set()
        for _ in range(20):
            game.step()
            self.assertTrue(game.climbing)
            poses.add(armed_pose(game.tick, False, False, False, climb_y=game.y))
        self.assertEqual(poses, set(CLIMB_POSES))
        midway = game.y
        held_pose = armed_pose(game.tick, False, False, False, climb_y=midway)
        self.assertAlmostEqual(midway, 418)
        self.assertTrue(any(event[2] == 'shoot_pistol' for event in game.encounter.events))
        for keys in ({pygame.K_j}, {pygame.K_LCTRL, pygame.K_d, pygame.K_w, pygame.K_j}):
            game.keys = keys
            for _ in range(10):
                game.step()
            self.assertEqual((game.x, game.y), (728, midway))
            self.assertEqual(armed_pose(game.tick, False, False, False, climb_y=game.y), held_pose)
        game.keys = {pygame.K_w, pygame.K_j}
        for _ in range(30):
            game.step()
        self.assertEqual(game.y, 345)
        game.keys = {pygame.K_s, pygame.K_j}
        for _ in range(10):
            game.step()
        self.assertAlmostEqual(game.y, 373)
        game.keys = {pygame.K_k, pygame.K_d}
        game.jump_buffer = 6
        game.step()
        self.assertFalse(game.climbing)
        self.assertLess(game.vy, 0)

    def test_lowering_from_drydock_catwalk_lands_on_sloped_ground(self):
        game = RunGun(3)
        game.x, game.y, game.support = 310, game.platforms[0].top, 0
        game.keys = {pygame.K_s, pygame.K_k}
        game.jump_buffer = 6
        game.step()
        self.assertGreater(game.y, game.platforms[0].top)
        game.keys.clear()
        for _ in range(30):
            game.step()
        self.assertTrue(game.grounded)
        self.assertEqual(game.y, game.terrain.floor_y(game.x))

    def test_gunfire_stops_at_solid_ground_and_passes_open_catwalks(self):
        game = RunGun()
        game.keys = {pygame.K_j, pygame.K_KP2}
        for _ in range(6):
            game.step()
        self.assertFalse(game.bullets)
        self.assertTrue(any(event[2] == 'cover' and event[4] == 400 for event in game.encounter.events))

        shot = [725, 338, 0, 12, 120, Round.PULSE]
        game.encounter.shots.append(shot)
        game.encounter.advance_shots((game,))
        self.assertIn(shot, game.encounter.shots)
        self.assertGreater(shot[1], game.platforms[1].top)
        for _ in range(12):
            game.encounter.advance_shots((game,))
        self.assertNotIn(shot, game.encounter.shots)
        self.assertEqual(game.encounter.events[-1][2:5], ('cover', 725, 474))

    def test_lower_route_stops_at_each_wall_and_its_ladder_reaches_the_roof(self):
        for stage in range(len(STAGES)):
            game = RunGun(stage)
            operations = game.mission.operations
            operations.index = len(operations.route)
            game.mission.sortie.finished_at = 0
            game.safe_until = 10000
            for wall in game.terrain.barriers:
                with self.subTest(stage=stage, wall=wall.left):
                    game.x = wall.left - 69
                    game.y = game.terrain.floor_y(game.x)
                    game.vx = game.vy = 0.
                    game.support, game.grounded = None, True
                    game.keys = {game.bindings['right']}
                    for _ in range(35):
                        game.step()
                    self.assertEqual(game.x, wall.left - 14)
                    game.keys = {game.bindings['up']}
                    for _ in range(85):
                        game.step()
                    self.assertLessEqual(game.y, wall.top + 1)
                    game.keys = {game.bindings['right']}
                    for _ in range(65):
                        game.step()
                    self.assertGreater(game.x, wall.right)
