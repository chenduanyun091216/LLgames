"""Render authoritative combat events once on each side-scrolling client."""
from ...entities import add_defeat_effect, add_hit_effect
from ...sounds import play_sound


FEEDBACK_TICKS = 26


class CombatFeedback:
    def __init__(self):
        self.explosions = []
        self.particles = []
        self.clock = 0
        self.last_event = 0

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
        sounds = {}
        for number, at, kind, x, y, color, heavy, element in events:
            if number <= self.last_event:
                continue
            self.last_event = number
            age = clock - at
            if age >= FEEDBACK_TICKS or not camera - 120 < x < camera + width + 120:
                continue
            explosions, particles = [], []
            if kind == 'kill':
                add_defeat_effect(explosions, particles, x, y, heavy=heavy, frozen=element == 'ice')
            elif color is not None:
                add_hit_effect(explosions, particles, x, y, color, heavy, element=element)
            self.age(explosions, age)
            self.age(particles, age)
            self.explosions.extend(explosions)
            self.particles.extend(particles)
            if audible and age <= 8 and kind != 'cover':
                sounds[kind] = None
        for sound in sounds:
            play_sound(sound)

    def draw(self, target):
        for effect in (*self.explosions, *self.particles):
            effect.draw(target)
