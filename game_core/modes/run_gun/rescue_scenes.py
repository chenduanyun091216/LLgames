"""Short playable handovers. All positions are in the illustrated 960 × 540 scene."""
import math
from dataclasses import dataclass

import pygame

from .sorties import cue


@dataclass(frozen=True)
class Rescue:
    title: str
    order: str
    verb: str
    success: str
    start: tuple
    marks: tuple


RESCUES = (
    Rescue('打通船闸', '击中红色闸锁，再把救援艇开过闸口', '舰炮', '救援艇已出港',
           (155, 377), ((694, 359),)),
    Rescue('吊装桥梁', '左右移动吊车，对准桥座后按交互落梁', '落梁', '桥梁已就位',
           (184, 230), ((620, 230),)),
    Rescue('回收救生舱', '驾驶潜航器靠近闪灯的救生舱，按交互挂缆', '挂缆', '救生舱已挂稳',
           (145, 320), ((666, 388),)),
    Rescue('放下救生艇', '走到右侧绞盘旁，按交互放艇', '放艇', '救生艇已放下',
           (150, 429), ((639, 429),)),
    Rescue('接回侦察员', '把雪橇开到求援旗旁，按交互接人', '接人', '侦察员已上车',
           (151, 421), ((710, 421),)),
    Rescue('接驳补给车', '驾驶机车靠近车厢，按交互连接车钩', '接驳', '补给车已连接',
           (145, 369), ((602, 369),)),
    Rescue('引船入港', '驾驶引航艇依次经过两座闪灯浮标', '', '引航艇已进港',
           (136, 394), ((413, 342), (748, 395))),
    Rescue('启动冷却泵', '走到亮灯的阀门旁，按住交互直到仪表充满', '扳阀', '冷却水已接通',
           (146, 427), ((633, 427),)),
    Rescue('打开潮汐石门', '向右走，按交互点亮标出的两枚潮印', '点亮潮纹', '潮汐石门已开启',
           (148, 368), ((388, 368), (695, 368))),
    Rescue('升至撤离层', '升降台自动上行，左右避开落石，也可开火击碎', '舱顶炮', '已到达撤离层',
           (480, 403), ()),
    Rescue('净化孢子桥', '沿菌桥向右走，按交互净化两枚发光孢囊', '净化孢囊', '排风已重启',
           (146, 392), ((402, 392), (710, 392))),
    Rescue('穿越云端风环', '驾驶滑翔艇依次穿过两道晴空风环', '', '空运艇已接应',
           (138, 300), ((435, 240), (748, 326))),
)

LIFT_WAVES = ((38, 480), (138, 340), (238, 624))
LIFT_ARRIVAL = 340
VALVE_TICKS = 30
ARRIVAL_TICKS = 42


class RescueScene:
    phase = 'rescue_leg'
    bonus = 3

    def __init__(self, stage):
        self.stage = stage
        self.x, self.y = self.plan.start
        self.clock = self.mark = self.work = self.arrival = 0
        self.facing = 1
        self.moving = False
        self.operator = 'fisher'
        self.shells = []
        self.next_shot = 0
        self.impact = None
        self.height = self.delay = 0
        self.cleared_rocks = []

    @property
    def plan(self):
        return RESCUES[self.stage]

    @property
    def actions(self):
        if self.arrival or (self.stage == 0 and self.mark) or not self.plan.verb:
            return {}
        return {'shoot' if self.stage in (0, 9) else 'use': self.plan.verb}

    @property
    def target(self):
        if self.mark < len(self.plan.marks):
            return self.plan.marks[self.mark]
        return None

    @property
    def gun_origin(self):
        if self.stage == 0:
            return self.x + self.facing * 43, self.y - 18
        if self.stage == 9:
            return self.x, self.y - 39
        return None

    def near_target(self):
        return self.target is not None and math.dist((self.x, self.y), self.target) <= 46

    def brief(self):
        if self.arrival:
            return self.plan.success, '准备返回撤离路线'
        if self.stage == 0 and self.mark:
            return '闸口已开启', '向右驶过闸口'
        if self.stage == 9:
            return self.plan.title, f'{self.plan.order}  ·  {self.height * 100 // LIFT_ARRIVAL}%'
        count = f'  {self.mark}/2' if len(self.plan.marks) == 2 else ''
        return self.plan.title + count, self.plan.order

    def move(self, pad):
        free = self.stage in (0, 2, 6, 11)
        dx, dy = pad.dx, pad.dy if free else 0
        speed = (3.6 if self.stage in (3, 7, 8, 10) else 4.4) / max(1, math.hypot(dx, dy))
        left, right = (194, 765) if self.stage == 9 else (68, 875)
        if self.stage == 0 and not self.mark:
            right = self.plan.marks[0][0] - 75
        if self.stage == 5:
            right = self.plan.marks[0][0]
        old = self.x, self.y
        self.x = max(left, min(right, self.x + dx * speed))
        if free:
            top, bottom = (140, 430) if self.stage == 11 else ((184, 460) if self.stage == 2 else (315, 425))
            self.y = max(top, min(bottom, self.y + dy * speed))
        if dx:
            self.facing = 1 if dx > 0 else -1
        self.moving = old != (self.x, self.y)

    def rocks(self):
        for index, (start, x) in enumerate(LIFT_WAVES):
            age = self.height - start
            if index not in self.cleared_rocks and 0 <= age < 90:
                yield index, x, 95 + max(0, age - 30) * 6.8, age < 30

    def fire(self, pad, targets):
        if pad.shoot and self.clock >= self.next_shot:
            x, y = self.gun_origin
            dx, dy = pad.aim or ((0, -1) if self.stage == 9 else (self.facing, 0))
            speed = 16 / math.hypot(dx, dy)
            self.shells.append([x, y, dx * speed, dy * speed])
            self.next_shot = self.clock + 12
            cue(self, 'evac_rocket')
        hits = set()
        flying = []
        for x, y, dx, dy in self.shells:
            end = x + dx, y + dy
            for key, box in targets:
                if key not in hits and (line := box.clipline((x, y), end)):
                    hits.add(key)
                    self.impact = (*line[0], self.clock)
                    cue(self, 'evac_blast')
                    break
            else:
                if 0 < end[0] < 960 and 62 < end[1] < 525:
                    flying.append([*end, dx, dy])
        self.shells = flying
        return hits

    def harbor(self, pad):
        x, y = self.plan.marks[0]
        lock = pygame.Rect(x - 23, y - 25, 46, 50)
        if self.fire(pad, [] if self.mark else [(0, lock)]):
            self.mark = 1
        return self.mark and self.x >= x + 58

    def lift(self, pad):
        if self.delay:
            self.delay -= 1
        else:
            self.height += 1
        rocks = list(self.rocks())
        targets = [(i, pygame.Rect(x - 25, y - 24, 50, 48)) for i, x, y, warning in rocks if not warning]
        self.cleared_rocks.extend(sorted(self.fire(pad, targets)))
        for i, x, y, warning in rocks:
            if not warning and y >= self.y - 31 and i not in self.cleared_rocks:
                self.cleared_rocks.append(i)
                if abs(x - self.x) < 43:
                    self.delay = 30
                    self.impact = (x, self.y - 20, self.clock)
                    cue(self, 'player_hit')
        return self.height >= LIFT_ARRIVAL

    def step(self, pad):
        self.clock += 1
        if self.arrival:
            self.arrival += 1
            return self.arrival >= ARRIVAL_TICKS
        self.move(pad)
        if self.stage == 0:
            finished = self.harbor(pad)
        elif self.stage == 9:
            finished = self.lift(pad)
        elif self.near_target() and (pad.use or self.stage in (6, 11)):
            self.work += 1
            if self.stage == 7 and self.work < VALVE_TICKS:
                return False
            self.mark += 1
            self.work = 0
            cue(self, 'evac_objective')
            finished = self.target is None
        else:
            finished = False
        if finished:
            self.arrival = 1
            self.moving = False
            cue(self, 'evac_cargo')
        return False

    def draw(self, surface):
        from .rescue_art import draw_rescue
        draw_rescue(surface, self)
