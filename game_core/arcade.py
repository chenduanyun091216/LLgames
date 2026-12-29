"""Entry menu and presentation helpers for the side-scrolling game."""
from functools import lru_cache

import pygame

from . import config, menu_dialogs
from .menu_ui import ENTRANCE_SHORTCUTS
from .modes.run_gun import TITLE, menu as run_gun_menu


def font_at(size, bold, face=None):
    # Delegate directly to config.make_font so no stale TTF_Font pointers outlive pygame.font.quit().
    return config.make_font(size, bold, face=face)


font_at.cache_clear = config._clear_font_cache


@lru_cache(maxsize=128)
def flipped(image):
    return pygame.transform.flip(image,True,False)


class ArcadeMenu:
    def __init__(self, game, title, options):
        self.game = game
        self.title = title
        self.options = options
        self.index = 0

    def frame(self, events, target):
        game = self.game
        with run_gun_menu.menu_target(target):
            panel, rects = run_gun_menu.entry_layout(len(self.options))
            run_gun_menu.draw_entry(game, self.title, self.options, self.index, panel, rects)
        for event in events:
            if event.type == pygame.FINGERDOWN:
                pos = game.mobile_controls.event_position(event)
            elif (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and not getattr(event, 'touch', False)):
                pos = config.window_to_game(event.pos)
            else:
                pos = None
            if pos is not None:
                picked = next((index for index, rect in enumerate(rects) if rect.collidepoint(pos)), None)
                if picked is not None:
                    self.index = picked
                    self.options[picked][1]()
                    break
            elif event.type == pygame.MOUSEMOTION and not getattr(event, 'touch', False):
                game.cursor_pos = config.window_to_game(event.pos)
            elif event.type == pygame.KEYDOWN:
                action = next((action for _, action, key in self.options if key == event.key), None)
                if action is not None:
                    action()
                    break
                if event.key in (pygame.K_UP, pygame.K_w):
                    self.index = (self.index - 1) % len(rects)
                if event.key in (pygame.K_DOWN, pygame.K_s):
                    self.index = (self.index + 1) % len(rects)
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self.options[self.index][1]()
                    break


class RunGunMenu:
    def __init__(self, game):
        self.game = game
        self.lan = getattr(game, 'arcade_lan', None)
        self.closed = False
        options = [('单人出发', self.solo, ENTRANCE_SHORTCUTS['single'])]
        if self.lan is not None:
            if self.lan.can_create_rooms:
                options.append(('创建房间', self.create, ENTRANCE_SHORTCUTS['create']))
            options.append(('加入房间', self.join, ENTRANCE_SHORTCUTS['join']))
        options.append(('返回首页', self.close, pygame.K_ESCAPE))
        self.menu = self.active = ArcadeMenu(game, TITLE, options)

    def solo(self):
        from .modes.run_gun.game import RunGun

        self.active = RunGun(touch=self.game.mobile_web, controls=self.game.controls, web_controls=self.game.web)
        self.active.choose_stage()

    def create(self):
        self.lan.requested_mode = 'run_gun'
        self.lan.start_room('create')
        self.close()

    def join(self):
        self.lan.join_form(side_menu=self)
        self.close()

    def resume(self):
        self.closed = False
        self.game.side_game = self
        self.lan.page = 'single'

    def close(self):
        self.closed = True

    def _return_to_menu(self):
        self.active = self.menu

    def frame(self, events, elapsed, suspended, font, target=None, *, touch_active=None):
        self.direct = target is not None
        game = self.game
        if game.exit_prompt is not None:
            game.handle_exit_prompt(events, touch_active, interrupted=suspended)
            if game.application_exiting:
                return False
            events = ()
            suspended = True
        if self.active is self.menu:
            self.menu.frame(events, target)
        else:
            for event in events:
                if event.type == pygame.MOUSEMOTION and not getattr(event, 'touch', False):
                    game.cursor_pos = config.window_to_game(event.pos)
            if not self.active.frame(events, elapsed, suspended, font, target,
                                     menu_game=game, touch_active=touch_active):
                self._return_to_menu()
                self.menu.frame((), target)
            elif self.active.state != 'playing' and game.exit_prompt is None:
                with run_gun_menu.menu_target(target):
                    if self.active.state == 'select':
                        run_gun_menu.draw_picker(game, self.active)
                    elif self.active.state == 'paused':
                        game._draw_pause_overlay(stats=self.active.combat_stats.snapshot(),
                                                 stage_label=f'第 {self.active.stage + 1} 幕')
                        run_gun_menu.pause_controls(game, self.active)
                    else:
                        run_gun_menu.draw_overlay(game, self.active, self.active.state)
        if game.exit_prompt is not None:
            with run_gun_menu.menu_target(target):
                menu_dialogs.draw_exit_confirmation(game)
        return not self.closed
