"""Compact pause scoreboards shared by native and browser renderers."""

import pygame

from . import bitmap_ui, config
from .asset_loader import image_asset
from .menu_style import GOLD, INK, SIGNAL, SURFACE
from .menu_ui import _art, _text

RULE = (53, 78, 80)
SUBTEXT = (199, 217, 216)
ROLE_ORDER = ('fire', 'water', 'ice', 'radiation')


def _score_rows(stats, local_slot):
    deaths_by_slot = dict(stats.get('player_deaths', ()))
    players = [(f'P{slot}' if slot else '已离场', kills, damage, SIGNAL, None,
                slot == local_slot, deaths_by_slot.get(slot))
               for slot, kills, damage in stats['players']]
    damage_by_role = {key: (kills, damage) for key, kills, damage in stats['characters']}
    roles = [(config.CHARACTER_DEFS[key].name, *damage_by_role.get(key, (0, 0)),
              config.CHARACTER_DEFS[key].color, f'players/player_{key}.png', False, None) for key in ROLE_ORDER]
    if 'fisher' in damage_by_role:
        roles.append(('渔夫', *damage_by_role['fisher'], GOLD, 'players/player1.png', False, None))
    players.sort(key=lambda row: row[2], reverse=True)
    roles.sort(key=lambda row: row[2], reverse=True)
    return players, roles


def _draw_table(game, rect, heading, rows, team_damage, row_h, header_h, *, show_deaths=False):
    if show_deaths:
        headings = (heading, '击败数', '死亡次数', '伤害占比')
        offsets = (0, 36, 54, 76, 100)
    else:
        headings = (heading, '击败数', '伤害占比')
        offsets = (0, 54, 76, 100)
    boundaries = tuple(rect.w * offset // 100 for offset in offsets)

    def cell(i, y, height):
        return pygame.Rect(rect.x + boundaries[i] + 4, y, boundaries[i + 1] - boundaries[i] - 8, height)

    for i, label in enumerate(headings):
        _text(game, label, cell(i, rect.y, header_h), font=game.font_tiny,
              color=INK if i == 0 else SUBTEXT, align='left' if i == 0 else 'right')
    y = rect.y + header_h
    bitmap_ui.dialog_rule(config.SCR, RULE, (rect.left, y), (rect.right, y))
    for name, kills, damage, color, art, local, deaths in rows:
        if local:
            bitmap_ui.dialog_cell(config.SCR, (37, 51, 46), (rect.x, y + 1, rect.w, row_h - 1))
            color = GOLD
        name_rect = cell(0, y, row_h)
        if art and row_h >= 12:
            side = min(row_h - 4, 25)
            portrait = pygame.Rect(name_rect.left, name_rect.centery - side // 2, side, side)
            bitmap_ui.dialog_cell(config.SCR, SURFACE, portrait, radius=4)
            _art(image_asset(art), portrait)
            name_rect.w -= side + 5
            name_rect.left = portrait.right + 5
        if name.startswith('P') and row_h >= 18:
            badge = pygame.Rect(name_rect.x, y + 2, 27, min(23, row_h - 4))
            badge.centery = name_rect.centery
            bitmap_ui.dialog_cell(config.SCR, (65, 51, 31) if local else SURFACE, badge, radius=4)
            bitmap_ui.dialog_cell(config.SCR, color, badge, outline=True, radius=4)
            _text(game, name, badge, font=game.font_tiny, color=INK, align='center')
            if local:
                _text(game, '你', pygame.Rect(badge.right + 5, y, 24, row_h), font=game.font_tiny, color=GOLD)
        else:
            _text(game, f'{name}  你' if local else name, name_rect, font=game.font_tiny, color=color if local else INK)
        _text(game, f'{kills:,}', cell(1, y, row_h), font=game.font_tiny, align='right')
        if show_deaths:
            _text(game, '—' if deaths is None else f'{deaths:,}', cell(2, y, row_h),
                  font=game.font_tiny, align='right')
        fraction = damage / team_damage if team_damage else 0
        share = cell(len(headings) - 1, y, row_h - 5)
        _text(game, f'{fraction:.1%}', share, font=game.font_tiny, align='right')
        track_width = min(76, share.w)
        track = pygame.Rect(share.right - track_width, y + row_h - 5, track_width, 3)
        bitmap_ui.dialog_cell(config.SCR, RULE, track, radius=2)
        if filled := round(track.w * fraction):
            bitmap_ui.dialog_cell(config.SCR, color, (track.x, track.y, filled, track.h), radius=2)
        y += row_h
        bitmap_ui.dialog_rule(config.SCR, RULE, (rect.left, y), (rect.right, y))


def draw_combat_stats(game, area, stats, local_slot):
    if stats is None:
        _text(game, '战斗统计数据不可用', area, align='center')
        return

    players, roles = _score_rows(stats, local_slot)
    kills = sum(row[1] for row in players)
    damage = sum(row[2] for row in players)
    stacked = area.w < 650
    heading_h = 28 if area.h >= 220 else 21
    totals_w = min(182, area.w * 2 // 5)
    _text(game, '战斗统计 · 本局累计', pygame.Rect(area.x, area.y, area.w - totals_w - 7, heading_h),
          font=game.font_button_small)
    _text(game, f'全队击败 {kills:,}',
          pygame.Rect(area.right - totals_w, area.y, totals_w, heading_h), font=game.font_tiny, align='right')

    y = area.y + heading_h
    rows = len(players) + len(roles) if stacked else max(len(players), len(roles))
    header_h = 20 if area.h >= 200 else 16
    note_h = 19 if area.h >= 145 else 0
    table_gap = 8 if stacked else 22
    overhead = header_h * (2 if stacked else 1) + (table_gap if stacked else 0) + note_h
    row_h = max(1, min(34, (area.bottom - y - overhead) // rows))
    table_w = area.w if stacked else (area.w - table_gap) // 2
    first = pygame.Rect(area.x, y, table_w, header_h + row_h * len(players))
    if stacked:
        second = pygame.Rect(area.x, first.bottom + table_gap, table_w, header_h + row_h * len(roles))
    else:
        second = pygame.Rect(area.right - table_w, y, table_w, header_h + row_h * len(roles))
        bitmap_ui.dialog_rule(config.SCR, RULE, (area.centerx, y), (area.centerx, max(first.bottom, second.bottom)))
    _draw_table(game, first, '玩家战绩', players, damage, row_h, header_h, show_deaths=True)
    _draw_table(game, second, '角色战绩', roles, damage, row_h, header_h)
    if note_h:
        _text(game, '占比按全队累计伤害计算，击败数记给最后一击。',
              pygame.Rect(area.x, max(first.bottom, second.bottom) + 2, area.w, note_h - 1),
              font=game.font_home_hint, color=SUBTEXT)
