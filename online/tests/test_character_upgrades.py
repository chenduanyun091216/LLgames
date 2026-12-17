import json
import unittest
from unittest.mock import patch

import pygame

from game_core import config
from game_core.entities import Enemy
from online.adapters.core_adapter import OnlineGame
from online.adapters.presentation import Presentation


class OnlineCharacterUpgradesTests(unittest.TestCase):
    def test_ice_field_boosts_teammate_damage_and_stacks_with_radiation(self):
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        game = OnlineGame(mode='infinite')
        first, second = game.all_players
        first.character_upgrades.update(ice=2, radiation=2)
        game.action(1, 'character', 'ice')
        game.action(2, 'character', 'radiation')
        game.step()
        now = config.game_ticks()
        with patch('game_core.game.random.random', return_value=.499):
            game.action(1, 'skill1')
        with game._capture_sounds():
            game._shoot(now, second)
        bullet = game.bullets[-1]
        enemy = Enemy(config.ENEMY_DEFS[0])
        enemy.y, enemy.max_hp = 210, 100
        def check_damage(offset, expected):
            config.campaign_time_ms = now + offset
            previous = enemy.damage_taken
            game._apply_bullet_passive(enemy, bullet, config.game_ticks())
            self.assertAlmostEqual(enemy.damage_taken - previous, expected * bullet.damage)

        check_damage(0, 1.25)
        with patch('game_core.game.random.random', return_value=0):
            game.action(2, 'dart')
        first.character_upgrades['ice'] = 3
        check_damage(1749, 1.25 * 1.65)
        check_damage(1750, 1.65)

    def test_ice_countdown_follows_the_casting_slot_in_the_snapshot(self):
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        game = OnlineGame(mode='infinite', orientation='portrait')
        game.all_players[1].character_upgrades['ice'] = 3
        game.action(2, 'character', 'ice')
        game.step()
        with patch('game_core.game.random.random', return_value=0):
            game.action(2, 'skill1')
        data = json.loads(json.dumps(game.snapshot()))
        self.assertEqual(data['world']['game']['ice_field_slot'], 2)
        deadline = data['world']['time_ms'] + 2000
        self.assertEqual(data['world']['game']['enemy_freeze_until'], deadline)

        presentation = Presentation(pygame.Surface(game.world_size), integrated=True)
        with patch('online.adapters.presentation.play_sound'):
            presentation.apply(data, local_slot=1)
        with patch('game_core.game.draw_player_fields') as draw:
            presentation.draw()
        self.assertEqual([(args[1].slot, kwargs['ice_until']) for args, kwargs in draw.call_args_list],
                         [(1, 0), (2, deadline)])

    def test_shared_shop_and_independent_shields_survive_snapshot_and_draw(self):
        game = OnlineGame(mode='infinite', orientation='portrait')
        first, second = game.all_players
        price = game._character_cost(config.CHARACTER_DEFS['fire'])
        first.gold = price * 3
        self.assertIsNotNone(game.action(1, 'upgrade', 'fire'))
        self.assertEqual(first.gold, price * 3)
        self.assertIsNone(game.action(1, 'shop_open'))
        for slot, level in ((1, 1), (2, 2), (1, 3)):
            self.assertEqual(game.action(slot, 'upgrade', 'fire'), f'已加强至 Lv.{level}')
            self.assertEqual(second.gold, price * (3 - level))
        self.assertEqual(game.action(2, 'upgrade', 'fire'), '角色已满级')
        self.assertIsNone(game.action(2, 'character', 'fire'))
        game.action(1, 'shop_close')
        with patch('game_core.game.random.random', return_value=.499) as roll:
            game.action(2, 'skill2')
            roll.assert_called_once_with()

        game._damage_target = first
        now = config.game_ticks()
        with game._capture_sounds():
            game._damage_player(now, 100, 'test', hit_feedback=True)
        self.assertEqual((first.hp, second.hp), (5, 5))
        data = json.loads(json.dumps(game.snapshot()))
        self.assertEqual([p['character_upgrades']['fire'] for p in data['world']['players']], [3, 3])
        self.assertEqual([p['fire_shield_hits'] for p in data['world']['players']], [3, 4])
        self.assertEqual([p['animation_hit_at'] for p in data['world']['players']], [now, None])
        self.assertEqual(data['events'][-1]['key'], 'player_hit')
        surface = pygame.Surface(game.world_size)
        presentation = Presentation(surface, integrated=True)
        with patch('online.adapters.presentation.play_sound'):
            presentation.apply(data, local_slot=2)
        impacts = [effect for effect in presentation.view.explosions if effect.element == 'fire_shield']
        self.assertEqual([(impact.x, impact.y) for impact in impacts], [first.rect().center])
        presentation.draw()
        self.assertEqual(presentation.view.player.fire_shield_hits, 4)
        self.assertEqual(presentation.view.player.character_upgrades, {'fire': 3})

    def test_water_and_radiation_reach_living_teammates(self):
        game = OnlineGame(mode='infinite')
        first, second = game.all_players
        first.character_upgrades.update(water=1, radiation=2)
        game.action(1, 'character', 'water')
        game.action(2, 'character', 'radiation')
        game.step()
        now = config.game_ticks()
        with patch('game_core.game.random.random', return_value=0):
            game.action(1, 'skill1')
            game.action(2, 'dart')
        self.assertEqual([p.swift_field_until for p in (first, second)], [now + 5000] * 2)
        self.assertEqual([p.radiation_field_until for p in (first, second)], [now + 8000] * 2)
        presentation = Presentation(pygame.Surface(game.world_size), integrated=True)
        with patch('online.adapters.presentation.play_sound'):
            presentation.apply(json.loads(json.dumps(game.snapshot())), local_slot=2)
        self.assertEqual(presentation.view.player.character, 'radiation')
        with patch('game_core.game.draw_swift_tide') as tide:
            presentation.draw()
        tide.assert_called_once_with(config.SCR, presentation.time_ms, now + 5000)
        first.character_upgrades['radiation'] = 3
        for player in (first, second):
            player.last_shot_time = now
            self.assertFalse(player.can_shoot(now + 319))
            self.assertTrue(player.can_shoot(now + 320))
            self.assertEqual(player.damage_multiplier(now), 1.65)
        game.remove_player(2)
        game.action(1, 'character', 'radiation')
        game.tick = 60 * 7
        game.step()
        with patch('game_core.game.random.random', return_value=0):
            game.action(1, 'dart')
        self.assertGreater(first.radiation_field_until, second.radiation_field_until)
        self.assertEqual(first.damage_multiplier(config.game_ticks()), 1.80)
