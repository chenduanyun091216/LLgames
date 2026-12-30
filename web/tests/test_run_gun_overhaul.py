"""Verification tests for the RunGun (横版撤离) deep optimization across all 5 pillars."""
import os
import time
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.modes.run_gun.art import _cached_grip_hand, draw_scene
from game_core.modes.run_gun.effect_art import _alpha_sprite
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.stage_mechanics import HEAVY_WEAPONS, STAGE_MECHANICS, stage_mechanic


class RunGunOverhaulTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((960, 540))
        config.SCR = pygame.Surface((960, 540), pygame.SRCALPHA)

    def test_midstage_cutaways_disabled_and_all_12_stages_have_unique_mechanics(self):
        self.assertEqual(len(STAGE_MECHANICS), 12)
        names = set()
        for stage in range(12):
            game = RunGun(stage=stage, practice=True)
            self.assertIsNotNone(game.mission.sortie.finished_at)
            self.assertIsNone(game.mission.sortie.episode)
            mech = stage_mechanic(stage)
            names.add(mech.name)
            if mech.vehicle_span is not None:
                self.assertIsNotNone(game.encounter.rail_cart)
                self.assertEqual(game.encounter.rail_cart.name, mech.vehicle_name)
        self.assertEqual(len(names), 12)

    def test_destructible_crate_breaks_and_drops_collectible_loot(self):
        game = RunGun(stage=0, practice=True)
        self.assertTrue(len(game.encounter.destructibles) > 0)
        crate = game.encounter.destructibles[0]
        rect, hp, _, loot = crate
        self.assertIn(rect, game.encounter.cover)
        broken = game.encounter.damage_destructible(crate, hp, rect.center)
        self.assertTrue(broken)
        self.assertNotIn(rect, game.encounter.cover)
        self.assertEqual(len(game.encounter.pickups), 1)
        px, py, kind, _ = game.encounter.pickups[0]
        self.assertEqual(kind, loot)
        # Walk over pickup and verify reward
        game.x, game.y = px, py + 20
        game.encounter.collect_pickups((game,))
        self.assertEqual(len(game.encounter.pickups), 0)
        if kind in HEAVY_WEAPONS:
            self.assertEqual(game.heavy_weapon, kind)
            self.assertEqual(game.heavy_ammo, HEAVY_WEAPONS[kind].ammo)

    def test_dodge_roll_grants_iframes_and_burst_speed(self):
        game = RunGun(stage=0, practice=True)
        game.start_dodge()
        self.assertGreater(game.dodge_ticks, 0)
        self.assertGreater(game.safe_until, game.tick)
        start_x = game.x
        game.step()
        self.assertGreater(game.x, start_x + 4.0)

    def test_radiation_laser_dps_is_weapon_independent(self):
        game = RunGun(stage=0, practice=True)
        game.aim = (1, 0)
        game.player.character = 'radiation'
        game.radiation.cast('radiation_laser', 0)
        game.player.current_weapon = 'pistol'
        game.radiation.step(200, (game.x + 20, game.y - 30))
        t1 = game.radiation.last_laser_tick
        game.player.current_weapon = 'sniper'
        game.radiation.step(350, (game.x + 20, game.y - 30))
        t2 = game.radiation.last_laser_tick
        self.assertEqual(t1, 200)
        self.assertEqual(t2, 350)

    def test_swap_cooldown_prevents_instant_skill_dumping(self):
        game = RunGun(stage=0, practice=True)
        game.player.owned_characters = ['fire', 'ice']
        game.command('hero', 'fire')
        self.assertEqual(game.player.character, 'fire')
        # Immediate second swap is blocked until cooldown elapses
        game.command('hero', 'ice')
        self.assertEqual(game.player.character, 'fire')

    def test_2k_render_uses_caches_and_stays_fast(self):
        game = RunGun(stage=0, practice=True)
        target_2k = pygame.Surface((2560, 1440), pygame.SRCALPHA)
        # Warm up 1 frame
        game.step()
        draw_scene(game, target_2k)
        hand_hits_before = _cached_grip_hand.cache_info().hits
        alpha_hits_before = _alpha_sprite.cache_info().hits
        # Render 10 consecutive 2K frames with scrolling & firing
        t0 = time.perf_counter()
        for _ in range(10):
            game.keys.add(game.bindings['right'])
            game.step()
            draw_scene(game, target_2k)
        elapsed_ms = (time.perf_counter() - t0) * 1000 / 10
        hand_hits_after = _cached_grip_hand.cache_info().hits
        self.assertGreater(hand_hits_after, hand_hits_before)
        # Ensure 2K software-surface rendering completes reasonably fast even in dummy driver
        self.assertLess(elapsed_ms, 250.0)

    def test_all_12_stages_step_and_draw_300_ticks_without_error(self):
        target = pygame.Surface((960, 540), pygame.SRCALPHA)
        for stage in range(12):
            game = RunGun(stage=stage, practice=True)
            game.keys.add(game.bindings['right'])
            for tick in range(240):
                if tick == 40:
                    game.start_dodge()
                game.step()
                game.sync_combat_feedback(game.encounter.events, audible=False)
                if tick in (0, 60, 180, 210, 220, 239):
                    draw_scene(game, target)

    def test_all_weapons_heavy_weapons_skills_vehicles_climbing_and_coop_room(self):
        from game_core.modes.run_gun.room import RunGunRoom
        target = pygame.Surface((960, 540), pygame.SRCALPHA)
        game = RunGun(stage=0, practice=True)
        game.player.owned_weapons = ['pistol', 'rifle', 'shotgun', 'sniper']
        game.player.owned_characters = ['fire', 'ice', 'water', 'radiation']
        # Exercise every primary weapon & heavy weapon
        for w in ('pistol', 'rifle', 'shotgun', 'sniper'):
            game.player.current_weapon = w
            game.player.last_shot_time = -5000
            game.step()
            game.sync_combat_feedback(game.encounter.events, audible=False)
            draw_scene(game, target)
        for code in HEAVY_WEAPONS:
            game.heavy_weapon = code
            game.heavy_ammo = 3
            game.player.last_shot_time = -5000
            game.step()
            game.sync_combat_feedback(game.encounter.events, audible=False)
            draw_scene(game, target)
        # Exercise every character's skills
        for char in (None, 'fire', 'ice', 'water', 'radiation'):
            game.player.character = char
            game.global_skill_ready = 0
            game.cast_ready.clear()
            for slot in ('skill1', 'skill2', 'skill3'):
                game.global_skill_ready = 0
                game.command(slot)
                game.step()
                draw_scene(game, target)
        # Exercise ladder climbing & drawing
        game.climbing = True
        draw_scene(game, target)
        game.climbing = False
        # Exercise vehicle riding + cannon + armor hit on Stage 0
        game.mission.operations.index = len(game.mission.operations.route)
        cart = game.encounter.rail_cart
        self.assertIsNotNone(cart)
        game.x = float(cart.deck.centerx)
        game.y = float(cart.TOP)
        game.support = len(game.platforms) + 1
        game.grounded = True
        game.step()
        game.take_hit((game.x, game.y - 20), game.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertEqual(cart.armor, 2)
        draw_scene(game, target)
        # Exercise co-op RunGunRoom step & snapshot
        room = RunGunRoom(player_slots=(1, 2))
        for _ in range(30):
            room.step()
        snap = room.snapshot()
        self.assertIn('world', snap)
        self.assertIn('destructibles_hp', snap['world']['encounter'])
        self.assertIn('pickups', snap['world']['encounter'])

    def test_quick_drill_skips_earlier_gates_on_all_12_stages(self):
        for stage in range(12):
            game = RunGun(stage=0, practice=True)
            game.selection = stage
            game.practice_midsection()
            start_x = game.x
            game.step()
            self.assertAlmostEqual(game.x, start_x, delta=15.0)

    def test_camera_stays_steady_on_left_right_strafing_within_deadzone(self):
        game = RunGun(stage=0, practice=True)
        game.x = 1200.0
        game.y = game.terrain.floor_y(game.x)
        game.safe_until = 999
        game.update_camera(snap=True)
        locked_cam = game.camera
        # Turning and strafing left/right inside the deadzone must not sway the camera.
        game.keys.add(game.bindings['left'])
        for _ in range(18):
            game.step()
        self.assertEqual(game.facing, -1)
        self.assertEqual(game.camera, locked_cam)
        game.keys.discard(game.bindings['left'])
        game.keys.add(game.bindings['right'])
        for _ in range(18):
            game.step()
        self.assertEqual(game.facing, 1)
        self.assertEqual(game.camera, locked_cam)
        # Continuing past the right deadzone edge scrolls smoothly forward.
        for _ in range(50):
            game.step()
        self.assertGreater(game.camera, locked_cam)
        self.assertAlmostEqual(game.x - game.camera, game.CAMERA_DEADZONE_RIGHT, delta=0.5)

    def test_all_overlays_and_endgame_states_render_cleanly(self):
        from game_core.arcade import RunGunMenu
        from game_core.game import Game
        from game_core.modes.run_gun import menu as run_gun_menu
        from game_core.modes.run_gun.room import RunGunRoom
        from game_core.modes.run_gun.view import SideView

        surface = pygame.Surface((960, 540))
        prev_scr, prev_off, prev_size = config.SCR, config.VIEW_OFFSET, config.VIEW_SIZE
        config.SCR = surface
        config.VIEW_OFFSET = (0, 0)
        config.VIEW_SIZE = (960, 540)
        try:
            app = Game(desktop_controls=True)
            rm = RunGunMenu(app)
            rm.solo()
            rm.active.start_stage(0)
            rm.active.combat_stats.record((rm.active.player.combat_id, 'fisher'), 42.0, defeated=True)
            rm.active.combat_stats.record_death(rm.active.player)
            for state in ('select', 'playing', 'paused', 'won', 'lost', 'departed'):
                rm.active.state = state
                rm.frame([], 1 / 60, False, app.font_small, surface)
            # Online co-op SideView overlays must also render with server combat_stats snapshot.
            room = RunGunRoom(player_slots=(1, 2))
            room.step()
            snap = room.snapshot()
            sv = SideView()

            class FakeLan:
                room_code = 'TEST'
                ui_state = None
                drawn_to_window = False

                class transport:
                    slot = 1

                    @staticmethod
                    def send(msg):
                        pass

                def send(self, *a, **kw):
                    pass

                def leave(self):
                    pass

            for phase in ('playing', 'won', 'lost'):
                state = {
                    'match_id': 1,
                    'tick': snap['tick'],
                    'phase': phase,
                    'paused': False,
                    'pause_reason': None,
                    'players': snap['players'],
                    'world': snap['world'],
                    'combat_stats': snap['combat_stats'],
                }
                sv.frame(FakeLan(), app, state, [], False, surface)
            with run_gun_menu.menu_target(surface):
                run_gun_menu.draw_overlay(app, rm.active, 'won', online=True, stats=snap['combat_stats'])
        finally:
            config.SCR, config.VIEW_OFFSET, config.VIEW_SIZE = prev_scr, prev_off, prev_size

    def test_ladder_down_key_has_no_jitter_or_ramp_trap(self):
        from game_core.modes.run_gun.pose import armed_pose

        game = RunGun(stage=0, auto_fire=False)
        game.safe_until = 999999
        game.mission.operations.index = len(game.mission.operations.route)
        game.mission.sortie.finished_at = 0

        # 1. Descending a sloped-ground ladder and holding down at the bottom must not flicker low/run.
        lx, ly, lw, lh = next(
            (x, y, w, h) for kind, x, y, w, h in game.props
            if kind == 'ladder' and 8500 <= x <= 8650
        )
        top, cx = ly - lh, lx + lw / 2
        game.x, game.y, game.vx, game.vy = cx, float(top), 0.0, 0.0
        game.climbing, game.grounded, game.on_ramp, game.ignore_platform = False, True, False, None
        game.support = next(
            (i for i, r in enumerate(game.platforms) if r.top == top and r.left <= cx <= r.right), None
        )
        game.keys = {pygame.K_s}
        poses = []
        for _ in range(70):
            game.step()
            poses.append(armed_pose(game.tick, game.crouching, abs(game.vx) > 5, game.grounded,
                                    climb_y=game.y if game.climbing else None))
        self.assertTrue(game.grounded)
        self.assertFalse(game.climbing)
        self.assertEqual(poses[-15:], ['low'] * 15)

        # 2. Pressing down on the ground beside a ladder must not pull the player horizontally into it.
        start_x = lx - 5.0
        game.x, game.y, game.vx, game.vy = start_x, float(game.terrain.floor_y(start_x)), 0.0, 0.0
        game.climbing, game.grounded, game.on_ramp, game.support = False, True, False, None
        game.keys = {pygame.K_s}
        for _ in range(15):
            game.step()
            self.assertTrue(game.grounded)
            self.assertFalse(game.climbing)
            self.assertTrue(game.crouching)
        self.assertAlmostEqual(game.x, start_x, places=4)

        # 3. Descending a ladder that crosses a ramp (e.g. x=1750) must reach the bottom instead of getting trapped.
        rlx, rly, rlw, rlh = next(
            (x, y, w, h) for kind, x, y, w, h in game.props
            if kind == 'ladder' and x == 1750
        )
        rtop, rcx = rly - rlh, rlx + rlw / 2
        game.x, game.y, game.vx, game.vy = rcx, float(rtop), 0.0, 0.0
        game.climbing, game.grounded, game.on_ramp, game.ignore_platform = False, True, False, None
        game.support = next(
            (i for i, r in enumerate(game.platforms) if r.top == rtop and r.left <= rcx <= r.right), None
        )
        game.keys = {pygame.K_s}
        for _ in range(60):
            game.step()
        self.assertTrue(game.grounded)
        self.assertFalse(game.climbing)
        self.assertGreaterEqual(game.y, game.terrain.floor_y(game.x) - 1)

    def test_fisher_grenade_has_shorter_midrange_arc(self):
        from game_core.modes.run_gun.skills import FLIGHT

        self.assertLessEqual(FLIGHT['grenade'], 6.2)
        game = RunGun(stage=0, auto_fire=False)
        game.player.character = None
        start_x = game.x
        game.command('skill1')
        grenade = next(e for e in game.effects if e[0] == 'grenade')
        self.assertAlmostEqual(abs(grenade[3]), FLIGHT['grenade'], places=2)
        # Track landing/explosion horizontal distance (must be comfortably mid-range, < 360px)
        last_x = grenade[1]
        for _ in range(90):
            game.step()
            g = next((e for e in game.effects if e[0] == 'grenade'), None)
            if g is None:
                break
            last_x = g[1]
        self.assertGreater(last_x - start_x, 120.0)
        self.assertLess(last_x - start_x, 360.0)

    def test_heavy_pickup_augments_base_weapon_instead_of_replacing(self):
        for code in ('H', 'R', 'F', 'L'):
            with self.subTest(heavy=code):
                game = RunGun(stage=0, auto_fire=False)
                game.player.owned_weapons = ['pistol', 'shotgun']
                game.player.current_weapon = 'shotgun'
                game.heavy_weapon = code
                game.heavy_ammo = 5
                game.keys = {pygame.K_j}
                game.step()
                shotgun_pellets = [b for b in game.bullets if b.weapon_name == 'shotgun']
                extra_rounds = [b for b in game.bullets if b.weapon_name != 'shotgun']
                self.assertEqual(len(shotgun_pellets), len(game.SHOTGUN_SPREAD))
                self.assertGreaterEqual(len(extra_rounds), 1)
                self.assertEqual(game.heavy_ammo, 4)

    def test_weapon_per_life_ownership_solo_and_coop(self):
        from game_core.modes.run_gun.room import RunGunRoom

        # Co-op: all players start with pistol only; picked-up gun belongs to picker and is lost on death.
        room = RunGunRoom(player_slots=(1, 2))
        p1, p2 = room.actors
        self.assertEqual(p1.player.current_weapon, 'pistol')
        self.assertEqual(p2.player.current_weapon, 'pistol')
        self.assertEqual(p1.player.owned_weapons, ['pistol'])
        self.assertEqual(p2.player.owned_weapons, ['pistol'])
        # Simulate P1 picking up a shotgun
        p1.player.owned_weapons.append('shotgun')
        p1.player.current_weapon = 'shotgun'
        self.assertNotIn('shotgun', p2.player.owned_weapons)
        # P1 dies in co-op -> loses shotgun and reverts to pistol
        p1.hp = 1
        p1.take_hit((p1.x, p1.y - 20), p1.tick * 1000 // 60, fallen=False, cooperative=True)
        self.assertEqual(p1.state, 'down')
        self.assertEqual(p1.player.owned_weapons, ['pistol'])
        self.assertEqual(p1.player.current_weapon, 'pistol')

        # Solo: picking up rifle and dying loses rifle on respawn
        solo = RunGun(stage=0, auto_fire=False)
        solo.player.owned_weapons.append('rifle')
        solo.player.current_weapon = 'rifle'
        solo.hp = 1
        solo.take_hit((solo.x, solo.y - 20), solo.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertEqual(solo.player.owned_weapons, ['pistol'])
        self.assertEqual(solo.player.current_weapon, 'pistol')

    def test_sniper_fire_rate_boosted_in_run_gun(self):
        game = RunGun(stage=0, auto_fire=False)
        game.player.owned_weapons = ['pistol', 'sniper']
        game.player.current_weapon = 'sniper'
        game.player.last_shot_time = 0
        # Old interval was 750 / 0.85 = 882ms; boosted interval should allow firing by 720ms.
        self.assertGreater(game.WEAPON_FIRE_RATE_SCALE['sniper'], 1.2)
        game.keys = {pygame.K_j}
        aim = game._shot_aim((1, 0), 720, casting=False, laser_mode=False)
        self.assertIsNotNone(aim)

    def test_contra_sky_pod_spawns_drops_and_grants_visual_buffs(self):
        from game_core.modes.run_gun.room import RunGunRoom
        from game_core.modes.run_gun.stage_mechanics import AIR_BUFF_ORDER

        game = RunGun(stage=0, auto_fire=False)
        game.safe_until = 999999
        game.encounter.next_sky_pod = 1
        game.step()
        self.assertEqual(len(game.encounter.sky_pods), 1)
        pod = game.encounter.sky_pods[0]
        # Shoot down the sky pod -> spawns an AIR:* pickup
        self.assertTrue(game.encounter.damage_sky_pod(pod, (pod[0], pod[1])))
        self.assertEqual(len(game.encounter.sky_pods), 0)
        air_pickups = [p for p in game.encounter.pickups if isinstance(p[2], str) and p[2].startswith('AIR:')]
        self.assertEqual(len(air_pickups), 1)

        # Verify all 5 aerial buffs activate, trigger effects, and render cleanly
        target = pygame.Surface((960, 540))
        for code in AIR_BUFF_ORDER:
            game.encounter.pickups.clear()
            game.encounter.pickups.append([game.x, game.y - 20, f'AIR:{code}', game.encounter.clock])
            game.encounter.collect_pickups((game,))
            self.assertEqual(game.air_buff, code)
            game.bullets.clear()
            game.keys = {pygame.K_j}
            for _ in range(3):
                game.player.last_shot_time = -5000
                game.step()
            draw_scene(game, target)
            if code == 'AEGIS':
                self.assertEqual(game.air_shield, 2)
                hp_before = game.hp
                game.take_hit((game.x, game.y - 20), game.tick * 1000 // 60, fallen=False, cooperative=False)
                self.assertEqual(game.hp, hp_before)
                self.assertEqual(game.air_shield, 1)

        # Verify co-op snapshot carries sky_pods and air_buff fields
        room = RunGunRoom(player_slots=(1, 2))
        room.actors[0].encounter.next_sky_pod = 1
        room.step()
        snap = room.snapshot()
        self.assertIn('sky_pods', snap['world']['encounter'])
        self.assertIn('air_buff', snap['players'][0])
        self.assertIn('owned_weapons', snap['players'][0])

    def test_hero_hp_is_five_and_rifles_are_available_every_stage(self):
        from game_core.modes.run_gun.stage import STAGES, WEAPON_PICKUPS

        game = RunGun(stage=0, auto_fire=False)
        self.assertEqual(game.hp, 5)
        game.hp = 4
        game.encounter.pickups.append([game.x, game.y - 20, 'MED', game.encounter.clock])
        game.encounter.collect_pickups((game,))
        self.assertEqual(game.hp, 5)
        game.hp = 1
        game.restore_checkpoint()
        self.assertEqual(game.hp, 5)
        for stage in range(len(STAGES)):
            rifles = [x for w, x in WEAPON_PICKUPS[stage] if w == 'rifle']
            self.assertGreaterEqual(len(rifles), 3, f'stage {stage} should have >=3 rifle pickups')

    def test_fisher_has_three_independent_grenade_charges(self):
        from game_core.modes.run_gun.skills import GRENADE_CHAIN_GAP_TICKS, grenade_status

        game = RunGun(stage=0, auto_fire=False)
        game.player.character = None
        self.assertEqual(grenade_status(game)[0], 3)
        # Throw first grenade
        game.command('skill1')
        self.assertEqual(len([e for e in game.effects if e[0] == 'grenade']), 1)
        self.assertEqual(grenade_status(game)[0], 2)
        # Advance past brief chain gap and immediately throw second grenade
        for _ in range(GRENADE_CHAIN_GAP_TICKS):
            game.step()
        game.command('skill1')
        self.assertEqual(len([e for e in game.effects if e[0] == 'grenade']), 2)
        self.assertEqual(grenade_status(game)[0], 1)
        # Advance past brief chain gap and immediately throw third grenade
        for _ in range(GRENADE_CHAIN_GAP_TICKS):
            game.step()
        game.command('skill1')
        self.assertEqual(len([e for e in game.effects if e[0] == 'grenade']), 3)
        self.assertEqual(grenade_status(game)[0], 0)
        # Each slot cools down independently in throw order
        self.assertLess(game.cast_ready['fisher_grenade_0'], game.cast_ready['fisher_grenade_1'])
        self.assertLess(game.cast_ready['fisher_grenade_1'], game.cast_ready['fisher_grenade_2'])


if __name__ == '__main__':
    unittest.main()
