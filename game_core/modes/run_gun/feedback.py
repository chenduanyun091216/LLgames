"""Render authoritative combat events once on each side-scrolling client."""
import math

from ...entities import SkillProjectile, add_defeat_effect, add_hit_effect
from ...render import Draw
from ...sounds import play_sound
from ...visuals import draw_electric_arc
from .skills import FIELDS, FLIGHT


FEEDBACK_TICKS = 26
RING_EVENTS = {'evac_blast': (85, 27), 'evac_rocket': (46, 17), 'evac_warning': (39, 22),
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
            elif color is not None:
                add_hit_effect(explosions, particles, x, y, color, heavy, element=element)
            if kind == 'cover':
                sound = 'evac_ricochet'
            if sound in RING_EVENTS:
                self.rings.append((at, x, y, color, *RING_EVENTS[sound]))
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


ROUND_TRAILS = {'pistol': (14, 3), 'rifle': (27, 3), 'shotgun': (11, 4), 'sniper': (40, 5)}


def draw_round(target, bullet):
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
    if not -155 < x < 1115 and kind != 'lightning_link':
        return
    if kind in FLIGHT:
        tint = (99, 191, 248) if kind == 'ice_ball' else (244, 125, 69)
        Draw.line(target, tint, (x - dx * 3, y - dy * 3), (x, y), 4)
        SkillProjectile(x, y, math.degrees(math.atan2(dx, -dy)), 0, kind).draw(target)
    elif kind == 'fire_wall':
        radius = FIELDS[kind][0]
        Draw.ellipse(target, (142, 71, 47), (x - radius, y + 12, radius * 2, 20))
        for i in range(11):
            px = x - radius + 8 + i * (radius * 2 - 16) / 10
            lift = 26 + 20 * math.sin(tick * .18 + i * 1.7) ** 2
            Draw.polygon(target, (211, 88, 39), ((px - 12, y + 23), (px - 4, y - lift), (px + 11, y + 23)))
            Draw.polygon(target, (255, 169, 70), ((px - 6, y + 21), (px - 2, y - lift * .66), (px + 6, y + 21)))
            spark_y = y + 18 - (tick * 2.4 + i * 11) % 67
            Draw.circle(target, (249, 196, 99), (px + i % 3 * 3, spark_y), 2)
    elif kind == 'ice_floor':
        radius = FIELDS[kind][0]
        for i in range(8):
            px = x - radius + 8 + i * 17
            height = 29 + i % 3 * 7
            crystal = ((px - 8, y + 21), (px - 6, y - 7), (px + 4, y - height), (px + 10, y + 18))
            Draw.polygon(target, (58, 144, 203), crystal)
            Draw.line(target, (188, 236, 254), crystal[2], crystal[0], 2)
            Draw.line(target, (116, 207, 241), crystal[2], crystal[3], 1)
        Draw.line(target, (186, 241, 253), (x - radius, y + 24), (x + radius, y + 24), 2)
    elif kind == 'magnetic_storm':
        radius = FIELDS[kind][0]
        spread = min(1, .36 + age / 15)
        for i in range(3):
            width, height = spread * (radius * 2 - 29 * i), spread * (94 + 9 * i)
            box = (x - width / 2, y - height / 2, width, height)
            angle = age * .09 + i * math.tau / 3
            Draw.arc(target, (153 + i * 29, 104 + i * 14, 231), box, angle, angle + 4.7, 2)
            orbit = x + width / 2 * math.cos(angle), y - height / 2 * math.sin(angle)
            Draw.circle(target, (229, 215, 253), orbit, 4 - i)
        draw_electric_arc(target, (x - radius * .69, y), (x + radius * .69, y + 8),
                          (176, 125, 255), 240, tick * 16, thickness=2)
    elif kind == 'lightning_link':
        draw_electric_arc(target, (x, y), (dx - camera, dy), (168, 118, 250), 250, tick * 16, seed=round(x))
    elif kind == 'lightning':
        Draw.circle(target, (201, 175, 249), (x, y), 7 + age * 1.5, 2)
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
