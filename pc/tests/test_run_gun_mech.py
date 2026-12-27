"""Tests for pilotable Titan Mech Warrior (PNG sprites, 60s/3-hit/1s-board) and destructible map objects."""
import os
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.asset_loader import image_asset
from game_core.modes.run_gun.art import draw_scene
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.mech import BOARD_TICKS, DRIVE_TICKS, MAX_ARMOR, MAX_CRATER_DEPTH
from game_core.modes.run_gun.room import RunGunRoom


class RunGunMechTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        config.SCR = pygame.display.set_mode((960, 540))

    def _standby_mech(self, game):
        mech = game.encounter.mechs[0]
        mech.state = 'standby'
        mech.y = float(game.floor_y(mech.x))
        return mech

    def test_png_assets_and_submarine_aligned_constants(self):
        self.assertEqual(DRIVE_TICKS, 60 * 60)
        self.assertEqual(MAX_ARMOR, 3)
        self.assertEqual(BOARD_TICKS, 60)
        self.assertIsNotNone(image_asset('modes/run_gun/titan_mech.png'))
        self.assertIsNotNone(image_asset('modes/run_gun/titan_mech_body.png'))
        self.assertIsNotNone(image_asset('modes/run_gun/titan_mech_gun.png'))
        self.assertIsNotNone(image_asset('modes/run_gun/titan_mech_pod.png'))
        for i in range(4):
            self.assertIsNotNone(image_asset(f'modes/run_gun/titan_mech_walk_{i}.png'))

    def test_mech_high_jump_clears_upper_decks_without_ladders(self):
        game = RunGun(0, auto_fire=False)
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)
        start_y = game.y
        game.command('jump')
        game.keys.add(game.bindings['jump'])
        peak_y = start_y
        for _ in range(45):
            game.step()
            peak_y = min(peak_y, game.y)
        self.assertGreaterEqual(start_y - peak_y, 180)
        self.assertFalse(game.climbing)

    def test_orbital_drop_and_one_second_auto_boarding(self):
        game = RunGun(0, auto_fire=False)
        mech = game.encounter.mechs[0]
        self.assertEqual(mech.state, 'dormant')

        # Approach drop zone -> triggers orbital drop
        game.x = mech.x - 300
        game.y = float(game.floor_y(game.x))
        game.step()
        self.assertEqual(mech.state, 'dropping')

        # Advance until touchdown
        for _ in range(60):
            game.step()
            if mech.state == 'standby':
                break
        self.assertEqual(mech.state, 'standby')

        # Stand at cockpit for < 1s -> not yet boarded
        game.x = mech.x
        game.y = float(game.floor_y(game.x))
        for _ in range(BOARD_TICKS - 10):
            game.step()
        self.assertIsNone(game.mech)

        # Continue standing until full 1.0s (60 ticks) -> auto-boards!
        for _ in range(20):
            game.step()
            if game.mech is not None:
                break
        self.assertIs(game.mech, mech)
        self.assertEqual(mech.state, 'piloted')
        self.assertEqual(mech.armor, 3)
        self.assertEqual(mech.energy_until - game.encounter.clock, DRIVE_TICKS)

    def test_barriers_are_indestructible_while_map_objects_and_spans_explode(self):
        game = RunGun(0, auto_fire=False)
        mech = self._standby_mech(game)
        wall = game.terrain.barriers[0]
        mech.x = float(wall.left - 90)
        mech.y = float(game.floor_y(mech.x))
        mech.board(game, game.encounter)
        game.facing = 1
        game.aim = (1, 0)
        self.assertIn(wall, game.encounter.cover)

        # Fire Siege Railcannon (skill1) and Seismic Overdrive (skill2) near bulkhead wall
        mech.rail_ready = 0
        game.command('skill1')
        mech.quake_ready = 0
        game.command('skill2')
        # Bulkhead wall (壁板) MUST remain intact and in cover!
        self.assertIn(wall, game.encounter.cover)
        self.assertTrue(game.encounter.destructible_terrain.is_barrier_intact(0))

        # Meanwhile, destructible map props, landmarks, and spans CAN be blasted apart!
        dt = game.encounter.destructible_terrain
        prop_idx = next(iter(dt.prop_hp))
        _, px, py, pw, ph = game.terrain.props[prop_idx]
        dt.damage_prop(game.encounter, prop_idx, 99.0, (px + pw / 2, py - ph / 2), game.tick)
        self.assertFalse(dt.is_prop_intact(prop_idx))

        lm_key = next(iter(dt.landmark_hp))
        lm_rect = dt.landmark_rect(*lm_key)
        dt.damage_landmark(game.encounter, lm_key, 99.0, lm_rect.center, game.tick)
        self.assertFalse(dt.is_landmark_intact(*lm_key))

        span_idx = next(iter(dt.span_hp))
        span = game.terrain.spans[span_idx]
        dt.damage_span(game.encounter, span_idx, 99.0, (span.x + 20, span.y), game.tick)
        self.assertFalse(dt.is_span_intact(span_idx))
        self.assertEqual(game.platforms[span_idx].w, 0)

    def test_seismic_overdrive_clears_shots_and_preserves_bottom_ground(self):
        game = RunGun(0, auto_fire=False)
        mech = self._standby_mech(game)
        base_floor = game.terrain.floor_y(mech.x)
        mech.board(game, game.encounter)
        mech.quake_ready = 0

        game.encounter.shots.append([mech.x + 40, mech.y - 30, -2, 0, 1])
        game.command('skill2')
        self.assertEqual(len(game.encounter.shots), 0)
        # Bottom ground terrain must remain completely intact (no craters!)
        self.assertEqual(game.floor_y(mech.x), base_floor)
        self.assertEqual(len(game.encounter.destructible_terrain.craters), 0)

    def test_mech_autocannon_missiles_and_three_hit_break(self):
        game = RunGun(0, auto_fire=False)
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)

        # Fire twin autocannon
        game.keys.add(game.bindings['shoot'])
        game.step()
        self.assertTrue(any(getattr(b, 'mech_heavy', False) for b in game.bullets))
        game.keys.discard(game.bindings['shoot'])

        # Spawn nearby enemy -> auto-lock shoulder micro-missile launches
        game.encounter.spawn('sentry', mech.x + 220)
        mech.next_missile_tick = game.encounter.clock
        game.step()
        self.assertGreaterEqual(len(game.encounter.mech_missiles), 1)

        # 3 hits break the mech without hurting player HP
        start_hp = game.hp
        for expected_left in (2, 1):
            game.safe_until = 0
            game.take_hit((game.x, game.y - 30), game.tick * 1000 // 60, fallen=False, cooperative=False)
            self.assertEqual(mech.armor, expected_left)
            self.assertIs(game.mech, mech)
        game.safe_until = 0
        game.take_hit((game.x, game.y - 30), game.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertIsNone(game.mech)
        self.assertEqual(mech.state, 'spent')
        self.assertEqual(game.hp, start_hp)

    def test_hover_stomp_ram_and_coop_render_smoke(self):
        room = RunGunRoom(player_slots=(1, 2))
        lead = room.actors[0]
        mech = lead.encounter.mechs[0]
        mech.state = 'standby'
        mech.board(lead, lead.encounter)

        # Trigger Siege Ram, Railcannon beam, Seismic Overdrive shockwave, and crater
        lead.start_dodge()
        mech.rail_ready = 0
        lead.command('skill1')
        mech.quake_ready = 0
        lead.command('skill2')
        room.step()

        snap = room.snapshot()
        self.assertEqual(snap['players'][0]['mech_id'], mech.id)
        self.assertIn('mechs', snap['world']['encounter'])
        self.assertIn('destructible_terrain', snap['world']['encounter'])

        target = pygame.Surface((960, 540))
        lead.update_camera(snap=True)
        for aim_vec in ((1, 0), (1, -1), (0, -1), (1, 1), (-1, -1)):
            lead.aim = aim_vec
            lead.facing = -1 if aim_vec[0] < 0 else 1
            draw_scene(lead, target)

        # Also smoke-test dropping pod rendering
        lead.encounter.mechs[1].state = 'dropping'
        lead.encounter.mechs[1].drop_y = 220.0
        lead.x = lead.encounter.mechs[1].x
        lead.update_camera(snap=True)
        draw_scene(lead, target)


if __name__ == '__main__':
    unittest.main()
