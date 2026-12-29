"""Campaign locks, operation rewards, and the transition past the old finale."""
import json
import unittest

from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.stage import STAGES
from game_core.modes.run_gun.operations import Operations


class OperationTests(unittest.TestCase):
    def test_gate_requires_both_squads_and_issues_one_shared_reward(self):
        room = RunGunRoom()
        lead, mate = room.actors
        ops, world = lead.mission.operations, lead.encounter
        gate = ops.current.gate
        for actor in room.actors:
            actor.x, actor.y = gate - 21, world.floor(gate - 21, 474).top
            actor.marker_index = sum(marker < actor.x for marker in actor.markers)
            actor.keys = {actor.bindings['right']}
            actor.safe_until = 200
            actor.hp = 1
        room.step()
        for wave in (1, 2):
            for _ in range(4):
                room.step()
            self.assertEqual(ops.wave, wave)
            self.assertLessEqual(lead.x, gate - 18)
            guards = [unit for unit in world.units if unit.get('operation') == 0 and unit['hp']]
            self.assertEqual(len(guards), 3)
            for unit in guards:
                world.damage(unit, unit['hp'], world.box(unit).center, (255, 150, 70))
            room.step()
        self.assertEqual((ops.index, lead.hp, mate.hp, lead.support_ammo, mate.support_ammo), (1, 2, 2, 3, 3))
        room.step()
        saved = json.loads(json.dumps(room.snapshot()))['world']['operations']
        client = Operations(0)
        client.load_snapshot(saved)
        self.assertEqual(client.current, ops.current)
        self.assertEqual(client.cleared_at, ops.cleared_at)
        self.assertEqual(lead.support_ammo, 3)

    def test_escort_requires_proximity_and_demolition_uses_solid_targets(self):
        game = RunGun(2)
        world, ops = game.encounter, game.mission.operations
        game.x = ops.current.gate - 25
        ops.advance(world, [game])
        self.assertTrue(ops.active)
        self.assertEqual(ops.travel, 0)
        for _ in range(470):
            game.x = ops.drone_x
            ops.advance(world, [game])
            if not ops.active:
                break
        self.assertEqual(ops.index, 1)
        rig = RunGun(1)
        ops = rig.mission.operations
        rig.x = ops.current.gate - 100
        ops.advance(rig.encounter, [rig])
        for relay in ops.relays:
            box = ops.relay_box(relay)
            target = next(row for row in rig.bullet_targets(relay[0]) if row[0] == 'relay')
            rig.apply_shot_hit(*target, box.center, relay[2], (255, 150, 90), None)
        ops.advance(rig.encounter, [rig])
        self.assertEqual(ops.index, 1)

    def test_solo_and_room_continue_past_the_lighthouse_and_win_at_stage_ten(self):
        self.assertEqual(len(STAGES), 12)
        solo = RunGun(6)
        for stage in range(7, len(STAGES)):
            solo.stage_cleared()
            self.assertEqual((solo.stage, solo.state), (stage, 'playing'))
        solo.stage_cleared()
        self.assertEqual((solo.stage, solo.state), (11, 'won'))

        room = RunGunRoom()
        for stage in range(2, len(STAGES)):
            room.start_stage(stage)
            lead = room.actors[0]
            mission = lead.mission
            mission.operations.index = len(mission.operations.route)
            mission.sortie.finished_at = 0
            mission.objectives[:] = [72, 72]
            lead.encounter.boss['hp'] = 0
            for actor in room.actors:
                actor.x, actor.y = actor.EXIT + 10, 400
            room.step()
            if stage < len(STAGES) - 1:
                self.assertEqual(room.stage, stage + 1)
            else:
                self.assertEqual(room.phase, 'won')

    def test_a_second_player_can_recover_the_cell_after_the_carrier_leaves(self):
        room = RunGunRoom()
        first, second = room.actors
        ops = first.mission.operations
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'recover')
        first.mission.sortie.finished_at = 0
        x = ops.current.gate - 550
        for actor in room.actors:
            actor.x, actor.y = x, actor.terrain.floor_y(x)
            actor.keys = set(actor.held_keys['use'])
        room.step()
        self.assertEqual(ops.carrier, first.slot)
        room.remove_player(first.slot)
        room.mode_input(second.slot, dict(type='mode_action', action='continue_solo'))
        room.step()
        self.assertEqual(ops.carrier, second.slot)
        socket = ops.current.gate - 78
        second.x, second.y = socket, second.terrain.floor_y(socket)
        room.step()
        self.assertFalse(ops.active)
        self.assertEqual(second.support_ammo, 3)

    def test_commander_is_vulnerable_after_the_two_escorts_are_defeated(self):
        game = RunGun()
        world, ops = game.encounter, game.mission.operations
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'command')
        game.x = ops.current.gate - 650
        ops.advance(world, [game])
        guards = [u for u in world.units if u.get('operation') == ops.index]
        chief, = [u for u in guards if u.get('command_shield')]
        world.damage(chief, 99, world.box(chief).center, (240, 120, 80))
        self.assertEqual(chief['hp'], chief['max_hp'])
        for unit in guards:
            if unit is not chief:
                world.damage(unit, unit['hp'], world.box(unit).center, (240, 120, 80))
        ops.advance(world, [game])
        self.assertFalse(chief['command_shield'])
        world.damage(chief, chief['hp'], world.box(chief).center, (240, 120, 80))
        ops.advance(world, [game])
        self.assertFalse(ops.active)
