import os
import math
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config, menu_dialogs
from game_core.entities import BossProjectile, Bullet, Enemy, Lightning, SkillProjectile
from game_core.game import BOSS_CLEAR_DELAY_MS, Game, GameState
from game_core.menu_style import DANGER
from game_core.render import RenderSurface
from run import main


def _battle_window_point(game, point):
    viewport = game.boss_arena_rect(pygame.Rect(config.VIEW_OFFSET, config.VIEW_SIZE))
    scale = viewport.w / config.SCREEN_WIDTH
    return viewport.x + round(point[0] * scale), viewport.y + round(point[1] * scale)


class DesktopGameTests(unittest.TestCase):
    def test_infinite_death_automatically_starts_a_one_second_revive(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True)
        game._begin_infinite_run()
        game.player.x, game.player.y = 123, 234
        game.score = 320
        with patch('pygame.time.get_ticks', return_value=1000) as ticks, \
                patch.object(config, 'campaign_time_ms', None):
            game._damage_player(1000, game.max_player_hp + 1, 'test')
            self.assertEqual(game.state, GameState.INFINITE_CONTINUE)
            ticks.return_value = 5999
            game.update()
            self.assertEqual(game.state, GameState.INFINITE_CONTINUE)
            self.assertEqual((game.player.x, game.player.y, game.score), (123, 234, 320))
            ticks.return_value = 6000
            game.update()
            self.assertEqual(game.state, GameState.INFINITE_REVIVING)
            self.assertEqual((game.player.x, game.player.y, game.player_hp), (123, 234, 0))
            ticks.return_value = 6999
            game.update()
            self.assertEqual(game.state, GameState.INFINITE_REVIVING)
            self.assertEqual((game.player.x, game.player.y, game.player_hp), (123, 234, 0))
            ticks.return_value = 7000
            game.update()
        self.assertEqual(game.state, GameState.PLAYING)
        self.assertEqual((game.score, game.revive_count, game.player_hp), (0, 1, game.max_player_hp))
        self.assertEqual((game.player.x, game.player.y),
                         (config.SCREEN_WIDTH // 2, config.GAME_AREA_BOTTOM - 14))
        game._damage_player(7999, 1, 'test')
        self.assertEqual(game.player_hp, game.max_player_hp)
        game._damage_player(8000, 1, 'test')
        self.assertEqual(game.player_hp, game.max_player_hp - 1)

    def test_infinite_exit_requires_one_uninterrupted_hold(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True)
        game._begin_infinite_run()
        _, end = menu_dialogs.results_actions(infinite=True)
        press = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=end.center)
        release = pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=end.center)
        with patch('pygame.time.get_ticks', return_value=1000) as ticks:
            game._player_defeated('test')
            game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), press, release])
            ticks.return_value = 3000
            game.update()
            self.assertEqual(game.state, GameState.INFINITE_CONTINUE)
            game.handle_events([press])
            ticks.return_value = 3800
            game.handle_events([pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0))])
            ticks.return_value = 5000
            game.update()
            self.assertEqual(game.state, GameState.INFINITE_CONTINUE)

            ticks.return_value = 5500
            game.handle_events([press])
            ticks.return_value += config.EXIT_HOLD_MS * 3 // 4
            game.update()
            game._draw_infinite_continue()
            self.assertEqual(config.SCR.get_at((end.centerx + 11, end.centery))[:3], DANGER)
            ticks.return_value = 5500 + config.EXIT_HOLD_MS - 1
            game.update()
            self.assertEqual(game.state, GameState.INFINITE_CONTINUE)
            ticks.return_value += 1
            game.update()
        self.assertEqual(game.state, GameState.MENU)

    def test_infinite_shop_doubles_each_weapon_upgrade_price(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True)
        game._begin_infinite_run()
        game._open_shop()
        for weapon in ('rifle', 'shotgun', 'sniper'):
            base = game._weapon_cost(weapon)
            for level, price in enumerate((base, 2 * base, 4 * base), 1):
                position = game._mobile_shop_rects()[f'upgrade:{weapon}'].center
                game.player.gold = price - 1
                game._handle_shop_click(*position)
                self.assertEqual(game.player.weapon_upgrades.get(weapon, 0), level - 1)
                self.assertEqual(game.player.gold, price - 1)
                game.player.gold = price
                game._handle_shop_click(*position)
                self.assertEqual(game.player.weapon_upgrades[weapon], level)
                self.assertEqual(game.player.gold, 0)
            self.assertNotIn(f'upgrade:{weapon}', game._mobile_shop_rects())

    def test_campaign_health_click_leaves_rage_to_keyboard_shortcuts(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        config.update_mobile_view(pygame.display.set_mode((960, 540)).get_size())
        game = Game(desktop_controls=True)
        with patch.object(config, 'game_ticks', return_value=1000) as clock:
            game._start_game('hard')
            game.level_title_until = 0
            normal_speed = game._player_speed(game.player, 1000)
            health = game._hud_controls()[1]
            game.handle_events([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=health.center, button=1)])
            self.assertEqual(game.player.rage_until, 0)
            self.assertEqual(game.rage_banner_until, 0)

            game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p, mod=0)])
            self.assertEqual(game.player.rage_until, 21000)
            clock.return_value = 2000
            game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p, mod=pygame.KMOD_CTRL)])
            self.assertEqual(game.player.rage_until, 22000)
            self.assertAlmostEqual(game._player_speed(game.player, 21999), normal_speed * 1.25)
            self.assertAlmostEqual(game._player_speed(game.player, 22000), normal_speed)

    def test_infinite_health_click_and_keyboard_share_rage_cooldown(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        config.update_mobile_view(pygame.display.set_mode((960, 540)).get_size())
        game = Game(desktop_controls=True)
        with patch.object(config, 'game_ticks', return_value=1000) as clock:
            game._start_infinite_game()
            game.level_title_until = 0
            health = game._hud_controls()[1]
            game.handle_events([pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=health.center, button=1)])
            self.assertEqual(game.player.rage_until, 21000)

            shortcut = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p, mod=0)
            clock.return_value = 60999
            game.handle_events([shortcut])
            self.assertEqual(game.player.rage_until, 21000)
            clock.return_value = 61000
            game.handle_events([shortcut])
            self.assertEqual(game.player.rage_until, 81000)

    def test_shop_damage_upgrade_repeats_and_follows_the_level_checkpoint(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game.level_title_until = 0
        game.player.gold = 599
        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_b, mod=0)])
        self.assertEqual(game.state, GameState.SHOP)
        rect = game._mobile_shop_rects()['damage_upgrade']
        pos = _battle_window_point(game, rect.center)
        for gold, bonus in ((399, 10), (199, 20), (199, 20)):
            game.handle_events([pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)])
            self.assertEqual((game.player.gold, game.damage_bonus_percent), (gold, bonus))
        self.assertIn('还差 1', game.shop_notice)

        game._close_shop()
        game._start_level(2)
        game.player.gold += 1
        game._open_shop()
        game._handle_click(rect.center)
        self.assertEqual((game.player.gold, game.damage_bonus_percent), (0, 30))
        game._retry_level()
        self.assertEqual((game.player.gold, game.damage_bonus_percent), (199, 20))
        game._begin_infinite_run()
        self.assertEqual((game.player.gold, game.damage_bonus_percent), (0, 0))

    def test_damage_upgrade_scales_shots_skill_caps_burn_and_gift_lightning(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game()
        game._start_game('medium')
        game.damage_bonus_percent = 20
        now = 5000
        with patch.object(config, 'game_ticks', return_value=now):
            bullet = Bullet(480, 320, config.WEAPON_DEFS['pistol'], 'pistol')
            self.assertAlmostEqual(game._bullet_damage(bullet, now), 1.2)

            enemy = game.spawn_enemy()
            enemy.y = 100
            fireball = SkillProjectile(480, 100, 0, 0, 'fireball', owner=game.player)
            fireball.cast_damage = {enemy: 4}
            self.assertAlmostEqual(game._skill_projectile_damage(fireball, enemy, now), 1.2)

            enemy.burning = enemy.burn_damage = True
            enemy.burn_owner = game.player
            enemy.burn_start = enemy.last_burn_tick = now - 500
            enemy.burn_duration = 1500
            game._update_enemies(now, [])
            self.assertAlmostEqual(enemy.burn_hits, 1.2)

            game._trigger_boss()
            game.boss.y = 100
            bolt = Lightning(480, 320, [game.boss], 3, gift=True)
            bolt.spawn_time -= bolt.TRAVEL_MS
            game.lightnings.append(bolt)
            game._update_lightnings(now)
            self.assertAlmostEqual(game.boss.max_hp - game.boss.hp, 2.4)

    def test_rage_banner_shows_forge_panel_and_duration_until_expiry(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        game = Game(desktop_controls=True)
        game.rage_banner_until = 4000
        for scale in (1, 2):
            with self.subTest(scale=scale):
                logical = (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
                size = (logical[0] * scale, logical[1] * scale)
                surface = pygame.Surface(size, pygame.SRCALPHA)
                target = surface if scale == 1 else RenderSurface(surface, logical, size, (0, 0), desktop_ui=True)
                with patch.object(config, 'SCR', target), patch.object(config, 'game_ticks', return_value=1200) as clock, \
                        patch('game_core.game.blit_label') as label:
                    game._draw_rage_banner()
                    self.assertEqual([call.args[2] for call in label.call_args_list],
                                     ['终极狂暴', '射速与移速提升', '20', '秒'])
                    self.assertGreater(surface.get_at((size[0] // 2, size[1] // 2)).a, 0)
                    surface.fill((0, 0, 0, 0))
                    clock.return_value = 4000
                    game._draw_rage_banner()
                    self.assertFalse(surface.get_bounding_rect())

    def test_weapon_upgrades_from_shop_affect_shots(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True)
        game.player.gold = 200
        game._open_shop()
        game._buy_or_equip_shop_item('weapon', 'shotgun')
        with patch.object(game, '_draw_keycap'), patch.object(game, '_draw_text_fit') as draw_text:
            game.mobile_controls.draw(config.SCR, game)
        self.assertFalse(any(call.args[0].isdigit() for call in draw_text.call_args_list))
        for level, price in enumerate((12, 24, 36), 1):
            gold = game.player.gold
            game._handle_shop_click(*game._mobile_shop_rects()['upgrade:shotgun'].center)
            self.assertEqual(game.player.gold, gold - price)
            self.assertEqual(game.player.weapon_upgrades['shotgun'], level)
            with patch.object(game, '_draw_keycap'), patch.object(game, '_draw_text_fit') as draw_text:
                game.mobile_controls.draw(config.SCR, game)
            self.assertEqual([call.args[0] for call in draw_text.call_args_list if call.args[0].isdigit()],
                             [str(level)])
        self.assertNotIn('upgrade:shotgun', game._mobile_shop_rects())
        self.assertNotIn('upgrade:pistol', game._mobile_shop_rects())
        game._shoot(10000)
        total_damage = len(game.bullets) * (1 + 3 * config.SHOTGUN_DAMAGE_PER_LEVEL)
        self.assertAlmostEqual(sum(b.damage for b in game.bullets), total_damage)
        self.assertAlmostEqual(sum(b.damage for b in game.bullets if abs(b.angle) <= 6), total_damage * .6)

        game.player.owned_weapons.extend(('rifle', 'sniper'))
        game.player.current_weapon = 'rifle'
        game.player.gold = 200
        game.player.last_shot_time = 10000
        lv3_gap = math.ceil(config.WEAPON_DEFS['rifle'].fire_rate / (1 + 3 * config.RIFLE_SPEED_PER_LEVEL))
        self.assertFalse(game.player.can_shoot(10000 + lv3_gap))
        for _ in range(3):
            game._upgrade_weapon('rifle')
        self.assertTrue(game.player.can_shoot(10000 + lv3_gap))
        with patch('game_core.game.random.random', return_value=.99):
            game._shoot(10000 + lv3_gap)
        self.assertAlmostEqual(game.bullets[-1].damage, 1.3 * config.CAMPAIGN_BULLET_DAMAGE['rifle'])

        game.player.current_weapon = 'sniper'
        for level in (1, 2, 3):
            game._upgrade_weapon('sniper')
            game.bullets.clear()
            for i in range(4):
                game._shoot(12000 + i * 1000)
            self.assertEqual([getattr(b, 'sniper_missile', False) for b in game.bullets],
                             [False, False, False, True])
            self.assertEqual(game.bullets[-1].damage, config.SNIPER_MISSILE_DAMAGE[level - 1])
        self.assertIsNone(game._weapon_upgrade_cost('sniper'))
        missile = game.bullets[-1]
        targets = []
        for offset in (0, 45, 200):
            enemy = Enemy(config.ENEMY_DEFS[0])
            enemy.x = missile.x + offset
            enemy.y = missile.y - enemy.h // 2
            targets.append(enemy)
        game.enemies = targets.copy()
        game._detonate_sniper_missile(missile, 15000)
        self.assertNotIn(missile, game.bullets)
        self.assertGreater(targets[0].hits.get('sniper', 0), 0)
        self.assertGreater(targets[1].hits.get('sniper', 0), 0)
        self.assertEqual(targets[2].hits.get('sniper', 0), 0)
        game.player.gold = 0
        game.player.weapon_upgrades['rifle'] = 2
        game._upgrade_weapon('rifle')
        self.assertEqual(game.player.weapon_upgrades['rifle'], 2)
        self.assertEqual(game.player.gold, 0)

    def test_upgraded_sniper_missile_turns_and_splits_at_each_level(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        game = Game(desktop_controls=True)
        game.player.current_weapon = 'sniper'
        game.player.gold = 200
        for level, blast_damage in enumerate(config.SNIPER_MISSILE_DAMAGE, 1):
            child_damage = blast_damage * config.SNIPER_SUBMISSILE_DAMAGE_MULT
            with self.subTest(level=level):
                game.player.weapon_upgrades['sniper'] = level
                game.player.sniper_shots = 3
                game.bullets.clear()
                game._shoot(10000)
                missile = game.bullets[0]
                enemy = Enemy(config.ENEMY_DEFS[0])
                enemy.x, enemy.y = missile.x + 85, missile.y - 220
                game.enemies = [enemy]
                missile.angle = -28
                game._advance_bullet(missile, 10000)
                self.assertEqual(missile.angle, -21)
                for _ in range(90):
                    if missile.rect().colliderect(enemy.rect()):
                        break
                    game._advance_bullet(missile, 10000)
                self.assertTrue(missile.rect().colliderect(enemy.rect()))
                game._detonate_sniper_missile(missile, 10000)
                self.assertEqual(enemy.hits['sniper'], blast_damage)
                self.assertEqual(len(game.bullets), level)
                self.assertEqual(len({b.angle for b in game.bullets}), level)
                for child in game.bullets:
                    self.assertTrue(child.sniper_submissile)
                    self.assertEqual(child.radius * 2, missile.radius)
                    self.assertEqual(child.damage, child_damage)

    def test_sniper_submissile_leaves_original_target_and_prefers_another_enemy(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        game = Game(desktop_controls=True)
        game.player.current_weapon = 'sniper'
        game.player.weapon_upgrades['sniper'] = 1
        game.player.sniper_shots = 3
        game._shoot(1000)
        missile = game.bullets[0]
        original, other = (Enemy(config.ENEMY_DEFS[0]) for _ in range(2))
        original.x, original.y = 240, 260
        original.max_hp = 20
        other.x, other.y = 360, 300
        other.max_hp = 20
        game.enemies = [original, other]
        missile.x, missile.y, missile.angle = 240, original.rect().bottom, 0
        game._detonate_sniper_missile(missile, 1000, original)
        child = game.bullets[0]
        self.assertGreater(math.cos(math.radians(child.angle - 180)), .99)
        game._advance_bullet(child, 1100)
        self.assertFalse(child.sniper_can_hit_original)
        game._advance_bullet(child, 1117)
        self.assertTrue(child.sniper_left_original)
        self.assertFalse(child.sniper_can_hit_original)
        self.assertLess(child.angle, 180)
        game.enemies.remove(other)
        for now in range(1134, 4000, 17):
            game._advance_bullet(child, now)
            if child.rect().colliderect(original.rect()):
                self.assertTrue(child.sniper_can_hit_original)
                damage_before = original.damage_taken
                game._apply_bullet_passive(original, child, now)
                self.assertAlmostEqual(original.damage_taken - damage_before, child.damage * config.SNIPER_RETURN_DAMAGE_MULT)
                game._apply_bullet_passive(other, child, now)
                self.assertAlmostEqual(other.damage_taken, child.damage)
                break
        else:
            self.fail('The child missile did not turn back into the original target')

    def test_sniper_missiles_load_art_at_output_resolution(self):
        surface = pygame.Surface((400, 400), pygame.SRCALPHA)
        high_res = RenderSurface(surface, (200, 200), (400, 400), (0, 0))
        for flag, size in (('sniper_missile', (75.6, 25.2)), ('sniper_submissile', (37.8, 12.6))):
            bullet = Bullet(100, 100, config.WEAPON_DEFS['sniper'], 'sniper')
            setattr(bullet, flag, True)
            for target, scale in ((surface, 1), (high_res, 2)):
                with self.subTest(flag=flag, scale=scale):
                    pixels = (round(size[0] * scale), round(size[1] * scale))
                    with patch('game_core.entities.image_asset', return_value=pygame.Surface(pixels)) as asset:
                        bullet.draw(target)
                    asset.assert_called_once_with('effects/sniper_upgrade_missile.png', pixels)

    def test_guided_sniper_trail_keeps_the_curve_and_fades_toward_the_tail(self):
        for flag, length in (('sniper_missile', 23), ('sniper_submissile', 17)):
            with self.subTest(flag=flag):
                missile = Bullet(120, 360, config.WEAPON_DEFS['sniper'], 'sniper')
                setattr(missile, flag, True)
                missile.speed = 7
                for _ in range(24):
                    missile.update()
                missile.angle = 90
                for _ in range(8):
                    missile.update()
                self.assertEqual(len(missile.sniper_trail), length)
                old, recent = missile.sniper_trail[1], missile.sniper_trail[-2]
                self.assertNotEqual(old[1], recent[1])
                surface = pygame.Surface((400, 400), pygame.SRCALPHA)
                with patch('game_core.entities.image_asset', return_value=pygame.Surface((1, 1))):
                    missile.draw(surface)
                old_alpha = surface.get_at(old).a
                self.assertGreater(old_alpha, 0)
                self.assertGreater(surface.get_at(recent).a, old_alpha)
                color = surface.get_at(recent)
                self.assertGreater(color.b, color.g)
                self.assertGreater(color.g, color.r)

    def test_shop_number_row_and_keypad_purchase_or_equip(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        game = Game(desktop_controls=True)
        game.player.gold = 100
        game._open_shop()

        def press(key, mod=0, repeat=False):
            game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, repeat=repeat)])

        press(pygame.K_2, pygame.KMOD_LSHIFT)
        self.assertEqual(game.state, GameState.SHOP)
        self.assertNotIn('rifle', game.player.owned_weapons)
        self.assertEqual(game.player.gold, 100)

        press(pygame.K_2)
        self.assertEqual(game.player.current_weapon, 'rifle')
        press(pygame.K_KP6)
        self.assertEqual(game.player.character, 'water')
        press(pygame.K_5)
        self.assertEqual(game.player.character, 'ice')
        gold = game.player.gold
        press(pygame.K_KP6)
        self.assertEqual(game.player.character, 'water')
        self.assertEqual(game.player.gold, gold)

        press(pygame.K_5)
        game.player.gold = 1000
        cost = game._weapon_upgrade_cost('rifle') + game._character_upgrade_cost('water')
        press(pygame.K_2, pygame.KMOD_LSHIFT)
        press(pygame.K_KP6, pygame.KMOD_RSHIFT)
        press(pygame.K_2, pygame.KMOD_LSHIFT, repeat=True)
        self.assertEqual(game.player.weapon_upgrades['rifle'], 1)
        self.assertEqual(game.player.character_upgrades['water'], 1)
        self.assertEqual(game.player.character, 'ice')
        self.assertEqual(game.player.gold, 1000 - cost)

    def test_home_exit_requires_a_fresh_key_hold(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True)
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0)
        release = pygame.event.Event(pygame.KEYUP, key=pygame.K_ESCAPE, mod=0)

        self.assertEqual(game.state, GameState.MENU)
        with patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks:
            self.assertTrue(game.handle_events([press, release]))
            ticks.return_value = 3000
            repeat = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, repeat=True)
            self.assertTrue(game.handle_events([repeat]))
            ticks.return_value = 5000
            self.assertTrue(game.handle_events([]))
            self.assertTrue(game.handle_events([press]))
            self.assertIsNone(game.exit_prompt)
            ticks.return_value = 7000
            self.assertTrue(game.handle_events([pygame.event.Event(pygame.WINDOWFOCUSLOST)]))
            self.assertTrue(game.handle_events([press]))
            ticks.return_value = 7000 + config.EXIT_HOLD_MS - 1
            self.assertTrue(game.handle_events([]))
            ticks.return_value += 1
            self.assertFalse(game.handle_events([]))
        self.assertTrue(game.application_exiting)

    def test_battle_escape_pauses_and_resumes_on_both_platforms(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        escape = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0)
        repeat = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, repeat=True)
        for desktop in (True, False):
            with self.subTest(desktop=desktop):
                game = Game(desktop_controls=desktop, web=not desktop)
                game.state = GameState.BOSS_FIGHT
                game.handle_events([escape, repeat])
                self.assertEqual(game.state, GameState.PAUSED)
                self.assertIsNone(game.exit_prompt)
                game.handle_events([escape])
                self.assertEqual(game.state, GameState.BOSS_FIGHT)

    def test_infinite_background_scrolls_and_restarts_each_round(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True, scroll_campaign_backgrounds=True)
        game._begin_infinite_run(5)
        size = game.bg.get_size()
        start = game.scrolling_background(size)
        self.assertIsNotNone(start)
        with patch.object(game, '_update_playing'):
            for _ in range(config.FPS):
                game.update()
        self.assertLess(game.scrolling_background(size).get_offset()[1], start.get_offset()[1])
        game.background_scroll_ticks = 40 * config.FPS - 1
        game.update()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertEqual(game.scrolling_background(size).get_offset()[1], 0)
        game._kill_boss()
        self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
        self.assertEqual(game.infinite_background_level, 5)
        self.assertEqual(game.level_fade_alpha(), 0)
        with patch.object(config, 'game_ticks', return_value=game.level_transition_end):
            game.update()
        self.assertEqual(game.infinite_background_level, 6)
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        self.assertEqual(game.boss.bdef['campaign_level'], 6)
        self.assertGreater(game.level_fade_in_until, config.game_ticks())
        self.assertGreater(game.scrolling_background(size).get_offset()[1], 0)
        game._kill_boss()
        self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
        self.assertEqual(game.infinite_background_level, 6)
        with patch.object(config, 'game_ticks', return_value=game.level_transition_end):
            game.update()
        self.assertEqual(game.infinite_background_level, 7)
        self.assertEqual(game.background_scroll_ticks, 0)
        self.assertGreater(game.scrolling_background(size).get_offset()[1], 0)

    def test_first_level_background_scrolls_at_constant_speed_until_top(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True, scroll_campaign_backgrounds=True)
        game._start_game('medium')
        size = (480, 360)
        start = game.scrolling_background(size)
        self.assertIsNotNone(start)
        self.assertEqual(start.get_masks()[3], 0)
        with patch.object(game, '_update_playing'):
            for _ in range(config.FPS * 10):
                game.update()
            self.assertEqual(game.scrolling_background(size).get_offset()[1],
                             round(start.get_offset()[1] * 0.75))
            for _ in range(config.FPS * 30 - 1):
                game.update()
            self.assertEqual(game.state, GameState.PLAYING)
            game.update()
        self.assertEqual(game.state, GameState.BOSS_FIGHT)
        top = game.scrolling_background(size)
        self.assertEqual(top.get_offset()[1], 0)
        with patch.object(game, '_update_boss_fight'):
            game.update()
        self.assertIs(game.scrolling_background(size), top)
        for level in range(2, 13):
            with self.subTest(level=level):
                game.state = GameState.PLAYING
                game._start_level(level)
                frame = game.scrolling_background(size)
                boss_on_start = level in (6, 12)
                if boss_on_start:
                    self.assertTrue(game.campaign_boss_intro_active())
                    with patch.object(game, '_level_title_ticks', return_value=game.level_title_until):
                        game.update()
                self.assertEqual(game.state, GameState.BOSS_FIGHT if boss_on_start else GameState.PLAYING)
                self.assertIsNotNone(frame)
                if level == 12:
                    self.assertEqual(frame.get_size(), size)
                    self.assertIs(game.scrolling_background(size), frame)
                    continue
                self.assertEqual(frame.get_offset()[1], start.get_offset()[1])
                update = '_update_boss_fight' if boss_on_start else '_update_playing'
                with patch.object(game, update):
                    for _ in range(config.FPS * 10):
                        game.update()
                    self.assertEqual(game.scrolling_background(size).get_offset()[1],
                                     round(frame.get_offset()[1] * 0.75))
                    if boss_on_start:
                        for _ in range(config.FPS * 30 + 1):
                            game.update()
                        self.assertEqual(game.background_scroll_ticks, 40 * config.FPS)
                        self.assertEqual(game.scrolling_background(size).get_offset()[1], 0)
        game._start_level(1)
        self.assertEqual(game.scrolling_background(size).get_offset(), start.get_offset())

    def test_enemy_entry_reaches_top_margin_with_linear_deceleration(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((1, 1))
        for key, speed in (('goldfish', 0.25), ('shark', 1.0)):
            with self.subTest(enemy=key):
                enemy = Enemy(next(e for e in config.ENEMY_DEFS if e['key'] == key))
                enemy.speed = speed
                steps = []
                for _ in range(math.ceil(Enemy.ENTRY_DURATION_SECONDS * config.FPS)):
                    self.assertLess(enemy.y, 10)
                    previous_y = enemy.y
                    enemy.update()
                    steps.append(enemy.y - previous_y)
                self.assertEqual(enemy.y, 10)
                self.assertAlmostEqual(steps[-1], speed)
                self.assertGreater(steps[0], steps[-1])
                self.assertAlmostEqual(steps[0] - steps[1], steps[-2] - steps[-1])
                enemy.update()
                self.assertAlmostEqual(enemy.y, 10 + speed)

    def test_enemy_projectile_hit_feedback_in_play_and_boss_fight(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)

        for level in (1, 6):
            with self.subTest(level=level):
                game._start_game('medium')
                game._start_level(level)
                update = game._update_boss_fight if game.boss else game._update_playing
                hp = game.player_hp
                now = game.last_spawn_time = config.game_ticks()
                game.player_invincible_until = now + 1
                x, y = game.player.rect().center
                with patch('game_core.game.play_sound') as sound:
                    game.enemy_projectiles = [BossProjectile(x, y, 0, 0)]
                    update(now)
                    self.assertEqual(game.player_hp, hp)
                    sound.assert_not_called()

                    game.enemy_projectiles = [BossProjectile(x, y, 0, 0)]
                    update(now + 1)
                    self.assertEqual(game.player_hp, hp - 1)
                    sound.assert_called_once_with('player_hit')
                    self.assertEqual(game.player_hit_impact[1], (x, y))

    def test_boss_hit_feedback_requires_damage_and_survives_defeat(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game.player_invincible_until = 1500

        with patch('game_core.game.play_sound') as sound, patch.object(pygame.time, 'get_ticks', return_value=100):
            game._damage_player(1400, 1, 'blocked', hit_feedback=True)
            self.assertIsNone(game.player_hit_impact)
            game._damage_player(1500, 1, 'ordinary enemy')
            self.assertIsNone(game.player_hit_impact)
            sound.assert_not_called()

            now = game.player_invincible_until
            center = game.player.rect().center
            self.assertTrue(game._damage_player(now, game.player_hp, 'boss', hit_feedback=True))
            self.assertEqual(game.player_hit_impact, (100, center))
            sound.assert_any_call('player_hit')

            surface = pygame.Surface((200, 200), pygame.SRCALPHA)
            with patch.object(config, 'SCR', RenderSurface(surface, (200, 200), (200, 200), (0, 0))):
                game.player_hit_impact = (100, (100, 100))
                game._draw_player_hit_impact()
                self.assertGreater(surface.get_at((100, 100)).a, 0)
                with patch.object(pygame.time, 'get_ticks', return_value=480):
                    game._draw_player_hit_impact()
                self.assertIsNone(game.player_hit_impact)

    def test_boss_defeat_clears_explosions_from_level_transition(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game._trigger_boss()
        game._spawn_hit_effect(game.boss.x, game.boss.y, (255, 200, 50), heavy=True)
        enemy = Enemy(config.ENEMY_DEFS[0])
        enemy.y = 150
        game.enemies.append(enemy)
        center = enemy.rect().center

        game._kill_boss()

        self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
        self.assertFalse(game.explosions)
        self.assertFalse(game.enemies)
        sparks = game.particles[-1].particles
        self.assertTrue(sparks)
        self.assertTrue(all((spark['x'], spark['y']) == center for spark in sparks))
        life = sparks[0]['life']
        with patch.object(config, 'game_ticks', return_value=game.level_transition_end - 1):
            game.update()
        self.assertEqual(sparks[0]['life'], life - 1)
        self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
        self.assertEqual(game.player.gold, config.CAMPAIGN_REWARDS[0])

    def test_campaign_boss_waits_for_level_card(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        for level in (6, 12):
            for web in (False, True):
                with self.subTest(level=level, web=web):
                    game = Game(desktop_controls=True, web=web)
                    with patch.object(game, '_level_title_ticks', return_value=1000):
                        game._start_game('medium', level)
                    with patch.object(game, '_level_title_ticks', return_value=game.level_title_until - 1):
                        game.update()
                        self.assertIsNone(game.boss)
                    with patch.object(game, '_level_title_ticks', return_value=game.level_title_until):
                        game.update()
                        self.assertEqual(game.state, GameState.BOSS_FIGHT)
                        self.assertIsNotNone(game.boss)

    def test_level_clear_fades_to_next_level_card(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((480, 720))
        config.update_mobile_view((480, 720))
        game = Game()
        game._start_game('medium', 8)
        with patch.object(config, 'game_ticks', return_value=1000):
            game._level_complete()
        deadline = game.level_transition_end
        with patch.object(config, 'game_ticks', return_value=1000 + BOSS_CLEAR_DELAY_MS - 1):
            self.assertEqual(game.level_fade_alpha(), 0)
            game.update()
            self.assertEqual(game.state, GameState.LEVEL_TRANSITION)
            self.assertEqual(game.current_level, 8)
        with patch.object(config, 'game_ticks', return_value=deadline - 1), \
                patch.object(game, '_draw_scrim') as scrim, \
                patch.object(game, '_draw_text_fit') as draw_text:
            game.draw()
            self.assertGreater(scrim.call_args.args[0], 240)
            self.assertNotIn('关卡通过', [call.args[0] for call in draw_text.call_args_list])
        with patch.object(config, 'game_ticks', return_value=deadline):
            game.update()
            self.assertEqual(game.current_level, 9)
            self.assertGreater(game.level_title_until, deadline)
        title_end = game.level_title_until
        fade_ms = game.level_fade_in_until - (title_end - 3000)
        with patch.object(game, '_level_title_ticks', return_value=title_end - fade_ms):
            self.assertEqual(game.level_fade_alpha(), 0)
        with patch.object(game, '_level_title_ticks', return_value=title_end - fade_ms // 2):
            self.assertGreater(game.level_fade_alpha(), 0)
            self.assertLess(game.level_fade_alpha(), 255)
        with patch.object(game, '_level_title_ticks', return_value=title_end):
            self.assertEqual(game.level_fade_alpha(), 255)
            with patch.object(game, '_draw_scrim') as scrim:
                game.draw()
                scrim.assert_called_with(255, (0, 0, 0))
        with patch.object(game, '_level_title_ticks', return_value=title_end + fade_ms // 2):
            self.assertGreater(game.level_fade_alpha(), 0)
            self.assertLess(game.level_fade_alpha(), 255)
        with patch.object(game, '_level_title_ticks', return_value=title_end + fade_ms):
            self.assertEqual(game.level_fade_alpha(), 0)

    def test_enemy_entry_halves_direct_and_burn_damage(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((1, 1))
        definition = next(e for e in config.ENEMY_DEFS if e['key'] == 'goldfish')

        for max_hp in (None, 3):
            enemy = Enemy(definition)
            enemy.max_hp = max_hp
            for y, expected in ((-enemy.h, 0), (-1, 0.5), (9, 0.5), (10, 1)):
                with self.subTest(max_hp=max_hp, y=y):
                    enemy.y = y
                    enemy.hits.clear()
                    enemy.damage_taken = 0
                    enemy.hit_by('pistol')
                    damage = enemy.hits.get('pistol', 0) if max_hp is None else enemy.damage_taken
                    self.assertEqual(damage, expected)

        enemy.burning = enemy.burn_damage = True
        enemy.speed = 0
        for now, y, expected in ((500, 9, 0.5), (1000, 10, 1.5)):
            enemy.y = y
            with patch.object(config, 'game_ticks', return_value=now):
                enemy.update()
            self.assertEqual(enemy.burn_hits, expected)

    def test_invincible_contact_does_not_start_enemy_cooldown(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        enemy = Enemy(next(e for e in config.ENEMY_DEFS if e['key'] == 'goldfish'))
        enemy.x, enemy.y = game.player.x, game.player.rect().top
        game.enemies = [enemy]
        hp = game.player_hp
        game.player_invincible_until = 1500

        game._damage_player_on_contacts(1000)
        self.assertEqual(game.player_hp, hp)
        game._damage_player_on_contacts(1500)
        self.assertEqual(game.player_hp, hp - 1)
        game._damage_player_on_contacts(2300)
        self.assertEqual(game.player_hp, hp - 1)

    def test_body_contacts_show_impact_and_play_sound(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        for is_boss in (False, True):
            with self.subTest(is_boss=is_boss):
                game = Game(desktop_controls=True)
                game._start_game('medium')
                if is_boss:
                    target = game.boss = game._make_boss(config.BOSS_DEFS[0])
                else:
                    target = Enemy(config.ENEMY_DEFS[0])
                    game.enemies = [target]
                target.x, target.y = game.player.x, game.player.rect().top
                point = game.player.rect().clip(target.rect()).center

                with patch('game_core.game.play_sound') as sound:
                    game._damage_player_on_contacts(1000)
                    game._damage_player_on_contacts(1001)
                sound.assert_called_once_with('player_hit')
                self.assertEqual([(e.x, e.y) for e in game.explosions], [point])

    def test_boss_bullet_hit_feedback_requires_damage(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game._start_level(6)
        game._trigger_boss()
        now = config.game_ticks()
        game.last_spawn_time = now
        boss = game.boss
        hp = boss.hp

        for vulnerable in (False, True):
            with self.subTest(vulnerable=vulnerable):
                boss.y = Enemy.ENTRY_DAMAGE_Y if vulnerable else Enemy.ENTRY_DAMAGE_Y - 1
                bullet = Bullet(boss.x, boss.rect().centery, config.WEAPON_DEFS['pistol'], 'pistol')
                game.bullets = [bullet]
                with patch.object(boss, 'update'), patch.object(bullet, 'update'), \
                        patch.object(game, '_spawn_hit_effect') as effect, \
                        patch('game_core.game.play_sound') as sound:
                    game._update_boss_fight(now)
                self.assertNotIn(bullet, game.bullets)
                self.assertEqual(boss.hp < hp, vulnerable)
                self.assertEqual(effect.called, vulnerable)
                self.assertEqual(any(call.args == ('hit',) for call in sound.call_args_list), vulnerable)

    def test_desktop_shortcuts_match_battle_keycaps_and_pause_actions(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True)

        def press(key):
            event = pygame.event.Event(pygame.KEYDOWN, key=key, mod=0)
            self.assertTrue(game.handle_events([event]))

        press(pygame.K_5)
        self.assertTrue(game.infinite_mode)
        game.level_title_until = 0
        press(pygame.K_F2)
        self.assertEqual(game.player.current_weapon, 'rifle')
        press(pygame.K_1)
        self.assertEqual(game.player.character, 'ice')
        auto_fire = game.mobile_controls.auto_fire
        press(pygame.K_t)
        self.assertNotEqual(game.mobile_controls.auto_fire, auto_fire)

        with patch.object(game, '_draw_keycap', wraps=game._draw_keycap) as draw_keycap:
            game.draw()
        drawn_keys = {call.args[0] for call in draw_keycap.call_args_list}
        self.assertTrue({pygame.K_F2, pygame.K_1, pygame.K_t, pygame.K_b, pygame.K_h} <= drawn_keys)

        press(pygame.K_b)
        self.assertEqual(game.state, GameState.SHOP)
        press(pygame.K_b)
        self.assertEqual(game.state, GameState.PLAYING)
        press(pygame.K_h)
        self.assertEqual(game.state, GameState.PAUSED)
        press(pygame.K_RETURN)
        self.assertEqual(game.state, GameState.PLAYING)
        press(pygame.K_h)
        press(pygame.K_n)
        self.assertIsNone(game.exit_prompt)
        press(pygame.K_ESCAPE)
        self.assertEqual(game.state, GameState.PLAYING)
        game.handle_events([pygame.event.Event(pygame.KEYUP, key=pygame.K_n)])
        press(pygame.K_h)
        with patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks:
            press(pygame.K_n)
            ticks.return_value += config.EXIT_HOLD_MS - 1
            self.assertTrue(game.handle_events([]))
            self.assertEqual(game.state, GameState.PAUSED)
            ticks.return_value += 1
            self.assertTrue(game.handle_events([]))
        self.assertEqual(game.state, GameState.MENU)

    def test_infinite_fps_is_inside_status_panel_beside_elapsed_time(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True)
        game._begin_infinite_run()
        game._player_defeated('test')
        game._continue_infinite()
        game.state = GameState.PLAYING
        game.level_title_until = 0
        game.score = 150

        with patch.object(game, '_draw_text_fit', wraps=game._draw_text_fit) as draw_text:
            game.draw()
        score_label = next(call for call in draw_text.call_args_list if call.args[0] == '积分')
        score = next(call for call in draw_text.call_args_list
                     if call.args[:2] == ('150', game.font_countdown))
        deaths = next(call for call in draw_text.call_args_list if call.args[0] == '死亡次数 1')
        self.assertEqual(score_label.args[3].left, 17)
        self.assertEqual(score_label.args[3].right, score.args[3].left)
        self.assertEqual(score.args[3].centery, deaths.args[3].centery)
        self.assertLessEqual(score.args[3].right, deaths.args[3].left)
        self.assertEqual(deaths.kwargs['align'], 'right')
        fps = next(call for call in draw_text.call_args_list if call.args[0].startswith('FPS '))
        elapsed = next(call for call in draw_text.call_args_list
                       if call.args[1] is game.font_countdown and ':' in call.args[0])
        fps_rect, elapsed_rect = fps.args[3], elapsed.args[3]
        self.assertTrue(pygame.Rect(8, 8, 162, 110).contains(fps_rect))
        self.assertEqual(fps_rect.centery, elapsed_rect.centery)
        self.assertGreater(fps_rect.left, elapsed_rect.right)
        self.assertEqual(fps.kwargs['align'], 'right')

    def test_desktop_battle_controls_draw_and_respond_to_mouse(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game.level_title_until = 0

        for infinite_mode in (False, True):
            with patch.object(game, 'infinite_mode', infinite_mode):
                for action, (_, y), radius, _, _ in game.mobile_controls._buttons(game):
                    if action.startswith('weapon:'):
                        self.assertGreaterEqual(y - radius, game.hud_diagnostics_y + 8)

        with patch.object(game.mobile_controls, 'draw', wraps=game.mobile_controls.draw) as draw, \
                patch.object(game, '_draw_button', wraps=game._draw_button) as draw_button:
            game.draw()
        draw.assert_called_once()
        self.assertEqual(draw_button.call_args_list[0].args[0], '-')

        def click(position, event_type=pygame.MOUSEBUTTONDOWN):
            pos = _battle_window_point(game, position)
            game.handle_events([pygame.event.Event(event_type, button=1, pos=pos)])

        buttons = {action: center for action, center, *_ in game.mobile_controls._buttons(game)}
        self.assertTrue({'attack', 'skill1', 'skill2', 'laser', 'dart'}.isdisjoint(buttons))
        game.desktop_controls = False
        web_buttons = {action: center for action, center, *_ in game.mobile_controls._buttons(game)}
        game.desktop_controls = True
        for prefix in ('weapon:', 'character:'):
            desktop = [center for action, center in buttons.items() if action.startswith(prefix)]
            web = [center for action, center in web_buttons.items() if action.startswith(prefix)]
            self.assertEqual(len(desktop), 4)
            self.assertEqual(len({x for x, _ in desktop}), 1)
            self.assertEqual(len({x for x, _ in web}), 2)
            self.assertLess(desktop[1][1] - desktop[0][1], web[2][1] - web[0][1])
        left, health, right = game._hud_controls()
        click(right.center)
        self.assertEqual(game.current_level, 2)
        game.level_title_until = 0
        click(left.center)
        self.assertEqual(game.current_level, 1)
        game.level_title_until = 0
        click(health.center)
        self.assertEqual(game.player.rage_until, 0)
        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p, mod=pygame.KMOD_CTRL)])
        self.assertEqual(game.player.rage_until, 0)
        self.assertEqual(game.rage_banner_until, 0)

        joystick = (40, config.SCREEN_HEIGHT - 70)
        click(joystick)
        click((joystick[0] + 30, joystick[1]), pygame.MOUSEMOTION)
        self.assertEqual(game.mobile_controls.axis, (0.0, 0.0))
        click(joystick, pygame.MOUSEBUTTONUP)
        self.assertEqual(game.mobile_controls.axis, (0.0, 0.0))

        self.assertTrue(game._mobile_fire_active())
        click(buttons['auto_fire'])
        self.assertFalse(game._mobile_fire_active())
        click(buttons['shop'])
        self.assertEqual(game.state, GameState.SHOP)
        click(game._mobile_shop_rects()['close'].center)
        self.assertEqual(game.state, GameState.PLAYING)
        click(buttons['pause'])
        self.assertEqual(game.state, GameState.PAUSED)
        click(game._choice_rects()[0].center)
        self.assertEqual(game.state, GameState.PLAYING)
        game.player.owned_weapons.append('rifle')
        game.last_switch_time = -10000
        click(buttons['weapon:rifle'])
        self.assertEqual(game.player.current_weapon, 'rifle')

    def test_desktop_skill_status_tracks_cooldown_and_character(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game.level_title_until = 0

        def labels_at(now):
            with patch.object(config, 'game_ticks', return_value=now), \
                    patch.object(game, '_draw_text_fit', wraps=game._draw_text_fit) as draw_text:
                game.draw()
            return [call.args[0] for call in draw_text.call_args_list]

        self.assertIn('就绪', labels_at(1000))
        with patch.object(config, 'game_ticks', return_value=1000):
            game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_k, mod=0)])
        end = game.player.skill_cooldowns['fisher_grenade']
        self.assertIn('1s', labels_at(end - 500))
        self.assertIn('就绪', labels_at(end))

        game.player.character = 'radiation'
        labels = labels_at(end)
        self.assertNotIn('手榴弹', labels)
        self.assertTrue({'闪电链', '磁暴', '辐射激光', '飞镖'}.issubset(labels))

    def test_keyboard_moves_and_fires_in_campaign_and_boss_fight(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game.level_title_until = 0
        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t, mod=0)])
        for boss_fight in (False, True):
            with self.subTest(boss_fight=boss_fight):
                if boss_fight:
                    game._start_level(6)
                    game.level_title_until = 0
                    game._trigger_boss()
                    self.assertEqual(game.state, GameState.BOSS_FIGHT)
                now = config.game_ticks() + 1000
                update = game._update_boss_fight if boss_fight else game._update_playing
                x, y = game.player.x, game.player.y
                with patch('pygame.key.get_pressed', return_value={pygame.K_w: True, pygame.K_a: True}), \
                        patch.object(game, '_shoot') as shoot:
                    update(now)
                    shoot.assert_not_called()
                self.assertLess(game.player.x, x)
                self.assertLess(game.player.y, y)
                x, y = game.player.x, game.player.y
                with patch('pygame.key.get_pressed', return_value={
                        pygame.K_j: True, pygame.K_s: True, pygame.K_d: True}), \
                        patch.object(game, '_shoot') as shoot:
                    update(now)
                    shoot.assert_called_once_with(now, game.player)
                self.assertGreater(game.player.x, x)
                self.assertGreater(game.player.y, y)

        game.player.character = 'radiation'
        from game_core.entities import Enemy
        nearby = Enemy(config.ENEMY_DEFS[0])
        nearby.x, nearby.y = game.player.x, game.player.y - 100
        game.enemies.append(nearby)
        game.handle_events([
            pygame.event.Event(pygame.KEYDOWN, key=key, mod=0)
            for key in (pygame.K_k, pygame.K_l, pygame.K_r)
        ])
        self.assertTrue(game.lightnings)
        self.assertTrue(game.magnetic_storms)
        self.assertTrue(game.dart_shields)

    def test_desktop_radiation_accepts_both_keys_for_each_skill(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        for infinite in (False, True):
            for laser, dart in ((pygame.K_SPACE, pygame.K_r), (pygame.K_u, pygame.K_i)):
                with self.subTest(infinite=infinite, laser=laser, dart=dart):
                    game = Game(desktop_controls=True)
                    if infinite:
                        game._begin_infinite_run()
                    else:
                        game._start_game('medium')
                    game.level_title_until = 0
                    game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=key, mod=0)
                                        for key in (laser, dart)])
                    self.assertFalse(game.radiation_lasers or game.dart_shields)

                    game.player.character = 'radiation'
                    game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=laser, mod=0)])
                    self.assertEqual(len(game.radiation_lasers), 1)
                    self.assertFalse(game.dart_shields)
                    game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=dart, mod=0)])
                    self.assertEqual(len(game.dart_shields), 1)

    def test_movement_refreshes_direction_between_updates_after_cast(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 540))
        config.update_mobile_view((960, 540))
        for boss_fight in (False, True):
            with self.subTest(boss_fight=boss_fight):
                game = Game(desktop_controls=True)
                game._start_game('medium')
                game.level_title_until = 0
                if boss_fight:
                    game._start_level(6)
                    game.level_title_until = 0
                    game._trigger_boss()
                game.player.character = 'radiation'
                game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_l, mod=0)])
                self.assertTrue(game.magnetic_storms)
                update = game._update_boss_fight if boss_fight else game._update_playing
                now = config.game_ticks()
                keys = {pygame.K_a: True}

                def pump():
                    keys.clear()
                    keys.update(pending_keys)

                positions = [game.player.x]
                with patch('pygame.event.pump', side_effect=pump), \
                        patch('pygame.key.get_pressed', return_value=keys):
                    for pending_keys in ({pygame.K_a: True}, {pygame.K_d: True}, {}, {}):
                        update(now)
                        positions.append(game.player.x)

                start, left, right, released, idle = positions
                self.assertLess(left, start)
                self.assertEqual((released, idle), (right, right))
                self.assertGreater(right, left)

    def test_desktop_entry_opens_home_then_campaign_with_one_player(self):
        from online.client.integrated import LAN
        from online.client.native import NativeTransport

        selections = []
        played = []
        exit_frames = []
        homes = []
        draw = Game.draw
        draw_home = LAN.draw_home

        def record_home(client, game, events, window, **options):
            homes.append(game.state)
            return draw_home(client, game, events, window, **options)

        def record_frame(game, *args, **kwargs):
            if game.state == GameState.DIFFICULTY_SELECT:
                selections.append(game.selected_level)
            else:
                self.assertEqual(game.state, GameState.PLAYING)
                played.append((game.current_level, game.difficulty.name, len(game.players), game.desktop_controls))
                exit_frames.append(game.confirming_application_exit)
            self.assertIsInstance(config.SCR, RenderSurface)
            return draw(game, *args, **kwargs)

        keys = (pygame.K_RETURN, None, pygame.K_ESCAPE, pygame.K_1, pygame.K_RIGHT, pygame.K_s,
                pygame.K_2, pygame.K_RETURN)
        events = [[pygame.event.Event(pygame.KEYDOWN, key=key, mod=0)] if key else [] for key in keys]
        times = list(range(0, 20 * len(events), 20))
        events += [[pygame.event.Event(pygame.QUIT)], [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n)], [], []]
        times += [200, 220, 220 + config.EXIT_HOLD_MS - 1, 220 + config.EXIT_HOLD_MS]

        def next_events():
            ticks.return_value = times.pop(0)
            return events.pop(0)

        with patch.object(config, 'campaign_time_ms', None), \
                patch.object(NativeTransport, 'start_host'), \
                patch.object(LAN, 'draw_home', record_home), \
                patch.object(Game, 'draw', record_frame), \
                patch.object(pygame.time, 'get_ticks', return_value=0) as ticks, \
                patch('pygame.event.get', side_effect=next_events):
            main()

        self.assertEqual(homes, [GameState.MENU, GameState.MENU])
        self.assertEqual(selections, [1, 2, 5, 5])
        self.assertEqual(played, [(5, '中等', 1, True)] * 4)
        self.assertEqual(exit_frames, [False, True, True, True])

    def test_radiation_lightning_strikes_three_nearest_five_times_in_both_modes(self):
        from game_core.entities import Enemy
        from online.adapters.snapshot import SCHEMA

        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        self.assertIn('enhanced', SCHEMA['Lightning'])
        self.assertIn('owner', SCHEMA['Lightning'])
        self.assertAlmostEqual(config.SKILL_DAMAGE['lightning'], 2.0)

        for infinite in (False, True):
            with self.subTest(infinite=infinite):
                config.campaign_time_ms = 10000
                game = Game(desktop_controls=True)
                if infinite:
                    game._begin_infinite_run()
                else:
                    game._start_game('medium')
                game.player.character = 'radiation'
                game.player.owned_characters.append('radiation')
                game.player.x, game.player.y = 480, 620

                # 7 enemies ranging from near to far (> 280px away)
                positions = [(480, 500), (420, 460), (560, 440), (480, 320), (350, 220), (160, 120), (880, 60)]
                enemies = []
                for x, y in positions:
                    enemy = Enemy(config.ENEMY_DEFS[0])
                    enemy.x, enemy.y, enemy.max_hp = x, y, 50
                    enemies.append(enemy)
                game.enemies.extend(enemies)

                k_skill = config.CHARACTER_DEFS['radiation'].skills[0]
                game._activate_skill(k_skill, game.player)
                self.assertEqual(len(game.lightnings), 1)
                first = game.lightnings[0]
                self.assertTrue(first.enhanced)
                self.assertIs(first.owner, game.player)
                self.assertEqual((first.start_x, first.start_y), (game.player.x, game.player.y))
                self.assertAlmostEqual(first.damage, 2.0)
                self.assertEqual(first.targets, enemies[:3])
                self.assertEqual(len(game.radiation_lightning_bursts), 1)
                self.assertEqual(game.radiation_lightning_bursts[0]['remaining'], 4)

                plain = pygame.Surface((960, 720))
                hi = RenderSurface(pygame.Surface((960, 720), pygame.SRCALPHA), (960, 720), (960, 720), (0, 0),
                                   desktop_ui=True)
                for age in (0, 30, 55, 250, 480, 619):
                    config.campaign_time_ms = 10000 + age
                    first.draw(plain)
                    first.draw(hi)

                # Moving during an active bolt drags the caster ring with the player
                game.player.x, game.player.y = 700, 580
                config.campaign_time_ms = 10100
                with patch('game_core.entities.skill_sprite') as sprite_mock:
                    first.draw(hi)
                ring_call = next(c for c in sprite_mock.call_args_list if c.args[1] == 'emp-burst-ring')
                self.assertEqual(ring_call.args[2], (700, 580))

                game.player.x, game.player.y = 480, 620
                for step, strike_time in enumerate((10800, 11600, 12400, 13200), start=2):
                    config.campaign_time_ms = strike_time - 1
                    game._update_radiation_lightnings(strike_time - 1)
                    self.assertEqual(len(game.lightnings), step - 1)

                    if step == 2:
                        game.player.x, game.player.y = 600, 620
                    config.campaign_time_ms = strike_time
                    game._update_radiation_lightnings(strike_time)
                    self.assertEqual(len(game.lightnings), step)
                    bolt = game.lightnings[-1]
                    self.assertTrue(bolt.enhanced)
                    self.assertEqual(len(bolt.targets), 3)
                    if step == 2:
                        self.assertEqual((bolt.start_x, bolt.start_y), (600, 620))

                self.assertFalse(game.radiation_lightning_bursts)

                config.campaign_time_ms = 16000
                game._update_radiation_lightnings(16000)
                self.assertEqual(len(game.lightnings), 5)

    def test_gun_bullets_slower_by_ten_percent_without_changing_fire_rate(self):
        import math

        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        config.campaign_time_ms = 10000

        # Base Bullet constructor remains unchanged for run_gun
        base = Bullet(0, 0, config.WEAPON_DEFS['pistol'], 'pistol')
        self.assertAlmostEqual(base.speed, config.WEAPON_DEFS['pistol'].speed * 0.8)

        for infinite in (False, True):
            with self.subTest(infinite=infinite):
                game = Game(desktop_controls=True)
                if infinite:
                    game._begin_infinite_run()
                else:
                    game._start_game('medium')
                game.player.gold = 999
                for key, wdef in config.WEAPON_DEFS.items():
                    game.player.current_weapon = key
                    game.bullets.clear()
                    self.assertTrue(game._shoot(10000, game.player))
                    self.assertTrue(game.bullets)
                    expected_speed = wdef.speed * 0.8 * 0.9
                    for bullet in game.bullets:
                        self.assertAlmostEqual(bullet.speed, expected_speed)
                    expected_gap = wdef.fire_rate
                    game.player.last_shot_time = 10000
                    self.assertFalse(game.player.can_shoot(10000 + expected_gap - 1))
                    self.assertTrue(game.player.can_shoot(10000 + expected_gap))

    def test_tab_peeks_pause_screen_while_held_and_closes_on_release(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        pygame.display.set_mode((960, 720))
        game = Game(desktop_controls=True)
        game._start_game('medium')
        game.state = GameState.PLAYING
        game.level_title_until = 0
        self.assertFalse(getattr(game, 'stats_peek', False))

        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0)])
        self.assertTrue(game.stats_peek)
        self.assertEqual(game.state, GameState.PLAYING)

        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0, repeat=True)])
        self.assertTrue(game.stats_peek)

        game.handle_events([pygame.event.Event(pygame.KEYUP, key=pygame.K_TAB, mod=0)])
        self.assertFalse(game.stats_peek)
        self.assertEqual(game.state, GameState.PLAYING)

        game.handle_events([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0)])
        self.assertTrue(game.stats_peek)
        game.handle_events([pygame.event.Event(pygame.WINDOWFOCUSLOST)])
        self.assertFalse(game.stats_peek)
