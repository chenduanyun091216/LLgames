"""Colors and panel drawing shared by the game's menu renderers."""

GOLD = (249, 221, 165)
BRASS = (146, 121, 77)
EDGE = (91, 79, 57)
INK = (235, 243, 233)
MUTED = (173, 193, 189)
PAPER = (5, 26, 31)
SURFACE = (9, 40, 43)
SIGNAL = (160, 218, 206)
DANGER = (248, 196, 177)
DANGER_EDGE = (158, 90, 75)


def button_colors(style, highlighted=False):
    if style == 'primary':
        return (229, 187, 112) if highlighted else (201, 156, 89), GOLD, PAPER
    if style == 'danger':
        return (82, 43, 37) if highlighted else (60, 34, 31), DANGER_EDGE, DANGER
    if style == 'disabled':
        return (12, 33, 37), (61, 76, 73), MUTED
    if style == 'selected':
        return (42, 108, 98) if highlighted else (30, 88, 80), GOLD, INK
    if highlighted:
        return (24, 67, 63), GOLD, GOLD
    if style == 'ghost':
        return PAPER, EDGE, MUTED
    return SURFACE, BRASS, GOLD
