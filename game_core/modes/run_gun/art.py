"""Paint the evacuation route at the selected resolution."""
import math
from functools import lru_cache

import pygame

from ...arcade import flipped
from ... import animation, bitmap_ui, config
from ...asset_loader import cover_image_asset, image_asset, image_variant, scale_surface_cached
from ...nameplate_hud import draw_nameplate
from ...bosses.trench import ShieldfishBoss
from ...render import RenderSurface, scaled_surface, trim_transparent
from . import BACKDROPS
from .controls import portrait_controls, scene_bounds, scene_projection, web_toolbar
from .effect_art import draw_steam, effect_beam, effect_sprite, effect_trail
from .encounter import (AIRSTRIKE_AFTERGLOW, AIRSTRIKE_FLIGHT, BOSSES, MORTAR_FLIGHT, WARNINGS,
                        shield_raised, zone_bounds)
from .feedback import draw_fire_shield, draw_round, draw_skill
from .hostile_fire import SHOT_TINT, draw_rays, draw_round as draw_hostile_round
from .hud import AMBER, DANGER, MINT, bar, draw_hud, draw_sortie_hud, draw_touch, label_image, nearby_interaction, panel
from .mission import CORE_DAMAGE, CORE_STAGES, SIGNAL_STAGES, VALVE_STAGES, VALVE_TICKS
from .pose import (CLIMB_POSES, GUN_ART, armed_pose, body_tilt_degrees, gun_offset, gun_pivot, hand_position,
                   hero_asset, muzzle_position, shoulder_position, solve_ik_2bone)
from .radiation import draw_radiation
from .mech_art import draw_mech_projectiles_and_fx, draw_titan_mech
from .rail_cart import draw_rail_cart
from .rescue_scenes import RescueScene
from .scenery import fallback_panorama, scenery_sprite, status_lamp
from .terrain_art import draw_route, draw_weather
from .skills import CAST_POSE_MS
from .specialists import SPECIALISTS
from .stage import CARGO_FLOOR, CARGO_X
from .stage_mechanics import AIR_BUFFS, HEAVY_WEAPONS
from .supplies import CREW_SUPPLIES

RECOIL = {'pistol': 2.5, 'rifle': 2.5, 'shotgun': 5, 'sniper': 6}
RECOIL_KICK = {'pistol': 5, 'rifle': 3, 'shotgun': 7, 'sniper': 8}

# (outline, sleeve, sleeve_hi, cuff, forearm, hand, hand_shade) sampled from each hero sprite.
HERO_LIMBS = {
    'fisher': ((38, 22, 16), (92, 134, 124), (124, 162, 150), (141, 172, 153),
               (250, 189, 136), (251, 180, 119), (218, 134, 84)),
    'ice': ((16, 24, 42), (46, 78, 130), (92, 146, 206), (78, 92, 112),
            (38, 60, 88), (44, 68, 108), (20, 32, 54)),
    'fire': ((42, 10, 14), (198, 22, 32), (255, 83, 58), (86, 60, 68),
             (185, 16, 26), (192, 18, 28), (118, 22, 28)),
    'water': ((10, 44, 68), (8, 176, 220), (78, 238, 248), (12, 202, 240),
              (0, 158, 209), (8, 170, 214), (0, 84, 128)),
    'radiation': ((24, 18, 34), (68, 62, 88), (138, 122, 162), (226, 206, 48),
                  (62, 58, 84), (58, 56, 82), (32, 26, 44)),
}


def _darken(color, factor=0.68):
    return tuple(max(0, round(c * factor)) for c in color)
ENEMY_ACTION_ART = {'jelly': 'animations/enemies/enemy_jellyfish_action.png',
                    'sentry': 'animations/enemies/enemy_mecha_crab_action.png',
                    'bulwark': 'animations/enemies/enemy_mecha_drill_action.png',
                    'mortar': 'animations/enemies/enemy_mecha_forge_action.png',
                    **{kind: f'animations/enemies/enemy_{spec.art}_action.png' for kind, spec in SPECIALISTS.items()}}


@lru_cache(maxsize=3)
def backdrop(stage, size, variant):
    size = round(size[0] * 1.14), size[1]
    image = cover_image_asset(f'backgrounds/{BACKDROPS[stage]}.png', size, variant=variant)
    return image if image is not None else scale_surface_cached(fallback_panorama(), size)


@lru_cache(maxsize=256)
def aimed_gun(image, width, height, native_flip, angle, facing):
    gun = scale_surface_cached(trim_transparent(image)[0], (width, height))
    if native_flip:
        gun = flipped(gun)
    if angle:
        gun = pygame.transform.rotate(gun, -angle)
    return flipped(gun) if facing < 0 else gun


@lru_cache(maxsize=128)
def _tilted_body(image, width, height, tilt_bucket, reverse):
    body = scale_surface_cached(image, (width, height))
    if tilt_bucket:
        body = pygame.transform.rotate(body, tilt_bucket)
    return flipped(body) if reverse else body


@lru_cache(maxsize=256)
def _cached_grip_hand(r, pad, facing, deg_bucket, fill, shade, outline):
    rx, ry = r + max(0, round(r * 0.18)), max(2, round(r * 0.88))
    w, h = (rx + pad) * 2 + 2, (ry + pad) * 2 + 2
    glove = pygame.Surface((w, h), pygame.SRCALPHA)
    cx, cy = w // 2, h // 2
    pygame.draw.ellipse(glove, outline, (cx - rx - pad, cy - ry - pad, (rx + pad) * 2, (ry + pad) * 2))
    pygame.draw.ellipse(glove, shade, (cx - rx, cy - ry, rx * 2, ry * 2))
    irx, iry = max(1, round(rx * 0.84)), max(1, round(ry * 0.78))
    pygame.draw.ellipse(glove, fill, (cx - irx + round(facing * rx * 0.08), cy - iry - max(1, round(ry * 0.16)),
                                      irx * 2, iry * 2))
    kx = cx + round(facing * rx * 0.18)
    ky = cy - max(1, round(ry * 0.34))
    pygame.draw.circle(glove, tuple(min(255, c + 30) for c in fill), (kx, ky), max(1, round(r * 0.24)))
    if deg_bucket:
        glove = pygame.transform.rotate(glove, deg_bucket)
    return glove


@lru_cache(maxsize=16)
def impact_flash(image):
    lit = image.copy()
    lit.fill((150, 135, 110), special_flags=pygame.BLEND_RGB_ADD)
    return lit


@lru_cache(maxsize=32)
def armed_body_art(image, character, pose):
    """Trim the baked horizontal outstretched arm with a feathered shoulder seam so 2-bone IK arms blend cleanly."""
    w, h = image.get_size()
    body = image.copy()
    if pose == 'low':
        poly = [(w * 0.65, h * 0.49), (w, h * 0.49), (w, h * 0.68), (w * 0.63, h * 0.68)]
        seam_x = round(w * 0.64)
        y0, y1 = round(h * 0.49), round(h * 0.68)
    else:
        top = 0.405 if character == 'fire' and pose == 'idle' else (0.42 if pose == 'idle' else 0.425)
        bot = 0.59 if pose == 'idle' else 0.605
        chin_x = 0.72 if character in ('fire', 'radiation') and pose == 'idle' else 0.68
        poly = [(w * chin_x, h * top), (w, h * top), (w, h * bot), (w * 0.59, h * bot), (w * 0.59, h * (top + 0.04))]
        seam_x = round(w * 0.59)
        y0, y1 = round(h * top), round(h * bot)
    pygame.draw.polygon(body, (0, 0, 0, 0), [(round(px), round(py)) for px, py in poly])
    # Feather a narrow 4px transition along the inner shoulder edge so no razor cutoff shows.
    for dx in range(1, 5):
        sx = seam_x - dx
        if 0 <= sx < w:
            factor = dx / 5.0
            for sy in range(max(0, y0), min(h, y1)):
                r, g, b, a = body.get_at((sx, sy))
                if a:
                    body.set_at((sx, sy), (r, g, b, round(a * factor)))
    return body


def draw_limb_segment(surface, p0, p1, radius, fill, highlight, outline):
    """Draw a 3-tone cel-shaded capsule limb segment with outline, shadow underside, and top highlight."""
    s0 = surface.point(p0)
    s1 = surface.point(p1)
    r = max(1, surface.length(radius))
    pad = max(1, surface.length(1.0))
    ro = r + pad
    pygame.draw.line(surface.surface, outline, s0, s1, ro * 2)
    pygame.draw.circle(surface.surface, outline, s0, ro)
    pygame.draw.circle(surface.surface, outline, s1, ro)
    shade = _darken(fill, 0.72)
    pygame.draw.line(surface.surface, shade, s0, s1, r * 2)
    pygame.draw.circle(surface.surface, shade, s0, r)
    pygame.draw.circle(surface.surface, shade, s1, r)
    # Shift the midtone slightly upward/forward to give a crisp cel-shaded underside shadow.
    dx, dy = s1[0] - s0[0], s1[1] - s0[1]
    length = math.hypot(dx, dy)
    if length > 1:
        nx, ny = -dy / length, dx / length
        if ny > 0:
            nx, ny = -nx, -ny
    else:
        nx, ny = 0.0, -1.0
    m_off = r * 0.16
    mr = max(1, round(r * 0.84))
    m0 = (round(s0[0] + nx * m_off), round(s0[1] + ny * m_off))
    m1 = (round(s1[0] + nx * m_off), round(s1[1] + ny * m_off))
    pygame.draw.line(surface.surface, fill, m0, m1, mr * 2)
    pygame.draw.circle(surface.surface, fill, m0, mr)
    pygame.draw.circle(surface.surface, fill, m1, mr)
    if length > 2 and r >= 2:
        h_off = r * 0.44
        h0 = (round(s0[0] + nx * h_off), round(s0[1] + ny * h_off))
        h1 = (round(s1[0] + nx * h_off), round(s1[1] + ny * h_off))
        pygame.draw.line(surface.surface, highlight, h0, h1, max(1, round(r * 0.42)))


def draw_grip_hand(surface, center, angle_rad, facing, radius, fill, shade, outline):
    """Draw a cached cel-shaded gloved fist oriented along the weapon axis."""
    sc = surface.point(center)
    r = max(2, surface.length(radius))
    pad = max(1, surface.length(0.95))
    deg_bucket = 5 * round((-math.degrees(angle_rad) * facing) / 5)
    glove = _cached_grip_hand(r, pad, facing, deg_bucket, fill, shade, outline)
    surface.blit_pixels(glove, glove.get_rect(center=sc))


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

    def __init__(self, pixels, *, portrait=False, projection=None):
        if projection is None:
            super().__init__(pixels, (960, 540), pixels.get_size(), (0, 0), desktop_ui=True)
            self.visible = pygame.Rect(0, 0, 960, 540)
        else:
            w, h = pixels.get_size()
            left, top = projection.scene_point((0, 0))
            right, bottom = projection.scene_point((w, h))
            self.visible = pygame.Rect(math.floor(left), math.floor(top),
                                       math.ceil(right) - math.floor(left), math.ceil(bottom) - math.floor(top))
            size = (projection.width, 540)
            super().__init__(pixels, size, tuple(v * projection.scale for v in size),
                             projection.origin, desktop_ui=True)
        self.label_size = 28 if portrait else 13
        self.label_height = 40 if portrait else 24
        self.labels = []
        self.hero_rects = []

    def protect_hero(self, x, y, crouching, scale):
        height = round((43 if crouching else 65) * scale)
        width = round(36 * scale)
        self.hero_rects.append(pygame.Rect(round(x) - width // 2, round(y) - height, width, height))

    def draw_labels(self, reserved=()):
        bounds = pygame.Rect(4, 76, self.get_size()[0] - 8, 428).clip(self.visible)
        occupied = [*self.hero_rects, *reserved]
        placed = []
        for urgent, anchor, ink, color in sorted(self.labels, key=lambda item: not item[0]):
            base = anchor.clamp(bounds)
            candidates = (base.move(dx, round(dy * self.label_height / 24)) for dx, dy in self.label_offsets)
            box = next((box for box in candidates if bounds.contains(box) and box.collidelist(occupied) < 0), None)
            if box is None and reserved:
                # A large thumb cluster can block every nearby offset. Try its edges.
                xs, ys = {base.x}, {base.y}
                for button in reserved:
                    xs.update((button.left - base.w, button.right))
                    ys.update((button.top - base.h, button.bottom))
                candidates = (pygame.Rect(x, y, *base.size) for x in sorted(xs) for y in sorted(ys))
                box = min((box for box in candidates if bounds.contains(box) and box.collidelist(occupied) < 0),
                          key=lambda box: (box.x - base.x) ** 2 + (box.y - base.y) ** 2, default=None)
            if box is None:
                continue
            occupied.append(box.inflate(4, 4))
            placed.append((box, ink, color))
            if not urgent and not box.collidepoint(anchor.center):
                edge = (max(box.left, min(anchor.centerx, box.right)),
                        max(box.top, min(anchor.centery, box.bottom)))
                effect_beam(self, 'beam', anchor.center, edge, 2, tint=color)
        for box, ink, color in placed:
            panel(self, box, color)
            self.blit_pixels(ink, ink.get_rect(center=self.point(box.center)))


def world_label(surface, x, y, value, color=AMBER, width=108, *, urgent=False):
    if x + width / 2 <= 0 or x - width / 2 >= surface.get_size()[0]:
        return
    ink = trim_transparent(label_image(value, surface.length(surface.label_size), color, False))[0]
    width = max(width, math.ceil(ink.get_width() / surface.scale) + 10)
    anchor = pygame.Rect(0, 0, width, surface.label_height)
    anchor.center = (round(x), round(y) + 12)
    surface.labels.append((urgent, anchor, ink, color))


def draw_crew(surface, actor, camera):
    supply = CREW_SUPPLIES[actor.stage]
    mission = actor.mission
    for (wx, floor), released, recruit in zip(supply.sites, mission.crew_released, mission.crew_recruits):
        x = wx - camera
        if not -80 < x < surface.get_size()[0] + 160:
            continue
        character = recruit or supply.character
        name = config.CHARACTER_DEFS[recruit].name if recruit else supply.crew
        frame = image_asset('modes/run_gun/rescue_frame.png')
        sprite(surface, frame, x, floor, 52, 60)
        if released is None:
            sprite(surface, image_asset(hero_asset(character, 'low')), x, floor - 4, 31, 39)
            scenery_sprite(surface, 'cage_door', (x-22,floor-49,44,47))
            lamp = AMBER if actor.tick % 50 < 36 else (147, 103, 62)
            status_lamp(surface, (x,floor-57), 7, lamp)
            if abs(actor.x - wx) < 160:
                key = '操作' if actor.touch else 'F'
                prompt = f'{key} 救出{name}' if recruit else f'{key} 救出{name} · {supply.ammo}'
                if actor.web_controls:
                    deck = '下层' if floor - actor.y >= 32 else '上层' if actor.y - floor >= 32 else 'SOS'
                    prompt = f'{deck} · {name}'
                world_label(surface, x, floor - 86, prompt, AMBER, 154, urgent=bool(recruit))
            else:
                world_label(surface, x, floor - 86, f'SOS · {name}' if recruit else 'SOS', AMBER, 112 if recruit else 47)
        else:
            # An open frame remains visible when the rescued crew have reached safety.
            status_lamp(surface, (x,floor-57), 7, MINT)
            bitmap_ui.badge(surface, 'check', (x-4,floor-28), 26, MINT)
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
        if not -60 < x < surface.get_size()[0] + 60:
            continue
        weapon = config.WEAPON_DEFS[key]
        if collected is not None:
            if 0 <= actor.tick - collected < 108:
                world_label(surface, x, floor - 71, f'已拾取{weapon.name}', MINT, 125, urgent=True)
            continue
        y = floor - 10 - round(3 * math.sin(actor.tick / 12))
        gun = GUN_ART[key]
        pw, ph = round(gun.width * 0.82), gun.height * 0.82
        sw = max(48, round(pw * 1.1))
        scenery_sprite(surface, 'contact_shadow', (x - sw / 2, floor - 3, sw, 8))
        bitmap_ui.stamp(surface, 'meter', (x - sw * 0.42, floor - 2, sw * 0.84, 3), weapon.color)
        art = image_asset(f'weapons/weapon_{gun.asset}.png')
        if art is not None:
            sprite(surface, trim_transparent(art)[0], x, y, pw, ph, gun.flip)
        world_label(surface, x, y - 53, f'拾取{weapon.name}', weapon.color, 115, urgent=True)


def draw_operation(surface, actor, camera):
    ops = actor.mission.operations
    spec = ops.current
    if not spec or not ops.active:
        return
    tick = actor.tick
    gate = spec.gate - camera
    if -35 < gate < surface.get_size()[0] + 35:
        floor = actor.encounter.floor(spec.gate, 474).top
        scenery_sprite(surface, 'lift_rail', (gate-11,100,22,floor-96))
        effect_beam(surface, 'beam', (gate, 103), (gate, floor), 25,
                    tint=(255, 152, 100), opacity=206 + 37 * math.sin(tick * .18))
        world_label(surface, gate, 86, spec.title, DANGER, 115)
    if spec.task in ('assault', 'command'):
        for unit in actor.encounter.units:
            x = unit['x'] - camera
            if unit['hp'] > 0 and unit.get('operation') == ops.index and -12 < x < surface.get_size()[0] + 12:
                y = actor.encounter.box(unit).top - 17 + math.sin(tick / 9) * 2
                if 'command_shield' in unit:
                    if unit['command_shield']:
                        box = actor.encounter.box(unit).inflate(24, 22).move(-camera, 0)
                        effect_sprite(surface, 'energy_shield', *box.center, box.w, box.h, opacity=205)
                    world_label(surface, x, y - 27, '指挥官 · 有盾' if unit['command_shield'] else '指挥官 · 破盾',
                                AMBER, 100)
                else:
                    bitmap_ui.badge(surface, 'pointer', (x,y-3), 15, DANGER)
    elif spec.task == 'recover':
        socket = spec.gate - 78
        sx, sy = socket - camera, actor.terrain.floor_y(socket)
        if -70 < sx < surface.get_size()[0] + 70:
            scenery_sprite(surface, 'power_socket', (sx - 20, sy - 48, 40, 48))
            world_label(surface, sx, sy - 87, '接线座', AMBER, 64)
        if ops.cell:
            cx, cy = ops.cell
            x = cx - camera
            y = cy if ops.carrier is not None else cy - 9 + 3 * math.sin(tick / 9)
            sprite(surface, image_asset('modes/run_gun/portable_cell.png'), x, y, 40, 29)
            if ops.carrier is None:
                world_label(surface, x, y - 60, '电芯', MINT, 54)
    elif spec.task == 'breach':
        for relay in ops.relays:
            box = ops.relay_box(relay).move(-camera, 0)
            if box.right < 0 or box.left > surface.get_size()[0]:
                continue
            scenery_sprite(surface, 'relay_mount', (box.left - 7, box.bottom - 10, box.w + 14, 10))
            if relay[2] <= 0:
                continue
            sprite(surface, image_asset('modes/run_gun/power_relay.png'), box.centerx, box.bottom, box.w, box.h)
            bar(surface, (box.left,box.top-9,box.w,5), relay[2]/relay[3], AMBER)
    else:
        x = ops.drone_x - camera
        if -90 < x < surface.get_size()[0] + 90:
            y = actor.encounter.floor(ops.drone_x, 474).top - 78 + 5 * math.sin(tick / 13)
            if actor.stage == 0:
                name, width, height = 'harbor/buoy', 34, 47
            elif actor.stage == 3:
                name, width, height = 'lift', 40, 55
            else:
                name, width, height = 'escort_rov', 76, 42
            sprite(surface, image_asset(f'modes/run_gun/{name}.png'), x, y, width, height)
            linked = abs(actor.x - ops.drone_x) <= 150
            tint = MINT if linked else AMBER
            bitmap_ui.stamp(surface, 'ring', (x-28,y,56,7), tint)
            world_label(surface, x, y - 71, '导航中' if linked else '靠近护送', tint, 75)


def draw_landmarks(surface, actor, camera):
    draw_crew(surface, actor, camera)
    draw_weapon_pickups(surface, actor, camera)
    draw_operation(surface, actor, camera)
    sortie = actor.mission.sortie
    station = sortie.station
    x = station.x - camera
    if -80 < x < surface.get_size()[0] + 80:
        floor = actor.terrain.floor_y(station.x)
        lit = sortie.finished_at is None
        color = MINT if lit else (85, 118, 123)
        box = x - 35, floor - 99, 68, 99
        scenery_sprite(surface, 'handover_station', box)
        status_lamp(surface, (x-1, floor-90), 9, color)
        if lit:
            world_label(surface, x, floor - 125, station.name, color, 132)
    for canister in actor.encounter.canisters:
        x, y, hp = canister
        if hp <= 0 or not camera - 30 < x < camera + surface.get_size()[0] + 30:
            continue
        box = actor.encounter.canister_box(canister).move(-camera, 0)
        sprite(surface, image_asset('modes/run_gun/fuel_canister.png'), box.centerx, box.bottom, box.w, box.h)
    for index, marker in enumerate(actor.markers):
        x = marker - camera
        if -30 < x < surface.get_size()[0] + 30:
            y = actor.encounter.floor(marker).top
            tint = MINT if actor.marker_index > index else (163, 142, 103)
            scenery_sprite(surface, 'checkpoint_post', (x - 3, y - 32, 6, 33))
            scenery_sprite(surface, 'checkpoint_light', (x - 8, y - 41, 16, 16), tint=tint)
    if actor.stage == 0:
        x = 2580 - camera
        if -70 < x < surface.get_size()[0] + 70:
            world_label(surface, x, 361, '甲板捷径')
            world_label(surface, x, 433, '货舱 · 物资')
        if not actor.mission.cargo and camera - 50 <= CARGO_X <= camera + surface.get_size()[0] + 50:
            x, y = CARGO_X - camera, CARGO_FLOOR
            sprite(surface, image_asset('modes/run_gun/crate.png'), x, y, 61, 48)
            bitmap_ui.frame(surface, (x-29,y-44,58,40), AMBER)
            if abs(actor.x - CARGO_X) < 148:
                label = '回收物资' if actor.web_controls else ('操作  回收物资' if actor.touch else 'F  回收物资')
                world_label(surface, x, y - 83, label)

    x = actor.EXIT - camera
    if x > surface.get_size()[0] + 190:
        return
    ready = actor.mission.ready(actor.encounter)
    marker_color = MINT if ready else AMBER
    scenery_sprite(surface, 'exit_flag', (x - 1, 319, 96, 80), tint=marker_color)
    if ready:
        world_label(surface, x + 33, 299, '撤离区', MINT, 72)
    if actor.stage == 0:
        winch = actor.mission.winch_x - camera
        scenery_sprite(surface, 'winch_base', (winch - 27, 369, 54, 31))
        theta = actor.tick * .17 if actor.mission.winch_at is not None else .23
        scenery_sprite(surface, 'winch_wheel', (winch - 18, 347, 36, 36), angle=-5 * round(math.degrees(theta) / 5))
        if actor.encounter.boss['hp'] <= 0 and abs(actor.x - actor.mission.winch_x) < 185 and not ready:
            trigger = '操作  启动绞盘' if actor.touch else 'F  启动绞盘'
            if actor.web_controls:
                trigger = '救援绞盘'
            world_label(surface, winch, 321, '绞盘运转中' if actor.mission.winch_at is not None else trigger)
    elif actor.stage in VALVE_STAGES:
        for i, value in enumerate(actor.objectives):
            valve = x - 155 + i * 120
            tint = MINT if value >= VALVE_TICKS else AMBER
            box = valve - 18, 328, 36, 36
            scenery_sprite(surface, 'objective_valve', box)
            scenery_sprite(surface, 'objective_valve_indicator', box, tint=tint)
            if 0 < value < VALVE_TICKS:
                bar(surface, (valve-13,367,26,3), value/VALVE_TICKS, tint)
            if actor.stage in (3, 7, 10) and value < VALVE_TICKS:
                label = {3: '落桥绞盘', 7: '地热阀', 10: '排风阀'}[actor.stage]
                world_label(surface, valve, 303, label, tint, 78)
    elif actor.stage in CORE_STAGES:
        for i, value in enumerate(actor.objectives):
            if value < CORE_DAMAGE:
                core = actor.core_rect(i).move(-camera, 0)
                scenery_sprite(surface, 'objective_core', core)
                status_lamp(surface, core.center, 12+2*((actor.tick//6)%4), (255,229,154))
                if actor.stage == 8:
                    world_label(surface, core.centerx, core.top - 25, '潮印', AMBER, 60)
    elif actor.stage in SIGNAL_STAGES:
        lx = x - 130
        scenery_sprite(surface, 'signal_mast', (lx - 13, 301, 26, 99))
        scenery_sprite(surface, 'signal_rim', (lx - 20, 281, 40, 40), tint=marker_color)
        status_lamp(surface, (lx,301), 10+2*(actor.objectives[0]//7), (255,238,174))
        if ready and actor.stage == 6:
            effect_beam(surface, 'beam', (lx,301), (lx+320,223+38*math.sin(actor.tick/46)), 12, tint=(254,227,157))
        if actor.stage in (9, 11):
            label = '撤离舱信标' if actor.stage == 9 else '空运艇信标'
            world_label(surface, lx, 257, label, MINT if ready else AMBER, 90)


def draw_mortar_round(surface, zone, clock, camera):
    _, wx, floor, start, _, origin_x, origin_y = zone
    x, ox = wx - camera, origin_x - camera
    if clock >= start:
        age = (clock - start) / 13
        effect_sprite(surface, 'blast', x, floor - 29, 58 + age * 49, 50 + age * 32,
                      opacity=230 * (1 - age))
        return

    progress = 1 - (start - clock) / MORTAR_FLIGHT
    tint = DANGER if start - clock < 17 else AMBER
    if -55 <= x <= surface.get_size()[0] + 55:
        world_label(surface, x, floor - 81, WARNINGS['mortar'], tint, 79, urgent=True)
    head_x = ox + (x - ox) * progress
    head_y = origin_y + (floor - origin_y) * progress - 510 * progress * (1 - progress)
    effect_trail(surface, 'amber_bolt', head_x, head_y, x - ox,
                 floor - origin_y - 510 * (1 - 2 * progress), 30, 20)


def draw_bombing_run(surface, strike, clock, camera):
    wx, floor, impact, direction = strike[:4]
    x = wx - camera
    age = clock - impact
    flight = AIRSTRIKE_FLIGHT + age
    release = 25
    run_y = min(floor - 40, max(131, floor - 265))
    plane_x = x + direction * (flight - release) * 14
    plane_y = run_y - .031 * (flight - release) ** 2
    effect_trail(surface, 'amber_bolt', plane_x - 87 * direction, plane_y + 10,
                 direction, 0, 52 + 6 * math.sin(clock * .53), 18)
    sprite(surface, image_asset('modes/run_gun/sortie_bomber.png'),
           plane_x, plane_y + 39, 188, 78, direction < 0)

    if age < 0:
        if -55 <= x <= surface.get_size()[0] + 55:
            world_label(surface, x, floor - 82, '友方空袭', MINT, 85)
        effect_sprite(surface, 'effects/skills/emp-burst-ring.png', x, floor - 4, 96, 20,
                      tint=MINT, opacity=180 + 55 * math.sin(flight * .36))
        if flight >= release:
            drop = (flight - release) / (AIRSTRIKE_FLIGHT - release)
            y = run_y + 31 + (floor - run_y - 31) * drop ** 1.63
            effect_trail(surface, 'amber_bolt', x, y - 4, 0, 1, 53, 19)
            effect_sprite(surface, 'effects/fisher_grenade.png', x, y, 24, 25, angle=270)
        return

    fade = 1 - age / AIRSTRIKE_AFTERGLOW
    effect_sprite(surface, 'effects/skills/fire-armor-ring.png', x, floor - 11,
                  62 + 13 * age, 14 + 2 * age, opacity=250 * fade)
    for side in (-1, 1):
        effect_sprite(surface, 'dust', x + side * (28 + 4 * age), floor - 16 - age,
                      66 + 3 * age, 34 + 2 * age, tint=(180, 136, 113), opacity=230 * fade)
    effect_sprite(surface, 'blast', x, floor - 49 - 4 * age, 96 + 6 * age, 101 + 8 * age,
                  opacity=255 * fade ** .65)
    effect_sprite(surface, 'effects/skills/fire-impact.png', x, floor - 43, 85 + 9 * age, 91 + 6 * age,
                  opacity=max(0, 255 - 24 * age))
    for spark in range(6):
        heading = -2.94 + spark * .55
        dx, dy = math.cos(heading), math.sin(heading)
        distance = 13 + age * (5 + spark % 3)
        effect_sprite(surface, 'amber_bolt', x + dx * distance, floor - 25 + dy * distance,
                      18 + age, 7, angle=-math.degrees(heading), opacity=255 * fade)


HAZARD_ART = {
    'shockwave': 'bosses/ancient_whale/effects/whale_reef_crescent.png',
    'wave': 'bosses/ancient_whale/effects/whale_reef_crescent.png',
    'geyser': 'bosses/ancient_whale/effects/whale_breach_column.png',
    'drill': 'bosses/mecha_lizard/effects/mecha_plasma_rail.png',
    'lava': 'effects/skills/fire-impact.png',
    'surge': 'surge',
    'anchor': 'anchor',
}


def draw_hazards(surface, encounter, camera):
    draw_rays(surface, encounter.rays, camera, encounter.clock)
    for strike in encounter.airstrikes:
        draw_bombing_run(surface, strike, encounter.clock, camera)
    for zone in encounter.zones:
        kind, _, _, start = zone[:4]
        if kind == 'mortar':
            draw_mortar_round(surface, zone, encounter.clock, camera)
            continue
        area = zone_bounds(zone).move(-camera, 0)
        if area.right < 0 or area.left > surface.get_size()[0]:
            continue
        if kind == 'steam':
            active = encounter.clock >= start
            draw_steam(surface, area.centerx, area.bottom, area.w, area.h, encounter.clock, active=active)
        if encounter.clock < start:
            color = (239, 171, 91)
            world_label(surface, area.centerx, max(119, area.top - 29), WARNINGS[kind], color, 116, urgent=True)
            continue
        if kind != 'steam':
            height = area.h
            if kind == 'anchor':
                height *= min(1, (encounter.clock - start + 3) / 6)
            effect_sprite(surface, HAZARD_ART[kind], area.centerx, area.bottom - height / 2, area.w, height)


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
            axe = unit.get('move') in ('刮轨', '刮轨重斩', '铁牛暴走')
            path = 'boss_niu_axe_sequence' if axe else 'boss_niu_actions'
            sheet = image_asset(f'bosses/niu/{path}.png')
            if sheet is not None:
                index = (1 if charging else min(3, 2 + since // 14)) if axe else (
                    2 if unit.get('move') == '车顶切割' else 3)
                return quarter_pose(sheet, index)
        swim = image_asset('bosses/niu/boss_niu_swim.png')
        if swim is not None:
            return quarter_pose(swim, clock // 9 % 4)
        return image_asset('bosses/niu/boss_niu_scooter.png')
    if asset == 'boss_mecha_lizard':
        return animation.frame(asset, 2 + clock // 9 % 3 if charging else 6 if since < 23 else clock // 28 % 2)
    if asset == 'boss_orochi':
        if charging or since < 30:
            pose = 'laser' if unit.get('move') in ('祭坛光束', '潮印灵珠') else 'slam'
            return image_asset(f'bosses/orochi/boss_orochi_{pose}.png')
        return None
    if asset == 'boss_shieldfish':
        row = 1 if moving else 2 if charging or since < 26 else 0
        return ShieldfishBoss.pose(row, clock // 8 % 6)
    if asset == 'zongzong':
        if charging or since < 30 or moving:
            move = unit.get('move', '')
            action = 'bomb' if move in ('粽弹连投', '天降巨粽') else 'wave' if move in ('双钳浪', '风眼', '双雷环', '粽叶回旋') else 'attack'
            index = 1 if charging else 2 if moving or since < 12 else 3
            return animation.frame(f'boss_zongzong_{action}', index)
        return None
    if charging or since < 30 or moving:
        index = 1 if charging else 2 if moving or since < 12 else 3
        beam = unit.get('move') in ('系缆', '落雷', '交叉雷', '深渊吐息', '热能扫射', '过载热切', '赤钳合击')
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
        if hp > 0 and camera - 70 < origin < camera + surface.get_size()[0] + 70:
            rect = actor.crab_rect(origin)
            sprite(surface, image_asset('enemies/enemy_crab.png'), rect.centerx - camera, rect.bottom + 3, 48, 37)
            if origin in world.frozen_crabs:
                effect_sprite(surface, 'ice_shell', rect.centerx - camera, rect.centery, 48, 37, opacity=171)
    for unit in world.units:
        x, y = unit['x'] - camera, unit['y']
        if unit['hp'] <= 0 or not -110 < x < surface.get_size()[0] + 110:
            continue
        kind = unit['kind']
        hitbox = world.box(unit)
        width, height = hitbox.size if kind == 'turret' else (hitbox.w * 1.2, hitbox.h * 1.15)
        frozen = world.clock < unit.get('frozen_until', 0)
        recoil = max(0, 6 - (world.clock - unit.get('recoil', -20)))
        hit_age = world.clock - unit.get('hit', -1000)
        dashing = kind in ('jelly', 'rusher') and world.clock < unit.get('dash_until', 0)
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
        if digging:
            _, floor = unit['mark']
            effect_sprite(surface, 'dust', x, min(y, floor) - 7, 44, 18, opacity=218)
        else:
            sprite(surface, image, x - unit['facing'] * recoil * .66,
                   hitbox.bottom + flinch * push_y, width, height, unit['facing'] > 0)
        if kind == 'boss':
            if world.clock < unit.get('phase_armor_until', 0):
                effect_sprite(surface, 'energy_shield', x, y, width * 1.05, height * 1.05,
                              opacity=150, tint=(255, 148, 86))
            elif world.clock < unit.get('overheat_until', 0):
                pulse = 0.85 + 0.15 * math.sin(world.clock * 0.4)
                effect_sprite(surface, 'muzzle', x, y - 14, width * 0.65 * pulse, height * 0.65 * pulse,
                              opacity=165, tint=(255, 226, 142))
            blink = unit.get('blink_target')
            if blink is not None and unit['fire'] > world.clock:
                bx = blink[0] - camera
                if -80 < bx < surface.get_size()[0] + 80:
                    effect_sprite(surface, 'energy_shield', bx, blink[1], 88, 88,
                                  opacity=175, tint=(192, 118, 255))
            if world.clock < unit.get('pull_until', 0) or world.clock < unit.get('wind_until', 0):
                pulling = world.clock < unit.get('pull_until', 0)
                tint = (128, 236, 255) if pulling else (196, 172, 255)
                flow = unit.get('pull_dir', 1) if pulling else unit.get('wind_dir', -1)
                for i in range(4):
                    fx = ((world.clock * 9 * flow + i * 190) % 720) + 120
                    fy = 250 + i * 42
                    effect_beam(surface, 'beam', (fx, fy), (fx + flow * 48, fy), 4, opacity=140, tint=tint)
        if kind == 'bulwark':
            side = unit['facing']
            if shield_raised(unit, world.clock):
                edge = x + side * 24
                sprite(surface, image_asset('modes/run_gun/effects/bulwark_shield.png'),
                       edge, y + 25, 21, 50, side < 0)
            if world.clock - unit['armor_hit'] < 32:
                label = '集火破盾 / 绕后' if unit['armor'] else '破盾'
                world_label(surface, x, hitbox.top - 36, label, MINT if unit['armor'] else AMBER,
                            114 if unit['armor'] else 56)
        if world.clock < unit.get('arrives', 0):
            effect_sprite(surface, 'dust', x, hitbox.bottom - 5, 55, 20, opacity=155)
            world_label(surface, x, y - 58, '增援', DANGER, 48, urgent=True)
        if frozen:
            effect_sprite(surface, 'ice_shell', x, y, width * 1.08, height, opacity=171)
        if kind != 'boss' and unit['hp'] < unit['max_hp']:
            bar(surface, (x-18,hitbox.top-8,36,4), unit['hp']/unit['max_hp'], DANGER)
        if kind == 'prism' and 0 <= world.clock - unit.get('interrupted', -100) < 24:
            world_label(surface, x, hitbox.top - 30, '蓄能中断', MINT, 77, urgent=True)
        if not unit['fire'] or frozen:
            continue
        if kind in SPECIALISTS:
            spec = SPECIALISTS[kind]
            color = (241, 157, 208) if kind == 'prism' else (124, 233, 215) if kind == 'skimmer' else AMBER
            if kind == 'burrower':
                wx, wy = unit['mark']
                world_label(surface, wx - camera, wy - 62, spec.tell, color, 66, urgent=True)
            else:
                label_width = 145 if kind == 'prism' else 113 if kind == 'sapper' else 60
                world_label(surface, x, hitbox.top - 33, spec.tell, color, label_width, urgent=True)
        elif kind == 'boss':
            if unit.get('move'):
                world_label(surface, max(55, min(905, x)), hitbox.top - 38, unit['move'],
                            AMBER, 102, urgent=True)
        else:
            size = 12 + (unit['fire'] - world.clock) % 8
            muzzle = x + unit['facing'] * 16, y - (20 if kind == 'mortar' else 3)
            tint = SHOT_TINT.get(unit.get('load'), AMBER)
            effect_sprite(surface, 'muzzle', *muzzle, size, size, tint=tint, opacity=192)
    for shot in world.shots:
        draw_hostile_round(surface, shot, camera, world.clock)


def draw_hero(surface, x, y, tick, character, facing, low, moving, grounded, weapon, cast, shot, aim, boost, alive,
              *, climbing=False, vy=0.0, dodge=0, melee=0):
    now = tick * 1000 // 60
    shot_age = now - shot
    firing = 0 <= shot_age < 90
    climbing = climbing and alive
    low = (low or dodge > 0) and not climbing
    pose = armed_pose(tick, low, moving, grounded, climb_y=y if climbing else None)
    if not climbing and cast is not None and 0 <= now - cast < CAST_POSE_MS:
        pose = 'cast'
    if not alive:
        low, pose = True, 'low'
    art = image_asset(hero_asset(character, pose))
    is_climb = pose in CLIMB_POSES
    # Unified 65px standing/climbing height eliminates the abrupt +23% scale pop on ladder grab.
    height = 43 if low else 65
    width = height * art.get_width() / art.get_height() if art else 52
    air_tuck = -2 if (not grounded and not climbing and vy < -80) else (1 if (not grounded and not climbing and vy > 120) else 0)
    feet = y + (1 if is_climb else (-(pose == 'run') + air_tuck))
    if not climbing:
        shadow_w = 34 if not grounded else 48
        scenery_sprite(surface, 'contact_shadow', (x - shadow_w / 2, y - 3, shadow_w, 9))
    if now < boost and alive:
        effect_sprite(surface, 'water_aura', x, y - 7, 67, 29, opacity=152 + 38 * math.sin(tick * .2))
    armed_rig = alive and pose in ('idle', 'run', 'low') and art is not None and dodge <= 0
    gun = GUN_ART[weapon]
    image = image_asset(f'weapons/weapon_{gun.asset}.png')
    if is_climb and alive:
        # Rear-view climb: steady orientation (no mid-ladder flicker) + tactical sling strap + rhythmic weapon sway.
        sprite(surface, art, x, feet, width, height, False)
        sway = math.sin(feet * 0.24) * 1.4
        strap_top = surface.point((x - 8, feet - 48))
        strap_bot = surface.point((x + 8, feet - 22))
        pygame.draw.line(surface.surface, (36, 32, 28), strap_top, strap_bot, max(2, surface.length(2.4)))
        pygame.draw.line(surface.surface, (86, 76, 62), strap_top, strap_bot, max(1, surface.length(1.1)))
        if image is not None:
            holster_w = surface.length(gun.width * 0.78)
            holster_h = surface.length(gun.height * 0.78)
            slung = aimed_gun(image, holster_w, holster_h, gun.flip, -54, 1)
            back = surface.point((x + sway * 0.5, feet - 35 + abs(sway) * 0.3))
            surface.blit_pixels(slung, slung.get_rect(center=back))
        return
    if dodge > 0 and alive and art is not None:
        # Dynamic combat roll / dash visual with subtle forward tilt and motion trail.
        roll_tilt = -facing * ((dodge * 28) % 360)
        rolled = _tilted_body(art, surface.length(width), surface.length(height), 15 * round(roll_tilt / 15), facing < 0)
        rect = rolled.get_rect(midbottom=surface.point((x, feet)))
        surface.blit_pixels(rolled, rect)
        effect_sprite(surface, 'muzzle', x - facing * 14, feet - 20, 26, 12,
                      angle=0 if facing > 0 else 180, opacity=128, tint=(180, 232, 255))
        return
    if not armed_rig:
        sprite(surface, art, x, feet, width, height, facing < 0)
        if pose == 'cast' or not alive:
            return
    aim = aim or (facing, 0)
    hand = hand_position(x, feet, character, pose, facing)
    strength = (1 - shot_age / 90) if firing else 0.0
    recoil = RECOIL[weapon] * strength
    kick = RECOIL_KICK[weapon] * strength
    base_rad = math.atan2(aim[1], facing * aim[0])
    render_rad = base_rad - math.radians(kick)
    render_aim = (facing * math.cos(render_rad), math.sin(render_rad))
    pivot = gun_pivot(hand, gun, facing, render_aim)
    recoil_x, recoil_y = aim[0] * recoil, aim[1] * recoil
    grip_world = (pivot[0] - recoil_x, pivot[1] - recoil_y)
    forend_pt = gun.forend or gun.grip
    fx, fy = gun_offset(gun, forend_pt, render_aim, facing)
    forend_world = (pivot[0] + fx - recoil_x, pivot[1] + fy - recoil_y)
    key = character if character in HERO_LIMBS else 'fisher'
    outline, sleeve, sleeve_hi, cuff, forearm, palm, palm_shade = HERO_LIMBS[key]
    is_long_gun = gun.width >= 40
    bend_hint = (-facing * (0.45 if is_long_gun else 0.35), 1.0)
    tilt_deg = 2 * round(body_tilt_degrees(aim, facing, grounded, vy) / 2)
    if armed_rig:
        near_sh = shoulder_position(x, feet, key, pose, facing)
        # Transmit a fraction of weapon recoil into the shoulder socket for tactile punch.
        near_sh = (near_sh[0] - recoil_x * 0.35, near_sh[1] - recoil_y * 0.25)
        far_sh = (near_sh[0] + facing * (3.2 if is_long_gun else 2.2), near_sh[1] - 0.8)
        arm_scale = 0.88 if pose == 'low' else 1.0
        far_len = (11.6 if is_long_gun else 10.6) * arm_scale
        near_len = (10.2 if is_long_gun else 9.8) * arm_scale
        far_el = solve_ik_2bone(far_sh, forend_world, far_len, far_len, bend_hint=bend_hint)
        near_el = solve_ik_2bone(near_sh, grip_world, near_len, near_len, bend_hint=bend_hint)
        # Layer 1: Far-side support arm (behind body & gun).
        draw_limb_segment(surface, far_sh, far_el, 2.6, _darken(sleeve, 0.72), _darken(sleeve_hi, 0.72), outline)
        draw_limb_segment(surface, far_el, forend_world, 2.3, _darken(forearm, 0.78), _darken(palm, 0.82), outline)
        # Layer 2: Arm-trimmed hero body with subtle jump/aim posture tilt.
        body_surf = armed_body_art(art, key, pose)
        if tilt_deg:
            tilted = _tilted_body(body_surf, surface.length(width), surface.length(height), tilt_deg, facing < 0)
            surface.blit_pixels(tilted, tilted.get_rect(midbottom=surface.point((x, feet))))
        else:
            sprite(surface, body_surf, x, feet, width, height, facing < 0)
    # Layer 3: Weapon sprite (angle quantized to 3 deg steps for cache hit rate).
    if image is not None:
        angle = 3 * round(math.degrees(render_rad) / 3)
        gun_image = aimed_gun(image, surface.length(gun.width), surface.length(gun.height), gun.flip, angle, facing)
        ox, oy = gun_offset(gun, (.5, .5), render_aim, facing)
        center = surface.point((pivot[0] + ox - recoil_x, pivot[1] + oy - recoil_y))
        surface.blit_pixels(gun_image, gun_image.get_rect(center=center))
    if armed_rig:
        # Layer 4: Front support hand cradling the handguard / pump / forend.
        draw_grip_hand(surface, forend_world, render_rad, facing, 2.5, _darken(palm, 0.92), _darken(palm_shade, 0.9), outline)
        # Layer 5: Near-side shooting arm tucked in front of the buttstock + trigger hand.
        draw_limb_segment(surface, near_sh, near_el, 3.1, sleeve, sleeve_hi, outline)
        cuff_pt = (near_el[0] + (grip_world[0] - near_el[0]) * 0.22,
                   near_el[1] + (grip_world[1] - near_el[1]) * 0.22)
        draw_limb_segment(surface, near_el, cuff_pt, 3.0, cuff, sleeve_hi, outline)
        draw_limb_segment(surface, cuff_pt, grip_world, 2.5, forearm, palm, outline)
        draw_grip_hand(surface, grip_world, render_rad, facing, 2.6, palm, palm_shade, outline)
    if melee > 0 and alive:
        # Metal Slug-style close-quarters combat slash arc using an existing effect sprite.
        arc_x = x + facing * 28
        arc_y = feet - 32
        effect_sprite(surface, 'ice_blades', arc_x, arc_y, 40, 28,
                      angle=0 if facing > 0 else 180, opacity=min(240, melee * 26), tint=(255, 242, 185))
    if firing:
        mx, my = muzzle_position(hand, gun, render_aim, facing)
        mx -= recoil_x
        my -= recoil_y
        reach = 16 + (24 if weapon == 'sniper' else 18 if weapon == 'shotgun' else 14) * strength
        flash_h = 24 if weapon == 'shotgun' else (20 if weapon == 'sniper' else 16)
        effect_beam(surface, 'muzzle', (mx, my), (mx + render_aim[0] * reach, my + render_aim[1] * reach),
                    flash_h, opacity=240 * strength)


def supply_sprite(surface, name, x, y, w, h, *, reverse=False, angle=0, opacity=255, tint=None):
    image = image_asset(f'modes/run_gun/supply/{name}.png')
    if image is None:
        return
    if reverse:
        image = flipped(image)
    scale = min(w / image.get_width(), h / image.get_height())
    effect_sprite(surface, image, x, y, image.get_width() * scale, image.get_height() * scale,
                  angle=angle, opacity=opacity, tint=tint)


def draw_sky_pods(surface, encounter, camera, tick):
    for px, py, vx, _, _, code, _ in getattr(encounter, 'sky_pods', ()):
        sx = px - camera
        if not -110 < sx < surface.get_size()[0] + 110:
            continue
        spec = AIR_BUFFS.get(code)
        if spec is None:
            continue
        facing = 1 if vx >= 0 else -1
        pulse = .83 + .17 * math.sin(tick * .24)
        supply_sprite(surface, 'exhaust', sx - facing * 37, py, 61, 27,
                      reverse=facing < 0, opacity=int(230 * pulse), tint=spec.color)
        supply_sprite(surface, 'shuttle', sx, py, 52, 30, reverse=facing < 0)
        supply_sprite(surface, f'pickup_{code.lower()}', sx, py, 17, 16)
        world_label(surface, sx, py - 39, spec.short, spec.color, 34)


def draw_air_buff_aura(surface, x, y, tick, code, shield=0, *, low=False):
    if code not in AIR_BUFFS:
        return
    cy = y - (22 if low else 33)
    scale = 0.86 if low else 1.0
    pulse = .84 + .16 * math.sin(tick * .22)
    if code == 'NOVA':
        phase = tick * .14
        orbit_x = 48 * scale
        orbit_y = y - (30 if low else 46)
        for sign in (-1, 1):
            ang = phase + (0 if sign > 0 else math.pi)
            ox = x + math.cos(ang) * orbit_x
            oy = orbit_y + math.sin(ang * 2) * 12
            supply_sprite(surface, 'nova_drone', ox, oy, 26, 21,
                          reverse=sign < 0, opacity=int(220 * pulse))
    elif code == 'PRISM':
        size = 120 * scale
        supply_sprite(surface, 'prism_aura', x, cy, size, size,
                      angle=((tick * 2) // 6 * 6) % 360, opacity=int(168 * pulse))
    elif code == 'OVERDRIVE':
        size = 122 * scale
        supply_sprite(surface, 'overdrive_aura', x, cy, size, size,
                      angle=((tick * 3) // 6 * 6) % 360, opacity=int(176 * pulse))
    elif code == 'AEGIS':
        size = 118 * scale
        supply_sprite(surface, 'aegis_aura', x, cy, size, size,
                      opacity=int(min(185, 82 + shield * 34) * pulse))
        orbit = 50 * scale
        for n in range(shield):
            a = tick * .09 + n * math.tau / shield
            supply_sprite(surface, 'pickup_aegis', x + math.cos(a) * orbit, cy + math.sin(a) * orbit,
                          12, 12, opacity=195)
    elif code == 'METEOR':
        supply_sprite(surface, 'meteor_beacon', x, y - (70 if low else 88) + math.sin(tick * .15) * 3,
                      43, 34, opacity=int(230 * pulse))


def draw_rescue(surface, x, y, progress, label):
    world_label(surface, x, y - 84, label, DANGER, 93)
    if progress:
        bar(surface, (x-32,y-63,64,3), progress/72, MINT)


_OVERHEAD_HP_HOLD_TICKS = 180
_OVERHEAD_HP_FADE_TICKS = 24


def draw_overhead_hp(surface, x, y, hp, max_hp, tick, *, last_hurt_tick=-999, crouching=False, actor_scale=1.0):
    """Compact 5-pip HP bar right above the hero: shown for 3s after damage or persistently when HP <= 2."""
    max_hp = max(1, int(max_hp))
    hp = max(0, min(max_hp, int(hp)))
    hurt_age = tick - last_hurt_tick
    low_hp = hp <= 2
    recently_hurt = 0 <= hurt_age < _OVERHEAD_HP_HOLD_TICKS
    if not low_hp and not recently_hurt:
        return
    alpha = 1.0
    if not low_hp and hurt_age > _OVERHEAD_HP_HOLD_TICKS - _OVERHEAD_HP_FADE_TICKS:
        alpha = max(0.0, (_OVERHEAD_HP_HOLD_TICKS - hurt_age) / _OVERHEAD_HP_FADE_TICKS)
    if alpha <= 0.05:
        return

    pip_w, pip_h, gap, pad = 6, 3, 2, 2
    total_w = max_hp * pip_w + (max_hp - 1) * gap + pad * 2
    total_h = pip_h + pad * 2
    bar_x = x - total_w / 2
    bar_y = y - (48 if crouching else 66) * actor_scale
    box = pygame.Rect(surface.rect((bar_x, bar_y, total_w, total_h)))
    if box.w <= 2 or box.h <= 2:
        return

    overlay = pygame.Surface(box.size, pygame.SRCALPHA)
    pulse = 0.5 + 0.5 * math.sin(tick * 0.24) if not config.reduced_effects else 1.0
    if hp <= 1:
        fill_color = (255, round(78 + 46 * pulse), round(66 + 34 * pulse))
        rim_color = (255, 118, 96)
    elif hp == 2:
        fill_color = AMBER
        rim_color = (239, 193, 115)
    else:
        fill_color = MINT
        rim_color = (96, 152, 168)

    radius = max(2, box.h // 2)
    pygame.draw.rect(overlay, (8, 20, 30, round(215 * alpha)), overlay.get_rect(), border_radius=radius)
    pygame.draw.rect(overlay, (*rim_color, round((235 if low_hp else 180) * alpha)),
                     overlay.get_rect(), width=max(1, surface.length(1)), border_radius=radius)
    for i in range(max_hp):
        px = surface.length(pad + i * (pip_w + gap))
        py = surface.length(pad)
        pw = max(2, surface.length(pip_w))
        ph = max(2, surface.length(pip_h))
        pip_col = fill_color if i < hp else (52, 42, 48)
        pygame.draw.rect(overlay, (*pip_col, round(245 * alpha)), (px, py, pw, ph), border_radius=max(1, ph // 2))
    surface.blit_pixels(overlay, box.topleft)


@lru_cache(maxsize=6)
def _low_hp_vignette_surface(width, height):
    """Precomputed smooth radial red edge vignette scaled to target resolution."""
    bw, bh = 96, 54
    base = pygame.Surface((bw, bh), pygame.SRCALPHA)
    for py in range(bh):
        ny = (py + 0.5) / (bh * 0.5) - 1.0
        for px in range(bw):
            nx = (px + 0.5) / (bw * 0.5) - 1.0
            dist = math.hypot(nx, ny)
            if dist > 0.62:
                t = min(1.0, (dist - 0.62) / 0.58)
                a = round((t * t) * 235)
                base.set_at((px, py), (218, 28, 38, a))
    return pygame.transform.smoothscale(base, (width, height))


def draw_low_hp_vignette(target, hp, tick, *, last_hurt_tick=-999):
    """Screen-edge red pulse at low HP (<=2) plus a brief hit flash on damage."""
    hurt_age = tick - last_hurt_tick
    flash = ((1.0 - hurt_age / 18.0) ** 2) * 145.0 if 0 <= hurt_age < 18 else 0.0
    low_alpha = 0.0
    if hp == 1:
        if config.reduced_effects:
            low_alpha = 115.0
        else:
            low_alpha = 108.0 + 42.0 * math.sin(tick * 0.22)
    elif hp == 2:
        if config.reduced_effects:
            low_alpha = 54.0
        else:
            low_alpha = 52.0 + 18.0 * math.sin(tick * 0.12)
    alpha = min(200, round(max(low_alpha, flash)))
    if alpha <= 2:
        return
    vignette = _low_hp_vignette_surface(*target.get_size())
    vignette.set_alpha(alpha)
    target.blit(vignette, (0, 0))


def web_hud_surface(target, portrait):
    w, h = target.get_size()
    logical_w, logical_h = config.SCR.get_size()
    left, top, right, bottom = config.WEB_SAFE_INSETS
    left, right = (round(v * w / logical_w) for v in (left, right))
    top, bottom = (round(v * h / logical_h) for v in (top, bottom))
    safe = pygame.Rect(left, top, w - left - right, h - top - bottom)
    tool = web_toolbar(config.SCR, touch=False)[1]
    gap = logical_w - config.WEB_SAFE_INSETS[2] - tool.right
    hud_right = round((tool.left - gap) * w / logical_w)
    available = hud_right - safe.left
    scale = min((safe.w if portrait else available) / 960, safe.h / 540)
    width = math.floor(available / scale) if portrait else 960
    height = round(safe.h / scale)
    x = safe.left if portrait else min(safe.centerx - round(480 * scale), hud_right - round(960 * scale))
    origin = x, safe.top + (round(240 * scale) if portrait else 0)
    return RenderSurface(target, (width, height), (width * scale, safe.h), origin, desktop_ui=True)


def draw_scene(actor, target, *, teammates=(), actor_scale=1):
    viewport = scene_bounds(target)
    episode = actor.mission.sortie.episode
    tall_view = portrait_controls(target.get_height(), viewport.h)
    portrait = (actor.touch or episode is not None) and tall_view
    if not actor.web_controls and viewport.size != target.get_size():
        tw, th = target.get_size()
        if viewport.top > 0:
            target.fill((7, 19, 30), (0, 0, tw, viewport.top))
        if viewport.bottom < th:
            target.fill((7, 19, 30), (0, viewport.bottom, tw, th - viewport.bottom))
        if viewport.left > 0:
            target.fill((7, 19, 30), (0, viewport.top, viewport.left, viewport.h))
        if viewport.right < tw:
            target.fill((7, 19, 30), (viewport.right, viewport.top, tw - viewport.right, viewport.h))
    pixels = target if actor.web_controls else target.subsurface(viewport)
    projection = scene_projection(target, actor)
    surface = FieldSurface(pixels, portrait=tall_view, projection=projection if actor.web_controls else None)
    camera, tick = projection.camera, actor.tick
    if not isinstance(episode, RescueScene):
        bg = backdrop(actor.stage, pixels.get_size(), image_variant())
        travel = max(0, min(1, camera / (actor.length - actor.WIDTH)))
        pixels.blit(bg, (-round((bg.get_width() - pixels.get_width()) * travel), 0))

    if actor.web_controls:
        hud = control_surface = web_hud_surface(target, portrait)
    else:
        hud = surface
        control_surface = (RenderSurface(target, (960, 540), viewport.size, viewport.topleft, desktop_ui=True)
                           if portrait else surface)
    touch_surface = (RenderSurface(target, config.SCR.get_size(), target.get_size(), (0, 0), desktop_ui=True)
                     if actor.touch else None)
    buttons = actor.buttons() if touch_surface is not None else None
    if episode is not None:
        episode.draw(surface)
        draw_sortie_hud(actor, hud, control_surface, portrait)
        if touch_surface is not None:
            draw_touch(actor, touch_surface, buttons)
        return

    draw_weather(surface, actor.stage, camera, tick)
    draw_route(surface, actor, camera, sprite)
    draw_landmarks(surface, actor, camera)
    cart = actor.encounter.rail_cart
    if cart:
        draw_rail_cart(surface, cart, camera, tick)
        if cart.x == cart.START and abs(actor.x - cart.deck.centerx) < 420:
            world_label(surface, cart.deck.centerx - camera, cart.TOP - 85, f'跳上{cart.name}', MINT)
    for mech in getattr(actor.encounter, 'mechs', ()):
        if not mech.is_piloted:
            draw_titan_mech(surface, mech, camera, tick, world_label=world_label)
    # Draw damage bars on chipped destructible crates and bobbing Metal Slug loot pickups.
    for rect, hp, max_hp, _ in getattr(actor.encounter, 'destructibles', ()):
        if 0 < hp < max_hp and camera - 40 < rect.centerx < camera + surface.get_size()[0] + 40:
            bar(surface, (rect.x - camera + 4, rect.top - 9, max(20, rect.w - 8), 3), hp / max_hp, AMBER)
    draw_sky_pods(surface, actor.encounter, camera, tick)
    for px, py, kind, _ in getattr(actor.encounter, 'pickups', ()):
        sx = px - camera
        if not -48 < sx < surface.get_size()[0] + 48:
            continue
        bob = math.sin(tick * 0.14 + px * 0.05) * 4.0
        if isinstance(kind, str) and kind.startswith('AIR:'):
            spec = AIR_BUFFS.get(kind[4:])
            if spec is not None:
                cy = py + bob - 4
                effect_sprite(surface, 'water_aura', sx, cy, 45, 45, opacity=120, tint=spec.color)
                supply_sprite(surface, f'pickup_{kind[4:].lower()}', sx, cy, 32, 32)
                world_label(surface, sx, cy - 40, spec.short, spec.color, 32)
                continue
        spec = HEAVY_WEAPONS.get(kind)
        pcolor = (124, 236, 195) if kind == 'MED' else ((255, 224, 108) if kind == 'GOLD' else (spec.color if spec else AMBER))
        plabel = '+HP' if kind == 'MED' else ('★400' if kind == 'GOLD' else f'[{kind}]')
        cy = py + bob - 4
        effect_sprite(surface, 'water_aura', sx, cy, 42, 38, opacity=105, tint=pcolor)
        supply_sprite(surface, f'loot_{kind.lower()}', sx, cy, 34, 31)
        world_label(surface, sx, cy - 40, plabel, pcolor, 30)
    draw_hazards(surface, actor.encounter, camera)
    draw_enemies(surface, actor, camera)

    player = actor.player
    now = tick * 1000 // 60
    alive = getattr(actor, 'view_alive', actor.state != 'lost')
    crouching = getattr(actor, 'crouching', False)
    hero_x = actor.x if getattr(actor, 'render_x', None) is None else actor.render_x
    hero_y = actor.y if getattr(actor, 'render_y', None) is None else actor.render_y
    x, y = hero_x - camera, hero_y
    hero_surface = scaled_surface(surface, (x, y), actor_scale)
    surface.protect_hero(x, y, crouching, actor_scale)
    if alive and now < player.fire_shield_until and player.fire_shield_hits:
        draw_fire_shield(hero_surface, x, y, tick, crouching, player.fire_shield_hits)
    if alive and getattr(actor, 'air_buff', None) and now < getattr(actor, 'air_buff_until', 0):
        draw_air_buff_aura(hero_surface, x, y, tick, actor.air_buff, getattr(actor, 'air_shield', 0), low=crouching)
    if tick >= actor.safe_until or tick % 8 < 6 or not alive:
        if alive and getattr(actor, 'mech', None) is not None:
            draw_titan_mech(surface, actor.mech, camera, tick,
                            aim=getattr(actor, 'aim', None) or (actor.facing, 0),
                            moving=abs(actor.vx) > 5, grounded=actor.grounded)
        else:
            draw_hero(hero_surface, x, y, tick, player.character, actor.facing,
                      crouching, abs(actor.vx) > 5, actor.grounded, player.current_weapon,
                      player.animation_skill_at, player.last_shot_time,
                      getattr(actor, 'aim', None),
                      player.water_boost_until, alive, climbing=actor.climbing,
                      vy=getattr(actor, 'vy', 0.0), dodge=getattr(actor, 'dodge_ticks', 0),
                      melee=getattr(actor, 'melee_ticks', 0))
    if alive:
        draw_overhead_hp(surface, x, y, actor.hp, getattr(actor, 'MAX_HP', 5), tick,
                         last_hurt_tick=getattr(actor, 'last_hurt_tick', -999),
                         crouching=crouching, actor_scale=actor_scale)
    if not alive and getattr(actor, 'view_party', False):
        draw_rescue(surface, hero_x - camera, hero_y, getattr(actor, 'rescue_progress', 0), '待救援')

    for mate in teammates:
        x, y = mate['x'] - camera, mate['y']
        if not -70 < x < surface.get_size()[0] + 70:
            continue
        hero_surface = scaled_surface(surface, (x, y), actor_scale)
        surface.protect_hero(x, y, mate['crouching'], actor_scale)
        if mate['alive']:
            deadline, hits = mate.get('shield', (0, 0))
            if now < deadline and hits:
                draw_fire_shield(hero_surface, x, y, tick, mate['crouching'], hits)
            if mate.get('air_buff') and now < mate.get('air_buff_until', 0):
                draw_air_buff_aura(hero_surface, x, y, tick, mate['air_buff'], mate.get('air_shield', 0),
                                   low=mate['crouching'])
        shot = mate.get('shot', -1000)
        mate_mech_id = mate.get('mech_id')
        mate_mech = (next((m for m in getattr(actor.encounter, 'mechs', ()) if m.id == mate_mech_id), None)
                     if mate_mech_id is not None else None)
        if mate['alive'] and mate_mech is not None:
            draw_titan_mech(surface, mate_mech, camera, tick,
                            aim=mate.get('aim') or (mate['facing'], 0),
                            moving=mate.get('moving', False), grounded=mate.get('grounded', True))
        else:
            draw_hero(hero_surface, x, y, tick, mate.get('character'), mate['facing'], mate['crouching'], mate.get('moving'),
                      mate.get('grounded', True), mate.get('weapon', 'pistol'), mate.get('cast'), shot, mate.get('aim'),
                      mate.get('boost', 0), mate['alive'], climbing=mate.get('climbing', False))
        if mate['alive']:
            world_label(surface, x, y - 87 * actor_scale, f"P{mate['slot']}", MINT, 37)
            if mate.get('hp', 5) <= 2:
                draw_overhead_hp(surface, x, y, mate['hp'], getattr(actor, 'MAX_HP', 5), tick,
                                 crouching=mate['crouching'], actor_scale=actor_scale)
        else:
            label = f"P{mate['slot']} 待救援" if actor.web_controls else ('操作救援' if actor.touch else '按 F 救援')
            draw_rescue(surface, x, y, mate.get('rescue', 0), label)

    world_layer = RenderSurface(pixels, surface.logical_size, surface.view_size,
                                surface.point((-camera, 0)), desktop_ui=True)
    for bullet in actor.bullets:
        if -46 < bullet.x - camera < surface.get_size()[0] + 50:
            draw_round(world_layer, bullet)
    for effect in actor.visible_effects():
        draw_skill(surface, effect, camera, actor.encounter.clock)
    for effect in actor.encounter.skill_airstrike_effects():
        draw_skill(surface, effect, camera, actor.encounter.clock)
    draw_mech_projectiles_and_fx(surface, actor.encounter, camera, tick)
    radiation = getattr(actor, 'radiation_view', None)
    if radiation is None:
        radiation = actor.radiation.snapshot()
    if any(radiation):
        draw_radiation(world_layer, hero_x, hero_y, radiation, actor.encounter.clock, actor.radiation.charge)
    for mate in teammates:
        radiation = mate.get('radiation', ())
        if any(radiation):
            draw_radiation(world_layer, mate['x'], mate['y'], radiation, actor.encounter.clock, mate.get('dart_charge', 0))
    actor.combat_feedback.draw(world_layer)

    if alive and (actor.mouse_target is not None or actor.manual_aim or actor.pressed('lock')):
        ax, ay = getattr(actor, 'aim', None) or actor.aim_direction()
        reach = 82 / math.hypot(ax, ay)
        hand = actor.gun_hand(actor.facing)
        hand = (hand[0] + hero_x - actor.x, hand[1] + hero_y - actor.y)
        mx, my = muzzle_position(hand, GUN_ART[player.current_weapon], (ax, ay), actor.facing)
        sight = (mx - camera + ax * reach, my + ay * reach)
        bitmap_ui.badge(surface, 'reticle', sight, 16, MINT)

    reserved = []
    if touch_surface is not None:
        # World labels use scene coordinates while the touch buttons use the full canvas.
        ox, oy = projection.origin
        for action, button in buttons.items():
            if action == 'move' and actor.web_controls and actor.move_origin is not None:
                button = button.copy()
                button.center = actor.move_origin
            x, y, w, h = touch_surface.rect(button)
            reserved.append(pygame.Rect(math.floor((x - ox) / surface.scale),
                                        math.floor((y - oy) / surface.scale),
                                        math.ceil(w / surface.scale), math.ceil(h / surface.scale)).inflate(8, 8))
    surface.draw_labels(reserved)
    if alive:
        draw_low_hp_vignette(pixels, actor.hp, tick, last_hurt_tick=getattr(actor, 'last_hurt_tick', -999))
    interaction = nearby_interaction(actor, teammates) if actor.web_controls else None
    draw_hud(actor, hud, control_surface, portrait=portrait, interaction=interaction)
    plates = getattr(actor, 'skill_nameplates', None)
    if plates:
        draw_nameplate(hud, plates, now, center_x=hud.get_size()[0] / 2, top_y=76)
    if touch_surface is not None:
        draw_touch(actor, touch_surface, buttons, interaction=interaction)
