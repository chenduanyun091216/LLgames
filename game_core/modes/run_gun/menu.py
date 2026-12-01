"""Side-mode entry, route selection and result layouts."""
from contextlib import contextmanager
from functools import lru_cache

import pygame

from ... import config
from ...asset_loader import cover_image_asset, image_variant
from ...menu_dialogs import action_pair, centered_panel
from ...menu_style import BRASS, DANGER, DANGER_EDGE, GOLD, MUTED, PAPER
from ...menu_ui import _button, _panel, _shade_menu_scene, _text
from ...render import Draw, RenderSurface
from . import BACKDROPS, TITLE
from .stage import BRIEFINGS, STAGES


@contextmanager
def menu_target(target):
    screen = config.SCR
    if target is not None:
        config.SCR = RenderSurface(target, screen.get_size(), target.get_size(), (0, 0), desktop_ui=True)
    try:
        yield
    finally:
        config.SCR = screen


@lru_cache(maxsize=8)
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
    area = panel.inflate(-36, -36)
    area.w = 290 if wide else area.w
    area.right = panel.right - 18
    top = area.y + (48 if wide else 94)
    rows = [pygame.Rect(area.x, top + 48 * i, area.w, 41) for i in range(count)]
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
    _text(game, title, title_area, font=game.font_med, color=GOLD)
    _text(game, '穿过船坞与深海设施，抵达撤离点。', caption,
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
    back = pygame.Rect(panel.x, panel.y + 2, 96, 39)
    body = pygame.Rect(panel.x, panel.y + 63, panel.w, panel.h - 125)
    wide = panel.w >= 650
    width = min(284, body.w // 3) if wide else body.w
    pitch = min(100, (body.h - 16) // 3 + 8) if wide else (body.h + 8) // 3
    cards = [pygame.Rect(body.x, body.y + i * pitch, width, pitch - 8) for i in range(len(STAGES))]
    footer = pygame.Rect(panel.x, panel.bottom - 48, panel.w, 48)
    mode_width = min(111, (footer.w - 150) // 2)
    campaign = pygame.Rect(footer.x + 7, footer.y + 6, mode_width, 36)
    practice = campaign.move(mode_width + 5, 0)
    start = pygame.Rect(footer.right - 122, footer.y + 6, 115, 36)
    return back, cards, footer, (campaign, practice, start)


def draw_picker(game, actor):
    back, cards, footer, (campaign, practice, start) = picker_layout()
    screen = config.SCR
    selected = actor.selection
    backdrop = BACKDROPS[selected]
    _scene(backdrop, (0, 0, *screen.get_size()), 178)
    game._draw_scrim(157)
    _button(game, back, '返回', hint='Esc', style='ghost')
    title = pygame.Rect(back.right + 15, back.y - 2, footer.w - back.w - 17, 45)
    _text(game, '撤离路线', title, font=game.font_med, color=GOLD)
    wide = footer.w >= 650
    for index, (card, preview, (name, *_)) in enumerate(zip(cards, BACKDROPS, STAGES)):
        active = index == selected
        hover = card.collidepoint(game.cursor_pos)
        _panel(game, card, fill=PAPER, selected=active or hover)
        inset = card.inflate(-6, -6)
        _scene(preview, inset, 198)
        Draw.rect(config.SCR, GOLD if active else BRASS if hover else (74, 92, 100),
                  card, width=2 if active else 1, border_radius=8)
        if wide:
            box = pygame.Rect(card.x + 12, card.bottom - 36, card.w - 24, 29)
            _text(game, name, box, color=GOLD if active else (228, 234, 230), font=game.font_small)
        else:
            box = pygame.Rect(card.x + 14, card.bottom - 72, card.w - 28, 38)
            _text(game, name, box, color=GOLD if active else (228, 234, 230), font=game.font_med)
            _text(game, BRIEFINGS[index][0], box.move(0, 36), color=(206, 224, 221), font=game.font_tiny)

    if wide:
        detail = pygame.Rect(cards[0].right + 14, cards[0].y, footer.right - cards[0].right - 14,
                             footer.y - cards[0].y - 12)
        _panel(game, detail, fill=PAPER, edge=BRASS)
        _scene(backdrop, detail.inflate(-6, -6), 203)
        name, *_ = STAGES[selected]
        heading = pygame.Rect(detail.x + 17, detail.bottom - 114, detail.w - 34, 40)
        _text(game, name, heading, font=game.font_med, color=GOLD)
        for i, line in enumerate(BRIEFINGS[selected]):
            area = pygame.Rect(heading.x, heading.bottom + 4 + i * 23, heading.w, 24)
            _text(game, line, area, font=game.font_tiny, color=(205, 224, 222))

    _panel(game, footer, fill=PAPER, edge=BRASS)
    _button(game, campaign, '连续撤离', active=not actor.practice, font=game.font_tiny)
    _button(game, practice, '单幕练习', active=actor.practice, font=game.font_tiny)
    _button(game, start, '出发', primary=True, hint='Enter')


def overlay_layout(state):
    panel = centered_panel(468, 190 if state in ('won', 'lost') else 177)
    left, right = action_pair(panel)
    return panel, left, right


def draw_overlay(game, actor, state, *, online=False, status='', room_code=''):
    if state == 'playing':
        return
    panel, left, right = overlay_layout(state)
    result = state in ('won', 'lost')
    warning = state in ('lost', 'departed')
    title = {'won': '撤离成功', 'lost': '撤离失败', 'paused': '游戏暂停', 'departed': '队友已离开'}[state]
    game._draw_scrim(151)
    _panel(game, panel, fill=PAPER, edge=DANGER_EDGE if warning else BRASS, radius=13)
    _text(game, title, pygame.Rect(panel.x + 16, panel.y + 13, panel.w - 32, 39),
          font=game.font_med, color=DANGER if warning else GOLD)
    if state == 'paused' and room_code:
        _text(game, f'房间码 {room_code}', pygame.Rect(panel.x + 148, panel.y + 13, panel.w - 164, 39),
              font=game.font_tiny, color=GOLD, align='right')
    if result:
        seconds = actor.total_ticks // 60
        summary = f'撤离积分 {actor.score}    ·    用时 {seconds // 60:02}:{seconds % 60:02}'
        cargo = '额外回收货箱 1 箱 · 500 分' if actor.cargo_secured else actor.title
        _text(game, summary, pygame.Rect(panel.x + 16, panel.y + 61, panel.w - 32, 25), color=(215, 231, 230))
        _text(game, cargo, pygame.Rect(panel.x + 16, panel.y + 89, panel.w - 32, 22),
              font=game.font_tiny, color=MUTED)
        _button(game, left, '返回首页' if online else '返回选关', primary=True, hint='Enter')
        return
    message = '可以独自完成这次撤离。' if state == 'departed' else status or actor.title
    _text(game, message, pygame.Rect(panel.x + 16, panel.y + 64, panel.w - 32, 28), color=MUTED)
    _button(game, left, '退出本局' if online else '返回撤离菜单', style='danger', hint='N')
    _button(game, right, '单人继续' if state == 'departed' else '继续游戏',
            primary=True, hint='Enter' if state == 'departed' else 'H')
