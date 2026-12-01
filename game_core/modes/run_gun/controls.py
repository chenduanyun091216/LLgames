"""Side-view input bindings and the room's held-button bits."""
import pygame

from ... import config
from ...controls import DEFAULT_CONTROLS, DESKTOP_BATTLE_KEYS, DESKTOP_WEAPON_KEYS


SPACE = pygame.K_SPACE
INTERACT = pygame.K_f
AIM_LOCK = (pygame.K_LCTRL, pygame.K_RCTRL)
KEYPAD_AIM = (pygame.K_KP4, pygame.K_KP6, pygame.K_KP8, pygame.K_KP2)
SHOOT, LOCK, USE, JUMP = (1, 2, 4, 8)
SKILLS = ('skill1', 'skill2', 'laser', 'dart')


def portrait_controls(canvas_height, scene_height):
    return canvas_height >= scene_height * 2.7


def bindings_for(controls):
    return {name.removeprefix('p1_'): controls.get(name, default) for name, default in DEFAULT_CONTROLS.items()}


def command_for(bindings, key, modifiers):
    if key == SPACE:
        return ('laser', None) if modifiers & pygame.KMOD_SHIFT and bindings['laser'] == SPACE else ('jump', None)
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
