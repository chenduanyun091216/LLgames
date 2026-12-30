"""Mid-route battles. Solo and the room advance the same operation once per tick."""
from dataclasses import dataclass
import pygame

COMMAND_SHIELD_HP = 16
COMMAND_SHIELD_TICKS = 480


@dataclass(frozen=True)
class Operation:
    gate: int
    title: str
    task: str
    enemies: tuple


ROUTES = (
    (Operation(5360, '甲板夺控', 'assault', ('sentry', 'bulwark', 'jelly')),
     Operation(8550, '卸货吊索', 'breach', ('mortar', 'sentry', 'skimmer')),
     Operation(11650, '拖带引航浮标', 'escort', ('jelly', 'sapper', 'sentry')),
     Operation(14800, '搬运绞盘电瓶', 'recover', ('sapper', 'turret', 'sentry')),
     Operation(17300, '拦截舷侧指挥艇', 'command', ('skimmer', 'sentry', 'bulwark'))),
    (Operation(5980, '应急电网', 'breach', ('turret', 'sentry', 'sapper')),
     Operation(9400, '护送检修机', 'escort', ('bulwark', 'prism', 'sentry')),
     Operation(12550, '井架反扑', 'assault', ('mortar', 'skimmer', 'bulwark')),
     Operation(15600, '平台火控中枢', 'command', ('prism', 'jelly', 'sapper')),
     Operation(18250, '运送冷却电池', 'recover', ('prism', 'jelly', 'skimmer'))),
    (Operation(5100, '引导声呐探机', 'escort', ('jelly', 'burrower', 'skimmer')),
     Operation(9500, '倒灌隔舱', 'assault', ('sapper', 'jelly', 'prism')),
     Operation(13150, '水压联锁', 'breach', ('mortar', 'burrower', 'sentry')),
     Operation(16400, '打捞声呐电源', 'recover', ('burrower', 'jelly', 'sapper')),
     Operation(18950, '隧底猎群首领', 'command', ('burrower', 'prism', 'jelly'))),
    (Operation(3850, '打断锚链绞盘', 'breach', ('burrower', 'bulwark', 'skimmer')),
     Operation(7950, '龙骨伏击', 'assault', ('burrower', 'mortar', 'sapper')),
     Operation(12600, '引航潜水钟', 'escort', ('jelly', 'sentry', 'prism')),
     Operation(16400, '夺回浮坞炮座', 'command', ('sapper', 'bulwark', 'jelly')),
     Operation(19650, '船闸备用电源', 'recover', ('sentry', 'mortar', 'burrower'))),
    (Operation(3950, '护送热源探针', 'escort', ('skimmer', 'prism', 'burrower')),
     Operation(8500, '冰壁共振器', 'breach', ('turret', 'skimmer', 'jelly')),
     Operation(13000, '冰门争夺', 'assault', ('prism', 'burrower', 'bulwark')),
     Operation(17100, '运送加热电芯', 'recover', ('jelly', 'skimmer', 'prism')),
     Operation(20300, '冰岭巡猎长', 'command', ('skimmer', 'prism', 'mortar'))),
    (Operation(3350, '装甲车厢', 'assault', ('sentry', 'sapper', 'bulwark')),
     Operation(6800, '切断制动电缆', 'breach', ('mortar', 'sapper', 'prism')),
     Operation(10350, '引导冷却机', 'escort', ('skimmer', 'turret', 'sentry')),
     Operation(13850, '炉膛卫队', 'assault', ('bulwark', 'burrower', 'mortar')),
     Operation(17700, '列车调度官', 'command', ('sapper', 'skimmer', 'bulwark')),
     Operation(21350, '夺回点火电池', 'recover', ('skimmer', 'mortar', 'prism'))),
    (Operation(3250, '灯塔外防线', 'assault', ('prism', 'burrower', 'skimmer')),
     Operation(7150, '接应导航探机', 'escort', ('mortar', 'jelly', 'prism')),
     Operation(11150, '避雷阵列', 'breach', ('skimmer', 'sapper', 'prism')),
     Operation(14200, '塔冠反击', 'assault', ('burrower', 'bulwark', 'prism')),
     Operation(17900, '灯芯接力', 'recover', ('prism', 'sapper', 'skimmer')),
     Operation(22200, '雷暴指挥使', 'command', ('prism', 'burrower', 'skimmer'))),
    (Operation(3750, '回收冷却电芯', 'recover', ('sapper', 'prism', 'turret')),
     Operation(7300, '热泉分流器', 'breach', ('mortar', 'skimmer', 'sentry')),
     Operation(11500, '回流巷反扑', 'assault', ('burrower', 'sapper', 'bulwark')),
     Operation(15150, '护送冷凝探机', 'escort', ('jelly', 'sentry', 'prism')),
     Operation(18800, '蓄压炉卫队', 'assault', ('mortar', 'turret', 'skimmer')),
     Operation(22900, '裂谷总闸守卫', 'command', ('bulwark', 'prism', 'burrower'))),
    (Operation(4050, '引导测绘探机', 'escort', ('skimmer', 'jelly', 'prism')),
     Operation(7700, '供龛潮锁', 'breach', ('prism', 'sapper', 'mortar')),
     Operation(11150, '石阶伏兵', 'assault', ('burrower', 'bulwark', 'sentry')),
     Operation(15800, '回收密室电源', 'recover', ('skimmer', 'mortar', 'prism')),
     Operation(19300, '护殿水道', 'assault', ('jelly', 'sapper', 'burrower')),
     Operation(23800, '祭台执印者', 'command', ('prism', 'skimmer', 'jelly'))),
    (Operation(4250, '压力门联锁', 'breach', ('turret', 'sapper', 'mortar')),
     Operation(8250, '货轨截击', 'assault', ('skimmer', 'bulwark', 'sentry')),
     Operation(12350, '机库应急供电', 'recover', ('sapper', 'prism', 'turret')),
     Operation(15950, '护送检压探机', 'escort', ('jelly', 'skimmer', 'sentry')),
     Operation(19650, '通风井封锁', 'assault', ('burrower', 'mortar', 'prism')),
     Operation(24400, '发射台指挥官', 'command', ('bulwark', 'skimmer', 'sapper'))),
    (Operation(4350, '孢网封锁', 'breach', ('burrower', 'prism', 'sapper')),
     Operation(8300, '菌桥伏击', 'assault', ('skimmer', 'jelly', 'bulwark')),
     Operation(12550, '回收滤芯电瓶', 'recover', ('sapper', 'burrower', 'prism')),
     Operation(16950, '护送采样探机', 'escort', ('jelly', 'skimmer', 'mortar')),
     Operation(20850, '巨伞卫队', 'assault', ('bulwark', 'prism', 'burrower')),
     Operation(25450, '菌林守望长', 'command', ('prism', 'burrower', 'skimmer'))),
    (Operation(4450, '风帆阻击', 'assault', ('skimmer', 'prism', 'sentry')),
     Operation(8550, '风力联锁塔', 'breach', ('turret', 'skimmer', 'mortar')),
     Operation(12900, '护送气象探机', 'escort', ('jelly', 'skimmer', 'prism')),
     Operation(17700, '回收浮空电池', 'recover', ('sapper', 'skimmer', 'turret')),
     Operation(21800, '云巅防线', 'assault', ('bulwark', 'mortar', 'prism')),
     Operation(26400, '天穹巡航长', 'command', ('skimmer', 'bulwark', 'prism'))),
)


class Operations:
    def __init__(self, stage):
        self.route = ROUTES[stage]
        self.index = 0
        self.active = False
        self.wave = self.remaining = 0
        self.travel = 0
        self.relays = []
        self.cell = None
        self.carrier = None
        self.cleared_at = -1000

    @property
    def current(self):
        return self.route[self.index] if self.index < len(self.route) else None

    @property
    def drone_x(self):
        return self.current.gate - 585 + self.travel

    @staticmethod
    def relay_box(relay):
        return pygame.Rect(relay[0] - 19, relay[1] - 58, 38, 58)

    def by_cell(self, actor):
        return abs(actor.x - self.cell[0]) < 52 and abs(actor.y - self.cell[1]) < 55

    def by_socket(self, actor, terrain):
        socket = self.current.gate - 78
        return abs(actor.x - socket) < 58 and abs(actor.y - terrain.floor_y(socket)) < 55

    @staticmethod
    def by_relay(actor, relay):
        return actor.grounded and abs(actor.x - relay[0]) < 52 and abs(actor.y - relay[1]) < 50

    def strike_relay(self, world, relay, damage, point):
        if relay[2] <= 0:
            return
        relay[2] = max(0, relay[2] - damage)
        world.effect('evac_blast' if not relay[2] else 'hit', point, (255, 181, 78), heavy=not relay[2])

    def deploy(self, world, living):
        spec = self.current
        offsets = (462, 255, 99) if self.wave == 0 else (362, 182, 58)
        lineup = spec.enemies if self.wave == 0 else tuple(reversed(spec.enemies))
        for i, (kind, offset) in enumerate(zip(lineup, offsets)):
            actor = living[i % len(living)]
            unit = world.spawn(kind, spec.gate - offset, floor=actor.y)
            unit['operation'] = self.index
            if spec.task == 'command' and i == 0:
                unit.update(command_shield=True, command_shield_hp=COMMAND_SHIELD_HP,
                            command_shield_max=COMMAND_SHIELD_HP,
                            command_shield_until=world.clock + COMMAND_SHIELD_TICKS)
                if unit['kind'] == 'bulwark':
                    unit['armor'] = 0
                unit['hp'] = unit['max_hp'] = max(14 * world.hp_scale, unit['max_hp'] * 3)
            # A sentry may pace up to the shutter; a patrol cannot retreat behind it.
            unit['right'] = min(unit['right'], spec.gate - 50)
        self.wave += 1
        world.effect('evac_wave', (spec.gate - 220, 316), (255, 166, 99))

    def advance(self, world, living):
        spec = self.current
        if spec is None or (not self.active and max(actor.x for actor in living) < spec.gate - 740):
            return
        if not self.active:
            self.active = True
            self.deploy(world, living)
            if spec.task == 'breach':
                ramp = 1.0 + world.stage * world.diff_spec.stage_hp_ramp
                for x in (spec.gate - 375, spec.gate - 110):
                    floor = world.floor(x, 474).top
                    hp = max(6, round(8 * world.hp_scale * world.diff_spec.mob_hp_mult * ramp))
                    self.relays.append([x, floor, hp, hp])
            elif spec.task == 'recover':
                x = spec.gate - 550
                self.cell = (x, world.terrain.floor_y(x))

        if spec.task == 'recover':
            carrier = next((a for a in living if a.slot == self.carrier), None)
            if carrier is None:
                if self.carrier is not None:
                    self.cell = (self.cell[0], world.terrain.floor_y(self.cell[0]))
                    self.carrier = None
                for actor in living:
                    if actor.pressed('use') and self.by_cell(actor):
                        self.carrier = actor.slot
                        world.effect('evac_cargo', self.cell, (140, 235, 244))
                        if self.wave == 1:
                            self.deploy(world, living)
                        break
                return
            self.cell = (carrier.x, carrier.y - 58)
            if not (carrier.pressed('use') and self.by_socket(carrier, world.terrain)):
                return
        elif spec.task == 'command':
            squad = [unit for unit in world.units if unit.get('operation') == self.index]
            chief = next((unit for unit in squad if 'command_shield' in unit), None)
            if chief is None:
                self.remaining = 0
            else:
                self.remaining = sum(unit['hp'] > 0 for unit in squad if unit is not chief)
                if self.remaining == 0 and chief['command_shield']:
                    world.break_command_shield(chief, (chief['x'], chief['y']))
                if not chief['command_shield']:
                    self.wave = 2
                if chief['hp'] > 0:
                    return
        elif spec.task == 'assault':
            self.remaining = sum(unit['hp'] > 0 and unit.get('operation') == self.index for unit in world.units)
            if self.remaining:
                return
            if self.wave == 1:
                self.deploy(world, living)
                self.remaining = len(spec.enemies)
                return
        elif spec.task == 'breach':
            for relay in self.relays:
                if relay[2] and any(actor.pressed('use') and self.by_relay(actor, relay) for actor in living):
                    # A player in cover can also dismantle the relay at close range.
                    if world.clock % 10 == 0:
                        self.strike_relay(world, relay, 1, self.relay_box(relay).center)
            if self.wave == 1 and any(relay[2] <= 0 for relay in self.relays):
                self.deploy(world, living)
            if any(relay[2] > 0 for relay in self.relays):
                return
        else:
            if any(abs(actor.x - self.drone_x) <= 150 for actor in living):
                self.travel += 1.15
            if self.travel >= 260 and self.wave == 1:
                self.deploy(world, living)
            if self.travel < 535:
                return
        self.cleared_at = world.clock
        world.effect('evac_objective', (spec.gate, 365), (121, 242, 201))
        for actor in living:
            actor.hp = min(getattr(actor, 'MAX_HP', 5), actor.hp + 1)
            actor.support_ammo += 3
        self.index += 1
        self.active = False
        self.wave = self.remaining = self.travel = 0
        self.relays = []
        self.cell = self.carrier = None

    def snapshot(self):
        return (self.index, self.active, self.wave, self.remaining, self.travel, self.relays, self.cleared_at,
                self.cell, self.carrier)

    def load_snapshot(self, row):
        (self.index, self.active, self.wave, self.remaining, self.travel, self.relays, self.cleared_at,
         self.cell, self.carrier) = row

    def order(self, use):
        if self.current.task == 'assault':
            return f'清除标记守卫   {self.wave}/2 波 · 余 {self.remaining}'
        if self.current.task == 'breach':
            return f'射击或近身按 {use} 拆除   {sum(r[2] <= 0 for r in self.relays)}/2'
        if self.current.task == 'recover':
            return f'按 {use} 拾取电芯' if self.carrier is None else f'送回接线座 · 按 {use} 接通'
        if self.current.task == 'command':
            return f'击碎护盾或击破护卫   余 {self.remaining}' if self.wave == 1 else '护盾已破 · 击败指挥官'
        return f'靠近护送探机   {min(100, round(self.travel / 535 * 100))}%'
