"""Check the handoff between ordinary side scrolling, a shared vehicle and the return checkpoint."""
import json
import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import patch

import pygame

from game_core import config
from game_core.modes.run_gun.controls import INTERACT, SHOOT, USE
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hud import objective
from game_core.modes.run_gun.menu import draw_picker, picker_layout
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.stage import STAGES
from game_core.modes.run_gun.view import SideView
from game_core.modes.run_gun.sorties import SortieInput


def rescue_inputs(scene):
    """Follow the indicated target using steering and the action shown in the HUD."""
    if scene.arrival:
        return SortieInput()
    if scene.stage == 0:
        return SortieInput(dx=1, shoot='shoot' in scene.actions)
    if scene.stage == 9:
        return SortieInput(dx=-int(scene.x > 282), shoot=True)
    x, y = scene.target
    def steer(distance):
        return (distance > 3) - (distance < -3)
    return SortieInput(dx=steer(x - scene.x), dy=steer(y - scene.y),
                       use='use' in scene.actions and scene.near_target())


class HandoverTests(unittest.TestCase):
    def test_online_thumb_stays_on_the_stick_when_boarding_and_returning(self):
        room, view = RunGunRoom(), SideView()
        screen = pygame.Surface((960, 540))
        game = SimpleNamespace(mobile_web=True, controls={}, exit_prompt=None, actor_scale_percent=100,
                               mobile_controls=SimpleNamespace(
                                   event_position=lambda event: (event.x * 960, event.y * 540)))
        lan = SimpleNamespace(transport=SimpleNamespace(slot=1, send=lambda msg: room.mode_input(1, msg)))
        def frame(*events):
            view.frame(lan, game, dict(room.snapshot(), match_id='match', paused=False), events, False, screen)

        def finger(kind, pointer, button, direction=0):
            rect = view.actor.buttons()['move' if button == 'stick' else button]
            return pygame.event.Event(kind, finger_id=pointer, x=(rect.centerx + direction * rect.w * .3) / 960,
                                      y=rect.centery / 540)

        with patch.multiple(config, SCR=screen, VIEW_SIZE=screen.get_size(), VIEW_OFFSET=(0, 0)), \
                patch.object(pygame.key, 'get_pressed', return_value=defaultdict(bool)), \
                patch('game_core.modes.run_gun.view.draw_scene'):
            frame()
            lead = room.actors[0]
            sortie = lead.mission.sortie
            lead.x = sortie.station.x
            frame(finger(pygame.FINGERDOWN, 1, 'stick'), finger(pygame.FINGERMOTION, 1, 'stick', 1),
                  finger(pygame.FINGERDOWN, 2, 'use'))
            room.step()
            self.assertIsNotNone(sortie.episode)
            frame()
            self.assertEqual(view.actor.room_input()[:3], (1, 0, 0))
            frame(finger(pygame.FINGERMOTION, 1, 'stick', -1))
            with patch.object(sortie.episode, 'step', return_value=True):
                room.step()
            frame()
            self.assertEqual(view.actor.movement(), (-1, 0))
            frame(finger(pygame.FINGERUP, 1, 'stick'))
            self.assertEqual(view.actor.movement(), (0, 0))
            frame(finger(pygame.FINGERDOWN, 1, 'stick', 1))
            room.add_player(2)
            frame()
            self.assertIsNone(view.actor.move_pointer)

    def test_objective_points_to_next_gate_and_only_offers_boarding_within_reach(self):
        for stage in range(len(STAGES)):
            with self.subTest(stage=stage):
                game = RunGun(stage)
                ops, sortie = game.mission.operations, game.mission.sortie
                self.assertEqual(objective(game)[0], f'前往{ops.current.title}')
                ops.index = next(i for i, op in enumerate(ops.route) if op.gate > sortie.station.x)
                game.x = sortie.station.x - sortie.BOARD_REACH - 1
                self.assertEqual(objective(game)[0], f'前往{sortie.station.name}')
                game.x += 1
                self.assertEqual(objective(game)[0], f'F 进入{sortie.station.name}')

    def test_touch_picker_starts_a_fresh_loadout_even_after_a_previous_run(self):
        for width, height in ((960, 540), (844, 390), (390, 844)):
            screen = pygame.Surface((width, height))
            with self.subTest(size=screen.get_size()), patch.multiple(config, SCR=screen, SCREEN_WIDTH=width,
                    SCREEN_HEIGHT=height, VIEW_OFFSET=(0, 0), VIEW_SCALE=1), \
                    patch.object(pygame.display, 'get_window_size', return_value=screen.get_size()), \
                    patch('game_core.modes.run_gun.game.draw_scene'):
                game = RunGun(touch=True)
                game.player.owned_characters.append('water')
                game.player.owned_weapons.append('rifle')
                game.player.character, game.player.current_weapon = 'water', 'rifle'
                game.choose_stage()
                layout = picker_layout()
                for rect in (layout.cards[-1], layout.actions[-1]):
                    game.frame([pygame.event.Event(pygame.FINGERDOWN, finger_id=3,
                                                   x=rect.centerx / width, y=rect.centery / height)], 0, False, None)
                self.assertEqual(game.state, 'playing')
                self.assertEqual(game.stage, len(STAGES) - 1)
                self.assertEqual((game.player.character, game.player.current_weapon), (None, 'pistol'))
                self.assertEqual((game.player.owned_characters, game.player.owned_weapons), ([], ['pistol']))
                self.assertTrue({'hero', 'weapon'}.isdisjoint(game.buttons()))

    def test_picker_navigation_follows_the_card_grid_and_p_switches_practice(self):
        for width, height in ((960, 540), (480, 1039)):
            screen = pygame.Surface((width, height))
            with self.subTest(size=screen.get_size()), patch.multiple(config, SCR=screen, SCREEN_WIDTH=width,
                    SCREEN_HEIGHT=height, WEB_SAFE_INSETS=(0, 0, 0, 0)), \
                    patch('game_core.modes.run_gun.game.draw_scene'):
                game = RunGun()
                game.choose_stage()
                layout = picker_layout()

                def press(key):
                    game.frame([pygame.event.Event(pygame.KEYDOWN, key=key)], 0, False, None)

                press(pygame.K_RIGHT)
                self.assertEqual(game.selection, 1)
                self.assertFalse(game.practice)
                press(pygame.K_s)
                self.assertEqual(game.selection, layout.columns + 1)
                self.assertEqual(layout.cards[game.selection].x, layout.cards[1].x)
                press(pygame.K_UP)
                self.assertEqual(game.selection, 1)
                press(pygame.K_a)
                press(pygame.K_LEFT)
                self.assertEqual(game.selection, 0)
                press(pygame.K_p)
                self.assertTrue(game.practice)
                press(pygame.K_RETURN)
                self.assertEqual((game.stage, game.state, game.practice), (0, 'playing', True))

    def test_picker_detail_stays_visible_in_portrait_and_short_windows(self):
        from game_core.game import Game

        if not pygame.font.get_init():
            pygame.font.init()
            self.addCleanup(pygame.font.quit)
        if pygame.display.get_surface() is None:
            pygame.display.init()
            pygame.display.set_mode((1, 1))
            self.addCleanup(pygame.display.quit)
        for width, height, safe, mobile in (
            (480, 1039, (0, 70, 0, 42), True),
            (960, 300, (0, 0, 0, 0), False),
        ):
            screen = pygame.Surface((width, height))
            with self.subTest(size=screen.get_size()), patch.multiple(config, SCR=screen, SCREEN_WIDTH=width,
                    SCREEN_HEIGHT=height, WEB_SAFE_INSETS=safe):
                game = Game(web=mobile, mobile_web=mobile)
                game._ui_labels = []
                actor = RunGun()
                actor.choose_stage()
                layout = picker_layout()
                draw_picker(game, actor)
                detail = [(label, pygame.Rect(x, y, w, h))
                          for label, _, _, _, x, y, w, h, _ in game._ui_labels
                          if layout.detail.contains(pygame.Rect(x, y, w, h))]
                self.assertEqual(len(detail), 6)
                self.assertIn('第 1 幕 · 港口货轮', [label for label, _ in detail])
                self.assertTrue(any(label.startswith('本幕救援补给') for label, _ in detail))
                for (_, upper), (_, lower) in zip(detail, detail[1:]):
                    self.assertLessEqual(upper.bottom, lower.top)
                if mobile:
                    self.assertGreaterEqual(layout.cards[0].top, layout.detail.bottom)
                    self.assertGreaterEqual(min(rect.h for rect in layout.actions) * 390 / width, 44)
                    self.assertLessEqual(layout.footer.bottom, height - safe[3])

    def test_midpoint_blocks_foot_travel_and_requires_boarding_then_freezes_the_main_battle(self):
        game = RunGun()
        mission = game.mission
        station = mission.sortie.station
        mission.operations.index = next(i for i, op in enumerate(mission.operations.route) if op.gate > station.x)
        game.x = station.x - 48
        game.y = game.terrain.floor_y(game.x)
        game.keys = {game.bindings['right']}
        for _ in range(45):
            game.step()
        self.assertEqual(game.x, station.x + 36)
        self.assertIsNone(mission.sortie.episode)
        game.keys.add(INTERACT)
        game.step()
        self.assertIsNotNone(mission.sortie.episode)
        previous = game.encounter.clock
        for _ in range(110):
            game.step()
        self.assertEqual(game.encounter.clock, previous)
        self.assertGreater(game.total_ticks, previous)

    def test_drill_from_picker_uses_the_fisher_and_explicit_fire_on_touch(self):
        game = RunGun(touch=True, auto_fire=True)
        game.choose_stage()
        game.selection = 3
        game.command('hero', 'ice')
        game.command('weapon', 'sniper')
        with patch.object(config, 'SCR', pygame.Surface((960, 540))), patch('game_core.modes.run_gun.game.draw_scene'):
            game.frame([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m)], 0, False, None)
        self.assertEqual(game.stage, 3)
        self.assertTrue(game.sortie_practice)
        self.assertEqual(game.mission.sortie.episode.operator, 'fisher')
        self.assertFalse(game.room_input()[2] & SHOOT)
        game.touches[5] = 'shoot'
        self.assertTrue(game.room_input()[2] & SHOOT)
        game.command('weapon', 'rifle')
        self.assertEqual(game.player.current_weapon, 'pistol')

    def test_two_crew_share_controls_rejoin_the_same_scene_and_receive_one_reward(self):
        room = RunGunRoom()
        lead = room.party[0]
        sortie = lead.mission.sortie
        ops = lead.mission.operations
        ops.index = next(i for i, op in enumerate(ops.route) if op.gate > sortie.station.x)
        lead.player.owned_characters.append('water')
        for actor in room.party:
            actor.x = sortie.station.x
            actor.y = actor.terrain.floor_y(actor.x)
        room.party[1].command('hero', 'water')
        room.mode_input(2, dict(type='mode_input', x=0, y=0, held=USE))
        room.step()
        self.assertIsNotNone(sortie.episode)
        self.assertEqual(sortie.episode.operator, 'water')
        for tick in range(600):
            pad = rescue_inputs(sortie.episode)
            room.mode_input(1, dict(type='mode_input', x=pad.dx, y=pad.dy, held=0))
            held = SHOOT * pad.shoot + USE * pad.use
            room.mode_input(2, dict(type='mode_input', x=0, y=0, held=held))
            if tick == 65:
                wire = json.loads(json.dumps(room.snapshot()))['world']['sortie']
                room.remove_player(2)
                room.step()
                self.assertEqual(json.loads(json.dumps(sortie.snapshot())), wire)
                room.add_player(2)
                self.assertIs(room.party[1].mission.sortie, sortie)
            room.step()
            if sortie.episode is None:
                break
        self.assertIsNotNone(sortie.finished_at)
        for actor in room.party:
            self.assertEqual(actor.checkpoint, (actor.x, actor.y))
            self.assertGreaterEqual(actor.x, sortie.station.exit_x)
            self.assertEqual(actor.support_ammo, sortie.bonus)
            room.mode_input(actor.slot, dict(type='mode_input', x=0, y=0, held=0))
        room.step()
        self.assertTrue(all(actor.support_ammo == sortie.bonus for actor in room.party))
