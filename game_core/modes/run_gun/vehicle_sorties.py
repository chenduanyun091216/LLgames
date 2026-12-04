"""Three playable machinery sequences on the evacuation route, at 60 Hz."""
import math
from .sorties import cue


def clamp(number, low, high):
    return max(low, min(high, number))


# Lock bolts, a towing berth, and the two halves of the sea gate.
LOCKS = ((2140, (223, 369)), (4800, ()), (7650, (253, 412)))
WATER_MINES = ((470, 362), (810, 259), (1110, 400), (1450, 218), (1910, 321),
               (2410, 398), (2810, 279), (3020, 385), (3320, 235), (3660, 315),
               (3950, 388), (4420, 255), (5060, 350), (5360, 234), (5700, 390),
               (6070, 260), (6530, 345), (6910, 410), (7190, 285), (8120, 320))
NETS = ((1260, 257), (2930, 370), (3830, 270), (5550, 362), (6660, 248), (8040, 380))
LIFE_RAFTS = ((2670, 238), (6300, 405))
GUN_BARGES = ((985, 258), (3480, 383), (5230, 253), (6960, 376))
HARBOR_EXIT = 8730
LAUNCH_MUZZLE = 61
LAUNCH_MISSILE_SPEED = 13.6
LAUNCH_MISSILE_RELOAD = 105


class ArmoredLaunch:
    def __init__(self):
        self.phase = 'dock'
        self.x, self.y = 104., 449.
        self.facing = 1
        self.lock_hp = 3
        self.pilot = False
        self.clock = self.shot_at = self.hurt = 0
        self.hull = 5
        self.lock = 0
        self.bolts = [3, 3]
        self.tow = False
        self.safe_x = 70
        self.shells = []
        self.missiles = []
        self.missile_ready_at = 0
        self.cleared_mines = []
        self.rescued = []
        self.barge_hp = [3]*len(GUN_BARGES)
        self.incoming = []
        self.spark = [0, 0, -100]
        self.missile_spark = [0, 0, -100]
        self.bonus = 3

    def brief(self):
        if self.phase == 'dock':
            if self.lock_hp:
                return '夺回巡逻艇', '靠近水手牢笼，射击门锁'
            return ('接应驾驶员', '到右侧舷梯交互登艇' if self.pilot else '靠近牢笼交互救出驾驶员')
        for nx, opening in NETS:
            if 0 <= nx - self.x < 300 and abs(self.y - opening) > 53:
                return '拦船浮网', '驶向绿色浮标之间的缺口'
        if self.lock == 1:
            if self.tow:
                return '反向拖带', '挂缆已接 · 向左拖回橙色系缆柱，再交互'
            return '拖开闸船', '驶向闸前浮筒，靠近交互挂缆'
        if self.lock == len(LOCKS):
            return '冲出外港', '驶过最后一道浮网，开往绿色航标'
        return ('外港双锁' if self.lock == 0 else '海门爆破',
                '上下变换航道，瞄准闸上两枚红锁射击')

    @property
    def missile_cooldown(self):
        return max(0, (self.missile_ready_at - self.clock + 59) // 60)

    def damage(self):
        if self.hurt:
            return
        self.hull -= 1
        self.hurt = 83
        self.spark = [self.x, self.y, self.clock]
        cue(self,'player_hit')
        if self.hull == 0:
            self.hull = 5
            self.x, self.y = self.safe_x, 310
            self.tow = False
            self.shells.clear()
            self.missiles.clear()
            self.incoming.clear()

    def targets(self):
        for i, (x, y) in enumerate(WATER_MINES):
            if i not in self.cleared_mines:
                yield 'mine', i, x, y, 24, 28
        for i, (x, y) in enumerate(GUN_BARGES):
            if self.barge_hp[i]:
                yield 'barge', i, x, y, 43, 32
        if self.lock < len(LOCKS):
            x, pins = LOCKS[self.lock]
            for i, y in enumerate(pins):
                if self.bolts[i]:
                    yield 'bolt', i, x, y, 21, 26

    def hit_target(self, x, y, damage, *, missile=False):
        for kind, i, tx, ty, reach_x, reach_y in self.targets():
            if abs(x - tx) >= reach_x or abs(y - ty) >= reach_y:
                continue
            if kind == 'mine':
                self.cleared_mines.append(i)
            elif kind == 'barge':
                self.barge_hp[i] = max(0, self.barge_hp[i] - damage)
            else:
                self.bolts[i] = max(0, self.bolts[i] - damage)
            if missile:
                self.missile_spark = [tx, ty, self.clock]
            else:
                self.spark = [tx, ty, self.clock]
            if missile or kind != 'barge' or not self.barge_hp[i]:
                cue(self, 'evac_blast')
            return True
        return False

    def advance_missile(self, missile):
        x, y, vy, life, lane = missile
        gate = LOCKS[self.lock][0] if self.lock < len(LOCKS) else HARBOR_EXIT
        candidates = ((tx - x + .7 * abs(ty - y), ty) for kind, _, tx, ty, _, _ in self.targets()
                      if x < tx <= min(gate, x + 555) and abs(ty - lane) <= (61 if kind == 'bolt' else 98))
        _, target_y = min(candidates, default=(0, y))
        desired = clamp((target_y - y) * .13, -4.5, 4.5)
        vy += clamp(desired - vy, -.48, .48)
        x += LAUNCH_MISSILE_SPEED
        y += vy
        missile[:] = [x, y, vy, life - 1, lane]
        return not (self.hit_target(x, y, 2, missile=True) or life <= 1 or x > gate + 22)

    def step(self, pad):
        self.clock += 1
        self.hurt = max(0, self.hurt - 1)
        if self.phase == 'dock':
            self.x = clamp(self.x + pad.dx * 3.5, 50, 850)
            if pad.dx:
                self.facing = pad.dx
            if self.lock_hp and pad.shoot and 0 < (384 - self.x) * self.facing < 300 and self.clock - self.shot_at >= 16:
                self.shot_at = self.clock
                self.lock_hp -= 1
                cue(self, 'evac_ricochet')
                self.spark = [384, 412, self.clock]
            if not self.lock_hp and pad.use and abs(self.x - 384) < 60:
                if not self.pilot:
                    cue(self, 'evac_cargo')
                self.pilot = True
            if self.pilot and pad.use and abs(self.x - 797) < 74:
                self.phase = 'canal'
                self.x, self.y = 70., 300.
                self.facing = 1
                cue(self,'evac_objective')
            return False

        stop = LOCKS[self.lock][0] - 96 if self.lock < len(LOCKS) else HARBOR_EXIT
        previous = self.x
        self.x = clamp(self.x + pad.dx * (2.15 if self.tow else 2.72), self.safe_x - 65, stop)
        # Side currents ease off near each lock so the firing lanes are steady.
        stream = .44 * math.sin(self.x / 218) if abs(self.x - stop) > 440 else 0
        self.y = clamp(self.y + pad.dy * 2.15 + stream, 184, 440)
        for wx, opening in NETS:
            if previous <= wx <= self.x and abs(self.y - opening) > 54:
                self.x = wx - 1
                self.damage()
        for i, (wx, wy) in enumerate(LIFE_RAFTS):
            if i not in self.rescued and pad.use and abs(self.x - wx) < 66 and abs(self.y - wy) < 43:
                self.rescued.append(i)
                self.hull = min(5, self.hull + 2)
                self.bonus += 2
                cue(self,'evac_cargo')

        if pad.shoot and self.clock - self.shot_at >= 16:
            self.shot_at = self.clock
            self.shells.append([self.x + LAUNCH_MUZZLE, self.y, 45])
            cue(self,'evac_rocket')
        if pad.jump and self.clock >= self.missile_ready_at:
            self.missile_ready_at = self.clock + LAUNCH_MISSILE_RELOAD
            self.missiles.append([self.x + LAUNCH_MUZZLE, self.y, 0., 62, self.y])
            cue(self,'evac_rocket')
        for shell in self.shells:
            shell[0] += 11.5
            shell[2] -= 1
            if shell[2] and self.hit_target(shell[0], shell[1], 1):
                shell[2] = 0
        self.shells = [s for s in self.shells if s[2] > 0]
        self.missiles = [missile for missile in self.missiles if self.advance_missile(missile)]
        for i,(wx,wy) in enumerate(GUN_BARGES):
            if self.barge_hp[i] and 50 < wx-self.x < 650 and (self.clock+i*39)%138 == 0:
                distance = math.hypot(self.x-wx,self.y-wy)
                self.incoming.append([wx-25,wy,4.2*(self.x-wx)/distance,4.2*(self.y-wy)/distance,145])
        for shot in self.incoming:
            shot[0] += shot[2]
            shot[1] += shot[3]
            shot[4] -= 1
            if abs(self.x-shot[0])<44 and abs(self.y-shot[1])<18:
                shot[4] = 0
                self.damage()
        self.incoming = [s for s in self.incoming if s[4]>0]
        for i, (wx, wy) in enumerate(WATER_MINES):
            if i not in self.cleared_mines and abs(self.x - wx) < 52 and abs(self.y - wy) < 28:
                self.cleared_mines.append(i)
                self.damage()
        if self.lock < len(LOCKS):
            gate, pins = LOCKS[self.lock]
            cleared = bool(pins) and not any(self.bolts)
            if not pins and pad.use:
                if abs(self.x - (gate - 130)) < 60 and abs(self.y - 388) < 38:
                    self.tow = True
                elif self.tow and abs(self.x - (gate - 595)) < 60 and abs(self.y - 232) < 39:
                    cleared = True
            if cleared:
                self.lock += 1
                self.safe_x = min(gate + 56, self.x)
                self.bolts = [4, 4]
                self.tow = False
                self.hull = min(5, self.hull + 1)
                cue(self,'evac_objective')
        return self.x >= HARBOR_EXIT

    def draw(self, surface):
        from . import vehicle_sortie_art as art
        art.launch(surface, self)


# Each lift runs between an actual freight pile and a particular bridge support.
# The second bay's wreck must be unloaded to its scrap chute first.
LIFTS = (
    (130, 389, 806, 347, 460, 264, '桁架段'),
    (751, 352, 155, 385, 520, 236, '坠落残骸'),
    (193, 411, 745, 360, 449, 218, '承重梁'),
    (774, 388, 179, 315, 488, 207, '外侧桥板'),
)
RIG_EXIT = 900
LANDING_DX, LANDING_DY = 29, 25


class GantryCrane:
    def __init__(self):
        self.phase = 'repair'
        self.x, self.y = 96., 432.
        self.clock = 0
        self.repair = 0
        self.lift = 0
        self.carry = False
        self.landed = 0
        self.warning = 0
        self.service = 0
        self.jacks = [False, False]
        self.cart = 105.
        self.bonus = 3

    def brief(self):
        if self.phase == 'repair':
            return ('井架断电', ('去工具架交互取熔断器', '返回配电箱，交互恢复吊机供电',
                               '进入右侧黄色操纵台，交互接管')[self.repair])
        if self.phase == 'service':
            return '下井接回液压回路', ('沿梯下井，交互取回阀芯', '沿梯上行，用阀芯接通黄铜泵',
                               '沿梯下行，开启右侧回油阀')[self.service]
        if self.phase == 'cross':
            if not all(self.jacks):
                return '负载试桥', '沿梯到上层扳下两只支撑销，再回试车旁'
            return '通车验收', '回到试车旁，按住交互向右推车过桥'
        name = LIFTS[self.lift][6]
        if not self.carry:
            return f'龙门吊 · {name}', '方向移动吊钩，对准金色吊耳交互起吊'
        if self.clock - self.warning < 75:
            return '负载被挡', '先向上提升越过挡架，再横移落钩'
        return f'吊装 · {name}', '吊钩提过黄线，对准绿色十字按交互落钩'

    def at_landing(self):
        _, _, tx, ty, *_ = LIFTS[self.lift]
        return abs(self.x - tx) <= LANDING_DX and abs(self.y - ty) <= LANDING_DY

    def step(self, pad):
        self.clock += 1
        if self.phase == 'repair':
            self.x = clamp(self.x + pad.dx * 3.6, 50, 910)
            station = (548, 194, 832)[self.repair]
            if pad.use and abs(self.x - station) < 47:
                self.repair += 1
                if self.repair == 3:
                    self.phase = 'gantry'
                    self.x, self.y = 495., 235.
                cue(self,'evac_cargo')
            return False
        if self.phase == 'service':
            self.walk_decks(pad, (218, 753), 304, 427)
            sx, sy = ((118,427),(519,304),(835,427))[self.service]
            if pad.use and abs(self.x-sx) < 39 and abs(self.y-sy) < 15:
                self.service += 1
                cue(self,'evac_cargo')
                if self.service == 3:
                    self.phase = 'gantry'
                    self.x,self.y = 750.,240.
            return False
        if self.phase == 'cross':
            pushing = (pad.use and pad.dx > 0 and not pad.dy and self.y == 432
                       and abs(self.cart-self.x) < 58)
            if pushing:
                limit = 258 if not self.jacks[0] else 620 if not self.jacks[1] else RIG_EXIT
                self.cart = min(limit,self.cart+1.9)
                self.x = self.cart-26
            else:
                self.walk_decks(pad, (186,767), 306,432)
            for i,sx in enumerate((398,699)):
                if not self.jacks[i] and pad.use and abs(self.x-sx)<35 and self.y==306:
                    self.jacks[i]=True
                    cue(self,'evac_shield_break')
            return self.cart >= RIG_EXIT

        pickup_x, pickup_y, _, _, mast, clearance, _ = LIFTS[self.lift]
        previous = self.x
        self.x = clamp(self.x + pad.dx * (1.65 if self.carry else 2.7), 64, 896)
        self.y = clamp(self.y + pad.dy * (1.7 if self.carry else 2.1), 159, 438)
        if self.carry and abs(self.x - mast) < 51 and self.y > clearance:
            if abs(previous - mast) >= 50:
                self.x = previous
            else:
                self.y = clearance
            self.warning = self.clock
        if pad.use:
            if not self.carry and abs(self.x - pickup_x) <= 22 and abs(self.y - pickup_y) <= 22:
                self.carry = True
                cue(self,'evac_cargo')
            elif self.carry and self.at_landing():
                self.lift += 1
                self.landed = self.clock
                self.carry = False
                cue(self,'evac_objective')
                if self.lift == 2:
                    self.phase = 'service'
                    self.x, self.y = 804.,304.
                elif self.lift == len(LIFTS):
                    self.phase = 'cross'
                    self.x, self.y = 62., 432.
        return False

    def walk_decks(self, pad, ladders, top, bottom):
        ladder = next((x for x in ladders if abs(self.x-x)<24),None)
        if pad.dy and ladder is not None:
            self.x = ladder
            self.y = clamp(self.y+pad.dy*1.95,top,bottom)
        elif self.y in (top,bottom):
            self.x = clamp(self.x+pad.dx*3.25,45,914)

    def draw(self, surface):
        from . import vehicle_sortie_art as art
        art.crane(surface, self)


# Gaps on the train roof must be jumped before the brake cab can be taken.
ROOFS = ((0, 273), (330, 555), (614, 806), (869, 1170))
# Couplings or buffers are on both possible routes, with independent rewards.
YARDS = ((1880, '油煤编组'), (4040, '钢水转运'), (6350, '冷却支线'), (8320, '车头制动'))
TRAIN_EXIT = 9070


class RailPursuit:
    def __init__(self):
        self.phase = 'roofs'
        self.x, self.y, self.vy = 75., 352., 0.
        self.clock = self.safe_x = self.shot_at = self.hurt = 0
        self.grounded = True
        self.cab_hp = 3
        self.yard = 0
        self.lane = 0
        self.fast = False
        self.shielded = False
        self.passed = []
        self.hitched = False
        self.hit = 0
        self.armor = 4
        self.shells = []
        self.spark = [0, 0, -100]
        self.bonus = 3

    def brief(self):
        if self.phase == 'roofs':
            return ('跳车夺控', '跳过车厢连接处，射开车头锁，再交互上车')
        if self.yard == len(YARDS):
            return '抢占调车台', '车厢已脱钩，向右驶出转辙场'
        gate, name = YARDS[self.yard]
        if self.hitched:
            return '反牵制动车', '向左倒车拖开制动架，直到缆绳拉断'
        if self.lane == 0 and gate-720 < self.x < gate-450:
            return name, '迎面炮火可按住跳跃举盾，放开恢复开炮'
        if self.x < gate - 360:
            return name, '岔道黄灯区用上下选轨 · 上轨炮击 / 下轨抢修'
        if self.lane and self.yard in (1, 3):
            return name, '到红色缓冲器前交互挂钩，再向左倒车'
        return (name, '射击前方红色车钩，甩掉武装车厢' if self.lane == 0 else
                '保持向右，交互挂入撞挡，撞开配重缓冲器')

    def step(self, pad):
        self.clock += 1
        self.hurt = max(0, self.hurt - 1)
        if self.phase == 'roofs':
            self.x = clamp(self.x + pad.dx * 3.3, 30, 1140)
            if self.grounded and pad.jump:
                self.vy = -7.7
            was_above = self.y <= 352
            self.vy += .37
            self.y += self.vy
            roof = next((left for left, right in ROOFS if left <= self.x <= right), None)
            self.grounded = self.vy >= 0 and was_above and self.y >= 352 and roof is not None
            if self.grounded:
                self.vy, self.y = 0., 352.
                self.safe_x = roof + 30
            if self.y > 526:
                self.x, self.y, self.vy = self.safe_x, 352., 0.
                self.grounded = True
            if pad.shoot and self.x > 820 and self.clock - self.shot_at >= 18:
                self.shot_at = self.clock
                self.cab_hp = max(0, self.cab_hp - 1)
                if self.cab_hp:
                    cue(self,'evac_ricochet')
            if self.x > 1035 and not self.cab_hp and pad.use:
                self.phase = 'rail'
                self.x, self.y, self.safe_x = 70., 300., 70
                cue(self,'evac_objective')
            return False

        self.y += clamp((299 if self.lane == 0 else 405) - self.y, -3.4, 3.4)
        gate = YARDS[self.yard][0] if self.yard < len(YARDS) else TRAIN_EXIT + 220
        # Switch signals govern points: a line stays selected once the train enters it.
        if not self.hitched and gate - 735 <= self.x <= gate - 320 and pad.dy:
            self.lane = int(pad.dy > 0)
        self.fast = bool(self.lane and pad.use and pad.dx > 0)
        self.shielded = bool(pad.jump)
        speed = 1.75 if self.shielded else 3.95 if self.fast else 2.72
        self.x = clamp(self.x + pad.dx * speed, self.safe_x - 42, gate - 76)
        if pad.shoot and not self.shielded and self.clock - self.shot_at >= 18:
            self.shot_at = self.clock
            self.shells.append([self.x + 55, self.y - 13, 34])
            cue(self,'evac_rocket')
        for shell in self.shells:
            shell[0] += 11
            shell[2] -= 1
            if self.yard < len(YARDS) and self.lane == 0 and abs(shell[0] - gate) < 19 and abs(shell[1] - 286) < 23:
                self.hit += 1
                shell[2] = 0
                self.spark = [gate, 286, self.clock]
        self.shells = [s for s in self.shells if s[2] > 0]
        if self.yard < len(YARDS):
            if self.lane == 0 and gate - 780 < self.x < gate - 170 and not self.hurt:
                # Jump lowers the shield while passing the head-on sentry beam.
                beam_x = gate - 60 - (self.clock % 156) * 6
                if not pad.jump and abs(self.x - beam_x) < 19:
                    self.armor -= 1
                    cue(self,'player_hit')
                    self.hurt = 102
                    if not self.armor:
                        self.x, self.armor = self.safe_x, 4
            drawbar = self.yard in (1, 3)
            if drawbar and self.lane and pad.use and self.x >= gate - 88:
                self.hitched = True
            pulled = self.hitched and self.x <= gate - 475
            if self.hit >= 4 or (self.fast and not drawbar and self.x >= gate - 76) or pulled:
                self.passed.append(self.lane)
                self.bonus += int(self.lane == 0)
                self.armor = min(4, self.armor + int(self.lane == 1))
                self.safe_x = self.x
                self.yard += 1
                self.hitched = False
                self.hit = 0
                self.spark = [gate, self.y, self.clock]
                cue(self,'evac_blast')
        return self.x >= TRAIN_EXIT

    def draw(self, surface):
        from . import vehicle_sortie_art as art
        art.train(surface, self)


def make(stage):
    return {0: ArmoredLaunch, 1: GantryCrane, 5: RailPursuit}[stage]()
