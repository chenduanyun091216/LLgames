import math
import os
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.entities import GiftBox
from game_core.game import Game
from game_core.modes.run_gun.room import RunGunRoom
from online.adapters.core_adapter import OnlineGame


class FireSpeedTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((960, 720))
        self.addCleanup(pygame.quit)
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        config.campaign_time_ms = 10000

    def shot_gap(self, weapon, bonus=0, level=0):
        delay = math.ceil(config.WEAPON_DEFS[weapon].fire_rate / .70)
        if weapon == 'rifle':
            delay /= 1 + config.RIFLE_SPEED_PER_LEVEL * level
        return math.ceil(delay / (1 + bonus))

    def assert_shot_gap(self, player, now, gap):
        player.last_shot_time = now - gap + 1
        self.assertFalse(player.can_shoot(now))
        player.last_shot_time -= 1
        self.assertTrue(player.can_shoot(now))

    def test_campaign_buffs_have_diminishing_returns_in_pc_and_web(self):
        for web in (False, True):
            with self.subTest(web=web):
                config.campaign_time_ms = 10000
                game = Game(desktop_controls=not web, web=web, mobile_web=web)
                game._start_game('hard')
                player = game.player
                player.owned_characters.append('water')
                self.assertTrue(game.try_switch_character('water'))
                player.character_upgrades['water'] = 1
                gift = GiftBox()
                gift.kind = 'haste'
                with patch('game_core.game.random.random', return_value=0):
                    game._handle_mobile_action('skill2')
                self.assert_shot_gap(player, 10000, self.shot_gap('pistol', player._temporary_fire_bonus(10000)))
                game._open_gift_box(gift, 10000)
                self.assert_shot_gap(player, 10000, self.shot_gap('pistol', player._temporary_fire_bonus(10000)))
                player.current_weapon = 'rifle'
                player.weapon_upgrades['rifle'] = 3
                # Keep exact expected bonus computed from the same diminishing-returns formula
                self.assert_shot_gap(player, 10000, self.shot_gap('rifle', player._temporary_fire_bonus(10000), 3))
                player.current_weapon = 'pistol'
                game._activate_rage()
                self.assert_shot_gap(player, 10000, self.shot_gap('pistol', player._temporary_fire_bonus(10000)))
                config.campaign_time_ms = 12000
                game._activate_rage()
                self.assert_shot_gap(player, 12000, self.shot_gap('pistol', player._temporary_fire_bonus(12000)))
                self.assert_shot_gap(player, 14999, self.shot_gap('pistol', player._temporary_fire_bonus(14999)))
                self.assert_shot_gap(player, 15000, self.shot_gap('pistol', player._temporary_fire_bonus(15000)))
                self.assert_shot_gap(player, 16000, self.shot_gap('pistol', player._temporary_fire_bonus(16000)))
                self.assert_shot_gap(player, 20000, self.shot_gap('pistol', 0.50))
                self.assert_shot_gap(player, 31999, self.shot_gap('pistol', 0.50))
                self.assert_shot_gap(player, 32000, self.shot_gap('pistol'))

    def test_expiring_stronger_bonus_restores_the_full_weaker_bonus(self):
        game = Game(desktop_controls=True)
        game._start_game('hard')
        gift = GiftBox()
        gift.kind = 'haste'
        game._open_gift_box(gift, 10000)
        game.player.owned_characters.append('water')
        config.campaign_time_ms = 18000
        self.assertTrue(game.try_switch_character('water'))
        game._handle_mobile_action('skill2')
        self.assert_shot_gap(game.player, 19999, self.shot_gap('pistol', 0.50 + 0.20 * 0.5))
        self.assert_shot_gap(game.player, 20000, self.shot_gap('pistol', 0.20))
        self.assert_shot_gap(game.player, 24000, self.shot_gap('pistol'))

    def test_retry_restores_remaining_time_for_each_layer(self):
        game = Game(desktop_controls=True)
        game._start_game('hard')
        gift = GiftBox()
        gift.kind = 'haste'
        game._open_gift_box(gift, 10000)
        game._open_gift_box(gift, 11000)
        config.campaign_time_ms = 12000
        game._start_level(2)
        config.campaign_time_ms = 30000
        game._retry_level()
        self.assert_shot_gap(game.player, 37999, self.shot_gap('pistol', 0.50 + 0.50 * 0.5))
        self.assert_shot_gap(game.player, 38000, self.shot_gap('pistol', 0.50))
        self.assert_shot_gap(game.player, 39000, self.shot_gap('pistol'))

    def test_online_tides_from_both_players_expire_separately(self):
        game = OnlineGame(mode='infinite')
        first, second = game.all_players
        for player in (first, second):
            player.current_weapon = 'pistol'
        self.assertIsNone(game.action(1, 'character', 'water'))
        first.character_upgrades['water'] = 1
        with patch('game_core.game.random.random', return_value=0):
            config.campaign_time_ms = 10000
            self.assertIsNone(game.action(1, 'skill2'))
            config.campaign_time_ms = 11000
            self.assertIsNone(game.action(1, 'character', 'ice'))
            self.assertIsNone(game.action(2, 'character', 'water'))
            self.assertIsNone(game.action(2, 'skill2'))
        for player in (first, second):
            self.assert_shot_gap(player, 11000, self.shot_gap('pistol', player._temporary_fire_bonus(11000)))
            self.assert_shot_gap(player, 15999, self.shot_gap('pistol', player._temporary_fire_bonus(15999)))
            self.assert_shot_gap(player, 16000, self.shot_gap('pistol', 0.50 + 0.50 * 0.5))
            self.assert_shot_gap(player, 19999, self.shot_gap('pistol', 0.50 + 0.50 * 0.5))
            self.assert_shot_gap(player, 20000, self.shot_gap('pistol', 0.50))
            self.assert_shot_gap(player, 21000, self.shot_gap('pistol'))

    def test_run_gun_tide_boosts_the_party_for_six_seconds(self):
        room = RunGunRoom()
        caster, ally = room.actors
        caster.command('hero', 'water')
        caster.command('skill1')
        for actor in (caster, ally):
            self.assert_shot_gap(actor.player, 0, self.shot_gap(actor.player.current_weapon))
        caster.command('skill2')
        for actor in (caster, ally):
            weapon = actor.player.current_weapon
            self.assert_shot_gap(actor.player, 0, self.shot_gap(weapon, 0.50))
            self.assert_shot_gap(actor.player, 5999, self.shot_gap(weapon, 0.50))
            self.assert_shot_gap(actor.player, 6000, self.shot_gap(weapon))
