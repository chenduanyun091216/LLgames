"""Side-view input bindings and the room's held-button bits."""
from collections import Counter

import pygame

from ... import config
from ...controls import DEFAULT_CONTROLS, DESKTOP_BATTLE_KEYS, DESKTOP_WEAPON_KEYS


INTERACT = pygame.K_f
AIM_LOCK = (pygame.K_LCTRL, pygame.K_RCTRL)
KEYPAD_AIM = (pygame.K_KP4, pygame.K_KP6, pygame.K_KP8, pygame.K_KP2)
SHOOT, LOCK, USE, JUMP = (1, 2, 4, 8)
SKILLS = ('skill1', 'skill2')
SHARED_KEYS = {name: key for name, key in DEFAULT_CONTROLS.items() if name not in ('p1_laser', 'p1_dart')}
DEFAULT_BINDINGS = {name.removeprefix('p1_'): default for name, default in SHARED_KEYS.items()}
DEFAULT_BINDINGS.update(jump=pygame.K_k, skill1=pygame.K_u, skill2=pygame.K_i)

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


def control_point(pos, bounds):
    return (pos[0] - bounds.x) * 960 / bounds.w, (pos[1] - bounds.y) * 540 / bounds.h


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
