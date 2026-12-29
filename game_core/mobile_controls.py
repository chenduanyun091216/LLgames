"""共用的屏幕控件，支持触屏和鼠标操作。"""
import math
from functools import lru_cache

import pygame
from . import config
from .asset_loader import image_asset, scale_surface_cached
from .render import Draw, RenderSurface, trim_transparent
from .visuals import panel_surface
from .config import CHARACTER_DEFS, WEAPON_DEFS, _CHAR_KEYS_ORDERED, _WEAPON_KEYS_ORDERED


_CHAR_ASSETS = {
    'fire': 'players/player_fire.png',
    'ice': 'players/player_ice.png',
    'water': 'players/player_water.png',
    'radiation': 'players/player_radiation.png',
}
_CHAR_LETTERS = {'fire': 'F', 'ice': 'I', 'water': 'W', 'radiation': 'R'}
_BATTLE_GAP = 8
_DESKTOP_SKILL_PANEL_WIDTH = 152


_WEAPON_ASSETS = {
    'pistol': 'weapons/weapon_pistol.png',
    'rifle': 'weapons/weapon_rifle.png',
    'shotgun': 'weapons/weapon_shortgun.png',
    'sniper': 'weapons/weapon_awm.png',
}


@lru_cache(maxsize=16)
def _character_portrait(image):
    # The visor and shoulder armor distinguish the suits in a 38px equipment slot.
    body = image.get_bounding_rect(min_alpha=32)
    if not body.h:
        return image
    side = max(1, round(body.h * .61))
    crop = pygame.Rect(0, 0, side, side)
    crop.midtop = body.midtop
    return image.subsurface(crop.clip(image.get_rect()))


_SKILL_THEME_COLORS = {
    'fisher_grenade': (255, 194, 88),
    'fire_wall': (255, 118, 48),
    'fireball': (255, 138, 52),
    'ice_floor': (98, 206, 255),
    'ice_balls': (120, 224, 255),
    'water_heal': (72, 232, 186),
    'water_boost': (78, 214, 245),
    'lightning': (188, 128, 255),
    'magnetic_storm': (196, 112, 255),
    'radiation_laser': (152, 245, 115),
    'dart_shield': (250, 112, 152),
}


def _mix_color(first, second, ratio):
    return tuple(max(0, min(255, round(a + (b - a) * ratio))) for a, b in zip(first, second))


def _draw_radial_disc(surface, center, radius, inner_color, outer_color,
                      alpha_inner=255, alpha_outer=255, steps=24):
    cx, cy = center
    steps = max(4, steps)
    for index in range(steps, 0, -1):
        t = index / steps
        r = max(1, round(radius * t))
        rgb = _mix_color(inner_color, outer_color, t ** 1.15)
        alpha = round(alpha_inner + (alpha_outer - alpha_inner) * (t ** 1.15))
        pygame.draw.circle(surface, (*rgb, alpha), (cx, cy), r)


def _draw_top_gloss(surface, center, radius, alpha=68):
    cx, cy = center
    gloss = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    oval = pygame.Rect(0, 0, round(radius * 1.48), round(radius * 0.92))
    oval.center = (cx, cy - round(radius * 0.42))
    pygame.draw.ellipse(gloss, (255, 255, 255, alpha), oval)
    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (cx, cy), max(1, round(radius * 0.92)))
    gloss.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(gloss, (0, 0))


def _draw_reticle(surface, center, radius, color, alpha=235):
    cx, cy = center
    ring_r = max(4, round(radius * 0.62))
    stroke = max(2, round(radius * 0.13))
    pygame.draw.circle(surface, (*color, alpha), (cx, cy), ring_r, stroke)
    inner_r = max(2, round(radius * 0.20))
    pygame.draw.circle(surface, (*color, min(255, alpha + 20)), (cx, cy), inner_r)
    outer = round(radius * 0.98)
    inner = round(radius * 0.44)
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        pygame.draw.line(surface, (*color, alpha),
                         (cx + dx * inner, cy + dy * inner),
                         (cx + dx * outer, cy + dy * outer), stroke)


@lru_cache(maxsize=128)
def skill_icon_art(skill_type, size, accent, cooled_down=False):
    """Render an anti-aliased, multi-layered icon surface for a skill button."""
    size = max(12, int(size))
    s = max(72, size * 3)
    canvas = pygame.Surface((s, s), pygame.SRCALPHA)

    def pt(x, y):
        return (round(x * s / 100), round(y * s / 100))

    def pts(coords):
        return [pt(x, y) for x, y in coords]

    def px(value):
        return max(1, round(value * s / 100))

    # Subtle elemental halo behind every icon for clear silhouette separation.
    _draw_radial_disc(canvas, (s // 2, s // 2), round(s * 0.44), accent, accent, 58, 0, steps=16)

    if skill_type == 'fisher_grenade':
        # Tactical deep-sea grenade with metallic ridges, pin ring, lever, and live fuse spark.
        body_rect = pygame.Rect(pt(24, 34)[0], pt(24, 34)[1], px(48), px(52))
        pygame.draw.ellipse(canvas, (92, 46, 16, 235), body_rect.inflate(px(6), px(6)))
        pygame.draw.ellipse(canvas, (214, 134, 42, 255), body_rect)
        inner_body = body_rect.inflate(-px(8), -px(8))
        pygame.draw.ellipse(canvas, (248, 186, 78, 255), inner_body)
        # Segmented grenade bands
        for y in (49, 63, 75):
            pygame.draw.line(canvas, (132, 68, 20, 210), pt(27, y), pt(69, y), px(3))
        pygame.draw.line(canvas, (132, 68, 20, 195), pt(48, 36), pt(48, 84), px(3))
        # Specular highlight on upper-left of body
        pygame.draw.ellipse(canvas, (255, 240, 188, 170),
                            pygame.Rect(pt(31, 41)[0], pt(31, 41)[1], px(12), px(18)))
        # Metallic collar & cap
        collar = pygame.Rect(pt(37, 23)[0], pt(37, 23)[1], px(22), px(13))
        pygame.draw.rect(canvas, (158, 184, 198, 255), collar, border_radius=px(4))
        pygame.draw.rect(canvas, (232, 244, 252, 255), collar, px(2), border_radius=px(4))
        # Safety lever arcing right
        pygame.draw.lines(canvas, (210, 228, 238, 255), False,
                          pts(((55, 26), (72, 28), (79, 44), (77, 62))), px(5))
        # Pull ring on upper left
        pygame.draw.circle(canvas, (240, 220, 148, 255), pt(29, 25), px(8), px(3))
        # Bright fuse spark starburst at top-right
        spark_c = pt(74, 18)
        _draw_radial_disc(canvas, spark_c, px(14), (255, 248, 185), (255, 130, 35), 220, 0, steps=10)
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            reach = px(11 if angle % 90 == 0 else 7)
            pygame.draw.line(canvas, (255, 250, 210, 245), spark_c,
                             (spark_c[0] + round(math.cos(rad) * reach),
                              spark_c[1] + round(math.sin(rad) * reach)), px(2.5))

    elif skill_type == 'fire_wall':
        # Blazing triple-tongue wall of fire over an incandescent ember base.
        base_bar = pygame.Rect(pt(14, 78)[0], pt(14, 78)[1], px(72), px(10))
        pygame.draw.rect(canvas, (255, 92, 28, 245), base_bar, border_radius=px(5))
        outer = pts(((16, 80), (14, 52), (26, 30), (34, 48), (44, 24), (52, 12),
                     (62, 30), (69, 46), (78, 28), (86, 54), (84, 80)))
        mid = pts(((22, 80), (22, 58), (30, 42), (38, 56), (48, 30), (54, 22),
                   (60, 42), (68, 56), (76, 42), (79, 60), (78, 80)))
        core = pts(((30, 80), (34, 62), (43, 66), (51, 38), (58, 64), (67, 58), (70, 80)))
        pygame.draw.polygon(canvas, (238, 66, 22, 255), outer)
        pygame.draw.polygon(canvas, (255, 152, 36, 255), mid)
        pygame.draw.polygon(canvas, (255, 238, 158, 255), core)
        for sx, sy, sr in ((26, 18, 3.5), (74, 16, 3.2), (62, 14, 2.4)):
            pygame.draw.circle(canvas, (255, 232, 140, 235), pt(sx, sy), px(sr))

    elif skill_type == 'fireball':
        # Blazing meteor fireball with flared flame tail and white-hot core.
        outer_tail = pts(((12, 84), (20, 56), (14, 62), (34, 34), (48, 22), (70, 16),
                          (84, 28), (84, 48), (68, 68), (44, 78), (32, 86), (36, 76)))
        mid_tail = pts(((22, 74), (32, 50), (48, 34), (68, 24), (78, 34),
                        (74, 52), (58, 66), (36, 74)))
        pygame.draw.polygon(canvas, (235, 62, 22, 245), outer_tail)
        pygame.draw.polygon(canvas, (255, 148, 32, 255), mid_tail)
        _draw_radial_disc(canvas, pt(64, 38), px(22), (255, 252, 215), (255, 130, 28), 255, 220, steps=16)
        pygame.draw.circle(canvas, (255, 254, 232, 255), pt(66, 36), px(10))
        for sx, sy, sr in ((18, 48, 3.6), (38, 86, 3.2), (14, 72, 2.8)):
            pygame.draw.circle(canvas, (255, 214, 108, 235), pt(sx, sy), px(sr))

    elif skill_type == 'ice_floor':
        # Faceted glacier crystal spikes rising from a frozen frost shelf.
        spikes = [
            ((16, 76), (28, 36), (42, 76), (28, 76)),
            ((58, 76), (72, 32), (86, 76), (72, 76)),
            ((34, 76), (51, 16), (68, 76), (51, 76)),
        ]
        for left_b, tip, right_b, mid_b in spikes:
            pygame.draw.polygon(canvas, (148, 234, 255, 255), pts((left_b, tip, mid_b)))
            pygame.draw.polygon(canvas, (44, 152, 232, 255), pts((mid_b, tip, right_b)))
            pygame.draw.lines(canvas, (236, 252, 255, 240), False, pts((left_b, tip, right_b)), px(2.4))
        shelf = pygame.Rect(pt(12, 75)[0], pt(12, 75)[1], px(76), px(10))
        pygame.draw.rect(canvas, (104, 216, 255, 245), shelf, border_radius=px(5))
        pygame.draw.line(canvas, (238, 253, 255, 240), pt(18, 78), pt(82, 78), px(2.5))

    elif skill_type == 'ice_balls':
        # Crisp 6-pointed frost crystal snowflake with glowing hexagonal gem core.
        cx, cy = pt(50, 50)
        _draw_radial_disc(canvas, (cx, cy), px(34), (160, 240, 255), (45, 165, 245), 145, 0, steps=14)
        arm = px(36)
        barb_pos = px(23)
        barb_len = px(11)
        for index in range(6):
            angle = math.radians(index * 60 - 90)
            ux, uy = math.cos(angle), math.sin(angle)
            tip = (cx + round(ux * arm), cy + round(uy * arm))
            pygame.draw.line(canvas, (105, 218, 255, 255), (cx, cy), tip, px(6))
            pygame.draw.line(canvas, (235, 252, 255, 255), (cx, cy), tip, px(2.6))
            bx, by = cx + ux * barb_pos, cy + uy * barb_pos
            for side in (-50, 50):
                ba = angle + math.radians(side)
                b_tip = (round(bx + math.cos(ba) * barb_len), round(by + math.sin(ba) * barb_len))
                pygame.draw.line(canvas, (215, 248, 255, 245), (round(bx), round(by)), b_tip, px(3))
        hex_pts = [(cx + round(math.cos(math.radians(i * 60 - 90)) * px(13)),
                    cy + round(math.sin(math.radians(i * 60 - 90)) * px(13))) for i in range(6)]
        pygame.draw.polygon(canvas, (76, 198, 255, 255), hex_pts)
        pygame.draw.polygon(canvas, (240, 253, 255, 255), hex_pts, px(2.5))
        pygame.draw.circle(canvas, (255, 255, 255, 255), (cx, cy), px(5))

    elif skill_type == 'water_heal':
        # Luminous aqua-emerald healing cross with bright inner core and healing sparkles.
        _draw_radial_disc(canvas, pt(50, 50), px(38), (90, 250, 212), (30, 175, 170), 140, 0, steps=14)
        v_bar = pygame.Rect(pt(36, 16)[0], pt(36, 16)[1], px(28), px(68))
        h_bar = pygame.Rect(pt(16, 36)[0], pt(16, 36)[1], px(68), px(28))
        for rect in (v_bar, h_bar):
            pygame.draw.rect(canvas, (24, 152, 134, 245), rect.inflate(px(5), px(5)), border_radius=px(9))
        for rect in (v_bar, h_bar):
            pygame.draw.rect(canvas, (76, 242, 202, 255), rect, border_radius=px(7))
        for rect in (v_bar.inflate(-px(10), -px(10)), h_bar.inflate(-px(10), -px(10))):
            pygame.draw.rect(canvas, (230, 255, 248, 255), rect, border_radius=px(4))
        for sx, sy, sr in ((22, 22, 5.5), (79, 25, 4.5), (78, 78, 5.0)):
            sc = pt(sx, sy)
            r = px(sr)
            pygame.draw.line(canvas, (225, 255, 248, 240), (sc[0] - r, sc[1]), (sc[0] + r, sc[1]), px(2.4))
            pygame.draw.line(canvas, (225, 255, 248, 240), (sc[0], sc[1] - r), (sc[0], sc[1] + r), px(2.4))

    elif skill_type == 'water_boost':
        # Surging ocean wave crests paired with glowing upward speed chevrons.
        for offset_y, fill, foam in (
            (18, (46, 186, 232, 255), (218, 250, 255, 245)),
            (36, (30, 148, 212, 255), (170, 240, 255, 235)),
        ):
            wave_pts = []
            for step in range(13):
                t = step / 12
                wx = 14 + t * 72
                wy = 46 + offset_y - math.sin(t * math.tau) * 8
                wave_pts.append(pt(wx, wy))
            pygame.draw.lines(canvas, fill, False, wave_pts, px(9))
            foam_pts = [(x, y - px(2.5)) for x, y in wave_pts]
            pygame.draw.lines(canvas, foam, False, foam_pts, px(3.2))
        # Double upward speed boost chevrons
        for cy_off, col in ((0, (228, 254, 255, 255)), (16, (108, 235, 255, 245))):
            chev = pts(((28, 36 + cy_off), (50, 18 + cy_off), (72, 36 + cy_off)))
            pygame.draw.lines(canvas, (26, 118, 164, 210), False, chev, px(10))
            pygame.draw.lines(canvas, col, False, chev, px(5.5))

    elif skill_type == 'lightning':
        # High-voltage jagged lightning bolt with electric violet-cyan aura.
        _draw_radial_disc(canvas, pt(50, 50), px(38), (195, 130, 255), (85, 65, 220), 130, 0, steps=14)
        bolt = pts(((58, 10), (24, 52), (48, 52), (38, 90), (77, 44), (53, 44), (66, 10)))
        inner = pts(((56, 17), (33, 48), (52, 48), (44, 78), (68, 48), (49, 48)))
        pygame.draw.polygon(canvas, (150, 92, 255, 235), bolt)
        pygame.draw.polygon(canvas, (255, 236, 112, 255), bolt)
        pygame.draw.polygon(canvas, (255, 254, 232, 255), inner)
        pygame.draw.polygon(canvas, (255, 255, 255, 220), bolt, px(2.2))
        # Glowing electric spark accents
        for sx, sy, sr in ((22, 32, 4.0), (79, 66, 3.8)):
            sc = pt(sx, sy)
            r = px(sr)
            pygame.draw.line(canvas, (155, 238, 255, 240), (sc[0] - r, sc[1]), (sc[0] + r, sc[1]), px(2.4))
            pygame.draw.line(canvas, (155, 238, 255, 240), (sc[0], sc[1] - r), (sc[0], sc[1] + r), px(2.4))

    elif skill_type == 'magnetic_storm':
        # Swirling electromagnetic plasma vortex with charged core and orbiting nodes.
        cx, cy = pt(50, 50)
        _draw_radial_disc(canvas, (cx, cy), px(40), (205, 105, 255), (78, 45, 195), 145, 0, steps=16)
        for arm_offset, arm_color in ((0, (198, 118, 255, 245)), (math.pi, (112, 232, 255, 245))):
            spiral = []
            for step in range(22):
                t = step / 21
                theta = arm_offset + t * math.tau * 0.95
                rad = px(8 + t * 31)
                spiral.append((cx + round(math.cos(theta) * rad), cy + round(math.sin(theta) * rad)))
            pygame.draw.lines(canvas, arm_color, False, spiral, px(5.5))
            pygame.draw.lines(canvas, (245, 242, 255, 220), False, spiral[:14], px(2.2))
        _draw_radial_disc(canvas, (cx, cy), px(14), (255, 255, 255), (210, 125, 255), 255, 160, steps=10)
        for angle in (35, 160, 280):
            rad = math.radians(angle)
            node = (cx + round(math.cos(rad) * px(35)), cy + round(math.sin(rad) * px(35)))
            pygame.draw.circle(canvas, (145, 245, 255, 245), node, px(4.5))
            pygame.draw.circle(canvas, (255, 255, 255, 255), node, px(2.2))

    elif skill_type == 'radiation_laser':
        # Intense diagonal plasma laser beam with starburst impact flare.
        start, end = pt(16, 82), pt(74, 24)
        pygame.draw.line(canvas, (92, 235, 72, 110), start, end, px(24))
        pygame.draw.line(canvas, (150, 250, 112, 220), start, end, px(13))
        pygame.draw.line(canvas, (242, 255, 225, 255), start, end, px(5.5))
        # Parallel energy chevrons along the beam
        pygame.draw.line(canvas, (168, 255, 132, 210), pt(22, 62), pt(48, 36), px(3))
        pygame.draw.line(canvas, (168, 255, 132, 210), pt(38, 78), pt(64, 52), px(3))
        # Starburst flare at beam tip
        _draw_radial_disc(canvas, end, px(22), (245, 255, 220), (110, 245, 85), 245, 0, steps=12)
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            reach = px(18 if angle % 90 == 0 else 11)
            pygame.draw.line(canvas, (242, 255, 228, 250), end,
                             (end[0] + round(math.cos(rad) * reach),
                              end[1] + round(math.sin(rad) * reach)), px(3))

    elif skill_type == 'dart_shield':
        # Razor-sharp 4-blade energy shuriken with orbital shield arcs.
        cx, cy = pt(50, 50)
        orbit = pygame.Rect(cx - px(38), cy - px(38), px(76), px(76))
        pygame.draw.arc(canvas, (255, 148, 182, 195), orbit, 0.35, 2.35, px(4))
        pygame.draw.arc(canvas, (255, 148, 182, 195), orbit, 3.50, 5.50, px(4))
        for index in range(4):
            a0 = math.radians(index * 90 - 90)
            a1 = a0 + math.radians(28)
            a2 = a0 - math.radians(22)
            tip = (cx + round(math.cos(a0) * px(34)), cy + round(math.sin(a0) * px(34)))
            side1 = (cx + round(math.cos(a1) * px(15)), cy + round(math.sin(a1) * px(15)))
            side2 = (cx + round(math.cos(a2) * px(12)), cy + round(math.sin(a2) * px(12)))
            pygame.draw.polygon(canvas, (242, 82, 132, 255), ((cx, cy), side1, tip, side2))
            pygame.draw.polygon(canvas, (255, 212, 228, 235), ((cx, cy), tip, side2))
        pygame.draw.circle(canvas, (62, 26, 46, 255), (cx, cy), px(10))
        pygame.draw.circle(canvas, (255, 195, 215, 255), (cx, cy), px(10), px(2.6))
        pygame.draw.circle(canvas, (255, 240, 246, 255), (cx, cy), px(4.5))

    icon = pygame.transform.smoothscale(canvas, (size, size))
    if cooled_down:
        icon.fill((135, 145, 160, 190), special_flags=pygame.BLEND_RGBA_MULT)
    return icon


@lru_cache(maxsize=96)
def touch_button_art(diameter, corner, color, enabled, active, action, selected=False, source=None, icon_size=None, stroke=1):
    padding = max(4, diameter // 7)
    size = diameter + 2 * padding
    tile = pygame.Surface((size, size), pygame.SRCALPHA)
    rect = pygame.Rect(padding, padding, diameter, diameter)

    if action == 'attack':
        # High-impact circular fire button rendered at 2x for crisp anti-aliasing.
        s = size * 2
        hi = pygame.Surface((s, s), pygame.SRCALPHA)
        cx = cy = s // 2
        r = diameter
        # Outer warm drop shadow & aura
        pygame.draw.circle(hi, (0, 8, 16, 175), (cx, cy + max(4, r // 11)), r + max(2, r // 18))
        _draw_radial_disc(hi, (cx, cy), r + max(6, r // 7),
                          (255, 118, 76), (255, 86, 54), 105 if active else 62, 0, steps=12)
        # Main fiery coral-crimson orb
        inner_rgb = (255, 132, 78) if active else (228, 86, 62)
        outer_rgb = (178, 42, 34) if active else (112, 28, 34)
        _draw_radial_disc(hi, (cx, cy - r // 7), r, inner_rgb, outer_rgb, 246, 236, steps=26)
        _draw_top_gloss(hi, (cx, cy), r, alpha=86 if active else 64)
        # Crisp double metallic rim
        rim = (255, 214, 150) if active else (255, 152, 118)
        pygame.draw.circle(hi, (*rim, 238), (cx, cy), r, max(3, r // 16))
        pygame.draw.circle(hi, (255, 236, 214, 92), (cx, cy), max(2, r - max(5, r // 10)), max(2, r // 26))
        # Tactical crosshair reticle positioned cleanly in upper-center above the "射击" label.
        _draw_reticle(hi, (cx, cy - round(r * 0.22)), round(r * 0.34), (255, 244, 234), 235)
        tile.blit(pygame.transform.smoothscale(hi, (size, size)), (0, 0))
        return tile

    if action == 'auto_fire':
        # Sleek tactical toggle button with glowing LED status pill.
        s = size * 2
        hi = pygame.Surface((s, s), pygame.SRCALPHA)
        hi_rect = pygame.Rect(padding * 2, padding * 2, diameter * 2, diameter * 2)
        hi_corner = min(diameter, corner * 2)
        pygame.draw.rect(hi, (0, 8, 16, 175), hi_rect.move(0, max(4, diameter // 12)), border_radius=hi_corner)
        fill = (16, 74, 58) if active else (15, 27, 40)
        border = (92, 240, 176) if active else (96, 126, 146)
        panel = panel_surface(diameter * 2, diameter * 2, border, fill, hi_corner, 242, max(1, stroke))
        hi.blit(panel, hi_rect)
        # Subtle top glass sheen
        sheen = pygame.Surface(hi_rect.size, pygame.SRCALPHA)
        pygame.draw.rect(sheen, (255, 255, 255, 36 if active else 22),
                         (0, 0, hi_rect.w, hi_rect.h // 2),
                         border_top_left_radius=hi_corner, border_top_right_radius=hi_corner)
        hi.blit(sheen, hi_rect.topleft)
        # Glowing LED indicator pill at the bottom
        bar_w = max(16, round(hi_rect.w * 0.44))
        bar_h = max(6, round(hi_rect.h * 0.11))
        bar = pygame.Rect(0, 0, bar_w, bar_h)
        bar.center = (hi_rect.centerx, hi_rect.centery + round(hi_rect.h * 0.27))
        if active:
            glow_bar = bar.inflate(bar_h * 2, bar_h * 2)
            pygame.draw.rect(hi, (76, 248, 172, 72), glow_bar, border_radius=glow_bar.h // 2)
            pygame.draw.rect(hi, (124, 255, 194, 255), bar, border_radius=bar_h // 2)
        else:
            pygame.draw.rect(hi, (96, 118, 134, 210), bar, border_radius=bar_h // 2)
        tile.blit(pygame.transform.smoothscale(hi, (size, size)), (0, 0))
        return tile

    if action in ('skill1', 'skill2', 'laser', 'dart'):
        # Circular deep-glass elemental skill orb rendered at 2x for smooth rims & inner aura.
        s = size * 2
        hi = pygame.Surface((s, s), pygame.SRCALPHA)
        cx = cy = s // 2
        r = diameter
        pygame.draw.circle(hi, (0, 8, 16, 180), (cx, cy + max(4, r // 12)), r + max(2, r // 20))
        tint = color if enabled else (84, 104, 118)
        inner_rgb = _mix_color((14, 34, 52), tint, 0.34 if active else (0.20 if enabled else 0.06))
        outer_rgb = _mix_color((7, 19, 32), tint, 0.18 if active else (0.09 if enabled else 0.03))
        _draw_radial_disc(hi, (cx, cy - r // 8), r, inner_rgb, outer_rgb,
                          244 if enabled else 208, 232 if enabled else 192, steps=24)
        _draw_top_gloss(hi, (cx, cy), r, alpha=52 if enabled else 24)
        rim_color = _mix_color(tint, (255, 255, 255), 0.32 if active else 0.12)
        pygame.draw.circle(hi, (*rim_color, 235 if enabled else 155), (cx, cy), r, max(3, r // 14))
        pygame.draw.circle(hi, (*tint, 74 if enabled else 32), (cx, cy),
                           max(2, r - max(5, r // 9)), max(2, r // 24))
        tile.blit(pygame.transform.smoothscale(hi, (size, size)), (0, 0))
        return tile

    fill = (10, 24, 38) if enabled else (13, 23, 32)
    border = (112, 172, 193) if enabled else (70, 91, 105)
    if active:
        fill = tuple(15 + channel // 4 for channel in color)
        border = color
    pygame.draw.rect(tile, (0, 7, 15, 170), rect.move(0, max(2, diameter // 24)), border_radius=corner)
    tile.blit(panel_surface(diameter, diameter, border, fill, corner, 242 if enabled else 216, stroke), rect)
    if source is not None:
        ratio = min(wanted / original for wanted, original in zip(icon_size, source.get_size()))
        icon = scale_surface_cached(source, tuple(max(1, round(value * ratio)) for value in source.get_size()))
        if not enabled:
            icon = icon.copy()
            icon.set_alpha(205)
        tile.blit(icon, icon.get_rect(center=rect.center))
    if source is not None and not enabled:
        lock = pygame.Rect(0, 0, max(8, diameter // 4), max(6, diameter // 6))
        lock.bottomright = (rect.right - 3 * stroke, rect.bottom - 3 * stroke)
        metal = (194, 216, 227)
        shackle = lock.inflate(-lock.w // 3, 0).move(0, -lock.h // 2)
        pygame.draw.rect(tile, metal, shackle, width=stroke, border_radius=3 * stroke)
        pygame.draw.rect(tile, metal, lock, border_radius=2 * stroke)
    if selected:
        gold = (255, 224, 110)
        pygame.draw.rect(tile, gold, rect, max(2, diameter // 20), border_radius=corner)
        radius = max(5, diameter // 8)
        bx, by = rect.right - radius // 2, rect.top + radius // 2
        pygame.draw.circle(tile, gold, (bx, by), radius)
        half = radius // 2
        pygame.draw.lines(tile, (24, 29, 38), False,
                          ((bx - half, by), (bx - 1, by + half // 2), (bx + half, by - half)),
                          max(1, radius // 4))
    return tile


@lru_cache(maxsize=24)
def joystick_base_art(radius, edge):
    size = max(8, radius * 2)
    s = size * 2
    hi = pygame.Surface((s, s), pygame.SRCALPHA)
    c = s // 2
    r = c - max(4, s // 32)
    active = edge[1] > 200
    # Soft ambient shadow + deep ocean-glass radial disc
    pygame.draw.circle(hi, (0, 10, 18, 120), (c, c + max(2, r // 24)), r + max(2, r // 24))
    _draw_radial_disc(hi, (c, c), r, (6, 20, 34), (16, 46, 66), 148 if not active else 168,
                      196 if not active else 218, steps=26)
    # Recessed inner track well
    track_r = round(r * 0.62)
    pygame.draw.circle(hi, (4, 14, 24, 130), (c, c), track_r)
    pygame.draw.circle(hi, (*edge, 135 if active else 86), (c, c), track_r, max(2, r // 32))
    # Subtle 45-degree sonar tick accents
    for angle in (45, 135, 225, 315):
        rad = math.radians(angle)
        ux, uy = math.cos(rad), math.sin(rad)
        pygame.draw.line(hi, (*edge, 85 if active else 55),
                         (c + round(ux * r * 0.68), c + round(uy * r * 0.68)),
                         (c + round(ux * r * 0.77), c + round(uy * r * 0.77)), max(2, r // 34))
    # Sleek directional chevron arrows (N / E / S / W)
    tip_d = r * 0.88
    base_d = r * 0.75
    wing = r * 0.095
    arrow_color = (*_mix_color(edge, (255, 255, 255), 0.35 if active else 0.12), 235 if active else 175)
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        px_v, py_v = -dy, dx
        tip = (c + round(dx * tip_d), c + round(dy * tip_d))
        left = (c + round(dx * base_d + px_v * wing), c + round(dy * base_d + py_v * wing))
        right = (c + round(dx * base_d - px_v * wing), c + round(dy * base_d - py_v * wing))
        pygame.draw.polygon(hi, arrow_color, (tip, left, right))
    # Outer metallic bevel ring + subtle inner rim highlight
    pygame.draw.circle(hi, (*edge, 232 if active else 185), (c, c), r, max(3, r // 22))
    pygame.draw.circle(hi, (220, 248, 255, 65 if active else 40), (c, c), r - max(4, r // 16), max(2, r // 36))
    return pygame.transform.smoothscale(hi, (size, size))


@lru_cache(maxsize=24)
def joystick_grip_art(radius, edge):
    size = max(8, radius * 2)
    s = size * 2
    hi = pygame.Surface((s, s), pygame.SRCALPHA)
    c = s // 2
    r = c - max(4, s // 18)
    active = edge[1] > 200
    # Cast shadow beneath thumbstick dome
    pygame.draw.circle(hi, (0, 10, 18, 160), (c, c + max(3, r // 8)), r + max(2, r // 18))
    # 3D glossy ocean-cyan metallic dome
    hi_center = (c - round(r * 0.18), c - round(r * 0.18))
    inner_rgb = _mix_color(edge, (235, 255, 255), 0.45 if active else 0.25)
    outer_rgb = (18, 62, 86) if active else (14, 46, 66)
    _draw_radial_disc(hi, hi_center, round(r * 1.15), inner_rgb, outer_rgb, 255, 255, steps=24)
    # Clip dome to clean circle
    mask = pygame.Surface((s, s), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (c, c), r)
    hi.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    _draw_top_gloss(hi, (c, c), r, alpha=105 if active else 76)
    # Tactile recessed inner ring + glowing center core dot
    pygame.draw.circle(hi, (10, 34, 52, 165), (c, c), round(r * 0.54), max(2, r // 12))
    pygame.draw.circle(hi, (*_mix_color(edge, (255, 255, 255), 0.4), 195),
                       (c, c), round(r * 0.50), max(2, r // 18))
    _draw_radial_disc(hi, (c, c), max(4, round(r * 0.26)),
                      (235, 255, 255), edge, 235 if active else 170, 0, steps=8)
    # Glowing outer rim
    rim_rgb = _mix_color(edge, (255, 255, 255), 0.30 if active else 0.10)
    pygame.draw.circle(hi, (*rim_rgb, 248), (c, c), r, max(3, r // 11))
    return pygame.transform.smoothscale(hi, (size, size))


def touch_position(event, window_size=None):
    width, height = window_size or pygame.display.get_window_size()
    return config.window_to_game((int(event.x * width), int(event.y * height)))


class MobileControls:
    def __init__(self):
        self.fingers = {}
        self.joystick_id = None
        self.joystick_origin = None
        self._joystick_anchor = None
        self.axis = (0.0, 0.0)
        self.auto_fire = True

    def _window_size(self):
        try:
            return pygame.display.get_window_size()
        except pygame.error:
            return config.SCREEN_WIDTH, config.SCREEN_HEIGHT

    def event_position(self, event):
        return touch_position(event, self._window_size())

    def _buttons(self, game, *, reserve=False, safe_top=None):
        width, height = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
        safe_left, _, safe_right, safe_bottom = config.WEB_SAFE_INSETS
        if safe_top is None:
            safe_top = game.hud_top_inset
        cache_key = (
            width, height, safe_left, safe_right, safe_bottom, safe_top,
            config.MOBILE_LANDSCAPE_VIEW, game.desktop_controls, game.web,
            game.player.character, game.hud_diagnostics_y if game.desktop_controls else 0, reserve,
        )
        cached = getattr(self, '_buttons_cache', None)
        if cached is not None and cached[0] == cache_key:
            return cached[1]
        bottom = height - safe_bottom
        compact = bottom - safe_top < 500
        touch_landscape = config.MOBILE_LANDSCAPE_VIEW and not game.desktop_controls
        # Keep the right-side buttons separated on short landscape viewports.
        controls_bottom = max(bottom, safe_top + 400) if touch_landscape else bottom
        gap = 70 if compact else 76
        inset = width // 50 if not game.desktop_controls else 0
        right = width - safe_right - (42 if compact else 48) - inset
        left = right - gap
        fire_y = controls_bottom - (72 if compact else 80)
        auto_x = right if game.desktop_controls else right - 78
        if not config.MOBILE_LANDSCAPE_VIEW:
            auto_x += inset  # Keep clear of the portrait health controls.
        # Mirror the offsets so both skills sit on the same arc around attack.
        arc_long, arc_short = (88, 32) if compact else (96, 35)
        utility_y = safe_top + (40 if compact else 48)
        utility_radius = 22 if compact else 27
        if game.desktop_controls:
            utility_y += 5
            char_radius = weapon_radius = 20
            char_positions = [(right, safe_top + 104 + index * 48) for index in range(len(_CHAR_KEYS_ORDERED))]
            weapon_y = safe_top + game.hud_diagnostics_y + 8 + weapon_radius
            weapon_positions = [(36, weapon_y + index * 48) for index in range(len(_WEAPON_KEYS_ORDERED))]
        else:
            if compact:
                char_y, char_gap, char_radius = 102, 62, 21
                weapon_y, weapon_x, weapon_radius, weapon_gap = bottom - 191, (36, 104), 24, 66
            else:
                char_y = 145 if config.MOBILE_LANDSCAPE_VIEW else 222
                char_gap, char_radius = 67, 25
                weapon_y, weapon_x, weapon_radius, weapon_gap = bottom - 270, (56, 136), 30, 78
            char_y += safe_top
            char_right = right if config.MOBILE_LANDSCAPE_VIEW else right + inset - inset // 3
            char_left = char_right - gap
            char_positions = ((char_left, char_y), (char_right, char_y),
                              (char_left, char_y + char_gap), (char_right, char_y + char_gap))
            weapon_positions = [(x + safe_left, y) for y in (weapon_y - weapon_gap, weapon_y) for x in weapon_x]
        skill_radius = 24 if compact else 28
        button_rows = [
            ('shop', (left, utility_y), utility_radius, '商店', (85, 190, 230)),
            ('pause', (right, utility_y), utility_radius, 'Ⅱ', (170, 205, 230)),
            ('skill1', (right - arc_long, fire_y - arc_short), skill_radius, 'S1', (115, 205, 255)),
            ('skill2', (right - arc_short, fire_y - arc_long), skill_radius, 'S2', (115, 205, 255)),
            ('attack', (right, fire_y), 34 if compact else 36, '射击', (255, 125, 95)),
            ('auto_fire', (auto_x, fire_y + 36), 24 if compact else 25, '自动', (70, 220, 145)),
        ]
        for key, center in zip(_WEAPON_KEYS_ORDERED, weapon_positions):
            button_rows.append((f'weapon:{key}', center, weapon_radius,
                                WEAPON_DEFS[key].name, WEAPON_DEFS[key].color))
        if game.desktop_controls:
            button_rows = [row for row in button_rows if row[0] not in ('attack', 'skill1', 'skill2')]
        elif not reserve and game.web and not game.player.character:
            button_rows = [row for row in button_rows if row[0] != 'skill2']
        elif reserve or game.player.character == 'radiation':
            special_x = right - 174
            laser = (special_x, fire_y - gap)
            dart = (special_x, fire_y)
            special_radius = utility_radius
            if touch_landscape:
                # Use the space on either side of skill 2, within the existing firing controls.
                laser = (right - arc_long - 4, fire_y - arc_long - 11)
                dart = (right + 28, fire_y - (70 if compact else 78))
                special_radius = 18 if compact else 20
            button_rows.extend([
                ('laser', laser, special_radius, 'L', (165, 245, 125)),
                ('dart', dart, special_radius, 'D', (245, 115, 145)),
            ])
        for key, center in zip(_CHAR_KEYS_ORDERED, char_positions):
            button_rows.append((f'character:{key}', center, char_radius,
                                _CHAR_LETTERS[key], CHARACTER_DEFS[key].color))
        if controls_bottom != bottom:
            scale = (bottom - safe_top) / (controls_bottom - safe_top)
            button_rows = [
                (action, (x, safe_top + round((y - safe_top) * scale)), max(1, round(radius * scale)), label, color)
                if not action.startswith('weapon:') else (action, (x, y), radius, label, color)
                for action, (x, y), radius, label, color in button_rows
            ]
        result = tuple(button_rows)
        self._buttons_cache = (cache_key, result)
        return result

    def _joystick_layout(self):
        safe_left, safe_top, _, safe_bottom = config.WEB_SAFE_INSETS
        bottom = config.SCREEN_HEIGHT - safe_bottom
        short = bottom - safe_top < 500
        center = (safe_left + (70 if short else 96) + config.SCREEN_WIDTH // 50,
                  bottom - (70 if short else 108))
        return center, 46 if short else 64

    def _gift_rects(self, game, right, y):
        if config.MOBILE_LANDSCAPE_VIEW and not game.desktop_controls:
            _, _, safe_right, _ = config.WEB_SAFE_INSETS
            right = config.SCREEN_WIDTH - safe_right - 8
            return [pygame.Rect(right - 40 - 43 * index, game.hud_top_inset + 1, 40, 15) for index in range(4)]
        if config.MOBILE_LANDSCAPE_VIEW:
            return [pygame.Rect(right - 70 - 74 * (index % 2), y + 21 * (index // 2), 70, 18)
                    for index in range(4)]
        return [pygame.Rect(right - 70 - 74 * index, y, 70, 18) for index in range(4)]

    def _left_column_edge(self, game, buttons):
        left = max(game._diagnostics_rect().right,
                   max(x + radius for action, (x, _), radius, _, _ in buttons if action.startswith('weapon:')))
        if not game.desktop_controls:
            (x, _), radius = self._joystick_layout()
            left = max(left, x + radius)
        return left

    def battlefield_bounds(self, game):
        if not config.MOBILE_LANDSCAPE_VIEW:
            return 0, config.SCREEN_WIDTH
        buttons = self._buttons(game, reserve=True)
        left = self._left_column_edge(game, buttons)
        right = min(x - radius for action, (x, _), radius, _, _ in buttons if not action.startswith('weapon:'))
        _, (character_x, _), radius, _, _ = buttons[-1]
        if game.desktop_controls:
            right = min(right, character_x + radius - _DESKTOP_SKILL_PANEL_WIDTH)
        right = min(right, *(rect.left for rect in self._gift_rects(game, character_x + radius, 0)))
        return left + _BATTLE_GAP, right - _BATTLE_GAP

    def is_pressed(self, action):
        return action in self.fingers.values()

    def handle_touch(self, event, game):
        finger_id = event.finger_id
        position = self.event_position(event)
        if event.type == pygame.FINGERDOWN:
            if self.joystick_id == -1:
                self.release(-1)
            for action, center, radius, _label, _color in self._buttons(game):
                padding = 0 if action.startswith('weapon:') else 8
                if math.hypot(position[0] - center[0], position[1] - center[1]) <= radius + padding:
                    self.fingers[finger_id] = action
                    return action
            if (self.joystick_id is None and
                    position[0] <= config.SCREEN_WIDTH * 0.45 and
                    position[1] >= config.SCREEN_HEIGHT * 0.5):
                self.fingers[finger_id] = 'joystick'
                self.joystick_id = finger_id
                self.joystick_origin = position
                self._update_axis(position)
            else:
                self.fingers[finger_id] = 'ignored'
            return None
        if event.type == pygame.FINGERMOTION:
            if self.fingers.get(finger_id) == 'joystick' and finger_id == self.joystick_id:
                self._update_axis(position)
            return None
        if event.type == pygame.FINGERUP:
            self.release(finger_id)
        return None

    def handle_mouse(self, event, game):
        position = config.window_to_game(event.pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for action, center, radius, _label, _color in self._buttons(game):
                padding = 0 if action.startswith('weapon:') else 8
                if game.desktop_controls and action.startswith('character:'):
                    padding = 4
                if math.hypot(position[0] - center[0], position[1] - center[1]) <= radius + padding:
                    self.fingers[-1] = action
                    return action
            if (not game.desktop_controls and self.joystick_id is None and
                    position[0] <= config.SCREEN_WIDTH * 0.45 and
                    position[1] >= config.SCREEN_HEIGHT * 0.5):
                self.fingers[-1] = 'joystick'
                self.joystick_id = -1
                self.joystick_origin = position
                self._update_axis(position)
            return None
        if event.type == pygame.MOUSEMOTION and self.fingers.get(-1) == 'joystick':
            self._update_axis(position)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.release(-1)
        return None

    def release(self, finger_id):
        self.fingers.pop(finger_id, None)
        if finger_id == self.joystick_id:
            self.joystick_id = None
            self.joystick_origin = None
            self._joystick_anchor = None
            self.axis = (0.0, 0.0)

    def release_inactive_touches(self, touch_active):
        # SDL uses the browser's Touch.identifier as the finger ID.
        for finger_id in tuple(self.fingers):
            if finger_id != -1 and not touch_active(finger_id):
                self.release(finger_id)

    def reset(self):
        self.fingers.clear()
        self.joystick_id = None
        self.joystick_origin = None
        self._joystick_anchor = None
        self.axis = (0.0, 0.0)

    def _update_axis(self, position):
        if self.joystick_origin is None:
            return
        anchor_x, anchor_y = self._joystick_anchor or self.joystick_origin
        dx = position[0] - anchor_x
        dy = position[1] - anchor_y
        travel = (46 if config.SCREEN_HEIGHT < 500 else 64) / 2 - 8
        distance = math.hypot(dx, dy)
        dead_zone = 2
        if distance <= dead_zone:
            self.axis = (0.0, 0.0)
            return
        ux, uy = dx / distance, dy / distance
        if distance > travel:
            # Discard movement beyond full tilt so reversing needs only a short drag.
            self._joystick_anchor = (position[0] - ux * travel, position[1] - uy * travel)
        scale = min(1.0, (distance - dead_zone) / (travel - dead_zone))
        self.axis = (ux * scale, uy * scale)

    def _skill_timing(self, game, skill_type, now):
        player = game.player
        end = player.skill_cooldowns.get(skill_type, 0)
        duration = player.skill_display_duration.get(skill_type, 0)
        active_end = player.skill_active_until.get(skill_type, 0)
        if active_end > now:
            end = active_end + player.skill_active_cd.get(skill_type, 0)
        if skill_type == 'radiation_laser':
            laser = next((item for item in game.radiation_lasers
                          if item.owner is player and not item.is_expired(now)), None)
            if laser:
                duration = laser.duration + getattr(laser, 'cooldown_ms', 0)
                end = laser.spawn_time + duration
        return end, duration

    def _draw_desktop_skill_status(self, game, character_button):
        _, (cx, cy), radius, _, _ = character_button
        character = CHARACTER_DEFS.get(game.player.character)
        skill_actions = {'K': 'p1_skill1', 'L': 'p1_skill2'}
        skills = [(skill.name, skill.skill_type, skill_actions[skill.key_name])
                  for skill in character.skills] if character else [
            ('手榴弹', 'fisher_grenade', 'p1_skill1')]
        if game.player.character == 'radiation':
            skills.extend([('辐射激光', 'radiation_laser', 'p1_laser'),
                           ('飞镖', 'dart_shield', 'p1_dart')])
        keys = tuple(game._key(action) for _, _, action in skills)
        key_width = 48 if config.MOBILE_LANDSCAPE_VIEW else max(game._keycap_width(key) for key in keys)
        name_width, status_width = 54, 30
        padding, gap, row_height = 6, 4, 18
        width = padding * 2 + name_width + key_width + status_width + gap * 2
        height = 8 + row_height * len(skills)
        x, y = cx + radius - width, cy + radius + 8
        now = config.game_ticks()
        seconds_list = tuple(max(0, math.ceil((self._skill_timing(game, skill_type, now)[0] - now) / 1000))
                             for _, skill_type, _ in skills)
        target = config.SCR
        if isinstance(target, RenderSurface):
            px_w, px_h = target.length(width), target.length(height)
            cache_key = (game.player.character, width, height, px_w, px_h, keys, seconds_list)
            cached = getattr(self, '_desktop_skill_cache', None)
            if cached is None or cached[0] != cache_key:
                panel_surf = pygame.Surface((px_w, px_h), pygame.SRCALPHA)
                panel_view = RenderSurface(panel_surf, (width, height), (px_w, px_h), (0, 0), desktop_ui=True)
                prev_scr = config.SCR
                config.SCR = panel_view
                try:
                    key_x = padding + name_width + gap
                    status_x = key_x + key_width + gap
                    game._draw_panel(0, 0, width, height, r=7)
                    for index, ((name, _, _), key, seconds) in enumerate(zip(skills, keys, seconds_list)):
                        text, color = (f'{seconds}s', (255, 220, 135)) if seconds > 0 else ('就绪', (118, 233, 193))
                        row_y = 4 + row_height * index
                        game._draw_text_fit(name, game.font_skill_status, (231, 243, 255),
                                            pygame.Rect(padding, row_y, name_width, row_height))
                        game._draw_keycap(key, (key_x + key_width // 2, row_y + row_height // 2))
                        game._draw_text_fit(text, game.font_skill_status, color,
                                            pygame.Rect(status_x, row_y, status_width, row_height), align='right')
                finally:
                    config.SCR = prev_scr
                self._desktop_skill_cache = (cache_key, panel_surf)
            target.blit_pixels(self._desktop_skill_cache[1], target.point((x, y)))
        else:
            key_x = x + padding + name_width + gap
            status_x = key_x + key_width + gap
            game._draw_panel(x, y, width, height, r=7)
            for index, ((name, _, _), key, seconds) in enumerate(zip(skills, keys, seconds_list)):
                text, color = (f'{seconds}s', (255, 220, 135)) if seconds > 0 else ('就绪', (118, 233, 193))
                row_y = y + 4 + row_height * index
                game._draw_text_fit(name, game.font_skill_status, (231, 243, 255),
                                    pygame.Rect(x + padding, row_y, name_width, row_height))
                game._draw_keycap(key, (key_x + key_width // 2, row_y + row_height // 2))
                game._draw_text_fit(text, game.font_skill_status, color,
                                    pygame.Rect(status_x, row_y, status_width, row_height), align='right')
        game._draw_gift_hud(now, self._gift_rects(game, cx + radius, y + 4 + height))

    def _skill_for_action(self, game, action):
        if action in ('skill1', 'skill2'):
            if game.player.character:
                key = 'K' if action == 'skill1' else 'L'
                skill = next((skill for skill in CHARACTER_DEFS[game.player.character].skills
                              if skill.key_name == key), None)
                if skill:
                    return skill.skill_type, (skill.name if len(skill.name) <= 3 else '潮汐')
            elif action == 'skill1':
                return 'fisher_grenade', '手榴弹'
            return None, '—'
        if action == 'laser':
            return 'radiation_laser', '激光'
        if action == 'dart':
            return 'dart_shield', '飞镖'
        return None, None

    def _button_art(self, game, action, radius, color, scale):
        active = action in self.fingers.values()
        enabled = action in ('shop', 'pause', 'attack', 'auto_fire', 'skill1', 'laser', 'dart')
        if action == 'auto_fire':
            active = self.auto_fire
        if action == 'skill2':
            enabled = bool(game.player.character)
        if action in ('skill1', 'skill2', 'laser', 'dart'):
            skill_type, _ = self._skill_for_action(game, action)
            if skill_type:
                color = _SKILL_THEME_COLORS.get(skill_type, color)
        source = None
        icon_box = None
        selected = False
        upgrade_level = 0
        if action.startswith('weapon:'):
            key = action.split(':', 1)[1]
            upgrades = game.player.weapon_upgrades
            enabled = key in game.player.owned_weapons
            if game.infinite_mode and not game.online_view and key == 'pistol' and key not in upgrades:
                enabled = False
            selected = active = key == game.player.current_weapon
            source = image_asset(_WEAPON_ASSETS[key], shared_art=True) or game.weapon_icons[key]
            icon_box = (radius * 2 - 6, radius - 2)
            upgrade_level = upgrades.get(key, 0) if enabled else 0
        elif action.startswith('character:'):
            key = action.split(':', 1)[1]
            enabled = key in game.player.owned_characters
            selected = active = key == game.player.character
            source = image_asset(_CHAR_ASSETS[key])
            if source is not None:
                source = _character_portrait(source)
            icon_box = (min(radius * 2 - 6, 38), min(radius * 2 - 6, 40))
            upgrade_level = getattr(game.player, 'character_upgrades', {}).get(key, 0) if enabled else 0

        if source is not None:
            source = trim_transparent(source)[0]
        diameter = round(radius * 2 * scale)
        corner = radius if action in ('attack', 'skill1', 'skill2', 'laser', 'dart') else 12
        icon_size = tuple(round(value * scale) for value in icon_box) if source is not None else None
        stroke = max(1, round(scale)) if game.desktop_controls else 1
        art = touch_button_art(diameter, round(corner * scale), color, enabled, active, action, selected,
                               source, icon_size, stroke)
        return art, enabled, active, source is not None, upgrade_level

    def prepare_button_art(self, game, scale):
        # The projected battlefield already accounts for the top safe inset.
        for action, _, radius, _, color in self._buttons(game, safe_top=0):
            art, *_ = self._button_art(game, action, radius, color, scale)
            if not game.desktop_controls:
                trim_transparent(art)
            yield

    def draw(self, surface, game):
        hd = isinstance(surface, RenderSurface)
        scale = surface.scale if hd else 1
        blit = surface.blit_pixels if hd else surface.blit

        def blit_center(image, center):
            if hd:
                x, y = surface.point(center)
                art, dx, dy = trim_transparent(image)
                blit(art, (x + dx, y + dy))
            else:
                blit(image, image.get_rect(center=center))

        buttons = self._buttons(game)
        for action, center, radius, label, color in buttons:
            art, enabled, active, has_icon, upgrade_level = self._button_art(game, action, radius, color, scale)
            blit_center(art, center)
            if upgrade_level:
                cx, cy = center
                x = cx - radius - 4 if action.startswith('character:') else cx + radius - 14
                badge = pygame.Rect(x, cy - radius, 18, 18)
                Draw.circle(surface, (28, 36, 49), badge.center, 9)
                game._draw_text_fit(str(upgrade_level), game.font_tiny, (255, 224, 110),
                                    badge, align='center')
            if game.desktop_controls:
                key = game.desktop_button_key(action)
                cx, cy = center
                offset = radius + 6 + game._keycap_width(key) // 2
                if action.startswith('weapon:'):
                    hint = (cx + offset, cy)
                elif action in ('shop', 'pause'):
                    hint = (cx, cy - radius - 11)
                else:
                    hint = (cx - offset, cy)
                game._draw_keycap(key, hint)
            if has_icon:
                continue
            font = game.font_tiny if action in ('shop', 'auto_fire', 'attack') else game.font_small
            skill_type, skill_label = self._skill_for_action(game, action)
            if skill_label is not None:
                label = skill_label
            if skill_type:
                now = config.game_ticks()
                end, duration = self._skill_timing(game, skill_type, now)
                if end > now:
                    remaining = end - now
                    label = f'{math.ceil(remaining / 1000)}s'
                    font = game.font_countdown
                    ring = pygame.Rect(0, 0, 2 * radius - 4, 2 * radius - 4)
                    ring.center = center
                    Draw.circle(surface, (47, 81, 99), center, radius - 2, 2)
                    sweep = math.tau * min(1, remaining / max(1, duration))
                    Draw.arc(surface, (125, 225, 241), ring, math.pi / 2, math.pi / 2 + sweep, 3)
                if game.web or (end <= now and not game.desktop_controls):
                    ink = _SKILL_THEME_COLORS.get(
                        skill_type,
                        CHARACTER_DEFS[game.player.character].color if game.player.character else (255, 207, 128),
                    )
                    cx, cy = center
                    icon_ratio = 1.24 if game.web else 0.92
                    icon_px = max(14, round(radius * icon_ratio * scale))
                    icon_y = cy if game.web else cy - round(radius * 0.28)
                    icon_surface = skill_icon_art(skill_type, icon_px, ink, cooled_down=end > now)
                    blit_center(icon_surface, (cx, icon_y))
                    if game.web:
                        continue
                    game._draw_text_fit(label, game.font_tiny, (231, 243, 255),
                                        pygame.Rect(cx - radius + 5, cy + 4, radius * 2 - 10, 18),
                                        align='center')
                    continue
            text_color = (231, 243, 255) if enabled else (123, 138, 154)
            if action == 'attack':
                text_color = (255, 246, 238)
                center = (center[0], center[1] + round(radius * 0.42))
            elif action == 'auto_fire':
                label = '自动开' if active else '自动关'
                text_color = (230, 255, 242) if active else (168, 188, 204)
                center = (center[0], center[1] - 4)
            label_rect = pygame.Rect(0, 0, radius * 2 - 6, 25)
            label_rect.center = center
            game._draw_text_fit(label, font, text_color, label_rect, align='center', target=surface)

        if game.desktop_controls:
            _, (x, y), radius, _, _ = next(button for button in reversed(buttons) if button[0].startswith('weapon:'))
            previous = game._keycap_text(game._key('p1_weapon_prev'))
            following = game._keycap_text(game._key('p1_weapon_next'))
            left = x - radius
            hint = pygame.Rect(left, y + radius + 4, game._diagnostics_rect().right - left, 15)
            game._draw_text_fit(f'{previous} / {following} 切枪', game.font_hold_hint, (180, 220, 232),
                                hint, target=surface)
            self._draw_desktop_skill_status(game, buttons[-1])
            return
        _, (cx, cy), radius, _, _ = buttons[-1]
        game._draw_gift_hud(config.game_ticks(), self._gift_rects(game, cx + radius, cy + radius + 3))

        rest, radius = self._joystick_layout()
        center = self.joystick_origin or rest
        if self.joystick_origin and config.MOBILE_LANDSCAPE_VIEW:
            left = config.WEB_SAFE_INSETS[0] + radius
            right = self._left_column_edge(game, buttons) - radius
            center = (max(left, min(right, center[0])), center[1])
        edge = (111, 226, 226) if self.joystick_origin is not None else (106, 172, 192)
        blit_center(joystick_base_art(round(radius * scale), edge), center)
        thumb = tuple(round(pos + axis * (radius - 16)) for pos, axis in zip(center, self.axis))
        blit_center(joystick_grip_art(round((18 if radius == 46 else 23) * scale), edge), thumb)
