import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from game_core import config
from game_core.modes.run_gun.controls import JUMP, SHOOT, USE
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hud import nearby_interaction, objective
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.supplies import CREW_SUPPLIES
from game_core.modes.run_gun.view import SideView


class RunGunWebInputTests(unittest.TestCase):
    def setUp(self):
        self.screen = pygame.Surface((960, 720))
        self.enterContext(patch.multiple(config, SCR=self.screen, VIEW_SIZE=self.screen.get_size(),
                                         VIEW_SCALE=2, VIEW_OFFSET=(0, 0)))
        self.enterContext(patch('game_core.modes.run_gun.game.draw_scene'))
        self.enterContext(patch('game_core.modes.run_gun.view.draw_scene'))

    @staticmethod
    def mouse(kind, point, **fields):
        return pygame.event.Event(kind, pos=tuple(2 * v for v in point), **fields)

    def test_same_frame_click_fires_backwards_and_ignores_off_canvas_and_synthetic_mouse(self):
        actor = RunGun(web_controls=True, auto_fire=False)
        actor.x = 680
        target = (420, 197)
        down = self.mouse(pygame.MOUSEBUTTONDOWN, target, button=1)
        up = self.mouse(pygame.MOUSEBUTTONUP, target, button=1)
        actor.frame([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d), down, up], 0, False, None)
        dx, dy, held, (ax, ay) = actor.room_input()
        self.assertEqual((dx, dy, held, ay), (1, 0, SHOOT, -1))
        self.assertTrue(-.65 < ax < -.4)
        actor.frame([], 1 / 60, False, None)
        self.assertAlmostEqual(actor.aim[0], ax, delta=.04)
        self.assertEqual(actor.aim[1], ay)
        self.assertGreater(actor.x, 680)
        self.assertEqual(len(actor.bullets), 1)
        self.assertFalse(actor.pressed('shoot'))
        self.assertEqual(actor.aim_direction(), (1, 0))
        outside = self.mouse(pygame.MOUSEBUTTONDOWN, (200, -12), button=1)
        synthetic = self.mouse(pygame.MOUSEBUTTONDOWN, target, button=1, touch=True)
        actor.frame([outside, synthetic], 0, False, None)
        self.assertEqual(actor.room_input(), (1, 0, 0, None))

    def test_drag_updates_aim_wheel_cycles_owned_weapons_and_pause_clears_the_pointer(self):
        actor = RunGun(web_controls=True, auto_fire=False)
        actor.player.owned_weapons += ['rifle', 'sniper']
        down = self.mouse(pygame.MOUSEBUTTONDOWN, (500, 457), button=1)
        drag = self.mouse(pygame.MOUSEMOTION, (85, 285))
        actor.frame([down, drag, pygame.event.Event(pygame.MOUSEWHEEL, y=-1)], 0, False, None)
        ax, ay = actor.aim_override()
        self.assertEqual(ay, -1)
        self.assertLess(abs(ax), .3)
        self.assertEqual(actor.player.current_weapon, 'rifle')
        actor.frame([pygame.event.Event(pygame.WINDOWFOCUSLOST),
                     pygame.event.Event(pygame.MOUSEWHEEL, y=-1)], 0, False, None)
        self.assertEqual(actor.state, 'paused')
        self.assertEqual(actor.player.current_weapon, 'rifle')
        self.assertEqual(actor.room_input(), (0, 0, 0, None))

    def test_picker_accepts_direction_and_start_in_the_same_browser_frame(self):
        actor = RunGun(web_controls=True)
        actor.choose_stage()
        events = [pygame.event.Event(pygame.KEYDOWN, key=key) for key in (pygame.K_RIGHT, pygame.K_RETURN)]
        with patch('game_core.modes.run_gun.game.draw_scene') as draw:
            actor.frame(events, 0, False, None, target=self.screen)
        self.assertEqual((actor.stage, actor.state), (1, 'playing'))
        self.assertIs(draw.call_args.args[1], self.screen)

    def test_interaction_prompt_follows_reach_height_completion_and_hold_progress(self):
        actor = RunGun(web_controls=True, touch=True)
        actor.x, actor.y = CREW_SUPPLIES[0].sites[0]
        actor.y -= 40
        self.assertIsNone(nearby_interaction(actor))
        actor.y += 40
        hint = nearby_interaction(actor)
        self.assertEqual(hint.label, '救援')
        self.assertFalse(hint.hold)
        self.assertEqual(objective(actor, hint)[0], '救出水人')
        actor.keys.add(actor.held_keys['use'][0])
        actor.mission.advance(actor.encounter, [actor])
        self.assertIsNone(nearby_interaction(actor))
        self.assertIn('water', actor.player.owned_characters)

        actor = RunGun(stage=1, web_controls=True)
        actor.x, actor.y = actor.EXIT - 155, 400
        self.assertIsNone(nearby_interaction(actor))
        actor.encounter.boss['hp'] = 0
        actor.mission.objectives[0] = 12
        hint = nearby_interaction(actor)
        self.assertTrue(hint.hold)
        self.assertIn('按住 F', objective(actor, hint)[0])
        self.assertIn('50%', hint.detail)
        actor.mission.objectives[0] = 24
        self.assertIsNone(nearby_interaction(actor))

    def test_shortcuts_yield_to_custom_bindings_and_native_keys_stay_available(self):
        actor = RunGun(web_controls=True, controls={'p1_shoot': pygame.K_SPACE, 'p1_left': pygame.K_r})
        self.assertIsNone(actor.web_shortcut('jump'))
        self.assertIsNone(actor.web_shortcut('skill1'))
        self.assertEqual(actor.key_command(pygame.K_v), ('skill2', None))
        self.assertEqual(actor.key_command(pygame.K_k), ('jump', None))
        actor.frame([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE)], 0, False, None)
        self.assertTrue(actor.pressed('shoot'))
        self.assertFalse(actor.pressed('jump'))
        actor.start_stage(1)
        self.assertTrue(actor.web_controls)
        native = RunGun(web_controls=False, auto_fire=False)
        native.frame([self.mouse(pygame.MOUSEBUTTONDOWN, (500, 457), button=1),
                      pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE)], 0, False, None)
        dx, dy, held, aim = native.room_input()
        self.assertEqual((dx, dy, held), (0, 0, SHOOT | JUMP))
        self.assertEqual(aim[0], 1)

    def test_quick_keyboard_taps_rescue_and_fire_once_and_focus_loss_cancels_them(self):
        for shoot_key in (pygame.K_j, pygame.K_z):
            with self.subTest(shoot_key=shoot_key):
                actor = RunGun(web_controls=True, controls={'p1_shoot': shoot_key}, auto_fire=False)
                actor.x, actor.y = CREW_SUPPLIES[0].sites[0]
                taps = [pygame.event.Event(kind, key=key) for key in (pygame.K_f, shoot_key)
                        for kind in (pygame.KEYDOWN, pygame.KEYUP)]
                actor.frame(taps, 0, False, None)
                self.assertEqual(actor.room_input()[2], SHOOT | USE)
                actor.frame([], 1 / 60, False, None)
                self.assertIn('water', actor.player.owned_characters)
                self.assertTrue(actor.bullets)
                self.assertEqual(actor.room_input()[2], 0)
                actor.frame([*taps, pygame.event.Event(pygame.WINDOWFOCUSLOST)], 0, False, None)
                self.assertEqual(actor.room_input()[2], 0)

    def test_room_receives_pointer_and_full_jump_through_existing_protocol(self):
        room, view = RunGunRoom(), SideView()
        messages = []
        def send(message):
            messages.append(message)
            room.mode_input(1, message)

        lan = SimpleNamespace(transport=SimpleNamespace(slot=1, send=send))
        app = SimpleNamespace(web=True, mobile_web=False, controls={}, exit_prompt=None, actor_scale_percent=100)
        keys = defaultdict(bool, {pygame.K_SPACE: True, pygame.K_d: True})
        events = [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t),
                  pygame.event.Event(pygame.KEYDOWN, key=pygame.K_f),
                  pygame.event.Event(pygame.KEYUP, key=pygame.K_f),
                  pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE),
                  self.mouse(pygame.MOUSEBUTTONDOWN, (85, 300), button=1),
                  self.mouse(pygame.MOUSEBUTTONUP, (85, 300), button=1)]
        def frame(items):
            view.frame(lan, app, dict(room.snapshot(), match_id='web-input', paused=False), items, False, self.screen)

        with patch.object(pygame.key, 'get_pressed', return_value=keys), \
                patch('game_core.modes.run_gun.view.monotonic', return_value=1.) as clock:
            frame(events)
            self.assertEqual(messages[0]['held'], SHOOT | USE | JUMP)
            expected_aim = tuple(messages[0]['aim'])
            self.assertEqual(expected_aim[1], -1)
            self.assertLess(abs(expected_aim[0]), .3)
            self.assertEqual(messages[0]['x'], 1)
            self.assertEqual(messages[1]['action'], 'jump')
            clock.return_value += 1 / 144
            frame([])
            self.assertTrue(room.actors[0].pressed('shoot'))
            self.assertTrue(room.actors[0].pressed('use'))
            self.assertEqual(room.actors[0].aim_override(), expected_aim)
            room.step()
            self.assertLess(room.actors[0].vy, -500)
            self.assertEqual(room.actors[0].aim, expected_aim)
            self.assertTrue(room.actors[0].bullets)
            clock.return_value += 1 / 60
            keys.clear()
            frame([])
            self.assertEqual(messages[-1]['held'], 0)
            self.assertNotIn('aim', messages[-1])

    def test_pc_hud_clicks_switch_weapons_heroes_and_cast_skills_without_stray_shot(self):
        from game_core.modes.run_gun.hud import desktop_hud_slots
        canvas = pygame.Surface((960, 540), pygame.SRCALPHA)
        with patch.multiple(config, SCR=canvas, VIEW_SIZE=canvas.get_size(), VIEW_SCALE=1, VIEW_OFFSET=(0, 0)):
            actor = RunGun(web_controls=False, touch=False, auto_fire=False)
            actor.player.owned_weapons = ['pistol', 'rifle', 'sniper']
            actor.player.owned_characters = ['fire', 'radiation']
            slots = desktop_hud_slots(actor)
            # Click sniper slot on left
            action = actor.play_pointer_down('mouse', slots['weapon:sniper'].center)
            self.assertEqual(action, 'weapon:sniper')
            self.assertIsNone(actor.mouse_target)
            actor.command(action)
            self.assertEqual(actor.player.current_weapon, 'sniper')
            # Click radiation avatar on right
            action = actor.play_pointer_down('mouse', slots['hero:radiation'].center)
            self.assertEqual(action, 'hero:radiation')
            actor.command(action)
            self.assertEqual(actor.player.character, 'radiation')
            # Click fisher avatar after swap cooldown
            actor.tick = actor.swap_ready
            action = actor.play_pointer_down('mouse', slots['hero:fisher'].center)
            self.assertEqual(action, 'hero:fisher')
            actor.command(action)
            self.assertIsNone(actor.player.character)

    def test_web_touch_layout_has_left_weapons_right_heroes_core_buttons_and_bottom_right_auto_fire(self):
        canvas = pygame.Surface((844, 390), pygame.SRCALPHA)
        with patch.multiple(config, SCR=canvas, VIEW_SIZE=canvas.get_size(), VIEW_SCALE=1, VIEW_OFFSET=(0, 0)):
            actor = RunGun(web_controls=True, touch=True, auto_fire=True)
            actor.player.owned_weapons = ['pistol', 'rifle', 'shotgun', 'sniper']
            actor.player.owned_characters = ['ice', 'water', 'fire', 'radiation']
            actor.player.character = 'radiation'
            buttons = actor.buttons()
            # Weapons on left above joystick
            for wkey in ('pistol', 'rifle', 'shotgun', 'sniper'):
                rect = buttons[f'weapon:{wkey}']
                self.assertLess(rect.centerx, canvas.get_width() // 2)
                self.assertLess(rect.centery, buttons['move'].centery)
            # Characters on right
            for tag in ('fisher', 'ice', 'water', 'fire', 'radiation'):
                self.assertGreater(buttons[f'hero:{tag}'].centerx, canvas.get_width() // 2)
            # Core buttons (dodge, jump, shoot) + skills above + auto_fire at most bottom-right
            for key in ('dodge', 'jump', 'shoot', 'auto_fire', 'skill1', 'skill2', 'skill3'):
                self.assertIn(key, buttons)
            self.assertGreater(buttons['auto_fire'].centerx, buttons['shoot'].centerx)
            self.assertGreater(buttons['auto_fire'].centery, buttons['shoot'].centery)
            self.assertLess(buttons['skill1'].centery, buttons['jump'].centery)
            self.assertLess(buttons['skill2'].centery, buttons['shoot'].centery)
            # Tapping dodge triggers dodge roll; tapping auto_fire toggles auto_fire
            act = actor.play_pointer_down(1, buttons['dodge'].center)
            self.assertEqual(act, 'dodge')
            actor.command(act)
            self.assertGreater(actor.dodge_ticks, 0)
            act = actor.play_pointer_down(2, buttons['auto_fire'].center)
            self.assertEqual(act, 'auto_fire')
            actor.command(act)
            self.assertFalse(actor.auto_fire)

    def test_take_hit_records_hurt_tick_and_low_hp_overlays_render(self):
        from game_core.modes.run_gun.art import draw_low_hp_vignette, draw_overhead_hp
        canvas = pygame.Surface((960, 540), pygame.SRCALPHA)
        with patch.multiple(config, SCR=canvas, VIEW_SIZE=canvas.get_size(), VIEW_SCALE=1, VIEW_OFFSET=(0, 0)):
            actor = RunGun(web_controls=False, touch=False)
            actor.tick = 120
            actor.take_hit((actor.x, actor.y - 20), 2000, fallen=False, cooperative=False)
            self.assertEqual(actor.hp, actor.MAX_HP - 1)
            self.assertEqual(actor.last_hurt_tick, 120)
            # Low HP vignette paints red alpha on screen edges at HP == 1
            canvas.fill((0, 0, 0, 0))
            draw_low_hp_vignette(canvas, 1, 120, last_hurt_tick=120)
            self.assertGreater(canvas.get_at((4, 4)).r, 150)
            self.assertGreater(canvas.get_at((4, 4)).a, 40)
            # Center stays completely clear (alpha == 0)
            self.assertEqual(canvas.get_at((480, 270)).a, 0)
