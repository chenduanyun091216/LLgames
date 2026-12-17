"""Readable foreground machinery and hazards for the last three handovers."""
from .effect_art import draw_steam, effect_sprite, effect_trail
from .finale_sorties import (COOLING_EXIT, COOLING_FLOOR, COOLING_VALVES, COOLING_VENTS, LIFT_DOCK,
                            LIFT_FLOOR, LIFT_LANES, LIFT_TOP, TIDE_CODE, TIDE_CURRENTS, TIDE_EXIT,
                            TIDE_SEALS, VALVE_HOLD)
from .hud import AMBER, DANGER, MINT, bar, panel, text
from .scenery import scenery_link, scenery_sprite
from .vehicle_sortie_art import avatar, gear, girder, pic, sign


def cooling(surface, scene):
    floor = COOLING_FLOOR
    repaired = scene.valves.count(VALVE_HOLD) == len(COOLING_VALVES)
    pic(surface, 'lift', COOLING_EXIT, floor, 105, 178)
    girder(surface, surface.visible.left, floor, surface.visible.w, 33, art='girder_rust')
    for index, (x, _) in enumerate(COOLING_VENTS):
        state = scene.vent_state(index)
        tint = {'closed': MINT, 'clear': (102, 118, 122), 'warning': AMBER, 'steam': DANGER}[state]
        scenery_sprite(surface, 'cooling_vent', (x - 33, floor - 8, 66, 16))
        scenery_sprite(surface, 'cooling_vent_ring', (x - 29, floor - 5, 58, 11), tint=tint)
        if state in ('warning', 'steam'):
            steam = state == 'steam'
            draw_steam(surface, x, floor, 69, 124, scene.clock, active=steam)
            sign(surface, x, floor - 144, '喷发中' if steam else '即将喷发', tint)
    for index, (x, progress) in enumerate(zip(COOLING_VALVES, scene.valves), 1):
        tint = MINT if progress == VALVE_HOLD else AMBER
        pic(surface, 'cooling_valve', x, floor, 42, 83)
        bar(surface, (x - 23, floor - 93, 46, 6), progress / VALVE_HOLD, tint)
        sign(surface, x, floor - 122, f'{index} 号阀', tint)
    sign(surface, COOLING_EXIT, floor - 198, '隔舱开启' if repaired else '隔舱锁闭', MINT if repaired else AMBER)
    avatar(surface, scene, scene.x, floor, scene.facing)


def temple(surface, scene):
    pic(surface, 'tide_floor', 480, 444, 838, 290)
    for x, offset in TIDE_CURRENTS:
        direction = scene.current_direction(offset)
        for side in (-1, 1):
            scenery_sprite(surface, 'flow', (x+side*26-3,178,7,244), angle=180 if direction<0 else 0)
        for i in range(4):
            y = 186 + (i * 58 + scene.clock * direction) % 229
            effect_sprite(surface, 'surge', x, y, 18, 10, angle=90 if direction<0 else -90)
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
        scenery_sprite(surface, 'tide_seal', (x - 37, y - 37, 74, 74))
        scenery_sprite(surface, 'tide_seal_ring', (x - 30, y - 30, 60, 60), tint=tint)
        text(surface, label, x, y - 17, 23, tint, True, center=True)
    x, y = TIDE_EXIT
    ready = scene.index == len(TIDE_CODE)
    tint = MINT if ready else AMBER
    scenery_sprite(surface, 'bulkhead_hatch', (x-26,y-40,52,90), tint=(115,218,202) if ready else None)
    pic(surface, 'tide_door', x, y+54, 76, 121)
    if ready:
        effect_sprite(surface, 'surge', x, y+4, 36, 70, angle=90, opacity=150)
    sign(surface, x, y - 79, '返回主线' if ready else '潮纹石门', tint)
    avatar(surface, scene, scene.x, scene.y + 15, scene.facing)


def lift(surface, scene):
    floor = LIFT_FLOOR
    rim = (112, 144, 176)
    for x in (240, 720):
        scenery_sprite(surface, 'lift_rail', (x - 10, 66, 20, 474))
        for i in range(8):
            y = 66 + (i * 64 + 2 * scene.height) % 474
            scenery_sprite(surface, 'lift_rung', (x - 14, y, 28, 7))
    gear(surface, scene.armor, 3, (174, 207, 242), '装甲')
    panel(surface, (768, 76, 156, 49), rim)
    text(surface, '升降高度', 784, 81, 15, rim)
    bar(surface, (784, 104, 124, 8), scene.height / LIFT_TOP, MINT)
    for x in LIFT_LANES:
        scenery_link(surface, 'cable', (x, 129), (x, floor - 17), 1)
    for cable in (scene.x - 35, scene.x + 35):
        scenery_link(surface, 'cable', (cable,66),(cable,floor-72),4)
    if 0 <= scene.height - LIFT_DOCK < 75:
        sign(surface, 481, 94, '维修层已通过', MINT)
    for x, y in scene.shots:
        effect_trail(surface, 'amber_bolt', x, y, 0, -1, 24, 11)
    for x, y, release in scene.debris:
        if scene.clock < release:
            effect_sprite(surface, 'debris', x, y, 39, 36, opacity=143)
            sign(surface, x, 128, '落石', AMBER)
        else:
            effect_sprite(surface, 'debris', x, y, 42, 38, angle=5 * ((scene.clock - release) // 2 % 72))
    x = scene.x
    if scene.clock >= scene.safe_until or scene.clock // 5 % 2 == 0:
        pic(surface, 'escape_capsule', x, floor, 110, 95)
        girder(surface, x - 52, floor, 104, 22, art='girder_lift')
