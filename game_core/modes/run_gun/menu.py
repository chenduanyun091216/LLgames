"""Side-mode entry, route selection and result layouts."""
from contextlib import contextmanager
from functools import lru_cache
import sys
from typing import NamedTuple

import pygame

from ... import config, keycaps
from ...asset_loader import cover_image_asset, image_variant
from ...menu_dialogs import _caption, _heading, _stats, action_pair, centered_panel, results_panel
from ...menu_style import BRASS, DANGER, DANGER_EDGE, EDGE, GOLD, INK, MUTED, PAPER
from ...menu_ui import _button, _hold_button, _panel, _shade_menu_scene, _text
from ...render import Draw, RenderSurface
from . import BACKDROPS, FISHER_NAME, TITLE
from .stage import BRIEFINGS, STAGES
from .sorties import STATIONS
from .supplies import CREW_SUPPLIES


FISHER_TIP = '手雷飞行中再按一次技能键，可在空中引爆。'


class PickerLayout(NamedTuple):
    back: pygame.Rect
    cards: list[pygame.Rect]
    detail: pygame.Rect
    footer: pygame.Rect
    actions: tuple[pygame.Rect, pygame.Rect, pygame.Rect, pygame.Rect]
    columns: int


@contextmanager
def menu_target(target):
    screen = config.SCR
    if target is not None:
        config.SCR = RenderSurface(target, screen.get_size(), target.get_size(), (0, 0), desktop_ui=True)
    try:
        yield
    finally:
        config.SCR = screen


@lru_cache(maxsize=12)
def _stage_art(backdrop, size, variant, darkness):
    image = cover_image_asset(f'backgrounds/{backdrop}', size, variant=variant)
    return _shade_menu_scene(image, darkness) if image is not None else None


def _scene(backdrop, rect, darkness):
    target = config.SCR
    pixels = pygame.Rect(target.rect(rect)) if isinstance(target, RenderSurface) else pygame.Rect(rect)
    image = _stage_art(backdrop, pixels.size, image_variant(), darkness)
    if image is None:
        Draw.rect(target, PAPER, rect)
    elif isinstance(target, RenderSurface):
        target.blit_pixels(image, pixels.topleft)
    else:
        target.blit(image, pixels.topleft)


def entry_layout(count):
    panel = centered_panel(842, 355)
    wide = panel.w > 650
    gap, button_h = 7, 52 if wide else 66
    if not wide:
        panel = centered_panel(842, 128 + (button_h + gap) * count)
    area = panel.inflate(-36, -36)
    area.w = 290 if wide else area.w
    area.right = panel.right - 18
    top = area.y + (48 if wide else 94)
    height = min(button_h, max(1, (area.bottom - top - gap * (count - 1)) // count))
    rows = [pygame.Rect(area.x, top + (height + gap) * i, area.w, height) for i in range(count)]
    return panel, rows


def draw_entry(game, title, options, selected, panel, rows):
    screen = config.SCR
    _scene(BACKDROPS[0], (0, 0, *screen.get_size()), 170)
    game._draw_scrim(81)
    wide = panel.w > 650
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=13, alpha=224)
    x, y = panel.x + 20, panel.y + 19
    if wide:
        image = pygame.Rect(x, y, rows[0].x - x - 16, panel.h - 39)
        _scene(BACKDROPS[0], image, 176)
        title_area = pygame.Rect(image.x + 19, image.bottom - 94, image.w - 38, 43)
        caption = title_area.move(0, 43)
    else:
        title_area = pygame.Rect(x, y, panel.w - 40, 42)
        caption = title_area.move(0, 38)
    _text(game, title, title_area, font=game.font_heading, color=GOLD)
    _text(game, f'从{STAGES[0][0]}到{STAGES[-1][0]}，共 {len(STAGES)} 幕。', caption,
          font=game.font_tiny, color=MUTED)
    if wide:
        _text(game, '出发方式', pygame.Rect(rows[0].x, y + 12, rows[0].w, 28),
              font=game.font_small, color=MUTED)
    for index, (rect, (label, _, key)) in enumerate(zip(rows, options)):
        active = index == selected
        if key is None:
            hint = 'Enter' if active else ''
        else:
            hint = 'Esc' if key == pygame.K_ESCAPE else pygame.key.name(key)
        _button(game, rect, label, primary=active, hint=hint)


def picker_layout():
    panel = centered_panel(config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
    wide = panel.w >= 650
    gap = 8
    button_h = min(58, max(42, panel.h // 7)) if wide else 66
    back = pygame.Rect(panel.x, panel.y, 108, button_h)
    if sys.platform == 'emscripten':
        # The browser's fullscreen button stays in the upper left throughout the menus.
        back.x += 54
    footer = pygame.Rect(panel.x, panel.bottom - button_h - 14, panel.w, button_h + 14)
    grid = pygame.Rect(panel.x, back.bottom + gap, panel.w, footer.top - back.bottom - 2 * gap)
    columns = 3 if wide else 2
    if wide:
        grid.w = panel.w * 3 // 5
        detail = pygame.Rect(grid.right + gap, grid.y, panel.right - grid.right - gap, grid.h)
    else:
        detail = grid.copy()
        detail.h = min(208, max(138, grid.h // 3))
        grid.top = detail.bottom + gap
        grid.h = footer.top - gap - grid.top
    rows = (len(STAGES) + columns - 1) // columns
    width = (grid.w - gap * (columns - 1)) // columns
    height = (grid.h - gap * (rows - 1)) // rows
    cards = [pygame.Rect(grid.x + (i % columns) * (width + gap), grid.y + (i // columns) * (height + gap),
                         width, height) for i in range(len(STAGES))]
    area = footer.inflate(-14, -14)
    action_width = min(150, (area.w - 3 * gap) // 4)
    campaign = pygame.Rect(area.x, area.y, action_width, button_h)
    practice = campaign.move(action_width + gap, 0)
    start = pygame.Rect(area.right - action_width, area.y, action_width, button_h)
    drill = start.move(-action_width - gap, 0)
    return PickerLayout(back, cards, detail, footer, (campaign, practice, drill, start), columns)


def draw_picker(game, actor):
    back, cards, detail, footer, (campaign, practice, drill, start), _ = picker_layout()
    screen = config.SCR
    selected = actor.selection
    backdrop = BACKDROPS[selected]
    _scene(backdrop, (0, 0, *screen.get_size()), 178)
    game._draw_scrim(157)
    _button(game, back, '返回', hint='Esc', style='ghost', font=game.font_tiny)
    title = pygame.Rect(back.right + 14, back.y, min(128, footer.right - back.right - 14), back.h)
    _text(game, '撤离路线', title, font=game.font_heading, color=GOLD)
    if not game.mobile_web:
        hint = pygame.Rect(title.right + 6, back.y, footer.right - title.right - 6, back.h)
        keycaps.draw_key_hints(config.SCR, hint, keycaps.MOVEMENT_KEYS)
    for index, (card, preview, (name, *_)) in enumerate(zip(cards, BACKDROPS, STAGES)):
        active = index == selected
        hover = card.collidepoint(game.cursor_pos)
        _panel(game, card, fill=PAPER, selected=active or hover)
        _scene(preview, card.inflate(-4, -4), 192)
        if active or hover:
            Draw.rect(screen, GOLD if active else BRASS, card, width=2 if active else 1, border_radius=8)
        compact = card.h < 54
        number = pygame.Rect(card.x + 8, card.centery - 10 if compact else card.y + 6, 28, 20)
        if active:
            Draw.rect(screen, GOLD, number, border_radius=4)
        else:
            _panel(game, number, fill=PAPER, radius=4)
        _text(game, f'{index + 1:02}', number, font=game.font_countdown,
              color=PAPER if active else GOLD, align='center')
        label_x = number.right + 6 if compact else card.x + 8
        label = pygame.Rect(label_x, card.centery - 11 if compact else card.bottom - 28,
                            card.right - label_x - 8, 22)
        _text(game, name, label, color=GOLD if active else INK, font=game.font_tiny if compact else game.font_small)

    _panel(game, detail, fill=PAPER, edge=BRASS, radius=12)
    _scene(backdrop, detail.inflate(-4, -4), 215)
    info = detail.inflate(-24, -18)
    info.h = min(info.h, 195)
    info.bottom = detail.bottom - 9
    heading = pygame.Rect(info.x, info.y, info.w, min(38, info.h // 4))
    _text(game, f'第 {selected + 1} 幕 · {STAGES[selected][0]}', heading, font=game.font_heading, color=GOLD)
    line_y = heading.bottom + 2
    Draw.line(screen, EDGE, (info.x, line_y), (info.right, line_y))
    supply = CREW_SUPPLIES[selected]
    briefing = (
        (f'开局  {FISHER_NAME} · {config.WEAPON_DEFS["pistol"].name}', INK),
        (f'本幕救援补给 · {supply.ammo}', supply.color),
        (STATIONS[selected].order, INK),
        (BRIEFINGS[selected][1], INK),
        (FISHER_TIP, GOLD),
    )
    row_h = (info.bottom - line_y - 4) // len(briefing)
    for index, (label, color) in enumerate(briefing):
        area = pygame.Rect(info.x, line_y + 4 + index * row_h, info.w, row_h)
        _text(game, label, area, font=game.font_small if row_h >= 26 else game.font_tiny, color=color)

    _panel(game, footer, fill=PAPER, edge=BRASS)
    _button(game, campaign, '连续撤离', active=not actor.practice,
            hint='P' if actor.practice else '', font=game.font_tiny)
    _button(game, practice, '单幕练习', active=actor.practice,
            hint='' if actor.practice else 'P', font=game.font_tiny)
    _button(game, drill, '练中段', hint='M', font=game.font_tiny)
    _button(game, start, '出发', primary=True, hint='Enter')


def overlay_layout(state):
    panel = centered_panel(430, 177) if state == 'departed' else results_panel()
    left, right = action_pair(panel, hold=state == 'departed')
    return panel, left, right


def draw_overlay(game, actor, state, *, online=False):
    panel, left, right = overlay_layout(state)
    if state == 'departed':
        game._draw_scrim(151)
        _panel(game, panel, fill=PAPER, edge=DANGER_EDGE, radius=14)
        _heading(game, '队友已离开', panel, color=DANGER)
        _caption(game, panel, '可以独自完成这次撤离。')
        _hold_button(game, left, '退出本局')
        _button(game, right, '单人继续', primary=True, hint='Enter')
        return

    if state == 'lost':
        game._draw_scrim(185, (19, 9, 14))
        title, heading_color, edge = '撤离失败', DANGER, DANGER_EDGE
    else:
        game._draw_scrim(190)
        title = '中段演练完成' if actor.sortie_practice else '撤离成功'
        heading_color, edge = GOLD, BRASS
    _panel(game, panel, fill=PAPER, edge=edge, radius=14)
    _heading(game, title, panel, color=heading_color)

    minutes, seconds = divmod(actor.total_ticks // 60, 60)
    elapsed = f'{minutes:02d}:{seconds:02d}'
    if actor.sortie_practice:
        detail = actor.mission.sortie.station.name
        stats = (('演练用时', elapsed),)
    else:
        detail = '额外回收货箱 1 箱 · 500 分' if actor.cargo_secured else actor.title
        stats = (('撤离积分', actor.score), ('用时', elapsed))
    _caption(game, panel, detail)
    top = panel.y + 105
    _stats(game, pygame.Rect(panel.x + 16, top, panel.w - 32, right.top - top - 14),
           stats, columns=len(stats))
    _button(game, right, '返回首页' if online else '返回选关', primary=True, hint='Enter')
