"""Factory/temple campaign integration shared by the PC and browser entrypoints."""
import os
import random
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame
from game_core import config, sounds
from game_core.entities import Enemy
from game_core.game import BACKGROUND_SCROLL_TICKS, Game, GameState
from game_core.bosses.abyss import MechaLizardBoss, AncientWhaleBoss
from game_core.bosses.orochi import OrochiBoss
from game_core.bosses.trench import ShieldfishBoss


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
            self.assertEqual(level['boss_idx'], index)

    def test_eight_factory_temple_trench_orochi_progression_and_final_victory(self):
        game = self.game()
        game._start_level(8)
        for stage, cls in ((8, None), (9, MechaLizardBoss), (10, AncientWhaleBoss), (11, ShieldfishBoss), (12, OrochiBoss)):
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
                self.assertFalse(game.level_enemy_defs)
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
            sounds.advance_music()
            game._trigger_boss()
            sounds.advance_music()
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
            sounds.advance_music()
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

    def test_wave_hp_includes_both_balance_passes(self):
        for difficulty, expected in (('easy', (2, 2, 2, 3, 3, 3, 4, 5)),
                                     ('medium', (3, 3, 3, 3, 4, 5, 6, 7)),
                                     ('hard', (4, 4, 5, 5, 5, 7, 8, 9))):
            game = self.game(difficulty=difficulty)
            for level, hp in zip((1, 2, 3, 4, 5, 6, 7, 9), expected):
                game._start_level(level, checkpoint=False)
                key = 'mecha_crab' if level == 9 else 'jellyfish'
                game.level_enemy_defs = [e for e in game.level_enemy_defs if e['key'] == key]
                game.state = GameState.BOSS_FIGHT  # Skip scripted wave introductions.
                game.spawn_enemy()
                self.assertEqual(game.enemies[-1].max_hp, hp, (difficulty, level))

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

        for key, delay, count in (('puffer', 650, 5), ('anglerfish', 800, 1)):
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

    def test_whale_swallow_finishes_before_countdown_or_game_over(self):
        for lives, expected in ((2, GameState.INFINITE_COUNTDOWN), (1, GameState.GAME_OVER)):
            with self.subTest(lives=lives):
                game = self.game()
                game._start_level(10)
                game._trigger_boss()
                game.lives = lives
                game.player.gold = 0
                game.boss._pending_attack_skill = 'whale_suction'
                game.boss.attack(1000, game.player.x)
                with patch.object(config, 'game_ticks', return_value=6000):
                    game._update_whale_suction(6000)
                self.assertEqual(game.state, GameState.BOSS_FIGHT)
                self.assertEqual(game.lives, lives)
                with patch.object(config, 'game_ticks', return_value=6700):
                    game._update_whale_suction(6700)
                self.assertEqual(game.state, expected)
                self.assertEqual(game.lives, lives - 1)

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

    def test_whale_suction_can_be_interrupted_with_a_base_rifle(self):
        for desktop, difficulty in ((True, 'easy'), (False, 'medium'), (True, 'hard'), (False, 'hard')):
            with self.subTest(desktop=desktop, difficulty=difficulty):
                config.campaign_time_ms = 1000
                game = self.game(desktop, difficulty)
                game._start_level(10)
                game._trigger_boss()
                boss = game.boss
                boss.x, boss.y, boss.entered = boss._center_x(), 18, True
                game.player.x = boss.x
                game.player.current_weapon = 'rifle'
                game.mobile_controls.auto_fire = True
                game.mobile_controls.axis = (0, 1)
                boss._pending_attack_skill = 'whale_suction'
                boss.attack(1000, game.player.x)
                for frame in range(1, 301):
                    config.campaign_time_ms = 1000 + round(frame * 1000 / 60)
                    game.update()
                    if boss.current_skill != 'whale_suction':
                        break
                self.assertEqual(boss.current_skill, '', f'{boss.max_hp - boss.hp:g} damage')
                self.assertLess(config.campaign_time_ms, 1000 + boss.SUCTION_MS)
                self.assertGreater(game.player_hp, 0)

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
                    self.assertEqual(first.max_hp, 16)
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
                            self.assertEqual(eye.max_hp, 16)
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
        for level, key, expected in ((10, 'ancient_ray', (1, 2, 3)), (11, 'trench_hermit', (3, 4, 5))):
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
        enemy, = game.enemies
        first_y = enemy.y
        game.background_scroll_ticks = BACKGROUND_SCROLL_TICKS - 1
        game.update()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertEqual(game.enemies, [enemy])
        game.update()
        self.assertGreater(enemy.y, first_y)

    def test_infinite_rollover_increases_difficulty_in_desktop_and_web_controls(self):
        for desktop in (True, False):
            with self.subTest(desktop=desktop), patch.object(config, 'game_ticks', return_value=10000) as clock:
                game = Game(web=not desktop, desktop_controls=desktop)
                game.mobile_controls.auto_fire = False
                game._begin_infinite_run(12)
                self.assertIsInstance(game.boss, OrochiBoss)
                final_hp, final_interval = game.boss.max_hp, game.boss.attack_interval
                self.assertTrue(game.try_switch_weapon('rifle'))
                self.assertTrue(game.try_switch_character('fire'))
                game.player.weapon_upgrades['rifle'] = 2
                projectile = SimpleNamespace(owner=game.player, damage=config.SKILL_DAMAGE['fireball'])
                with patch('game_core.game.random.random', return_value=.99):
                    game._shoot(clock.return_value)
                bullet_damage = game._bullet_damage(game.bullets[0], clock.return_value)
                skill_damage = game._skill_projectile_damage(projectile, game.boss, clock.return_value)
                wave_interval, enemy_speed = game.spawn_interval, game._enemy_speed_multiplier()
                game.boss._start_death(config.game_ticks() - OrochiBoss.DEATH_DURATION)
                self.assertTrue(game._settle_boss_if_killed())
                self.assertEqual((game.chapter, game.infinite_background_level, game.state),
                                 (13, 1, GameState.PLAYING))
                self.assertEqual((game.player.current_weapon, game.player.character), ('rifle', 'fire'))
                self.assertEqual(game.player.weapon_upgrades['rifle'], 2)
                self.assertLess(game.spawn_interval, wave_interval)
                self.assertGreater(game._enemy_speed_multiplier(), enemy_speed)
                self.assertEqual(game._infinite_density(), 8)
                with patch('game_core.game.random.random', return_value=.99):
                    clock.return_value += 1500
                    game.update()
                    game._shoot(clock.return_value)
                self.assertEqual(game._bullet_damage(game.bullets[0], clock.return_value), bullet_damage)
                self.assertEqual(game._skill_projectile_damage(projectile, None, clock.return_value), skill_damage)
                enemy, = game.enemies
                self.assertAlmostEqual(enemy.max_hp, 3 * 1.50)
                self.assertEqual((enemy.attack_interval_min, enemy.attack_interval_max), (4450, 7100))
                enemy.y = enemy.ENTRY_END_Y
                enemy.hit_by('pistol', 3)
                self.assertFalse(enemy.is_killed('pistol'))
                enemy.hit_by('rifle', 2.1)
                self.assertTrue(enemy.is_killed('rifle'))
                game.background_scroll_ticks = BACKGROUND_SCROLL_TICKS - 1
                game.update()
                self.assertEqual(game.boss.bdef['key'], 'boss_lobster')
                self.assertGreater(game.boss.max_hp, final_hp)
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
                orochi = game.boss
                self.assertIsInstance(orochi, OrochiBoss)
                self.assertGreater(orochi._head_health_base, config.INFINITE_PROGRESSION['orochi_head_health_cap'])
                orochi._start_death(clock.return_value - OrochiBoss.DEATH_DURATION)
                self.assertTrue(game._settle_boss_if_killed())
                self.assertEqual((game.chapter, game.infinite_background_level), (25, 1))
                game.background_scroll_ticks = BACKGROUND_SCROLL_TICKS - 1
                game.update()
                lobster = game.boss
                self.assertEqual(lobster.bdef['key'], 'boss_lobster')
                self.assertGreater(lobster.max_hp, orochi.max_hp)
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
            for level in (9, 10):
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
            for level in (9, 10):
                for active in (False, True):
                    config.update_mobile_view((844, 390))
                    game = self.game()
                    game._start_level(level)
                    game._trigger_boss()
                    game.infinite_mode = infinite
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

    def test_restart_final_starts_boss_after_card_without_wave(self):
        game = self.game()
        game._start_level(12)
        game._trigger_boss()
        game.boss.hp = 1
        game._retry_level()
        self.assertIsNone(game.boss)
        config.campaign_time_ms = game.level_title_until
        game.update()
        self.assertIsInstance(game.boss, OrochiBoss)
        self.assertEqual(game.boss.hp, config.CAMPAIGN_BOSS_HP[11][1])
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertFalse(game.enemies)


if __name__ == '__main__':
    unittest.main()
