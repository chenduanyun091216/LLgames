"""Regression coverage for minion bursts, control, group combat and display."""
import json
import math
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.entities import Bullet, Enemy
from game_core.game import Game
from game_core.ocean_skills import OceanSkillShot, draw_ocean_blindness, make_ocean_shots
from game_core.render import RenderSurface
from online.adapters.core_adapter import OnlineGame
from online.adapters.presentation import Presentation


ENEMIES = {definition['key']: definition for definition in config.ENEMY_DEFS}


class MinionUpgradeTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((1, 1))
        self.enterContext(patch.dict(vars(config)))
        config.campaign_time_ms = 10000
        config.update_mobile_view((960, 720))
        config.SCR = pygame.Surface((960, 720))
        self.enterContext(patch('game_core.game.play_sound'))
        self.enterContext(patch('game_core.entities.play_sound'))

    def game(self, level):
        game = Game(desktop_controls=False)
        game._start_game('medium', level)
        game.last_spawn_time = 100000
        game.temple_rifts_at = math.inf
        game.mobile_controls.auto_fire = False
        game.player.x, game.player.y = 460, 420
        return game

    def enemy(self, game, key, x=460, y=140):
        enemy = Enemy(ENEMIES[key])
        enemy.x, enemy.y, enemy.speed = x, y, 0
        enemy.max_hp = 8
        enemy.last_attack_time, enemy.attack_interval = 0, 1000
        game.enemies.append(enemy)
        return enemy

    def release(self, game, enemy):
        start = config.game_ticks()
        game._update_enemies(start, [])
        self.assertGreater(enemy.special_attack_at, start, enemy.edef['key'])
        config.campaign_time_ms = enemy.special_attack_at
        game._update_enemies(config.game_ticks(), [])
        return config.game_ticks()

    def shot(self, game, effect, *, angle=0):
        player = game.player
        config.campaign_time_ms = 10000
        shot = OceanSkillShot(player.x, player.y - 2, angle, 6, 'straight', 'bubble',
                              (114, 230, 255), effect=effect)
        game.enemy_projectiles.append(shot)
        game._update_enemy_projectiles(config.game_ticks(), [])
        return shot

    def test_bursts_retarget_the_requested_species_and_water_arrows_stay_in_lane(self):
        specifications = [('crab', 2, 2, True), ('crab_red', 4, 2, True), ('lobster', 4, 2, False),
                          ('mantis_shrimp', 5, 2, True), ('seahorse', 2, 3, False),
                          ('ancient_ray', 10, 3, False), ('ancient_seahorse', 10, 3, True)]
        for key, level, count, retarget in specifications:
            with self.subTest(key=key):
                config.campaign_time_ms = 10000
                game = self.game(level)
                enemy = self.enemy(game, key)
                release = self.release(game, enemy)
                self.assertEqual(len(game.enemy_projectiles), 1)
                game.player.x += 125
                config.campaign_time_ms = release + 30
                game._update_enemies(config.game_ticks(), [])
                self.assertEqual(len(game.enemy_projectiles), 1)
                for _ in range(count - 1):
                    config.campaign_time_ms = enemy.ocean_burst_at
                    game._update_enemies(config.game_ticks(), [])
                self.assertEqual(len(game.enemy_projectiles), count)
                first, last = game.enemy_projectiles[0], game.enemy_projectiles[-1]
                self.assertGreater(last.spawn_time - first.spawn_time, 100)
                angle = math.degrees(math.atan2(game.player.x - last.x, game.player.y - last.y))
                self.assertAlmostEqual(last.angle, angle if retarget else first.angle, delta=1)

    def test_retentions_lock_movement_for_exact_duration_and_pink_ink_allows_shooting(self):
        for effect, duration in (('bubble', 2000), ('pink_ink', 3000)):
            with self.subTest(effect=effect):
                game = self.game(5)
                x = game.player.x
                self.shot(game, effect)
                self.assertEqual(game.player_hp, game.max_player_hp - 1)
                self.assertTrue(game.player.ocean_move_locked(10000 + duration - 1))
                game.mobile_controls.axis = (1, 0)
                game.mobile_controls.auto_fire = True
                config.campaign_time_ms = 10000 + duration - 1
                game.update()
                self.assertEqual(game.player.x, x)
                self.assertTrue(game.bullets)
                config.campaign_time_ms += 1
                game.update()
                self.assertGreater(game.player.x, x)
                self.assertIsNone(game.player.ocean_grip)

    def test_goldfish_bubble_encloses_the_rendered_character_and_keeps_it_visible(self):
        for viewport, density, visual_scale in (((960, 720), 1, 1.25), ((390, 844), 2, 1.6)):
            with self.subTest(viewport=viewport, density=density):
                config.update_mobile_view(viewport)
                game = self.game(5)
                player = game.player
                player.x = player.y = 150
                player.breath_start_time = 9000
                shot = self.shot(game, 'bubble')
                self.assertNotIn(shot, game.enemy_projectiles)
                self.assertEqual(player.ocean_grip, 'bubble')

                def frame(grip):
                    pixels = pygame.Surface((300 * density, 300 * density), pygame.SRCALPHA)
                    target = pixels if density == 1 else RenderSurface(pixels, (300, 300), pixels.get_size(), (0, 0))
                    with patch.object(player, 'ocean_grip', grip):
                        player.draw(target, visual_scale=visual_scale)
                    return pixels

                bare, trapped = frame(None), frame('bubble')
                pose = bare.get_bounding_rect(min_alpha=128)
                shell = trapped.get_bounding_rect(min_alpha=128)
                for corner in (pose.topleft, pose.topright, pose.bottomleft, pose.bottomright):
                    self.assertLess(math.dist(shell.center, corner), min(shell.size) / 2 - 2 * density)
                original, visible = bare.get_at(pose.center), trapped.get_at(pose.center)
                self.assertGreater(original.a, 220)
                self.assertLessEqual(max(abs(a - b) for a, b in zip(original[:3], visible[:3])), 28)

                config.campaign_time_ms = player.ocean_grip_until
                self.assertEqual(frame('bubble').get_bounding_rect(), frame(None).get_bounding_rect())

    def test_slime_transports_the_player_along_original_heading_until_an_edge(self):
        game = self.game(5)
        self.shot(game, 'slime', angle=68)
        first_x, first_y = game.player.x, game.player.y
        self.assertTrue(game.player.ocean_move_locked(config.game_ticks()))
        dx, dy = game.player.ocean_push
        for i in range(1, 120):
            config.campaign_time_ms = 10000 + i * 17
            game._advance_ocean_grips(config.game_ticks())
            if game.player.ocean_push is None:
                break
            self.assertAlmostEqual((game.player.x - first_x) / dx, (game.player.y - first_y) / dy)
        right = game.player.horizontal_limits(game._horizontal_actor_scale(game.player))[1]
        bottom = game.player.bottom_limit(game._player_visual_scale(game.player))
        self.assertTrue(game.player.x == right or game.player.y == bottom)
        self.assertFalse(game.player.ocean_move_locked(config.game_ticks()))

    def test_pearl_breaks_into_four_live_fragments_and_electric_ring_grows(self):
        game = self.game(5)
        pearl = OceanSkillShot(460, 329, 0, 5., 'pearl', 'pearl', (255, 224, 180), effect='shatter')
        pearl.travel = 40
        game.enemy_projectiles.append(pearl)
        for _ in range(20):
            game._update_enemy_projectiles(config.game_ticks(), [])
            config.campaign_time_ms += 17
            if pearl not in game.enemy_projectiles:
                break
        self.assertEqual(len(game.enemy_projectiles), 4)
        self.assertEqual({shot.shape for shot in game.enemy_projectiles}, {'pearl_shard'})
        self.assertEqual(len({shot.angle for shot in game.enemy_projectiles}), 4)
        fragment = min(game.enemy_projectiles, key=lambda shot: abs(shot.angle))
        for _ in range(48):
            fragment.update()
        self.assertGreater(fragment.travel, 207)
        self.assertTrue(fragment.alive)
        enemy = self.enemy(game, 'jellyfish')
        ring, = make_ocean_shots(enemy, config.OCEAN_WAVE_SKILLS['jellyfish'])
        radius = ring.r
        for _ in range(48):
            ring.update()
            config.campaign_time_ms += 17
        self.assertGreater(ring.r, radius * 1.5)

    def test_elite_rushes_are_diagonal_and_end_in_a_short_range_attack(self):
        for key, shape in (('octopus', 'tentacle'), ('shark', 'bite')):
            with self.subTest(key=key):
                config.campaign_time_ms = 10000
                game = self.game(5)
                game.player.x, game.player.y = 570, 405
                enemy = self.enemy(game, key, x=300, y=210)
                now = config.game_ticks()
                game._update_enemies(now, [])
                locked_position, locked_aim = enemy.ocean_dash_target, enemy.special_aim
                self.assertIsNotNone(locked_position)
                game.player.x = 170
                config.campaign_time_ms = enemy.special_attack_at
                game._update_enemies(config.game_ticks(), [])
                self.assertFalse(game.enemy_projectiles)
                sx, sy, tx, ty, start, end = enemy.ocean_dash
                self.assertEqual((tx, ty), locked_position)
                self.assertEqual(enemy.special_aim, locked_aim)
                self.assertGreater(tx, sx + 50)
                self.assertGreater(ty, sy + 50)
                self.assertLess(end - start, 550)
                config.campaign_time_ms = end
                game._update_enemies(end, [])
                strike, = game.enemy_projectiles
                self.assertEqual(strike.shape, shape)
                self.assertIsNone(enemy.ocean_dash)
                self.assertFalse(strike.hits_rect(game.player.rect()))
                game.player.x = 570
                self.assertTrue(strike.hits_rect(game.player.rect()))
                hp = game.player_hp
                game._damage_player_on_contacts(end)
                self.assertEqual(game.player_hp, hp)
                game._update_enemy_projectiles(end, [])
                self.assertEqual(game.player_hp, hp - 1)
                self.assertTrue(strike.strike_spent)
                self.assertFalse(strike.hits_rect(game.player.rect()))

    def test_expanding_rings_draw_and_hit_the_rim_with_a_safe_center(self):
        for key, skills in (('jellyfish', config.OCEAN_WAVE_SKILLS), ('trench_jelly', config.TRENCH_MINION_SKILLS)):
            with self.subTest(key=key):
                game = self.game(5)
                enemy = self.enemy(game, key)
                ring, = make_ocean_shots(enemy, skills[key])
                for _ in range(28):
                    ring.update()
                    config.campaign_time_ms += 17
                x, y = round(ring.x), round(ring.y)
                center = pygame.Rect(x - 3, y - 3, 6, 6)
                edge = pygame.Rect(x + ring.r - 4, y - 1, 3, 3)
                outside = edge.move(10, 0)
                self.assertFalse(ring.hits_rect(center))
                self.assertTrue(ring.hits_rect(edge))
                self.assertFalse(ring.hits_rect(outside))
                canvas = pygame.Surface((960, 720), pygame.SRCALPHA)
                ring.draw(canvas)
                self.assertEqual(canvas.get_at(center.center).a, 0)
                self.assertGreater(canvas.get_at(edge.center).a, 80)
                if key == 'jellyfish':
                    self.assertGreater(max(canvas.get_bounding_rect(min_alpha=160).size), 2 * ring.r + 8)

    def test_temple_guard_halves_damage_and_nautilus_dives_straight_down(self):
        game = self.game(10)
        turtle = self.enemy(game, 'ancient_turtle')
        at = self.release(game, turtle)
        turtle.hit_by('pistol', 2)
        self.assertEqual(turtle.damage_taken, 1)
        config.campaign_time_ms = turtle.ocean_guard_until
        turtle.hit_by('pistol', 2)
        self.assertEqual(turtle.damage_taken, 3)
        game.enemies.clear()
        config.campaign_time_ms = at + 4000
        nautilus = self.enemy(game, 'ancient_nautilus', x=385)
        self.release(game, nautilus)
        sx, sy, tx, ty, _, end = nautilus.ocean_dash
        self.assertEqual(sx, tx)
        self.assertGreater(ty - sy, 200)
        config.campaign_time_ms = end
        game._update_enemies(end, [])
        self.assertEqual(nautilus.y, ty)
        self.assertFalse(game.enemy_projectiles)

    def test_paired_trench_crabs_take_no_damage_and_stop_swept_rounds_for_five_seconds(self):
        game = self.game(11)
        first = game.spawn_enemy()
        other = first.trench_partner
        first.x, first.y = 350, 250
        other.x, other.y = 540, 250
        self.assertIs(other.trench_partner, first)
        for enemy in (first, other):
            enemy.hit_by('pistol', 3)
            self.assertEqual(enemy.damage_taken, 0)
        def round_crossing_link(now):
            bullet = Bullet(445, first.rect().centery + 40, config.WEAPON_DEFS['sniper'], 'sniper')
            bullet.speed = 85
            return game._advance_bullet(bullet, now)
        self.assertTrue(round_crossing_link(14999))
        config.campaign_time_ms = 15000
        self.assertFalse(round_crossing_link(15000))
        first.hit_by('pistol', 3)
        self.assertEqual(first.damage_taken, 3)

    def test_split_comb_jelly_has_three_attackers_and_only_one_coin(self):
        game = self.game(11)
        comb = self.enemy(game, 'trench_comb')
        release = self.release(game, comb)
        self.assertEqual(len(game.enemies), 3)
        self.assertEqual(len({id(enemy.trench_comb_group) for enemy in game.enemies}), 1)
        for enemy in game.enemies:
            self.assertEqual(enemy.edef['key'], 'trench_comb')
            self.assertEqual((enemy.w, enemy.h, enemy.breath_start_time),
                             (comb.w, comb.h, comb.breath_start_time))
            self.assertIsNone(game._special_enemy_attack(enemy))
            self.assertTrue(game._enemy_shots(enemy, release))
        for enemy in game.enemies[:]:
            game._kill_enemy(enemy)
        self.assertEqual(len(game.coins), 1)
        self.assertEqual(game.coins[0].value, comb.gold_value)
        self.assertEqual(game.level_kills, 1)

    def test_only_one_trench_comb_leak_is_counted_even_if_all_copies_escape(self):
        game = self.game(11)
        comb = self.enemy(game, 'trench_comb')
        release = self.release(game, comb)
        hp = game.player_hp
        for i, enemy in enumerate(game.enemies[:]):
            game._resolve_leak(enemy, release + 1200 * i)
        self.assertEqual(game.leak_count, 1)
        self.assertEqual(game.player_hp, hp - 1)

    def test_bubble_crabs_keep_separation_while_pursuing_independent_targets(self):
        game = self.game(2)
        game._trigger_boss()
        game.boss.signature = SimpleNamespace(bubble_released=[False, False], bubble_crabs=[None, None],
                                              impact_at=10000, _bubbles=lambda age: [(480, 180, 32)] * 2)
        game._release_crab_bubble(0, config.game_ticks())
        game._release_crab_bubble(1, config.game_ticks())
        left, right = game.enemies
        targets = [SimpleNamespace(x=x, rect=lambda x=x: pygame.Rect(x - 18, 425, 36, 40))
                   for x in (270, 690)]
        start_left, start_right = left.x, right.x
        for _ in range(60):
            config.campaign_time_ms += 17
            left.update(targets[0])
            right.update(targets[1])
            self.assertGreater(right.x - left.x, 1.35 * max(left.w, right.w))
        self.assertLess(left.x, start_left - 15)
        self.assertGreater(right.x, start_right + 15)

    def test_mini_factory_boss_returns_to_arena_before_firing(self):
        game = self.game(9)
        enemy = self.enemy(game, 'mecha_crab', y=-115)
        enemy.factory_kind = 'mini_boss'
        enemy.speed = 1.6
        enemy.factory_patrol_direction = -1
        x = enemy.x
        for i in range(1, 60):
            now = config.campaign_time_ms = 10000 + i * 17
            game._update_enemies(now, [])
            if enemy.y < Enemy.ENTRY_END_Y:
                self.assertFalse(game.enemy_projectiles)
                self.assertEqual(enemy.x, x)
            else:
                break
        self.assertGreaterEqual(enemy.y, Enemy.ENTRY_END_Y)
        self.assertEqual(len(game.enemy_projectiles), 3)

    def test_host_applies_blindness_to_one_player_and_clients_see_it_locally(self):
        host = OnlineGame('medium', start_level=5)
        first, second = host.players
        first.x, first.y, second.x, second.y = 350, 420, 585, 420
        host.last_spawn_time = 100000
        host.enemy_projectiles.append(OceanSkillShot(second.x, second.y - 3, 0, 6,
                                                     'ink', 'ink', (165, 178, 255),
                                                     reach=400, effect='blind'))
        host.step()
        self.assertEqual(first.hp, first.max_hp)
        self.assertEqual(second.hp, second.max_hp - 1)
        self.assertEqual(second.ocean_blind_until - config.game_ticks(), 3000)
        packet = json.loads(json.dumps(host.snapshot()))
        for slot in (1, 2):
            view = Presentation(pygame.Surface(host.world_size))
            view.apply(packet, local_slot=slot)
            overlay = pygame.Surface(host.world_size)
            overlay.fill((91, 140, 200))
            draw_ocean_blindness(overlay, view.view.player, config.game_ticks())
            self.assertEqual(overlay.get_at((480, 360)).b < 50, slot == 2)
            self.assertEqual(overlay.get_at((0, 0)).b, 200)

    def test_small_zongzong_bombs_start_apart_and_keep_their_lanes(self):
        game = self.game(5)
        enemy = self.enemy(game, 'zongzong', x=20)
        with patch('game_core.entities.random.random', return_value=0):
            shots = enemy.attack(config.game_ticks(), game.player.x)
        self.assertEqual(len(shots), 3)
        for _ in range(95):
            self.assertTrue(all(math.dist((a.x, a.y), (b.x, b.y)) > a.r + b.r
                                for a, b in zip(shots, shots[1:])))
            config.campaign_time_ms += 17
            for shot in shots:
                shot.update(game.player.x, game.player.y)

    def test_missed_zongzong_bomb_leaves_without_an_airburst(self):
        game = self.game(5)
        enemy = self.enemy(game, 'zongzong')
        with patch('game_core.entities.random.random', return_value=0):
            _, bomb, _ = enemy.attack(config.game_ticks(), game.player.x)
        game.player.x, game.player.y = 540, 200
        bomb.x, bomb.y = 400, 510
        game.enemy_projectiles.append(bomb)
        config.campaign_time_ms += 5300
        now = config.game_ticks()
        game._update_enemy_projectiles(now, [])
        self.assertEqual(game.enemy_projectiles, [bomb])
        self.assertFalse(game.explosions)
        bomb.y = config.SCREEN_HEIGHT + 3 * bomb.r
        game._update_enemy_projectiles(now + 17, [])
        self.assertFalse(game.enemy_projectiles)
        self.assertFalse(game.explosions)



