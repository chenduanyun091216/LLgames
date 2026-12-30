"""PC 和 Web 共用的异步游戏入口。"""
import asyncio
import ctypes
from functools import lru_cache
import json
import math
from pathlib import Path
import platform
import sys
from time import perf_counter, sleep

import pygame

from . import asset_loader, boss_hud, config
from .config import FPS
from .modes.run_gun.controls import web_toolbar
from .render import RenderSurface, trim_transparent


FRAME_TIMING_TOLERANCE = 0.002
STANDARD_BROWSER_RENDER_DENSITY = 1.15
STANDARD_MAX_VIEW = (1800, 960)
HD_MAX_VIEW = (2560, 1200)
BROWSER_QUALITIES = (1.5, 1.75, 2)


def _disable_windows_ime():
    """Detach Windows IME (IMM32/TSF) from the game window so Shift dash never toggles Chinese IME."""
    if sys.platform != 'win32':
        return False
    try:
        if pygame.display.get_driver() != 'windows':
            return False
        hwnd = pygame.display.get_wm_info().get('window')
        if not hwnd:
            hwnd = ctypes.windll.user32.GetActiveWindow()
        if not hwnd:
            return False
        imm32 = ctypes.windll.imm32
        imm32.ImmAssociateContextEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        imm32.ImmAssociateContextEx.restype = ctypes.c_int
        return bool(imm32.ImmAssociateContextEx(ctypes.c_void_p(hwnd), ctypes.c_void_p(0), 0))
    except Exception:
        return False


def _load_desktop_level_art(level, size, variant, title_assets, effect_assets):
    from .background import load_panorama

    if level == 12:
        from .bosses.whale_scene import background, jaw_layers
        from .bosses.whale_motion import _body_columns
        panorama = background('outside', size, variant)
        if panorama is not None:
            panorama = panorama.get_abs_parent()
        background('inhaling', size, variant)
        background('inside', size, variant)
        jaw_layers(size, size, variant)
        effect_assets = (*effect_assets, 'ui/leviathan.png')
    else:
        panorama = load_panorama(level, size, variant)
    images = asset_loader.prepare_images(title_assets, variant)
    for surface, _ in images.values():
        trim_transparent(surface)
    images.update(asset_loader.prepare_images(effect_assets, variant))
    if level == 12:
        for path, (surface, _) in images.items():
            if path.endswith('leviathan.png'):
                _body_columns(surface)
                break
    return panorama, images


def _load_browser_level_art(level, size, variant, effect_assets):
    from .background import load_panorama

    yield load_panorama(level, size, variant)
    if level == 12:
        from .bosses.whale_scene import background, jaw_layers
        from .bosses.whale_motion import _body_columns

        for phase in ('inhaling', 'inside'):
            background(phase, size, variant)
            yield
        jaw_layers(size, size, variant)
        yield
        leviathan = asset_loader.image_asset('ui/leviathan.png')
        if leviathan is not None:
            _body_columns(leviathan)
        yield
    for filename in effect_assets:
        asset_loader.image_asset(filename)
        yield


class _CampaignPreload:
    def __init__(self, submit):
        self.submit = submit
        self.key = None
        self.task = None
        self.panorama = None
        self.remaining = None
        self.bands = None
        self.title_images = iter(())
        self.busy_frames = 0

    def advance(self, level, size, *, browser_ready, logical_background=True, busy_band_interval=0):
        from .bosses.abyss import BOSS_EFFECT_IMAGES
        from .background import is_web_panorama_reduction, make_background, prepare_web_panorama
        from .game import level_title_assets

        key = (level, size, asset_loader.image_variant())
        if self.key != key:
            if self.task is not None and not self.task.done():
                return None
            keep_bands = is_web_panorama_reduction(self.key, key)
            self.key = key
            self.panorama = None
            boss_key = config.BOSS_DEFS[config.LEVEL_CONFIGS[level - 1]['boss_idx']]['key']
            title_assets = level_title_assets(level)
            effects = tuple(dict.fromkeys((*_boss_entry_images(level, browser=self.submit is None),
                                           *BOSS_EFFECT_IMAGES.get(boss_key, ()))))
            if self.submit is not None:
                self.task = self.submit(_load_desktop_level_art, *key, title_assets, effects)
            else:
                if not keep_bands:
                    self.bands = prepare_web_panorama(*key)
                    self.title_images = iter(title_assets)
                    self.busy_frames = 0
                self.remaining = _load_browser_level_art(*key, effects)
        if self.task is not None and self.task.done():
            self.panorama, images = self.task.result()
            asset_loader.remember_prepared_images(images)
            self.task = None
            if self.panorama is not None and logical_background and level != 12:
                make_background(level, art_size=size, scrolling=True)
        if browser_ready or busy_band_interval:
            if self.bands is not None:
                self.busy_frames += 1
                if browser_ready or self.busy_frames >= busy_band_interval:
                    self.busy_frames = 0
                    if next(self.bands, True) is True:
                        self.bands = None
                    return self.panorama
            if filename := next(self.title_images, None):
                # These previews fit between band loads. Larger assets wait for spare frame time.
                image = asset_loader.image_asset(asset_loader.level_title_preview_path(filename))
                if image is not None:
                    trim_transparent(image)
                return self.panorama
        if browser_ready and self.remaining is not None:
            try:
                panorama = next(self.remaining)
            except StopIteration:
                self.remaining = None
            else:
                if panorama is not None:
                    self.panorama = panorama
        return self.panorama


def _desktop_skill_art():
    from .animation import player_combat_sheets

    animations = list(player_combat_sheets(None))
    for key in config.CHARACTER_DEFS:
        animations.extend(player_combat_sheets(key))
        animations.extend((f'player_{key}_run', f'player_{key}_back'))
    return ([f'players/player_{key}.png' for key in config.CHARACTER_DEFS]
            + [asset_loader.sprite_sheet_path(name) for name in animations])


def _enemy_images(view):
    assets = []
    for enemy in view.level_enemy_defs:
        assets.append(enemy.get("sprite_asset") or f"enemies/enemy_{enemy['key']}.png")
        key = enemy['key']
        if key in config.ENEMY_ACTION_KEYS:
            assets.append(f'animations/enemies/enemy_{key}_action.png')
        if key == 'ancient_nautilus':
            assets.append('effects/ocean/ancient_nautilus_tucked.png')
    return assets


def _boss_entry_images(level, *, browser=False):
    from .game import level_title_assets

    boss = config.BOSS_DEFS[config.LEVEL_CONFIGS[level - 1]['boss_idx']]['key']
    base = level_title_assets(level)[-1]
    if boss == 'boss_niu':
        return (
            base,
            'bosses/niu/boss_niu_swim.png',
            'bosses/niu/boss_niu_actions.png',
            'bosses/niu/boss_niu_axe_sequence.png',
            'bosses/niu/effects/boss_niu_shield.png',
            'bosses/niu/effects/boss_niu_slam_axe.png',
        )
    if boss == 'boss_zongzong':
        return base, asset_loader.sprite_sheet_path('boss_zongzong_expressions')
    if boss == 'boss_mecha_lizard':
        return base, asset_loader.sprite_sheet_path('boss_mecha_lizard')
    if boss == 'boss_orochi':
        from .bosses.orochi import OrochiBoss

        return (base, *OrochiBoss.ENTRY_ART)
    if boss == 'boss_shieldfish':
        from .bosses.trench import ShieldfishBoss

        atlas = ShieldfishBoss.POSES
        if browser:
            directory = atlas.removesuffix('.png')
            return (base, *(f'{directory}/{index}.png' for index in range(6)))
        return base, atlas
    return (base,)


class _BrowserBossEntryPreload:
    def __init__(self):
        self.key = None
        self.steps = iter(())

    @staticmethod
    def _steps(level, size):
        if level == 11:
            from .background import trench_boss_art

            trench_boss_art(size)
            yield
        for filename in _boss_entry_images(level, browser=True):
            asset_loader.image_asset(filename)
            yield

    def advance(self, level, size):
        key = level, size, asset_loader.image_variant()
        if key != self.key:
            self.key = key
            self.steps = self._steps(level, size)
        return next(self.steps, True) is not True


def _prepare_battle_entry_art(game, view_size):
    from .animation import frame

    arena = game.boss_arena_rect(pygame.Rect((0, 0), view_size))
    yield from game.mobile_controls.prepare_button_art(game, arena.w / config.SCREEN_WIDTH)
    if game.desktop_controls:
        yield from _prepare_desktop_battle_ui(game, arena)
    if game.web:
        game.player._prepare_breath_base()
        yield
        name = game.player._sprite_name() + '_run'
        for index in range(4):
            frame(name, index)
            yield
        for filename in _enemy_images(game):
            asset_loader.image_asset(filename)
            yield


def _prepare_desktop_battle_ui(game, arena):
    from .game import DESKTOP_HUD_KEYS, RAGE_KEY

    # Use the actual HUD drawing path to warm glyphs at the projected size.
    target = RenderSurface(pygame.Surface((1, 1), pygame.SRCALPHA), config.SCR.get_size(),
                           arena.size, (0, 0), desktop_ui=True)
    buttons = game.mobile_controls._buttons(game, safe_top=0)
    keys = (*DESKTOP_HUD_KEYS, RAGE_KEY, *(game.desktop_button_key(action) for action, *_ in buttons))
    for key in keys:
        game._draw_keycap(key, (0, 0), target=target)
        yield

    for draw in (game._draw_hud, lambda: game.mobile_controls.draw(target, game)):
        screen, insets = config.SCR, config.WEB_SAFE_INSETS
        config.SCR = target
        config.WEB_SAFE_INSETS = insets[0], 0, insets[2], insets[3]
        try:
            draw()
        finally:
            config.SCR, config.WEB_SAFE_INSETS = screen, insets
        yield


def _new_combat_art(view, prepared):
    keys = ({enemy.edef['key'] for enemy in view.enemies} & config.ENEMY_ACTION_KEYS) - prepared
    prepared.update(keys)
    images = [f'animations/enemies/enemy_{key}_action.png' for key in sorted(keys)]
    level = view.infinite_background_level if view.infinite_mode else view.current_level
    pool_key = ('pool', level)
    if view.difficulty and pool_key not in prepared:
        prepared.add(pool_key)
        images.extend(_enemy_images(view))
        images.extend(_boss_entry_images(level))
    if level == 11 and 'boss_shieldfish' not in prepared:
        from .background import trench_boss_image

        prepared.add('boss_shieldfish')
        images.extend(asset_loader.sprite_sheet_path(f'enemy_{key}') for key in config.TRENCH_ENEMY_KEYS)
        images.append('bosses/shieldfish/effects/trench_roll.png')
        images.append(trench_boss_image(config.VIEW_SIZE))
    side_game = getattr(view, 'side_game', None)
    side_active = getattr(side_game, 'active', None) if side_game is not None else None
    if side_active is not None and hasattr(side_active, 'stage'):
        rg_key = ('run_gun', side_active.stage)
        if rg_key not in prepared:
            from .modes.run_gun.art import stage_preload_assets
            prepared.add(rg_key)
            images.extend(stage_preload_assets(side_active.stage))
    return images


@lru_cache(maxsize=1)
def _shaded_level_background(background):
    image = background.copy()
    shade = pygame.Surface(image.get_size(), pygame.SRCALPHA)
    shade.fill((2, 16, 25, 100))
    image.blit(shade, (0, 0), special_flags=pygame.BLEND_ALPHA_SDL2)
    return image


def _draw_scaled(window, scaled):
    if config.VIEW_SIZE != window.get_size():
        window.fill(config.OCEAN_DEEP)
    if config.SCR.get_size() == config.VIEW_SIZE:
        window.blit(config.SCR, config.VIEW_OFFSET)
    else:
        if scaled is None or scaled.get_size() != config.VIEW_SIZE:
            scaled = pygame.Surface(config.VIEW_SIZE).convert(config.SCR)
        pygame.transform.smoothscale(config.SCR, config.VIEW_SIZE, scaled)
        window.blit(scaled, config.VIEW_OFFSET)
    return scaled


def _desktop_render_size(view, quality):
    long, short = (3840, 2160) if quality == 4 else (2560, 1440)
    limit = (long, short) if view[0] >= view[1] else (short, long)
    scale = min(1, limit[0] / view[0], limit[1] / view[1])
    return tuple(max(1, round(length * scale)) for length in view)


def _sdl_browser_size(viewport, density):
    size = tuple(max(1, round(value * density)) for value in viewport)
    long_pixels = max(size)
    if size[0] * size[1] % 8 and long_pixels >= 8:
        # The bundled SDL canvas backend writes alpha eight pixels at a time
        # only when the complete frame fits that loop.
        density = (long_pixels - long_pixels % 8) / max(viewport)
        size = tuple(max(1, round(value * density)) for value in viewport)
    return size


def _browser_size(viewport, quality):
    short, long = sorted(viewport)
    if short <= 0:
        return viewport
    standard = min(STANDARD_MAX_VIEW[1] / short, STANDARD_MAX_VIEW[0] / long,
                   STANDARD_BROWSER_RENDER_DENSITY)
    hd = min(HD_MAX_VIEW[1] / short, HD_MAX_VIEW[0] / long)
    # Keep the default pixel budget stable; higher resolution is opt-in via HD.
    default_hd = min(1080 / short, HD_MAX_VIEW[0] / long)
    density = {1.5: standard, 1.75: (standard + default_hd) / 2, 2: hd}[quality]
    return _sdl_browser_size(viewport, density)


def _browser_home_size(viewport, device_density):
    short, long = sorted(viewport)
    return _sdl_browser_size(viewport, min(device_density, 3840 / long, 2160 / short))


def _browser_viewport(window):
    return (int(getattr(window, 'ttgamesViewportWidth', None) or window.innerWidth),
            int(getattr(window, 'ttgamesViewportHeight', None) or window.innerHeight))


def _browser_surfaces(viewport, quality, set_scene_size, display=None, *, home_size=None):
    if home_size is not None:
        render_size = output_size = home_size
    else:
        render_size = _browser_size(viewport, quality)
        output_size = _browser_size(viewport, 2) if set_scene_size else render_size
    if display is None or display.get_size() != output_size:
        display = pygame.display.set_mode(output_size, pygame.RESIZABLE)
    if set_scene_size:
        set_scene_size(*render_size, *output_size)
    # The visible part of the SDL canvas spans the scene's pixels for input as well.
    config.update_mobile_view(render_size, viewport)
    frame = display if render_size == display.get_size() else display.subsurface(((0, 0), render_size))
    return display, frame


async def main(transport=None, *, open_desktop_presenter=None, submit_preload=None, start_fullscreen=False):
    pygame.init()
    try:
        pygame.mixer.init(frequency=22050, size=-16, channels=1)
    except Exception:
        pass
    browser_window = getattr(platform, 'window', None)
    asset_loader.select_pc_image_pack(False)
    viewport = None
    presenter = None
    home_size = None
    hide_startup = browser_window is None and pygame.display.get_driver() == 'windows'
    if browser_window is not None:
        try:
            saved_fx = getattr(browser_window, 'localStorage', None)
            if saved_fx is not None:
                config.reduced_effects = saved_fx.getItem('ttgames-reduced-effects') == '1'
                saved_style = saved_fx.getItem('ttgames-visual-style')
                if saved_style in config.VISUAL_STYLES:
                    config.set_visual_style(saved_style)
        except Exception:
            pass
        quality = getattr(browser_window, 'ttgamesRenderDensity', 1.75)
        scene_quality = quality
        set_scene_size = getattr(browser_window, 'ttgamesSetSceneSize', None)
        asset_loader.web_hd_assets = quality != 1.5
        viewport = tuple(max(1, value) for value in _browser_viewport(browser_window))
        display, window = _browser_surfaces(viewport, quality, set_scene_size)
        show_resolutions = getattr(browser_window, 'ttgamesShowResolutions', None)
        if show_resolutions:
            show_resolutions(*(value for q in BROWSER_QUALITIES for value in _browser_size(viewport, q)))
    else:
        asset_loader.web_hd_assets = False
        quality = 2
        icon_name = 'app-macos.png' if platform.system() == 'Darwin' else 'app.png'
        icon_path = Path(asset_loader.ASSET_DIR).parent / 'icons' / icon_name
        icon = pygame.image.load(str(icon_path))
        pygame.display.set_icon(pygame.transform.smoothscale(icon, (128, 128)))
        flags = pygame.RESIZABLE | (pygame.HIDDEN if hide_startup else 0)
        if open_desktop_presenter is not None:
            presenter = open_desktop_presenter(flags)
        display = window = (pygame.display.get_surface() if presenter is not None else
                            pygame.display.set_mode((960, 720), flags))
    pygame.display.set_caption('海洋生物入侵 - Ocean Invaders')
    native_window = None
    fullscreen = False
    if browser_window is None:
        from pygame._sdl2 import Window
        # Let the window manager fit the frame to the usable desktop area.
        native_window = presenter.window if presenter is not None else Window.from_display_module()
        native_window.title = '海洋生物入侵 - Ocean Invaders · F11 全屏/窗口'
        if hide_startup:
            # On Windows, maximizing a hidden SDL window can show it before it has pixels.
            native_window.opacity = 0
            native_window.show()
        native_window.maximize()
        if start_fullscreen:
            if pygame.display.get_driver() == 'cocoa':
                pygame.display.toggle_fullscreen()
            else:
                native_window.set_fullscreen(desktop=True)
            fullscreen = True
        pygame.event.pump()
        pygame.key.stop_text_input()
        _disable_windows_ime()
        display = window = pygame.display.get_surface()
        pixels = native_window.size if presenter is not None else window.get_size()
        config.update_mobile_view(pixels, pixels)
        native_view = config.VIEW_SIZE

    from .game import BACKGROUND_SCROLL_TICKS, Game, GameState
    from .menu_dialogs import draw_exit_confirmation
    from .bosses import whale_scene
    from .animation import clear_sprite_cache, frame as animation_frame, player_combat_sheets
    from .asset_loader import image_asset
    from .background import (background_art, clear_background_cache, draw_scrolling_background_art,
                             make_background, restore_scrolling_background_art,
                             set_web_panorama_reduction, trench_boss_art)
    from .bosses.skills import SKILL_IMAGES
    from .ocean_skills import OCEAN_EFFECT_IMAGES
    from .sounds import _SOUND_BUILDERS, advance_music, make_sound, music_pending, start_music

    start_music()
    mobile_web = browser_window is not None and bool(browser_window.matchMedia('(pointer: coarse)').matches)
    game = Game(desktop_controls=browser_window is None, scroll_campaign_backgrounds=True,
                web=browser_window is not None, mobile_web=mobile_web, campaign_ending=True)
    game.fit_battlefield()
    lan = None
    web_transport = getattr(browser_window, 'ttgamesLAN', None)
    if transport is not None or web_transport is not None:
        from online.client.integrated import BrowserTransport, LAN
        lan = LAN(transport if transport is not None else BrowserTransport(web_transport))
        game.on_return_home = lan.home
        game.arcade_lan = lan
    player_skill_images = tuple(f'effects/skills/{name}.png' for name in (
        'emp-burst-ring', 'emp-link', 'lightning-chain', 'radiation-hit',
        'magnetic-vortex', 'purge-wave', 'radiation-beam',
        'fireball', 'fire-rocket', 'fire-wall', 'fire-impact', 'fire-armor-frames', 'fire-armor-ring',
        'fire-aegis-aura', 'fire-aegis-node',
        'ice-orb', 'ice-link', 'ice-wall', 'frozen-shell', 'snowflake', 'thaw-shards',
        'defeat-splash', 'sniper-plasma',
    ))
    effect_images = (*SKILL_IMAGES, *OCEAN_EFFECT_IMAGES)
    for filename in effect_images:
        image_asset(filename)
    for filename in player_skill_images:
        image_asset(filename, shared_art=True)
    for sound in ('kill', *_SOUND_BUILDERS):
        make_sound(sound)
    if browser_window is None:
        advance_music(budget=0.5)
    campaign_preload = _CampaignPreload(submit_preload)
    if lan is not None and submit_preload is not None:
        lan.desktop_level_art = campaign_preload
    combat_preload = None
    combat_variant = None
    prepared_combat_art = set()
    browser_boss_art = _BrowserBossEntryPreload()
    browser_rg_key = None
    browser_rg_assets = iter(())
    entry_art_key = None
    entry_art_steps = iter(())
    loadout_key = None
    loadout_sheets = iter(())
    running = True
    draw_ui = getattr(browser_window, 'ttgamesDrawUI', None)
    record_frame = getattr(browser_window, 'ttgamesRecordFrame', None)
    safe_area = None
    touch_active = getattr(browser_window, 'ttgamesTouchActive', None)
    previous_ui = None
    fps_started = None
    fps_frames = 0
    displayed_fps = None
    show_timings = browser_window is not None and 'perf=1' in str(browser_window.location.search)[1:].split('&')
    update_seconds = draw_seconds = compose_seconds = submit_seconds = 0.0
    timing_label = ''
    scaled = None
    foreground = None
    rendered = None
    previous_background = None
    previous_scroll_key = None
    resize_events = (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED)
    step = 1 / FPS
    update_tolerance = FRAME_TIMING_TOLERANCE if browser_window is not None else 0.0
    campaign_seconds = 0.0
    accumulator = 0.0
    slow_frames = 0
    reduce_default = False
    previous_frame = perf_counter()
    next_frame_at = None
    was_hidden = False
    advancing_states = (GameState.PLAYING, GameState.BOSS_FIGHT,
                        GameState.LEVEL_TRANSITION, GameState.VICTORY)
    cutscene_states = (GameState.OPENING, GameState.ENDING)
    live_run_states = (GameState.PLAYING, GameState.BOSS_FIGHT, GameState.LEVEL_TRANSITION,
                       GameState.PAUSED, GameState.SHOP, GameState.OPENING, GameState.INFINITE_CONTINUE,
                       GameState.PAID_REVIVE, GameState.INFINITE_COUNTDOWN, GameState.INFINITE_REVIVING)

    def present_frame(*, layers_drawn=False, combat=False):
        nonlocal hide_startup, slow_frames, reduce_default
        if presenter is not None:
            presenter.present(window, pygame.Rect(config.VIEW_OFFSET, config.VIEW_SIZE),
                              pygame.Rect(config.VIEW_OFFSET, native_view), layers_drawn=layers_drawn)
        elif browser_window is None and window is not display:
            source = window.subsurface((config.VIEW_OFFSET, config.VIEW_SIZE))
            output = display.subsurface((config.VIEW_OFFSET, native_view))
            pygame.transform.smoothscale(source, native_view, output)
        elif window is not display:
            # Browser filtering can sample one texel beyond the visible scene.
            width, height = window.get_size()
            display.blit(display, (width, 0), (width - 1, 0, 1, height))
            display.blit(display, (0, height), (0, height - 1, width + 1, 1))
        if presenter is None:
            pygame.display.flip()
        if mobile_web and quality == 1.75 and not reduce_default:
            if combat and not hidden and not resized:
                # Measure game work, excluding browser scheduling or a hidden tab.
                # One slow decode should not change the selected resolution.
                if perf_counter() - frame_time > 1.5 * step:
                    slow_frames += 1
                    reduce_default = slow_frames >= 24
                else:
                    slow_frames = max(0, slow_frames - 1)
            else:
                slow_frames = 0
        if hide_startup:
            native_window.opacity = 1
            hide_startup = False

    def advance_frame_music(frame_started, *, urgent=False):
        # Synthesize music in the time left before the next frame.
        # Outside combat, give pending silence enough budget so menu music starts promptly.
        remaining = step - (perf_counter() - frame_started) - 0.001
        if remaining <= 0 and not urgent and not music_pending():
            return
        if urgent and music_pending():
            budget = max(0.012, min(0.020, remaining))
        else:
            budget = max(0.00025, min(0.004, remaining))
        advance_music(budget)

    def limit_frame_rate(frame_started):
        nonlocal next_frame_at
        if presenter is not None:
            now = perf_counter()
            if next_frame_at is None or now - next_frame_at > 2 * step:
                next_frame_at = frame_started + step
            else:
                next_frame_at += step
            remaining = next_frame_at - now
            if remaining > 0.002:
                sleep(remaining - 0.0015)
            prev = perf_counter()
            while prev < next_frame_at:
                cur = perf_counter()
                if cur <= prev:
                    break
                prev = cur
            game.clock.tick(0)
        else:
            game.clock.tick(0 if browser_window is not None else FPS)

    while running:
        # Pygbag already resumes this coroutine once per requestAnimationFrame.
        frame_time = perf_counter()
        elapsed = min(frame_time - previous_frame, 4 * step)
        previous_frame = frame_time
        hidden = bool(browser_window.document.hidden) if browser_window is not None else False
        if was_hidden:
            elapsed = 0
        was_hidden = hidden
        previous_area = (config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT, config.GAME_AREA_BOTTOM)
        resized = False
        events = pygame.event.get()
        if native_window is not None:
            if presenter is not None and any(event.type == pygame.RENDER_DEVICE_RESET for event in events):
                presenter.reset_textures()
            for event in events:
                if event.type == pygame.WINDOWFOCUSGAINED:
                    _disable_windows_ime()
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11 and not getattr(event, 'repeat', False):
                    if pygame.display.get_driver() == 'cocoa':
                        pygame.display.toggle_fullscreen()
                    elif fullscreen:
                        native_window.set_windowed()
                    else:
                        native_window.set_fullscreen(desktop=True)
                    fullscreen = not fullscreen
                    pygame.event.pump()
                    _disable_windows_ime()
                    resized = True
            events = [event for event in events if not (event.type == pygame.KEYDOWN and event.key == pygame.K_F11)]
        if browser_window is not None:
            layout_changed = hd_changed = False
            new_quality = getattr(browser_window, 'ttgamesRenderDensity', 1.75)
            if new_quality != quality:
                reduce_default = False
                slow_frames = 0
            new_scene_quality = 1.5 if reduce_default else new_quality
            new_viewport = _browser_viewport(browser_window)
            new_home_size = None
            if lan is not None and lan.page == 'home' and min(new_viewport) > 0:
                density = float(getattr(browser_window, 'devicePixelRatio', 1) or 1)
                new_home_size = _browser_home_size(new_viewport, density)
            render_changed = new_scene_quality != scene_quality
            if min(new_viewport) > 0 and (new_viewport != viewport or new_quality != quality
                                          or new_home_size != home_size or render_changed):
                resized = new_viewport != viewport or new_quality != quality or new_home_size != home_size
                quality = new_quality
                scene_quality = new_scene_quality
                home_size = new_home_size
                hd_assets = quality != 1.5
                hd_changed = hd_assets != asset_loader.web_hd_assets
                if hd_changed:
                    asset_loader.web_hd_assets = hd_assets
                    clear_background_cache()
                layout_changed = new_viewport != viewport
                viewport = new_viewport
                previous_size = config.VIEW_SIZE if reduce_default and render_changed and not resized else None
                display, window = _browser_surfaces(viewport, scene_quality, set_scene_size, display, home_size=home_size)
                set_web_panorama_reduction(previous_size, config.VIEW_SIZE)
                if show_resolutions and (layout_changed or render_changed or resized):
                    qualities = (1.5, 1.5 if reduce_default else 1.75, 2)
                    show_resolutions(*(value for q in qualities for value in _browser_size(viewport, q)))
            new_safe_area = getattr(browser_window, 'ttgamesSafeArea', None) or '0,0,0,0'
            if resized or render_changed or new_safe_area != safe_area:
                safe_area = new_safe_area
                left, top, right, bottom = map(int, str(safe_area).split(','))
                x_scale = config.SCREEN_WIDTH / viewport[0]
                y_scale = config.SCREEN_HEIGHT / viewport[1]
                safe_insets = (math.ceil(left * x_scale), math.ceil(top * y_scale),
                               math.ceil(right * x_scale), math.ceil(bottom * y_scale))
                layout_changed |= safe_insets != config.WEB_SAFE_INSETS
                config.WEB_SAFE_INSETS = safe_insets
                game.fit_battlefield()
            if layout_changed:
                game.resize_view(previous_area)
                resized = True
            elif hd_changed:
                game.bg = game._load_bg()
        elif resized or any(event.type in resize_events for event in events):
            display = pygame.display.get_surface()
            pixels = native_window.size if presenter is not None else display.get_size()
            config.update_mobile_view(pixels, pixels)
            game.fit_battlefield()
            native_view = config.VIEW_SIZE
            resized = True
        if native_window is not None:
            quality_changed = quality != game.desktop_quality
            quality = game.desktop_quality
            # Keep window input in display pixels while drawing into the selected pixel budget.
            home = lan is not None and lan.page == 'home'
            config.VIEW_SIZE = _desktop_render_size(native_view, 4 if home else quality)
            if quality_changed:
                asset_loader.select_pc_image_pack(quality == 4)
                clear_sprite_cache()
                clear_background_cache()
                game.title_image = image_asset('ui/title.png')
            if resized:
                game.resize_view(previous_area)
            elif quality_changed:
                game.bg = game._load_bg()
            if quality_changed:
                resized = True
            if presenter is None and config.VIEW_SIZE == native_view:
                window = display
            else:
                width, height = config.VIEW_SIZE
                frame_size = width, height + config.VIEW_OFFSET[1]
                if window is display or window.get_size() != frame_size:
                    window = pygame.Surface(frame_size).convert(display)
        if submit_preload is not None and not hidden:
            variant = asset_loader.image_variant()
            if combat_preload is not None and combat_preload.done():
                images = combat_preload.result()
                if combat_variant == variant:
                    asset_loader.remember_prepared_images(images)
                combat_preload = None
            if combat_preload is None:
                if combat_variant != variant:
                    combat_variant = variant
                    prepared_combat_art.clear()
                    images = _desktop_skill_art()
                    if asset_loader.pc_4k_assets:
                        images.extend((*effect_images, 'ui/gift_box.png', 'effects/lightning_reactor.png'))
                else:
                    images = []
                view = lan.presentation.view if lan and lan.page == 'room' and lan.presentation else game
                images.extend(_new_combat_art(view, prepared_combat_art))
                if images:
                    combat_preload = submit_preload(asset_loader.prepare_images, images, variant)
                elif (view.boss is None and view.difficulty is not None
                      and (view.infinite_background_level if view.infinite_mode else view.current_level) == 11):
                    trench_boss_art(config.VIEW_SIZE)
        side_game = getattr(game, 'side_game', None)
        if native_window is not None and any(event.type == pygame.QUIT for event in events):
            exit_message = getattr(lan, 'application_exit_message', '')
            active_run = game.difficulty is not None and game.state in live_run_states
            side_run = side_game is not None and getattr(side_game.active, 'state', '') in ('playing', 'paused')
            if game.confirming_application_exit:
                events = [event for event in events if event.type != pygame.QUIT]
            elif exit_message or active_run or side_run:
                game.request_application_exit(exit_message or '关闭游戏会丢失本局进度。')
                events = ()
        if resized:
            game.check_exit_hold(interrupted=True)
        if lan is not None and lan.page != 'single':
            if browser_window is not None:
                lan.browser_viewport = viewport if draw_ui else None
                lan.render_density = quality
            running = lan.frame(game, events, window, hidden, touch_active, resized=resized)
            if not running:
                break
            if not lan.drawn_to_window:
                scaled = _draw_scaled(window, scaled)
            previous_background = previous_scroll_key = None
            present_frame(combat=lan.ui_state[0] and not lan.ui_state[1])
            if browser_window is not None:
                lan.record_rendered_frame(perf_counter(), reset=hidden or resized)
            if draw_ui:
                quality_box = (0, 0, 0, 0)
                fullscreen_box = (0, 0, 0)
                if lan.ui_state[1]:
                    quality_box = tuple(game._web_pause_quality_rect())
                elif (lan.ui_state[0] and getattr(lan, 'side_view', None) is not None
                      and lan.state.get('world', {}).get('kind') == 'run_gun'):
                    fullscreen_rect = web_toolbar(config.SCR, touch=lan.side_view.actor.touch)[1]
                    fullscreen_box = fullscreen_rect.x, fullscreen_rect.y, fullscreen_rect.w
                lan_ui = (lan.ui_labels, config.SCREEN_WIDTH, config.SCREEN_HEIGHT,
                          *lan.ui_state, '', lan.page == 'home' and game.exit_prompt is None,
                          *quality_box, *fullscreen_box, lan.evacuation_ui)
                if previous_ui != lan_ui:
                    draw_ui(json.dumps(lan.ui_labels, separators=(",", ":")), *lan_ui[1:])
                    previous_ui = lan_ui
            if record_frame:
                record_frame('lan' if lan.ui_state[0] else 'idle', resized)
            if not hidden:
                advance_frame_music(frame_time, urgent=not (lan.ui_state[0] and not lan.ui_state[1]))
            limit_frame_rate(frame_time)
            await asyncio.sleep(0)
            continue
        if side_game is not None:
            if any(event.type == pygame.QUIT for event in events):
                break
            if not side_game.frame(events, elapsed, hidden or resized, game.font_small,
                                   window.subsurface((config.VIEW_OFFSET, config.VIEW_SIZE)), touch_active=touch_active):
                if game.application_exiting:
                    break
                game.side_game = None
                accumulator = 0.0
                game.mobile_controls.reset()
                if lan is not None and lan.page == 'single':
                    lan.home()
            if draw_ui:
                side_state = getattr(side_game.active, 'state', 'select')
                in_battle = game.exit_prompt is None and side_state == 'playing'
                paused = game.exit_prompt is None and side_state == 'paused'
                quality_box = (0, 0, 0, 0)
                fullscreen_box = (0, 0, 0)
                if paused:
                    quality_box = tuple(game._web_pause_quality_rect())
                elif in_battle:
                    fullscreen_rect = web_toolbar(config.SCR, touch=side_game.active.touch)[1]
                    fullscreen_box = fullscreen_rect.x, fullscreen_rect.y, fullscreen_rect.w
                arcade_ui = ([], config.SCREEN_WIDTH, config.SCREEN_HEIGHT, in_battle, paused, '', False,
                             *quality_box, *fullscreen_box, True)
                if previous_ui != arcade_ui:
                    draw_ui("[]",*arcade_ui[1:])
                    previous_ui=arcade_ui
            if not side_game.direct:
                scaled = _draw_scaled(window, scaled)
            playing = game.exit_prompt is None and getattr(side_game.active, 'state', '') == 'playing'
            if browser_window is not None and not hidden and perf_counter() - frame_time < 0.010:
                rg_active = getattr(side_game, 'active', None)
                if rg_active is not None and hasattr(rg_active, 'stage'):
                    rg_key = (rg_active.stage, asset_loader.image_variant())
                    if rg_key != browser_rg_key:
                        from .modes.run_gun.art import stage_preload_assets
                        browser_rg_key = rg_key
                        browser_rg_assets = iter(stage_preload_assets(rg_active.stage))
                    if rg_asset := next(browser_rg_assets, None):
                        image_asset(rg_asset)
            present_frame(combat=playing)
            if record_frame:
                record_frame('single' if playing else 'idle', resized)
            if not hidden:
                advance_frame_music(frame_time, urgent=not playing)
            limit_frame_rate(frame_time)
            await asyncio.sleep(0)
            continue
        was_advancing = game.state in advancing_states
        running = game.handle_events(events, touch_active=touch_active, interrupted=hidden or resized)
        if not running:
            break
        if touch_active is not None:
            game.mobile_controls.release_inactive_touches(touch_active)
        prepared_entry_art = False
        web_intro_active = game.web_level_intro_active()
        intro_has_time = ((web_intro_active or game.campaign_boss_intro_active())
                          and game.level_title_until - game._level_title_ticks() < 2000)
        if browser_window is not None and not hidden and game.state == GameState.PLAYING:
            if not web_intro_active or intro_has_time:
                level = game.infinite_background_level if game.infinite_mode else game.current_level
                prepared_entry_art = browser_boss_art.advance(level, config.VIEW_SIZE)
        if not hidden and not prepared_entry_art and intro_has_time:
            key = game.level_title_until, config.VIEW_SIZE, config.WEB_SAFE_INSETS, asset_loader.image_variant()
            if key != entry_art_key:
                entry_art_key = key
                entry_art_steps = _prepare_battle_entry_art(game, config.VIEW_SIZE)
            prepared_entry_art = next(entry_art_steps, True) is not True
        # Prepare one opening pose per frame while combat is stopped. Characters
        # purchased mid-run and a change of texture pack both invalidate the list.
        if browser_window is not None and not hidden and not prepared_entry_art and (
                game.state == GameState.SHOP or web_intro_active and not game.level_fade_alpha()):
            inventory = (quality, game.player.character, tuple(game.player.owned_characters))
            if inventory != loadout_key:
                loadout_key = inventory
                characters = dict.fromkeys((game.player.character, None, *game.player.owned_characters))
                loadout_sheets = (name for character in characters for name in player_combat_sheets(character))
            if name := next(loadout_sheets, None):
                animation_frame(name, 0)
        if game.exit_prompt is not None:
            accumulator = 0.0
        elif game.state in cutscene_states:
            accumulator = 0.0
            game.update()
        elif web_intro_active:
            if config.campaign_time_ms is None and game.difficulty is not None:
                campaign_seconds = pygame.time.get_ticks() / 1000
                config.campaign_time_ms = round(campaign_seconds * 1000)
            accumulator = 0.0
        elif game.difficulty is None:
            config.campaign_time_ms = None
            accumulator = 0.0
            game.update()
        else:
            if config.campaign_time_ms is None:
                campaign_seconds = pygame.time.get_ticks() / 1000
                config.campaign_time_ms = round(campaign_seconds * 1000)
            if not hidden and not resized and was_advancing and game.state in advancing_states:
                accumulator += elapsed
                while (accumulator + update_tolerance >= step and game.state in advancing_states
                       and not game.web_level_intro_active()):
                    accumulator -= step
                    campaign_seconds += step
                    config.campaign_time_ms = round(campaign_seconds * 1000)
                    game.update()
            else:
                accumulator = 0.0
                if not hidden and game.state in (GameState.INFINITE_CONTINUE, GameState.INFINITE_COUNTDOWN,
                                                  GameState.INFINITE_REVIVING, GameState.PAID_REVIVE):
                    game.update()
        if game.state == GameState.MENU and game.exit_prompt is None:
            if lan is not None:
                game.on_return_home()
                continue
            start_music()
        if game.state in cutscene_states:
            if game.state == GameState.OPENING:
                game.draw_opening(window)
            else:
                game.draw_ending(window)
            if game.state in cutscene_states:
                if game.exit_prompt is not None:
                    scene = config.SCR
                    config.SCR = RenderSurface(window, scene.get_size(), config.VIEW_SIZE, config.VIEW_OFFSET,
                                               desktop_ui=browser_window is None)
                    try:
                        draw_exit_confirmation(game)
                    finally:
                        config.SCR = scene
                previous_background = previous_scroll_key = None
                present_frame()
                cutscene = 'opening' if game.state == GameState.OPENING else 'ending'
                cutscene_ui = ([], config.SCREEN_WIDTH, config.SCREEN_HEIGHT, False, False, cutscene)
                if draw_ui and cutscene_ui != previous_ui:
                    draw_ui('[]', *cutscene_ui[1:])
                    previous_ui = cutscene_ui
                if game.state == GameState.OPENING:
                    advance_frame_music(frame_time, urgent=True)
                limit_frame_rate(frame_time)
                await asyncio.sleep(0)
                continue
        if show_timings:
            draw_started = perf_counter()
        labels = [] if draw_ui else None
        level = game.infinite_background_level if game.infinite_mode else game.current_level
        scene = config.SCR
        layers_drawn = False
        try:
            if foreground is None or foreground.get_size() != window.get_size():
                foreground = pygame.Surface(window.get_size(), pygame.SRCALPHA)
                rendered = None
            if rendered is None or resized:
                rendered = RenderSurface(foreground, scene.get_size(), config.VIEW_SIZE,
                                         config.VIEW_OFFSET, track_damage=True, desktop_ui=browser_window is None)
                previous_background = previous_scroll_key = None
            config.SCR = rendered
            background = game.scrolling_background(config.VIEW_SIZE)
            if background is None:
                background = background_art(level, config.VIEW_SIZE)
            defer_fade = game.exit_prompt is None
            fade = game.level_fade_alpha() if defer_fade else 0
            intro_shade = (100 if presenter is not None and background is not None
                           and (game.campaign_boss_intro_active() or game.web_level_intro_active()) else 0)
            web_intro = (browser_window is not None and background is not None
                         and game.web_level_intro_active())
            if web_intro:
                background = _shaded_level_background(background)
            whale_on_background = (browser_window is not None and background is not None and game.finale_whale
                                   and game.finale_whale.phase in ('outside', 'inhaling') and not web_intro)
            game.draw(labels, draw_whale_motion=not whale_on_background, draw_background=background is None, draw_level_fade=not defer_fade,
                      draw_intro_scrim=not (intro_shade or web_intro), blank_foreground=background is not None)
            if show_timings:
                compose_started = perf_counter()
            scroll_phase = 0
            if (background is not None and level != 12 and game._scrolls_background()
                    and not web_intro and background.get_abs_parent() is not background):
                travel = background.get_abs_parent().get_height() - background.get_height()
                progress = min(1, game.background_scroll_ticks / BACKGROUND_SCROLL_TICKS)
                scroll_phase = round(4 * travel * (1 - progress)) - 4 * background.get_abs_offset()[1]
            if presenter is not None:
                layers_drawn = presenter.draw_layers(background, rendered,
                                                     pygame.Rect(config.VIEW_OFFSET, config.VIEW_SIZE),
                                                     pygame.Rect(config.VIEW_OFFSET, native_view),
                                                     fade=fade, shade=intro_shade, scroll_phase=scroll_phase)
            if not layers_drawn:
                scroll_key = (level, config.VIEW_SIZE, background, scroll_phase) if scroll_phase else None
                if scroll_phase:
                    if (scroll_key == previous_scroll_key
                            and restore_scrolling_background_art(
                                window, config.VIEW_OFFSET, rendered._previous_areas,
                                level, config.VIEW_SIZE, progress, config.OCEAN_DEEP)):
                        pass
                    else:
                        draw_scrolling_background_art(window, config.VIEW_OFFSET, level, config.VIEW_SIZE, progress)
                elif background is not None and background is previous_background:
                    rendered.restore_background(window, background, config.OCEAN_DEEP)
                elif background is not None:
                    if config.VIEW_SIZE != window.get_size():
                        window.fill(config.OCEAN_DEEP)
                    window.blit(background, config.VIEW_OFFSET)
                    if whale_on_background:
                        arena = game.boss_arena_rect(pygame.Rect(config.VIEW_OFFSET, config.VIEW_SIZE))
                        whale_scene.draw_motion(window.subsurface(arena), game.finale_whale)
                else:
                    window.fill(config.OCEAN_DEEP)
                if intro_shade:
                    config.SCR = RenderSurface(window, scene.get_size(), config.VIEW_SIZE, config.VIEW_OFFSET)
                    game._draw_scrim(intro_shade)
                blit_flags = 0 if not window.get_masks()[3] else pygame.BLEND_ALPHA_SDL2
                rendered.composite_onto(window, blit_flags=blit_flags)
                if fade:
                    brightness = 255 - fade
                    window.fill((brightness,) * 3, pygame.Rect(config.VIEW_OFFSET, config.VIEW_SIZE),
                                special_flags=pygame.BLEND_RGB_MULT)
            previous_background = None if layers_drawn or fade or intro_shade or scroll_phase or whale_on_background else background
            previous_scroll_key = (None if layers_drawn or fade or intro_shade or not scroll_phase or whale_on_background
                                   else (level, config.VIEW_SIZE, background, scroll_phase))
        finally:
            config.SCR = scene
        if show_timings:
            submit_started = perf_counter()
        present_frame(layers_drawn=layers_drawn,
                      combat=game.state in (GameState.PLAYING, GameState.BOSS_FIGHT)
                      and game.exit_prompt is None and not game.web_level_intro_active())
        if draw_ui:
            viewport_rect = pygame.Rect(config.VIEW_OFFSET, config.VIEW_SIZE)
            arena = game.boss_arena_rect(viewport_rect)
            arena_scale = arena.w / viewport_rect.w
            pixels_per_unit = viewport_rect.w / config.SCREEN_WIDTH
            arena_offset = ((arena.x - viewport_rect.x) / pixels_per_unit,
                            (arena.y - viewport_rect.y) / pixels_per_unit)
            in_battle = (game.exit_prompt is None and game.state in (GameState.PLAYING, GameState.BOSS_FIGHT)
                         and not game.web_level_intro_active())
            if in_battle and not hidden:
                submitted_at = perf_counter()
                if fps_started is None or resized:
                    fps_started = submitted_at
                    fps_frames = 0
                    update_seconds = draw_seconds = compose_seconds = submit_seconds = 0.0
                else:
                    fps_frames += 1
                    if show_timings:
                        update_seconds += draw_started - frame_time
                        draw_seconds += compose_started - draw_started
                        compose_seconds += submit_started - compose_started
                        submit_seconds += submitted_at - submit_started
                    sample_duration = submitted_at - fps_started
                    if sample_duration >= 1:
                        displayed_fps = round(fps_frames / sample_duration)
                        if show_timings:
                            per_frame = 1000 / fps_frames
                            timing_label = (f'更新 {update_seconds * per_frame:.1f} · '
                                            f'绘制 {draw_seconds * per_frame:.1f} · '
                                            f'合成 {compose_seconds * per_frame:.1f} · '
                                            f'提交 {submit_seconds * per_frame:.1f} ms')
                            update_seconds = draw_seconds = compose_seconds = submit_seconds = 0.0
                        fps_started = submitted_at
                        fps_frames = 0
                fps_label = 'FPS --' if displayed_fps is None else f'FPS {displayed_fps}'
                diagnostics_y = game.hud_diagnostics_y
                fps_rect = game.hud_fps_rect
                if arena != viewport_rect:
                    fps_rect.y -= config.WEB_SAFE_INSETS[1]
                diagnostics = [(fps_label, 10, False, (180, 220, 232), *fps_rect, 'right')]
                if timing_label:
                    diagnostics.append((timing_label, 10, False, (180, 220, 232), 17, diagnostics_y + 14, 285, 13, 'left'))
                    sizes = f'场景 {window.get_width()}×{window.get_height()} · 输出 {display.get_width()}×{display.get_height()}'
                    diagnostics.append((sizes, 10, False, (180, 220, 232), 17, diagnostics_y + 28, 245, 13, 'left'))
                labels.extend(boss_hud.project_labels(diagnostics, arena_scale, arena_offset))
            else:
                fps_started = None
                fps_frames = 0
                displayed_fps = None
                update_seconds = draw_seconds = compose_seconds = submit_seconds = 0.0
                timing_label = ''
            paused = game.state == GameState.PAUSED and game.exit_prompt is None
            home = lan is None and game.state == GameState.MENU
            frame = (labels, config.SCREEN_WIDTH, config.SCREEN_HEIGHT, in_battle, paused, '', home)
            if paused:
                quality_rect = game._web_pause_quality_rect()
                frame += (quality_rect.x * arena_scale + arena_offset[0],
                          quality_rect.y * arena_scale + arena_offset[1],
                          quality_rect.w * arena_scale, quality_rect.h * arena_scale)
            if frame != previous_ui:
                draw_ui(json.dumps(labels, separators=(",", ":")), *frame[1:])
                previous_ui = frame
        if not hidden and game.difficulty and game.state in advancing_states:
            next_level = None
            if game.infinite_mode and game.state != GameState.VICTORY and game.bg_transition_prev is None:
                next_level = level % len(config.INFINITE_BOSS_HP) + 1
            elif not game.infinite_mode and level < len(config.LEVEL_CONFIGS):
                next_level = level + 1
            if next_level is not None and not prepared_entry_art:
                intro = game.web_level_intro_active()
                # Keep the first part of the level card free of background work.
                may_prepare = not intro or game.level_title_until - game._level_title_ticks() < 2000
                browser_ready = may_prepare and perf_counter() - frame_time < step / 2
                busy_band_interval = 0
                if may_prepare and browser_window is not None:
                    busy_band_interval = 1 if intro or game.state == GameState.LEVEL_TRANSITION else 8
                panorama = campaign_preload.advance(next_level, config.VIEW_SIZE, browser_ready=browser_ready,
                                                    logical_background=False,
                                                    busy_band_interval=busy_band_interval)
                if presenter is not None and panorama is not None:
                    presenter.prepare_background(panorama)
        advance_frame_music(frame_time, urgent=game.state not in (GameState.PLAYING, GameState.BOSS_FIGHT))
        limit_frame_rate(frame_time)
        if record_frame:
            record_frame('single' if game.state in advancing_states else 'idle', resized)
        await asyncio.sleep(0)

    if browser_window is not None and game.application_exiting:
        show_exited = getattr(browser_window, 'ttgamesShowExited', None)
        if show_exited is not None:
            if pygame.mixer.get_init():
                pygame.mixer.stop()
                pygame.mixer.music.stop()
            show_exited()

