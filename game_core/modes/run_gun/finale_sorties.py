"""Playable handovers for the geothermal, temple and abyss routes."""
from .sorties import cue


COOLING_VALVES = (220, 482, 744)
COOLING_VENTS = ((345, 0), (615, 86))
COOLING_FLOOR, COOLING_EXIT, VALVE_HOLD = 431, 874, 36


class CoolingPump:
    phase = 'cooling'
    bonus = 4

    def __init__(self):
        self.clock = 0
        self.x, self.facing = 84, 1
        self.valves = [0] * len(COOLING_VALVES)
        self.recover_at = 0

    def vent_state(self, index):
        if self.valves[index + 1] == VALVE_HOLD:
            return 'closed'
        elapsed = (self.clock + COOLING_VENTS[index][1]) % 180
        if elapsed >= 132:
            return 'steam'
        if elapsed >= 97:
            return 'warning'
        return 'clear'

    def step(self, pad):
        self.clock += 1
        if self.clock < self.recover_at:
            return False
        self.x = max(70, min(904, self.x + pad.dx * 4.6))
        self.facing = pad.dx or self.facing
        for index, (x, _) in enumerate(COOLING_VENTS):
            if abs(self.x - x) <= 31 and self.vent_state(index) == 'steam':
                self.x = max((valve for valve, progress in zip(COOLING_VALVES, self.valves)
                              if valve < x and progress == VALVE_HOLD), default=84)
                self.recover_at = self.clock + 35
                cue(self, 'player_hit')
                return False
        if pad.use:
            for index, x in enumerate(COOLING_VALVES):
                if abs(self.x - x) <= 35 and self.valves[index] < VALVE_HOLD:
                    self.valves[index] += 1
                    if self.valves[index] == VALVE_HOLD:
                        cue(self, 'evac_objective')
        return self.x >= COOLING_EXIT and all(value == VALVE_HOLD for value in self.valves)

    def brief(self):
        done = self.valves.count(VALVE_HOLD)
        if done == len(COOLING_VALVES):
            return '冷却泵已恢复', '穿过右侧隔舱，回到裂谷栈道'
        if self.clock < self.recover_at:
            return f'冷却阀 {done} / 3', '蒸汽击退 · 已关闭的阀门保留'
        return f'冷却阀 {done} / 3', '等喷口熄灭再通过，靠近阀门按住扳阀'

    def draw(self, surface):
        from .finale_sortie_art import cooling
        cooling(surface, self)


TIDE_SEALS = ((235, 223, '潮'), (482, 374, '螺'), (707, 218, '星'))
TIDE_CODE = (1, 0, 2, 1)
TIDE_CURRENTS = ((342, 0), (591, 90))
TIDE_EXIT = (851, 304)


class TideChamber:
    phase = 'runes'
    bonus = 4

    def __init__(self):
        self.clock = self.index = 0
        self.x, self.y, self.facing = 101, 304, 1
        self.use_held = False
        self.mistake_at = -1000

    def current_direction(self, offset):
        return 1 if (self.clock + offset) % 180 < 90 else -1

    def step(self, pad):
        self.clock += 1
        self.x = max(76, min(883, self.x + pad.dx * 3.8))
        self.facing = pad.dx or self.facing
        drift = sum(self.current_direction(offset) * 1.8 for x, offset in TIDE_CURRENTS if abs(self.x - x) < 36)
        self.y = max(172, min(424, self.y + pad.dy * 3.8 + drift))
        used = pad.use and not self.use_held
        self.use_held = pad.use
        if not used:
            return False
        if self.index == len(TIDE_CODE):
            return abs(self.x - TIDE_EXIT[0]) <= 34 and abs(self.y - TIDE_EXIT[1]) <= 34
        for index, (x, y, _) in enumerate(TIDE_SEALS):
            if abs(self.x - x) <= 34 and abs(self.y - y) <= 32:
                if index == TIDE_CODE[self.index]:
                    self.index += 1
                    cue(self, 'evac_objective')
                else:
                    self.index = 0
                    self.mistake_at = self.clock
                    cue(self, 'evac_warning')
                break
        return False

    def brief(self):
        if self.index == len(TIDE_CODE):
            return '潮纹已点亮', '到右侧石门，按操作离开阵室'
        if self.clock - self.mistake_at < 90:
            return '潮纹次序有误', '查看门楣上的刻印，从第一个潮纹重新开始'
        return f'潮纹 {self.index} / {len(TIDE_CODE)}', '按门楣提示的顺序，靠近潮纹并逐个点亮'

    def draw(self, surface):
        from .finale_sortie_art import temple
        temple(surface, self)


LIFT_LANES = (316, 425, 534, 643)
LIFT_DOCK, LIFT_TOP, LIFT_FLOOR = 540, 1150, 429
LIFT_SPAWNS = (
    (52, (0, 2)), (145, (1, 3)), (231, (0, 1)), (308, (2, 3)), (388, (0, 2, 3)),
    (589, (1, 2)), (667, (0, 3)), (747, (1, 2, 3)), (817, (0, 2)),
    (899, (0, 1, 3)), (978, (1, 2)),
)


class EvacuationLift:
    phase = 'ascent'
    bonus = 5

    def __init__(self):
        self.clock = self.height = 0
        self.x, self.armor = 480, 3
        self.debris = []
        self.shots = []
        self.fire_at = self.safe_until = 0

    def step(self, pad):
        self.clock += 1
        self.height += 1
        self.x = max(282, min(678, self.x + pad.dx * 5.2))
        if self.height == LIFT_DOCK:
            self.armor = 3
            cue(self, 'evac_cargo')
        for height, lanes in LIFT_SPAWNS:
            if self.height == height:
                self.debris.extend([LIFT_LANES[lane], 133, self.clock + 44] for lane in lanes)
                cue(self, 'evac_warning')
        if pad.shoot and self.clock >= self.fire_at:
            self.shots.append([self.x, LIFT_FLOOR - 47])
            self.fire_at = self.clock + 11
            cue(self, 'evac_rocket')
        for shot in self.shots:
            shot[1] -= 14
        self.shots = [shot for shot in self.shots if shot[1] > 72]
        for rock in self.debris[:]:
            x, y, release = rock
            if self.clock < release:
                continue
            y += 5.6
            rock[1] = y
            hit = next((shot for shot in self.shots if abs(shot[0] - x) < 25 and abs(shot[1] - y) < 17), None)
            if hit is not None:
                self.shots.remove(hit)
                self.debris.remove(rock)
                cue(self, 'evac_blast')
            elif y >= LIFT_FLOOR - 34:
                self.debris.remove(rock)
                if abs(self.x - x) < 56 and self.clock >= self.safe_until:
                    self.armor -= 1
                    self.safe_until = self.clock + 51
                    cue(self, 'player_hit')
                    if self.armor == 0:
                        self.height = LIFT_DOCK if self.height >= LIFT_DOCK else 0
                        self.x, self.armor = 480, 3
                        self.debris.clear()
                        self.shots.clear()
                        return False
        return self.height >= LIFT_TOP

    def brief(self):
        progress = self.height * 100 // LIFT_TOP
        order = ('维修层 · 装甲已恢复' if 0 <= self.height - LIFT_DOCK < 75
                 else '左右换位躲开落石标记，也可用舱顶炮击碎落石')
        return f'升降舱上行 {progress}%', order

    def draw(self, surface):
        from .finale_sortie_art import lift
        lift(surface, self)


def make(stage):
    return {7: CoolingPump, 8: TideChamber, 9: EvacuationLift}[stage]()
