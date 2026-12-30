"""Campaign locks, operation rewards, and the transition past the old finale."""
import json
import unittest

import pygame

from game_core import config
from game_core.asset_loader import image_asset
from game_core.entities import Bullet
from game_core.modes.run_gun.art import FieldSurface, draw_operation
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.stage import STAGES
from game_core.modes.run_gun.operations import COMMAND_SHIELD_HP, Operations


class OperationTests(unittest.TestCase):
    def test_active_operation_draws_its_isolation_barrier(self):
        pygame.display.init()
        pygame.font.init()
        if not pygame.display.get_surface():
            pygame.display.set_mode((1, 1), pygame.HIDDEN)
        self.assertIsNotNone(image_asset('modes/run_gun/scenery/operation_barrier.png'))
        game = RunGun(10)
        ops = game.mission.operations
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'recover')
        game.x = ops.current.gate - 650
        ops.advance(game.encounter, [game])
        camera = ops.current.gate - 480
        pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
        draw_operation(FieldSurface(pixels), game, camera)
        self.assertGreater(pixels.subsurface((455, 150, 50, 200)).get_bounding_rect().height, 150)
        pixels.fill((0, 0, 0, 0))
        ops.active = False
        draw_operation(FieldSurface(pixels), game, camera)
        self.assertEqual(pixels.get_bounding_rect().height, 0)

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
        world.damage(chief, 1, world.box(chief).center, (240, 120, 80))
        self.assertEqual(chief['hp'], chief['max_hp'])
        for unit in guards:
            if unit is not chief:
                world.damage(unit, unit['hp'], world.box(unit).center, (240, 120, 80))
        ops.advance(world, [game])
        self.assertFalse(chief['command_shield'])
        world.damage(chief, chief['hp'], world.box(chief).center, (240, 120, 80))
        ops.advance(world, [game])
        self.assertFalse(ops.active)

    def test_commander_shield_can_be_shot_down_before_escorts(self):
        game = RunGun()
        world, ops = game.encounter, game.mission.operations
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'command')
        game.x = ops.current.gate - 650
        ops.advance(world, [game])
        guards = [u for u in world.units if u.get('operation') == ops.index]
        chief = next(u for u in guards if u.get('command_shield'))
        world.units = guards
        game.crabs.clear()
        box = world.box(chief)
        for _ in range(COMMAND_SHIELD_HP):
            shot = Bullet(box.left - 20, box.centery, config.WEAPON_DEFS['pistol'], 'pistol')
            shot.damage = 1
            self.assertIsNotNone(game.bullet_hit((shot.x, shot.y), box.center, shot))
        self.assertFalse(chief['command_shield'])
        self.assertEqual(chief['hp'], chief['max_hp'])
        self.assertEqual(sum(u['hp'] > 0 for u in guards if u is not chief), 2)
        self.assertEqual(sum(e[2] == 'evac_shield_break' for e in world.events), 1)
        ops.advance(world, [game])
        self.assertEqual(ops.wave, 2)
        world.damage(chief, 1, box.center, (240, 120, 80))
        self.assertLess(chief['hp'], chief['max_hp'])

    def test_commander_shield_expires_even_if_escorts_live(self):
        game = RunGun()
        world, ops = game.encounter, game.mission.operations
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'command')
        game.x = ops.current.gate - 650
        ops.advance(world, [game])
        chief = next(u for u in world.units if u.get('command_shield'))
        game.x = chief['x'] - 1200  # Expiration must not depend on the enemy being in the active range.
        world.clock += 479
        world.advance([game])
        self.assertFalse(chief['command_shield'])
        self.assertEqual(chief['hp'], chief['max_hp'])
        ops.advance(world, [game])
        self.assertEqual(ops.wave, 2)

    def test_commander_shield_break_and_progress_are_shared_in_room_snapshots(self):
        room = RunGunRoom(player_slots=(1, 2))
        first, second = room.actors
        world, ops = first.encounter, first.mission.operations
        self.assertIs(world, second.encounter)
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'command')
        first.x = ops.current.gate - 650
        ops.advance(world, [first, second])
        chief = next(u for u in world.units if u.get('command_shield'))
        point = world.box(chief).center
        world.damage(chief, 5, point, (240, 120, 80))
        snap = world.snapshot(chief['x'] - 200)
        shared = next(u for u in snap['units'] if u['id'] == chief['id'])
        self.assertEqual(shared['command_shield_hp'], COMMAND_SHIELD_HP - 5)
        world.damage(chief, COMMAND_SHIELD_HP, point, (240, 120, 80))
        self.assertFalse(chief['command_shield'])
        self.assertEqual(chief['hp'], chief['max_hp'] - 5)

    def test_shield_bearing_commander_has_no_second_hidden_shield(self):
        game = RunGun(7)
        world, ops = game.encounter, game.mission.operations
        ops.index = next(i for i, spec in enumerate(ops.route) if spec.task == 'command')
        game.x = ops.current.gate - 650
        ops.advance(world, [game])
        chief = next(u for u in world.units if u.get('command_shield'))
        self.assertEqual(chief['kind'], 'bulwark')
        self.assertEqual(chief['armor'], 0)
        world.damage(chief, COMMAND_SHIELD_HP + 1, world.box(chief).midleft, (240, 120, 80))
        self.assertFalse(chief['command_shield'])
        self.assertEqual(chief['hp'], chief['max_hp'] - 1)
