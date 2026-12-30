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
from game_core.modes.run_gun.hud import _mech_skills
from game_core.modes.run_gun.mech import (BOARD_TICKS, DRIVE_TICKS, MAX_ARMOR, MAX_CRATER_DEPTH,
                                          MECH_MISSILE_INTERVAL, MECH_QUAKE_COOLDOWN, MECH_RAIL_COOLDOWN,
                                          MECH_RAM_DAMAGE, MECH_RAM_TICKS, MECH_STOMP_DAMAGE)
from game_core.modes.run_gun.room import RunGunRoom


class RunGunMechTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        config.SCR = pygame.display.set_mode((960, 540))

    def _standby_mech(self, game):
        mech = game.encounter.mechs[0]
        mech.variant = 'titan'
        mech.state = 'standby'
        mech.y = float(game.floor_y(mech.x))
        return mech

    def test_png_assets_and_submarine_aligned_constants(self):
        self.assertEqual(DRIVE_TICKS, 45 * 60)
        self.assertEqual(MAX_ARMOR, 5)
        self.assertEqual(BOARD_TICKS, 60)
        self.assertEqual(MECH_MISSILE_INTERVAL, 120)
        self.assertIsNotNone(image_asset('effects/skills/torpedo.png'))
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
        self.assertEqual(mech.armor, MAX_ARMOR)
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

        # 5 hits break the mech without hurting player HP, and each hit grants 1s (60 ticks) invulnerability
        start_hp = game.hp
        for expected_left in (4, 3, 2, 1):
            game.safe_until = 0
            game.take_hit((game.x, game.y - 30), game.tick * 1000 // 60, fallen=False, cooperative=False)
            self.assertEqual(mech.armor, expected_left)
            self.assertGreaterEqual(game.safe_until - game.encounter.clock, 60)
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

    def test_dismount_and_reboard_preserves_remaining_armor_and_energy(self):
        game = RunGun(0, auto_fire=False)
        game.encounter.units.clear()
        game.crabs.clear()
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)

        # Take 2 hits (leaving 3 armor) and burn 120 ticks of energy
        for _ in range(2):
            game.safe_until = 0
            game.take_hit((game.x, game.y - 30), game.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertEqual(mech.armor, MAX_ARMOR - 2)
        for _ in range(120):
            game.step()
        remaining_before_exit = mech.energy_until - game.encounter.clock

        # Exit mech -> stays standby with remaining armor and energy
        mech.eject(game, game.encounter, explode=False)
        self.assertIsNone(game.mech)
        self.assertEqual(mech.state, 'standby')
        self.assertEqual(mech.armor, MAX_ARMOR - 2)
        self.assertAlmostEqual(mech.energy_remaining, remaining_before_exit, delta=2)

        # Re-board mech -> MUST NOT restore full armor or full energy
        mech.board(game, game.encounter)
        self.assertEqual(mech.armor, MAX_ARMOR - 2)
        self.assertLessEqual(mech.energy_until - game.encounter.clock, remaining_before_exit + 2)

    def test_mech_forward_ram_covers_extended_distance(self):
        game = RunGun(0, auto_fire=False)
        mech = self._standby_mech(game)
        mech.x = 600.0
        mech.y = float(game.floor_y(mech.x))
        mech.board(game, game.encounter)
        game.facing = 1
        start_x = game.x
        self.assertTrue(mech.start_ram(game, game.encounter))
        for _ in range(30):
            game.step()
        self.assertGreaterEqual(game.x - start_x, 190.0)

    def test_mech_does_not_benefit_from_hero_heal_fire_shield_or_radiation_darts(self):
        from game_core.modes.run_gun.skills import cast_skill

        room = RunGunRoom(player_slots=(1, 2))
        pilot, teammate = room.actors[0], room.actors[1]
        pilot.hp = 2
        now = pilot.tick * 1000 // 60

        # Pre-existing fire shield and radiation darts must be cleared upon boarding
        pilot.player.character = 'radiation'
        pilot.player.fire_shield_until = now + 9000
        pilot.player.fire_shield_hits = 2
        pilot.radiation.cast('dart_shield', now)
        self.assertIsNotNone(pilot.radiation.darts)

        mech = pilot.encounter.mechs[0]
        mech.state = 'standby'
        mech.board(pilot, pilot.encounter)
        self.assertEqual(pilot.player.fire_shield_hits, 0)
        self.assertEqual(pilot.player.fire_shield_until, 0)
        self.assertIsNone(pilot.radiation.darts)

        # Teammate casts water_heal, water_boost, and fire_shield -> pilot in mech receives NONE
        teammate.hp = 2
        teammate.player.character = 'water'
        teammate.global_skill_ready = 0
        cast_skill(teammate, 'skill1')  # water_heal
        self.assertEqual(teammate.hp, 3)
        self.assertEqual(pilot.hp, 2)

        teammate.global_skill_ready = 0
        cast_skill(teammate, 'skill2')  # water_boost
        self.assertGreater(teammate.player.water_boost_until, 0)
        self.assertEqual(pilot.player.water_boost_until, 0)

        teammate.player.character = 'fire'
        teammate.global_skill_ready = 0
        cast_skill(teammate, 'skill1')  # fire_shield
        self.assertGreater(teammate.player.fire_shield_hits, 0)
        self.assertEqual(pilot.player.fire_shield_hits, 0)
        self.assertEqual(pilot.player.fire_shield_until, 0)

        # Even if radiation darts were somehow attached while in mech, step() clears them
        pilot.radiation.cast('dart_shield', now + 400)
        pilot.radiation.step(now + 450)
        self.assertIsNone(pilot.radiation.darts)

    def test_mech_crouch_lowers_hitbox_muzzle_and_renders_cleanly(self):
        game = RunGun(0, auto_fire=False)
        game.encounter.units.clear()
        game.crabs.clear()
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)
        game.facing = 1
        game.aim = (1, 0)
        game.safe_until = 0

        # Hold down while standing still -> mech crouches
        game.keys.add(game.bindings['down'])
        game.step()
        self.assertTrue(game.crouching)

        # High projectile at y - 70 (would hit standing 84px mech) passes over crouched 54px mech!
        game.encounter.shots.append([game.x, game.y - 70, -1, 0, None, 0])
        game.step()
        self.assertEqual(mech.armor, MAX_ARMOR)

        # Autocannon & railcannon fire from lowered crouch pivot (~y - 36.5)
        game.bullets.clear()
        game.keys.add(game.bindings['shoot'])
        game.step()
        self.assertTrue(game.bullets)
        self.assertAlmostEqual(game.bullets[-1].y, game.y - 36.5, delta=3.0)
        game.keys.discard(game.bindings['shoot'])

        mech.rail_ready = 0
        game.command('skill1')
        self.assertTrue(game.encounter.destructible_terrain.rail_beams)
        self.assertAlmostEqual(game.encounter.destructible_terrain.rail_beams[-1][1], game.y - 36.5, delta=3.0)

        # Smoke-test crouched mech rendering
        target = pygame.Surface((960, 540))
        game.update_camera(snap=True)
        draw_scene(game, target)

    def test_hurt_invulnerability_is_at_least_one_second_for_hero_and_mech(self):
        # Hero on hard difficulty still gets at least 60 ticks (1.0s) invulnerability on hit
        game = RunGun(0, auto_fire=False, difficulty='hard')
        game.safe_until = 0
        game.take_hit((game.x, game.y - 24), game.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertGreaterEqual(game.safe_until - game.tick, 60)

        # Mech also gets 60 ticks (1.0s) invulnerability on hit
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)
        game.safe_until = 0
        game.take_hit((game.x, game.y - 30), game.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertGreaterEqual(game.safe_until - game.encounter.clock, 60)

    def test_shift_p_and_web_bottom_center_summon_multiple_mechs(self):
        game = RunGun(0, auto_fire=False, web_controls=True)
        initial_count = len(game.encounter.mechs)
        self.assertGreaterEqual(initial_count, 3)

        # Desktop Shift+P summons an orbital drop mech
        shift_p = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p, mod=pygame.KMOD_SHIFT)
        game.frame([shift_p], 1 / 60, False, None)
        self.assertEqual(len(game.encounter.mechs), initial_count + 1)
        self.assertEqual(game.encounter.mechs[-1].state, 'dropping')
        self.assertEqual(game.state, 'playing')  # Must not pause

        # Web bottom-center tap summons another mech (coexisting with the first!)
        tap_pos = game.secret_mech_rect(config.SCR).center
        action = game.play_pointer_down('mouse', tap_pos)
        self.assertEqual(action, 'summon_mech')
        game.command(action)
        self.assertEqual(len(game.encounter.mechs), initial_count + 2)
        self.assertEqual(game.encounter.mechs[-1].state, 'dropping')
        self.assertNotEqual(game.encounter.mechs[-1].id, game.encounter.mechs[-2].id)

    def test_mech_passive_fires_homing_torpedo_every_two_seconds(self):
        game = RunGun(0, auto_fire=False)
        game.encounter.units.clear()
        game.crabs.clear()
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)

        # Even with no enemies nearby, passive fires 1 homing missile every 2s (120 ticks)
        for _ in range(MECH_MISSILE_INTERVAL - 1):
            game.step()
        self.assertEqual(len(game.encounter.mech_missiles), 0)
        game.step()
        self.assertEqual(len(game.encounter.mech_missiles), 1)
        first_missile = game.encounter.mech_missiles[0]

        # Smoke-test rendering the torpedo-sprite missile + passive HUD row
        target = pygame.Surface((960, 540))
        game.update_camera(snap=True)
        draw_scene(game, target)

        # After another 2s (120 ticks), a second homing missile launches and homes onto a spawned enemy
        game.encounter.mech_missiles.clear()
        target_unit = game.encounter.spawn('sentry', mech.x + 260)
        start_hp = target_unit['hp']
        for _ in range(MECH_MISSILE_INTERVAL):
            game.step()
        self.assertGreaterEqual(len(game.encounter.mech_missiles), 1)
        self.assertIsNot(game.encounter.mech_missiles[-1], first_missile)

        # Advance until the homing missile curves into and damages the enemy
        for _ in range(80):
            game.step()
            if target_unit['hp'] < start_hp:
                break
        self.assertLess(target_unit['hp'], start_hp)

    def test_mech_stomp_onto_enemies_takes_no_damage_and_crushes_targets(self):
        game = RunGun(0, auto_fire=False)
        game.encounter.units.clear()
        game.crabs.clear()
        mech = self._standby_mech(game)
        mech.x = 600.0
        mech.y = float(game.floor_y(mech.x))
        mech.board(game, game.encounter)
        game.safe_until = 0

        # Place a tanky ground enemy directly under the mech and a mid-air enemy in the descent path
        floor_y = float(game.floor_y(mech.x))
        ground_enemy = game.encounter.spawn('heavy', mech.x, reinforcement=False)
        ground_enemy['hp'] = ground_enemy['max_hp'] = 20
        ground_enemy['arrives'] = 0
        air_enemy = game.encounter.spawn('jelly', mech.x, reinforcement=False)
        air_enemy['y'] = floor_y - 120
        air_enemy['hp'] = air_enemy['max_hp'] = 10
        air_enemy['arrives'] = 0

        # Lift mech high above both enemies and initiate Seismic Stomp (Down + Jump)
        game.y = floor_y - 210
        game.grounded = False
        game.vy = 0.0
        game.keys.add(game.bindings['down'])
        game.command('jump')
        for _ in range(30):
            game.step()
            if game.grounded:
                break
        game.keys.discard(game.bindings['down'])

        # Mech must not lose armor while plunging through or landing directly on surviving enemies
        self.assertTrue(game.grounded)
        self.assertEqual(mech.armor, MAX_ARMOR)
        self.assertEqual(air_enemy['hp'], 10 - MECH_STOMP_DAMAGE)
        self.assertEqual(ground_enemy['hp'], 20 - MECH_STOMP_DAMAGE)

    def test_mech_shift_ram_takes_no_damage_and_deals_massive_damage(self):
        game = RunGun(0, auto_fire=False)
        game.encounter.units.clear()
        game.crabs.clear()
        mech = self._standby_mech(game)
        mech.x = 600.0
        mech.y = float(game.floor_y(mech.x))
        mech.board(game, game.encounter)
        game.facing = 1
        game.safe_until = 0

        # Place a normal enemy in front and a high-HP enemy where the ram finishes (on the same floor)
        mob = game.encounter.spawn('sentry', mech.x + 70, floor=mech.y, reinforcement=False)
        mob['arrives'] = 0
        tank = game.encounter.spawn('heavy', mech.x + 190, floor=mech.y, reinforcement=False)
        tank['hp'] = tank['max_hp'] = 25
        tank['arrives'] = 0
        tank['dx'] = 0.0

        # Trigger Shift forward ram via start_dodge()
        game.start_dodge()
        for _ in range(MECH_RAM_TICKS + 4):
            game.step()

        # Mech takes zero armor damage even when ramming into and stopping on a surviving enemy
        self.assertEqual(mech.armor, MAX_ARMOR)
        # Regular enemy is obliterated; tank takes massive ram damage (>= 8.0)
        self.assertEqual(mob['hp'], 0)
        self.assertGreaterEqual(MECH_RAM_DAMAGE, 8.0)
        self.assertEqual(tank['hp'], 25 - MECH_RAM_DAMAGE)


    def test_titan_skill_cooldowns(self):
        game = RunGun(0, auto_fire=False)
        mech = self._standby_mech(game)
        mech.board(game, game.encounter)
        mech.rail_ready = 0
        mech.quake_ready = 0
        self.assertEqual(MECH_RAIL_COOLDOWN, 8 * 60)
        self.assertEqual(MECH_QUAKE_COOLDOWN, 12 * 60)
        self.assertTrue(mech.cast_railcannon(game, game.encounter))
        self.assertEqual(mech.rail_ready - game.encounter.clock, 8 * 60)
        self.assertTrue(mech.cast_seismic_overdrive(game, game.encounter))
        self.assertEqual(mech.quake_ready - game.encounter.clock, 12 * 60)
        skills = _mech_skills(mech)
        self.assertEqual(skills[0].cooldown_ms, 8000)
        self.assertEqual(skills[1].cooldown_ms, 12000)


if __name__ == '__main__':
    unittest.main()
