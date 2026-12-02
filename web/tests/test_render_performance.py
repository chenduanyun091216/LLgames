"""Pixel-preserving Web rendering regressions."""
from collections import OrderedDict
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

    def test_pulsing_storm_reuses_one_backing_surface(self):
        pixels = pygame.Surface((540, 420), pygame.SRCALPHA)
        target = RenderSurface(pixels, (360, 280), pixels.get_size(), (0, 0))
        storm = MagneticStorm(180, 140)
        render._effect_buffer.cache_clear()
        for now in range(1000, 1300, 17):
            with patch.object(config, 'game_ticks', return_value=now):
                storm.draw(target)
        self.assertEqual(render._effect_buffer.cache_info().misses, 1)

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
