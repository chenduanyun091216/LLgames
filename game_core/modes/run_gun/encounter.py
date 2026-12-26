"""Hostile actors, projectiles and telegraphed hazards, shared by solo and rooms."""
from collections import deque
import math

import pygame

from ... import config
from ...combat_stats import attack_credit
from .boss_patterns import BOSSES, fire_boss, move_boss, prepare_boss
from .feedback import FEEDBACK_TICKS
from .hostile_fire import BREAKABLE, SHOT_TINT, Round, advance_special, mine, ray_hits, spread
from .rail_cart import RailCart
from .skills import near_point
from .specialists import SPECIALISTS, dig, fire_specialist, move_specialist, prepare_specialist
from .stage import CANISTERS, ENEMIES, HAZARDS, PATROLS
from .terrain import moving_decks


HEALTH = {'turret': 4, 'jelly': 2, 'sentry': 3, 'bulwark': 3, 'mortar': 3,
          **{kind: spec.hp for kind, spec in SPECIALISTS.items()}}
V1_UNIT_KINDS = {'bulwark': 'sentry', 'mortar': 'turret', 'burrower': 'sentry',
                 'skimmer': 'jelly', 'sapper': 'sentry', 'prism': 'turret',
                 'rusher': 'sentry', 'stinger': 'jelly', 'spitter': 'sentry'}
MORTAR_FLIGHT = 54
AIRSTRIKE_FLIGHT, AIRSTRIKE_AFTERGLOW = 54, 16
AIRSTRIKE_REACH, AIRSTRIKE_RADIUS, AIRSTRIKE_DAMAGE = 520, 82, 4
TURRET_LOADS = (Round.PULSE, Round.CINDER, Round.PULSE, Round.MINE,
                Round.FROST, Round.MINE, Round.CAPSULE, Round.CINDER, Round.CAPSULE, Round.HEAVY,
                Round.CAPSULE, Round.HEAVY)
WARNINGS = {'shockwave': '跃过冲击波', 'drill': '避开钻击', 'geyser': '离开水柱',
            'steam': '蒸汽泄放', 'surge': '倒灌 · 去高处', 'mortar': '炮击落点', 'anchor': '锚索破甲板'}
ZONE_SIZE = {'shockwave': (44, 70), 'drill': (52, 314), 'geyser': (62, 276),
             'steam': (116, 108), 'surge': (201, 62), 'mortar': (94, 57), 'anchor': (51, 166)}


def zone_bounds(zone):
    kind, x, floor = zone[:3]
    width, height = ZONE_SIZE[kind]
    return pygame.Rect(x - width / 2, floor - height, width, height)


def approach(current, target, speed):
    return current + max(-speed, min(speed, target - current))


def shield_raised(unit, clock):
    return (unit['armor'] > 0 and not unit['fire'] and
            clock >= max(unit['open_until'], unit['frozen_until']))


class Encounter:
    def __init__(self, game):
        self.combat_stats = game.combat_stats
        self.units = []
        self.shots = []
        self.rays = []
        self.zones = []
        self.airstrikes = []
        self.skill_airstrikes = []
        self.platforms = game.platforms
        self.terrain = game.terrain
        self.cover = [pygame.Rect(x, y - h, w, h) for kind, x, y, w, h in game.props if kind == 'crate']
        self.cover.extend(self.terrain.barriers)
        self.clock = self.event_count = self.unit_count = 0
        self.events = deque(maxlen=128)
        self.stage, self.exit = game.stage, game.EXIT
        self.hp_scale = 1
        self.frozen_crabs = {}
        self.freeze_locks = {}
        self.hazards = [(kind, x, 0) for kind, x in HAZARDS[self.stage]]
        self.canisters = [[x, self.terrain.floor_y(x) if floor is None else floor, 2]
                          for x, floor in CANISTERS[self.stage]]
        for kind, x in ENEMIES[self.stage]:
            self.spawn(kind, x, reinforcement=False)
        for kind, x in PATROLS[self.stage]:
            floor = self.terrain.floor_y(x) if kind in ('rusher', 'spitter') else None
            unit = self.spawn(kind, x, floor=floor, reinforcement=False)
            # A solid passage wall can occupy a slot in the formation.
            if self.box(unit).collidelist(self.cover) >= 0:
                self.units.pop()
        self.rail_cart = RailCart() if self.stage == 1 else None
        if self.rail_cart:
            for x in (3020, 3760):
                self.spawn('sentry', x, floor=474, reinforcement=False)
        self.boss = self.add('boss', self.exit - 30, 360, BOSSES[self.stage][2])
        self.boss['engaged'] = False

    def floor(self, x, y=None):
        candidates = [deck for deck in self.platforms if deck.left <= x < deck.right]
        candidates.append(self.terrain.ground_deck(x))
        return candidates[0] if y is None else min(candidates, key=lambda deck: abs(deck.top - y))

    def landing_floor(self, x, y):
        ground = self.terrain.floor_y(x)
        decks = (*self.platforms, *moving_decks(self.stage, self.clock))
        levels = [ground, *(deck.top for deck in decks if deck.left <= x < deck.right)]
        if self.rail_cart and self.rail_cart.deck.left <= x < self.rail_cart.deck.right:
            levels.append(self.rail_cart.TOP)
        return min((height for height in levels if height >= y - 2), default=ground)

    def spawn(self, kind, x, *, floor=None, reinforcement=True):
        deck = self.floor(x, floor)
        height = SPECIALISTS[kind].size[1] if kind in SPECIALISTS else 52
        elevation = 108 if kind in ('jelly', 'skimmer', 'stinger') else height / 2
        unit = self.add(kind, x, deck.top - elevation, HEALTH[kind])
        unit['reinforcement'] = reinforcement
        if kind in ('bulwark', 'sentry', 'burrower', 'sapper', 'rusher') and deck.top == self.terrain.floor_y(x):
            unit['follows_ground'] = True
        patrol = 268 if kind == 'burrower' else 145
        unit['left'] = max(x - patrol, deck.left + 13)
        unit['right'] = min(x + patrol, deck.right - 13)
        if kind == 'rusher' and unit.get('follows_ground'):
            unit['left'], unit['right'] = x - 185, x + 185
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
        hp = config.round_enemy_hp(hp * self.hp_scale)
        unit = dict(id=self.unit_count, kind=kind, x=x, y=y, home_x=x, home_y=y, hp=hp, max_hp=hp,
                    next=0, fire=0, dx=-1., dy=0., attack=0, facing=-1, dash_until=0,
                    hit=-1000, frozen_until=0, phase=1, recoil=0, arrives=0)
        if kind == 'bulwark':
            unit.update(armor=3, armor_hit=-1000, open_until=0)
        self.units.append(unit)
        return unit

    @staticmethod
    def box(unit):
        if unit['kind'] == 'turret':
            rect = pygame.Rect(0, 0, 65, 54)
            rect.midbottom = (round(unit['x']), round(unit['y'] + 24))
            return rect
        kind = unit['kind']
        w, h = SPECIALISTS[kind].size if kind in SPECIALISTS else {
            'jelly': (48, 49), 'sentry': (46, 52), 'bulwark': (58, 52),
            'mortar': (55, 52), 'boss': (143, 145)}[kind]
        return pygame.Rect(unit['x'] - w / 2, unit['y'] - h / 2, w, h)

    @staticmethod
    def canister_box(canister):
        x, floor, _ = canister
        return pygame.Rect(x - 15, floor - 41, 30, 41)

    def damage_canister(self, canister, damage, *, credit=None):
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
                self.damage(unit, 4, self.box(unit).center, (255, 176, 80), 'fire', credit=credit)

    def call_airstrike(self, operator):
        candidates = (box for kind, enemy, box in operator.enemy_targets(operator.x, AIRSTRIKE_REACH)
                      if kind == 'crab' or enemy['arrives'] <= self.clock)
        target = min(candidates, key=lambda box: math.dist(box.center, (operator.x, operator.y - 27)),
                     default=None)
        if target is None:
            return
        x, y = target.midbottom
        direction = 1 if x >= operator.x else -1
        credit = attack_credit(operator.player, operator.player.character)
        self.airstrikes.append((x, y, self.clock + AIRSTRIKE_FLIGHT, direction, credit))

    def advance_airstrikes(self, actor):
        self.airstrikes[:] = [strike for strike in self.airstrikes
                              if self.clock < strike[2] + AIRSTRIKE_AFTERGLOW]
        for x, y, impact, _, credit in self.airstrikes:
            if self.clock != impact:
                continue
            point = x, y - 20
            color = (255, 174, 74)
            self.effect('evac_blast', point, color, heavy=True, element='fire')
            for kind, enemy, box in actor.enemy_targets(x, AIRSTRIKE_RADIUS + 88):
                if kind == 'unit' and enemy['arrives'] > self.clock:
                    continue
                contact = near_point(box, point)
                if math.dist(point, contact) <= AIRSTRIKE_RADIUS:
                    actor.apply_shot_hit(kind, enemy, box, contact, AIRSTRIKE_DAMAGE, color, 'fire', credit=credit)

    def advance(self, actors):
        self.clock += 1
        while self.events and self.clock - self.events[0][1] >= FEEDBACK_TICKS:
            self.events.popleft()
        self.frozen_crabs = {x: status for x, status in self.frozen_crabs.items() if status[1] > self.clock}
        self.freeze_locks = {key: until for key, until in self.freeze_locks.items() if until > self.clock}
        self.skill_airstrikes[:] = [strike for strike in self.skill_airstrikes if strike.advance(self.clock)]
        alive = [actor for actor in actors if actor.state == 'playing']
        if not alive:
            return
        if self.rail_cart:
            self.rail_cart.advance(self, alive)
        for unit in self.units:
            if unit['hp'] <= 0 or self.clock < unit['arrives']:
                continue
            target = min(alive, key=lambda actor: abs(actor.x - unit['x']) + abs(actor.y - unit['y']) * .35)
            distance = abs(target.x - unit['x'])
            if unit is self.boss and distance <= 690:
                unit['engaged'] = True
            if distance <= 840:
                self.advance_unit(unit, target)
                if unit.get('follows_ground') and not (unit['kind'] == 'burrower' and
                                                      (unit['fire'] or 'erupted' in unit)):
                    unit['y'] = self.terrain.floor_y(unit['x']) - self.box(unit).h / 2
        for i, (kind, x, ready) in enumerate(self.hazards):
            if self.clock >= ready and any(abs(actor.x - x) < 305 for actor in alive):
                onset = self.clock + 54
                self.zones.append([kind, x, self.terrain.floor_y(x), onset, onset + 69])
                self.hazards[i] = kind, x, self.clock + 218
        self.zones[:] = [zone for zone in self.zones if self.clock < zone[4]]
        self.rays[:] = [ray for ray in self.rays if self.clock < ray[5]]
        for zone in self.zones:
            if zone[0] == 'shockwave' and self.clock >= zone[3]:
                zone[1] -= 5.6
            elif zone[0] == 'mortar' and self.clock == zone[3]:
                self.effect('evac_mortar_impact', (zone[1], zone[2] - 10), (255, 174, 74), heavy=True)
        self.advance_airstrikes(alive[0])
        self.advance_shots(alive)

    def skill_airstrike_effects(self):
        for strike in self.skill_airstrikes:
            yield from strike.visuals(self.clock)

    def advance_unit(self, unit, target):
        clock, kind = self.clock, unit['kind']
        if clock < unit['frozen_until']:
            if unit['fire']:
                unit['fire'] += 1
            unit['next'] += 1
            return
        if unit['fire']:
            if kind == 'burrower':
                dig(self, unit)
            if clock >= unit['fire']:
                self.fire(unit)
                unit.update(fire=0, recoil=clock)
            return

        distance = abs(target.x - unit['x'])
        if kind == 'bulwark' and clock < unit['dash_until']:
            self.move_ground(unit, unit['facing'] * 6)
            return
        unit['facing'] = 1 if target.x > unit['x'] else -1
        if kind in SPECIALISTS:
            if move_specialist(self, unit, target):
                return
        elif kind == 'bulwark':
            if clock >= unit['open_until'] and distance > 55:
                self.move_ground(unit, unit['facing'] * 1.25)
            if abs(target.y - unit['y'] - 26) > 63:
                return
        elif kind == 'sentry':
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
            move_boss(self, unit)

        reach = SPECIALISTS[kind].reach if kind in SPECIALISTS else {
            'turret': 570, 'sentry': 480, 'jelly': 490, 'bulwark': 172, 'mortar': 590, 'boss': 680}[kind]
        if clock < unit['next'] or distance >= reach:
            return
        dx, dy = target.x - unit['x'], target.y - 27 - unit['y']
        span = max(1, math.hypot(dx, dy))
        unit['dx'], unit['dy'] = dx / span, dy / span
        unit['attack'] += 1
        if kind == 'turret':
            unit['load'] = TURRET_LOADS[self.stage] if unit['attack'] % 2 == 0 else Round.PULSE
        if kind == 'boss':
            recovery, warning = prepare_boss(self, unit, target)
        elif kind in SPECIALISTS:
            recovery, warning = prepare_specialist(self, unit, target)
        else:
            recovery, warning = {'turret': (191, 42), 'sentry': (154, 31), 'jelly': (173, 35),
                                 'bulwark': (142, 31), 'mortar': (190, 26)}[kind]
        if kind == 'mortar':
            # Mark the deck below the target, including when they are jumping under an upper route.
            unit['landing'] = (target.x, self.landing_floor(target.x, target.y))
        if 'command_shield' in unit and not unit['command_shield']:
            recovery = warning + round((recovery - warning) * .68)
        unit['fire'], unit['next'] = clock + warning, clock + recovery

    def move_ground(self, unit, stride):
        x = max(unit['left'], min(unit['right'], unit['x'] + stride))
        if self.box(unit).move(round(x - unit['x']), 0).collidelist(self.cover) < 0:
            unit['x'] = x

    def fire(self, unit):
        kind = unit['kind']
        if kind in SPECIALISTS:
            fire_specialist(self, unit)
            return
        if kind == 'boss':
            fire_boss(self, unit)
            return
        if kind == 'bulwark':
            unit['dash_until'] = self.clock + 24
            unit['open_until'] = self.clock + 63
            return
        if kind == 'mortar':
            x, deck = unit['landing']
            start = self.clock + MORTAR_FLIGHT
            self.zones.append(['mortar', x, deck, start, start + 13,
                               unit['x'] + unit['facing'] * 19, unit['y'] - 22])
            self.effect('evac_enemy_shot', (unit['x'], unit['y']))
            return
        if kind == 'turret' and unit.get('load', Round.PULSE) != Round.PULSE:
            load = unit['load']
            origin = unit['x'] + unit['dx'] * 24, unit['y'] + unit['dy'] * 14
            bearing = math.atan2(unit['dy'], unit['dx'])
            if load == Round.MINE:
                mine(self, origin, origin[0] + unit['dx'] * 190)
            elif load == Round.CAPSULE:
                spread(self.shots, origin, bearing, (0,), 3.2, self.clock + 48, load)
            else:
                # Lofted slag and ice settle back into the lane after clearing low cover.
                angles = (10, 25) if unit['facing'] < 0 else (-25, -10)
                spread(self.shots, origin, bearing, angles, 4.7, None, load)
            self.effect('evac_enemy_shot', origin)
            return
        if kind == 'jelly':
            unit['dash_until'] = self.clock + 34
        if kind == 'turret':
            fans = ((0,), (-8, 8), (-12, 0, 12))[min(2, self.stage)]
        else:
            fans = (-6, 6) if kind == 'sentry' else (0,)
        speed = {'turret': 4.55, 'sentry': 3.65, 'jelly': 2.8}[kind]
        bearing = math.atan2(unit['dy'], unit['dx'])
        for angle in fans:
            radians = bearing + math.radians(angle)
            dx, dy = math.cos(radians), math.sin(radians)
            self.shots.append([unit['x'] + dx * 22, unit['y'] + dy * 16, dx * speed, dy * speed,
                               None, Round.PULSE])
        self.effect('evac_enemy_shot', (unit['x'], unit['y']))

    def advance_shots(self, alive):
        kept, children = [], []
        for shot in self.shots:
            start = shot[0], shot[1]
            shot[0] += shot[2]
            shot[1] += shot[3]
            if shot[5] >= Round.CAPSULE and advance_special(self, shot, start[1], children):
                continue
            x, y = shot[:2]
            if ((shot[4] is not None and self.clock >= shot[4]) or not -48 < y < 575 or
                    all(abs(actor.x - x) > 1040 for actor in alive)):
                continue
            ground = self.terrain.ground_contact(start, (x, y))
            if ground is not None or any(wall.collidepoint(x, y) for wall in self.cover):
                self.effect('cover', ground or (x, y), (204, 156, 116))
            else:
                kept.append(shot)
        self.shots[:] = kept + children

    def ordnance_targets(self, x, reach):
        # The radiation beam can disarm multiple rounds while consuming this iterator.
        for shot in self.shots[:]:
            radius = BREAKABLE.get(shot[5])
            if radius and abs(shot[0] - x) < reach:
                yield 'ordnance', shot, pygame.Rect(shot[0] - radius, shot[1] - radius, radius * 2, radius * 2)

    def disarm(self, shot, point):
        self.shots.remove(shot)
        self.effect('evac_shield_break', point, SHOT_TINT[shot[5]])

    def interrupt_prism(self, unit):
        self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
        unit.update(fire=0, next=self.clock + 83, interrupted=self.clock)

    def effect(self, kind, point, color=None, *, heavy=False, element=None):
        self.event_count += 1
        self.events.append((self.event_count, self.clock, kind, *point, color, heavy, element))

    def freeze(self, unit, duration, *, field=False):
        if not field and (unit['kind'] == 'boss' or unit.get('command_shield')):
            return
        until = self.clock + duration
        unit['frozen_until'] = max(unit['frozen_until'], until)
        if field:
            self.freeze_locks['unit', unit['id']] = until
        if unit['kind'] == 'prism':
            self.interrupt_prism(unit)

    def damage(self, unit, amount, point, color, element=None, *, credit=None):
        if unit['hp'] <= 0:
            return
        if unit.get('command_shield'):
            if self.clock >= unit.get('block_again', 0):
                self.effect('evac_shield_block', point, (136, 222, 249))
                unit['block_again'] = self.clock + 12
            return
        if unit['kind'] == 'prism' and unit['fire']:
            self.interrupt_prism(unit)
            self.effect('evac_shield_break', point, (247, 164, 218))
        if unit['kind'] == 'bulwark' and shield_raised(unit, self.clock):
            box = self.box(unit)
            if (point[0] - unit['x']) * unit['facing'] >= box.w * .25 and point[1] > box.top + 7:
                absorbed = min(unit['armor'], amount)
                unit['armor'] -= absorbed
                amount -= absorbed
                unit['armor_hit'] = self.clock
                self.effect('evac_shield_block' if unit['armor'] else 'evac_shield_break',
                            point, (143, 220, 241), heavy=not unit['armor'])
                if amount <= 0:
                    return
        before = unit['hp']
        unit['hp'] = max(0, before - amount)
        self.combat_stats.record(credit, before - unit['hp'], defeated=unit['hp'] == 0)
        unit['hit'] = self.clock
        center = self.box(unit).center
        dx, dy = center[0] - point[0], center[1] - point[1]
        distance = math.hypot(dx, dy)
        unit['hit_push'] = (round(dx / distance, 2), round(dy / distance, 2)) if distance else (-unit['facing'], 0)
        heavy = unit['kind'] == 'boss'
        self.effect('boss_hit' if heavy else 'hit', point, color, heavy=heavy, element=element)
        if unit['hp'] == 0:
            if unit['kind'] in ('prism', 'boss'):
                self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
            frozen = unit['frozen_until'] > self.clock
            self.effect('kill', self.box(unit).center, heavy=heavy, element='ice' if frozen else element)
        elif heavy and unit['phase'] == 1 and unit['hp'] <= unit['max_hp'] / 2:
            self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
            unit.pop('dash_at', None)
            unit.pop('dash_sweeps', None)
            unit.update(phase=2, fire=0, attack=0, next=self.clock + 57)
            self.effect('evac_boss_phase', self.box(unit).center, (250, 131, 85), heavy=True)

    def strikes(self, body):
        for shot in self.shots:
            if body.inflate(7, 7).collidepoint(shot[:2]):
                self.shots.remove(shot)
                return True
        if any(self.clock >= ray[4] and ray_hits(ray, body) for ray in self.rays):
            return True
        if any(self.clock >= zone[3] and zone_bounds(zone).colliderect(body) for zone in self.zones):
            return True
        return any(unit['hp'] > 0 and self.clock >= max(unit['frozen_until'], unit['arrives']) and
                   not (unit['kind'] == 'burrower' and unit['fire']) and
                   abs(unit['x'] - body.centerx) < 95 and self.box(unit).colliderect(body)
                   for unit in self.units)

    def snapshot(self, camera):
        # Installed clients advertise the same v1 protocol and index their art by kind.
        units = []
        left, right = camera - 260, camera + 1220
        for unit in self.units:
            if left < unit['x'] < right:
                kind = unit['kind']
                if kind in V1_UNIT_KINDS:
                    unit = dict(unit, kind=V1_UNIT_KINDS[kind], variant=kind)
                units.append(unit)
        zones, mortar_origins = [], []
        for zone in self.zones:
            if zone[0] == 'mortar':
                mortar_origins.append((len(zones), *zone[5:]))
                zone = ['steam', *zone[1:5]]
            zones.append(zone)
        return {'units': units, 'boss': self.boss, 'zones': zones, 'mortar_origins': mortar_origins,
                'airstrikes': [strike[:4] for strike in self.airstrikes],
                'shots': self.shots, 'rays': self.rays, 'clock': self.clock,
                'canisters': self.canisters,
                'rail_cart': (self.rail_cart.x, self.rail_cart.speed) if self.rail_cart else None,
                'frozen_crabs': [[x, *status] for x, status in self.frozen_crabs.items()],
                'feedback': [event for event in self.events if left < event[3] < right]}
