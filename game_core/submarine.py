"""Driveable supply drop and its automatic attacks."""
import math

import pygame

from . import config
from .asset_loader import image_asset, scale_surface_cached
from .render import Draw, RenderSurface
from .skill_art import skill_sprite
from .visuals import draw_glow, draw_missile_trail

DROP_CHANCE = .20
BOARD_MS = 1000
DRIVE_MS = 60000
TORPEDO_INTERVAL_MS = 5000
SONAR_INTERVAL_MS = 15000
HULL_HITS = 3
HULL_SIZE = (65, 112)
IMPACT_EFFECTS = ('torpedo', 'sonar_break', 'sonar_hit')


class Submarine:
    def __init__(self):
        self.x = config.battle_center_x()
        self.y = config.SCREEN_HEIGHT / 2
        self.pilot = self.boarding = None
        self.boarding_since = 0
        self.expires_at = 0
        self.hits_left = HULL_HITS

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


class Torpedo:
    ARM_MS = 1000
    LIFE_MS = 4500
    SPEED = 20
    BLAST_RADIUS = 110
    TRAIL_POINTS = 12

    def __init__(self, origin, now, credit):
        self.x, self.y = origin
        self.launch_at = now + self.ARM_MS
        self.credit = credit
        self.direction = -math.pi / 2
        self.trail = []

    def advance(self, hitboxes):
        start = (self.x, self.y)
        if hitboxes:
            aim = min(hitboxes, key=lambda rect: math.dist(rect.center, start))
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
        if now < self.launch_at:
            charge = max(0, 1 - (self.launch_at - now) / self.ARM_MS)
            radius = round(19 + 3 * math.sin(charge * math.tau * 2))
            draw_glow(surface, center, 27, (40, 239, 223), round(120 + 90 * charge))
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
        draw_glow(surface, center, 22, (46, 253, 254), 195)
        if not skill_sprite(surface, 'torpedo', center, (25, 39), angle=angle):
            Draw.line(surface, (255, 180, 52), point(-9), point(9), 9)
            Draw.circle(surface, (190, 255, 248), point(9), 4)


class Sonar:
    TRAVEL_MS = 650
    ANGLES = tuple(math.radians(-155 + i * 130 / 24) for i in range(25))

    def __init__(self, origin, now, credit):
        self.x, self.y = origin
        self.started_at = now
        self.reach = math.hypot(config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT, config.GAME_AREA_BOTTOM)
        self.credit = credit
        self.hit = set()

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
        if any(rect.clipline(a, b) for a, b in zip(sector, sector[1:] + sector[:1])):
            return True
        # A rectangle wholly inside the convex sector does not intersect its edges.
        x, y = rect.center
        return all((bx - ax) * (y - ay) >= (by - ay) * (x - ax)
                   for (ax, ay), (bx, by) in zip(sector, sector[1:] + sector[:1]))
