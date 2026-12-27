"""PNG-based Titan Mech Warrior rendering, crisp PNG effect sprites, and building particle disintegration."""
from functools import lru_cache
import math
import pygame

from ...arcade import flipped
from ...asset_loader import image_asset, scale_surface_cached
from .effect_art import effect_beam, effect_sprite
from .hud import AMBER, MINT, bar
from .mech import LANDMARK_MAX_HP, PROP_MAX_HP, SPAN_MAX_HP, mech_palette

MECH_W, MECH_H = 92, 102
MECH_WALK_W, MECH_WALK_H = 106, 108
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


@lru_cache(maxsize=32)
def _ghost_sprite_cached(image, w_px, h_px, reverse, tint):
    spr = scale_surface_cached(image, (max(1, w_px), max(1, h_px))).copy()
    if reverse:
        spr = flipped(spr)
    spr.fill((*tint, 130), special_flags=pygame.BLEND_RGBA_MULT)
    return spr


@lru_cache(maxsize=128)
def _particle_chip(px_size, color, alpha_bucket):
    s = max(2, int(px_size))
    surf = pygame.Surface((s, s), pygame.SRCALPHA)
    alpha = max(0, min(255, int(alpha_bucket * 25)))
    pygame.draw.rect(surf, (*color, alpha), (0, 0, s, s), border_radius=max(1, s // 3))
    return surf


def draw_titan_mech(surface, mech, camera, tick, *, aim=(1, 0), moving=False, grounded=True, world_label=None):
    """Draw a dropping, standby, or piloted Titan Mech Warrior using crisp PNG sprites."""
    if mech.state in ('dormant', 'spent'):
        return
    sx = mech.x - camera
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
    sy = mech.y
    f = mech.facing
    piloted = mech.is_piloted
    reverse = f < 0
    bob = 0.0
    tilt = 0
    recoil_x = 0.0

    if piloted:
        if mech.ram_ticks > 0:
            tilt = -5 if f > 0 else 5
            bob = -3.0
        elif mech.stomping:
            tilt = 0
            bob = -4.0
        elif moving and grounded:
            # Walk animation frames already bake natural stride bob & torso sway!
            bob = 0.0
            tilt = 0
        elif not grounded:
            bob = -3.0
            tilt = -3 if f > 0 else 3
        else:
            bob = math.sin(tick * 0.1) * 1.2
        if 0 <= tick - mech.last_shot_tick <= 3:
            recoil_x = -f * (4.0 - (tick - mech.last_shot_tick))
    else:
        bob = math.sin(tick * 0.08) * 1.2

    draw_x = sx + recoil_x
    draw_y = sy + bob

    # Standby soft entry aura on ground (proper alpha PNG, no solid circle!)
    if not piloted:
        pulse = 0.8 + 0.2 * math.sin(tick * 0.15)
        effect_sprite(surface, 'water_aura', sx, sy - 4, round(84 * pulse), 26, opacity=125, tint=glow)

    # Select walk-cycle frame when moving, dynamic stride frame when jumping/ramming, gunless body when piloted idle
    if not piloted:
        mech_art = image_asset('modes/run_gun/titan_mech.png')
        w_px, h_px = surface.length(MECH_W), surface.length(MECH_H)
        foot_offset = 0
    elif moving and grounded and mech.ram_ticks <= 0:
        frame_idx = (tick // 8) % 4
        mech_art = image_asset(f'modes/run_gun/titan_mech_walk_{frame_idx}.png') or image_asset('modes/run_gun/titan_mech_body.png')
        w_px, h_px = surface.length(MECH_WALK_W), surface.length(MECH_WALK_H)
        foot_offset = 2
    elif not grounded or mech.ram_ticks > 0:
        mech_art = image_asset('modes/run_gun/titan_mech_walk_2.png') or image_asset('modes/run_gun/titan_mech_body.png')
        w_px, h_px = surface.length(MECH_WALK_W), surface.length(MECH_WALK_H)
        foot_offset = 2
    else:
        mech_art = image_asset('modes/run_gun/titan_mech_body.png') or image_asset('modes/run_gun/titan_mech.png')
        w_px, h_px = surface.length(MECH_W), surface.length(MECH_H)
        foot_offset = 0

    # Siege Ram Afterimage Trails
    if piloted and mech.ram_ticks > 0 and mech_art is not None:
        ghost = _ghost_sprite_cached(mech_art, w_px, h_px, reverse, glow)
        for i in (3, 2, 1):
            gx = draw_x - f * i * 18
            ghost.set_alpha(max(32, 138 - i * 34))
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
        spr = _mech_sprite_cached(mech_art, w_px, h_px, reverse, tilt, not piloted)
        surface.blit_pixels(spr, spr.get_rect(midbottom=surface.point((draw_x, draw_y + foot_offset))))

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
        pivot_y = draw_y - 55.5 - ay * shot_recoil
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

    # Status Gauges below feet (3 golden armor plates + 60s cyan energy bar)
    bar_y = sy + 6
    if piloted:
        pip_w, gap = 18, 4
        total_w = mech.max_armor * pip_w + (mech.max_armor - 1) * gap
        start_x = sx - total_w / 2
        for i in range(mech.max_armor):
            col = (255, 218, 108) if i < mech.armor else (52, 68, 82)
            r_pip = pygame.Rect(surface.rect((start_x + i * (pip_w + gap), bar_y - 2, pip_w, 5)))
            pygame.draw.rect(surface.surface, col, r_pip, border_radius=2)
        bar(surface, (sx - 36, bar_y + 6, 72, 5), mech.energy_fraction(tick), glow)
    else:
        frac = mech.boarding_fraction(tick)
        if frac > 0:
            bar(surface, (sx - 36, sy - 108, 72, 7), frac, MINT)
        if world_label is not None:
            label = f'登机中 {int(frac * 100)}%' if frac > 0 else '站立1秒 自动驾驶泰坦机甲'
            world_label(surface, sx, sy - 122, label, glow, 168, urgent=True)


def draw_mech_projectiles_and_fx(surface, encounter, camera, tick):
    """Draw PNG-sprite missiles, Railcannon beams, shockwaves, and dissolving building particles."""
    dt = getattr(encounter, 'destructible_terrain', None)
    width = surface.get_size()[0]

    # 1. Homing Micro-Missiles (PNG bolt + dust/muzzle trail)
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
                          opacity=round(135 * frac), tint=color)
        effect_sprite(surface, 'cyan_bolt', sx, my, 20, 14, opacity=245, tint=color)

    if dt is None:
        return

    # 2. Siege Railcannon Beams (clean layered PNG beam + muzzle blast)
    for x0, y0, x1, y1, color, born, dur in dt.rail_beams:
        age = tick - born
        if not 0 <= age < dur:
            continue
        t = age / dur
        fade = (1.0 - t) ** 1.35
        p0 = (x0 - camera, y0)
        p1 = (x1 - camera, y1)
        effect_beam(surface, 'beam', p0, p1, max(4, round(34 * fade)), tint=color)
        effect_beam(surface, 'beam', p0, p1, max(2, round(12 * fade)), tint=(255, 252, 240))
        effect_sprite(surface, 'blast', p0[0], p0[1], round(42 + t * 38), round(42 + t * 38),
                      opacity=round(220 * fade), tint=color)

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

    # 4. Dissolving Building / Structure Particles (color-sampled from destroyed PNGs, drifting & fading out!)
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
        alpha_bucket = max(1, min(10, round(fade * 10)))
        cur_px = max(2, round(surface.length(size * (1.0 - 0.55 * t))))
        chip = _particle_chip(cur_px, color, alpha_bucket)
        surface.blit_pixels(chip, chip.get_rect(center=surface.point((sx, y))))


def draw_destructible_terrain_overlays(surface, encounter, terrain, camera):
    """Draw damage bars on destructible spans, props, and landmarks."""
    dt = getattr(encounter, 'destructible_terrain', None)
    if dt is None:
        return
    width = surface.get_size()[0]

    # 1. Damaged Elevated Spans
    for i, span in enumerate(terrain.spans):
        sx = span.x - camera
        if sx > width + 20 or sx + span.width < -20:
            continue
        if i in dt.span_hp and i not in dt.broken_spans and dt.span_hp[i] < SPAN_MAX_HP:
            frac = dt.span_hp[i] / SPAN_MAX_HP
            bar(surface, (sx + 10, span.y - 9, max(28, span.width - 20), 3), frac, AMBER)

    # 2. Damaged Map Props (cranes, lifts, tunnels)
    for i, hp in dt.prop_hp.items():
        if i in dt.broken_props or hp >= PROP_MAX_HP:
            continue
        _, wx, y, w, h = terrain.props[i]
        sx = wx - camera
        if sx > width + 20 or sx + w < -20:
            continue
        bar(surface, (sx + 8, y - h - 10, max(28, w - 16), 4), hp / PROP_MAX_HP, AMBER)

    # 3. Damaged Map Landmarks
    for key, hp in dt.landmark_hp.items():
        if key in dt.broken_landmarks or hp >= LANDMARK_MAX_HP:
            continue
        rect = dt.landmark_rect(*key)
        sx = rect.x - camera
        if sx > width + 20 or sx + rect.w < -20:
            continue
        bar(surface, (sx + 16, rect.y - 10, max(36, rect.w - 32), 4), hp / LANDMARK_MAX_HP, AMBER)
