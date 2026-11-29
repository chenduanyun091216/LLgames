"""Side-mode menu layouts, shared by the single-player and room clients."""

from contextlib import contextmanager
from functools import lru_cache

import pygame

from ... import config
from ...asset_loader import cover_image_asset, image_variant
from ...menu_dialogs import action_pair, centered_panel
from ...menu_style import BRASS, DANGER, DANGER_EDGE, GOLD, MUTED, PAPER
from ...menu_ui import _button, _draw_entrance_scene, _panel, _shade_menu_scene, _text
from ...render import Draw, RenderSurface
from . import BACKDROPS, TITLE


@contextmanager
def menu_target(target):
    screen = config.SCR
    if target is not None:
        config.SCR = RenderSurface(target, screen.get_size(), target.get_size(), (0, 0), desktop_ui=True)
    try:
        yield
    finally:
        config.SCR = screen


def entry_layout(count):
    panel = centered_panel(350, 126 + count * 50)
    if config.MOBILE_LANDSCAPE_VIEW:
        panel.left = config.WEB_SAFE_INSETS[0] + (config.SCREEN_WIDTH - panel.w) // 9
    rows = [pygame.Rect(panel.x + 16, panel.y + 102 + 50 * index, panel.w - 32, 42)
            for index in range(count)]
    return panel, rows


def draw_entry(game, title, options, selected, panel, rows):
    _draw_entrance_scene(title_visible=False)
    game._draw_scrim(75)
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    _text(game, title, pygame.Rect(panel.x + 16, panel.y + 16, panel.w - 32, 41),
          font=game.font_med, color=GOLD)
    _text(game, '选择出发方式', pygame.Rect(panel.x + 16, panel.y + 62, panel.w - 32, 23),
          font=game.font_tiny, color=MUTED)
    for index, (rect, (label, _)) in enumerate(zip(rows, options)):
        _button(game, rect, label, primary=index == selected,
                hint='Enter' if index == selected else 'Esc' if index == len(rows) - 1 else '')


def picker_layout():
    panel = centered_panel(config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
    wide = config.MOBILE_LANDSCAPE_VIEW
    back = pygame.Rect(panel.x, panel.y + 2, 96, 36)
    body = pygame.Rect(panel.x, panel.y + 62, panel.w, panel.h - 121)
    width = (body.w - 16) // 3 if wide else body.w
    height = body.h if wide else (body.h - 16) // 3
    stages = [pygame.Rect(body.x + i * (width + 8) if wide else body.x,
                          body.y if wide else body.y + i * (height + 8), width, height)
              for i in range(3)]
    footer = pygame.Rect(panel.x, panel.bottom - 49, panel.w, 49)
    mode_width = min(96, (footer.w - 150) // 2)
    campaign = pygame.Rect(footer.x + 8, footer.y + 7, mode_width, 35)
    practice = campaign.move(mode_width + 4, 0)
    start = pygame.Rect(footer.right - 119, footer.y + 7, 111, 35)
    return back, stages, footer, (campaign, practice, start)


@lru_cache(maxsize=6)
def _stage_art(backdrop, size, variant):
    image = cover_image_asset(f'backgrounds/{backdrop}', size, variant=variant)
    return _shade_menu_scene(image, 193) if image is not None else None


def draw_picker(game, actor):
    back, cards, footer, (campaign, practice, start) = picker_layout()
    _draw_entrance_scene(title_visible=False)
    game._draw_scrim(150)
    _button(game, back, '返回', hint='Esc', style='ghost')
    title = pygame.Rect(back.right + 13, back.y - 2, footer.w - back.w - 17, 33)
    _text(game, TITLE, title, font=game.font_med, color=GOLD)
    _text(game, '选择出发点', pygame.Rect(title.x, title.bottom, title.w, 20),
          font=game.font_tiny, color=MUTED)
    target = config.SCR
    variant = image_variant()
    for index, (card, backdrop, (name, *_)) in enumerate(zip(cards, BACKDROPS, actor.STAGES)):
        selected = index == actor.selection
        _panel(game, card, selected=selected)
        scenery = card.inflate(-4, -4)
        if isinstance(target, RenderSurface):
            scenery = pygame.Rect(target.rect(scenery))
        image = _stage_art(backdrop, scenery.size, variant)
        if image is not None:
            if isinstance(target, RenderSurface):
                target.blit_pixels(image, scenery.topleft)
            else:
                target.blit(image, scenery.topleft)
        if selected:
            Draw.rect(config.SCR, GOLD, card, width=2, border_radius=8)
        badge = pygame.Rect(card.x + 12, card.y + 10, 32, 24)
        Draw.rect(config.SCR, GOLD if selected else PAPER, badge, border_radius=4)
        _text(game, f'{index + 1:02}', badge, font=game.font_tiny,
              color=PAPER if selected else GOLD, align='center')
        _text(game, name, pygame.Rect(card.x + 13, card.bottom - 40, card.w - 26, 29),
              font=game.font_med, color=GOLD)
    _panel(game, footer, fill=PAPER, edge=BRASS)
    _button(game, campaign, '连续撤离', active=not actor.practice, font=game.font_tiny)
    _button(game, practice, '单幕练习', active=actor.practice, font=game.font_tiny)
    _button(game, start, '出发', primary=True, hint='Enter')


def overlay_layout(state):
    result = state in ('won', 'lost')
    panel = centered_panel(420, 138 if result else 177)
    left, right = action_pair(panel)
    return panel, left, right


def draw_overlay(game, actor, state, *, online=False, status=''):
    if state == 'playing':
        return
    panel, left, right = overlay_layout(state)
    result = state in ('won', 'lost')
    warning = state in ('lost', 'departed')
    title = {'won': '撤离成功', 'lost': '撤离失败', 'paused': '游戏暂停', 'departed': '队友已离开'}[state]
    game._draw_scrim(150)
    _panel(game, panel, fill=PAPER, edge=DANGER_EDGE if warning else BRASS, radius=14)
    _text(game, title, pygame.Rect(panel.x + 16, panel.y + 13, panel.w - 32, 39),
          font=game.font_med, color=DANGER if warning else GOLD)
    if result:
        _button(game, left, '返回首页' if online else '返回选关', primary=True, hint='Enter')
        return
    message = '可以独自完成这次撤离。' if state == 'departed' else status or actor.title
    _text(game, message, pygame.Rect(panel.x + 16, panel.y + 64, panel.w - 32, 28), color=MUTED)
    _button(game, left, '退出本局' if online else '返回撤离菜单', style='danger', hint='Esc')
    _button(game, right, '单人继续' if state == 'departed' else '继续游戏',
            primary=True, hint='Enter' if state == 'departed' else 'H')
