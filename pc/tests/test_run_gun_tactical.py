"""Weapon interactions that need live enemies, allied fire, or host snapshots."""
import json
import unittest

from game_core.modes.run_gun.controls import SHOOT
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.tactical import launch


class TacticalWeaponsTests(unittest.TestCase):
    @staticmethod
    def empty_lane(actor):
        world = actor.encounter
        world.units.clear()
        world.cover.clear()
        world.canisters.clear()
        actor.crabs.clear()
        actor.x, actor.y = 85, 400
        actor.safe_until = 1000
        return world

    @staticmethod
    def dummy(world, x, y):
        target = world.add('turret', x, y, 30)
        target['next'] = 10000
        return target

    def test_dock_round_jumps_between_conductors_and_lights_a_barrel(self):
        match = RunGunRoom()
        match.start_stage(3)
        actor = match.actors[0]
        world = self.empty_lane(actor)
        first = self.dummy(world, 236, 370)
        second = self.dummy(world, 307, 298)
        far = self.dummy(world, 940, 370)
        world.canisters.append([368, 305, 1])
        actor.support_ammo = 1
        match.mode_input(1, {'type': 'mode_input', 'held': SHOOT, 'x': 0, 'y': 0})
        match.step()
        match.mode_input(1, {'type': 'mode_input', 'held': 0, 'x': 0, 'y': 0})
        for _ in range(10):
            match.step()
        self.assertEqual(actor.support_ammo, 0)
        self.assertLess(first['hp'], first['max_hp'])
        self.assertLess(second['hp'], second['max_hp'])
        self.assertEqual(far['hp'], far['max_hp'])
        self.assertEqual(world.canisters[0][2], 0)
        rows = json.loads(json.dumps(match.snapshot()))['world']['effects']
        self.assertEqual(sum(row[0] == 'arc_link' for row in rows), 2)

    def test_ice_saw_hits_a_pack_once_per_pass(self):
        actor = RunGun(4, auto_fire=False)
        world = self.empty_lane(actor)
        targets = [self.dummy(world, x, 370) for x in (240, 307)]
        actor.support_ammo = 1
        actor.keys.add(actor.bindings['shoot'])
        actor.step()
        actor.bullets.clear()
        actor.keys.clear()
        for _ in range(72):
            actor.step()
        self.assertFalse(actor.tactical_rounds)
        for target in targets:
            self.assertAlmostEqual(target['hp'], 30 - 2 * 1.35)

    def test_teammate_can_detonate_stuck_mines_in_a_chain(self):
        room = RunGunRoom()
        room.start_stage(5)
        owner, shooter = room.actors
        world = self.empty_lane(owner)
        target = self.dummy(world, 280, 370)
        # Two independently lobbed charges stick before the teammate sends a round.
        for origin in ((200, 360), (206, 356)):
            launch(owner, 'magnet_shell', origin, 90)
        for _ in range(14):
            room.step()
        planted = [shot for shot in owner.tactical_rounds if shot.kind == 'magnet_charge']
        self.assertEqual(len(planted), 2)
        self.assertTrue(all(charge.attached[1] is target for charge in planted))
        shooter.x, shooter.y = 100, 400
        room.mode_input(2, {'type': 'mode_input', 'held': SHOOT, 'x': 0, 'y': 0})
        for _ in range(14):
            room.step()
        self.assertLess(world.clock - planted[0].born, 59)
        self.assertFalse(owner.tactical_rounds)
        self.assertEqual(sum(event[2] == 'evac_grenade_blast' for event in world.events), 2)
        self.assertLessEqual(target['hp'], target['max_hp'] - 6)

    def test_storm_pod_splits_and_intercepts_incoming_round(self):
        actor = RunGun(6)
        world = self.empty_lane(actor)
        actor.support_ammo = 1
        actor.keys.add(actor.bindings['shoot'])
        actor.step()
        actor.keys.clear()
        actor.bullets.clear()
        for _ in range(15):
            actor.step()
        self.assertEqual([r.kind for r in actor.tactical_rounds], ['interceptor'] * 3)
        center = actor.tactical_rounds[1]
        round_ = [center.x + 65, center.y, -1., 0., world.clock + 100, Round.PULSE]
        world.shots.append(round_)
        for _ in range(8):
            actor.step()
        self.assertNotIn(round_, world.shots)
        self.assertEqual(len(actor.tactical_rounds), 2)

    def test_airburst_preserves_cooldown_and_shatters_frozen_enemy(self):
        actor = RunGun()
        world = self.empty_lane(actor)
        actor.command('skill1')
        for _ in range(11):
            actor.step()
        _, x, y, *_ = actor.effects[0]
        first = self.dummy(world, x + 10, y)
        world.freeze(first, 80)
        # This target takes both the grenade and the neighbouring ice fragments.
        second = self.dummy(world, x + 67, y)
        actor.command('skill1')
        self.assertFalse(any(row[0] == 'grenade' for row in actor.effects))
        self.assertTrue(any(row[0] == 'ice_shatter' for row in actor.effects))
        self.assertEqual(first['frozen_until'], world.clock)
        self.assertLess(second['hp'], 30 - 3.5)
        actor.command('skill1')
        self.assertFalse(any(row[0] == 'grenade' for row in actor.effects))

    def test_scatter_erases_only_nearby_light_rounds_and_rifle_interrupts(self):
        actor = RunGun()
        actor.player.owned_weapons.extend(('shotgun', 'rifle'))
        world = self.empty_lane(actor)
        actor.command('weapon', 'shotgun')
        light = [203, 370, 0, 0, 400, Round.PULSE]
        heavy = [199, 370, 0, 0, 400, Round.HEAVY]
        behind = [49, 370, 0, 0, 400, Round.PULSE]
        world.shots.extend((light, heavy, behind))
        actor.keys.add(actor.bindings['shoot'])
        actor.step()
        self.assertNotIn(light, world.shots)
        self.assertIn(heavy, world.shots)
        self.assertIn(behind, world.shots)
        actor.bullets.clear()
        actor.command('weapon', 'rifle')
        target = self.dummy(world, 265, 370)
        target['fire'] = world.clock + 80
        for _ in range(48):
            actor.step()
        self.assertEqual(target['fire'], 0)
        self.assertLess(target['interrupted'], world.clock)

    def test_darts_bank_three_impacts_in_room_then_discharge_against_nearby_enemies(self):
        room = RunGunRoom()
        owner = room.actors[0]
        owner.player.owned_characters.append('radiation')
        world = self.empty_lane(owner)
        owner.command('hero', 'radiation')
        owner.command('skill2')
        world.shots.extend([x, y, 0, 0, 200, Round.PULSE]
                           for (x, y), _ in list(owner.radiation.darts.dart_positions(16))[:4])
        room.step()
        self.assertFalse(world.shots)
        self.assertEqual(room.snapshot()['players'][0]['dart_charge'], 3)
        for _ in range(177):
            room.step()
        targets = [self.dummy(world, x, 350) for x in (108, 155, 293, 650)]
        room.step()
        room.step()
        payload = json.loads(json.dumps(room.snapshot()))
        self.assertEqual(payload['players'][0]['dart_charge'], 0)
        ends = [row[3:5] for row in payload['world']['effects'] if row[0] == 'arc_link']
        self.assertCountEqual(ends, [list(world.box(t).center) for t in targets[:3]])
        self.assertEqual(targets[-1]['hp'], targets[-1]['max_hp'])

    def test_ally_heal_clears_nearby_rounds_and_fire_shield_counter_hits(self):
        room = RunGunRoom()
        water, fire = room.actors
        water.player.owned_characters.extend(('water', 'fire'))
        world = self.empty_lane(water)
        fire.x, fire.y = 370, 400
        water.command('hero', 'water')
        fire.command('hero', 'fire')
        near, outside = [390, 365, 0, 0, 100, Round.PULSE], [525, 365, 0, 0, 100, Round.PULSE]
        world.shots.extend((near, outside))
        water.command('skill1')
        self.assertEqual(world.shots, [outside])
        target = self.dummy(world, 412, 372)
        fire.command('skill1')
        world.shots.append([fire.x, fire.y - 25, 0, 0, 100, Round.HEAVY])
        room.step()
        self.assertEqual(fire.hp, 3)
        self.assertEqual(fire.player.fire_shield_hits, 1)
        self.assertLess(target['hp'], target['max_hp'])
