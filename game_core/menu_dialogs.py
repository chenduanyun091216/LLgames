"""Layouts and rendering for the shared game menus and dialogs."""

import math

import pygame

from . import config
from .controls import CONTROL_DEFS
from .menu_style import BRASS, DANGER, DANGER_EDGE, EDGE, GOLD, INK, MUTED, PAPER, SIGNAL
from .menu_ui import _button, _draw_entrance_scene, _keycap, _panel, _text
from .render import Draw
from .sounds import music_volume_percent


def centered_panel(width, height, screen_size=None):
    viewport = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
    screen_w, screen_h = screen_size or viewport
    left, top, right, bottom = config.WEB_SAFE_INSETS if (screen_w, screen_h) == viewport else (0, 0, 0, 0)
    visible = pygame.Rect(left, top, screen_w - left - right, screen_h - top - bottom)
    margin = 16
    panel = pygame.Rect(0, 0, max(1, min(width, visible.w - 2 * margin)),
                        max(1, min(height, visible.h - 2 * margin)))
    panel.center = visible.center
    return panel


def action_pair(panel):
    gap, margin = 10, 16
    width = (panel.w - 2 * margin - gap) // 2
    y = panel.bottom - 54
    return (pygame.Rect(panel.x + margin, y, width, 40),
            pygame.Rect(panel.right - margin - width, y, width, 40))


def _heading(game, title, panel, *, color=GOLD):
    _text(game, title, pygame.Rect(panel.x + 16, panel.y + 12, panel.w - 32, 40),
          font=game.font_med, color=color)
    y = panel.y + 58
    Draw.line(config.SCR, EDGE, (panel.x + 16, y), (panel.right - 16, y))


def _caption(game, panel, label, *, y=71, color=MUTED):
    _text(game, label, pygame.Rect(panel.x + 16, panel.y + y, panel.w - 32, 27), color=color)


def exit_layout():
    panel = centered_panel(430, 204)
    return panel, action_pair(panel)


def draw_exit_confirmation(game):
    game._draw_scrim(165, (1, 13, 17))
    panel, (cancel, confirm) = exit_layout()
    prompt = game.exit_prompt
    _panel(game, panel, fill=PAPER, edge=DANGER_EDGE, radius=14)
    _heading(game, prompt.title, panel, color=DANGER)
    _caption(game, panel, prompt.message, y=67)
    _button(game, cancel, '取消', primary=True, hint='Esc')
    _draw_hold_hint(game, confirm, '确认')
    _draw_hold_button(game, confirm, prompt.label, game.exit_hold_progress(pygame.time.get_ticks()))


def _draw_hold_hint(game, button, action):
    _text(game, f'长按 {config.EXIT_HOLD_MS / 1000:g} 秒{action}',
          pygame.Rect(button.x, button.top - 28, button.w, 24),
          font=game.font_tiny, color=MUTED, align='center')


def _draw_hold_button(game, button, label, progress):
    _button(game, button, label if progress is None else '', style='danger',
            hint='N' if progress is None else '')
    if progress is not None:
        ring = pygame.Rect(0, 0, 26, 26)
        ring.center = button.center
        Draw.circle(config.SCR, DANGER_EDGE, ring.center, ring.w // 2, 2)
        if progress > 0:
            Draw.arc(config.SCR, DANGER, ring, math.pi / 2 - math.tau * progress, math.pi / 2, 3)


def _stats(game, area, entries, columns=2):
    gap = 8
    rows = (len(entries) + columns - 1) // columns
    width = (area.w - gap * (columns - 1)) // columns
    height = (area.h - gap * (rows - 1)) // rows
    for index, (name, value) in enumerate(entries):
        row, column = divmod(index, columns)
        card = pygame.Rect(area.x + column * (width + gap), area.y + row * (height + gap),
                           width, height)
        _panel(game, card)
        _text(game, name, pygame.Rect(card.x + 10, card.y + 4, card.w - 20, card.h // 2 - 7),
              font=game.font_tiny, color=MUTED)
        _text(game, str(value), pygame.Rect(card.x + 10, card.centery - 2, card.w - 20, card.h // 2),
              font=game.font_med, color=GOLD)


def key_settings_layout():
    panel = centered_panel(724, 472)
    gap = 14
    width = (panel.w - 32 - gap) // 2
    # The row order also defines keyboard focus order.
    pitch = min(34, (panel.h - 170) // 9)
    rows = []
    groups = []
    for title, column, start, controls in (
        ('移动', 0, 0, CONTROL_DEFS[:4]),
        ('战斗', 1, 0, CONTROL_DEFS[4:11]),
        ('切换角色', 0, 5, CONTROL_DEFS[11:]),
    ):
        x = panel.x + 16 + column * (width + gap)
        y = panel.y + 95 + start * pitch
        groups.append((title, pygame.Rect(x, y, width, 18)))
        rows.extend((action, label, pygame.Rect(x, y + 19 + row * pitch, width, pitch - 4))
                    for row, (action, label, _) in enumerate(controls))
    return panel, groups, rows, action_pair(panel)


def draw_key_settings(game):
    _draw_entrance_scene(title_visible=False)
    game._draw_scrim(145)
    panel, groups, rows, (reset, back) = key_settings_layout()
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    _heading(game, '按键设置', panel)
    hint = ('按下新键 · Esc 取消' if game.setting_key_action else
            '点击按键修改' if game.mobile_web else '↑ ↓ 选择 · Enter 修改')
    _caption(game, panel, hint, y=63, color=SIGNAL if game.setting_key_action else MUTED)
    for title, rect in groups:
        _text(game, title, rect, font=game.font_tiny, color=GOLD)
    for index, (action, label, rect) in enumerate(rows):
        active = action == game.setting_key_action
        focused = index == game.key_settings_row
        _panel(game, rect, selected=active or focused, radius=6)
        cap_w = min(105, rect.w // 2 - 8)
        _text(game, label.removeprefix('P1 '), pygame.Rect(rect.x + 8, rect.y, rect.w - cap_w - 20, rect.h),
              font=game.font_tiny)
        cap = pygame.Rect(rect.right - cap_w - 5, rect.y + 2, cap_w, rect.h - 4)
        _keycap(game, '按下新键…' if active else game._control_name(action), cap)
    _button(game, reset, '恢复默认', hint='R')
    _button(game, back, '返回首页', primary=True, hint='Esc')


def pause_layout(game, *, paid=False):
    if paid:
        panel = centered_panel(420, 278)
        left, right = action_pair(panel)
        return panel, (right, left), (), None

    panel = centered_panel(518 if game.web else 452, 314 if game.web else 278 if game.desktop_controls else 222)
    left, right = action_pair(panel)
    first_row = panel.y + 69
    quality_rect = None
    if game.web:
        quality_h = min(44, max(25, (panel.h - 149) // 3))
        quality_rect = pygame.Rect(panel.x + 16, first_row + 23, panel.w - 32, quality_h)
    elif game.desktop_controls:
        quality_rect = pygame.Rect(panel.right - 162, first_row, 146, 36)
    if quality_rect:
        first_row = quality_rect.bottom + 12
    row_h = min(36, max(18, (right.top - first_row - 21) // 2))
    settings = tuple(
        (pygame.Rect(panel.right - 162, y, 39, row_h), pygame.Rect(panel.right - 55, y, 39, row_h))
        for y in (first_row, first_row + row_h + 10))
    return panel, (right, left), settings, quality_rect


def native_quality_buttons(area):
    width = (area.w - 8) // 2
    return (pygame.Rect(area.x, area.y, width, area.h),
            pygame.Rect(area.right - width, area.y, width, area.h))


def draw_pause(game, *, shade, paid, scale_bounds, status=None, room_code=None):
    game._draw_scrim(shade, (1, 13, 17))
    panel, (first, second), settings, quality = pause_layout(game, paid=paid)
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    if paid:
        cost = game._revive_cost()
        _heading(game, f'花 {cost} 金币复活？', panel)
        _caption(game, panel, game.game_over_reason, color=DANGER)
        _stats(game, pygame.Rect(panel.x + 16, panel.y + 104, panel.w - 32, panel.h - 198),
               (('当前金币', game.player.gold), ('复活后剩余', game.player.gold - cost)))
        _button(game, first, '复活', primary=True, hint='Y')
        _draw_hold_hint(game, second, '放弃')
        _draw_hold_button(game, second, '放弃复活', game.exit_hold_progress(pygame.time.get_ticks()))
        return

    if status is None:
        status = getattr(game, 'pause_status', '')
    if room_code is None:
        room_code = getattr(game, 'pause_room_code', '')
    _heading(game, '游戏暂停', panel)
    details = pygame.Rect(panel.x + 148, panel.y + 13, panel.w - 164, 38)
    if room_code:
        code_rect = details.copy()
        if status:
            code_rect.h = details.h = 19
            details.top = code_rect.bottom
        _text(game, f'房间码 {room_code}', code_rect, font=game.font_tiny, color=GOLD, align='right')
    if status:
        _text(game, status, details, font=game.font_tiny, color=SIGNAL, align='right')
    rows = (('背景音乐', music_volume_percent(), (0, 100)),
            ('画面缩放', game.actor_scale_percent, scale_bounds))
    for (label, value, (minimum, maximum)), (decrease, increase) in zip(rows, settings):
        area = pygame.Rect(panel.x + 16, decrease.y, panel.w - 32, decrease.h)
        _text(game, label, pygame.Rect(area.x, area.y, decrease.x - area.x - 10, area.h))
        _button(game, decrease, '-', style='normal' if value > minimum else 'disabled')
        _text(game, f'{value}%', pygame.Rect(decrease.right, area.y, increase.x - decrease.right, area.h),
              color=GOLD, align='center')
        _button(game, increase, '+', style='normal' if value < maximum else 'disabled')
        y = area.bottom + 4
        Draw.line(config.SCR, EDGE, (area.x, y), (area.right, y))
    if quality:
        label = pygame.Rect(panel.x + 16, quality.y - 25 if game.web else quality.y,
                            54, 22 if game.web else quality.h)
        _text(game, '画质', label)
        if not game.web:
            for value, rect in zip((2, 4), native_quality_buttons(quality)):
                _button(game, rect, f'{value}K', active=value == game.desktop_quality)
        y = quality.bottom + 5
        Draw.line(config.SCR, EDGE, (panel.x + 16, y), (panel.right - 16, y))
    _button(game, first, '继续游戏', primary=True, hint='Enter')
    _button(game, second, '退出本局', style='danger', hint='N')


def results_panel(*, infinite=False):
    return centered_panel(430, 276 if infinite else 248)


def results_actions(*, infinite=False):
    left, right = action_pair(results_panel(infinite=infinite))
    return right, left


def draw_defeat(game, *, infinite=False):
    game._draw_scrim(185, (19, 9, 14))
    panel = results_panel(infinite=infinite)
    _panel(game, panel, fill=PAPER, edge=DANGER_EDGE, radius=14)
    _heading(game, '继续无限模式？' if infinite else '游戏结束', panel, color=DANGER)
    _caption(game, panel, game.game_over_reason, color=DANGER)
    entries = (('当前积分', game.score),) if infinite else (('击杀数', game.kill_count), ('金币', game.player.gold))
    _stats(game, pygame.Rect(panel.x + 16, panel.y + 105, panel.w - 32,
                             panel.h - (201 if infinite else 173)),
           entries, columns=len(entries))
    secondary, primary = action_pair(panel)
    if not infinite:
        _button(game, primary, '重玩本关', primary=True, hint='Enter')
        _button(game, secondary, '返回首页', hint='N')
        return

    now = pygame.time.get_ticks()
    progress = game.exit_hold_progress(now)
    if game.infinite_continue_end is not None:
        seconds = math.ceil((game.infinite_continue_end - now) / 1000)
        if seconds > 0:
            countdown = f'{seconds} 秒后自动继续'
        else:
            countdown = '松开后自动继续' if progress is not None else '正在复活…'
        _text(game, countdown, pygame.Rect(primary.x, primary.top - 28, primary.w, 24),
              font=game.font_tiny, color=GOLD, align='center')
    _draw_hold_hint(game, secondary, '结束')
    _button(game, primary, '继续游戏', primary=True, hint='Enter')
    _draw_hold_button(game, secondary, '结束游戏', progress)


def draw_countdown(game):
    seconds = max(1, math.ceil((game.infinite_countdown_end - pygame.time.get_ticks()) / 1000))
    game._draw_scrim(128)
    panel = centered_panel(214, 174)
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    _text(game, str(seconds), pygame.Rect(panel.x + 12, panel.y + 22, panel.w - 24, 79),
          font=game.font_large, color=GOLD, align='center')
    _text(game, '准备继续', pygame.Rect(panel.x + 12, panel.y + 112, panel.w - 24, 31),
          color=SIGNAL, align='center')


def draw_victory(game, seconds):
    game._draw_scrim(190)
    width, height = config.SCR.get_size()
    wide = width >= height
    panel = centered_panel(544 if wide else 424, 307 if wide else 362, (width, height))
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    _heading(game, '战役通关', panel)
    subtitle = ('恭喜完成全部关卡！' if game.campaign_start_level == 1
                else f'从第 {game.campaign_start_level} 关开始')
    _caption(game, panel, subtitle)
    minutes, elapsed_seconds = divmod(game.campaign_elapsed_ms // 1000, 60)
    stats = (
        ('总共耗时', f'{minutes:02d}:{elapsed_seconds:02d}'),
        ('总共消灭怪物', game.campaign_enemies_defeated),
        ('死亡次数', game.campaign_deaths),
        ('重启次数', game.campaign_restarts),
        ('击败首领', game.campaign_bosses_defeated),
        ('剩余金币', game.player.gold),
    )
    _stats(game, pygame.Rect(panel.x + 16, panel.y + 104, panel.w - 32, panel.h - 151),
           stats, columns=3 if wide else 2)
    _text(game, f'{seconds} 秒后返回首页', pygame.Rect(panel.x + 16, panel.bottom - 38, panel.w - 32, 26),
          color=INK, align='center')
