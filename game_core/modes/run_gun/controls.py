"""Side-view input bindings and the room's held-button bits."""
from collections import Counter
from dataclasses import dataclass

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
    camera: int

    def scene_point(self, pos):
        return ((pos[0] - self.origin[0]) / self.scale, (pos[1] - self.origin[1]) / self.scale)


def scene_projection(target, actor):
    w, h = target.get_size()
    kick = actor.combat_feedback.camera_kick()
    if not actor.web_controls or actor.mission.sortie.episode is not None:
        bounds = scene_bounds(target)
        return SceneProjection(960, bounds.w / 960, bounds.topleft, int(actor.camera) + kick)

    # Keep a readable local view on a phone. The room streams at least 1,220
    # world units ahead of its camera, including at the very start of a map.
    width = max(600, min(1220, round(540 * w / h)))
    scale = w / width
    camera = actor.camera - (width - 960) / 2
    if width < 960:
        camera = max(actor.camera, min(actor.camera + 960 - width, actor.x - width * .38))
    camera = max(0, min(actor.length - width, camera))
    extra = h - 540 * scale
    if extra >= 0:
        y = extra / 2
    else:
        # Very wide windows crop some sky/foreground. Follow high jumps so the
        # player's gun and the landing remain visible.
        y = max(extra, min(0, h * .64 - (actor.y - 20) * scale))
    return SceneProjection(width, scale, (0, round(y)), int(camera) + kick)


def touch_layout(canvas, *, web=False):
    bounds = scene_bounds(canvas)
    width, height = canvas.get_size()
    left, top, right, bottom = config.WEB_SAFE_INSETS
    safe = pygame.Rect(left, top, width - left - right, height - top - bottom)
    portrait = portrait_controls(height, bounds.h)
    scale = min(1, safe.w / 480, safe.h / 360)
    reach = 78
    if portrait:
        # Keep the combat cluster below the central play area on tablets and tall phones.
        space = safe.bottom - bounds.bottom
        scale = min(scale, max(.72, (space - 5) / 214))
        reach = max(reach, min(118, space // 3))
        if web:
            # A near-square tablet has less room below the action.
            reach = max(65, min(reach, (space - 4) / scale - 141))
            scale = min(scale, max(.1, (space - 4) / (reach + 141)))

    def button(x, y, radius):
        r = max(1, round(radius * scale))
        return pygame.Rect(round(x) - r, round(y) - r, 2 * r, 2 * r)

    y = safe.bottom - reach * scale
    right_x = safe.right - 60 * scale
    move_radius = 60 if portrait or height >= 500 else 50
    left_x = safe.left + (move_radius + (26 if portrait else 14)) * scale
    move_y = y if portrait else safe.bottom - (move_radius + 14) * scale
    equipment_x = left_x if portrait else left_x + 10 * scale
    buttons = {'move': button(left_x, move_y, move_radius)}
    if web:
        buttons['pause'] = web_toolbar(canvas, touch=True)[0]
    else:
        scene_scale = bounds.w / 960
        pause_y = (bounds.top - 198 * scene_scale if portrait
                   else bounds.top + 70 * scene_scale + 36 * scale)
        pause_y = max(safe.top + 38 * scale, pause_y)
        buttons['pause'] = button(right_x, pause_y, 28)
    if web:
        # Keep toggles together above the left stick. The right thumb can sweep
        # from jump or a skill to fire without crossing a toggle or the use key.
        gear_y = y - 112 * scale
        fire_x = safe.right - 63 * scale
        return buttons | {
            'shoot': button(fire_x, y, 45),
            'jump': button(fire_x - 95 * scale, y + 4 * scale, 39),
            'skill1': button(fire_x - 122 * scale, y - 84 * scale, 35),
            'skill2': button(fire_x - 42 * scale, y - 89 * scale, 34),
            'skill3': button(fire_x - 196 * scale, y - 82 * scale, 33),
            'use': button(fire_x - 178 * scale, y + 3 * scale, 33),
            'auto_fire': button(safe.left + 40 * scale, gear_y, 29),
            'weapon': button(safe.left + 108 * scale, gear_y, 29),
            'hero': button(safe.left + 176 * scale, gear_y, 29),
        }
    return buttons | {
        'shoot': button(right_x, y, 43),
        'jump': button(right_x - 91 * scale, y + 4 * scale, 35),
        'skill1': button(right_x - 146 * scale, y - 76 * scale, 33),
        'skill2': button(right_x - 73 * scale, y - 91 * scale, 33),
        'skill3': button(right_x - 219 * scale, y - 78 * scale, 33),
        'use': button(right_x, y - 102 * scale, 34),
        'auto_fire': button(right_x - 165 * scale, y + 11 * scale, 28),
        'weapon': button(equipment_x - 34 * scale, y - 106 * scale, 28),
        'hero': button(equipment_x + 34 * scale, y - 106 * scale, 28),
    }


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
        pygame.K_TAB: ('weapon', None), pygame.K_c: ('hero', None),
    }.get(key, (None, None))
