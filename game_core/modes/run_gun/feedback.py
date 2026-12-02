"""Render authoritative combat events once on each side-scrolling client."""
import math

from ...entities import Explosion, SkillProjectile, add_defeat_effect, add_hit_effect
from ...render import Draw
from ...sounds import play_sound
from ...visuals import draw_electric_arc
from .skills import FLIGHT, GRENADE_GRAVITY, ICE_WALL_RADIUS, ICE_WALL_TICKS, ice_wall_blades
from .tactical import ARC, SAW, MAGNET, SWARM


FEEDBACK_TICKS = 26
# Keep the first impacts at full detail. A dense blast still marks each subsequent contact.
TOUCH_FULL_EXPLOSIONS = 4
RING_EVENTS = {'evac_blast': (85, 27), 'evac_grenade_blast': (85, 29), 'evac_fire_block': (72, 18),
               'evac_mortar_impact': (54, 16),
               'evac_rocket': (46, 17), 'evac_warning': (39, 22),
               'evac_boss_phase': (95, 32), 'evac_cargo': (46, 26), 'evac_wave': (48, 24),
               'evac_objective': (58, 28), 'evac_alarm': (44, 27), 'evac_boss_down': (137, 48)}
CAMERA_IMPULSES = {'kill': 2, 'evac_shield_break': 3, 'evac_rocket': 3, 'evac_mortar_impact': 4,
                   'evac_blast': 5, 'evac_boss_down': 7}
KICK_TICKS = 10


class CombatFeedback:
    def __init__(self):
        self.explosions = []
        self.particles = []
        self.rings = []
        self.fragments = []
        self.kick_at, self.kick_strength = -KICK_TICKS, 0
        self.clock = 0
        self.last_event = 0
        self.last_sortie_audio = 0
        self.sound_at = {}

    def sortie_audio(self, episode, audible):
        serial, sound = getattr(episode, 'audio', (0, None))
        if audible and serial > self.last_sortie_audio:
            play_sound(sound)
        self.last_sortie_audio = serial

    def kick_envelope(self, start):
        return max(0, 1 - (self.clock - start) / KICK_TICKS) ** 2

    def camera_kick(self):
        age = self.clock - self.kick_at
        return round(self.kick_strength * self.kick_envelope(self.kick_at) * math.cos(age * .98))

    @staticmethod
    def age(effects, ticks):
        if not ticks:
            return
        if ticks >= FEEDBACK_TICKS:
            effects.clear()
            return
        for effect in effects:
            for _ in range(ticks):
                effect.update()
        effects[:] = [effect for effect in effects if not effect.is_dead()]

    def sync(self, events, clock, camera, width, *, audible=True, touch=False):
        if clock > self.clock:
            self.age(self.explosions, clock - self.clock)
            self.age(self.particles, clock - self.clock)
            self.clock = clock
        self.rings[:] = [ring for ring in self.rings if clock - ring[0] < ring[-1]]
        self.fragments[:] = [fragment for fragment in self.fragments if clock - fragment[0] < FEEDBACK_TICKS]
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
            if kind == 'kill' and heavy:
                sound = 'evac_boss_down'
                color = (255, 183, 107)
            elif kind == 'evac_grenade_blast':
                sound = 'evac_blast'
            elif kind in ('cover', 'evac_fire_block'):
                sound = 'evac_ricochet'

            if touch and len(self.explosions) >= TOUCH_FULL_EXPLOSIONS:
                if color is not None or kind == 'kill':
                    tint = color or ((137, 220, 255) if element == 'ice' else (255, 185, 70))
                    explosions.append(Explosion(x, y, tint, 5 if heavy or kind == 'kill' else 2,
                                                heavy=heavy, element=element))
            elif kind == 'kill':
                add_defeat_effect(explosions, particles, x, y, heavy=heavy, frozen=element == 'ice')
                if heavy:
                    add_defeat_effect(explosions, particles, x - 29, y + 18)
                    add_defeat_effect(explosions, particles, x + 37, y - 12)
            elif kind == 'evac_grenade_blast':
                add_defeat_effect(explosions, particles, x, y, heavy=True)
                add_hit_effect(explosions, particles, x, y - 9, (255, 213, 133), True, element='fire')
            elif color is not None:
                add_hit_effect(explosions, particles, x, y, color, heavy, element=element)
            if kind in ('evac_blast', 'evac_shield_break', 'kill'):
                self.fragments.append((at, x, y, number, element == 'ice'))
            strength = CAMERA_IMPULSES.get(sound, 0)
            if (strength and strength * self.kick_envelope(at) >
                    abs(self.kick_strength) * self.kick_envelope(self.kick_at)):
                self.kick_at = at
                self.kick_strength = strength if x >= camera + width / 2 else -strength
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
        for start, x, y, seed, frozen in self.fragments:
            draw_fragments(target, x, y, self.clock - start, seed, frozen)


def draw_fragments(target, x, y, age, seed, frozen):
    # Spinning chips come out above the flash, then fall away from the target.
    face, edge = ((103, 188, 221), (219, 252, 255)) if frozen else ((108, 99, 86), (255, 207, 135))
    size = min(1, (FEEDBACK_TICKS - age) / 8)
    for i in range(5):
        heading = -2.86 + i * .62 + .11 * math.sin(seed + i)
        speed = 3 + (seed + 3 * i) % 5
        cx = x + math.cos(heading) * speed * age * .76
        cy = y + math.sin(heading) * speed * age + .13 * age ** 2
        spin = seed + i + age * (.20 if i % 2 else -.28)
        dx, dy = math.cos(spin) * size, math.sin(spin) * size
        a = cx + 6 * dx, cy + 6 * dy
        b = cx - 4 * dx - 2 * dy, cy - 4 * dy + 2 * dx
        c = cx - 2 * dx + 3 * dy, cy - 2 * dy - 3 * dx
        Draw.polygon(target, face, (a, b, c))
        Draw.line(target, edge, a, b, 1)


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


def draw_tactical(target, kind, x, y, dx, dy, age):
    if kind == 'scatter_clear':
        reach = 40 + age * 7
        left = (x + reach * (dx - dy * .45), y + reach * (dy + dx * .45))
        mid = (x + reach * 1.1 * dx, y + reach * 1.1 * dy)
        right = (x + reach * (dx + dy * .45), y + reach * (dy - dx * .45))
        Draw.lines(target, (250, 214, 140), False, [left, mid, right], 2)
        return
    if kind == 'ice_shatter':
        for i in range(9):
            theta = i * math.tau / 9
            ax, ay = math.cos(theta), math.sin(theta)
            radius = 8 + age * 3.45
            tip = (x + radius * ax, y + radius * ay)
            base_x, base_y = tip[0] - ax * 11, tip[1] - ay * 11
            Draw.polygon(target, SAW, [tip, (base_x - ay * 3, base_y + ax * 3),
                                       (base_x + ay * 3, base_y - ax * 3)])
        return
    if kind == 'return_saw':
        points = []
        for i in range(24):
            theta = age * .23 + i * math.tau / 24
            radius = (9, 14, 10)[i % 3]
            points.append((x + radius * math.cos(theta), y + radius * math.sin(theta)))
        Draw.line(target, (54, 119, 157), (x - dx * 2.1, y - dy * 2.1), (x, y), 5)
        Draw.polygon(target, (60, 109, 141), points)
        Draw.polygon(target, (207, 243, 254), points, 1)
        Draw.circle(target, SAW, (x, y), 7, 2)
        Draw.circle(target, (246, 178, 84), (x, y), 3)
        return
    if kind in ('magnet_shell', 'magnet_charge'):
        armed = kind == 'magnet_charge'
        if armed:
            for i in range(3):
                theta = i * math.tau / 3 - math.pi / 2
                ax, ay = math.cos(theta), math.sin(theta)
                Draw.line(target, MAGNET, (x + ax * 5, y + ay * 5), (x + ax * 11, y + ay * 11), 3)
            Draw.circle(target, MAGNET, (x, y), 10 + (age % 12) / 2, 1)
        else:
            Draw.line(target, (216, 105, 57), (x - dx * 2.2, y - dy * 2.2), (x, y), 3)
        Draw.circle(target, (61, 53, 54), (x, y), 7)
        Draw.circle(target, MAGNET, (x, y), 7, 2)
        lamp = (255, 241, 173) if not armed or age % (5 if age > 40 else 12) < 3 else (151, 55, 40)
        Draw.circle(target, lamp, (x, y), 3)
        return

    color = ARC if kind == 'arc_bolt' else SWARM
    angle = math.atan2(dy, dx)
    ax, ay = math.cos(angle), math.sin(angle)
    size = 9 if kind == 'swarm_pod' else 5
    Draw.line(target, color, (x - dx * 2.5, y - dy * 2.5), (x, y), 3)
    Draw.polygon(target, color, [(x + ax * size, y + ay * size),
                                  (x - ax * size - ay * size, y - ay * size + ax * size),
                                  (x - ax * size + ay * size, y - ay * size - ax * size)])
    Draw.circle(target, (251, 250, 207), (x, y), 2)


def draw_skill(target, effect, camera, tick):
    kind, x, y, dx, dy, start = effect
    x -= camera
    age = max(0, tick - start)
    if kind == 'ice_floor':
        draw_ice_wall(target, effect, camera, age)
        return
    if kind == 'arc_link':
        if max(x, dx - camera) >= 0 and min(x, dx - camera) <= 960:
            draw_electric_arc(target, (x, y), (dx - camera, dy), ARC, max(15, 235 - age * 20),
                              tick * 1000 // 60, seed=round(y), thickness=2)
        return
    if not -155 < x < 1115:
        return
    if kind in ('return_saw', 'magnet_shell', 'magnet_charge', 'arc_bolt', 'swarm_pod', 'interceptor',
                'ice_shatter', 'scatter_clear'):
        draw_tactical(target, kind, x, y, dx, dy, age)
    elif kind in FLIGHT:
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
