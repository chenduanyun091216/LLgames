import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pygame

from game_core import config
from game_core.entities import Bullet
from game_core.modes.run_gun.art import FieldSurface
from game_core.modes.run_gun.encounter import MORTAR_FLIGHT, shield_raised, zone_bounds
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round, draw_rays
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.specialists import SPECIALISTS
from game_core.modes.run_gun.view import SideView


class EvacuationEnemyTests(unittest.TestCase):
    def test_patrol_types_appear_on_the_route_and_attack_differently(self):
        for kind in ('rusher', 'stinger', 'spitter'):
            with self.subTest(kind=kind):
                game = RunGun()
                world = game.encounter
                unit = next(unit for unit in world.units if unit['kind'] == kind)
                world.units = [unit]
                game.x = unit['x'] + 106
                game.y = game.terrain.floor_y(game.x)
                for _ in range(SPECIALISTS[kind].warning + 6):
                    world.advance([game])
                if kind == 'rusher':
                    self.assertGreater(unit['x'], unit['home_x'] + 20)
                    self.assertGreater(unit['dash_until'], world.clock)
                    self.assertFalse(world.shots)
                elif kind == 'stinger':
                    self.assertEqual([shot[5] for shot in world.shots], [Round.SHARD, Round.SHARD])
                    self.assertTrue(all(shot[3] > 0 for shot in world.shots))
                else:
                    shell, = world.shots
                    self.assertEqual(shell[5], Round.CINDER)
                    lift = shell[3]
                    self.assertLess(lift, 0)
                    world.advance([game])
                    self.assertGreater(shell[3], lift)

    def test_ray_charge_does_not_draw_along_the_attack_path(self):
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
            self.addCleanup(pygame.display.quit)
        pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
        scene = FieldSurface(pixels)
        ray = (150, 270, 750, 270, 61, 87, 1, (199, 163, 255))
        draw_rays(scene, (ray,), 0, 60)
        self.assertLessEqual(pixels.get_bounding_rect().right, 173)
        self.assertGreater(pixels.get_bounding_rect().w, 0)
        self.assertEqual(pixels.get_at((450, 270)).a, 0)

        pixels.fill((0, 0, 0, 0))
        draw_rays(scene, (ray,), 0, 61)
        self.assertGreater(pixels.get_at((450, 270)).a, 40)

    def test_aimed_rounds_can_flank_chip_or_hit_a_lowered_shield(self):
        game = RunGun()
        world = game.encounter
        guard = next(unit for unit in world.units if unit['kind'] == 'bulwark')
        world.units = [guard]
        game.crabs.clear()
        box = world.box(guard)
        initial_hp = guard['hp']

        def shoot(side):
            shot = Bullet(box.centerx + side * 58, box.centery, config.WEAPON_DEFS['pistol'], 'pistol')
            shot.damage = 1
            self.assertIsNotNone(game.bullet_hit((shot.x, shot.y), box.center, shot))

        shoot(-1)
        self.assertEqual((guard['armor'], guard['hp']), (2, initial_hp))
        self.assertEqual(world.events[-1][2], 'evac_shield_block')
        shoot(1)
        self.assertEqual((guard['armor'], guard['hp']), (2, initial_hp - 1))
        game.x, game.y = guard['x'] - 95, box.bottom
        for _ in range(12):
            world.advance([game])
            if guard['fire']:
                break
        self.assertGreater(guard['fire'], world.clock)
        shoot(-1)
        self.assertEqual((guard['armor'], guard['hp']), (2, initial_hp - 2))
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
        initial_hp = guard['hp']
        world.damage(guard, 4, front, (255, 200, 70))
        self.assertEqual((guard['armor'], guard['hp']), (0, initial_hp - 1))
        self.assertEqual([row[2] for row in world.events], ['evac_shield_break', 'hit'])
        world.damage(guard, 1, front, (255, 200, 70))
        self.assertEqual(guard['hp'], initial_hp - 2)

    def test_bulwark_shield_opens_without_waiting_for_a_nearby_player(self):
        game = RunGun()
        world = game.encounter
        guard = next(unit for unit in world.units if unit['kind'] == 'bulwark')
        self.assertTrue(shield_raised(guard, world.clock))
        self.assertFalse(shield_raised(guard, world.clock + 90))
        self.assertTrue(shield_raised(guard, world.clock + 165))
        world.damage(guard, guard['armor'], world.box(guard).midleft, (255, 200, 70))
        self.assertFalse(shield_raised(guard, world.clock + 165))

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
            self.assertTrue({'bulwark', 'mortar', 'stinger'} <= {u['kind'] for u in view.actor.encounter.units})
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
