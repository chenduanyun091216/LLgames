"""Shared-core numerical parity at the same logical geometry, not browser QA."""
import json
import math
import random
import unittest
from unittest.mock import patch
import pygame
from game_core import config
from game_core.entities import Bullet, Enemy
from game_core.game import Game, GameState
from online.adapters.core_adapter import OnlineGame, fixed_world
from online.adapters.presentation import Presentation
from online.shared.world import WORLD_SIZES


class CampaignParityTests(unittest.TestCase):
    def test_seahorse_warning_shot_and_damage_reach_the_second_seat(self):
        from game_core.ocean_skills import OceanSkillShot

        room = OnlineGame(start_level=2)
        views = [Presentation(pygame.Surface(room.world_size), integrated=integrated)
                 for integrated in (False, True)]
        definition = next(item for item in config.ENEMY_DEFS if item['key'] == 'seahorse')
        enemy = Enemy(definition)
        enemy.x, enemy.y = room.players[1].x - 35, 150
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        room.enemies.append(enemy)
        room.tick, room.last_spawn_time = 8 * config.FPS, 8000
        room.step()
        self.assertGreater(enemy.special_attack_at, config.game_ticks())
        self.assertGreater(enemy.special_aim, 0)
        initial_aim = enemy.special_aim
        first, second = room.players
        warning = json.loads(json.dumps(room.snapshot()))
        for slot, view in enumerate(views, 1):
            view.apply(warning, slot)
            restored = view.view.enemies[0]
            self.assertEqual(restored.special_attack_at, enemy.special_attack_at)
            self.assertEqual(restored.special_aim, enemy.special_aim)
            view.draw()

        room.set_input(2, 1, 0, False)
        for _ in range(config.FPS):
            room.step()
            if room.enemy_projectiles:
                break
        room.set_input(2, 0, 0, False)
        shot, = room.enemy_projectiles
        self.assertIsInstance(shot, OceanSkillShot)
        self.assertEqual(shot.shape, 'arrow')
        self.assertGreater(abs(second.x - enemy.x), abs(first.x - enemy.x))
        self.assertGreater(shot.angle, initial_aim + 20)
        px, py = second.rect().center
        self.assertAlmostEqual(shot.angle, math.degrees(math.atan2(px - shot.prev_x, py - shot.prev_y)))
        frame = json.loads(json.dumps(room.snapshot()))
        expected = pygame.Surface(room.world_size, pygame.SRCALPHA)
        shot.draw(expected)
        self.assertGreater(expected.get_bounding_rect().width, 0)
        for slot, view in enumerate(views, 1):
            view.apply(frame, slot)
            restored, = view.view.enemy_projectiles
            self.assertEqual((restored.motion, restored.shape, restored.travel), (shot.motion, shot.shape, shot.travel))
            actual = pygame.Surface(room.world_size, pygame.SRCALPHA)
            restored.draw(actual)
            self.assertEqual(pygame.image.tobytes(actual, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))
            view.draw()

        first_hp, second_hp = first.hp, second.hp
        second.x, second.y = shot.x, shot.y
        room._update_enemy_projectiles(config.game_ticks(), [])
        self.assertEqual((first.hp, second.hp), (first_hp, second_hp - 1))
        self.assertFalse(room.enemy_projectiles)

    def test_lure_tracks_the_same_seat_until_that_player_leaves(self):
        room = OnlineGame(start_level=5)
        first, second = room.players
        enemy = Enemy(next(e for e in config.ENEMY_DEFS if e['key'] == 'anglerfish'))
        enemy.x, enemy.y, enemy.speed = 400, 120, 0
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        room.enemies.append(enemy)
        room.tick, room.last_spawn_time = 8 * config.FPS, 100000
        first.x, first.y, second.x, second.y = 400, 400, 650, 400
        room.step()
        self.assertIs(enemy.special_target, first)
        for _ in range(config.FPS):
            room.step()
            if room.enemy_projectiles:
                break
        shot, = room.enemy_projectiles
        launch_angle = shot.angle
        first.x += 120
        second.x, second.y = shot.x - 50, shot.y + 100
        room.step()
        self.assertGreater(shot.angle, launch_angle)
        self.assertTrue(shot.homing)

        view = Presentation(pygame.Surface(room.world_size), integrated=True)
        view.apply(json.loads(json.dumps(room.snapshot())), local_slot=2)
        self.assertTrue(view.view.enemy_projectiles[0].homing)
        view.draw()

        last_angle = shot.angle
        room.remove_player(1)
        room.step()
        self.assertFalse(shot.homing)
        self.assertEqual(shot.angle, last_angle)
        view.apply(json.loads(json.dumps(room.snapshot())), local_slot=2)
        self.assertFalse(view.view.enemy_projectiles[0].homing)

    def test_flounder_aims_past_a_teammate_behind_it_and_cancels_if_its_target_leaves(self):
        room = OnlineGame(start_level=4)
        first, second = room.players
        enemy = Enemy(next(e for e in config.ENEMY_DEFS if e['key'] == 'flounder'))
        enemy.x, enemy.y, enemy.speed = config.battle_center_x(), 200, 0
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        room.enemies.append(enemy)
        room.tick, room.last_spawn_time = 8 * config.FPS, 8000
        muzzle_y = enemy.y + enemy.h - 8
        first.x, first.y = enemy.x, muzzle_y - 90
        second.x, second.y = enemy.x + 140, muzzle_y + 170

        room.step()
        self.assertGreater(enemy.special_attack_at, config.game_ticks())
        self.assertGreater(enemy.special_aim, 0)
        first.y = second.y
        room.remove_player(second.slot)
        room.step()
        self.assertEqual(enemy.special_attack_at, 0)
        self.assertFalse(room.enemy_projectiles)

    def test_slime_projectile_round_trip_reaches_the_second_seat_at_range(self):
        from game_core.ocean_skills import OceanSkillShot

        room = OnlineGame(start_level=4)
        first, second = room.players
        view = Presentation(pygame.Surface(room.world_size), integrated=True)
        enemy = Enemy(next(e for e in config.ENEMY_DEFS if e['key'] == 'nudibranch'))
        enemy.x, enemy.y, enemy.speed = config.battle_center_x(), 180, 0
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        room.enemies.append(enemy)
        room.tick, room.last_spawn_time = 8 * config.FPS, 8000
        second.x, second.y = enemy.x + 110, enemy.y + 230
        first.x, first.y = enemy.x - 240, second.y
        initial = first.hp, second.hp
        room.step()
        self.assertGreater(enemy.special_attack_at, config.game_ticks())
        self.assertFalse(room.enemy_projectiles)
        for _ in range(2 * config.FPS):
            room.step()
            if room.enemy_projectiles:
                break
        shot, = room.enemy_projectiles
        self.assertIsInstance(shot, OceanSkillShot)
        self.assertEqual((first.hp, second.hp), initial)
        self.assertGreater(shot.angle, 0)
        frame = json.loads(json.dumps(room.snapshot()))
        view.apply(frame, 2)
        restored, = view.view.enemy_projectiles
        self.assertEqual((restored.shape, restored.travel, tuple(restored.tint)),
                         (shot.shape, shot.travel, shot.tint))
        expected = pygame.Surface(room.world_size, pygame.SRCALPHA)
        actual = expected.copy()
        shot.draw(expected)
        restored.draw(actual)
        self.assertTrue(expected.get_bounding_rect().width)
        self.assertEqual(pygame.image.tobytes(actual, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))
        view.draw()

        for _ in range(2 * config.FPS):
            room.step()
        self.assertEqual((first.hp, second.hp), (initial[0], initial[1] - 1))
        self.assertFalse(room.enemy_projectiles)

    def test_niu_slam_damages_only_players_hit_by_the_axe(self):
        game = OnlineGame('hard')
        game._start_level(7)
        game._trigger_boss()
        boss = game.boss
        boss.y = 60
        boss.axe_slam_start = 1000
        now = 2100
        slam = boss.axe_slam_rect(now)
        inside, outside = game.players
        inside.x, inside.y = slam.center
        outside.x, outside.y = slam.right + outside.rect().width // 2 + 2, slam.centery
        self.assertFalse(slam.colliderect(outside.rect()))
        for player in game.players:
            player.invincible_until = 0
        hp = [player.hp for player in game.players]
        game._update_special_boss_hazards(now)
        self.assertEqual([inside.hp, outside.hp], [hp[0] - 2, hp[1]])

    def test_all_levels_and_difficulties_share_spawn_and_boss_numbers(self):
        for orientation, size in WORLD_SIZES.items():
            for difficulty in ('easy', 'medium', 'hard'):
                for level in range(1, len(config.LEVEL_CONFIGS) + 1):
                    with self.subTest(orientation=orientation, difficulty=difficulty, level=level):
                        online = OnlineGame(difficulty, orientation=orientation)
                        online_geometry = (config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT,
                                           config.GAME_AREA_BOTTOM, config.MOBILE_LANDSCAPE_VIEW)
                        # Actual PC/Web entrypoint layout, NOT an online helper.
                        config.update_mobile_view(size)
                        self.assertEqual(online_geometry, (config.GAME_AREA_LEFT,
                            config.GAME_AREA_RIGHT, config.GAME_AREA_BOTTOM, config.MOBILE_LANDSCAPE_VIEW))
                        single = Game(desktop_controls=False)
                        single._start_game(difficulty)
                        self.assertEqual(single.player.rect().size, online.player.rect().size)
                        random.seed(842)
                        single._start_level(level, checkpoint=False)
                        random.seed(842)
                        online._start_level(level)
                        self.assertEqual(single.spawn_interval, online.spawn_interval)
                        self.assertEqual(single.level_enemy_defs, online.level_enemy_defs)
                        self.assertEqual(single.large_enemy_slots, online.large_enemy_slots)
                        self.assertEqual(single._campaign_value(config.CAMPAIGN_KILLS),
                                         online._campaign_value(config.CAMPAIGN_KILLS))
                        if not config.LEVEL_CONFIGS[level - 1].get('boss_on_start'):
                            for game in (single, online):
                                random.seed(334)
                                game._spawn_campaign_enemy()
                            self.assertEqual(online.enemies[-1].max_hp, single.enemies[-1].max_hp * 1.3)
                            for attr in ('w', 'h', 'speed', 'attack_interval', 'x', 'y'):
                                self.assertEqual(getattr(single.enemies[-1], attr),
                                                 getattr(online.enemies[-1], attr))
                        for game in (single, online):
                            random.seed(23)
                            if not game.boss:
                                game._trigger_boss()
                        self.assertIs(type(single.boss), type(online.boss))
                        expected_hp = config.round_boss_hp(single._campaign_boss_hp(level) * 1.3)
                        expected_def = {**single.boss.bdef, 'fixed_hp': expected_hp}
                        if single.finale_whale:
                            expected_def['health_mult'] = 1.3
                        self.assertEqual(online.boss.bdef, expected_def)
                        self.assertEqual((online.boss.hp, online.boss.max_hp), (expected_hp,) * 2)
                        for attr in ('speed', 'attack_interval', 'projectile_count', 'w', 'h', 'size_scale'):
                            self.assertEqual(getattr(single.boss, attr), getattr(online.boss, attr))
                        raw = json.dumps(online.snapshot(), allow_nan=False)
                        for slot in (1, 2):
                            view = Presentation(pygame.Surface(size))
                            view.apply(json.loads(raw), slot)
                            self.assertEqual(view.view.boss.bdef, json.loads(json.dumps(online.boss.bdef)))
                            self.assertEqual(view.view.boss.hp, online.boss.hp)
                            self.assertIs(type(view.view.boss.max_hp), int)
                            self.assertEqual(view.view.player.rect().size, single.player.rect().size)

    def test_enemy_and_boss_health_scales_with_starting_slots(self):
        self.addCleanup(random.setstate, random.getstate())
        for mode in ('campaign', 'infinite'):
            for slots, factor in (((1,), 1), ((1, 4), 1.3), ((1, 2, 4), 1.6), ((1, 2, 3, 4), 1.9)):
                with self.subTest(mode=mode, slots=slots):
                    room = OnlineGame('medium', mode=mode, player_slots=slots)
                    solo = Game()
                    if mode == 'infinite':
                        solo._begin_infinite_run()
                    else:
                        solo._start_game('medium')
                    if len(slots) > 1:
                        room.players_by_slot[slots[-1]].alive = False
                    for game in (solo, room):
                        random.seed(67)
                        game.spawn_enemy()
                        if mode == 'infinite':
                            game._trigger_infinite_boss()
                        else:
                            game._trigger_boss()
                    enemy = room.enemies[0]
                    expected = config.round_enemy_hp(solo.enemies[0].max_hp * factor)
                    self.assertEqual(enemy.edef['key'], solo.enemies[0].edef['key'])
                    self.assertEqual(enemy.max_hp, expected)
                    boss_hp = config.round_boss_hp(room._infinite_boss_hp() if mode == 'infinite' else room._campaign_boss_hp(room.current_level))
                    self.assertEqual((room.boss.hp, room.boss.max_hp), (boss_hp,) * 2)
                    enemy.y = enemy.ENTRY_END_Y
                    enemy.hit_by('pistol', expected - 1)
                    self.assertFalse(enemy.is_killed('pistol'))
                    enemy.hit_by('pistol', 1)
                    self.assertTrue(enemy.is_killed('pistol'))

    def test_endless_boss_health_rounds_after_party_scaling(self):
        for chapter, players, expected in ((12, 2, 1040), (13, 1, 900), (34, 1, 2000)):
            with self.subTest(chapter=chapter, players=players):
                game = OnlineGame('medium', mode='infinite', player_slots=tuple(range(1, players + 1)))
                game._begin_infinite_run(chapter)
                if not game.boss:
                    game._trigger_infinite_boss()
                self.assertEqual((game.boss.hp, game.boss.max_hp), (expected, expected))
                for slot in range(1, players + 1):
                    view = Presentation(pygame.Surface(game.world_size))
                    view.apply(game.snapshot(), slot)
                    self.assertEqual(view.view.boss.max_hp, expected)
                    self.assertIs(type(view.view.boss.max_hp), int)

    def test_hit_protection_matches_solo_in_every_mode_and_party_size(self):
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        cases = (('campaign', 'easy', 850), ('campaign', 'medium', 650),
                 ('campaign', 'hard', 550), ('infinite', 'hard', 650))
        for mode, difficulty, protection_ms in cases:
            for count in range(1, 5):
                with self.subTest(mode=mode, difficulty=difficulty, players=count):
                    room = OnlineGame(difficulty, mode=mode, player_slots=tuple(range(1, count + 1)))
                    solo = Game()
                    if mode == 'infinite':
                        solo._begin_infinite_run()
                    else:
                        solo._start_game(difficulty)
                    target = room.all_players[-1]
                    room._damage_target = target
                    initial_hp = solo.player_hp
                    self.assertEqual(target.hp, initial_hp)
                    for now, hits in ((1000, 1), (1000 + protection_ms - 1, 1),
                                      (1000 + protection_ms, 2)):
                        solo._damage_player(now, 1, '保护时间边界')
                        room._damage_player(now, 1, '保护时间边界')
                        self.assertEqual(solo.player_hp, initial_hp - hits)
                        self.assertEqual(target.hp, solo.player_hp)
                        self.assertEqual(target.invincible_until, solo.player_invincible_until)

    def test_final_stage_starts_boss_after_card_and_new_stages_have_waves(self):
        game = OnlineGame()
        self.assertEqual(len(config.LEVEL_CONFIGS), 12)
        for level, species in ((9, 6), (10, 6), (11, 12)):
            game._start_level(level)
            self.assertIsNone(game.boss)
            self.assertEqual(game.state, GameState.PLAYING)
            self.assertEqual(len(game.level_enemy_defs), species)
        game._start_level(12)
        self.assertIsNone(game.boss)
        for _ in range(179):
            game.step()
        self.assertIsNone(game.boss)
        game.step()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertEqual(game.boss.bdef['key'], 'boss_ancient_whale')
        self.assertEqual(game.snapshot()['total_levels'], 12)

    def test_clients_never_run_combat(self):
        for level in (9, 12):
            game = OnlineGame()
            game._start_level(level)
            game._trigger_boss()
            raw = json.dumps(game.snapshot())
            with patch.object(Game, 'update', side_effect=AssertionError('client physics')):
                for slot in (1, 2):
                    view = Presentation(pygame.Surface((960, 720)))
                    view.apply(json.loads(raw), slot)
                    view.draw()

    def test_factory_link_and_merged_boss_are_visible_to_both_clients(self):
        game = OnlineGame()
        game._start_level(9)
        for index in range(3):
            game._spawn_campaign_enemy()
            game.enemies[-1].x, game.enemies[-1].y = 300 + index * 140, 120
        with patch('game_core.game.random.random', return_value=.25):
            game._start_factory_link(1000)
        views = [Presentation(pygame.Surface((960, 720))) for _ in range(2)]
        linked_snapshot = json.loads(json.dumps(game.snapshot()))
        for slot, view in enumerate(views, 1):
            view.apply(linked_snapshot, slot)
            self.assertEqual([e.factory_link_until for e in view.view.enemies], [3000] * 3)
            view.draw()

        game._settle_factory_link(3000)
        mini, = game.enemies
        game.enemy_projectiles.extend(game._enemy_shots(mini, 4000))
        merged_snapshot = json.loads(json.dumps(game.snapshot()))
        for slot, view in enumerate(views, 1):
            view.apply(merged_snapshot, slot)
            restored, = view.view.enemies
            self.assertEqual(restored.factory_kind, 'mini_boss')
            self.assertEqual(restored.sprite_asset, 'bosses/boss_mecha_lizard.png')
            self.assertEqual(restored.max_hp, mini.max_hp)
            self.assertEqual([p.missile_pass for p in view.view.enemy_projectiles], [2] * 3)
            view.draw()

    def test_each_new_skill_matches_shared_attack_and_json_render(self):
        from game_core.bosses.abyss import AbyssProjectile
        for orientation, size in WORLD_SIZES.items():
            for difficulty in ('easy', 'medium', 'hard'):
                for level in (9, 12):
                    game = OnlineGame(difficulty, orientation=orientation)
                    game._start_level(level)
                    game._trigger_boss()
                    boss = game.boss
                    boss.entered, boss.y, boss.fight_start_time = True, 60, 0
                    config.update_mobile_view(size)
                    single = Game(desktop_controls=False)
                    single._start_game(difficulty)
                    single._start_level(level, checkpoint=False)
                    single._trigger_boss()
                    shared = single.boss
                    shared.entered, shared.x, shared.y = True, boss.x, boss.y
                    for skill_index, skill in enumerate(boss.SKILLS):
                        config.campaign_time_ms = 10000 + skill_index * 10000
                        boss._pending_attack_skill = shared._pending_attack_skill = skill
                        random.seed(57)
                        shots = boss.attack(config.game_ticks(), 480, 600)
                        random.seed(57)
                        expected = shared.attack(config.game_ticks(), 480, 600)
                        self.assertEqual(bool(shots), skill != 'whale_suction')
                        self.assertEqual(len(shots), len(expected))
                        for a, b in zip(shots, expected):
                            self.assertIs(type(a), AbyssProjectile)
                            self.assertEqual(a.__dict__, b.__dict__)
                        game.boss_projectiles = shots
                        times = (0, 1300, 3600, 4200, 5100) if skill == 'emp_ring' else (0, 1300, 2300)
                        for elapsed in times:
                            config.campaign_time_ms = 10000 + skill_index * 10000 + elapsed
                            for shot in shots:
                                shot.update(480, 600)
                            raw = json.dumps(game.snapshot(), allow_nan=False)
                            self.assertNotIn('_hit_players', raw)
                            for slot in (1, 2):
                                view = Presentation(pygame.Surface(size))
                                view.apply(json.loads(raw), slot)
                                for source, restored in zip(shots, view.view.boss_projectiles):
                                    self.assertEqual(source.damage, restored.damage)
                                    self.assertEqual(source.skill, restored.skill)
                                    a = pygame.Surface((960, 720), pygame.SRCALPHA)
                                    b = a.copy()
                                    source.draw(a)
                                    restored.draw(b)
                                    self.assertEqual(pygame.image.tostring(a, 'RGBA'),
                                                     pygame.image.tostring(b, 'RGBA'))
                                view.draw()

    def test_forced_swallow_preserves_the_whole_team_even_without_lives(self):
        for size in (2, 4):
            game = OnlineGame('medium', start_level=12, player_slots=tuple(range(1, size + 1)))
            game._trigger_boss()
            game.lives = game.player.gold = 0
            whale = game.boss
            whale.hp = whale.max_hp * .76
            # Let the first summon enter from the top before a teammate shoots it.
            for _ in range(3 * config.FPS):
                game.step()
                if game.enemies and game.enemies[0].y >= Enemy.ENTRY_END_Y:
                    break
            enemy = game.enemies[0]
            self.assertGreaterEqual(enemy.y, Enemy.ENTRY_END_Y)
            bullet = Bullet(*enemy.rect().center, config.WEAPON_DEFS['sniper'], 'sniper')
            bullet.source_player = game.all_players[-1]
            bullet.speed = 0
            bullet.damage = enemy.max_hp * 2
            game.bullets.append(bullet)
            game.step()
            self.assertEqual((whale.phase, whale.hp), ('inhaling', whale.max_hp * .75))
            for p in game.players:
                p.current_weapon = 'rifle'
                p.skill_cooldowns['fire_wall'] = 6000 + p.slot
            members = [(p.slot, p.hp, p.current_weapon, p.skill_cooldowns.copy()) for p in game.players]
            for _ in range(96):
                game.step()
            self.assertEqual(whale.phase, 'inside')
            self.assertEqual([(p.slot, p.hp, p.current_weapon, p.skill_cooldowns) for p in game.players], members)
            self.assertFalse(game.continuing)
            self.assertEqual((game.lives, game.player.gold), (0, 0))
            packet = json.loads(json.dumps(game.snapshot(), allow_nan=False))
            for slot in (1, size):
                client = Presentation(pygame.Surface(game.world_size))
                client.apply(packet, slot)
                remote = client.view.finale_whale
                self.assertEqual((remote.phase, remote.deadline), ('inside', whale.deadline))
                self.assertEqual(client.view.boss.bdef, json.loads(json.dumps(game.boss.bdef)))
                client.draw()
            counter = whale.deadline - config.game_ticks()
            self.assertIsNone(game.action(1, 'shop_open'))
            for _ in range(12):
                game.step()
            self.assertEqual(whale.deadline - config.game_ticks(), counter)
            self.assertIsNone(game.action(1, 'shop_close'))

    def test_whale_trial_clock_only_stops_after_the_last_teammate_falls(self):
        game = OnlineGame('easy', start_level=12)
        game._trigger_boss()
        whale = game.boss
        whale.hp = whale.max_hp * .76
        whale.on_minion_defeated(config.game_ticks(), 3)
        for _ in range(95):
            game.step()
        self.assertEqual(whale.phase, 'inside')
        deadline = whale.deadline
        first, second = game.players
        with game._for_player(first):
            game._damage_player(config.game_ticks(), first.hp, '鲸腹')
        before = game.tick
        for _ in range(6):
            game.step()
        self.assertEqual(game.tick, before + 6)
        with game._for_player(second):
            game._damage_player(config.game_ticks(), second.hp, '鲸腹')
        before = game.tick
        for _ in range(game.continuing[first.slot] - 1):
            game.step()
        self.assertEqual(game.tick, before)
        self.assertEqual(game.pause_reason, 'revive')
        game.step()
        self.assertTrue(first.alive)
        self.assertFalse(second.alive)
        self.assertEqual((game.tick, whale.deadline, whale.phase), (before + 1, deadline, 'inside'))

    def test_new_projectile_damage_matches_single_and_hits_each_player_once(self):
        from game_core.bosses.abyss import AbyssProjectile, EFFECT_ASSETS, RAIL_EXTEND_MS, RINGS, LANES
        for difficulty in ('easy', 'medium', 'hard'):
            for skill in (*EFFECT_ASSETS, 'emp_ring'):
                with self.subTest(difficulty=difficulty, skill=skill):
                    game = OnlineGame(difficulty)
                    game._start_level(9)
                    game._trigger_boss()
                    game.boss.entered, game.boss.y = True, 60
                    game.boss.fight_start_time = 0
                    game.last_spawn_time = 10**9
                    game.tick = 60
                    config.campaign_time_ms = 1000
                    damage = game.boss.bdef['damage_cap']
                    shot = AbyssProjectile(skill, 480, 550, warning_ms=0,
                                           active_ms=10000, damage=damage)
                    if skill in LANES:
                        shot.height = 110
                    if skill == 'rune_geyser':
                        shot.spawn_time -= 370
                    for p in game.all_players:
                        p.x, p.y = 480, 575 if skill in RINGS else 550
                    if skill == 'plasma_rail':
                        shot.spawn_time -= RAIL_EXTEND_MS
                        game.boss.sync_weapon_mount(shot, config.game_ticks())
                        for p in game.all_players:
                            p.x, p.y = shot.x, shot.y + 75
                    if skill == 'emp_ring':
                        shot.spawn_time -= 400
                        for p in game.all_players:
                            p.x, p.y = shot.x, shot.y
                    game._add_boss_projectiles([shot])
                    initial = game.player.hp
                    game.step()
                    self.assertEqual(game.all_players[0].hp, initial - damage)
                    game.step()
                    if skill == 'rune_geyser':
                        first, second = game.all_players
                        self.assertLess(first.y, 550)
                        self.assertGreater(first.geyser_lift_until, config.game_ticks())
                        self.assertGreater(second.geyser_lift_until, config.game_ticks())
                    expected_second = initial - damage if shot.persistent else initial
                    self.assertEqual(game.all_players[1].hp, expected_second)
                    for p in game.all_players:
                        p.invincible_until = 0
                    game.step()
                    self.assertEqual([p.hp for p in game.all_players],
                                     [initial - damage, expected_second])
                    # The unmodified single-player damage function takes exactly
                    # the same damage and invincibility duration as the server.
                    single = Game(desktop_controls=False)
                    single._start_game(difficulty)
                    single._damage_player(1000, damage, 'fixture')
                    self.assertEqual(single.player_hp, initial - damage)
                    self.assertEqual(single.player_invincible_until - 1000,
                                     (850, 650, 550)[game._campaign_tier()])

    def test_precise_projectile_selection_excludes_dead_hit_and_invincible_teammate(self):
        from game_core.bosses.abyss import AbyssProjectile, RAIL_EXTEND_MS
        game = OnlineGame()
        config.campaign_time_ms = 1000
        p1, p2 = game.all_players
        p1.x = p2.x = 480
        p1.y = p2.y = 550
        shot = AbyssProjectile('plasma_rail', 480, 500, warning_ms=0)
        shot.height = 160
        config.campaign_time_ms = 1000 + RAIL_EXTEND_MS
        shot.update()
        p1.invincible_until = 2000
        self.assertIs(game._hit_by_projectile(shot), p2)
        shot._hit_players.add(p2)
        self.assertIs(game._hit_by_projectile(shot), p1)
        p1.alive = False
        self.assertIsNone(game._hit_by_projectile(shot))


if __name__ == '__main__':
    unittest.main()
