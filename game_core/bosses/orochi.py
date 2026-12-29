"""Yamata no Orochi's campaign encounter."""
import math
import random
from functools import lru_cache

import pygame

from .. import asset_loader, config
from ..asset_loader import image_asset, scale_surface_cached
from .skills import circle_hits_rect
from ..entities import Boss, BossProjectile, Enemy, Particle
from ..render import Draw, RenderSurface, blit_effect, effect_layer, scale_rect
from ..skill_art import skill_sprite, skill_strip
from ..sounds import play_sound
from ..sprites import blit_lit_sprite
from ..visuals import draw_electric_arc, draw_glow


@lru_cache(maxsize=12)
def _trimmed_art(art):
    return art.subsurface(art.get_bounding_rect(min_alpha=8))


def _load_art(path):
    art = image_asset(path)
    if art is not None:
        return _trimmed_art(art)


def _blit_art(surf, art, rect):
    if isinstance(surf, RenderSurface):
        surf.blit(art, rect.topleft, logical_size=rect.size, static=True)
    else:
        surf.blit(scale_surface_cached(art, rect.size), rect.topleft)



@lru_cache(maxsize=32)
def _charged_sprite(art):
    lit = art.copy()
    lit.fill((58, 112, 163, 0), special_flags=pygame.BLEND_RGB_ADD)
    return lit


@lru_cache(maxsize=72)
def _turn_fireball(sprite, angle):
    return pygame.transform.rotate(sprite, angle)


@lru_cache(maxsize=3)
def _gold_fireball(art):
    gold = art.copy()
    highlights = pygame.transform.grayscale(art)
    highlights.fill((0, 140, 0), special_flags=pygame.BLEND_RGB_MULT)
    gold.blit(highlights, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return gold


class OrochiFireball(BossProjectile):
    def __init__(self, x, y, color, art):
        super().__init__(x, y, 0, 4.6, homing=True)
        self.color = color
        self.damage = 2
        self.art = art
        self.r = 10

    def update(self, target_x=None, target_y=None):
        if target_x is not None and target_y is not None:
            angle = math.degrees(math.atan2(target_x - self.x, target_y - self.y))
            delta = (angle - self.angle + 180) % 360 - 180
            self.angle += max(-2, min(2, delta))
        super().update()

    def draw(self, surf):
        center = (round(self.x), round(self.y))
        draw_glow(surf, center, 21, self.color, 160)
        if self.art is None:
            Draw.circle(surf, self.color, center, self.r)
            return
        angle = round(self.angle / 10) * 10 % 360
        offset = pygame.Vector2(0, -12).rotate(-angle)
        position = self.x + offset.x, self.y + offset.y
        if isinstance(surf, RenderSurface):
            size = surf.length(25), surf.length(49)
            sprite = _turn_fireball(scale_surface_cached(self.art, size), angle)
            surf.blit_pixels(sprite, sprite.get_rect(center=surf.point(position)).topleft)
        else:
            sprite = _turn_fireball(scale_surface_cached(self.art, (25, 49)), angle)
            surf.blit(sprite, sprite.get_rect(center=tuple(round(value) for value in position)))


class OrochiSideOrb(BossProjectile):
    FIRE = (255, 100, 48)
    ICE = (95, 205, 255)

    def __init__(self, x, y, angle, ice):
        super().__init__(x, y, angle, 5.4, damage=1 if ice else 2)
        self.ice = ice
        self.r = 11 if ice else 12

    def draw(self, surf):
        center = round(self.x), round(self.y)
        diameter = (self.r + 3) * 2
        image = 'orochi-side-ice' if self.ice else 'orochi-side-fire'
        if skill_sprite(surf, image, center, (diameter, diameter), angle=round(self.angle)):
            return
        color = self.ICE if self.ice else self.FIRE
        draw_glow(surf, center, self.r + 6, color, 180)
        Draw.circle(surf, color, center, self.r)
        Draw.circle(surf, (234, 253, 255) if self.ice else (255, 232, 151), center, self.r - 4)


class OrochiBoss(Boss):
    SKILLS = ('volley', 'slam', 'split', 'laser')
    FIRE_COLORS = ((255, 58, 43), (255, 211, 41))
    # Normalized landmarks on the lava-serpent master, in left-to-right attack order.
    HEAD_MOUTHS = ((.078, .658), (.094, .425), (.232, .239), (.518, .604),
                   (.739, .180), (.852, .363), (.821, .559), (.937, .748))
    HEAD_CENTERS = ((.103, .615), (.117, .378), (.246, .184), (.514, .473),
                    (.713, .136), (.832, .323), (.804, .522), (.913, .707))
    BUBBLE_ANCHORS = ((.095, .458), (.113, .220), (.246, .020), (.513, .145),
                      (.709, -.025), (.849, .152), (.810, .368), (.919, .543))
    BUBBLE_COLORS = ((95, 204, 255), (182, 143, 255), (255, 161, 90), (255, 105, 133),
                     (90, 234, 202), (255, 216, 101), (139, 158, 255), (255, 150, 218))
    BUBBLE_NAMES = ('sky-blue', 'lavender', 'amber', 'rose', 'mint', 'gold', 'indigo', 'orchid')
    BUBBLE_ART = tuple(f'effects/orochi_bubble_{name}.png' for name in BUBBLE_NAMES)
    IDLE_ART = 'bosses/orochi/anim_boss_orochi_idle.png'
    SLAM_ART = 'bosses/orochi/boss_orochi_slam.png'
    LASER_ART = 'bosses/orochi/boss_orochi_laser.png'
    SPLIT_ART = 'bosses/orochi/anim_boss_orochi_split.png'
    FIRE_ART = 'bosses/orochi/effects/orochi_fireball.png'
    ENTRY_ART = (IDLE_ART, SLAM_ART, LASER_ART, SPLIT_ART, *BUBBLE_ART, FIRE_ART)
    IDLE_COLUMNS = 6
    IDLE_ROWS = 4
    IDLE_STEP = 80
    IDLE_PERIOD = IDLE_COLUMNS * IDLE_ROWS * IDLE_STEP
    # The original 624×432 cell has 24 pixels of padding on each side.
    IDLE_ART_SIZE = (624, 432)
    IDLE_PADDING = 24
    SPLIT_COLUMNS = 4
    SPLIT_ROWS = 3
    SPLIT_STEP = 55
    SLAM_ROUND = 1350
    SLAM_IMPACT = 900
    SLAM_FALL_MS = 190
    SLAM_HOLD_MS = 90
    SPLIT_EXIT = 2750
    SPLIT_RETURN = 3100
    SPLIT_END = 4150
    LASER_WARNING = 850
    LASER_END = LASER_WARNING + 3000
    LASER_WIDTH = 18
    STORM_DURATION = 10000
    HEAD_HP_RATIO = .03
    STORM_HEAD_HP_RATIO = .05
    THUNDER_WARNING = 1000
    THUNDER_INTERVAL = 1400
    THUNDER_RADIUS = 50
    DEATH_DURATION = 1600
    SIDE_INTERVAL = config.CAMPAIGN_OROCHI_SIDE_INTERVAL_MS
    SIDE_WARNING = 900

    def __init__(self, bdef, difficulty):
        super().__init__(bdef, difficulty)
        self.skill = None
        self.skill_at = 0
        self.opening_pending = True
        self.spawned_at = config.game_ticks()
        self.side_head = None
        self.side_head_interval_ms = bdef.get('side_head_interval_ms', self.SIDE_INTERVAL[bdef.get('campaign_tier', 1)])
        self.side_head_at = self.spawned_at + self.side_head_interval_ms
        self.emitted = 0
        self.shots = []
        self.impacts = []
        self.head_hp = []
        self.bubble_breaks = []
        self.storm_thresholds = [] if bdef.get('whale_trial') else [.5, .01]
        self.final_storm = False
        self.invincible_until = 0
        self.death_at = None
        self.death_particles = ()
        self.hazard_hit = None
        self._load_artwork()

    def _load_artwork(self):
        self._hd_artwork = asset_loader.image_variant()
        self.idle_frames = self._load_idle_frames()
        self.slam_art = _load_art(self.SLAM_ART)
        self.laser_art = _load_art(self.LASER_ART)
        split_sheet = image_asset(self.SPLIT_ART)
        self.split_frames = self._slice_sheet(split_sheet, self.SPLIT_COLUMNS, self.SPLIT_ROWS) if split_sheet else ()
        self.bubble_art = tuple(image_asset(path) for path in self.BUBBLE_ART)
        self.fire_art = _load_art(self.FIRE_ART)
        self.gold_fire_art = _gold_fireball(self.fire_art) if self.fire_art is not None else None

    def should_attack(self, now):
        return (self.entered and self.skill is None and self.death_at is None
                and now >= self.invincible_until
                and (now - self.fight_start_time >= config.BOSS_OPENING_DELAY_MS if self.opening_pending
                     else now - self.last_attack_time >= self.attack_interval))

    def attack(self, now, player_x):
        self.opening_pending = False
        self._start_skill(self._choose_attack_skill(self.SKILLS), now)
        return []

    def _start_skill(self, skill, now):
        self.skill = skill
        self.skill_at = now
        self.emitted = 0
        self.hazard_hit = None
        if skill == 'split':
            self.split_hp = [self.head_max_hp] * 8
            self.split_xy = [[self._lane_x(i), 150] for i in range(8)]
            self.split_dive = None
            self.split_next_dive = now + 700
            self.split_charged = [False] * 8
            self.split_charge_until = [0] * 8
            self.split_velocity = [(0, 0)] * 8
            self.split_last_update = now
            self.split_regroup_at = None
            self.split_target = (self._center_x(), config.GAME_AREA_BOTTOM * .7)
        if skill == 'storm':
            self.head_hp = [max(1, round(self._head_health_base * self.STORM_HEAD_HP_RATIO))] * len(self.HEAD_CENTERS)
            self.bubble_breaks = []
            self.storm_target = None
            self.storm_warning_age = 0

    @property
    def _head_health_base(self):
        # Head break and heal denial still have a fixed window as endless body health grows.
        return min(self.max_hp, self.bdef.get('head_health_cap', self.max_hp))

    @property
    def head_max_hp(self):
        return max(1, round(self._head_health_base * self.HEAD_HP_RATIO))

    def _finish_skill(self, now):
        self.skill = None
        self.last_attack_time = now

    def age(self, now):
        return max(0, now - self.skill_at)

    def _center_x(self):
        return (config.GAME_AREA_LEFT + config.GAME_AREA_RIGHT) / 2

    def _lane_x(self, index):
        width = config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT
        return config.GAME_AREA_LEFT + width * (index + .5) / 8

    @classmethod
    def _load_idle_frames(cls):
        sheet = image_asset(cls.IDLE_ART)
        if sheet is None:
            return ()
        return cls._slice_sheet(sheet, cls.IDLE_COLUMNS, cls.IDLE_ROWS)

    @staticmethod
    @lru_cache(maxsize=6)
    def _slice_sheet(sheet, columns, rows):
        width = sheet.get_width() // columns
        height = sheet.get_height() // rows
        return tuple(sheet.subsurface((col * width, row * height, width, height))
                     for row in range(rows) for col in range(columns))

    def _idle_index(self, now):
        return (now - self.spawned_at) % self.IDLE_PERIOD // self.IDLE_STEP

    def _idle_frame(self, now):
        return self.idle_frames[self._idle_index(now)] if self.idle_frames else None

    @classmethod
    def _idle_displacement(cls, x, y, frame):
        """Normalized mesh displacement, shared by the baked poses and mouth anchors."""
        phase = math.tau * frame / (cls.IDLE_COLUMNS * cls.IDLE_ROWS)
        # The bottom of each neck is anchored where it meets the coil.
        weight = max(0, min(1, (.825 - y) / .115))
        weight = weight * weight * (3 - 2 * weight)
        dx = dy = total = 0
        for i, (cx, cy) in enumerate(cls.HEAD_CENTERS):
            influence = math.exp(-((x - cx) / .102) ** 2 - ((y - cy) / .122) ** 2)
            step = phase + i * 1.21
            dx += influence * (.025 * math.sin(step) + .007 * math.sin(2 * step))
            dy += influence * .043 * math.cos(step + .55)
            total += influence
        scale = weight / max(1, total)
        return dx * scale, dy * scale

    @classmethod
    @lru_cache(maxsize=192)
    def _idle_mouth(cls, index, pose):
        source_x, source_y = cls.HEAD_MOUTHS[index]
        x, y = source_x, source_y
        # The sprite samples backwards through the mesh; solve for the visible point.
        for _ in range(4):
            dx, dy = cls._idle_displacement(x, y, pose)
            x, y = source_x + dx, source_y + dy
        return x, y

    def _mouth(self, index, now=None):
        if now is not None and self.idle_frames:
            x, y = self._idle_mouth(index, self._idle_index(now))
        else:
            x, y = self.HEAD_MOUTHS[index]
        body = self._body_art_rect()
        return body.x + x * body.w, body.y + y * body.h

    def _side_head_rect(self, side):
        left, right = config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT
        bottom = config.GAME_AREA_BOTTOM
        size = round(min(96, (right - left) * .15, bottom * .18))
        rect = pygame.Rect(0, 0, size, size)
        rect.center = (round(left + size * .68 if side < 0 else right - size * .68), round(bottom * .32))
        return rect

    @staticmethod
    def _side_mouth(rect, side):
        return rect.centerx - side * rect.w * .08, rect.centery + rect.h * .19

    def _update_side_head(self, now):
        if not self.entered or now < self.side_head_at:
            return
        if self.side_head is None:
            self.side_head = random.choice((-1, 1))
            self.side_head_at = now
        elif now >= self.side_head_at + self.SIDE_WARNING:
            side = self.side_head
            x, y = self._side_mouth(self._side_head_rect(side), side)
            for index, angle in enumerate((9, 19, 29, 39, 49, 59)):
                self.shots.append(OrochiSideOrb(x, y, -side * angle, ice=bool(index % 2)))
            self.side_head = None
            self.side_head_at += self.side_head_interval_ms

    def update(self, target_x=None, target_y=None):
        now = config.game_ticks()
        for particles in self.bubble_breaks:
            particles.update()
        self.bubble_breaks = [particles for particles in self.bubble_breaks if not particles.is_dead()]
        if self.death_at is not None:
            return
        self._update_side_head(now)
        if self.skill is None:
            super().update()
            return
        age = self.age(now)
        if self.skill == 'volley':
            while self.emitted < 8 and age >= self.emitted * 200:
                color = self.emitted % 2
                art = self.gold_fire_art if color else self.fire_art
                self.shots.append(OrochiFireball(*self._mouth(self.emitted, now), self.FIRE_COLORS[color], art))
                self.emitted += 1
            if age >= 1600:
                self._finish_skill(now)
        elif self.skill == 'slam':
            while self.emitted < 8 and age >= self.emitted * self.SLAM_ROUND + self.SLAM_IMPACT:
                self.impacts.extend((self._lane_x(i), config.GAME_AREA_BOTTOM)
                                    for i in self._slam_pair(self.emitted))
                self.emitted += 1
            if age >= 8 * self.SLAM_ROUND:
                self._finish_skill(now)
        elif self.skill == 'split':
            if target_x is not None and target_y is not None:
                self.split_target = (target_x, target_y)
            if self.split_regroup_at is not None:
                if now - self.split_regroup_at >= 900:
                    self._finish_skill(now)
            else:
                dt = min(100, max(0, now - self.split_last_update)) / 1000
                if self.split_dive is not None and self.split_hp[self.split_dive] <= 0:
                    self.split_dive = None
                    self.split_next_dive = now + 400
                if self.split_dive is None and now >= self.split_next_dive:
                    available = [i for i, hp in enumerate(self.split_hp)
                                 if hp > 0 and now >= self.split_charge_until[i]]
                    if available:
                        self.split_dive = random.choice(available)
                for i, position in enumerate(self.split_xy):
                    if self.split_hp[i] <= 0:
                        continue
                    if now < self.split_charge_until[i]:
                        vx, vy = self.split_velocity[i]
                        position[0] = max(config.GAME_AREA_LEFT + 22, min(config.GAME_AREA_RIGHT - 22, position[0] + vx * dt))
                        position[1] = max(120, min(config.GAME_AREA_BOTTOM - 10, position[1] + vy * dt))
                    elif i == self.split_dive:
                        position[1] += 800 * dt
                        if self._snake_rect(*position).top >= config.SCREEN_HEIGHT:
                            position[:] = [self._lane_x(i), 150]
                            self.split_dive = None
                            self.split_next_dive = now + random.randint(350, 750)
                    else:
                        dx, dy = self._lane_x(i) - position[0], 150 - position[1]
                        distance = math.hypot(dx, dy)
                        if distance:
                            step = min(distance, 260 * dt)
                            position[0] += dx * step / distance
                            position[1] += dy * step / distance
            self.split_last_update = now
        elif self.skill == 'laser' and age >= self.LASER_END:
            self._finish_skill(now)
        elif self.skill == 'storm':
            if age >= self.STORM_DURATION:
                self.hp = min(self.max_hp, self.hp + sum(self.head_hp))
                self.invincible_until = now + 3000
                self._finish_skill(now)
            elif target_x is not None and target_y is not None and (
                    self.storm_target is None or age - self.storm_warning_age >= self.THUNDER_INTERVAL):
                self.storm_target = (target_x, target_y)
                self.storm_warning_age = age
                self.emitted = 0
            elif self.storm_target is not None and not self.emitted and age - self.storm_warning_age >= self.THUNDER_WARNING:
                self.emitted = 1
                play_sound('orochi_thunder')

    def _slam_pair(self, index):
        index %= 4
        return 3 - index, 4 + index

    def _slam_rects(self, age):
        index, elapsed = divmod(age, self.SLAM_ROUND)
        start = self.SLAM_IMPACT - self.SLAM_FALL_MS
        if index >= 8 or not start <= elapsed < self.SLAM_IMPACT + self.SLAM_HOLD_MS:
            return ()
        width = min(88, max(62, self.w // 4))
        height = round(width * 1.18)
        progress = min(1, (elapsed - start) / self.SLAM_FALL_MS)
        bottom = round(config.GAME_AREA_BOTTOM * progress ** 1.5)
        return tuple(pygame.Rect(round(self._lane_x(i) - width / 2), bottom - height, width, height)
                     for i in self._slam_pair(index))

    def split_positions(self):
        return tuple(tuple(position) for position in self.split_xy)

    def _laser_head_rects(self, age):
        size = min(self.w // 2, 108, max(36, config.GAME_AREA_BOTTOM // 5))
        spacing = size * 1.15
        sweep = age + max(0, age - self.LASER_WARNING) * .6
        shift = spacing * .35 * math.sin(sweep * .0035)
        return tuple(pygame.Rect(round(self._center_x() + shift + (i - 1) * spacing - size / 2),
                                 85, size, size) for i in range(3))

    def laser_paths(self, age):
        return [[(head.centerx, head.y + round(head.h * .74)),
                 (head.centerx, config.SCREEN_HEIGHT)]
                for head in self._laser_head_rects(age)]

    def _laser_widths(self):
        return self.LASER_WIDTH, self.LASER_WIDTH * 2, self.LASER_WIDTH

    def hazard_strike(self, age):
        if self.skill == 'storm':
            return self.storm_warning_age
        return age // (self.SLAM_ROUND if self.skill == 'slam' else 1000)

    def hazard_knockback(self, rect, now, age):
        if self.skill == 'slam':
            index, elapsed = divmod(age, self.SLAM_ROUND)
            if elapsed < self.SLAM_IMPACT:
                return 0, 1, 92
            lane = min(self._slam_pair(index), key=lambda i: abs(rect.centerx - self._lane_x(i)))
            return rect.centerx - self._lane_x(lane), min(-24, rect.centery - config.GAME_AREA_BOTTOM), 92
        if self.skill == 'split':
            for i, (hp, (x, y)) in enumerate(zip(self.split_hp, self.split_xy)):
                if hp <= 0 or not rect.colliderect(self._snake_rect(x, y)):
                    continue
                if now < self.split_charge_until[i]:
                    dx, dy = self.split_velocity[i]
                    return dx, dy, 80
                if i == self.split_dive:
                    return 0, 1, 80
        return None

    def hazard_hits(self, rect, age):
        if self.skill == 'laser' and self.LASER_WARNING <= age < self.LASER_END:
            return any(rect.inflate(width, 0).clipline(*path)
                       for path, width in zip(self.laser_paths(age), self._laser_widths()))
        if self.skill == 'storm':
            elapsed = age - self.storm_warning_age
            return (self.storm_target is not None and self.THUNDER_WARNING <= elapsed < self.THUNDER_INTERVAL
                    and circle_hits_rect(rect, *self.storm_target, self.THUNDER_RADIUS))
        if self.skill == 'slam':
            if rect.collidelist(self._slam_rects(age)) >= 0:
                return True
            index, elapsed = divmod(age, self.SLAM_ROUND)
            if index < 8 and self.SLAM_IMPACT <= elapsed < self.SLAM_IMPACT + 160:
                return any(rect.colliderect(pygame.Rect(self._lane_x(i) - 55,
                           config.GAME_AREA_BOTTOM - 54, 110, 54)) for i in self._slam_pair(index))
        if self.skill == 'split' and self.split_regroup_at is None:
            return any(hp > 0 and rect.colliderect(self._snake_rect(x, y))
                       for hp, (x, y) in zip(self.split_hp, self.split_positions()))
        return False

    def _snake_rect(self, x, y):
        return pygame.Rect(round(x - 22), round(y - 122), 44, 135)

    def _body_art_rect(self):
        width = round((self.base_w + 20) * self.size_scale)
        height = round((self.base_h + 20) * self.size_scale)
        return pygame.Rect(round(self.x - width / 2), round(self.y + (self.h - height) / 2), width, height)

    def head_rect(self, index):
        """Damage target of the bubble above this head during the storm."""
        body = self._body_art_rect()
        x, y = self.BUBBLE_ANCHORS[index]
        diameter = max(16, round(body.w * .12))
        rect = pygame.Rect(0, 0, diameter, diameter)
        rect.center = (round(body.x + x * body.w), max(diameter // 2, round(body.y + y * body.h)))
        return rect

    def _active_heads(self, now):
        if self.age(now) >= self.STORM_DURATION:
            return
        for i, hp in enumerate(self.head_hp):
            if hp > 0:
                yield i, self.head_rect(i)

    def hitboxes(self):
        if self.death_at is not None:
            return ()
        now = config.game_ticks()
        if self.skill == 'storm':
            return tuple(rect for _, rect in self._active_heads(now))
        if self.skill == 'split':
            return tuple(self._snake_rect(x, y) for hp, (x, y) in zip(self.split_hp, self.split_positions()) if hp > 0)
        if self.skill == 'laser':
            return self._laser_head_rects(self.age(now))
        return (self.rect(),)

    def collides(self, rect):
        return any(rect.colliderect(box) for box in self.hitboxes())

    def lightning_hitbox(self, x, y):
        return min(self.hitboxes(), key=lambda rect: (rect.centerx - x) ** 2 + (rect.centery - y) ** 2,
                   default=None)

    def lightning_target(self, x, y):
        rect = self.lightning_hitbox(x, y)
        return rect.center if rect else (self.x, self.y + self.h // 2)

    def hit_by(self, weapon_name, amount=1.0, source='skill', hit_rect=None):
        now = config.game_ticks()
        if amount <= 0 or self.death_at is not None or now < self.invincible_until:
            return
        if self.skill == 'split':
            if hit_rect is None or self.split_regroup_at is not None:
                return
            for i, (x, y) in enumerate(self.split_positions()):
                if self.split_hp[i] > 0 and hit_rect.colliderect(self._snake_rect(x, y)):
                    if self.bdef.get('whale_trial'):
                        # Each living split head is a target for the same timed health bar.
                        super().hit_by(weapon_name, amount, source, hit_rect)
                        if self.hp <= 0:
                            self._start_death(now)
                            return
                    else:
                        self._hit_feedback(hit_rect, now, hitbox=self._snake_rect(x, y))
                    self.split_hp[i] = max(0, self.split_hp[i] - amount)
                    if 0 < self.split_hp[i] <= self.head_max_hp * .3 and not self.split_charged[i]:
                        dx, dy = self.split_target[0] - x, self.split_target[1] - y
                        distance = max(1, math.hypot(dx, dy))
                        self.split_velocity[i] = (360 * dx / distance, 360 * dy / distance)
                        self.split_charge_until[i] = now + 600
                        self.split_charged[i] = True
                    if not any(self.split_hp):
                        self.split_regroup_at = now
                    return
            return
        if self.skill == 'storm':
            if hit_rect is None:
                return
            for i, rect in self._active_heads(now):
                if hit_rect.colliderect(rect):
                    self._hit_feedback(hit_rect, now, hitbox=rect)
                    remaining = self.head_hp[i] - amount
                    self.head_hp[i] = remaining if remaining > 1e-9 else 0
                    if not self.head_hp[i]:
                        self.bubble_breaks.append(Particle(*rect.center, self.BUBBLE_COLORS[i], 18))
                        self.bubble_breaks.append(Particle(*rect.center, (255, 235, 248), 5))
                    if not any(self.head_hp):
                        if self.final_storm:
                            self._start_death(now)
                        else:
                            self._finish_skill(now)
                    return
            return
        if self.y < Enemy.ENTRY_DAMAGE_Y:
            return
        super().hit_by(weapon_name, amount, source, hit_rect)
        if self.storm_thresholds and self.hp <= self.max_hp * self.storm_thresholds[0] + 1e-9:
            threshold = self.storm_thresholds.pop(0)
            self.hp = self.max_hp * threshold
            self.final_storm = threshold == .01
            self._start_skill('storm', now)
        elif self.hp <= 0:
            self._start_death(now)

    def _start_death(self, now):
        self.hp = 0
        self.skill = None
        self.death_at = now
        self.side_head = None
        self.shots.clear()
        self.impacts.clear()
        art = self.surface
        w, h = art.get_size()
        particles = []
        for row in range(24):
            for col in range(36):
                u, v = (col + .5) / 36, (row + .5) / 24
                color = art.get_at((int(u * w), int(v * h)))
                if color.a > 125:
                    particles.append((u, v, color, random.uniform(-72, 72),
                                      random.uniform(22, 110), random.uniform(.45, 1)))
        self.death_particles = particles

    def is_killed(self):
        return self.death_at is not None and config.game_ticks() >= self.death_at + self.DEATH_DURATION

    def _draw_skill_sprite(self, surf, art, rect):
        if art is not None:
            _blit_art(surf, art, rect)
        else:
            Draw.ellipse(surf, (32, 159, 105), rect)
            Draw.ellipse(surf, (10, 48, 42), rect, 2)

    def draw_storm_lightning(self, surf, now):
        if self.storm_target is None:
            return
        x, y = self.storm_target
        radius = self.THUNDER_RADIUS
        elapsed = self.age(now) - self.storm_warning_age
        if elapsed < self.THUNDER_WARNING:
            progress = max(0, elapsed) / self.THUNDER_WARNING
            size = radius * 2 + 2
            center = (radius + 1, radius + 1)
            sigil = effect_layer(surf, (size, size))
            Draw.circle(sigil, (61, 33, 139, round(65 + 70 * progress)), center, radius)
            Draw.circle(sigil, (191, 154, 255, 220), center, radius, 2)
            Draw.circle(sigil, (113, 188, 255, 140), center, radius - 8, 1)
            charge = radius - 4
            if progress:
                Draw.arc(sigil, (231, 245, 255), (center[0] - charge, center[1] - charge,
                                                 2 * charge, 2 * charge),
                         math.pi / 2 - math.tau * progress, math.pi / 2, 4)
            for i in range(8):
                angle = now * .006 + i * math.tau / 8
                distance = (radius - 12) * (1 - progress * .68)
                px = center[0] + math.cos(angle) * distance
                py = center[1] + math.sin(angle) * distance
                Draw.polygon(sigil, (157, 214, 255, 220),
                             ((px, py - 3), (px + 2, py), (px, py + 3), (px - 2, py)))
            draw_glow(sigil, center, 8 + round(12 * progress), (145, 161, 255), 130)
            blit_effect(surf, sigil, (round(x - center[0]), round(y - center[1])))
            return
        progress = (elapsed - self.THUNDER_WARNING) / (self.THUNDER_INTERVAL - self.THUNDER_WARNING)
        if progress >= 1:
            return
        alpha = round(255 * (1 - progress))
        draw_glow(surf, (x, y), radius, (153, 110, 255), alpha)
        Draw.circle(surf, (216, 201, 255, alpha), (x, y), radius, 2)
        Draw.circle(surf, (155, 213, 255, alpha), (x, y), round(radius * (.25 + .75 * progress)), 2)
        fork = (x - 30, y * .44)
        if not skill_strip(surf, 'orochi-storm-laser', (x + 24, 0), (x, y),
                           max(26, radius * 1.14), vertical=True, opacity=alpha):
            draw_electric_arc(surf, (x + 40, 0), fork, (176, 134, 255), alpha, now, 7, 8)
            draw_electric_arc(surf, fork, (x, y), (209, 183, 255), alpha, now, 13, 7)
        for side in (-1, 1):
            draw_electric_arc(surf, fork, (x + side * (radius - 5), y - 18),
                              (137, 188, 255), alpha, now, side + 21, 3)

    def _draw_slam(self, surf, age):
        index, elapsed = divmod(age, self.SLAM_ROUND)
        if index >= 8:
            return
        bottom = config.GAME_AREA_BOTTOM
        after_impact = elapsed - self.SLAM_IMPACT
        if 0 <= after_impact < 560:
            for lane in self._slam_pair(index):
                self._draw_slam_impact(surf, self._lane_x(lane), bottom, after_impact / 560, lane)
        for head in self._slam_rects(age):
            if after_impact < 0:
                self._draw_slam_trail(surf, head, elapsed)
            self._draw_skill_sprite(surf, self.slam_art, head)

    def _draw_slam_impact(self, surf, x, y, progress, lane):
        fade = round(255 * (1 - progress))
        radius = 12 + round(98 * progress)
        span = 2 * radius + 26
        height = span * .44
        if skill_sprite(surf, 'orochi-slam-fissure', (x, y - height * .35), (span, height), opacity=fade):
            return
        wave = pygame.Rect(x - radius, y - 12 - radius // 4, 2 * radius, 12 + radius // 2)
        Draw.ellipse(surf, (255, 121, 51, fade // 2), wave.inflate(12, 6), 6)
        Draw.ellipse(surf, (255, 220, 139, fade), wave, 2)
        if progress < .55:
            dust_x = round(26 + 46 * progress)
            for side in (-1, 1):
                draw_glow(surf, (x + side * dust_x, y - 11), 35, (187, 100, 65), fade)
        if progress < .35:
            draw_glow(surf, (x, y - 12), 66, (255, 151, 64), round(fade * (1 - progress / .35)))
        for side in (-1, 1):
            crack = [(x, y - 8), (x + 13 * side, y - 20),
                     (x + 31 * side, y - 17), (x + 61 * side, y - 34)]
            for i in range(1, len(crack)):
                px, py = crack[i]
                offset = (5 + i * 4) * side
                plate = (crack[i - 1], (px - offset, py + 13), (px + offset, py + 8),
                         (px + offset, py - 5), crack[i])
                Draw.polygon(surf, (92, 52, 47, fade), plate)
                Draw.lines(surf, (165, 91, 54, fade), False, plate[1:4], 2)
            Draw.lines(surf, (46, 23, 25, fade), False, crack, 7)
            Draw.lines(surf, (255, 162, 72, fade), False, crack, 2)
            Draw.lines(surf, (255, 190, 97, fade), False,
                       (crack[1], (x + 20 * side, y - 38), (x + 37 * side, y - 48)), 2)
            for i in range(8):
                spread = 26 + (i * 17 + lane * 11) % 95
                lift = 34 + (i * 29 + lane * 7) % 86
                px = x + side * (6 + spread * progress)
                py = y - 12 - lift * 4 * progress * (1 - progress)
                size = max(2, round((4 + i % 4) * (1 - progress)))
                Draw.polygon(surf, (97, 50, 44, fade),
                             ((px - size, py), (px, py - size), (px + size, py - 2), (px + 2, py + size)))
                Draw.line(surf, (255, 194, 103, fade), (px - size, py), (px, py - size), 2)
                if i % 2 == 0:
                    Draw.line(surf, (255, 224, 151, fade), (px, py - 14),
                              (px - side * 13 * progress, py - 21), 2)

    def _draw_slam_trail(self, surf, head, elapsed):
        x, y = head.centerx, head.top + 8
        length = round(head.h * 1.8)
        half = head.w / 2
        for scale, color in ((1, (146, 33, 31, 80)), (.84, (207, 48, 29, 110)),
                             (.65, (255, 94, 33, 145)), (.42, (255, 163, 64, 180)),
                             (.19, (255, 230, 170, 225))):
            width = half * scale
            points = [(x - width, y), (x - width * .76, y - length * .25),
                      (x - width * .33, y - length * .62), (x, y - length),
                      (x + width * .33, y - length * .62),
                      (x + width * .76, y - length * .25), (x + width, y)]
            Draw.polygon(surf, color, points)
        for i in range(6):
            drift = (elapsed * 4 + i * 31) % length
            side = 1 if i % 2 else -1
            px = x + side * half * (1 - drift / length)
            Draw.line(surf, (255, 211, 140, 170), (px, y - drift), (px, y - drift - 13), 2)

    def _draw_idle(self, surf, now, visual_scale):
        art = self._idle_frame(now)
        if art is None:
            super().draw(surf, visual_scale=visual_scale)
            return
        body = self._body_art_rect()
        pad = self.IDLE_PADDING
        pad_x = round(body.w * pad / (self.IDLE_ART_SIZE[0] - 2 * pad))
        pad_y = round(body.h * pad / (self.IDLE_ART_SIZE[1] - 2 * pad))
        rect = scale_rect(body.inflate(2 * pad_x, 2 * pad_y), visual_scale)
        if now < self.invincible_until:
            glow = 125 + round(100 * (.5 + .5 * math.sin(now * .012)))
            draw_glow(surf, body.center, max(body.w, body.h) // 2, (89, 169, 255), glow)
            charged = _charged_sprite(art)
            if isinstance(surf, RenderSurface):
                blit_lit_sprite(surf, charged, rect.topleft, (176, 229, 255), 220, charged, logical_size=rect.size)
            else:
                lit = scale_surface_cached(charged, rect.size)
                blit_lit_sprite(surf, lit, rect.topleft, (176, 229, 255), 220, charged)
        else:
            _blit_art(surf, art, rect)

    @staticmethod
    @lru_cache(maxsize=16)
    def _storm_crack_overlay(size_px, logical_size, stage):
        surf = pygame.Surface(size_px, pygame.SRCALPHA)
        view = RenderSurface(surf, logical_size, size_px, (0, 0)) if size_px != logical_size else surf
        w, h = logical_size
        radius = w // 2
        if stage >= 1:
            Draw.lines(view, (98, 76, 121, 185), False,
                       ((w - 3, radius // 2), (radius + 2, radius - 2),
                        (radius + 3, radius + 1), (radius - 1, radius + 3)))
        if stage >= 2:
            Draw.lines(view, (98, 76, 121, 185), False,
                       ((radius + 3, radius + 1), (radius + 4, radius + 4),
                        (radius + 2, h - 3)))
        return surf

    def _draw_storm(self, surf, now, visual_scale):
        art = image_asset(self.sprite_asset)
        body = scale_rect(self._body_art_rect(), visual_scale)
        _blit_art(surf, art or self.surface, body)
        rendered = isinstance(surf, RenderSurface)
        for i, rect in self._active_heads(now):
            rect = scale_rect(rect, visual_scale)
            art = self.bubble_art[i]
            if art is not None:
                _blit_art(surf, art, rect)
            ratio = self.head_hp[i] / (self._head_health_base * self.STORM_HEAD_HP_RATIO)
            crack_stage = 2 if ratio < .35 else (1 if ratio < .75 else 0)
            if art is not None:
                if crack_stage:
                    size_px = (surf.length(rect.w), surf.length(rect.h)) if rendered else rect.size
                    crack = self._storm_crack_overlay(size_px, rect.size, crack_stage)
                    if rendered:
                        surf.blit_pixels(crack, surf.point(rect.topleft))
                    else:
                        surf.blit(crack, rect.topleft)
                continue
            radius = rect.w // 2
            bubble = effect_layer(surf, rect.size)
            Draw.circle(bubble, (*self.BUBBLE_COLORS[i], 150), (radius, radius), radius)
            Draw.circle(bubble, (*self.BUBBLE_COLORS[i], 255), (radius, radius), radius, 2)
            if crack_stage >= 1:
                Draw.lines(bubble, (98, 76, 121, 185), False,
                           ((rect.w - 3, radius // 2), (radius + 2, radius - 2),
                            (radius + 3, radius + 1), (radius - 1, radius + 3)))
            if crack_stage >= 2:
                Draw.lines(bubble, (98, 76, 121, 185), False,
                           ((radius + 3, radius + 1), (radius + 4, radius + 4),
                            (radius + 2, rect.h - 3)))
            blit_effect(surf, bubble, rect.topleft)

    def _draw_bubble_breaks(self, surf, now):
        for particles in self.bubble_breaks:
            particles.draw(surf)

    def _draw_split_snake(self, surf, index, age, rect, visual_scale=1):
        frames = self.split_frames
        art = frames[(age // self.SPLIT_STEP + index * 3) % len(frames)] if frames else None
        self._draw_skill_sprite(surf, art, scale_rect(rect, visual_scale))

    def _draw_side_head(self, surf, now):
        side = self.side_head
        rect = self._side_head_rect(side)
        if self.laser_art is None:
            self._draw_skill_sprite(surf, None, rect)
        else:
            scaled = isinstance(surf, RenderSurface)
            size = surf.length(rect.w) if scaled else rect.w
            art = _turn_fireball(scale_surface_cached(self.laser_art, (size, size)), -side * 24)
            center = surf.point(rect.center) if scaled else rect.center
            blit = surf.blit_pixels if scaled else surf.blit
            blit(art, art.get_rect(center=center).topleft)
        x, y = self._side_mouth(rect, side)
        charge = min(1, max(0, (now - self.side_head_at) / self.SIDE_WARNING))
        radius = round(rect.w * (.11 + charge * .14))
        draw_glow(surf, (x - radius * .42, y), radius, OrochiSideOrb.FIRE, 190)
        draw_glow(surf, (x + radius * .42, y), radius, OrochiSideOrb.ICE, 190)
        Draw.circle(surf, (255, 238, 201, 225), (round(x), round(y)), radius, 2)

    def draw(self, surf, *, visual_scale=1):
        if self._hd_artwork != asset_loader.image_variant():
            self._load_artwork()
        now = config.game_ticks()
        age = self.age(now)
        if self.death_at is not None:
            progress = (now - self.death_at) / self.DEATH_DURATION
            for u, v, color, vx, vy, life in self.death_particles:
                if progress < life:
                    x = self.x + (u - .5) * self.w + vx * progress
                    y = self.y + v * self.h - vy * progress
                    opacity = round(255 * (1 - progress / life))
                    Draw.circle(surf, (*color[:3], opacity), (round(x), round(y)),
                                max(1, round(self.w / 90 * (1 - progress))))
        elif self.skill == 'split':
            if self.split_regroup_at is not None:
                progress = min(1, (now - self.split_regroup_at) / 900)
                for i, (x, y) in enumerate(self.split_positions()):
                    tx, ty = self._mouth(i, now)
                    rect = self._snake_rect(x + (tx - x) * progress, y + (ty - y) * progress)
                    self._draw_split_snake(surf, i, age, rect, visual_scale)
            else:
                for i, (hp, (x, y)) in enumerate(zip(self.split_hp, self.split_positions())):
                    if hp > 0:
                        self._draw_split_snake(surf, i, age, self._snake_rect(x, y), visual_scale)
        elif self.skill == 'laser':
            heads = self._laser_head_rects(age)
            small = max(22, heads[0].w * 2 // 3)
            for i in range(5):
                rect = pygame.Rect(0, 0, small, small)
                rect.center = (round(heads[0].centerx + i * (heads[-1].centerx - heads[0].centerx) / 4), 48)
                self._draw_skill_sprite(surf, self.laser_art, scale_rect(rect, visual_scale))
            for head in heads:
                self._draw_skill_sprite(surf, self.laser_art, scale_rect(head, visual_scale))
            for left, right in zip(heads, heads[1:]):
                draw_electric_arc(surf, left.center, right.center, (150, 196, 255), 220, now, left.x, 2)
            for i, (path, width) in enumerate(zip(self.laser_paths(age), self._laser_widths())):
                color = (255, 46, 39) if i == 1 else (255, 209, 45)
                if age < self.LASER_WARNING:
                    Draw.line(surf, (*color, 125), path[0], path[-1], 2)
                else:
                    x, y = path[0]
                    bottom = path[-1][1]
                    half = width / 2
                    neck = y + 28
                    Draw.polygon(surf, (*color, 100),
                                 ((x - 6, y), (x + 6, y), (x + half + 7, neck),
                                  (x + half + 7, bottom), (x - half - 7, bottom), (x - half - 7, neck)))
                    Draw.polygon(surf, (*color, 245),
                                 ((x - 3, y), (x + 3, y), (x + half, neck),
                                  (x + half, bottom), (x - half, bottom), (x - half, neck)))
                    Draw.line(surf, (255, 247, 220), (x, y), (x, bottom), max(3, width // 5))
                    Draw.circle(surf, (*color, 225), (x, y), 8)
                    Draw.circle(surf, (255, 247, 220), (x, y), 4)
        elif self.skill == 'storm':
            self._draw_storm(surf, now, visual_scale)
        elif self.skill == 'slam':
            self._draw_idle(surf, now, visual_scale)
            self._draw_slam(surf, age)
        else:
            self._draw_idle(surf, now, visual_scale)
        self._draw_bubble_breaks(surf, now)
        if getattr(self, 'side_head', None) is not None:
            self._draw_side_head(surf, now)
