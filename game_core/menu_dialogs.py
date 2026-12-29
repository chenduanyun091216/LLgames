"""Layouts and rendering for the shared game menus and dialogs."""

import math
from dataclasses import dataclass

import pygame

from . import bitmap_ui
from . import config, keycaps
from .combat_stats_ui import RULE, SUBTEXT, draw_combat_stats
from .controls import CONTROL_DEFS
from .menu_style import BRASS, DANGER, DANGER_EDGE, EDGE, GOLD, INK, MUTED, PAPER, SIGNAL
from .menu_ui import (HOLD_HINT_SPACE, _art, _boss_art, _button, _draw_entrance_scene,
                      _hold_button, _panel, _text)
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


def action_pair(panel, *, hold=False):
    gap, margin = 10, 16
    width = (panel.w - 2 * margin - gap) // 2
    height = 40
    footer = HOLD_HINT_SPACE + 6 if hold else 14
    y = panel.bottom - footer - height
    return (pygame.Rect(panel.x + margin, y, width, height),
            pygame.Rect(panel.right - margin - width, y, width, height))


def _heading(game, title, panel, *, color=GOLD):
    _text(game, title, pygame.Rect(panel.x + 16, panel.y + 12, panel.w - 32, 40),
          font=game.font_heading, color=color)
    y = panel.y + 58
    bitmap_ui.dialog_rule(config.SCR, EDGE, (panel.x + 16, y), (panel.right - 16, y))


def _caption(game, panel, label, *, y=71, color=MUTED):
    _text(game, label, pygame.Rect(panel.x + 16, panel.y + y, panel.w - 32, 27), color=color)


def exit_layout():
    panel = centered_panel(430, 204)
    return panel, action_pair(panel, hold=True)


def draw_exit_confirmation(game):
    game._draw_scrim(165, (1, 13, 17))
    panel, (cancel, confirm) = exit_layout()
    _panel(game, panel, fill=PAPER, edge=DANGER_EDGE, radius=14)
    _heading(game, '退出游戏？', panel, color=DANGER)
    _caption(game, panel, game.exit_prompt, y=67)
    _button(game, cancel, '取消', primary=True, hint='Esc')
    _hold_button(game, confirm, '确认退出')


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
              font=game.font_stat, color=GOLD)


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
    hint = pygame.Rect(panel.x + 16, panel.y + 63, panel.w - 32, 27)
    if game.setting_key_action:
        keycaps.draw_key_hints(config.SCR, hint, ('按下新键 ·', ('Esc',), '取消'), size=16, color=SIGNAL)
    elif game.mobile_web:
        _caption(game, panel, '点击按键修改', y=63)
    else:
        keycaps.draw_key_hints(config.SCR, hint, (('↑', '↓'), '选择 ·', ('Enter',), '修改'), size=16)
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
        keycaps.draw_keycap(config.SCR, '按下新键…' if active else game._control_name(action), cap)
    _button(game, reset, '恢复默认', hint='R')
    _button(game, back, '返回首页', primary=True, hint='Esc')


@dataclass(frozen=True)
class _PauseGeometry:
    panel: pygame.Rect
    heading: pygame.Rect
    settings: tuple
    switches: tuple
    quality: pygame.Rect | None
    effects: pygame.Rect | None
    style: pygame.Rect | None
    stats: pygame.Rect
    actions: tuple


def _pause_geometry(game):
    panel = centered_panel(894, 384)
    if panel.w < 678:
        panel = centered_panel(894, 524)
    body = panel.inflate(-28, 0)
    short = panel.h < 312
    heading = pygame.Rect(body.x, panel.y + 8, body.w, 28 if short else 34)
    setting_y = heading.bottom + 6
    setting_h = 31 if short else 40
    quality_cell = quality = effects = style_rect = None
    left = body.x
    width = body.w
    if game.web or game.desktop_controls:
        if body.w >= (760 if game.web else 652):
            quality_w = body.w * (54 if game.web else 50) // 100
            quality_cell = pygame.Rect(body.x, setting_y, quality_w, setting_h)
            left += quality_w
            width -= quality_w
        else:
            quality_cell = pygame.Rect(body.x, setting_y, body.w, setting_h)
            setting_y += setting_h
        label_w = 42 if game.web else 54
        controls_x = quality_cell.x + label_w
        controls_w = quality_cell.w - label_w - 7
        gap = 5
        effects_w = max(66, min(88 if game.web else 92, controls_w * (23 if game.web else 28) // 100))
        style_w = max(68, min(92 if game.web else 98, controls_w * (24 if game.web else 29) // 100))
        quality_inner_w = max(1, controls_w - effects_w - style_w - gap * 2)
        quality = pygame.Rect(controls_x, quality_cell.y + 3, quality_inner_w, setting_h - 6)
        effects = pygame.Rect(quality.right + gap, quality_cell.y + 3, effects_w, setting_h - 6)
        style_rect = pygame.Rect(effects.right + gap, quality_cell.y + 3, style_w, setting_h - 6)

    zoom = pygame.Rect(left, setting_y, width // 2, setting_h)
    volume = pygame.Rect(zoom.right, setting_y, body.right - zoom.right, setting_h)
    switches = []
    for cell in (volume, zoom):
        size = min(34, cell.w // 6)
        plus = pygame.Rect(cell.right - size - 7, cell.y + 3, size, cell.h - 6)
        minus = plus.move(-size - 43, 0)
        switches.append((minus, plus))

    footer_h = 30 if short else 36
    button_w = min(150, body.w // 3)
    footer_y = panel.bottom - footer_h - HOLD_HINT_SPACE - 7
    resume = pygame.Rect(body.right - button_w, footer_y, button_w, footer_h)
    leave = pygame.Rect(body.left, footer_y, button_w, footer_h)
    stats = pygame.Rect(body.x, volume.bottom + 5, body.w, max(1, footer_y - volume.bottom - 10))
    return _PauseGeometry(panel, heading, (quality_cell, zoom, volume), tuple(switches), quality,
                          effects, style_rect, stats, (resume, leave))


def pause_layout(game, *, paid=False):
    if paid:
        panel = centered_panel(420, 278)
        left, right = action_pair(panel, hold=True)
        return panel, (right, left), (), None
    layout = _pause_geometry(game)
    return layout.panel, layout.actions, layout.switches, layout.quality


def pause_effects_rect(game):
    return _pause_geometry(game).effects


def pause_style_rect(game):
    return _pause_geometry(game).style


def pause_scoreboard_rect(game):
    return _pause_geometry(game).stats


def native_quality_buttons(area):
    width = (area.w - 8) // 2
    return (pygame.Rect(area.x, area.y, width, area.h),
            pygame.Rect(area.right - width, area.y, width, area.h))


def draw_pause(game, *, shade, paid, scale_bounds, status=None, room_code=None,
               stats=None, local_slot=1, stage_label='', multiplayer=False, peek=False):
    game._draw_scrim(shade, (1, 13, 17))
    if paid:
        panel, (first, second), _, _ = pause_layout(game, paid=True)
        _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
        cost = game._revive_cost()
        _heading(game, f'花 {cost} 金币复活？', panel)
        _caption(game, panel, game.game_over_reason, color=DANGER)
        _stats(game, pygame.Rect(panel.x + 16, panel.y + 104, panel.w - 32, panel.h - 198),
               (('当前金币', game.player.gold), ('复活后剩余', game.player.gold - cost)))
        _button(game, first, '复活', primary=True, hint='Y')
        _hold_button(game, second, '放弃复活')
        return

    if status is None:
        status = '战斗进行中 · 松开 Tab 关闭' if peek else getattr(game, 'pause_status', '')
    if room_code is None:
        room_code = getattr(game, 'pause_room_code', '')
    layout = _pause_geometry(game)
    first, second = layout.actions
    _panel(game, layout.panel, fill=PAPER, edge=BRASS, radius=11, alpha=255)
    heading = layout.heading
    for offset in (3, 9):
        bitmap_ui.dialog_cell(config.SCR, GOLD, (heading.x + offset, heading.centery - 7, 3, 14), radius=1)
    _text(game, '战斗统计' if peek else '游戏暂停', pygame.Rect(heading.x + 18, heading.y, 112, heading.h),
          font=game.font_heading, color=INK)
    details = pygame.Rect(heading.x + 142, heading.y, heading.w - 142, heading.h)
    level = game.infinite_background_level if game.infinite_mode else game.current_level
    if level == 12 and details.w >= 390:
        portrait = pygame.Rect(details.x, details.y, 88, details.h)
        _art(_boss_art(level), portrait)
        details.left = portrait.right + 8
        details.w -= portrait.w + 8
    match = '多人联机' if multiplayer else '单人游戏'
    context = ' · '.join(filter(None, (match, stage_label, f'房间码 {room_code}' if room_code else '')))
    if status:
        context_rect = pygame.Rect(details.x, details.y, details.w, details.h // 2)
        status_rect = pygame.Rect(details.x, context_rect.bottom, details.w, details.h - context_rect.h)
        _text(game, context, context_rect, font=game.font_tiny, color=SUBTEXT, align='right')
        _text(game, status, status_rect, font=game.font_tiny, color=SIGNAL, align='right')
    else:
        _text(game, context, details, font=game.font_tiny, color=SUBTEXT, align='right')

    _draw_pause_settings(game, layout, scale_bounds)
    draw_combat_stats(game, layout.stats, stats, local_slot)
    y = first.top - 5
    bitmap_ui.dialog_rule(config.SCR, RULE, (layout.stats.left, y), (layout.stats.right, y))
    if peek:
        _text(game, '游戏未暂停 · 实时刷新伤害占比与击败数',
              pygame.Rect(layout.stats.left, first.y, layout.stats.w - first.w - 8, first.h),
              font=game.font_tiny, color=SUBTEXT)
        _button(game, first, '松开关闭', primary=True, hint='Tab', font=game.font_tiny)
    else:
        _button(game, first, '继续游戏', primary=True, hint='Enter', font=game.font_tiny)
        _hold_button(game, second, '退出本局', font=game.font_tiny)


def _draw_pause_settings(game, layout, scale_bounds):
    quality_cell, zoom, volume = layout.settings
    band = volume.union(zoom)
    if quality_cell is not None:
        band.union_ip(quality_cell)
    bitmap_ui.dialog_cell(config.SCR, (19, 48, 53), band)
    for y in (band.top, band.bottom):
        bitmap_ui.dialog_rule(config.SCR, RULE, (band.left, y), (band.right, y))
    bitmap_ui.dialog_rule(config.SCR, RULE, zoom.topright, zoom.bottomright)
    rows = (('背景音乐', music_volume_percent(), (0, 100), volume),
            ('画面缩放', game.actor_scale_percent, scale_bounds, zoom))
    for (label, value, (minimum, maximum), cell), (decrease, increase) in zip(rows, layout.switches):
        _text(game, label, pygame.Rect(cell.x + 8, cell.y, decrease.x - cell.x - 12, cell.h), font=game.font_tiny)
        _button(game, decrease, '−', style='normal' if value > minimum else 'disabled', font=game.font_tiny)
        _text(game, f'{value}%', pygame.Rect(decrease.right, cell.y, increase.x - decrease.right, cell.h),
              font=game.font_number, color=INK, align='center')
        _button(game, increase, '+', style='normal' if value < maximum else 'disabled', font=game.font_tiny)
    quality = layout.quality
    if quality is not None:
        _text(game, '画质' if game.web else '分辨率',
              pygame.Rect(quality_cell.x + 8, quality_cell.y, quality.x - quality_cell.x - 10, quality_cell.h),
              font=game.font_tiny)
        if not game.web:
            for value, rect in zip((2, 4), native_quality_buttons(quality)):
                selected = value == game.desktop_quality
                _button(game, rect, f'{value}K', primary=selected,
                        style=None if selected else 'ghost', font=game.font_tiny)
        if layout.effects is not None:
            _button(game, layout.effects, '简化特效', primary=config.reduced_effects,
                    style=None if config.reduced_effects else 'ghost', font=game.font_tiny)
        if layout.style is not None:
            active_style = config.visual_style != 'default'
            label = config.VISUAL_STYLE_LABELS.get(config.visual_style, '画风:默认')
            _button(game, layout.style, label, primary=active_style,
                    style=None if active_style else 'ghost', font=game.font_tiny)
        if quality_cell.y == zoom.y:
            bitmap_ui.dialog_rule(config.SCR, RULE, quality_cell.topright, quality_cell.bottomright)
        else:
            bitmap_ui.dialog_rule(config.SCR, RULE, quality_cell.bottomleft, quality_cell.bottomright)


def results_panel(*, infinite=False):
    return centered_panel(430, 276 if infinite else 248)


def results_actions(*, infinite=False):
    left, right = action_pair(results_panel(infinite=infinite), hold=True)
    return right, left


def draw_defeat(game, *, infinite=False, active_match=False):
    game._draw_scrim(185, (19, 9, 14))
    panel = results_panel(infinite=infinite)
    _panel(game, panel, fill=PAPER, edge=DANGER_EDGE, radius=14)
    _heading(game, '继续无限模式？' if infinite else '游戏结束', panel, color=DANGER)
    _caption(game, panel, game.game_over_reason, color=DANGER)
    entries = (('当前积分', game.score),) if infinite else (('击杀数', game.kill_count), ('金币', game.player.gold))
    secondary, primary = action_pair(panel, hold=True)
    stats_top = panel.y + 105
    stats_bottom = primary.top - (42 if infinite else 14)
    _stats(game, pygame.Rect(panel.x + 16, stats_top, panel.w - 32, stats_bottom - stats_top),
           entries, columns=len(entries))
    if not infinite:
        if active_match:
            _hold_button(game, primary, '重玩本关', style='primary', hint='Enter')
            _hold_button(game, secondary, '返回首页')
        else:
            _button(game, primary, '重玩本关', primary=True, hint='Enter')
            _button(game, secondary, '返回首页', hint='N')
        return

    now = pygame.time.get_ticks()
    progress = game.exit_hold_progress(now, secondary)
    if game.infinite_continue_end is not None:
        seconds = math.ceil((game.infinite_continue_end - now) / 1000)
        if seconds > 0:
            countdown = f'{seconds} 秒后自动继续'
        else:
            countdown = '松开后自动继续' if progress is not None else '正在复活…'
        _text(game, countdown, pygame.Rect(primary.x, primary.top - 28, primary.w, 24),
              font=game.font_tiny, color=GOLD, align='center')
    _button(game, primary, '继续游戏', primary=True, hint='Enter')
    _hold_button(game, secondary, '结束游戏')


def draw_countdown(game):
    seconds = max(1, math.ceil((game.infinite_countdown_end - pygame.time.get_ticks()) / 1000))
    game._draw_scrim(128)
    panel = centered_panel(214, 174)
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    _text(game, str(seconds), pygame.Rect(panel.x + 12, panel.y + 22, panel.w - 24, 79),
          font=game.font_large_number, color=GOLD, align='center')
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
