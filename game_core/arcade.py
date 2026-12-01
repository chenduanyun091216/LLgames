"""Entry menu and presentation helpers for the side-scrolling game."""
from functools import lru_cache

import pygame

from . import config
from .modes.run_gun import TITLE, menu as run_gun_menu


@lru_cache(maxsize=32)
def font_at(size, bold):
    return config.make_font(size,bold)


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
                if event.key == pygame.K_ESCAPE:
                    return False
                if event.key in (pygame.K_UP, pygame.K_w):
                    self.index = (self.index - 1) % len(rects)
                if event.key in (pygame.K_DOWN, pygame.K_s):
                    self.index = (self.index + 1) % len(rects)
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self.options[self.index][1]()
                    break
        return True


class RunGunMenu:
    def __init__(self, game):
        self.game = game
        self.lan = getattr(game, 'arcade_lan', None)
        self.closed = False
        options = [('单人出发', self.solo)]
        if self.lan is not None:
            options.extend([('创建房间', self.create), ('加入房间', self.join)])
        options.append(('返回首页', self.close))
        self.menu = self.active = ArcadeMenu(game, TITLE, options)

    def solo(self):
        from .modes.run_gun.game import RunGun

        self.active = RunGun(player=self.game.player, touch=self.game.mobile_web, controls=self.game.controls)
        self.active.choose_stage()

    def create(self):
        self.lan.requested_mode = 'run_gun'
        self.lan.start_room('create')
        self.close()

    def join(self):
        self.lan.join_form()
        self.close()

    def close(self):
        self.closed = True

    def frame(self, events, elapsed, suspended, font, target=None):
        self.direct = target is not None
        if self.active is self.menu:
            return self.menu.frame(events, target) and not self.closed
        for event in events:
            if event.type == pygame.MOUSEMOTION and not getattr(event, 'touch', False):
                self.game.cursor_pos = config.window_to_game(event.pos)
        if not self.active.frame(events, elapsed, suspended, font, target):
            self.active = self.menu
            return self.menu.frame((), target)
        if self.active.state != 'playing':
            with run_gun_menu.menu_target(target):
                if self.active.state == 'select':
                    run_gun_menu.draw_picker(self.game, self.active)
                else:
                    run_gun_menu.draw_overlay(self.game, self.active, self.active.state)
        return not self.closed
