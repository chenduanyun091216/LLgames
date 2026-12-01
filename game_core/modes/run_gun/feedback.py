"""Render authoritative combat events once on each side-scrolling client."""
import math

from ...entities import SkillProjectile, add_defeat_effect, add_hit_effect
from ...render import Draw
from ...sounds import play_sound
from .skills import FLIGHT, GRENADE_GRAVITY, ICE_WALL_RADIUS, ICE_WALL_TICKS, ice_wall_blades


FEEDBACK_TICKS = 26
RING_EVENTS = {'evac_blast': (85, 27), 'evac_grenade_blast': (85, 29), 'evac_fire_block': (47, 18),
               'evac_rocket': (46, 17), 'evac_warning': (39, 22),
               'evac_boss_phase': (95, 32), 'evac_cargo': (46, 26), 'evac_wave': (48, 24),
               'evac_objective': (58, 28), 'evac_alarm': (44, 27), 'evac_boss_down': (137, 48)}


class CombatFeedback:
    def __init__(self):
        self.explosions = []
        self.particles = []
        self.rings = []
        self.clock = 0
        self.last_event = 0
        self.sound_at = {}

    @staticmethod
    def age(effects, ticks):
        for effect in effects:
            for _ in range(ticks):
                effect.update()
        effects[:] = [effect for effect in effects if not effect.is_dead()]

    def sync(self, events, clock, camera, width, *, audible=True):
        if clock > self.clock:
            self.age(self.explosions, min(FEEDBACK_TICKS, clock - self.clock))
            self.age(self.particles, min(FEEDBACK_TICKS, clock - self.clock))
            self.clock = clock
        self.rings[:] = [ring for ring in self.rings if clock - ring[0] < ring[-1]]
        sounds = set()
        for number, at, kind, x, y, color, heavy, element in events:
            if number <= self.last_event:
                continue
            self.last_event = number
            age = clock - at
            if age < 0 or age >= FEEDBACK_TICKS or not camera - 160 < x < camera + width + 160:
                continue
            explosions, particles = [], []
            sound = kind
            if kind == 'kill':
                add_defeat_effect(explosions, particles, x, y, heavy=heavy, frozen=element == 'ice')
                if heavy:
                    add_defeat_effect(explosions, particles, x - 29, y + 18)
                    add_defeat_effect(explosions, particles, x + 37, y - 12)
                    sound = 'evac_boss_down'
                    color = (255, 183, 107)
            elif kind == 'evac_grenade_blast':
                add_defeat_effect(explosions, particles, x, y, heavy=True)
                add_hit_effect(explosions, particles, x, y - 9, (255, 213, 133), True, element='fire')
                sound = 'evac_blast'
            elif color is not None:
                add_hit_effect(explosions, particles, x, y, color, heavy, element=element)
            if kind in ('cover', 'evac_fire_block'):
                sound = 'evac_ricochet'
            ring = RING_EVENTS.get(kind) or RING_EVENTS.get(sound)
            if ring:
                self.rings.append((at, x, y, color, *ring))
            self.age(explosions, age)
            self.age(particles, age)
            self.explosions.extend(explosions)
            self.particles.extend(particles)
            if audible and age <= 9 and at >= self.sound_at.get(sound, -10) + 4:
                sounds.add(sound)
                self.sound_at[sound] = at
        for sound in sounds:
            play_sound(sound)

    def draw(self, target):
        for effect in (*self.explosions, *self.particles):
            effect.draw(target)
        for start, x, y, color, radius, duration in self.rings:
            life = (self.clock - start) / duration
            expand = max(3, radius * (1 - (1 - life) ** 2))
            tint = tuple(round(channel * (1 - .49 * life)) for channel in (color or (255, 205, 130)))
            Draw.circle(target, tint, (x, y), expand, max(1, 4 - 3 * life))
            for i in range(8):
                angle = i * math.tau / 8 + start * .23
                dx, dy = math.cos(angle), math.sin(angle)
                Draw.line(target, tint, (x + dx * expand * .85, y + dy * expand * .85),
                          (x + dx * expand * 1.13, y + dy * expand * 1.13), 2)


ROUND_TRAILS = {'pistol': (18, 5), 'rifle': (33, 5), 'shotgun': (15, 6), 'sniper': (47, 7)}


def draw_round(target, bullet):
    if getattr(bullet, 'sniper_missile', False) or getattr(bullet, 'sniper_submissile', False):
        bullet.draw(target)
        return
    length, width = ROUND_TRAILS[bullet.weapon_name]
    direction = math.radians(bullet.angle)
    head = bullet.x, bullet.y
    tail = bullet.x - length * math.sin(direction), bullet.y + length * math.cos(direction)
    color = tuple(bullet.color)
    shadow = tuple(round(channel * .44) for channel in color)
    Draw.line(target, shadow, tail, head, width + 3)
    Draw.line(target, color, tail, head, width)
    Draw.circle(target, color, head, width + 1)
    Draw.circle(target, (255, 248, 221), head, max(2, width - 1))


def draw_skill(target, effect, camera, tick):
    kind, x, y, dx, dy, start = effect
    x -= camera
    age = max(0, tick - start)
    if kind == 'ice_floor':
        draw_ice_wall(target, effect, camera, age)
        return
    if not -155 < x < 1115:
        return
    if kind in FLIGHT:
        if kind == 'grenade':
            # Reconstruct recent positions along the arc from the current velocity.
            for past in range(min(12, age), 0, -3):
                trail = (x - dx * past, y - dy * past + GRENADE_GRAVITY * past * (past + 1) / 2)
                Draw.circle(target, (232, 173, 96), trail, 4 - past / 5)
            Draw.circle(target, (253, 194, 106), (x, y), 13, 1)
        else:
            tint = (99, 191, 248) if kind == 'ice_ball' else (244, 125, 69)
            Draw.line(target, tint, (x - dx * 3, y - dy * 3), (x, y), 4)
        SkillProjectile(x, y, math.degrees(math.atan2(dx, -dy)), 0, kind).draw(target)
    elif kind in ('water_heal', 'water_boost'):
        tint = (111, 240, 207) if kind == 'water_heal' else (94, 206, 248)
        radius = 16 + age * 1.12
        Draw.ellipse(target, tint, (x - radius, y - 11, radius * 2, 34), 2)
        for i in range(6):
            phase = i * math.tau / 6 + tick * .07
            Draw.circle(target, tint, (x + math.cos(phase) * radius, y + 11 - (age * 2 + i * 7) % 46), 3, 1)
        if kind == 'water_heal':
            Draw.line(target, tint, (x - 6, y - 17 - age * .6), (x + 6, y - 17 - age * .6), 2)
            Draw.line(target, tint, (x, y - 23 - age * .6), (x, y - 11 - age * .6), 2)


def draw_ice_wall(target, effect, camera, age):
    radius = ICE_WALL_RADIUS * max(.25, min(1, (ICE_WALL_TICKS - age) / 7))
    for world_x, y, dx, dy in ice_wall_blades(effect, age):
        x = world_x - camera
        if not -55 < x < 1015:
            continue
        fx, fy = dx * radius, dy * radius
        sx, sy = -fy, fx
        crest = (x + fx * .72 - sx * .58, y + fy * .72 - sy * .58)
        lower = (x + sx, y + sy)
        back = (x - fx * .7 + sx * .49, y - fy * .7 + sy * .49)
        tip = (x - sx, y - sy)
        facet = (x + fx * .18 - sx * .15, y + fy * .18 - sy * .15)
        Draw.line(target, (64, 147, 196), (x - fx * 1.9, y - fy * 1.9), facet, 3)
        Draw.polygon(target, (40, 106, 159), (crest, lower, back, tip))
        Draw.polygon(target, (123, 219, 249), (crest, lower, facet))
        Draw.polygon(target, (198, 242, 255), (crest, lower, back, tip), 2)
        Draw.line(target, (218, 249, 255), crest, facet, 2)


def draw_fire_shield(target, x, y, tick, low):
    y -= 20 if low else 32
    height = 27 if low else 38
    outline = (x - 38, y - height, 76, height * 2)
    Draw.ellipse(target, (171, 65, 32), outline, 2)
    for i in range(3):
        angle = (tick * .16 + i * math.tau / 3) % math.tau
        Draw.arc(target, (241, 110, 47), outline, angle, angle + 1.56, 5)
        Draw.arc(target, (255, 199, 103), outline, angle + .24, angle + 1.56, 2)
        end = angle + 1.56
        spark = (x + 43 * math.cos(end - .13), y - (height + 5) * math.sin(end - .13))
        Draw.circle(target, (255, 216, 140), spark, 3)
