"""Side-view input bindings and the room's held-button bits."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import pygame

from ... import config
from ...controls import DEFAULT_CONTROLS, DESKTOP_BATTLE_KEYS, DESKTOP_WEAPON_KEYS


INTERACT = pygame.K_f
AIM_LOCK = (pygame.K_LCTRL, pygame.K_RCTRL)
KEYPAD_AIM = (pygame.K_KP4, pygame.K_KP6, pygame.K_KP8, pygame.K_KP2)
SHOOT, LOCK, USE, JUMP = (1, 2, 4, 8)
SKILLS = ('skill1', 'skill2', 'skill3')
SHARED_KEYS = {name: key for name, key in DEFAULT_CONTROLS.items() if name not in ('p1_laser', 'p1_dart')}
DEFAULT_BINDINGS = {name.removeprefix('p1_'): default for name, default in SHARED_KEYS.items()}
DEFAULT_BINDINGS.update(jump=pygame.K_k, skill1=pygame.K_u, skill2=pygame.K_i, skill3=pygame.K_o)

# Each scene keeps the same thumb positions as the foot controls.
SORTIE_ACTIONS = {
    'dock': {'shoot': '射击', 'use': '救援 / 登艇'},
    'canal': {'shoot': '舰炮', 'jump': '导弹', 'use': '救援 / 挂缆'},
    'repair': {'use': '检修'}, 'gantry': {'use': '起吊 / 落钩'},
    'service': {'use': '检修'}, 'cross': {'use': '支撑 / 推车'},
    'pier': {'shoot': '射击', 'use': '登艇'}, 'dive': {'shoot': '鱼雷', 'use': '声呐 / 拖救'},
    'wire': {'use': '装药'}, 'armed': {'shoot': '引爆'}, 'davit': {'use': '吊救'},
    'merge': {'use': '会合'}, 'upper': {'shoot': '抓索', 'jump': '跳跃', 'use': '操作吊臂'},
    'lower': {'use': '检修 / 搜索'},
    'rescue': {'shoot': '射击', 'jump': '跳跃', 'use': '救援 / 登车'},
    'sled': {'shoot': '射击', 'jump': '跳跃', 'use': '补给'},
    'roofs': {'shoot': '射击', 'jump': '跳跃', 'use': '登车'},
    'rail': {'shoot': '车炮', 'jump': '举盾', 'use': '牵引'},
    'search': {'use': '辨认呼号'}, 'guide': {'shoot': '清雷', 'use': '设航点'},
    'cooling': {'use': '扳阀'},
    'runes': {'use': '点亮潮纹'},
    'ascent': {'shoot': '舱顶炮'},
}


def sortie_actions(episode):
    if episode.phase == 'rescue_leg':
        return episode.actions
    phase = episode.route if episode.phase == 'passage' else episode.phase
    return SORTIE_ACTIONS[phase]


def portrait_controls(canvas_height, scene_height):
    # The portrait header needs 233 logical pixels above a 540-pixel scene.
    return canvas_height >= scene_height * (1 + 2 * 234 / 540)


def scene_bounds(target):
    canvas = target.get_rect()
    bounds = pygame.Rect(0, 0, 960, 540).fit(canvas)
    bounds.center = canvas.center
    return bounds


def web_toolbar(canvas, *, touch):
    # The shell positions its native fullscreen button with this same rectangle.
    width, height = canvas.get_size()
    left, top, right, bottom = config.WEB_SAFE_INSETS
    scale = min(1, (width - left - right) / 480, (height - top - bottom) / 360)
    gap, side = max(1, round(8 * scale)), max(1, round(52 * scale))
    pause = pygame.Rect(width - right - gap - side, top + gap, side, side)
    fullscreen = pause.move(0, side + gap) if touch else pause.copy()
    return pause, fullscreen


@dataclass(frozen=True)
class SceneProjection:
    width: int
    scale: float
    origin: tuple
    camera: float

    def scene_point(self, pos):
        return ((pos[0] - self.origin[0]) / self.scale, (pos[1] - self.origin[1]) / self.scale)


def scene_projection(target, actor):
    w, h = target.get_size()
    base_camera = actor.camera if getattr(actor, 'render_camera', None) is None else actor.render_camera
    if not actor.web_controls or actor.mission.sortie.episode is not None:
        bounds = scene_bounds(target)
        scale = bounds.w / 960
        return SceneProjection(960, scale, (bounds.left, bounds.top), base_camera)

    # Keep a readable local view on a phone. The room streams at least 1,220
    # world units ahead of its camera, including at the very start of a map.
    width = max(600, min(1220, round(540 * w / h)))
    scale = w / width
    ax = actor.x if getattr(actor, 'render_x', None) is None else actor.render_x
    ay = actor.y if getattr(actor, 'render_y', None) is None else actor.render_y
    camera = base_camera - (width - 960) / 2
    if width < 960:
        camera = max(base_camera, min(base_camera + 960 - width, ax - width * .38))
    camera = max(0.0, min(actor.length - width, camera))
    extra = h - 540 * scale
    if extra >= 0:
        y = extra / 2
    else:
        # Very wide windows crop some sky/foreground. Follow high jumps so the
        # player's gun and the landing remain visible.
        y = max(extra, min(0, h * .64 - (ay - 20) * scale))
    return SceneProjection(width, scale, (0, round(y)), camera)


@lru_cache(maxsize=16)
def _cached_touch_layout(width, height, insets, web):
    bounds = pygame.Rect(0, 0, 960, 540).fit(pygame.Rect(0, 0, width, height))
    bounds.center = (width // 2, height // 2)
    left, top, right, bottom = insets
    safe = pygame.Rect(left, top, width - left - right, height - top - bottom)
    portrait = portrait_controls(height, bounds.h)
    scale = min(1.0, safe.w / 480, safe.h / 360)
    if portrait:
        space = max(40, safe.bottom - bounds.bottom)
        scale = min(scale, max(0.32, (space - 6) / 260.0))

    def button(x, y, radius):
        r = max(1, round(radius * scale))
        return pygame.Rect(round(x) - r, round(y) - r, 2 * r, 2 * r)

    move_radius = 48 if (portrait or height < 500) else 56
    left_x = safe.left + (move_radius + (18 if portrait else 14)) * scale
    move_y = safe.bottom - (move_radius + 14) * scale
    buttons = {'move': button(left_x, move_y, move_radius)}

    if web:
        tscale = min(1, (width - left - right) / 480, (height - top - bottom) / 360)
        tgap, tside = max(1, round(8 * tscale)), max(1, round(52 * tscale))
        pause_rect = pygame.Rect(width - right - tgap - tside, top + tgap, tside, tside)
        buttons['pause'] = pause_rect
    else:
        scene_scale = bounds.w / 960
        pause_y = (bounds.top - 198 * scene_scale if portrait
                   else bounds.top + 70 * scene_scale + 36 * scale)
        pause_y = max(safe.top + 38 * scale, pause_y)
        pause_rect = button(safe.right - 40 * scale, pause_y, 26)
        buttons['pause'] = pause_rect

    weapon_r = 19
    weapon_step = 44 * scale
    wx0 = safe.left + (28 if not portrait else 30) * scale
    pad_top_est = move_y - (move_radius * 1.24) * scale
    wy1 = pad_top_est - (weapon_r + 6) * scale
    if not portrait:
        wy1 = max(safe.top + 116 * scale, wy1)
    wy0 = wy1 - weapon_step
    for idx, wkey in enumerate(config._WEAPON_KEYS_ORDERED):
        col, row = idx % 2, idx // 2
        buttons[f'weapon:{wkey}'] = button(wx0 + col * weapon_step, wy0 + row * weapon_step, weapon_r)

    hero_roster = ('fisher', *config._CHAR_KEYS_ORDERED)
    if portrait:
        hero_r = 17
        hero_step = 39 * scale
        hx_right = safe.right - 22 * scale
        hy0 = safe.bottom - 238 * scale
        for idx, tag in enumerate(hero_roster):
            hx = hx_right - (len(hero_roster) - 1 - idx) * hero_step
            buttons[f'hero:{tag}'] = button(hx, hy0, hero_r)
    else:
        hero_r = 19
        hero_step = 44 * scale
        hx_right = pause_rect.left - (12 + hero_r) * scale
        hy0 = safe.top + 26 * scale
        for idx, tag in enumerate(hero_roster):
            row = idx // 3
            col = idx % 3
            cols_in_row = 3 if row == 0 else len(hero_roster) - 3
            hx = hx_right - (cols_in_row - 1 - col) * hero_step
            buttons[f'hero:{tag}'] = button(hx, hy0 + row * hero_step, hero_r)

    auto_x = safe.right - 26 * scale
    auto_y = safe.bottom - 26 * scale
    fire_x = safe.right - 68 * scale
    fire_y = safe.bottom - 104 * scale
    use_x = max(safe.centerx + 30 * scale, fire_x - 208 * scale)
    use_y = safe.bottom - 44 * scale if use_x <= fire_x - 204 * scale else safe.bottom - 110 * scale
    if use_y < safe.bottom - 80 * scale:
        use_x = fire_x - 150 * scale
        use_y = fire_y - 106 * scale
    return buttons | {
        'auto_fire': button(auto_x, auto_y, 21),
        'shoot': button(fire_x, fire_y, 39),
        'jump': button(fire_x - 84 * scale, safe.bottom - 48 * scale, 32),
        'dodge': button(fire_x - 150 * scale, safe.bottom - 46 * scale, 28),
        'use': button(use_x, use_y, 25),
        'skill1': button(fire_x - 84 * scale, fire_y - 68 * scale, 28),
        'skill2': button(fire_x - 10 * scale, fire_y - 84 * scale, 28),
        'skill3': button(fire_x - 150 * scale, fire_y - 50 * scale, 25),
    }


def touch_layout(canvas, *, web=False):
    width, height = canvas.get_size()
    return dict(_cached_touch_layout(width, height, tuple(config.WEB_SAFE_INSETS), bool(web)))


def web_stick_area(canvas, stick):
    left, _, right, bottom = config.WEB_SAFE_INSETS
    width = min((canvas.get_width() - left - right) * .41, stick.w * 3)
    top = stick.top - stick.h // 9
    return pygame.Rect(left, top, round(width), canvas.get_height() - bottom - top)


def bindings_for(controls):
    custom = {name.removeprefix('p1_'): controls[name] for name, default in SHARED_KEYS.items()
              if name in controls and controls[name] != default}
    # Retain shared remaps where they leave the side-view actions reachable.
    while True:
        bindings = DEFAULT_BINDINGS | custom
        counts = Counter(bindings.values())
        compatible = {name: key for name, key in custom.items() if counts[key] == 1}
        if compatible == custom:
            return bindings
        custom = compatible


def command_for(bindings, key):
    if key == bindings['jump']:
        return 'jump', None
    for name in (*SKILLS, 'weapon_prev', 'weapon_next'):
        if key == bindings[name]:
            return name, None
    for character in config._CHAR_KEYS_ORDERED:
        if key == bindings[f'char_{character}']:
            return 'hero', character
    for weapon, binding in DESKTOP_WEAPON_KEYS.items():
        if key == binding:
            return 'weapon', weapon
    return {
        DESKTOP_BATTLE_KEYS['pause']: ('pause', None), pygame.K_p: ('pause', None),
        DESKTOP_BATTLE_KEYS['auto_fire']: ('auto_fire', None),
        pygame.K_LSHIFT: ('dodge', None), pygame.K_RSHIFT: ('dodge', None),
        pygame.K_TAB: ('weapon', None), pygame.K_c: ('hero', None),
    }.get(key, (None, None))
