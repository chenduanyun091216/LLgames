import unittest
from unittest.mock import Mock, patch

import pygame

from game_core import config
from game_core.game import Game, GameState
from game_core.render import RenderSurface, trim_transparent
from game_core.visuals import _glow, draw_glow, draw_water_drift


class RenderTests(unittest.TestCase):
    def test_busy_frames_finish_started_bands_across_a_reduction_without_opening_whole_images(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PIL import Image
        from game_core import asset_loader, background
        from game_core.main import _CampaignPreload

        pygame.display.set_mode((64, 64))
        old, reduced = (96, 80), (48, 40)
        preload = _CampaignPreload(None)
        background.clear_background_cache()
        self.addCleanup(background.clear_background_cache)
        with TemporaryDirectory() as temp:
            directory = Path(temp) / 'backgrounds' / 'bg7-bands'
            directory.mkdir(parents=True)
            (directory / 'size.txt').write_text('96 155 64', encoding='ascii')
            for y in (0, 64, 128):
                Image.new('RGB', (96, min(64, 155 - y)), (y, 0, 0)).save(directory / f'{y}.jpg')
            with patch.object(asset_loader, 'ASSET_DIR', temp), patch.object(background, 'image_variant', return_value=''), \
                 patch.object(asset_loader, 'image_variant', return_value=''), \
                 patch.object(pygame.image, 'load', wraps=pygame.image.load) as decode, \
                 patch.object(background, 'cover_image_asset', side_effect=AssertionError('whole image decode')):
                preload.advance(7, old, browser_ready=True)
                background.set_web_panorama_reduction(old, reduced)
                for _ in range(7):
                    preload.advance(7, reduced, browser_ready=False, busy_band_interval=8)
                self.assertEqual(decode.call_count, 1)
                for _ in range(9):
                    preload.advance(7, reduced, browser_ready=False, busy_band_interval=8)
                self.assertEqual([Path(c.args[0]).name for c in decode.call_args_list], ['0.jpg', '64.jpg', '128.jpg'])
                self.assertEqual(background.scrolling_background_art(7, reduced, 0).get_size(), reduced)
                # Missing band files and unprepared full images wait for an idle frame.
                with patch('game_core.bosses.whale_scene.background', side_effect=AssertionError('whale decode')):
                    for level in (8, 12):
                        for _ in range(16):
                            preload.advance(level, reduced, browser_ready=False, busy_band_interval=1)

    def test_automatic_downscale_reuses_only_a_loaded_panorama_of_the_same_level_and_pack(self):
        from game_core import asset_loader, background

        old, new = (40, 28), (20, 14)
        original = pygame.Surface((40, 64))
        original.fill('orange', (0, 0, 40, 32))
        original.fill('blue', (0, 32, 40, 32))
        background.clear_background_cache()
        self.addCleanup(background.clear_background_cache)
        with patch.object(asset_loader, '_BROWSER', True), \
             patch.object(background, 'cover_image_asset', return_value=original.copy()) as decode:
            large = background.load_panorama(3, old, 'images-hd')
            background.set_web_panorama_reduction(old, new)
            small = background.load_panorama(3, new, 'images-hd')
            self.assertEqual(decode.call_count, 1)
            self.assertEqual(small.get_size(), (20, 32))
            self.assertEqual(small.get_at((0, 0)), large.get_at((0, 0)))
            self.assertEqual(small.get_at((0, 31)), large.get_at((0, 63)))
            # A cold level or different texture pack goes straight to its requested size.
            background.load_panorama(4, new, 'images-hd')
            background.load_panorama(3, new, '')
            self.assertEqual([(call.args[0], call.args[1], call.kwargs['variant']) for call in decode.call_args_list],
                             [('backgrounds/bg3', old, 'images-hd'), ('backgrounds/bg4', new, 'images-hd'),
                              ('backgrounds/bg3', new, '')])

    def test_prepared_panorama_decodes_one_band_per_step_including_the_last_partial_band(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PIL import Image
        from game_core import asset_loader, background
        from web.build import prepare_image

        pygame.display.set_mode((64, 64))
        browser_format = pygame.Surface((1, 1), depth=32, masks=(0xff, 0xff00, 0xff0000, 0))
        load_image = pygame.image.load

        def load_browser_image(path):
            image = load_image(path)
            decoded = Mock(wraps=image)
            # Web's display stores red and blue in the opposite order from a plain 32-bit surface.
            decoded.convert.side_effect = lambda target=browser_format: image.convert(target)
            return decoded

        background.clear_background_cache()
        self.addCleanup(background.clear_background_cache)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'bg7.png'
            image = Image.new('RGB', (96, 155))
            for y in range(155):
                image.paste((y, 80, 200), (0, y, 96, y + 1))
            image.save(source)
            assets = root / 'images'
            prepare_image(source, assets / 'backgrounds', root / 'images-hd/backgrounds')
            with patch.object(asset_loader, 'ASSET_DIR', str(assets)), \
                 patch.object(pygame.image, 'load', side_effect=load_browser_image) as load:
                key = (7, (96, 80), '')
                reference = background.load_panorama(*key)
                background.load_panorama.cache_clear()
                load.reset_mock()
                steps = background.prepare_web_panorama(*key)
                for count in range(1, 4):
                    next(steps)
                    self.assertEqual(load.call_count, count)
                with self.assertRaises(StopIteration):
                    next(steps)
                prepared = background.load_panorama(*key)
                self.assertEqual(load.call_count, 3)
                self.assertEqual(prepared.get_size(), reference.get_size())
                for y in range(reference.get_height()):
                    for actual, expected in zip(prepared.get_at((48, y)), reference.get_at((48, y))):
                        self.assertAlmostEqual(actual, expected, delta=3)

    def test_whale_intro_uses_the_prepared_water_bands_after_render_size_reduction(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from PIL import Image
        from game_core import asset_loader, background
        from game_core.bosses import whale_scene
        from game_core.main import _CampaignPreload
        from web.build import prepare_image

        pygame.display.set_mode((64, 64))
        background.clear_background_cache()
        self.addCleanup(background.clear_background_cache)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'whale-water.png'
            image = Image.new('RGB', (96, 155))
            for y in range(155):
                image.paste((y, 80, 200), (0, y, 96, y + 1))
            image.save(source)
            assets = root / 'images'
            prepare_image(source, assets / 'backgrounds', root / 'images-hd/backgrounds')
            size, smaller = (64, 36), (32, 18)
            preload = _CampaignPreload(None)
            with patch.object(asset_loader, 'ASSET_DIR', str(assets)), \
                 patch.object(asset_loader, 'image_variant', return_value=''), \
                 patch.object(pygame.image, 'load', wraps=pygame.image.load) as decode:
                preload.advance(12, size, browser_ready=False, busy_band_interval=1)
                background.set_web_panorama_reduction(size, smaller)
                preload.advance(12, smaller, browser_ready=False, busy_band_interval=1)
                water = whale_scene.background('intro', smaller)
                self.assertEqual([Path(call.args[0]).name for call in decode.call_args_list], ['0.jpg', '64.jpg'])
                self.assertEqual(water.get_size(), smaller)
                for point, red in (((0, 0), 51), ((31, 17), 102)):
                    for actual, expected in zip(water.get_at(point), (red, 80, 200)):
                        self.assertAlmostEqual(actual, expected, delta=3)

    def test_scroll_reuses_filtered_rows_across_nearby_frames(self):
        from game_core import background
        panorama = pygame.Surface((8, 600))
        for y in range(600):
            panorama.fill((y % 251, 0, 0), (0, y, 8, 1))
        target = pygame.Surface((8, 256))
        with patch.object(background, '_background_panorama', return_value=panorama):
            for y in (33.5, 32.5):
                background.draw_scrolling_background_art(target, (0, 0), 1, target.get_size(), 1 - y / 344)
                for row in (0, 31, 62, 63, 64, 255):
                    self.assertAlmostEqual(target.get_at((0, row)).r, (int(y) + row) % 251 + .5, delta=1)
                if y == 33.5:
                    misses = background._filtered_rows.cache_info().misses
            self.assertEqual(background._filtered_rows.cache_info().misses, misses)

    def test_fractional_background_scroll_blends_adjacent_rows(self):
        from game_core.background import draw_scrolling_background_art

        panorama = pygame.Surface((2, 4))
        for y, red in enumerate((0, 100, 200, 0)):
            panorama.fill((red, 0, 0), (0, y, 2, 1))
        target = pygame.Surface((4, 4))
        with patch('game_core.background._background_panorama', return_value=panorama):
            for progress, expected in ((1, 0), (.875, 25), (.75, 50), (.625, 75), (.5, 100),
                                       (.125, 175), (.01, 200), (0, 200)):
                self.assertTrue(draw_scrolling_background_art(target, (1, 1), 1, (2, 2), progress))
                self.assertAlmostEqual(target.get_at((1, 1)).r, expected, delta=1)
                self.assertEqual(target.get_at((0, 1)).r, 0)
        with patch('game_core.background._background_panorama', return_value=None):
            self.assertFalse(draw_scrolling_background_art(target, (1, 1), 1, (2, 2), .75))

    def test_web_scrim_keeps_the_same_pixels_at_fractional_scale(self):
        game = Game.__new__(Game)
        game.web = True
        pixels = pygame.Surface((130, 80), pygame.SRCALPHA)
        pixels.fill((45, 60, 75, 155))
        expected = pixels.copy()
        logical = (80, 40)
        view = (124, 62)
        offset = (3, 9)
        scrim = pygame.Surface(logical, pygame.SRCALPHA)
        scrim.fill((2, 16, 25))
        scrim.set_alpha(100)
        RenderSurface(expected, logical, view, offset).blit(scrim, (0, 0))
        with patch.object(config, 'SCR', RenderSurface(pixels, logical, view, offset)):
            game._draw_scrim(100)
        self.assertEqual(pygame.image.tobytes(pixels, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))

    def test_desktop_scrim_preserves_alpha_on_transparent_layer(self):
        game = Game.__new__(Game)
        game.web = False
        pixels = pygame.Surface((64, 48), pygame.SRCALPHA)
        pixels.fill((0, 0, 0, 0))
        with patch.object(config, 'SCR', RenderSurface(pixels, (64, 48), (64, 48), (0, 0))):
            game._draw_scrim(145, (1, 13, 17))
        self.assertEqual(pixels.get_at((10, 10)), (1, 13, 17, 145))

    def test_background_transition_preserves_alpha_on_transparent_layer(self):
        pygame.display.set_mode((64, 48))
        game = Game.__new__(Game)
        game.web = False
        game.online_view = False
        game.state = GameState.PLAYING
        game.difficulty = None
        game.finale_whale = None
        game.player_hit_impact = None
        game.exit_prompt = None
        game.bg_transition_prev = pygame.Surface((64, 48)).convert()
        game.bg_transition_prev.fill((120, 160, 200))
        game.bg_transition_until = 1900
        game.level_transition_end = 0
        game.level_fade_in_until = 0
        game.level_title_until = 0
        game.boss_intro_until = 0
        pixels = pygame.Surface((64, 48), pygame.SRCALPHA)
        pixels.fill((0, 0, 0, 0))
        target = RenderSurface(pixels, (64, 48), (64, 48), (0, 0))
        with patch.object(config, 'SCR', target), \
                patch.object(config, 'game_ticks', return_value=1450), \
                patch.object(game, '_draw_game'), \
                patch.object(game, 'web_level_intro_active', return_value=False), \
                patch.object(game, 'campaign_boss_intro_active', return_value=False):
            game._draw_scene(None, draw_background=False, draw_level_fade=False,
                             draw_intro_scrim=False, draw_whale_motion=False, blank_foreground=False)
        color = pixels.get_at((10, 10))
        self.assertGreater(color.a, 0)
        self.assertLess(color.a, 255)

    def test_cached_glow_preserves_changing_opacity(self):
        pixels = pygame.Surface((140, 140), pygame.SRCALPHA)
        expected = pixels.copy()
        logical = (80, 80)
        center = (40, 38)
        color = (210, 124, 61)
        render = RenderSurface(pixels, logical, pixels.get_size(), (0, 0))
        baseline = RenderSurface(expected, logical, expected.get_size(), (0, 0))
        art = _glow(21, color).copy()
        draw_glow(render, center, 21, color)
        for opacity in (64, 190, 0, 255):
            pixels.fill((0, 0, 0, 0))
            expected.fill((0, 0, 0, 0))
            art.set_alpha(opacity)
            baseline.blit(art, art.get_rect(center=center))
            with patch('pygame.transform.smoothscale', wraps=pygame.transform.smoothscale) as scale:
                draw_glow(render, center, 21, color, opacity)
            scale.assert_not_called()
            self.assertEqual(pygame.image.tobytes(pixels, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))

    def test_cached_trim_preserves_centered_art_and_limits_damage(self):
        art = pygame.Surface((80, 80), pygame.SRCALPHA)
        art.fill((80, 170, 200, 120), (31, 35, 18, 11))
        original = pygame.Surface((120, 120), pygame.SRCALPHA)
        original.blit(art, art.get_rect(center=(60, 60)))
        cropped, dx, dy = trim_transparent(art)
        actual = pygame.Surface(original.get_size(), pygame.SRCALPHA)
        actual.blit(cropped, (60 + dx, 60 + dy))
        self.assertEqual(cropped.get_size(), (18, 11))
        self.assertIs(cropped, trim_transparent(art)[0])
        self.assertEqual(pygame.image.tobytes(actual, 'RGBA'), pygame.image.tobytes(original, 'RGBA'))

    def test_restore_background_also_clears_margins(self):
        size = (100, 101)
        target = pygame.Surface(size)
        foreground = pygame.Surface(size, pygame.SRCALPHA)
        background = pygame.Surface((100, 99))
        background.fill('green')
        expected = target.copy()
        expected.fill('blue')
        expected.blit(background, (0, 1))
        target.blit(expected, (0, 0))
        rendered = RenderSurface(foreground, (100, 99), (100, 99), (0, 1), track_damage=True)
        rendered.mark(foreground.fill('red', (44, 0, 10, 101)))
        rendered.composite_onto(target)
        rendered.restore_background(target, background, 'blue')
        self.assertEqual(pygame.image.tobytes(target, 'RGB'), pygame.image.tobytes(expected, 'RGB'))

    def test_steady_bubbles_reuse_scaled_art(self):
        pixels = pygame.Surface((1688, 780), pygame.SRCALPHA)
        rendered = RenderSurface(pixels, (960, 444), pixels.get_size(), (0, 0))
        draw_water_drift(rendered, 0)
        expected = pygame.image.tobytes(pixels, 'RGBA')
        pixels.fill((0, 0, 0, 0))
        with patch('pygame.transform.smoothscale', wraps=pygame.transform.smoothscale) as scale:
            draw_water_drift(rendered, 0)
        scale.assert_not_called()
        self.assertEqual(pygame.image.tobytes(pixels, 'RGBA'), expected)

    def test_offset_tile_composite_matches_full_world_blit(self):
        target = pygame.Surface((260, 200))
        target.fill((27, 85, 140))
        expected = target.copy()
        foreground = pygame.Surface((200, 140), pygame.SRCALPHA)
        rendered = RenderSurface(foreground, (200, 140), (200, 140), (0, 0), track_damage=True)
        rendered.mark(pygame.draw.circle(foreground, (230, 105, 12, 130), (57, 64), 22))
        rendered.mark(pygame.draw.rect(foreground, (0, 40, 220, 180), (182, 110, 18, 30)))
        expected.blit(foreground, (19, 23))
        rendered.composite_onto(target, offset=(19, 23), blit_flags=0)
        self.assertEqual(pygame.image.tobytes(target, 'RGB'), pygame.image.tobytes(expected, 'RGB'))
        self.assertFalse(foreground.get_bounding_rect())

    def test_niu_boss_draws_all_three_lightning_bolts_on_render_surface(self):
        from game_core import config
        from game_core.bosses.special import NiuBoss

        pygame.font.init()
        self.addCleanup(pygame.font.quit)
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        config.campaign_time_ms = 2000
        boss = NiuBoss(config.BOSS_DEFS[6], config.DIFFICULTY_PRESETS['medium'])
        boss.x, boss.y = 480, 120
        boss.lightning_xs = (200, 480, 760)
        boss.lightning_warning_until = 1500
        boss.lightning_until = 3000
        pixels = pygame.Surface((960, 720), pygame.SRCALPHA)
        rendered = RenderSurface(pixels, (960, 720), (960, 720), (0, 0))
        boss.draw(rendered)
        for x in boss.lightning_xs:
            column = pixels.subsurface((x - 40, 300, 80, 360))
            self.assertTrue(column.get_bounding_rect(), f'expected lightning bolt at x={x}')

    def test_piloted_mech_draws_side_pilot_badge_for_all_roles(self):
        from game_core.modes.run_gun import art as _run_gun_art  # noqa: F401
        from game_core.modes.run_gun.mech import TitanMech
        from game_core.modes.run_gun.mech_art import _pilot_role_meta, clear_caches, draw_titan_mech

        pygame.font.init()
        self.addCleanup(pygame.font.quit)
        self.addCleanup(clear_caches)
        mech = TitanMech(0, 360.0, 420.0)
        mech.state = 'piloted'
        mech.energy_until = 9999
        for role, expected_name in ((None, '渔人'), ('fire', '火人'), ('ice', '冰人'),
                                    ('water', '水人'), ('radiation', '辐射')):
            _, name, _ = _pilot_role_meta(role)
            self.assertEqual(name, expected_name)
            pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
            rendered = RenderSurface(pixels, (960, 540), (960, 540), (0, 0))
            mech.facing = 1
            mech.pilot_character = role
            draw_titan_mech(rendered, mech, 0.0, 60)
            left_side = pixels.subsurface((220, 310, 100, 70))
            self.assertTrue(left_side.get_bounding_rect(), f'expected left-side pilot badge for {role}')

        # Standby (unpiloted) mech must not draw a pilot badge on its side.
        mech.state = 'standby'
        mech.pilot_character = None
        pixels = pygame.Surface((960, 540), pygame.SRCALPHA)
        rendered = RenderSurface(pixels, (960, 540), (960, 540), (0, 0))
        draw_titan_mech(rendered, mech, 0.0, 60)
        left_side = pixels.subsurface((220, 310, 90, 70))
        self.assertFalse(left_side.get_bounding_rect(), 'standby mech should not draw a pilot badge')

    def test_mech_only_blinks_for_1s_after_taking_damage(self):
        from game_core.modes.run_gun.art import draw_scene
        from game_core.modes.run_gun.game import RunGun
        from game_core.modes.run_gun.mech import MECH_HURT_INVULN_TICKS, summon_mech

        pygame.font.init()
        self.addCleanup(pygame.font.quit)
        game = RunGun(stage=0)
        game.x = 340.0
        game.y = float(game.encounter.destructible_terrain.floor_y(game.x))
        mech = summon_mech(game.encounter, game.x, game.facing)
        mech.state = 'standby'
        mech.x, mech.y = game.x, game.y
        mech.board(game, game.encounter)
        # Boarding and ramming grant safe_until invulnerability, but must NOT trigger damage blinking.
        mech.start_ram(game, game.encounter)
        self.assertGreater(game.safe_until, game.encounter.clock)
        self.assertEqual(mech.hurt_blink_until, 0)
        game.tick = game.encounter.clock = 4  # tick % 6 == 4 (blink-off phase if blinking)
        target = pygame.Surface((960, 540))
        with patch('game_core.modes.run_gun.art.draw_titan_mech') as draw_mech:
            draw_scene(game, target)
        self.assertTrue(any(call.args[1] is mech for call in draw_mech.call_args_list))

        # Taking a real hit sets a 1.0s (60-tick) damage blink window.
        mech.take_hit(game, game.encounter, (mech.x, mech.y - 40))
        self.assertEqual(mech.hurt_blink_until, game.encounter.clock + MECH_HURT_INVULN_TICKS)
        with patch('game_core.modes.run_gun.art.draw_titan_mech') as draw_mech:
            draw_scene(game, target)
        self.assertFalse(any(call.args[1] is mech for call in draw_mech.call_args_list))

        # After 1.0s elapses, mech stops blinking even on a blink-off tick phase.
        game.tick = game.encounter.clock = mech.hurt_blink_until + 4
        with patch('game_core.modes.run_gun.art.draw_titan_mech') as draw_mech:
            draw_scene(game, target)
        self.assertTrue(any(call.args[1] is mech for call in draw_mech.call_args_list))
