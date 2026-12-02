"""Flooded salvage run and the two demolition routes through a ship's cutaway hull."""
import math

from .sorties import cue


def clamp(value, low, high):
    return max(low, min(value, high))


# Position, permanent opening depth and destructible bypass depth.
SILLS = ((1110, 200, 363), (2260, 385, 208), (3630, 222, 368),
         (4890, 372, 205), (6400, 198, 361), (7750, 372, 216), (9010, 216, 369))
BELLS = ((3080, 384), (5880, 194), (8380, 370))
VENTS = ((1380, 1850, 1), (3780, 4230, -1), (6500, 6950, 1), (8510, 8900, -1))
MINES = ((710, 292), (1470, 307), (1870, 382), (2510, 204), (3250, 337),
         (4160, 240), (4540, 344), (5180, 288), (5600, 213), (6100, 306),
         (6780, 370), (7300, 246), (8010, 338), (8660, 205), (9360, 310))
SALVAGE_SILLS = (1, 4)
EELS = ((1890, 315), (4620, 303), (7150, 320), (9450, 302))
SUB_END = 9920
PIER_LOCK_X, PIER_SHOT_RANGE = 467, 332
FUSE_TICKS = 30


class FloodedTunnel:
    def __init__(self):
        self.phase = 'pier'
        self.x, self.y = 80., 405.
        self.tick, self.last_shot = 0, -15
        self.pier_trace = None
        self.lock = 4
        self.hull = 4
        self.safe = self.sonar = self.beam = 0
        self.shells = [3] * len(SILLS)
        self.mines = [True] * len(MINES)
        self.torpedoes = []
        self.relics = [False] * len(SALVAGE_SILLS)
        self.eels = [2] * len(EELS)
        self.pulse = [-1000] * len(EELS)
        self.bell = self.cable = 0
        self.facing = 1
        self.vx = self.vy = 0.
        self.blast = [-1000, 0, 0]
        self.bonus = 3

    def brief(self):
        if self.phase == 'pier':
            if self.lock:
                return '冲破封舱', '靠近舷侧黄锁，射击击碎固定索'
            return '登上潜航器', '向右靠近艇舱，按交互下潜'
        if self.bell < len(BELLS):
            return '压力航道 · 救援潜钟', f'四向驾驶 · 射击鱼雷 · 交互声呐／拖救潜钟 {self.bell}/3'
        return '潜航器上浮', '向右驶进绿色升降井，靠近浮标按交互'

    def damage(self):
        if self.tick < self.safe:
            return
        self.hull -= 1
        cue(self, 'player_hit')
        self.safe = self.tick + 88
        self.blast = [self.tick, self.x, self.y]
        if self.hull == 0:
            self.x, self.y = BELLS[self.bell - 1] if self.bell else (92., 292.)
            self.vx = self.vy = 0.
            self.hull = 4
            self.safe = self.tick + 150
            self.torpedoes.clear()

    @staticmethod
    def mine_y(i, tick):
        return MINES[i][1] + 27 * math.sin(tick / 53 + i)

    def launch(self, direction):
        self.torpedoes.append([self.x + 39 * direction, self.y, direction, 0])
        self.last_shot = self.tick
        cue(self, 'evac_rocket')

    def eel_position(self, i):
        x, y = EELS[i]
        return x + 69 * math.sin(self.tick/80+i), y + 73 * math.sin(self.tick/63+i*1.75)

    def advance_rounds(self):
        for shot in self.torpedoes[:]:
            x, y, direction, age = shot
            nx = x + direction * 9
            hit = False
            for i, (wall, gap, seam) in enumerate(SILLS):
                if abs(nx - wall) <= 19 and abs(y - gap) > 52:
                    if abs(y - seam) < 50 and self.shells[i] > 0:
                        self.shells[i] -= 1
                        self.blast = [self.tick, wall, y]
                        if not self.shells[i]:
                            cue(self, 'evac_shield_break')
                        hit = True
                    elif abs(y - seam) >= 50:
                        hit = True
                    break
            if not hit:
                for i, (mx, _) in enumerate(MINES):
                    if self.mines[i] and abs(mx - nx) < 22 and abs(self.mine_y(i, self.tick) - y) < 24:
                        self.mines[i] = False
                        self.blast = [self.tick, mx, y]
                        cue(self, 'evac_blast')
                        hit = True
                        break
            if not hit:
                for i, hp in enumerate(self.eels):
                    ex, ey = self.eel_position(i)
                    if hp and abs(ex - nx) < 37 and abs(ey - y) < 25:
                        self.eels[i] -= 1
                        self.blast = [self.tick, ex, ey]
                        hit = True
                        break
            if hit or age >= 62:
                self.torpedoes.remove(shot)
            else:
                shot[0], shot[3] = nx, age + 1

    def step(self, pad):
        self.tick += 1
        if self.phase == 'pier':
            self.x = clamp(self.x + pad.dx * 2.75, 45, 398 if self.lock else 710)
            if pad.dx:
                self.facing = pad.dx
            if pad.shoot and self.tick - self.last_shot >= 15:
                self.last_shot = self.tick
                end_x = self.x + PIER_SHOT_RANGE * self.facing
                if self.lock and self.x < PIER_LOCK_X <= end_x:
                    end_x = PIER_LOCK_X
                    self.lock -= 1
                    self.blast = [self.tick, PIER_LOCK_X, 378]
                    cue(self, 'evac_blast' if self.lock == 0 else 'evac_shield_break')
                self.pier_trace = [self.x + 14 * self.facing, end_x]
            if not self.lock and self.x >= 640 and pad.use:
                self.phase, self.x, self.y = 'dive', 92., 294.
                cue(self, 'evac_cargo')
            return False

        if pad.dx:
            self.facing = pad.dx
        if pad.shoot and self.tick - self.last_shot >= 18:
            self.launch(self.facing)
        self.advance_rounds()
        if pad.use and self.tick >= self.sonar + 105:
            self.sonar = self.tick
            cue(self, 'evac_warning')
        current = sum(direction * 1.05 for start, end, direction in VENTS if start < self.x < end)
        self.vx += (pad.dx * 2.76 - self.vx) * .12
        self.vy += (pad.dy * 2.65 + current - self.vy) * .13
        old_y = self.y
        self.y = clamp(self.y + self.vy, 133, 447)
        right = BELLS[self.bell][0] + 142 if self.bell < len(BELLS) else SUB_END + 26
        nx = clamp(self.x + self.vx, 54, right)
        for i, (wall, gap, seam) in enumerate(SILLS):
            if abs(nx - wall) >= 46:
                continue
            if abs(self.y - gap) < 41 or (not self.shells[i] and abs(self.y - seam) < 38):
                continue
            if abs(self.x - wall) < 45:
                self.y, self.vy = old_y, 0.
            # Keep the craft on the approach side, including when it backs through a sill.
            if (self.x - wall) * self.vx < 0:
                nx = self.x
                self.vx = 0.
        self.x = nx
        for i, (mx, _) in enumerate(MINES):
            if self.mines[i] and abs(mx - self.x) < 45 and abs(self.mine_y(i, self.tick) - self.y) < 31:
                self.mines[i] = False
                self.damage()
        for i, hp in enumerate(self.eels):
            if hp and abs(self.x - EELS[i][0]) < 220:
                distance = math.dist((self.x,self.y), self.eel_position(i))
                if self.tick == self.sonar and distance < 170:
                    self.pulse[i] = self.tick + 68
                elif distance < 134 and self.tick > self.pulse[i] + 110:
                    self.pulse[i] = self.tick
                if distance < 108 and 32 <= self.tick - self.pulse[i] < 46:
                    self.damage()
        for i, idx in enumerate(SALVAGE_SILLS):
            wall, _, seam = SILLS[idx]
            if (not self.relics[i] and not self.shells[idx] and pad.use
                    and math.dist((self.x, self.y), (wall+78, seam)) < 42):
                self.relics[i] = True
                self.bonus += 2
                cue(self, 'evac_cargo')
        if self.bell < len(BELLS):
            x, y = BELLS[self.bell]
            if math.dist((self.x, self.y), (x, y)) < 58 and pad.use:
                self.cable += 1
                if self.cable >= 34:
                    self.bell += 1
                    self.cable = 0
                    self.hull = min(4, self.hull + 1)
                    self.bonus += 1
                    self.beam = self.tick
                    cue(self, 'evac_objective')
            else:
                self.cable = max(0, self.cable - 2)
        elif abs(self.x - SUB_END) < 60 and abs(self.y - 186) < 56 and pad.use:
            return True
        return False

    def draw(self, surface):
        from .breach_sortie_art import draw_tunnel
        draw_tunnel(surface, self)


# The upper galleries lose their floor completely at each of these spans.
GAPS = ((1480, 1910), (2850, 2960), (4180, 4700), (5202, 5304), (5520, 5630))
CRANES = (0, 2)
FANS = ((2220, 351), (4330, 440))
CASES = ((1590, 451), (3350, 448), (5200, 450))
DOCK_END = 6840
UPPER, LOWER = 264, 451
DAVIT = 5060
WORKER = (DAVIT + 203, 439)
CRADLE = (DAVIT + 427, 252)


class CutawayDock:
    def __init__(self):
        self.phase = 'wire'
        self.route = ''
        self.x, self.y = 74., float(LOWER)
        self.vy = 0.
        self.tick = self.safe = 0
        self.facing = 1
        self.grounded = True
        self.was_jump = False
        self.arm = self.work = 0
        self.flash = -1000
        self.trolleys = [GAPS[i][0] - 38 for i in CRANES]
        self.riding = -1
        self.fans = [False, False]
        self.cases = [False] * len(CASES)
        self.hook = [DAVIT + 35., 181.]
        self.lifted = self.saved = False
        self.anchor = 900
        self.oxygen = 3
        self.bonus = 3

    def brief(self):
        if self.phase == 'wire':
            return '选择爆破路线', '梯旁上下换层，靠近上层吊索或下层舱闸，按住交互装药'
        if self.phase == 'armed':
            return '退到防爆盾后', '向左退过黄线，按射击引爆所选装药'
        if self.phase == 'merge':
            return '排水泵房 · 会合', '走到绿色泵站按交互，重返主战场'
        if self.phase == 'davit':
            if self.lifted:
                return '吊起遇险焊工', '收索穿过甲板缺口，将人送到右侧担架按交互'
            return '接管救生吊臂', '方向移动吊钩并收放绳索，对准水面焊工按交互'
        if self.route == 'upper':
            if self.riding >= 0:
                return '吊索滑行', '向右移动吊车，抵达对岸按跳跃松索'
            if self.x > DAVIT - 240 and not self.saved:
                return '救生吊臂', '靠近黄色吊车操作台，按交互救出水面焊工'
            return '上层吊运线', '大断桥靠近吊钩按射击抓索，小缺口用跳跃跨过'
        return '下层沉船舱', '四向游动 · 靠近红阀按交互停叶轮，蓝箱可打捞'

    def step(self, pad):
        self.tick += 1
        fresh_jump = pad.jump and not self.was_jump
        self.was_jump = pad.jump
        if pad.dx:
            self.facing = pad.dx
        if self.phase in ('wire', 'armed'):
            climbing = abs(self.x - 347) < 43 and pad.dy
            if climbing:
                self.y = clamp(self.y + pad.dy * 3.2, UPPER, LOWER)
            elif self.y not in (UPPER, LOWER):
                return False
            else:
                self.x = clamp(self.x + pad.dx * 3., 45, 581)
            if self.phase == 'wire':
                if self.x >= 525 and self.y in (UPPER, LOWER) and pad.use:
                    self.arm += 1
                    if self.arm >= FUSE_TICKS:
                        self.route = 'upper' if self.y == UPPER else 'lower'
                        self.phase = 'armed'
                        cue(self, 'evac_warning')
                else:
                    self.arm = 0
            elif self.phase == 'armed' and self.x < 399 and pad.shoot:
                self.phase, self.flash = 'passage', self.tick
                self.y = UPPER if self.route == 'upper' else LOWER
                self.x = max(self.x, 165)
                cue(self, 'evac_blast')
            return False
        if self.phase == 'merge':
            self.x = clamp(self.x + pad.dx * 3.1, DOCK_END - 450, DOCK_END + 28)
            self.y = min(LOWER, self.y + 2.9)
            return self.x >= DOCK_END - 42 and pad.use
        if self.phase == 'davit':
            x, y = self.hook
            nx = clamp(x + pad.dx * 1.35, DAVIT + 30, DAVIT + 467)
            ny = clamp(y + pad.dy * 1.45, 145, 451)
            lip = UPPER - 7
            if ny > lip and not DAVIT+153 < nx < DAVIT+236:
                if y <= lip:
                    ny = lip
                else:
                    nx = x
            self.hook[:] = [nx, ny]
            if pad.use and math.dist(self.hook, WORKER) < 28 and not self.lifted:
                self.lifted = True
                cue(self, 'evac_cargo')
            elif pad.use and self.lifted and math.dist(self.hook, CRADLE) < 30:
                self.saved, self.phase = True, 'passage'
                self.bonus += 2
                cue(self, 'evac_objective')
            return False
        if self.route == 'upper':
            self.traverse_cranes(pad, fresh_jump)
            if not self.saved and self.x >= DAVIT-18:
                self.x = min(self.x, DAVIT + 3)
                if pad.use:
                    self.phase = 'davit'
        else:
            self.swim_hold(pad)
        if self.x >= DOCK_END - 410:
            self.phase = 'merge'
        return False

    def traverse_cranes(self, pad, jump):
        if self.riding >= 0:
            i = self.riding
            left, right = GAPS[CRANES[i]]
            self.x = self.trolleys[i] = clamp(self.x + pad.dx * 2.8, left - 38, right + 45)
            self.y = UPPER - 18
            if jump or (pad.dx > 0 and self.x >= right + 44):
                self.riding, self.vy, self.grounded = -1, -5.2, False
            return
        if pad.shoot:
            for i, hook in enumerate(self.trolleys):
                a, b = GAPS[CRANES[i]]
                departing = (hook < b + 25 and pad.dx >= 0) or (hook > a - 24 and pad.dx < 0)
                if departing and abs(hook - self.x) < 67 and abs(self.y - UPPER) < 76:
                    self.riding = i
                    self.x, self.y = hook, UPPER - 18
                    cue(self, 'evac_cargo')
                    return
        if jump and self.grounded:
            self.vy, self.grounded = -8.3, False
        self.x = clamp(self.x + pad.dx * 2.25, 120, DOCK_END)
        gap = any(left < self.x < right for left, right in GAPS)
        old_y = self.y
        self.vy += .27
        self.y += self.vy
        self.grounded = not gap and old_y <= UPPER and self.y >= UPPER
        if self.grounded:
            self.y, self.vy = UPPER, 0.
            if self.x > self.anchor + 390:
                self.anchor = self.x
        if self.y > 508:
            # After falling the crane is always reachable on the same bank as the player.
            gap_start = next((a for a, b in GAPS if a - 80 < self.x < b + 80), self.anchor)
            self.x, self.y, self.vy = min(self.anchor, gap_start - 58), UPPER, 0.
            self.grounded = True
            for i, idx in enumerate(CRANES):
                a, b = GAPS[idx]
                if self.x <= a:
                    self.trolleys[i] = a - 38
            self.flash = self.tick
            cue(self, 'player_hit')

    def swim_hold(self, pad):
        speed = 1.95
        self.y = clamp(self.y + pad.dy * 2.5, 331, 461)
        nx = clamp(self.x + pad.dx * speed, 120, DOCK_END)
        working = False
        for i, (fx, vy) in enumerate(FANS):
            if self.fans[i]:
                continue
            if nx >= fx - 70:
                nx = min(nx, fx - 70)
            if abs(self.x - (fx - 105)) < 52 and abs(self.y - vy) < 34 and pad.use:
                working = True
                self.work += 1
                if self.work >= 42:
                    self.fans[i] = True
                    self.work = 0
                    self.flash = self.tick
                    cue(self, 'evac_objective')
            break
        if not working:
            self.work = 0
        self.x = nx
        for i, (x, y) in enumerate(CASES):
            if not self.cases[i] and abs(self.x - x) < 37 and abs(self.y - y) < 35 and pad.use:
                self.cases[i] = True
                self.bonus += 2
                self.oxygen = min(3, self.oxygen + 1)
                cue(self, 'evac_cargo')
        if self.tick < self.safe:
            return
        for x, y in self.wreckage():
            if abs(self.x - x) < 36 and abs(self.y - y) < 24:
                self.safe = self.tick + 94
                self.oxygen -= 1
                cue(self, 'player_hit')
                if not self.oxygen:
                    cleared = [fx for (fx, _), off in zip(FANS, self.fans) if off]
                    self.x = max(cleared, default=710) + 95
                    self.y, self.oxygen = 350, 3
                break

    def wreckage(self):
        for i, base in enumerate((1180, 1830, 2670, 3210, 3850, 4870, 5640, 6110)):
            yield base + 50 * math.sin(self.tick / 62 + i), 395 + 49 * math.sin(self.tick / 54 + i * 1.7)

    def draw(self, surface):
        from .breach_sortie_art import draw_dock
        draw_dock(surface, self)


def make(stage):
    return {2: FloodedTunnel, 3: CutawayDock}[stage]()
