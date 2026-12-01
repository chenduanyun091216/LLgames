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


def portrait_controls(canvas_height, scene_height):
    return canvas_height >= scene_height * 2.7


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
