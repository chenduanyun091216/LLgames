"""Industrial verification for the 22 animated stage enemies, Stage 10 Contra traps, and Stage 11 fantasy props."""
from pathlib import Path
import unittest
from unittest.mock import patch

import pygame
from PIL import Image

from game_core.asset_loader import ASSET_DIR
from game_core.modes.run_gun.art import _enemy_anim_frame, draw_enemies, draw_scene
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.specialists import SPECIALISTS
from game_core.modes.run_gun.stage import STAGE_SIGNATURE_MOBS, STAGES


class RunGunStageMobsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.font.get_init():
            pygame.font.init()
        if not pygame.display.get_surface():
            pygame.display.set_mode((1, 1), pygame.HIDDEN)

    def test_all_22_signature_enemies_have_6_frame_rgba_png_sheets(self):
        root = Path(ASSET_DIR)
        all_keys = [key for pair in STAGE_SIGNATURE_MOBS for key in pair]
        self.assertEqual(len(all_keys), 22)
        for key in all_keys:
            self.assertIn(key, SPECIALISTS)
            strip_path = root / 'modes' / 'run_gun' / 'enemies' / f'anim_enemy_{key}.png'
            base_path = root / 'modes' / 'run_gun' / 'enemies' / f'enemy_{key}.png'
            action_path = root / 'modes' / 'run_gun' / 'enemies' / f'enemy_{key}_action.png'
            self.assertTrue(strip_path.is_file(), f'Missing strip: {strip_path}')
            self.assertTrue(base_path.is_file(), f'Missing base: {base_path}')
            self.assertTrue(action_path.is_file(), f'Missing action: {action_path}')
            with Image.open(strip_path) as im:
                self.assertEqual(im.mode, 'RGBA')
                self.assertEqual(im.size, (3072, 512), f'{key} strip size mismatch: {im.size}')
                # Corners must be transparent (no solid background box)
                self.assertEqual(im.getpixel((0, 0))[3], 0, f'{key} top-left not transparent')
                # Every single frame 0..5 must contain non-empty artwork
                frames = []
                for f in range(6):
                    frame_crop = im.crop((f * im.height, 0, (f + 1) * im.height, im.height))
                    self.assertIsNotNone(frame_crop.getbbox(), f'{key} frame {f} is empty')
                    frames.append(frame_crop.tobytes())
                self.assertGreaterEqual(len(set(frames[:4])), 3, f'{key} movement frames repeat')
                self.assertNotEqual(frames[4], frames[5], f'{key} attack poses repeat')

    def test_every_stage_populates_its_two_signature_mobs_and_stage10_uses_contra_traps(self):
        for stage in range(len(STAGES)):
            game = RunGun(stage)
            kinds = {u['kind'] for u in game.encounter.units}
            expected = STAGE_SIGNATURE_MOBS[stage]
            if stage == 9:
                # Stage 10 (深渊升降站): no new mobs, uses rhythmic Contra mechanical traps
                self.assertEqual(expected, ())
                traps = game.terrain.mech_traps
                self.assertGreaterEqual(len(traps), 6)
                trap_kinds = {t.kind for t in traps}
                self.assertEqual(trap_kinds, {'shield_gate', 'claw_crane'})
            else:
                self.assertEqual(len(expected), 2)
                for mob in expected:
                    self.assertIn(mob, kinds, f'Stage {stage + 1} missing signature mob {mob}')

    def test_stage10_contra_shield_and_claw_rhythm_and_shootable_switch(self):
        game = RunGun(9)
        tr = game.encounter.terrain_runtime
        traps = game.terrain.mech_traps
        shield_idx = next(i for i, t in enumerate(traps) if t.kind == 'shield_gate')
        shield = traps[shield_idx]

        # Verify shield cycles between open (ext=0) and raised (ext=1)
        exts = [tr.mech_trap_state(shield_idx, t)[0] for t in range(0, shield.period, 6)]
        self.assertEqual(min(exts), 0.0)
        self.assertEqual(max(exts), 1.0)

        # Shooting the override switch jams the trap open
        hit = tr.hit_point(shield.switch_x, shield.switch_y, 1.0, game.encounter)
        self.assertTrue(hit)
        ext, active_hazard, jammed, _ = tr.mech_trap_state(shield_idx, game.encounter.clock)
        self.assertTrue(jammed)
        self.assertEqual(ext, 0.0)
        self.assertFalse(active_hazard)

    def test_stage11_fantasy_mushrooms_and_trees_present_and_grounded(self):
        game = RunGun(10)
        props = game.terrain.fantasy_props
        self.assertGreaterEqual(len(props), 12)
        arts = {p.art for p in props}
        self.assertEqual(arts, {'fantasy_glow_tree', 'fantasy_lantern_tree'})
        self.assertTrue(any(m.art == 'fantasy_shroom_cluster' and m.kind == 'bounce'
                            for m in game.terrain.mushrooms))
        trees = list(props)
        self.assertGreaterEqual(len(trees), 24)
        for tree in trees:
            self.assertGreaterEqual(tree.height, 245)
            self.assertTrue(any(0 < abs(tree.x - other.x) <= 125 for other in trees),
                            f'孤立的树：{tree.x}')
        for p in props:
            self.assertIsNone(game.terrain.pit_at(p.x))
            self.assertIsNone(game.terrain.water_at(p.x)[1])
            self.assertEqual(p.y, game.terrain.floor_y(p.x))

    def test_enemy_anim_frame_cycles_walk_windup_and_attack(self):
        unit = {'id': 1, 'fire': 0}
        idle_frames = [_enemy_anim_frame('polar_bear', unit, t * 8, False, False, 0) for t in range(4)]
        self.assertTrue(all(f is not None for f in idle_frames))
        unit['fire'] = 100
        windup = _enemy_anim_frame('polar_bear', unit, 80, False, False, 0)
        strike = _enemy_anim_frame('polar_bear', unit, 100, False, True, 0)
        self.assertIsNotNone(windup)
        self.assertIsNotNone(strike)
        self.assertIsNot(windup, strike)

    def test_signature_mobs_render_larger_and_keep_a_stable_frame(self):
        for stage, kind in ((4, 'polar_bear'), (0, 'cargo_drone')):
            game = RunGun(stage)
            unit = next(u for u in game.encounter.units if u['kind'] == kind)
            unit.update(x=350, fire=0, recoil=-20, arrives=0)
            game.encounter.units = [unit]
            game.encounter.shots = []
            game.crabs = []
            box = game.encounter.box(unit)
            with patch('game_core.modes.run_gun.art.sprite') as draw_sprite, \
                    patch('game_core.modes.run_gun.art.scenery_sprite'):
                draw_enemies(pygame.Surface((960, 540)), game, 0)
            _, image, _, bottom, width, _, _ = draw_sprite.call_args.args
            old_frame_width = min(box.w * 1.42, box.h * 1.38)
            self.assertGreater(width, old_frame_width * 1.25, kind)
            self.assertEqual(bottom, box.bottom)
            self.assertLess(image.get_height(), 512)
            frames = [_enemy_anim_frame(kind, unit, t * 8, False, False, 0) for t in range(4)]
            self.assertEqual(len({frame.get_size() for frame in frames}), 1)

    def test_all_12_stages_render_new_content_cleanly(self):
        screen = pygame.Surface((960, 540))
        for stage in range(len(STAGES)):
            game = RunGun(stage)
            if stage == 9 and game.terrain.mech_traps:
                game.x = float(game.terrain.mech_traps[0].x - 160)
                game.camera = max(0.0, game.x - 320.0)
            elif stage == 10 and game.terrain.fantasy_props:
                game.x = float(game.terrain.fantasy_props[0].x - 120)
                game.camera = max(0.0, game.x - 320.0)
            else:
                sigs = STAGE_SIGNATURE_MOBS[stage]
                mob = next((u for u in game.encounter.units if u['kind'] in sigs), None)
                if mob is not None:
                    game.x = max(120.0, float(mob['x'] - 180))
                    game.camera = max(0.0, game.x - 320.0)
            for _ in range(12):
                game.encounter.advance([game])
            draw_scene(game, screen)

    def test_signature_mobs_have_elite_durability_and_attack_poise(self):
        from game_core.modes.run_gun.specialists import SIGNATURE_SPECIALISTS

        all_keys = {key for pair in STAGE_SIGNATURE_MOBS for key in pair}
        self.assertEqual(SIGNATURE_SPECIALISTS, all_keys)
        for key in all_keys:
            spec = SPECIALISTS[key]
            self.assertGreaterEqual(spec.hp, 8, f'{key} base hp too weak: {spec.hp}')
            self.assertLessEqual(spec.cycle, 136, f'{key} attack cycle too slow: {spec.cycle}')

        # Verify a signature elite cannot be stunlock-delayed out of starting its attack by continuous fire.
        game = RunGun(4)  # Stage 5: polar_bear & ice_penguin
        bear = next(u for u in game.encounter.units if u['kind'] == 'polar_bear')
        self.assertGreaterEqual(bear['max_hp'], 20)
        bear['next'] = game.encounter.clock + 5
        before_next = bear['next']
        game.encounter.damage(bear, 1, (bear['x'] - 10, bear['y']), (255, 220, 120))
        self.assertEqual(bear['next'], before_next)

    def test_extra_life_granted_every_5000_score_solo_and_coop(self):
        from game_core.modes.run_gun.room import RunGunRoom
        from game_core.modes.run_gun.stage_mechanics import EXTRA_LIFE_SCORE

        self.assertEqual(EXTRA_LIFE_SCORE, 5000)

        # Solo mode: +1 life at 5000, +1 more at 10000, milestone & bonus life survive stage transition.
        game = RunGun(0)
        base_retries = game.retries
        game.score = 4999
        game.step()
        self.assertEqual(game.retries, base_retries)
        game.score = 5000
        game.step()
        self.assertEqual(game.retries, base_retries + 1)
        self.assertEqual(game.next_extra_life_score, 10000)
        self.assertGreater(game.extra_life_until, game.tick)
        game.stage_cleared()
        self.assertEqual(game.retries, base_retries + 1)
        self.assertEqual(game.next_extra_life_score, 10000)
        game.score = 10000
        game.step()
        self.assertEqual(game.retries, base_retries + 2)

        # Co-op room: individual actor score rolls into shared team score and awards +1 team life every 5000.
        room = RunGunRoom(player_slots=(1, 2))
        base_room_retries = room.retries
        room.actors[0].score += 3000
        room.actors[1].score += 2200
        room.step()
        self.assertEqual(room.score, 5200)
        self.assertEqual(room.retries, base_room_retries + 1)
        self.assertEqual(room.next_extra_life_score, 10000)
        self.assertEqual(room.actors[0].score, 0)
        self.assertEqual(room.actors[1].score, 0)

    def test_canister_detonation_emits_heavy_blast_sound_and_chains_nearby_barrels(self):
        from game_core import sounds

        self.assertGreater(len(sounds._SOUND_BUILDERS['evac_canister_blast']()), 12000)
        game = RunGun(0)
        world = game.encounter
        world.canisters = [[420, 400, 1], [520, 400, 1], [900, 400, 1]]
        world.damage_canister(world.canisters[0], 1)
        self.assertEqual(world.canisters[0][2], 0)
        self.assertEqual(world.canisters[1][2], 0, 'nearby barrel should chain-detonate')
        self.assertEqual(world.canisters[2][2], 1, 'distant barrel should remain intact')
        blast_events = [e for e in world.events if e[2] == 'evac_canister_blast']
        self.assertEqual(len(blast_events), 2)


if __name__ == '__main__':
    unittest.main()
