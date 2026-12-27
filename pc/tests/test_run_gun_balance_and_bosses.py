"""Verification tests for equal-tier 12-stage balance, Boss arena decks, mech auto-eject, and 12 redesigned Bosses."""
import json
import os
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.modes.run_gun.art import draw_scene
from game_core.modes.run_gun.boss_patterns import BOSSES, PHRASES
from game_core.modes.run_gun.encounter import HEALTH
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round
from game_core.modes.run_gun.room import RunGunRoom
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
                # Equal-tier fast-paced boss HP (110..130)
                boss_hp = BOSSES[stage][2]
                self.assertGreaterEqual(boss_hp, 110)
                self.assertLessEqual(boss_hp, 130)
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
