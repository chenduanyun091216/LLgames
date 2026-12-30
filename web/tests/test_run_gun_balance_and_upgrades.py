"""Verification tests for RunGun (横版撤离) balance curve, duplicate weapon upgrades, hit feel, boss medpacks & boss skills."""
import os
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

from unittest.mock import patch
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

        # Verify boss defeat sets pending micro-hitstop and never shakes the camera
        orochi_game.encounter.damage(orochi_game.encounter.boss, 9999.0,
                                     (orochi_game.encounter.boss['x'], orochi_game.encounter.boss['y']),
                                     (255, 200, 100))
        self.assertEqual(orochi_game.encounter.pending_hitstop, 2)
        orochi_game.sync_combat_feedback(orochi_game.encounter.events, audible=False)
        self.assertEqual(orochi_game.combat_feedback.camera_kick(), 0)
        self.assertEqual(orochi_game.combat_feedback.camera_kick_2d(), (0, 0))

    def test_no_involuntary_dry_ground_sliding_or_stuck_keys(self):
        # Stages 3/4/5/6 (idx 2..5) must not push or slide a stationary player on dry ground.
        for stage in (2, 3, 4, 5):
            game = RunGun(stage=stage, practice=True, auto_fire=False)
            game.safe_until = 999999
            start_x = game.x
            for _ in range(240):
                game.step()
            self.assertAlmostEqual(game.x, start_x, places=4, msg=f'Stage {stage + 1} drifted without input')

        # Stale key in self.keys with no physical press must be purged on desktop driver.
        game = RunGun(stage=0, practice=True, auto_fire=False, web_controls=False)
        game.keys.add(pygame.K_d)
        game.horizontal_key_order[pygame.K_d] = 1
        fake_pressed = {pygame.K_d: False}
        with patch('pygame.display.get_driver', return_value='windows'), \
                patch('pygame.key.get_focused', return_value=True), \
                patch('pygame.key.get_pressed', return_value=fake_pressed):
            game._sync_released_keys(set())
        self.assertNotIn(pygame.K_d, game.keys)
        self.assertNotIn(pygame.K_d, game.horizontal_key_order)

    def test_mech_eject_requires_holding_f_for_one_second(self):
        from game_core.modes.run_gun.controls import INTERACT
        from game_core.modes.run_gun.mech import EJECT_HOLD_TICKS, summon_mech

        game = RunGun(stage=0, practice=True, auto_fire=False)
        game.safe_until = 999999
        game.encounter.units.clear()
        game.crabs.clear()
        mech = summon_mech(game.encounter, game.x, game.facing)
        mech.state = 'standby'
        mech.x, mech.y = game.x, game.y
        mech.board(game, game.encounter)
        game.encounter.clock = mech.eject_lock_until + 1

        # Single tap / short hold (< 1s) must NOT eject the mech
        game.keys.add(INTERACT)
        for _ in range(15):
            game.step()
        self.assertIs(game.mech, mech)
        self.assertGreater(mech.eject_hold_ticks, 0)
        game.keys.discard(INTERACT)
        game.step()
        self.assertEqual(mech.eject_hold_ticks, 0)

        # Holding F continuously for 1.0s (60 ticks) ejects the mech
        game.keys.add(INTERACT)
        for _ in range(EJECT_HOLD_TICKS):
            game.step()
        game.keys.discard(INTERACT)
        self.assertIsNone(game.mech)
        self.assertEqual(mech.state, 'standby')

    def test_water_pool_right_bank_no_fall_damage_ticks_and_mech_immunity(self):
        from game_core.modes.run_gun.mech import summon_mech

        # 1. Normal hero enters water -> -1 HP immediately, then -1 HP every 2s (120 ticks),
        #    and walking out the right bank must NEVER fall through the floor.
        game = RunGun(stage=10, practice=True, auto_fire=False)
        game.encounter.units.clear()
        game.crabs.clear()
        game.mission.operations.index = len(game.mission.operations.route)
        pool = game.terrain.water_pools[0]
        game.x = float(pool.x0 - 18)
        game.y = float(game.terrain.floor_y(game.x))
        game.grounded = True
        hp_start = game.hp
        game.keys.add(game.bindings['right'])
        entered = False
        for _ in range(50):
            game.step()
            if game.in_water:
                entered = True
                break
        game.keys.discard(game.bindings['right'])
        self.assertTrue(entered)
        self.assertEqual(game.hp, hp_start - 1)
        # Stay in water for 125 ticks -> takes 1 more HP after 2s
        for _ in range(125):
            game.step()
        self.assertEqual(game.hp, hp_start - 2)
        # Now walk all the way out the right bank -> must NOT fall below ground
        game.keys.add(game.bindings['right'])
        for _ in range(120):
            game.step()
            self.assertLessEqual(game.y, 535.0, 'Player fell through the right edge of water pool!')
            if game.x > pool.x1 + 25:
                break
        game.keys.discard(game.bindings['right'])
        self.assertGreater(game.x, pool.x1 + 20)
        self.assertFalse(game.in_water)

        # 2. Mech enters water -> completely unaffected (0 armor loss, 0 HP loss)
        mech_game = RunGun(stage=10, practice=True, auto_fire=False)
        mech_game.encounter.units.clear()
        mech_game.crabs.clear()
        mech_game.mission.operations.index = len(mech_game.mission.operations.route)
        mech = summon_mech(mech_game.encounter, float(pool.x0 - 18), 1)
        mech.state = 'standby'
        mech.x, mech.y = float(pool.x0 - 18), float(mech_game.terrain.floor_y(pool.x0 - 18))
        mech_game.x, mech_game.y = mech.x, mech.y
        mech.board(mech_game, mech_game.encounter)
        mech_game.safe_until = 0
        armor_before, hp_before = mech.armor, mech_game.hp
        mech_game.keys.add(mech_game.bindings['right'])
        for _ in range(140):
            mech_game.step()
            self.assertLessEqual(mech_game.y, 535.0)
        mech_game.keys.discard(mech_game.bindings['right'])
        self.assertEqual(mech.armor, armor_before)
        self.assertEqual(mech_game.hp, hp_before)

    def test_lives_count_and_solo_vs_coop_death_rules_with_respawn_rifle(self):
        # 1. Difficulty lives (retries): easy=5, medium=4, hard=3
        self.assertEqual(difficulty_spec('easy').retries, 5)
        self.assertEqual(difficulty_spec('medium').retries, 4)
        self.assertEqual(difficulty_spec('hard').retries, 3)

        # 2. Solo death reverts to Fisher + Pistol, clears all weapon & character upgrades,
        #    rolls back slightly, and spawns a rifle nearby.
        solo = RunGun(stage=0, practice=True, auto_fire=False, difficulty='medium')
        solo.encounter.units.clear()
        solo.crabs.clear()
        solo.mission.operations.index = len(solo.mission.operations.route)
        solo.player.owned_weapons = ['pistol', 'rifle', 'shotgun']
        solo.player.current_weapon = 'shotgun'
        solo.player.weapon_upgrades = {'rifle': 2, 'shotgun': 3}
        solo.player.owned_characters = ['fire', 'ice']
        solo.player.character = 'fire'
        solo.player.character_upgrades = {'fire': 2, 'ice': 1}
        solo.x = 1200.0
        solo.y = float(solo.terrain.floor_y(solo.x))
        solo.hp = 1
        retries_before = solo.retries
        solo.take_hit((solo.x, solo.y - 20), solo.tick * 1000 // 60, fallen=False, cooperative=False)
        self.assertEqual(solo.retries, retries_before - 1)
        # Reverted to Fisher + Pistol, all upgrades lost
        self.assertEqual(solo.player.owned_weapons, ['pistol'])
        self.assertEqual(solo.player.current_weapon, 'pistol')
        self.assertEqual(solo.player.weapon_upgrades, {})
        self.assertEqual(solo.player.owned_characters, [])
        self.assertIsNone(solo.player.character)
        self.assertEqual(solo.player.character_upgrades, {})
        # Slight rollback (behind 1200, not reset all the way to x=85)
        self.assertLess(solo.x, 1150.0)
        self.assertGreater(solo.x, 700.0)
        # Nearby rifle pickup spawned
        rifles = [p for p in solo.encounter.pickups if p[2] == 'WEAPON:rifle']
        self.assertEqual(len(rifles), 1)
        self.assertLess(abs(rifles[0][0] - solo.x), 220.0)

        # 3. Co-op: everyone starts as Fisher (None) + Pistol
        room = RunGunRoom(player_slots=(1, 2, 3), difficulty='medium')
        self.assertEqual(room.retries, 4)
        for a in room.actors:
            self.assertIsNone(a.player.character)
            self.assertEqual(a.player.current_weapon, 'pistol')
            self.assertEqual(a.player.owned_weapons, ['pistol'])

        # 4. Co-op: individual down does NOT lose weapons/characters; full team wipe resets ALL to Fisher + Pistol + spawns rifle
        p1, p2, p3 = room.actors
        p1.encounter.units.clear()
        p1.crabs.clear()
        p1.player.owned_characters.extend(['fire', 'water'])
        p1.player.character = 'fire'
        p1.player.owned_weapons.append('shotgun')
        p1.player.current_weapon = 'shotgun'
        p2.player.character = 'water'
        p2.player.owned_weapons.append('sniper')
        p2.player.current_weapon = 'sniper'

        p1.hp = 1
        p1.take_hit((p1.x, p1.y - 20), p1.tick * 1000 // 60, fallen=False, cooperative=True)
        self.assertEqual(p1.state, 'down')
        self.assertEqual(p1.player.character, 'fire')
        self.assertEqual(p1.player.current_weapon, 'shotgun')

        # Down p2 & p3 -> full team wipe on next room.step()
        p2.state = 'down'
        p3.state = 'down'
        room.step()
        self.assertEqual(room.retries, 3)
        self.assertEqual(p1.player.owned_characters, [])
        for a in room.actors:
            self.assertEqual(a.state, 'playing')
            self.assertIsNone(a.player.character)
            self.assertEqual(a.player.current_weapon, 'pistol')
            self.assertEqual(a.player.owned_weapons, ['pistol'])
        self.assertTrue(any(p[2] == 'WEAPON:rifle' for p in p1.encounter.pickups))

        # 5. Single player inside RunGunRoom also reverts to Fisher + Pistol and loses upgrades
        solo_room = RunGunRoom(player_slots=(1,), difficulty='medium')
        sp = solo_room.actors[0]
        sp.encounter.units.clear()
        sp.crabs.clear()
        sp.player.owned_weapons = ['pistol', 'rifle', 'sniper']
        sp.player.current_weapon = 'sniper'
        sp.player.weapon_upgrades = {'rifle': 2, 'sniper': 1}
        sp.player.owned_characters = ['ice']
        sp.player.character = 'ice'
        sp.player.character_upgrades = {'ice': 2}
        sp.state = 'down'
        solo_room.step()
        self.assertEqual(sp.player.owned_weapons, ['pistol'])
        self.assertEqual(sp.player.current_weapon, 'pistol')
        self.assertEqual(sp.player.weapon_upgrades, {})
        self.assertEqual(sp.player.owned_characters, [])
        self.assertIsNone(sp.player.character)
        self.assertEqual(sp.player.character_upgrades, {})

    def test_weapon_and_character_upgrades_cap_at_three_and_apply_skill_effects(self):
        from game_core.modes.run_gun.skills import (
            MAX_UPGRADE_LEVEL, cast_skill, fire_shield_duration_ms, ice_freeze_ticks,
            radiation_upgrade_airstrike_chance, water_upgrade_heal_chance,
        )
        from game_core.modes.run_gun.supplies import CREW_SUPPLIES

        self.assertEqual(MAX_UPGRADE_LEVEL, 3)

        # 1. Weapon upgrades cap at level 3 (both stage pickups and dropped WEAPON: crates)
        game = RunGun(stage=0, practice=True, auto_fire=False)
        game.safe_until = 999999
        game.player.owned_weapons.append('rifle')
        game.player.weapon_upgrades['rifle'] = 2
        rifle_idx, (_, rx, rfloor) = next((i, p) for i, p in enumerate(game.mission.weapon_pickups) if p[0] == 'rifle')
        game.x, game.y, game.grounded = float(rx), float(rfloor), True
        game.mission.advance(game.encounter, (game,))
        self.assertEqual(game.player.weapon_upgrades['rifle'], 3)
        # Picking up another dropped rifle crate stays capped at 3
        game.encounter.pickups.append([game.x, game.y - 14.0, 'WEAPON:rifle', game.encounter.clock])
        game.encounter.collect_pickups((game,))
        self.assertEqual(game.player.weapon_upgrades['rifle'], 3)

        # 2. Rescuing an already-owned character upgrades them up to level 3
        from game_core.modes.run_gun.controls import INTERACT

        game2 = RunGun(stage=0, practice=True, auto_fire=False)
        game2.safe_until = 999999
        game2.player.owned_characters.append('water')
        site_x, site_floor = CREW_SUPPLIES[0].sites[0]  # stage 0 site 0 is 'water'
        self.assertEqual(game2.mission.crew_recruits[0], 'water')
        for expected_lv in (1, 2, 3, 3):
            game2.mission.crew_released[0] = None
            game2.x, game2.y, game2.grounded = float(site_x), float(site_floor), True
            game2.keys.add(INTERACT)
            game2.mission.advance(game2.encounter, (game2,))
            game2.keys.discard(INTERACT)
            self.assertEqual(game2.player.character_upgrades.get('water'), expected_lv)

        # 3. Ice upgrade: 1.5s default (90 ticks) -> +0.33s (+20 ticks)/lv -> Lv3 = 2.5s (150 ticks)
        self.assertEqual([ice_freeze_ticks(lv) for lv in range(4)], [90, 110, 130, 150])
        for lv, expected_ticks in enumerate((90, 110, 130, 150)):
            ig = RunGun(stage=0, practice=True, auto_fire=False)
            ig.encounter.units.clear()
            ig.player.character = 'ice'
            ig.player.character_upgrades['ice'] = lv
            enemy = ig.encounter.spawn('sentry', ig.x + 120, floor=ig.y, reinforcement=False)
            enemy['arrives'] = 0
            ig.global_skill_ready = 0
            cast_skill(ig, 'skill2')  # ice_freeze
            self.assertEqual(enemy['frozen_until'] - ig.encounter.clock, expected_ticks)

        # 4. Fire upgrade: 2.0s default (2000ms) -> +0.33s/lv -> Lv3 = 3.0s (3000ms)
        self.assertEqual([fire_shield_duration_ms(lv) for lv in range(4)], [2000, 2333, 2667, 3000])
        for lv, expected_ms in enumerate((2000, 2333, 2667, 3000)):
            fg = RunGun(stage=0, practice=True, auto_fire=False)
            fg.player.character = 'fire'
            fg.player.character_upgrades['fire'] = lv
            fg.global_skill_ready = 0
            now = fg.encounter.clock * 1000 // 60
            cast_skill(fg, 'skill1')  # fire_shield
            self.assertEqual(fg.player.fire_shield_until, now + expected_ms)

        # 5. Water upgrade: 10% per level (max 30%) on skill cast to heal all allies + self by +1 HP
        self.assertEqual([round(water_upgrade_heal_chance(lv), 2) for lv in range(4)], [0.0, 0.10, 0.20, 0.30])
        room = RunGunRoom(player_slots=(1, 2))
        w1, w2 = room.actors
        w1.player.character = 'water'
        w1.player.character_upgrades['water'] = 3
        w1.hp, w2.hp = 2, 2
        w1.global_skill_ready = 0
        with patch('game_core.modes.run_gun.skills.random.random', return_value=0.29):
            cast_skill(w1, 'skill2')  # water_boost triggers 30% party +1 HP!
        self.assertEqual((w1.hp, w2.hp), (3, 3))
        w1.cast_ready.clear()
        w1.global_skill_ready = 0
        with patch('game_core.modes.run_gun.skills.random.random', return_value=0.30):
            cast_skill(w1, 'skill2')  # miss at exact boundary 0.30
        self.assertEqual((w1.hp, w2.hp), (3, 3))

        # 6. Radiation upgrade: 15% per level (max 45%) on skill cast to summon bomber airstrike
        self.assertEqual([round(radiation_upgrade_airstrike_chance(lv), 2) for lv in range(4)], [0.0, 0.15, 0.30, 0.45])
        rg = RunGun(stage=0, practice=True, auto_fire=False)
        rg.player.character = 'radiation'
        rg.player.character_upgrades['radiation'] = 3
        rg.global_skill_ready = 0
        with patch('game_core.modes.run_gun.skills.random.random', return_value=0.44):
            cast_skill(rg, 'skill1')  # dart_shield triggers 45% bonus airstrike!
        self.assertEqual(len(rg.encounter.skill_airstrikes), 1)
        rg.cast_ready.clear()
        rg.global_skill_ready = 0
        with patch('game_core.modes.run_gun.skills.random.random', return_value=0.45):
            cast_skill(rg, 'skill2')  # miss at exact boundary 0.45
        self.assertEqual(len(rg.encounter.skill_airstrikes), 1)

    def test_multiplayer_style_a_self_marker_pulses_periodically(self):
        from game_core.modes.run_gun.art import SELF_MARKER_CYCLE, SELF_MARKER_SHOW, draw_scene

        target = pygame.Surface((960, 540))
        game = RunGun(stage=0, practice=True, auto_fire=False)
        game.view_party = True
        # Visible phase (tick=30) & hidden phase (tick=SELF_MARKER_SHOW + 10) both render cleanly
        game.tick = 30
        draw_scene(game, target)
        game.tick = SELF_MARKER_SHOW + 10
        draw_scene(game, target)
        game.tick = SELF_MARKER_CYCLE + 20
        draw_scene(game, target)


if __name__ == '__main__':
    unittest.main()
