"""The evacuation floor must match the physics, and its renderers must only composite images."""
from contextlib import ExitStack
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import pygame
from PIL import Image

from game_core import config
from game_core.arcade import font_at
from game_core.asset_loader import ASSET_DIR
from game_core.game import Game
from game_core.modes.run_gun.art import backdrop, draw_scene
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.hostile_fire import Round
from game_core.modes.run_gun.menu import menu_target
from game_core.modes.run_gun.sorties import _legacy_episode
from game_core.modes.run_gun.stage import STAGES
from game_core.modes.run_gun.terrain import build_terrain
from game_core.modes.run_gun.terrain_art import CHUNK_WIDTH, COLUMNS, GROUND_TOP, SEAM, ground_cell, ground_sheet


class EvacuationPngTests(unittest.TestCase):
    def test_painted_floor_matches_collision_on_slopes_and_at_tile_seams(self):
        height = SEAM - GROUND_TOP
        for stage, (_, length, *_) in enumerate(STAGES):
            terrain = build_terrain(stage)
            floor = ground_sheet(stage, 'floor')
            path = Path(ASSET_DIR) / 'modes/run_gun/ground' / f'floor_{stage+1:02}.png'
            with Image.open(path) as png:
                png_alpha = png.convert('RGBA').getchannel('A')
                scale = png.width // (CHUNK_WIDTH * COLUMNS)
            stations = {*range(0, length, 29), *terrain.stations,
                        *range(CHUNK_WIDTH-1, length, CHUNK_WIDTH), *range(0, length, CHUNK_WIDTH)}
            for x in sorted(stations):
                i, column = divmod(x, CHUNK_WIDTH)
                atlas_x, atlas_y = i % COLUMNS, i // COLUMNS
                cell = ground_cell(floor, atlas_x, atlas_y, height)
                y = terrain.floor_y(x) - GROUND_TOP
                # SDL on desktop tolerated an invalid palette index that drew white in the browser.
                px, py = (atlas_x * CHUNK_WIDTH + column) * scale, (atlas_y * height + y) * scale
                self.assertEqual((png_alpha.getpixel((px, py-1)), png_alpha.getpixel((px, py))), (0, 255),
                                 (stage, x))
                self.assertEqual((cell.get_at((column * scale, y * scale - 1)).a, cell.get_at((column * scale, y * scale)).a),
                                 (0, 255), (stage, x))

    def test_battle_handover_legacy_flooded_hold_and_pause_render_without_primitives(self):
        if not pygame.font.get_init():
            pygame.font.init()
            self.addCleanup(pygame.font.quit)
        # Other display tests can close SDL_ttf between cases. A Font belongs to its SDL session.
        font_at.cache_clear()
        self.addCleanup(font_at.cache_clear)
        if not pygame.display.get_surface():
            pygame.display.set_mode((640, 360), pygame.HIDDEN)
            self.addCleanup(pygame.display.quit)
        screen = pygame.Surface((640, 360))
        app = Game(desktop_controls=True)
        with patch.object(config, 'SCR', screen), ExitStack() as stack:
            for name in ('rect', 'ellipse', 'line', 'lines', 'arc', 'polygon', 'circle', 'aaline', 'aalines'):
                stack.enter_context(patch.object(pygame.draw, name, side_effect=AssertionError(name)))
            # The capsule tail used to delegate to the shared procedural lightning renderer.
            actor = RunGun(3)
            actor.encounter.shots.append([320, 300, -3, 1, 100, Round.CAPSULE])
            actor.encounter.add('sentry', actor.x + 160, actor.y - 26, 6)
            actor.encounter.call_airstrike(actor)
            draw_scene(actor, screen)
            actor.encounter.clock = actor.encounter.airstrikes[0][2]
            draw_scene(actor, screen)
            actor.mission.sortie.board((actor,), actor)
            draw_scene(actor, screen)
            old = _legacy_episode(3)
            old.phase, old.route = 'passage', 'lower'
            actor.mission.sortie.load_snapshot(dict(scene=vars(old), bonus=0, finished_at=None))
            draw_scene(actor, screen)
            with menu_target(screen):
                app._draw_pause_overlay(stats=actor.combat_stats.snapshot())

    def test_evacuation_falls_back_to_a_png_panorama_when_main_art_is_unavailable(self):
        backdrop.cache_clear()
        self.addCleanup(backdrop.cache_clear)
        with (patch.dict(os.environ, {'TTGAMES_DISABLE_IMAGE_ASSETS': '1'}),
              patch('game_core.entities.make_player_surface', side_effect=AssertionError('shared player painter'))):
            self.assertEqual(RunGun().stage, 0)
            picture = backdrop(0, (360, 200), '')
            self.assertNotEqual(picture.get_at((10, 10)), picture.get_at((10, 190)))
