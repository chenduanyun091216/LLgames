import unittest
from functools import partial
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from game_core import config
from game_core.modes.run_gun.controls import SHOOT, portrait_controls, scene_bounds, sortie_actions
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.sorties import make_episode
from pc.tests.test_run_gun_breach_sorties import pilot as breach_pilot
from pc.tests.test_run_gun_finale_sorties import pilot as finale_pilot
from pc.tests.test_run_gun_summit_sorties import pilot as summit_pilot
from pc.tests.test_run_gun_vehicle_sorties import pilot as vehicle_pilot


class TouchControlsTests(unittest.TestCase):
    def test_each_midsection_can_finish_using_its_visible_touch_actions(self):
        for stage, pilot in [(0, vehicle_pilot), (1, vehicle_pilot), (2, breach_pilot),
                             (3, partial(breach_pilot, route='upper')), (3, partial(breach_pilot, route='lower')),
                             (4, summit_pilot), (5, vehicle_pilot), (6, summit_pilot),
                             (7, finale_pilot), (8, finale_pilot), (9, finale_pilot)]:
            with self.subTest(stage=stage, pilot=pilot):
                scene = make_episode(stage)
                for _ in range(12000):
                    controls = dict(dx=0, dy=0, aim=None) | pilot(scene)
                    labels = sortie_actions(scene)
                    for button in ('jump', 'shoot', 'use'):
                        controls[button] = button in labels and controls.get(button, False)
                    if scene.step(SimpleNamespace(**controls)):
                        break
                else:
                    self.fail(f'Stuck at {scene.brief()} with {labels}')

    def test_two_thumbs_can_recenter_independently_in_phone_and_tablet_layouts(self):
        for width, height in [(844, 390), (390, 844), (768, 1024)]:
            canvas = pygame.Surface((width, height))
            with self.subTest(size=canvas.get_size()), patch.object(config, 'SCR', canvas), \
                 patch.object(config, 'VIEW_SCALE', 1), patch.object(config, 'VIEW_OFFSET', (0, 0)), \
                 patch.object(pygame.display, 'get_surface', return_value=canvas), \
                 patch.object(pygame.display, 'get_window_size', return_value=canvas.get_size()), \
                 patch('game_core.modes.run_gun.game.draw_scene'):
                actor = RunGun(touch=True, auto_fire=False)
                bounds = scene_bounds(canvas)
                portrait = portrait_controls(height, bounds.h)
                buttons = actor.buttons(portrait)
                move, shoot = buttons['move'], buttons['shoot']
                if height > width:
                    self.assertGreaterEqual(move.top, 540)
                    self.assertGreaterEqual(shoot.top, 540)
                else:
                    self.assertLess(move.left, 0)
                    self.assertGreater(shoot.right, 960)

                def finger(kind, pointer, button, dx=0, dy=0):
                    x = bounds.x + (button.centerx + dx * button.w) * bounds.w / 960
                    y = bounds.y + (button.centery + dy * button.h) * bounds.h / 540
                    self.assertTrue(canvas.get_rect().collidepoint(x, y))
                    event = pygame.event.Event(kind, finger_id=pointer, x=x / width, y=y / height)
                    actor.frame([event], 0, False, None)

                finger(pygame.FINGERDOWN, 1, move, .32, 0)
                finger(pygame.FINGERDOWN, 2, shoot)
                self.assertEqual(actor.room_input()[:3], (1, 0, SHOOT))
                for dx, dy in [(0, -1), (1, -1), (0, 0)]:
                    finger(pygame.FINGERMOTION, 1, move, dx * .3, dy * .3)
                    self.assertEqual(actor.room_input()[:3], (dx, dy, SHOOT))
                finger(pygame.FINGERMOTION, 2, shoot, -.25, -.25 * shoot.w / shoot.h)
                self.assertEqual(actor.manual_aim, (-1, -1))
                finger(pygame.FINGERMOTION, 2, shoot)
                self.assertIsNone(actor.manual_aim)
                finger(pygame.FINGERUP, 1, move)
                self.assertEqual(actor.room_input()[:3], (0, 0, SHOOT))
                finger(pygame.FINGERUP, 2, shoot)
                self.assertEqual(actor.room_input()[:3], (0, 0, 0))
