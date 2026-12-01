"""Hostile actors, projectiles and telegraphed hazards, shared by solo and rooms."""
from collections import deque
import math

import pygame

from .feedback import FEEDBACK_TICKS
from .stage import CANISTERS, ENEMIES, HAZARDS


BOSSES = (
    ('铁钳船长', 'boss_crab', 24),
    ('熔炉守卫', 'boss_mecha_lizard', 32),
    ('深渊巨鲸', 'boss_ancient_whale', 40),
)
HEALTH = {'turret': 4, 'jelly': 2, 'sentry': 3}
WARNINGS = {'shockwave': '跃过冲击波', 'drill': '避开钻击', 'geyser': '离开水柱',
            'steam': '蒸汽泄放', 'surge': '倒灌 · 去高处'}
ZONE_SIZE = {'shockwave': (44, 102), 'drill': (52, 314), 'geyser': (62, 276),
             'steam': (116, 108), 'surge': (201, 62)}


def zone_bounds(zone):
    kind, x, floor, _, _ = zone
    width, height = ZONE_SIZE[kind]
    return pygame.Rect(x - width / 2, floor - height, width, height)


def approach(current, target, speed):
    return current + max(-speed, min(speed, target - current))


class Encounter:
    def __init__(self, game):
        self.units = []
        self.shots = []
        self.zones = []
        self.platforms = game.platforms
        self.cover = [pygame.Rect(x, y - h, w, h) for kind, x, y, w, h in game.props if kind == 'crate']
        self.clock = self.event_count = self.unit_count = 0
        self.events = deque(maxlen=128)
        self.stage, self.exit = game.stage, game.EXIT
        self.hp_scale = 1
        self.frozen_crabs = {}
        self.hazards = [(kind, x, 0) for kind, x in HAZARDS[self.stage]]
        self.canisters = [[x, floor, 2] for x, floor in CANISTERS[self.stage]]
        for kind, x in ENEMIES[self.stage]:
            self.spawn(kind, x, reinforcement=False)
        self.boss = self.add('boss', self.exit - 30, 360, BOSSES[self.stage][2])

    def floor(self, x, y=None):
        candidates = [deck for deck in self.platforms if deck.left <= x < deck.right]
        return candidates[0] if y is None else min(candidates, key=lambda deck: abs(deck.top - y))

    def spawn(self, kind, x, *, floor=None, reinforcement=True):
        deck = self.floor(x, floor)
        y = deck.top - (108 if kind == 'jelly' else 26)
        unit = self.add(kind, x, y, HEALTH[kind])
        unit['reinforcement'] = reinforcement
        unit['left'] = max(x - 145, deck.left + 13)
        unit['right'] = min(x + 145, deck.right - 13)
        if reinforcement:
            unit['arrives'] = self.clock + 35
            unit['next'] = unit['arrives'] + 16
        if kind == 'turret':
            crate = next((crate for crate in self.cover if crate.colliderect(self.box(unit))), None)
            if crate is not None:
                unit.update(x=crate.centerx, home_x=crate.centerx, y=crate.top - 24, home_y=crate.top - 24)
        return unit

    def add(self, kind, x, y, hp):
        self.unit_count += 1
        hp *= self.hp_scale
        unit = dict(id=self.unit_count, kind=kind, x=x, y=y, home_x=x, home_y=y, hp=hp, max_hp=hp,
                    next=0, fire=0, dx=-1., dy=0., attack=0, facing=-1, dash_until=0,
                    hit=-1000, frozen_until=0, phase=1, recoil=0, arrives=0)
        self.units.append(unit)
        return unit

    @staticmethod
    def box(unit):
        if unit['kind'] == 'turret':
            rect = pygame.Rect(0, 0, 65, 54)
            rect.midbottom = (round(unit['x']), round(unit['y'] + 24))
            return rect
        w, h = {'jelly': (48, 49), 'sentry': (46, 52), 'boss': (143, 145)}[unit['kind']]
        return pygame.Rect(unit['x'] - w / 2, unit['y'] - h / 2, w, h)

    @staticmethod
    def canister_box(canister):
        x, floor, _ = canister
        return pygame.Rect(x - 15, floor - 41, 30, 41)

    def damage_canister(self, canister, damage):
        if canister[2] <= 0:
            return
        canister[2] = max(0, canister[2] - damage)
        point = self.canister_box(canister).center
        if canister[2]:
            self.effect('cover', point, (222, 156, 91))
            return
        self.effect('evac_blast', point, (255, 155, 75), heavy=True, element='fire')
        for unit in self.units:
            if unit['hp'] > 0 and math.dist(point, (unit['x'], unit['y'])) <= 85:
                self.damage(unit, 4, self.box(unit).center, (255, 176, 80), 'fire')

    def advance(self, actors):
        self.clock += 1
        while self.events and self.clock - self.events[0][1] >= FEEDBACK_TICKS:
            self.events.popleft()
        self.frozen_crabs = {x: status for x, status in self.frozen_crabs.items() if status[1] > self.clock}
        alive = [actor for actor in actors if actor.state == 'playing']
        if not alive:
            return
        for unit in self.units:
            if unit['hp'] <= 0 or self.clock < unit['arrives']:
                continue
            target = min(alive, key=lambda actor: abs(actor.x - unit['x']) + abs(actor.y - unit['y']) * .35)
            if abs(target.x - unit['x']) <= 840:
                self.advance_unit(unit, target)
        for i, (kind, x, ready) in enumerate(self.hazards):
            if self.clock >= ready and any(abs(actor.x - x) < 305 for actor in alive):
                onset = self.clock + 54
                self.zones.append([kind, x, 474, onset, onset + 69])
                self.hazards[i] = kind, x, self.clock + 218
        self.zones[:] = [zone for zone in self.zones if self.clock < zone[4]]
        for zone in self.zones:
            if zone[0] == 'shockwave' and self.clock >= zone[3]:
                zone[1] -= 5.6
        self.advance_shots(alive)

    def advance_unit(self, unit, target):
        clock, kind = self.clock, unit['kind']
        if clock < unit['frozen_until']:
            if unit['fire']:
                unit['fire'] += 1
            unit['next'] += 1
            return
        if unit['fire']:
            if clock >= unit['fire']:
                self.fire(unit)
                unit.update(fire=0, recoil=clock)
            return

        distance = abs(target.x - unit['x'])
        unit['facing'] = 1 if target.x > unit['x'] else -1
        if kind == 'sentry':
            chase = distance < 450 and abs(target.y - unit['y'] - 25) < 87
            if chase:
                goal = target.x - unit['facing'] * 75 if distance > 85 else unit['x']
            else:
                goal = unit['home_x'] + math.sin(clock / 58 + unit['id']) * 70
            next_x = approach(unit['x'], max(unit['left'], min(unit['right'], goal)), 1.85 if chase else .85)
            if self.box(unit).move(next_x - unit['x'], 0).collidelist(self.cover) < 0:
                unit['x'] = next_x
        elif kind == 'jelly':
            if clock < unit['dash_until']:
                unit['x'] += unit['dx'] * 2.8
                unit['y'] = max(188, min(429, unit['y'] + unit['dy'] * 3.4))
                return
            drift = math.sin(clock / 42 + unit['id'])
            unit['x'] = approach(unit['x'], unit['home_x'] + drift * 56, 1.3)
            unit['y'] = approach(unit['y'], unit['home_y'] + drift * 34, 1.9)
        elif kind == 'boss':
            pressure = unit['phase'] == 2
            offset = 78 if pressure and unit['attack'] % 2 == 1 else 22
            unit['x'] = approach(unit['x'], self.exit - offset, .95 if pressure else .45)
            lift = (6, 14, 43)[self.stage]
            unit['y'] = approach(unit['y'], 355 + lift * math.sin(clock / 47), 1.25)

        reach = {'turret': 570, 'sentry': 480, 'jelly': 490, 'boss': 680}[kind]
        if clock < unit['next'] or distance >= reach:
            return
        dx, dy = target.x - unit['x'], target.y - 27 - unit['y']
        span = max(1, math.hypot(dx, dy))
        unit['dx'], unit['dy'] = dx / span, dy / span
        unit['attack'] += 1
        recovery, warning = {'turret': (191, 42), 'sentry': (154, 31), 'jelly': (173, 35), 'boss': (156, 54)}[kind]
        if kind == 'boss':
            enraged = unit['phase'] == 2
            if enraged or unit['attack'] % 2 == 0:
                self.boss_zones(unit, target)
            if enraged:
                recovery, warning = 126, 43
        unit['fire'], unit['next'] = clock + warning, clock + recovery

    def boss_zones(self, unit, target):
        kind = ('shockwave', 'drill', 'geyser')[self.stage]
        if kind == 'shockwave':
            anchors = (unit['x'] - 32,)
        elif kind == 'geyser' or unit['phase'] == 2:
            anchors = target.x - 83, target.x + 83
        else:
            anchors = (target.x,)
        for x in anchors:
            duration = 146 if kind == 'shockwave' else 43
            start = self.clock + 64
            self.zones.append([kind, x, 478, start, start + duration])
        self.effect('evac_warning', (unit['x'], unit['y']), (255, 177, 93))

    def fire(self, unit):
        kind = unit['kind']
        boss = kind == 'boss'
        if kind == 'jelly':
            unit['dash_until'] = self.clock + 34
        if boss:
            fans = ((-16, 0, 16), (-27, -9, 9, 27), (-32, -16, 0, 16, 32))[self.stage]
            if unit['phase'] == 2:
                fans = (-36, -24, -12, 0, 12, 24, 36)
        elif kind == 'turret':
            fans = ((0,), (-8, 8), (-12, 0, 12))[self.stage]
        else:
            fans = (-6, 6) if kind == 'sentry' else (0,)
        speed = {'turret': 4.55, 'sentry': 3.65, 'jelly': 2.8, 'boss': 3.95}[kind]
        bearing = math.atan2(unit['dy'], unit['dx'])
        for angle in fans:
            radians = bearing + math.radians(angle)
            dx, dy = math.cos(radians), math.sin(radians)
            self.shots.append([unit['x'] + dx * 22, unit['y'] + dy * 16, dx * speed, dy * speed,
                               self.clock + 240, int(boss)])
        self.effect('evac_enemy_shot', (unit['x'], unit['y']))

    def advance_shots(self, alive):
        kept = []
        for shot in self.shots:
            shot[0] += shot[2]
            shot[1] += shot[3]
            x, y = shot[:2]
            if (self.clock >= shot[4] or not -30 < y < 575 or
                    all(abs(actor.x - x) > 1040 for actor in alive)):
                continue
            if any(wall.collidepoint(x, y) for wall in self.cover):
                self.effect('cover', (x, y), (204, 156, 116))
            else:
                kept.append(shot)
        self.shots[:] = kept

    def effect(self, kind, point, color=None, *, heavy=False, element=None):
        self.event_count += 1
        self.events.append((self.event_count, self.clock, kind, *point, color, heavy, element))

    def freeze(self, unit, duration):
        if unit['kind'] != 'boss':
            unit['frozen_until'] = max(unit['frozen_until'], self.clock + duration)

    def damage(self, unit, amount, point, color, element=None):
        if unit['hp'] <= 0:
            return
        unit['hp'] = max(0, unit['hp'] - amount)
        unit['hit'] = self.clock
        heavy = unit['kind'] == 'boss'
        self.effect('boss_hit' if heavy else 'hit', point, color, heavy=heavy, element=element)
        if unit['hp'] == 0:
            frozen = unit['frozen_until'] > self.clock
            self.effect('kill', self.box(unit).center, heavy=heavy, element='ice' if frozen else element)
        elif heavy and unit['phase'] == 1 and unit['hp'] <= unit['max_hp'] / 2:
            unit.update(phase=2, fire=0, next=self.clock + 57)
            self.effect('evac_boss_phase', self.box(unit).center, (250, 131, 85), heavy=True)

    def strikes(self, body):
        for shot in self.shots:
            if body.inflate(7, 7).collidepoint(shot[:2]):
                self.shots.remove(shot)
                return True
        if any(self.clock >= zone[3] and zone_bounds(zone).colliderect(body) for zone in self.zones):
            return True
        return any(unit['hp'] > 0 and self.clock >= max(unit['frozen_until'], unit['arrives']) and
                   abs(unit['x'] - body.centerx) < 95 and self.box(unit).colliderect(body)
                   for unit in self.units)

    def snapshot(self, camera):
        return {'units': [unit for unit in self.units if abs(unit['x'] - camera - 480) < 740],
                'boss': self.boss, 'zones': self.zones, 'shots': self.shots, 'clock': self.clock,
                'canisters': self.canisters,
                'frozen_crabs': [[x, *status] for x, status in self.frozen_crabs.items()],
                'feedback': [event for event in self.events if camera - 160 < event[3] < camera + 1120]}
