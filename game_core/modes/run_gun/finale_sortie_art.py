"""Readable foreground machinery and hazards for the last three handovers."""
from ...render import Draw
from .finale_sorties import (COOLING_EXIT, COOLING_FLOOR, COOLING_VALVES, COOLING_VENTS, LIFT_DOCK,
                            LIFT_FLOOR, LIFT_LANES, LIFT_TOP, TIDE_CODE, TIDE_CURRENTS, TIDE_EXIT,
                            TIDE_SEALS, VALVE_HOLD)
from .hud import AMBER, DANGER, MINT, bar, panel, text
from .vehicle_sortie_art import avatar, gear, girder, pic, sign


def cooling(surface, scene):
    floor = COOLING_FLOOR
    repaired = scene.valves.count(VALVE_HOLD) == len(COOLING_VALVES)
    pic(surface, 'lift', COOLING_EXIT, floor, 105, 178)
    girder(surface, 0, floor, 960, 33, (117, 71, 52))
    for index, (x, _) in enumerate(COOLING_VENTS):
        state = scene.vent_state(index)
        tint = {'closed': MINT, 'clear': (102, 118, 122), 'warning': AMBER, 'steam': DANGER}[state]
        Draw.ellipse(surface, (45, 42, 53), (x - 33, floor - 8, 66, 16))
        Draw.ellipse(surface, tint, (x - 29, floor - 5, 58, 11), 2)
        if state in ('warning', 'steam'):
            steam = state == 'steam'
            for i in range(6 if steam else 3):
                dx = (i * 13 + scene.clock) % 48 - 24
                rise = (scene.clock * 3 + i * 17) % (102 if steam else 25)
                Draw.line(surface, tint, (x + dx, floor - rise), (x + dx + 4, floor - rise - 21), 3)
            sign(surface, x, floor - 144, '喷发中' if steam else '即将喷发', tint)
    for index, (x, progress) in enumerate(zip(COOLING_VALVES, scene.valves), 1):
        tint = MINT if progress == VALVE_HOLD else AMBER
        Draw.rect(surface, (54, 52, 61), (x - 17, floor - 66, 34, 66), border_radius=5)
        Draw.circle(surface, (28, 28, 37), (x, floor - 61), 23)
        Draw.circle(surface, tint, (x, floor - 61), 18, 2)
        Draw.line(surface, tint, (x - 12, floor - 64), (x + 12, floor - 58), 4)
        bar(surface, (x - 23, floor - 28, 46, 6), progress / VALVE_HOLD, tint)
        sign(surface, x, floor - 115, f'{index} 号阀', tint)
    sign(surface, COOLING_EXIT, floor - 198, '隔舱开启' if repaired else '隔舱锁闭', MINT if repaired else AMBER)
    avatar(surface, scene, scene.x, floor, scene.facing)


def temple(surface, scene):
    Draw.rect(surface, (28, 55, 59), (61, 154, 838, 290), border_radius=24)
    Draw.rect(surface, (104, 143, 135), (61, 154, 838, 290), width=3, border_radius=24)
    for y in (198, 290, 382):
        Draw.line(surface, (43, 75, 75), (74, y), (887, y), 2)
    for x, offset in TIDE_CURRENTS:
        direction = scene.current_direction(offset)
        Draw.rect(surface, (22, 86, 102), (x - 35, 158, 70, 282))
        for i in range(6):
            y = 175 + (44 * i + scene.clock * direction) % 242
            points = ((x - 12, y - 5 * direction), (x, y + 5 * direction),
                      (x + 12, y - 5 * direction))
            Draw.lines(surface, (90, 165, 166), False, points, 2)
    panel(surface, (320, 79, 320, 57), AMBER)
    text(surface, '门楣刻印', 480, 85, 13, AMBER, center=True)
    for slot, seal in enumerate(TIDE_CODE):
        x = 376 + slot * 69
        tint = MINT if slot < scene.index else AMBER
        text(surface, TIDE_SEALS[seal][2], x, 103, 19, tint, True, center=True)
        if slot < len(TIDE_CODE) - 1:
            text(surface, '›', x + 35, 102, 18, AMBER, center=True)
    for index, (x, y, label) in enumerate(TIDE_SEALS):
        tint = MINT if index in TIDE_CODE[:scene.index] else AMBER
        Draw.circle(surface, (15, 40, 48), (x, y), 37)
        Draw.circle(surface, tint, (x, y), 29, 2)
        text(surface, label, x, y - 17, 23, tint, True, center=True)
    x, y = TIDE_EXIT
    ready = scene.index == len(TIDE_CODE)
    tint = MINT if ready else AMBER
    Draw.rect(surface, (29, 47, 51), (x - 37, y - 53, 74, 106), border_radius=22)
    Draw.rect(surface, tint, (x - 37, y - 53, 74, 106), width=2, border_radius=22)
    sign(surface, x, y - 79, '返回主线' if ready else '潮纹石门', tint)
    avatar(surface, scene, scene.x, scene.y + 15, scene.facing)


def lift(surface, scene):
    floor = LIFT_FLOOR
    rim = (112, 144, 176)
    for x in (240, 720):
        Draw.line(surface, (34, 42, 62), (x, 66), (x, 540), 20)
        Draw.line(surface, rim, (x, 66), (x, 540), 3)
        for i in range(8):
            y = 66 + (i * 64 + 2 * scene.height) % 474
            Draw.rect(surface, rim, (x - 14, y, 28, 7), border_radius=2)
    gear(surface, scene.armor, 3, (174, 207, 242), '装甲')
    panel(surface, (768, 76, 156, 49), rim)
    text(surface, '升降高度', 784, 81, 15, rim)
    bar(surface, (784, 104, 124, 8), scene.height / LIFT_TOP, MINT)
    for x in LIFT_LANES:
        Draw.line(surface, (61, 84, 111), (x, 129), (x, floor - 17), 1)
    if 0 <= scene.height - LIFT_DOCK < 75:
        sign(surface, 481, 94, '维修层已通过', MINT)
    for x, y in scene.shots:
        Draw.line(surface, (255, 213, 139), (x, y), (x, y + 14), 4)
    for x, y, release in scene.debris:
        if scene.clock < release:
            Draw.line(surface, AMBER, (x, 151), (x, floor - 18), 2)
            sign(surface, x, 128, '落石', AMBER)
        else:
            points = ((x - 13, y - 12), (x + 12, y - 15), (x + 21, y + 3),
                      (x + 2, y + 16), (x - 19, y + 6))
            Draw.polygon(surface, (96, 86, 109), points)
            Draw.polygon(surface, DANGER, points, 2)
    x = scene.x
    if scene.clock >= scene.safe_until or scene.clock // 5 % 2 == 0:
        pic(surface, 'sortie_hoist', x, floor, 115, 102)
        Draw.rect(surface, rim, (x - 9, floor - 58, 18, 25), border_radius=4)
        girder(surface, x - 52, floor, 104, 22, rim)
