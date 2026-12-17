"""Configurable keyboard bindings used by campaign and side-scrolling play."""
import pygame

from .config import _WEAPON_KEYS_ORDERED


CONTROL_DEFS = [
    ('p1_left', 'P1 左移', pygame.K_a), ('p1_right', 'P1 右移', pygame.K_d),
    ('p1_up', 'P1 上移', pygame.K_w), ('p1_down', 'P1 下移', pygame.K_s),
    ('p1_shoot', 'P1 射击', pygame.K_j), ('p1_skill1', 'P1 技能1', pygame.K_k),
    ('p1_skill2', 'P1 技能2', pygame.K_l), ('p1_laser', 'P1 辐射激光', pygame.K_SPACE),
    ('p1_dart', 'P1 飞镖', pygame.K_r), ('p1_weapon_prev', 'P1 上个武器', pygame.K_q),
    ('p1_weapon_next', 'P1 下个武器', pygame.K_e), ('p1_char_ice', 'P1 冰人', pygame.K_1),
    ('p1_char_water', 'P1 水人', pygame.K_2), ('p1_char_fire', 'P1 火人', pygame.K_3),
    ('p1_char_radiation', 'P1 辐射工程师', pygame.K_4),
]
DEFAULT_CONTROLS = {key: default for key, _, default in CONTROL_DEFS}
KEY_LABELS = {
    pygame.K_0: '数字0', pygame.K_1: '数字1', pygame.K_2: '数字2', pygame.K_3: '数字3',
    pygame.K_4: '数字4', pygame.K_5: '数字5', pygame.K_6: '数字6', pygame.K_7: '数字7',
    pygame.K_8: '数字8', pygame.K_9: '数字9', pygame.K_KP0: '小键盘0', pygame.K_KP1: '小键盘1',
    pygame.K_KP2: '小键盘2', pygame.K_KP3: '小键盘3', pygame.K_KP4: '小键盘4',
    pygame.K_KP5: '小键盘5', pygame.K_KP6: '小键盘6', pygame.K_KP7: '小键盘7',
    pygame.K_KP8: '小键盘8', pygame.K_KP9: '小键盘9', pygame.K_SPACE: '空格',
    pygame.K_KP_ENTER: '小键盘Enter', pygame.K_KP_PLUS: '小键盘+',
    pygame.K_LEFT: '左箭头', pygame.K_RIGHT: '右箭头', pygame.K_UP: '上箭头', pygame.K_DOWN: '下箭头',
    pygame.K_RETURN: '回车', pygame.K_ESCAPE: 'Esc',
}
DESKTOP_WEAPON_KEYS = dict(zip(_WEAPON_KEYS_ORDERED, (pygame.K_F1, pygame.K_F2, pygame.K_F3, pygame.K_F4)))
DESKTOP_BATTLE_KEYS = {'shop': pygame.K_b, 'pause': pygame.K_h, 'auto_fire': pygame.K_t}
DESKTOP_RADIATION_SHORTCUTS = {pygame.K_u: 'p1_laser', pygame.K_i: 'p1_dart'}


def weapon_cycle_target(current, available, direction):
    index = _WEAPON_KEYS_ORDERED.index(current)
    count = len(_WEAPON_KEYS_ORDERED)
    for offset in range(1, count):
        key = _WEAPON_KEYS_ORDERED[(index + direction * offset) % count]
        if key in available:
            return key
    return None


def key_name(key):
    if key in KEY_LABELS:
        return KEY_LABELS[key]
    name = pygame.key.name(key)
    return name.upper() if len(name) == 1 else name
