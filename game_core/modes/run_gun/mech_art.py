"""PNG-based Titan Mech Warrior rendering, crisp PNG effect sprites, and building particle disintegration."""
from functools import lru_cache
import math
import pygame

from ... import bitmap_ui, config
from ...arcade import flipped
from ...asset_loader import image_asset, scale_surface_cached
from . import FISHER_NAME
from .effect_art import _alpha_sprite, effect_beam, effect_sprite, tinted_sprite
from .hud import AMBER, MINT, _hero_portrait, bar, label_image
from .mech import LANDMARK_MAX_HP, PROP_MAX_HP, SPAN_MAX_HP, mech_palette

_UNSET = object()

MECH_W, MECH_H = 92, 102
MECH_WALK_W, MECH_WALK_H = 106, 108
# Per-frame ground-sole & torso alignment offsets (logical px) for titan_mech_walk_0..3.png
# so the soles stay planted on the ground and the torso stays rock-steady without hopping/swaying.
MECH_WALK_FOOT_OFFSET = (0.4, 2.0, 4.8, 3.6)
MECH_WALK_TORSO_X_OFFSET = (0.0, 1.0, 1.4, 0.6)
MECH_GUN_W, MECH_GUN_H = 36, 14
POD_W, POD_H = 54, 108


@lru_cache(maxsize=64)
def _mech_sprite_cached(image, w_px, h_px, reverse, tilt_deg, standby):
    spr = scale_surface_cached(image, (max(1, w_px), max(1, h_px)))
    if reverse:
        spr = flipped(spr)
    if tilt_deg:
        spr = pygame.transform.rotate(spr, tilt_deg)
    if standby:
        spr = spr.copy()
        spr.fill((205, 220, 232, 255), special_flags=pygame.BLEND_RGBA_MULT)
    return spr


@lru_cache(maxsize=32)
def _mech_crouch_cached(image, w_px, h_px, reverse):
    """Tactical hydraulic crouch: keeps upper torso/cockpit 1:1 crisp while tucking lower legs."""
    full = scale_surface_cached(image, (max(1, w_px), max(1, h_px)))
    split = max(1, round(h_px * 0.62))
    leg_h = max(1, h_px - split)
    tucked_leg_h = max(1, round(leg_h * 0.48))
    overlap = max(1, round(h_px * 0.04))
    out_h = split + tucked_leg_h - overlap
    canvas = pygame.Surface((w_px, out_h), pygame.SRCALPHA)
    legs = pygame.transform.smoothscale(full.subsurface((0, split, w_px, leg_h)), (w_px, tucked_leg_h))
    torso = full.subsurface((0, 0, w_px, split))
    canvas.blit(legs, (0, out_h - tucked_leg_h))
    canvas.blit(torso, (0, 0))
    if reverse:
        canvas = flipped(canvas)
    return canvas


@lru_cache(maxsize=32)
def _dualcore_walk_cached(image, w_px, h_px, reverse, frame):
    """Animate the new mech's two legs independently while its torso stays steady."""
    full = scale_surface_cached(image, (max(1, w_px), max(1, h_px)))
    split = round(h_px * 0.57)
    mid = round(w_px * 0.52)
    canvas = pygame.Surface((w_px, h_px), pygame.SRCALPHA)
    canvas.blit(full, (0, 0), (0, 0, w_px, split))
    stride = (0, 10, 0, -10)[frame % 4]
    for left, right, angle in ((0, mid, stride), (mid, w_px, -stride)):
        part = full.subsurface((left, split, right - left, h_px - split))
        rotated = pygame.transform.rotate(part, angle)
        pivot = (left + (right - left) // 2, split)
        canvas.blit(rotated, rotated.get_rect(midtop=pivot))
    return flipped(canvas) if reverse else canvas


@lru_cache(maxsize=128)
def _mech_gun_cached(image, w_px, h_px, reverse, deg_bucket):
    # Pad gun image so its left-center breech sits at the exact center of the rotation canvas!
    spr = scale_surface_cached(image, (max(1, w_px), max(1, h_px)))
    canvas_w = w_px * 2 + 4
    canvas_h = max(h_px, w_px) + 4
    canvas = pygame.Surface((canvas_w, canvas_h), pygame.SRCALPHA)
    # Place breech slightly overlapping pivot (x = canvas_w // 2 - 4)
    canvas.blit(spr, (canvas_w // 2 - max(2, w_px // 9), (canvas_h - h_px) // 2))
    if deg_bucket:
        canvas = pygame.transform.rotate(canvas, -deg_bucket)
    if reverse:
        canvas = flipped(canvas)
    return canvas


@lru_cache(maxsize=64)
def _ghost_sprite_cached(image, w_px, h_px, reverse, tint, alpha):
    # Bake opacity into per-pixel alpha (no per-frame set_alpha scalar fallback).
    spr = scale_surface_cached(image, (max(1, w_px), max(1, h_px))).copy()
    if reverse:
        spr = flipped(spr)
    spr.fill((*tint, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    return spr


@lru_cache(maxsize=256)
def _particle_chip(size_bucket, qcolor, alpha_bucket):
    # Painted PNG debris chip tinted to quantized structure color (zero pygame.draw + >98% cache hit).
    base = image_asset('modes/run_gun/effects/debris.png')
    s = max(2, int(size_bucket))
    alpha = max(64, min(255, int(alpha_bucket * 64)))
    if base is not None:
        spr = scale_surface_cached(tinted_sprite(base, qcolor), (s, s))
        return _alpha_sprite(spr, alpha) if alpha < 255 else spr
    surf = pygame.Surface((s, s), pygame.SRCALPHA)
    surf.fill((*qcolor, alpha))
    return surf


def _pilot_role_meta(role):
    """Return normalized (role_key, short_name, accent_color) for the pilot inside a Titan Mech."""
    if role and role in config.CHARACTER_DEFS:
        cdef = config.CHARACTER_DEFS[role]
        return role, cdef.nick, cdef.color
    return None, FISHER_NAME, AMBER


@lru_cache(maxsize=64)
def _mech_pilot_badge(role, scale_key, points_right):
    """Side callout badge showing the portrait and short name of the pilot inside the mech."""
    role_key, nick, role_color = _pilot_role_meta(role)
    scale = max(0.5, scale_key / 100.0)
    pad = max(2, round(2 * scale))
    tail = max(4, round(6 * scale))
    border = max(1, round(1.8 * scale))
    radius = max(4, round(7 * scale))
    inner_pad = max(3, round(4 * scale))
    gap = max(2, round(4 * scale))
    avatar_size = max(12, round(18 * scale))
    text_color = tuple(min(255, round(c * 0.45 + 255 * 0.55)) for c in role_color)
    lbl = label_image(nick, max(9, round(12 * scale)), text_color, True)
    portrait = _hero_portrait(role_key)
    has_portrait = portrait is not None
    content_w = (avatar_size + gap if has_portrait else 0) + lbl.get_width()
    bw = max(max(36, round(44 * scale)), content_w + inner_pad * 2)
    bh = max(max(18, round(24 * scale)), max(avatar_size, lbl.get_height()) + max(4, round(6 * scale)))

    surf = pygame.Surface((bw + tail + pad * 2, bh + pad * 2), pygame.SRCALPHA)
    bx = pad if points_right else pad + tail
    by = pad
    pygame.draw.rect(surf, (10, 24, 38, 224), (bx, by, bw, bh), border_radius=radius)
    pygame.draw.rect(surf, (*role_color, 255), (bx, by, bw, bh), border, border_radius=radius)

    mid_y = by + bh // 2
    th = max(2, round(4 * scale))
    if points_right:
        pts = [(bx + bw - border, mid_y - th), (bx + bw + tail, mid_y), (bx + bw - border, mid_y + th)]
    else:
        pts = [(bx + border, mid_y - th), (bx - tail, mid_y), (bx + border, mid_y + th)]
    pygame.draw.polygon(surf, (*role_color, 255), pts)

    cursor_x = bx + inner_pad
    if has_portrait:
        av_rect = pygame.Rect(cursor_x, mid_y - avatar_size // 2, avatar_size, avatar_size)
        pygame.draw.rect(surf, (18, 38, 56, 235), av_rect, border_radius=max(2, round(4 * scale)))
        fit = portrait.get_rect().fit(av_rect.inflate(-2, -2))
        if fit.w > 0 and fit.h > 0:
            surf.blit(scale_surface_cached(portrait, fit.size), fit)
        cursor_x = av_rect.right + gap
    surf.blit(lbl, lbl.get_rect(midleft=(cursor_x, mid_y)))
    return surf


def draw_mech_pilot_badge(surface, sx, draw_y, facing, pilot_character, *, is_crouching=False):
    """Draw a compact side badge beside the piloted mech identifying the hero inside."""
    points_right = facing >= 0
    width = surface.get_size()[0]
    if points_right and sx < 96:
        points_right = False
    elif not points_right and sx > width - 96:
        points_right = True
    role_key, _, _ = _pilot_role_meta(pilot_character)
    scale_key = max(50, round(surface.scale * 100))
    badge = _mech_pilot_badge(role_key, scale_key, points_right)
    edge_offset = 42.0
    by = draw_y - (50.0 if is_crouching else 74.0)
    if points_right:
        px, py = surface.point((sx - edge_offset, by))
        rect = badge.get_rect(midright=(px, py))
    else:
        px, py = surface.point((sx + edge_offset, by))
        rect = badge.get_rect(midleft=(px, py))
    surface.blit_pixels(badge, rect)


def clear_caches():
    _dualcore_flame_source.cache_clear()
    _mech_sprite_cached.cache_clear()
    _mech_crouch_cached.cache_clear()
    _dualcore_walk_cached.cache_clear()
    _mech_gun_cached.cache_clear()
    _ghost_sprite_cached.cache_clear()
    _particle_chip.cache_clear()
    _mech_pilot_badge.cache_clear()


@lru_cache(maxsize=1)
def _dualcore_flame_source():
    # Remove the muzzle's yellow cast before applying the red/blue exhaust colors.
    source = image_asset('modes/run_gun/effects/muzzle.png')
    return pygame.transform.grayscale(source) if source is not None else None


def _draw_dualcore_hover_thrusters(surface, x, y, facing, tick):
    """Draw pulsing exhaust behind the backpack and beneath both feet."""
    flame = _dualcore_flame_source()
    if flame is None:
        return
    pulse = (0, 6, 12, 6)[(tick // 3) % 4]
    # Anchors follow the illustrated rear engine and soles when the sprite flips.
    jets = ((x - facing * 20, y - 70, facing * -5, 68 + pulse, 24),
            (x - facing * 13, y - 6, facing * -3, 64 + pulse, 20),
            (x + facing * 15, y - 6, facing * 3, 64 + pulse, 20))
    for index, (jet_x, jet_y, drift, length, width) in enumerate(jets):
        start = (jet_x, jet_y)
        end = (jet_x + drift, jet_y + length)
        color = (255, 65, 90) if index == 1 else (75, 185, 255)
        # The muzzle texture has a bright origin and tapers toward its end.
        effect_beam(surface, flame, start, end, width + 12, tint=color, opacity=190)
        effect_beam(surface, flame, start, (jet_x + drift * 0.65, jet_y + length * 0.72),
                    width, tint=(205, 240, 255), opacity=255)
        effect_sprite(surface, flame, jet_x, jet_y + 4, 22, 16, angle=270,
                      tint=(225, 245, 255), opacity=240)


def draw_titan_mech(surface, mech, camera, tick, *, aim=(1, 0), moving=False, grounded=True, crouching=False,
                    world_label=None, pos=None, pilot_character=_UNSET):
    """Draw a dropping, standby, or piloted Titan Mech Warrior using crisp PNG sprites."""
    if mech.state in ('dormant', 'spent'):
        return
    world_x, world_y = pos if pos is not None else (mech.x, mech.y)
    sx = world_x - camera
    if not -180 < sx < surface.get_size()[0] + 180:
        return

    role = mech.pilot_character if pilot_character is _UNSET else pilot_character
    _, accent, glow = mech_palette(role)
    dualcore = getattr(mech, 'variant', 'titan') == 'dualcore'
    if dualcore:
        accent, glow = (255, 65, 75), (55, 205, 255)

    # 1. Orbital Drop Animation (PNG Drop Pod + PNG beam/muzzle plume)
    if mech.state == 'dropping':
        dy = mech.drop_y
        effect_sprite(surface, 'water_aura', sx, mech.y - 4, 72, 22, opacity=140, tint=glow)
        effect_beam(surface, 'beam', (sx, max(-60, dy - 200)), (sx, dy - 18), 22, tint=glow)
        effect_beam(surface, 'beam', (sx, max(-60, dy - 160)), (sx, dy - 18), 9, tint=(255, 248, 225))
        effect_sprite(surface, 'muzzle', sx, dy - 6, 42, 28, opacity=210, tint=accent)
        pod_art = image_asset('modes/run_gun/titan_mech_pod.png')
        if pod_art is not None:
            pod_spr = scale_surface_cached(pod_art, (surface.length(POD_W), surface.length(POD_H)))
            surface.blit_pixels(pod_spr, pod_spr.get_rect(midbottom=surface.point((sx, dy))))
        if world_label is not None:
            world_label(surface, sx, mech.y - 46, '空投机甲着陆中!', glow, 128, urgent=True)
        return

    # 2. Compute Dynamic Animation Pose for PNG Sprite
    sy = world_y
    f = mech.facing
    piloted = mech.is_piloted
    is_crouching = piloted and crouching and grounded and mech.ram_ticks <= 0 and not mech.stomping
    reverse = f < 0
    bob = 0.0
    tilt = 0

    if piloted:
        if mech.ram_ticks > 0:
            tilt = -5 if f > 0 else 5
            bob = -2.0
        elif mech.stomping:
            tilt = 0
            bob = -3.0
        elif is_crouching:
            bob = 0.0
            tilt = 0
        elif moving and grounded:
            # Keep chassis rock-steady while walking; walk frames handle leg stride.
            bob = 0.0
            tilt = 0
        elif not grounded:
            bob = -2.0
            tilt = -2 if f > 0 else 2
        else:
            bob = math.sin(tick * 0.08) * 0.6
    else:
        bob = math.sin(tick * 0.08) * 0.8

    # Keep the heavy armored chassis planted (barrel recoil lives on the turret gun, not the whole mech body).
    draw_x = sx
    draw_y = sy + bob

    # Standby soft entry aura on ground (proper alpha PNG, no solid circle!)
    if not piloted:
        pulse = 0.8 + 0.2 * math.sin(tick * 0.15)
        effect_sprite(surface, 'water_aura', sx, sy - 4, round(84 * pulse), 26, opacity=125, tint=glow)

    # Select walk-cycle frame when moving, dynamic stride frame when jumping/ramming, gunless body when piloted idle
    torso_x_offset = 0.0
    if not piloted:
        mech_art = image_asset('modes/run_gun/titan_mech.png')
        w_px, h_px = surface.length(MECH_W), surface.length(MECH_H)
        foot_offset = 0.0
    elif is_crouching:
        mech_art = image_asset('modes/run_gun/titan_mech_body.png') or image_asset('modes/run_gun/titan_mech.png')
        w_px, h_px = surface.length(MECH_W), surface.length(MECH_H)
        foot_offset = 0.0
    elif moving and grounded and mech.ram_ticks <= 0:
        frame_idx = (tick // 8) % 4
        mech_art = image_asset(f'modes/run_gun/titan_mech_walk_{frame_idx}.png') or image_asset('modes/run_gun/titan_mech_body.png')
        w_px, h_px = surface.length(MECH_WALK_W), surface.length(MECH_WALK_H)
        foot_offset = MECH_WALK_FOOT_OFFSET[frame_idx]
        torso_x_offset = MECH_WALK_TORSO_X_OFFSET[frame_idx] * f
    elif not grounded or mech.ram_ticks > 0:
        mech_art = image_asset('modes/run_gun/titan_mech_walk_2.png') or image_asset('modes/run_gun/titan_mech_body.png')
        w_px, h_px = surface.length(MECH_WALK_W), surface.length(MECH_WALK_H)
        foot_offset = MECH_WALK_FOOT_OFFSET[2]
        torso_x_offset = MECH_WALK_TORSO_X_OFFSET[2] * f
    else:
        mech_art = image_asset('modes/run_gun/titan_mech_body.png') or image_asset('modes/run_gun/titan_mech.png')
        w_px, h_px = surface.length(MECH_W), surface.length(MECH_H)
        foot_offset = 0.0

    if dualcore:
        mech_art = image_asset('modes/run_gun/titan_mech_dualcore.png')
        w_px, h_px = surface.length(MECH_W), surface.length(MECH_H)
        foot_offset = 0.0
        torso_x_offset = 0.0

    sprite_x = draw_x + torso_x_offset

    # Siege Ram Afterimage Trails (pre-baked alpha, zero per-frame set_alpha)
    if piloted and mech.ram_ticks > 0 and mech_art is not None:
        for i in (3, 2, 1):
            gx = sprite_x - f * i * 18
            ghost = _ghost_sprite_cached(mech_art, w_px, h_px, reverse, glow, max(36, 140 - i * 34))
            surface.blit_pixels(ghost, ghost.get_rect(midbottom=surface.point((gx, draw_y + foot_offset))))

    # Jetpack PNG Thruster Flames
    jet_x = draw_x - f * 35
    jet_y = draw_y - 56
    if piloted and mech.ram_ticks > 0:
        effect_beam(surface, 'beam', (jet_x, jet_y), (jet_x - f * 78, jet_y + 6), 18, tint=glow)
        effect_sprite(surface, 'muzzle', jet_x - f * 10, jet_y + 2, 34, 22, opacity=210, tint=accent)
    elif piloted and (mech.hovering or not grounded):
        if dualcore:
            _draw_dualcore_hover_thrusters(surface, draw_x, draw_y, f, tick)
        else:
            flame_len = 32 + 8 * math.sin(tick * 0.7)
            effect_beam(surface, 'beam', (jet_x, jet_y), (jet_x - f * 8, jet_y + flame_len), 13, tint=glow)
            effect_sprite(surface, 'muzzle', jet_x - f * 4, jet_y + flame_len * 0.45, 24, 24, opacity=200, tint=accent)

    # Main High-Detail Titan Mech PNG Sprite (completely clean, no rings or blobs!)
    if mech_art is not None:
        if is_crouching:
            spr = _mech_crouch_cached(mech_art, w_px, h_px, reverse)
        elif dualcore and piloted and moving and grounded and mech.ram_ticks <= 0:
            spr = _dualcore_walk_cached(mech_art, w_px, h_px, reverse, (tick // 8) % 4)
        else:
            spr = _mech_sprite_cached(mech_art, w_px, h_px, reverse, tilt, not piloted)
        surface.blit_pixels(spr, spr.get_rect(midbottom=surface.point((sprite_x, draw_y + foot_offset))))

    # Directional Gimbaled Twin Rotary Autocannon + Muzzle Flash (tracks up/down/diagonal aim!)
    ax, ay = aim if piloted else (f, 0.0)
    alen = math.hypot(ax, ay) or 1.0
    ax, ay = ax / alen, ay / alen
    if piloted:
        gun_art = image_asset('modes/run_gun/titan_mech_gun.png')
        if dualcore and gun_art is not None:
            gun_art = tinted_sprite(gun_art, (110, 155, 255))
        pitch_deg = max(-82.0, min(78.0, math.degrees(math.atan2(ay, abs(ax)))))
        deg_bucket = 3 * round(pitch_deg / 3)
        shot_recoil = max(0.0, 4.0 - (tick - mech.last_shot_tick) * 1.2)
        pivot_x = draw_x + f * (28.0 if dualcore else 12.0) - ax * shot_recoil
        pivot_y = draw_y - ((42.0 if is_crouching else 61.0) if dualcore else (36.5 if is_crouching else 55.5)) - ay * shot_recoil
        if gun_art is not None:
            gun_spr = _mech_gun_cached(gun_art, surface.length(MECH_GUN_W), surface.length(MECH_GUN_H),
                                       reverse, deg_bucket)
            surface.blit_pixels(gun_spr, gun_spr.get_rect(center=surface.point((pivot_x, pivot_y))))
        muzzle_x = pivot_x + ax * 33.0
        muzzle_y = pivot_y + ay * 33.0
        if 0 <= tick - mech.last_shot_tick <= 3:
            fade = 1.0 - (tick - mech.last_shot_tick) / 4.0
            effect_sprite(surface, 'muzzle', muzzle_x + ax * 5, muzzle_y + ay * 5, 30, 20,
                          opacity=round(235 * fade), tint=accent)

    # Siege Ram Energy Shield Sprite
    if piloted and mech.ram_ticks > 0:
        effect_sprite(surface, 'energy_shield', draw_x + f * 32, draw_y - 48, 52, 86, opacity=185, tint=glow)

    # Seismic Stomp Downward Energy Plume (heavy diving jet column + compressed foot shock cone)
    if piloted and mech.stomping:
        pulse = 0.9 + 0.14 * math.sin(tick * 1.3)
        effect_beam(surface, 'beam', (draw_x, draw_y - 118), (draw_x, draw_y + 14),
                    round(36 * pulse), tint=accent, opacity=225)
        effect_beam(surface, 'beam', (draw_x, draw_y - 104), (draw_x, draw_y + 12),
                    round(16 * pulse), tint=(255, 250, 232), opacity=245)
        effect_sprite(surface, 'energy_shield', draw_x, draw_y + 2, 74, 30, angle=90,
                      opacity=215, tint=glow)
        effect_sprite(surface, 'blast', draw_x, draw_y - 4, round(72 * pulse), round(44 * pulse),
                      opacity=235, tint=accent)
        effect_sprite(surface, 'muzzle', draw_x, draw_y + 4, 54, 34, angle=-90,
                      opacity=230, tint=(255, 242, 200))

    # Transformation Entry Burst (clean PNG beam + aura)
    if piloted and 0 <= tick - mech.transform_tick < 22:
        t = (tick - mech.transform_tick) / 22.0
        fade = (1.0 - t) ** 1.4
        effect_beam(surface, 'beam', (draw_x, draw_y - 260), (draw_x, draw_y), max(4, round(48 * fade)), tint=glow)
        effect_sprite(surface, 'water_aura', draw_x, draw_y - 48, round(70 + t * 90), round(70 + t * 90),
                      opacity=round(200 * fade), tint=glow)

    # Status Gauges below feet (5 golden armor plates + 45s cyan energy bar)
    bar_y = sy + 6
    pip_w, gap = (12, 3) if mech.max_armor >= 5 else (18, 4)
    total_w = mech.max_armor * pip_w + (mech.max_armor - 1) * gap
    start_x = sx - total_w / 2
    if piloted:
        draw_mech_pilot_badge(surface, draw_x, draw_y, f, role, is_crouching=is_crouching)
        for i in range(mech.max_armor):
            col = (255, 218, 108) if i < mech.armor else (52, 68, 82)
            bitmap_ui.stamp(surface, 'pip', (start_x + i * (pip_w + gap), bar_y - 2, pip_w, 5), col)
        bar(surface, (sx - 36, bar_y + 6, 72, 5), mech.energy_fraction(tick), glow)
        efrac = mech.eject_fraction()
        if efrac > 0:
            bar(surface, (sx - 36, sy - 108, 72, 7), efrac, AMBER)
            if world_label is not None:
                epct = int(efrac * 20) * 5
                world_label(surface, sx, sy - 122, f'长按F退出机甲 {epct}%', AMBER, 148, urgent=True)
    else:
        if mech.armor < mech.max_armor:
            for i in range(mech.max_armor):
                col = (255, 218, 108) if i < mech.armor else (52, 68, 82)
                bitmap_ui.stamp(surface, 'pip', (start_x + i * (pip_w + gap), bar_y - 2, pip_w, 5), col)
        frac = mech.boarding_fraction(tick)
        if frac > 0:
            bar(surface, (sx - 36, sy - 108, 72, 7), frac, MINT)
        if world_label is not None:
            pct = int(frac * 20) * 5
            label = f'登机中 {pct}%' if frac > 0 else '站立1秒 自动驾驶泰坦机甲'
            world_label(surface, sx, sy - 122, label, glow, 168, urgent=True)


def draw_mech_projectiles_and_fx(surface, encounter, camera, tick):
    """Draw PNG-sprite missiles, Railcannon beams, shockwaves, and dissolving building particles."""
    dt = getattr(encounter, 'destructible_terrain', None)
    width = surface.get_size()[0]

    # 1. Passive Homing Missiles (campaign/endless torpedo.png sprite + cyan wake trail)
    for missile in getattr(encounter, 'mech_missiles', ()):
        if isinstance(missile, (tuple, list)):
            mx, my, angle, color, trail = missile
        else:
            mx, my, angle, color, trail = missile.x, missile.y, missile.angle, missile.color, missile.trail
        sx = mx - camera
        if not -60 < sx < width + 60:
            continue
        tlen = len(trail)
        for idx, (px, py) in enumerate(trail):
            frac = (idx + 1) / max(1, tlen)
            effect_sprite(surface, 'dust', px - camera, py, round(8 + frac * 13), round(8 + frac * 13),
                          opacity=round(155 * frac), tint=tuple(color))
        tail_x = sx - math.cos(angle) * 19
        tail_y = my - math.sin(angle) * 19
        effect_sprite(surface, 'muzzle', tail_x, tail_y, 25, 25, opacity=225, tint=tuple(color))
        deg = (-90.0 - math.degrees(angle)) % 360.0
        effect_sprite(surface, 'effects/skills/torpedo.png', sx, my, 30, 46, angle=deg, opacity=255)

    if dt is None:
        return

    # 2. Siege Railcannon Beams (Titan: heavy industrial plasma cannon; Dual-Core: red/cyan twin-helix star-piercer)
    for beam in dt.rail_beams:
        x0, y0, x1, y1, color, born, dur = beam[:7]
        style = beam[7] if len(beam) > 7 else 'titan'
        age = tick - born
        if not 0 <= age < dur:
            continue
        q_age = (age // 2) * 2
        t = q_age / dur
        punch = 1.0 if t < 0.34 else (1.0 - (t - 0.34) / 0.66) ** 1.15
        fade = (1.0 - t) ** 1.08
        pulse = (0.94, 1.06, 0.98, 1.04)[(tick // 3) % 4]
        p0 = (x0 - camera, y0)
        p1 = (x1 - camera, y1)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        beam_len = math.hypot(dx, dy) or 1.0
        ux, uy = dx / beam_len, dy / beam_len
        nx, ny = -uy, ux
        angle = -math.degrees(math.atan2(dy, dx))
        if style == 'dualcore':
            cyan = (55, 205, 255)
            crimson = (255, 65, 75)
            violet = (165, 118, 255)
            # Sleek violet fusion aura + crackling lightning core + blazing starlight spine (short burst laser)
            effect_beam(surface, 'beam', p0, p1, max(10, round(86 * punch * pulse)),
                        tint=violet, opacity=round(150 * fade))
            effect_beam(surface, 'effects/skills/lightning-chain.png', p0, p1, max(8, round(44 * punch)),
                        tint=cyan, opacity=round(215 * fade))
            effect_beam(surface, 'beam', p0, p1, max(5, round(34 * punch * pulse)),
                        tint=(255, 252, 255), opacity=round(255 * fade))
            # Tightly-wound crimson & aurora-cyan double-helix energy strands across the short beam
            segments = 6
            amp = 16.0 * punch
            phase = t * 9.0
            for side, strand_col in ((1.0, cyan), (-1.0, crimson)):
                prev = p0
                for s in range(1, segments + 1):
                    u = s / segments
                    env = math.sin(u * math.pi) ** 0.45
                    off = side * math.sin(u * math.tau * 1.25 - phase) * amp * env
                    curr = (p0[0] + dx * u + nx * off, p0[1] + dy * u + ny * off)
                    effect_beam(surface, 'beam', prev, curr, max(5, round(24 * punch)),
                                tint=strand_col, opacity=round(235 * fade))
                    prev = curr
            # Starburst resonance nodes along the short burst beam
            for i, base_u in enumerate((0.35, 0.72)):
                u = min(0.92, base_u + t * 0.14)
                rx = p0[0] + dx * u
                ry = p0[1] + dy * u
                node_col = cyan if i % 2 == 0 else crimson
                ring_sz = round((44 + t * 32) * punch)
                if ring_sz >= 12:
                    effect_sprite(surface, 'effects/skills/emp-burst-ring.png', rx, ry,
                                  ring_sz, ring_sz, angle=(tick * 14 + i * 45) % 360,
                                  opacity=round(215 * fade), tint=node_col)
                star_sz = round((28 + (i % 2) * 8) * punch)
                if star_sz >= 10:
                    effect_sprite(surface, 'effects/skills/radiation-hit.png', rx, ry,
                                  star_sz, star_sz, angle=(angle + i * 30) % 360,
                                  opacity=round(240 * fade), tint=(255, 245, 255))
            # Twin-core vortex muzzle discharge + compact starburst tip at short-beam endpoint
            effect_sprite(surface, 'effects/skills/magnetic-vortex.png', p0[0], p0[1],
                          round(82 + t * 54), round(82 + t * 54),
                          angle=(tick * 18) % 360, opacity=round(230 * fade), tint=cyan)
            effect_sprite(surface, 'effects/skills/emp-burst-ring.png', p0[0], p0[1],
                          round(68 + t * 68), round(68 + t * 68),
                          angle=(-tick * 14) % 360, opacity=round(240 * fade), tint=crimson)
            effect_sprite(surface, 'muzzle', p0[0] + ux * 20, p0[1] + uy * 20,
                          round(86 * punch), round(52 * punch), angle=angle,
                          opacity=round(255 * fade), tint=(245, 248, 255))
            if -120 < p1[0] < width + 120:
                effect_sprite(surface, 'effects/skills/magnetic-vortex.png', p1[0], p1[1],
                              round(70 + t * 48), round(70 + t * 48),
                              angle=(-tick * 16) % 360, opacity=round(220 * fade), tint=crimson)
                effect_sprite(surface, 'effects/skills/emp-burst-ring.png', p1[0], p1[1],
                              round(58 + t * 62), round(58 + t * 62),
                              opacity=round(235 * fade), tint=cyan)
            continue

        mid_tint = tuple(min(255, c + 56) for c in color)
        hot_tint = tuple(min(255, round(c * 0.35 + 255 * 0.65)) for c in color)
        # Massive outer ion aura, heavy main plasma column, parallel twin energy rails, and blazing white-hot core
        effect_beam(surface, 'beam', p0, p1, max(16, round(176 * punch * pulse)),
                    tint=color, opacity=round(168 * fade))
        effect_beam(surface, 'beam', p0, p1, max(12, round(118 * punch * pulse)),
                    tint=mid_tint, opacity=round(245 * fade))
        rail_off = 13.0 * punch
        for side in (-1.0, 1.0):
            rp0 = (p0[0] + nx * side * rail_off, p0[1] + ny * side * rail_off)
            rp1 = (p1[0] + nx * side * rail_off, p1[1] + ny * side * rail_off)
            effect_beam(surface, 'beam', rp0, rp1, max(8, round(46 * punch * pulse)),
                        tint=hot_tint, opacity=round(215 * fade))
        effect_beam(surface, 'beam', p0, p1, max(8, round(68 * punch * pulse)),
                    tint=(255, 253, 246), opacity=round(255 * fade))
        effect_beam(surface, 'beam', p0, p1, max(4, round(38 * punch)),
                    tint=(255, 255, 255), opacity=round(255 * fade))
        # Six surging Mach shock collars & crackling high-voltage side arcs along the mega beam
        for i in range(6):
            u = min(0.96, 0.05 + i * 0.16 + t * 0.22)
            rx = p0[0] + dx * u
            ry = p0[1] + dy * u
            ring_r = round((56 + i * 8 + t * 34) * punch)
            if ring_r >= 10:
                effect_sprite(surface, 'energy_shield', rx, ry, max(14, round(ring_r * 0.44)), ring_r,
                              angle=angle, opacity=round(195 * fade), tint=color)
            if t < 0.72:
                side = 1 if (tick + i) % 2 == 0 else -1
                arc_off = (22 + (i % 2) * 10) * punch
                effect_sprite(surface, 'cyan_bolt', rx + nx * side * arc_off, ry + ny * side * arc_off,
                              round(44 * punch), round(18 * punch), angle=angle,
                              opacity=round(225 * fade), tint=mid_tint)
        # Dramatic mega-cannon muzzle discharge: wide shock ring + layered core blast + blazing muzzle flare
        effect_sprite(surface, 'water_aura', p0[0], p0[1], round(112 + t * 88), round(112 + t * 88),
                      opacity=round(210 * fade), tint=color)
        effect_sprite(surface, 'blast', p0[0], p0[1], round(96 + t * 58), round(96 + t * 58),
                      opacity=round(250 * fade), tint=mid_tint)
        effect_sprite(surface, 'muzzle', p0[0] + ux * 28, p0[1] + uy * 28,
                      round(112 * punch), round(74 * punch), angle=angle,
                      opacity=round(250 * fade), tint=(255, 252, 236))
        if -120 < p1[0] < width + 120:
            effect_sprite(surface, 'water_aura', p1[0], p1[1], round(92 + t * 66), round(92 + t * 66),
                          opacity=round(195 * fade), tint=color)
            effect_sprite(surface, 'blast', p1[0], p1[1], round(82 + t * 52), round(82 + t * 52),
                          opacity=round(240 * fade), tint=mid_tint)

    # 3. Expanding Shockwaves (ground-level foot explosions for Seismic Overdrive & Stomp, plus standard rings)
    for sw in dt.shockwaves:
        cx, cy, max_r, color, born, dur = sw[:6]
        style = sw[6] if len(sw) > 6 else 'ring'
        age = tick - born
        if not 0 <= age < dur:
            continue
        sx = cx - camera
        if not -max_r - 80 < sx < width + max_r + 80:
            continue
        q_age = (age // 2) * 2
        t = q_age / dur
        ease = 1.0 - (1.0 - t) ** 2.2
        fade = (1.0 - t) ** 1.15
        r = max(18, round(max_r * ease))
        hot_col = tuple(min(255, round(c * 0.45 + 255 * 0.55)) for c in color)
        if style == 'quake':
            # Ground-hugging twin shockwave rings + kicking dust wave right beneath the mech's feet
            effect_sprite(surface, 'dust', sx, cy + 4, round(r * 2.15), max(22, round(r * 0.34)),
                          opacity=round(215 * fade))
            effect_sprite(surface, 'water_aura', sx, cy, round(r * 2.25), max(28, round(r * 0.48)),
                          opacity=round(240 * fade), tint=color)
            effect_sprite(surface, 'water_aura', sx, cy - 4, round(r * 1.65), max(22, round(r * 0.36)),
                          opacity=round(220 * fade), tint=hot_col)
            # Violent underfoot explosion: blinding foot flash + twin ground-skimming flame jets
            if t < 0.32:
                ff = 1.0 - t / 0.32
                effect_sprite(surface, 'muzzle', sx, cy - 8, round(150 + t * 140), round(86 + t * 60),
                              opacity=round(255 * ff), tint=(255, 250, 224))
                jet_off = 32 + t * 160
                effect_sprite(surface, 'muzzle', sx - jet_off, cy - 4, 148, 66, angle=180,
                              opacity=round(245 * ff), tint=(255, 198, 92))
                effect_sprite(surface, 'muzzle', sx + jet_off, cy - 4, 148, 66, angle=0,
                              opacity=round(245 * ff), tint=(255, 198, 92))
                effect_beam(surface, 'beam', (sx, cy + 2), (sx, cy - 150 * (0.4 + t * 1.8)),
                            max(10, round(64 * ff)), tint=hot_col, opacity=round(220 * ff))
            # Core underfoot fireball + cascading twin ground explosions radiating outward left & right
            if t < 0.72:
                bf = (1.0 - t / 0.72) ** 1.1
                core_sz = round(118 + t * 130)
                effect_sprite(surface, 'blast', sx, cy - 16 - t * 26, core_sz, round(core_sz * 0.82),
                              opacity=round(255 * bf), tint=color)
                for ring_idx, (delay, spread_frac, scale_k) in enumerate(((0.04, 0.36, 0.82),
                                                                          (0.12, 0.66, 0.72),
                                                                          (0.20, 0.92, 0.60))):
                    if t >= delay:
                        lt = min(1.0, (t - delay) / max(0.01, 0.72 - delay))
                        lf = (1.0 - lt) ** 1.15
                        bsz = round((62 + lt * 78) * scale_k)
                        bx_off = max_r * spread_frac * (0.45 + 0.55 * ease)
                        by_pos = cy - 8 - lt * 24
                        for side in (-1, 1):
                            effect_sprite(surface, 'blast', sx + side * bx_off, by_pos,
                                          bsz, round(bsz * 0.85), opacity=round(240 * lf))
            # High-velocity radial ground embers bursting upward from underfoot
            if t < 0.65:
                sf = 1.0 - t / 0.65
                for i in range(8):
                    ang = -math.pi * (0.08 + 0.84 * (i / 7.0))
                    dist = 24 + t * max_r * 0.88
                    ex = sx + math.cos(ang) * dist
                    ey = cy - 4 + math.sin(ang) * dist * 0.68 + t * t * 42
                    deg = -math.degrees(ang)
                    effect_sprite(surface, 'amber_bolt', ex, ey, 22, 7, angle=deg,
                                  opacity=round(240 * sf), tint=(255, 206, 98))
        elif style == 'stomp':
            # Heavy seismic stomp landing: flat underfoot shockwave, dust burst & twin side flame jets
            effect_sprite(surface, 'dust', sx, cy + 4, round(r * 1.95), max(18, round(r * 0.34)),
                          opacity=round(215 * fade))
            effect_sprite(surface, 'water_aura', sx, cy, round(r * 2.05), max(24, round(r * 0.46)),
                          opacity=round(235 * fade), tint=color)
            if t < 0.38:
                ff = 1.0 - t / 0.38
                jet_off = 24 + t * 110
                effect_sprite(surface, 'muzzle', sx - jet_off, cy - 3, 112, 50, angle=180,
                              opacity=round(235 * ff), tint=(255, 204, 108))
                effect_sprite(surface, 'muzzle', sx + jet_off, cy - 3, 112, 50, angle=0,
                              opacity=round(235 * ff), tint=(255, 204, 108))
            if t < 0.62:
                bf = 1.0 - t / 0.62
                bsz = round(84 + t * 92)
                effect_sprite(surface, 'blast', sx, cy - 10 - t * 16, bsz, round(bsz * 0.72),
                              opacity=round(245 * bf), tint=color)
                side_off = r * 0.56
                for side in (-1, 1):
                    effect_sprite(surface, 'blast', sx + side * side_off, cy - 6 - t * 10,
                                  round(bsz * 0.58), round(bsz * 0.52), opacity=round(215 * bf))
        elif style == 'aurora_clear':
            # Zero-allocation full-field aurora clear wave (fast vector rings + small cached center flash)
            # so large radii (650px+) never trigger megapixel smoothscale/alpha thrashing.
            px_center = surface.point((sx, cy))
            px_r = max(4, surface.length(r))
            outer_w = max(2, surface.length(max(2, round(7 * fade))))
            inner_w = max(1, surface.length(max(1, round(4 * fade))))
            cyan_col = tuple(max(0, min(255, round(c * (0.35 + 0.65 * fade)))) for c in (55, 205, 255))
            red_col = tuple(max(0, min(255, round(c * (0.35 + 0.65 * fade)))) for c in (255, 65, 75))
            pygame.draw.circle(surface.surface, cyan_col, px_center, px_r, outer_w)
            if px_r > 18:
                pygame.draw.circle(surface.surface, red_col, px_center, round(px_r * 0.86), inner_w)
            if t < 0.45:
                cf = 1.0 - t / 0.45
                core_sz = round(92 + t * 140)
                effect_sprite(surface, 'effects/skills/emp-burst-ring.png', sx, cy,
                              core_sz, core_sz, opacity=round(220 * cf), tint=(55, 205, 255))
                effect_sprite(surface, 'muzzle', sx, cy, round(110 * cf + 24), round(110 * cf + 24),
                              opacity=round(230 * cf), tint=(245, 250, 255))
            if t < 0.72:
                sf = 1.0 - t / 0.72
                for i in range(8):
                    ang = i * (math.tau / 8.0) + t * 0.4
                    ex = sx + math.cos(ang) * r * 0.92
                    ey = cy + math.sin(ang) * r * 0.92
                    spark_col = (55, 205, 255) if i % 2 == 0 else (255, 65, 75)
                    effect_sprite(surface, 'cyan_bolt', ex, ey, 28, 10,
                                  angle=-math.degrees(ang), opacity=round(220 * sf), tint=spark_col)
        else:
            effect_sprite(surface, 'water_aura', sx, cy, r * 2, round(r * 1.25),
                          opacity=round(195 * fade), tint=color)
            if t < 0.45:
                b_fade = 1.0 - t / 0.45
                effect_sprite(surface, 'blast', sx, cy, round(r * 0.9), round(r * 0.9),
                              opacity=round(180 * b_fade), tint=color)

    # 4. Dissolving Building / Structure Particles (quantized color & 4-tier size/alpha -> >98% cache hit!)
    if dt.debris:
        s_buckets = (max(2, surface.length(2)), max(3, surface.length(4)),
                     max(4, surface.length(6)), max(5, surface.length(8)))
        for d in dt.debris:
            x, y, _, _, size, color, born, life = d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]
            sx = x - camera
            if not -24 < sx < width + 24:
                continue
            age = tick - born
            if not 0 <= age < life:
                continue
            t = age / life
            fade = (1.0 - t) ** 1.35
            alpha_bucket = max(1, min(4, round(fade * 4)))
            cur = size * (1.0 - 0.55 * t)
            size_bucket = s_buckets[0 if cur < 3 else (1 if cur < 5 else (2 if cur < 7 else 3))]
            qcolor = (color[0] & 0xE0, color[1] & 0xE0, color[2] & 0xE0)
            chip = _particle_chip(size_bucket, qcolor, alpha_bucket)
            surface.blit_pixels(chip, chip.get_rect(center=surface.point((sx, y))))


def draw_destructible_terrain_overlays(surface, encounter, terrain, camera):
    """Draw damage bars on destructible spans, props, and landmarks."""
    dt = getattr(encounter, 'destructible_terrain', None)
    if dt is None:
        return
    if not dt.damaged_spans and not dt.damaged_props and not dt.damaged_landmarks:
        return
    width = surface.get_size()[0]

    # 1. Damaged Elevated Spans
    for i in dt.damaged_spans:
        span = terrain.spans[i]
        sx = span.x - camera
        if sx > width + 20 or sx + span.width < -20:
            continue
        bar(surface, (sx + 10, span.y - 9, max(28, span.width - 20), 3), dt.span_hp[i] / SPAN_MAX_HP, AMBER)

    # 2. Damaged Map Props (cranes, lifts, tunnels)
    for i in dt.damaged_props:
        _, wx, y, w, h = terrain.props[i]
        sx = wx - camera
        if sx > width + 20 or sx + w < -20:
            continue
        bar(surface, (sx + 8, y - h - 10, max(28, w - 16), 4), dt.prop_hp[i] / PROP_MAX_HP, AMBER)

    # 3. Damaged Map Landmarks
    for key in dt.damaged_landmarks:
        rect = dt.landmark_rect(*key)
        sx = rect.x - camera
        if sx > width + 20 or sx + rect.w < -20:
            continue
        bar(surface, (sx + 16, rect.y - 10, max(36, rect.w - 32), 4), dt.landmark_hp[key] / LANDMARK_MAX_HP, AMBER)
