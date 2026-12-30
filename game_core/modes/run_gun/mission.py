"""Single authority for each stage's interactions and the harbor defense timer."""
from ... import config
from .stage import CARGO_FLOOR, CARGO_X, CREW_RECRUITS, WEAPON_PICKUPS
from .stage_mechanics import LOOT_ORDER
from .supplies import CREW_SUPPLIES
from .operations import Operations
from .skills import MAX_UPGRADE_LEVEL
from .sorties import Sortie


WINCH_TICKS = 12 * 60
WAVE_TIMES = (48, 6 * 60)
VALVE_STAGES = (1, 3, 7, 10)
CORE_STAGES = (2, 5, 8)
SIGNAL_STAGES = (6, 9, 11)
VALVE_TICKS, CORE_DAMAGE, SIGNAL_TICKS = 24, 10, 72
SUPPLY_REACH, VALVE_REACH, SIGNAL_REACH, WINCH_REACH = 52, 45, 54, 56
REVIVE_REACH = 75


class Evacuation:
    def __init__(self, stage, exit_x, terrain, owned_characters):
        self.stage = stage
        self.exit_x = exit_x
        self.objectives = [0, 0]
        self.cargo = False
        self.winch_at = None
        self.elapsed = 0
        self.operations = Operations(stage)
        self.sortie = Sortie(stage)
        self.crew_released = [None] * len(CREW_SUPPLIES[stage].sites)
        self.crew_recruits = tuple(CREW_RECRUITS[stage])
        self.crew_upgrade_labels = [None] * len(self.crew_recruits)
        self.weapon_pickups = tuple((key, x, terrain.floor_y(x)) for key, x in WEAPON_PICKUPS[stage])
        self.weapon_collected = [None] * len(self.weapon_pickups)
        self.weapon_upgrade_labels = [None] * len(self.weapon_pickups)

    @property
    def winch_x(self):
        return self.exit_x - 197

    def reset_defense(self, encounter):
        self.cargo = False
        self.winch_at = None
        self.elapsed = 0
        encounter.units[:] = [unit for unit in encounter.units if not unit.get('reinforcement') or 'operation' in unit]

    def ready(self, encounter):
        if self.sortie.finished_at is None or self.operations.current or encounter.boss['hp'] > 0:
            return False
        if self.stage == 0:
            return self.elapsed >= WINCH_TICKS
        if self.stage in VALVE_STAGES:
            return min(self.objectives) >= VALVE_TICKS
        if self.stage in CORE_STAGES:
            return min(self.objectives) >= CORE_DAMAGE
        if self.stage in SIGNAL_STAGES:
            return self.objectives[0] >= SIGNAL_TICKS
        return True

    def advance(self, encounter, living):
        self.operations.advance(encounter, living)
        grounded = [actor for actor in living if actor.grounded]
        operators = [actor for actor in grounded if actor.pressed('use')]
        inventory = living[0].player
        supply = CREW_SUPPLIES[self.stage]
        for i, (x, floor) in enumerate(supply.sites):
            if self.crew_released[i] is not None:
                continue
            operator = next((actor for actor in operators if self.operated((actor,), x, floor, SUPPLY_REACH)), None)
            if operator is None:
                continue
            self.crew_released[i] = encounter.clock
            recruit = self.crew_recruits[i]
            if recruit is not None:
                if recruit not in inventory.owned_characters:
                    inventory.owned_characters.append(recruit)
                    operator.command('hero', recruit)
                else:
                    cdef = config.CHARACTER_DEFS[recruit]
                    cur_lv = inventory.character_upgrades.get(recruit, 0)
                    if cur_lv < MAX_UPGRADE_LEVEL:
                        lv = cur_lv + 1
                        inventory.character_upgrades[recruit] = lv
                        bonus = {
                            'ice': '冰冻+0.33s',
                            'fire': '火盾+0.33s',
                            'water': f'技能{lv * 10}%全队回血',
                            'radiation': f'技能{lv * 15}%轰炸机',
                        }.get(recruit, f'Lv+{lv}')
                        self.crew_upgrade_labels[i] = f'{cdef.name}+{lv} · {bonus}'
                        encounter.effect('evac_wave', (x, floor - 28), cdef.color, heavy=True)
                        encounter.effect('evac_objective', (x, floor - 36), (255, 226, 118))
                    else:
                        self.crew_upgrade_labels[i] = f'{cdef.name}+{MAX_UPGRADE_LEVEL} · 已满级'
                        encounter.effect('evac_objective', (x, floor - 28), cdef.color)
            for ally in living:
                ally.support_ammo += supply.charges
            # Metal Slug-style hostage drop: spawn a heavy weapon crate right beside the rescued crew.
            drop_kind = LOOT_ORDER[(self.stage + i) % 4]
            encounter.pickups.append([float(x + 26), float(floor - 14), drop_kind, encounter.clock])
            encounter.effect('evac_cargo', (x, floor - 32), supply.color)
            encounter.call_airstrike(operator)
        for i, (weapon, x, floor) in enumerate(self.weapon_pickups):
            if self.weapon_collected[i] is not None:
                continue
            picker = next((actor for actor in grounded if self.operated((actor,), x, floor, 28)), None)
            if picker is not None:
                self.weapon_collected[i] = encounter.clock
                wdef = config.WEAPON_DEFS[weapon]
                if weapon not in picker.player.owned_weapons:
                    picker.player.owned_weapons.append(weapon)
                    picker.command('weapon', weapon)
                    self.weapon_upgrade_labels[i] = f'已拾取{wdef.name}'
                    encounter.effect('evac_objective', (x, floor - 21), wdef.color)
                else:
                    cur_lv = picker.player.weapon_upgrades.get(weapon, 0)
                    if cur_lv < MAX_UPGRADE_LEVEL:
                        level = cur_lv + 1
                        picker.player.weapon_upgrades[weapon] = level
                        bonus = {'rifle': '射速+10%', 'shotgun': '攻击+10%',
                                 'sniper': '导弹小炸弹+1'}.get(weapon, f'Lv+{level}')
                        self.weapon_upgrade_labels[i] = f'{wdef.name}+{level} · {bonus}'
                        encounter.effect('evac_wave', (x, floor - 21), wdef.color, heavy=True)
                        encounter.effect('evac_objective', (x, floor - 28), (255, 226, 118))
                    else:
                        self.weapon_upgrade_labels[i] = f'{wdef.name}+{MAX_UPGRADE_LEVEL} · 已满级'
                        encounter.effect('evac_objective', (x, floor - 21), wdef.color)
        if self.stage in SIGNAL_STAGES and encounter.boss['hp'] <= 0 and self.objectives[0] < SIGNAL_TICKS:
            if self.operated(operators, self.exit_x - 130, 400, SIGNAL_REACH):
                self.objectives[0] += 1
                if self.objectives[0] == SIGNAL_TICKS:
                    encounter.effect('evac_objective', (self.exit_x - 130, 285), (255, 231, 139))
        if self.stage in VALVE_STAGES:
            if encounter.boss['hp'] <= 0:
                for i, value in enumerate(self.objectives):
                    x = self.exit_x - 155 + i * 120
                    if value < VALVE_TICKS and self.operated(operators, x, 400, VALVE_REACH):
                        self.objectives[i] += 1
                        if self.objectives[i] == VALVE_TICKS:
                            encounter.effect('evac_objective', (x, 340), (130, 231, 199))
            return
        if self.stage != 0:
            return

        if not self.cargo and self.operated(operators, CARGO_X, CARGO_FLOOR, SUPPLY_REACH):
            self.cargo = True
            encounter.effect('evac_cargo', (CARGO_X, CARGO_FLOOR - 26), (255, 209, 109))
            encounter.spawn('sentry', CARGO_X - 176, floor=CARGO_FLOOR)
            encounter.spawn('sentry', CARGO_X + 192, floor=CARGO_FLOOR)

        if self.winch_at is None:
            if encounter.boss['hp'] > 0 or not self.operated(operators, self.winch_x, 400, WINCH_REACH):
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
