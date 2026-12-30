"""Shared title screen, campaign picker and shop presentation for PC and Web."""
from functools import lru_cache
from math import ceil, cos, sin, tau
from textwrap import wrap

import pygame

from . import bitmap_ui
from . import animation, config, keycaps
from .asset_loader import home_art, image_asset, scale_surface_cached
from .menu_style import (BRASS, DANGER, DANGER_EDGE, EDGE, GOLD, INK, MUTED, PAPER, SIGNAL, SURFACE, button_colors)
from .mobile_controls import _CHAR_ASSETS, _WEAPON_ASSETS
from .modes.run_gun import TITLE as RUN_GUN_TITLE
from .render import Draw, RenderSurface, trim_transparent


ENTRANCE_SHORTCUTS = {'single': pygame.K_1, 'create': pygame.K_2, 'join': pygame.K_3,
                      'keys': pygame.K_k, 'modes': pygame.K_4, 'quit': pygame.K_ESCAPE}


def room_shortcuts(count):
    return (*range(pygame.K_1, pygame.K_1 + count - 1), pygame.K_ESCAPE)


DIFFICULTY_ACTIONS = (('easy', '简单', pygame.K_1), ('medium', '中等', pygame.K_2), ('hard', '困难', pygame.K_3))
CAMPAIGN_OPTIONS = (*DIFFICULTY_ACTIONS, ('infinite', '无限模式', pygame.K_4))
HOME_ACTIONS = (
    *DIFFICULTY_ACTIONS,
    ('modes', RUN_GUN_TITLE, ENTRANCE_SHORTCUTS['modes']),
    ('infinite', '无限', pygame.K_5),
    ('keys', '按键设置', pygame.K_k),
)
_HOLD_HINT_GAP = 3
_HOLD_HINT_HEIGHT = 18
HOLD_HINT_SPACE = _HOLD_HINT_GAP + _HOLD_HINT_HEIGHT

# Percentages of the poster area, ordered from the first Boss to the final Boss.
BOSS_POSTER = (
    (1, 61, 24, 31), (15, 66, 25, 30), (31, 69, 23, 30),
    (46, 69, 23, 30), (62, 66, 25, 30), (75, 61, 24, 31),
    (2, 25, 31, 52), (67, 25, 31, 52),
    (18, 39, 31, 39), (52, 39, 31, 39), (33, 40, 34, 39), (17, 0, 66, 57),
)
SKILL_DESCRIPTIONS = {
    'ice': (
        ('冰墙', 'ice_floor', '拦截敌弹，破碎时减速周围敌人。'),
        ('冰球', 'ice_balls', '扇形发射八枚冰球，可冻结小怪、减速首领。'),
    ),
    'water': (
        ('水疗', 'water_heal', '恢复一点生命并短暂无敌，满血时获得临时生命。'),
        ('潮汐强化', 'water_boost', '短时间提高队伍的移动速度和射速。'),
    ),
    'fire': (
        ('火墙', 'fire_wall', '挡住敌人与可拦截的子弹。'),
        ('火球', 'fireball', '发射穿透火球和会爆炸的火箭。'),
    ),
    'radiation': (
        ('闪电链', 'lightning', '电击附近多个目标。'),
        ('磁暴', 'magnetic_storm', '吸附可拦截的弹幕，随后爆发范围伤害。'),
        ('辐射激光', 'radiation_laser', '向上发射持续光束，再次触发可横扫。'),
        ('飞镖护盾', 'dart_shield', '飞镖环绕拦截子弹，结束后向外飞出。'),
    ),
}
WEAPON_DESCRIPTIONS = {
    'pistol': '基础单发', 'rifle': '连续射击', 'shotgun': '扇形散射', 'sniper': '高伤害单发',
}
SHOP_SHELVES = (
    ('weapon', '装备', config._WEAPON_KEYS_ORDERED, config.WEAPON_DEFS),
    ('character', '角色', config._CHAR_KEYS_ORDERED, config.CHARACTER_DEFS),
)


def _text(game, value, rect, *, font=None, color=INK, align='left', center_ink_y=False):
    if rect.w > 0 and rect.h > 0:
        game._draw_text_fit(value, font or game.font_small, color, rect, align=align, center_ink_y=center_ink_y)


@lru_cache(maxsize=64)
def link_preview(value, font, width, *, typing=False):
    if font.size(value)[0] <= width:
        return value

    def shortened(length):
        if typing:
            return '…' + value[len(value) - length:]
        head = (length + 1) // 2
        return value[:head] + '…' + value[len(value) - length + head:]

    lower, upper = 0, len(value)
    while lower + 1 < upper:
        length = (lower + upper) // 2
        if font.size(shortened(length))[0] <= width:
            lower = length
        else:
            upper = length
    return shortened(lower)


def _panel(game, rect, *, selected=False, fill=SURFACE, radius=8, edge=None, alpha=249):
    if rect.w > 0 and rect.h > 0:
        game._draw_panel(*rect, accent=edge or (GOLD if selected else EDGE), fill=fill, r=radius, alpha=alpha)


def _button(game, rect, label, *, active=False, primary=False, style=None, hint='', font=None,
            min_keycap_width=18, icon=None):
    style = style or ('primary' if primary else 'selected' if active else 'normal')
    hovered = rect.collidepoint(game.cursor_pos)
    fill, edge, color = button_colors(style, highlighted=hovered)
    _panel(game, rect, fill=fill, edge=edge, radius=7, alpha=255)
    if font is None:
        font = game.font_button
    elif font is game.font_tiny:
        font = game.font_button_small
    label_rect = rect.inflate(-12, -4)
    if hint and not game.mobile_web and rect.w >= 57:
        width = min(rect.w // 3, max(min_keycap_width, keycaps.key_width(hint, 13)))
        cap = pygame.Rect(rect.right - width - 6, rect.centery - 10, width, 20)
        palette = keycaps.PRIMARY_KEYS if style == 'primary' else keycaps.MENU_KEYS
        keycaps.draw_keycap(config.SCR, hint, cap, palette=palette)
        label_rect.w = cap.left - label_rect.x - 4
    align = 'center'
    center_ink_y = False
    if icon and rect.w >= 72:
        icon_size = min(24, max(16, rect.h - 22))
        icon_box = pygame.Rect(rect.x + 18, rect.y + 4, icon_size, rect.h - 8)
        _draw_entrance_icon(icon, icon_box, tone='dark' if style == 'primary' else 'gold',
                            max_size=icon_size)
        right = label_rect.right
        label_rect.x = icon_box.right + 12
        label_rect.w = max(0, right - label_rect.x)
        align = 'left'
        center_ink_y = True
    _text(game, label, label_rect, font=font, color=color, align=align, center_ink_y=center_ink_y)


def _hold_button(game, rect, label, *, hint='N', font=None, style='danger'):
    hold_hint = f'长按 {config.EXIT_HOLD_MS / 1000:g} 秒'
    hint_width = min(rect.w, game.font_hold_hint.size(hold_hint)[0] + 12)
    hint_rect = pygame.Rect(0, rect.bottom + _HOLD_HINT_GAP, hint_width, _HOLD_HINT_HEIGHT)
    hint_rect.centerx = rect.centerx
    if bitmap_ui.evacuation_menu.get():
        bitmap_ui.plate(config.SCR, hint_rect, PAPER)
    else:
        Draw.rect(config.SCR, PAPER, hint_rect, border_radius=6)
    _text(game, hold_hint, hint_rect, font=game.font_hold_hint, color=INK, align='center', center_ink_y=True)
    progress = game.exit_hold_progress(pygame.time.get_ticks(), rect)
    if progress is None:
        _button(game, rect, label, style=style, hint=hint, font=font)
        return

    _button(game, rect, '', style=style)
    size = min(26, rect.h - 6)
    ring = pygame.Rect(0, 0, size, size)
    ring.center = rect.center
    edge, color = (DANGER_EDGE, DANGER) if style == 'danger' else (EDGE, GOLD)
    _draw_hold_ring(config.SCR, ring, edge, color, progress)


def _draw_hold_ring(target, rect, track, color, progress):
    if bitmap_ui.evacuation_menu.get():
        bitmap_ui.progress_ring(target, rect, track, color, progress)
        return
    if isinstance(target, RenderSurface):
        rect = pygame.Rect(target.rect(rect))
        blit = target.blit_pixels
    else:
        blit = target.blit

    # Supersample at the output resolution so both ring edges and the moving tip stay smooth.
    supersampling = 4
    radius = rect.w * supersampling // 2
    stroke_scale = radius / 13  # The full-size ring has a logical radius of 13.
    center = radius, radius
    layer = pygame.Surface((2 * radius, 2 * radius), pygame.SRCALPHA)
    layer.fill((*track, 0))
    pygame.draw.circle(layer, track, center, radius, max(1, round(1.25 * stroke_scale)))
    if progress > 0:
        cap = max(1, round(stroke_scale))
        segments = ceil(64 * progress)
        angles = [tau * progress * i / segments for i in range(segments + 1)]
        directions = [(sin(angle), -cos(angle)) for angle in angles]
        outer = [(round(radius + x * radius), round(radius + y * radius)) for x, y in directions]
        inner_radius = radius - 2 * cap
        inner = [(round(radius + x * inner_radius), round(radius + y * inner_radius))
                 for x, y in reversed(directions)]
        pygame.draw.polygon(layer, color, outer + inner)
        middle = radius - cap
        for x, y in (directions[0], directions[-1]):
            tip = round(radius + x * middle), round(radius + y * middle)
            pygame.draw.circle(layer, color, tip, cap)
    blit(pygame.transform.smoothscale(layer, rect.size), rect.topleft)


def _blit(image, rect):
    target = config.SCR
    if isinstance(target, RenderSurface):
        target.blit(image, rect.topleft, logical_size=rect.size, static=True)
    else:
        target.blit(scale_surface_cached(image, rect.size), rect.topleft)


def _art(image, rect):
    if image is not None and rect.w > 0 and rect.h > 0:
        trimmed = trim_transparent(image)[0]
        if trimmed.get_width() and trimmed.get_height():
            _blit(trimmed, trimmed.get_rect().fit(rect))


def _boss_art(level):
    info = config.LEVEL_CONFIGS[level - 1]
    boss = config.BOSS_DEFS[info['boss_idx']]
    return image_asset(info.get('boss_art') or boss.get('sprite_asset', f"bosses/{boss['key']}.png"))


@lru_cache(maxsize=2)
def _boss_poster(width, height, sprites):
    layer = pygame.Surface((width, height), pygame.SRCALPHA)
    for index in (11, 6, 7, 8, 9, 10, 0, 1, 2, 3, 4, 5):
        image = sprites[index]
        if image is None:
            continue
        x, y, w, h = BOSS_POSTER[index]
        box = pygame.Rect(width * x // 100, height * y // 100,
                          width * w // 100, height * h // 100)
        trimmed = trim_transparent(image)[0]
        if trimmed.get_width() and trimmed.get_height() and box.w and box.h:
            fitted = trimmed.get_rect().fit(box)
            layer.blit(pygame.transform.smoothscale(trimmed, fitted.size), fitted.topleft)
    return layer


def _home_boxes():
    w, h = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
    footer = config.WEB_SAFE_INSETS[3] + HOLD_HINT_SPACE + 8
    if config.MOBILE_LANDSCAPE_VIEW:
        title = pygame.Rect(0, 0, w // 4, h * 19 // 100)
        action_height = max(36, h * 6 // 100)
        side_inset = max(config.WEB_SAFE_INSETS[0], config.WEB_SAFE_INSETS[2])
        action_width = min(w * 92 // 100, w - 2 * (side_inset + 8))
        actions = pygame.Rect(0, h - action_height - max(footer, h * 3 // 100), action_width, action_height)
        poster_top = h * 16 // 100
        poster = pygame.Rect(0, poster_top, w * 70 // 100, actions.top - poster_top - h * 3 // 100)
    else:
        title = pygame.Rect(28, 14, w - 56, min(180, h // 5))
        action_height = 3 * 44 - 6
        actions = pygame.Rect(28, h - action_height - footer, w - 56, action_height)
        poster = pygame.Rect(10, title.bottom, w - 20, actions.top - title.bottom - 12)
    title.centerx = poster.centerx = actions.centerx = w // 2
    return title, poster, actions


def home_rects():
    actions = _home_boxes()[2]
    landscape = config.MOBILE_LANDSCAPE_VIEW
    keys = [key for key, _, _ in HOME_ACTIONS]
    if landscape:
        keys.append('quit')
    columns, gap = (len(keys), 8) if landscape else (2, 6)
    rows = (len(keys) + columns - 1) // columns
    width = (actions.w - gap * (columns - 1)) // columns
    height = (actions.h - gap * (rows - 1)) // rows
    left = actions.centerx - (width * columns + gap * (columns - 1)) // 2
    rects = {
        key: pygame.Rect(left + index % columns * (width + gap),
                         actions.y + index // columns * (height + gap), width, height)
        for index, key in enumerate(keys)
    }
    if not landscape:
        _add_home_footer(rects, rects['keys'], gap)
    return rects


_HOME_TITLE = '海洋生物入侵'
_HOME_GOLD = GOLD
_HOME_BRASS = BRASS
_ENTRANCE_LABELS = {'single': '单机游戏', 'create': '创建房间', 'join': '加入房间',
                    'modes': RUN_GUN_TITLE, 'keys': '按键设置', 'quit': '退出游戏'}


def _add_home_footer(rects, row, gap):
    width = (row.w - gap) // 2
    rects['keys'] = pygame.Rect(row.x, row.y, width, row.h)
    rects['quit'] = pygame.Rect(row.right - width, row.y, width, row.h)


def _entrance_frame(size=None):
    screen = pygame.Rect((0, 0), size or (config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
    if screen.w >= screen.h:
        width = min(screen.w, round(screen.h * 16 / 9))
        height = min(screen.h, round(screen.w * 9 / 16))
        return pygame.Rect((screen.w - width) // 2, (screen.h - height) // 2, width, height)
    # Anchor the title to the top and keep the whole cast above the controls.
    return screen


def _home_web_rect(frame, entry_qr, web_version):
    landscape = frame.w >= frame.h
    right = min(frame.right, config.SCREEN_WIDTH - config.WEB_SAFE_INSETS[2])
    bottom = config.SCREEN_HEIGHT - config.WEB_SAFE_INSETS[3]
    width, height = 200, 62 if web_version else 44
    if entry_qr:
        scale = config.VIEW_SIZE[0] / config.SCREEN_WIDTH
        # Keep at least two rendered pixels per QR module on small windows.
        code_size = max(60 if landscape else 76, ceil(2 * entry_qr.index('\n') / scale))
        width, height = code_size + 168, code_size + 12
    width = min(width, frame.w // 2 if landscape else frame.w - 32)
    rect = pygame.Rect(0, 0, width, height)
    rect.bottom = bottom - 10
    if landscape:
        # The water below the crew lies between the left ledge and the right crab.
        rect.right = min(frame.left + frame.w * 77 // 100, right - 12)
    else:
        rect.centerx = frame.centerx
    return rect


def entrance_rects(*, can_create=True, show_web=False, entry_qr='', web_version=''):
    frame = _entrance_frame()
    web_rect = _home_web_rect(frame, entry_qr, web_version) if show_web else None
    entries = ('single', 'create', 'join', 'modes') if can_create else ('single', 'join', 'modes')
    if frame.w >= frame.h:
        left = frame.x + round(frame.w * .041)
        rects = {key: pygame.Rect(left, frame.y + round(frame.h * y),
                                  round(frame.w * .219), round(frame.h * .083))
                 for key, y in zip(entries, (.296, .410, .521, .631))}
        height = round(frame.h * .075)
        top = min(frame.y + round(frame.h * .86), config.SCREEN_HEIGHT - 54 - height)
        footer = pygame.Rect(left, top, rects['single'].w, height)
        _add_home_footer(rects, footer, 8)
    else:
        width = (frame.w - 42) // 2
        height = max(44, round(width * .214))
        top = max(frame.h * 64 // 100, frame.h - 3 * height - 86)
        top = min(top, frame.h - 3 * height - 64)
        if web_rect is not None:
            top = min(top, web_rect.top - 3 * height - 28 - HOLD_HINT_SPACE)
        rects = {key: pygame.Rect(16 + (i % 2) * (width + 10), top + (i // 2) * (height + 8),
                                  width, height) for i, key in enumerate(entries)}
        footer = pygame.Rect(rects['single'].left, top + 2 * (height + 8), width * 2 + 10, height)
        _add_home_footer(rects, footer, 10)
    if web_rect is not None:
        rects['web'] = web_rect
    return rects


@lru_cache(maxsize=1)
def _entrance_backdrop(scene, size):
    if scene.get_size() == size:
        return scene
    width, height = scene.get_size()
    crop = scene.get_rect()
    crop.w = min(width, max(1, round(height * size[0] / size[1])))
    crop.h = min(height, max(1, round(width * size[1] / size[0])))
    crop.center = scene.get_rect().center
    return pygame.transform.smoothscale(scene.subsurface(crop), size)


@lru_cache(maxsize=4)
def _entrance_title(size):
    width, height = size
    font_size = max(1, min(round(width * 1.11 / len(_HOME_TITLE)), height * 4 // 5))
    font = config.make_font(font_size, face='title')
    mask = font.render(_HOME_TITLE, True, 'white')
    bounds = mask.get_bounding_rect()
    mask = mask.subsurface(bounds)
    shadow = font.render(_HOME_TITLE, True, (42, 24, 12)).subsurface(bounds)
    depth = max(1, font_size // 18)
    title = pygame.Surface((bounds.w + 2 * depth, bounds.h + 2 * depth), pygame.SRCALPHA)
    title.blit(shadow, (depth, 2 * depth))
    gradient = pygame.Surface((1, bounds.h), pygame.SRCALPHA)
    for y in range(bounds.h):
        color = pygame.Color(255, 246, 213).lerp((211, 161, 89), y / max(1, bounds.h - 1))
        gradient.set_at((0, y), color)
    ink = pygame.transform.scale(gradient, bounds.size)
    ink.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    title.blit(ink, (0, 0))
    return title


def _draw_entrance_scene(*, title_visible=True, web=False, animate=False):
    target = config.SCR
    rendered = isinstance(target, RenderSurface)
    size = config.VIEW_SIZE if rendered else target.get_size()
    scene = home_art(False, wide=True) if size[0] >= 2 * size[1] else home_art(size[0] < size[1])
    if scene is None:
        if rendered:
            target.surface.fill((3, 24, 30), (target.offset, size))
        else:
            target.fill((3, 24, 30))
    else:
        image = _entrance_backdrop(scene, size)
        if rendered:
            target.blit_pixels(image, target.offset)
        else:
            target.blit(image, (0, 0))
    if animate:
        _draw_entrance_atmosphere(target, rendered, size)
    if not title_visible:
        return
    frame = _entrance_frame()
    portrait = frame.w < frame.h
    if portrait:
        # Keep the wide title below the Web shell's fullscreen control.
        title_inset = 72 if web else 33
        top = max(frame.h * 3 // 100, config.WEB_SAFE_INSETS[1] + title_inset)
        box = pygame.Rect(frame.w * 8 // 100, top, frame.w * 84 // 100, frame.h * 10 // 100)
    else:
        box = pygame.Rect(frame.x + round(frame.w * .041), frame.y + round(frame.h * .07),
                          round(frame.w * .36), round(frame.h * .145))
    if rendered:
        box = pygame.Rect(target.rect(box))
    title = _entrance_title(box.size)
    pos = title.get_rect(center=box.center) if portrait else title.get_rect(midleft=box.midleft)
    if animate:
        t = pygame.time.get_ticks() / 1000.0
        pos.y += round(sin(t * 1.45) * max(1, box.h * 0.028))
    (target.blit_pixels if rendered else target.blit)(title, pos.topleft)
    if animate:
        _draw_title_shimmer(target, rendered, title, pos.topleft)


def _icon_capsule(surface, start, end, radius, color):
    x1, y1 = start
    x2, y2 = end
    pygame.draw.circle(surface, color, (round(x1), round(y1)), round(radius))
    pygame.draw.circle(surface, color, (round(x2), round(y2)), round(radius))
    dx, dy = x2 - x1, y2 - y1
    length = (dx * dx + dy * dy) ** 0.5
    if length > 0:
        nx, ny = -dy / length * radius, dx / length * radius
        pts = (
            (round(x1 + nx), round(y1 + ny)),
            (round(x2 + nx), round(y2 + ny)),
            (round(x2 - nx), round(y2 - ny)),
            (round(x1 - nx), round(y1 - ny)),
        )
        pygame.draw.polygon(surface, color, pts)


def _icon_polyline(surface, points, radius, color):
    for a, b in zip(points, points[1:]):
        _icon_capsule(surface, a, b, radius, color)


def _icon_rounded_polygon(surface, points, radius, color):
    pygame.draw.polygon(surface, color, [(round(x), round(y)) for x, y in points])
    if radius > 0:
        for i in range(len(points)):
            _icon_capsule(surface, points[i], points[(i + 1) % len(points)], radius, color)


@lru_cache(maxsize=64)
def _entrance_icon_surface(key, size, tone='gold'):
    canvas = max(96, size * 4)
    s = canvas / 100.0
    p = lambda x, y: (x * s, y * s)
    white = (255, 255, 255, 255)
    clear = (0, 0, 0, 0)
    mask = pygame.Surface((canvas, canvas), pygame.SRCALPHA)

    if key == 'single':
        # Faceted crest shield with a centered play triangle cutout.
        shield = (
            p(50, 12), p(80, 22), p(79, 49), p(71, 68),
            p(60, 81), p(50, 88), p(40, 81), p(29, 68),
            p(21, 49), p(20, 22),
        )
        _icon_rounded_polygon(mask, shield, 4.0 * s, white)
        play = (p(42, 35), p(65, 50), p(42, 65))
        _icon_rounded_polygon(mask, play, 3.0 * s, clear)
    elif key == 'create':
        # Squad commander silhouette with a bold plus badge and clean separation halo.
        pygame.draw.circle(mask, white, (round(41 * s), round(31 * s)), round(14.5 * s))
        shoulders = []
        for i in range(17):
            angle = tau * 0.5 * (i / 16)
            shoulders.append(p(41 - 26 * cos(angle), 80 - 25 * sin(angle)))
        _icon_rounded_polygon(mask, shoulders, 4.5 * s, white)
        # Carve clean negative space behind the plus badge.
        _icon_capsule(mask, p(63, 62), p(85, 62), 9.5 * s, clear)
        _icon_capsule(mask, p(74, 51), p(74, 73), 9.5 * s, clear)
        _icon_capsule(mask, p(63, 62), p(85, 62), 5.0 * s, white)
        _icon_capsule(mask, p(74, 51), p(74, 73), 5.0 * s, white)
    elif key == 'join':
        # Rounded portal frame with a bold entry arrow.
        frame = (p(49, 18), p(78, 18), p(83, 23), p(83, 77), p(78, 82), p(49, 82))
        _icon_polyline(mask, frame, 5.2 * s, white)
        _icon_capsule(mask, p(16, 50), p(58, 50), 5.2 * s, white)
        _icon_polyline(mask, (p(44, 34), p(61, 50), p(44, 66)), 5.2 * s, white)
    elif key == 'modes':
        # Dynamic extraction sprinter leaning forward with speed trails.
        pygame.draw.circle(mask, white, (round(63 * s), round(22 * s)), round(9.5 * s))
        torso = (p(49, 34), p(60, 38), p(49, 57), p(39, 54))
        _icon_rounded_polygon(mask, torso, 3.8 * s, white)
        _icon_polyline(mask, (p(55, 39), p(69, 44), p(82, 37)), 4.2 * s, white)
        _icon_polyline(mask, (p(48, 38), p(35, 44), p(28, 53)), 4.0 * s, white)
        _icon_polyline(mask, (p(47, 56), p(63, 63), p(58, 83)), 4.8 * s, white)
        _icon_polyline(mask, (p(41, 56), p(30, 70), p(17, 76)), 4.6 * s, white)
        _icon_capsule(mask, p(12, 32), p(29, 32), 2.8 * s, white)
        _icon_capsule(mask, p(17, 43), p(27, 43), 2.5 * s, white)
    elif key == 'home':
        # Pitched roof silhouette with a centered doorway cutout.
        _icon_polyline(mask, (p(15, 50), p(50, 18), p(85, 50)), 5.2 * s, white)
        walls = (p(26, 45), p(50, 24), p(74, 45), p(74, 81), p(26, 81))
        _icon_rounded_polygon(mask, walls, 3.8 * s, white)
        door = (p(42, 86), p(42, 58), p(58, 58), p(58, 86))
        _icon_rounded_polygon(mask, door, 3.0 * s, clear)

    if tone == 'dark':
        top_rgb, bottom_rgb = (18, 46, 50), PAPER
        shadow_rgba, shadow_offset = (255, 236, 184, 70), (0, round(1.5 * s))
    else:
        top_rgb, bottom_rgb = (255, 245, 206), (207, 158, 84)
        shadow_rgba, shadow_offset = (4, 20, 24, 145), (round(1.5 * s), round(3.5 * s))

    gradient = pygame.Surface((1, canvas), pygame.SRCALPHA)
    for y in range(canvas):
        color = pygame.Color(*top_rgb).lerp(bottom_rgb, y / max(1, canvas - 1))
        gradient.set_at((0, y), color)
    ink = pygame.transform.scale(gradient, (canvas, canvas))
    ink.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    shadow = pygame.Surface((canvas, canvas), pygame.SRCALPHA)
    shadow.fill(shadow_rgba)
    shadow.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    composed = pygame.Surface((canvas, canvas), pygame.SRCALPHA)
    composed.blit(shadow, shadow_offset)
    composed.blit(ink, (0, 0))
    return pygame.transform.smoothscale(composed, (size, size))


def _draw_entrance_icon(key, box, *, tone='gold', max_size=26):
    target = config.SCR
    logical_size = min(max_size, box.w, box.h)
    if logical_size <= 0:
        return
    if isinstance(target, RenderSurface):
        pixels = pygame.Rect(target.rect(box))
        size = min(target.length(logical_size), pixels.w, pixels.h)
        if size <= 0:
            return
        icon = _entrance_icon_surface(key, size, tone=tone)
        target.blit_pixels(icon, icon.get_rect(center=pixels.center).topleft)
    else:
        icon = _entrance_icon_surface(key, logical_size, tone=tone)
        target.blit(icon, icon.get_rect(center=box.center).topleft)


_ENTRANCE_SHAFTS = (
    (0.18, 0.16, 0.025, 0.28, 0.4, 24),
    (0.44, 0.21, 0.030, 0.21, 1.9, 30),
    (0.68, 0.17, 0.022, 0.33, 3.6, 26),
    (0.86, 0.14, 0.020, 0.25, 5.1, 20),
)

_ENTRANCE_BUBBLES = (
    # (x_frac, y_phase, speed, radius, wobble_amp, wobble_freq, alpha)
    # Left reef & menu backdrop stream
    (0.03, 0.24, 0.048, 3, 7, 1.5, 130),
    (0.06, 0.12, 0.045, 4, 8, 1.4, 140),
    (0.08, 0.67, 0.056, 2, 6, 1.9, 120),
    (0.11, 0.58, 0.038, 6, 11, 1.1, 155),
    (0.14, 0.35, 0.051, 3, 7, 1.6, 130),
    (0.16, 0.84, 0.052, 2, 6, 1.8, 120),
    (0.19, 0.08, 0.042, 5, 10, 1.2, 145),
    (0.22, 0.51, 0.047, 3, 8, 1.5, 135),
    (0.24, 0.31, 0.041, 4, 9, 1.3, 140),
    (0.27, 0.78, 0.060, 2, 5, 2.0, 125),
    (0.28, 0.95, 0.046, 4, 8, 1.5, 135),
    (0.31, 0.14, 0.039, 5, 11, 1.1, 150),
    # Mid-left snorkel & deep water rising streams
    (0.32, 0.72, 0.049, 3, 7, 1.6, 135),
    (0.35, 0.43, 0.055, 2, 6, 1.8, 125),
    (0.38, 0.19, 0.035, 7, 12, 0.9, 160),
    (0.40, 0.62, 0.053, 3, 7, 1.7, 140),
    (0.42, 0.04, 0.044, 5, 9, 1.2, 155),
    (0.43, 0.28, 0.058, 2, 5, 2.1, 130),
    (0.45, 0.47, 0.055, 3, 6, 1.9, 135),
    (0.47, 0.82, 0.040, 6, 11, 1.0, 160),
    (0.49, 0.15, 0.050, 3, 8, 1.6, 135),
    (0.51, 0.89, 0.042, 4, 10, 1.2, 145),
    (0.54, 0.54, 0.061, 2, 6, 2.0, 125),
    (0.56, 0.26, 0.047, 4, 8, 1.5, 140),
    # Center-right ocean & giant whale zone
    (0.59, 0.71, 0.043, 5, 10, 1.2, 150),
    (0.62, 0.63, 0.036, 6, 11, 1.0, 160),
    (0.64, 0.18, 0.054, 3, 7, 1.7, 135),
    (0.67, 0.05, 0.058, 2, 5, 2.0, 125),
    (0.69, 0.49, 0.046, 4, 9, 1.4, 145),
    (0.71, 0.86, 0.039, 5, 11, 1.1, 150),
    (0.73, 0.41, 0.043, 4, 9, 1.3, 145),
    (0.76, 0.22, 0.057, 2, 6, 1.9, 125),
    (0.78, 0.77, 0.039, 6, 12, 1.1, 155),
    (0.80, 0.59, 0.052, 3, 7, 1.6, 135),
    # Right reef & deep trench streams
    (0.83, 0.16, 0.051, 3, 7, 1.7, 135),
    (0.85, 0.44, 0.037, 7, 13, 0.95, 165),
    (0.88, 0.52, 0.044, 4, 10, 1.2, 150),
    (0.90, 0.09, 0.056, 2, 6, 1.8, 130),
    (0.92, 0.69, 0.048, 3, 8, 1.5, 140),
    (0.93, 0.88, 0.037, 6, 13, 0.95, 160),
    (0.96, 0.33, 0.054, 3, 6, 1.8, 135),
    (0.98, 0.61, 0.045, 4, 8, 1.4, 145),
)

_ENTRANCE_MOTES = (
    # (x_frac, y_frac, drift_x, drift_y, speed_x, speed_y, phase, radius, is_gold)
    (0.14, 0.22, 0.025, 0.020, 0.31, 0.43, 0.2, 5, True),
    (0.29, 0.38, 0.030, 0.025, 0.27, 0.37, 1.4, 4, False),
    (0.41, 0.16, 0.022, 0.018, 0.35, 0.29, 2.7, 6, False),
    (0.48, 0.64, 0.028, 0.022, 0.24, 0.41, 3.8, 5, True),
    (0.55, 0.32, 0.026, 0.020, 0.33, 0.31, 4.9, 4, False),
    (0.63, 0.78, 0.032, 0.024, 0.22, 0.36, 0.9, 6, True),
    (0.71, 0.25, 0.024, 0.019, 0.29, 0.44, 2.1, 5, False),
    (0.79, 0.56, 0.027, 0.023, 0.36, 0.28, 3.3, 4, True),
    (0.86, 0.34, 0.021, 0.020, 0.26, 0.39, 4.5, 6, False),
    (0.91, 0.72, 0.029, 0.021, 0.32, 0.34, 5.7, 5, True),
    (0.35, 0.82, 0.024, 0.018, 0.28, 0.42, 1.8, 4, False),
    (0.60, 0.48, 0.020, 0.022, 0.34, 0.27, 5.2, 5, True),
    (0.82, 0.15, 0.023, 0.017, 0.30, 0.35, 0.6, 4, False),
    (0.21, 0.74, 0.026, 0.019, 0.25, 0.38, 2.9, 5, False),
)

_ENTRANCE_HOVER = {}


@lru_cache(maxsize=16)
def _bubble_sprite(radius):
    diameter = max(6, radius * 2 + 2)
    canvas = diameter * 3
    c = canvas // 2
    r = max(3, int(radius * 3))
    surf = pygame.Surface((canvas, canvas), pygame.SRCALPHA)
    pygame.draw.circle(surf, (155, 238, 250, 52), (c, c), r)
    pygame.draw.circle(surf, (215, 250, 255, 220), (c, c), r, max(2, round(r * 0.28)))
    hi_r = max(2, round(r * 0.30))
    pygame.draw.circle(surf, (250, 255, 255, 250), (c - round(r * 0.33), c - round(r * 0.33)), hi_r)
    pygame.draw.circle(surf, (185, 244, 255, 160), (c + round(r * 0.32), c + round(r * 0.36)), max(1, hi_r // 2))
    return pygame.transform.smoothscale(surf, (diameter, diameter))


@lru_cache(maxsize=16)
def _mote_sprite(is_gold, radius):
    diameter = max(8, radius * 4)
    surf = pygame.Surface((diameter, diameter), pygame.SRCALPHA)
    c = diameter / 2.0
    rgb = (255, 224, 150) if is_gold else (130, 242, 234)
    for ring in range(diameter // 2, 0, -1):
        frac = 1.0 - (ring / (diameter / 2.0))
        alpha = int(215 * (frac ** 2.1))
        if alpha > 0:
            pygame.draw.circle(surf, (*rgb, alpha), (round(c), round(c)), ring)
    return surf


@lru_cache(maxsize=8)
def _light_shaft_sprite(width, height):
    # Render a compact slanted caustic beam and smoothscale once per viewport size.
    w = max(48, width // 4)
    h = max(64, height // 4)
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    slant = w * 0.28
    for y in range(h):
        yf = y / max(1, h - 1)
        v_fade = (1.0 - yf) ** 1.35 * min(1.0, yf * 6.0 + 0.35)
        cx = w * 0.36 + slant * yf
        half_w = w * (0.18 + 0.24 * yf)
        left = max(0, int(cx - half_w))
        right = min(w - 1, int(cx + half_w))
        for x in range(left, right + 1):
            xf = abs(x - cx) / max(1.0, half_w)
            h_fade = max(0.0, 1.0 - xf * xf) ** 1.8
            alpha = int(255 * v_fade * h_fade)
            if alpha > 0:
                surf.set_at((x, y), (138, 235, 240, alpha))
    return pygame.transform.smoothscale(surf, (width, height))


@lru_cache(maxsize=8)
def _sheen_sprite(width, height):
    surf = pygame.Surface((max(4, width), max(4, height)), pygame.SRCALPHA)
    w, h = surf.get_size()
    band = max(4.0, w * 0.36)
    for y in range(h):
        cx = w * 0.5 + (h * 0.5 - y) * 0.45
        left = max(0, int(cx - band))
        right = min(w - 1, int(cx + band))
        for x in range(left, right + 1):
            d = abs(x - cx) / band
            alpha = int(105 * (max(0.0, 1.0 - d * d) ** 2))
            if alpha > 0:
                surf.set_at((x, y), (255, 245, 208, alpha))
    return surf


def _draw_entrance_atmosphere(target, rendered, size):
    t = pygame.time.get_ticks() / 1000.0
    width, height = size
    ox, oy = target.offset if rendered else (0, 0)
    scale = target.scale if rendered else 1.0
    blit = target.blit_pixels if rendered else target.blit

    # 1. Gently swaying underwater caustic light shafts.
    shaft_h = max(120, int(height * 0.88))
    for x_frac, w_frac, sway, speed, phase, max_alpha in _ENTRANCE_SHAFTS:
        shaft_w = max(80, int(width * w_frac))
        shaft = _light_shaft_sprite(shaft_w, shaft_h)
        pulse = 0.55 + 0.45 * sin(t * speed + phase)
        shaft.set_alpha(int(max_alpha * pulse))
        sx = ox + int((x_frac + sway * sin(t * speed * 0.8 + phase)) * width) - shaft_w // 2
        blit(shaft, (sx, oy))

    # 2. Rising translucent bubbles with gentle sinusoidal wobble.
    for x_frac, y_phase, speed, radius, wobble_amp, wobble_freq, alpha in _ENTRANCE_BUBBLES:
        progress = (y_phase + t * speed) % 1.0
        # Fade smoothly near the bottom spawn and top surface.
        edge_fade = min(1.0, progress * 6.0) * min(1.0, (1.0 - progress) * 5.0)
        if edge_fade <= 0.02:
            continue
        r_px = max(2, round(radius * scale))
        sprite = _bubble_sprite(r_px)
        sprite.set_alpha(min(255, int(alpha * 1.35 * edge_fade)))
        bx = ox + int(x_frac * width + sin(t * wobble_freq + y_phase * tau) * wobble_amp * scale)
        by = oy + int((1.04 - progress * 1.08) * height)
        blit(sprite, (bx - sprite.get_width() // 2, by - sprite.get_height() // 2))

    # 3. Bioluminescent drifting plankton motes.
    for x_frac, y_frac, dx, dy, sx, sy, phase, radius, is_gold in _ENTRANCE_MOTES:
        twinkle = 0.25 + 0.75 * (0.5 + 0.5 * sin(t * (sx + sy) * 2.2 + phase)) ** 1.5
        r_px = max(2, round(radius * scale))
        sprite = _mote_sprite(is_gold, r_px)
        sprite.set_alpha(int(175 * twinkle))
        mx = ox + int((x_frac + dx * sin(t * sx + phase)) * width)
        my = oy + int((y_frac + dy * cos(t * sy + phase * 1.3)) * height)
        blit(sprite, (mx - sprite.get_width() // 2, my - sprite.get_height() // 2))


def _draw_title_shimmer(target, rendered, title, topleft):
    # Periodic subtle golden gleam gliding across the title every 6 seconds.
    cycle = (pygame.time.get_ticks() / 1000.0) % 6.0
    if cycle > 1.35:
        return
    progress = cycle / 1.35
    tw, th = title.get_size()
    if tw <= 0 or th <= 0:
        return
    band_w = max(36, tw // 3)
    sheen = _sheen_sprite(band_w, th)
    gleam = pygame.Surface((tw, th), pygame.SRCALPHA)
    sx = int(-band_w + (tw + band_w) * progress)
    gleam.blit(sheen, (sx, 0))
    # Mask the gleam strictly to the title's opaque silhouette.
    gleam.blit(title, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    gleam.set_alpha(150)
    (target.blit_pixels if rendered else target.blit)(gleam, topleft)


def _button_hover_progress(key, hovered):
    now = pygame.time.get_ticks()
    prev, last_ms = _ENTRANCE_HOVER.get(key, (0.0, now))
    dt = max(0.0, min(0.1, (now - last_ms) / 1000.0))
    step = dt / 0.13
    value = min(1.0, prev + step) if hovered else max(0.0, prev - step)
    _ENTRANCE_HOVER[key] = (value, now)
    return value


def _draw_entrance_button(game, key, rect, *, animate=False):
    if key == 'quit':
        _hold_button(game, rect, _ENTRANCE_LABELS[key], hint='Esc')
        return
    if key == 'keys':
        _button(game, rect, _ENTRANCE_LABELS[key], hint='K',
                min_keycap_width=keycaps.key_width('Esc', 13))
        return
    hover = rect.collidepoint(game.cursor_pos)
    progress = _button_hover_progress(key, hover) if animate else (1.0 if hover else 0.0)
    t = pygame.time.get_ticks() / 1000.0 if animate else 0.0
    draw_rect = rect.move(round(5 * progress), 0) if animate and progress > 0 else rect
    if animate and key == 'single':
        breath = 0.5 + 0.5 * sin(t * 2.4)
        base_accent = tuple(round(a + (b - a) * breath) for a, b in zip((206, 166, 94), (255, 224, 142)))
    else:
        base_accent = (244, 200, 116) if key == 'single' else _HOME_BRASS
    hover_accent = (255, 226, 146)
    accent = tuple(round(a + (b - a) * progress) for a, b in zip(base_accent, hover_accent))
    fill = tuple(round(a + (b - a) * progress) for a, b in zip((7, 41, 43), (17, 78, 74)))
    radius = min(11, draw_rect.h // 4)
    game._draw_panel(*draw_rect, accent=accent, fill=fill, r=radius, alpha=249)
    if animate and (key == 'single' or progress > 0.05):
        cycle = (t % 4.6) / 1.05
        if key == 'single' and cycle < 1.0:
            target = config.SCR
            rendered = isinstance(target, RenderSurface)
            area = pygame.Rect(target.rect(draw_rect)) if rendered else draw_rect.copy()
            inner = area.inflate(-4, -4)
            if inner.w > 8 and inner.h > 8:
                band_w = max(24, inner.w // 3)
                sheen = _sheen_sprite(band_w, inner.h)
                sheen.set_alpha(95)
                clip_surface = target.surface if rendered else target
                old_clip = clip_surface.get_clip()
                clip_surface.set_clip(inner.clip(old_clip))
                sx = inner.x - band_w + int((inner.w + band_w) * cycle)
                (target.blit_pixels if rendered else target.blit)(sheen, (sx, inner.y))
                clip_surface.set_clip(old_clip)
    label = draw_rect.inflate(-18, -4)
    icon_box = pygame.Rect(label.x, label.y, 26, label.h)
    if animate and progress > 0.01:
        icon_box.x += round(2 * progress)
    _draw_entrance_icon(key, icon_box)
    label.x += 34
    label.w -= 34
    if not game.mobile_web:
        cap_width = 22
        cap = pygame.Rect(label.right - cap_width, draw_rect.y, cap_width, draw_rect.h)
        hint = pygame.key.name(ENTRANCE_SHORTCUTS[key]).upper()
        keycaps.draw_keycap(config.SCR, hint, cap, size=18)
        label.w -= cap_width + 6
    _text(game, _ENTRANCE_LABELS[key], label, font=game.font_entrance, color=_HOME_GOLD, center_ink_y=True)


@lru_cache(maxsize=8)
def _entry_qr_surface(modules, available):
    rows = modules.splitlines()
    # Integer scaling keeps every module and the quiet zone sharp.
    step = max(1, available // len(rows))
    image = pygame.Surface((len(rows) * step, len(rows) * step))
    image.fill('white')
    for y, row in enumerate(rows):
        for x, value in enumerate(row):
            if value == '1':
                pygame.draw.rect(image, 'black', (x * step, y * step, step, step))
    return image


def _draw_web_entry(game, rect, url, modules, web_version):
    hovered = rect.collidepoint(game.cursor_pos)
    fill = (14, 68, 64) if hovered else (7, 41, 43)
    accent = _HOME_GOLD if hovered else _HOME_BRASS
    game._draw_panel(*rect, accent=accent, fill=fill, r=8, alpha=222 if hovered else 154)
    text = rect.inflate(-12, -8)
    if modules:
        target = config.SCR
        size = rect.h - 12
        landscape = config.SCREEN_WIDTH >= config.SCREEN_HEIGHT
        code_left = text.right - size if landscape else text.left
        box = pygame.Rect(code_left, rect.top + 6, size, size)
        if not landscape:
            text.x += size + 8
        text.w -= size + 8
        rendered = isinstance(target, RenderSurface)
        if rendered:
            box = pygame.Rect(target.rect(box))
        code = _entry_qr_surface(modules, box.w)
        (target.blit_pixels if rendered else target.blit)(code, code.get_rect(center=box.center).topleft)
    align = 'left' if modules else 'center'
    block_h = 13 + 2 + 18 + (20 if web_version else 0)
    title = pygame.Rect(text.left, text.centery - block_h // 2, text.w, 13)
    _text(game, '手机游戏入口', title, font=game.font_home_hint, color=_HOME_GOLD, align=align)
    font = game.font_web_entry
    version_text = f'Web {web_version}' if web_version else ''
    text_width = max(font.size(url)[0], font.size(version_text)[0]) if version_text else font.size(url)[0]
    width = min(text.w, text_width + 14)
    capsule = pygame.Rect(text.left, title.bottom + 2, width, 18)
    if not modules:
        capsule.centerx = text.centerx
    game._draw_panel(*capsule, accent=accent, fill=(5, 29, 32), r=capsule.h // 2, alpha=234)
    _text(game, url, capsule.inflate(-14, -4), font=font, color=INK, align='left')
    if version_text:
        badge = pygame.Rect(text.left, capsule.bottom + 4, width, 16)
        if not modules:
            badge.centerx = text.centerx
        game._draw_panel(*badge, accent=(111, 245, 221), fill=(36, 108, 133), r=badge.h // 2, alpha=245)
        _text(game, version_text, badge.inflate(-14, -2), font=font,
              color=(228, 255, 249), align='left')


def _draw_entrances(game, detail, entry_url, entry_qr, can_create, web_version):
    _draw_entrance_scene(web=game.web, animate=True)
    rects = entrance_rects(can_create=can_create, show_web=bool(entry_url), entry_qr=entry_qr, web_version=web_version)
    for key, rect in rects.items():
        if key == 'web':
            _draw_web_entry(game, rect, entry_url, entry_qr, web_version)
        else:
            _draw_entrance_button(game, key, rect, animate=True)
    if detail:
        row = pygame.Rect(12, config.SCREEN_HEIGHT - 24, config.SCREEN_WIDTH - 24, 20)
        top = row.top
        width = min(row.w, game.font_home_hint.size(detail)[0] + 22)
        rect = pygame.Rect(0, top, width, 20)
        rect.centerx = row.centerx
        if 'web' in rects and rect.colliderect(rects['web']):
            rect.bottom = (rects['single'].top if config.SCREEN_WIDTH < config.SCREEN_HEIGHT
                           else rects['web'].top) - 6
        game._draw_panel(*rect, accent=(244, 231, 202), fill=(226, 211, 179),
                         r=rect.h // 2, alpha=224)
        _text(game, detail, rect.inflate(-16, -2), font=game.font_home_hint,
              color=(64, 49, 26), align='center')


def draw_home_art(game):
    game._draw_scrim(70 if game.web else 96)
    title, poster, _ = _home_boxes()
    elapsed = pygame.time.get_ticks()
    title_float = (1 - cos(tau * (elapsed % 4800) / 4800)) / 2
    title.y += round(title.h * 0.035 * title_float)
    if game.title_image is None:
        _text(game, '海洋生物入侵', title, font=game.font_large, align='center')
    else:
        _art(game.title_image, title)
    bosses = pygame.Rect(0, poster.y, round(poster.w * 0.88), round((poster.h * 83 // 100) * 0.88))
    bosses.centerx = poster.centerx
    target = config.SCR
    rendered = isinstance(target, RenderSurface)
    if rendered:
        bosses = pygame.Rect(target.rect(bosses))
    if bosses.w > 0 and bosses.h > 0:
        sprites = tuple(_boss_art(level) for level in range(1, len(BOSS_POSTER) + 1))
        layer = _boss_poster(bosses.w, bosses.h, sprites)
        bounds = layer.get_rect(topleft=bosses.topleft)
        breath = (1 - cos(tau * (elapsed % 7200) / 7200)) / 2
        inset = 0.05 * (1 - breath)
        # Round the inset once per axis so opposite edges move symmetrically.
        frame = bounds.inflate(-2 * round(bounds.w * inset), -2 * round(bounds.h * inset))
        image = layer if frame.size == bounds.size else pygame.transform.smoothscale(layer, frame.size)
        if rendered:
            target.blit_pixels(image, frame.topleft)
        else:
            target.blit(image, frame.topleft)
    team = ('player_fire', 'player_ice', 'player1', 'player_water', 'player_radiation')
    cell = poster.w * 10 // 100
    team_left = poster.centerx - cell * len(team) // 2
    team_height = poster.h * 24 // 100
    for index, key in enumerate(team):
        height = team_height if key == 'player1' else team_height * 80 // 100
        bottom = poster.bottom - abs(index - 2) * team_height // 12
        rect = pygame.Rect(team_left + index * cell, bottom - height, cell, height)
        step_ms = 240 if key == 'player1' else 360
        step = (elapsed + index * 80) // step_ms
        _art(animation.frame(f'{key}_run', step) or animation.frame(f'{key}_back', 0), rect)


def draw_home(game, *, entrances=False, detail='', entry_url='', entry_qr='', can_create=True, web_version=''):
    if entrances:
        _draw_entrances(game, detail, entry_url, entry_qr, can_create, web_version)
        return
    draw_home_art(game)
    rects = home_rects()
    if game.web:
        actions = _home_boxes()[2].inflate(14, 12)
        actions.h += HOLD_HINT_SPACE
        _panel(game, actions, fill=PAPER, radius=12)
    for key, label, shortcut in HOME_ACTIONS:
        keycap_width = keycaps.key_width('Esc', 13) if key == 'keys' else 18
        _button(game, rects[key], label, primary=key == 'easy', hint=pygame.key.name(shortcut).upper(),
                min_keycap_width=keycap_width)
    _hold_button(game, rects['quit'], _ENTRANCE_LABELS['quit'], hint='Esc')

def _room_panel_rect():
    frame = _entrance_frame()
    if frame.w >= frame.h:
        return pygame.Rect(frame.left + frame.w * 2 // 100, frame.top + frame.h * 25 // 100,
                           frame.w * 36 // 100, frame.h * 72 // 100)
    footer = max(16, config.WEB_SAFE_INSETS[3] + 10)
    return pygame.Rect(16, min(frame.h * 64 // 100, frame.h - footer - 386), frame.w - 32, 386)


def room_action_rects(count, *, hold_last=False):
    panel = _room_panel_rect()
    left, right = panel.left + 14, panel.right - 14
    columns = 3 if count > 5 and panel.h < 340 else 2
    rows = (count + columns - 2) // columns + 1
    gap = 7
    footer = HOLD_HINT_SPACE + 6 if hold_last else 14
    height = min(46, max(24, (panel.h - 136 - footer - (rows - 1) * gap) // rows))
    bottom = panel.bottom - footer
    top = bottom - rows * height - (rows - 1) * gap
    width = (right - left - (columns - 1) * gap) // columns
    rects = [pygame.Rect(left + index % columns * (width + gap), top + index // columns * (height + gap),
                         width, height) for index in range(count - 1)]
    rects.append(pygame.Rect(left, bottom - height, width if hold_last else right - left, height))
    return rects


def draw_room(game, rows, rects, status, invite, *, title='联机房间', hold_last=False):
    if bitmap_ui.evacuation_menu.get():
        from .modes.run_gun.menu import draw_room_backdrop

        draw_room_backdrop()
    else:
        _draw_entrance_scene(web=game.web)
    panel = _room_panel_rect()
    gold, rim = _HOME_GOLD, _HOME_BRASS
    game._draw_panel(*panel, accent=rim, fill=(4, 29, 33), r=12, alpha=255)
    heading = pygame.Rect(panel.left + 14, panel.top + 11, panel.w - 28, 37)
    code = invite.rsplit('?room=', 1)[-1].split('&', 1)[0]
    title_rect = heading.copy()
    if len(code) == 4 and code.isascii() and code.isdigit():
        code_label = f'房间码  {code}'
        code_width = min(heading.w // 2, game.font_tiny.size(code_label)[0] + 4)
        code_rect = pygame.Rect(heading.right - code_width, heading.y, code_width, heading.h)
        _text(game, code_label, code_rect, font=game.font_tiny, color=gold, align='right')
        title_rect.w -= code_width + 6
    _text(game, title, title_rect, font=game.font_heading, color=gold)
    bitmap_ui.dialog_rule(config.SCR, rim, heading.bottomleft, heading.bottomright)

    lines = []
    max_chars = max(1, heading.w // max(1, game.font_tiny.size('房')[0]))
    for line in status.splitlines():
        lines.extend(wrap(line, max_chars) if game.font_tiny.size(line)[0] > heading.w else (line,))
    show_invite = bool(invite and invite != code)
    status_top = heading.bottom + 7
    line_height = min(22, (rects[0].top - status_top - 6) // max(1, len(lines) + show_invite))
    text_row = pygame.Rect(heading.x, status_top, heading.w, line_height)
    for line in lines:
        _text(game, line, text_row, font=game.font_tiny)
        text_row.y += line_height
    copy_rect = None
    if show_invite:
        copy_rect = pygame.Rect(text_row.right - 53, text_row.y, 53, text_row.h)
        link_rect = pygame.Rect(text_row.x, text_row.y, text_row.w - 59, text_row.h)
        _text(game, link_preview(invite, game.font_home_hint, link_rect.w),
              link_rect, font=game.font_home_hint, color=gold)
        _button(game, copy_rect, '复制', font=game.font_tiny)

    for (label, action), rect, key in zip(rows, rects, room_shortcuts(len(rows))):
        hint = ('Esc' if key == pygame.K_ESCAPE else pygame.key.name(key)) if game.desktop_controls else ''
        if hold_last and key == pygame.K_ESCAPE:
            _hold_button(game, rect, label, hint=hint, font=game.font_tiny)
        else:
            _button(game, rect, label, primary=label == '开始对局', style='disabled' if action is None else None,
                    hint=hint, font=game.font_tiny)
    return copy_rect


def campaign_rects(game):
    w, h = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
    safe_left, safe_top, safe_right, safe_bottom = config.WEB_SAFE_INSETS
    landscape = config.MOBILE_LANDSCAPE_VIEW
    margin, gap = (24, 8) if landscape else (16, 7)
    left = safe_left + margin
    right = w - safe_right - margin
    inner = right - left
    home_x = left if game.desktop_controls else max(left, 66)
    rects = {'home': pygame.Rect(home_x, safe_top + 12, 108, 40)}
    grid_top = safe_top + 64
    if game.on_return_home is not None:
        width = (inner - gap * 3) // 4
        if landscape:
            width = min(100, width)
        tabs_left = right - width * 4 - gap * 3
        top, height = (safe_top + 12, 40) if landscape else (safe_top + 58, 46)
        for index, (key, _, _) in enumerate(CAMPAIGN_OPTIONS):
            rects[key] = pygame.Rect(tabs_left + index * (width + gap), top, width, height)
        if not landscape:
            grid_top = top + height + 10
    area = pygame.Rect(left, grid_top, inner, h - grid_top - safe_bottom - margin)
    if landscape:
        grid = area.copy()
        grid.w = (area.w - gap) * 65 // 100
        detail = pygame.Rect(grid.right + gap, area.y, area.right - grid.right - gap, area.h)
    else:
        detail = area.copy()
        detail.h = min(260, area.h * 46 // 100)
        grid = pygame.Rect(area.x, detail.bottom + gap, area.w, area.bottom - detail.bottom - gap)
    rects['detail'] = detail
    rects['start'] = pygame.Rect(detail.x + 12, detail.bottom - 45, detail.w - 24, 36)
    tile_w = (grid.w - gap * 2) // 3
    tile_h = (grid.h - gap * 3) // 4
    for index in range(len(config.LEVEL_CONFIGS)):
        row, col = divmod(index, 3)
        rects[f'level:{index + 1}'] = pygame.Rect(grid.x + col * (tile_w + gap),
                                                 grid.y + row * (tile_h + gap), tile_w, tile_h)
    return rects


@lru_cache(maxsize=24)
def _chapter_scene(atlas, level, size, dark):
    if level == 10:
        image = atlas
        w, h = image.get_size()
    else:
        w, h = atlas.get_width() // 4, atlas.get_height() // 3
        row, col = divmod(level - 1, 4)
        image = atlas.subsurface((col * w, row * h, w, h))
    dest_w, dest_h = size
    crop_w = min(w, max(1, round(h * dest_w / dest_h)))
    crop_h = min(h, max(1, round(w * dest_h / dest_w)))
    crop = pygame.Rect(0, 0, crop_w, crop_h)
    crop.center = image.get_rect().center
    return _shade_menu_scene(pygame.transform.smoothscale(image.subsurface(crop), size), dark)


def _shade_menu_scene(result, dark):
    size = result.get_size()
    dest_w, dest_h = size
    shade = pygame.Surface(size, pygame.SRCALPHA)
    for y in range(dest_h):
        weight = min(1, max(0, (y / max(1, dest_h - 1) - .38) / .62))
        pygame.draw.line(shade, (*PAPER, round(35 + weight * dark)), (0, y), (dest_w - 1, y))
    result.blit(shade, (0, 0))
    return result


def _scene(rect, level, darkness):
    atlas = image_asset('ui/temple-orochi.png' if level == 10 else 'ui/chapter_scenes.png')
    if atlas is not None and rect.w > 0 and rect.h > 0:
        target = config.SCR
        if isinstance(target, RenderSurface):
            size = (target.length(rect.w), target.length(rect.h))
            target.blit_pixels(_chapter_scene(atlas, level, size, darkness), target.point(rect.topleft))
        else:
            _blit(_chapter_scene(atlas, level, rect.size, darkness), rect)


def draw_campaign(game):
    rects = campaign_rects(game)
    w = config.SCREEN_WIDTH
    _draw_entrance_scene(title_visible=False)
    game._draw_scrim(177, PAPER)
    home = rects['home']
    _button(game, home, '返回首页', hint='Esc', style='ghost', font=game.font_tiny)
    right = (rects['easy'].left - 8 if 'easy' in rects and config.MOBILE_LANDSCAPE_VIEW
             else w - config.WEB_SAFE_INSETS[2] - 16)
    title = pygame.Rect(home.right + 14, home.y, min(124, right - home.right - 14), home.h)
    _text(game, '战役选关', title, font=game.font_heading, color=GOLD)
    if not game.mobile_web:
        hint = pygame.Rect(title.right + 6, home.y, right - title.right - 6, home.h)
        keycaps.draw_key_hints(config.SCR, hint, keycaps.MOVEMENT_KEYS)
    if 'easy' in rects:
        for key, label, shortcut in CAMPAIGN_OPTIONS:
            _button(game, rects[key], label, active=key == game.selected_difficulty,
                    hint=pygame.key.name(shortcut), font=game.font_tiny)
    for level, info in enumerate(config.LEVEL_CONFIGS, 1):
        tile = rects[f'level:{level}']
        selected = level == game.selected_level
        _panel(game, tile, selected=selected)
        _scene(tile.inflate(-4, -4), level, 208)
        if level == 12:
            _art(_boss_art(level), pygame.Rect(tile.x + 8, tile.y + 12, tile.w - 16, tile.h - 34))
        number = pygame.Rect(tile.x + 8, tile.y + 5, 28, 20)
        if selected:
            Draw.rect(config.SCR, GOLD, tile, width=2, border_radius=8)
            Draw.rect(config.SCR, GOLD, number, border_radius=4)
        else:
            _panel(game, number, fill=PAPER, radius=4)
        _text(game, f'{level:02}', number, font=game.font_countdown,
              color=PAPER if selected else GOLD, align='center')
        _text(game, info['title'], pygame.Rect(tile.x + 8, tile.bottom - 25, tile.w - 16, 21),
              font=game.font_tiny)
    level = game.selected_level
    info = config.LEVEL_CONFIGS[level - 1]
    detail = rects['detail']
    _panel(game, detail, edge=BRASS, fill=PAPER, radius=12)
    _scene(detail.inflate(-4, -4), level, 215)
    heading = pygame.Rect(detail.x + 8, detail.y + 6, detail.w - 16, 56)
    if not config.MOBILE_LANDSCAPE_VIEW and level != 12:
        heading.w = detail.w // 2 - 14
    _panel(game, heading, fill=PAPER, radius=6, alpha=235)
    left = heading.x + 5
    _text(game, f'第 {level} 关', pygame.Rect(left, detail.y + 9, heading.w - 10, 18),
          font=game.font_tiny, color=GOLD)
    _text(game, info['title'], pygame.Rect(left, detail.y + 29, heading.w - 10, 31),
          font=game.font_heading, color=GOLD)
    if config.MOBILE_LANDSCAPE_VIEW or level == 12:
        art = pygame.Rect(left, detail.y + 64, detail.w - 26, detail.h - 159)
    else:
        art = pygame.Rect(detail.centerx - 10, detail.y + 20, detail.w // 2 - 8, detail.h - 91)
    _art(_boss_art(level), art)
    boss = config.BOSS_DEFS[info['boss_idx']]['name']
    reward = config.CAMPAIGN_REWARDS[level - 1]
    Draw.line(config.SCR, EDGE, (left, detail.bottom - 91), (detail.right - 13, detail.bottom - 91))
    label_width = detail.w - 26 if config.MOBILE_LANDSCAPE_VIEW else detail.w // 2 + 4
    _text(game, f'首领  {boss}', pygame.Rect(left, detail.bottom - 87, label_width, 20),
          font=game.font_tiny, color=INK)
    if reward:
        _text(game, f'奖励  {reward} 金币', pygame.Rect(left, detail.bottom - 67, label_width, 18),
              font=game.font_tiny, color=GOLD)
    _button(game, rects['start'], '出击', primary=True, hint='Enter')


def shop_rects(game):
    w, h = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
    left, top, right, bottom = (max(12, inset) for inset in config.WEB_SAFE_INSETS)
    safe = pygame.Rect(left, top, w - left - right, h - top - bottom)
    wide = config.MOBILE_LANDSCAPE_VIEW
    panel = pygame.Rect(0, 0, min(920, safe.w), min(518 if wide else 960, safe.h))
    panel.center = safe.center
    field = pygame.Rect(panel.left + 13, panel.top + 53, panel.w - 26, panel.h - 66)
    shelf_heading_h = 25
    if wide:
        side_w = max(217, field.w * 32 // 100)
        feature = pygame.Rect(field.right - side_w, field.top + shelf_heading_h,
                              side_w, field.h - shelf_heading_h)
        field.width -= side_w + 11
    else:
        detail_h = min(230, max(142, field.h * 26 // 100))
        feature = pygame.Rect(field.left, field.bottom - detail_h, field.w, detail_h)
        field.height -= detail_h + 8
    close = pygame.Rect(panel.right - 98, panel.y + 9, 85, 35)
    damage_x = panel.x + 178
    if wide:
        damage_w = min(176, max(130, (close.x - damage_x - 16) // 2))
        damage = pygame.Rect(damage_x, panel.y + 5, damage_w, 42)
        submarine_buy = pygame.Rect(damage.right + 8, panel.y + 5, min(198, close.x - damage.right - 16), 42)
    else:
        damage = pygame.Rect(damage_x, panel.y + 5, min(172, close.x - damage_x - 8), 42)
        submarine_buy = pygame.Rect(field.x, field.y, field.w, 42)
        field.y += 48
        field.height -= 48
    rects = {'panel': panel, 'feature': feature, 'close': close,
             'damage_upgrade': damage, 'submarine_buy': submarine_buy}
    gap, columns = 6, 4 if wide else 2
    equipment_h = (field.h - 8) * 47 // 100
    shelves = ((field.y, equipment_h), (field.y + equipment_h + 8, field.h - equipment_h - 8))
    width = (field.w - (columns - 1) * gap) // columns
    for (shelf_y, shelf_h), (category, _, keys, _) in zip(shelves, SHOP_SHELVES):
        top = shelf_y + shelf_heading_h
        height = (shelf_h - shelf_heading_h - (4 // columns - 1) * gap) // (4 // columns)
        if category == 'character' and getattr(game, 'lan', None) is not None:
            rects['character:fisher'] = pygame.Rect(field.right - 120, top - 24, 120, 23)
        for index, key in enumerate(keys):
            row, col = divmod(index, columns)
            tile = pygame.Rect(field.x + col * (width + gap), top + row * (height + gap), width, height)
            if category == 'weapon':
                price, action, selected = game._weapon_upgrade_cost(key), 'upgrade', game.shop_weapon
            else:
                price, action, selected = game._character_upgrade_cost(key), 'character_upgrade', game.shop_character
            if price is not None:
                rects[f'{action}:{key}'] = pygame.Rect(tile.right - 61, tile.y + 4, 57, 22)
                if category == game.shop_category and selected == key:
                    rects[f'{action}_detail:{key}'] = pygame.Rect(feature.x + 9, feature.bottom - 37,
                                                                feature.w - 18, 30)
            rects[f'{category}:{key}'] = tile
    return rects


def _shop_status(game, key, characters):
    player = game.player
    if characters:
        cost = game._character_cost(config.CHARACTER_DEFS[key])
        owned, equipped = key in player.owned_characters, key == player.character
    else:
        cost = game._weapon_cost(key)
        owned, equipped = key in player.owned_weapons, key == player.current_weapon
    if equipped:
        return '已装备'
    if owned:
        return '已购'
    return f'{cost} 金币'


def _draw_skills(game, key, rect):
    if rect.h < 18:
        return
    skills = SKILL_DESCRIPTIONS[key]
    columns = 2 if rect.w >= 310 else 1
    rows = (len(skills) + columns - 1) // columns
    width = (rect.w - (columns - 1) * 6) // columns
    pitch = min(55, rect.h // rows)
    for index, (name, action, description) in enumerate(skills):
        row, column = divmod(index, columns)
        card = pygame.Rect(rect.x + column * (width + 6), rect.y + row * pitch, width, max(1, pitch - 4))
        _panel(game, card, radius=5)
        thumb = pygame.Rect(card.x + 3, card.y + 2, min(37, width // 4), card.h - 4)
        _art(animation.frame(f'player_{key}_{action}', 2), thumb)
        text_x = thumb.right + 3
        text_w = card.right - text_x - 3
        if card.h < 25:
            _text(game, name + ' · ' + description, pygame.Rect(text_x, card.y, text_w, card.h),
                  font=game.font_tiny, color=SIGNAL)
        else:
            _text(game, name, pygame.Rect(text_x, card.y + 2, text_w, 15), font=game.font_tiny, color=GOLD)
            lines = wrap(description, width=max(1, text_w // game.font_tiny.size('技')[0]))
            available = (card.h - 17) // 14
            for line_index, line in enumerate(lines if len(lines) <= available else [description]):
                _text(game, line, pygame.Rect(text_x, card.y + 17 + line_index * 14, text_w, 14),
                      font=game.font_tiny, color=MUTED)


def _shop_weapon_art(key):
    path = _WEAPON_ASSETS[key]
    filename = path.rsplit('/', 1)[1]
    # Keep the same weapon design in the shop at every quality setting.
    return (image_asset(f'ui/weapon_showcase/{filename}', shared_art=True)
            or image_asset(path, shared_art=True))


def _draw_damage_upgrade(game, rect, coin):
    cost = config.DAMAGE_UPGRADE_COST
    affordable = game.player.gold >= cost
    hover = affordable and rect.collidepoint(game.cursor_pos)
    fill, edge, _ = button_colors('normal', highlighted=hover)
    _panel(game, rect, fill=fill, edge=edge, radius=7, alpha=255)

    action_x = rect.centerx - 2
    action = pygame.Rect(action_x, rect.y + 4, rect.right - action_x - 4, rect.h - 8)
    label_x = rect.x + 11
    if game.desktop_controls:
        keycaps.draw_keycap(config.SCR, 'Q', pygame.Rect(rect.x + 4, rect.y + 4, 18, 17))
        label_x = rect.x + 25
    label_w = action.x - label_x - 4
    _text(game, '全伤害', pygame.Rect(label_x, rect.y + 3, label_w, 18), font=game.font_home_hint, color=GOLD)
    _text(game, f'+{game.damage_bonus_percent}%', pygame.Rect(label_x, rect.y + 18, label_w, 22), color=SIGNAL)

    fill, edge, color = button_colors('selected' if affordable else 'ghost', highlighted=hover)
    _panel(game, action, fill=fill, edge=edge, radius=5, alpha=255)
    _text(game, f'加强 +{config.DAMAGE_UPGRADE_PERCENT}%',
          pygame.Rect(action.x + 4, action.y + 1, action.w - 8, 17),
          font=game.font_home_hint, color=color, align='center')
    amount = str(cost)
    amount_w = game.font_home_hint.size(amount)[0]
    price_x = action.centerx - (amount_w + 18) // 2
    _art(coin, pygame.Rect(price_x, action.bottom - 17, 14, 14))
    _text(game, amount, pygame.Rect(price_x + 18, action.bottom - 19, amount_w, 18),
          font=game.font_home_hint, color=color)


def _draw_submarine_buy(game, rect, coin):
    cost = game._submarine_cost()
    active = game.submarine is not None
    affordable = (not active) and game.player.gold >= cost
    hover = affordable and rect.collidepoint(game.cursor_pos)
    fill, edge, _ = button_colors('normal', highlighted=hover)
    _panel(game, rect, fill=fill, edge=edge, radius=7, alpha=255)

    action_w = min(84, max(64, rect.w * 42 // 100))
    action = pygame.Rect(rect.right - action_w - 4, rect.y + 4, action_w, rect.h - 8)
    icon_x = rect.x + 6
    if game.desktop_controls:
        keycaps.draw_keycap(config.SCR, 'E', pygame.Rect(rect.x + 4, rect.y + 4, 18, 17))
        icon_x = rect.x + 24
    icon_rect = pygame.Rect(icon_x, rect.y + 5, 20, rect.h - 10)
    _art(image_asset('ui/submarine.png'), icon_rect)
    label_x = icon_rect.right + 3
    label_w = action.x - label_x - 3
    _text(game, '潜艇', pygame.Rect(label_x, rect.y + 3, label_w, 18), font=game.font_home_hint, color=GOLD)
    sub_text = '已有' if active else '60s·3盾'
    _text(game, sub_text, pygame.Rect(label_x, rect.y + 20, label_w, 19),
          font=game.font_tiny, color=SIGNAL if active else MUTED)

    fill, edge, color = button_colors('selected' if affordable else 'ghost', highlighted=hover)
    _panel(game, action, fill=fill, edge=edge, radius=5, alpha=255)
    if active:
        _text(game, '已部署', pygame.Rect(action.x + 2, action.y, action.w - 4, action.h),
              font=game.font_home_hint, color=color, align='center')
    else:
        _text(game, '购买', pygame.Rect(action.x + 4, action.y + 1, action.w - 8, 17),
              font=game.font_home_hint, color=color, align='center')
        amount = str(cost)
        amount_w = game.font_home_hint.size(amount)[0]
        price_x = action.centerx - (amount_w + 18) // 2
        _art(coin, pygame.Rect(price_x, action.bottom - 17, 14, 14))
        _text(game, amount, pygame.Rect(price_x + 18, action.bottom - 19, amount_w, 18),
              font=game.font_home_hint, color=color)


def draw_shop(game):
    rects = shop_rects(game)
    panel = rects['panel']
    feature = rects['feature']
    damage, submarine_buy, close = rects['damage_upgrade'], rects['submarine_buy'], rects['close']
    game._draw_scrim(193)
    _panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
    _text(game, '商店', pygame.Rect(panel.x + 14, panel.y + 6, 61, 36), font=game.font_heading, color=GOLD)
    coin = image_asset('ui/coin.png')
    _art(coin, pygame.Rect(panel.x + 87, panel.y + 15, 20, 20))
    _text(game, str(game.player.gold), pygame.Rect(panel.x + 113, panel.y + 6, damage.x - panel.x - 121, 36), color=GOLD)
    _draw_damage_upgrade(game, damage, coin)
    _draw_submarine_buy(game, submarine_buy, coin)
    if game.desktop_controls:
        hint = pygame.Rect(submarine_buy.right + 10, panel.y + 6, close.x - submarine_buy.right - 18, 36)
        if hint.w >= 140:
            keycaps.draw_key_hints(config.SCR, hint, ('数字购买 ·', ('Shift',), '+数字加强'), align='right')
    _button(game, close, '关闭', hint='B')
    if fisher := rects.get('character:fisher'):
        equipped = game.player.character is None
        _button(game, fisher, '渔夫已装备' if equipped else '切换渔夫', active=equipped, hint='0',
                font=game.font_tiny)

    for category, heading, keys, definitions in SHOP_SHELVES:
        characters = category == 'character'
        selected = game.shop_character if characters else game.shop_weapon
        first = rects[f'{category}:{keys[0]}']
        _text(game, heading, pygame.Rect(first.x, first.y - 23, 92, 20), color=GOLD)
        for index, key in enumerate(keys):
            tile = rects[f'{category}:{key}']
            status = _shop_status(game, key, characters)
            focused = category == game.shop_category and selected == key
            _panel(game, tile, selected=focused, fill=(15, 56, 54) if focused else SURFACE)
            upgrade = rects.get(f'{"character_upgrade" if characters else "upgrade"}:{key}')
            art = pygame.Rect(tile.x + 7, tile.y + 4, tile.w - 14, tile.h - 35)
            if upgrade and tile.contains(upgrade):
                if art.h > upgrade.h + 32:
                    art.h = art.bottom - upgrade.bottom - 4
                    art.y = upgrade.bottom + 4
                else:
                    art.w = upgrade.left - art.x - 3
                    if game.desktop_controls:
                        art.x += 14
                        art.w -= 14
                price = game._character_upgrade_cost(key) if characters else game._weapon_upgrade_cost(key)
                _button(game, upgrade, f'加强 {price}', font=game.font_tiny)
            if key == 'pistol':
                art = art.inflate(-round(art.w * 0.2), -round(art.h * 0.2))
            source = image_asset(_CHAR_ASSETS[key]) if characters else _shop_weapon_art(key)
            _art(source, art)
            if game.desktop_controls:
                number = index + (5 if characters else 1)
                keycaps.draw_keycap(config.SCR, str(number), pygame.Rect(tile.x + 4, tile.y + 4, 19, 18))
            upgrades = game.player.character_upgrades if characters else game.player.weapon_upgrades
            level = upgrades.get(key, 0)
            name = f'{definitions[key].name} Lv.{level}' if level else definitions[key].name
            _text(game, name, pygame.Rect(tile.x + 4, tile.bottom - 33, tile.w - 8, 17),
                  font=game.font_tiny, align='center')
            _text(game, status, pygame.Rect(tile.x + 4, tile.bottom - 16, tile.w - 8, 14),
                  font=game.font_tiny, color=SIGNAL if status in ('已购', '已装备') else GOLD, align='center')

    characters = game.shop_category == 'character'
    selected = game.shop_character if characters else game.shop_weapon
    definitions = config.CHARACTER_DEFS if characters else config.WEAPON_DEFS
    levels = game.player.character_upgrades if characters else game.player.weapon_upgrades
    level = levels.get(selected, 0)
    name = definitions[selected].name + (f' Lv.{level}' if level else '')
    _panel(game, feature, edge=BRASS, radius=9)
    inner = feature.inflate(-20, -16)
    _text(game, name, pygame.Rect(inner.x, inner.y, inner.w, 29), font=game.font_med, color=GOLD)
    _text(game, game.shop_notice or _shop_status(game, selected, characters),
          pygame.Rect(inner.x, inner.y + 30, inner.w, 21), font=game.font_tiny, color=SIGNAL)
    price = game._character_upgrade_cost(selected) if characters else game._weapon_upgrade_cost(selected)
    end = inner.bottom
    if price is not None:
        key = f'{"character_upgrade" if characters else "upgrade"}_detail:{selected}'
        upgrade = rects[key]
        end = upgrade.top - 6
        _button(game, upgrade, f'加强 · {price} 金币', primary=True, font=game.font_tiny)

    wide = config.MOBILE_LANDSCAPE_VIEW
    if characters:
        field = config.CHARACTER_FIELDS[selected]
        duration_ms = field['duration_ms']
        if len(set(duration_ms)) == 1:
            duration_ms = duration_ms[:1]
        durations = '/'.join(f'{ms / 1000:g}' for ms in duration_ms)
        label = f'{field["name"]} · 施放技能 {field["chance"]:.0%} 触发 · {durations} 秒'
        _text(game, label, pygame.Rect(inner.x, inner.y + 52, inner.w, 18), font=game.font_tiny, color=GOLD)
        _text(game, field['detail'], pygame.Rect(inner.x, inner.y + 71, inner.w, 17), font=game.font_tiny, color=MUTED)
        columns = 2 if inner.w >= 310 else 1
        rows = (len(SKILL_DESCRIPTIONS[selected]) + columns - 1) // columns
        skills_y = max(inner.y + 90, end - rows * 55)
        if wide:
            _art(image_asset(_CHAR_ASSETS[selected]),
                 pygame.Rect(inner.x + 10, inner.y + 90, inner.w - 20, skills_y - inner.y - 96))
        _draw_skills(game, selected, pygame.Rect(inner.x, skills_y, inner.w, end - skills_y))
    else:
        if selected == 'pistol' and selected in levels:
            lines = config.PISTOL_TEAM_UPGRADE_DESCRIPTIONS
        else:
            lines = (WEAPON_DESCRIPTIONS[selected], *config.WEAPON_UPGRADE_DESCRIPTIONS[selected])
        row_h = max(13, min(20, (end - inner.y - 53) // len(lines)))
        labels_y = max(inner.y + 52, end - len(lines) * row_h)
        text_w = inner.w if wide else inner.w * 2 // 3
        art = (pygame.Rect(inner.x + 10, inner.y + 52, inner.w - 20, labels_y - inner.y - 58) if wide else
               pygame.Rect(inner.x + text_w + 8, inner.y + 52, inner.w - text_w - 8, end - inner.y - 52))
        _art(_shop_weapon_art(selected), art)
        for index, line in enumerate(lines):
            _text(game, line, pygame.Rect(inner.x, labels_y + index * row_h, text_w, row_h),
                  font=game.font_tiny, color=GOLD if index else INK)
