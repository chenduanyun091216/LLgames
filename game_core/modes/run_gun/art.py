"""Paint the evacuation route at the selected resolution."""
import math
from functools import lru_cache

import pygame

from ...arcade import flipped
from ... import animation, config
from ...asset_loader import cover_image_asset, image_asset, image_variant, scale_surface_cached
from ...bosses.trench import ShieldfishBoss
from ...entities import draw_ice_status
from ...render import Draw, RenderSurface, scaled_surface, trim_transparent
from ...visuals import draw_muzzle_flash
from . import BACKDROPS
from .controls import portrait_controls, scene_bounds
from .encounter import BOSSES, MORTAR_FLIGHT, WARNINGS, shield_raised, zone_bounds
from .feedback import draw_fire_shield, draw_round, draw_skill
from .hostile_fire import SHOT_TINT, draw_rays, draw_round as draw_hostile_round
from .hud import AMBER, DANGER, MINT, draw_hud, draw_sortie_hud, panel, text
from .mission import CORE_DAMAGE, CORE_STAGES, SIGNAL_STAGES, VALVE_STAGES, VALVE_TICKS
from .pose import GUN_ART, armed_pose, gun_offset, hand_position, hero_asset, muzzle_position
from .radiation import draw_radiation
from .rail_cart import draw_rail_cart
from .terrain_art import draw_route, draw_weather
from .skills import CAST_POSE_MS
from .specialists import SPECIALISTS
from .stage import CARGO_FLOOR, CARGO_X
from .supplies import CREW_SUPPLIES

RECOIL = {'pistol': 2, 'rifle': 2, 'shotgun': 4, 'sniper': 5}
ENEMY_ACTION_ART = {'jelly': 'animations/enemies/enemy_jellyfish_action.png',
                    'sentry': 'animations/enemies/enemy_mecha_crab_action.png',
                    'bulwark': 'animations/enemies/enemy_mecha_drill_action.png',
                    'mortar': 'animations/enemies/enemy_mecha_forge_action.png',
                    **{kind: f'animations/enemies/enemy_{spec.art}_action.png' for kind, spec in SPECIALISTS.items()}}


@lru_cache(maxsize=3)
def backdrop(stage, size, variant):
    return cover_image_asset('backgrounds/' + BACKDROPS[stage], (round(size[0] * 1.14), size[1]), variant=variant)


@lru_cache(maxsize=128)
def aimed_gun(image, width, height, native_flip, angle, facing):
    gun = scale_surface_cached(trim_transparent(image)[0], (width, height))
    if native_flip:
        gun = flipped(gun)
    if angle:
        gun = pygame.transform.rotate(gun, -angle)
    return flipped(gun) if facing < 0 else gun


@lru_cache(maxsize=16)
def impact_flash(image):
    lit = image.copy()
    lit.fill((150, 135, 110), special_flags=pygame.BLEND_RGB_ADD)
    return lit


def sprite(surface, art, x, y, w, h, reverse=False):
    if art is None:
        return None
    image = scale_surface_cached(art, (surface.length(w), surface.length(h)))
    if reverse:
        image = flipped(image)
    rect = image.get_rect(midbottom=surface.point((x, y)))
    surface.blit_pixels(image, rect)
    return image, rect


class FieldSurface(RenderSurface):
    # Try the nearest available position first. Prefer vertical movement on a tie.
    label_offsets = sorted(((dx, dy) for dx in (0, -24, 24, -64, 64)
                            for dy in (0, -27, 27, -54, 54, -81, 81)),
                           key=lambda offset: offset[0] ** 2 + offset[1] ** 2)

    def __init__(self, pixels):
        super().__init__(pixels, (960, 540), pixels.get_size(), (0, 0), desktop_ui=True)
        self.labels = []
        self.hero_rects = []

    def protect_hero(self, x, y, crouching, scale):
        height = round((43 if crouching else 65) * scale)
        width = round(36 * scale)
        self.hero_rects.append(pygame.Rect(round(x) - width // 2, round(y) - height, width, height))

    def draw_labels(self):
        bounds = pygame.Rect(4, 76, 952, 428)
        occupied = self.hero_rects.copy()
        placed = []
        for _, anchor, value, color in sorted(self.labels, key=lambda item: not item[0]):
            base = anchor.clamp(bounds)
            for offset in self.label_offsets:
                box = base.move(offset)
                if bounds.contains(box) and box.collidelist(occupied) < 0:
                    occupied.append(box.inflate(4, 4))
                    placed.append((box, value, color))
                    if not box.collidepoint(anchor.center):
                        edge = (max(box.left, min(anchor.centerx, box.right)),
                                max(box.top, min(anchor.centery, box.bottom)))
                        Draw.line(self, color, anchor.center, edge, 1)
                    break
        for box, value, color in placed:
            panel(self, box, color)
            text(self, value, box.centerx, box.y + 3, 13, color, center=True)


def world_label(surface, x, y, value, color=AMBER, width=108, *, urgent=False):
    anchor = pygame.Rect(round(x - width / 2), round(y), width, 24)
    if anchor.right > 0 and anchor.left < 960:
        surface.labels.append((urgent, anchor, value, color))


def draw_crew(surface, actor, camera):
    supply = CREW_SUPPLIES[actor.stage]
    mission = actor.mission
    for (wx, floor), released, recruit in zip(supply.sites, mission.crew_released, mission.crew_recruits):
        x = wx - camera
        if not -80 < x < 1120:
            continue
        character = recruit or supply.character
        name = config.CHARACTER_DEFS[recruit].name if recruit else supply.crew
        beam = (86, 105, 108)
        Draw.rect(surface, (31, 49, 58), (x - 24, floor - 53, 48, 53), border_radius=3)
        Draw.rect(surface, beam, (x - 24, floor - 53, 48, 53), 3, 3)
        if released is None:
            sprite(surface, image_asset(hero_asset(character, 'low')), x, floor, 32, 40)
            for offset in (-15, 0, 15):
                Draw.line(surface, beam, (x + offset, floor - 51), (x + offset, floor - 2), 3)
            Draw.rect(surface, AMBER, (x + 15, floor - 29, 9, 7), border_radius=2)
            lamp = AMBER if actor.tick % 50 < 36 else (147, 103, 62)
            Draw.circle(surface, lamp, (x, floor - 56), 4)
            if abs(actor.x - wx) < 160:
                key = '操作' if actor.touch else 'F'
                prompt = f'{key} 救出{name}' if recruit else f'{key} 救出{name} · {supply.ammo}'
                world_label(surface, x, floor - 86, prompt, AMBER, 154, urgent=bool(recruit))
            else:
                world_label(surface, x, floor - 86, f'SOS · {name}' if recruit else 'SOS', AMBER, 112 if recruit else 47)
        else:
            # An open frame remains visible when the rescued crew have reached safety.
            Draw.line(surface, MINT, (x - 19, floor - 26), (x - 11, floor - 19), 3)
            Draw.line(surface, MINT, (x - 11, floor - 19), (x + 4, floor - 36), 3)
            age = actor.tick - released
            if 0 <= age < 54:
                pose = 'run' if age // 7 % 2 else 'idle'
                sprite(surface, image_asset(hero_asset(character, pose)),
                       x - age * 1.6, floor, 33, 44, True)
            if 0 <= age < 108:
                hint = ('可切换' if actor.touch else 'C 换人') if recruit else f'{supply.ammo} +{supply.charges}'
                world_label(surface, x, floor - 86, f'{name}获救 · {hint}', MINT, 164, urgent=bool(recruit))


def draw_weapon_pickups(surface, actor, camera):
    mission = actor.mission
    for (key, wx, floor), collected in zip(mission.weapon_pickups, mission.weapon_collected):
        x = wx - camera
        if not -60 < x < 1020:
            continue
        weapon = config.WEAPON_DEFS[key]
        if collected is not None:
            if 0 <= actor.tick - collected < 108:
                world_label(surface, x, floor - 71, f'已拾取{weapon.name}', MINT, 125, urgent=True)
            continue
        if key in actor.player.owned_weapons:
            continue
        y = floor - 10 - round(3 * math.sin(actor.tick / 12))
        gun = GUN_ART[key]
        Draw.ellipse(surface, (14, 27, 34), (x - 24, floor - 3, 48, 8))
        Draw.line(surface, weapon.color, (x - 21, floor - 2), (x + 21, floor - 2), 2)
        sprite(surface, image_asset(f'weapons/weapon_{gun.asset}.png'), x, y, gun.width, gun.height, gun.flip)
        world_label(surface, x, y - 53, f'拾取{weapon.name}', weapon.color, 115, urgent=True)


def draw_operation(surface, actor, camera):
    ops = actor.mission.operations
    spec = ops.current
    if not spec or not ops.active:
        return
    tick = actor.tick
    gate = spec.gate - camera
    if -35 < gate < 995:
        floor = actor.encounter.floor(spec.gate, 474).top
        Draw.rect(surface, (38, 47, 59), (gate - 11, 100, 22, floor - 96), border_radius=4)
        Draw.line(surface, (156, 127, 96), (gate + 8, 104), (gate + 8, floor), 3)
        for y in range(110, floor, 28):
            shift = 4 * math.sin(tick * .18 + y)
            Draw.line(surface, (243, 126, 75), (gate - 6, y), (gate + shift, min(y + 10, floor)), 3)
            Draw.line(surface, (255, 212, 132), (gate + shift, min(y + 10, floor)), (gate - 6, min(y + 26, floor)), 1)
        world_label(surface, gate, 86, spec.title, DANGER, 115)
    if spec.task in ('assault', 'command'):
        for unit in actor.encounter.units:
            x = unit['x'] - camera
            if unit['hp'] > 0 and unit.get('operation') == ops.index and -12 < x < 972:
                y = actor.encounter.box(unit).top - 17 + math.sin(tick / 9) * 2
                if 'command_shield' in unit:
                    box = actor.encounter.box(unit).inflate(24, 22).move(-camera, 0)
                    if unit['command_shield']:
                        Draw.ellipse(surface, (112, 217, 241), box, 2)
                    world_label(surface, x, y - 27, '指挥官 · 有盾' if unit['command_shield'] else '指挥官 · 破盾',
                                AMBER, 100)
                else:
                    Draw.polygon(surface, DANGER, ((x - 6, y - 6), (x + 6, y - 6), (x, y + 1)))
    elif spec.task == 'recover':
        socket = spec.gate - 78
        sx, sy = socket - camera, actor.terrain.floor_y(socket)
        if -70 < sx < 1030:
            Draw.rect(surface, (41, 63, 72), (sx - 20, sy - 48, 40, 48), border_radius=5)
            Draw.rect(surface, AMBER, (sx - 10, sy - 38, 20, 23), 2, 3)
            world_label(surface, sx, sy - 87, '接线座', AMBER, 64)
        if ops.cell:
            cx, cy = ops.cell
            x = cx - camera
            y = cy if ops.carrier is not None else cy - 9 + 3 * math.sin(tick / 9)
            sprite(surface, image_asset('effects/lightning_reactor.png'), x, y, 36, 36)
            if ops.carrier is None:
                world_label(surface, x, y - 60, '电芯', MINT, 54)
    elif spec.task == 'breach':
        for relay in ops.relays:
            box = ops.relay_box(relay).move(-camera, 0)
            if box.right < 0 or box.left > 960:
                continue
            Draw.rect(surface, (43, 54, 62), (box.left - 7, box.bottom - 10, box.w + 14, 10), border_radius=3)
            if relay[2] <= 0:
                continue
            sprite(surface, image_asset('effects/lightning_reactor.png'), box.centerx, box.bottom, 50, 62)
            Draw.rect(surface, (37, 34, 32), (box.left - 2, box.top - 9, box.w + 4, 5))
            Draw.rect(surface, AMBER, (box.left, box.top - 8, box.w * relay[2] / relay[3], 3))
    else:
        x = ops.drone_x - camera
        if -90 < x < 1050:
            y = actor.encounter.floor(ops.drone_x, 474).top - 78 + 5 * math.sin(tick / 13)
            sprite(surface, image_asset(f'effects/gift_boat_{tick // 12 % 3}.png'), x, y, 76, 47)
            linked = abs(actor.x - ops.drone_x) <= 150
            tint = MINT if linked else AMBER
            Draw.ellipse(surface, tint, (x - 28, y, 56, 7), 1)
            world_label(surface, x, y - 71, '导航中' if linked else '靠近护送', tint, 75)


def draw_landmarks(surface, actor, camera):
    draw_crew(surface, actor, camera)
    draw_weapon_pickups(surface, actor, camera)
    draw_operation(surface, actor, camera)
    sortie = actor.mission.sortie
    station = sortie.station
    x = station.x - camera
    if -80 < x < 1040:
        floor = actor.terrain.floor_y(station.x)
        lit = sortie.finished_at is None
        color = MINT if lit else (85, 118, 123)
        Draw.rect(surface, (31, 51, 58), (x - 35, floor - 99, 68, 99), border_radius=6)
        Draw.rect(surface, color, (x - 30, floor - 93, 59, 84), width=2, border_radius=5)
        for j in range(3):
            y = floor - 74 + j * 16
            Draw.lines(surface, color, False, [(x - 9, y), (x + 1, y + 6), (x + 11, y)], 3)
        if lit:
            world_label(surface, x, floor - 125, station.name, color, 132)
    for canister in actor.encounter.canisters:
        x, y, hp = canister
        if hp <= 0 or not camera - 30 < x < camera + 990:
            continue
        box = actor.encounter.canister_box(canister).move(-camera, 0)
        Draw.rect(surface, (104, 56, 42), box, border_radius=5)
        for offset in (6, 30):
            Draw.rect(surface, (179, 116, 78), (box.x - 2, box.y + offset, box.w + 4, 4), border_radius=2)
        cx = box.centerx
        Draw.polygon(surface, AMBER, ((cx, box.y + 14), (cx - 7, box.y + 26), (cx + 7, box.y + 26)))
        Draw.line(surface, (103, 58, 43), (cx, box.y + 17), (cx, box.y + 23), 2)
    for index, marker in enumerate(actor.markers):
        x = marker - camera
        if -30 < x < 990:
            y = actor.encounter.floor(marker).top
            tint = MINT if actor.marker_index > index else (163, 142, 103)
            Draw.line(surface, (51, 85, 97), (x, y), (x, y - 32), 5)
            Draw.circle(surface, tint, (x, y - 33), 4)
            Draw.circle(surface, tint, (x, y - 33), 7, 1)
    if actor.stage == 0:
        x = 2580 - camera
        if -70 < x < 1030:
            world_label(surface, x, 361, '甲板捷径')
            world_label(surface, x, 433, '货舱 · 物资')
        if not actor.mission.cargo and camera - 50 <= CARGO_X <= camera + 1010:
            x, y = CARGO_X - camera, CARGO_FLOOR
            sprite(surface, image_asset('modes/run_gun/crate.png'), x, y, 61, 48)
            Draw.rect(surface, AMBER, (x - 29, y - 44, 58, 40), 2, 4)
            if abs(actor.x - CARGO_X) < 148:
                world_label(surface, x, y - 83, '操作  回收物资' if actor.touch else 'F  回收物资')

    x = actor.EXIT - camera
    if x > 1150:
        return
    ready = actor.mission.ready(actor.encounter)
    marker_color = MINT if ready else AMBER
    for stripe in range(8):
        px = x + stripe * 12
        Draw.line(surface, marker_color, (px, 396), (px + 8, 396), 3)
    Draw.line(surface, marker_color, (x, 396), (x, 320), 2)
    Draw.polygon(surface, marker_color, [(x, 321), (x + 34, 329), (x, 338)])
    if ready:
        world_label(surface, x + 33, 299, '撤离区', MINT, 72)
    if actor.stage == 0:
        winch = actor.mission.winch_x - camera
        Draw.rect(surface, (50, 72, 80), (winch - 27, 369, 54, 31), border_radius=5)
        Draw.circle(surface, AMBER, (winch, 365), 17, 2)
        theta = actor.tick * .17 if actor.mission.winch_at is not None else .23
        for i in range(4):
            angle = theta + i * math.pi / 2
            Draw.line(surface, (211, 163, 100), (winch, 365), (winch + 15 * math.cos(angle), 365 + 15 * math.sin(angle)), 3)
        Draw.circle(surface, AMBER, (winch, 365), 4)
        if actor.encounter.boss['hp'] <= 0 and abs(actor.x - actor.mission.winch_x) < 185 and not ready:
            trigger = '操作  启动绞盘' if actor.touch else 'F  启动绞盘'
            world_label(surface, winch, 321, '绞盘运转中' if actor.mission.winch_at is not None else trigger)
    elif actor.stage in VALVE_STAGES:
        for i, value in enumerate(actor.objectives):
            valve = x - 155 + i * 120
            tint = MINT if value >= VALVE_TICKS else AMBER
            Draw.circle(surface, (26, 52, 62), (valve, 346), 17)
            Draw.circle(surface, tint, (valve, 346), 15, 3)
            Draw.line(surface, tint, (valve - 10, 346), (valve + 10, 346), 2)
            if 0 < value < VALVE_TICKS:
                Draw.line(surface, tint, (valve - 13, 368), (valve - 13 + 26 * value / VALVE_TICKS, 368), 3)
            if actor.stage in (3, 7) and value < VALVE_TICKS:
                world_label(surface, valve, 303, '地热阀' if actor.stage == 7 else '落桥绞盘', tint, 78)
    elif actor.stage in CORE_STAGES:
        for i, value in enumerate(actor.objectives):
            if value < CORE_DAMAGE:
                core = actor.core_rect(i).move(-camera, 0)
                Draw.ellipse(surface, (24, 57, 72), core)
                Draw.ellipse(surface, AMBER, core, 3)
                Draw.circle(surface, (255, 229, 154), core.center, 5 + (actor.tick // 6) % 4)
                if actor.stage == 8:
                    world_label(surface, core.centerx, core.top - 25, '潮印', AMBER, 60)
    elif actor.stage in SIGNAL_STAGES:
        lx = x - 130
        Draw.rect(surface, (55, 68, 76), (lx - 13, 301, 26, 99), border_radius=4)
        Draw.circle(surface, MINT if ready else AMBER, (lx, 301), 19, 3)
        Draw.circle(surface, (255, 238, 174), (lx, 301), 5 + actor.objectives[0] // 7)
        if ready and actor.stage == 6:
            Draw.line(surface, (254, 227, 157), (lx, 301), (lx + 320, 223 + 38 * math.sin(actor.tick / 46)), 4)
        if actor.stage == 9:
            world_label(surface, lx, 257, '撤离舱信标', MINT if ready else AMBER, 90)


def draw_mortar_round(surface, zone, clock, camera):
    _, wx, floor, start, _, origin_x, origin_y = zone
    x, ox = wx - camera, origin_x - camera
    if clock >= start:
        age = (clock - start) / 13
        Draw.ellipse(surface, (255, 133, 64), (x - 46, floor - 12, 92, 15), 2)
        for i in range(7):
            angle = math.pi * (i + .5) / 7
            dx, dy = math.cos(angle) * 46, -math.sin(angle) * 58
            Draw.line(surface, (255, 201, 109), (x + dx * age, floor + dy * age),
                      (x + dx * (.6 + .4 * age), floor + dy * (.6 + .4 * age)), 4 - 3 * age)
        return

    progress = 1 - (start - clock) / MORTAR_FLIGHT
    tint = DANGER if start - clock < 17 else AMBER
    if -55 <= x <= 1015:
        Draw.ellipse(surface, tint, (x - 46, floor - 10, 92, 15), 2)
        radius = 9 + 26 * (1 - progress)
        Draw.ellipse(surface, tint, (x - radius, floor - 6, 2 * radius, 8), 2)
        world_label(surface, x, floor - 81, WARNINGS['mortar'], tint, 79, urgent=True)

    def position(t):
        return ox + (x - ox) * t, origin_y + (floor - origin_y) * t - 510 * t * (1 - t)

    head = position(progress)
    Draw.line(surface, (220, 137, 86), position(max(0, progress - .045)), head, 5)
    Draw.circle(surface, (35, 39, 45), head, 7)
    Draw.circle(surface, (255, 210, 121), head, 5, 2)


def draw_hazards(surface, encounter, camera):
    draw_rays(surface, encounter.rays, camera, encounter.clock)
    for zone in encounter.zones:
        kind, _, _, start = zone[:4]
        if kind == 'mortar':
            draw_mortar_round(surface, zone, encounter.clock, camera)
            continue
        area = zone_bounds(zone).move(-camera, 0)
        if area.right < 0 or area.left > 960:
            continue
        if encounter.clock < start:
            color = (239, 171, 91)
            Draw.rect(surface, color, (area.x, area.y, area.w, area.h), 1, 5)
            Draw.line(surface, color, (area.left, area.bottom - 3), (area.right, area.bottom - 3), 3)
            world_label(surface, area.centerx, max(119, area.top - 29), WARNINGS[kind], color, 116, urgent=True)
            continue
        if kind == 'anchor':
            age = encounter.clock - start
            cx, floor = area.centerx, area.bottom
            tip = floor - area.h * min(1., (age + 3) / 6)
            for offset in range(42, round(floor - tip), 13):
                sway = 3 * math.sin(offset * .06 + age * .36)
                Draw.ellipse(surface, (178, 226, 203), (cx - 4 + sway, tip + offset, 9, 14), 2)
            Draw.line(surface, (108, 153, 156), (cx, tip + 4), (cx, tip + 39), 7)
            Draw.line(surface, (206, 232, 221), (cx - 8, tip + 27), (cx + 8, tip + 27), 3)
            Draw.circle(surface, (176, 209, 206), (cx, tip + 40), 5, 2)
            for side in (-1, 1):
                hook = ((cx, tip), (cx + side * 13, tip + 3), (cx + side * 22, tip + 15),
                        (cx + side * 22, tip + 24), (cx + side * 12, tip + 13),
                        (cx + side * 15, tip + 13), (cx + side * 9, tip + 8), (cx, tip + 6))
                Draw.polygon(surface, (129, 176, 174), hook)
                Draw.line(surface, (222, 242, 225), hook[1], hook[2], 2)
            continue
        if kind == 'shockwave':
            asset = 'bosses/ancient_whale/effects/whale_reef_crescent.png'
        elif kind == 'geyser':
            asset = 'bosses/ancient_whale/effects/whale_breach_column.png'
        elif kind == 'drill':
            asset = 'bosses/mecha_lizard/effects/mecha_plasma_rail.png'
        else:
            for i in range(12):
                x = area.left + (i * 41 + encounter.clock * 2) % area.w
                y = area.bottom - (i * 29 + encounter.clock * 4) % area.h
                tint = (124, 203, 221) if kind == 'surge' else (171, 184, 186)
                Draw.line(surface, tint, (x, y), (min(area.right, x + 14), max(area.top, y - 16)), 3)
            Draw.rect(surface, DANGER if kind == 'steam' else (115, 205, 224), area, 2, 4)
            continue
        sprite(surface, image_asset(asset), area.centerx, area.bottom, area.w, area.h)


@lru_cache(maxsize=8)
def quarter_pose(sheet, index):
    width, height = sheet.get_width() // 2, sheet.get_height() // 2
    return sheet.subsurface((index % 2 * width, index // 2 * height, width, height))


def boss_pose(asset, unit, clock):
    """Use action cells from the existing boss art at the actual shot or dash tick."""
    charging = unit['fire'] > clock
    since = clock - unit['recoil']
    moving = 'dash_at' in unit
    if asset == 'boss_ancient_whale':
        atlas = image_asset('bosses/ancient_whale/anim_boss_ancient_whale.png')
        if atlas is not None:
            row = 2 if charging else 3 if since < 26 else 0
            return animation.square_frame(atlas, clock // 8 % 8, atlas.get_width() // 8, row=row)
    if asset == 'boss_niu':
        if charging or since < 28:
            axe = unit.get('move') == '刮轨'
            path = 'boss_niu_axe_sequence' if axe else 'boss_niu_actions'
            sheet = image_asset(f'bosses/niu/{path}.png')
            if sheet is not None:
                index = (1 if charging else min(3, 2 + since // 14)) if axe else (
                    2 if unit.get('move') == '车顶切割' else 3)
                return quarter_pose(sheet, index)
        return image_asset('bosses/niu/boss_niu_scooter.png')
    if asset == 'boss_mecha_lizard':
        return animation.frame(asset, 2 + clock // 9 % 3 if charging else 6 if since < 23 else clock // 28 % 2)
    if asset == 'boss_orochi':
        if charging or since < 30:
            pose = 'laser' if unit.get('move') == '祭坛光束' else 'slam'
            return image_asset(f'bosses/orochi/boss_orochi_{pose}.png')
        return None
    if asset == 'boss_shieldfish':
        row = 1 if moving else 2 if charging or since < 26 else 0
        return ShieldfishBoss.pose(row, clock // 8 % 6)
    if charging or since < 30 or moving:
        index = 1 if charging else 2 if moving or since < 12 else 3
        beam = unit.get('move') in ('系缆', '落雷', '交叉雷')
        return animation.frame(asset + ('_laser' if beam else '_attack'), index)
    return None


def draw_enemies(surface, actor, camera):
    world = actor.encounter
    _, boss_asset, _ = BOSSES[actor.stage]
    art = {'turret': 'modes/run_gun/turret_light.png' if actor.stage == 0 else 'modes/run_gun/turret.png',
           'jelly': 'enemies/enemy_jellyfish.png', 'sentry': 'enemies/enemy_mecha_crab.png',
           'bulwark': 'enemies/enemy_mecha_drill.png', 'mortar': 'enemies/enemy_mecha_forge.png',
           **{kind: f'enemies/enemy_{spec.art}.png' for kind, spec in SPECIALISTS.items()},
           'boss': f'bosses/{boss_asset}.png'}
    for origin, hp in actor.crabs:
        if hp > 0 and camera - 70 < origin < camera + 1030:
            rect = actor.crab_rect(origin)
            sprite(surface, image_asset('enemies/enemy_crab.png'), rect.centerx - camera, rect.bottom + 3, 48, 37)
            if origin in world.frozen_crabs:
                draw_ice_status(surface, rect.centerx - camera, rect.centery, 40, 30,
                                world.clock, frozen=True, frozen_until=0)
    for unit in world.units:
        x, y = unit['x'] - camera, unit['y']
        if unit['hp'] <= 0 or not -110 < x < 1070:
            continue
        kind = unit['kind']
        hitbox = world.box(unit)
        width, height = hitbox.size if kind == 'turret' else (hitbox.w * 1.2, hitbox.h * 1.15)
        frozen = world.clock < unit.get('frozen_until', 0)
        recoil = max(0, 6 - (world.clock - unit.get('recoil', -20)))
        hit_age = world.clock - unit.get('hit', -1000)
        dashing = kind == 'jelly' and world.clock < unit.get('dash_until', 0)
        action_art = ENEMY_ACTION_ART.get(kind) if not frozen and (unit['fire'] or dashing or recoil) else None
        if kind == 'boss':
            image = boss_pose(boss_asset, unit, world.clock)
        else:
            image = image_asset(action_art) if action_art else None
        image = image or image_asset(art[kind])
        # Hold the contact pose briefly, then settle along the direction of impact.
        flinch = max(0, min(8, 12 - 1.65 * hit_age)) * (.45 if kind == 'boss' else 1)
        push_x, push_y = unit.get('hit_push', (-unit['facing'], 0))
        x += flinch * push_x
        y += flinch * push_y
        if image is not None and 0 <= hit_age < 4:
            image = impact_flash(image)
        digging = kind == 'burrower' and unit['fire'] and world.clock - unit['dig_at'] >= 8
        if kind == 'boss' and 'dash_at' in unit:
            for i in range(5):
                dy = -16 + i * 7
                length = 24 + (world.clock * 3 + i * 17) % 38
                tail = x + (-unit['facing']) * 41
                Draw.line(surface, (154, 217, 247), (tail, y + dy),
                          (tail - unit['facing'] * length, y + dy - 4), 2)
        if digging:
            tx, floor = unit['mark']
            tx -= camera
            ground = min(y, floor)
            for offset in (-19, -7, 8, 18):
                puff = (world.clock + offset) % 15
                Draw.polygon(surface, (209, 155, 96), [(x + offset - 4, ground), (x + offset, ground - 5 - puff / 2),
                                                      (x + offset + 5, ground - 2)])
            Draw.ellipse(surface, DANGER, (tx - 24, floor - 7, 48, 9), 2)
        else:
            sprite(surface, image, x - unit['facing'] * recoil * .66,
                   hitbox.bottom + flinch * push_y, width, height, unit['facing'] > 0)
        if kind == 'bulwark':
            side = unit['facing']
            if shield_raised(unit, world.clock):
                edge = x + side * 24
                plate = [(edge, y - 22), (edge + side * 6, y - 17), (edge + side * 6, y + 13),
                         (edge, y + 22), (edge - side * 5, y + 13), (edge - side * 5, y - 14)]
                Draw.polygon(surface, (41, 87, 107), plate)
                Draw.polygon(surface, (157, 229, 237), plate, 2)
                for i in range(math.ceil(unit['armor'])):
                    Draw.line(surface, (207, 255, 244), (edge - 2, y + i * 6 - 7), (edge + 2, y + i * 6 - 7), 2)
            elif unit['fire'] or world.clock < unit['open_until']:
                Draw.circle(surface, AMBER, (x + side * 15, y - 2), 5, 2)
            if world.clock - unit['armor_hit'] < 32:
                label = '集火破盾 / 绕后' if unit['armor'] else '破盾'
                world_label(surface, x, hitbox.top - 36, label, MINT if unit['armor'] else AMBER,
                            114 if unit['armor'] else 56)
        elif kind == 'mortar':
            side = unit['facing']
            breech, lip = (x + side * 3, y - 2), (x + side * 19, y - 22 + recoil)
            Draw.line(surface, (43, 56, 68), breech, lip, 12)
            Draw.line(surface, (160, 151, 119), breech, lip, 7)
            Draw.circle(surface, AMBER if unit['fire'] else (80, 83, 76), lip, 5)
        if world.clock < unit.get('arrives', 0):
            spread = 11 + (unit['arrives'] - world.clock) * .5
            Draw.circle(surface, DANGER, (x, y), spread, 2)
            world_label(surface, x, y - 58, '增援', DANGER, 48)
        if frozen:
            draw_ice_status(surface, x, y, width, height * .85, world.clock, frozen=True, frozen_until=0)
        if kind != 'boss' and unit['hp'] < unit['max_hp']:
            Draw.rect(surface, (33, 46, 54), (x - 18, hitbox.top - 8, 36, 4), border_radius=2)
            Draw.rect(surface, DANGER, (x - 18, hitbox.top - 8, 36 * unit['hp'] / unit['max_hp'], 4), border_radius=2)
        if kind == 'prism' and 0 <= world.clock - unit.get('interrupted', -100) < 24:
            world_label(surface, x, hitbox.top - 30, '蓄能中断', MINT, 77)
        if unit['fire'] and not frozen and kind in SPECIALISTS:
            spec = SPECIALISTS[kind]
            color = (241, 157, 208) if kind == 'prism' else (124, 233, 215) if kind == 'skimmer' else AMBER
            if kind == 'burrower':
                wx, wy = unit['mark']
                world_label(surface, wx - camera, wy - 62, spec.tell, color, 66)
            else:
                charge = max(0, min(1, 1 - (unit['fire'] - world.clock) / spec.warning))
                Draw.circle(surface, color, (x + unit['facing'] * 18, y), 4 + 7 * charge, 2)
                world_label(surface, x, hitbox.top - 33, spec.tell, color, 145 if kind == 'prism' else 113)
        elif unit['fire'] and not frozen and kind == 'boss' and unit.get('move'):
            move = unit['move']
            world_label(surface, max(55, min(905, x)), hitbox.top - 38, move, AMBER, 102)
            if move in ('冰鳍突袭', '裂冰双袭'):
                sx, sy, ex, ey = unit['dash_path']
                Draw.line(surface, (151, 215, 255), (sx - camera, sy), (ex - camera, ey), 2)
                Draw.ellipse(surface, AMBER, (ex - camera - 30, ey - 8, 60, 16), 2)
            elif move == '冰棱雨':
                count = 7 if unit['phase'] == 2 else 5
                for i in range(count):
                    wx = unit['mark'][0] - camera - (count // 2 - i) * 66 + 38
                    Draw.line(surface, (151, 215, 255), (wx, 145), (wx - 8, 171), 2)
        elif unit['fire'] and not frozen and kind == 'bulwark':
            for offset in (31, 44):
                sx = x + unit['facing'] * offset
                Draw.line(surface, AMBER, (sx, hitbox.bottom - 12), (sx + unit['facing'] * 7, hitbox.bottom - 6), 2)
                Draw.line(surface, AMBER, (sx + unit['facing'] * 7, hitbox.bottom - 6), (sx, hitbox.bottom), 2)
        elif unit['fire'] and not frozen and kind != 'mortar':
            reach = 118 if kind == 'boss' else 77
            charge = max(0, min(1, 1 - (unit['fire'] - world.clock) / 52))
            end = x + reach * unit['dx'], y + reach * unit['dy']
            muzzle = x + unit['dx'] * 17, y + unit['dy'] * 12
            tint = SHOT_TINT.get(unit.get('load'), DANGER)
            Draw.line(surface, tint, muzzle, end, 1 + charge)
            Draw.circle(surface, tint, end, 6 + charge * 3, 1)
            Draw.circle(surface, tint, muzzle, 3 + charge * 4)
        elif dashing:
            for i in (1, 2, 3):
                Draw.circle(surface, (153, 132, 220), (x - i * unit['dx'] * 10, y - i * unit['dy'] * 11), 5 - i, 1)
    for shot in world.shots:
        draw_hostile_round(surface, shot, camera, world.clock)


def draw_hero(surface, x, y, tick, character, facing, low, moving, grounded, weapon, cast, shot, aim, boost, alive):
    now = tick * 1000 // 60
    shot_age = now - shot
    firing = 0 <= shot_age < 90
    pose = armed_pose(tick, low, moving, grounded)
    if cast is not None and 0 <= now - cast < CAST_POSE_MS:
        pose = 'cast'
    if not alive:
        low, pose = True, 'low'
    art = image_asset(hero_asset(character, pose))
    height = 43 if low else 65
    width = height * art.get_width() / art.get_height() if art else 52
    feet = y - (pose == 'run')
    Draw.ellipse(surface, (9, 18, 25), (x - 24, y - 3, 48, 9))
    if now < boost and alive:
        Draw.ellipse(surface, (109, 227, 222), (x - 30, y - 6, 60, 13), 2)
        for i in range(5):
            theta = tick * .12 + i * math.tau / 5
            Draw.circle(surface, (178, 246, 239), (x + math.sin(theta) * 30, y - 12 - (i * 19 + tick) % 46), 2)
    body = sprite(surface, art, x, feet, width, height, facing < 0)
    if pose == 'cast' or not alive:
        return
    gun = GUN_ART[weapon]
    image = image_asset(f'weapons/weapon_{gun.asset}.png')
    aim = aim or (facing, 0)
    hand = hand_position(x, feet, character, pose, facing)
    if image is not None:
        angle = round(math.degrees(math.atan2(aim[1], abs(aim[0]))))
        gun_image = aimed_gun(image, surface.length(gun.width), surface.length(gun.height), gun.flip, angle, facing)
        ox, oy = gun_offset(gun, (.5, .5), aim, facing)
        recoil = RECOIL[weapon] * (1 - shot_age / 90) if firing else 0
        center = surface.point((hand[0] + ox - aim[0] * recoil, hand[1] + oy - aim[1] * recoil))
        surface.blit_pixels(gun_image, gun_image.get_rect(center=center))
        if body is not None:
            body_image, body_rect = body
            grip = pygame.Rect(0, 0, surface.length(8), surface.length(6))
            grip.center = surface.point(hand)
            grip = grip.clip(body_rect)
            surface.surface.blit(body_image, grip, grip.move(-body_rect.x, -body_rect.y))
    if firing:
        draw_muzzle_flash(surface, muzzle_position(hand, gun, aim, facing), aim, weapon, 1 - shot_age / 90, scale=.62)


def draw_rescue(surface, x, y, progress, label):
    world_label(surface, x, y - 84, label, DANGER, 93)
    if progress:
        Draw.line(surface, MINT, (x - 32, y - 62), (x - 32 + 64 * progress / 72, y - 62), 3)


def draw_scene(actor, target, *, teammates=(), actor_scale=1):
    viewport = scene_bounds(target)
    episode = actor.mission.sortie.episode
    portrait = (actor.touch or episode is not None) and portrait_controls(target.get_height(), viewport.h)
    if viewport.size != target.get_size():
        target.fill((7, 19, 30))
    pixels = target.subsurface(viewport)
    surface = FieldSurface(pixels)
    camera, tick = int(actor.camera) + actor.combat_feedback.camera_kick(), actor.tick
    bg = backdrop(actor.stage, viewport.size, image_variant())
    if bg is None:
        pixels.fill((16, 46, 65))
    else:
        travel = max(0, min(1, camera / (actor.length - actor.WIDTH)))
        pixels.blit(bg, (-round((bg.get_width() - viewport.w) * travel), 0))

    control_surface = (RenderSurface(target, (960, 540), viewport.size, viewport.topleft, desktop_ui=True)
                       if (actor.touch or portrait) and viewport.size != target.get_size() else surface)
    if episode is not None:
        episode.draw(surface)
        draw_sortie_hud(actor, surface, control_surface, portrait)
        return

    draw_weather(surface, actor.stage, camera, tick)
    draw_route(surface, actor, camera, sprite)
    draw_landmarks(surface, actor, camera)
    cart = actor.encounter.rail_cart
    if cart:
        draw_rail_cart(surface, cart, camera, tick)
        if cart.x == cart.START and abs(actor.x - cart.deck.centerx) < 400:
            world_label(surface, cart.deck.centerx - camera, cart.TOP - 85, '跳上轨道车', MINT)
    draw_hazards(surface, actor.encounter, camera)
    draw_enemies(surface, actor, camera)

    player = actor.player
    now = tick * 1000 // 60
    alive = getattr(actor, 'view_alive', actor.state != 'lost')
    crouching = getattr(actor, 'crouching', False)
    x, y = actor.x - camera, actor.y
    hero_surface = scaled_surface(surface, (x, y), actor_scale)
    surface.protect_hero(x, y, crouching, actor_scale)
    if tick >= actor.safe_until or tick % 8 < 6 or not alive:
        draw_hero(hero_surface, x, y, tick, player.character, actor.facing,
                  crouching, abs(actor.vx) > 5, actor.grounded, player.current_weapon,
                  player.animation_skill_at, -1000 if now < actor.radiation.laser_until else player.last_shot_time,
                  getattr(actor, 'aim', None),
                  player.water_boost_until, alive)
    if alive and now < player.fire_shield_until and player.fire_shield_hits:
        draw_fire_shield(hero_surface, x, y, tick, crouching)
    if not alive and getattr(actor, 'view_party', False):
        draw_rescue(surface, actor.x - camera, actor.y, getattr(actor, 'rescue_progress', 0), '待救援')

    for mate in teammates:
        x, y = mate['x'] - camera, mate['y']
        if not -70 < x < 1030:
            continue
        hero_surface = scaled_surface(surface, (x, y), actor_scale)
        surface.protect_hero(x, y, mate['crouching'], actor_scale)
        shot = -1000 if now < mate.get('laser_until', 0) else mate.get('shot', -1000)
        draw_hero(hero_surface, x, y, tick, mate.get('character'), mate['facing'], mate['crouching'], mate.get('moving'),
                  mate.get('grounded', True), mate.get('weapon', 'pistol'), mate.get('cast'), shot, mate.get('aim'),
                  mate.get('boost', 0), mate['alive'])
        if mate['alive']:
            deadline, hits = mate.get('shield', (0, 0))
            if now < deadline and hits:
                draw_fire_shield(hero_surface, x, y, tick, mate['crouching'])
            world_label(surface, x, y - 87 * actor_scale, f"P{mate['slot']}", MINT, 37)
        else:
            draw_rescue(surface, x, y, mate.get('rescue', 0), '操作救援' if actor.touch else '按 F 救援')

    world_layer = RenderSurface(pixels, (960, 540), viewport.size, surface.point((-camera, 0)), desktop_ui=True)
    for bullet in actor.bullets:
        if -46 < bullet.x - camera < 1010:
            draw_round(world_layer, bullet)
    for effect in actor.visible_effects():
        draw_skill(surface, effect, camera, actor.encounter.clock)
    radiation = getattr(actor, 'radiation_view', None)
    if radiation is None:
        radiation = actor.radiation.snapshot()
    if any(radiation):
        draw_radiation(world_layer, actor.x, actor.y, radiation, actor.encounter.clock, actor.radiation.charge)
    for mate in teammates:
        radiation = mate.get('radiation', ())
        if any(radiation):
            draw_radiation(world_layer, mate['x'], mate['y'], radiation, actor.encounter.clock, mate.get('dart_charge', 0))
    actor.combat_feedback.draw(world_layer)

    surface.draw_labels()
    draw_hud(actor, surface, control_surface, portrait=portrait)
