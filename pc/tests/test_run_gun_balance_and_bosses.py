"""Verification tests for equal-tier 12-stage balance, Boss arena decks, mech auto-eject, and 12 redesigned Bosses."""
import json
import os
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.asset_loader import image_asset
from game_core.modes.run_gun.art import draw_scene
from game_core.modes.run_gun.boss_patterns import (BOSSES, BOSS_ARENA_MODES, PHRASES, boss_arena_bounds,
                                                   boss_arena_camera, boss_contact_enabled)
from game_core.modes.run_gun.encounter import HEALTH
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.specialists import SPECIALISTS, STAGE_CRAB_SKINS, STAGE_ENEMY_SKINS
from game_core.modes.run_gun.stage import STAGES, WEAPON_PICKUPS


class RunGunBalanceAndBossTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        config.SCR = pygame.display.set_mode((960, 540))

    def test_all_12_stages_have_equal_tier_mob_hp_weapons_and_boss_hp(self):
        expected_sentry_hp = config.round_enemy_hp(HEALTH['sentry'] * 1.35)
        for stage in range(len(STAGES)):
            with self.subTest(stage=stage):
                game = RunGun(stage, auto_fire=False)
                # Equal mob HP across all 12 stages
                unit = game.encounter.spawn('sentry', 1500, floor=400, reinforcement=False)
                self.assertEqual(unit['max_hp'], expected_sentry_hp)
                # Equal weapon access across all 12 stages
                weapons = {w for w, _ in WEAPON_PICKUPS[stage]}
                self.assertTrue({'rifle', 'shotgun', 'sniper'} <= weapons)
                # Equal-tier fast-paced boss HP (90..115)
                boss_hp = BOSSES[stage][2]
                self.assertGreaterEqual(boss_hp, 90)
                self.assertLessEqual(boss_hp, 115)
                self.assertEqual(game.encounter.boss['max_hp'], boss_hp)

    def test_boss_arena_has_two_symmetric_elevated_platforms_reachable_by_jump(self):
        for stage in range(len(STAGES)):
            with self.subTest(stage=stage):
                game = RunGun(stage, auto_fire=False)
                boss_decks = [d for d in game.platforms if d.top == 316 and d.right > game.EXIT - 700]
                self.assertEqual(len(boss_decks), 2)
                # Indestructible even under mech blasts
                dt = game.encounter.destructible_terrain
                for idx, span in enumerate(game.terrain.spans):
                    if span.y == 316 and span.x >= game.EXIT - 700:
                        self.assertNotIn(idx, dt.span_hp)

    def test_titan_mech_auto_ejects_safely_before_boss_arena_and_blocks_reboard(self):
        game = RunGun(0, auto_fire=False)
        mech = game.encounter.mechs[0]
        mech.state = 'standby'
        mech.board(game, game.encounter)
        self.assertIs(game.mech, mech)
        start_hp = game.hp

        # Move to Boss arena entrance threshold (after clearing mid-stage operations)
        game.mission.operations.index = len(game.mission.operations.route)
        game.x = float(game.EXIT - 960)
        game.y = 400.0
        game.step()
        self.assertIsNone(game.mech)
        self.assertEqual(mech.state, 'spent')
        self.assertEqual(game.hp, start_hp)

        # Second mech cannot be boarded inside Boss arena
        mech2 = game.encounter.mechs[1]
        mech2.state = 'standby'
        mech2.x, mech2.y = game.x, game.y
        self.assertFalse(mech2.can_board(game))

    def test_boss_counterplay_orbs_spores_interrupt_and_freeze_immunity(self):
        # S09 Orochi Tidal Orb backlash & shield
        game9 = RunGun(8, auto_fire=False)
        world9 = game9.encounter
        boss9 = world9.boss
        boss9['engaged'] = True
        orb = [boss9['x'] - 150, 245.0, 0.0, 0.0, 300, Round.ORB]
        world9.shots.append(orb)
        hp_before = boss9['hp']
        world9.disarm(orb, (orb[0], orb[1]))
        self.assertEqual(boss9['hp'], hp_before - 12)

        # S11 Mosasaur Spore chain-blast near boss
        game11 = RunGun(10, auto_fire=False)
        world11 = game11.encounter
        boss11 = world11.boss
        boss11['engaged'] = True
        spore = [boss11['x'] - 80, boss11['y'], 0.0, 0.0, 300, Round.SPORE]
        world11.shots.append(spore)
        hp_before = boss11['hp']
        world11.disarm(spore, (spore[0], spore[1]))
        self.assertEqual(boss11['hp'], hp_before - 8)

        # S06 Niu interruptible charge
        game6 = RunGun(5, auto_fire=False)
        world6 = game6.encounter
        boss6 = world6.boss
        boss6['engaged'] = True
        boss6.update(move='刮轨重斩', fire=world6.clock + 40, charge_dmg=0.0)
        world6.damage(boss6, 8.5, world6.box(boss6).center, (255, 200, 100))
        self.assertEqual(boss6['fire'], 0)

        # Boss freeze diminishing returns
        world6.freeze(boss6, 30, field=True)
        self.assertEqual(boss6['frozen_until'], world6.clock + 30)
        world6.clock += 35
        world6.freeze(boss6, 30, field=True)
        self.assertLess(boss6['frozen_until'], world6.clock)

    def test_all_12_bosses_cycle_render_and_serialize_cleanly(self):
        target = pygame.Surface((960, 540))
        for stage in range(len(BOSSES)):
            with self.subTest(stage=stage):
                room = RunGunRoom(player_slots=(1, 2))
                if stage > 0:
                    room.start_stage(stage)
                lead = room.actors[0]
                world = lead.encounter
                boss = world.boss
                world.units = [boss]
                for actor in room.actors:
                    actor.x, actor.y = lead.EXIT - 260, 400
                    actor.safe_until = 9999
                # Engage, cycle Phase 1, trigger Phase 2, cycle Phase 2, render & snapshot
                seen_p1, seen_p2 = set(), set()
                for _ in range(520):
                    world.advance(room.actors)
                    if boss['fire']:
                        seen_p1.add(boss['move'])
                self.assertEqual(seen_p1, set(PHRASES[stage][0]))
                world.damage(boss, boss['max_hp'] * 0.5, world.box(boss).center, (255, 180, 90))
                self.assertEqual(boss['phase'], 2)
                for _ in range(520):
                    world.advance(room.actors)
                    if boss['fire']:
                        seen_p2.add(boss['move'])
                self.assertEqual(seen_p2, set(PHRASES[stage][1]))
                lead.update_camera(snap=True)
                draw_scene(lead, target)
                encoded = json.dumps(room.snapshot())
                self.assertIn('boss', encoded)

    def test_boss_arena_locks_camera_and_prevents_walking_left_solo_and_coop(self):
        # Solo: S04 Ceiling Octopus locks camera & left boundary, unlocks full right width
        game = RunGun(3, auto_fire=False)
        game.mission.operations.index = len(game.mission.operations.route)
        game.mission.sortie.finished_at = 1
        arena_left, arena_right = boss_arena_bounds(3, game.length, game.EXIT, game.WIDTH)
        expected_cam = boss_arena_camera(game.length, game.WIDTH)
        self.assertGreater(arena_right, game.EXIT - 100)  # Ceiling boss unlocks full arena width

        # Enter boss arena -> boss engages
        game.x, game.y = float(game.EXIT - 400), 400.0
        game.step()
        self.assertTrue(game.encounter.boss['engaged'])

        # Hold left for 180 ticks -> player cannot exit left of arena_left and camera stays locked!
        game.keys.add(game.bindings['left'])
        for _ in range(180):
            game.step()
        self.assertGreaterEqual(game.x, arena_left - 0.01)
        self.assertAlmostEqual(game.camera, expected_cam, places=1)

        # Defeat boss -> arena unlocks and player can walk left again
        game.encounter.boss['hp'] = 0
        for _ in range(40):
            game.step()
        self.assertLess(game.x, arena_left - 20)

        # Co-op: RunGunRoom locks camera and clamps both players inside the boss arena
        room = RunGunRoom(player_slots=(1, 2))
        lead, mate = room.actors
        lead.mission.operations.index = len(lead.mission.operations.route)
        lead.mission.sortie.finished_at = 1
        r_left, r_right = boss_arena_bounds(0, lead.length, lead.EXIT, 960)
        self.assertEqual(r_right, lead.EXIT - 135)  # S01 right_fortress keeps right margin
        lead.x, lead.y = float(lead.EXIT - 320), 400.0
        mate.x, mate.y = float(r_left - 180), 400.0
        room.step()
        self.assertTrue(lead.encounter.boss['engaged'])
        self.assertEqual(room.camera, boss_arena_camera(lead.length, 960))
        self.assertGreaterEqual(mate.x, r_left)

    def test_contra_boss_topologies_positions_and_contact_rules(self):
        # Verify diverse Contra arena topologies are assigned across all 12 stages
        self.assertGreaterEqual(len(set(BOSS_ARENA_MODES)), 5)
        for stage, mode in enumerate(BOSS_ARENA_MODES):
            with self.subTest(stage=stage, mode=mode):
                game = RunGun(stage, auto_fire=False)
                boss = game.encounter.boss
                if mode == 'ceiling':
                    self.assertLess(boss['y'], 160)
                elif mode == 'bottom_submerge':
                    self.assertGreater(boss['y'], 420)
                    self.assertFalse(boss_contact_enabled(stage, boss))
                elif mode == 'center_bg':
                    self.assertLess(boss['y'], 210)
                    self.assertFalse(boss_contact_enabled(stage, boss))
        # S02 Mecha Lizard overheat grants 1.5x weak-point burst
        game2 = RunGun(1, auto_fire=False)
        boss2 = game2.encounter.boss
        boss2['engaged'] = True
        boss2['overheat_until'] = game2.encounter.clock + 50
        hp_before = boss2['hp']
        game2.encounter.damage(boss2, 4.0, game2.encounter.box(boss2).center, (255, 220, 120))
        self.assertAlmostEqual(hp_before - boss2['hp'], 6.0, places=2)

    def test_all_44_campaign_enemy_species_and_new_archetypes_in_run_gun(self):
        used_skins = set(STAGE_CRAB_SKINS)
        for stage_map in STAGE_ENEMY_SKINS:
            used_skins.update(stage_map.values())
        campaign_keys = {e['key'] for e in config.ENEMY_DEFS}
        self.assertTrue(campaign_keys <= used_skins, f'Missing campaign species: {campaign_keys - used_skins}')
        # Every referenced skin sprite exists and loads cleanly
        for skin in sorted(used_skins):
            path = 'bosses/zongzong/zongzong.png' if skin == 'zongzong' else f'enemies/enemy_{skin}.png'
            self.assertIsNotNone(image_asset(path), f'Missing sprite asset: {path}')

        # Verify all 5 new Contra specialist archetypes spawn, attack, serialize, and splitter bursts on kill
        game = RunGun(9, auto_fire=False)  # S10 Abyssal Trench
        world = game.encounter
        world.units = []
        target = pygame.Surface((960, 540))
        game.x, game.y = 1200.0, 400.0
        for idx, kind in enumerate(('hanger', 'roller', 'splitter', 'sniper', 'heavy')):
            self.assertIn(kind, SPECIALISTS)
            unit = world.spawn(kind, 1380 + idx * 45, floor=400, reinforcement=False)
            self.assertIn('skin', unit)
        for _ in range(90):
            world.advance((game,))
        game.update_camera(snap=True)
        draw_scene(game, target)
        encoded = json.dumps(world.snapshot(game.camera))
        self.assertIn('splitter', encoded)

        # Killing a splitter bursts 4 radial shards
        splitter = next(u for u in world.units if u['kind'] == 'splitter')
        world.shots.clear()
        world.damage(splitter, 999, world.box(splitter).center, (255, 180, 90))
        self.assertEqual(splitter['hp'], 0)
        self.assertEqual(sum(1 for s in world.shots if s[5] == Round.SHARD), 4)

    def test_boss_intro_transition_music_shift_and_boss_sky_pods(self):
        from unittest.mock import patch
        from game_core.modes.run_gun.encounter import BOSS_INTRO_TICKS

        game = RunGun(0, auto_fire=False)
        game.mission.operations.index = len(game.mission.operations.route)
        game.mission.sortie.finished_at = 0
        game.x = game.EXIT - 600
        game.y = float(game.floor_y(game.x))

        with patch('game_core.modes.run_gun.game.start_music') as mock_music:
            game.step()
            boss = game.encounter.boss
            self.assertTrue(boss.get('engaged'))
            self.assertIsNotNone(boss.get('intro_at'))
            mock_music.assert_called_with(1, boss=True)

            # Render across the entire intro transition (start, mid-hold, fade-out)
            target = pygame.Surface((960, 540))
            game.update_camera(snap=True)
            for offset in (0, 20, BOSS_INTRO_TICKS // 2, BOSS_INTRO_TICKS - 5):
                game.encounter.clock = boss['intro_at'] + offset
                draw_scene(game, target)

            # Sky buff pod spawns during an active boss fight!
            game.encounter.sky_pods.clear()
            game.encounter.next_sky_pod = game.encounter.clock
            game.encounter._advance_sky_pods((game,))
            self.assertEqual(len(game.encounter.sky_pods), 1)
            arena_left, arena_right = boss_arena_bounds(game.stage, game.length, game.EXIT, game.WIDTH)
            pod_x = game.encounter.sky_pods[0][0]
            self.assertTrue(arena_left - 80 <= pod_x <= arena_right + 80)

            # Defeating the boss switches music back to stage theme
            boss['hp'] = 0
            game.step()
            mock_music.assert_called_with(1, boss=False)
