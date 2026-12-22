"""Factory/temple campaign integration shared by the PC and browser entrypoints."""
import math
import os
import random
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame
from game_core import config, sounds
from game_core.entities import Bullet, Enemy
from game_core.game import BACKGROUND_SCROLL_TICKS, Game, GameState
from game_core.bosses import whale_scene
from game_core.bosses.abyss import MechaLizardBoss, AncientWhaleBoss
from game_core.bosses.leviathan import LeviathanBoss
from game_core.bosses.orochi import OrochiBoss
from game_core.bosses.trench import ShieldfishBoss, TrenchBolt, draw_whale_cannon


class NewCampaignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def setUp(self):
        self.old_time = config.campaign_time_ms
        config.campaign_time_ms = 1000
        self.addCleanup(setattr, config, 'campaign_time_ms', self.old_time)
        self.geometry = {name: getattr(config, name) for name in
                         ('SCREEN_WIDTH', 'SCREEN_HEIGHT', 'GAME_AREA_LEFT', 'GAME_AREA_RIGHT',
                          'GAME_AREA_BOTTOM', 'MOBILE_LANDSCAPE_VIEW', 'SCR')}
        for name, value in self.geometry.items():
            self.addCleanup(setattr, config, name, value)
        config.SCREEN_WIDTH, config.SCREEN_HEIGHT = 960, 720
        config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT, config.GAME_AREA_BOTTOM = 0, 960, 660
        config.MOBILE_LANDSCAPE_VIEW = False
        config.SCR = pygame.Surface((960, 720))

    def game(self, desktop=False, difficulty='medium'):
        game = Game(desktop_controls=desktop)
        game._start_game(difficulty)
        game.mobile_controls.auto_fire = False
        return game

    def trigger_whale_trial(self, whale):
        whale.hp = whale.max_hp * whale.THRESHOLDS[whale.gate] + 1
        whale.on_minion_defeated(config.game_ticks(), 3)

    def test_salvage_chest_requires_an_uninterrupted_hold_and_pays_once(self):
        game = self.game()
        config.campaign_time_ms += 7999
        game.update()
        self.assertIsNone(game.salvage)
        config.campaign_time_ms += 1
        game.update()
        chest = game.salvage['chest_pos']
        initial_gold = game.player.gold
        game.player.x, game.player.y = chest
        game.update()
        config.campaign_time_ms += 1000
        game.player.x = config.battle_center_x()
        game.update()
        self.assertIsNone(game.salvage['hold_since'])
        game.player.x, game.player.y = chest
        game.update()
        config.campaign_time_ms += 999
        game.update()
        self.assertEqual(game.player.gold, initial_gold)
        config.campaign_time_ms += 1
        game.update()
        self.assertEqual(game.salvage['result'], 'chest')
        game.player.x, game.player.y = game.salvage['rescue_pos']
        game.update()
        self.assertEqual(game.player.gold, initial_gold + 8)

    def test_salvage_rescue_requires_one_second_and_heals_player_and_submarine(self):
        from game_core.submarine import Submarine

        game = self.game()
        game.player_hp = 2
        game.submarine = Submarine()
        game.submarine.pilot = game.player
        game.submarine.expires_at = config.campaign_time_ms + 60000
        game.submarine.next_torpedo = game.submarine.next_sonar = game.submarine.expires_at
        game.submarine.hits_left = 1
        config.campaign_time_ms += 8000
        game.update()
        rescue = game.salvage['rescue_pos']
        initial_gold = game.player.gold
        game.player.x, game.player.y = rescue
        game.update()
        config.campaign_time_ms += 999
        game.update()
        self.assertEqual((game.salvage['result'], game.player_hp, game.submarine.hits_left), ('', 2, 1))
        config.campaign_time_ms += 1
        game.update()
        self.assertEqual(game.salvage['result'], 'rescue')
        self.assertEqual(game.player_hp, 4)
        self.assertEqual(game.submarine.hits_left, 2)
        self.assertEqual(game.player.gold, initial_gold)

    def test_salvage_rescue_repairs_submarine_even_when_player_hp_is_full(self):
        from game_core.submarine import Submarine

        game = self.game()
        game.submarine = Submarine()
        game.submarine.pilot = game.player
        game.submarine.expires_at = config.campaign_time_ms + 60000
        game.submarine.next_torpedo = game.submarine.next_sonar = game.submarine.expires_at
        game.submarine.hits_left = 2
        config.campaign_time_ms += 8000
        game.update()
        initial_gold = game.player.gold
        game.player.x, game.player.y = game.salvage['rescue_pos']
        game.update()
        config.campaign_time_ms += 1000
        game.update()
        self.assertEqual(game.salvage['result'], 'rescue')
        self.assertEqual(game.submarine.hits_left, 3)
        self.assertEqual(game.player.gold, initial_gold)

    def test_salvage_rescue_extends_full_health_submarine_by_twenty_seconds(self):
        from game_core.submarine import HULL_HITS, Submarine

        game = self.game()
        game.submarine = Submarine()
        game.submarine.pilot = game.player
        expires_at = config.campaign_time_ms + 60000
        game.submarine.expires_at = expires_at
        game.submarine.next_torpedo = game.submarine.next_sonar = expires_at
        game.submarine.hits_left = HULL_HITS
        config.campaign_time_ms += 8000
        game.update()
        initial_gold = game.player.gold
        game.player.x, game.player.y = game.salvage['rescue_pos']
        game.update()
        config.campaign_time_ms += 1000
        game.update()
        self.assertEqual(game.salvage['result'], 'rescue')
        self.assertEqual(game.salvage['sub_healed'], 0)
        self.assertEqual(game.salvage['sub_extended'], 20)
        self.assertEqual(game.submarine.hits_left, HULL_HITS)
        self.assertEqual(game.submarine.expires_at, expires_at + 20000)
        self.assertEqual(game.player.gold, initial_gold)

    def test_infinite_pearl_route_only_advances_in_order_and_can_expire(self):
        game = self.game()
        game._begin_infinite_run(2)
        config.campaign_time_ms += 8000
        game.update()
        points = game.salvage['pearl_positions']
        game.player.x, game.player.y = points[2]
        game.update()
        self.assertEqual(game.salvage['collected'], 0)
        for i, point in enumerate(points[:2], 1):
            game.player.x, game.player.y = point
            game.update()
            self.assertEqual(game.salvage['collected'], i)
        game.player.x, game.player.y = points[2]
        config.campaign_time_ms += 12000
        game.update()
        self.assertIsNone(game.salvage)
        self.assertFalse(game.player.gift_speed_until)
        self.assertEqual(game.state, GameState.PLAYING)

    def test_all_shared_balance_tables_have_twelve_entries(self):
        self.assertEqual(len(config.LEVEL_CONFIGS), 12)
        self.assertEqual(len(config.BOSS_DEFS), 12)
        for name in ('CAMPAIGN_KILLS', 'CAMPAIGN_SPAWN_MS', 'CAMPAIGN_ENEMY_CAP',
                     'CAMPAIGN_BOSS_HP', 'CAMPAIGN_BOSS_ATTACK_MS', 'CAMPAIGN_REINFORCEMENT_MS',
                     'CAMPAIGN_REINFORCEMENT_CAP', 'CAMPAIGN_LARGE_CHANCE', 'CAMPAIGN_SPEED',
                     'CAMPAIGN_REWARDS', 'INFINITE_BOSS_HP', 'INFINITE_BOSS_ATTACK_MS',
                     'INFINITE_REINFORCEMENT_MS', 'INFINITE_REINFORCEMENT_CAP'):
            self.assertEqual(len(getattr(config, name)), 12, name)
        for index, level in enumerate(config.LEVEL_CONFIGS):
            self.assertEqual(level['level'], index + 1)
            self.assertEqual(level['boss_idx'], {9: 11, 11: 9}.get(index, index))

    def test_eight_factory_temple_trench_whale_progression_and_final_victory(self):
        game = self.game()
        game._start_level(8)
        for stage, cls in ((8, None), (9, MechaLizardBoss), (10, OrochiBoss), (11, ShieldfishBoss), (12, LeviathanBoss)):
            self.assertEqual(game.current_level, stage)
            if stage < 12:
                self.assertIsNone(game.boss)
                self.assertTrue(game.level_enemy_defs)
                game._trigger_boss()
            else:
                self.assertIsNone(game.boss)
                config.campaign_time_ms = game.level_title_until
                game.update()
                self.assertEqual(game.state, GameState.BOSS_FIGHT)
                self.assertFalse(game.enemies)
                self.assertEqual(len(game.level_enemy_defs), 4)
            if cls:
                self.assertIsInstance(game.boss, cls)
            game._kill_boss()
            self.assertFalse(game.boss_projectiles)
            if stage < 12:
                self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
                config.campaign_time_ms = game.level_transition_end
                game.update()
            else:
                self.assertEqual(game.state, GameState.VICTORY)

    def test_whale_transition_loads_logical_backdrop_only_if_the_renderer_needs_it(self):
        game = Game(desktop_controls=True, scroll_campaign_backgrounds=True)
        game._start_game('medium', start_level=11)
        game._level_complete()
        config.campaign_time_ms = game.level_transition_end
        fallback = pygame.Surface(config.SCR.get_size())
        with patch.object(game, '_load_bg', return_value=fallback) as load:
            game.update()
            self.assertEqual(game.current_level, 12)
            game.draw(draw_background=False)
            load.assert_not_called()
            self.assertIs(game.bg, fallback)
            self.assertIs(game.bg, fallback)
            load.assert_called_once_with()
        config.campaign_time_ms = game.level_title_until
        with patch('game_core.entities.make_boss_surface') as sprite:
            game.update()
            game.boss.set_size_scale(.8)
        self.assertIsInstance(game.boss, LeviathanBoss)
        sprite.assert_not_called()

    def test_next_level_music_starts_on_the_transition_frame(self):
        sounds.stop_music()
        self.addCleanup(sounds.stop_music)
        first_boss_pcm = b'\x10\x00' * sounds.SAMPLE_RATE
        next_level_pcm = b'\x20\x00' * sounds.SAMPLE_RATE

        def track(level, boss, infinite, variant):
            yield
            return first_boss_pcm if (level, boss) == (1, True) else next_level_pcm

        with patch.object(sounds, '_music_pcm', side_effect=track):
            game = self.game()
            # Finish the finite test tracks regardless of how long the mixer takes.
            prep_budget = float('inf')
            sounds.advance_music(budget=prep_budget)
            game._trigger_boss()
            sounds.advance_music(budget=prep_budget)
            channel = pygame.mixer.Channel(0)
            self.assertEqual(channel.get_sound().get_raw()[:2], first_boss_pcm[:2])

            game._kill_boss()
            self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
            self.assertEqual(channel.get_sound().get_raw()[:2], first_boss_pcm[:2])
            config.campaign_time_ms = game.level_transition_end
            game.update()
            self.assertEqual(game.current_level, 2)
            self.assertIsNotNone(channel.get_sound())
            self.assertEqual(channel.get_sound().get_raw()[:2], next_level_pcm[:2])

            game._start_level(4)
            self.assertFalse(channel.get_busy())
            sounds.advance_music(budget=prep_budget)
            self.assertTrue(channel.get_busy())

    def test_factory_and_temple_waves_each_use_six_species(self):
        game = self.game()
        for level, expected in ((9, config.FACTORY_ENEMY_KEYS), (10, config.TEMPLE_ENEMY_KEYS)):
            self.assertEqual(len(expected), 6)
            game.state = GameState.PLAYING
            game._start_level(level)
            random.seed(410 + level)
            seen = set()
            for _ in range(60):
                game.spawn_enemy()
                enemy = game.enemies.pop()
                seen.add(enemy.edef['key'])
                self.assertEqual(enemy.max_hp, enemy.edef['campaign_hp'] + config.CAMPAIGN_ENEMY_HP_BONUS[level - 1][1])
            self.assertEqual(seen, set(expected))
        for old_level in config.LEVEL_CONFIGS[:8]:
            self.assertFalse(set(old_level['enemy_pool']) & set(config.FACTORY_ENEMY_KEYS + config.TEMPLE_ENEMY_KEYS))

    def test_campaign_wave_hp_rises_by_level_and_difficulty(self):
        for difficulty, expected in (('easy', (2, 2, 3, 3, 4, 4, 4, 5, 6, 7, 8, 8)),
                                     ('medium', (3, 3, 4, 4, 5, 5, 6, 7, 8, 9, 10, 10)),
                                     ('hard', (4, 4, 5, 6, 6, 7, 8, 9, 10, 11, 12, 12))):
            game = self.game(difficulty=difficulty)
            for level, hp in enumerate(expected, 1):
                with self.subTest(difficulty=difficulty, level=level):
                    game._start_level(level, checkpoint=False)
                    game.state = GameState.BOSS_FIGHT  # Skip scripted wave introductions.
                    if level == 11:
                        wave = [game.spawn_enemy() for _ in config.TRENCH_ENEMY_KEYS]
                        self.assertEqual(min(enemy.max_hp for enemy in wave), hp)
                        continue
                    key = {9: 'mecha_ray', 10: 'ancient_ray'}.get(level, 'jellyfish')
                    game.level_enemy_defs = [e for e in game.level_enemy_defs if e['key'] == key]
                    self.assertEqual(game.spawn_enemy().max_hp, hp)

    def test_enemy_haste_and_telegraphed_attacks(self):
        game = self.game()
        game._start_level(4)
        definitions = {e['key']: e for e in config.ENEMY_DEFS}
        enemy = Enemy(definitions['lobster'])
        enemy.haste_pending = True
        enemy.y, enemy.speed = config.GAME_AREA_BOTTOM / 3, 1
        y = enemy.y
        enemy.update()
        self.assertEqual(enemy.y - y, 2)
        config.campaign_time_ms = enemy.haste_until
        y = enemy.y
        enemy.update()
        self.assertEqual(enemy.y - y, 1)

        for key, offsets in (('octopus', (-14, 0, 14)), ('shark', (-22, 0, 22))):
            shots = game._enemy_shots(Enemy(definitions[key]), 1000)
            self.assertEqual(len(shots), 3)
            for shot, offset in zip(shots, offsets):
                self.assertAlmostEqual(shot.angle - shots[1].angle, offset)

        for key, count in (('puffer', 5), ('anglerfish', 1)):
            delay = config.CAMPAIGN_SPECIAL_ENEMY_ATTACKS[key]['warning_ms']
            game.enemy_volley_times.clear()
            enemy = Enemy(definitions[key])
            enemy.y, enemy.last_attack_time, enemy.attack_interval = 100, 0, 1000
            self.assertFalse(game._enemy_can_attack(enemy, 1000))
            aim = enemy.special_aim
            self.assertFalse(game._enemy_can_attack(enemy, 999 + delay))
            self.assertTrue(game._enemy_can_attack(enemy, 1000 + delay))
            shots = game._enemy_shots(enemy, 1000 + delay)
            self.assertEqual(len(shots), count)
            self.assertEqual(shots[count // 2].angle, aim)
            self.assertEqual(enemy.special_attack_at, 0)

    def test_infinite_continue_resumes_the_same_belly_fight(self):
        game = self.game()
        game._begin_infinite_run(12)
        whale = game.boss
        self.trigger_whale_trial(whale)
        config.campaign_time_ms += 1550
        game.update()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertEqual((whale.phase, game.infinite_deaths), ('inside', 0))
        echo = game.boss
        game._player_defeated('鲸腹')
        self.assertEqual(game.state, GameState.INFINITE_CONTINUE)
        game._continue_infinite()
        self.assertEqual(game.state, GameState.INFINITE_REVIVING)
        with patch.object(pygame.time, 'get_ticks', return_value=game.infinite_countdown_end):
            game.update()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertIs(game.boss, echo)
        self.assertIs(game.finale_whale, whale)

    def test_boss_only_campaign_starts_can_afford_a_rifle(self):
        for desktop, level, difficulty in ((True, 6, 'easy'), (False, 12, 'hard')):
            with self.subTest(desktop=desktop, level=level):
                game = self.game(desktop, difficulty)
                self.assertEqual(game.player.gold, 0)
                game._start_game(difficulty, level)
                rifle_price = game._weapon_cost('rifle')
                self.assertEqual(game.player.gold, rifle_price)
                game._buy_or_equip_shop_item('weapon', 'rifle')
                self.assertEqual((game.player.current_weapon, game.player.gold), ('rifle', 0))
                game._retry_level()
                self.assertEqual((game.player.current_weapon, game.player.gold), ('pistol', rifle_price))

    def test_whale_loses_health_only_when_a_summoned_enemy_is_defeated(self):
        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        whale = game.boss
        start = whale.fight_start_time
        for offset in (0, 4200, 6600):
            config.campaign_time_ms = start + offset
            whale.update()
            with self.subTest(offset=offset):
                rect = whale.rect()
                self.assertEqual(whale.hitboxes(), ())
                self.assertFalse(whale.collides(rect))
                whale.hit_by('rifle', whale.max_hp, hit_rect=rect)
                self.assertEqual(whale.hp, whale.max_hp)
        game._kill_enemy(game.spawn_enemy())
        config.campaign_time_ms = start + 30000
        game._spawn_whale_minions(config.game_ticks())
        escaped, defeated, boosted = game.enemies
        game._resolve_leak(escaped, config.game_ticks())
        self.assertEqual(whale.hp, whale.max_hp)
        game._kill_enemy(defeated)
        game._kill_enemy(defeated)
        self.assertEqual(whale.hp, whale.max_hp - defeated.max_hp * .85)
        game.damage_bonus_percent = 20
        before = whale.hp
        game._kill_enemy(boosted)
        self.assertAlmostEqual(before - whale.hp, boosted.max_hp * .85)

    def test_whale_minion_damage_and_first_trial_by_difficulty(self):
        cases = (('easy', 8, 8, 5), ('medium', 10, 8.5, 7),
                 ('hard', 12, 8.4, 9), ('infinite', 9, 11.25, 18))
        for difficulty, minion_hp, damage, required_kills in cases:
            with self.subTest(difficulty=difficulty):
                game = self.game()
                if difficulty == 'infinite':
                    game._begin_infinite_run(12)
                else:
                    game._start_game(difficulty, 12)
                    config.campaign_time_ms = game.level_title_until
                    game.update()
                whale = game.boss
                game.player_invincible_until = 10**9
                threshold = whale.max_hp * .75
                for kills in range(1, required_kills + 1):
                    if not game.enemies:
                        config.campaign_time_ms += max(2000, config.WHALE_MINIONS['spawn_ms'][whale.bdef['campaign_tier']])
                        game.update()
                    enemy = game.enemies[0]
                    self.assertEqual(enemy.max_hp, minion_hp)
                    enemy.y = Enemy.ENTRY_END_Y
                    enemy.hit_by('rifle', minion_hp)
                    self.assertTrue(enemy.is_killed('rifle'))
                    game._kill_enemy(enemy)
                    self.assertAlmostEqual(whale.hp, max(threshold, whale.max_hp - damage * kills))
                    self.assertEqual(whale.phase, 'inhaling' if kills == required_kills else 'outside')

    def test_whale_heads_alternate_fire_and_ice_from_one_mouth_per_side(self):
        for size in ((960, 720), (844, 390), (390, 844)):
            with self.subTest(size=size):
                config.update_mobile_view(size)
                game = self.game()
                game._start_level(12)
                game._trigger_boss()
                whale = game.finale_whale
                for phase, opening, interval in (('outside', 5200, 5600), ('inside', 3100, 4200)):
                    with self.subTest(phase=phase):
                        self.assertEqual(whale.phase, phase)
                        self.assertEqual(game.trench_cannon_at, whale.phase_at + opening)
                        game._update_trench_cannons(game.trench_cannon_at - 1)
                        self.assertFalse(game.enemy_projectiles)
                        for side, (element, skill) in enumerate((('fire', 'whale_ember'), ('ice', 'whale_frost'))):
                            self.assertEqual(game.trench_cannon_side, side)
                            canvas = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), pygame.SRCALPHA)
                            now = game.trench_cannon_at
                            idle = now - config.TRENCH_CANNON['warning'] - 1
                            draw_whale_cannon(canvas, idle, now, side, game.enemy_projectiles)
                            self.assertFalse(canvas.get_bounding_rect())
                            draw_whale_cannon(canvas, now - 100, now, side, game.enemy_projectiles)
                            warning = canvas.get_bounding_rect()
                            config.campaign_time_ms = now
                            game._update_trench_cannons(now)
                            self.assertEqual(game.trench_cannon_at, now + interval)
                            shots = game.enemy_projectiles[:]
                            game.enemy_projectiles.clear()
                            self.assertEqual(len(shots), 6)
                            self.assertTrue(all(isinstance(s, TrenchBolt) and (s.kind, s.skill) == (element, skill)
                                                for s in shots))
                            (x, y), = {(s.origin_x, s.origin_y) for s in shots}
                            self.assertEqual(x > config.SCREEN_WIDTH / 2, bool(side))
                            self.assertLess(y, config.SCREEN_HEIGHT * .34)
                            angles = [abs(shot.angle) for shot in shots]
                            self.assertTrue(all((shot.angle < 0) == bool(side) for shot in shots))
                            self.assertEqual(angles, sorted(set(angles)))
                            self.assertEqual(angles[-1] - angles[0], 35 if size[0] < size[1] else 50)
                            mouth = (round(x), round(y))
                            self.assertTrue(warning.collidepoint(mouth))
                            self.assertLessEqual(warning.width, 51)
                            canvas.fill((0, 0, 0, 0))
                            draw_whale_cannon(canvas, now, game.trench_cannon_at, game.trench_cannon_side, shots)
                            head = canvas.get_bounding_rect()
                            self.assertTrue(head.collidepoint(mouth))
                            self.assertGreater(head.width, warning.width)
                            self.assertTrue(head.left >= canvas.get_width() / 2 if side
                                            else head.right <= canvas.get_width() / 2)
                            canvas.fill((0, 0, 0, 0))
                            draw_whale_cannon(canvas, now + 500, game.trench_cannon_at, game.trench_cannon_side, shots)
                            self.assertFalse(canvas.get_bounding_rect())

                        if phase == 'outside':
                            self.trigger_whale_trial(whale)
                            game.update()
                            game._update_trench_cannons(game.trench_cannon_at)
                            self.assertFalse(game.enemy_projectiles)
                            config.campaign_time_ms = whale.phase_at + 1550
                            with patch('game_core.bosses.leviathan.random') as draw:
                                draw.choice.return_value = 1
                                game.update()

    def test_whale_reinforcements_fill_and_replenish_each_difficulty(self):
        for difficulty, interval, cap in (('easy', 2300, 5), ('medium', 2000, 7), ('hard', 1750, 9)):
            with self.subTest(difficulty=difficulty):
                game = self.game(difficulty=difficulty)
                game._start_level(12)
                game._trigger_boss()
                config.campaign_time_ms += 30000 - interval
                game.last_spawn_time = config.game_ticks()
                for batch in range(1, math.ceil(cap / 3) + 2):
                    config.campaign_time_ms += interval
                    game._spawn_whale_minions(config.game_ticks())
                    self.assertEqual(len(game.enemies), min(3 * batch, cap))
                    if batch == 1:
                        self.assertTrue(all(e.whale_summoned and e.y < 0 for e in game.enemies))
                game._kill_enemy(game.enemies[0])
                config.campaign_time_ms += interval
                game._spawn_whale_minions(config.game_ticks())
                self.assertEqual(len(game.enemies), cap)

    def test_whale_appears_after_the_centered_campaign_title(self):
        game = Game(desktop_controls=True)
        game._start_game('easy', 12)
        size = config.SCR.get_size()
        water = whale_scene.background('outside', size)
        self.assertIsNotNone(water)
        self.assertIs(game.scrolling_background(size), water)

        with patch.object(whale_scene, 'draw_motion', wraps=whale_scene.draw_motion) as swim:
            config.campaign_time_ms = game.level_title_until - 1
            game.update()
            self.assertIsNone(game.boss)
            labels = []
            with patch.object(game, '_draw_panel', wraps=game._draw_panel) as panel:
                game.draw(labels)
            self.assertEqual(pygame.Rect(*panel.call_args.args).center, config.SCR.get_rect().center)
            self.assertIn('第12关', {row[0] for row in labels})
            swim.assert_not_called()

            config.campaign_time_ms = game.level_title_until
            game.update()
            self.assertIsInstance(game.boss, LeviathanBoss)
            labels.clear()
            game.draw(labels)
            self.assertNotIn('第12关', {row[0] for row in labels})
            swim.assert_called_once()
            target, boss = swim.call_args.args
            arena = game.boss_arena_rect(config.SCR.get_rect())
            self.assertEqual(arena, config.SCR.get_rect())
            self.assertIs(boss, game.boss)
            self.assertIs(target, config.SCR)
            self.assertEqual(swim.call_args.kwargs, {'blank_layer': False})

    def test_whale_gradually_adds_minions_from_the_top_after_the_intro(self):
        game = self.game()
        game._start_level(12)
        config.campaign_time_ms = game.level_title_until
        game.update()
        start = config.game_ticks()
        steps = ((0, 0), (1999, 0), (2000, 1), (3999, 1), (4000, 2), (6000, 3),
                 (8000, 4), (10000, 5), (12000, 6), (13999, 6), (14000, 7), (16000, 7))
        for elapsed, count in steps:
            with self.subTest(elapsed=elapsed):
                previous = set(game.enemies)
                config.campaign_time_ms = start + elapsed
                game.update()
                self.assertEqual(len(game.enemies), count)
                for enemy in set(game.enemies) - previous:
                    self.assertTrue(enemy.whale_summoned)
                    self.assertLess(enemy.y, 0)

    def test_whale_summon_descends_at_reduced_speed_and_fires_its_warned_skill(self):
        from game_core.ocean_skills import OceanSkillShot

        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        game.level_enemy_defs = [e for e in game.level_enemy_defs if e['key'] == 'jellyfish']
        config.campaign_time_ms += 2000
        game.update()
        enemy = game.enemies[0]
        game.player.x, game.player.y = enemy.x, 316
        self.assertLess(enemy.y, 0)

        start = config.game_ticks()
        fastest_step = 0
        warned_y = None
        for frame in range(1, 181):
            previous_y = enemy.y
            config.campaign_time_ms = start + round(frame * 1000 / config.FPS)
            game.update()
            if previous_y >= Enemy.ENTRY_END_Y:
                fastest_step = max(fastest_step, enemy.y - previous_y)
            if enemy.special_attack_at:
                if warned_y is None:
                    warned_y = enemy.y
                self.assertEqual(enemy.y, warned_y)
            if any(isinstance(shot, OceanSkillShot) for shot in game.enemy_projectiles):
                break
        else:
            self.fail('the summoned jellyfish did not fire its skill')
        self.assertGreater(fastest_step, 1.2)
        self.assertLess(fastest_step, 1.52)
        self.assertIsNotNone(warned_y)
        self.assertLess(config.game_ticks() - start, 2600)

    def test_whale_trial_spawns_and_replenishes_regular_minions(self):
        game = self.game()
        game._start_level(12)
        config.campaign_time_ms = game.level_title_until
        game.update()
        whale = game.finale_whale
        config.campaign_time_ms += 14000
        game.update()
        self.assertEqual(len(game.enemies), 2)
        whale.hp = whale.max_hp * .75 + 1
        game._kill_enemy(game.enemies[0])
        self.assertTrue(whale.swallowing)
        self.assertEqual(len(game.enemies), 1)
        game.update()
        self.assertFalse(game.enemies)
        config.campaign_time_ms += 1550
        with patch('game_core.bosses.leviathan.random') as draw:
            draw.choice.return_value = 2
            game.update()
        echo = game.boss
        self.assertEqual((whale.phase, echo.bdef['key']), ('inside', 'boss_crab'))

        for age, count in ((3399, 0), (3400, 1), (6800, 2), (10200, 2)):
            config.campaign_time_ms = echo.fight_start_time + age
            game.update()
            self.assertEqual(len(game.enemies), count)
            self.assertTrue(all(not enemy.whale_summoned and enemy.chase_color is None for enemy in game.enemies))
        before = whale.hp, echo.hp
        game._kill_enemy(game.enemies[0])
        self.assertEqual((whale.hp, echo.hp), before)
        config.campaign_time_ms += 3400
        game.update()
        self.assertEqual(len(game.enemies), 2)
        self.assertTrue(game.boss_projectiles)

    def test_rifle_defeats_a_summon_and_triggers_a_nonlethal_swallow(self):
        for desktop, difficulty in ((True, 'easy'), (False, 'medium'), (True, 'hard')):
            with self.subTest(desktop=desktop, difficulty=difficulty):
                config.campaign_time_ms = 1000
                game = self.game(desktop, difficulty)
                game._start_level(12)
                game._trigger_boss()
                whale = game.boss
                whale.hp = whale.max_hp * .75 + 3
                game.player.current_weapon = 'rifle'
                game.mobile_controls.auto_fire = True
                for frame in range(410):
                    config.campaign_time_ms = 1000 + round(frame * 1000 / 60)
                    if game.enemies:
                        game.player.x = game.enemies[0].x
                    hp = game.player_hp
                    game.update()
                    if whale.swallowing:
                        self.assertEqual(game.player_hp, hp)
                        break
                self.assertTrue(whale.swallowing)
                self.assertEqual(game.kill_count, 1)
                self.assertEqual(whale.hp, whale.max_hp * .75)

    def test_temple_rift_reopens_with_a_second_eye_only_if_it_survives(self):
        for survives in (False, True):
            for size in ((480, 720), (960, 540)):
                with self.subTest(survives=survives, size=size):
                    config.update_mobile_view(size)
                    game = self.game()
                    game._start_level(10)
                    game._update_temple_enemies(1000)
                    game._update_temple_enemies(9500)
                    first, = game.enemies
                    self.assertEqual(first.max_hp, 18)
                    self.assertEqual((first.unscaled_base_w, first.unscaled_base_h), (378, 126))
                    if not survives:
                        game._kill_enemy(first)
                    for _ in range(5):
                        game._update_temple_enemies(first.temple_spawn_at)
                    eyes = [enemy for enemy in game.enemies if enemy.temple_kind == 'rift']
                    self.assertEqual(len(eyes), 2 if survives else 0)
                    if survives:
                        left, right = eyes
                        self.assertFalse(left.rect().colliderect(right.rect()))
                        for eye in eyes:
                            self.assertLessEqual(eye.rect().bottom, config.SCREEN_HEIGHT / 2)
                            self.assertEqual(eye.max_hp, 18)
                        game._kill_enemy(left)
                        game._update_temple_enemies(right.temple_spawn_at)
                        self.assertEqual([e for e in game.enemies if e.temple_kind == 'rift'], [right])

    def test_temple_rifts_wait_at_worm_cap_and_resume_when_slot_opens(self):
        game = self.game(difficulty='hard')
        game._start_level(10)
        game._update_temple_enemies(1000)
        game._update_temple_enemies(9500)
        left, = game.enemies
        for _ in range(7):
            game._update_temple_enemies(left.temple_spawn_at)
        right = next(e for e in game.enemies if e.temple_kind == 'rift' and e is not left)
        for _ in range(4):
            game._update_temple_enemies(right.temple_spawn_at)
        worms = [enemy for enemy in game.enemies if enemy.temple_kind == 'worm']
        self.assertEqual(len(worms), 10)
        self.assertEqual(left.temple_worms_left + right.temple_worms_left, 8)
        game._kill_enemy(worms[0])
        game._update_temple_enemies(right.temple_spawn_at)
        self.assertEqual(sum(enemy.temple_kind == 'worm' for enemy in game.enemies), 10)
        self.assertEqual(left.temple_worms_left + right.temple_worms_left, 7)

    def test_late_wave_fans_follow_difficulty_and_endless_round(self):
        for level, key, expected in ((10, 'ancient_ray', (1, 2, 3)), (11, 'trench_hermit', (2, 3, 4))):
            for tier, difficulty in enumerate(('easy', 'medium', 'hard')):
                game = self.game(difficulty=difficulty)
                game._start_level(level)
                enemy = Enemy(next(row for row in game.level_enemy_defs if row['key'] == key))
                shots = game._enemy_shots(enemy, config.game_ticks())
                self.assertEqual(len(shots), expected[tier])
                self.assertEqual(len({shot.angle for shot in shots}), len(shots))
            for cycle in (0, 1, 4):
                game._begin_infinite_run(level + cycle * len(config.BOSS_DEFS))
                self.assertEqual(game.infinite_background_level, level)
                self.assertEqual(len(game._enemy_shots(enemy, config.game_ticks())), expected[min(2, cycle + 1)])
                self.assertLessEqual(game._enemy_speed_multiplier(), config.INFINITE_PROGRESSION['enemy_move_max'])

    def test_infinite_leaks_remove_enemies_and_use_shared_hit_protection(self):
        game = self.game()
        game._begin_infinite_run(10)
        for _ in range(3):
            game.spawn_enemy()
        first, second, third = game.enemies[:]
        self.assertFalse(game._resolve_leak(first, 1000))
        self.assertFalse(game._resolve_leak(second, 1649))
        self.assertEqual(game.player_hp, 4)
        self.assertFalse(game._resolve_leak(third, 1650))
        self.assertEqual(game.player_hp, 3)
        self.assertEqual(game.leak_count, 3)
        self.assertFalse(game.enemies)

    def test_infinite_orochi_has_no_reinforcements_and_temple_has_no_boss_rifts(self):
        game = self.game()
        game._begin_infinite_run(10)
        game._trigger_infinite_boss()
        game._update_temple_enemies(1000)
        game._update_temple_enemies(15000)
        self.assertFalse(game.enemies)
        game._kill_boss()
        game._trigger_infinite_boss()
        game.last_spawn_time = 0
        game._update_boss_fight(25000)
        self.assertFalse(game.enemies)

    def test_infinite_wave_enemies_stay_active_when_boss_appears(self):
        game = self.game()
        game._begin_infinite_run(11)
        game.spawn_enemy()
        first, partner = game.enemies
        first_y = first.y
        game.background_scroll_ticks = BACKGROUND_SCROLL_TICKS - 1
        game.update()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertEqual(game.enemies, [first, partner])
        game.update()
        self.assertGreater(first.y, first_y)
        self.assertGreater(partner.y, first_y)

    def test_infinite_rollover_increases_difficulty_in_desktop_and_web_controls(self):
        for desktop in (True, False):
            with self.subTest(desktop=desktop), patch.object(config, 'game_ticks', return_value=10000) as clock:
                game = Game(web=not desktop, desktop_controls=desktop)
                game.mobile_controls.auto_fire = False
                game._begin_infinite_run(12)
                self.assertIsInstance(game.boss, LeviathanBoss)
                whale_hp = game.boss.max_hp
                self.assertEqual(whale_hp, 780)
                final_interval = game.boss.attack_interval
                self.assertEqual(game.spawn_enemy().max_hp, 9)
                self.assertTrue(game.try_switch_weapon('rifle'))
                self.assertTrue(game.try_switch_character('fire'))
                game.player.weapon_upgrades['rifle'] = 2
                projectile = SimpleNamespace(owner=game.player, damage=config.SKILL_DAMAGE['fireball'])
                with patch('game_core.game.random.random', return_value=.99):
                    game._shoot(clock.return_value)
                bullet_damage = game._bullet_damage(game.bullets[0], clock.return_value)
                skill_damage = game._skill_projectile_damage(projectile, game.boss, clock.return_value)
                wave_interval, enemy_speed = game.spawn_interval, game._enemy_speed_multiplier()
                game.boss.gate = len(game.boss.THRESHOLDS)
                game.boss.hp = 1
                game.boss.on_minion_defeated(config.game_ticks(), 3)
                self.assertTrue(game._settle_boss_if_killed())
                self.assertEqual((game.chapter, game.infinite_background_level, game.state),
                                 (12, 12, GameState.LEVEL_TRANSITION))
                clock.return_value = game.level_transition_end
                game.update()
                self.assertEqual((game.chapter, game.infinite_background_level, game.state),
                                 (13, 1, GameState.PLAYING))
                self.assertEqual((game.player.current_weapon, game.player.character), ('rifle', 'fire'))
                self.assertEqual(game.player.weapon_upgrades['rifle'], 2)
                self.assertLess(game.spawn_interval, wave_interval)
                self.assertGreater(game._enemy_speed_multiplier(), enemy_speed)
                self.assertEqual(game._infinite_density(), 12)
                with patch('game_core.game.random.random', return_value=.99):
                    clock.return_value += 1500
                    game.update()
                    game._shoot(clock.return_value)
                self.assertEqual(game._bullet_damage(game.bullets[0], clock.return_value), bullet_damage)
                self.assertEqual(game._skill_projectile_damage(projectile, None, clock.return_value), skill_damage)
                enemy, = game.enemies
                self.assertEqual(enemy.max_hp, 9.25)
                self.assertEqual((enemy.attack_interval_min, enemy.attack_interval_max), (4450, 7100))
                enemy.y = enemy.ENTRY_END_Y
                enemy.hit_by('pistol', 8)
                self.assertFalse(enemy.is_killed('pistol'))
                enemy.hit_by('rifle', 1.5)
                self.assertTrue(enemy.is_killed('rifle'))
                game.background_scroll_ticks = BACKGROUND_SCROLL_TICKS - 1
                game.update()
                self.assertEqual(game.boss.bdef['key'], 'boss_lobster')
                self.assertGreater(game.boss.max_hp, whale_hp)
                self.assertLess(game.boss.attack_interval, final_interval)

                game.boss.y, game.boss.entered = 60, True
                game.boss.fight_start_time = game.boss.last_attack_time = clock.return_value
                clock.return_value += config.BOSS_OPENING_DELAY_MS
                with patch('game_core.game.random.random', return_value=.99):
                    game.update()
                aimed = [shot for shot in game.boss_projectiles if shot.speed == 4.8]
                self.assertEqual(len(aimed), 3)
                for shot, offset in zip(aimed, (-16, 0, 16)):
                    self.assertAlmostEqual(shot.angle - aimed[1].angle, offset)
                    self.assertEqual(shot.damage, 1)

    def test_second_infinite_rollover_adds_brief_tracking_fire(self):
        for desktop in (True, False):
            with self.subTest(desktop=desktop), patch.object(config, 'game_ticks', return_value=10000) as clock:
                game = Game(web=not desktop, desktop_controls=desktop)
                game.mobile_controls.auto_fire = False
                game._begin_infinite_run(24)
                whale = game.boss
                self.assertIsInstance(whale, LeviathanBoss)
                chapter_hp = config.round_boss_hp(game._infinite_boss_hp())
                self.assertEqual(whale.max_hp, chapter_hp)
                self.assertAlmostEqual(sum(whale.trial_hp), chapter_hp * 1.3 * LeviathanBoss.TRIAL_HP_MULTIPLIER)
                whale.gate = len(whale.THRESHOLDS)
                whale.hp = 1
                whale.on_minion_defeated(config.game_ticks(), 3)
                self.assertTrue(game._settle_boss_if_killed())
                self.assertEqual((game.chapter, game.infinite_background_level, game.state),
                                 (24, 12, GameState.LEVEL_TRANSITION))
                clock.return_value = game.level_transition_end
                game.update()
                self.assertEqual((game.chapter, game.infinite_background_level), (25, 1))
                game.background_scroll_ticks = BACKGROUND_SCROLL_TICKS - 1
                game.update()
                lobster = game.boss
                self.assertEqual(lobster.bdef['key'], 'boss_lobster')
                self.assertGreater(lobster.max_hp, chapter_hp)
                lobster.y, lobster.entered = 60, True
                lobster.fight_start_time = lobster.last_attack_time = clock.return_value
                clock.return_value += config.BOSS_OPENING_DELAY_MS
                with patch('game_core.game.random.random', return_value=.99):
                    game.update()
                tracking, = [shot for shot in game.boss_projectiles if shot.homing]
                self.assertEqual(tracking.homing_duration, 650)
                self.assertEqual(tracking.damage, 1)

    def test_temple_worm_inherits_thirty_percent_hp_and_pursues(self):
        game = self.game()
        game._start_level(10)
        game.spawn_enemy()
        parent, = game.enemies
        parent.y = 100
        with patch('game_core.game.random.random', return_value=0), patch(
                'game_core.game.random.randint', return_value=1):
            game._update_temple_enemies(1000)
        worm = game.enemies[-1]
        self.assertEqual(worm.temple_kind, 'worm')
        self.assertAlmostEqual(worm.max_hp, parent.max_hp * .3)
        start_y = worm.y
        worm.update(game.player)
        self.assertGreater(worm.y, start_y)
        worm.hit_by('pistol', worm.max_hp)
        self.assertTrue(worm.is_killed('pistol'))

    def test_pc_browser_use_identical_boss_health_interval_and_attack_specs(self):
        fields = ('skill', 'warning_ms', 'active_ms', 'damage', 'speed', 'angle', 'width',
                  'height', 'ring_speed', 'ring_thickness')
        for difficulty in ('easy', 'medium', 'hard'):
            for level in (9, 12):
                specs = []
                for desktop in (False, True):
                    game = self.game(desktop, difficulty)
                    game._start_level(level)
                    game._trigger_boss()
                    boss = game.boss
                    boss.y = 60
                    boss.entered = True
                    attacks = []
                    for i in range(4):
                        rng = random.Random(i)
                        with patch('game_core.bosses.abyss.random', rng), patch('game_core.entities.random', rng):
                            shots = boss.attack(1000 + i * 10000, 480, 610)
                        game._add_boss_projectiles(shots)
                        attacks.append([tuple(getattr(p, f) for f in fields) for p in shots])
                    specs.append((boss.hp, boss.attack_interval, attacks))
                self.assertEqual(specs[0], specs[1], (difficulty, level))

    def test_new_shift_shortcuts_and_hud_reach_both_new_stages_and_final(self):
        game = self.game(True)
        for key, level in ((pygame.K_9, 9), (pygame.K_0, 10), (pygame.K_MINUS, 11), (pygame.K_RIGHTBRACKET, 12)):
            game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=key, mod=pygame.KMOD_SHIFT)])
            self.assertEqual(game.current_level, level)
        left, _, _ = game._hud_controls()
        game._handle_hud_click(left.center)
        self.assertEqual(game.current_level, 11)
        self.assertEqual(game.state, GameState.PLAYING)
        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SEMICOLON,
                                               mod=pygame.KMOD_SHIFT)])
        self.assertEqual(game.current_level, 11)

    def test_shift_plus_adds_gold_once_in_battle_and_shop(self):
        for desktop, infinite in ((True, False), (False, True)):
            with self.subTest(desktop=desktop, infinite=infinite):
                game = self.game(desktop)
                if infinite:
                    game._begin_infinite_run()
                game.web = not desktop
                game.level_title_until = 0
                def press(key, mod=pygame.KMOD_SHIFT, repeat=False):
                    game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, repeat=repeat)])
                press(pygame.K_EQUALS, mod=0)
                press(pygame.K_EQUALS, mod=pygame.KMOD_SHIFT | pygame.KMOD_CTRL)
                self.assertEqual(game.player.gold, 0)
                press(pygame.K_EQUALS)
                press(pygame.K_EQUALS, repeat=True)
                self.assertEqual(game.player.gold, 100)
                self.assertEqual((game.current_level, game.chapter), (1, 1))
                game._open_shop()
                press(pygame.K_KP_PLUS)
                press(pygame.K_PLUS)
                self.assertEqual(game.player.gold, 300)
                self.assertEqual(game.state, GameState.SHOP)

    def test_rotation_cancels_new_warning_and_active_geometry_safely(self):
        for infinite in (False, True):
            for level in (9, 12):
                for active in (False, True):
                    config.update_mobile_view((844, 390))
                    game = self.game()
                    if infinite:
                        game._begin_infinite_run(level)
                        if not game.boss:
                            game._trigger_infinite_boss()
                    else:
                        game._start_level(level)
                        game._trigger_boss()
                    boss = game.boss
                    boss.entered, boss.y = True, 60
                    with patch('game_core.entities.random.choice', side_effect=lambda skills: skills[0]):
                        game._add_boss_projectiles(boss.attack(1000, game.player.x, game.player.y))
                    config.campaign_time_ms = 2800 if active else 1100
                    for shot in game.boss_projectiles:
                        shot.update(game.player.x, game.player.y)
                    previous_area = (config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT, config.GAME_AREA_BOTTOM)
                    config.update_mobile_view((390, 844))
                    hp = game.player_hp
                    game.resize_view(previous_area)
                    self.assertFalse(game.boss_projectiles)
                    self.assertFalse(game.warned_boss_shots)
                    self.assertEqual(game.player_hp, hp)
                    self.assertFalse(boss.should_attack(config.game_ticks()))
                    config.campaign_time_ms += boss.attack_interval
                    if isinstance(boss, AncientWhaleBoss):
                        boss.fight_start_time = config.game_ticks() - 5000
                        for _ in range(200):
                            if boss.should_attack(config.game_ticks()):
                                break
                            boss.update()
                    self.assertTrue(boss.should_attack(config.game_ticks()))
                    config.campaign_time_ms = 1000

    def test_whale_opens_with_warned_fire_then_two_waves_with_a_dodge_lane(self):
        game = self.game()
        game._start_level(12)
        config.campaign_time_ms = game.level_title_until
        game.update()
        whale = game.boss
        config.campaign_time_ms += config.BOSS_OPENING_DELAY_MS
        game.update()
        fire = game.boss_projectiles[:]
        self.assertEqual([shot.skill for shot in fire], ['whale_ember'] * 5)
        self.assertEqual([shot.warning_ms for shot in fire], [850] * 3 + [1430] * 2)
        self.assertFalse(any(shot.rect() for shot in fire))
        config.campaign_time_ms += 900
        game.update()
        self.assertTrue(all(shot.y > shot.origin_y for shot in fire[:3]))
        self.assertTrue(all(shot.y == shot.origin_y for shot in fire[3:]))

        config.campaign_time_ms = whale.last_attack_time + whale.attack_interval
        game.update()
        waves = [shot for shot in game.boss_projectiles if shot.skill == 'fluke_wave']
        self.assertEqual(len(waves), 8)
        lanes = [(i + .5) * config.SCREEN_WIDTH / 5 for i in range(5)]
        gaps = []
        for delay in (950, 1720):
            row = [shot for shot in waves if shot.warning_ms == delay]
            config.campaign_time_ms = row[0].spawn_time + delay
            gaps.append([i for i, x in enumerate(lanes) if all(
                not shot.hits_rect(pygame.Rect(x - 10, shot.y - 10, 20, 20)) for shot in row)])
            wing = row[0].bounds().midleft
            self.assertTrue(row[0].hits_rect(pygame.Rect(*wing, 4, 4)))
        self.assertIn(gaps[0], ([1], [3]))
        self.assertEqual(gaps[1], [2])
        self.trigger_whale_trial(whale)
        game.update()
        self.assertEqual((whale.phase, game.boss_projectiles), ('inhaling', []))

    def test_whale_fins_move_against_a_fixed_reef_and_drive_the_two_waves(self):
        from game_core.bosses import whale_motion as motion

        # Hold the camera still and track painted points, independent of scrolling.
        plate = pygame.Surface((1086, 362), pygame.SRCALPHA)
        landmarks = ((225, 145), (646, 261), (1000, 150), (1030, 308))
        pygame.draw.rect(plate, (20, 32, 48), (640, 124, 16, 139))
        for point in landmarks[:3]:
            pygame.draw.circle(plate, 'white', point, 3)

        def track(frame):
            return [pygame.mask.from_threshold(frame.subsurface((x - 4, 0, 9, frame.get_height())),
                                               (255, 255, 255), (10, 10, 10)).centroid()[1] for x, _ in landmarks]

        def positions(elapsed, wake_age=None):
            frame = pygame.Surface(plate.get_size())
            pygame.draw.circle(frame, 'white', landmarks[3], 3)
            phases = motion.cycles(elapsed)
            motion.draw_swim(frame, plate, plate.get_rect(), phases, wake_age)
            return track(frame)

        lifted, lowered = positions(950), positions(2260)
        reference = plate.convert()
        pygame.draw.circle(reference, 'white', landmarks[3], 3)
        fixed = track(reference)[0::3]
        self.assertEqual(lifted[0::3], fixed)
        self.assertEqual(lowered[0::3], fixed)
        self.assertGreater(lifted[1] - lowered[1], 24)
        self.assertGreater(lifted[2] - lowered[2], 16)
        for release in motion.WAKE_RELEASES:
            windup, strike = positions(2380, release - 240), positions(2380, release)
            self.assertGreater(strike[2] - windup[2], 30)
            self.assertEqual(windup[0::3], strike[0::3])

    def test_whale_camera_cycles_while_actors_keep_their_world_positions(self):
        from game_core.bosses import whale_scene
        from game_core.render import RenderSurface

        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        whale = game.finale_whale
        start = config.game_ticks()
        anchor = game.player.x, game.player.y
        bounds = game.player.rect()
        size = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
        config.SCR = RenderSurface(pygame.Surface(size), size, size, (0, 0))
        near, wide = [], []
        for elapsed in (0, 2500, 5000, 8600, 10100, 14000, 16000, 21100):
            config.campaign_time_ms = start + elapsed
            target = game._combat_surface(anchor, actor=True)
            self.assertEqual(target.point(anchor), config.SCR.point(anchor))
            self.assertEqual(game.player.rect(), bounds)
            self.assertIs(game._combat_surface(anchor), config.SCR)
            self.assertAlmostEqual(target.scale, whale_scene.actor_scale(whale, config.game_ticks()))
            if elapsed in (0, 10100, 21100):
                wide.append(target.scale)
            elif elapsed in (5000, 16000):
                near.append(target.scale)
            else:
                self.assertGreater(target.scale, .76)
                self.assertLess(target.scale, 1)
        self.assertEqual(wide, [.76] * 3)
        self.assertEqual(near, [1] * 2)

        config.campaign_time_ms = start + 21100
        self.trigger_whale_trial(whale)
        self.assertEqual(whale_scene.actor_scale(whale, config.game_ticks()), .76)
        config.campaign_time_ms += 600
        self.assertEqual(whale_scene.actor_scale(whale, config.game_ticks()), 1)

    def test_whale_turns_before_drawing_the_player_into_the_open_jaws(self):
        from game_core.bosses import whale_motion

        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        whale = game.boss
        config.campaign_time_ms += 6000
        whale.current_skill = 'fluke_wake'
        whale.skill_started_at = config.game_ticks() - 840
        before = whale.swim_time(config.game_ticks()), whale.wake_age(config.game_ticks())
        origin = game.player.x, game.player.y
        self.trigger_whale_trial(whale)
        game.update()
        self.assertEqual((whale.swim_time(config.game_ticks()), whale.wake_age(config.game_ticks())), before)
        config.campaign_time_ms = whale.phase_at + 700
        game.update()
        self.assertEqual(whale_motion.jaw_open(whale.swallow_progress(config.game_ticks())), 0)
        self.assertEqual((game.player.x, game.player.y), origin)
        config.campaign_time_ms = whale.phase_at + 1240
        game.update()
        self.assertEqual(whale_motion.jaw_open(whale.swallow_progress(config.game_ticks())), 1)
        self.assertLess(game.player.y, origin[1])
        self.assertEqual(whale.phase, 'inhaling')
        config.campaign_time_ms = whale.phase_at + 1550
        game.update()
        self.assertEqual((whale.phase, whale.deadline), ('inside', config.game_ticks() + whale.TRIAL_MS))

    def test_four_whale_trials_in_campaign_and_each_endless_round(self):
        for chapter in (None, 12, 24):
            with self.subTest(chapter=chapter):
                self.check_four_whale_trials(chapter)

    def check_four_whale_trials(self, chapter):
        game = self.game()
        if chapter:
            game._begin_infinite_run(chapter)
        else:
            game._start_game('medium', 12)
            config.campaign_time_ms = game.level_title_until
            game.update()
        whale = game.boss
        trial_base_hp = whale.max_hp * (whale.ENDLESS_TRIAL_BASE_SCALE if chapter else whale.CAMPAIGN_TRIAL_BASE_SCALE)
        hp, lives, gold = game.player_hp, game.lives, game.player.gold
        candidates = []
        for gate, level in enumerate((1, 6, 10, 11)):
            with self.subTest(gate=gate, level=level):
                floor = whale.max_hp * (.75, .50, .25, .01)[gate]
                for _ in range(math.ceil((whale.hp - floor) / 5) - 1):
                    whale.on_minion_defeated(config.game_ticks(), 5)
                self.assertEqual(whale.phase, 'outside')
                whale.on_minion_defeated(config.game_ticks(), 5)
                self.assertEqual((whale.phase, whale.gate, whale.hp), ('inhaling', gate + 1, floor))
                game.update()
                config.campaign_time_ms += 1600
                # The current candidate list must exclude earlier draws from the same pool.
                def choose(pool):
                    candidates.append(tuple(pool))
                    self.assertIn(level, pool)
                    return level
                with patch('game_core.bosses.leviathan.random') as draw:
                    draw.choice.side_effect = choose
                    game.update()
                echo = game.boss
                self.assertEqual(echo.bdef['campaign_level'], level)
                expected_hp = config.round_boss_hp(
                    trial_base_hp * (.50, .60, .70, .80)[gate] * whale.TRIAL_HP_MULTIPLIER)
                self.assertEqual(echo.max_hp, expected_hp)
                self.assertIs(type(echo.max_hp), int)
                self.assertEqual(echo.hp, echo.max_hp)
                self.assertTrue(echo.entered)
                if level == 6:
                    echo.hit_by('rifle', 4, hit_rect=echo.rect())
                    self.assertEqual(echo.hp, echo.max_hp - 5)
                self.assertEqual(whale.deadline - config.game_ticks(), 30000)
                self.assertEqual(whale.phase, 'inside')
                self.assertEqual(game.trench_cannon_side, 0)
                self.assertEqual(game.trench_cannon_at, config.game_ticks() + config.TRENCH_CANNON['opening'])
                self.assertFalse(game.enemy_projectiles)
                late = gate in (1, 3)
                config.campaign_time_ms = whale.deadline + int(late)
                if late:
                    game.update()
                    self.assertIs(game.boss, echo)
                    self.assertEqual(whale.hp, floor)
                if isinstance(echo, OrochiBoss):
                    echo.hit_by('rifle', echo.max_hp - .25, hit_rect=echo.rect())
                    self.assertEqual(echo.hp, .25)
                    self.assertNotEqual(echo.skill, 'storm')
                    echo._start_skill('split', config.game_ticks())
                    echo.hit_by('rifle', 1, hit_rect=echo.hitboxes()[0])
                    self.assertEqual(echo.death_at, whale.deadline)
                    config.campaign_time_ms += echo.DEATH_DURATION
                else:
                    echo.hit_by('sniper', echo.max_hp * 100, hit_rect=echo.rect())
                game.update()
                self.assertEqual((whale.phase, whale.overdue), ('escaping', late))
                config.campaign_time_ms += 550
                game.update()
                self.assertIs(game.boss, whale)
                self.assertEqual(game.state, GameState.BOSS_FIGHT)
                self.assertAlmostEqual(whale.hp, floor + (whale.max_hp * .08 if late else 0))
                self.assertFalse(game.enemies)
                self.assertEqual(game.last_spawn_time, config.game_ticks())
                self.assertEqual(game.trench_cannon_at,
                                 config.game_ticks() + config.TRENCH_CANNON['whale_outside_opening'])
                self.assertEqual((game.campaign_bosses_defeated, game.player_hp, game.lives, game.player.gold),
                                 (0, hp, lives, gold))
                if chapter:
                    self.assertEqual((game.chapter, game.score), (chapter, 0))
        self.assertEqual(candidates, [(1, 2, 3, 4, 5, 6), (2, 3, 4, 5, 6),
                                      (7, 8, 9, 10, 11), (7, 8, 9, 11)])
        for _ in range(math.ceil(whale.hp / 5) - 1):
            whale.on_minion_defeated(config.game_ticks(), 5)
        self.assertGreater(whale.hp, 0)
        whale.on_minion_defeated(config.game_ticks(), 5)
        game.update()
        if chapter:
            self.assertEqual((game.state, game.chapter, game.score), (GameState.LEVEL_TRANSITION, chapter, 100))
            config.campaign_time_ms = game.level_transition_end
            game.update()
            self.assertEqual((game.state, game.chapter, game.score), (GameState.PLAYING, chapter + 1, 100))
        else:
            self.assertEqual((game.state, game.campaign_bosses_defeated), (GameState.VICTORY, 1))
        self.assertIsNone(game.finale_whale)

    def test_whale_trial_only_inherits_ice_time_after_the_opponent_enters(self):
        for level in (1, 2):
            with self.subTest(ice_upgrade=level):
                config.campaign_time_ms = 2000
                game = self.game()
                game._start_level(12)
                game._trigger_boss()
                whale = game.boss
                player = game.player
                player.character = 'ice'
                player.character_upgrades['ice'] = level
                with patch('game_core.game.random.random', return_value=0):
                    game._roll_character_field(player, config.game_ticks())
                self.trigger_whale_trial(whale)
                for now in range(2000, 3551, 10):
                    config.campaign_time_ms = now
                    game.update()
                self.assertEqual(whale.phase, 'inside')
                echo = game.boss
                entered_at = echo.fight_start_time
                config.campaign_time_ms += 10
                game.update()
                overlap = max(0, min(10, game.enemy_freeze_until - entered_at))
                self.assertEqual(echo.fight_start_time, entered_at + overlap)

    def test_dart_cooldown_runs_while_the_whale_swallows_the_player(self):
        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        player = game.player
        player.character = 'radiation'
        game._activate_dart_shield(player)
        expires = player.skill_active_until['dart_shield']
        cooldown = player.skill_active_cd['dart_shield']
        config.campaign_time_ms = expires - 500
        self.trigger_whale_trial(game.boss)
        for now in range(expires - 500, expires + 1051, 10):
            config.campaign_time_ms = now
            game.update()
        self.assertEqual(game.finale_whale.phase, 'inside')
        game._activate_dart_shield(player)  # First input after the transition.
        self.assertFalse(game.dart_shields)
        self.assertEqual(player.skill_cooldowns['dart_shield'], expires + cooldown)

    def test_whale_swallow_damage_and_escape_refund(self):
        for difficulty, chapter, damage in (('easy', 0, 0), ('medium', 0, 0),
                                            ('hard', 0, 1), ('hard', 12, 1)):
            for lethal in ((False, True) if damage else (False,)):
                with self.subTest(difficulty=difficulty, chapter=chapter, lethal=lethal):
                    game = self.game(difficulty=difficulty)
                    if chapter:
                        game._begin_infinite_run(chapter)
                    else:
                        game._start_level(12)
                        game._trigger_boss()
                    whale = game.boss
                    hp = damage if lethal else game.max_player_hp
                    game.player_hp, game.lives = hp, 1
                    self.trigger_whale_trial(whale)
                    with patch('game_core.bosses.leviathan.random.choice', return_value=1):
                        whale.advance_inhale(game, whale.phase_at + 1550)
                    self.assertEqual(game.player_hp, hp - damage)
                    if lethal:
                        self.assertIn(game.state, (GameState.GAME_OVER, GameState.INFINITE_CONTINUE))
                        self.assertEqual(whale.swallow_hp_to_restore, 0)
                    else:
                        game.player_hp -= 1  # Damage taken inside the whale stays deducted.
                        whale.finish_trial(whale.deadline, game.boss)
                        whale.emerge(game, whale.deadline + 550)
                        self.assertEqual(game.player_hp, hp - 1)

    def test_dart_expiring_during_escape_keeps_its_original_cooldown(self):
        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        whale = game.boss
        self.trigger_whale_trial(whale)
        config.campaign_time_ms += 1550
        with patch('game_core.bosses.leviathan.random') as draw:
            draw.choice.return_value = 1
            game.update()
        game.player.character = 'radiation'
        game._activate_dart_shield(game.player)
        expires = game.player.skill_active_until['dart_shield']
        cooldown = game.player.skill_active_cd['dart_shield']
        config.campaign_time_ms = expires - 150
        game.boss.hit_by('sniper', game.boss.max_hp * 2)
        game.update()
        self.assertEqual(whale.phase, 'escaping')
        for now in range(expires - 140, expires + 401, 10):
            config.campaign_time_ms = now
            game.update()
        self.assertIs(game.boss, whale)
        self.assertEqual(game.player.skill_cooldowns.get('dart_shield'), expires + cooldown)

    def test_whale_clock_and_lethal_bullet_agree_at_the_deadline(self):
        for offset, label in ((-1, '0.1 秒'), (0, '0.0 秒'), (1, '已超时')):
            with self.subTest(offset=offset):
                game = self.game()
                game._start_level(12)
                game._trigger_boss()
                whale = game.boss
                self.trigger_whale_trial(whale)
                config.campaign_time_ms += 1550
                with patch('game_core.bosses.leviathan.random') as draw:
                    draw.choice.return_value = 1
                    game.update()
                echo = game.boss
                echo.hp = .5
                config.campaign_time_ms = whale.deadline + offset
                self.assertIn(label, whale.hud_hint(config.game_ticks(), echo))
                bullet = Bullet(*echo.rect().center, config.WEAPON_DEFS['pistol'], 'pistol')
                game.bullets.append(bullet)
                game.update()
                self.assertEqual((whale.phase, whale.overdue), ('escaping', offset > 0))
                config.campaign_time_ms += 549
                game.update()
                self.assertEqual(whale.hp, whale.max_hp * .75)
                config.campaign_time_ms += 1
                game.update()
                hp = whale.max_hp * (.83 if offset > 0 else .75)
                self.assertIs(game.boss, whale)
                self.assertAlmostEqual(whale.hp, hp)
                config.campaign_time_ms += 100
                game.update()
                self.assertAlmostEqual(whale.hp, hp)

    def test_restart_final_starts_boss_after_card_without_wave(self):
        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        whale = game.boss
        self.trigger_whale_trial(whale)
        config.campaign_time_ms += 1600
        game.update()
        self.assertEqual(whale.phase, 'inside')
        game._retry_level()
        self.assertIsNone(game.boss)
        self.assertIsNone(game.finale_whale)
        config.campaign_time_ms = game.level_title_until
        game.update()
        self.assertIsInstance(game.boss, LeviathanBoss)
        self.assertEqual(game.boss.hp, config.CAMPAIGN_BOSS_HP[11][1])
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertFalse(game.enemies)


if __name__ == '__main__':
    unittest.main()
