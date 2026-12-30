"""Exercise the pump controls, tide sequence and lift with the shared room input."""
import json
import unittest

import pygame

from game_core.modes.run_gun.art import FieldSurface
from game_core.modes.run_gun.controls import SHOOT, USE
from game_core.modes.run_gun.effect_art import draw_steam
from game_core.modes.run_gun.finale_sorties import (
    COOLING_EXIT, COOLING_VALVES, COOLING_VENTS, LIFT_DOCK, LIFT_FLOOR, LIFT_LANES,
    TIDE_CODE, TIDE_EXIT, TIDE_SEALS, VALVE_HOLD, CoolingPump, EvacuationLift, TideChamber,
)
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.sorties import Sortie, SortieInput, make_episode
from pc.tests.test_run_gun_handovers import rescue_inputs


def direction(delta, tolerance=6):
    return 0 if abs(delta) <= tolerance else 1 if delta > 0 else -1


def pilot(scene):
    if isinstance(scene, CoolingPump):
        target = next((x for x, progress in zip(COOLING_VALVES, scene.valves) if progress < VALVE_HOLD),
                      COOLING_EXIT + 6)
        dx = direction(target - scene.x)
        if dx > 0 and any(31 < x - scene.x < 50 and scene.vent_state(index) in ('warning', 'steam')
                          for index, (x, _) in enumerate(COOLING_VENTS)):
            dx = 0
        return dict(dx=dx, use=abs(target - scene.x) < 10)
    if isinstance(scene, TideChamber):
        x, y = TIDE_EXIT if scene.index == len(TIDE_CODE) else TIDE_SEALS[TIDE_CODE[scene.index]][:2]
        dx, dy = direction(x - scene.x), direction(y - scene.y)
        return dict(dx=dx, dy=dy, use=not (dx or dy or scene.use_held))
    imminent = min((release for _, _, release in scene.debris), default=None)
    blocked = {x for x, _, release in scene.debris if release == imminent}
    target = min((x for x in LIFT_LANES if x not in blocked), key=lambda x: abs(scene.x - x))
    return dict(dx=direction(target - scene.x, 3), shoot=True)


class FinaleSortiesTests(unittest.TestCase):
    def test_steam_effect_rises_and_distinguishes_warning_from_eruption(self):
        pygame.display.init()
        if not pygame.display.get_surface():
            pygame.display.set_mode((1, 1), pygame.HIDDEN)

        def render(tick, active):
            pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
            draw_steam(FieldSurface(pixels), 480, 440, 116, 108, tick, active=active)
            return pixels

        warning = render(0, False)
        active = render(0, True)
        moving = render(9, True)
        self.assertGreater(warning.get_bounding_rect().height, 0)
        self.assertGreater(active.get_bounding_rect().height, warning.get_bounding_rect().height * 1.5)
        self.assertNotEqual(pygame.image.tobytes(active, 'RGBA'), pygame.image.tobytes(moving, 'RGBA'))

    def test_reading_an_older_pump_snapshot_keeps_its_scene_and_progress(self):
        old = Sortie(7)
        old.episode = CoolingPump()
        for _ in range(80):
            old.episode.step(SortieInput(**pilot(old.episode)))
        replica = Sortie(7)
        replica.load_snapshot(json.loads(json.dumps(old.snapshot())))
        self.assertIsInstance(replica.episode, CoolingPump)
        self.assertEqual((replica.episode.x, replica.episode.valves), (old.episode.x, old.episode.valves))
        fresh = Sortie(7)
        fresh.episode = make_episode(7)
        replica.load_snapshot(json.loads(json.dumps(fresh.snapshot())))
        self.assertEqual(replica.episode.phase, 'rescue_leg')

    def test_steam_returns_to_a_completed_valve_and_preserves_its_progress(self):
        scene = CoolingPump()
        scene.valves[0] = VALVE_HOLD
        scene.x, scene.clock = COOLING_VENTS[0][0], 132
        self.assertFalse(scene.step(SortieInput()))
        self.assertEqual((scene.x, scene.valves), (COOLING_VALVES[0], [VALVE_HOLD, 0, 0]))
        self.assertGreater(scene.recover_at, scene.clock)

    def test_wrong_tide_seal_resets_the_order_and_holding_use_does_not_repeat(self):
        scene = TideChamber()
        scene.x, scene.y, _ = TIDE_SEALS[TIDE_CODE[0]]
        scene.step(SortieInput(use=True))
        scene.step(SortieInput(use=True))
        self.assertEqual(scene.index, 1)
        scene.step(SortieInput())
        scene.step(SortieInput(use=True))
        self.assertEqual(scene.index, 0)

    def test_lift_resets_to_its_reached_service_deck(self):
        scene = EvacuationLift()
        scene.height, scene.armor = LIFT_DOCK + 200, 1
        scene.debris = [[scene.x, LIFT_FLOOR - 35, 0]]
        self.assertFalse(scene.step(SortieInput()))
        self.assertEqual((scene.height, scene.armor, scene.debris), (LIFT_DOCK, 3, []))

    def test_new_midsections_share_inputs_and_return_to_the_main_route(self):
        for stage in range(12):
            with self.subTest(stage=stage):
                room = RunGunRoom()
                room.start_stage(stage)
                leader, partner = room.party
                sortie = leader.mission.sortie
                for actor in room.party:
                    actor.x = sortie.station.x
                    actor.y = actor.terrain.floor_y(actor.x)
                room.mode_input(2, dict(type='mode_input', x=0, y=0, held=USE))
                room.step()
                wire = json.loads(json.dumps(room.snapshot()))['world']['sortie']
                client = Sortie(stage)
                client.load_snapshot(wire)
                self.assertEqual(client.episode.brief(), sortie.episode.brief())
                for _ in range(600):
                    controls = rescue_inputs(sortie.episode)
                    room.mode_input(1, dict(type='mode_input', x=controls.dx, y=controls.dy, held=0))
                    held = SHOOT * controls.shoot + USE * controls.use
                    room.mode_input(2, dict(type='mode_input', x=0, y=0, held=held))
                    room.step()
                    if sortie.episode is None:
                        break
                else:
                    self.fail(sortie.episode.brief())
                self.assertEqual(leader.x, sortie.station.exit_x)
                self.assertEqual(leader.checkpoint, (leader.x, leader.y))
                self.assertEqual((leader.support_ammo, partner.support_ammo), (sortie.bonus, sortie.bonus))
