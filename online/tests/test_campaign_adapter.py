"""Setup-state regression tests, not an end-to-end human campaign playthrough."""
import json
import random
import unittest
from unittest.mock import patch
import pygame
from game_core import config
from game_core import game as core
from game_core.entities import BossProjectile, Bullet
from online.adapters.core_adapter import OnlineGame, SharedReturningAxe
from online.adapters.presentation import Presentation


class CampaignAdapterTests(unittest.TestCase):
    def boss_game(self, level, difficulty='medium', *, mode='campaign'):
        game = OnlineGame(difficulty, mode=mode, start_level=level)
        if mode == 'infinite':
            game._begin_infinite_run(level)
            game._trigger_infinite_boss()
        elif not game.boss:
            game._trigger_boss()
        game.boss.entered = True
        game.boss.y = 60
        game.boss.fight_start_time = -6000
        return game

    def stack(self, game, x, y):
        for p in game.all_players:
            p.x, p.y = x, y
            p.invincible_until = 0

    def test_all_twelve_shared_boss_classes_and_short_ai_runs(self):
        rng = random.getstate()
        try:
            random.seed(47)
            for level in range(1, len(config.LEVEL_CONFIGS) + 1):
                with self.subTest(level=level):
                    game = self.boss_game(level)
                    expected = config.BOSS_DEFS[config.LEVEL_CONFIGS[level-1]['boss_idx']]['key']
                    self.assertEqual(game.boss.bdef['key'], expected)
                    self.assertFalse(game.infinite_mode)
                    # Exercise AI continuously, independent of lethal signatures and revives.
                    game._suppress_damage = True
                    for _ in range(1200):
                        game.step()
                    self.assertEqual(game.tick, 1200)
                    self.assertEqual(game.phase, 'playing')
        finally:
            random.setstate(rng)

    def test_infinite_temple_orochi_locks_health_and_shares_its_bubbles(self):
        game = self.boss_game(10, mode='infinite')
        boss = game.boss
        boss.hit_by('sniper', boss.max_hp * 2)
        self.assertEqual((boss.hp, boss.skill), (boss.max_hp * .5, 'storm'))
        cap = config.INFINITE_PROGRESSION['orochi_head_health_cap'] * 1.5
        bubble_hp = cap * boss.STORM_HEAD_HP_RATIO
        self.assertEqual(boss.head_hp, [bubble_hp] * 8)

        view = Presentation(pygame.Surface(game.world_size))
        view.apply(game.snapshot(), 2)
        self.assertEqual(view.view.boss._head_health_base, cap)
        self.assertEqual(view.view.boss.head_hp, boss.head_hp)

        game.tick = boss.DEATH_DURATION * config.FPS // 1000
        boss._start_death(0)
        game.step()
        self.assertEqual((game.chapter, game.infinite_background_level), (11, 11))
        game.background_scroll_ticks = core.BACKGROUND_SCROLL_TICKS - 1
        game.step()
        self.assertEqual(game.boss.bdef['key'], 'boss_shieldfish')
        self.assertGreater(game.boss.max_hp, boss.max_hp)
        self.assertLess(game.boss.attack_interval, boss.attack_interval)
        self.assertTrue(all(player.alive for player in game.players))

    def test_explosive_shot_ends_tick_when_next_infinite_boss_starts_immediately(self):
        for weapon, explosive_flag in (('rifle', 'rifle_explosive'), ('sniper', 'sniper_missile')):
            with self.subTest(weapon=weapon):
                game = self.boss_game(5, mode='infinite')
                boss = game.boss
                boss.hp = 0.1
                game.enemy_freeze_until = 1000
                x, y = boss.hitboxes()[0].center
                lethal = Bullet(x, y, config.WEAPON_DEFS[weapon], weapon)
                lethal.speed = 0
                lethal.damage = 10
                lethal.source_player = game.player
                setattr(lethal, explosive_flag, True)
                lethal.split_count = 2
                stray = Bullet(0, -200, config.WEAPON_DEFS['pistol'], 'pistol')
                game.bullets.extend([lethal, stray])

                game.step()

                self.assertEqual(game.chapter, 6)
                self.assertEqual(game.state, core.GameState.BOSS_FIGHT)
                self.assertIsNot(game.boss, boss)
                self.assertEqual(game.bullets, [])
                game.step()
                self.assertEqual(game.tick, 2)

    def test_infinite_whale_shares_belly_opponent_health_and_deadline(self):
        game = self.boss_game(24, mode='infinite')
        whale = game.boss
        whale.hp = whale.max_hp * .75 + 1
        whale.on_minion_defeated(config.game_ticks(), 5)
        with patch('game_core.bosses.leviathan.random') as draw:
            draw.choice.return_value = 6
            for _ in range(96):
                game.step()
        game._suppress_damage = True
        for _ in range(156):
            game.step()
        view = Presentation(pygame.Surface(game.world_size))
        view.apply(game.snapshot(), 2)
        remote = view.view.finale_whale
        self.assertEqual((remote.phase, remote.deadline, remote.trial_hp), ('inside', whale.deadline, whale.trial_hp))
        self.assertEqual(view.view.boss.bdef['campaign_level'], 6)
        expected_hp = config.round_boss_hp(remote.max_hp / 4 * .69)
        self.assertEqual(view.view.boss.max_hp, expected_hp)
        self.assertIs(type(view.view.boss.max_hp), int)
        self.assertEqual(len(view.view.enemies), 1)
        self.assertEqual(view.view.enemies[0].edef['key'], game.enemies[0].edef['key'])
        self.assertEqual((game.chapter, game.score), (24, 0))

    def test_signatures_preserve_original_geometry_and_per_player_hits(self):
        for level in (1, 3, 4, 6):
            with self.subTest(level=level):
                game = self.boss_game(level)
                game.boss.laser_warning_start = game.boss.laser_active_until = 0
                self.assertTrue(game._try_boss_signature(0, opening=True))
                sig = game.boss.signature
                now = 300
                sig.move(game.boss, now, game.player)
                if level == 1:
                    x, y, _ = sig._claws(now)[0]
                elif level == 3:
                    x, y, _ = list(sig._tentacles(game.boss, now))[0][12]
                elif level == 4:
                    _, x, y = sig._tridents(now)[0]
                else:
                    x, y = game.boss.x, game.boss.y + game.boss.h * .80
                self.stack(game, x, y)
                game._update_boss_signature(now)
                p1, p2 = game.all_players
                self.assertLess(p1.hp, 5)
                self.assertEqual(p1.hp, p2.hp)
                if level == 6:
                    self.assertEqual((p1.hp, p2.hp), (2, 2))
                    self.assertTrue(p1.alive and p2.alive)

    def test_trident_knockback_controls_only_the_hit_teammate(self):
        game = self.boss_game(4)
        game.boss.fight_start_time = 0
        p1, p2 = game.all_players
        self.stack(game, config.battle_center_x(), 350)
        p2.x += 120
        self.assertTrue(game._try_boss_signature(0, opening=True))
        for _ in range(48):
            game.step()
            if p1.hp < 5:
                break
        self.assertEqual((p1.hp, p2.hp), (3, 5))

        game.set_input(1, 0, -1, False)
        game.set_input(2, 1, 0, False)
        y1, x2 = p1.y, p2.x
        game.step()
        frame = game.snapshot()
        first, second = frame['players']
        self.assertGreater(first['y'], y1)
        self.assertEqual(first['move_speed'], 0)
        self.assertGreater(second['x'], x2)
        self.assertGreater(second['move_speed'], 0)
        view = Presentation(pygame.Surface(game.world_size))
        view.apply(frame, 2)
        self.assertAlmostEqual(view.view.all_players[0].y, p1.y)
        for _ in range(15):
            game.step()
        y1 = p1.y
        game.step()
        self.assertLess(p1.y, y1)

    def test_crab_bubbles_release_two_summons_once_and_chase_living_player(self):
        game = self.boss_game(2)
        game._try_boss_signature(0, opening=True)
        game._update_boss_signature(900)
        self.assertEqual(len(game.enemies), 2)
        game._update_boss_signature(910)
        self.assertEqual(len(game.enemies), 2)
        a, b = game.enemies
        self.assertIs(a.chase_partner, b)
        game.all_players[0].alive = False
        self.assertIs(game._nearest_player(a.x, a.y), game.all_players[1])

    def test_infinite_crab_summon_cooldown_starts_when_last_summon_dies(self):
        game = self.boss_game(2, mode='infinite')
        self.assertTrue(game._try_boss_signature(0, opening=True))
        game._update_boss_signature(game.boss.signature.end_at)
        first, last = game.enemies
        self.assertEqual(game.boss.next_signature_time, 0)
        self.assertFalse(game._try_boss_signature(12000))

        with patch.object(config, 'game_ticks', return_value=12000):
            game._kill_enemy(first)
        self.assertEqual(game.boss.next_signature_time, 0)
        self.assertFalse(game._try_boss_signature(24000))

        with patch.object(config, 'game_ticks', return_value=24000):
            game._kill_enemy(last)
        due = 24000 + game._infinite_signature_repeat_ms()
        self.assertEqual(game.boss.next_signature_time, due)
        self.assertFalse(game._try_boss_signature(due - 1))
        self.assertTrue(game._try_boss_signature(due))

    def test_infinite_crab_summon_cooldown_waits_for_unpopped_second_bubble(self):
        game = self.boss_game(2, mode='infinite')
        self.assertTrue(game._try_boss_signature(0, opening=True))
        game._release_crab_bubble(0, 200)
        with patch.object(config, 'game_ticks', return_value=400):
            game._kill_enemy(game.enemies[0])
        self.assertEqual(game.boss.next_signature_time, 0)

        game._update_boss_signature(900)
        last, = game.enemies
        with patch.object(config, 'game_ticks', return_value=1000):
            game._kill_enemy(last)
        self.assertEqual(game.boss.next_signature_time, 1000 + game._infinite_signature_repeat_ms())

    def test_dragon_signature_emits_original_fireballs_once_per_tick(self):
        game = self.boss_game(5)
        game._try_boss_signature(0, opening=True)
        game._update_boss_signature(0)
        self.assertEqual(len(game.boss_projectiles), 1)
        self.assertIsInstance(game.boss_projectiles[0], core.DragonFireball)
        game._update_boss_signature(0)
        self.assertEqual(len(game.boss_projectiles), 1)
        game._update_boss_signature(400)
        self.assertEqual(len(game.boss_projectiles), 2)

    def test_abyss_restores_origin_and_delays_next_signature(self):
        for mode in ('campaign', 'infinite'):
            with self.subTest(mode=mode):
                game = self.boss_game(6, mode=mode)
                boss = game.boss
                boss.laser_warning_start = boss.laser_active_until = 0
                self.assertTrue(game._try_boss_signature(0, opening=True))
                sig = boss.signature
                origin = boss.x, boss.y
                game._update_boss_signature(100)
                game._update_boss_signature(sig.end_at)
                self.assertIsNone(boss.signature)
                self.assertEqual((boss.x, boss.y), origin)
                due = (8000 if mode == 'campaign'
                       else sig.end_at + game._infinite_signature_repeat_ms())
                self.assertEqual(boss.next_signature_time, due)
                self.assertFalse(game._try_boss_signature(due - 1))
                self.assertTrue(game._try_boss_signature(due))

    def test_all_boss_direct_projectiles_hit_actual_player_two(self):
        for level in range(1, len(config.LEVEL_CONFIGS) + 1):
            with self.subTest(level=level):
                game = self.boss_game(level)
                p1, p2 = game.all_players
                p1.alive = False
                shot = BossProjectile(p2.x, p2.y, 0, 0, damage=1)
                game._add_boss_projectiles([shot])
                game.step()
                self.assertEqual(p2.hp, 4)
                self.assertEqual(p1.hp, 5)

    def test_niu_and_zong_bomb_areas_damage_both_and_skip_dead(self):
        for level in (7, 8):
            game = self.boss_game(level)
            self.stack(game, 480, 600)
            shot = (core.ReturningAxe(game.boss, 1, 480, False) if level == 7 else
                    core.ZongBomb(480, 600, 0, 0, damage=2))
            shot.x, shot.y = 480, 600
            game._explode_enemy_bomb(shot, 100)
            self.assertEqual(game.all_players[0].hp, game.all_players[1].hp)
            self.assertLess(game.all_players[1].hp, 5)
            self.assertEqual(len(game.explosions), 1)
            if level == 7:
                self.assertEqual(game.all_players[1].niu_freeze_until, 400)
                self.assertEqual(game.all_players[0].niu_slow_until, 1600)
            game.all_players[0].alive = False
            game.all_players[1].invincible_until = 0
            old_hp = game.all_players[0].hp
            game._explode_enemy_bomb(shot, 200)
            self.assertEqual(game.all_players[0].hp, old_hp)

    def test_returning_axe_body_cooldown_is_per_victim_and_core_class_unchanged(self):
        game = self.boss_game(7)
        original = core.ReturningAxe(game.boss, 1, 480, True)
        game._add_boss_projectiles([original])
        axe = game.boss_projectiles[-1]
        self.assertIs(type(original), core.ReturningAxe)
        self.assertIsInstance(axe, SharedReturningAxe)
        for p in game.all_players:
            game._damage_target = p
            self.assertEqual(axe.last_player_hit, -9999)
            axe.last_player_hit = p.slot * 100
        for p in game.all_players:
            game._damage_target = p
            self.assertEqual(axe.last_player_hit, p.slot * 100)
        game._damage_target = None
        self.assertEqual(axe.last_player_hit, -9999)

    def test_niu_ground_slam_hits_both_once_per_strike(self):
        game = self.boss_game(7)
        game.boss.axe_slam_start = 0
        self.stack(game, game.boss.x, 600)
        game._update_special_boss_hazards(1100)
        self.assertEqual([p.hp for p in game.all_players], [4, 4])
        for p in game.all_players:
            p.invincible_until = 0
        game._update_special_boss_hazards(1200)
        self.assertEqual([p.hp for p in game.all_players], [4, 4])

    def test_niu_lightning_hits_both_on_original_tick_cadence(self):
        game = self.boss_game(7)
        boss = game.boss
        boss.lightning_xs = (480,)
        boss.lightning_until = 2000
        boss.lightning_warning_until = boss.lightning_next_tick = 100
        self.stack(game, 480, 600)
        game._update_special_boss_hazards(100)
        self.assertEqual([p.hp for p in game.all_players], [3, 3])
        self.assertEqual(boss.lightning_next_tick, 750)
        for p in game.all_players:
            p.invincible_until = 0
        game._update_special_boss_hazards(101)
        self.assertEqual([p.hp for p in game.all_players], [3, 3])

    def test_death_laser_hits_each_player_once_per_activation(self):
        for level in (5, 6):
            game = self.boss_game(level)
            game.boss.laser_active_until = 2000
            now = 100
            x = game.boss.death_laser_rects(now)[0].centerx
            self.stack(game, x, 600)
            game._damage_player_on_contacts(now)
            self.assertEqual([p.hp for p in game.all_players], [4, 4])
            for p in game.all_players:
                p.invincible_until = 0
            game._damage_player_on_contacts(now + 10)
            self.assertEqual([p.hp for p in game.all_players], [4, 4])

    def test_orochi_slam_split_and_laser_geometry_hits_both(self):
        for skill in ('slam', 'split', 'laser'):
            with self.subTest(skill=skill):
                game = self.boss_game(10)
                boss = game.boss
                boss._start_skill(skill, 0)
                now = boss.SLAM_IMPACT if skill == 'slam' else boss.LASER_WARNING if skill == 'laser' else 100
                if skill == 'slam':
                    x, y = boss._lane_x(boss._slam_pair(0)[0]), config.GAME_AREA_BOTTOM - 20
                elif skill == 'split':
                    x, y = boss.split_positions()[0]
                    y -= 40
                else:
                    x, _ = boss.laser_paths(now)[0][-1]
                    y = 600
                self.stack(game, x, y)
                self.assertTrue(boss.hazard_hits(game.player.rect(), now))
                game._update_special_boss_hazards(now)
                self.assertEqual([p.hp for p in game.all_players], [3, 3])
                for p in game.all_players:
                    p.invincible_until = 0
                game._update_special_boss_hazards(now)
                self.assertEqual([p.hp for p in game.all_players], [3, 3])

    def test_orochi_special_contact_exclusions(self):
        for skill in ('split', 'storm', 'laser'):
            game = self.boss_game(10)
            game.boss._start_skill(skill, 0)
            body = game.boss.hitboxes()[0]
            self.stack(game, body.centerx, body.centery)
            game._damage_player_on_contacts(0)
            self.assertEqual([p.hp for p in game.all_players], [5, 5])

    def test_original_niu_shield_and_zong_fusion_remain_authoritative(self):
        game = self.boss_game(7)
        boss = game.boss
        boss.hit_by('pistol', boss.max_hp * .4)
        self.assertGreater(boss.shield_until, 0)
        self.assertTrue(boss.shield_triggered)
        game = self.boss_game(8)
        boss = game.boss
        boss.fusion_mode = 'shield'
        before = boss.hp
        boss.hit_by('pistol', 100)
        self.assertEqual(boss.hp, before)
        boss.fusion_mode = 'rage'
        bodies = list(boss.body_hp)
        boss.hit_by('pistol', 10)
        self.assertTrue(all(a < b for a, b in zip(boss.body_hp, bodies)))

    def test_orochi_threshold_and_death_animation_precede_temple_clear(self):
        game = self.boss_game(10)
        boss = game.boss
        boss.hit_by('pistol', boss.max_hp)
        self.assertEqual(boss.skill, 'storm')
        self.assertEqual(boss.hp, boss.max_hp * .5)
        boss._start_death(0)
        game._settle_boss_if_killed()
        self.assertEqual(game.phase, 'playing')
        game.tick = (boss.DEATH_DURATION * 60 + 999) // 1000
        config.campaign_time_ms = round(game.tick * 1000 / 60)
        game._settle_boss_if_killed()
        self.assertEqual(game.snapshot()['stage'], 'transition')
        self.assertEqual(game.current_level, 10)

    def test_boss_clear_heals_each_survivor_but_never_revives(self):
        game = self.boss_game(1)
        p1, p2 = game.all_players
        p1.hp, p2.hp = 1, 2
        game._kill_boss()
        self.assertEqual((p1.hp, p2.hp), (3, 4))
        game = self.boss_game(1)
        p1, p2 = game.all_players
        p1.hp, p2.hp, p2.alive = 1, 0, False
        game._kill_boss()
        self.assertEqual((p1.hp, p2.hp), (3, 0))
        self.assertFalse(p2.alive)

    def test_salvage_chest_pays_once_and_late_join_sees_the_same_progress(self):
        for mode in ('campaign', 'infinite'):
            with self.subTest(mode=mode):
                game = OnlineGame(mode=mode)
                game.salvage_at = 1
                game.step()
                x, y = game.salvage['chest_pos']
                self.stack(game, x, y)
                game.step()
                self.assertEqual(game.salvage['holder_slot'], 1)
                started = game.salvage['hold_since']
                reward = game.salvage['gold']
                initial = game.gold

                game.add_player(3)
                view = Presentation(pygame.Surface(game.world_size))
                view.apply(json.loads(json.dumps(game.snapshot())), local_slot=3)
                self.assertEqual(view.view.salvage, json.loads(json.dumps(game.salvage)))
                self.assertEqual(view.view.salvage['hold_since'], started)
                for _ in range(73):
                    game.step()
                self.assertEqual(game.salvage['result'], 'chest')
                self.assertEqual([p.gold for p in game.players], [initial + reward] * 3)
                snapshot = game.snapshot()
                view.apply(snapshot, local_slot=3)
                self.assertEqual(view.view.salvage['reward_gold'], reward)
                del snapshot['world']['salvage']  # Older hosts omit the event.
                view.apply(snapshot, local_slot=3)
                self.assertIsNone(view.view.salvage)

    def test_salvage_rescue_heals_injured_survivors_once_or_awards_shared_gold(self):
        for full_health in (False, True):
            with self.subTest(full_health=full_health):
                game = OnlineGame(player_slots=(1, 2, 3, 4))
                game.salvage_at = 1
                game.step()
                self.stack(game, *game.salvage['rescue_pos'])
                first, second, boosted, dead = game.all_players
                if not full_health:
                    first.hp, second.hp = 1, 2
                boosted.hp = boosted.max_hp + 1
                dead.hp, dead.alive = 0, False
                before = [p.hp for p in game.all_players]
                initial = game.gold
                game.step()
                game.step()
                self.assertEqual(game.salvage['result'], 'rescue')
                self.assertEqual([p.hp for p in game.all_players], [
                    before[0] + int(not full_health), before[1] + int(not full_health), before[2], 0])
                self.assertEqual(game.gold - initial, 4 if full_health else 0)
                self.assertEqual([p for p, _ in game.water_heal_effects], [] if full_health else [first, second])

    def test_salvage_progress_is_cleared_when_holder_changes_at_the_same_slot(self):
        game = OnlineGame()
        game.salvage_at = 1
        game.step()
        game.players_by_slot[2].x, game.players_by_slot[2].y = game.salvage['chest_pos']
        game.step()
        self.assertEqual(game.salvage['holder_slot'], 2)
        game.remove_player(2)
        game.add_player(2)
        self.assertEqual((game.salvage['holder_slot'], game.salvage['hold_since']), (0, None))

    def test_pearl_relay_late_join_and_one_shared_fire_speed_reward(self):
        for mode in ('campaign', 'infinite'):
            with self.subTest(mode=mode):
                game = OnlineGame(mode=mode, start_level=2, player_slots=(1, 2, 4))
                if mode == 'infinite':
                    game._begin_infinite_run(2)
                game.salvage_at = 1
                game.step()
                event = game.salvage
                self.assertEqual(event['kind'], 'pearls')
                a, b, c = event['pearl_positions']
                first, second, departed = game.players
                gold = game.gold
                second.x, second.y = b
                game.step()
                self.assertEqual(event['collected'], 0)
                first.x, first.y = a
                game.step()
                self.assertEqual(event['collected'], 1)

                game.add_player(3)
                game.remove_player(4)
                view = Presentation(pygame.Surface(game.world_size))
                view.apply(json.loads(json.dumps(game.snapshot())), local_slot=3)
                self.assertEqual(view.view.salvage, json.loads(json.dumps(event)))
                game.step()  # P2 was already at the second pearl.
                self.assertEqual(event['collected'], 2)
                self.assertTrue(all(p.gift_speed_until == 0 for p in game.players))
                third = game.players_by_slot[3]
                third.x, third.y = c
                game.step()
                self.assertEqual((event['collected'], event['result']), (3, 'pearls'))
                deadline = config.game_ticks() + 10000
                game.step()
                self.assertEqual(game.gold, gold)
                self.assertEqual(departed.gift_speed_until, 0)
                self.assertTrue(all(p.gift_speed_until == deadline and not p.fire_speed_layers
                                    for p in game.players))
                view.apply(game.snapshot(), local_slot=3)
                self.assertTrue(all(p.gift_speed_until == deadline for p in view.view.players))

    def test_world_primary_context_does_not_override_water_or_wounded_healing(self):
        game = self.boss_game(1)
        p1, p2 = game.all_players
        p2.character = 'water'
        p1.hp, p2.hp = 1, 2
        with game._for_player(p1, focus=False):
            game._heal_player(1)
        self.assertEqual((p1.hp, p2.hp), (1, 3))
        p2.character = None
        p1.hp, p2.hp = 4, 1
        with game._for_player(p1, focus=False):
            game._heal_player(1)
        self.assertEqual((p1.hp, p2.hp), (4, 2))

    def test_orochi_sound_capture_restores_both_bindings_even_on_error(self):
        from game_core import entities
        from game_core.bosses import orochi
        game = self.boss_game(10)
        original = core.play_sound, orochi.play_sound, entities.play_sound
        with self.assertRaises(RuntimeError):
            with game._capture_sounds():
                orochi.play_sound('thunder')
                core.play_sound('hit')
                entities.play_sound('boss_hit')
                raise RuntimeError('test unwind')
        self.assertEqual((core.play_sound, orochi.play_sound, entities.play_sound), original)
        self.assertEqual([e['key'] for e in game.snapshot()['events'][-3:]], ['thunder', 'hit', 'boss_hit'])

    def test_crab_summon_original_contact_grace_applies_to_both(self):
        game = self.boss_game(2)
        game._try_boss_signature(0, opening=True)
        game._update_boss_signature(900)
        crab = game.enemies[0]
        self.stack(game, crab.x, crab.y + 10)
        game._damage_player_on_contacts(901)
        self.assertEqual([p.hp for p in game.all_players], [5, 5])
        game._damage_player_on_contacts(1350)
        self.assertEqual([p.hp for p in game.all_players], [4, 4])

    def test_special_projectile_types_hit_living_player_two(self):
        from game_core.bosses.special import NiuFanBullet, ZongFireball, ZongReflectBullet
        from game_core.bosses.orochi import OrochiFireball
        cases = (
            (5, lambda x, y: core.DragonFireball(x, y, 1)),
            (7, lambda x, y: NiuFanBullet(x, y, 0, True)),
            (7, lambda x, y: NiuFanBullet(x, y, 0, False)),
            (8, lambda x, y: core.CrescentWave(x, y)),
            (8, lambda x, y: ZongFireball(x, y, 0, 0, damage=1)),
            (8, lambda x, y: ZongReflectBullet(x, y)),
            (12, lambda x, y: OrochiFireball(x, y, (255, 58, 43), None)),
        )
        for level, factory in cases:
            game = self.boss_game(level)
            p1, p2 = game.all_players
            p1.alive = False
            shot = factory(p2.x, p2.y)
            game._add_boss_projectiles([shot])
            game.step()
            self.assertLess(p2.hp, 5, type(shot).__name__)
            self.assertEqual(p1.hp, 5)

    def test_persistent_axe_hits_both_bodies_on_successive_core_frames(self):
        game = self.boss_game(7)
        game.boss.fight_start_time = 0  # isolate the axe from randomized opening attacks
        game.last_spawn_time = 10**9
        shot = core.ReturningAxe(game.boss, 1, 480, True)
        game._add_boss_projectiles([shot])
        axe = game.boss_projectiles[-1]
        config.campaign_time_ms = 600
        axe.update()
        self.stack(game, axe.x, axe.y)
        game.tick = 35
        game.step()
        game.step()
        self.assertEqual([p.hp for p in game.all_players], [3, 3])
        self.assertEqual(set(axe._player_hits), {1, 2})

    def test_niu_shield_hit_sends_sparks_and_sound(self):
        game = self.boss_game(7)
        game.boss.shield_until = 2000
        config.campaign_time_ms = 1000
        with game._capture_sounds():
            game.boss.hit_by('pistol', 1, hit_rect=pygame.Rect(500, 100, 10, 10))
        snapshot = game.snapshot()
        world = snapshot['world']
        record = next(record for record in world['objects'] if record['type'] == 'NiuBoss')
        self.assertEqual(record['fields']['shield_hit_at'], 1000)
        self.assertGreater(record['fields']['shield_hit_offset'], 0)
        self.assertEqual(snapshot['events'][-1]['key'], 'niu_shield_hit')

    def test_zong_snow_only_slows_living_players(self):
        game = self.boss_game(8)
        p1, p2 = game.all_players
        p1.alive = False
        game.boss.snow_until = 2000
        game.step()
        self.assertEqual(p1.snow_slow_until, 0)
        self.assertGreaterEqual(p2.snow_slow_until, 2000)

    def test_transition_preserves_shared_resources_equipment_and_death(self):
        game = self.boss_game(1)
        p1, p2 = game.all_players
        p1.gold = 123
        p1.owned_weapons.append('rifle')
        p1.current_weapon = 'rifle'
        game.lives = 0
        p2.hp = 0
        p2.alive = False
        game._level_complete()
        game.set_input(1, 1, 0, True)
        x = p1.x
        for _ in range(120):
            game.step()
            if game.current_level == 2:
                break
        self.assertEqual(game.current_level, 2)
        self.assertEqual(game.gold, 123 + config.CAMPAIGN_REWARDS[0])
        self.assertEqual(game.lives, 0)
        self.assertEqual(p1.current_weapon, 'rifle')
        self.assertFalse(p2.alive)
        self.assertEqual(p1.x, x)
        self.assertIs(p1.owned_weapons, p2.owned_weapons)


if __name__ == '__main__':
    unittest.main()
