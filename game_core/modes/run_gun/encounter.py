"""Hostile actors, projectiles and telegraphed hazards, shared by solo and rooms."""
from collections import deque
import math
import random

import pygame

from ... import config
from ...combat_stats import attack_credit
from .boss_patterns import (BOSSES, INTERRUPTIBLE_MOVES, apply_boss_forces, boss_arena_bounds,
                            boss_contact_enabled, boss_spawn_pos, fire_boss, move_boss, prepare_boss,
                            summon_boss_escorts)
from .feedback import FEEDBACK_TICKS
from .hostile_fire import BREAKABLE, SHOT_TINT, Round, advance_special, mine, ray_hits, spread
from .rail_cart import RailCart
from .mech import DestructibleTerrain, spawn_stage_mechs
from .skills import MAX_UPGRADE_LEVEL, near_point
from .specialists import (DASH_SPECIALISTS, FLYING_SPECIALISTS, GROUND_SPECIALISTS, SIGNATURE_SPECIALISTS,
                          SPECIALISTS, dig, fire_specialist, move_specialist, prepare_specialist, stage_skin_for)
from .stage import CANISTERS, ENEMIES, HAZARDS, PATROLS
from .stage_mechanics import (AIR_BUFFS, AIR_BUFF_ORDER, HEAVY_WEAPONS, LOOT_ORDER,
                              difficulty_spec, stage_mechanic)
from .terrain import moving_decks
from .terrain_features import TerrainRuntime


HEALTH = {'turret': 4, 'jelly': 2, 'sentry': 3, 'bulwark': 3, 'mortar': 3,
          **{kind: spec.hp for kind, spec in SPECIALISTS.items()}}
V1_UNIT_KINDS = {'bulwark': 'sentry', 'mortar': 'turret', 'burrower': 'sentry',
                 'skimmer': 'jelly', 'sapper': 'sentry', 'prism': 'turret',
                 'rusher': 'sentry', 'stinger': 'jelly', 'spitter': 'sentry',
                 'hanger': 'jelly', 'roller': 'sentry', 'splitter': 'jelly',
                 'sniper': 'turret', 'heavy': 'sentry',
                 **{kind: ('jelly' if kind in FLYING_SPECIALISTS else 'sentry')
                    for kind in SPECIALISTS if kind not in (
                        'burrower', 'skimmer', 'sapper', 'prism', 'rusher', 'stinger',
                        'spitter', 'hanger', 'roller', 'splitter', 'sniper', 'heavy')}}
MORTAR_FLIGHT = 54
AIRSTRIKE_FLIGHT, AIRSTRIKE_AFTERGLOW = 54, 16
AIRSTRIKE_REACH, AIRSTRIKE_RADIUS, AIRSTRIKE_DAMAGE = 520, 82, 4
BOSS_INTRO_TICKS = 110
BULWARK_SHIELD_UP, BULWARK_SHIELD_DOWN = 90, 75
TURRET_LOADS = (Round.HEAVY, Round.CINDER, Round.CAPSULE, Round.MINE,
                Round.FROST, Round.MINE, Round.CAPSULE, Round.CINDER, Round.CAPSULE, Round.HEAVY,
                Round.CAPSULE, Round.HEAVY)
WARNINGS = {'shockwave': '跃过冲击波', 'drill': '避开钻击', 'geyser': '离开水柱',
            'steam': '蒸汽泄放', 'surge': '倒灌 · 去高处', 'mortar': '炮击落点', 'anchor': '锚索破甲板',
            'lava': '熔岩封地 · 上高台', 'wave': '巨浪 · 上高台'}
ZONE_SIZE = {'shockwave': (44, 70), 'drill': (52, 314), 'geyser': (62, 276),
             'steam': (116, 108), 'surge': (201, 62), 'mortar': (94, 57), 'anchor': (51, 166),
             'lava': (112, 34), 'wave': (96, 86)}


def zone_bounds(zone):
    kind, x, floor = zone[:3]
    width, height = ZONE_SIZE[kind]
    return pygame.Rect(x - width / 2, floor - height, width, height)


def approach(current, target, speed):
    return current + max(-speed, min(speed, target - current))


def shield_raised(unit, clock):
    return (unit['armor'] > 0 and not unit['fire'] and
            clock >= max(unit['open_until'], unit['frozen_until']) and
            (clock - unit.get('shield_cycle_start', 0)) % (BULWARK_SHIELD_UP + BULWARK_SHIELD_DOWN)
            < BULWARK_SHIELD_UP)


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
        self.destructible_terrain = DestructibleTerrain(self.terrain, game.stage, game.length)
        self.mechs = spawn_stage_mechs(game.stage, self.terrain, game.length)
        self.mech_missiles = []
        self.destructibles = []
        self.pickups = []
        self.sky_pods = []
        self.next_sky_pod = 540
        self.sky_pod_count = 0
        self.next_boss_med = 0
        self.pending_hitstop = 0
        self.cover = []
        for idx, (kind, x, y, w, h) in enumerate(game.props):
            if kind == 'crate':
                rect = pygame.Rect(x, y - h, w, h)
                self.cover.append(rect)
                loot = LOOT_ORDER[idx % len(LOOT_ORDER)]
                self.destructibles.append([rect, 6, 6, loot])
        self.cover.extend(self.terrain.barriers)
        self.clock = self.event_count = self.unit_count = 0
        self.events = deque(maxlen=128)
        self.stage, self.exit, self.length = game.stage, game.EXIT, game.length
        self.difficulty = getattr(game, 'difficulty', 'medium')
        self.diff_spec = difficulty_spec(self.difficulty)
        self.hp_scale = 1
        self.frozen_crabs = {}
        self.freeze_locks = {}
        self.hazards = [(kind, x, 0) for kind, x in HAZARDS[self.stage]]
        self.canisters = [[x, self.terrain.floor_y(x) if floor is None else floor, 2]
                          for x, floor in CANISTERS[self.stage]]
        for kind, x in ENEMIES[self.stage]:
            if kind != 'jelly' and kind not in FLYING_SPECIALISTS and (
                    self.terrain.pit_at(x) is not None or self.terrain.water_at(x)[1] is not None):
                continue
            unit = self.spawn(kind, x, reinforcement=False)
            if kind not in FLYING_SPECIALISTS and kind != 'jelly' and self.box(unit).collidelist(self.cover) >= 0:
                self.units.pop()
        for kind, x in PATROLS[self.stage]:
            if kind in ('rusher', 'spitter', 'roller', 'sniper', 'heavy') and (
                    self.terrain.pit_at(x) is not None or self.terrain.water_at(x)[1] is not None):
                continue
            floor = self.terrain.floor_y(x) if kind in ('rusher', 'spitter', 'roller', 'sniper', 'heavy') else None
            unit = self.spawn(kind, x, floor=floor, reinforcement=False)
            # A solid passage wall can occupy a slot in the formation.
            if self.box(unit).collidelist(self.cover) >= 0:
                self.units.pop()
        mech = stage_mechanic(self.stage)
        if mech.vehicle_span is not None:
            v_start, v_end = mech.vehicle_span
            v_top = 420 if self.stage == 1 else min(
                self.terrain.floor_y(x) for x in range(v_start, v_end + 160, 32)
            ) - 54
            self.rail_cart = RailCart(v_start, v_end, v_top, mech.vehicle_name or '冲锋战车')
            if self.stage == 1:
                for x in (3020, 3760):
                    self.spawn('sentry', x, floor=474, reinforcement=False)
        else:
            self.rail_cart = None
        boss_x, boss_y = boss_spawn_pos(self.stage, self.exit)
        boss_hp = BOSSES[self.stage][2] * self.diff_spec.boss_hp_mult * (1.0 + self.stage * self.diff_spec.stage_hp_ramp)
        self.boss = self.add('boss', boss_x, boss_y, boss_hp)
        self.boss['engaged'] = False
        self.terrain_runtime = TerrainRuntime(self.stage, self.terrain)

    def floor(self, x, y=None):
        candidates = [deck for deck in self.platforms if deck.left <= x < deck.right]
        candidates.append(self.terrain.ground_deck(x))
        return candidates[0] if y is None else min(candidates, key=lambda deck: abs(deck.top - y))

    def landing_floor(self, x, y):
        ground = self.destructible_terrain.floor_y(x)
        decks = (*self.platforms, *moving_decks(self.stage, self.clock))
        levels = [ground, *(deck.top for deck in decks if deck.left <= x < deck.right)]
        if self.rail_cart and self.rail_cart.deck.left <= x < self.rail_cart.deck.right:
            levels.append(self.rail_cart.TOP)
        return min((height for height in levels if height >= y - 2), default=ground)

    def spawn(self, kind, x, *, floor=None, reinforcement=True):
        deck = self.floor(x, floor)
        height = SPECIALISTS[kind].size[1] if kind in SPECIALISTS else 52
        elevation = (165 if kind == 'hanger' else
                     116 if kind in ('jelly', *FLYING_SPECIALISTS) else height / 2)
        # Equal-tier difficulty baseline on 'medium' (1.35x); scales via DifficultySpec on easy/hard.
        stage_hp = HEALTH[kind] * 1.35 * self.diff_spec.mob_hp_mult * (1.0 + self.stage * self.diff_spec.stage_hp_ramp)
        unit = self.add(kind, x, deck.top - elevation, stage_hp)
        unit['reinforcement'] = reinforcement
        skin = stage_skin_for(self.stage, kind)
        if skin:
            unit['skin'] = skin
        if kind in ('bulwark', 'sentry', *GROUND_SPECIALISTS) and deck.top == self.terrain.floor_y(x):
            unit['follows_ground'] = True
        patrol = 268 if kind == 'burrower' else 145
        unit['left'] = max(x - patrol, deck.left + 13)
        unit['right'] = min(x + patrol, deck.right - 13)
        if kind in DASH_SPECIALISTS and unit.get('follows_ground'):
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
            unit.update(armor=3, armor_hit=-1000, open_until=0, shield_cycle_start=self.clock)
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
        self.effect('evac_canister_blast', point, (255, 132, 42), heavy=True, element='fire')
        self.pending_hitstop = max(self.pending_hitstop, 2)
        dt = getattr(self, 'destructible_terrain', None)
        if dt is not None:
            dt.shockwaves.append([point[0], point[1] + 6, 175.0, (255, 138, 48), self.clock, 26])
            dt._spawn_debris(point[0], point[1], 14, (220, 68, 44), self.clock, speed_scale=1.35)
        for unit in self.units:
            if unit['hp'] > 0 and math.dist(point, (unit['x'], unit['y'])) <= 135:
                self.damage(unit, 6, self.box(unit).center, (255, 156, 64), 'fire', credit=credit)
        for crate in getattr(self, 'destructibles', ()):
            if crate[1] > 0 and math.dist(point, crate[0].center) <= 130:
                self.damage_destructible(crate, 4, crate[0].center)
        # Chain-detonate nearby fuel canisters for dramatic multi-barrel explosions!
        for other in self.canisters:
            if other is not canister and other[2] > 0:
                if math.dist(point, self.canister_box(other).center) <= 150:
                    self.damage_canister(other, other[2], credit=credit)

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
        self.destructible_terrain.advance_fx(self.clock)
        for mech in self.mechs:
            mech.advance_world(self, alive)
        for missile in self.mech_missiles[:]:
            owner = next((a for a in alive if a.slot == getattr(missile, 'owner_slot', None)), alive[0])
            missile.step(self, owner)
            if not missile.alive:
                self.mech_missiles.remove(missile)
        self._advance_sky_pods(alive)
        self._advance_boss_medpacks(alive)
        for unit in self.units:
            if unit['hp'] <= 0:
                continue
            if unit.get('command_shield') and self.clock >= unit['command_shield_until']:
                self.break_command_shield(unit, (unit['x'], unit['y']))
            if self.clock < unit['arrives']:
                continue
            target = min(alive, key=lambda actor: abs(actor.x - unit['x']) + abs(actor.y - unit['y']) * .35)
            distance = abs(target.x - unit['x'])
            if unit is self.boss and not unit.get('engaged') and (distance <= 690 or target.x >= self.exit - 760):
                unit['engaged'] = True
                unit['intro_at'] = self.clock
                unit['next'] = max(unit['next'], self.clock + 48)
                self.next_sky_pod = min(self.next_sky_pod, self.clock + 420)
                med_lo, med_hi = self.diff_spec.boss_med_interval
                self.next_boss_med = self.clock + random.randint(max(240, med_lo - 120), max(360, med_hi - 180))
                boss_center = self.box(unit).center
                self.effect('evac_alarm', boss_center, (255, 92, 76), heavy=True)
                self.effect('evac_boss_phase', boss_center, (255, 174, 88), heavy=True)
            if distance <= 840 or (unit is self.boss and unit.get('engaged')):
                self.advance_unit(unit, target)
                if unit.get('follows_ground') and not (unit['kind'] == 'burrower' and
                                                      (unit['fire'] or 'erupted' in unit)):
                    unit['y'] = self.destructible_terrain.floor_y(unit['x']) - self.box(unit).h / 2
        for i, (kind, x, ready) in enumerate(self.hazards):
            if self.clock >= ready and any(abs(actor.x - x) < 305 for actor in alive):
                onset = self.clock + 54
                self.zones.append([kind, x, self.terrain.floor_y(x), onset, onset + 69])
                self.hazards[i] = kind, x, self.clock + 218
        self.zones[:] = [zone for zone in self.zones if self.clock < zone[4]]
        self.rays[:] = [ray for ray in self.rays if self.clock < ray[5]]
        for zone in self.zones:
            if zone[0] in ('shockwave', 'wave') and self.clock >= zone[3]:
                zone[1] += zone[5] if len(zone) > 5 else -5.6
            elif zone[0] == 'mortar' and self.clock == zone[3]:
                self.effect('evac_mortar_impact', (zone[1], zone[2] - 10), (255, 174, 74), heavy=True)
                if len(zone) > 7 and zone[7] == 'lightning':
                    for u in self.units:
                        if u['hp'] > 0 and abs(u['x'] - zone[1]) <= 72 and abs(u['y'] - zone[2]) <= 95:
                            dmg = 1.5 if u['kind'] == 'boss' else 2.5
                            self.damage(u, dmg, (u['x'], u['y']), (255, 224, 110), 'radiation')
        mech = stage_mechanic(self.stage)
        if mech.event_kind == 'lightning' and self.clock > 180 and self.clock % 210 == 0 and alive:
            lead = max(alive, key=lambda a: a.x)
            strike_x = max(200, min(self.exit - 120, lead.x + 140 * lead.facing))
            floor_y = self.terrain.floor_y(strike_x)
            self.zones.append(['mortar', strike_x, floor_y, self.clock + 54, self.clock + 74,
                               strike_x, 0, 'lightning'])
            self.effect('evac_warning', (strike_x, floor_y - 24), (255, 224, 110))
        elif mech.event_kind == 'rockfall' and self.clock > 160 and self.clock % 175 == 0 and alive:
            lead = max(alive, key=lambda a: a.x)
            drop_x = max(200, min(self.exit - 120, lead.x + 180))
            self.shots.append([drop_x, 12.0, -0.4, 3.6, self.clock + 150, Round.CAPSULE])
        self.terrain_runtime.advance(self, alive)
        apply_boss_forces(self, alive)
        summon_boss_escorts(self, self.boss)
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
            'turret': 570, 'sentry': 480, 'jelly': 490, 'bulwark': 172, 'mortar': 590, 'boss': 960}[kind]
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
        stage_fire_mult = max(0.78, 1.0 - self.stage * self.diff_spec.stage_fire_ramp)
        total_fire_mult = self.diff_spec.fire_cycle_mult * stage_fire_mult
        if total_fire_mult != 1.0:
            recovery = warning + max(18, round((recovery - warning) * total_fire_mult))
        unit['fire'], unit['next'] = clock + warning, clock + recovery

    def move_ground(self, unit, stride):
        x = max(unit['left'], min(unit['right'], unit['x'] + stride))
        if self.terrain.pit_at(x) is not None or self.terrain.water_at(x)[1] is not None:
            return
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
            fans = (-9, 9)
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
        if not self.shots:
            return
        # The radiation beam can disarm multiple rounds while consuming this iterator.
        for shot in self.shots[:]:
            radius = BREAKABLE.get(shot[5])
            if radius and abs(shot[0] - x) < reach:
                yield 'ordnance', shot, pygame.Rect(shot[0] - radius, shot[1] - radius, radius * 2, radius * 2)

    def disarm(self, shot, point):
        kind = shot[5]
        self.shots.remove(shot)
        self.effect('evac_shield_break', point, SHOT_TINT[kind])
        boss = self.boss
        if boss['hp'] <= 0 or not boss.get('engaged'):
            return
        if kind == Round.ORB:
            # S09 Orochi Tidal Orb shattered -> 12 backlash dmg + interrupt current charge + clear nearby shots!
            self.effect('evac_blast', point, SHOT_TINT[kind], heavy=True)
            self.shots[:] = [s for s in self.shots if s[5] == Round.ORB or math.dist(point, s[:2]) > 170]
            if boss['fire'] > self.clock:
                self.rays[:] = [ray for ray in self.rays if ray[6] != boss['id']]
                boss.update(fire=0, next=self.clock + 46)
            self.damage(boss, 12, self.box(boss).center, SHOT_TINT[kind])
        elif kind == Round.SPORE and math.dist(point, (boss['x'], boss['y'])) <= 185:
            # S11 Mosasaur Spore chain-detonated near Boss -> 8 dmg!
            self.effect('evac_blast', point, SHOT_TINT[kind], heavy=True)
            self.damage(boss, 8, self.box(boss).center, SHOT_TINT[kind])
        elif (self.stage == 2 and kind in (Round.MINE, Round.BOUNCED_MINE, Round.ARMED_MINE, Round.CAPSULE)
              and self.clock < boss.get('pull_until', 0)
              and math.dist(point, (boss['x'], boss['y'])) <= 165):
            # S03 Whale suction mine counter-blast -> 6 dmg!
            self.effect('evac_blast', point, SHOT_TINT[kind], heavy=True)
            self.damage(boss, 6, self.box(boss).center, SHOT_TINT[kind])

    def interrupt_prism(self, unit):
        self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
        unit.update(fire=0, next=self.clock + 83, interrupted=self.clock)

    def effect(self, kind, point, color=None, *, heavy=False, element=None):
        self.event_count += 1
        self.events.append((self.event_count, self.clock, kind, *point, color, heavy, element))

    def break_command_shield(self, unit, point):
        if unit.get('command_shield'):
            unit['command_shield'] = False
            unit['command_shield_hp'] = 0
            self.effect('evac_shield_break', point, (139, 233, 254), heavy=True)

    def freeze(self, unit, duration, *, field=False):
        if not field and (unit['kind'] == 'boss' or unit.get('command_shield')):
            return
        if unit['kind'] == 'boss':
            if self.clock < unit.get('freeze_immune_until', 0):
                return
            unit['freeze_immune_until'] = self.clock + 180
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
            absorbed = min(unit['command_shield_hp'], amount)
            unit['command_shield_hp'] -= absorbed
            amount -= absorbed
            if unit['command_shield_hp'] <= 0:
                self.break_command_shield(unit, point)
            elif self.clock >= unit.get('block_again', 0):
                self.effect('evac_shield_block', point, (136, 222, 249))
                unit['block_again'] = self.clock + 12
            if amount <= 0:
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
        heavy = unit['kind'] == 'boss'
        if heavy:
            # 1. Phase transition armor (50% DR during roar)
            if self.clock < unit.get('phase_armor_until', 0):
                amount *= 0.50
            # 2. Boss-specific defensive/vulnerable windows
            if self.stage == 0 and not unit['fire'] and self.clock >= unit.get('vulnerable_until', 0):
                # S01 Crab front claw guard (bypassed from elevated platforms or behind)
                if (point[0] - unit['x']) * unit['facing'] > 12 and point[1] > unit['y'] - 38:
                    amount *= 0.65
                    self.effect('evac_shield_block', point, (186, 224, 248))
            elif self.stage == 1 and self.clock < unit.get('overheat_until', 0):
                # S02 Mecha Lizard overheated core vulnerability (1.5x weak-point burst)
                amount *= 1.50
            elif self.stage == 5 and self.clock < unit.get('vulnerable_until', 0):
                # S06 Niu staggered after charge interrupt (1.35x burst window)
                amount *= 1.35
            elif self.stage == 8 and credit is not None and any(s[5] == Round.ORB for s in self.shots):
                # S09 Orochi shielded by active Tidal Orb
                amount *= 0.75
            elif self.stage == 9:
                if self.clock < unit.get('shield_broken_until', 0):
                    # Reward breaking S10 Shieldfish's front bone shield (1.30x vulnerability)
                    amount *= 1.30
                elif (point[0] - unit['x']) * unit['facing'] > 12 and point[1] > unit['y'] - 34:
                    # S10 Shieldfish front bone shield (breaks after 3 shielded hits; bypassed from above/behind)
                    amount *= 0.55
                    unit['shield_hits'] = unit.get('shield_hits', 0) + 1
                    self.effect('evac_shield_block', point, (160, 218, 255))
                    if unit['shield_hits'] >= 3:
                        unit['shield_hits'] = 0
                        unit['shield_broken_until'] = self.clock + 100
                        self.effect('evac_shield_break', point, (160, 218, 255), heavy=True)
            # 3. Multi-hit burst soft-cap on Boss (caps rapid multi-projectile skill dumps above 12 dmg/20 ticks)
            if credit is not None:
                if self.clock - unit.get('burst_at', -100) > 20:
                    unit['burst_at'] = self.clock
                    unit['burst_dmg'] = 0.0
                    unit['burst_hits'] = 0
                if unit['burst_hits'] >= 1 and unit['burst_dmg'] + amount > 12.0:
                    room = max(0.0, 12.0 - unit['burst_dmg'])
                    amount = room + (amount - room) * 0.45
                unit['burst_dmg'] += amount
                unit['burst_hits'] += 1
            # 4. S06 Niu interruptible heavy axe charge (>= 6.5 dmg while winding up cancels attack + stagger)
            if (self.stage == 5 and unit['fire'] > self.clock
                    and unit.get('move') in INTERRUPTIBLE_MOVES):
                unit['charge_dmg'] = unit.get('charge_dmg', 0.0) + amount
                if unit['charge_dmg'] >= 6.5:
                    unit['charge_dmg'] = 0.0
                    self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
                    unit.update(fire=0, next=self.clock + 60, vulnerable_until=self.clock + 90)
                    self.effect('evac_shield_break', self.box(unit).center, (255, 198, 96), heavy=True)
        before = unit['hp']
        unit['hp'] = max(0, before - amount)
        if heavy and unit['phase'] == 1 and unit['hp'] <= unit['max_hp'] * 0.55:
            # 1-frame phase gate so a single massive burst cannot skip Phase 2.
            unit['hp'] = max(1, math.floor(unit['max_hp'] * 0.55)) if unit['hp'] > 0 else 0
        self.combat_stats.record(credit, before - unit['hp'], defeated=unit['hp'] == 0)
        unit['hit'] = self.clock
        center = self.box(unit).center
        dx, dy = center[0] - point[0], center[1] - point[1]
        distance = math.hypot(dx, dy)
        unit['hit_push'] = (round(dx / distance, 2), round(dy / distance, 2)) if distance else (-unit['facing'], 0)
        # Tactile knockback & brief hit-stagger for regular enemies (not stationary turrets or bosses).
        # Stage-signature elites have poise: lighter knockback and never get stunlock-delayed out of attacking.
        if not heavy and unit['kind'] not in ('turret', 'mortar', 'burrower') and unit['hp'] > 0:
            signature = unit['kind'] in SIGNATURE_SPECIALISTS
            push_scale = 0.35 if signature else 1.0
            push_x = unit['hit_push'][0] * min(6.5, 2.2 + amount * 1.4) * push_scale
            new_x = max(unit.get('left', unit['x'] - 60), min(unit.get('right', unit['x'] + 60), unit['x'] + push_x))
            test_box = self.box({**unit, 'x': new_x})
            if test_box.collidelist(self.cover) < 0:
                unit['x'] = new_x
            if not signature and not unit.get('fire'):
                unit['next'] = max(unit['next'], self.clock + 8)
        self.effect('boss_hit' if heavy else 'hit', point, color, heavy=heavy, element=element)
        if unit['hp'] == 0:
            if unit['kind'] in ('prism', 'sniper', 'boss'):
                self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
            if unit['kind'] == 'splitter':
                spread(self.shots, self.box(unit).center, 0.0, (45, 135, 225, 315), 3.2,
                       self.clock + 110, Round.SHARD)
            if unit.get('boss_escort'):
                loot = 'MED' if unit['id'] % 2 == 0 else 'GOLD'
                self.pickups.append([float(unit['x']), float(unit['y']), loot, self.clock])
            frozen = unit['frozen_until'] > self.clock
            self.effect('kill', self.box(unit).center, heavy=heavy, element='ice' if frozen else element)
            if heavy:
                self.pending_hitstop = max(self.pending_hitstop, 2)
        elif heavy and unit['phase'] == 1 and unit['hp'] <= unit['max_hp'] * 0.55:
            self.rays[:] = [ray for ray in self.rays if ray[6] != unit['id']]
            self.shots[:] = [s for s in self.shots if math.dist(center, s[:2]) > 220]
            unit.pop('dash_at', None)
            unit.pop('dash_sweeps', None)
            unit.pop('dash_move', None)
            unit.update(phase=2, fire=0, attack=0, next=self.clock + 46,
                        phase_armor_until=self.clock + 36)
            self.pending_hitstop = max(self.pending_hitstop, 1)
            self.effect('evac_boss_phase', self.box(unit).center, (250, 131, 85), heavy=True)

    def damage_destructible(self, crate, amount, point):
        if crate[1] <= 0:
            return False
        crate[1] = max(0, crate[1] - amount)
        self.effect('cover', point, (226, 178, 118))
        if crate[1] <= 0:
            rect, _, _, loot = crate
            if rect in self.cover:
                self.cover.remove(rect)
            self.effect('evac_cover_break', rect.center, (245, 198, 122), heavy=True)
            self.pickups.append([float(rect.centerx), float(rect.bottom - 14), loot, self.clock])
            return True
        return False

    def _advance_boss_medpacks(self, alive):
        """Randomly parachute a health pack into the boss arena during boss fights (capped at 1 active)."""
        boss = self.boss
        if boss['hp'] <= 0 or not boss.get('engaged') or not alive:
            return
        if self.next_boss_med <= 0:
            med_lo, med_hi = self.diff_spec.boss_med_interval
            self.next_boss_med = self.clock + random.randint(max(240, med_lo - 120), max(360, med_hi - 180))
            return
        if self.clock < self.next_boss_med:
            return
        arena_left, arena_right = boss_arena_bounds(self.stage, self.length, self.exit, 960)
        has_med = any(p[2] == 'MED' and arena_left - 20 <= p[0] <= arena_right + 20 for p in self.pickups)
        if not has_med:
            safe_left = arena_left + 72.0
            safe_right = max(safe_left + 40.0, arena_right - 96.0)
            drop_x = random.uniform(safe_left, safe_right)
            self.pickups.append([float(drop_x), 76.0, 'MED', self.clock])
            self.effect('evac_objective', (drop_x, 94.0), (124, 236, 195))
        med_lo, med_hi = self.diff_spec.boss_med_interval
        self.next_boss_med = self.clock + random.randint(med_lo, med_hi)

    def _advance_sky_pods(self, alive):
        """Contra-style periodic aerial supply capsules sweeping across the sky (including during boss fights)."""
        lead_x = max(actor.x for actor in alive)
        boss_fighting = self.boss['hp'] > 0 and bool(self.boss.get('engaged'))
        if (self.clock >= self.next_sky_pod and len(self.sky_pods) < 1
                and (boss_fighting or lead_x < self.exit - 180)):
            code = AIR_BUFF_ORDER[(self.stage + self.sky_pod_count) % len(AIR_BUFF_ORDER)]
            from_right = (self.sky_pod_count % 2) == 0
            if boss_fighting:
                arena_left, arena_right = boss_arena_bounds(self.stage, self.length, self.exit, 960)
                start_x = arena_right + 40.0 if from_right else max(40.0, arena_left - 40.0)
            else:
                start_x = min(self.exit - 60.0, lead_x + 560.0) if from_right else max(40.0, lead_x - 420.0)
            vx = -3.1 if from_right else 3.1
            base_y = 92.0 + (self.sky_pod_count % 3) * 20.0
            self.sky_pods.append([start_x, base_y, vx, base_y, 0.0, code, self.clock])
            self.sky_pod_count += 1
            self.next_sky_pod = self.clock + (960 if boss_fighting else 1320)
        right_limit = max(self.exit, self.length) + 220
        for pod in self.sky_pods[:]:
            pod[0] += pod[2]
            pod[4] += 0.095
            pod[1] = pod[3] + math.sin(pod[4]) * 20.0
            if pod[0] < -120 or pod[0] > right_limit or self.clock - pod[6] > 420:
                self.sky_pods.remove(pod)

    def damage_sky_pod(self, pod, point):
        if pod not in self.sky_pods:
            return False
        self.sky_pods.remove(pod)
        code = pod[5]
        spec = AIR_BUFFS[code]
        self.effect('evac_blast', point, spec.color, heavy=True)
        self.effect('evac_objective', point, spec.accent)
        self.pickups.append([float(pod[0]), float(pod[1]), f'AIR:{code}', self.clock])
        return True

    def collect_pickups(self, actors):
        now = self.clock * 1000 // 60
        for item in self.pickups[:]:
            px, py, kind, _ = item
            is_air = isinstance(kind, str) and kind.startswith('AIR:')
            is_weapon = isinstance(kind, str) and kind.startswith('WEAPON:')
            if kind == 'MED' or is_air or is_weapon:
                floor_y = self.landing_floor(px, py) - (14.0 if (kind == 'MED' or is_weapon) else 16.0)
                if py < floor_y:
                    py = min(floor_y, py + (3.2 if (kind == 'MED' or is_weapon) else 3.6))
                    item[1] = py
            for actor in actors:
                if actor.state != 'playing':
                    continue
                if abs(actor.x - px) <= 36 and abs((actor.y - 26) - py) <= 40:
                    self.pickups.remove(item)
                    if kind == 'MED':
                        max_hp = getattr(actor, 'MAX_HP', 5)
                        if actor.hp < max_hp:
                            actor.hp = min(max_hp, actor.hp + 1)
                        else:
                            actor.score += 300
                        self.effect('evac_objective', (px, py), (124, 236, 195))
                    elif kind == 'GOLD':
                        actor.score += 400
                        self.effect('evac_cargo', (px, py), (255, 224, 108))
                    elif isinstance(kind, str) and kind.startswith('WEAPON:'):
                        wkey = kind[7:]
                        wdef = config.WEAPON_DEFS.get(wkey)
                        if wdef is not None:
                            if wkey not in actor.player.owned_weapons:
                                actor.player.owned_weapons.append(wkey)
                                actor.command('weapon', wkey)
                                self.effect('evac_objective', (px, py), wdef.color)
                            else:
                                cur_lv = actor.player.weapon_upgrades.get(wkey, 0)
                                if cur_lv < MAX_UPGRADE_LEVEL:
                                    actor.player.weapon_upgrades[wkey] = cur_lv + 1
                                    self.effect('evac_wave', (px, py), wdef.color, heavy=True)
                                    self.effect('evac_objective', (px, py - 14), (255, 226, 118))
                                else:
                                    self.effect('evac_objective', (px, py), wdef.color)
                    elif isinstance(kind, str) and kind.startswith('AIR:'):
                        code = kind[4:]
                        spec = AIR_BUFFS.get(code)
                        if spec is not None:
                            actor.air_buff = code
                            actor.air_buff_until = now + spec.duration_ms
                            actor.air_shield = 2 if code == 'AEGIS' else 0
                            actor.air_shot_count = 0
                            actor.score += 250
                            self.effect('evac_wave', (px, py), spec.color, heavy=True)
                            self.effect('evac_objective', (px, py - 18), spec.accent)
                    elif kind in HEAVY_WEAPONS:
                        spec = HEAVY_WEAPONS[kind]
                        actor.heavy_weapon = kind
                        actor.heavy_ammo = spec.ammo
                        actor.score += 100
                        self.effect('evac_objective', (px, py), spec.color)
                    break

    def strikes(self, body):
        # Slightly forgiving core hurtbox against projectiles (mainstream run-and-gun standard).
        core = body.inflate(-4, -4) if body.w > 12 and body.h > 12 else body
        for shot in self.shots:
            if core.collidepoint(shot[:2]):
                self.shots.remove(shot)
                return True
        if any(self.clock >= ray[4] and ray_hits(ray, body) for ray in self.rays):
            return True
        if any(self.clock >= zone[3] and zone_bounds(zone).colliderect(body) for zone in self.zones):
            return True
        return any(unit['hp'] > 0 and self.clock >= max(unit['frozen_until'], unit['arrives']) and
                   not (unit['kind'] == 'burrower' and unit['fire']) and
                   (unit['kind'] != 'boss' or boss_contact_enabled(self.stage, unit)) and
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
                'destructibles_hp': [c[1] for c in self.destructibles],
                'pickups': [list(p) for p in self.pickups if left < p[0] < right],
                'sky_pods': [list(p) for p in self.sky_pods if left < p[0] < right],
                'rail_cart': (self.rail_cart.x, self.rail_cart.speed, self.rail_cart.armor) if self.rail_cart else None,
                'mechs': [m.snapshot() for m in self.mechs],
                'mech_missiles': [m.snapshot() for m in self.mech_missiles],
                'destructible_terrain': self.destructible_terrain.snapshot(),
                'frozen_crabs': [[x, *status] for x, status in self.frozen_crabs.items()],
                'mushroom_bounce_tick': list(self.terrain_runtime.mushroom_bounce_tick),
                'feedback': [event for event in self.events if left < event[3] < right]}
