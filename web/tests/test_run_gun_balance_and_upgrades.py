"""Verification tests for RunGun (横版撤离) balance curve, duplicate weapon upgrades, hit feel, boss medpacks & boss skills."""
import os
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.modes.run_gun.art import draw_scene
from game_core.modes.run_gun.boss_patterns import boss_arena_bounds, fire_boss, move_boss, prepare_boss
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.stage_mechanics import DIFFICULTY_ORDER, difficulty_spec


class RunGunBalanceAndUpgradesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((960, 540))
        config.SCR = pygame.Surface((960, 540), pygame.SRCALPHA)

    def test_smooth_stage_1_to_12_difficulty_curve_and_tier_ordering(self):
        # Medium composite difficulty pressure should rise smoothly ~3-5%/stage (~50% total by stage 12).
        med = difficulty_spec('medium')
        pressures = []
        for stage in range(12):
            hp_mult = 1.0 + stage * med.stage_hp_ramp
            fire_interval = max(0.78, 1.0 - stage * med.stage_fire_ramp)
            pressures.append(hp_mult / fire_interval)
        for stage in range(1, 12):
            step_pct = (pressures[stage] / pressures[stage - 1]) - 1.0
            self.assertGreaterEqual(step_pct, 0.030, f'Stage {stage + 1} ramp too flat: {step_pct:.4f}')
            self.assertLessEqual(step_pct, 0.050, f'Stage {stage + 1} ramp too steep: {step_pct:.4f}')
        total_ratio = pressures[-1] / pressures[0]
        self.assertGreaterEqual(total_ratio, 1.45)
        self.assertLessEqual(total_ratio, 1.58)

        # Verify easy < medium < hard across all 12 stages for boss HP and enemy HP.
        for stage in range(12):
            boss_hps = [RunGun(stage=stage, practice=True, difficulty=d).encounter.boss['max_hp']
                        for d in DIFFICULTY_ORDER]
            self.assertLess(boss_hps[0], boss_hps[1])
            self.assertLess(boss_hps[1], boss_hps[2])

    def test_duplicate_weapon_pickups_upgrade_rifle_shotgun_and_sniper(self):
        # 1. Rifle duplicate pickup -> +10% fire rate per upgrade
        game = RunGun(stage=0, practice=True, auto_fire=False)
        game.safe_until = 999999
        game.player.owned_weapons.append('rifle')
        game.player.current_weapon = 'rifle'
        rifle_idx, (_, rx, rfloor) = next((i, p) for i, p in enumerate(game.mission.weapon_pickups) if p[0] == 'rifle')
        game.x, game.y, game.grounded = float(rx), float(rfloor), True
        game.mission.advance(game.encounter, (game,))
        self.assertIsNotNone(game.mission.weapon_collected[rifle_idx])
        self.assertEqual(game.player.weapon_upgrades.get('rifle'), 1)
        # Base rifle fire_rate is 125ms; at 0.85 scale = 147.06ms; with +10% fire rate -> 133.69ms.
        base_rate = config.WEAPON_DEFS['rifle'].fire_rate / game.FIRE_RATE_SCALE
        upgraded_rate = base_rate / 1.10
        game.player.last_shot_time = 0
        self.assertTrue(game.player.can_shoot(int(upgraded_rate) + 2, interval_multiplier=1 / game.FIRE_RATE_SCALE))

        # 2. Shotgun duplicate pickup -> +10% attack power per upgrade
        game.player.owned_weapons.append('shotgun')
        game.player.current_weapon = 'shotgun'
        sg_idx, (_, sx, sfloor) = next((i, p) for i, p in enumerate(game.mission.weapon_pickups) if p[0] == 'shotgun')
        game.x, game.y, game.grounded = float(sx), float(sfloor), True
        game.mission.advance(game.encounter, (game,))
        self.assertIsNotNone(game.mission.weapon_collected[sg_idx])
        self.assertEqual(game.player.weapon_upgrades.get('shotgun'), 1)
        game.bullets.clear()
        game.player.last_shot_time = -5000
        game.keys = {pygame.K_j}
        game.step()
        sg_pellets = [b for b in game.bullets if b.weapon_name == 'shotgun']
        self.assertEqual(len(sg_pellets), len(game.SHOTGUN_SPREAD))
        expected_dmg = config.CAMPAIGN_BULLET_DAMAGE['shotgun'] * 1.10
        self.assertAlmostEqual(sg_pellets[0].damage, expected_dmg, places=4)

        # 3. Sniper duplicate pickup -> +1 mini-bomb spawned on sniper missile explosion
        game.player.owned_weapons.append('sniper')
        game.player.current_weapon = 'sniper'
        sn_idx, (_, nx, nfloor) = next((i, p) for i, p in enumerate(game.mission.weapon_pickups) if p[0] == 'sniper')
        game.x, game.y, game.grounded = float(nx), float(nfloor), True
        game.mission.advance(game.encounter, (game,))
        self.assertEqual(game.player.weapon_upgrades.get('sniper'), 1)
        # Upgrade sniper a second time -> should spawn 2 submissiles
        game.player.weapon_upgrades['sniper'] = 2
        game.bullets.clear()
        game.player.sniper_shots = config.SNIPER_MISSILE_INTERVAL - 1
        game.player.last_shot_time = -5000
        game.keys = {pygame.K_j}
        game.step()
        missiles = [b for b in game.bullets if getattr(b, 'sniper_missile', False)]
        self.assertEqual(len(missiles), 1)
        self.assertEqual(getattr(missiles[0], 'split_count', 0), 2)
        # Force detonation -> spawns 2 homing sniper_submissile children
        spawned = []
        game._detonate_sniper_missile(missiles[0], (game.x + 120, game.y - 30), game.tick * 1000 // 60, spawned)
        self.assertEqual(len(spawned), 2)
        self.assertTrue(all(getattr(c, 'sniper_submissile', False) for c in spawned))

        # 4. Death on medium clears weapon_upgrades; co-op snapshot carries weapon_upgrades
        room = RunGunRoom(player_slots=(1, 2))
        room.actors[0].player.weapon_upgrades['rifle'] = 2
        snap = room.snapshot()
        self.assertEqual(snap['players'][0]['weapon_upgrades'], {'rifle': 2})
        game.reset_life_weapons()
        self.assertEqual(game.player.weapon_upgrades, {})

    def test_boss_arena_spawns_random_health_packs_and_heals_player(self):
        game = RunGun(stage=0, practice=True, auto_fire=False)
        game.safe_until = 999999
        boss = game.encounter.boss
        boss['engaged'] = True
        game.x = float(game.EXIT - 420)
        game.y = 400.0
        game.hp = 3
        # Force next boss medpack timer to trigger immediately
        game.encounter.next_boss_med = game.encounter.clock + 1
        game.step()
        arena_left, arena_right = boss_arena_bounds(game.stage, game.length, game.EXIT, game.WIDTH)
        meds = [p for p in game.encounter.pickups if p[2] == 'MED']
        self.assertEqual(len(meds), 1)
        self.assertGreaterEqual(meds[0][0], arena_left)
        self.assertLessEqual(meds[0][0], arena_right)
        # Does not spawn a second medpack while one is already in the arena
        game.encounter.next_boss_med = game.encounter.clock + 1
        game.step()
        self.assertEqual(len([p for p in game.encounter.pickups if p[2] == 'MED']), 1)
        # Medpack descends smoothly and heals the player when collected
        start_y = meds[0][1]
        for _ in range(15):
            game.step()
        self.assertGreater(meds[0][1], start_y)
        game.x, game.y = meds[0][0], meds[0][1] + 24
        game.encounter.collect_pickups((game,))
        self.assertEqual(game.hp, 4)

    def test_hit_feel_explosions_and_boss_skill_enhancements(self):
        target = pygame.Surface((960, 540))
        # Exercise all 12 bosses across phase 1 & phase 2 with telegraphing and rendering
        for stage in range(12):
            game = RunGun(stage=stage, practice=True, auto_fire=False)
            game.safe_until = 999999
            boss = game.encounter.boss
            boss['engaged'] = True
            game.x = float(game.EXIT - 380)
            game.y = 400.0
            for phase in (1, 2):
                boss['phase'] = phase
                for atk in range(1, 5):
                    boss['attack'] = atk
                    prepare_boss(game.encounter, boss, game)
                    fire_boss(game.encounter, boss)
                    move_boss(game.encounter, boss)
            game.sync_combat_feedback(game.encounter.events, audible=False)
            draw_scene(game, target)

        # Verify S06 Niu interrupt grants stagger vulnerability (1.35x)
        niu_game = RunGun(stage=5, practice=True, auto_fire=False)
        niu = niu_game.encounter.boss
        niu['engaged'] = True
        niu['move'] = '铁牛暴走'
        niu['fire'] = niu_game.encounter.clock + 30
        niu_game.encounter.damage(niu, 7.0, (niu['x'], niu['y']), (255, 200, 100))
        self.assertEqual(niu['fire'], 0)
        self.assertGreater(niu.get('vulnerable_until', 0), niu_game.encounter.clock)

        # Verify S09 Orochi orb shatter clears nearby hostile shots
        orochi_game = RunGun(stage=8, practice=True, auto_fire=False)
        orochi_game.encounter.boss['engaged'] = True
        orb = [500.0, 260.0, 0.0, 0.0, 999, Round.ORB]
        nearby_shot = [540.0, 265.0, -3.0, 0.0, 999, Round.SHARD]
        far_shot = [900.0, 265.0, -3.0, 0.0, 999, Round.SHARD]
        orochi_game.encounter.shots = [orb, nearby_shot, far_shot]
        orochi_game.encounter.disarm(orb, (500.0, 260.0))
        self.assertNotIn(nearby_shot, orochi_game.encounter.shots)
        self.assertIn(far_shot, orochi_game.encounter.shots)

        # Verify boss defeat sets pending micro-hitstop
        orochi_game.encounter.damage(orochi_game.encounter.boss, 9999.0,
                                     (orochi_game.encounter.boss['x'], orochi_game.encounter.boss['y']),
                                     (255, 200, 100))
        self.assertEqual(orochi_game.encounter.pending_hitstop, 2)


if __name__ == '__main__':
    unittest.main()
