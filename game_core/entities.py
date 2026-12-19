"""
游戏实体：Player, Enemy, Bullet, Coin, Particle, FireWall, IceFloor, SkillProjectile,
         MagneticStorm, Boss, BossProjectile。
"""
import math
import random
from functools import lru_cache
import pygame
from .render import Draw, RenderSurface, blit_effect, effect_layer, scale_rect, scaled_surface, trim_transparent
from . import config
from .combat_stats import attack_credit
from .skill_art import draw_radiation_flow, draw_sprite, skill_image, skill_sprite, skill_strip, skill_wall
from .minion_warning_art import draw_bubble, draw_minion_burst, draw_minion_ring, draw_minion_wake
from .visuals import (blit_label, draw_electric_arc, draw_glow, draw_sniper_wake, draw_player_impact,
                      draw_sniper_blast, draw_sonar_impact, draw_torpedo_blast)
from .bosses.skills import BOSS_COLORS, DRAGON_FIREBALL_IMAGE, SIGNATURES, draw_bubble_crab
from .asset_loader import image_asset, image_asset_supersampled, scale_surface_cached
from . import animation
from .sounds import play_sound

from .config import (
    WEAPON_DEFS, CHARACTER_DEFS,
    HEALTH_RED, HEALTH_GREEN, ENEMY_DEFS,
)

# 角色 → 高清贴图素材映射（呼吸基准按当前角色选择）
_CHAR_ASSETS = {
    'fire': 'players/player_fire.png',
    'ice': 'players/player_ice.png',
    'water': 'players/player_water.png',
    'radiation': 'players/player_radiation.png',
}
from .sprites import (
    MAX_PLAYER_SPRITE_SIZE, SPRITE_VISUAL_SCALE,
    _circle, _rect, _ellipse, _line, _polygon,
    make_player_surface, make_fire_player_surface, make_ice_player_surface,
    make_water_player_surface, make_radiation_player_surface,
    make_enemy_surface, make_coin_surface,
    make_boss_surface, blit_lit_sprite,
)


@lru_cache(maxsize=64)
def _laser_flash_sprite(image):
    flash = image.copy()
    flash.fill((90, 90, 90, 0), special_flags=pygame.BLEND_RGBA_ADD)
    return flash


@lru_cache(maxsize=64)
def _niu_slam_sprite(image):
    sprite = image.copy()
    sprite.fill((255, 210, 190, 255), special_flags=pygame.BLEND_RGBA_MULT)
    return sprite


def _breathing_scale(elapsed_ms, growth, period_ms):
    return 1.0 + growth * (1.0 - math.cos(elapsed_ms * math.tau / period_ms)) / 2.0


def _mobile_entity_scale():
    return (config.MOBILE_LANDSCAPE_ENTITY_SCALE if config.MOBILE_LANDSCAPE_VIEW
            else config.MOBILE_PORTRAIT_ENTITY_SCALE)


class Player:
    GEYSER_LIFT_MS = 450
    KNOCKBACK_MS = 220
    REVIVE_BLINK_MS = 125
    SIZE = (56, 66)
    SPEED = 4
    BREATH_SOURCE_SCALE = 1.5
    MAX_BREATH_WIDTH = int(round(MAX_PLAYER_SPRITE_SIZE * SPRITE_VISUAL_SCALE) * BREATH_SOURCE_SCALE)

    def __init__(self, *, load_sprite=True):
        self.x = config.SCREEN_WIDTH // 2
        self.y = config.GAME_AREA_BOTTOM - 14
        self.owned_weapons = ['pistol']
        self.weapon_upgrades = {}
        self.character_upgrades = {}
        self.sniper_shots = 0
        self.sniper_haste_until = 0
        self.current_weapon = 'pistol'
        self.gold = 0
        self.last_shot_time = 0
        self.surface = make_player_surface() if load_sprite else None
        self.sprite_asset = 'players/player1.png'  # 高清呼吸基准从此 PNG 超采样加载
        self.breath_base = None   # 高分辨率基准，呼吸缩放从它缩小采样，避免放大模糊
        self._breath_src = None
        self.character = None
        self.owned_characters = []
        self.skill_cooldowns = {}
        self.skill_display_duration = {}
        self.skill_active_until = {}
        self.skill_active_cd = {}
        self.water_boost_until = 0
        self.water_haste_until = 0  # Older LAN clients still read this retired timer when drawing.
        self.swift_field_until = 0
        self.fire_shield_until = 0
        self.fire_shield_hits = 0
        self.radiation_field_until = 0
        self.radiation_field_damage_multiplier = 1
        self.gift_speed_until = 0
        self.revive_protection_until = 0
        self.rage_until = 0
        self.fire_speed_layers = {}
        self.snow_slow_until = 0
        self.niu_freeze_until = 0
        self.clear_ocean_effects()
        self.knockback = None
        self.geyser_lift_until = 0
        self.geyser_lift_y = 0
        self.niu_slow_until = 0
        self.weapon_ammo = {}
        self.animation_moving = False
        self.animation_move_at = None
        self.animation_skill = None
        self.animation_skill_at = None
        self.animation_hit_at = None
        self.campaign = False
        self.breath_start_time = config.game_ticks()

    def rect(self):
        scale = _mobile_entity_scale()
        w, h = (max(1, round(size * scale)) for size in self.SIZE)
        return pygame.Rect(self.x - w // 2, self.y - h // 2, w, h)

    def _sprite_name(self):
        return ('player_' + self.character if self.character else
                self.sprite_asset.rsplit('/', 1)[-1].removesuffix('.png'))

    def _prepare_breath_base(self):
        if self.breath_base is not None and self._breath_src is self.surface:
            return
        sw, sh = self.surface.get_size()
        asset = _CHAR_ASSETS.get(self.character, self.sprite_asset)
        hi = image_asset_supersampled(asset, (sw, sh), self.BREATH_SOURCE_SCALE)
        self.breath_base = hi if hi is not None else scale_surface_cached(
            self.surface, (int(sw * 1.3), int(sh * 1.3)))
        self._breath_src = self.surface
        reference = animation.frame(self._sprite_name() + '_back', 0) or self.breath_base
        self._sprite_bottom_ratio = max(
            sprite.get_bounding_rect().bottom / sprite.get_height()
            for sprite in (reference, self.breath_base))

    def bottom_limit(self, visual_scale=config.ACTOR_BASE_SCALE):
        self._prepare_breath_base()
        # Reserve room for the full breathing cycle so the movement boundary stays fixed.
        sprite_height = round(self.breath_base.get_height() * _mobile_entity_scale() * visual_scale)
        # The lit sprite extends up to three pixels beyond the artwork.
        sprite_bottom = math.ceil(sprite_height * self._sprite_bottom_ratio) - sprite_height // 2 + 3
        return config.SCREEN_HEIGHT - config.PLAYER_BOTTOM_MARGIN - max(
            sprite_bottom, (self.rect().h + 1) // 2)

    @staticmethod
    def sprite_half_width(visual_scale, frame_width=MAX_BREATH_WIDTH):
        # Use the entire frame at full breathing scale and allow for the lit outline.
        return math.ceil(frame_width * _mobile_entity_scale() * visual_scale / 2) + 4

    def horizontal_limits(self, visual_scale=None):
        width = self.rect().w
        left, right = width // 2, (width + 1) // 2
        if visual_scale is not None and config.MOBILE_LANDSCAPE_VIEW:
            self._prepare_breath_base()
            radius = self.sprite_half_width(visual_scale, self.breath_base.get_width())
            left, right = max(left, radius), max(right, radius)
        return max(40, config.GAME_AREA_LEFT + left), min(config.SCREEN_WIDTH - 40, config.GAME_AREA_RIGHT - right)

    def clear_ocean_effects(self):
        self.ocean_grip = None
        self.ocean_grip_until = self.ocean_blind_until = self.ocean_grace_until = 0
        self.ocean_push = None

    def ocean_move_locked(self, now):
        return (getattr(self, 'ocean_push', None) is not None
                or now < getattr(self, 'ocean_grip_until', 0))

    def movement_locked(self, now):
        return (self.knockback is not None or self.ocean_move_locked(now)
                or now < max(self.niu_freeze_until, self.geyser_lift_until))

    def start_knockback(self, now, impact):
        dx, dy, distance = impact
        length = math.hypot(dx, dy)
        if length:
            scale = _mobile_entity_scale() / config.MOBILE_PORTRAIT_ENTITY_SCALE
            strength = distance * scale / length
            self.knockback = (dx * strength, dy * strength, now, now)

    def knockback_step(self, now):
        dx, dy, started, previous = self.knockback
        before = 1 - (previous - started) / self.KNOCKBACK_MS
        remaining = max(0, 1 - (now - started) / self.KNOCKBACK_MS)
        # Use the change in eased distance so the total is independent of frame timing.
        step = before ** 2 - remaining ** 2
        self.knockback = (dx, dy, started, now) if remaining else None
        return dx * step, dy * step

    def move(self, dx, dy=0, *, visual_scale=config.ACTOR_BASE_SCALE, horizontal_scale=None):
        previous = (self.x, self.y)
        min_x, max_x = self.horizontal_limits(horizontal_scale)
        self.x = max(min_x, min(max_x, self.x + dx))
        self.y = max(80, min(self.bottom_limit(visual_scale), self.y + dy))
        self.animation_moving = (self.x, self.y) != previous
        if self.animation_moving:
            self.animation_move_at = config.game_ticks()

    def start_geyser_lift(self, now):
        self.geyser_lift_until = now + self.GEYSER_LIFT_MS
        self.geyser_lift_y = self.y

    def update_geyser_lift(self, now, *, visual_scale=config.ACTOR_BASE_SCALE):
        if not self.geyser_lift_until:
            return
        progress = min(1, 1 - (self.geyser_lift_until - now) / self.GEYSER_LIFT_MS)
        self.move(0, self.geyser_lift_y - 135 * (1 - (1 - progress) ** 2) - self.y,
                  visual_scale=visual_scale)
        if now >= self.geyser_lift_until:
            self.geyser_lift_until = 0

    def apply_fire_speed_buff(self, timer, now, duration):
        previous = getattr(self, timer)
        deadline = now + duration
        if previous > now:
            # The HUD uses the latest deadline; retain earlier layers for firing.
            layers = [end for end in self.fire_speed_layers.get(timer, ()) if end > now]
            layers.append(min(previous, deadline))
            self.fire_speed_layers[timer] = layers
        else:
            self.fire_speed_layers.pop(timer, None)
        setattr(self, timer, max(previous, deadline))

    def _temporary_fire_bonus(self, now):
        bonuses = []
        for timer, bonus in (('water_boost_until', 0.20 if self.campaign else 0.50),
                             ('gift_speed_until', 0.50),
                             ('swift_field_until', config.CHARACTER_FIELDS['water']['fire_speed_bonus'])):
            if now < getattr(self, timer):
                bonuses.append(bonus)
                bonuses.extend(bonus for end in self.fire_speed_layers.get(timer, ()) if now < end)
        if now < self.sniper_haste_until:
            bonuses.append(config.SNIPER_HASTE_BONUS)
        if now < self.rage_until:
            bonuses.append(0.50)
        bonuses.sort(reverse=True)
        return sum(bonus * 0.5 ** rank for rank, bonus in enumerate(bonuses))

    def can_shoot(self, now, interval_multiplier=1):
        if now < max(self.geyser_lift_until, self.niu_freeze_until):
            return False
        rate = WEAPON_DEFS[self.current_weapon].fire_rate
        if self.campaign:
            if now < max(self.snow_slow_until, self.niu_slow_until):
                rate = round(rate / getattr(self, 'hazard_slow', 0.8))
        else:
            if now < self.snow_slow_until:
                rate *= 2
            if now < self.niu_slow_until:
                rate *= 2
        delay = math.ceil(rate / .70) * interval_multiplier
        if self.current_weapon == 'rifle':
            delay /= 1 + config.RIFLE_SPEED_PER_LEVEL * self.weapon_upgrades.get('rifle', 0)
        elif self.current_weapon == 'pistol' and self.weapon_upgrades.get('pistol', 0) >= 1:
            delay /= 1 + config.PISTOL_SPEED_BONUS
        delay /= 1 + self._temporary_fire_bonus(now)
        return now - self.last_shot_time >= delay

    def damage_multiplier(self, now):
        return self.radiation_field_damage_multiplier if now < self.radiation_field_until else 1

    def block_with_fire_shield(self, amount, now):
        if amount <= 0 or now >= self.fire_shield_until or self.fire_shield_hits <= 0:
            return False
        self.fire_shield_hits -= 1
        return True

    def shoot(self, now):
        self.last_shot_time = now
        w = WEAPON_DEFS[self.current_weapon]
        if self.current_weapon == 'shotgun':
            level = self.weapon_upgrades.get('shotgun', 0)
            extra = level and random.random() < config.SHOTGUN_EXTRA_CHANCES[level - 1]
            angles = (-18, -6, 6, 18) if extra else (-18, 0, 18)
            shots = [Bullet(self.x, self.y - 28, w, self.current_weapon, self.character, angle=a) for a in angles]
            if extra:
                shots[0].color = shots[-1].color = (255, 230, 40)
            return shots
        if self.current_weapon == 'pistol' and self.weapon_upgrades.get('pistol', 0) >= 3:
            return [Bullet(self.x + offset, self.y - 28, w, 'pistol', self.character)
                    for offset in (-8, 8)]
        return [Bullet(self.x, self.y - 28, w, self.current_weapon, self.character)]

    def draw(self, surf, visual_scale=1, *, downed_age=None, reviving=False):
        now = config.game_ticks()
        protection_left = self.revive_protection_until - now
        if protection_left > 0 and (protection_left - 1) // self.REVIVE_BLINK_MS % 2 == 0:
            return
        size_scale = _mobile_entity_scale() * visual_scale
        # An online snapshot can have been simulated at a different zoom.
        y = min(self.y, self.bottom_limit(visual_scale))
        sw, sh = self.breath_base.get_size()
        if reviving:
            sprite = animation.frame(self._sprite_name() + '_down', 3) or self.breath_base
            draw_sprite(surf, sprite, (self.x, y), (round(sw * size_scale), round(sh * size_scale)))
            return
        speed_active = now < getattr(self, 'gift_speed_until', 0)
        pulse = 1 + 0.12 * math.sin(now * 0.006 + self.x * 0.01)
        glow_r = int(42 * pulse * size_scale)
        if speed_active:
            # 极速 buff：金色能量脉冲光环 + 旋转星点（角色本体始终清晰，不做透明度闪断）
            sp = 1 + 0.15 * math.sin(now * 0.018)
            _circle(surf, (255, 235, 130, 80), (int(self.x), int(y)), int((glow_r + 12 * size_scale) * sp), max(1, round(5 * size_scale)))
            _circle(surf, (255, 190, 80, 45), (int(self.x), int(y)), int((glow_r + 20 * size_scale) * sp), max(1, round(2 * size_scale)))
            for i in range(8):
                a = now * 0.012 + i * math.tau / 8
                px = self.x + math.cos(a) * (glow_r + 24 * size_scale) * sp
                py = y + math.sin(a) * (glow_r + 24 * size_scale) * sp
                _circle(surf, (255, 240, 160, 150), (int(px), int(py)), max(1, round((2 + i % 2) * size_scale)))
        _circle(surf, (255, 230, 120, 42), (int(self.x), int(y)), glow_r, max(1, round(4 * size_scale)))
        _circle(surf, (90, 210, 255, 34), (int(self.x), int(y - 6 * size_scale)), int(glow_r * 0.78), max(1, round(3 * size_scale)))
        _ellipse(surf, (0, 0, 0, 50), (self.x - 22 * size_scale, y + 26 * size_scale,
                                        44 * size_scale, 10 * size_scale))
        # 呼吸缩放始终从高清基准缩小采样，避免放大模糊
        scale = _breathing_scale(now - self.breath_start_time, 0.24, 2000) / 1.24
        bsw, bsh = (max(1, round(value * scale * size_scale)) for value in (sw, sh))
        sprite = animation.player_frame(self, self._sprite_name(), now, downed_age)
        asset = _CHAR_ASSETS.get(self.character, self.sprite_asset)
        if isinstance(surf, RenderSurface):
            # The projected renderer scales the original directly to its final pixel size.
            image = sprite or image_asset(asset) or self.breath_base
        else:
            image = scale_surface_cached(sprite or self.breath_base, (bsw, bsh))
        accent = CHARACTER_DEFS[self.character].color if self.character in CHARACTER_DEFS else (117, 221, 255)
        boosted = now < self.water_boost_until
        if boosted:
            draw_glow(surf, (round(self.x), round(y)), max(bsw, bsh) // 2 + 18,
                      (82, 249, 255), round(205 + 40 * math.sin(now * 0.012)))
            accent = (112, 255, 249)
        blit_lit_sprite(surf, image, (self.x - bsw // 2, y - bsh // 2),
                        accent, 245 if boosted else 140,
                        source=sprite or asset, logical_size=(bsw, bsh),
                        breathing_size=(sw * size_scale, sh * size_scale))
        if (downed_age is None and getattr(self, 'ocean_grip', None) == 'bubble'
                and now < self.ocean_grip_until):
            visible, dx, dy = trim_transparent(image)
            half_width = max(-dx, dx + visible.get_width()) * bsw / image.get_width()
            half_height = max(-dy, dy + visible.get_height()) * bsh / image.get_height()
            radius = math.ceil(math.hypot(half_width, half_height)) + 7
            draw_bubble(surf, (self.x, y), radius, config.OCEAN_WAVE_SKILLS['goldfish']['color'], 230)


@lru_cache(maxsize=4)
def _rift_outline(asset):
    sprite = image_asset(asset, (180, 60))
    if sprite is None:
        return ()
    return pygame.mask.from_surface(sprite, 90).outline(2)


class Enemy:
    ENTRY_DAMAGE_Y = 8
    ENTRY_END_Y = 10
    ENTRY_DURATION_SECONDS = 0.5

    def __init__(self, edef, *, player_bounds=None):
        self.edef = edef
        self.is_large = edef['is_large']
        self.is_zongzong = edef.get('zongzong', False)
        self.zong_hits = 0
        self.zong_expression = 0
        self.zong_expression_from = 0
        self.zong_expression_at = 0
        self.gold_value = edef['gold']
        self.speed = edef['base_speed'] + random.uniform(-0.15, 0.15)
        size = 110 if self.is_large else 74 if self.is_zongzong else 64
        self.unscaled_base_w, self.unscaled_base_h = edef.get(
            'size', (size, size - (14 if self.is_large else 8)))
        self.size_scale = _mobile_entity_scale()
        self.base_w = round(self.unscaled_base_w * self.size_scale)
        self.base_h = round(self.unscaled_base_h * self.size_scale)
        self.w = self.base_w
        self.h = self.base_h
        left, right = self.horizontal_limits(player_bounds)
        self.x = random.uniform(max(50, left), min(config.SCREEN_WIDTH - 50, right))
        self.y = -self.h
        self.entry_steps_left = self.entry_steps = max(1, math.ceil(self.ENTRY_DURATION_SECONDS * config.FPS))
        self.hits = {}
        self.max_hp = None
        self.damage_taken = 0.0
        self.factory_kind = ''
        self.temple_kind = ''
        self.whale_summoned = False
        self.temple_spawn_at = 0
        self.factory_link_until = 0
        self.burning = False
        self.burn_start = 0
        self.burn_duration = 3000
        self.last_burn_tick = 0
        self.burn_hits = 0
        self.burn_damage = False
        self.burn_owner = None
        self.frozen = False
        self.frozen_until = 0
        self.snowflake_until = 0
        self.water_mark_until = 0
        self.chase_color = None
        self.chase_side = 0
        self.chase_partner = None
        self.slowed_until = 0
        self.slow_mult = 1.0
        self.haste_pending = False
        self.haste_until = 0
        self.ocean_opening_at = 0
        self.special_attack_at = 0
        self.special_aim = 0
        self.special_target = None
        self.ocean_burst_at = self.ocean_burst_left = 0
        self.ocean_dash = self.ocean_dash_target = None
        self.ocean_action_until = self.ocean_guard_until = 0
        self.trench_partner = None
        self.trench_guard_until = 0
        self.trench_comb_group = None
        self.infected = False
        self.infected_weapon = 'pistol'
        self.infected_owner = None
        self.health_mult = edef.get('health_mult', 1.0)
        self.last_contact_damage_time = -1000
        self.last_attack_time = config.game_ticks() + random.randint(800, 2200)
        self.attack_interval_min = 3800
        self.attack_interval_max = 7000
        self.attack_interval = random.randint(self.attack_interval_min, self.attack_interval_max)
        self.breath_start_time = config.game_ticks()
        self.sprite_asset = edef.get('sprite_asset') or (
            'bosses/zongzong.png' if self.is_zongzong else f'enemies/enemy_{edef["key"]}.png')
        custom_sprite = image_asset(self.sprite_asset, (self.unscaled_base_w, self.unscaled_base_h)) if edef.get('sprite_asset') else None
        self.base_surface = custom_sprite if custom_sprite is not None else make_enemy_surface(edef['key'])
        self.base_surface_size = self.base_surface.get_size()
        self.surface = self.base_surface
        if self.is_zongzong:
            self._update_zongzong_size()
        elif self.size_scale != 1.0:
            target_size = tuple(max(1, round(value * self.size_scale))
                                for value in self.base_surface_size)
            self.surface = scale_surface_cached(self.base_surface, target_size)
        self.breath_base = None   # 高分辨率基准，呼吸缩放从它缩小采样，避免放大模糊
        self._breath_src = None
        self.immune_text_until = 0
        self.label_font = config.make_font(max(1, round(18 * self.size_scale)), bold=True) if self.is_zongzong else None
        self.immune_font = config.make_font(max(1, round(16 * self.size_scale)), bold=True) if self.is_zongzong else None

    def set_size_scale(self, scale):
        if self.size_scale == scale:
            return
        self.size_scale = scale
        self.base_w = round(self.unscaled_base_w * scale)
        self.base_h = round(self.unscaled_base_h * scale)
        if self.is_zongzong:
            self._update_zongzong_size()
        else:
            self.w = self.base_w
            self.h = self.base_h
            target_size = tuple(max(1, round(value * scale))
                                for value in self.base_surface_size)
            self.surface = self.base_surface if scale == 1.0 else scale_surface_cached(
                self.base_surface, target_size
            )
        self.breath_base = None
        self._breath_src = None
        if self.is_zongzong:
            self.label_font = config.make_font(max(1, round(18 * scale)), bold=True)
            self.immune_font = config.make_font(max(1, round(16 * scale)), bold=True)

    def rect(self):
        return pygame.Rect(int(self.x - self.w // 2), int(self.y), self.w, self.h)

    def horizontal_limits(self, player_bounds=None):
        left = config.GAME_AREA_LEFT + self.w // 2
        right = config.GAME_AREA_RIGHT - (self.w + 1) // 2
        if player_bounds is not None:
            left = max(left, player_bounds[0])
            right = min(right, player_bounds[1])
        return left, right

    def update(self, target=None, *, speed_multiplier=1.0, field_frozen=False, burn_damage_mult=1.0,
               player_bounds=None):
        now = config.game_ticks()
        if self.frozen:
            if now >= self.frozen_until:
                self.frozen = False
            else:
                return
        if self.burning:
            if now - self.burn_start >= self.burn_duration:
                self.burning = False
                self.burn_damage = False
            elif self.burn_damage and self.y + self.h > 0 and now - self.last_burn_tick >= 500:
                multiplier = self.burn_owner.damage_multiplier(now) if self.burn_owner else 1
                self.burn_hits += ((0.5 if self.y < self.ENTRY_END_Y else 1) * multiplier * burn_damage_mult
                                   * self._incoming_damage_multiplier(now))
                self._clamp_factory_health()
                self.last_burn_tick = now
        if field_frozen:
            return
        move_mult = self.slow_mult if now < self.slowed_until else 1.0
        if move_mult == 1.0:
            self.slow_mult = 1.0
        if self.temple_kind == 'rift':
            return
        move_mult *= speed_multiplier
        if self.temple_kind == 'worm' and target is not None:
            left, right = self.horizontal_limits(player_bounds)
            target_rect = target.rect()
            target_x = max(left, min(right, target_rect.centerx))
            dx, dy = target_x - self.x, target_rect.centery - self.rect().centery
            step = min(1, self.speed * move_mult / max(1, math.hypot(dx, dy)))
            self.x += dx * step
            self.y += dy * step
        elif self.factory_kind == 'mini_boss':
            if self.y < self.ENTRY_END_Y:
                self.y = min(self.ENTRY_END_Y, self.y + max(2.8, self.speed * 2) * move_mult)
                return
            left, right = self.horizontal_limits(player_bounds)
            self.x += self.factory_patrol_direction * self.speed * move_mult
            if self.x >= right:
                self.x, self.factory_patrol_direction = right, -1
            elif self.x <= left:
                self.x, self.factory_patrol_direction = left, 1
        elif self.chase_color is None:
            haste = config.CAMPAIGN_ENEMY_HASTE
            if self.haste_pending and self.y + self.h / 2 >= config.GAME_AREA_BOTTOM * haste['progress']:
                self.haste_pending = False
                self.haste_until = now + haste['duration_ms']
            step = self.movement_speed(now) * move_mult
            if self.entry_steps_left and self.y < self.ENTRY_END_Y:
                distance = self.ENTRY_END_Y - self.y
                if self.entry_steps_left == 1:
                    self.y = self.ENTRY_END_Y
                else:
                    # The average of the first and last steps covers the remaining distance.
                    average = distance / self.entry_steps_left
                    end_step = min(step, 0.9 * (self.h + self.ENTRY_END_Y) / self.entry_steps, average)
                    self.y += 2 * average - end_step
                self.entry_steps_left -= 1
            else:
                self.entry_steps_left = 0
                self.y += step
                if self.factory_link_until:
                    self.y = min(self.y, config.GAME_AREA_BOTTOM - self.h)
        elif target is not None:
            left, right = self.horizontal_limits(player_bounds)
            gap = (max(self.w, self.chase_partner.w) * 1.42 + 12
                   if self.chase_partner else self.w)
            center = max(left + gap / 2, min(right - gap / 2, target.x))
            target_x = center + self.chase_side * gap / 2 if self.chase_partner else target.x
            dx, dy = target_x - self.x, target.rect().centery - (self.y + self.h / 2)
            step = min(1, self.speed * move_mult / max(1, math.hypot(dx, dy)))
            if self.chase_partner:
                if self.chase_side < 0:
                    right = max(left, min(right, self.chase_partner.x - gap))
                else:
                    left = min(right, max(left, self.chase_partner.x + gap))
            self.x = max(left, min(right, self.x + dx * step * .85))
            self.y += dy * step

    def movement_speed(self, now):
        if self.trench_shielded(now):
            return self.speed * .7
        return self.speed * (config.CAMPAIGN_ENEMY_HASTE['speed'] if now < self.haste_until else 1)

    def trench_shielded(self, now):
        return getattr(self, 'trench_partner', None) is not None and now < self.trench_guard_until

    def contact_rect(self, now):
        if self.temple_kind == 'rift':
            return None
        if self.edef['key'] in config.ELITE_MINION_SKILLS:
            if self.ocean_dash or now < self.ocean_action_until:
                return None
        return self.rect()

    def _incoming_damage_multiplier(self, now):
        if self.trench_shielded(now):
            return 0
        return .5 if self.special_attack_at or now < self.ocean_guard_until else 1

    def hit_by(self, weapon_name, amount=1.0):
        if self.y + self.h <= 0:
            return
        if self.y < self.ENTRY_END_Y:
            amount *= 0.5
        now = config.game_ticks()
        amount *= self._incoming_damage_multiplier(now)
        if not amount:
            return
        if self.frozen and now < self.frozen_until:
            amount *= 2.0 if self.max_hp is None else 1.25
        if self.max_hp is None:
            self.hits[weapon_name] = self.hits.get(weapon_name, 0) + amount * getattr(self, 'damage_mult', 1.0)
        else:
            self.damage_taken += amount
            self._clamp_factory_health()
        if self.is_zongzong:
            self.zong_hits += 1
            target = 0 if self.zong_hits == 1 else max(1, min(3, int(self._damage_progress() * 4)))
            if target > self.zong_expression:
                self.zong_expression_from = self.zong_expression
                self.zong_expression = target
                self.zong_expression_at = now
            self._update_zongzong_size()

    def show_immune(self, now=None):
        self.immune_text_until = (config.game_ticks() if now is None else now) + 650

    def _clamp_factory_health(self):
        if self.factory_link_until:
            limit = self.max_hp * .99
            self.burn_hits = min(self.burn_hits, limit)
            self.damage_taken = min(self.damage_taken, limit - self.burn_hits)

    def _damage_progress(self):
        if self.max_hp is not None:
            return min(1.0, (self.damage_taken + self.burn_hits) / self.max_hp)
        if not self.hits:
            return 0.0
        best = 0.0
        for weapon_name, amount in self.hits.items():
            if weapon_name not in WEAPON_DEFS:
                continue
            w = WEAPON_DEFS[weapon_name]
            needed = w.large_shots if self.is_large else w.normal_shots
            needed = max(1, math.ceil(needed * self.health_mult))
            best = max(best, amount / needed)
        return min(1.0, best)

    def _update_zongzong_size(self):
        grow = 1.0 + self._damage_progress() * 0.50
        self.base_w = round(self.unscaled_base_w * self.size_scale)
        self.base_h = round(self.unscaled_base_h * self.size_scale)
        self.w = int(self.base_w * grow)
        self.h = int(self.base_h * grow)
        if config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT < config.SCREEN_WIDTH:
            half_width = self.w // 2
            right_half_width = (self.w + 1) // 2
            self.x = max(config.GAME_AREA_LEFT + half_width,
                         min(config.GAME_AREA_RIGHT - right_half_width, self.x))
        target_size = (
            max(1, int(self.base_surface_size[0] * self.size_scale * grow)),
            max(1, int(self.base_surface_size[1] * self.size_scale * grow)),
        )
        self.surface = image_asset('bosses/zongzong.png', target_size) or scale_surface_cached(self.base_surface, target_size)
        self.breath_base = None
        self._breath_src = None

    def apply_slow(self, now, duration=4000, mult=0.7):
        if self.max_hp is not None and self.is_zongzong:
            duration //= 2
        self.slowed_until = max(self.slowed_until, now + duration)
        self.slow_mult = min(self.slow_mult, mult)

    def projectile_count(self):
        if self.is_zongzong:
            return 3
        if self.is_large:
            return 3
        return 2 if self.edef['key'] == 'crab' else 1

    def should_attack(self, now):
        return now - self.last_attack_time >= self.attack_interval

    def attack(self, now, target_x, fan_angles=None):
        self.last_attack_time = now
        self.attack_interval = random.randint(self.attack_interval_min, self.attack_interval_max)
        if self.is_zongzong:
            if random.random() > 0.42:
                return []
            spacing = 43
            center = max(config.GAME_AREA_LEFT + spacing + 16,
                         min(config.GAME_AREA_RIGHT - spacing - 16, self.x))
            bombs = []
            for lane in (-1, 0, 1):
                bomb = BossProjectile(center + lane * spacing, self.y + self.h - 10, lane * 24, 3.0,
                                      homing=True, damage=1, bomb=True)
                bomb.minion_bomb_lane = lane * spacing
                bomb.max_lifetime = None
                bombs.append(bomb)
            return bombs
        if fan_angles is not None:
            aim = math.degrees(math.atan2(target_x - self.x, config.GAME_AREA_BOTTOM - self.y))
            return [self._ordinary_shot(aim + offset) for offset in fan_angles]
        count = self.projectile_count()
        spread = 48
        projectiles = []
        for i in range(count):
            offset = (i - (count - 1) / 2) * spread
            dx = target_x - self.x + offset
            dy = config.GAME_AREA_BOTTOM - self.y
            angle = math.degrees(math.atan2(dx, dy))
            projectiles.append(self._ordinary_shot(angle))
        return projectiles

    def _ordinary_shot(self, angle):
        shot = BossProjectile(self.x, self.y + self.h - 8, angle, 3.2)
        shot.max_lifetime = None
        return shot

    def remaining_health(self, weapon_name):
        if self.max_hp is not None:
            return max(0.0, self.max_hp - (self.damage_taken + self.burn_hits))
        w = WEAPON_DEFS[weapon_name]
        needed = w.large_shots if self.is_large else w.normal_shots
        needed = max(1, math.ceil(needed * self.health_mult))
        return max(0.0, needed - (self.hits.get(weapon_name, 0) + self.burn_hits))

    def is_killed(self, weapon_name):
        return not self.factory_link_until and self.remaining_health(weapon_name) <= 0

    def reached_bottom(self):
        return not self.temple_kind and not self.factory_link_until and self.chase_color is None and self.y > config.GAME_AREA_BOTTOM + 20

    def draw(self, surf, *, visual_scale=1, warning_surface=None):
        if self.temple_kind == 'rift':
            age = max(0, config.game_ticks() - self.breath_start_time)
            opening = min(1, age / 420)
            height = max(1, round(self.h * opening))
            size = (self.w, height)
            sprite = image_asset(self.sprite_asset, None if isinstance(surf, RenderSurface) else size)
            if sprite is not None:
                rect = pygame.Rect((0, 0), size)
                rect.center = self.rect().center
                contour = _rift_outline(self.sprite_asset)
                if contour:
                    points = [(rect.left + x * rect.w / 180, rect.top + y * rect.h / 60)
                              for x, y in contour]
                    pulse = .5 + .5 * math.sin(age * .008)
                    Draw.lines(surf, (60, 34, 116), True, points, round(6 + 3 * pulse))
                    Draw.lines(surf, (77, 142, 224), True, points, 4)
                    Draw.lines(surf, (153, 240, 255), True, points, 2)
                if isinstance(surf, RenderSurface):
                    surf.blit(sprite, rect.topleft, logical_size=size, static=opening == 1)
                else:
                    surf.blit(sprite, rect.topleft)
            else:
                Draw.ellipse(surf, (127, 52, 175), self.rect())
            return
        # 阴影
        trench = self.edef['key'] in config.TRENCH_ATTACKS
        if not trench:
            shadow_y = int(self.y + self.h - 6)
            _ellipse(surf, (0, 0, 0, 50), (int(self.x - self.w // 2 + 8), shadow_y, self.w - 16, 6))
        now = config.game_ticks()
        if self.is_zongzong:
            cx, cy = int(self.x), int(self.y + self.h // 2)
            aura_r = max(round(38 * self.size_scale), int(self.w * 0.72))
            for rr, alpha in ((aura_r + 18, 38), (aura_r + 8, 62), (aura_r, 96)):
                _circle(surf, (80, 255, 135, alpha), (cx, cy), rr, 2)
            for i in range(12):
                ang = now * 0.0035 + i * math.tau / 12
                r1 = aura_r - 8 + math.sin(now * 0.006 + i) * 4
                r2 = aura_r + 20
                x1 = cx + math.cos(ang) * r1
                y1 = cy + math.sin(ang) * r1
                x2 = cx + math.cos(ang) * r2
                y2 = cy + math.sin(ang) * r2
                _line(surf, (120, 255, 170, 118), (x1, y1), (x2, y2), 3)
                _circle(surf, (255, 245, 150, 155), (x2, y2), 3)
        # 精灵（非 zongzong：从 1.3x 高分辨率基准缩小采样，消除呼吸放大模糊）
        factory_sprite = None
        if getattr(self, 'factory_kind', '') == 'mini_boss':
            factory_sprite = animation.frame('boss_mecha_lizard', 2 + int(self.x / 20) % 2)
        if self.chase_color is not None:
            draw_bubble_crab(surf, self.x, self.y + self.h * .5, round(self.w * visual_scale),
                             self.chase_color, now)
        elif factory_sprite is not None:
            rect = scale_rect(self.rect(), visual_scale)
            image = scale_surface_cached(factory_sprite, rect.size)
            blit_lit_sprite(surf, image, rect.topleft,
                            (255, 163, 108), 105, source=factory_sprite)
        elif self.is_zongzong:
            sw, sh = self.surface.get_size()
            image = self.surface
            sprite = None
            if self.zong_hits:
                elapsed = max(0, now - self.zong_expression_at)
                index = min(self.zong_expression, self.zong_expression_from + elapsed // 120)
                sprite = animation.frame('zongzong_hurt', index)
                if sprite is not None:
                    image = scale_surface_cached(sprite, (sw, sh))
            if visual_scale != 1:
                sw, sh = round(sw * visual_scale), round(sh * visual_scale)
                image = scale_surface_cached(sprite or self.surface, (sw, sh))
            blit_lit_sprite(surf, image, (self.x - sw // 2, self.y + self.h // 2 - sh // 2),
                            (101, 237, 150), 125, source=sprite or self.sprite_asset)
        else:
            if self.breath_base is None or self._breath_src is not self.surface:
                sw, sh = self.surface.get_size()
                if getattr(self, 'factory_kind', '') == 'fragment':
                    sw, sh = self.w, self.h
                hi = image_asset_supersampled(self.sprite_asset, (sw, sh), 1.5)
                self.breath_base = hi if hi is not None else scale_surface_cached(
                    self.surface, (int(sw * 1.3), int(sh * 1.3)))
                self._breath_src = self.surface
            sw, sh = self.breath_base.get_size()
            age = max(0, now - self.breath_start_time)
            scale = _breathing_scale(age, 0.30, 2000) / 1.3 * visual_scale
            bsw, bsh = (max(1, round(value * scale)) for value in (sw, sh))
            action = None
            asset = self.sprite_asset
            key = self.edef['key']
            dash = getattr(self, 'ocean_dash', None)
            recent_action = now < getattr(self, 'ocean_action_until', 0)
            if key == 'ancient_nautilus' and (dash or self.special_attack_at):
                asset = 'effects/ocean/ancient_nautilus_tucked.png'
                action = image_asset(asset)
            elif trench:
                delay = config.TRENCH_ATTACKS[key][0]
                casting = ((self.special_attack_at or recent_action or 0 <= now - self.last_attack_time < delay)
                           and self.y >= self.ENTRY_END_Y)
                key = f'enemy_{self.edef["key"]}'
                index = 0 if self.frozen else age // (68 if casting else 115) % 6
                action = animation.frame(key, index)
                if action is not None:
                    asset = action
                if casting and not self.frozen:
                    draw_glow(surf, (self.x, self.y + self.h * .72), max(5, self.w // 3), (246, 192, 96), 86)
            elif (self.edef['key'] in config.ENEMY_ACTION_KEYS and not self.frozen
                  and (self.special_attack_at or dash or recent_action or age % 3600 >= 3100)):
                action_asset = f'animations/enemies/enemy_{self.edef["key"]}_action.png'
                action = image_asset(action_asset)
                if action is not None:
                    asset = action_asset
            if dash:
                sx, sy, tx, ty, _, _ = dash
                direction = pygame.Vector2(tx - sx, ty - sy)
                length = max(1, direction.length())
                distance = min(self.w * 1.48, math.hypot(self.x - sx, self.y - sy))
                center = pygame.Vector2(self.rect().center)
                color = config.REGIONAL_MINION_SKILLS[key]['color']
                draw_minion_wake(surf, center - direction * (distance / length), center, color, self.w * .23)
            projected = isinstance(surf, RenderSurface)
            source = (action or image_asset(self.sprite_asset)) if projected else None
            if projected and not surf.desktop_ui and source is None:
                source = self.breath_base
            image = source or scale_surface_cached(action or self.breath_base, (bsw, bsh))
            accent = (255, 163, 108) if self.is_large else (144, 217, 235)
            blit_lit_sprite(surf, image, (self.x - bsw // 2, self.y + self.h // 2 - bsh // 2),
                            accent, 48 if trench else 105,
                            source=source or asset, logical_size=(bsw, bsh),
                            breathing_size=(sw * visual_scale, sh * visual_scale))
        # 燃烧效果
        if self.burning:
            x, y = self.x, self.y - 7
            tip = math.sin(now * 0.016) * 2
            _polygon(surf, (255, 105, 28),
                     ((x, y + 4), (x - 6, y + 1), (x - 6, y - 4),
                      (x - 3, y - 8), (x + tip, y - 14), (x + 2, y - 6),
                      (x + 5, y - 9), (x + 7, y), (x + 4, y + 3)))
            _polygon(surf, (255, 221, 106),
                     ((x, y + 3), (x - 3, y + 1), (x - 2, y - 3),
                      (x + tip, y - 7), (x + 4, y), (x + 2, y + 2)))
        self._draw_ice_status(surf, now, visual_scale)
        if now < self.haste_until:
            draw_minion_wake(surf, (self.x, self.y - self.h * .48), (self.x, self.y + self.h * .10),
                             (107, 242, 255), self.w * .20)
        if self.special_attack_at or now < getattr(self, 'ocean_action_until', 0):
            from .ocean_skills import draw_ocean_release, draw_ocean_warning
            key = self.edef['key']
            skill = config.CAMPAIGN_SPECIAL_ENEMY_ATTACKS.get(key) or config.REGIONAL_MINION_SKILLS.get(key)
            if skill:
                cue_surface = surf if warning_surface is None else warning_surface
                if self.special_attack_at:
                    draw_ocean_warning(cue_surface, self, skill, now)
                else:
                    draw_ocean_release(cue_surface, self, skill, now)
        shielded = self.trench_shielded(now)
        guard_until = getattr(self, 'ocean_guard_until', 0)
        if now < guard_until or shielded:
            tint = (112, 237, 242) if shielded else (139, 255, 187)
            radius = round(max(self.w, self.h) * .65 * visual_scale)
            center = self.rect().center
            remaining = (self.trench_guard_until if shielded else guard_until) - now
            opacity = 205 + round(40 * math.sin(now / 44)) if remaining < 450 else 225
            draw_minion_ring(surf, center, radius, 4, tint, now / 210, opacity, electric=shielded)
        if now < self.slowed_until and now >= self.snowflake_until and not self.frozen:
            _circle(surf, (120, 210, 255, 100), (int(self.x), int(self.y + self.h // 2)),
                    max(round(14 * self.size_scale), self.w // 3), max(1, round(2 * self.size_scale)))
        if now < self.water_mark_until:
            x, y = self.x - 10, self.y - 17
            _polygon(surf, (76, 192, 255), ((x, y - 7), (x - 5, y), (x + 5, y)))
            _circle(surf, (76, 192, 255), (x, y), 5)
            _circle(surf, (224, 251, 255), (x - 2, y - 1), 2)
        if self.infected:
            x, y = self.x + 10, self.y - 17
            _circle(surf, (35, 58, 34), (x, y), 7)
            for i in range(3):
                angle = i * math.tau / 3 - math.pi / 2
                _circle(surf, (177, 249, 99),
                        (x + 4 * math.cos(angle), y + 4 * math.sin(angle)), 2)
            _circle(surf, (210, 255, 136), (x, y), 1)
        if self.is_zongzong and self.label_font:
            height = self.label_font.size('粽')[1]
            center = (int(self.x), int(self.y - height - 18) + height // 2)
            _circle(surf, (255, 236, 160, 230), center, 15)
            blit_label(surf, self.label_font, '粽', (90, 50, 20), center,
                       max(1, round(18 * self.size_scale)), bold=True)
        if self.is_zongzong and config.game_ticks() < self.immune_text_until and self.immune_font:
            width, height = self.immune_font.size('免疫')
            box = pygame.Rect(0, 0, width + 10, height + 4)
            box.center = (int(self.x), int(self.y) + self.h // 2)
            _rect(surf, (60, 30, 10, 185), box, border_radius=4)
            blit_label(surf, self.immune_font, '免疫', (255, 245, 210), box.center,
                       max(1, round(16 * self.size_scale)), bold=True)
        # HP条
        bar_w = self.w + (round(10 * self.size_scale) if self.is_zongzong else 0)
        bar_h = max(1, round((7 if self.is_zongzong else 4) * self.size_scale))
        bx = int(self.x - bar_w // 2)
        by = int(self.y - 8)
        if self.hits or self.damage_taken:
            ratio = self._damage_progress()
        else:
            ratio = 0.0
        _rect(surf, (30, 10, 10, 180), (bx - 1, by - 1, bar_w + 2, bar_h + 2), border_radius=2)
        _rect(surf, HEALTH_RED, (bx, by, bar_w, bar_h), border_radius=2)
        _rect(surf, HEALTH_GREEN, (bx, by, int(bar_w * ratio), bar_h), border_radius=2)
        _rect(surf, (150, 255, 100, 80), (bx, by, int(bar_w * ratio), 2), border_radius=1)

    def _draw_ice_status(self, surf, now, visual_scale):
        draw_ice_status(surf, self.x, self.y + self.h * .5, self.w * visual_scale, self.h * visual_scale, now,
                        frozen=self.frozen, frozen_until=self.frozen_until, snowflake_until=self.snowflake_until)


@lru_cache(maxsize=16)
def _snowflake_art(diameter):
    art = pygame.Surface((diameter, diameter), pygame.SRCALPHA)
    layer = RenderSurface(art, (20, 20), art.get_size(), (0, 0))
    for i in range(6):
        angle = i * math.tau / 6
        dx, dy = math.cos(angle), math.sin(angle)
        _line(layer, (225, 250, 255), (10, 10), (10 + dx * 8, 10 + dy * 8), 2)
        for side in (-1, 1):
            _line(layer, (165, 227, 255), (10 + dx * 5, 10 + dy * 5),
                  (10 + dx * 3 - side * dy * 3, 10 + dy * 3 + side * dx * 3))
    return art


def _draw_ice_shell(layer, w, h):
    x, y = w + 2, h + 2
    crown, base = (x + w * .22, y - h), (x - w * .25, y + h)
    left, right = (x - w, y - h * .32), (x + w, y + h * .27)
    shell = (crown, (x + w * .8, y - h * .68), right,
             (x + w * .54, y + h * .84), base, (x - w, y + h * .4), left)
    _polygon(layer, (100, 202, 249, 82), shell)
    ridge = (x + w * .14, y + h * .20)
    _polygon(layer, (196, 245, 255, 75), (crown, left, ridge))
    _polygon(layer, (61, 161, 230, 75), (crown, right, base, ridge))
    for corner in (crown, left, right, base):
        _line(layer, (205, 246, 255, 145), corner, ridge)
    _polygon(layer, (220, 250, 255, 210), shell, 2)


_ICE_SHELL_OPACITY = 156


@lru_cache(maxsize=16)
def _ice_shell_art(w, h, logical, pixels, image):
    if image is not None:
        art = pygame.transform.smoothscale(image, pixels)
        art.set_alpha(_ICE_SHELL_OPACITY)
        return art
    art = pygame.Surface(pixels, pygame.SRCALPHA)
    _draw_ice_shell(RenderSurface(art, logical, pixels, (0, 0)), w, h)
    return art


def draw_ice_status(surf, x, y, width, height, now, *, frozen, frozen_until, snowflake_until=0):
    """Draw the same faceted ice shell and thaw particles on players and enemies."""
    w, h = width * .70, height * .70
    if frozen or now < snowflake_until:
        if not isinstance(surf, RenderSurface):
            surf = RenderSurface(surf, surf.get_size(), surf.get_size(), (0, 0))
        center = x, y - (h if frozen else height / 2) - 12
        if not skill_sprite(surf, 'snowflake', center, (20, 20)):
            art = _snowflake_art(surf.length(20))
            surf.blit_pixels(art, art.get_rect(center=surf.point(center)).topleft)
    if frozen:
        size = math.ceil(w * 2) + 4, math.ceil(h * 2) + 4
        pixels = surf.length(size[0]), surf.length(size[1])
        position = (round(x - w - 2), round(y - h - 2))
        image = skill_image('frozen-shell')
        # Limit cached shells to 8 MiB in total. Large 4K bosses use scratch space.
        if pixels[0] * pixels[1] <= 128 * 1024:
            surf.blit_pixels(_ice_shell_art(w, h, size, pixels, image), surf.point(position))
        elif image is not None:
            draw_sprite(surf, image, (x, y), size, opacity=_ICE_SHELL_OPACITY)
        else:
            layer = effect_layer(surf, size)
            _draw_ice_shell(layer, w, h)
            blit_effect(surf, layer, position)
    elif frozen_until and 0 <= now - frozen_until < 420:
        t = (now - frozen_until) / 420
        alpha = round(235 * (1 - t))
        extent = round((w + 20 * t) * 2), round((h + 20 * t) * 2)
        if skill_sprite(surf, 'thaw-shards', (x, y + 20 * t * t), extent, opacity=alpha):
            return
        for i in range(8):
            angle = i * math.tau / 8
            px = x + math.cos(angle) * (w + 22 * t)
            py = y + math.sin(angle) * (h + 22 * t) + 20 * t * t
            size = 3 + i % 3
            shard = ((px - size, py + size), (px + size, py + size * .45), (px, py - size))
            _polygon(surf, (121, 210, 250, alpha), shard)
            _line(surf, (225, 249, 255, alpha), shard[0], shard[2])


class Bullet:
    def __init__(self, x, y, wdef, weapon_key, character=None, angle=0):
        self.x = x
        self.y = y
        self.speed = wdef.speed * 0.8
        self.angle = angle
        self.weapon_name = weapon_key
        self.character = character
        self.damage = 1.0
        self.gift_kind = None
        self.hit_targets = set()
        self.radius = 10
        if weapon_key == 'sniper' or (weapon_key == 'shotgun' and abs(angle) <= 6):
            self.radius = 13
        if weapon_key == 'shotgun' and abs(angle) <= 6:
            self.color = (255, 55, 45)
        elif weapon_key == 'sniper':
            self.color = (190, 95, 255)
        elif weapon_key == 'rifle':
            self.color = (95, 175, 255)
        elif weapon_key == 'shotgun':
            self.color = (255, 166, 52)
        else:
            self.color = (255, 230, 40)
        self.spawn_time = config.game_ticks()
        self.max_lifetime = 3000

    def rect(self):
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius),
                           self.radius * 2, self.radius * 2)

    def update(self):
        rad = math.radians(self.angle)
        self.x += math.sin(rad) * self.speed
        self.y -= math.cos(rad) * self.speed
        sub = getattr(self, 'sniper_submissile', False)
        if sub or getattr(self, 'sniper_missile', False):
            if not hasattr(self, 'sniper_trail'):
                self.sniper_trail = []
            rear = 15 if sub else 30
            self.sniper_trail.append((round(self.x - math.sin(rad) * rear),
                                      round(self.y + math.cos(rad) * rear)))
            limit = 17 if sub else 23
            if len(self.sniper_trail) > limit:
                del self.sniper_trail[0]

    def is_offscreen(self):
        return (config.game_ticks() - self.spawn_time >= self.max_lifetime or
                self.y < -20 or self.y > config.SCREEN_HEIGHT + 20 or
                self.x < -20 or self.x > config.SCREEN_WIDTH + 20)

    def draw(self, surf):
        rad = math.radians(self.angle)
        dx, dy = -math.sin(rad), math.cos(rad)
        head = (int(self.x), int(self.y))
        if getattr(self, 'sniper_missile', False) or getattr(self, 'sniper_submissile', False):
            child = getattr(self, 'sniper_submissile', False)
            draw_sniper_wake(surf, getattr(self, 'sniper_trail', ()), child)
            size = (54, 18) if child else (108, 36)
            high_res = isinstance(surf, RenderSurface)
            pixel_length = surf.length if high_res else round
            size = tuple(pixel_length(length * 0.7) for length in size)
            image = image_asset('effects/sniper_upgrade_missile.png', size)
            if image is not None:
                rotated = pygame.transform.rotozoom(image, 90 - self.angle, 1)
                if high_res:
                    surf.blit_pixels(rotated, rotated.get_rect(center=surf.point(head)))
                else:
                    surf.blit(rotated, rotated.get_rect(center=head))
                return
        if self.gift_kind and not getattr(self, 'rifle_explosive', False):
            now = config.game_ticks()
            color = (255, 105, 35) if self.gift_kind == 'fire' else (65, 155, 255)
            core = (255, 235, 150) if self.gift_kind == 'fire' else (188, 237, 255)
            gr = max(3, self.radius) * 2
            _circle(surf, (*color, 44), head, gr + 4)
            for distance, alpha in ((gr * 3, 65), (gr * 2, 120), (gr, 195)):
                _circle(surf, (*color, alpha), (int(self.x + dx * distance),
                        int(self.y + dy * distance)), gr)
            if self.gift_kind == 'fire':
                reach = gr * 1.8 + math.sin(now * 0.02) * 2
                flame = [
                    (self.x + dx * gr - dy * gr * 0.7, self.y + dy * gr + dx * gr * 0.7),
                    (self.x + dx * reach, self.y + dy * reach),
                    (self.x + dx * gr + dy * gr * 0.7, self.y + dy * gr - dx * gr * 0.7),
                ]
                _polygon(surf, (255, 185, 40, 220), flame)
            else:
                for a in range(0, 360, 60):
                    rad = math.radians(a + now * 0.15)
                    _line(surf, (150, 222, 255, 210), head,
                          (self.x + math.sin(rad) * (gr + 3),
                           self.y + math.cos(rad) * (gr + 3)), 1)
            _circle(surf, color, head, gr + 2)
            _circle(surf, core, (head[0] - 1, head[1] - 1), max(2, gr // 2))
            return
        scale = 3 if getattr(self, 'rifle_explosive', False) else 1
        core = max(3, round(self.radius / scale * 0.65)) * scale
        length = {'rifle': 19, 'sniper': 22}.get(self.weapon_name, 13)
        length *= scale
        for fraction, alpha, radius in ((1, 55, core - 3 * scale), (0.7, 100, core - 2 * scale), (0.4, 160, core - scale)):
            trail = (int(self.x + dx * length * fraction), int(self.y + dy * length * fraction))
            _circle(surf, (*self.color, alpha), trail, radius)
        _circle(surf, self.color, head, core)
        _circle(surf, (255, 248, 232), (head[0] - 2 * scale, head[1] - 2 * scale), 2 * scale)

class Coin:
    def __init__(self, x, y, value):
        self.x = x
        self.y = y
        self.value = value
        self.speed = 2
        self.surface = make_coin_surface()
        self.radius = 12

    def rect(self):
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius),
                           self.radius * 2, self.radius * 2)

    def update(self):
        self.y += self.speed

    def is_offscreen(self):
        return self.y > config.GAME_AREA_BOTTOM + 20

    def draw(self, surf):
        # 金币辉光
        _circle(surf, (255, 215, 0, 40), (int(self.x), int(self.y)), self.radius + 4)
        _circle(surf, (255, 235, 80, 30), (int(self.x), int(self.y)), self.radius + 2)
        position = (int(self.x - self.radius), int(self.y - self.radius))
        if isinstance(surf, RenderSurface):
            source = image_asset('ui/coin.png') or self.surface
            surf.blit(source, position, logical_size=self.surface.get_size(), static=True)
        else:
            surf.blit(self.surface, position)
        phase = config.game_ticks() % 1400
        if phase < 240:
            glint = (self.x - 7 + phase * 14 / 240, self.y - 6)
            _line(surf, (255, 249, 192, 205), glint, (glint[0] - 2, glint[1] + 5), 2)


@lru_cache(maxsize=12)
def _gift_boat_frame(art, facing):
    return pygame.transform.flip(art, True, False) if facing < 0 else art


class GiftBoat:
    APPROACH_MS = 2000
    TURN_MS = 100
    EXIT_MS = 1500
    WIDTH, HEIGHT = 136, 108

    def __init__(self, now):
        self.started_at = now
        self.entry_side = random.choice((-1, 1))
        self.delivery_fraction = 0.5 + random.uniform(0.06, 0.28) * (
            self.entry_side if random.random() < 0.75 else -self.entry_side)
        self.released = False
        self.advance(now)

    def delivery_point(self):
        left, right = config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT
        return left + (right - left) * self.delivery_fraction, min(104, config.GAME_AREA_BOTTOM * 0.16)

    def advance(self, now):
        age = now - self.started_at
        x, y = self.delivery_point()
        departure = age - self.APPROACH_MS - self.TURN_MS
        if departure >= 0:
            self.facing = -1 if x <= config.SCREEN_WIDTH / 2 else 1
            edge = -self.WIDTH / 2 if self.facing < 0 else config.SCREEN_WIDTH + self.WIDTH / 2
            t = min(1, departure / self.EXIT_MS)
            self.x = x + (edge - x) * t * (0.65 + 0.35 * t)
            self.y = y + 22 * t
        else:
            self.facing = -self.entry_side
            start_x = config.SCREEN_WIDTH * (0.07 if self.entry_side < 0 else 0.93)
            t = min(1, age / self.APPROACH_MS)
            self.x = start_x + (x - start_x) * t * (2 - t)
            self.y = -60 + (y + 60) * t * (2 - t)
        stroke = departure / 54 if departure >= 0 else age / 82
        self.frame = (0, 1, 2, 1)[int(stroke) % 4]
        return departure >= self.EXIT_MS

    def release(self, now):
        if self.released or now < self.started_at + self.APPROACH_MS:
            return None
        self.released = True
        x, y = self.delivery_point()
        toward_center = 1 if x <= config.SCREEN_WIDTH / 2 else -1
        return GiftBox(x + toward_center * 18, y=y + 28, toss=toward_center)

    def draw(self, surf):
        y = self.y + math.sin(self.frame * math.pi / 2) * 2
        size = (self.WIDTH, self.HEIGHT)
        position = (round(self.x - self.WIDTH / 2), round(y - self.HEIGHT / 2))
        art = image_asset(f'effects/gift_boat_front_{self.frame}.png')
        if art is None:
            Draw.ellipse(surf, (142, 83, 43), (position[0] + 20, round(y), 96, 27))
            return
        art = _gift_boat_frame(art, self.facing)
        if isinstance(surf, RenderSurface):
            surf.blit(art, position, logical_size=size, static=True)
        else:
            surf.blit(scale_surface_cached(art, size), position)


class GiftBox:
    SIZE = 54
    TOSS_STEPS = 24

    def __init__(self, x=None, *, y=None, toss=0):
        self.radius = self.SIZE // 2
        if x is None:
            min_x = max(50, config.GAME_AREA_LEFT + self.radius)
            max_x = min(config.SCREEN_WIDTH - 50, config.GAME_AREA_RIGHT - self.radius)
            self.x = random.uniform(min_x, max_x)
        else:
            self.x = x
        self.y = -self.SIZE if y is None else y
        self.speed = 1.7
        self.toss = toss
        self.toss_steps = 0
        self.kind = random.choice(('lightning', 'fire', 'ice', 'heal', 'haste'))
        self.breath_start_time = config.game_ticks()
        self.font = config.make_font(18, bold=True)

    def rect(self):
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius),
                           self.radius * 2, self.radius * 2)

    def is_tossing(self):
        return bool(self.toss) and self.toss_steps < self.TOSS_STEPS

    def update(self):
        self.y += self.speed
        if self.is_tossing():
            previous = self.toss_steps / self.TOSS_STEPS
            self.toss_steps += 1
            progress = self.toss_steps / self.TOSS_STEPS
            self.x += self.toss * 3.2 * (1 - progress)
            # A brief upward flick blends back into the regular fall speed.
            self.y += 120 * (previous * (1 - previous) ** 2 - progress * (1 - progress) ** 2)

    def is_offscreen(self):
        return self.y > config.GAME_AREA_BOTTOM + self.radius

    def draw(self, surf):
        now = config.game_ticks()
        pulse = 1.0 + 0.08 * math.sin((now - self.breath_start_time) * 0.008)
        r = int(self.radius * pulse)
        x = int(self.x - r)
        y = int(self.y - r)
        draw_glow(surf, (round(self.x), round(self.y)), r + 9, (255, 191, 83), 115)
        art = image_asset('ui/gift_box.png')
        if art is not None:
            scale = 2 * r / max(art.get_size())
            size = tuple(round(length * scale) for length in art.get_size())
            position = (round(self.x - size[0] / 2), round(self.y - size[1] / 2))
            if isinstance(surf, RenderSurface):
                surf.blit(art, position, logical_size=size, static=True)
            else:
                surf.blit(scale_surface_cached(art, size), position)
            return
        _rect(surf, (190, 45, 55), (x, y, r * 2, r * 2), border_radius=8)
        _rect(surf, (255, 215, 70), (x + r - 4, y, 8, r * 2), border_radius=3)
        _rect(surf, (255, 215, 70), (x, y + r - 4, r * 2, 8), border_radius=3)
        _rect(surf, (255, 245, 165, 120), (x + 4, y + 4, r * 2 - 8, r - 5), border_radius=5, width=1)
        blit_label(surf, self.font, '?', (255, 255, 255), (int(self.x), int(self.y)), 18, bold=True)


# Cosmetic detail must not advance the RNG used for enemy spawns and rewards.
_effect_random = random.Random()


class Particle:
    def __init__(self, x, y, color, count=8):
        self.particles = []
        for _ in range(count):
            angle = _effect_random.uniform(0, math.tau)
            speed = _effect_random.uniform(1, 4)
            self.particles.append({
                'x': x, 'y': y,
                'vx': math.cos(angle) * speed,
                'vy': math.sin(angle) * speed - 2,
                'life': _effect_random.uniform(10, 25),
                'max_life': 25,
                'color': color,
                'size': _effect_random.uniform(2, 5),
            })

    def update(self):
        for p in self.particles[:]:
            p['x'] += p['vx']
            p['y'] += p['vy']
            p['vy'] += 0.1
            p['life'] -= 1
            if p['life'] <= 0:
                self.particles.remove(p)

    def is_dead(self):
        return len(self.particles) == 0

    def draw(self, surf, *, visual_scale=1):
        for p in self.particles:
            alpha = int(255 * (p['life'] / p['max_life']))
            c = (*p['color'][:3], max(0, alpha))
            _circle(surf, c, (p['x'], p['y']), p['size'] * visual_scale)


class DefeatBurst:
    """Reconstruct the same scattering pattern on every client from a single event."""
    COLORS = {'sonar': (54, 236, 220), 'ice': (108, 200, 255), 'gold': (255, 177, 57)}
    GOLDEN_ANGLE = math.pi * (3 - math.sqrt(5))

    def __init__(self, x, y, *, heavy=False, boss=False, frozen=False, sonar=False, compact=False):
        self.x, self.y = round(x), round(y)
        self.age = 0
        self.life = 53 if boss else 40 if heavy else 34
        self.radius = 137 if boss else 87 if heavy else 63
        self.count = 100 if boss else 61 if heavy else 42
        if compact and not boss:
            self.count = 16 if heavy else 12
            self.radius = round(self.radius * .77)
        self.kind = 'sonar' if sonar else 'ice' if frozen else 'gold'

    def update(self):
        self.age += 1

    def is_dead(self):
        return self.age >= self.life

    def draw(self, surface):
        t = self.age / self.life
        if t >= 1:
            return
        tint = self.COLORS[self.kind]
        pad = self.radius + 12
        layer = effect_layer(surface, (2 * pad + 1, 2 * pad + 1))
        center = (pad, pad)
        # Water drag slows the first shock front while the bubbles keep rising.
        spread = 1 - (1 - t) ** 5
        flash = max(0, 1 - t * 2.5)
        if flash:
            draw_glow(layer, center, self.radius, tint, round(255 * flash))
            draw_glow(layer, center, 23, (255, 255, 242), round(255 * flash))
        if self.kind == 'gold' and t < .7 and self.count > 16:
            size = self.radius * (.54 + 1.54 * spread)
            skill_sprite(layer, 'defeat-splash', center, (size, size),
                         opacity=round(255 * min(1, (.7 - t) * 2.6)))
        if self.kind == 'ice' and t < .65:
            size = self.radius * (1 + .9 * spread)
            skill_sprite(layer, 'thaw-shards', center, (size, size), opacity=round(255 * (1 - t / .65)))

        phase = self.x * .071 + self.y * .047
        for index in range(self.count):
            angle = phase + index * self.GOLDEN_ANGLE
            dx, dy = math.cos(angle), math.sin(angle)
            variation = (index * 37 % 83) / 83
            distance = self.radius * (.28 + .68 * variation) * spread
            x, y = pad + dx * distance, pad + dy * distance
            if index % 5 == 0:
                x += math.sin(angle + t * 8) * 4
                y = pad + dy * distance * .57 - t * t * self.radius * .47
                draw_bubble(layer, (x, y), 3 + variation * 4, tint,
                            round(235 * min(1, (1 - t) * 2)))
                continue

            fade = max(0, 1 - t / (.46 + .5 * variation))
            if not fade:
                continue
            alpha = round(255 * min(1, fade * 2))
            y += t * t * 13
            if index % 4 == 0:
                size = (2 + 4 * variation) * fade
                draw_glow(layer, (x, y), 10, tint, alpha)
                Draw.polygon(layer, (255, 255, 243, alpha),
                             [(x, y - size * 1.6), (x + 1, y - 1), (x + size, y), (x + 1, y + 1),
                              (x, y + size * 1.6), (x - 1, y + 1), (x - size, y), (x - 1, y - 1)])
            elif index % 3 == 0:
                length = self.radius * .23 * fade
                Draw.line(layer, (*tint, alpha), (x - dx * length, y - dy * length), (x, y), 2)
                Draw.circle(layer, (255, 254, 230, alpha), (x, y), 1)
            else:
                color = tint if index % 2 else (177, 250, 255)
                Draw.circle(layer, (*color, alpha), (x, y), 1 + round(1.5 * variation * fade))
        blit_effect(surface, layer, (self.x - pad, self.y - pad))


class Explosion:
    def __init__(self, x, y, color=(255, 180, 60), count=18, *, heavy=True, element=None):
        self.heavy = heavy
        self.element = element
        self.x = x
        self.y = y
        self.age = 0
        self.life = 26
        self.color = color
        self.sparks = []
        for _ in range(count):
            angle = _effect_random.uniform(0, math.tau)
            speed = _effect_random.uniform(2.0, 6.5)
            self.sparks.append({
                'x': x,
                'y': y,
                'vx': math.cos(angle) * speed,
                'vy': math.sin(angle) * speed,
                'size': _effect_random.uniform(2, 5),
            })

    def update(self):
        self.age += 1
        for s in self.sparks:
            s['x'] += s['vx']
            s['y'] += s['vy']
            s['vx'] *= 0.92
            s['vy'] = s['vy'] * 0.92 + 0.04

    def is_dead(self):
        return self.age >= self.life

    def draw(self, surf):
        t = self.age / self.life
        if self.element == 'sniper_plasma':
            draw_sniper_blast(surf, (self.x, self.y), self.shockwave_radius, t, self.sparks)
            return
        if self.element == 'torpedo':
            draw_torpedo_blast(surf, (self.x, self.y), self.shockwave_radius, t, self.sparks)
            return
        if self.element in ('sonar_break', 'sonar_hit'):
            draw_sonar_impact(surf, (self.x, self.y), t, self.sparks, boss=self.element == 'sonar_hit')
            return
        if self.element == 'fire_shield':
            draw_player_impact(surf, (self.x, self.y), t, self.color)
            return
        if self.element == 'fire' and (reach := getattr(self, 'shockwave_radius', 0)):
            diameter = 18 + (reach * 2 - 18) * min(1, t * 1.7)
            if skill_sprite(surf, 'fire-impact', (self.x, self.y), (diameter, diameter),
                            opacity=round(255 * (1 - t) ** .8)):
                return
        if self.element in ('minion_bomb', 'minion_fire', 'pearl'):
            radius = self.shockwave_radius if self.element == 'minion_bomb' else 33
            draw_minion_burst(surf, (self.x, self.y), radius, self.color, t,
                              sparks=4 if self.element == 'pearl' else 10)
            if self.element != 'pearl':
                diameter = radius * (.75 + 1.15 * min(1, t * 1.8))
                skill_sprite(surf, 'fire-impact', (self.x, self.y), (diameter, diameter),
                             opacity=round(250 * (1 - t) ** 2))
            return
        alpha = max(0, int(210 * (1 - t)))
        if self.element == 'magnetic_storm':
            self._draw_magnetic_blast(surf, t)
        elif self.heavy:
            shockwave_radius = getattr(self, 'shockwave_radius', None)
            radius = int(10 + ((shockwave_radius or 44) - 10) * t)
            draw_glow(surf, (round(self.x), round(self.y)), 38, self.color, alpha)
            _circle(surf, (255, 244, 209, alpha // 3), (self.x, self.y), max(3, radius - 6), 1)
            _circle(surf, (*self.color[:3], alpha // 2), (self.x, self.y), radius, 3)
        core_color = (255, 247, 218, alpha)
        if self.age < 5:
            reach = (16 if self.heavy else 9) + 2 * self.age
            flash = (255, 248, 225, 245 - 42 * self.age)
            _line(surf, flash, (self.x - reach, self.y), (self.x + reach, self.y), 2)
            _line(surf, flash, (self.x, self.y - reach), (self.x, self.y + reach), 2)
            if self.heavy:
                _circle(surf, flash, (self.x, self.y), 7 + 3 * self.age, 2)
        _circle(surf, core_color, (self.x, self.y), max(2, int(9 * (1 - t))))
        if self.element == 'water':
            radius = 8 + round(t * 25)
            for offset in (0, 6):
                _ellipse(surf, (119, 226, 255, alpha), (self.x - radius - offset,
                         self.y - radius / 2 - offset / 2, 2 * (radius + offset), radius + offset), 2)
        elif self.element == 'radiation':
            radius = 10 + round(t * 22)
            for index in range(3):
                start = index * math.tau / 3 + t
                Draw.arc(surf, (193, 255, 103, alpha),
                         pygame.Rect(self.x - radius, self.y - radius, 2 * radius, 2 * radius),
                         start, start + 1.2, 3)
        for s in self.sparks:
            size = max(1, int(s['size'] * (1 - t)))
            x, y = s['x'], s['y']
            if self.element == 'ice':
                _polygon(surf, (170, 233, 255, alpha), ((x, y - size * 2), (x + size, y),
                         (x, y + size * 2), (x - size, y)))
            elif self.element == 'fire':
                _line(surf, (255, 129 + size * 20, 58, alpha), (x, y),
                      (x - s['vx'], y - s['vy'] + size * 2), size)
            else:
                _circle(surf, (*self.color[:3], alpha), (x, y), size)

    def _draw_magnetic_blast(self, surf, progress):
        radius = round(self.shockwave_radius)
        pad = radius + 5
        layer = effect_layer(surf, (2 * pad + 1, 2 * pad + 1))
        center = pad, pad
        alpha = round(248 * (1 - progress) ** 1.3)
        wave = round(radius * (.33 + .67 * min(1, progress * 1.65)))
        flash = round(alpha * max(0, 1 - progress * 3))
        Draw.circle(layer, (130, 82, 238, alpha // 5), center, wave)
        Draw.circle(layer, (171, 113, 248, alpha // 2), center, radius, 2)
        Draw.circle(layer, (186, 134, 255, alpha), center, wave, 7)
        Draw.circle(layer, (245, 226, 255, alpha), center, wave, 2)
        draw_glow(layer, center, 52, (220, 156, 255), flash)
        Draw.circle(layer, (255, 239, 252, flash), center, round(13 + 28 * progress))
        for index in range(10):
            direction = index * math.tau / 10 + .22
            dx, dy = math.cos(direction), math.sin(direction)
            length = wave * (.68 + .12 * (index % 3))
            tail = length * (.52 + .28 * progress)
            Draw.line(layer, (229, 203, 255, alpha), (pad + dx * tail, pad + dy * tail),
                      (pad + dx * length, pad + dy * length), 2)
        blit_effect(surf, layer, (self.x - pad, self.y - pad))


# ═══════════════════════════════════════════════════════════════════════════════
#  FireWall — 扩大范围，居中放置
# ═══════════════════════════════════════════════════════════════════════════════

FULL_IMPACT_LIMIT = 6  # Concurrent explosions before reducing secondary debris.


def add_hit_effect(explosions, particles, x, y, color, heavy=False, *, element=None):
    if len(explosions) >= FULL_IMPACT_LIMIT:
        explosions.append(Explosion(x, y, color, 4 if heavy else 2, heavy=heavy, element=element))
        return
    explosions.append(Explosion(x, y, color, 14 if heavy else 10, heavy=heavy, element=element))
    particles.append(Particle(x, y, color, 18 if heavy else 12))
    particles.append(Particle(x, y, (255, 255, 255), 6 if heavy else 4))


def add_defeat_effect(explosions, particles, x, y, *, heavy=False, frozen=False):
    if len(explosions) >= FULL_IMPACT_LIMIT:
        color = (137, 220, 255) if frozen else (255, 185, 70)
        explosions.append(Explosion(x, y, color, 6 if heavy else 4, element='ice' if frozen else None))
        return
    if frozen:
        explosions.append(Explosion(x, y, (137, 220, 255), 28 if heavy else 18, element='ice'))
        return
    explosions.append(Explosion(x, y, (255, 185, 70), 28 if heavy else 18))
    particles.append(Particle(x, y, (255, 200, 50) if heavy else (255, 255, 100), 22 if heavy else 14))
    explosions.append(Explosion(x, y, (255, 245, 170), 14 if heavy else 9))
    particles.append(Particle(x, y, (255, 90, 40) if heavy else (255, 130, 50), 12 if heavy else 8))
    particles.append(Particle(x + random.randint(-6, 6), y + random.randint(-6, 6), (255, 255, 255), 7 if heavy else 4))


class FireWall:
    def __init__(self, x, y, lifetime=5000):
        self.x = x
        self.y = y
        self.w = 200
        self.h = 60
        self.speed = 0
        self.lifetime = lifetime
        self.spawn_time = config.game_ticks()
        self.last_damage_time = 0

    def update(self):
        self.y -= self.speed

    def rect(self):
        return pygame.Rect(int(self.x - self.w // 2), int(self.y - self.h), self.w, self.h)

    def is_expired(self):
        return config.game_ticks() - self.spawn_time >= self.lifetime

    def can_damage(self, now):
        if now - self.last_damage_time >= 500:
            self.last_damage_time = now
            return True
        return False

    def draw(self, surf):
        now = config.game_ticks()
        rise = self.h + 8 - round(3 + 3 * math.sin(now * .013))
        if skill_sprite(surf, 'fire-wall', (self.x, self.y - rise / 2), (self.w, rise)):
            return
        rx = int(self.x - self.w // 2)
        ry = int(self.y - self.h / 2 - 16)
        _rect(surf, (255, 89, 25, 65), (rx - 3, ry - 5, self.w + 6, 40), border_radius=6)
        _rect(surf, (255, 171, 63), (rx, ry, self.w, 32), border_radius=4)
        for row, offset in enumerate((0, -16)):
            for x in range(offset, self.w, 32):
                left, right = max(0, x), min(self.w, x + 30)
                top = ry + 2 + row * 15
                shade = int(24 * math.sin(now * 0.012 + x))
                _rect(surf, (176 + shade, 49, 26), (rx + left, top, right - left, 13), border_radius=2)
                _line(surf, (255, 128, 47), (rx + left + 1, top), (rx + right - 2, top))
        for i in range(9):
            x = rx + 11 + i * 22
            lift = 6 + 5 * math.sin(now * 0.016 + i * 2.1)
            _polygon(surf, (255, 175, 45, 195), ((x - 5, ry + 1), (x + 2, ry - lift), (x + 5, ry + 1)))


# ═══════════════════════════════════════════════════════════════════════════════
#  IceFloor — 新行为：向上移动的冰墙，碰到敌人后范围冰冻
# ═══════════════════════════════════════════════════════════════════════════════

class IceFloor:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.w = config.SCREEN_WIDTH // 3
        self.h = 92
        self.speed = 3.5
        self.alive = True
        self.freeze_radius = 60  # 碰到敌人后冰冻范围
        self.gaps = []
        self.hits_left = 5

    def update(self):
        self.y -= self.speed

    def rect(self):
        return pygame.Rect(int(self.x - self.w // 2), int(self.y - self.h // 2), self.w, self.h)

    def is_offscreen(self):
        return self.y < -self.h

    def collides(self, entity):
        if not self.alive:
            return False
        er = entity.rect()
        if not self.rect().colliderect(er):
            return False
        hit_x = entity.x
        return not any(abs(hit_x - gx) <= gr for gx, gr in self.gaps)

    def hit(self, x):
        """半月冰刃被怪物咬出缺口，但整体继续存在。"""
        self.gaps.append((x, 34))
        if len(self.gaps) > 8:
            self.gaps.pop(0)
        self.hits_left -= 1
        if self.hits_left <= 0:
            self.alive = False

    def block_projectile(self, projectile):
        if not self.alive:
            return False
        projectile_rect = getattr(projectile, 'block_rect', None)
        projectile_rect = projectile_rect() if projectile_rect else projectile.rect()
        if not self.rect().colliderect(projectile_rect):
            return False
        if not getattr(projectile, 'big_fireball', False) and any(abs(projectile.x - gx) + getattr(projectile, 'r', 0) <= gr for gx, gr in self.gaps):
            return False
        self.hit(projectile.x)
        return True

    def draw(self, surf):
        if skill_wall(surf, 'ice-wall', self.rect(), self.gaps):
            return
        heights = (20, 35, 24, 44, 30, 50, 35, 44, 23, 37, 49, 27, 34)
        count = len(heights)
        for i, height in enumerate(heights):
            t = 2 * i / (count - 1) - 1
            x = self.x + t * (self.w / 2 - 13)
            if any(abs(x - gx) <= gr for gx, gr in self.gaps):
                continue
            y = self.y + 36 * t * t
            width = self.w / count * 0.72
            tip = (x + t * 13, y - height)
            base = (x - t * 6, y + 12)
            left, right = (x - width, y - 1), (x + width, y - 9)
            ridge = (x, y - height * 0.35)
            _polygon(surf, (26, 77, 151), (tip, right, base, left))
            _polygon(surf, (52, 147, 219), (tip, ridge, base, left))
            _polygon(surf, (155, 227, 250), (tip, left, ridge))
            _polygon(surf, (86, 179, 234), (tip, ridge, right))
            highlight = (tip[0] * 0.35 + left[0] * 0.65, tip[1] * 0.35 + left[1] * 0.65)
            _line(surf, (231, 251, 255), tip, highlight, 2)
            _line(surf, (94, 188, 244), left, base)


# ═══════════════════════════════════════════════════════════════════════════════
#  SkillProjectile — 火球穿透、冰球保持
# ═══════════════════════════════════════════════════════════════════════════════

class SkillProjectile:
    def __init__(self, x, y, angle, speed, ptype, piercing=False, owner=None, skill_type=None):
        self.x = x
        self.y = y
        self.angle = angle
        self.speed = speed
        self.ptype = ptype
        self.piercing = piercing
        self.r = {'fireball': 28, 'grenade': 12, 'fire_rocket': 8}.get(ptype, 18)
        self.lifetime = 900 if ptype == 'grenade' else 2500
        self.spawn_time = config.game_ticks()
        self.alive = True
        self.damage = config.SKILL_DAMAGE.get(ptype, 1.0)
        self.hit_targets = set()
        self.owner = owner
        self.skill_type = skill_type
        self.combat_credit = attack_credit(owner, owner.character) if owner is not None else None

    def update(self):
        rad = math.radians(self.angle)
        self.x += math.sin(rad) * self.speed
        self.y -= math.cos(rad) * self.speed
        if config.game_ticks() - self.spawn_time >= self.lifetime:
            self.alive = False

    def rect(self):
        return pygame.Rect(int(self.x - self.r), int(self.y - self.r), self.r * 2, self.r * 2)

    def is_offscreen(self):
        return (self.y < -30 or self.y > config.SCREEN_HEIGHT + 30 or
                self.x < -30 or self.x > config.SCREEN_WIDTH + 30)

    def draw(self, surf):
        center = self.x, self.y
        if self.ptype == 'fire_rocket':
            if skill_sprite(surf, 'fire-rocket', center, (22, 86), angle=-self.angle):
                return
        elif self.ptype in ('fireball', 'ice_ball'):
            fire = self.ptype == 'fireball'
            image = skill_image('fireball' if fire else 'ice-orb')
            if image is not None:
                diameter = 40 if fire else self.r * 2 + 4
                core = (255, 206, 113) if fire else (181, 236, 255)
                # Keep the impact point solid as the texture's translucent rim rotates.
                Draw.circle(surf, core, center, diameter // 8)
                angle = config.game_ticks() // 65 % 40 * 9
                draw_sprite(surf, image, center, (diameter, diameter), angle=angle)
                return
        if self.ptype == 'fireball':
            radius = 19
            # 外圈光晕
            for i in range(4, 0, -1):
                _circle(surf, (255, 100, 20, 25 - i * 5), (int(self.x), int(self.y)), radius + i)
            _circle(surf, (255, 60, 10), (int(self.x), int(self.y)), radius)
            _circle(surf, (255, 140, 30), (int(self.x), int(self.y)), radius - 3)
            _circle(surf, (255, 200, 80), (int(self.x), int(self.y)), radius - 6)
            _circle(surf, (255, 255, 200), (int(self.x) - 3, int(self.y) - 3), radius // 4)
            # 旋转纹理
            now = config.game_ticks()
            for a in range(0, 360, 72):
                rad = math.radians(a + now * 0.1)
                ex = self.x + math.sin(rad) * (radius * 0.6)
                ey = self.y - math.cos(rad) * (radius * 0.6)
                _circle(surf, (255, 228, 105), (ex, ey), 3)
        elif self.ptype == 'fire_rocket':
            angle = math.radians(self.angle)
            dx, dy = math.sin(angle), -math.cos(angle)
            nx, ny = -dy, dx
            nose = (self.x + dx * 35, self.y + dy * 35)
            left = (self.x - dx * 22 + nx * 10, self.y - dy * 22 + ny * 10)
            right = (self.x - dx * 22 - nx * 10, self.y - dy * 22 - ny * 10)
            tail = (self.x - dx * 47, self.y - dy * 47)
            _polygon(surf, (255, 100, 25, 185), (left, tail, right))
            _polygon(surf, (255, 174, 67), (left, nose, right))
            _line(surf, (255, 245, 176), (self.x, self.y), nose, 3)
        elif self.ptype == 'grenade':
            size = (self.r * 2, self.r * 2)
            position = (int(self.x) - self.r, int(self.y) - self.r)
            sprite = image_asset('effects/fisher_grenade.png', None if isinstance(surf, RenderSurface) else size)
            if sprite is not None:
                if isinstance(surf, RenderSurface):
                    surf.blit(sprite, position, static=True, logical_size=size)
                else:
                    surf.blit(sprite, position)
                return
            _circle(surf, (40, 90, 50, 230), (int(self.x), int(self.y)), int(self.r))
            _circle(surf, (105, 145, 80, 210), (int(self.x) - 2, int(self.y) - 3), int(self.r) - 4)
            _rect(surf, (30, 45, 35, 230), (int(self.x) - 4, int(self.y) - 15, 8, 5), border_radius=2)
            _line(surf, (230, 210, 120, 180), (self.x + 3, self.y - 14), (self.x + 10, self.y - 20), 2)
        else:
            for i in range(4, 0, -1):
                _circle(surf, (80, 180, 255, 25 - i * 5), (int(self.x), int(self.y)), int(self.r) + i)
            _circle(surf, (40, 140, 255), (int(self.x), int(self.y)), int(self.r))
            _circle(surf, (100, 200, 255), (int(self.x), int(self.y)), int(self.r) - 4)
            _circle(surf, (180, 230, 255), (int(self.x), int(self.y)), int(self.r) - 8)
            _circle(surf, (230, 245, 255), (int(self.x) - 3, int(self.y) - 3), int(self.r) // 4)
            # 冰晶纹
            now = config.game_ticks()
            for a in range(0, 360, 60):
                rad = math.radians(a + now * 0.08)
                ex = self.x + math.sin(rad) * (self.r * 0.5)
                ey = self.y - math.cos(rad) * (self.r * 0.5)
                _circle(surf, (236, 250, 255), (ex, ey), 2)


# ═══════════════════════════════════════════════════════════════════════════════
#  Lightning — 闪电链特效（瞬时伤害 5 个随机敌人）
# ═══════════════════════════════════════════════════════════════════════════════

class Lightning:
    TRAVEL_MS = 55

    def __init__(self, src_x, src_y, targets, damage, *, gift=False):
        self.start_x = src_x
        self.start_y = src_y
        self.targets = targets
        self.damage = damage
        self.gift = gift
        self.lifetime = 430
        self.spawn_time = config.game_ticks()

    def is_expired(self):
        return config.game_ticks() - self.spawn_time >= self.lifetime

    def draw(self, surf, *, visual_scale=1):
        now = config.game_ticks()
        age = now - self.spawn_time
        travel = min(1, max(0, age / self.TRAVEL_MS))
        alpha = round(255 * max(0, 1 - max(0, age - self.TRAVEL_MS) / (self.lifetime - self.TRAVEL_MS)))
        for index, target in enumerate(self.targets):
            start = (self.start_x, self.start_y)
            target_point = getattr(target, 'lightning_target', None)
            tx, ty = target_point(*start) if target_point else (target.x, target.y + target.h // 2)
            end = (self.start_x + (tx - self.start_x) * travel,
                   self.start_y + (ty - self.start_y) * travel)
            width = min(23, 6 + math.dist(start, end) * .12) * visual_scale
            if not skill_strip(surf, 'lightning-chain', start, end, width, opacity=alpha):
                draw_electric_arc(surf, start, end, (255, 202, 58), alpha, now, index, 3, visual_scale=visual_scale)


# ═══════════════════════════════════════════════════════════════════════════════
#  MagneticStorm — 磁暴圈，吸附+持续伤害
# ═══════════════════════════════════════════════════════════════════════════════

class MagneticStorm:
    COLOR = (171, 115, 255)

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.radius = 105
        self.lifetime = 3000
        self.pull_duration = 1500
        self.explode_time = 2000
        self.spawn_time = config.game_ticks()
        self.last_damage_time = 0
        self.pull_speed = 3.0
        self.exploded = False

    def is_expired(self):
        return config.game_ticks() - self.spawn_time >= self.lifetime

    def can_pull(self, now):
        return now - self.spawn_time <= self.pull_duration

    def should_explode(self, now):
        return (not self.exploded) and now - self.spawn_time >= self.explode_time

    def can_damage(self, now):
        if now - self.last_damage_time >= 300:
            self.last_damage_time = now
            return True
        return False

    def pull(self, entity):
        """将实体向中心吸附。"""
        dx = self.x - entity.x
        dy = self.y - (entity.y + entity.h // 2)
        dist = math.hypot(dx, dy)
        if dist < 1:
            return
        force = self.pull_speed * min(1, self.radius / max(1, dist))
        entity.x += dx / dist * force
        entity.y += dy / dist * force

    def contains(self, entity):
        ex = entity.x
        ey = entity.y + entity.h // 2
        return math.hypot(self.x - ex, self.y - ey) < self.radius

    def contains_point(self, x, y):
        return math.hypot(self.x - x, self.y - y) < self.radius

    def contains_projectile(self, projectile):
        return math.hypot(self.x - projectile.x, self.y - projectile.y) < self.radius + getattr(projectile, 'r', 0)

    def pull_projectile(self, projectile):
        dx = self.x - projectile.x
        dy = self.y - projectile.y
        dist = math.hypot(dx, dy)
        if dist < 1:
            return
        force = self.pull_speed * 1.8 * min(1, self.radius / max(1, dist))
        projectile.x += dx / dist * force
        projectile.y += dy / dist * force

    def draw(self, surf):
        age = max(0, config.game_ticks() - self.spawn_time)
        fade = min(1, .65 + age / 400, max(0, (self.lifetime - age) / 400))
        if fade <= 0:
            return
        charge = max(0, min(1, (age - self.pull_duration) / (self.explode_time - self.pull_duration)))
        spread = .97 + .025 * math.sin(age / 130) - .12 * charge
        diameter = 4 * round(self.radius * spread / 2)
        rotation = age // 28 * 4
        radius = round(self.radius)
        pad = radius + 5
        layer = effect_layer(surf, (2 * pad + 1, 2 * pad + 1))
        center = pad, pad
        Draw.circle(layer, (49, 25, 91, round(52 * fade)), center, radius)
        if not skill_sprite(layer, 'magnetic-vortex', center, (diameter, diameter),
                            angle=-rotation % 360, opacity=round(239 * fade)):
            self._draw_spiral(layer, pad, diameter / 2, math.radians(rotation), fade)

        draw_glow(layer, center, 22, self.COLOR, round((118 + 122 * charge) * fade))
        opacity = min(1, fade * 1.25)
        self._draw_field_energy(layer, pad, age, opacity)
        Draw.circle(layer, (124, 82, 251, round((74 + 38 * charge) * opacity)), center, radius + 3, 9)
        Draw.circle(layer, (208, 186, 255, round((208 + 47 * charge) * opacity)), center, radius, 2)
        outline = (pad - radius, pad - radius, 2 * radius, 2 * radius)
        for index in range(4):
            angle = (age * .004 + index * math.tau / 4) % math.tau
            Draw.arc(layer, (237, 229, 255, round(248 * opacity)), outline, angle, angle + .34, 3)
        blit_effect(surf, layer, (self.x - pad, self.y - pad))

    def _draw_field_energy(self, layer, center, age, opacity):
        for index in range(3):
            angle = index * math.tau / 3 + age * .005
            inner = self.radius * (.20 + index * .09)
            surge = .5 + .5 * math.sin(age * .024 + index * 2.1)
            reach = self.radius * (.67 + .15 * surge)
            tip = angle + .48
            start = (center + math.cos(angle) * inner, center + math.sin(angle) * inner)
            end = (center + math.cos(tip) * reach, center + math.sin(tip) * reach)
            draw_electric_arc(layer, start, end, (147, 177, 255), round((162 + 84 * surge) * opacity),
                              age, index, thickness=2)

        for index in range(3):
            cycle, elapsed = divmod(age + index * 116, 350)
            progress = elapsed / 350
            angle = index * math.tau / 3 + cycle * 1.13 + .45
            distance = self.radius * (.35 + .09 * ((index + cycle) % 3))
            x = center + math.cos(angle) * distance
            y = center + math.sin(angle) * distance
            reach = round(7 + progress * self.radius * .18)
            alpha = round(245 * opacity * (1 - progress) ** .85)
            Draw.circle(layer, (251, 151, 228, alpha // 2), (x, y), reach)
            Draw.circle(layer, (255, 210, 243, alpha), (x, y), reach, 2)
            Draw.circle(layer, (255, 247, 232, alpha), (x, y), max(2, round(9 * (1 - progress))))
            for ray in range(6):
                direction = angle + ray * math.tau / 6
                dx, dy = math.cos(direction), math.sin(direction)
                tip = reach * (1.28 if ray % 2 else 1.02)
                Draw.line(layer, (250, 211, 255, alpha), (x + dx * reach * .68, y + dy * reach * .68),
                          (x + dx * tip, y + dy * tip), 2)

    def _draw_spiral(self, layer, center, radius, rotation, fade):
        for arm in range(3):
            angle = rotation + arm * math.tau / 3
            points = []
            for step in range(18):
                progress = step / 17
                turn = angle + 2.7 * progress
                distance = (radius - 7) * (1 - .9 * progress)
                points.append((center + math.cos(turn) * distance, center + math.sin(turn) * distance))
            Draw.lines(layer, (*self.COLOR, round(64 * fade)), False, points, 12)
            Draw.lines(layer, (*self.COLOR, round(148 * fade)), False, points, 5)
            Draw.lines(layer, (226, 196, 255, round(205 * fade)), False, points, 2)


class RadiationLaser:
    MUZZLE_COLORS = ((255, 125, 36), (229, 67, 255), (53, 225, 255), (166, 246, 51))

    def __init__(self, owner, duration=5000):
        self.owner = owner
        self.duration = duration
        self.spawn_time = config.game_ticks()
        self.last_damage_times = {}
        self.swing_power = 0.0
        self.swing_speed = 0.0
        self.last_whip_time = 0
        self.muzzle_effect = 0

    def is_expired(self, now):
        return now - self.spawn_time >= self.duration

    def beam_width(self):
        return int(Player.SIZE[0] * 0.28)

    def _swing_at(self, now):
        if not self.last_whip_time:
            return 0.0
        return self.swing_power * (1.0 - min(900, max(0, now - self.last_whip_time)) / 900.0)

    def rect(self, now=None):
        w = self.beam_width()
        bottom = int(self.owner.y - Player.SIZE[1] // 2)
        extra = int(abs(self._swing_at(config.game_ticks() if now is None else now)) + 10)
        return pygame.Rect(int(self.owner.x - w // 2 - extra), 0, w + extra * 2, max(1, bottom))

    def whip(self, now):
        interval = max(40, now - self.last_whip_time) if self.last_whip_time else 260
        impulse = max(10, min(72, int(9500 / interval)))
        # 持续按住空格（快速连续触发）：冲量减半且甩动上限降为 50%
        holding = bool(self.last_whip_time) and interval < 400
        if holding:
            impulse = max(5, int(impulse * 0.5))
        cap_power = 60 if holding else 120
        cap_speed = 0.0225 if holding else 0.045
        self.swing_power = min(cap_power, self.swing_power * 0.65 + impulse)
        self.swing_speed = min(cap_speed, self.swing_speed * 0.7 + impulse * 0.00045)
        self.last_whip_time = now

    def can_damage(self, target, now):
        key = id(target)
        if now - self.last_damage_times.get(key, 0) >= getattr(self, 'damage_interval', 120):
            self.last_damage_times[key] = now
            return True
        return False

    def push(self, target, *, player_bounds=None):
        dx = target.x - self.owner.x
        if abs(dx) < 1:
            dx = random.choice((-1, 1))
        left, right = target.horizontal_limits(player_bounds)
        min_x, max_x = max(30, left), min(config.SCREEN_WIDTH - 30, right)
        target.x = max(min_x, min(max_x, target.x + (1 if dx > 0 else -1) * 8))
        target.y = max(-target.h, target.y - 14)

    @staticmethod
    def _beam_offset(now, speed, swing, progress):
        return math.sin(now * speed + progress * 8.5) * swing * 1.1 * (1 - progress)

    @staticmethod
    def _beam_polygons(cx, base_width, height, now, speed, swing):
        edges = [([], []) for _ in range(4)]
        for y in range(0, height, 8):
            t = y / height
            center = cx + round(RadiationLaser._beam_offset(now, speed, swing, t))
            width = base_width + int(10 * (1 - t))
            widths = (width + 26, width + 6, max(6, width // 2), max(4, width // 5))
            for (left, right), span in zip(edges, widths):
                left.append((center - span // 2, y))
                right.append((center + (span - 1) // 2, y))
        return [left + right[::-1] for left, right in edges]

    @staticmethod
    @lru_cache(maxsize=16)
    def _straight_beam(cx, base_width, height):
        polygons = RadiationLaser._beam_polygons(cx, base_width, height, 0, 0, 0)
        # Keep both ends of every straight vertical run for identical rasterization.
        return [[point for i, point in enumerate(points) if i == 0 or i == len(points) - 1
                 or not (points[i - 1][0] == point[0] == points[i + 1][0])] for points in polygons]

    def draw(self, surf, *, now=None):
        now = config.game_ticks() if now is None else now
        r = self.rect(now)
        swing = self._swing_at(now)
        speed = max(0.01, self.swing_speed)
        head = (int(self.owner.x), int(self.owner.y - Player.SIZE[1] // 2))
        base_width = self.beam_width()
        glow = 218 + round(37 * (.5 + .5 * math.sin(now * .025)))
        steps = max(4, min(32, r.h // 18)) if swing else 1
        distances = (index / steps for index in range(steps + 1))
        path = [(head[0] + self._beam_offset(now, speed, swing, t), r.top + t * r.h) for t in distances]
        if draw_radiation_flow(surf, path, base_width + 26, max(0, now - self.spawn_time), opacity=glow):
            self._draw_muzzle(surf, head, now)
            return
        colors = ((150, 0, 18), (0, 135, 42), (8, 42, 170), (95, 0, 150))
        c = colors[(now // 55) % len(colors)]
        beam = effect_layer(surf, (r.w + 72, r.h))
        cx = beam.get_size()[0] // 2
        if r.h > 8:
            polygons = (self._beam_polygons(cx, base_width, r.h, now, speed, swing) if swing else
                        self._straight_beam(cx, base_width, r.h))
            for color, points in zip(((*c, 125), (20, 8, 28, 218), (*c, 235), (255, 245, 230, 220)), polygons):
                Draw.polygon(beam, color, points)
        for y in range(0, r.h, 15):
            whip_offset = round(self._beam_offset(now, speed, swing, y / r.h))
            phase = math.sin(now * 0.055 + y * 0.14)
            end_y = max(0, min(r.h - 1, y + int(phase * 16)))
            end_offset = round(self._beam_offset(now, speed, swing, end_y / r.h))
            c2 = colors[(y // 15 + now // 45) % len(colors)]
            _line(beam, (*c2, 220),
                  (cx + whip_offset - base_width // 2 - 10, y),
                  (cx + end_offset + base_width // 2 + 10, end_y), 3)
            if y % 45 == 0:
                bx = cx + whip_offset + int(math.sin(now * 0.03 + y) * (base_width * 0.6))
                _circle(beam, (*c2, 180), (bx, y), 10)
                _circle(beam, (255, 255, 255, 160), (bx, y), 3)
        blit_effect(surf, beam, (r.x - 36, r.y))
        self._draw_muzzle(surf, head, now)

    def _draw_muzzle(self, surf, head, now):
        age = max(0, now - self.spawn_time)
        pulse = 0.72 + 0.28 * math.sin(age * 0.034) ** 2
        color = self.MUZZLE_COLORS[self.muzzle_effect]
        layer = effect_layer(surf, (144, 112))
        cx, cy = 72, 72
        draw_glow(layer, (cx, cy), 32, color, round(215 * pulse))
        core = (255, 248, 231)
        _polygon(layer, (*color, 215), ((cx, cy + 9), (cx - 11, cy - 2),
                 (cx, cy - 22 * pulse), (cx + 11, cy - 2)))
        _polygon(layer, core, ((cx, cy + 5), (cx - 5, cy - 2),
                 (cx, cy - 14 * pulse), (cx + 5, cy - 2)))

        scale = _mobile_entity_scale()
        y = round(cy + Player.SIZE[1] / 2 - 27 * scale)
        for side in (-1, 1):
            x = round(cx + side * 21 * scale)
            draw_glow(layer, (x, y), 20, color, round(230 * pulse))
            if self.muzzle_effect == 0:
                tip = (x + side * 13, y - 32 * pulse)
                _polygon(layer, color, ((x - 5, y + 2), (x - side * 5, y - 18),
                         (x + side * 5, y - 14), tip, (x + side * 16, y - 11), (x + 5, y + 2)))
                _polygon(layer, core, ((x - 3, y), tip, (x + 3, y - 6)))
            elif self.muzzle_effect == 1:
                focus = (cx, cy - 14)
                _line(layer, (*color, 210), (x, y), focus, round(7 * pulse))
                _line(layer, core, (x, y), focus, 2)
            elif self.muzzle_effect == 2:
                draw_electric_arc(layer, (x, y), (cx, cy - 22), color, 230, age, side)
                draw_electric_arc(layer, (x, y), (x + side * 16, y - 33), color, 160, age, side + 5)
            else:
                for i in range(3):
                    phase = (age / 430 + i / 3) % 1
                    radius = 4 + 10 * phase
                    _ellipse(layer, (*color, round(220 * (1 - phase))),
                             (x - radius, y - phase * 32 - 3, radius * 2, 6), 2)
            _circle(layer, core, (x, y), 3)
            for i in range(5):
                phase = (age / (220 + 37 * i) + i / 5) % 1
                px = x + side * (7 + 4 * i) * phase
                py = y - (19 + i * 7) * phase
                spark = (*color, round(235 * (1 - phase)))
                if self.muzzle_effect == 3:
                    _circle(layer, spark, (round(px), round(py)), 2)
                else:
                    _line(layer, spark, (px, py), (px - side * 3, py + 6), 2)

        if self.muzzle_effect in (1, 3):
            for i in range(3):
                phase = (age / 470 + i / 3) % 1
                width = 12 + 40 * phase
                _ellipse(layer, (*color, round(190 * (1 - phase))),
                         (cx - width / 2, cy - 12 - 40 * phase, width, 8), 2)
        blit_effect(surf, layer, (head[0] - cx, head[1] - cy))


# ═══════════════════════════════════════════════════════════════════════════════
#  旋转飞镖盾（辐射工程师 R 技能）
# ═══════════════════════════════════════════════════════════════════════════════

class SpinningDarts:
    """8 个带齿纹的飞盘环绕自身旋转：持续伤害触碰的敌人、抵挡敌方子弹；
    持续结束后所有飞盘向外飞出，继续伤害怪物直到飞出屏幕。"""
    DART_COUNT = 8
    RADIUS = 170             # 环绕半径
    ANGULAR_SPEED = 0.0045   # rad/ms，公转速度
    DART_HIT = 26            # 飞盘碰撞半径
    DAMAGE_INTERVAL = 180    # 对同一目标的持续伤害间隔
    FLY_SPEED = 9.0          # 飞出速度 px/帧
    # 深红 / 深紫 交替配色：(暗色, 亮色)
    _DART_COLORS = [
        ((125, 20, 30), (205, 60, 70)),   # 深红
        ((72, 16, 115), (155, 60, 205)),  # 深紫
    ]

    def __init__(self, owner, duration=5000):
        self.owner = owner
        self.duration = duration
        self.spawn_time = config.game_ticks()
        self.last_damage_times = {}
        self.skill_type = 'dart_shield'
        self.released = False          # 是否已结束环绕、向外飞出
        self.release_time = 0
        self._fly_discs = []           # 飞出阶段: [[x, y, vx, vy], ...]
        self._hitbox_frame = None
        self._hitboxes = ()

    def is_expired(self, now):
        return now - self.spawn_time >= self.duration

    def is_gone(self, now):
        """技能彻底结束（所有飞盘已离屏）。"""
        return self.released and not self._fly_discs

    def release(self, now):
        """环绕结束：所有飞盘沿当前轨道方向向外飞出。"""
        if self.released:
            return
        self.release_time = now
        cx, cy = self.center()
        positions = list(self.dart_positions(now))  # 先取环绕位置，再置 released
        self.released = True
        for (dx, dy), _ang in positions:
            vx, vy = dx - cx, dy - cy
            dist = max(1, math.hypot(vx, vy))
            self._fly_discs.append([float(dx), float(dy),
                                    vx / dist * self.FLY_SPEED, vy / dist * self.FLY_SPEED])

    def update(self, *, bounds=None):
        """飞出阶段：移动飞盘并移除出屏的。"""
        if not self.released:
            return
        self._hitbox_frame = None
        width, height = bounds or (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        for d in self._fly_discs[:]:
            d[0] += d[2]
            d[1] += d[3]
            if d[0] < -70 or d[0] > width + 70 or d[1] < -70 or d[1] > height + 70:
                self._fly_discs.remove(d)

    def center(self):
        return int(self.owner.x), int(self.owner.y - Player.SIZE[1] // 2 + 12)

    def dart_positions(self, now):
        if self.released:
            for i, d in enumerate(self._fly_discs):
                ang = now * 0.012 + i * math.tau / self.DART_COUNT
                yield (int(d[0]), int(d[1])), ang
            return
        cx, cy = self.center()
        base = now * self.ANGULAR_SPEED
        for i in range(self.DART_COUNT):
            ang = base + i * math.tau / self.DART_COUNT
            yield (cx + int(math.cos(ang) * self.RADIUS),
                   cy + int(math.sin(ang) * self.RADIUS * 0.70)), ang

    def hits(self, rect, now):
        # Enemies and projectiles query the same eight discs within one simulation step.
        frame = (now, self.center()) if not self.released else self.release_time
        if self._hitbox_frame != frame:
            r = self.DART_HIT
            self._hitboxes = tuple(pygame.Rect(dx - r, dy - r, r * 2, r * 2)
                                   for (dx, dy), _ in self.dart_positions(now))
            self._hitbox_frame = frame
        return rect.collidelist(self._hitboxes) >= 0

    def can_damage(self, target, now):
        tid = id(target)
        last = self.last_damage_times.get(tid, 0)
        if now - last >= self.DAMAGE_INTERVAL:
            self.last_damage_times[tid] = now
            return True
        return False

    def _draw_disc(self, surf, dx, dy, spin, dark, light, flash):
        glow = (255, 190, 125) if flash else (149, 94, 245)
        draw_glow(surf, (dx, dy), 28, glow, 180 if flash else 90)
        diameter = self.DART_HIT * 2
        if skill_sprite(surf, 'spinning-dart', (dx, dy), (diameter, diameter),
                        angle=round(math.degrees(spin) / 6) % 15 * 6):
            return
        if isinstance(surf, RenderSurface):
            # The three spokes and alternating twelve teeth repeat every third turn.
            phase = round(spin * 48 / math.tau) % 16
            art = self._disc_frame(surf.length(50), phase, dark, light)
            surf.blit_pixels(art, surf.point((dx - 25, dy - 25)))
        else:
            self._draw_disc_core(surf, dx, dy, spin, dark, light)

    @staticmethod
    @lru_cache(maxsize=128)
    def _disc_frame(size, phase, dark, light):
        pixels = pygame.Surface((size, size), pygame.SRCALPHA)
        target = RenderSurface(pixels, (50, 50), (size, size), (0, 0))
        SpinningDarts._draw_disc_core(target, 25, 25, phase * math.tau / 48, dark, light)
        return pixels

    @staticmethod
    def _draw_disc_core(surf, dx, dy, spin, dark, light):
        # 齿纹：12 个锐利旋转锯齿
        teeth = 12
        for i in range(teeth):
            a = spin + i * math.tau / teeth
            p1 = (dx + math.cos(a - 0.10) * 15, dy + math.sin(a - 0.10) * 15)
            mid = (dx + math.cos(a) * 17, dy + math.sin(a) * 17)
            tip = (dx + math.cos(a) * 24, dy + math.sin(a) * 24)
            p2 = (dx + math.cos(a + 0.10) * 15, dy + math.sin(a + 0.10) * 15)
            _polygon(surf, dark, [p1, tip, p2])
            if i % 2 == 0:
                _line(surf, (*light, 140), mid, tip, 2)
        # 盘体
        _circle(surf, dark, (dx, dy), 16)
        body = tuple(min(255, int(c * 1.25 + 12)) for c in dark)
        _circle(surf, body, (dx, dy), 13)
        # 轮圈 + 内环
        _circle(surf, light, (dx, dy), 15, 2)
        _circle(surf, (255, 245, 200), (dx, dy), 12, 1)
        _circle(surf, tuple(int(c * 0.6) for c in dark), (dx, dy), 8)
        # 旋辐（体现旋转）
        for i in range(3):
            a = spin + i * math.tau / 3
            _line(surf, light, (dx + math.cos(a) * 4, dy + math.sin(a) * 4),
                  (dx + math.cos(a) * 11, dy + math.sin(a) * 11), 2)
            _line(surf, (255, 235, 190, 150), (dx + math.cos(a + 0.16) * 5, dy + math.sin(a + 0.16) * 5),
                  (dx + math.cos(a + 0.16) * 9, dy + math.sin(a + 0.16) * 9), 1)
        # 轴心
        _circle(surf, (25, 22, 30), (dx, dy), 3)
        _circle(surf, (255, 250, 235), (dx, dy), 2)
        _circle(surf, light, (dx, dy), 1)

    def _draw_orbit_arcs(self, surf, positions, now, warning, visual_scale):
        cx, cy = self.center()
        rx, ry = self.RADIUS, self.RADIUS * .70
        margin = math.ceil(20 * max(1, visual_scale))
        side, top = rx + margin, round(ry) + margin
        left, upper = cx - side, cy - top
        layer = effect_layer(surf, (side * 2, top * 2))
        color = (round(125 + 116 * warning), round(191 + 15 * warning), round(255 - 105 * warning))
        points = [(x - left, y - upper) for (x, y), _ in positions]
        # Keep the entire circuit connected while a brighter pulse travels around it.
        for index, (start, end) in enumerate(zip(points, points[1:] + points[:1])):
            pulse = .5 + .5 * math.sin(now * .014 - index * math.tau / self.DART_COUNT)
            alpha = round(205 + 30 * pulse + 20 * warning)
            draw_electric_arc(layer, start, end, color, alpha, now, index,
                              thickness=3, visual_scale=max(.85, visual_scale))
        blit_effect(surf, layer, (left, upper))

    def draw(self, surf, *, visual_scale=1, now=None):
        now = config.game_ticks() if now is None else now
        remaining = max(0.0, 1.0 - (now - self.spawn_time) / self.duration)
        flash = not self.released and remaining < 0.25 and (now // 120) % 2 == 0
        positions = list(self.dart_positions(now))

        if not self.released:
            warning = max(0.0, min(1.0, (0.28 - remaining) / 0.28))
            self._draw_orbit_arcs(surf, positions, now, warning, visual_scale)
        else:
            # 释放阶段：中心能量爆发快速扩散淡出
            t = min(1.0, (now - self.release_time) / 900.0)
            if t < 1:
                _circle(surf, (195, 135, 255, int(90 * (1 - t))), self.center(), int(36 + 102 * t), 3)
                _circle(surf, (255, 200, 132, int(55 * (1 - t))), self.center(), int(54 + 72 * t), 1)

        for idx, ((dx, dy), ang) in enumerate(positions):
            dark, light = self._DART_COLORS[idx % 2]
            if flash:  # 即将飞出：提亮闪烁预警
                dark = tuple(int(a + (255 - a) * 0.4) for a in dark)
                light = tuple(int(a + (255 - a) * 0.4) for a in light)
            spin = now * 0.014 + ang * 2
            if self.released:
                d = self._fly_discs[idx]
                tail = dx - d[2] * 8, dy - d[3] * 8
                alpha = round(190 - 112 * t)
                if not skill_strip(surf, 'lightning-chain', tail, (dx, dy), 9, opacity=alpha):
                    draw_electric_arc(surf, tail, (dx, dy), (255, 225, 135), alpha, now, idx)
            self._draw_disc(scaled_surface(surf, (dx, dy), visual_scale), dx, dy, spin, dark, light, flash)


# ═══════════════════════════════════════════════════════════════════════════════
#  Boss & BossProjectile
# ═══════════════════════════════════════════════════════════════════════════════

class BossProjectile:
    knockback_distance = 0

    def __init__(self, x, y, angle, speed, homing=False, damage=1, big_fireball=False,
                 bomb=False, explode_radius=72):
        self.x = x
        self.y = y
        self.prev_x = x
        self.prev_y = y
        self.speed = speed
        self.angle = angle
        self.bomb = bomb
        self.explode_radius = explode_radius
        self.r = 16 if bomb else 18 if big_fireball else 8
        self.alive = True
        self.homing = homing
        self.homing_duration = None
        self.damage = damage
        self.tint = None
        self.big_fireball = big_fireball
        self.spawn_time = config.game_ticks()
        self.max_lifetime = 5200 if bomb else 6500

    def update(self, target_x=None, target_y=None):
        age = config.game_ticks() - self.spawn_time
        if self._expired(age):
            self.alive = False
            return
        self.prev_x = self.x
        self.prev_y = self.y
        if self.bomb and age < 350:
            rad = math.radians(self.angle)
            self.x += math.sin(rad) * self.speed
            self.y += math.cos(rad) * self.speed
        elif self.bomb and target_x is not None and target_y is not None:
            if hasattr(self, 'minion_bomb_lane'):
                margin = 43 + self.r
                target_x = max(config.GAME_AREA_LEFT + margin,
                               min(config.GAME_AREA_RIGHT - margin, target_x)) + self.minion_bomb_lane
            dx = target_x - self.x
            dy = target_y - self.y
            dist = max(1, math.hypot(dx, dy))
            self.x += dx / dist * self.speed
            self.y += max(0.4, dy / dist * self.speed)
            if dist <= self.explode_radius * 0.55:
                if hasattr(self, 'minion_bomb_lane'):
                    self.proximity_detonated = True
                self.alive = False
        elif self.homing and target_x is not None:
            if self.homing_duration is not None and age >= self.homing_duration:
                self.homing = False
                self.y += self.speed
                return
            # 横向缓慢追踪玩家，纵向恒定速度向下
            dx = target_x - self.x
            self.x += dx * 0.04
            self.y += self.speed
            if self.homing_duration is not None:
                self.angle = math.degrees(math.atan2(dx * 0.04, self.speed))
        else:
            rad = math.radians(self.angle)
            self.x += math.sin(rad) * self.speed
            self.y += math.cos(rad) * self.speed
        if self.max_lifetime is None:
            # Let the entire round and its tapered wake leave the screen.
            if self._outside_screen(3 * self.r):
                self.alive = False
        elif self.y > config.SCREEN_HEIGHT + self.r or self.y < -20 or self.x < -20 or self.x > config.SCREEN_WIDTH + 20:
            self.alive = False

    def _expired(self, age):
        return self.max_lifetime is not None and age >= self.max_lifetime

    def _outside_screen(self, padding):
        return not (-padding <= self.x <= config.SCREEN_WIDTH + padding
                    and -padding <= self.y <= config.SCREEN_HEIGHT + padding)

    def rect(self):
        return pygame.Rect(int(self.x - self.r), int(self.y - self.r), self.r * 2, self.r * 2)

    def impact_knockback(self, rect):
        if self.knockback_distance:
            angle = math.radians(self.angle)
            return math.sin(angle), math.cos(angle), self.knockback_distance
        return None

    def block_rect(self):
        r = self.r + (10 if self.big_fireball else 0)
        current = pygame.Rect(int(self.x - r), int(self.y - r), r * 2, r * 2)
        previous = pygame.Rect(int(self.prev_x - r), int(self.prev_y - r), r * 2, r * 2)
        return current.union(previous)

    def draw(self, surf):
        if self.tint and not self.big_fireball:
            now = config.game_ticks()
            center = (round(self.x), round(self.y))
            radius = self.r + 4
            bounds = pygame.Rect(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)
            phase = (now * .013 + self.angle) % math.tau
            Draw.arc(surf, (*self.tint, 150), bounds, phase, phase + math.pi * 1.15, 2)
        if self.bomb:
            now = config.game_ticks()
            if hasattr(self, 'minion_bomb_lane'):
                draw_minion_ring(surf, (self.x, self.y), self.r + 6, 3, (255, 158, 86), now / 140, 173)
            else:
                _circle(surf, (255, 210, 80, 55), (int(self.x), int(self.y)), self.r + 10, 2)
            _circle(surf, (22, 20, 28, 235), (int(self.x), int(self.y)), self.r)
            _circle(surf, (70, 68, 82, 235), (int(self.x - 5), int(self.y - 6)), max(4, self.r // 3))
            _line(surf, (35, 30, 25), (self.x + 7, self.y - 12), (self.x + 18, self.y - 23), 3)
            spark = (self.x + 20 + math.sin(now * 0.02) * 3, self.y - 25)
            if hasattr(self, 'minion_bomb_lane'):
                draw_glow(surf, spark, 19, (255, 120, 46), 215)
                for index in range(3):
                    phase = (now / 260 + index / 3) % 1
                    tip = spark[0] + (index - 1) * (3 + 10 * phase), spark[1] - 12 * phase
                    _line(surf, (255, 225, 120, round(210 * (1 - phase))), tip, (tip[0], tip[1] + 3), 2)
            _circle(surf, (255, 210, 55, 220), spark, 4)
            _circle(surf, (255, 80, 35, 180), spark, 7, 1)
            return
        if self.big_fireball:
            center = (round(self.x), round(self.y))
            _circle(surf, (255, 117, 48, 55), center, self.r + 5)
            _circle(surf, (116, 30, 69), center, self.r + 1)
            _circle(surf, (222, 54, 54), center, self.r)
            _circle(surf, (255, 130, 47), center, self.r - 4)
            _circle(surf, (255, 197, 81), (self.x - 2, self.y - 2), self.r - 9)
            _circle(surf, (255, 242, 190), (self.x - 5, self.y - 6), 3)
            return
        center = (int(self.x), int(self.y))
        dx, dy = self.x - self.prev_x, self.y - self.prev_y
        distance = math.hypot(dx, dy)
        if distance:
            dx, dy = dx / distance, dy / distance
        else:
            angle = math.radians(self.angle)
            dx, dy = math.sin(angle), math.cos(angle)
        px, py = -dy, dx
        if self.homing:
            reach = 18 + math.sin(config.game_ticks() * 0.02) * 3
            _polygon(surf, (155, 70, 255), [
                (self.x + dx * 12, self.y + dy * 12),
                (self.x - dx * 4 + px * 7, self.y - dy * 4 + py * 7),
                (self.x - dx * 13, self.y - dy * 13),
                (self.x - dx * 4 - px * 7, self.y - dy * 4 - py * 7),
            ])
            _circle(surf, (230, 210, 255, 220), (int(self.x + dx * 5), int(self.y + dy * 5)), 3)
            _polygon(surf, (255, 120, 255), [
                (self.x - dx * 9 + px * 5, self.y - dy * 9 + py * 5),
                (self.x - dx * reach, self.y - dy * reach),
                (self.x - dx * 9 - px * 5, self.y - dy * 9 - py * 5),
            ])
            _circle(surf, (170, 80, 255, 70), center, 15, 2)
            return
        # A rounded head and tapered wake form a drop facing its actual movement.
        color = self.tint or (255, 85, 65)
        _polygon(surf, (*color, 120), [
            (self.x + px * self.r * 0.9, self.y + py * self.r * 0.9),
            (self.x - dx * self.r * 1.3 + px * self.r * 0.55,
             self.y - dy * self.r * 1.3 + py * self.r * 0.55),
            (self.x - dx * self.r * 2.8, self.y - dy * self.r * 2.8),
            (self.x - dx * self.r * 1.3 - px * self.r * 0.55,
             self.y - dy * self.r * 1.3 - py * self.r * 0.55),
            (self.x - px * self.r * 0.9, self.y - py * self.r * 0.9),
        ])
        _circle(surf, (*color, 85), center, self.r + 2)
        _circle(surf, (63, 18, 34), center, self.r + 1)
        _circle(surf, (*color, 245), center, self.r)
        _circle(surf, (115, 24, 64, 255), center, max(1, self.r - 2))
        _circle(surf, (255, 225, 180, 255), (self.x - 1, self.y - 1), max(2, self.r // 3))



class DragonFireball(BossProjectile):
    blast_knockback_distance = 62

    def __init__(self, x, y, damage):
        super().__init__(x, y, 0, 5.5, damage=damage, bomb=True, explode_radius=55)
        self.blast_reason = '被火龙追踪火球击败！'

    def update(self, target_x=None, target_y=None):
        super().update()
        if (not self.alive or target_x is None or target_y is None
                or config.game_ticks() - self.spawn_time < 350):
            return
        self.x += max(-2.5, min(2.5, (target_x - self.x) * .035))
        if math.hypot(target_x - self.x, target_y - self.y) <= self.explode_radius * .55:
            self.alive = False

    def draw(self, surf):
        x, y = self.x, self.y
        image = image_asset(DRAGON_FIREBALL_IMAGE)
        if image is not None:
            size = (2 * self.r, 48)
            position = (round(x - self.r), round(y + self.r - size[1]))
            if isinstance(surf, RenderSurface):
                surf.blit(image, position, static=True, logical_size=size)
            else:
                surf.blit(scale_surface_cached(image, size), position)
            return
        drift = math.sin(config.game_ticks() * .025) * 5
        _polygon(surf, (255, 84, 25, 210),
                 ((x - 14, y), (x - 12, y - 18), (x + drift - 8, y - 35),
                  (x + 3, y - 22), (x + drift + 10, y - 31), (x + 15, y - 8), (x + 9, y + 11)))
        _circle(surf, (255, 99, 24), (x, y), self.r)
        _circle(surf, (255, 178, 52), (x, y), self.r - 4)
        _circle(surf, (255, 238, 144), (x - 3, y + 2), self.r - 9)


class Boss:
    _uses_sprite = True
    ENTRY_TOP = 16

    def __init__(self, bdef, difficulty):
        self.bdef = bdef
        self.name = bdef['name']
        enemy_def = next(e for e in ENEMY_DEFS if e['key'] == bdef['enemy_key'])
        self.edef = enemy_def
        self.max_hp = bdef.get('fixed_hp', math.ceil(bdef['base_hp'] * difficulty.boss_hp_mult * 2))
        self.hp = self.max_hp
        self.hit_flashes = []
        self.speed = bdef['speed']
        tier = bdef.get('campaign_tier')
        self.attack_interval = (bdef['attack_interval'] if tier is not None
                                else int(bdef['attack_interval'] * difficulty.boss_attack_mult))
        self.projectile_count = bdef['projectile_count']
        if bdef.get('campaign_level') == 3:
            self.projectile_count = (3, 4, 5)[tier]
        homing_mult = difficulty.boss_homing_mult if tier is None else 1
        self.homing_chance = min(0.75, bdef.get('homing_chance', 0.22) * homing_mult)
        self.laser_chance = bdef.get('laser_chance', 0)
        self.signature = None
        self.next_signature_time = 0
        self.signature_opening_pending = bdef['key'] in SIGNATURES
        self.signature_half_health_cast = False
        self.signature_health_pending = False
        self.last_attack_time = 0
        self.base_w, self.base_h = bdef.get('size', (130, 120))
        self.size_scale = (config.MOBILE_LANDSCAPE_BOSS_SCALE if config.MOBILE_LANDSCAPE_VIEW
                           else config.MOBILE_PORTRAIT_ENTITY_SCALE)
        self.w = max(1, round(self.base_w * self.size_scale))
        self.h = max(1, round(self.base_h * self.size_scale))
        self.x = config.battle_center_x()
        self.y = -self.h
        self.movement_timer = 0
        self.entered = False
        self.fight_start_time = 0
        self._used_attack_skills = set()
        self._last_attack_skill = None
        self.slowed_until = 0
        self.slow_mult = 1.0
        self.laser_warning_start = 0
        self.laser_warning_ms = 1500
        self.laser_active_until = 0
        self.next_death_laser_time = 0
        self.last_laser_hit_until = 0
        self.next_absorb_time = 0
        self.absorb_target = None
        self.absorb_count = 0
        self.breath_start_time = config.game_ticks()
        self.sprite_asset = bdef.get('sprite_asset', f'bosses/{bdef["key"]}.png')
        self.surface = None
        self._resize_sprite()
        self.breath_base = None   # 高分辨率基准，呼吸缩放从它缩小采样，避免放大模糊
        self._breath_src = None
        self.font_hp = config.make_font(14, bold=True)

    def _choose_attack_skill(self, skills):
        unused = [skill for skill in skills if skill not in self._used_attack_skills]
        if not unused:
            self._used_attack_skills.clear()
            unused = [skill for skill in skills if skill != self._last_attack_skill]
        skill = random.choice(unused or skills)
        self._used_attack_skills.add(skill)
        self._last_attack_skill = skill
        return skill

    def can_laser(self):
        return self.laser_chance > 0

    def _laser_mouth_pose(self):
        if 1 <= self.bdef.get('campaign_level', 0) <= 6:
            return animation.DOWNWARD_LASER_POSES.get(self.bdef['key'])
        return None

    def rect(self):
        return pygame.Rect(int(self.x - self.w // 2), int(self.y), self.w, self.h)

    def set_size_scale(self, scale):
        if self.size_scale == scale:
            return
        self.size_scale = scale
        self.w = max(1, round(self.base_w * scale))
        self.h = max(1, round(self.base_h * scale))
        if not self.entered:
            self.y = max(-self.h, min(self.ENTRY_TOP, self.y))
        self._resize_sprite()
        self.breath_base = None
        self._breath_src = None

    def _resize_sprite(self):
        if self._uses_sprite:
            size = (round((self.base_w + 20) * self.size_scale),
                    round((self.base_h + 20) * self.size_scale))
            self.surface = make_boss_surface(self.bdef.get('sprite_key', self.bdef['key']), size)

    def collides(self, rect):
        return rect.colliderect(self.rect())

    def hitboxes(self):
        return (self.rect(),)

    def contact_knockback(self, now):
        return None

    def update(self):
        now = config.game_ticks()
        if not self.can_laser():
            self.laser_warning_start = 0
            self.laser_active_until = 0
            self.next_death_laser_time = 0
        if not self.entered:
            self.y += 1.5
            if self.y >= self.ENTRY_TOP:
                self.y = self.ENTRY_TOP
                self.entered = True
                self.fight_start_time = now
                tier = self.bdef.get('campaign_tier')
                if tier is not None:
                    self.last_attack_time = now - self.attack_interval + (2000, 1600, 1200)[tier]
                if self.can_laser():
                    self.next_death_laser_time = now + random.randint(7000 if tier is None else 8000, 13000) * self.bdef.get('laser_interval_mult', 1)
            return

        if self.can_laser() and self.laser_warning_start:
            self._move(0.5, laser=True)
            if now - self.laser_warning_start >= self.laser_warning_ms:
                self.laser_active_until = now + 2000
                self.laser_warning_start = 0
            return

        if self.can_laser() and now < self.laser_active_until:
            self._move(0.5, laser=True)
            return

        if self.can_laser() and self.next_death_laser_time and now >= self.next_death_laser_time and random.random() < self.laser_chance:
            self._keep_laser_inside()
            self.laser_warning_start = now
            self.laser_warning_ms = 1500
            self.next_death_laser_time = now + random.randint(9000, 16000) * self.bdef.get('laser_interval_mult', 1)
            return

        self._move(1.0)

    def _move(self, speed_mult, laser=False):
        now = config.game_ticks()
        move_mult = self.slow_mult if now < self.slowed_until else 1.0
        if move_mult == 1.0:
            self.slow_mult = 1.0
        self.movement_timer += self.speed * move_mult * speed_mult
        patrol_half_width = 250 + max(0, config.SCREEN_WIDTH - config.BASE_SCREEN_WIDTH) / 2
        if config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT < config.SCREEN_WIDTH:
            center = (config.GAME_AREA_LEFT + config.GAME_AREA_RIGHT) / 2
            patrol_width = self.w + (220 * self.size_scale if self.bdef['key'] == 'boss_zongzong' else 0)
            patrol_half_width = min(patrol_half_width,
                                    (config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT - patrol_width) / 2)
        else:
            center = config.SCREEN_WIDTH // 2
        self.x = center + math.sin(self.movement_timer * 0.02) * patrol_half_width
        if laser:
            previous_x = self.x
            self._keep_laser_inside()
            if self.x != previous_x and patrol_half_width > 0:
                angle = math.asin(max(-1, min(1, (self.x - center) / patrol_half_width)))
                if self.x < previous_x:
                    angle = math.pi - angle
                self.movement_timer = angle / 0.02

    def should_attack(self, now):
        if not self.entered or self.laser_warning_start or now < self.laser_active_until:
            return False
        # 随时间推移攻击越来越密集
        tier = self.bdef.get('campaign_tier')
        if tier is not None:
            effective_interval = self.attack_interval
            if self.bdef['campaign_level'] >= 3 and now - self.fight_start_time >= 30000:
                effective_interval *= (1, 0.90, 0.85)[tier]
        elif self.fight_start_time > 0:
            elapsed = (now - self.fight_start_time) / 1000.0
            effective_interval = max(900, self.attack_interval / (1 + elapsed * 0.035))
        else:
            effective_interval = self.attack_interval
        if now < self.slowed_until:
            effective_interval /= self.slow_mult
        return now - self.last_attack_time >= effective_interval
    def attack(self, now, player_x):
        self.last_attack_time = now
        projectiles = []
        if self.bdef.get('campaign_level', 3) >= 3 and random.random() < 0.25:
            for index, angle in enumerate((-24, 0, 24)):
                projectiles.append(BossProjectile(self.x + (index - 1) * 40, self.y + self.h // 2 + 24, angle, 3.4,
                                                  damage=3, big_fireball=True))
            return projectiles
        if self.bdef.get('final_boss'):
            pattern = random.choice(('homing', 'wide', 'cross'))
            if pattern == 'homing':
                for ox, angle in ((-35, 5), (0, 0), (35, -5)):
                    projectiles.append(BossProjectile(self.x + ox, self.y + self.h // 2 + 30, angle, 3.0, homing=True))
                return projectiles
            if pattern == 'cross':
                for angle in (-50, -28, -10, 10, 28, 50):
                    projectiles.append(BossProjectile(self.x, self.y + self.h // 2 + 24, angle, 3.5))
                for ox in (-70, 70):
                    projectiles.append(BossProjectile(self.x + ox, self.y + self.h // 2 + 10, 0, 4.0))
                return projectiles
            for i in range(self.projectile_count + 3):
                angle = -62 + i * (124 / max(1, self.projectile_count + 2))
                projectiles.append(BossProjectile(self.x + random.randint(-34, 34), self.y + self.h // 2 + 24, angle, 3.6))
            return projectiles
        if random.random() < self.homing_chance:
            p1 = BossProjectile(self.x - 15, self.y + self.h // 2 + 20, 5, 2.6, homing=True)
            p2 = BossProjectile(self.x + 15, self.y + self.h // 2 + 20, -5, 2.6, homing=True)
            projectiles.extend([p1, p2])
            return projectiles
        # Normal spread attack (downward)
        spread = 40
        n = self.projectile_count
        base_angle = 0  # downward (cos(0)=1, y increases)
        for i in range(n):
            angle_offset = (i - (n - 1) / 2) * (spread / max(1, n - 1))
            p = BossProjectile(
                self.x + random.randint(-20, 20),
                self.y + self.h // 2 + 20,
                base_angle + angle_offset,
                3.0
            )
            projectiles.append(p)
        return projectiles
    def hit_by(self, weapon_name, amount=1.0, source='skill', hit_rect=None):
        if self.y < Enemy.ENTRY_DAMAGE_Y:
            return
        previous_hp = self.hp
        self.hp -= amount * getattr(self, 'damage_mult', 1.0)
        if self.hp < previous_hp:
            self._hit_feedback(hit_rect, config.game_ticks())

    def _hit_feedback(self, hit_rect, now, *, hitbox=None):
        if hitbox is None:
            hitbox = next((box for box in self.hitboxes() if hit_rect and box.colliderect(hit_rect)), self.rect())
        point = hitbox.clip(hit_rect).center if hit_rect and hitbox.colliderect(hit_rect) else hitbox.center
        self.hit_flashes = [flash for flash in self.hit_flashes if now - flash[2] < 150][-5:]
        self.hit_flashes.append((*point, now))

        if now - getattr(self, '_last_hit_sound_at', -1000) >= 100:
            play_sound('boss_hit')
            self._last_hit_sound_at = now

    def _draw_hit_flashes(self, surf, now):
        self.hit_flashes = [flash for flash in self.hit_flashes if now - flash[2] < 150]
        for x, y, at in self.hit_flashes:
            progress = max(0, (now - at) / 150)
            alpha = round(220 * (1 - progress) ** 2)
            sparks = effect_layer(surf, (48, 48))
            for index in range(5):
                angle = index * math.tau / 5 + (x + y) * .17
                dx, dy = math.cos(angle), math.sin(angle)
                distance = 3 + progress * (7.5 + 1.5 * (index % 3))
                length = (7.5 - 1.5 * (index % 2)) * (1 - progress)
                width = 1.2 * (1 - progress)
                start_x, start_y = 24 + dx * distance, 24 + dy * distance
                Draw.polygon(sparks, (255, 198 + index * 9, 125 + index * 20, alpha),
                             ((start_x - dy * width, start_y + dx * width),
                              (start_x + dx * length, start_y + dy * length),
                              (start_x + dy * width, start_y - dx * width)))
            if progress < .3:
                Draw.circle(sparks, (255, 243, 211, round(alpha * (1 - progress / .3))), (24, 24), 3)
            blit_effect(surf, sparks, (round(x - 24), round(y - 24)))

    def apply_slow(self, now, duration=4000, mult=0.7):
        self.slowed_until = max(self.slowed_until, now + duration)
        self.slow_mult = min(self.slow_mult, max(0.8, mult) if 'campaign_tier' in self.bdef else mult)

    def is_killed(self):
        return self.hp <= 0

    def death_laser_xs(self):
        pose = self._laser_mouth_pose()
        if pose:
            return (self.x + self.surface.get_width() * (pose[1] - .5),)
        return (self.x,)

    def _safe_laser_x(self, x):
        player_width = round(Player.SIZE[0] * _mobile_entity_scale())
        clearance = max(math.ceil(player_width * 1.5), 41 + (player_width + 1) // 2)
        beam_width = max(24, self.w // 2)
        left = config.GAME_AREA_LEFT + clearance + beam_width // 2
        right = config.GAME_AREA_RIGHT - clearance - (beam_width + 1) // 2
        return max(left, min(right, x))

    def _keep_laser_inside(self):
        # Move the Boss with the beam so a mouth-fired laser stays aligned.
        x = self.death_laser_xs()[0]
        self.x += self._safe_laser_x(x) - x

    def death_laser_rects(self, now=None):
        if not self.can_laser():
            return ()
        now = config.game_ticks() if now is None else now
        if now >= self.laser_active_until:
            return ()
        return self.death_laser_zones()

    def death_laser_zones(self):
        w = max(24, self.w // 2)
        pose = self._laser_mouth_pose()
        top = (round(self.y + self.h // 2 + self.surface.get_height() * (pose[2] - .5))
               if pose else int(self.y + self.h * 0.72))
        return tuple(pygame.Rect((round(x) if pose else int(x)) - w // 2, top, w,
                                 max(1, config.SCREEN_HEIGHT - top))
                     for x in self.death_laser_xs())

    def _body_frame(self, now):
        return animation.boss_frame(self, now)

    def draw(self, surf, *, visual_scale=1):
        now = config.game_ticks()
        size_scale = self.size_scale
        scale = _breathing_scale(now - self.breath_start_time, 0.30, 2800)
        mouth_laser = now < self.laser_active_until and self._laser_mouth_pose()
        center_y = self.y + self.h // 2
        hp_ratio = max(0, self.hp / self.max_hp)
        skill_color = BOSS_COLORS.get(self.bdef['key'], (110, 160, 255))
        aura = skill_color
        if hp_ratio <= .25:
            aura = (255, 78, 57)
        elif hp_ratio <= .5:
            aura = (255, 155, 75)
        glow_c = tuple((value + 255) // 2 for value in aura)
        pulse = .94 + .06 * math.sin(now * .008)
        draw_glow(surf, (round(self.x), round(center_y)), max(1, round(self.w * .78 * pulse)),
                  aura, 94 if hp_ratio <= .5 else 64)
        if self.breath_base is None or self._breath_src is not self.surface:
            sw, sh = self.surface.get_size()
            hi = image_asset_supersampled(self.sprite_asset, (sw, sh), 1.5)
            self.breath_base = hi if hi is not None else scale_surface_cached(
                self.surface, (int(sw * 1.3), int(sh * 1.3)))
            self._breath_src = self.surface
        sw, sh = self.breath_base.get_size()
        # Keep the pose artwork separate from its logical breathing size.
        body_size = (round(sw * scale / 1.3), round(sh * scale / 1.3))
        render_surface = isinstance(surf, RenderSurface)
        sprite = self._body_frame(now)
        sprite_x, sprite_y = self.x, center_y
        if self.bdef['key'] == 'boss' and not (mouth_laser or self.laser_warning_start):
            body_size = tuple(round(value * .85) for value in body_size)
        if sprite is not None:
            size = self.surface.get_size() if mouth_laser else body_size
            action_size = animation.boss_action_size(sprite, self.surface, size)
            action_size = tuple(round(value * visual_scale) for value in action_size)
            if mouth_laser:
                # Anchor the drawn mouth to the existing beam without moving the hitbox.
                mouth_x, mouth_y = animation.LASER_ART_MOUTHS.get(self.bdef['key'], mouth_laser[1:])
                sprite_x += size[0] * (mouth_laser[1] - .5) - action_size[0] * (mouth_x - .5)
                sprite_y += size[1] * (mouth_laser[2] - .5) - action_size[1] * (mouth_y - .5)
            body_size = action_size
        else:
            body_size = tuple(round(value * visual_scale) for value in body_size)
            idle_art = image_asset(self.sprite_asset) if render_surface else None
            sprite = animation.boss_idle_frame(self.bdef['key'], idle_art or self.breath_base,
                                               now - self.breath_start_time)
        slam_start = getattr(self, 'axe_slam_start', None)
        slam_active = slam_start is not None and 0 <= now - slam_start < self.axe_slam_duration
        flashing = self.laser_warning_start and (now - self.laser_warning_start) // 150 % 2 == 0
        if slam_active:
            body_size = tuple(round(value * 1.35) for value in body_size)
        image = sprite if render_surface else scale_surface_cached(sprite, body_size)
        if slam_active:
            image = _niu_slam_sprite(image)
        if flashing:
            image = _laser_flash_sprite(image)
        bsw, bsh = body_size
        blit_lit_sprite(surf, image, (sprite_x - bsw // 2, sprite_y - bsh // 2), glow_c, 92,
                        source=image if render_surface else None, logical_size=body_size)
        if self.laser_warning_start:
            elapsed = now - self.laser_warning_start
            if (elapsed // 220) % 2 == 0:
                for x in self.death_laser_xs():
                    _circle(surf, (255, 255, 255, 190), (int(x), int(self.y + self.h // 2)), int(self.w * 0.72), 4)
                    _circle(surf, (255, 60, 40, 160), (int(x), int(self.y + self.h * 0.75)), int(self.w * 0.32))
        for lr in self.death_laser_rects(now):
            if self.bdef['key'] == 'boss_niu':
                continue
            # The painted flare begins below its transparent halo. Seat its bright core
            # in a firing mouth while keeping the beam's far end against the screen edge.
            halo = round(lr.h * .034) if mouth_laser else 0
            if skill_sprite(surf, 'boss-death-beam', (lr.centerx, lr.centery - halo / 2),
                            (lr.w + 16, lr.h + halo),
                            opacity=224 + round(31 * (.5 + .5 * math.sin(now * .022)))):
                continue
            if mouth_laser:
                x, y = lr.centerx, lr.top
                half = lr.w / 2
                neck = min(28, lr.h)
                _polygon(surf, (*skill_color, 140),
                         ((x - 6, y), (x + 6, y), (x + half + 6, y + neck),
                          (x + half + 6, lr.bottom), (x - half - 6, lr.bottom),
                          (x - half - 6, y + neck)))
                _polygon(surf, (*skill_color, 245),
                         ((x - 3, y), (x + 3, y), (lr.right, y + neck),
                          (lr.right, lr.bottom), (lr.left, lr.bottom), (lr.left, y + neck)))
                _line(surf, (255, 247, 220), (x, y), (x, lr.bottom), max(3, lr.w // 5))
                _circle(surf, (*skill_color, 225), (x, y), 8)
                _circle(surf, (255, 247, 220), (x, y), 4)
                continue
            beam = effect_layer(surf, (lr.w + 54, lr.h))
            cx = beam.get_size()[0] // 2
            for i in range(8):
                _rect(beam, (*skill_color, max(20, 150 - i * 16)),
                      (cx - lr.w // 2 - i * 5, 0, lr.w + i * 10, lr.h), border_radius=8)
            _rect(beam, (*skill_color, 235), (cx - lr.w // 2, 0, lr.w, lr.h), border_radius=6)
            _rect(beam, (255, 245, 210, 220), (cx - max(3, lr.w // 8), 0, max(6, lr.w // 4), lr.h), border_radius=4)
            for y in range(0, lr.h, 30):
                _circle(beam, (255, 220, 80, 150), (cx + int(math.sin(now * 0.03 + y) * lr.w * 0.45), y), 10)
            draw_electric_arc(beam, (cx, 2), (cx, lr.h - 2), skill_color, 215, now,
                              seed=lr.x, thickness=3)
            blit_effect(surf, beam, (lr.x - 27, lr.y))
        if config.game_ticks() < self.slowed_until:
            _circle(surf, (160, 90, 255, 110), (int(self.x), int(self.y + self.h // 2)),
                    round(82 * size_scale), max(1, round(3 * size_scale)))
