"""Single authority for each stage's interactions and the harbor defense timer."""
from .stage import CARGO_FLOOR, CARGO_X


WINCH_TICKS = 12 * 60
WAVE_TIMES = (48, 6 * 60)


class Evacuation:
    def __init__(self, stage, exit_x):
        self.stage = stage
        self.exit_x = exit_x
        self.objectives = [0, 0]
        self.cargo = False
        self.winch_at = None
        self.elapsed = 0

    @property
    def winch_x(self):
        return self.exit_x - 197

    def reset_defense(self, encounter):
        self.cargo = False
        self.winch_at = None
        self.elapsed = 0
        encounter.units[:] = [unit for unit in encounter.units if not unit.get('reinforcement')]

    def ready(self, encounter):
        if encounter.boss['hp'] > 0:
            return False
        if self.stage == 0:
            return self.elapsed >= WINCH_TICKS
        return min(self.objectives) >= (24 if self.stage == 1 else 10)

    def advance(self, encounter, living):
        operators = [actor for actor in living if actor.pressed('use') and actor.grounded]
        if self.stage == 1:
            if encounter.boss['hp'] <= 0:
                for i, value in enumerate(self.objectives):
                    x = self.exit_x - 155 + i * 120
                    if value < 24 and self.operated(operators, x, 400, 45):
                        self.objectives[i] += 1
                        if value == 23:
                            encounter.effect('evac_objective', (x, 340), (130, 231, 199))
            return
        if self.stage != 0:
            return

        if not self.cargo and self.operated(operators, CARGO_X, CARGO_FLOOR, 52):
            self.cargo = True
            encounter.effect('evac_cargo', (CARGO_X, CARGO_FLOOR - 26), (255, 209, 109))
            encounter.spawn('sentry', CARGO_X - 176, floor=CARGO_FLOOR)
            encounter.spawn('sentry', CARGO_X + 192, floor=CARGO_FLOOR)

        if self.winch_at is None:
            if encounter.boss['hp'] > 0 or not self.operated(operators, self.winch_x, 400, 56):
                return
            self.winch_at = encounter.clock
            encounter.effect('evac_alarm', (self.winch_x, 370), (255, 157, 70))

        self.elapsed = min(WINCH_TICKS, encounter.clock - self.winch_at)
        if self.elapsed in WAVE_TIMES:
            wave = WAVE_TIMES.index(self.elapsed)
            left, right = self.exit_x - 565, self.exit_x + 70
            encounter.spawn('sentry' if wave == 0 else 'jelly', left, floor=400)
            encounter.spawn('jelly' if wave == 0 else 'sentry', right, floor=400)
            encounter.effect('evac_wave', (self.winch_x, 356), (252, 138, 95))
        elif encounter.clock - self.winch_at == WINCH_TICKS:
            encounter.effect('evac_objective', (self.exit_x, 367), (132, 237, 198))

    @staticmethod
    def operated(actors, x, floor, reach):
        return any(abs(actor.x - x) <= reach and abs(actor.y - floor) < 32 for actor in actors)
