import unittest
from unittest.mock import patch

import pygame

from game_core import config
from game_core.modes.run_gun.art import FieldSurface
from game_core.modes.run_gun.controls import scene_projection
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round, draw_round
from game_core.modes.run_gun.pose import GUN_ART, aim_facing, muzzle_position
from game_core.modes.run_gun.terrain_art import ground_face


class EvacuationViewportTests(unittest.TestCase):
    def test_wide_battle_draws_terrain_and_hostile_fire_in_the_new_field_of_view(self):
        canvas = pygame.Surface((844, 390), pygame.SRCALPHA)
        actor = RunGun(web_controls=True)
        lens = scene_projection(canvas, actor)
        self.assertEqual(lens.width, 1169)
        field = FieldSurface(canvas, projection=lens)
        with patch('game_core.modes.run_gun.terrain_art.image_asset', return_value=None):
            ground_face(field, actor.terrain, 0, 0)
        self.assertGreater(canvas.get_at((843, 389)).a, 245)
        with patch('game_core.modes.run_gun.hostile_fire.effect_trail') as draw:
            draw_round(field, (1125, 310, -5, 0, 60, Round.PULSE), 0, 12)
            draw.assert_called_once()
        actor.encounter.effect('evac_objective', (1150, 310), (120, 215, 210))
        with patch.object(config, 'SCR', canvas):
            actor.sync_combat_feedback(actor.encounter.snapshot(0)['feedback'], audible=False)
        self.assertEqual(actor.combat_feedback.rings[-1][1:3], (1150, 310))
        self.assertEqual(field.point((1169, 540)), (844, 390))

    def test_mouse_aim_and_render_share_the_projection_at_both_ends_of_a_room(self):
        actor = RunGun(web_controls=True, auto_fire=False)
        actor.camera = 2000
        for size in ((844, 390), (390, 844), (800, 600), (1600, 450)):
            for player_x in (2120, 2840):
                with self.subTest(size=size, player=player_x):
                    actor.x = player_x
                    canvas = pygame.Surface(size)
                    lens = scene_projection(canvas, actor)
                    field = FieldSurface(canvas, projection=lens)
                    center = (actor.x - lens.camera, actor.y - 33)
                    self.assertTrue(canvas.get_rect().collidepoint(field.point(center)))
                    with patch.object(config, 'SCR', canvas):
                        for dx, dy in ((-95, -57), (65, -133), (108, 34), (-106, 0), (0, -150), (0, 151)):
                            actor.mouse_target = field.point((center[0] + dx, center[1] + dy))
                            aim = actor.aim_override()
                            facing = aim_facing(aim, actor.facing)
                            muzzle = muzzle_position(actor.gun_hand(facing), GUN_ART['pistol'], aim, facing)
                            tx, ty = lens.scene_point(actor.mouse_target)
                            toward_cursor = pygame.Vector2(tx + lens.camera - muzzle[0], ty - muzzle[1])
                            ray = pygame.Vector2(aim).normalize()
                            self.assertGreater(toward_cursor.dot(ray), 0)
                            self.assertLess(abs(toward_cursor.cross(ray)), .1)
        self.assertEqual(scene_projection(pygame.Surface((390, 844)), actor).width, 600)

    def test_machinery_keeps_all_fixed_controls_and_native_battle_keeps_its_frame(self):
        actor = RunGun(web_controls=True)
        actor.mission.sortie.board((actor,), actor)
        for size in ((844, 390), (390, 844), (800, 600), (1600, 450)):
            canvas = pygame.Surface(size)
            field = FieldSurface(canvas, projection=scene_projection(canvas, actor))
            self.assertTrue(field.visible.contains(pygame.Rect(0, 0, 960, 540)))
            self.assertTrue(field.visible.w > 960 or field.visible.h > 540)
        desktop = RunGun(web_controls=False)
        original = scene_projection(pygame.Surface((844, 390)), desktop)
        self.assertEqual(original.width, 960)
        self.assertGreater(original.origin[0], 0)
