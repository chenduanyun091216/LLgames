"""Pixel-preserving Web rendering regressions."""
from collections import OrderedDict
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pygame

from game_core import asset_loader, character_fields, config, entities, render
from game_core.entities import MagneticStorm
from game_core.render import RenderSurface
from game_core.sprites import _lit_sprite, _resize_sprite, blit_lit_sprite


class WebRenderPerformanceTests(unittest.TestCase):
    def test_projected_enemy_breathes_with_one_outline_per_idle_action_or_fallback_pose(self):
        from game_core import sprites
        poses = []
        for color in ((220, 40, 55), (20, 180, 230), (120, 100, 95)):
            pose = pygame.Surface((48, 40), pygame.SRCALPHA)
            pose.fill(color)
            poses.append(pose)
        idle, action, fallback = poses
        with patch.object(entities, 'make_enemy_surface', return_value=fallback):
            enemy = entities.Enemy(next(e for e in config.ENEMY_DEFS if e['key'] == 'crab'))
        enemy.x, enemy.y, enemy.breath_start_time = 100, 45, 0
        enemy.breath_base, enemy._breath_src = fallback, enemy.surface
        assets = {enemy.sprite_asset: idle, 'animations/enemies/enemy_crab_action.png': action}
        pixels = pygame.Surface((300, 240), pygame.SRCALPHA)
        target = RenderSurface(pixels, (200, 160), pixels.get_size(), (0, 0))
        center = target.point((enemy.x, enemy.y + enemy.h // 2))
        with patch.object(entities, 'image_asset', side_effect=assets.get), \
             patch.object(entities, 'scale_surface_cached', side_effect=AssertionError('logical rescale')), \
             patch.object(sprites, '_make_lit_sprite', wraps=sprites._make_lit_sprite) as outline, \
             patch.object(config, 'game_ticks') as ticks:
            for age, expected in ((0, idle), (800, idle), (3200, action), (3400, action), (0, fallback), (800, fallback)):
                if expected is fallback:
                    assets.clear()
                ticks.return_value = age
                pixels.fill((0, 0, 0, 0))
                enemy.draw(target, visual_scale=1.25)
                for actual, channel in zip(pixels.get_at(center), expected.get_at((0, 0))):
                    self.assertAlmostEqual(actual, channel, delta=5)
            self.assertEqual(outline.call_count, 3)

    def test_breathing_reuses_the_pose_outline_while_changing_visible_size(self):
        from game_core import sprites
        pixels = pygame.Surface((120, 120), pygame.SRCALPHA)
        target = RenderSurface(pixels, pixels.get_size(), pixels.get_size(), (0, 0))
        pose = pygame.Surface((80, 80), pygame.SRCALPHA)
        pygame.draw.circle(pose, 'white', (40, 40), 30)
        widths = []
        with patch.object(sprites, '_make_lit_sprite', wraps=sprites._make_lit_sprite) as outline:
            for edge in (64, 68, 74, 80):
                pixels.fill((0, 0, 0, 0))
                blit_lit_sprite(target, pose, (60 - edge // 2, 60 - edge // 2), (20, 150, 230),
                                logical_size=(edge, edge), breathing_size=(80, 80))
                bounds = pixels.get_bounding_rect()
                self.assertAlmostEqual(bounds.centerx, 60, delta=1)
                widths.append(bounds.w)
            outline.assert_called_once()
        self.assertEqual(widths, sorted(set(widths)))

    def test_expanding_air_wave_composites_only_its_ring(self):
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        size = (864, 512)
        pixels = pygame.Surface(size, pygame.SRCALPHA)
        target = RenderSurface(pixels, (480, 300), (816, 510), (23, -17), track_damage=True)
        pixels.set_clip((10, 15, 830, 475))
        duration = config.CHARACTER_FIELDS['radiation']['wave_ms']
        for x, y in ((240, 180), (20, 12), (510, 180)):
            for phase in (.17, .36, .64, .95):
                with self.subTest(origin=(x, y), phase=phase):
                    tick = round(duration * phase)
                    pixels.fill((8, 21, 93, 120))
                    with patch.object(character_fields, '_wave_bands', side_effect=lambda bounds, *_: [bounds]):
                        character_fields.draw_air_wave(target, (x, y, 0), tick)
                    expected = pygame.image.tobytes(pixels, 'RGBA')
                    target.collect_damage()
                    pixels.fill((8, 21, 93, 120))
                    character_fields.draw_air_wave(target, (x, y, 0), tick)
                    self.assertEqual(pygame.image.tobytes(pixels, 'RGBA'), expected)
                    self.assertFalse(character_fields._wave_buffer(size).get_bounding_rect())
                    dirty = target.collect_damage()
                    if (x, y, phase) == (240, 180, .95):
                        self.assertLess(sum(r.w * r.h for r in dirty), pixels.get_width() * pixels.get_height() // 2)

    def test_swift_tide_moves_fades_and_respects_the_viewport_clip(self):
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        pixels = pygame.Surface((420, 620), pygame.SRCALPHA)
        target = RenderSurface(pixels, (240, 360), (360, 540), (30, 40))
        clip = pygame.Rect(12, 52, 382, 533)
        view = pygame.Rect(target.offset, target.view_size).clip(clip)
        character_fields._swift_tide_sprite.cache_clear()

        def frame(now, until):
            pixels.set_clip(None)
            pixels.fill((0, 0, 0, 0))
            pixels.set_clip(clip)
            character_fields.draw_swift_tide(target, now, until)
            return pixels.copy()

        active = frame(870, 6000)
        moving = frame(1120, 6000)
        fading = frame(870, 990)
        expired = frame(990, 990)
        bounds = active.get_bounding_rect()
        self.assertTrue(bounds)
        self.assertTrue(view.contains(bounds))
        self.assertNotEqual(pygame.image.tobytes(active, 'RGBA'), pygame.image.tobytes(moving, 'RGBA'))
        self.assertTrue(fading.get_bounding_rect())
        self.assertLess(pygame.mask.from_surface(fading, 25).count(), pygame.mask.from_surface(active, 25).count())
        self.assertFalse(expired.get_bounding_rect())
        self.assertEqual(character_fields._swift_tide_sprite.cache_info().misses, 2)

    def test_magnetic_storm_marks_its_radius_and_reuses_one_backing_surface(self):
        pixels = pygame.Surface((540, 420), pygame.SRCALPHA)
        target = RenderSurface(pixels, (360, 280), pixels.get_size(), (0, 0))
        storm = MagneticStorm(180, 140)
        storm.spawn_time = 0
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        render._effect_buffer.cache_clear()
        edge, y = target.point((storm.x + storm.radius, storm.y))
        for fallback in (False, True):
            draw_texture = {'return_value': False} if fallback else {'wraps': entities.skill_sprite}
            with patch.object(entities, 'skill_sprite', **draw_texture):
                for now in (0, 1000, 1540, 1950):
                    with self.subTest(fallback=fallback, now=now):
                        pixels.fill((0, 0, 0, 0))
                        with patch.object(config, 'game_ticks', return_value=now), \
                                patch.object(entities, 'draw_electric_arc', wraps=entities.draw_electric_arc) as arc:
                            storm.draw(target)
                        self.assertEqual(arc.call_count, 3)
                        self.assertGreater(max(pixels.get_at((x, y)).a for x in range(edge - 4, edge + 1)), 150)
                        self.assertEqual(pixels.get_at((edge + 7, y)).a, 0)
        self.assertEqual(render._effect_buffer.cache_info().misses, 1)

    def test_orbiting_darts_connect_every_adjacent_pair(self):
        darts = entities.SpinningDarts(SimpleNamespace(x=210, y=190), duration=3000)
        darts.spawn_time = 1000
        pixels = pygame.Surface((420, 360), pygame.SRCALPHA)
        for now in (1000, 1607, 3499, 3999):
            with self.subTest(now=now), patch.object(darts, '_draw_disc'), \
                    patch.object(entities, 'draw_electric_arc', wraps=entities.draw_electric_arc) as arc:
                pixels.fill((0, 0, 0, 0))
                darts.draw(pixels, now=now)
                world = [point for point, _ in darts.dart_positions(now)]
                links = [(call.args[1], call.args[2]) for call in arc.call_args_list]
                self.assertEqual(len(links), len(world))
                dx = links[0][0][0] - world[0][0]
                dy = links[0][0][1] - world[0][1]
                local = [(x + dx, y + dy) for x, y in world]
                self.assertEqual(links, list(zip(local, local[1:] + local[:1])))
                self.assertTrue(all(call.args[4] >= 200 for call in arc.call_args_list))
                self.assertTrue(pixels.get_bounding_rect())

    def test_radiation_laser_keeps_the_same_texture_width_while_sweeping(self):
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        size = (480, 400)
        for scale in (1, 2):
            with self.subTest(scale=scale):
                laser = entities.RadiationLaser(SimpleNamespace(x=240, y=343))
                laser.spawn_time = 1000
                frames = [pygame.Surface((size[0] * scale, size[1] * scale), pygame.SRCALPHA) for _ in range(2)]
                laser.draw(RenderSurface(frames[0], size, frames[0].get_size(), (0, 0)), now=1400)
                laser.whip(1190)
                laser.whip(1340)
                laser.draw(RenderSurface(frames[1], size, frames[1].get_size(), (0, 0)), now=1400)
                centers = []
                for y in (39, 76, 125, 180, 200):
                    straight, swept = (frame.subsurface((0, y * scale, frame.get_width(), 1)) for frame in frames)
                    rest, bend = (row.get_bounding_rect(min_alpha=16) for row in (straight, swept))
                    self.assertGreater(rest.w, 0)
                    self.assertEqual(bend.w, rest.w, y)
                    self.assertEqual(pygame.image.tobytes(swept.subsurface(bend), 'RGBA'),
                                     pygame.image.tobytes(straight.subsurface(rest), 'RGBA'), y)
                    centers.append((rest.centerx, bend.centerx))
                self.assertTrue(any(rest != bend for rest, bend in centers))

    def test_frozen_actors_share_art_at_the_same_size_and_scale(self):
        size = (360, 180)
        pixels = pygame.Surface(size, pygame.SRCALPHA)
        target = RenderSurface(pixels, size, size, (0, 0))
        entities._ice_shell_art.cache_clear()
        for x in (90, 270):
            entities.draw_ice_status(target, x, 100, 65, 76, 1000, frozen=True, frozen_until=2000)
        left = pixels.subsurface((0, 0, 180, 180))
        right = pixels.subsurface((180, 0, 180, 180))
        self.assertTrue(left.get_bounding_rect())
        self.assertEqual(pygame.image.tobytes(left, 'RGBA'), pygame.image.tobytes(right, 'RGBA'))
        self.assertEqual(entities._ice_shell_art.cache_info().misses, 1)

    def test_textured_ice_wall_leaves_overlapping_contact_gaps_at_each_scale(self):
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        for scale in (1, 2):
            with self.subTest(scale=scale):
                wall = entities.IceFloor(200, 100)
                wall.w = 250
                shot = entities.BossProjectile(211, 100, 0, 1)
                area = pygame.Surface((400 * scale, 220 * scale), pygame.SRCALPHA)
                target = RenderSurface(area, (400, 220), area.get_size(), (0, 0))
                contact = pygame.Rect(166 * scale, 47 * scale, 98 * scale, 110 * scale)
                wall.draw(target)
                self.assertTrue(area.subsurface(contact).get_bounding_rect())
                self.assertTrue(wall.block_projectile(shot))
                wall.hit(200)
                wall.hit(230)
                self.assertFalse(wall.block_projectile(shot))
                area.fill((0, 0, 0, 0))
                wall.draw(target)
                self.assertFalse(area.subsurface(contact).get_bounding_rect())
                self.assertTrue(area.get_bounding_rect())

    def test_scaled_assets_keep_recent_sizes_within_the_pixel_budget(self):
        image = pygame.Surface((2, 2), pygame.SRCALPHA)
        image.fill((20, 130, 220, 170))
        with patch.multiple(asset_loader, _SCALED_CACHE=OrderedDict(), _scaled_cache_bytes=0,
                            SCALE_CACHE_LIMIT=152, _IMAGE_CACHE={'fixture.png': image}), \
                patch.object(asset_loader, '_image_path', return_value='fixture.png'):
            first = asset_loader.image_asset('fixture.png', (3, 3))
            recent = asset_loader.image_asset('fixture.png', (4, 4))
            self.assertIs(asset_loader.image_asset('fixture.png', (3, 3)), first)
            asset_loader.image_asset('fixture.png', (5, 5))
            self.assertIs(asset_loader.image_asset('fixture.png', (3, 3)), first)
            rebuilt = asset_loader.image_asset('fixture.png', (4, 4))
            self.assertIsNot(rebuilt, recent)
            self.assertEqual(pygame.image.tobytes(rebuilt, 'RGBA'), pygame.image.tobytes(recent, 'RGBA'))

    def test_web_sprite_trims_padding_without_changing_pixels(self):
        image = pygame.Surface((100, 100), pygame.SRCALPHA)
        pygame.draw.circle(image, (20, 130, 220, 170), (50, 50), 12)
        surface = pygame.Surface((240, 240), pygame.SRCALPHA)
        expected = surface.copy()
        render = RenderSurface(surface, (120, 120), (240, 240), (0, 0), track_damage=True)
        expected.blit(_lit_sprite(_resize_sprite(image, (200, 200)), (100, 200, 255), 140), (17, 17))
        blit_lit_sprite(render, image, (10, 10), (100, 200, 255))
        self.assertEqual(pygame.image.tobytes(surface, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))
        self.assertLess(sum(mask.bit_count() for mask in render._dirty_rows), 16)

    def test_offscreen_image_is_not_scaled(self):
        surface = pygame.Surface((320, 240), pygame.SRCALPHA)
        render = RenderSurface(surface, (160, 120), (320, 240), (0, 0))
        image = pygame.Surface((20, 20), pygame.SRCALPHA)
        with patch('pygame.transform.smoothscale', wraps=pygame.transform.smoothscale) as scale:
            for position in ((160, 0), (-20, 0), (0, 120), (0, -20)):
                render.blit(image, position)
        scale.assert_not_called()

    def test_vertical_damage_runs_merge_without_extra_pixels(self):
        foreground = pygame.Surface((131, 143), pygame.SRCALPHA)
        target = pygame.Surface((160, 170))
        target.fill((23, 48, 71))
        expected = target.copy()
        render = RenderSurface(foreground, foreground.get_size(), foreground.get_size(),
                               (0, 0), track_damage=True)
        render.mark(foreground.fill((180, 90, 35, 127), (32, 0, 32, 96)))
        render.mark(foreground.fill((30, 80, 200, 190), (96, 96, 35, 47)))
        expected.blit(foreground, (7, 9), special_flags=pygame.BLEND_ALPHA_SDL2)
        render.composite_onto(target, offset=(7, 9))
        self.assertEqual(pygame.image.tobytes(target, 'RGB'), pygame.image.tobytes(expected, 'RGB'))
        self.assertEqual(render._previous_areas, [pygame.Rect(32, 0, 32, 96), pygame.Rect(96, 96, 35, 47)])
        self.assertFalse(foreground.get_bounding_rect())
        self.assertFalse(any(render._dirty_rows))

    def test_partly_visible_image_preserves_pixels(self):
        for position in ((-9, 5), (152, 110)):
            surface = pygame.Surface((320, 240), pygame.SRCALPHA)
            expected = surface.copy()
            image = pygame.Surface((20, 20), pygame.SRCALPHA)
            pygame.draw.circle(image, (20, 130, 220, 170), (10, 10), 10)
            render = RenderSurface(surface, (160, 120), (320, 240), (0, 0))
            expected.blit(pygame.transform.smoothscale(image, (40, 40)), render.point(position))
            render.blit(image, position)
            self.assertEqual(pygame.image.tobytes(surface, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))

    def test_desktop_breathing_reuses_one_outline_across_sizes(self):
        from game_core import sprites
        pixels = pygame.Surface((240, 240), pygame.SRCALPHA)
        target = RenderSurface(pixels, (120, 120), pixels.get_size(), (0, 0), desktop_ui=True)
        pose = pygame.Surface((80, 80), pygame.SRCALPHA)
        pygame.draw.circle(pose, 'white', (40, 40), 30)
        with patch.object(sprites, '_make_lit_sprite', wraps=sprites._make_lit_sprite) as outline:
            for edge in (64, 68, 72, 76, 80):
                pixels.fill((0, 0, 0, 0))
                blit_lit_sprite(target, pose, (60 - edge // 2, 60 - edge // 2), (20, 150, 230),
                                logical_size=(edge, edge), breathing_size=(80, 80))
                self.assertTrue(pixels.get_bounding_rect())
            outline.assert_called_once()

    def test_diagonal_repeatable_skill_strip_caches_rotated_tiles_across_lengths(self):
        from game_core import skill_art
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        pixels = pygame.Surface((800, 600), pygame.SRCALPHA)
        target = RenderSurface(pixels, (400, 300), pixels.get_size(), (0, 0))
        skill_art._ROTATED_CACHE.clear()
        skill_art._rotated_cache_bytes = 0
        with patch('pygame.transform.rotate', wraps=pygame.transform.rotate) as rotate:
            for dist in (220, 260, 310, 360):
                end = (40 + dist * 0.707, 40 + dist * 0.707)
                skill_art.skill_strip(target, 'lightning-chain', (40, 40), end, 24, opacity=210)
            # Only the 2 seamless tiles are rotated once and reused across all target distances.
            self.assertEqual(rotate.call_count, 2)
        self.assertTrue(pixels.get_bounding_rect())

    def test_sparse_effect_layer_skips_empty_interior_damage(self):
        pixels = pygame.Surface((800, 600), pygame.SRCALPHA)
        target = RenderSurface(pixels, (400, 300), pixels.get_size(), (0, 0), track_damage=True)
        layer = render.effect_layer(target, (300, 240))
        render.Draw.line(layer, (120, 220, 255, 220), (10, 10), (290, 10), 4)
        render.Draw.line(layer, (120, 220, 255, 220), (10, 230), (290, 230), 4)
        render.blit_effect(target, layer, (50, 30))
        dirty = target.collect_damage()
        dirty_pixels = sum(rect.w * rect.h for rect in dirty)
        full_box_pixels = target.length(300) * target.length(240)
        self.assertTrue(pixels.get_bounding_rect())
        self.assertLess(dirty_pixels, full_box_pixels // 2)

    def test_reduced_effects_renders_skills_visibly_without_effect_layers(self):
        from game_core import visuals
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        pixels = pygame.Surface((640, 480), pygame.SRCALPHA)
        target = RenderSurface(pixels, (640, 480), pixels.get_size(), (0, 0))
        prev = config.reduced_effects
        try:
            config.reduced_effects = True
            owner = SimpleNamespace(x=320, y=380)
            enemy = SimpleNamespace(x=240, y=140, h=40)
            lt = entities.Lightning(320, 380, [enemy], 4, enhanced=True)
            lt.owner = owner
            lt.spawn_time = 1000
            ms = entities.MagneticStorm(320, 240)
            ms.spawn_time = 1000
            darts = entities.SpinningDarts(owner, duration=3000)
            darts.spawn_time = 1000
            burst = entities.DefeatBurst(320, 200)
            burst.age = 5
            with patch.object(config, 'game_ticks', return_value=1200), \
                    patch.object(render, 'effect_layer', side_effect=AssertionError('unexpected effect_layer')):
                for draw_fn in (
                    lambda: lt.draw(target),
                    lambda: ms.draw(target),
                    lambda: darts.draw(target, now=1200),
                    lambda: burst.draw(target),
                    lambda: character_fields.draw_air_wave(target, (320, 240, 1000), 1200),
                    lambda: character_fields.draw_swift_tide(target, 1200, 6000),
                    lambda: character_fields.draw_player_fire_armor(target, pygame.Rect(300, 350, 40, 50), 1.0, 1200),
                    lambda: visuals.draw_water_heal(target, (320, 380), 0.3),
                ):
                    pixels.fill((0, 0, 0, 0))
                    draw_fn()
                    self.assertTrue(pixels.get_bounding_rect())
        finally:
            config.reduced_effects = prev

    def test_pause_effects_toggle_layout_and_click_on_pc_and_web(self):
        from game_core import menu_dialogs
        from game_core.game import Game
        pygame.font.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        prev_reduced = config.reduced_effects
        prev_size = (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        prev_insets = config.WEB_SAFE_INSETS
        try:
            config.reduced_effects = False
            config.WEB_SAFE_INSETS = (0, 0, 0, 0)
            for desktop, web, width, height in (
                (True, False, 960, 720),
                (False, True, 960, 720),
                (False, True, 420, 780),
            ):
                with self.subTest(desktop=desktop, web=web, size=(width, height)):
                    config.SCREEN_WIDTH, config.SCREEN_HEIGHT = width, height
                    game = Game(desktop_controls=desktop, web=web)
                    panel, _, switches, quality = menu_dialogs.pause_layout(game)
                    effects = menu_dialogs.pause_effects_rect(game)
                    self.assertIsNotNone(quality)
                    self.assertIsNotNone(effects)
                    self.assertTrue(panel.contains(effects))
                    self.assertFalse(quality.colliderect(effects))
                    self.assertGreater(effects.left, quality.right)
                    for minus, plus in switches:
                        self.assertFalse(effects.colliderect(minus))
                        self.assertFalse(effects.colliderect(plus))
                    before = config.reduced_effects
                    game._handle_pause_settings(effects.center)
                    self.assertEqual(config.reduced_effects, not before)
                    game._handle_pause_settings(effects.center)
                    self.assertEqual(config.reduced_effects, before)
        finally:
            config.reduced_effects = prev_reduced
            config.SCREEN_WIDTH, config.SCREEN_HEIGHT = prev_size
            config.WEB_SAFE_INSETS = prev_insets

    def test_pause_visual_style_toggle_layout_and_cycle_on_pc_and_web(self):
        from game_core import menu_dialogs
        from game_core.game import Game
        pygame.font.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        prev_style = config.visual_style
        prev_size = (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        prev_insets = config.WEB_SAFE_INSETS
        try:
            config.WEB_SAFE_INSETS = (0, 0, 0, 0)
            for desktop, web, width, height in (
                (True, False, 960, 720),
                (False, True, 960, 720),
                (False, True, 420, 780),
            ):
                with self.subTest(desktop=desktop, web=web, size=(width, height)):
                    config.set_visual_style('default')
                    config.SCREEN_WIDTH, config.SCREEN_HEIGHT = width, height
                    game = Game(desktop_controls=desktop, web=web)
                    panel, _, switches, quality = menu_dialogs.pause_layout(game)
                    effects = menu_dialogs.pause_effects_rect(game)
                    style = menu_dialogs.pause_style_rect(game)
                    self.assertIsNotNone(style)
                    self.assertTrue(panel.contains(style))
                    self.assertFalse(style.colliderect(quality))
                    self.assertFalse(style.colliderect(effects))
                    self.assertGreater(style.left, effects.right)
                    for minus, plus in switches:
                        self.assertFalse(style.colliderect(minus))
                        self.assertFalse(style.colliderect(plus))
                    game._handle_pause_settings(style.center)
                    self.assertEqual(config.visual_style, 'vivid')
                    game._handle_pause_settings(style.center)
                    self.assertEqual(config.visual_style, 'fresh')
                    game._handle_pause_settings(style.center)
                    self.assertEqual(config.visual_style, 'default')
        finally:
            config.set_visual_style(prev_style)
            asset_loader.clear_style_caches()
            config.SCREEN_WIDTH, config.SCREEN_HEIGHT = prev_size
            config.WEB_SAFE_INSETS = prev_insets

    def test_presenter_clusters_sparse_water_drift_damage_without_full_width_bands(self):
        from game_core import visuals
        from pc.presenter import WindowsPresenter

        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        fg = pygame.Surface((1280, 720), pygame.SRCALPHA)
        rs = RenderSurface(fg, (960, 720), (1280, 720), (0, 0), track_damage=True, desktop_ui=True)
        visuals.draw_water_drift(rs, 10000)

        class _FakeTexture:
            def __init__(self, size):
                self._rect = pygame.Rect((0, 0), size)
                self.updates = []
                self.blend_mode = 0
                self.alpha = 255
                self.color = (255, 255, 255, 255)

            def get_rect(self):
                return self._rect.copy()

            def update(self, surf, area=None):
                self.updates.append(pygame.Rect((0, 0), surf.get_size()) if area is None else pygame.Rect(area))

            def draw(self, srcrect=None, dstrect=None):
                pass

        bg = pygame.Surface((1280, 720))
        presenter = WindowsPresenter.__new__(WindowsPresenter)
        presenter.window = SimpleNamespace(size=(1280, 720))
        presenter.renderer = SimpleNamespace(
            draw_color=None, clear=lambda: None, fill_rect=lambda r: None,
            draw_blend_mode=0, present=lambda: None, target=None,
        )
        presenter.target_textures = True
        presenter.background_surface = bg
        presenter.background = _FakeTexture((1280, 720))
        presenter.foreground = _FakeTexture((1280, 720))
        presenter.scene = None
        presenter.frame = None
        presenter.prepared_surface = None
        presenter.prepared_background = None
        presenter.prepared_rows = 0
        ok = presenter.draw_layers(bg, rs, pygame.Rect(0, 0, 1280, 720), pygame.Rect(0, 0, 1280, 720))
        self.assertTrue(ok)
        uploaded = sum(r.w * r.h for r in presenter.foreground.updates)
        self.assertGreater(uploaded, 0)
        self.assertLess(uploaded, 1280 * 720 * 0.20)

    def test_run_gun_stage_picker_caches_all_twelve_stage_previews(self):
        from game_core.game import Game
        from game_core.modes.run_gun.game import RunGun
        from game_core.modes.run_gun import menu as rg_menu

        pygame.font.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        prev_size = (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        prev_insets = config.WEB_SAFE_INSETS
        prev_scr = config.SCR
        try:
            config.SCREEN_WIDTH, config.SCREEN_HEIGHT = 960, 540
            config.WEB_SAFE_INSETS = (0, 0, 0, 0)
            config.SCR = pygame.Surface((960, 540))
            game = Game(desktop_controls=True, web=False)
            actor = RunGun(0, touch=False)
            target = pygame.Surface((1280, 720))
            rg_menu._stage_art.cache_clear()
            with rg_menu.menu_target(target):
                rg_menu.draw_picker(game, actor)
                misses_after_first = rg_menu._stage_art.cache_info().misses
                rg_menu.draw_picker(game, actor)
                misses_after_second = rg_menu._stage_art.cache_info().misses
            self.assertEqual(misses_after_first, misses_after_second)
        finally:
            config.SCR = prev_scr
            config.SCREEN_WIDTH, config.SCREEN_HEIGHT = prev_size
            config.WEB_SAFE_INSETS = prev_insets

    def test_run_gun_diagonal_beam_slices_and_reuses_cache(self):
        from game_core.modes.run_gun import effect_art

        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        pixels = pygame.Surface((1920, 1080), pygame.SRCALPHA)
        target = RenderSurface(pixels, (960, 540), pixels.get_size(), (0, 0))
        effect_art._rotated_beam_slices.cache_clear()
        effect_art.effect_beam(target, 'beam', (120, 460), (840, 100), 20, opacity=160)
        self.assertTrue(pixels.get_bounding_rect())
        with patch('pygame.transform.rotate', side_effect=AssertionError('unexpected uncached rotate')):
            pixels.fill((0, 0, 0, 0))
            effect_art.effect_beam(target, 'beam', (120, 460), (840, 100), 20, opacity=160)
        self.assertTrue(pixels.get_bounding_rect())

    def test_tapered_and_constant_skill_ribbons_cache_without_per_row_scaling(self):
        from game_core import skill_art

        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        pixels = pygame.Surface((960, 720), pygame.SRCALPHA)
        target = RenderSurface(pixels, (960, 720), pixels.get_size(), (0, 0))
        tapered = [(480 + i * 4, 100 + i * 20, max(6, 26 - i)) for i in range(16)]
        constant = [(520 - i * 3, 100 + i * 20, 20) for i in range(16)]
        skill_art._tapered_ribbon.cache_clear()
        skill_art.skill_ribbon(target, 'octopus-whip', tapered, vertical=True)
        skill_art.skill_ribbon(target, 'plasma-rail', constant, vertical=True)
        with patch('pygame.transform.smoothscale', side_effect=AssertionError('unexpected per-row smoothscale')):
            pixels.fill((0, 0, 0, 0))
            skill_art.skill_ribbon(target, 'octopus-whip', tapered, vertical=True)
            skill_art.skill_ribbon(target, 'plasma-rail', constant, vertical=True)
        self.assertTrue(pixels.get_bounding_rect())

    def test_zong_wobble_quantizes_and_reuses_lit_outlines(self):
        from game_core import sprites
        from game_core.bosses.special import ZongBoss

        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))
        definition = next(boss for boss in config.BOSS_DEFS if boss['key'] == 'boss_zongzong')
        boss = ZongBoss(definition, config.DIFFICULTY_PRESETS['easy'])
        pixels = pygame.Surface((1280, 720), pygame.SRCALPHA)
        target = RenderSurface(pixels, (960, 540), pixels.get_size(), (0, 0), desktop_ui=True)
        sprites._render_lit_sprite.cache_clear()
        # Warm full wobble cycle (-7..+7 degrees).
        for t in range(0, 1400, 16):
            with patch.object(config, 'game_ticks', return_value=t):
                boss.draw(target)
        with patch.object(sprites, '_make_lit_sprite', side_effect=AssertionError('unexpected mask rebuild')):
            for t in range(1400, 2200, 16):
                with patch.object(config, 'game_ticks', return_value=t):
                    boss.draw(target)
        self.assertTrue(pixels.get_bounding_rect())
