import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from game_core import config
from game_core.modes.run_gun import hud
from game_core.modes.run_gun.art import web_hud_surface
from game_core.modes.run_gun.controls import (SHOOT, SORTIE_ACTIONS, portrait_controls, scene_bounds,
                                              sortie_actions, web_stick_area, web_toolbar)
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hud import InteractionHint, draw_touch
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.sorties import make_episode
from game_core.modes.run_gun.touch_icons import action_icon
from game_core.render import RenderSurface
from pc.tests.test_run_gun_handovers import rescue_inputs


class TouchControlsTests(unittest.TestCase):
    def test_web_stick_is_neutral_on_contact_at_the_edge_of_its_area(self):
        canvas = pygame.Surface((480, 1000))
        with patch.multiple(config, SCR=canvas, WEB_SAFE_INSETS=(20, 30, 20, 30)):
            actor = RunGun(touch=True, web_controls=True, auto_fire=False)
            pad = web_stick_area(canvas, actor.buttons()['move'])
            for x in (pad.left + 5, pad.right - 5):
                with self.subTest(x=x):
                    point = (x, pad.bottom - 5)
                    actor.touch_down(1, point)
                    self.assertEqual(actor.room_input()[:2], (0, 0))
                    actor.touch_motion(1, (x + 18, point[1]))
                    self.assertGreater(actor.room_input()[0], 0)
                    self.assertEqual(actor.room_input()[1], 0)
                    actor.touch_up(1)
                    self.assertEqual(actor.room_input()[:2], (0, 0))

    def test_short_and_full_stick_travel_match_the_authoritative_walk_speed(self):
        with patch.object(config, 'SCR', pygame.Surface((960, 540))):
            client = RunGun(touch=True, web_controls=True, auto_fire=False)
            room = RunGunRoom()
            x, y = client.buttons()['move'].center
            client.touch_down(1, (x, y))
            for travel, expected in ((10, .441), (34, 1)):
                client.touch_motion(1, (x + travel, y))
                dx, dy, held, _ = client.room_input()
                self.assertEqual(dx, expected)
                room.mode_input(1, dict(type='mode_input', x=dx, y=dy, held=held))
                for _ in range(10):
                    client.step()
                    room.step()
                self.assertAlmostEqual(client.vx, 245 * expected)
                self.assertAlmostEqual(room.actors[0].vx, client.vx)

    def test_short_off_angle_swipe_keeps_its_shot_until_the_next_tick(self):
        canvas = pygame.Surface((960, 540))
        with patch.object(config, 'SCR', canvas):
            for web in (False, True):
                with self.subTest(web=web):
                    actor = RunGun(touch=True, web_controls=web, auto_fire=False)
                    x, y = actor.buttons()['shoot'].center
                    actor.touch_down(2, (x, y))
                    actor.touch_motion(2, (x - 42, y - 14))
                    actor.touch_up(2)
                    self.assertEqual(actor.room_input(), (0, 0, SHOOT, (-1, -.3333)))
                    actor.step()
                    self.assertEqual(actor.aim, (-1, -.3333))
                    self.assertEqual(len(actor.bullets), 1)
                    actor.consume_presses()
                    self.assertEqual(actor.room_input(), (0, 0, 0, None))

    def test_top_hud_and_progress_bars_leave_room_for_both_web_toolbar_buttons(self):
        if not pygame.font.get_init():
            pygame.font.init()
            hud.font_at.cache_clear()
            self.addCleanup(pygame.font.quit)
            self.addCleanup(hud.font_at.cache_clear)
        for width, height, insets in [(390, 844, (0, 0, 0, 0)), (390, 844, (0, 53, 0, 38)),
                                      (844, 390, (52, 6, 45, 26)), (1024, 768, (0, 0, 0, 0)),
                                      (1680, 720, (0, 0, 0, 0))]:
            logical_w = 480 if height > width else 960
            canvas = pygame.Surface((logical_w, round(height * logical_w / width)))
            target = pygame.Surface((width, height))
            portrait = portrait_controls(height, scene_bounds(target).h)
            with self.subTest(size=(width, height)), patch.multiple(config, SCR=canvas, WEB_SAFE_INSETS=insets):
                actor = RunGun(touch=True, web_controls=True)
                draw = web_hud_surface(target, portrait)
                screen = RenderSurface(target, canvas.get_size(), target.get_size(), (0, 0))
                pause, fullscreen = web_toolbar(canvas, touch=True)
                self.assertEqual(pause, actor.buttons()['pause'])
                self.assertEqual(pause.x, fullscreen.x)
                self.assertEqual(pause.size, fullscreen.size)
                self.assertGreater(fullscreen.top, pause.bottom)
                self.assertEqual(web_toolbar(canvas, touch=False)[1], pause)
                actor.camera = actor.encounter.boss['x'] - 900
                with patch.object(hud, 'panel', wraps=hud.panel) as panels, \
                        patch.object(hud, 'bar', wraps=hud.bar) as bars:
                    hud.draw_hud(actor, draw, draw, portrait=portrait)
                    actor.mission.sortie.episode = make_episode(0)
                    hud.draw_sortie_hud(actor, draw, draw, portrait)
                    for call in (*panels.call_args_list, *bars.call_args_list):
                        box = pygame.Rect(draw.rect(call.args[1]))
                        self.assertLess(box.right, screen.rect(fullscreen)[0])

    def test_web_buttons_and_guide_share_icons_for_every_loadout_and_sortie_phase(self):
        surface = pygame.Surface((960, 540), pygame.SRCALPHA)
        target = RenderSurface(surface, surface.get_size(), surface.get_size(), (0, 0))
        with patch.object(config, 'SCR', surface), patch('game_core.modes.run_gun.hud.label_image') as label:
            actor = RunGun(touch=True, web_controls=True)
            actor.player.owned_characters.append('water')
            actor.player.owned_weapons.append('rifle')
            for character in (None, *config.CHARACTER_DEFS):
                surface.fill((0, 0, 0, 0))
                actor.player.character = character
                draw_touch(actor, target, actor.buttons())
                for name, rect in actor.buttons().items():
                    self.assertTrue(action_icon(actor, name).get_bounding_rect())
                    self.assertTrue(surface.subsurface(rect).get_bounding_rect())
            ordinary = action_icon(actor, 'use')
            rescue = InteractionHint('救援', '救出水人')
            self.assertIsNot(ordinary, action_icon(actor, 'use', interaction=rescue))
            draw_touch(actor, target, actor.buttons(), interaction=rescue)
            for phase, actions in SORTIE_ACTIONS.items():
                actor.mission.sortie.episode = SimpleNamespace(phase=phase, missile_cooldown=0)
                with self.subTest(phase=phase):
                    for name in actions:
                        self.assertTrue(action_icon(actor, name).get_bounding_rect())
                    draw_touch(actor, target, actor.buttons())
            label.assert_not_called()

    def test_cooldown_changes_icon_ring_and_release_restores_ready_art(self):
        surface = pygame.Surface((960, 540))
        target = RenderSurface(surface, surface.get_size(), surface.get_size(), (0, 0))
        with patch.object(config, 'SCR', surface):
            actor = RunGun(touch=True, web_controls=True)
            actor.player.character = 'water'
            buttons = actor.buttons()

            def skill_pixels():
                surface.fill((0, 0, 0))
                draw_touch(actor, target, buttons)
                return pygame.image.tobytes(surface.subsurface(buttons['skill1']), 'RGB')

            ready = skill_pixels()
            actor.cast_ready['water_heal'] = actor.tick + 60
            self.assertNotEqual(skill_pixels(), ready)
            actor.tick += 60
            self.assertEqual(skill_pixels(), ready)

    def test_web_layout_keeps_the_floating_stick_clear_of_every_action(self):
        for size, insets in [((960, 444), (52, 6, 45, 26)), ((960, 312), (35, 0, 38, 18)),
                             ((480, 1039), (0, 55, 0, 42)), ((480, 640), (0, 20, 0, 20)),
                             ((480, 547), (20, 12, 20, 12))]:
            canvas = pygame.Surface(size)
            with self.subTest(size=size), patch.multiple(config, SCR=canvas, WEB_SAFE_INSETS=insets):
                actor = RunGun(touch=True, web_controls=True)
                actor.player.owned_weapons.append('rifle')
                actor.player.owned_characters.append('water')
                actor.player.character = 'water'
                buttons = actor.buttons()
                pad = web_stick_area(canvas, buttons['move'])
                left, top, right, bottom = insets
                safe = pygame.Rect(left, top, size[0] - left - right, size[1] - top - bottom)
                self.assertTrue(pad.contains(buttons['move']))
                for name, rect in buttons.items():
                    self.assertTrue(safe.contains(rect))
                    self.assertFalse(any(other != name and rect.colliderect(box) for other, box in buttons.items()))
                    if name != 'move':
                        self.assertFalse(pad.colliderect(rect), name)
                    if name != 'pause' and portrait_controls(size[1], scene_bounds(canvas).h):
                        self.assertGreaterEqual(rect.top, scene_bounds(canvas).bottom)
                self.assertLess(buttons['hero'].right, buttons['shoot'].left)
                self.assertLess(buttons['auto_fire'].bottom, pad.top)
                actor.mission.sortie.episode = make_episode(0)
                self.assertEqual(actor.buttons(), {key: buttons[key] for key in
                                                    ('move', 'pause', *sortie_actions(actor.mission.sortie.episode))})

    def test_web_action_can_slide_into_fire_while_the_other_thumb_moves(self):
        canvas = pygame.Surface((960, 540))
        with patch.multiple(config, SCR=canvas, VIEW_OFFSET=(0, 0), VIEW_SCALE=1, WEB_SAFE_INSETS=(0, 0, 0, 0)), \
                patch.object(pygame.display, 'get_window_size', return_value=canvas.get_size()), \
                patch('game_core.modes.run_gun.game.draw_scene'):
            actor = RunGun(touch=True, auto_fire=False, web_controls=True)
            buttons = actor.buttons()
            pad = web_stick_area(canvas, buttons['move'])
            origin = (pad.right - buttons['move'].w // 2, buttons['move'].centery)
            self.assertFalse(buttons['move'].collidepoint(origin))

            def finger(kind, pointer, point, elapsed=0):
                actor.frame([pygame.event.Event(kind, finger_id=pointer, x=point[0] / 960, y=point[1] / 540)],
                            elapsed, False, None)

            finger(pygame.FINGERDOWN, 1, origin)
            self.assertEqual(actor.move_origin, origin)
            finger(pygame.FINGERMOTION, 1, (origin[0] + 25, origin[1]))
            shoot = buttons['shoot'].center
            for action in ('jump', 'skill1'):
                with self.subTest(action=action):
                    finger(pygame.FINGERDOWN, 2, buttons[action].center)
                    if action == 'jump':
                        self.assertGreater(actor.jump_buffer, 0)
                    else:
                        self.assertIn('fisher_grenade', actor.cast_ready)
                    finger(pygame.FINGERMOTION, 2, shoot)
                    finger(pygame.FINGERMOTION, 2, (shoot[0] - 20, shoot[1] - 20))
                    self.assertEqual(actor.room_input(), (1, 0, SHOOT, (-1, -1)))
                    finger(pygame.FINGERDOWN, 3, shoot)
                    finger(pygame.FINGERUP, 3, shoot)
                    self.assertEqual(actor.manual_aim, (-1, -1))
                    finger(pygame.FINGERUP, 2, shoot, elapsed=1 / 60)
                    self.assertEqual(actor.room_input(), (1, 0, 0, None))

            # A short use tap still reaches the next tick at the handover.
            actor.x = actor.mission.sortie.station.x
            finger(pygame.FINGERDOWN, 2, buttons['use'].center)
            finger(pygame.FINGERUP, 2, buttons['use'].center, elapsed=1 / 60)
            self.assertIsNotNone(actor.mission.sortie.episode)
            self.assertFalse(actor.pressed('use'))
            actor.frame([], 0, False, None, touch_active=lambda pointer: False)
            self.assertEqual(actor.room_input(), (0, 0, 0, None))

    def test_battle_buttons_fit_the_safe_area_and_keep_their_places_in_sorties(self):
        for size, insets in [((960, 444), (52, 6, 45, 26)), ((480, 1039), (0, 55, 0, 42)),
                             ((480, 640), (0, 20, 0, 20)), ((960, 720), (26, 0, 33, 28)),
                             ((960, 312), (35, 0, 38, 18))]:
            canvas = pygame.Surface(size)
            with self.subTest(size=size), patch.multiple(config, SCR=canvas, WEB_SAFE_INSETS=insets):
                actor = RunGun(touch=True)
                actor.player.owned_weapons.append('rifle')
                actor.player.owned_characters.append('water')
                actor.player.character = 'water'
                left, top, right, bottom = insets
                safe = pygame.Rect(left, top, size[0] - left - right, size[1] - top - bottom)
                buttons = actor.buttons()
                for action, rect in buttons.items():
                    self.assertTrue(safe.contains(rect), (action, rect, safe))
                    self.assertFalse(any(other != action and rect.colliderect(box)
                                         for other, box in buttons.items()), action)
                move = buttons['move']
                self.assertLess(move.centerx, safe.centerx)
                drift = 2 * (move.w // 10)
                self.assertTrue(safe.contains(move.inflate(drift, drift)))
                for action in ('shoot', 'jump', 'skill1', 'skill2', 'use', 'auto_fire', 'pause'):
                    self.assertGreater(buttons[action].centerx, safe.centerx)
                self.assertGreater(buttons['shoot'].w, buttons['jump'].w)
                self.assertLess(buttons['jump'].centerx, buttons['shoot'].centerx)
                self.assertLess(buttons['skill1'].centery, buttons['shoot'].centery)
                if portrait_controls(size[1], scene_bounds(canvas).h):
                    for action in ('move', 'shoot', 'jump', 'skill1', 'skill2', 'use'):
                        self.assertGreaterEqual(buttons[action].top, scene_bounds(canvas).bottom - 2)
                actor.mission.sortie.episode = make_episode(0)
                self.assertEqual(actor.buttons(), {action: buttons[action] for action in
                                                    ('move', 'pause', *sortie_actions(actor.mission.sortie.episode))})

    def test_each_midsection_can_finish_using_its_visible_touch_actions(self):
        for stage in range(10):
            with self.subTest(stage=stage):
                scene = make_episode(stage)
                for _ in range(600):
                    controls = rescue_inputs(scene)
                    labels = sortie_actions(scene)
                    for button in ('jump', 'shoot', 'use'):
                        if getattr(controls, button):
                            self.assertIn(button, labels)
                    if scene.step(controls):
                        break
                else:
                    self.fail(f'Stuck at {scene.brief()} with {labels}')

    def test_two_thumbs_can_recenter_independently_in_phone_and_tablet_layouts(self):
        for width, height in [(844, 390), (390, 844), (768, 1024)]:
            logical_width = 960 if width > height else 480
            scale = width / logical_width
            canvas = pygame.Surface((logical_width, round(height / scale)))
            with self.subTest(size=canvas.get_size()), patch.object(config, 'SCR', canvas), \
                 patch.object(config, 'WEB_SAFE_INSETS', (0, 0, 0, 0)), \
                 patch.object(config, 'VIEW_SCALE', scale), patch.object(config, 'VIEW_OFFSET', (0, 0)), \
                 patch.object(pygame.display, 'get_window_size', return_value=(width, height)), \
                 patch('game_core.modes.run_gun.game.draw_scene'):
                actor = RunGun(touch=True, auto_fire=False)
                buttons = actor.buttons()
                move, shoot = buttons['move'], buttons['shoot']

                def finger(kind, pointer, button, dx=0, dy=0):
                    x = button.centerx + dx * button.w
                    y = button.centery + dy * button.h
                    self.assertTrue(canvas.get_rect().collidepoint(x, y))
                    event = pygame.event.Event(kind, finger_id=pointer, x=x * scale / width, y=y * scale / height)
                    actor.frame([event], 0, False, None)

                finger(pygame.FINGERDOWN, 1, move, .16, 0)
                finger(pygame.FINGERDOWN, 2, shoot)
                self.assertEqual(actor.room_input()[:3], (0, 0, SHOOT))
                finger(pygame.FINGERMOTION, 1, move, .45, 0)
                self.assertEqual(actor.room_input()[:3], (1, 0, SHOOT))
                for dx, dy in [(0, -1), (1, -1), (0, 1), (0, 0)]:
                    finger(pygame.FINGERMOTION, 1, move, .16 + dx * .3, dy * .3)
                    self.assertEqual(actor.room_input()[:3], (dx, dy, SHOOT))
                finger(pygame.FINGERMOTION, 2, shoot, -.25, -.25 * shoot.w / shoot.h)
                for axis in actor.manual_aim:
                    self.assertAlmostEqual(axis, -1, delta=.06)  # integer touch pixels at this scale
                finger(pygame.FINGERMOTION, 2, shoot)
                self.assertIsNone(actor.manual_aim)
                finger(pygame.FINGERUP, 1, move)
                self.assertEqual(actor.room_input()[:3], (0, 0, SHOOT))
                finger(pygame.FINGERMOTION, 2, shoot, .25, 0)
                actor.frame([], 0, False, None, touch_active=lambda pointer: False)
                self.assertEqual(actor.room_input(), (0, 0, 0, None))
