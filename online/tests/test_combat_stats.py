import json
import unittest

from game_core import config
from game_core.combat_stats_ui import _score_rows
from game_core.entities import Enemy, SkillProjectile
from game_core.modes.run_gun.room import RunGunRoom
from online.adapters.core_adapter import OnlineGame


class CombatStatsTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)

    @staticmethod
    def enemy(game, hp):
        enemy = Enemy(config.ENEMY_DEFS[0])
        enemy.x, enemy.y, enemy.speed, enemy.max_hp = game.player.x, 220, 0, hp
        game.enemies[:] = [enemy]
        return enemy

    def fire_at(self, game, player, enemy, damage):
        self.assertTrue(game._shoot(config.game_ticks(), player))
        bullet = game.bullets[-1]
        bullet.x, bullet.y = enemy.rect().center
        bullet.damage = damage

    def test_last_hit_and_actual_damage_keep_the_firing_character(self):
        game = OnlineGame()
        first, second = game.all_players
        target = self.enemy(game, 2.625)
        first.character = 'fire'
        self.fire_at(game, first, target, 1.25)
        first.character = 'water'
        game.step()
        second.character = 'ice'
        self.fire_at(game, second, target, 20)
        game.step()

        self.assertNotIn(target, game.enemies)
        self.assertEqual(game.snapshot()['combat_stats'], {
            'players': [(1, 0, 1.5), (2, 1, 1.125)],
            'characters': [('fire', 0, 1.5), ('ice', 1, 1.125)],
            'player_deaths': [(1, 0), (2, 0)],
        })

    def test_replacement_does_not_inherit_previous_occupants_hits(self):
        game = OnlineGame()
        target = self.enemy(game, .5)
        self.fire_at(game, game.players_by_slot[2], target, 4)
        game.remove_player(2)
        game.add_player(2)
        game.step()

        self.assertEqual(game.snapshot()['combat_stats'], {
            'players': [(1, 0, 0), (2, 0, 0), (0, 1, .5)],
            'characters': [('fisher', 1, .5)],
            'player_deaths': [(1, 0), (2, 0), (0, 0)],
        })

    def test_deaths_belong_to_the_victim_and_survive_revive_and_departure(self):
        game = OnlineGame(mode='infinite')
        guest = game.players_by_slot[2]
        game._damage_target = guest
        game._damage_player(0, 1, '命中')
        self.assertEqual(game.snapshot()['combat_stats']['player_deaths'], [(1, 0), (2, 0)])

        game._damage_player(650, 100, '击败')
        game._damage_player(1300, 100, '重复命中')
        self.assertEqual(game.snapshot()['combat_stats']['player_deaths'], [(1, 0), (2, 1)])
        game.action(2, 'continue')
        for _ in range(game.continuing[2]):
            game.step()
        self.assertTrue(guest.alive)
        self.assertEqual(game.snapshot()['combat_stats']['player_deaths'], [(1, 0), (2, 1)])
        game._damage_target = guest
        game._damage_player(guest.revive_protection_until, 100, '再次击败')

        game.remove_player(2)
        game.add_player(2)
        self.assertEqual(game.snapshot()['combat_stats'], {
            'players': [(1, 0, 0), (2, 0, 0), (0, 0, 0)],
            'characters': [],
            'player_deaths': [(1, 0), (2, 0), (0, 2)],
        })

    def test_pause_rows_follow_damage_share_and_accept_old_room_snapshots(self):
        old_snapshot = {
            'players': [(1, 8, 2), (2, 4, 8), (0, 6, 4)],
            'characters': [('fire', 8, 2), ('water', 4, 8), ('ice', 6, 4)],
        }
        players, _ = _score_rows(old_snapshot, 1)
        self.assertEqual([row[-1] for row in players], [None, None, None])

        stats = json.loads(json.dumps({**old_snapshot, 'player_deaths': [(1, 2), (2, 1), (0, 3)]}))
        players, roles = _score_rows(stats, 1)
        self.assertEqual([(row[0], row[-2], row[-1]) for row in players],
                         [('P2', False, 1), ('已离场', False, 3), ('P1', True, 2)])
        self.assertEqual([row[0] for row in roles], ['水人', '冰人', '火人', '辐射工程师'])

    def test_burn_keeps_cast_origin_and_counts_only_remaining_health(self):
        game = OnlineGame(mode='infinite')
        player = game.players_by_slot[1]
        player.character = 'fire'
        target = self.enemy(game, .75)
        fireball = SkillProjectile(target.x, target.y, 0, 0, 'fireball', owner=player)
        fireball.damage = .5
        player.character = None
        game._hit_enemy_with_fireball(fireball, target, config.game_ticks())
        for _ in range(35):
            game.step()

        self.assertNotIn(target, game.enemies)
        self.assertEqual(game.snapshot()['combat_stats']['characters'], [('fire', 1, .75)])

    def test_evacuation_stats_are_shared_and_survive_a_stage_change(self):
        room = RunGunRoom()
        first, second = room.actors
        world = first.encounter
        unit = world.add('sentry', 310, 200, 2)
        box = world.box(unit)
        first.apply_shot_hit('unit', unit, box, box.center, 1.5, (255, 180, 80), 'water')
        second.apply_shot_hit('unit', unit, box, box.center, 20, (180, 120, 255), 'radiation')
        second.hp = 1
        second.take_hit(box.center, 0, fallen=False, cooperative=True)
        self.assertEqual(second.state, 'down')
        room.start_stage(1)

        self.assertEqual(room.snapshot()['combat_stats'], {
            'players': [(1, 0, 1.5), (2, 1, 1.5)],
            'characters': [('water', 0, 1.5), ('radiation', 1, 1.5)],
            'player_deaths': [(1, 0), (2, 1)],
        })

    def test_canister_blast_credits_the_player_who_set_it_off(self):
        room = RunGunRoom()
        _, shooter = room.actors
        world = shooter.encounter
        world.units.clear()
        canister = [600, 390, 2]
        hp = world.add('sentry', 600, 367, 1.25)['hp']
        box = world.canister_box(canister)
        shooter.apply_shot_hit('canister', canister, box, box.center, 3, (130, 230, 255), 'water')

        self.assertEqual(room.snapshot()['combat_stats'], {
            'players': [(1, 0, 0), (2, 1, hp)],
            'characters': [('water', 1, hp)],
            'player_deaths': [(1, 0), (2, 0)],
        })
