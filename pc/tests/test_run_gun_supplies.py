"""Play through optional rescues, support fire and the room's one-time awards."""
import json
import unittest

import pygame

from game_core.modes.run_gun.controls import INTERACT, SHOOT, USE
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.supplies import CREW_SUPPLIES
from game_core.modes.run_gun.view import SideView


class CrewRescueTests(unittest.TestCase):
    def test_campaign_unlocks_rescued_roles_and_ground_pickups_across_stages(self):
        game = RunGun()
        roster, weapons = [], ['pistol']
        for stage, (recruits, gun) in enumerate(((('water', 'ice'), 'rifle'),
                                                  (('fire',), 'shotgun'), (('radiation',), 'sniper'))):
            self.assertEqual((game.stage, game.player.owned_characters, game.player.owned_weapons),
                             (stage, roster, weapons))
            game.safe_until = 1000
            for recruit, (x, floor) in zip(recruits, CREW_SUPPLIES[stage].sites):
                current = game.player.character
                game.command('hero', recruit)
                self.assertEqual(game.player.character, current)
                game.x, game.y = x, floor
                game.keys.clear()
                game.step()
                self.assertNotIn(recruit, game.player.owned_characters)
                game.keys.add(INTERACT)
                game.step()
                self.assertEqual(game.player.character, recruit)
                roster.append(recruit)

            current = game.player.current_weapon
            game.command('weapon', gun)
            self.assertEqual(game.player.current_weapon, current)
            game.keys.clear()
            (key, x, floor), = game.mission.weapon_pickups
            self.assertEqual(key, gun)
            game.x, game.y = x, floor - 65
            game.step()
            self.assertNotIn(gun, game.player.owned_weapons)
            game.y = floor
            game.step()
            self.assertEqual(game.player.current_weapon, gun)
            weapons.append(gun)
            game.stage_cleared()
            self.assertEqual((game.player.character, game.player.current_weapon), (roster[-1], gun))
        self.assertEqual((game.player.owned_characters, game.player.owned_weapons), (roster, weapons))

    def test_each_rescue_site_is_operable_on_its_deck_once(self):
        for stage, supply in enumerate(CREW_SUPPLIES):
            game = RunGun(stage)
            game.mission.operations.index = len(game.mission.operations.route)
            game.mission.sortie.finished_at = 0
            game.keys.add(INTERACT)
            game.safe_until = 300
            for index, (x, floor) in enumerate(supply.sites):
                with self.subTest(stage=stage, x=x):
                    game.x, game.y = x, floor - 65
                    game.step()
                    self.assertIsNone(game.mission.crew_released[index])
                    game.y = floor
                    game.step()
                    self.assertTrue(game.grounded)
                    self.assertEqual(game.mission.crew_released[index], game.tick)
                    game.step()
                    self.assertEqual(game.support_ammo, supply.charges * (index + 1))

    def test_fan_ammo_spends_one_charge_per_volley_and_preserves_loadout(self):
        game = RunGun(auto_fire=False)
        game.x, game.y = CREW_SUPPLIES[0].sites[0]
        game.keys = {INTERACT}
        game.step()
        game.player.owned_weapons.append('shotgun')
        game.command('weapon', 'shotgun')
        game.support_ammo = 1
        game.keys = {game.bindings['shoot']}
        game.step()
        self.assertEqual(sorted(round(b.angle) for b in game.bullets), [72, 77, 81, 90, 99, 103, 108])
        self.assertEqual(game.support_ammo, 0)
        game.bullets.clear()
        game.player.last_shot_time = -1000
        game.step()
        self.assertEqual(len(game.bullets), 5)
        self.assertEqual(game.player.current_weapon, 'shotgun')

    def test_piercing_and_blast_support_hit_additional_targets(self):
        piercing_lane = [(270, 362), (336, 362), (395, 362)]
        for stage, positions, cover in ((1, piercing_lane, False), (1, piercing_lane, True),
                                        (2, [(270, 362), (277, 328)], False)):
            with self.subTest(stage=stage, cover=cover):
                game = RunGun(stage, auto_fire=False)
                game.x, game.y = CREW_SUPPLIES[stage].sites[0]
                game.keys = {INTERACT}
                game.step()
                game.x, game.y = 150, 400
                game.crabs.clear()
                world = game.encounter
                world.units.clear()
                world.cover.clear()
                if cover:
                    world.cover.append(pygame.Rect(304, 338, 8, 48))
                targets = [world.spawn('sentry', x, reinforcement=False) for x, _ in positions]
                for target, (_, y) in zip(targets, positions):
                    target.update(y=y, frozen_until=1000)
                game.keys = {game.bindings['shoot']}
                game.step()
                game.keys.clear()
                game.bullets[:] = [b for b in game.bullets if b.weapon_name != 'pistol']
                for _ in range(35):
                    game.step()
                if stage == 1:
                    self.assertEqual([enemy['max_hp'] - enemy['hp'] for enemy in targets],
                                     [2, 0 if cover else 2, 0])
                else:
                    self.assertTrue(all(enemy['hp'] < enemy['max_hp'] for enemy in targets))

    def test_room_grants_per_player_ammo_once_and_serializes_support_shots(self):
        room = RunGunRoom()
        supply = CREW_SUPPLIES[0]
        for slot, actor in enumerate(room.actors, 1):
            actor.x, actor.y = supply.sites[0]
            room.mode_input(slot, dict(type='mode_input', x=0, y=0, held=USE))
        room.step()
        room.mode_input(2, dict(type='mode_input', x=0, y=0, held=USE | SHOOT))
        room.step()
        state = room.snapshot()
        self.assertEqual(state['world']['crew_released'], [1] + [None] * (len(supply.sites) - 1))
        self.assertEqual([p['support_ammo'] for p in state['players']], [12, 11])
        shots = list(SideView.snapshot_bullets(state['world']))
        self.assertEqual(sum(b.color == supply.color for b in shots), 2)
        room.remove_player(2)
        room.add_player(2)
        self.assertEqual(room.actors[1].support_ammo, 11)

    def test_rescue_airstrike_harms_enemies_even_with_the_party_in_the_blast(self):
        room = RunGunRoom()
        rescuer, teammate = room.actors
        world = rescuer.encounter
        world.units.clear()
        rescuer.crabs.clear()
        rescuer.x, rescuer.y = CREW_SUPPLIES[0].sites[0]
        teammate.x, teammate.y = rescuer.x, rescuer.y
        target = world.add('sentry', rescuer.x + 72, rescuer.y - 26, 6)
        distant = world.add('sentry', rescuer.x + 260, rescuer.y - 26, 6)
        for enemy in (target, distant):
            enemy['frozen_until'] = 100
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=USE))
        room.step()

        (x, _, impact, direction), = json.loads(json.dumps(room.snapshot()))['world']['encounter']['airstrikes']
        self.assertEqual((x, direction), (target['x'], 1))
        self.assertEqual(target['hp'], target['max_hp'])
        teammate.x = x
        for _ in range(impact - world.clock):
            room.step()
        self.assertAlmostEqual(target['hp'], target['max_hp'] - 4)
        self.assertEqual(distant['hp'], distant['max_hp'])
        self.assertEqual([actor.hp for actor in room.actors], [3, 3])
        self.assertEqual(room.snapshot()['combat_stats']['players'], [(1, 0, 4), (2, 0, 0)])
        room.step()
        self.assertAlmostEqual(target['hp'], target['max_hp'] - 4)
        self.assertEqual(sum(event[2] == 'evac_blast' for event in world.events), 1)

    def test_leaving_the_party_cancels_unsampled_presses_from_the_previous_epoch(self):
        room = RunGunRoom()
        owned = room.actors[0].player.owned_characters.copy()
        for actor in room.party:
            actor.x, actor.y = CREW_SUPPLIES[0].sites[0]
            for held in (USE | SHOOT, 0):
                room.mode_input(actor.slot, dict(type='mode_input', x=0, y=0, held=held))
        room.remove_player(2)
        room.mode_input(1, dict(type='mode_action', action='continue_solo'))
        room.step()
        self.assertEqual(room.actors[0].player.owned_characters, owned)
        self.assertIsNone(room.actors[0].mission.crew_released[0])
        self.assertFalse(room.actors[0].bullets)
        self.assertFalse(room.actors[1].pressed('use'))

    def test_room_enforces_then_shares_unlocks_and_rejoining_keeps_them(self):
        room = RunGunRoom()

        def select(slot, action, key=None):
            room.mode_input(slot, dict(type='mode_action', action=action, key=key))

        first, second = room.actors
        select(1, 'hero', 'water')
        select(1, 'weapon', 'rifle')
        select(1, 'hero')
        select(1, 'weapon_prev')
        self.assertEqual((first.player.character, first.player.current_weapon), (None, 'pistol'))

        for actor in room.actors:
            actor.x, actor.y = CREW_SUPPLIES[0].sites[1]
            room.mode_input(actor.slot, dict(type='mode_input', x=0, y=0, held=USE))
        room.step()
        world = json.loads(json.dumps(room.snapshot()))['world']
        self.assertEqual(world['owned_characters'], ['water', 'ice'])
        self.assertEqual(world['owned_weapons'], ['pistol', 'rifle'])
        # First rescued 'ice' while it was unoccupied, so first auto-switched to 'ice'.
        self.assertEqual(first.player.character, 'ice')
        self.assertEqual(second.player.character, 'water')
        select(1, 'hero')
        self.assertIsNone(first.player.character)
        select(2, 'hero', 'ice')
        select(1, 'hero', 'water')
        self.assertEqual(second.player.character, 'ice')
        self.assertEqual(first.player.character, 'water')
        select(1, 'hero')
        select(2, 'hero', 'water')
        self.assertEqual((second.player.character, second.player.current_weapon), ('water', 'rifle'))
        self.assertEqual((first.player.character, first.player.current_weapon), (None, 'pistol'))

        room.remove_player(2)
        select(1, 'hero', 'water')
        select(1, 'weapon', 'rifle')
        room.start_stage(1)
        room.add_player(2)
        room.add_player(3)
        second, third = room.actors[1:]
        self.assertEqual((first.player.character, second.player.character, third.player.character),
                         ('water', None, 'ice'))
        self.assertEqual((first.player.current_weapon, second.player.current_weapon, third.player.current_weapon),
                         ('rifle', 'pistol', 'shotgun'))
        select(3, 'hero')
        select(3, 'weapon')
        self.assertEqual((third.player.character, third.player.current_weapon), ('ice', 'shotgun'))

    def test_room_auto_equips_free_unlocks_and_skips_occupied_ones(self):
        room = RunGunRoom()
        room.start_stage(1)
        first, second = room.actors
        first.mission.operations.index = len(first.mission.operations.route)
        # Stage 1 has recruit 'fire' and pickup 'shotgun'; neither is occupied initially.
        self.assertEqual((first.player.character, first.player.current_weapon), (None, 'pistol'))
        self.assertEqual((second.player.character, second.player.current_weapon), ('water', 'rifle'))

        # If teammate is already using 'fire', rescuing 'fire' must NOT switch first.
        second.player.character = 'fire'
        first.x, first.y = CREW_SUPPLIES[1].sites[0]
        second.x, second.y = first.x - 100, first.y
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=USE))
        room.step()
        self.assertIn('fire', first.player.owned_characters)
        self.assertIsNone(first.player.character)

        # If teammate is already using 'shotgun', picking up 'shotgun' must NOT switch first.
        second.player.current_weapon = 'shotgun'
        (gun, gx, gfloor), = first.mission.weapon_pickups
        self.assertEqual(gun, 'shotgun')
        first.x, first.y = gx, gfloor
        second.x, second.y = gx - 100, gfloor
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=0))
        room.step()
        self.assertIn('shotgun', first.player.owned_weapons)
        self.assertEqual(first.player.current_weapon, 'pistol')

        # When pickup weapon is NOT occupied by any teammate, picker auto-switches to it.
        room2 = RunGunRoom()
        room2.start_stage(1)
        p1, p2 = room2.actors
        p1.mission.operations.index = len(p1.mission.operations.route)
        (gun, gx, gfloor), = p1.mission.weapon_pickups
        p1.x, p1.y = gx - 100, gfloor
        p2.x, p2.y = gx, gfloor
        room2.step()
        self.assertEqual(p2.player.current_weapon, gun)
        self.assertEqual(p1.player.current_weapon, 'pistol')
