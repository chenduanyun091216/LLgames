"""Comprehensive 12-stage QA suite for Run-Gun biomes, interactive terrain, physics, and 2K rendering."""
import os
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.modes.run_gun import BACKDROPS
from game_core.modes.run_gun.art import draw_scene
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.stage import RESCUE_BERTHS, STAGES, WEAPON_PICKUPS
from game_core.modes.run_gun.view import SideView


EXPECTED_STAGE_NAMES = (
    '港口货轮', '钻井平台', '海底隧道', '潮蚀船坞', '极光冰峡', '熔炉列车',
    '风暴灯塔', '地热裂谷', '珊瑚神殿', '深渊升降站', '荧光菌林', '云端浮岛',
)


class RunGunTerrainBiomesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.font.init()
        pygame.display.set_mode((2560, 1440))

    def test_exact_12_stages_with_original_names_preserved(self):
        self.assertEqual(len(STAGES), 12)
        self.assertEqual(len(BACKDROPS), 12)
        self.assertEqual(tuple(s[0] for s in STAGES), EXPECTED_STAGE_NAMES)

    def test_all_12_stages_step_and_render_at_2k(self):
        raw = pygame.Surface((2560, 1440))
        for stage in range(len(STAGES)):
            game = RunGun(stage=stage)
            for _ in range(45):
                game.step()
            draw_scene(game, raw)

    def test_no_props_pickups_berths_or_crabs_float_over_pits_or_water(self):
        for st in range(len(STAGES)):
            g = RunGun(stage=st)
            t = g.terrain
            for bx, _ in RESCUE_BERTHS[st]:
                self.assertIsNone(t.pit_at(bx), f'Stage {st} rescue berth at {bx} sits over a pit')
                self.assertIsNone(t.water_at(bx)[1], f'Stage {st} rescue berth at {bx} sits over water')
            for _, wx in WEAPON_PICKUPS[st]:
                self.assertIsNone(t.pit_at(wx), f'Stage {st} weapon pickup at {wx} sits over a pit')
                self.assertIsNone(t.water_at(wx)[1], f'Stage {st} weapon pickup at {wx} sits over water')
            for cx, _ in g.crabs:
                self.assertIsNone(t.pit_at(cx), f'Stage {st} crab at {cx} sits over a pit')
                self.assertIsNone(t.water_at(cx)[1], f'Stage {st} crab at {cx} sits over water')
            for kind, px, _, pw, _ in t.props:
                if kind in ('ladder', 'crate', 'lift', 'crane', 'tunnel'):
                    mid = px + pw // 2
                    self.assertIsNone(t.pit_at(mid), f'Stage {st} prop {kind} at {mid} sits over a pit')
                    self.assertIsNone(t.water_at(mid)[1], f'Stage {st} prop {kind} at {mid} sits over water')

    def test_water_pools_below_both_banks_and_player_sinks_in_on_walk(self):
        for st in range(len(STAGES)):
            g = RunGun(stage=st)
            for wp in g.terrain.water_pools:
                left_y = g.terrain.floor_y(wp.x0 - 6)
                right_y = g.terrain.floor_y(wp.x1 + 6)
                self.assertGreaterEqual(wp.surface_y, max(left_y, right_y) + 6,
                                        f'Stage {st} pool {wp} floats above bank ({left_y}, {right_y})')
        # Walk from left bank straight into Stage 10 (荧光菌林) water pool
        game = RunGun(stage=10)
        self.assertGreater(len(game.terrain.water_pools), 0)
        pool = game.terrain.water_pools[0]
        game.mission.operations.index = len(game.mission.operations.route)
        game.x = float(pool.x0 - 20)
        game.y = float(game.terrain.floor_y(game.x))
        game.grounded = True
        game.keys.add(game.bindings['right'])
        entered_water = False
        for _ in range(45):
            game.step()
            if game.in_water and game.y > pool.surface_y + 4:
                entered_water = True
                break
        game.keys.discard(game.bindings['right'])
        self.assertTrue(entered_water, 'Player walked on water surface instead of sinking into the pool!')
        # Ice hero freezes nearby pool into a walkable bridge
        tr = game.encounter.terrain_runtime
        self.assertTrue(tr.freeze_pools_near(game.x, 300, game.tick, duration=300))
        self.assertGreater(len(tr.active_ice_bridge_rects(game.tick)), 0)

    def test_open_pit_drops_player_and_recovers_to_safe_ledge(self):
        game = RunGun(stage=11)  # 云端浮岛 has open pits
        open_pits = [p for p in game.terrain.pits
                     if not any(c.x <= p.x0 and c.x + c.width >= p.x1 for c in game.terrain.crumbles)]
        self.assertGreater(len(open_pits), 0)
        pit = open_pits[0]
        game.mission.operations.index = len(game.mission.operations.route)
        game.x = float(pit.x0 - 24)
        game.y = float(game.terrain.floor_y(game.x))
        game.grounded = True
        retries_before = game.retries
        game.keys.add(game.bindings['right'])
        for _ in range(55):
            game.step()
            if game.retries < retries_before or game.state == 'lost':
                break
        game.keys.discard(game.bindings['right'])
        self.assertEqual(game.retries, retries_before - 1, 'Falling into bottomless pit must kill the player directly')
        self.assertLess(game.y, 530.0)

    def test_quicksand_crumble_mushrooms_and_thorns(self):
        # Stage 8 (珊瑚神殿 desert ruins) quicksand walk-in sinks player
        temple = RunGun(stage=8)
        self.assertGreater(len(temple.terrain.quicksands), 0)
        qs = temple.terrain.quicksands[0]
        temple.mission.operations.index = len(temple.mission.operations.route)
        temple.x = float(qs.x0 - 20)
        temple.y = float(temple.terrain.floor_y(temple.x))
        temple.grounded = True
        temple.keys.add(temple.bindings['right'])
        sank = False
        for _ in range(55):
            temple.step()
            if temple.in_quicksand and temple.y > qs.surface_y + 10:
                sank = True
                break
        temple.keys.discard(temple.bindings['right'])
        self.assertTrue(sank, 'Player must sink into desert quicksand!')

        # Crumble platform triggers and collapses after 54 ticks
        tr = temple.encounter.terrain_runtime
        self.assertGreater(len(temple.terrain.crumbles), 0)
        tr.touch_crumble(0, temple.encounter.clock)
        self.assertTrue(tr.is_crumble_solid(0, temple.encounter.clock))
        for _ in range(56):
            temple.encounter.clock += 1
            tr.advance(temple.encounter, (temple,))
        self.assertFalse(tr.is_crumble_solid(0, temple.encounter.clock))

        # Stage 10 (荧光菌林 Fungal+Jungle) bounce mushroom + toxic mushroom + burnable thorn barrier
        jungle = RunGun(stage=10)
        bounce = next(m for m in jungle.terrain.mushrooms if m.kind == 'bounce')
        toxic = next(m for m in jungle.terrain.mushrooms if m.kind == 'toxic')
        thorn = jungle.terrain.thorns[0]
        jungle.mission.operations.index = len(jungle.mission.operations.route)
        jungle.x = float(bounce.x)
        jungle.y = float(bounce.y - bounce.height + 6)
        jungle.vy = 120.0
        jungle.grounded = False
        jungle.step()
        self.assertLess(jungle.vy, -500.0)

        jtr = jungle.encounter.terrain_runtime
        self.assertTrue(jtr.hit_point(toxic.x, toxic.y - 20, 1.0, jungle.encounter))
        hp0 = jtr.thorn_hp[0]
        self.assertTrue(jtr.hit_point(thorn.x + 10, thorn.y - 30, 2.0, jungle.encounter, is_fire=True))
        self.assertLess(jtr.thorn_hp[0], hp0 - 4.0)

    def test_fantasy_mushroom_launches_high_and_far_without_holding_jump(self):
        for facing in (-1, 1):
            with self.subTest(facing=facing):
                game = RunGun(stage=10)
                world = game.encounter
                game.mission.operations.index = len(game.mission.operations.route)
                mushroom = next(m for m in game.terrain.mushrooms if m.art == 'fantasy_shroom_cluster')
                index = game.terrain.mushrooms.index(mushroom)
                game.x, game.y = float(mushroom.x), float(mushroom.y - mushroom.height + 2)
                game.vy, game.vx, game.facing, game.grounded = 150., 0., facing, False
                game.safe_until = 9999
                world.units.clear()
                start_x, start_y = game.x, game.y
                game.step()
                self.assertLess(game.vy, -850)
                self.assertEqual(world.terrain_runtime.mushroom_bounce_tick[index], game.tick)
                for _ in range(30):
                    game.step()
                self.assertGreater((game.x - start_x) * facing, 200)
                self.assertLess(game.y, start_y - 200)
                game.keys.add(game.bindings['left' if facing > 0 else 'right'])
                for _ in range(12):
                    game.step()
                self.assertLess(game.vx * facing, 0, '玩家应能在空中反向控制')

    def test_mushroom_squash_is_shared_with_room_clients(self):
        room = RunGunRoom(player_slots=(1, 2))
        room.start_stage(10)
        first, second = room.actors
        world = first.encounter
        mushroom = next(m for m in first.terrain.mushrooms if m.art == 'fantasy_shroom_cluster')
        index = first.terrain.mushrooms.index(mushroom)
        first.mission.operations.index = len(first.mission.operations.route)
        first.x, first.y = float(mushroom.x), float(mushroom.y - mushroom.height + 2)
        first.vy, first.grounded = 150., False
        second.x = first.x - 120
        second.y = float(second.terrain.floor_y(second.x))
        room.step()
        stamp = world.terrain_runtime.mushroom_bounce_tick[index]
        self.assertGreaterEqual(stamp, 0)
        state = json.loads(json.dumps(dict(room.snapshot(), match_id='mushroom', paused=False)))
        self.assertEqual(state['world']['encounter']['mushroom_bounce_tick'][index], stamp)
        window = pygame.Surface((960, 540))
        view = SideView()
        lan = SimpleNamespace(transport=SimpleNamespace(slot=1))
        app = SimpleNamespace(mobile_web=False, controls={}, exit_prompt=None, actor_scale_percent=100)
        with (patch.object(config, 'SCR', window), patch.object(config, 'VIEW_SIZE', window.get_size()),
              patch.object(config, 'VIEW_OFFSET', (0, 0)), patch('game_core.modes.run_gun.view.draw_scene')):
            view.frame(lan, app, state, [], True, window)
        self.assertEqual(view.actor.encounter.terrain_runtime.mushroom_bounce_tick[index], stamp)

    def test_fantasy_mushroom_does_not_launch_from_below(self):
        game = RunGun(stage=10)
        world = game.encounter
        game.mission.operations.index = len(game.mission.operations.route)
        mushroom = next(m for m in game.terrain.mushrooms if m.art == 'fantasy_shroom_cluster')
        index = game.terrain.mushrooms.index(mushroom)
        cap_top = mushroom.y - mushroom.height + 6
        game.x, game.y = float(mushroom.x), float(cap_top + 8)
        game.vy, game.grounded = -300., False
        world.units.clear()
        game.step()
        self.assertLess(game.vy, 0)
        self.assertEqual(world.terrain_runtime.mushroom_bounce_tick[index], -999)
        self.assertEqual(game.mushroom_boost_until, 0)

    def test_rolling_boulder_seismic_fissure_and_volcanic_eruption(self):
        volcano = RunGun(stage=7)  # 地热裂谷
        volcano.x = 2200.0
        volcano.y = float(volcano.terrain.floor_y(2200.0))
        tr = volcano.encounter.terrain_runtime
        tr.next_boulder_tick = 1
        tr.next_fissure_tick = 1
        tr.next_eruption_tick = 1
        volcano.encounter.clock = 10
        tr.advance(volcano.encounter, (volcano,))
        self.assertGreater(len(tr.boulders), 0)
        self.assertGreater(len(tr.fissures), 0)
        self.assertGreater(len(tr.lava_bombs), 0)
        b = tr.boulders[0]
        self.assertTrue(tr.hit_point(b[0], b[1], 10.0, volcano.encounter, is_radiation=True))
        self.assertEqual(len(tr.boulders), 0)

    def test_hurt_iframes_prevent_multi_tick_instakill_for_full_second(self):
        game = RunGun(stage=7)
        game.tick = 100
        game.safe_until = 0
        hp0 = game.hp
        for dt in range(50):
            game.tick = 100 + dt
            game.take_hit((game.x, game.y - 20), game.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertEqual(game.hp, hp0 - 1)
        self.assertGreaterEqual(game.safe_until, 100 + 60)


if __name__ == '__main__':
    unittest.main()
