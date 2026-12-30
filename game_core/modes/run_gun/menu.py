"""Side-mode entry, route selection and result layouts."""
from contextlib import contextmanager
from functools import lru_cache
import sys
from typing import NamedTuple

import pygame

from ... import bitmap_ui, config, keycaps
from ...asset_loader import cover_image_asset, image_variant
from ...controls import key_name
from ...menu_dialogs import (_caption, _heading, _stats, action_pair, centered_panel, pause_layout,
                             pause_scoreboard_rect, results_panel)
from ...menu_style import BRASS, DANGER, DANGER_EDGE, EDGE, GOLD, INK, MUTED, PAPER
from ...menu_ui import ENTRANCE_SHORTCUTS, _art, _button, _hold_button, _panel, _text
from ...render import RenderSurface
from . import BACKDROPS, FISHER_NAME
from .controls import INTERACT, sortie_actions
from .skills import skills_for
from .scenery import fallback_panorama
from .stage import BRIEFINGS, STAGES
from .stage_mechanics import difficulty_spec, stage_mechanic
from .sorties import STATIONS
from .supplies import CREW_SUPPLIES
from .touch_icons import action_icon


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
    token = bitmap_ui.evacuation_menu.set(True)
    try:
        yield
    finally:
        bitmap_ui.evacuation_menu.reset(token)
        config.SCR = screen


@lru_cache(maxsize=48)
def _stage_art(backdrop, size, variant, darkness):
    image = cover_image_asset(f'backgrounds/{backdrop}.png', size, variant=variant)
    if image is None:
        image = pygame.transform.smoothscale(fallback_panorama(), size)
    rect = image.get_rect()
    bitmap_ui.stamp(image, 'scrim', rect, (*PAPER, 35))
    bitmap_ui.stamp(image, 'scene_shade', rect, (255, 255, 255, min(255, darkness)))
    return image


def _scene(backdrop, rect, darkness):
    target = config.SCR
    pixels = pygame.Rect(target.rect(rect)) if isinstance(target, RenderSurface) else pygame.Rect(rect)
    image = _stage_art(backdrop, pixels.size, image_variant(), darkness)
    if isinstance(target, RenderSurface):
        target.blit_pixels(image, pixels.topleft)
    else:
        target.blit(image, pixels.topleft)


def draw_room_backdrop():
    _scene(BACKDROPS[0], (0, 0, *config.SCR.get_size()), 170)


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


_ENTRY_ICONS = {
    ENTRANCE_SHORTCUTS['single']: 'single',
    ENTRANCE_SHORTCUTS['create']: 'create',
    ENTRANCE_SHORTCUTS['join']: 'join',
    pygame.K_ESCAPE: 'home',
}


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
        _button(game, rect, label, primary=active, hint=hint, icon=_ENTRY_ICONS.get(key))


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


def picker_difficulty_rect(layout):
    width = min(168, max(124, layout.footer.w // 5))
    return pygame.Rect(layout.footer.right - width, layout.back.y, width, layout.back.h)


def draw_picker(game, actor):
    layout = picker_layout()
    back, cards, detail, footer, (campaign, practice, drill, start), _ = layout
    diff_btn = picker_difficulty_rect(layout)
    screen = config.SCR
    selected = actor.selection
    backdrop = BACKDROPS[selected]
    _scene(backdrop, (0, 0, *screen.get_size()), 178)
    game._draw_scrim(157)
    _button(game, back, '返回', hint='Esc', style='ghost', font=game.font_tiny)
    title = pygame.Rect(back.right + 14, back.y, min(128, diff_btn.left - back.right - 20), back.h)
    _text(game, '撤离路线', title, font=game.font_heading, color=GOLD)
    if not game.mobile_web and diff_btn.left - title.right > 140:
        hint = pygame.Rect(title.right + 6, back.y, diff_btn.left - title.right - 14, back.h)
        keycaps.draw_key_hints(config.SCR, hint, keycaps.MOVEMENT_KEYS)
    diff = difficulty_spec(getattr(actor, 'difficulty', 'medium'))
    _button(game, diff_btn, f'难度：{diff.label}', active=(diff.key != 'medium'),
            hint='Tab', font=game.font_tiny)
    for index, (card, preview, (name, *_)) in enumerate(zip(cards, BACKDROPS, STAGES)):
        active = index == selected
        hover = card.collidepoint(game.cursor_pos)
        _panel(game, card, fill=PAPER, selected=active or hover)
        _scene(preview, card.inflate(-4, -4), 192)
        if active or hover:
            bitmap_ui.frame(screen, card, GOLD if active else BRASS, 8)
        compact = card.h < 54
        number = pygame.Rect(card.x + 8, card.centery - 10 if compact else card.y + 6, 28, 20)
        if active:
            bitmap_ui.plate(screen, number, GOLD, radius=4)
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
    bitmap_ui.rule(screen, EDGE, (info.x, line_y), (info.right, line_y))
    supply = CREW_SUPPLIES[selected]
    mech = stage_mechanic(selected)
    tip = ('拖动射击键自由瞄准，跳跃后可滑回射击。' if actor.touch
           else '左键自由瞄准，Shift 闪避翻滚，贴脸自动挥砍。')
    briefing = (
        (f'特色玩法 · {mech.name}（{mech.badge}）', GOLD),
        (f'开局  {FISHER_NAME} · {config.WEAPON_DEFS["pistol"].name}  |  补给 · {supply.ammo}', supply.color),
        (f'{BRIEFINGS[selected][0]} {BRIEFINGS[selected][1]}', INK),
        (tip, MUTED),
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
    _button(game, drill, '速战演练', hint='M', font=game.font_tiny)
    _button(game, start, '出发', primary=True, hint='Enter')


def control_reference(actor):
    episode = actor.mission.sortie.episode
    if actor.touch:
        if episode is not None:
            return [('move', '拖动控制方向'), *sortie_actions(episode).items()]
        rows = [('move', '轻推慢走，推远奔跑'), ('shoot', '按住射击，拖动瞄准'), ('jump', '跳跃，可滑向射击'),
                ('use', '救援或操作机关'), ('auto_fire', '切换自动射击')]
        for i, skill in enumerate(skills_for(actor.player.character), 1):
            rows.append((f'skill{i}', skill.name.removeprefix(FISHER_NAME)))
        if len(actor.player.owned_weapons) > 1:
            rows.append(('weapon', '切换武器'))
        if actor.player.owned_characters:
            rows.append(('hero', '切换队员'))
        return rows

    def keys(action):
        primary = key_name(actor.bindings[action])
        extra = actor.web_shortcut(action)
        return f'{key_name(extra)} / {primary}' if extra else primary

    directions = [keys(name) for name in ('up', 'left', 'down', 'right')]
    letters = ''.join(directions) if all(len(key) == 1 for key in directions) else ' / '.join(directions)
    rows = [('移动', f'{letters} / 方向键')]
    if episode is not None:
        shortcuts = {'shoot': f"左键 / {keys('shoot')}", 'jump': keys('jump'), 'use': key_name(INTERACT)}
        return rows + [(label, shortcuts[action]) for action, label in sortie_actions(episode).items()]
    rows.extend([('瞄准射击', '按住鼠标左键'), ('微调仰角', 'Ctrl + ↑ / ↓'),
                 ('射击 / 近战', f"{keys('shoot')}（贴脸挥砍）"), ('跳跃 / 闪避', f"{keys('jump')} / Shift")])
    for i, skill in enumerate(skills_for(actor.player.character), 1):
        rows.append((skill.name.removeprefix(FISHER_NAME), keys(f'skill{i}')))
    if actor.player.character is None:
        rows.append(('手雷空爆', f"再按 {keys('skill1')}"))
    rows.extend([('操作机关', key_name(INTERACT)), ('切换连射', 'T')])
    if len(actor.player.owned_weapons) > 1:
        rows.append(('换枪', f"滚轮 / {keys('weapon_prev')} / {keys('weapon_next')}"))
    if actor.player.owned_characters:
        rows.append(('换人', 'C'))
    return rows


def _pause_controls_button(game):
    _, (resume, leave), _, _ = pause_layout(game)
    width = min(126, resume.left - leave.right - 12)
    button = pygame.Rect(0, resume.y, max(1, width), resume.h)
    button.centerx = (leave.right + resume.left) // 2
    return button


def handle_pause_controls(game, actor, pos):
    if _pause_controls_button(game).collidepoint(pos):
        actor.pause_controls_open = not actor.pause_controls_open
        return True
    return False


def pause_controls(game, actor):
    opened = actor.pause_controls_open
    _button(game, _pause_controls_button(game), '战斗统计' if opened else '操作说明',
            active=opened, font=game.font_tiny)
    if not opened:
        return
    rows = control_reference(actor)
    box = pause_scoreboard_rect(game)
    columns = 2
    _panel(game, box, fill=PAPER, edge=BRASS, radius=6, alpha=255)
    title = pygame.Rect(box.x + 10, box.y + 4, box.w - 20, 27)
    _text(game, '触屏操作' if actor.touch else '键鼠操作', title, font=game.font_small, color=GOLD)
    bitmap_ui.rule(config.SCR, EDGE, (title.left, title.bottom), (title.right, title.bottom))
    count = (len(rows) + columns - 1) // columns
    row_h = (box.bottom - title.bottom - 5) // count
    col_w = (box.w - 12) // columns
    for index, (action, binding) in enumerate(rows):
        col, row = index % columns, index // columns
        rect = pygame.Rect(box.x + 8 + col * col_w, title.bottom + 2 + row * row_h, col_w - 6, row_h)
        if actor.touch:
            side = max(1, min(24, rect.h - 2))
            tile = pygame.Rect(rect.x + 2, rect.centery - side // 2, side, side)
            _art(action_icon(actor, action), tile)
            label = pygame.Rect(tile.right + 7, rect.top, rect.right - tile.right - 7, rect.h)
            _text(game, binding, label, font=game.font_tiny)
            continue
        split = min(rect.w * 2 // 5, 76)
        _text(game, action, pygame.Rect(rect.x, rect.y, split, rect.h), font=game.font_tiny, color=MUTED)
        _text(game, binding, pygame.Rect(rect.x + split + 2, rect.y, rect.w - split - 2, rect.h),
              font=game.font_tiny, align='right')


def overlay_layout(state):
    panel = centered_panel(430, 177) if state == 'departed' else results_panel()
    left, right = action_pair(panel, hold=state == 'departed')
    return panel, left, right


def draw_overlay(game, actor, state, *, online=False, stats=None):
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
    if stats is None:
        stats = actor.combat_stats.snapshot() if hasattr(actor, 'combat_stats') else {}
    kills = sum(row[1] for row in stats.get('players', ()))
    deaths = sum(row[1] for row in stats.get('player_deaths', ()))
    s_limit = 60 * (round(actor.length / 185) + 45)
    a_limit = 60 * (round(actor.length / 130) + 75)
    if state == 'lost':
        rank = 'D'
    elif deaths == 0 and actor.total_ticks <= s_limit:
        rank = 'S'
    elif deaths <= 1 and actor.total_ticks <= a_limit:
        rank = 'A'
    elif deaths <= 2:
        rank = 'B'
    else:
        rank = 'C'
    detail = '额外回收货箱 1 箱 · 500 分' if actor.cargo_secured else f'{actor.title} · 评级 {rank}'
    summary = (('撤离积分', actor.score), ('击破数', kills), ('用时', elapsed), ('战绩评级', rank))
    _caption(game, panel, detail)
    top = panel.y + 105
    _stats(game, pygame.Rect(panel.x + 16, top, panel.w - 32, right.top - top - 14),
           summary, columns=len(summary))
    if not online:
        if state == 'lost':
            _button(game, left, '立即重试', hint='R')
        elif actor.stage < len(actor.STAGES) - 1:
            _button(game, left, '下一幕', hint='R')
    _button(game, right, '返回首页' if online else '返回选关', primary=True, hint='Enter')
