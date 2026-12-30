import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame
from game_core import config
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.mech import (DUALCORE_FLIGHT_COOLDOWN, DUALCORE_RAIL_CHARGES,
                                          DUALCORE_RAIL_COOLDOWN, DUALCORE_RAIL_RANGE,
                                          MECH_FLIGHT_TICKS, TitanMech, summon_mech)
from game_core.modes.run_gun.hud import _mech_skills, skill_remaining, skill_slots


class DualCoreMechTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        config.SCR = pygame.display.set_mode((960, 540))

    def setUp(self):
        self.game = RunGun(0, auto_fire=False)
        self.mech = self.game.encounter.mechs[0]
        self.mech.variant = 'dualcore'
        self.mech.state = 'standby'
        self.mech.board(self.game, self.game.encounter)

    def test_spawn_selection_and_snapshot(self):
        with patch('game_core.modes.run_gun.mech.random.choice', return_value='dualcore') as choose:
            mech = summon_mech(self.game.encounter, self.game.x)
        choose.assert_called_once_with(('titan', 'dualcore'))
        other = TitanMech(mech.id, 0, 0)
        other.load_snapshot(mech.snapshot())
        self.assertEqual(other.variant, 'dualcore')
        self.assertEqual(skill_slots(None, other)[1][1], '极光飞行')

    def test_flight_movement_and_delayed_full_field_clear(self):
        game, mech = self.game, self.mech
        mech.quake_ready = 0
        self.assertTrue(mech.cast_seismic_overdrive(game, game.encounter))
        self.assertEqual(mech.flight_until, game.encounter.clock + MECH_FLIGHT_TICKS)
        start = game.x, game.y
        game.keys.update((game.bindings['right'], game.bindings['up']))
        for _ in range(20):
            game.step()
        self.assertGreater(game.x, start[0])
        self.assertLess(game.y, start[1])
        game.keys.clear()
        game.encounter.shots[:] = [[100000, 100, 0, 0, 999999, 'test']]
        game.encounter.clock = mech.flight_until - 1
        mech.step_piloted(game, game.encounter)
        self.assertEqual(len(game.encounter.shots), 1)
        game.encounter.clock += 1
        mech.step_piloted(game, game.encounter)
        self.assertEqual(game.encounter.shots, [])
        self.assertEqual(mech.flight_until, 0)
        self.assertTrue(game.encounter.destructible_terrain.shockwaves)

    def test_animation_frames_and_aimed_cannon(self):
        from game_core.asset_loader import image_asset
        from game_core.modes.run_gun.mech_art import _dualcore_walk_cached, _mech_crouch_cached
        art = image_asset('modes/run_gun/titan_mech_dualcore.png')
        self.assertIsNotNone(art)
        straight = _dualcore_walk_cached(art, 92, 102, False, 0)
        stride = _dualcore_walk_cached(art, 92, 102, False, 1)
        self.assertNotEqual(pygame.image.tostring(straight, 'RGBA'), pygame.image.tostring(stride, 'RGBA'))
        self.assertLess(_mech_crouch_cached(art, 92, 102, False).get_height(), 102)
        self.assertTrue(self.mech.fire_autocannon(self.game, self.game.encounter, (0, -1), 0))
        self.assertTrue(all(b.mech_resonance is self.mech for b in self.game.bullets))

    def test_hover_thrusters_follow_facing_and_only_draw_in_air(self):
        from game_core.render import RenderSurface
        from game_core.modes.run_gun.mech_art import draw_titan_mech
        pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
        target = RenderSurface(pixels, (960, 540), (960, 540), (0, 0))
        mech = self.mech
        mech.x, mech.y = 480, 300
        with patch('game_core.modes.run_gun.mech_art._draw_dualcore_hover_thrusters') as jets:
            draw_titan_mech(target, mech, 0, 60, grounded=True)
            jets.assert_not_called()
            for facing in (1, -1):
                mech.facing = facing
                draw_titan_mech(target, mech, 0, 60, grounded=False)
                self.assertEqual(jets.call_args.args[3], facing)
            self.assertEqual(jets.call_count, 2)
            mech.variant = 'titan'
            draw_titan_mech(target, mech, 0, 60, grounded=False)
            self.assertEqual(jets.call_count, 2)

    def test_resonance_charges_and_launches_two(self):
        mech, game = self.mech, self.game
        mech.next_missile_tick = 0
        for _ in range(3):
            mech.register_resonance_hit(game, game.encounter)
        self.assertEqual(len(game.encounter.mech_missiles), 0)
        mech.register_resonance_hit(game, game.encounter)
        self.assertEqual(len(game.encounter.mech_missiles), 2)
        for _ in range(4):
            mech.register_resonance_hit(game, game.encounter)
        self.assertEqual(len(game.encounter.mech_missiles), 2)

    def test_dualcore_skill_cooldowns(self):
        game, mech = self.game, self.mech
        mech.rail_charges_ready = [0] * DUALCORE_RAIL_CHARGES
        mech.quake_ready = 0
        self.assertEqual(DUALCORE_RAIL_COOLDOWN, 8 * 60)
        self.assertEqual(DUALCORE_RAIL_CHARGES, 3)
        self.assertEqual(DUALCORE_FLIGHT_COOLDOWN, 15 * 60)

        # Fire 3 independent charges staggered by 60 ticks (1s) each
        game.encounter.clock = game.tick = 100
        self.assertTrue(mech.cast_railcannon(game, game.encounter))
        self.assertEqual(mech.rail_status(100)[0], 2)
        self.assertEqual(skill_remaining(game, 'mech_rail'), 0)

        game.encounter.clock = game.tick = 160
        self.assertTrue(mech.cast_railcannon(game, game.encounter))
        self.assertEqual(mech.rail_status(160)[0], 1)

        game.encounter.clock = game.tick = 220
        self.assertTrue(mech.cast_railcannon(game, game.encounter))
        self.assertEqual(mech.rail_status(220)[0], 0)
        # 4th cast blocked until the earliest charge recovers at 100 + 480 = 580
        self.assertFalse(mech.cast_railcannon(game, game.encounter))
        self.assertEqual(mech.rail_status(220)[1], 100 + 8 * 60)
        self.assertEqual(skill_remaining(game, 'mech_rail'), 6)

        # Independent recovery: +1 at 580, +1 at 640, +1 at 700
        self.assertEqual(mech.rail_status(579)[0], 0)
        self.assertEqual(mech.rail_status(580)[0], 1)
        self.assertEqual(mech.rail_status(640)[0], 2)
        self.assertEqual(mech.rail_status(700)[0], 3)

        self.assertTrue(mech.cast_seismic_overdrive(game, game.encounter))
        self.assertEqual(mech.quake_ready - game.encounter.clock, 15 * 60)
        skills = _mech_skills(mech)
        self.assertEqual(skills[0].cooldown_ms, 8000)
        self.assertEqual(skills[1].cooldown_ms, 15000)

    def test_flight_up_down_keeps_horizontal_fire(self):
        game, mech = self.game, self.mech
        mech.quake_ready = 0
        game.facing = 1
        self.assertTrue(mech.cast_seismic_overdrive(game, game.encounter))

        # Press Up while flying -> moves up, but aim and bullets remain horizontal
        game.keys.clear()
        game.keys.update((game.bindings['up'], game.bindings['shoot']))
        start_y = game.y
        game.bullets.clear()
        game.step()
        self.assertLess(game.y, start_y)
        self.assertEqual(game.aim, (1, 0))
        self.assertTrue(game.bullets)
        for b in game.bullets:
            self.assertAlmostEqual(b.angle, 90.0, delta=3.0)

        # Press Left + Down while flying -> moves left & down, aims horizontally left
        game.keys.clear()
        game.keys.update((game.bindings['left'], game.bindings['down']))
        self.assertEqual(game.aim_direction(), (-1, 0))

        # After flight ends, pressing Up aims upward again
        game.encounter.clock = mech.flight_until
        game.keys.clear()
        game.keys.add(game.bindings['up'])
        self.assertEqual(game.aim_direction(), (0, -1))

    def test_dualcore_railcannon_uses_distinct_vfx(self):
        from game_core.modes.run_gun.mech_art import draw_mech_projectiles_and_fx
        from game_core.render import RenderSurface

        game, mech = self.game, self.mech
        mech.rail_charges_ready = [0] * DUALCORE_RAIL_CHARGES
        game.facing = 1
        self.assertTrue(mech.cast_railcannon(game, game.encounter))
        beam = game.encounter.destructible_terrain.rail_beams[-1]
        self.assertEqual(len(beam), 8)
        self.assertEqual(beam[7], 'dualcore')
        self.assertAlmostEqual(abs(beam[2] - beam[0]), DUALCORE_RAIL_RANGE, delta=1.0)

        # Render dualcore beam vs titan beam at the same coordinates -> visually distinct
        dt = game.encounter.destructible_terrain
        dual_surf = pygame.Surface((960, 540), pygame.SRCALPHA)
        titan_surf = pygame.Surface((960, 540), pygame.SRCALPHA)
        cam = max(0.0, beam[0] - 120.0)
        draw_mech_projectiles_and_fx(RenderSurface(dual_surf, (960, 540), (960, 540), (0, 0)),
                                     game.encounter, cam, game.encounter.clock + 2)
        dt.rail_beams[-1] = beam[:7]
        draw_mech_projectiles_and_fx(RenderSurface(titan_surf, (960, 540), (960, 540), (0, 0)),
                                     game.encounter, cam, game.encounter.clock + 2)
        self.assertNotEqual(pygame.image.tostring(dual_surf, 'RGBA'),
                            pygame.image.tostring(titan_surf, 'RGBA'))

    def test_flight_ignores_terrain_and_aurora_clear_renders_cleanly(self):
        from game_core.modes.run_gun.mech_art import draw_mech_projectiles_and_fx
        from game_core.render import RenderSurface

        game, mech = self.game, self.mech
        wall = game.encounter.cover[0]
        game.x = float(wall.left - 28)
        game.y = float(wall.bottom - 10)
        mech.x, mech.y = game.x, game.y
        mech.quake_ready = 0
        self.assertTrue(mech.cast_seismic_overdrive(game, game.encounter))

        # Fly straight right through the bulkhead wall without being blocked
        game.keys.clear()
        game.keys.add(game.bindings['right'])
        for _ in range(40):
            game.step()
        self.assertGreater(game.x, wall.right)

        # Fly downward past the ground level freely (clamped only to viewport 510)
        floor = game.floor_y(game.x)
        game.y = floor - 10.0
        game.keys.clear()
        game.keys.add(game.bindings['down'])
        for _ in range(15):
            game.step()
        self.assertGreater(game.y, floor)
        self.assertLessEqual(game.y, 510.0)

        # End flight -> emits lightweight 'aurora_clear' shockwave that renders cleanly
        game.keys.clear()
        game.encounter.clock = mech.flight_until
        mech.step_piloted(game, game.encounter)
        sw = game.encounter.destructible_terrain.shockwaves[-1]
        self.assertEqual(sw[6], 'aurora_clear')
        pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
        surf = RenderSurface(pixels, (960, 540), (960, 540), (0, 0))
        cam = max(0.0, sw[0] - 480.0)
        for offset in (0, 6, 14, 24):
            draw_mech_projectiles_and_fx(surf, game.encounter, cam, sw[4] + offset)

    def test_dualcore_normal_bullets_use_distinct_red_cyan_style(self):
        from game_core.modes.run_gun.feedback import draw_round
        from game_core.render import RenderSurface

        game, mech = self.game, self.mech
        game.bullets.clear()
        self.assertTrue(mech.fire_autocannon(game, game.encounter, (1, 0), 0))
        self.assertEqual(len(game.bullets), 2)
        self.assertEqual({b.color for b in game.bullets}, {(55, 205, 255), (255, 65, 75)})
        self.assertTrue(all(getattr(b, 'mech_style', None) == 'dualcore' for b in game.bullets))

        dual_shot = game.bullets[0]
        dual_shot.x, dual_shot.y = 200.0, 200.0
        dual_surf = pygame.Surface((400, 400), pygame.SRCALPHA)
        titan_surf = pygame.Surface((400, 400), pygame.SRCALPHA)
        draw_round(RenderSurface(dual_surf, (400, 400), (400, 400), (0, 0)), dual_shot)
        delattr(dual_shot, 'mech_style')
        draw_round(RenderSurface(titan_surf, (400, 400), (400, 400), (0, 0)), dual_shot)
        self.assertNotEqual(pygame.image.tostring(dual_surf, 'RGBA'),
                            pygame.image.tostring(titan_surf, 'RGBA'))


if __name__ == '__main__':
    unittest.main()
