"""The glacier rescue run and the beacon keeper's convoy station."""
import math
from .sorties import cue


def clamp(value, low, high):
    return max(low, min(value, high))


SCOUTS = (368, 936)
SLED = 1450
FINISH = 13700
FORKS = (3960, 8720)
LANES = (294, 349, 413)

# Distance, lanes and physical obstacle. Each fork changes the coming track.
ICE_TRAIL = (
    (460, (1,), 'rock'), (920, (0, 1, 2), 'gap'), (1440, (0, 2), 'rock'),
    (1920, (1, 2), 'wall'), (2410, (0, 1), 'gap'), (2970, (2,), 'cache'),
    (3440, (0, 2), 'rock'), (3740, (1,), 'wall'),
    (7480, (0, 2), 'wall'), (8020, (0, 1, 2), 'gap'), (8470, (1,), 'rock'),
    (12040, (0, 2), 'gap'), (12420, (1, 2), 'wall'), (12940, (0,), 'cache'),
    (13310, (0, 1, 2), 'gap'),
)
ICE_FORKS = (
    (((4320, (0, 1, 2), 'gap'), (4820, (1, 2), 'rock'), (5300, (0,), 'cache'),
      (5780, (0, 1), 'rock'), (6300, (0, 1, 2), 'gap'), (6950, (2,), 'rock')),
     ((4280, (1, 2), 'wall'), (4750, (0, 1), 'wall'), (5350, (2,), 'cache'),
      (5940, (0, 2), 'rock'), (6490, (1, 2), 'wall'), (7000, (0, 1), 'gap'))),
    (((9150, (0, 1, 2), 'gap'), (9580, (0, 2), 'rock'), (10030, (1,), 'cache'),
      (10470, (0, 1, 2), 'gap'), (11040, (0, 1), 'rock'), (11580, (1, 2), 'gap')),
     ((9180, (0, 1), 'wall'), (9600, (1,), 'cache'), (10140, (0, 2), 'wall'),
      (10600, (0, 1), 'rock'), (11100, (0, 1, 2), 'wall'), (11600, (1, 2), 'rock'))),
)


def cave_floor(x):
    return 411 - 56 * clamp((x - 560) / 220, 0, 1) + 40 * clamp((x - 1020) / 180, 0, 1)


class GlacierRun:
    def __init__(self):
        self.phase = 'rescue'
        self.clock = self.x = self.z = self.vz = 0
        self.shells = [3, 4]
        self.saved = [False, False]
        self.cool = self.recoil = self.stumble = 0
        self.speed = self.distance = self.checkpoint = 0.
        self.facing = 1
        self.lane = 1.
        self.forks = [-1, -1]
        self.broken = []
        self.caches = []
        self.hp = 3
        self.jump_held = False
        self.notice = ''
        self.notice_until = 0
        self.bonus = 3

    def report(self, message):
        self.notice, self.notice_until = message, self.clock + 105

    def obstacles(self):
        yield from ICE_TRAIL
        for routes, choice in zip(ICE_FORKS, self.forks):
            if choice >= 0:
                yield from routes[choice]

    @property
    def lane_y(self):
        i = min(1, int(self.lane))
        return LANES[i] + (self.lane - i) * (LANES[i + 1] - LANES[i])

    def step(self, pad):
        self.clock += 1
        self.cool = max(0, self.cool - 1)
        self.recoil = max(0, self.recoil - 1)
        self.stumble = max(0, self.stumble - 1)
        if pad.jump and not self.jump_held and self.z == 0:
            self.vz = 8.8 if self.phase == 'rescue' else 10.2
        self.jump_held = pad.jump
        airborne = self.z > 0
        self.z = max(0, self.z + self.vz)
        self.vz = self.vz - .44 if self.z > 0 else 0
        if self.phase == 'sled' and airborne and not self.z:
            cue(self,'evac_ricochet')
        if self.phase == 'rescue':
            self.x = clamp(self.x + pad.dx * 3.1, 0, SLED + 30)
            if pad.dx:
                self.facing = pad.dx
            firing = pad.shoot and not self.cool
            if firing:
                self.cool, self.recoil = 15, 7
            for i, site in enumerate(SCOUTS):
                if self.saved[i]:
                    continue
                if self.shells[i] and -19 < (site-self.x)*self.facing < 132 and self.z < 59 and firing:
                    self.shells[i] -= 1
                    cue(self,'evac_ricochet' if self.shells[i] else 'evac_shield_break')
                    if not self.shells[i]:
                        self.report('冰壳已裂 · 靠近接人')
                if abs(site - self.x) < 56 and not self.shells[i] and pad.use:
                    self.saved[i] = True
                    cue(self,'evac_cargo')
                    self.report('斥候上车待命' if not all(self.saved) else '两人获救 · 去右侧雪橇')
            if all(self.saved) and abs(self.x - SLED) < 68 and pad.use:
                self.phase = 'sled'
                self.z = self.vz = 0
                self.speed = 1.8
                cue(self,'evac_warning')
                self.report('冰川开始崩塌')
            return False

        self.lane = clamp(self.lane + pad.dy * .055, 0, 2)
        cruising = 3.5 if pad.dx > 0 else 1. if pad.dx < 0 else 2.55
        self.speed += clamp(cruising - self.speed, -.10, .035)
        previous = self.distance
        self.distance += .9 if self.stumble else self.speed
        for i, marker in enumerate(FORKS):
            if previous < marker <= self.distance:
                self.forks[i] = int(self.lane > 1.0)
                self.checkpoint = marker
                self.report('进入谷底冰洞' if self.forks[i] else '进入崖脊雪道')
        hazards = sorted((x, lanes, kind) for x, lanes, kind in self.obstacles()
                         if previous - 4 < x < self.distance + 310 and x not in self.broken)
        lane = int(self.lane + .5)
        if pad.shoot and not self.cool:
            self.cool, self.recoil = 17, 6
            wall = next((x for x, lanes, k in hazards if k == 'wall' and lane in lanes), None)
            if wall is not None:
                self.broken.append(wall)
                cue(self,'evac_shield_break')
                self.report('薄冰炸开')
        for x, lanes, kind in hazards:
            if not previous < x <= self.distance or lane not in lanes or x in self.broken:
                continue
            if kind == 'cache':
                if self.speed < 1.9 and pad.use and x not in self.caches:
                    self.caches.append(x)
                    self.bonus += 2
                    self.hp = min(3, self.hp + 1)
                    cue(self,'evac_cargo')
                    self.report('物资回收 · 滑橇修复')
            elif self.z < (26 if kind == 'gap' else 53) and not self.stumble:
                self.hp -= 1
                self.speed, self.stumble = 1., 42
                cue(self,'player_hit')
                self.report('滑橇受损')
                if self.hp <= 0:
                    self.distance, self.hp = self.checkpoint, 3
                    self.lane, self.z, self.vz = 1., 0, 0
                    self.report('救援绞索收回雪橇 · 从路标重发')
                    break
        return self.distance >= FINISH

    def brief(self):
        if self.phase == 'rescue':
            if all(self.saved):
                return '雪崩将至', '把两名斥候带到右侧雪橇，按交互出发'
            return '冰穴救援', f'近距离射穿冰壳，靠近按交互救人  {sum(self.saved)}/2'
        return '雪崩速降', '上下换道，跳越断冰，射开冰墙；左制动、右加速'

    def draw(self, surface):
        from .summit_art import glacier
        glacier(surface, self)


CALLS = ('海燕', '白鸥', '晨星')
CONTACTS = ((151, 165), (112, 302), (175, 413))
# Contact index, gate centre-lines and clearance; each hull handles differently.
CHANNELS = (
    (1, (240, 365, 227), 53, .76),
    (0, (346, 173, 318), 47, .73),
    (2, (205, 322, 175), 42, .81),
)
GATE_X = (320, 526, 719)
MINES = (((266, 294), (473, 337), (665, 236)),
         ((261, 263), (457, 205), (676, 309), (784, 344)),
         ((272, 265), (442, 254), (583, 300), (668, 205), (803, 258)))
HARBOR = (858, 272)
SIGNAL_RADIUS, CONFIRM_TICKS = 43, 25


class BeaconWatch:
    def __init__(self):
        self.phase = 'search'
        self.clock = self.ship = self.gates = self.verified = self.misses = 0
        self.cx, self.cy = 430., 265.
        self.sx, self.sy = CONTACTS[CHANNELS[0][0]]
        self.tx, self.ty = self.sx, self.sy
        self.heading = 0.
        self.hp = 3
        self.cleared = []
        self.last_flash = -100
        self.shot_x = self.shot_y = 0.
        self.cool = self.recover = 0
        self.notice = ''
        self.notice_until = 0
        self.bonus = 3

    def contacts(self):
        return [(x + math.sin(self.clock / 100 + i) * 6, y + math.sin(self.clock / 80 + i) * 7)
                for i, (x, y) in enumerate(CONTACTS)]

    def mines(self):
        drift = (10, 18, 26)[self.ship]
        for i, (x, y) in enumerate(MINES[self.ship]):
            if i not in self.cleared:
                yield i, x, y + drift * math.sin(self.clock / 92 + i)

    def report(self, message):
        self.notice, self.notice_until = message, self.clock + 110

    def ground_ship(self, cause):
        self.hp -= 1
        self.misses += 1
        self.recover = 44
        cue(self,'player_hit')
        if not self.hp:
            self.gates, self.hp = 0, 3
        if self.gates:
            i = self.gates - 1
            self.sx, self.sy = GATE_X[i] + 18, CHANNELS[self.ship][1][i]
        else:
            self.sx, self.sy = CONTACTS[CHANNELS[self.ship][0]]
        self.tx, self.ty = self.sx, self.sy
        self.report(cause + ' · 重新布设航点')

    def step(self, pad):
        self.clock += 1
        self.cx = clamp(self.cx + 4.3 * pad.dx, 45, 916)
        self.cy = clamp(self.cy + 4.3 * pad.dy, 112, 439)
        self.cool, self.recover = max(0, self.cool - 1), max(0, self.recover - 1)
        contact, depths, width, speed = CHANNELS[self.ship]
        if self.phase == 'search':
            x, y = self.contacts()[contact]
            identifying = math.hypot(self.cx - x, self.cy - y) < SIGNAL_RADIUS and pad.use
            self.verified = self.verified + 1 if identifying else 0
            if self.verified >= CONFIRM_TICKS:
                self.phase = 'guide'
                self.sx = self.tx = x
                self.sy = self.ty = y
                self.heading = 0.
                cue(self,'evac_cargo')
                self.report('呼号确认 · 在航道中设置灯标')
            return False
        if pad.shoot and not self.cool:
            self.cool = 18
            self.last_flash, self.shot_x, self.shot_y = self.clock, self.cx, self.cy
            for index, x, y in self.mines():
                if math.hypot(x - self.cx, y - self.cy) < 37:
                    self.cleared.append(index)
                    cue(self,'evac_blast')
                    self.report('漂雷解除')
                    break
        if self.recover:
            return False
        if pad.use:
            self.tx, self.ty = self.cx, self.cy
        dx, dy = self.tx - self.sx, self.ty - self.sy
        distance = math.hypot(dx, dy)
        if distance <= .01:
            return False
        self.heading = math.atan2(dy, dx)
        ratio = min(1., speed / distance)
        prior_x, prior_y = self.sx, self.sy
        self.sx += dx * ratio
        self.sy += dy * ratio
        for index, gate_x in enumerate(GATE_X):
            if not (prior_x < gate_x <= self.sx or self.sx <= gate_x < prior_x):
                continue
            crossing_y = prior_y + (self.sy - prior_y) * (gate_x - prior_x) / (self.sx - prior_x)
            if abs(crossing_y - depths[index]) > width - 8:
                self.ground_ship('触礁')
                return False
            if dx > 0 and index == self.gates:
                self.gates += 1
                cue(self,'evac_cargo')
                self.report('船只穿过礁门')
        if any(math.hypot(x - self.sx, y - self.sy) < 17 for _, x, y in self.mines()):
            self.ground_ship('遇到漂雷')
            return False
        if self.gates == len(GATE_X) and math.hypot(self.sx - HARBOR[0], self.sy - HARBOR[1]) < 24:
            self.bonus += int(self.hp == 3)
            cue(self,'evac_objective')
            if self.ship == len(CHANNELS) - 1:
                return True
            self.ship += 1
            self.phase, self.gates, self.verified = 'search', 0, 0
            self.cleared, self.hp = [], 3
            self.report('船只已入港 · 下一组信号到达')
        return False

    def brief(self):
        if self.phase == 'search':
            return '雾港辨航', f'移动探照灯辨认「{CALLS[self.ship]}」，照准后按住交互'
        if self.gates == len(GATE_X):
            return '引船靠港', '把探照灯移进绿色泊位，按交互引船入港'
        return '灯塔护航', '方向移灯，交互设航点穿过双标，射击清漂雷，引至港灯'

    def draw(self, surface):
        from .summit_art import beacon
        beacon(surface, self)


def make(stage):
    return {4: GlacierRun, 6: BeaconWatch}[stage]()
