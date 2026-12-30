"""PNG-based Titan Mech Warrior rendering, crisp PNG effect sprites, and building particle disintegration."""
from functools import lru_cache
import math
import pygame

from ... import bitmap_ui
from ...arcade import flipped
from ...asset_loader import image_asset, scale_surface_cached
from .effect_art import _alpha_sprite, effect_beam, effect_sprite, tinted_sprite
from .hud import AMBER, MINT, bar
from .mech import LANDMARK_MAX_HP, PROP_MAX_HP, SPAN_MAX_HP, mech_palette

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


def clear_caches():
    _mech_sprite_cached.cache_clear()
    _mech_crouch_cached.cache_clear()
    _mech_gun_cached.cache_clear()
    _ghost_sprite_cached.cache_clear()
    _particle_chip.cache_clear()


def draw_titan_mech(surface, mech, camera, tick, *, aim=(1, 0), moving=False, grounded=True, crouching=False,
                    world_label=None, pos=None):
    """Draw a dropping, standby, or piloted Titan Mech Warrior using crisp PNG sprites."""
    if mech.state in ('dormant', 'spent'):
        return
    world_x, world_y = pos if pos is not None else (mech.x, mech.y)
    sx = world_x - camera
    if not -180 < sx < surface.get_size()[0] + 180:
        return

    _, accent, glow = mech_palette(mech.pilot_character)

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
        flame_len = 32 + 8 * math.sin(tick * 0.7)
        effect_beam(surface, 'beam', (jet_x, jet_y), (jet_x - f * 8, jet_y + flame_len), 13, tint=glow)
        effect_sprite(surface, 'muzzle', jet_x - f * 4, jet_y + flame_len * 0.45, 24, 24, opacity=200, tint=accent)

    # Main High-Detail Titan Mech PNG Sprite (completely clean, no rings or blobs!)
    if mech_art is not None:
        if is_crouching:
            spr = _mech_crouch_cached(mech_art, w_px, h_px, reverse)
        else:
            spr = _mech_sprite_cached(mech_art, w_px, h_px, reverse, tilt, not piloted)
        surface.blit_pixels(spr, spr.get_rect(midbottom=surface.point((sprite_x, draw_y + foot_offset))))

    # Directional Gimbaled Twin Rotary Autocannon + Muzzle Flash (tracks up/down/diagonal aim!)
    ax, ay = aim if piloted else (f, 0.0)
    alen = math.hypot(ax, ay) or 1.0
    ax, ay = ax / alen, ay / alen
    if piloted:
        gun_art = image_asset('modes/run_gun/titan_mech_gun.png')
        pitch_deg = max(-82.0, min(78.0, math.degrees(math.atan2(ay, abs(ax)))))
        deg_bucket = 3 * round(pitch_deg / 3)
        shot_recoil = max(0.0, 4.0 - (tick - mech.last_shot_tick) * 1.2)
        pivot_x = draw_x + f * 12.0 - ax * shot_recoil
        pivot_y = draw_y - (36.5 if is_crouching else 55.5) - ay * shot_recoil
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

    # Seismic Stomp Downward Energy Plume
    if piloted and mech.stomping:
        effect_beam(surface, 'beam', (draw_x, draw_y - 94), (draw_x, draw_y + 12), 18, tint=accent)
        effect_sprite(surface, 'blast', draw_x, draw_y - 6, 56, 36, opacity=190, tint=accent)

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
            effect_sprite(surface, 'dust', px - camera, py, round(6 + frac * 10), round(6 + frac * 10),
                          opacity=round(145 * frac), tint=(72, 232, 255))
        tail_x = sx - math.cos(angle) * 14
        tail_y = my - math.sin(angle) * 14
        effect_sprite(surface, 'muzzle', tail_x, tail_y, 18, 18, opacity=210, tint=(86, 244, 255))
        deg = (-90.0 - math.degrees(angle)) % 360.0
        effect_sprite(surface, 'effects/skills/torpedo.png', sx, my, 22, 34, angle=deg, opacity=255)

    if dt is None:
        return

    # 2. Siege Railcannon Beams (thick 3-layer plasma ion cannon + shock rings + muzzle/impact flares)
    for x0, y0, x1, y1, color, born, dur in dt.rail_beams:
        age = tick - born
        if not 0 <= age < dur:
            continue
        t = age / dur
        punch = 1.0 if t < 0.28 else (1.0 - (t - 0.28) / 0.72) ** 1.2
        fade = (1.0 - t) ** 1.15
        pulse = 0.93 + 0.14 * math.sin(tick * 1.45)
        p0 = (x0 - camera, y0)
        p1 = (x1 - camera, y1)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        beam_len = math.hypot(dx, dy) or 1.0
        angle = -math.degrees(math.atan2(dy, dx))
        mid_tint = tuple(min(255, c + 48) for c in color)
        # Wide outer ion aura, thick main plasma column, and blazing white-hot core
        effect_beam(surface, 'beam', p0, p1, max(10, round(86 * punch * pulse)),
                    tint=color, opacity=round(150 * fade))
        effect_beam(surface, 'beam', p0, p1, max(6, round(52 * punch * pulse)),
                    tint=mid_tint, opacity=round(240 * fade))
        effect_beam(surface, 'beam', p0, p1, max(3, round(24 * punch)),
                    tint=(255, 252, 244), opacity=round(255 * fade))
        # Shock collars & crackling energy nodes surging along the beam
        for i in range(4):
            u = min(0.95, 0.08 + i * 0.22 + t * 0.18)
            rx = p0[0] + dx * u
            ry = p0[1] + dy * u
            ring_r = round((34 + i * 7 + t * 24) * punch)
            if ring_r >= 8:
                effect_sprite(surface, 'energy_shield', rx, ry, max(10, round(ring_r * 0.42)), ring_r,
                              angle=angle, opacity=round(175 * fade), tint=color)
            if i % 2 == 0 and t < 0.65:
                nx, ny = -dy / beam_len, dx / beam_len
                side = 1 if (tick + i) % 2 == 0 else -1
                effect_sprite(surface, 'cyan_bolt', rx + nx * side * 14 * punch, ry + ny * side * 14 * punch,
                              round(28 * punch), round(12 * punch), angle=angle,
                              opacity=round(205 * fade), tint=mid_tint)
        # Dramatic muzzle discharge: expanding ring + core blast + directional flash
        effect_sprite(surface, 'water_aura', p0[0], p0[1], round(66 + t * 62), round(66 + t * 62),
                      opacity=round(185 * fade), tint=color)
        effect_sprite(surface, 'blast', p0[0], p0[1], round(64 + t * 44), round(64 + t * 44),
                      opacity=round(245 * fade), tint=mid_tint)
        effect_sprite(surface, 'muzzle', p0[0] + dx / beam_len * 22, p0[1] + dy / beam_len * 22,
                      round(74 * punch), round(48 * punch), angle=angle,
                      opacity=round(235 * fade), tint=(255, 250, 232))
        if -80 < p1[0] < width + 80:
            effect_sprite(surface, 'blast', p1[0], p1[1], round(54 + t * 38), round(54 + t * 38),
                          opacity=round(215 * fade), tint=color)

    # 3. Expanding Shockwaves (clean PNG aura + blast sprites)
    for cx, cy, max_r, color, born, dur in dt.shockwaves:
        age = tick - born
        if not 0 <= age < dur:
            continue
        sx = cx - camera
        if not -max_r < sx < width + max_r:
            continue
        t = age / dur
        ease = 1.0 - (1.0 - t) ** 2
        fade = (1.0 - t) ** 1.3
        r = max(16, round(max_r * ease))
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
