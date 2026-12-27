"""第七、八关 Boss 的专属攻击与阶段。"""
import math
from functools import lru_cache, partial
import random
import pygame
from ..render import Draw, RenderSurface, blit_effect, blit_effects, effect_layer

from .. import animation, config
from ..asset_loader import image_asset, scale_surface_cached
from ..entities import Boss, BossProjectile, Enemy
from ..skill_art import _rotate_cached, draw_sprite, skill_image, skill_sprite
from ..sounds import play_sound
from ..sprites import _circle, _rect, blit_lit_sprite
from ..visuals import blit_label, draw_electric_arc


class ReturningAxe(BossProjectile):
    OUTBOUND_MS = 1320
    RETURN_MS = 1270
    blast_knockback_distance = 90

    def __init__(self, boss, side, target_x, red):
        x = boss.x + side * 42
        y = boss.y + boss.h * 0.65
        super().__init__(x, y, 0, 0, damage=3 if red else 1, explode_radius=125)
        self.boss = boss
        self.origin = (x, y)
        self.side = side
        self.red = red
        self.target_x = target_x
        self.impact_x = None
        self.last_update = self.spawn_time
        self.r = 52
        self.impact_pending = False
        self.blast_reason = '被牛魔王的飞斧爆炸击败！'
        self.max_lifetime = self.OUTBOUND_MS + self.RETURN_MS + 80

    @property
    def landing_y(self):
        return config.SCREEN_HEIGHT - 28

    def update(self, target_x=None, target_y=None):
        now = config.game_ticks()
        age = now - self.spawn_time
        if age >= self.max_lifetime:
            self.alive = False
            return
        self.prev_x, self.prev_y = self.x, self.y
        dt = max(0, min(80, now - self.last_update))
        self.last_update = now
        if age < self.OUTBOUND_MS:
            if target_x is not None and 'campaign_tier' not in self.boss.bdef:
                delta = max(-dt * 0.30, min(dt * 0.30, target_x - self.target_x))
                self.target_x += delta
            progress = age / self.OUTBOUND_MS
            ox, oy = self.origin
            self.x = ox + (self.target_x - ox) * progress + self.side * 105 * math.sin(math.pi * progress)
            self.y = oy + (self.landing_y - oy) * progress
            return
        if self.impact_x is None:
            self.impact_x = self.x
            self.impact_pending = True
        progress = max(0.0, 1 - (age - self.OUTBOUND_MS) / self.RETURN_MS)
        boss_x = self.boss.x + self.side * 42
        boss_y = self.boss.y + self.boss.h * 0.65
        self.x = boss_x + (self.impact_x - boss_x) * progress + self.side * 105 * math.sin(math.pi * progress)
        self.y = boss_y + (self.landing_y - boss_y) * progress

    def rect(self):
        return self.block_rect()

    def impact_knockback(self, rect):
        return self.x - self.prev_x, self.y - self.prev_y, 82

    @staticmethod
    @lru_cache(maxsize=96)
    def _spin_frame(axe, size, angle):
        return pygame.transform.rotate(scale_surface_cached(axe, size), angle)

    @staticmethod
    @lru_cache(maxsize=64)
    def _glow_arc(color, size_px, angle):
        glow = pygame.Surface((size_px, size_px), pygame.SRCALPHA)
        view = RenderSurface(glow, (120, 120), (size_px, size_px), (0, 0)) if size_px != 120 else glow
        phase = math.radians(-angle)
        for radius, alpha, width in ((51, 55, 9), (49, 205, 3), (42, 85, 2)):
            Draw.arc(view, (*color, alpha), (60 - radius, 60 - radius, 2 * radius, 2 * radius),
                     phase, phase + 1.8, width)
        return glow

    def draw(self, surf):
        axe = image_asset('bosses/niu/effects/boss_niu_slam_axe.png')
        if axe is None:
            super().draw(surf)
            return
        age = config.game_ticks() - self.spawn_time
        angle = (self.side * (age * 2 // 11) * 15) % 360
        color = (255, 143, 63) if self.red else (107, 203, 255)
        scaled = isinstance(surf, RenderSurface)
        glow_px = surf.length(120) if scaled else 120
        glow_surf = self._glow_arc(color, glow_px, angle)
        center = surf.point((self.x, self.y)) if scaled else (round(self.x), round(self.y))
        blit = surf.blit_pixels if scaled else surf.blit
        blit(glow_surf, glow_surf.get_rect(center=center).topleft)
        width = surf.length(56) if scaled else 56
        height = max(1, round(width * axe.get_height() / axe.get_width()))
        frame = self._spin_frame(axe, (width, height), angle)
        blit(frame, frame.get_rect(center=center).topleft)


class NiuShieldShard(BossProjectile):
    LAUNCH_DELAY_MS = 1500
    LAUNCH_INTERVAL_MS = 300

    def __init__(self, x, y, index, width):
        super().__init__(x, y, 0, 0)
        self.index = index
        self.width = width
        self.r = max(8, round(width / 18))
        self.max_lifetime = 1000
        self.origin = (x, y)
        self.launched = False

    @property
    def unblockable(self):
        return not self.launched

    @property
    def launch_at(self):
        return self.spawn_time + self.LAUNCH_DELAY_MS + self.index * self.LAUNCH_INTERVAL_MS

    def follow_shield(self, boss):
        if not self.launched:
            self.x = self.prev_x = boss.x + (self.index - 2) * self.width * .23
            self.y = self.prev_y = boss.y + boss.h + self.width / 3 * .28
            self.origin = (self.x, self.y)

    def update(self, target_x=None, target_y=None):
        age = config.game_ticks() - self.launch_at
        if age < 0:
            return
        if not self.launched:
            if target_x is None or target_y is None:
                return
            self.angle = math.degrees(math.atan2(target_x - self.x, target_y - self.y))
            self.launched = True
        self.prev_x, self.prev_y = self.x, self.y
        distance = min(age, self.max_lifetime) * 1.4
        angle = math.radians(self.angle)
        self.x = self.origin[0] + math.sin(angle) * distance
        self.y = self.origin[1] + math.cos(angle) * distance
        self.alive = age < self.max_lifetime

    def hits_rect(self, rect):
        return self.launched and bool(rect.inflate(2 * self.r, 2 * self.r).clipline(
            (round(self.prev_x), round(self.prev_y)), (round(self.x), round(self.y))))

    def draw(self, surf):
        shield = _niu_shield_image(surf, self.width, max(1, round(self.width / 3)))
        if shield is None:
            super().draw(surf)
            return
        piece = _niu_shield_fragments(shield)[self.index]
        age = max(0, config.game_ticks() - self.launch_at)
        angle = (age // 30 * 15 * (self.index % 2 * 2 - 1)) % 360
        fragment = _niu_rotated_shield_fragment(piece, angle)
        scaled = isinstance(surf, RenderSurface)
        center = surf.point((self.x, self.y)) if scaled else (round(self.x), round(self.y))
        blit = surf.blit_pixels if scaled else surf.blit
        blit(fragment, fragment.get_rect(center=center).topleft)


class CrescentWave(BossProjectile):
    HALF_WIDTH = 42
    knockback_distance = 64

    def __init__(self, x, y, half_width=HALF_WIDTH, angle=0):
        super().__init__(x, y, angle, 18, damage=1)
        self.r = max(1, round(half_width * .65))
        self.unblockable = True

    def draw(self, surf):
        scale = surf.scale if isinstance(surf, RenderSurface) else 1
        sprite = image_asset('bosses/zongzong.png')
        if sprite is None:
            super().draw(surf)
            return
        image = _small_zongzi_art(sprite, self.r, scale)
        rot_angle = round(((config.game_ticks() - self.spawn_time) * 1.4 % 360) / 10) * 10 % 360
        image = _rotate_cached(image, rot_angle) if rot_angle else image
        center = surf.point((self.x, self.y)) if isinstance(surf, RenderSurface) else (round(self.x), round(self.y))
        position = image.get_rect(center=center).topleft
        if isinstance(surf, RenderSurface):
            surf.blit_pixels(image, position)
        else:
            surf.blit(image, position)


@lru_cache(maxsize=16)
def _small_zongzi_art(sprite, radius, scale):
    sprite = sprite.subsurface(sprite.get_bounding_rect())
    factor = max(1, round(2 * radius * scale)) / max(sprite.get_size())
    size = tuple(max(1, round(length * factor)) for length in sprite.get_size())
    return pygame.transform.smoothscale(sprite, size)


class ZongBomb(BossProjectile):
    blast_knockback_distance = 72

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.proximity_detonated = False

    def update(self, target_x=None, target_y=None):
        super().update(target_x, target_y)
        if config.game_ticks() - self.spawn_time >= self.max_lifetime:
            return
        if (target_x is not None and target_y is not None
                and math.hypot(target_x - self.x, target_y - self.y) <= self.explode_radius):
            self.proximity_detonated = True
            self.alive = False

    def rect(self):
        return pygame.Rect(0, 0, 0, 0)

    def draw(self, surf):
        center = (int(self.x), int(self.y))
        scale = surf.scale if isinstance(surf, RenderSurface) else 1
        color = getattr(self, 'color', 'black')
        size = max(1, round((self.r * 2 + 28) * scale))
        image = image_asset(f'bosses/zongzong/effects/zong_bomb_{color}.png', (size, size))
        if image is None:
            image = _zong_bomb_art(color, self.r, scale)
        pixel_center = surf.point(center) if isinstance(surf, RenderSurface) else center
        position = image.get_rect(center=(pixel_center[0], pixel_center[1] - round(6 * scale))).topleft
        if isinstance(surf, RenderSurface):
            surf.blit_pixels(image, position)
        else:
            surf.blit(image, position)


@lru_cache(maxsize=24)
def _zong_bomb_art(color, radius, scale):
    palettes = {'black': ((25, 34, 48), (84, 106, 132)),
                'yellow': ((121, 72, 22), (250, 190, 61)),
                'red': ((111, 29, 35), (235, 81, 73))}
    dark, light = palettes.get(color, palettes['black'])
    size = max(1, round((radius * 2 + 28) * scale))
    art = pygame.Surface((size, size), pygame.SRCALPHA)
    cx, cy = size // 2, round(size * .57)
    r = max(1, round(radius * scale))
    pygame.draw.circle(art, (12, 18, 27, 255), (cx, cy), r + max(1, round(2 * scale)))
    for i in range(r, 0, -1):
        t = (1 - i / r) * .65
        shade = tuple(round(dark[j] * (1 - t) + light[j] * t) for j in range(3))
        pygame.draw.circle(art, shade, (cx - (r - i) // 3, cy - (r - i) // 3), i)
    pygame.draw.arc(art, (*light, 255), (cx-r+3, cy-r+3, 2*r-6, 2*r-6), .28, 2.5, max(1, round(2*scale)))
    pygame.draw.ellipse(art, (245, 250, 255, 145), (cx-r//2, cy-r//2, max(2, r//3), max(2, r//6)))
    cap = pygame.Rect(cx-r//3, cy-r-max(1, round(3*scale)), 2*r//3, max(3, round(7*scale)))
    pygame.draw.rect(art, (34, 42, 48), cap, border_radius=max(1, round(2*scale)))
    pygame.draw.line(art, (231, 205, 151), (cx, cy-r-2*scale),
                     (cx+6*scale, cy-r-11*scale), max(1, round(3*scale)))
    spark = (round(cx+7*scale), round(cy-r-12*scale))
    pygame.draw.circle(art, (255, 130, 42), spark, max(1, round(4*scale)))
    pygame.draw.circle(art, (255, 244, 171), spark, max(1, round(2*scale)))
    return art


class ZongFireball(BossProjectile):
    def draw(self, surf):
        rad = math.radians(self.angle)
        dx, dy = math.sin(rad), math.cos(rad)
        center = (self.x - dx * self.r * .65, self.y - dy * self.r * .65)
        if skill_sprite(surf, 'zong-fireball', center, (self.r * 2.2, self.r * 3.25), angle=round(self.angle)):
            return
        super().draw(surf)
        tail = (int(self.x - dx * 26), int(self.y - dy * 26))
        Draw.line(surf, (255, 85, 30), tail, (int(self.x), int(self.y)), 10)
        Draw.line(surf, (255, 230, 105), tail, (int(self.x), int(self.y)), 3)
        _circle(surf, (255, 235, 145), (int(self.x), int(self.y)), 7)


class ZongReflectBullet(BossProjectile):
    def __init__(self, x, y):
        super().__init__(x, y, 0, 6.0, damage=2)
        self.r = 11

    def update(self, target_x=None, target_y=None):
        super().update()
        if self.alive and target_x is not None:
            self.x += max(-2, min(2, (target_x - self.x) * 0.01))

    def draw(self, surf):
        if skill_sprite(surf, 'zong-reflect-shot', (self.x, self.y - 7), (28, 40)):
            return
        center = (int(self.x), int(self.y))
        _circle(surf, (75, 190, 255), center, 16)
        _circle(surf, (160, 240, 255), center, 11)
        _circle(surf, (250, 255, 255), center, 6)
        Draw.line(surf, (120, 225, 255), (center[0], center[1] - 17), center, 3)


class ZongIcicle(BossProjectile):
    """Telegraphed falling icicle summoned during ZongBoss shield fusion."""
    FALL_MS = 180
    HOLD_MS = 360

    def __init__(self, x, y, width, height, warning, *, start_y=None):
        super().__init__(x, y, 0, 0, damage=2)
        self.width, self.height = width, height
        self.warning_ms = warning
        self.start_y = 0 if start_y is None else start_y
        self.max_lifetime = warning + self.FALL_MS + self.HOLD_MS
        self.persistent = self.unblockable = True
        self._hit_players = set()

    def update(self, target_x=None, target_y=None):
        self.alive = config.game_ticks() - self.spawn_time < self.max_lifetime

    def fall_progress(self, age):
        return min(1.0, max(0.0, (age - self.warning_ms) / self.FALL_MS))

    def tip_y(self, age):
        return self.start_y + (self.y - self.start_y) * self.fall_progress(age)

    def impact_knockback(self, rect):
        return 0, 1, 72

    def hits_rect(self, rect):
        age = config.game_ticks() - self.spawn_time
        if not self.alive or not self.warning_ms <= age < self.max_lifetime:
            return False
        tip = self.tip_y(age)
        top = tip - self.height
        if rect.bottom <= top or rect.top >= tip:
            return False
        overlap_ratio = min(1.0, max(0.0, (tip - rect.top) / max(1, self.height)))
        widest = self.width / 2 * max(0.28, overlap_ratio)
        return rect.right > self.x - widest and rect.left < self.x + widest

    def draw(self, surf):
        age = config.game_ticks() - self.spawn_time
        if not self.alive or not self.warning_ms - 560 <= age < self.max_lifetime:
            return
        x, y = self.x, self.y
        w = self.width / 2
        if age < self.warning_ms:
            urgency = min(1.0, max(0.0, (age - (self.warning_ms - 560)) / 560))
            pulse = 0.6 + 0.4 * math.sin(age * 0.032)
            # Layered vertical frost warning beam + drifting ice streaks
            bw = max(16, round(self.width * 1.7))
            bh = max(16, round(y - self.start_y + 28))
            beam = effect_layer(surf, (bw, bh))
            bx = bw // 2
            outer_w = max(6, round(self.width * (0.95 - 0.25 * urgency)))
            inner_w = max(3, round(self.width * 0.36))
            Draw.rect(beam, (70, 185, 255, round((36 + 38 * urgency) * pulse)),
                      (bx - outer_w // 2, 0, outer_w, bh - 12))
            Draw.rect(beam, (165, 238, 255, round((65 + 55 * urgency) * pulse)),
                      (bx - inner_w // 2, 0, inner_w, bh - 12))
            Draw.line(beam, (235, 252, 255, round((150 + 95 * urgency) * pulse)),
                      (bx, 0), (bx, bh - 14), 2)
            # Top frost fissure + forming icicle teeth
            crack = [(bx + w * a, 8 + b) for a, b in ((-1.0, -3), (-.5, 4), (0, -2), (.5, 5), (1.0, -3))]
            Draw.lines(beam, (110, 225, 255, round(210 * pulse)), False, crack, 4)
            Draw.lines(beam, (240, 253, 255, round(235 * pulse)), False, crack, 2)
            for idx in range(4):
                sy = int((age * 0.32 + idx * bh * 0.25) % max(1, bh - 24))
                sx = bx + round(math.sin(idx * 2.1 + age * 0.01) * w * 0.45)
                Draw.line(beam, (215, 248, 255, round(165 * pulse)), (sx, sy), (sx, sy + 14), 2)
            blit_effect(surf, beam, (round(x - bx), round(self.start_y)))
            # Ground rotating frost rune target ring
            rw, rh = max(24, round(self.width * 1.9)), max(16, round(self.width * 1.05))
            ring = effect_layer(surf, (rw, rh))
            rcx, rcy = rw // 2, rh // 2
            Draw.ellipse(ring, (85, 200, 255, round((55 + 45 * urgency) * pulse)), (3, 3, rw - 6, rh - 6))
            Draw.ellipse(ring, (150, 236, 255, round((150 + 85 * urgency) * pulse)), (3, 3, rw - 6, rh - 6), 2)
            shrink = round((1.0 - urgency) * 10)
            Draw.ellipse(ring, (235, 253, 255, round(190 * pulse)),
                         (max(4, rw // 4 - shrink), max(3, rh // 4 - shrink // 2),
                          max(8, rw // 2 + shrink * 2), max(6, rh // 2 + shrink)), 2)
            rot = age * 0.006
            for k in range(6):
                a = rot + k * math.tau / 6
                p1 = (rcx + math.cos(a) * (rw * 0.22), rcy + math.sin(a) * (rh * 0.22))
                p2 = (rcx + math.cos(a) * (rw * 0.47), rcy + math.sin(a) * (rh * 0.47))
                Draw.line(ring, (220, 250, 255, round(210 * pulse)), p1, p2, 2)
            blit_effect(surf, ring, (round(x - rcx), round(y - rcy)))
            return

        progress = self.fall_progress(age)
        tip = self.tip_y(age)
        cy = tip - self.height / 2
        impact_age = max(0, age - self.warning_ms - self.FALL_MS)
        fade = 1.0 if progress < 1.0 else max(0.0, 1.0 - max(0, impact_age - (self.HOLD_MS - 150)) / 150)

        # Falling cold-air comet trail + speed streaks (tapered teardrop wake, no hard flat edge)
        if progress < 1.0 or impact_age < 140:
            trail_fade = 1.0 if progress < 1.0 else max(0.0, 1.0 - impact_age / 140)
            tail_len = max(56, round(self.height * 1.55))
            tw = max(32, round(self.width * 2.2))
            th = max(32, round(self.height + tail_len))
            trail = effect_layer(surf, (tw, th))
            tcx = tw // 2
            mid_y = th - round(self.height * 0.52)
            tip_local = th - round(self.height * 0.06)
            for scale_w, start_frac, alpha in ((1.0, 0.0, 42), (0.68, 0.16, 68), (0.36, 0.34, 115)):
                top_y = round(tail_len * start_frac)
                hw = w * scale_w
                Draw.polygon(trail, (110 if scale_w > 0.5 else 210, 225 if scale_w > 0.5 else 248, 255,
                                     round(alpha * trail_fade)),
                             ((tcx, top_y), (tcx - hw, mid_y), (tcx, tip_local), (tcx + hw, mid_y)))
            for offset, length, width_px in ((-0.62, 0.65, 1), (-0.28, 0.88, 2), (0.0, 0.96, 2), (0.28, 0.84, 2), (0.62, 0.62, 1)):
                sx = tcx + w * offset
                y0 = round(th * (1.0 - length))
                y1 = mid_y + round((1.0 - abs(offset)) * self.height * 0.32)
                Draw.line(trail, (225, 252, 255, round(190 * trail_fade)), (sx, y0), (sx, y1), width_px)
            for p_idx in range(7):
                py = round(tail_len * (0.08 + p_idx * 0.14))
                px = tcx + round(math.sin(p_idx * 2.3 + age * 0.03) * w * 0.78)
                r = 3 + (p_idx % 3)
                Draw.polygon(trail, (235, 253, 255, round(215 * trail_fade)),
                             ((px, py - r * 1.4), (px + r * 0.8, py), (px, py + r * 1.4), (px - r * 0.8, py)))
            blit_effect(surf, trail, (round(x - tcx), round(tip - th)))

        # Soft multi-layered feathered frost glow (no hard oval boundary)
        if fade > 0.02:
            aw, ah = max(32, round(self.width * 2.1)), max(36, round(self.height * 1.35))
            aura = effect_layer(surf, (aw, ah))
            acx, acy = aw // 2, ah // 2
            for frac, col in ((0.96, (70, 190, 255, 18)), (0.76, (95, 212, 255, 28)),
                              (0.56, (150, 234, 255, 42)), (0.36, (220, 250, 255, 62))):
                ew, eh = max(4, round(aw * frac)), max(4, round(ah * frac))
                Draw.ellipse(aura, (*col[:3], round(col[3] * fade)),
                             (acx - ew // 2, acy - eh // 2, ew, eh))
            blit_effect(surf, aura, (round(x - acx), round(cy - acy)))

            if not skill_sprite(surf, 'trench-ice-bolt', (x, cy), (self.width, self.height),
                                opacity=round(255 * fade)):
                top_y = tip - self.height
                Draw.polygon(surf, (130, 222, 255), ((x - w, top_y), (x + w, top_y), (x, tip)))
                Draw.polygon(surf, (70, 162, 230), ((x, top_y), (x + w, top_y), (x, tip)))
                Draw.line(surf, (235, 252, 255), (x - w * 0.55, top_y), (x, tip), 2)

        # Impact frost-nova: radial ice spikes, glowing core flash, double shockwave & flying shards
        if progress >= 1.0:
            t = min(1.0, impact_age / self.HOLD_MS)
            ring_fade = max(0.0, 1.0 - t)
            burst_w = max(72, round(self.width * (2.6 + t * 1.8)))
            burst_h = max(56, round(self.width * (1.7 + t * 1.1)))
            burst = effect_layer(surf, (burst_w, burst_h))
            bcx, bcy = burst_w // 2, round(burst_h * 0.62)
            # Soft frost mist glow at impact center
            for frac, a_val in ((0.85, 32), (0.55, 58), (0.30, 110)):
                mw = max(6, round(self.width * (1.6 + t * 1.2) * frac))
                mh = max(4, round(self.width * (0.75 + t * 0.55) * frac))
                Draw.ellipse(burst, (150, 235, 255, round(a_val * ring_fade)),
                             (bcx - mw // 2, bcy - mh // 2, mw, mh))
            # Expanding double frost shockwave rings
            ow = round(self.width * (1.25 + t * 1.9))
            oh = round(self.width * (0.56 + t * 0.85))
            Draw.ellipse(burst, (110, 222, 255, round(185 * ring_fade)),
                         (bcx - ow // 2, bcy - oh // 2, max(4, ow), max(4, oh)), 3)
            iw = round(self.width * (0.72 + t * 1.25))
            ih = round(self.width * (0.32 + t * 0.56))
            Draw.ellipse(burst, (235, 253, 255, round(235 * ring_fade)),
                         (bcx - iw // 2, bcy - ih // 2, max(4, iw), max(4, ih)), 2)
            # Jagged ice crown spikes flaring out on impact
            for k in range(6):
                a = -math.pi * 0.08 - (k / 5) * math.pi * 0.84
                spike_len = self.width * (0.55 + 0.35 * (k % 2)) * (0.7 + 0.45 * min(1.0, t * 2.5))
                nx, ny = -math.sin(a), math.cos(a)
                tip_pt = (bcx + math.cos(a) * spike_len, bcy + math.sin(a) * spike_len * 0.72)
                base_w = 5 * ring_fade + 2
                Draw.polygon(burst, (175, 242, 255, round(195 * ring_fade)),
                             ((bcx - nx * base_w, bcy - ny * base_w * 0.6),
                              tip_pt,
                              (bcx + nx * base_w, bcy + ny * base_w * 0.6)))
            # Initial bright frost starburst flash
            if impact_age < 140:
                flash = 1.0 - impact_age / 140
                for k in range(10):
                    a = k * math.tau / 10
                    length = self.width * (0.65 if k % 2 else 1.15) * (0.55 + 0.55 * (1 - flash))
                    Draw.line(burst, (240, 254, 255, round(245 * flash)),
                              (bcx, bcy),
                              (bcx + math.cos(a) * length, bcy + math.sin(a) * length * 0.58), 3)
            # Flying crystal shards bursting outward
            for k in range(10):
                a = -math.pi * 0.08 - (k / 9) * math.pi * 0.84
                dist = self.width * (0.38 + t * 1.45) * (0.78 + (k % 3) * 0.2)
                sx = bcx + math.cos(a) * dist
                sy = bcy + math.sin(a) * dist * 0.72 + (t * t) * 22
                sr = max(2, round((5.5 - k % 3) * (1.0 - t * 0.4)))
                Draw.polygon(burst, (215, 249, 255, round(240 * ring_fade)),
                             ((sx, sy - sr * 1.5), (sx + sr * 0.85, sy), (sx, sy + sr * 1.5), (sx - sr * 0.85, sy)))
            blit_effect(surf, burst, (round(x - bcx), round(y - bcy)))


class NiuFanBullet(BossProjectile):
    def __init__(self, x, y, angle, red):
        super().__init__(x, y, angle, 5.2, damage=1)
        self.red = red
        self.r = 18 if red else 16

    def draw(self, surf):
        center = (int(self.x), int(self.y))
        image = 'niu-red-fan-orb' if self.red else 'niu-blue-fan-orb'
        diameter = (self.r + 2) * 2
        angle = config.game_ticks() // 52 % 60 * 6
        if skill_sprite(surf, image, center, (diameter, diameter), angle=angle):
            return
        glow = (255, 65, 45, 65) if self.red else (55, 135, 255, 65)
        body = (235, 45, 35) if self.red else (35, 100, 235)
        core = (255, 170, 95) if self.red else (130, 225, 255)
        _circle(surf, glow, center, self.r + 7)
        phase = (config.game_ticks() * .016 + self.angle) % math.tau
        radius = self.r + 4
        Draw.arc(surf, (*core, 210), (center[0] - radius, center[1] - radius, radius * 2, radius * 2),
                 phase, phase + math.pi, 2)
        _circle(surf, body, center, self.r)
        _circle(surf, core, center, self.r - 5)
        _circle(surf, (255, 255, 235), (center[0] - 4, center[1] - 5), 3)


@lru_cache(maxsize=16)
def _niu_shield_fragments(shield):
    width, height = shield.get_size()
    fragments = []
    for index in range(5):
        left, right = width * index // 5, width * (index + 1) // 5
        piece = shield.subsurface((left, 0, right - left, height)).copy()
        w = piece.get_width()
        mask = pygame.Surface((w, height), pygame.SRCALPHA)
        pygame.draw.polygon(mask, (255, 255, 255, 255),
                            [(0, 0), (w, 0), (w, height // 3), (w - w // 10, height // 2),
                             (w, height * 2 // 3), (w, height), (0, height),
                             (0, height * 2 // 3), (w // 10, height // 2), (0, height // 3)])
        piece.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        fragments.append(piece)
    return tuple(fragments)


@lru_cache(maxsize=160)
def _niu_rotated_shield_fragment(piece, angle):
    return pygame.transform.rotate(piece, angle)


def _niu_shield_image(surf, width, height):
    size = (surf.length(width), surf.length(height)) if isinstance(surf, RenderSurface) else (width, height)
    return image_asset('bosses/niu/effects/boss_niu_shield.png', size)


class NiuBoss(Boss):
    ENTRY_TOP = 54
    AXE_SLAM_CYCLE_MS = 1500
    AXE_SLAM_COUNT = 3
    AXE_SLAM_LAND_MS = 1100
    axe_slam_duration = AXE_SLAM_CYCLE_MS * AXE_SLAM_COUNT

    def __init__(self, bdef, difficulty):
        super().__init__(bdef, difficulty)
        self.last_pattern = None
        self.opening_skill_pending = True
        self.lightning_xs = ()
        self.lightning_warning_until = 0
        self.lightning_until = 0
        self.lightning_next_tick = 0
        self.shield_until = 0
        self.shield_damage = 0
        self.shield_hit_at = None
        self.shield_hit_offset = 0
        self.shield_hit_sound_at = -100
        self.shield_break_at = None
        self.shield_shards_launched_at = None
        self.axe_slam_start = None
        self.axe_slam_hit = -1
        self.axe_slam_impact = None
        self.shield_thresholds = bdef.get('shield_thresholds', (0.75, 0.5, 0.25))
        self.shield_triggered = set()
        self.next_hazard_time = 0
        self.running_left = False

    def _hit_feedback(self, hit_rect, now, *, hitbox=None):
        if now >= self.shield_until:
            super()._hit_feedback(hit_rect, now, hitbox=hitbox)

    def hit_by(self, weapon_name, amount=1.0, source='skill', hit_rect=None):
        previous_hp = self.hp
        super().hit_by(weapon_name, amount, source=source, hit_rect=hit_rect)
        dealt = max(0, previous_hp - self.hp)
        now = config.game_ticks()
        if now < self.shield_until and dealt:
            if now - self.shield_hit_sound_at >= 100:
                play_sound('niu_shield_hit')
                self.shield_hit_sound_at = now
            self.shield_hit_at = now
            offset = (hit_rect.centerx - self.x) / self.w if hit_rect is not None else 0
            self.shield_hit_offset = max(-1, min(1, offset))
            self.shield_damage += dealt
            if self.shield_damage >= self.max_hp * 0.15:
                self.shield_until = 0
                self.shield_break_at = now
        for threshold in self.shield_thresholds:
            if threshold not in self.shield_triggered and previous_hp / self.max_hp > threshold >= self.hp / self.max_hp:
                self.shield_triggered.add(threshold)
                self.shield_until = now + (3000 if 'campaign_tier' in self.bdef else 5000)
                self.shield_damage = 0
                break

    def update(self):
        was_entered = self.entered
        previous_x = self.x
        super().update()
        if self.x != previous_x:
            self.running_left = self.x < previous_x
        now = config.game_ticks()
        if self.shield_until and now >= self.shield_until:
            self.shield_break_at = self.shield_until
            self.shield_until = 0
        if self.entered and not was_entered and 'campaign_tier' not in self.bdef:
            self.last_attack_time = config.game_ticks()

    def _attack_pose(self, now):
        attack_at = getattr(self, 'animation_attack_at', None)
        if self.axe_slam_start is not None and 0 <= now - self.axe_slam_start < self.axe_slam_duration:
            return 'slam' if (now - self.axe_slam_start) % self.AXE_SLAM_CYCLE_MS < 800 else 'axes'
        if now < self.lightning_until:
            return 'lightning'
        if attack_at is not None and 0 <= now - attack_at < 600:
            return 'bullets' if self.last_pattern == 'bullets' else 'axes'
        shield_duration = 3000 if 'campaign_tier' in self.bdef else 5000
        if 0 <= now - (self.shield_until - shield_duration) < 600:
            return 'lightning'
        return None

    def _move(self, speed_mult, laser=False):
        now = config.game_ticks()
        if self._attack_pose(now) is None or self.axe_slam_rect(now) is not None:
            super()._move(speed_mult, laser=laser)

    @staticmethod
    @lru_cache(maxsize=40)
    def _scooter_frame(sprite, lean, left):
        frame = pygame.transform.rotate(sprite, lean) if lean else sprite
        return pygame.transform.flip(frame, True, False) if left else frame

    @staticmethod
    @lru_cache(maxsize=4)
    def _swim_frame(sheet, index):
        width, height = sheet.get_width() // 2, sheet.get_height() // 2
        row, column = divmod(index, 2)
        return sheet.subsurface((column * width, row * height, width, height))

    @staticmethod
    @lru_cache(maxsize=4)
    def _action_frame(sheet, pose):
        index = {'axes': 0, 'slam': 1, 'lightning': 2, 'bullets': 3}[pose]
        width, height = sheet.get_width() // 2, sheet.get_height() // 2
        row, column = divmod(index, 2)
        return sheet.subsurface((column * width, row * height, width, height))

    @staticmethod
    @lru_cache(maxsize=4)
    def _axe_frame(sheet, index):
        width, height = sheet.get_width() // 2, sheet.get_height() // 2
        row, column = divmod(index, 2)
        return sheet.subsurface((column * width, row * height, width, height))

    def _body_frame(self, now):
        pose = self._attack_pose(now)
        if pose is not None:
            if pose in ('axes', 'slam'):
                sheet = image_asset('bosses/niu/boss_niu_axe_sequence.png')
                if sheet is not None:
                    if self.axe_slam_start is not None and 0 <= now - self.axe_slam_start < self.axe_slam_duration:
                        age = (now - self.axe_slam_start) % self.AXE_SLAM_CYCLE_MS
                        index = min(3, age // 300)
                    else:
                        index = min(3, max(0, now - self.animation_attack_at) // 150)
                    return self._axe_frame(sheet, index)
            sheet = image_asset('bosses/niu/boss_niu_actions.png')
            if sheet is not None:
                return self._action_frame(sheet, pose)
            return None
        if self.entered:
            swim = image_asset('bosses/niu/boss_niu_swim.png')
            if swim is not None:
                sprite = self._swim_frame(swim, (now // 150) % 4)
            else:
                sprite = image_asset('bosses/niu/boss_niu_scooter.png')
            if sprite is not None:
                lean = round(2 * math.sin(now * math.tau / 1200))
                return self._scooter_frame(sprite, lean, self.running_left)
        return None

    def should_attack(self, now):
        if now < self.next_hazard_time:
            return False
        interval = self.attack_interval
        return self.entered and now - self.last_attack_time >= interval

    def launch_shield_shards(self):
        if self.shield_break_at is None or self.shield_break_at == self.shield_shards_launched_at:
            return []
        self.shield_shards_launched_at = self.shield_break_at
        width = max(1, round(self.w * 2.5))
        shards = [NiuShieldShard(self.x, self.y, index, width) for index in range(5)]
        for shard in shards:
            shard.follow_shield(self)
        return shards

    def attack(self, now, player_x, opening=False):
        self.last_attack_time = now
        self.animation_attack_at = now
        skills = ('axes', 'slam', 'lightning') if opening else ('axes', 'axes', 'slam', 'lightning', 'bullets')
        pattern = self._choose_attack_skill(skills)
        self.last_pattern = pattern
        tier = self.bdef.get('campaign_tier')
        if opening:
            warning = self.bdef.get('opening_lightning_warning_ms', 0)
        else:
            warning = (1200, 1000, 850)[tier] if tier is not None else 900
        recovery = (2000, 1700, 1400)[tier] if tier is not None else 0
        if pattern == 'axes':
            return [ReturningAxe(self, -1, max(40, min(config.SCREEN_WIDTH - 40, player_x - 55)), True),
                    ReturningAxe(self, 1, max(40, min(config.SCREEN_WIDTH - 40, player_x + 55)), False)]
        if pattern == 'slam':
            self.axe_slam_start = now
            self.axe_slam_hit = -1
            self.axe_slam_impact = None
            self.next_hazard_time = now + self.axe_slam_duration + recovery
            return []
        if pattern == 'lightning':
            self.lightning_xs = tuple(max(35, min(config.SCREEN_WIDTH - 35, player_x + dx))
                                      for dx in (-150, 0, 150))
            self.lightning_warning_until = now + warning
            self.lightning_until = self.lightning_warning_until + 1400
            self.lightning_next_tick = now + 800 if tier is None and not opening else self.lightning_warning_until
            if tier is not None:
                self.next_hazard_time = self.lightning_until + recovery
            return []
        return [NiuFanBullet(self.x + (i - 2.5) * 18, self.y + self.h * 0.7,
                             angle, red=i % 2 == 0)
                for i, angle in enumerate((-40, -24, -8, 8, 24, 40))]

    def lightning_rects(self, now):
        if now >= self.lightning_until:
            return ()
        return tuple(pygame.Rect(int(x - 35), int(self.y + self.h // 2), 70,
                                 int(config.SCREEN_HEIGHT - self.y - self.h // 2))
                     for x in self.lightning_xs)

    def axe_slam_rect(self, now):
        if self.axe_slam_start is None:
            return None
        age = now - self.axe_slam_start
        if not 0 <= age < self.axe_slam_duration:
            return None
        age %= self.AXE_SLAM_CYCLE_MS
        if not 800 <= age < 1500:
            return None
        top = round(self.y + self.h * .7)
        reach = min(1.0, (age - 800) / (self.AXE_SLAM_LAND_MS - 800))
        ground = config.SCREEN_HEIGHT - 8
        bottom = round(top + (ground - top) * reach)
        width = max(30, round(self.w * .75))
        return pygame.Rect(round(self.x - width / 2), top, width, max(1, bottom - top))

    def axe_slam_knockback(self, rect, slam, now):
        age = (now - self.axe_slam_start) % self.AXE_SLAM_CYCLE_MS
        if age < self.AXE_SLAM_LAND_MS:
            return 0, 1, 92
        return rect.centerx - slam.centerx, min(-24, rect.centery - slam.bottom), 92

    @staticmethod
    @lru_cache(maxsize=4)
    def _slam_axe_frame(axe, size):
        return pygame.transform.flip(scale_surface_cached(axe, size), False, True)

    def _draw_axe_slam(self, surf, now):
        hitbox = self.axe_slam_rect(now)
        if hitbox is None:
            return
        axe = image_asset('bosses/niu/effects/boss_niu_slam_axe.png')
        if axe is None:
            return
        width = max(70, round(self.w * 1.65))
        bottom = min(config.SCREEN_HEIGHT, hitbox.bottom + round(width * .12))
        scaled = isinstance(surf, RenderSurface)
        if scaled:
            width = surf.length(width)
            x, bottom = surf.point((self.x, bottom))
            _, top = surf.point((self.x, hitbox.top))
        else:
            x, top = round(self.x), hitbox.top
        height = max(1, round(width * axe.get_height() / axe.get_width()))
        axe = self._slam_axe_frame(axe, (width, height))
        x -= width // 2
        blit = surf.blit_pixels if scaled else surf.blit
        visible_height = max(1, bottom - top)
        if visible_height <= height:
            visible = axe.subsurface((0, height - visible_height, width, visible_height))
            blit(visible, (x, bottom - visible_height))
            return
        # The middle of the image also contains the blade and tassel. Insert
        # repeating bare shaft below the pommel instead of stretching that art.
        handle_top = round(height * .19)
        tile_height = max(1, round(height * .04))
        handle = axe.subsurface((0, handle_top, width, tile_height))
        blit(axe.subsurface((0, 0, width, handle_top)), (x, top))
        extension = visible_height - height
        for offset in range(0, extension, tile_height):
            count = min(tile_height, extension - offset)
            blit(handle.subsurface((0, 0, width, count)), (x, top + handle_top + offset))
        blit(axe.subsurface((0, handle_top, width, height - handle_top)),
             (x, top + handle_top + extension))

    def _draw_axe_impact(self, surf, now):
        x, y, landed_at = self.axe_slam_impact
        age = now - landed_at
        if not 0 <= age < 400:
            return
        progress = age / 400
        width = max(100, round(self.w * 2.6))
        height = max(60, round(self.h * 1.4))
        span = width * (.28 + .72 * progress)
        rise = min(height * .62, span * .41)
        if skill_sprite(surf, 'axe-impact', (x, y - rise * .30), (span, rise),
                        opacity=round(255 * (1 - progress) ** .78)):
            return
        art = effect_layer(surf, (width, height))
        cx, cy = width // 2, height * .78
        fade = 1 - progress
        reach = width * (.12 + .36 * progress)
        depth = height * (.045 + .11 * progress)
        ring = (round(cx - reach), round(cy - depth), round(2 * reach), round(2 * depth))
        Draw.ellipse(art, (255, 112, 40, round(170 * fade)), ring, 7)
        Draw.ellipse(art, (255, 223, 142, round(245 * fade)), ring, 2)
        if progress < .32:
            Draw.ellipse(art, (255, 247, 192, round(225 * (1 - progress / .32))),
                         (round(cx - reach / 2), round(cy - depth), round(reach), round(depth * 2)))
        for i in range(14):
            angle = math.pi * (i + .5) / 14
            dx, dy = math.cos(angle) * reach, -math.sin(angle) * height * (.15 + .56 * progress)
            size = max(2, round(self.size_scale * (4 + i % 4) * fade))
            px, py = cx + dx, cy + dy
            Draw.polygon(art, (255, 154 + i % 3 * 34, 58, round(255 * fade)),
                         ((px, py - size), (px + size, py + size), (px - size, py)))
        blit_effect(surf, art, (round(x - cx), round(y - cy)))

    def _draw_shield_hit(self, surf, age):
        fade = 1 - age / 180
        size = max(1, round(56 * self.size_scale))
        sparks = effect_layer(surf, (size, size))
        center = size / 2
        for i in range(7):
            angle = i * math.tau / 7
            dx, dy = math.cos(angle), math.sin(angle)
            inner = size * (.08 + .18 * (1 - fade))
            outer = inner + size * .18
            Draw.line(sparks, (255, 223, 155, round(245 * fade)),
                      (center + dx * inner, center + dy * inner),
                      (center + dx * outer, center + dy * outer), 2)
        x = self.x + self.shield_hit_offset * self.w
        y = self.y + self.h + self.w * .23
        blit_effect(surf, sparks, (round(x - center), round(y - center)))

    def _draw_shield_break(self, surf, now):
        progress = (now - self.shield_break_at) / 900
        diameter = (72 + 258 * progress) * self.size_scale
        if skill_sprite(surf, 'shield-break', (self.x, self.y + self.h), (diameter, diameter * .68),
                        angle=round(28 * progress), opacity=round(255 * max(0, 1 - progress))):
            return
        width = max(1, round(self.w * 3.8))
        height = max(1, round(self.h * 1.5))
        effect = effect_layer(surf, (width, height))
        cx, cy = width // 2, height // 2
        fade = max(0, 1 - progress)
        radius = max(1, round((20 + progress * 55) * self.size_scale))
        if progress < .35:
            Draw.circle(effect, (255, 245, 180, round(180 * (1 - progress / .35))),
                        (cx, cy), max(1, round(42 * self.size_scale)))
        Draw.circle(effect, (255, 175, 40, round(200 * fade)), (cx, cy), radius, max(1, round(4 * self.size_scale)))
        Draw.circle(effect, (255, 95, 25, round(180 * fade)), (cx, cy),
                    max(1, round(radius * 1.45)), max(1, round(3 * self.size_scale)))
        for i in range(20):
            angle = i * math.tau / 20
            distance = (25 + progress * 145) * self.size_scale
            x = cx + math.cos(angle) * distance
            y = cy + math.sin(angle) * distance * .52
            size = max(3, round((13 - progress * 6) * self.size_scale))
            points = [(x, y - size), (x + size, y), (x, y + size * 1.6), (x - size, y)]
            Draw.polygon(effect, (255, 135 + i % 3 * 40, 35, round(230 * fade)), points)
            Draw.line(effect, (255, 245, 170, round(240 * fade)), (x, y - size), (x + size, y), 2)
        blit_effect(surf, effect, (round(self.x - cx), round(self.y + self.h - cy)))

    def draw(self, surf, *, visual_scale=1):
        super().draw(surf, visual_scale=visual_scale)
        now = config.game_ticks()
        cx, cy = int(self.x), int(self.y + self.h // 2)
        for i in range(12):
            angle = now * 0.003 + i * math.tau / 12
            px = cx + math.cos(angle) * (self.w * 0.65 + 8 * self.size_scale)
            py = cy + math.sin(angle) * (self.h * 0.65 + 8 * self.size_scale)
            _circle(surf, (255, 135 + i % 3 * 35, 45), (int(px), int(py)),
                    max(1, round((3 + i % 3) * self.size_scale)))
        if now < self.lightning_until:
            top = int(self.y + self.h // 2)
            height = max(1, config.SCREEN_HEIGHT - top)
            rendered = isinstance(surf, RenderSurface)
            warning = now < self.lightning_warning_until
            phase = -1 if warning else now // 90
            beam_px = (surf.length(130), surf.length(height)) if rendered else (130, height)
            beam_key = (beam_px, height, warning, phase)
            cached = getattr(self, '_lightning_cache', None)
            if cached is None or cached[0] != beam_key:
                beam_surf = pygame.Surface(beam_px, pygame.SRCALPHA)
                beam = RenderSurface(beam_surf, (130, height), beam_px, (0, 0)) if rendered else beam_surf
                if warning:
                    Draw.line(beam, (255, 65, 35, 45), (65, 0), (65, height), 70)
                    Draw.line(beam, (255, 65, 35, 110), (65, 0), (65, height), 24)
                    Draw.line(beam, (255, 230, 120, 220), (65, 0), (65, height), 3)
                    Draw.circle(beam, (255, 120, 55, 230), (65, height - 16), 27, 5)
                else:
                    points = [(65 + (0 if i in (0, 16) else int(math.sin(phase * 2.17 + i * 5.31) * 23)),
                               int(height * i / 16)) for i in range(17)]
                    Draw.lines(beam, (130, 65, 255, 45), False, points, 38)
                    Draw.lines(beam, (105, 165, 255, 110), False, points, 18)
                    Draw.lines(beam, (190, 225, 255, 230), False, points, 8)
                    Draw.lines(beam, (255, 255, 255), False, points, 3)
                    for i in (2, 5, 8, 11, 14):
                        px, py = points[i]
                        side = -1 if i % 2 else 1
                        branch = [(px, py), (px + side * 14, py + 13),
                                  (px + side * 9, py + 25), (px + side * 27, py + 43)]
                        Draw.lines(beam, (110, 145, 255, 150), False, branch, 7)
                        Draw.lines(beam, (230, 245, 255, 235), False, branch, 2)
                    for i in range(3, 16, 4):
                        px, py = points[i]
                        Draw.circle(beam, (210, 240, 255, 210), (px, py), 5)
                    Draw.circle(beam, (125, 175, 255, 180), (65, height - 18), 32, 4)
                self._lightning_cache = (beam_key, beam_surf)
            beam_surf = self._lightning_cache[1]
            if rendered:
                for x in self.lightning_xs:
                    surf.blit_pixels(beam_surf, surf.point((int(x - 65), top)))
            else:
                for x in self.lightning_xs:
                    surf.blit(beam_surf, (int(x - 65), top))
        if now < self.shield_until:
            width = max(1, round(self.w * 2.5))
            height = max(1, round(width / 3))
            shield = _niu_shield_image(surf, width, height)
            if shield is not None:
                position = round(self.x - width / 2), round(self.y + self.h - height * .22)
                if isinstance(surf, RenderSurface):
                    surf.blit_pixels(shield, surf.point(position))
                else:
                    surf.blit(shield, position)
            else:
                Draw.line(surf, (255, 190, 55), (self.x - self.w, self.y + self.h + 8),
                          (self.x + self.w, self.y + self.h + 8), max(2, round(8 * self.size_scale)))
        if self.shield_hit_at is not None and 0 <= now - self.shield_hit_at < 180:
            self._draw_shield_hit(surf, now - self.shield_hit_at)
        if self.shield_break_at is not None and 0 <= now - self.shield_break_at < 900:
            self._draw_shield_break(surf, now)
        if self.axe_slam_start is not None and 0 <= now - self.axe_slam_start < self.axe_slam_duration:
            self._draw_axe_slam(surf, now)
        if self.axe_slam_impact is not None:
            self._draw_axe_impact(surf, now)


@lru_cache(maxsize=8)
def _zong_crescent_flash(image):
    flash = image.copy()
    flash.fill((125, 125, 125), special_flags=pygame.BLEND_RGB_ADD)
    return flash


@lru_cache(maxsize=8)
def _snowflake(radius, branched):
    half = 11 if branched else radius
    flake = pygame.Surface((half * 2 + 1, half * 2 + 1), pygame.SRCALPHA)
    color = (235, 251, 255, 230)
    if not branched:
        pygame.draw.circle(flake, color, (half, half), radius)
        return flake
    for dx, dy in ((10, 0), (5, 9), (-5, 9)):
        pygame.draw.line(flake, color, (half - dx, half - dy), (half + dx, half + dy), 2)
    pygame.draw.circle(flake, (255, 255, 255, 245), (half, half), 3)
    return flake


@lru_cache(maxsize=2)
def _blizzard_flakes(sheet):
    """Use individual cutouts so falling snow only touches a few tiles per flake."""
    pieces = pygame.mask.from_surface(sheet, 115).get_bounding_rects()
    return tuple(sheet.subsurface(piece.inflate(4, 4).clip(sheet.get_rect()))
                 for piece in pieces if min(piece.size) >= 5)


class ZongBoss(Boss):
    SNOW_DURATION_MS = (3000, 4000, 5000)
    CRESCENT_CHARGE_MS = 1500
    CRESCENT_SHOT_INTERVAL_MS = 200
    CRESCENT_SHOT_COUNT = 5

    def __init__(self, bdef, difficulty):
        super().__init__(bdef, difficulty)
        self.body_hp = [self.max_hp / 2, self.max_hp / 2]
        self.easy_campaign = bdef.get('easy_campaign', False)
        self.next_fusion_time = 0
        self.fusion_mode = None
        self.fusion_until = 0
        self.fusion_started_at = 0
        self.fusion_end_volley = False
        self.shield_icicle_waves = 0
        self.snow_until = 0
        self.expression_hit_at = None
        self.pending_projectiles = []
        self.crescent_projectiles = []
        self.crescent_started_at = None
        self.crescent_count = 0
        self.crescent_target = (0, 0)
        self.crescent_origin = 0
        self.attack_phase = 0
        self.next_revive_check = 0
        self.campaign_revived = False
        self.fusion_warning_mode = None
        self.last_reflect_times = []

    def expression_frame(self, now, index):
        if self.expression_hit_at is not None and 0 <= now - self.expression_hit_at < 900:
            return 2
        return (0, 1, 0, 2)[((now // 3000) + index) % 4]

    def body_x(self, index):
        return self.x + (-110 if index == 0 else 110) * self.size_scale

    @staticmethod
    def _vulnerable_body(source):
        return 1 if source == 'bullet' else 0

    def hitboxes(self, *, source=None):
        if self.fusion_mode:
            return (pygame.Rect(int(self.x - self.w * 0.68),
                                int(self.y - 14 * self.size_scale),
                                int(self.w * 1.36), self.h + round(28 * self.size_scale)),)
        indices = (0, 1) if source is None else (self._vulnerable_body(source),)
        return tuple(pygame.Rect(int(self.body_x(i) - self.w // 2), int(self.y), self.w, self.h)
                     for i in indices if self.body_hp[i] > 0)

    def rect(self):
        boxes = self.hitboxes()
        return boxes[0].unionall(boxes[1:]) if boxes else pygame.Rect(0, 0, 0, 0)

    def collides(self, rect):
        return any(rect.colliderect(box) for box in self.hitboxes())

    def reflects_bullet(self):
        if self.fusion_mode != 'shield':
            return False
        tier = self.bdef.get('campaign_tier')
        if tier is None:
            return True
        now = config.game_ticks()
        self.last_reflect_times[:] = [t for t in self.last_reflect_times if now - t < 1000]
        if len(self.last_reflect_times) >= (1, 2, 2)[tier]:
            return False
        self.last_reflect_times.append(now)
        return True

    def _move(self, speed_mult, laser=False):
        if self.crescent_started_at is None:
            super()._move(speed_mult, laser=laser)

    def should_attack(self, now):
        if not self.entered or self.crescent_started_at is not None:
            return False
        if self._last_attack_skill is None:
            return now - self.fight_start_time >= config.BOSS_OPENING_DELAY_MS
        return super().should_attack(now)

    def update(self, target_x=None, target_y=None):
        super().update()
        if not self.entered:
            return
        now = config.game_ticks()
        tier = self.bdef.get('campaign_tier')
        if self.crescent_started_at is not None:
            next_shot_at = (self.last_attack_time + self.CRESCENT_SHOT_INTERVAL_MS if self.crescent_count
                            else self.crescent_started_at + self.CRESCENT_CHARGE_MS)
            if now >= next_shot_at:
                half_width = CrescentWave.HALF_WIDTH
                if tier is not None:
                    width_scale = (config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT) / 480
                    half_width = round(half_width * width_scale)
                x, y = self.crescent_target if target_x is None or target_y is None else (target_x, target_y)
                launch_y = self.y + self.h - 8
                angle = math.degrees(math.atan2(x - self.crescent_origin, y - launch_y))
                self.crescent_projectiles.append(CrescentWave(self.crescent_origin, launch_y, half_width, angle))
                self.crescent_count += 1
                self.last_attack_time = now
                if self.crescent_count == self.CRESCENT_SHOT_COUNT:
                    self.crescent_started_at = None
            return
        alive = [i for i in range(2) if self.body_hp[i] > 0]
        if tier is not None:
            if tier and len(alive) == 1 and not self.campaign_revived:
                if not self.next_revive_check:
                    self.next_revive_check = now + (18000 if tier == 1 else 15000)
                elif now >= self.next_revive_check:
                    self.body_hp[1 - alive[0]] = self.max_hp * (0.10 if tier == 1 else 0.12)
                    self.hp = sum(self.body_hp)
                    self.campaign_revived = True
            elif len(alive) != 1:
                self.next_revive_check = 0
        elif len(alive) == 1:
            if not self.next_revive_check:
                self.next_revive_check = now + (15000 if self.easy_campaign else 10000)
            elif now >= self.next_revive_check:
                if random.random() < (0.15 if self.easy_campaign else 0.25):
                    revived = 1 - alive[0]
                    self.body_hp[revived] = self.max_hp * 0.20
                    self.hp = sum(self.body_hp)
                self.next_revive_check = now + (15000 if self.easy_campaign else 10000)
        else:
            self.next_revive_check = 0
        if not self.next_fusion_time:
            self.next_fusion_time = now + (12000 if self.easy_campaign else 8000)
        if self.fusion_mode and now >= self.fusion_until:
            if self.fusion_mode == 'shield':
                body_max_hp = self.max_hp / 2
                self.body_hp[:] = [min(body_max_hp, hp + body_max_hp * 0.15) for hp in self.body_hp]
                self.hp = sum(self.body_hp)
            elif self.fusion_mode == 'rage' and not self.fusion_end_volley:
                self.pending_projectiles.extend(self._fireball_fan())
            self._end_fusion(now)
        elif self.fusion_mode == 'rage' and not self.fusion_end_volley and now >= self.fusion_until - 500:
            self.pending_projectiles.extend(self._fireball_fan())
            self.fusion_end_volley = True
        elif (self.fusion_mode == 'shield' and tier is None and self.shield_icicle_waves == 1
              and now >= self.fusion_started_at + 2200):
            self.pending_projectiles.extend(self._icicle_volley(tier))
            self.shield_icicle_waves = 2
        elif not self.fusion_mode and all(hp > 0 for hp in self.body_hp) and now >= self.next_fusion_time:
            if tier is not None and self.fusion_warning_mode is None:
                self.fusion_warning_mode = random.choice(('shield', 'rage'))
                self.next_fusion_time = now + (1200, 1000, 850)[tier]
                return
            self.fusion_mode = self.fusion_warning_mode or random.choice(('shield', 'rage'))
            self.fusion_warning_mode = None
            shield_duration = (2000, 2500, 3000)[tier] if tier is not None else 5000
            self.fusion_until = now + (shield_duration if self.fusion_mode == 'shield' else 5000)
            self.fusion_started_at = now
            self.fusion_end_volley = False
            self.shield_icicle_waves = 0
            if (tier is None or self.fusion_mode == 'rage') and random.random() < 0.4:
                self.snow_until = now + (5000 if tier is None else self.SNOW_DURATION_MS[tier])
            if self.fusion_mode == 'rage':
                self.pending_projectiles.extend(self._fireball_fan())
            elif self.fusion_mode == 'shield':
                self.pending_projectiles.extend(self._icicle_volley(tier))
                self.shield_icicle_waves = 1

    def _icicle_volley(self, tier):
        left, right = config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT
        bottom = config.GAME_AREA_BOTTOM
        span = right - left
        count = 5 if tier is None else (3, 4, 5)[tier]
        base_warning = 560 if tier is None else (680, 620, 560)[tier]
        lanes = random.sample(range(7), count)
        width = min(span / 8, 56 * self.size_scale)
        return [ZongIcicle(left + span * (lane + random.uniform(.28, .72)) / 7,
                           bottom * random.uniform(.66, .95),
                           width,
                           bottom * random.uniform(.20, .28),
                           base_warning + i * 190)
                for i, lane in enumerate(lanes)]

    def _fireball_fan(self):
        shots = [ZongFireball(self.x + (i - 3.5) * 40, self.y + self.h, -63 + i * 18, 4.5,
                              damage=3, big_fireball=True) for i in range(8)]
        for i, shot in enumerate(shots):
            shot.lightning_previous = shots[i - 1] if i else None
        return shots

    def attack(self, now, player_x, player_y=None):
        self.last_attack_time = now
        if self.fusion_mode or self.fusion_warning_mode or self.crescent_started_at is not None:
            return []
        skills = ('bomb', 'wave', 'snow') if self._last_attack_skill is None else ('bomb', 'wave')
        skill = self._choose_attack_skill(skills)
        if skill == 'snow':
            tier = self.bdef.get('campaign_tier')
            duration = 5000 if tier is None else self.SNOW_DURATION_MS[tier]
            self.snow_until = max(self.snow_until, now + duration)
            self.animation_attack_at = None
            return []
        self.attack_phase = 1 if skill == 'bomb' else 2
        if skill == 'bomb':
            bombs = [ZongBomb(self.body_x(i) + offset, self.y + self.h - 10, angle, 4.5,
                              homing=True, damage=3, bomb=True, explode_radius=45)
                     for i, offset, angle in ((0, -20, -20), (0, 20, 0), (1, 0, 20))
                     if self.body_hp[i] > 0]
            for bomb, color in zip(bombs, (color for i, color in ((0, 'black'), (0, 'yellow'), (1, 'red')) if self.body_hp[i] > 0)):
                bomb.color = color
                bomb.r = 30
            return bombs
        alive = [i for i in range(2) if self.body_hp[i] > 0]
        if not alive:
            return []
        self.crescent_origin = self.x if len(alive) == 2 else self.body_x(alive[0])
        target_y = config.GAME_AREA_BOTTOM if player_y is None else player_y
        self.crescent_target = (player_x, target_y)
        self.crescent_started_at = now
        self.crescent_count = 0
        return []

    def _end_fusion(self, now):
        self.fusion_mode = None
        self.fusion_warning_mode = None
        self.next_fusion_time = now + (14000 if self.easy_campaign else 8500)

    def hit_by(self, weapon_name, amount=1.0, source='skill', hit_rect=None):
        if self.y < Enemy.ENTRY_DAMAGE_Y or self.fusion_mode == 'shield':
            return
        damage = amount * getattr(self, 'damage_mult', 1.0)
        if self.fusion_mode == 'rage':
            hitbox = self.rect()
            self.body_hp[:] = [max(0, hp - damage / 2) for hp in self.body_hp]
        else:
            boxes = self.hitboxes(source=source)
            if not boxes or (hit_rect is not None and not hit_rect.colliderect(boxes[0])):
                return
            hitbox = boxes[0]
            i = self._vulnerable_body(source)
            if self.body_hp[1 - i] <= 0:
                damage *= 2
            self.body_hp[i] = max(0, self.body_hp[i] - damage)
        previous_hp = self.hp
        self.hp = sum(self.body_hp)
        if self.hp < previous_hp:
            self.expression_hit_at = config.game_ticks()
            if (self.fusion_mode or self.fusion_warning_mode) and not all(self.body_hp):
                self._end_fusion(self.expression_hit_at)
            self._hit_feedback(hit_rect, self.expression_hit_at, hitbox=hitbox)

    def _draw_aura(self, surf, x, cy, index, now):
        accent = ((65, 220, 255), (185, 115, 255))[index] if not self.fusion_mode else (
            (120, 225, 255) if self.fusion_mode == 'shield' else (255, 95, 50))
        radius = round((108 if self.fusion_mode else 80) * self.size_scale)
        pulse = round(5 * math.sin(now * .009) * self.size_scale)
        if self.fusion_mode:
            diameter = 2 * (radius + pulse + 9 * self.size_scale)
            angle = now // 82 % 90 * (4 if self.fusion_mode == 'shield' else -4)
            image = 'zong-fusion-shield' if self.fusion_mode == 'shield' else 'zong-fusion-rage'
            if skill_sprite(surf, image, (x, cy), (diameter, diameter), angle=angle, opacity=231):
                return
        halo = effect_layer(surf, (300, 300))
        center = (150, 150)
        Draw.circle(halo, (*accent, 30), center, radius + round(22 * self.size_scale))
        Draw.circle(halo, (*accent, 100), center, radius + pulse,
                           max(1, round(10 * self.size_scale)))
        Draw.circle(halo, (235, 250, 255, 175), center,
                           max(1, radius - round(8 * self.size_scale)),
                           max(1, round(3 * self.size_scale)))
        for i in range(12):
            angle = now * (0.003 if self.fusion_mode != 'rage' else -0.006) + i * math.tau / 12
            px = 150 + math.cos(angle) * (radius + 15 * self.size_scale)
            py = 150 + math.sin(angle) * (radius + 15 * self.size_scale)
            crystal = [(px, py - 6 * self.size_scale), (px + 4 * self.size_scale, py),
                       (px, py + 6 * self.size_scale), (px - 4 * self.size_scale, py)]
            Draw.polygon(halo, (*accent, 185), crystal)
            Draw.circle(halo, (245, 255, 255, 190), (int(px), int(py)),
                               max(1, round(2 * self.size_scale)))
        if self.fusion_mode == 'shield':
            corners = [(int(150 + math.cos(now * 0.001 + i * math.tau / 6) * 98 * self.size_scale),
                        int(150 + math.sin(now * 0.001 + i * math.tau / 6) * 98 * self.size_scale))
                       for i in range(6)]
            Draw.polygon(halo, (112, 204, 236, 58), corners)
            Draw.polygon(halo, (175, 245, 255, 132), corners,
                         max(1, round(2 * self.size_scale)))
        elif self.fusion_mode == 'rage':
            for i in range(10):
                angle = now * 0.004 + i * math.tau / 10
                dx, dy = math.cos(angle), math.sin(angle)
                points = [(150 + (dx * 103 - dy * 10) * self.size_scale,
                           150 + (dy * 103 + dx * 10) * self.size_scale),
                          (150 + dx * 138 * self.size_scale, 150 + dy * 138 * self.size_scale),
                          (150 + (dx * 103 + dy * 10) * self.size_scale,
                           150 + (dy * 103 - dx * 10) * self.size_scale)]
                Draw.polygon(halo, (255, 170, 45, 125), points)
        if self.fusion_mode and now - self.fusion_started_at < 650:
            spread = round((85 + (now - self.fusion_started_at) / 650 * 55) * self.size_scale)
            Draw.circle(halo, (*accent, 190), center, spread,
                               max(1, round(5 * self.size_scale)))
            for side in (-1, 1):
                edge = (150 + side * spread, 150)
                draw_electric_arc(halo, center, edge, accent, 200, now, side)
        blit_effect(surf, halo, (int(x - 150), int(cy - 150)))

    @staticmethod
    @lru_cache(maxsize=8)
    def _snow_banner_panel(w_px, h_px, r_px, b_px):
        panel = pygame.Surface((w_px, h_px), pygame.SRCALPHA)
        bounds = pygame.Rect(0, 0, w_px, h_px)
        pygame.draw.rect(panel, (8, 38, 78, 175), bounds, border_radius=r_px)
        pygame.draw.rect(panel, (180, 235, 255, 190), bounds, b_px, r_px)
        return panel

    @staticmethod
    def draw_snow(surf, until, font=None, reduction=50):
        now = config.game_ticks()
        if now >= until:
            return
        width, height = surf.get_size()
        blit = partial(surf.blit, static=True) if isinstance(surf, RenderSurface) else surf.blit
        sheet = skill_image('extreme-snow')
        flakes = _blizzard_flakes(sheet) if sheet is not None else ()
        flake_count = 36 if config.reduced_effects else 120
        for i in range(flake_count):
            x = (i * 137 + int(now * 0.023 * (1 + i % 3))) % width
            y = (i * 83 + int(now * 0.055 * (1 + i % 4))) % height
            if flakes and i % 4 != 3:
                flake = flakes[(i * 7) % len(flakes)]
                diameter = 10 + (i % 5) * 2
                normal = max(flake.get_size())
                size = tuple(diameter * edge / normal for edge in flake.get_size())
                x = max(diameter / 2 + 1, min(width - diameter / 2 - 1, x))
                y = max(diameter / 2 + 1, min(height - diameter / 2 - 1, y))
                draw_sprite(surf, flake, (x, y), size)
                continue
            flake = _snowflake(3 + i % 4, i % 5 == 0)
            half = flake.get_width() // 2
            position = (max(0, min(width - flake.get_width(), x - half)),
                        max(0, min(height - flake.get_height(), y - half)))
            blit(flake, position)
        if font is None:
            return
        message = '极寒暴雪 · 移速与射速减半' if reduction == 50 else f'极寒暴雪 · 移速与射速降低 {reduction}%'
        text_width, text_height = font.size(message)
        box = pygame.Rect(width // 2 - text_width // 2 - 16, 246, text_width + 32, text_height + 12)
        if isinstance(surf, RenderSurface):
            px_rect = pygame.Rect(surf.rect(box))
            banner = ZongBoss._snow_banner_panel(px_rect.w, px_rect.h, surf.length(8), surf.length(2))
            surf.blit_pixels(banner, px_rect.topleft)
        else:
            banner = ZongBoss._snow_banner_panel(box.w, box.h, 8, 2)
            surf.blit(banner, box.topleft)
        blit_label(surf, font, message, (225, 250, 255), box.center, 20)

    def draw(self, surf, *, visual_scale=1):
        now = config.game_ticks()
        labels = ('物理免疫', '技能免疫')
        centers = ((self.x, '融合'),) if self.fusion_mode else tuple(
            (self.body_x(i), labels[i]) for i in range(2) if self.body_hp[i] > 0)
        for x, label in centers:
            if not self.fusion_mode:
                i = 0 if x < self.x else 1
                bar_width, bar_height = round(110 * self.size_scale), max(1, round(7 * self.size_scale))
                _rect(surf, (55, 45, 55), (int(x - bar_width // 2), int(self.y + self.h + 5),
                                            bar_width, bar_height))
                _rect(surf, (255, 150, 70), (int(x - bar_width // 2), int(self.y + self.h + 5),
                                            int(bar_width * self.body_hp[i] / (self.max_hp / 2)),
                                            bar_height))
                if label:
                    center = (int(x), int(self.y + self.h + 16) + self.font_hp.get_height() // 2)
                    blit_label(surf, self.font_hp, label, (255, 250, 215), center, 14, bold=True)
        rendered = isinstance(surf, RenderSurface)
        for x, label in centers:
            cy = self.y + self.h // 2
            self._draw_aura(surf, x, cy, 0 if x < self.x else 1, now)
            scale = 1.45 if self.fusion_mode else 1.0
            size = (int((self.w + 20) * scale), int((self.h + 20) * scale))
            image = self.surface if rendered else (scale_surface_cached(self.surface, size) if self.fusion_mode else self.surface)
            wobble = 0
            sprite = animation.boss_frame(self, now)
            if not self.fusion_mode and self.crescent_started_at is not None:
                sprite = animation.frame('boss_zongzong_expressions', 3) or sprite
                charge_age = max(0, now - self.crescent_started_at)
                if charge_age < self.CRESCENT_CHARGE_MS:
                    ratio = charge_age / self.CRESCENT_CHARGE_MS
                    wobble = -(ratio * ratio * 540) % 360
                else:
                    wobble = -(540 + (charge_age - self.CRESCENT_CHARGE_MS) * 1.44) % 360
            elif (not self.fusion_mode and self.expression_hit_at is not None
                  and 0 <= now - self.expression_hit_at < 900):
                sprite = animation.frame('boss_zongzong_expressions', 2) or sprite
            if sprite is not None:
                size = animation.boss_action_size(sprite, self.surface, size)
                if not rendered:
                    image = scale_surface_cached(sprite, size)
            elif not self.fusion_mode:
                body_index = 0 if x < self.x else 1
                sprite = (animation.frame('boss_zongzong_expressions', self.expression_frame(now, body_index))
                          or animation.frame('zongzong_hurt', self.expression_frame(now, body_index)))
                if sprite is not None:
                    size = animation.boss_action_size(sprite, self.surface, size)
                    if not rendered:
                        image = scale_surface_cached(sprite, size)
                else:
                    size = self.surface.get_size()
                wobble = round(math.sin(now * .004 + body_index * 2) * 4)
                phase = ((now // 3000) + body_index) % 4
                float_y = cy - self.h * .64 - (now % 3000) / 3000 * 12 * self.size_scale
                if phase in (0, 2):
                    heart_x = x + self.w * .43
                    r = max(2, round(5 * self.size_scale))
                    _circle(surf, (255, 137, 169), (heart_x-r, float_y), r)
                    _circle(surf, (255, 137, 169), (heart_x+r, float_y), r)
                    Draw.polygon(surf, (255, 137, 169), [(heart_x-2*r, float_y+1),
                                 (heart_x+2*r, float_y+1), (heart_x, float_y+2*r)])
                else:
                    star_x = x - self.w * .48
                    r = max(3, round(7 * self.size_scale))
                    Draw.line(surf, (211, 244, 255), (star_x-r, float_y), (star_x+r, float_y), 2)
                    Draw.line(surf, (211, 244, 255), (star_x, float_y-r), (star_x, float_y+r), 2)
            flashing = (self.crescent_started_at is not None
                        and 0 <= now - self.crescent_started_at < self.CRESCENT_CHARGE_MS
                        and (now - self.crescent_started_at) // 375 in (1, 3))
            source = sprite or self.sprite_asset
            if flashing:
                if rendered:
                    source = _zong_crescent_flash(sprite or image_asset(self.sprite_asset) or image)
                else:
                    image = _zong_crescent_flash(image)
            accent = (255, 172, 96) if self.fusion_mode == 'rage' else (
                (107, 226, 255) if x <= self.x else (211, 153, 255))
            if visual_scale != 1:
                size = tuple(round(value * visual_scale) for value in size)
                if not rendered:
                    image = scale_surface_cached(image, size)
            blit_lit_sprite(surf, image, (x - size[0] // 2, cy - size[1] // 2), accent, 185,
                            source=source, angle=wobble, logical_size=size if rendered else None)
