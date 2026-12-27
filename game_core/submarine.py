"""Driveable supply drop and its automatic attacks."""
import math

import pygame

from . import config
from .asset_loader import image_asset, scale_surface_cached
from .render import Draw, RenderSurface
from .skill_art import skill_sprite
from .visuals import draw_glow, draw_missile_trail

DROP_CHANCE = .35
BOARD_MS = 1000
DRIVE_MS = 60000
TORPEDO_INTERVAL_MS = 3000
SONAR_INTERVAL_MS = 10000
HULL_HITS = 3
HULL_SIZE = (65, 112)
SONAR_DIAL_OFFSET = (0, -19)
SONAR_DIAL_SIZE = 24
PILOT_AVATAR_SIZE = 22
_DIAL_BASE_CACHE = {}
_DIAL_TEXT_CACHE = {}
_AVATAR_CACHE = {}


def _dial_digit_surfaces(label, font_size, text_color):
    key = (label, font_size, text_color)
    cached = _DIAL_TEXT_CACHE.get(key)
    if cached is not None:
        return cached
    font = config.make_font(font_size, bold=True)
    pair = (font.render(label, True, (4, 14, 22)), font.render(label, True, text_color))
    if len(_DIAL_TEXT_CACHE) >= 48:
        _DIAL_TEXT_CACHE.clear()
    _DIAL_TEXT_CACHE[key] = pair
    return pair
_CHARACTER_HEAD_CROPS = {
    'fire': (0.56, 0.25, 0.44),
    'ice': (0.52, 0.24, 0.46),
    'water': (0.52, 0.24, 0.44),
    'radiation': (0.50, 0.24, 0.45),
    'fisher': (0.50, 0.23, 0.44),
}


def pilot_avatar(character, size=64):
    """Return a cached circular porthole avatar for the submarine pilot."""
    role = character if character in _CHARACTER_HEAD_CROPS else 'fisher'
    key = (role, size)
    cached = _AVATAR_CACHE.get(key)
    if cached is not None:
        return cached
    asset_name = 'players/player1.png' if role == 'fisher' else f'players/player_{role}.png'
    art = image_asset(asset_name)
    if art is None:
        return None

    scale = 2
    hi = size * scale
    badge = pygame.Surface((hi, hi), pygame.SRCALPHA)
    center = hi // 2
    ring_r = hi // 2 - 2 * scale
    border = max(3, round(hi * 0.085))
    inner_r = ring_r - border

    # Dark outer rim + warm metallic ring + dark cyan porthole interior
    pygame.draw.circle(badge, (16, 24, 32, 245), (center, center), ring_r + 2 * scale)
    pygame.draw.circle(badge, (245, 200, 92, 255), (center, center), ring_r)
    pygame.draw.circle(badge, (20, 38, 48, 255), (center, center), inner_r)

    # Crop head region from character bounding rect
    bounds = art.get_bounding_rect()
    fx, fy, fsize = _CHARACTER_HEAD_CROPS[role]
    side = max(1, int(bounds.height * fsize))
    cx = int(bounds.x + bounds.width * fx)
    cy = int(bounds.y + bounds.height * fy)
    crop_rect = pygame.Rect(cx - side // 2, cy - side // 2, side, side).clip(art.get_rect())
    head = art.subsurface(crop_rect)

    inner_d = inner_r * 2
    head_scaled = pygame.transform.smoothscale(head, (int(inner_d * 1.08), int(inner_d * 1.08)))
    masked = pygame.Surface((inner_d, inner_d), pygame.SRCALPHA)
    hx = (inner_d - head_scaled.get_width()) // 2
    hy = int((inner_d - head_scaled.get_height()) * 0.35)
    masked.blit(head_scaled, (hx, hy))
    mask = pygame.Surface((inner_d, inner_d), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (inner_r, inner_r), inner_r)
    masked.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    badge.blit(masked, (center - inner_r, center - inner_r))

    # Subtle glass sheen arc on top-left inside porthole
    sheen_rect = pygame.Rect(center - inner_r + 2 * scale, center - inner_r + scale,
                             inner_d - 4 * scale, inner_d - 4 * scale)
    pygame.draw.arc(badge, (255, 255, 255, 115), sheen_rect, math.radians(115), math.radians(165), max(2, scale))

    result = pygame.transform.smoothscale(badge, (size, size))
    _AVATAR_CACHE[key] = result
    return result
TORPEDO_OFFSETS = ((-32, -HULL_SIZE[1] // 2 + 4), (32, -HULL_SIZE[1] // 2 + 4))
IMPACT_EFFECTS = ('torpedo', 'sonar_break', 'sonar_hit')


class Submarine:
    def __init__(self):
        self.x = config.battle_center_x()
        self.y = config.SCREEN_HEIGHT / 2
        self.pilot = self.boarding = None
        self.boarding_since = 0
        self.expires_at = 0
        self.next_sonar = 0
        self.hits_left = HULL_HITS
        self._dial_fonts = {}

    def update(self, players, now):
        if self.pilot is not None:
            return
        deck = pygame.Rect(0, 0, *HULL_SIZE)
        deck.center = round(self.x), round(self.y)
        if self.boarding not in players or not deck.colliderect(self.boarding.rect()):
            self.boarding = next((p for p in players if deck.colliderect(p.rect())), None)
            self.boarding_since = now
        if self.boarding is not None and now - self.boarding_since >= BOARD_MS:
            self.pilot, self.boarding = self.boarding, None
            self.expires_at = now + DRIVE_MS
            self.next_torpedo = now + TORPEDO_INTERVAL_MS
            self.next_sonar = now + SONAR_INTERVAL_MS

    def draw(self, surface, now):
        x, y = self.pilot.rect().center if self.pilot is not None else (self.x, self.y)
        cx, cy = round(x), round(y)
        art = image_asset('ui/submarine.png')
        if art is not None:
            pos = cx - HULL_SIZE[0] // 2, cy - HULL_SIZE[1] // 2
            if isinstance(surface, RenderSurface):
                surface.blit(art, pos, logical_size=HULL_SIZE, static=True)
            else:
                surface.blit(scale_surface_cached(art, HULL_SIZE), pos)
        bar_y = min(cy + HULL_SIZE[1] // 2 + 3, config.GAME_AREA_BOTTOM - 8)
        if self.pilot is None:
            fraction = (now - self.boarding_since) / BOARD_MS if self.boarding else 0
        else:
            fraction = (self.expires_at - now) / DRIVE_MS
            for index in range(HULL_HITS):
                color = (255, 216, 110) if index < self.hits_left else (63, 83, 99)
                Draw.rect(surface, color, (cx - 20 + 14 * index, bar_y - 7, 11, 4), border_radius=2)
        Draw.rect(surface, (16, 33, 49), (cx - 32, bar_y, 64, 6), border_radius=3)
        fill = round(62 * max(0, min(1, fraction)))
        if fill:
            Draw.rect(surface, (114, 250, 237), (cx - 31, bar_y + 1, fill, 4), border_radius=2)
        if self.pilot is not None and getattr(self, 'next_sonar', 0) > 0:
            self._draw_sonar_dial(surface, cx + SONAR_DIAL_OFFSET[0], cy + SONAR_DIAL_OFFSET[1], now)

    def _draw_sonar_dial(self, surface, cx, cy, now):
        rem_ms = max(0, self.next_sonar - now)
        fraction = max(0.0, min(1.0, 1.0 - rem_ms / SONAR_INTERVAL_MS))
        seconds = max(0, math.ceil(rem_ms / 1000))
        ready_soon = rem_ms <= 1000
        # Render at 3x supersampling for crisp tech-gauge arcs, ticks, and digits.
        scale = 3
        size = SONAR_DIAL_SIZE
        hi = size * scale
        base = _DIAL_BASE_CACHE.get(hi)
        if base is None:
            base = pygame.Surface((hi, hi), pygame.SRCALPHA)
            c = hi // 2
            outer_r = hi // 2 - 2
            # Outer metal housing + subtle cyan bezel
            pygame.draw.circle(base, (12, 22, 30, 245), (c, c), outer_r)
            pygame.draw.circle(base, (58, 178, 198, 220), (c, c), outer_r - 1, max(1, scale // 2 + 1))
            face_r = outer_r - 4
            pygame.draw.circle(base, (6, 22, 32, 240), (c, c), face_r)
            # Subtle radar crosshair & inner ring
            pygame.draw.circle(base, (44, 130, 146, 85), (c, c), int(face_r * 0.56), 1)
            pygame.draw.line(base, (44, 130, 146, 65), (c - face_r + 6, c), (c + face_r - 6, c), 1)
            pygame.draw.line(base, (44, 130, 146, 65), (c, c - face_r + 6), (c, c + face_r - 6), 1)
            # 12 dial tick marks
            for i in range(12):
                angle = -math.pi / 2 + i * (math.tau / 12)
                major = (i % 3 == 0)
                r0 = face_r - (7 if major else 4)
                r1 = face_r - 1
                p0 = (c + math.cos(angle) * r0, c + math.sin(angle) * r0)
                p1 = (c + math.cos(angle) * r1, c + math.sin(angle) * r1)
                color = (145, 245, 255, 200) if major else (82, 175, 192, 130)
                pygame.draw.line(base, color, p0, p1, 2 if major else 1)
            ring_r = hi // 2 - 10
            pygame.draw.arc(base, (22, 62, 76, 210), pygame.Rect(c - ring_r, c - ring_r, ring_r * 2, ring_r * 2),
                            0, math.tau, 4)
            _DIAL_BASE_CACHE[hi] = base

        rendered = isinstance(surface, RenderSurface)
        target_px = surface.length(size) if rendered else size
        sweep_step = round(((now * 0.0045) % math.tau) * 16)
        frac_step = round(fraction * 72)
        dial_key = (target_px, seconds, ready_soon, frac_step, sweep_step)
        cached_dial = getattr(self, '_dial_rendered', None)
        if cached_dial is not None and cached_dial[0] == dial_key:
            out = cached_dial[1]
        else:
            dial = getattr(self, '_dial_scratch', None)
            if dial is None or dial.get_size() != (hi, hi):
                dial = self._dial_scratch = pygame.Surface((hi, hi), pygame.SRCALPHA)
            dial.fill((0, 0, 0, 0))
            dial.blit(base, (0, 0))
            c = hi // 2
            ring_r = hi // 2 - 10
            ring_rect = pygame.Rect(c - ring_r, c - ring_r, ring_r * 2, ring_r * 2)

            # Sweeping sonar beam line inside face
            sweep_angle = -math.pi / 2 + (now * 0.0045) % math.tau
            sweep_end = (c + math.cos(sweep_angle) * (ring_r - 3), c + math.sin(sweep_angle) * (ring_r - 3))
            pygame.draw.line(dial, (92, 245, 255, 95), (c, c), sweep_end, 2)

            # Active cooldown progress arc starting at 12 o'clock clockwise
            if fraction > 0.01:
                arc_color = (255, 224, 118, 255) if ready_soon else (78, 242, 255, 255)
                start = math.pi / 2 - fraction * math.tau
                end = math.pi / 2
                pygame.draw.arc(dial, arc_color, ring_rect, start, end, 4)
                # Glowing head dot on arc tip
                tip_angle = -math.pi / 2 + fraction * math.tau
                tip = (round(c + math.cos(tip_angle) * ring_r), round(c + math.sin(tip_angle) * ring_r))
                pygame.draw.circle(dial, (235, 255, 255, 255), tip, 3)

            # Center countdown numeral (cached glyphs)
            label = str(seconds)
            font_size = round(hi * (0.40 if len(label) <= 1 else 0.34))
            text_color = (255, 236, 150) if ready_soon else (225, 255, 255)
            shadow, text = _dial_digit_surfaces(label, font_size, text_color)
            dial.blit(shadow, shadow.get_rect(center=(c + 1, c + 2)))
            dial.blit(text, text.get_rect(center=(c, c + 1)))

            out = pygame.transform.smoothscale(dial, (target_px, target_px))
            self._dial_rendered = (dial_key, out)

        pos = (cx - size // 2, cy - size // 2)
        if rendered:
            surface.blit_pixels(out, surface.point(pos))
        else:
            surface.blit(out, pos)


class Torpedo:
    ARM_MS = 1000
    LIFE_MS = 4500
    SPEED = 10
    BASE_DAMAGE = 6
    BLAST_RADIUS = 110
    TRAIL_POINTS = 12
    BASE_SIZE = (34, 53)
    MIN_CHARGE_SCALE = 0.35

    def __init__(self, origin, now, credit, offset=(0, 0), owner=None):
        self.x, self.y = origin
        self.launch_at = now + self.ARM_MS
        self.credit = credit
        self.offset = offset
        self.owner = owner
        self.direction = -math.pi / 2
        self.trail = []
        self.target = None

    def follow(self, center):
        self.x = center[0] + self.offset[0]
        self.y = max(20, center[1] + self.offset[1])

    def visual_scale(self, now):
        if now >= self.launch_at:
            return 1.0
        charge = max(0.0, min(1.0, 1.0 - (self.launch_at - now) / self.ARM_MS))
        return self.MIN_CHARGE_SCALE + (1.0 - self.MIN_CHARGE_SCALE) * charge

    def advance(self, hitboxes, aim_hitboxes=None):
        start = (self.x, self.y)
        aim_pool = hitboxes if aim_hitboxes is None else aim_hitboxes
        if aim_pool:
            aim = min(aim_pool, key=lambda rect: math.dist(rect.center, start))
            dx, dy = aim.centerx - self.x, aim.centery - self.y
            target_direction = math.atan2(dy, dx)
            turn = math.remainder(target_direction - self.direction, math.tau)
            # Turn gradually at range and aim directly at targets already close enough to hit.
            limit = .32 if math.hypot(dx, dy) > 4 * self.SPEED else math.pi
            self.direction += max(-limit, min(limit, turn))
        end = (self.x + self.SPEED * math.cos(self.direction),
               self.y + self.SPEED * math.sin(self.direction))
        impacts = [segment[0] for rect in hitboxes if (segment := rect.inflate(10, 10).clipline(start, end))]
        self.x, self.y = min(impacts, key=lambda point: math.dist(start, point)) if impacts else end
        point = (round(self.x), round(self.y))
        if not self.trail:
            self.trail.append(tuple(map(round, start)))
        self.trail.append(point)
        if len(self.trail) > self.TRAIL_POINTS:
            del self.trail[0]
        return bool(impacts)

    def draw(self, surface, now):
        dx, dy = math.cos(self.direction), math.sin(self.direction)

        def point(along, side=0):
            return self.x + dx * along - dy * side, self.y + dy * along + dx * side

        center = point(0)
        scale = self.visual_scale(now)
        if now < self.launch_at:
            charge = max(0, 1 - (self.launch_at - now) / self.ARM_MS)
            radius = max(4, round((19 + 3 * math.sin(charge * math.tau * 2)) * scale))
            draw_glow(surface, center, max(1, round(27 * scale)), (40, 239, 223), round(120 + 90 * charge))
            bounds = pygame.Rect(0, 0, 2 * radius, 2 * radius)
            bounds.center = center
            Draw.circle(surface, (48, 155, 169), center, radius, 1)
            for index in range(8):
                start = index * math.pi / 4 + charge
                Draw.arc(surface, (83, 255, 237), bounds, start, start + .48, 2)
            angle = math.pi / 2 + charge * math.tau
            Draw.arc(surface, (143, 255, 246), bounds, angle, angle + .35 + charge * 5.4, 2)
        else:
            trail = getattr(self, 'trail', ())
            for x, y in trail[-7:]:
                draw_glow(surface, (x, y), 22, (18, 229, 251), 126)
            draw_missile_trail(surface, trail, 7, blue=True)
            if len(trail) > 1:
                Draw.lines(surface, (208, 255, 255), False, trail[-5:], 2)
                for i, (x, y) in enumerate(trail[:-2:2]):
                    Draw.circle(surface, (105, 211, 228), (x + (-1) ** i * 5, y), 2, 1)
            draw_glow(surface, point(-9), 20, (50, 224, 242), 180)
        angle = round(-90 - math.degrees(self.direction)) % 360
        draw_glow(surface, center, max(1, round(22 * scale)), (46, 253, 254), 195)
        size = (self.BASE_SIZE[0] * scale, self.BASE_SIZE[1] * scale)
        if not skill_sprite(surface, 'torpedo', center, size, angle=angle):
            Draw.line(surface, (255, 180, 52), point(-9 * scale), point(9 * scale), max(1, round(9 * scale)))
            Draw.circle(surface, (190, 255, 248), point(9 * scale), max(1, round(4 * scale)))


class Sonar:
    TRAVEL_MS = 650
    ANGLES = tuple(math.radians(-155 + i * 130 / 24) for i in range(25))

    def __init__(self, origin, now, credit):
        self.x, self.y = origin
        self.started_at = now
        self.reach = math.hypot(config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT, config.GAME_AREA_BOTTOM)
        self.credit = credit
        self.hit = set()

    def follow(self, center):
        self.x = center[0]
        self.y = center[1] - HULL_SIZE[1] // 2

    def outline(self, now, fraction=1):
        progress = max(0, min(1, (now - self.started_at) / self.TRAVEL_MS))
        radius = self.reach * progress * fraction
        return [(self.x + radius * math.cos(angle), self.y + radius * math.sin(angle))
                for angle in self.ANGLES]

    def draw(self, surface, now):
        progress = (now - self.started_at) / self.TRAVEL_MS
        if not 0 < progress < 1:
            return
        radius = self.reach * progress
        fade = min(1, (1 - progress) * 5)
        # The painted leading arc and emitter sit at 3.4% and 98.6% of the texture.
        height = radius / .952
        width = radius * 2 * math.sin(math.radians(65)) / .935
        center = (self.x, self.y - height * .486)
        if not skill_sprite(surface, 'submarine-sonar', center, (width, height), opacity=round(255 * fade)):
            for fraction in (.25, .5, .75, 1):
                Draw.lines(surface, (143, 255, 246), False, self.outline(now, fraction), 2)
        draw_glow(surface, (self.x, self.y), 24, (78, 243, 242), round(220 * fade))

    @staticmethod
    def intersects(rect, sector):
        # Fast AABB broad-phase rejection before checking convex polygon edges.
        if not sector:
            return False
        min_x = max_x = sector[0][0]
        min_y = max_y = sector[0][1]
        for px, py in sector[1:]:
            if px < min_x:
                min_x = px
            elif px > max_x:
                max_x = px
            if py < min_y:
                min_y = py
            elif py > max_y:
                max_y = py
        if rect.right < min_x or rect.left > max_x or rect.bottom < min_y or rect.top > max_y:
            return False
        ax, ay = sector[-1]
        for bx, by in sector:
            if rect.clipline((ax, ay), (bx, by)):
                return True
            ax, ay = bx, by
        # A rectangle wholly inside the convex sector does not intersect its edges.
        x, y = rect.center
        ax, ay = sector[-1]
        for bx, by in sector:
            if (bx - ax) * (y - ay) < (by - ay) * (x - ax):
                return False
            ax, ay = bx, by
        return True
