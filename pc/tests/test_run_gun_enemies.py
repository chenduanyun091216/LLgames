import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pygame

from game_core import config
from game_core.entities import Bullet
from game_core.modes.run_gun.encounter import MORTAR_FLIGHT, shield_raised, zone_bounds
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.view import SideView


class EvacuationEnemyTests(unittest.TestCase):
    def test_aimed_rounds_can_flank_chip_or_hit_a_lowered_shield(self):
        game = RunGun()
        world = game.encounter
        guard = next(unit for unit in world.units if unit['kind'] == 'bulwark')
        world.units = [guard]
        game.crabs.clear()
        box = world.box(guard)

        def shoot(side):
            shot = Bullet(box.centerx + side * 58, box.centery, config.WEAPON_DEFS['pistol'], 'pistol')
            shot.damage = 1
            self.assertIsNotNone(game.bullet_hit((shot.x, shot.y), box.center, shot))

        shoot(-1)
        self.assertEqual((guard['armor'], guard['hp']), (2, 3))
        self.assertEqual(world.events[-1][2], 'evac_shield_block')
        shoot(1)
        self.assertEqual((guard['armor'], guard['hp']), (2, 2))
        game.x, game.y = guard['x'] - 95, box.bottom
        world.advance([game])
        self.assertGreater(guard['fire'], world.clock)
        shoot(-1)
        self.assertEqual((guard['armor'], guard['hp']), (2, 1))
        while world.clock < guard['fire']:
            world.advance([game])
        lunge_x = guard['x']
        for _ in range(6):
            world.advance([game])
        self.assertLess(guard['x'], lunge_x - 20)
        self.assertFalse(shield_raised(guard, world.clock))

    def test_breaking_the_shield_keeps_it_off_and_passes_excess_damage_to_hull(self):
        game = RunGun()
        world = game.encounter
        guard = next(unit for unit in world.units if unit['kind'] == 'bulwark')
        front = world.box(guard).midleft
        world.damage(guard, 4, front, (255, 200, 70))
        self.assertEqual((guard['armor'], guard['hp']), (0, 2))
        self.assertEqual([row[2] for row in world.events], ['evac_shield_break', 'hit'])
        world.damage(guard, 1, front, (255, 200, 70))
        self.assertEqual(guard['hp'], 1)

    def test_room_mortar_marks_the_lower_deck_and_lands_after_the_shooter_dies(self):
        room = RunGunRoom(player_slots=(1, 2))
        first, second = room.actors
        world = first.encounter
        mortar = next(unit for unit in world.units if unit['kind'] == 'mortar')
        world.units = [mortar]
        first.x, first.y = 1110, 442
        second.x, second.y = 1020, 400
        world.advance(room.actors)
        first.x += 150
        for _ in range(mortar['fire'] - world.clock):
            world.advance(room.actors)
        zone, = world.zones
        self.assertEqual(zone[:3], ['mortar', 1110, 474])
        self.assertEqual(zone[3], world.clock + MORTAR_FLIGHT)
        mortar['hp'] = 0
        body = pygame.Rect(1098, 420, 24, 54)
        for _ in range(MORTAR_FLIGHT):
            self.assertFalse(world.strikes(body))
            world.advance(room.actors)
        self.assertTrue(world.strikes(body))
        self.assertFalse(world.strikes(body.move(100, 0)))
        self.assertFalse(world.strikes(body.move(0, -76)))
        self.assertTrue(zone_bounds(zone).colliderect(body))
        self.assertEqual(world.events[-1][2], 'evac_mortar_impact')
        for _ in range(13):
            world.advance(room.actors)
        self.assertFalse(world.strikes(body))

    def test_installed_client_wire_shapes_and_new_client_optional_extensions(self):
        room = RunGunRoom()
        room.camera = 710
        world = room.actors[0].encounter
        room.actors[0].mission.crew_released[0] = 5
        world.zones = [['steam', 850, 474, 40, 60], ['mortar', 910, 474, 55, 68, 1310, 355]]
        state = json.loads(json.dumps(dict(room.snapshot(), match_id='new', paused=False)))
        payload = state['world']['encounter']
        old_art = {u['kind'] for u in payload['units']}
        self.assertLessEqual(old_art, {'sentry', 'turret', 'boss', 'jelly'})
        self.assertEqual([(kind, x, floor, start, end) for kind, x, floor, start, end in payload['zones']],
                         [('steam', 850, 474, 40, 60), ('steam', 910, 474, 55, 68)])

        if not pygame.display.get_init():
            pygame.display.init()
            self.addCleanup(pygame.display.quit)
        window = pygame.Surface((960, 540))
        view = SideView()
        lan = SimpleNamespace(transport=SimpleNamespace(slot=1))
        app = SimpleNamespace(mobile_web=False, controls={}, exit_prompt=None, actor_scale_percent=100)
        with (patch.object(config, 'SCR', window), patch.object(config, 'VIEW_SIZE', window.get_size()),
              patch.object(config, 'VIEW_OFFSET', (0, 0)), patch('game_core.modes.run_gun.view.draw_scene')):
            view.frame(lan, app, state, [], True, window)
            self.assertTrue({'bulwark', 'mortar'} <= {u['kind'] for u in view.actor.encounter.units})
            self.assertEqual(view.actor.encounter.zones, world.zones)
            self.assertEqual(view.actor.mission.crew_released, room.actors[0].mission.crew_released)

            # A v1 host has neither specialist metadata nor any rescue sites.
            state['match_id'] = 'old'
            for unit in payload['units']:
                unit.pop('variant', None)
            del payload['mortar_origins'], state['world']['crew_released']
            view.frame(lan, app, state, [], True, window)
            self.assertEqual({u['kind'] for u in view.actor.encounter.units}, old_art)
            self.assertEqual(view.actor.encounter.zones, payload['zones'])
            self.assertFalse(view.actor.mission.crew_released)
