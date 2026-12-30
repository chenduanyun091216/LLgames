"""Interactive natural terrain features and dynamic environmental hazards for Run-Gun.

Provides:
- WaterPool: swimmable water basins with buoyancy, Water-hero bonus, and Ice-hero freeze bridge.
- Pit: true chasms/gaps in the floor with safe ledge recovery (never instant squad-wipe).
- Quicksand: desert/swamp sinking zones escaped by jumping.
- CrumbleSpan: fragile sandstone/timber platforms that shake, collapse, and reform.
- BounceMushroom / ToxicMushroom: auto-launch elastic caps and shootable toxic spore pods.
- ThornBarrier: destructible jungle bramble walls (2.5x damage from fire/explosives).
- Dynamic hazards (driven by TerrainRuntime in Encounter.advance):
  - RollingBoulder: slope-following rotatable boulder that crushes enemies and can be shot down.
  - SeismicFissure: telegraphed ground rupture with magma/dust eruption.
  - LavaBomb: parabolic volcanic eruption projectile leaving a brief burning lava patch.
"""
from dataclasses import dataclass
import math
import pygame


@dataclass(frozen=True)
class WaterPool:
    x0: int
    x1: int
    surface_y: int
    bottom_y: int


@dataclass(frozen=True)
class Pit:
    x0: int
    x1: int
    kind: str = 'chasm'  # 'chasm' or 'lava'


@dataclass(frozen=True)
class Quicksand:
    x0: int
    x1: int
    surface_y: int
    max_sink: int = 44


@dataclass(frozen=True)
class CrumbleSpec:
    x: int
    y: int
    width: int


@dataclass(frozen=True)
class MushroomSpec:
    x: int
    y: int
    width: int
    height: int
    kind: str = 'bounce'  # 'bounce' or 'toxic'
    power: float = -760.0
    art: str = ''
    launch_speed: float = 0.0


@dataclass(frozen=True)
class ThornSpec:
    x: int
    y: int
    width: int
    height: int
    hp: float = 8.0


@dataclass(frozen=True)
class MechTrapSpec:
    """Contra-style rhythmic mechanical shield gate or overhead pincer claw with shootable override switch."""
    kind: str  # 'shield_gate' or 'claw_crane'
    x: int
    floor_y: int
    period: int = 180
    phase: int = 0
    switch_x: int = 0
    switch_y: int = 0


@dataclass(frozen=True)
class FantasyPropSpec:
    """Grounded fantasy flora/mushroom scenery prop for Stage 11 (荧光菌林)."""
    x: int
    y: int
    art: str
    height: int
    flip: bool = False


def build_stage_features(stage, terrain, length):
    """Deterministically generate biome-appropriate interactive terrain features along a stage.

    Avoids spawn area (< 1300), boss arena (> length - 2100), barriers, ladders, crates,
    rescue berths, and weapon pickups so nothing ever floats over a pit or water basin.
    """
    from .stage import RESCUE_BERTHS, WEAPON_PICKUPS
    from .stage_mechanics import STAGE_MECHANICS
    water_pools = []
    pits = []
    quicksands = []
    crumbles = []
    mushrooms = []
    thorns = []
    mech_traps = []
    fantasy_props = []

    safe_min = 1350
    safe_max = length - 2100
    vehicle_span = STAGE_MECHANICS[stage].vehicle_span if stage < len(STAGE_MECHANICS) else None
    protected_x = [bx for bx, _ in RESCUE_BERTHS[stage]] + [wx for _, wx in WEAPON_PICKUPS[stage]]
    for kind, px, _, pw, _ in terrain.props:
        if kind in ('ladder', 'crate', 'lift', 'crane', 'tunnel'):
            protected_x.append(px + pw // 2)

    def _clear_of_barriers(x0, x1, pad=160):
        if vehicle_span is not None and x1 >= vehicle_span[0] - 60 and x0 <= vehicle_span[1] + 220:
            return False
        for w in terrain.barriers:
            if x1 + pad >= w.left and x0 - pad <= w.right:
                return False
        for px in protected_x:
            if x0 - 48 <= px <= x1 + 48:
                return False
        return True

    # 1. Water pools (swimmable basins) in stages 2 (Tunnel), 3 (Drydock), 8 (Temple), 10 (Fungal+Jungle)
    # Placed strictly in level/valley sections with surface_y BELOW both banks so water never floats.
    if stage in (2, 3, 8, 10):
        count = 5 if stage in (2, 3, 10) else 4
        step = (safe_max - safe_min) // count
        for i in range(count):
            base_cx = safe_min + 520 + step * i + (i % 2) * 160
            pw = 252 if stage == 10 else 224
            chosen = None
            for offset in (0, 120, -120, 260, -260, 420, -420, 600, -600):
                cx = base_cx + offset
                x0, x1 = cx - pw // 2, cx + pw // 2
                if x0 < safe_min or x1 > safe_max:
                    continue
                if not _clear_of_barriers(x0, x1, pad=140):
                    continue
                if any(x1 + 180 >= wp.x0 and x0 - 180 <= wp.x1 for wp in water_pools):
                    continue
                left_y = terrain.floor_y(x0 - 6)
                right_y = terrain.floor_y(x1 + 6)
                lower_bank = max(left_y, right_y)
                if abs(left_y - right_y) <= 28 and lower_bank <= 476:
                    surface_y = lower_bank + 10
                    bottom_y = min(534, surface_y + 72)
                    if bottom_y - surface_y >= 48:
                        chosen = WaterPool(x0, x1, surface_y, bottom_y)
                        break
            if chosen is not None:
                water_pools.append(chosen)

    # 2. Pits / Chasms in stages 4 (Ice), 7 (Volcano lava), 9 (Abyss), 10 (Jungle/Fungal), 11 (Sky)
    if stage in (4, 7, 9, 10, 11):
        count = 5 if stage in (7, 11) else 4
        step = (safe_max - safe_min) // count
        pit_kind = 'lava' if stage == 7 else 'chasm'
        for i in range(count):
            base_cx = safe_min + 1280 + step * i + (i % 2) * 90
            pw = 136 if stage != 11 else 150
            for offset in (0, 110, -110, 230, -230, 360, -360, 500, -500, 660, -660):
                cx = base_cx + offset
                x0, x1 = cx - pw // 2, cx + pw // 2
                if x0 < safe_min or x1 > safe_max or not _clear_of_barriers(x0, x1, pad=180):
                    continue
                if any(x1 + 120 >= wp.x0 and x0 - 120 <= wp.x1 for wp in water_pools):
                    continue
                if any(x1 + 180 >= p.x0 and x0 - 180 <= p.x1 for p in pits):
                    continue
                left_y = terrain.floor_y(x0 - 10)
                right_y = terrain.floor_y(x1 + 10)
                # Keep chasm openings clearly above the bottom key-hint bar and avoid extreme cliff height jumps.
                if max(left_y, right_y) > 478 or abs(left_y - right_y) > 36:
                    continue
                pits.append(Pit(x0, x1, pit_kind))
                # Place a flush crumbling bridge over every alternate pit for classic platforming flow
                if i % 2 == 0 and stage in (4, 7, 10, 11):
                    by = min(terrain.floor_y(x0 - 16), terrain.floor_y(x1 + 16))
                    crumbles.append(CrumbleSpec(x0 - 10, by, pw + 20))
                break

    # 3. Quicksand / Swamp Mud (Stage 8 Temple desert ruins, Stage 10 Jungle mud bog, Stage 11 Sky sandstone)
    if stage in (8, 10, 11):
        count = 4 if stage == 8 else 3
        step = (safe_max - safe_min) // count
        for i in range(count):
            base_cx = safe_min + 2050 + step * i
            qw = 212 if stage == 8 else 190
            for offset in (0, 120, -120, 260, -260):
                cx = base_cx + offset
                x0, x1 = cx - qw // 2, cx + qw // 2
                if x0 < safe_min or x1 > safe_max or not _clear_of_barriers(x0, x1, pad=140):
                    continue
                if any(x1 + 90 >= p.x0 and x0 - 90 <= p.x1 for p in pits):
                    continue
                if any(x1 + 90 >= wp.x0 and x0 - 90 <= wp.x1 for wp in water_pools):
                    continue
                if any(x1 + 160 >= q.x0 and x0 - 160 <= q.x1 for q in quicksands):
                    continue
                left_y = terrain.floor_y(x0 - 6)
                right_y = terrain.floor_y(x1 + 6)
                lower_bank = max(left_y, right_y)
                if abs(left_y - right_y) <= 22 and lower_bank <= 488:
                    quicksands.append(Quicksand(x0, x1, lower_bank + 4, 42))
                    break

    # 4. Extra elevated crumbling sandstone/timber bridges
    if stage in (4, 7, 8, 10, 11):
        count = 5
        step = (safe_max - safe_min) // count
        for i in range(count):
            cx = safe_min + 1700 + step * i
            if cx + 80 > safe_max or not _clear_of_barriers(cx - 80, cx + 80, pad=110):
                continue
            by = max(315, terrain.floor_y(cx) - 86)
            crumbles.append(CrumbleSpec(cx - 75, by, 150))

    # 5. Bounce mushrooms & Toxic spore mushrooms (Stage 10 Fungal+Jungle)
    if stage == 10:
        count = 7
        step = (safe_max - safe_min) // count
        for i in range(count):
            cx = safe_min + 880 + step * i + (80 if i % 2 else -110)
            if cx > safe_max or not _clear_of_barriers(cx - 40, cx + 40, pad=80):
                continue
            if any(p.x0 - 40 <= cx <= p.x1 + 40 for p in pits):
                continue
            if any(wp.x0 - 30 <= cx <= wp.x1 + 30 for wp in water_pools):
                continue
            if any(qs.x0 - 30 <= cx <= qs.x1 + 30 for qs in quicksands):
                continue
            fy = terrain.floor_y(cx)
            if i % 3 == 2:
                mushrooms.append(MushroomSpec(cx, fy, 74, 46, 'toxic', 0.0))
            else:
                mushrooms.append(MushroomSpec(cx, fy, 84, 52, 'bounce', -900.0, '', 440.0))

    # 6. Destructible jungle thorn barriers (Stage 10 Fungal+Jungle)
    if stage == 10:
        count = 4
        step = (safe_max - safe_min) // count
        for i in range(count):
            cx = safe_min + 1580 + step * i
            if cx > safe_max or not _clear_of_barriers(cx - 40, cx + 40, pad=120):
                continue
            if any(p.x0 - 40 <= cx <= p.x1 + 40 for p in pits):
                continue
            if any(wp.x0 - 40 <= cx <= wp.x1 + 40 for wp in water_pools):
                continue
            fy = terrain.floor_y(cx)
            thorns.append(ThornSpec(cx - 24, fy, 48, 86, 8.0))

    # 7. Contra-style rhythmic mechanical shield gates & overhead claws (Stage 9 = S10 深渊升降站)
    if stage == 9:
        count = 10
        step = (safe_max - safe_min) // count
        for i in range(count):
            base_cx = safe_min + 650 + step * i
            for offset in (0, 90, -90, 180, -180):
                cx = base_cx + offset
                if cx < safe_min or cx > safe_max or not _clear_of_barriers(cx - 70, cx + 70, pad=110):
                    continue
                if any(p.x0 - 50 <= cx <= p.x1 + 50 for p in pits):
                    continue
                if any(abs(cx - mt.x) < 320 for mt in mech_traps):
                    continue
                fy = terrain.floor_y(cx)
                kind = 'shield_gate' if i % 2 == 0 else 'claw_crane'
                period = 176 if kind == 'shield_gate' else 164
                phase = (i * 44) % period
                sw_x = cx - 78
                sw_y = fy - (78 if kind == 'shield_gate' else 118)
                mech_traps.append(MechTrapSpec(kind, cx, fy, period, phase, sw_x, sw_y))
                break

    # 8. Fantasy glowing trees & mushroom clusters (Stage 10 = S11 荧光菌林)
    if stage == 10:
        def suitable_flora(cx):
            if cx < safe_min or cx > safe_max or not _clear_of_barriers(cx - 25, cx + 25, pad=100):
                return False
            if any(p.x0 - 45 <= cx <= p.x1 + 45 for p in pits):
                return False
            if any(wp.x0 - 35 <= cx <= wp.x1 + 35 for wp in water_pools):
                return False
            if any(qs.x0 - 35 <= cx <= qs.x1 + 35 for qs in quicksands):
                return False
            if any(abs(cx - m.x) < 72 for m in mushrooms):
                return False
            return True

        count = 24
        step = (safe_max - safe_min) // count
        for i in range(count):
            cx = safe_min + 260 + step * i + (55 if i % 2 else -45)
            if i % 3 == 1:
                if suitable_flora(cx):
                    mushrooms.append(MushroomSpec(cx, terrain.floor_y(cx), 94, 78, 'bounce', -900.0,
                                                  'fantasy_shroom_cluster', 440.0))
                continue
            for offset in (0, -110, 110, -220, 220, -330, 330):
                positions = (cx + offset - 125, cx + offset, cx + offset + 125)
                if not all(suitable_flora(x) for x in positions):
                    continue
                if any(abs(x - prop.x) < 100 for x in positions for prop in fantasy_props):
                    continue
                for j, (x, height) in enumerate(zip(positions, (245, 300, 265))):
                    art = 'fantasy_lantern_tree' if (i + j) % 2 else 'fantasy_glow_tree'
                    fantasy_props.append(FantasyPropSpec(x, terrain.floor_y(x), art, height, bool((i + j // 2) % 2)))
                break

    return (tuple(water_pools), tuple(pits), tuple(quicksands),
            tuple(crumbles), tuple(mushrooms), tuple(thorns),
            tuple(mech_traps), tuple(fantasy_props))


class TerrainRuntime:
    """Mutable per-encounter state for interactive terrain & dynamic natural hazards."""

    def __init__(self, stage, terrain):
        self.stage = stage
        self.terrain = terrain
        # Water pool freeze timers (Ice hero synergy: frozen surface becomes walkable!)
        self.pool_frozen_until = [0] * len(terrain.water_pools)
        # Crumble platform state: [triggered_at, broken_until]
        self.crumble_state = [[0, 0] for _ in terrain.crumbles]
        # Bounce mushroom squash feedback ticks & toxic mushroom [cloud_until, regrow_at]
        self.mushroom_bounce_tick = [-999] * len(terrain.mushrooms)
        self.mushroom_toxic_state = [[0, 0] for _ in terrain.mushrooms]
        # Destructible thorn barriers: remaining HP
        self.thorn_hp = [t.hp for t in terrain.thorns]
        # Stage 10 Contra mechanical trap override timers (jammed_until tick)
        self.mech_jammed_until = [0] * len(getattr(terrain, 'mech_traps', ()))
        # Dynamic hazards:
        # boulders: [x, y, vx, radius, angle, hp, max_hp, born_tick]
        self.boulders = []
        # fissures: [x, y, onset_tick, end_tick]
        self.fissures = []
        # lava_bombs: [x, y, vx, vy, radius, born_tick]
        self.lava_bombs = []
        self.next_boulder_tick = 240
        self.next_fissure_tick = 320
        self.next_eruption_tick = 270
        self.shake_until = 0

    def is_crumble_solid(self, idx, clock):
        _, broken_until = self.crumble_state[idx]
        return clock >= broken_until

    def active_crumble_rects(self, clock):
        out = []
        for idx, c in enumerate(self.terrain.crumbles):
            if self.is_crumble_solid(idx, clock):
                out.append((idx, pygame.Rect(c.x, c.y, c.width, 16)))
        return out

    def active_ice_bridge_rects(self, clock):
        out = []
        for idx, pool in enumerate(self.terrain.water_pools):
            if clock < self.pool_frozen_until[idx]:
                out.append(pygame.Rect(pool.x0, pool.surface_y, pool.x1 - pool.x0, 14))
        return out

    def active_thorn_rects(self):
        out = []
        for idx, t in enumerate(self.terrain.thorns):
            if self.thorn_hp[idx] > 0:
                out.append((idx, pygame.Rect(t.x, t.y - t.height, t.width, t.height)))
        return out

    def mech_trap_state(self, idx, clock):
        """Return (extension 0..1, active_hazard, jammed, clamped) for a Contra mechanical trap."""
        trap = self.terrain.mech_traps[idx]
        jammed = clock < self.mech_jammed_until[idx]
        if jammed:
            return 0.0, False, True, False
        u = ((clock + trap.phase) % trap.period) / trap.period
        if trap.kind == 'shield_gate':
            if u < 0.42:
                return 0.0, False, False, False
            if u < 0.54:
                return (u - 0.42) / 0.12, False, False, False
            if u < 0.88:
                return 1.0, True, False, True
            return max(0.0, 1.0 - (u - 0.88) / 0.12), False, False, False
        # claw_crane
        if u < 0.40:
            return 0.0, False, False, False
        if u < 0.54:
            return (u - 0.40) / 0.14, False, False, False
        if u < 0.82:
            return 1.0, True, False, True
        return max(0.0, 1.0 - (u - 0.82) / 0.18), False, False, False

    def active_mech_shield_rects(self, clock):
        out = []
        for idx, trap in enumerate(getattr(self.terrain, 'mech_traps', ())):
            if trap.kind != 'shield_gate':
                continue
            ext, _, _, _ = self.mech_trap_state(idx, clock)
            if ext >= 0.45:
                h = round(108 * ext)
                out.append((idx, pygame.Rect(trap.x - 28, trap.floor_y - h, 56, h)))
        return out

    def touch_crumble(self, idx, clock):
        trig, broken = self.crumble_state[idx]
        if clock >= broken and trig == 0:
            self.crumble_state[idx][0] = clock

    def freeze_pools_near(self, x, radius, clock, duration=300):
        """Ice hero synergy: freeze any water pool within radius into a temporary walkable bridge."""
        froze = False
        for idx, pool in enumerate(self.terrain.water_pools):
            if pool.x1 >= x - radius and pool.x0 <= x + radius:
                self.pool_frozen_until[idx] = max(self.pool_frozen_until[idx], clock + duration)
                froze = True
        return froze

    def hit_point(self, x, y, damage, encounter, *, is_fire=False, is_explosive=False, is_radiation=False):
        """Check if a player projectile hits a rolling boulder, thorn barrier, or toxic mushroom."""
        # 1. Rolling boulders (radiation & explosives deal 2x)
        for b in list(self.boulders):
            bx, by, _, br = b[0], b[1], b[2], b[3]
            if math.hypot(x - bx, y - by) <= br + 10:
                mult = 2.0 if (is_explosive or is_radiation) else 1.0
                b[5] -= damage * mult
                encounter.effect('evac_hit', (x, y), (225, 198, 152))
                if b[5] <= 0:
                    self.boulders.remove(b)
                    encounter.effect('evac_blast', (bx, by), (220, 178, 118), heavy=True)
                    encounter.pickups.append([float(bx), float(by - 12), 'GOLD', encounter.clock])
                return True
        # 2. Thorn barriers (fire & explosives burn 2.5x faster!)
        for idx, t in enumerate(self.terrain.thorns):
            if self.thorn_hp[idx] <= 0:
                continue
            rect = pygame.Rect(t.x, t.y - t.height, t.width, t.height)
            if rect.inflate(10, 10).collidepoint(x, y):
                mult = 2.5 if (is_fire or is_explosive) else 1.0
                self.thorn_hp[idx] -= damage * mult
                tint = (255, 134, 62) if (is_fire or is_explosive) else (128, 198, 86)
                encounter.effect('evac_hit', (x, y), tint)
                if self.thorn_hp[idx] <= 0:
                    encounter.effect('evac_blast', (rect.centerx, rect.centery), (255, 138, 56), heavy=True)
                return True
        # 3. Toxic spore mushrooms (shooting pops them into an enemy-damaging spore cloud!)
        for idx, m in enumerate(self.terrain.mushrooms):
            if m.kind != 'toxic':
                continue
            cloud_until, regrow_at = self.mushroom_toxic_state[idx]
            if encounter.clock < regrow_at:
                continue
            rect = pygame.Rect(m.x - m.width // 2, m.y - m.height, m.width, m.height)
            if rect.inflate(8, 8).collidepoint(x, y):
                self.mushroom_toxic_state[idx] = [encounter.clock + 95, encounter.clock + 280]
                encounter.effect('evac_wave', (m.x, m.y - m.height // 2), (218, 96, 255), heavy=True)
                return True
        # 4. Stage 10 Contra mechanical override switches & raised shield gates
        for idx, trap in enumerate(getattr(self.terrain, 'mech_traps', ())):
            sw_rect = pygame.Rect(trap.switch_x - 22, trap.switch_y - 22, 44, 44)
            if sw_rect.collidepoint(x, y):
                self.mech_jammed_until[idx] = max(self.mech_jammed_until[idx], encounter.clock + 240)
                encounter.effect('evac_hit', (trap.switch_x, trap.switch_y), (86, 255, 178))
                return True
            if trap.kind == 'shield_gate':
                ext, _, _, _ = self.mech_trap_state(idx, encounter.clock)
                if ext >= 0.45:
                    h = round(108 * ext)
                    srect = pygame.Rect(trap.x - 28, trap.floor_y - h, 56, h)
                    if srect.collidepoint(x, y):
                        encounter.effect('evac_shield_block', (x, y), (255, 206, 98))
                        return True
        return False

    def advance(self, encounter, alive):
        """Advance crumbling platforms, toxic clouds, boulders, seismic fissures, and lava eruptions."""
        clock = encounter.clock
        # 1. Crumbling platforms
        for idx, c in enumerate(self.terrain.crumbles):
            trig, broken = self.crumble_state[idx]
            if trig > 0 and clock >= trig + 54:
                self.crumble_state[idx] = [0, clock + 210]
                encounter.effect('evac_dust', (c.x + c.width / 2, c.y + 8), (206, 174, 128))

        # 2. Active toxic mushroom spore clouds damage enemies (and warn/hurt players)
        for idx, m in enumerate(self.terrain.mushrooms):
            if m.kind != 'toxic':
                continue
            cloud_until, _ = self.mushroom_toxic_state[idx]
            if clock < cloud_until and clock % 18 == 0:
                for u in encounter.units:
                    if u['hp'] > 0 and abs(u['x'] - m.x) <= 92 and abs(u['y'] - (m.y - 30)) <= 76:
                        dmg = 0.8 if u['kind'] == 'boss' else 1.5
                        encounter.damage(u, dmg, (u['x'], u['y']), (218, 96, 255), 'water')
                for a in alive:
                    if abs(a.x - m.x) <= 68 and abs((a.y - 26) - (m.y - 30)) <= 54:
                        a.take_hit((a.x, a.y - 26), clock * 1000 // 60, fallen=False, cooperative=len(alive) > 1)

        if not alive:
            return
        # 2b. Stage 10 Contra overhead mechanical claw hazards
        for idx, trap in enumerate(getattr(self.terrain, 'mech_traps', ())):
            if trap.kind != 'claw_crane':
                continue
            ext, active_hazard, _, _ = self.mech_trap_state(idx, clock)
            if ext < 0.72:
                continue
            claw_y = trap.floor_y - 168 + round(122 * ext)
            claw_rect = pygame.Rect(trap.x - 32, claw_y - 24, 64, 52)
            for a in alive:
                if a.tick < a.safe_until or a.dodge_ticks > 0:
                    continue
                body = pygame.Rect(round(a.x) - 13, round(a.y) - 52, 26, 52)
                if active_hazard and claw_rect.colliderect(body):
                    a.take_hit((trap.x, claw_y), clock * 1000 // 60, fallen=False, cooperative=len(alive) > 1)
                    a.vx = -220.0 if a.x <= trap.x else 220.0

        lead = max(alive, key=lambda a: a.x)
        in_boss_zone = lead.x >= encounter.exit - 1250

        # 3. Spawn Rolling Boulders (stages 7 Volcano, 8 Temple/Desert, 9 Abyss, 11 Sky/Sandstone)
        if self.stage in (7, 8, 9, 11) and not in_boss_zone and clock >= self.next_boulder_tick:
            self.next_boulder_tick = clock + (420 if self.stage in (8, 11) else 480)
            spawn_x = min(encounter.exit - 1400, lead.x + 560)
            if spawn_x > lead.x + 260:
                fy = self.terrain.floor_y(spawn_x)
                radius = 28.0
                self.boulders.append([float(spawn_x), float(fy - radius), -3.8, radius, 0.0, 4.5, 4.5, clock])
                self.shake_until = max(self.shake_until, clock + 28)
                encounter.effect('evac_warning', (spawn_x - 80, fy - 56), (242, 192, 108))

        # Advance active boulders
        kept_boulders = []
        for b in self.boulders:
            bx, by, vx, radius, angle, hp, max_hp, born = b
            bx += vx
            # Follow terrain slope smoothly, speeding up downhill!
            fy = self.terrain.floor_y(bx)
            fy_ahead = self.terrain.floor_y(bx + (vx * 4))
            slope = (fy_ahead - fy) / max(1.0, abs(vx * 4))
            vx = max(-6.8, min(-2.6, vx - slope * 0.16))
            by = float(fy - radius)
            angle = (angle - vx / radius * 57.3) % 360.0
            # Crush enemies in path!
            for u in encounter.units:
                if u['hp'] > 0 and u['kind'] != 'boss' and abs(u['x'] - bx) <= radius + 22 and abs(u['y'] - by) <= radius + 24:
                    encounter.damage(u, 5.0, (u['x'], u['y']), (215, 178, 122), 'fisher')
            # Hit players unless invincible, crouched in dip, or jumped over
            for a in alive:
                if a.tick < a.safe_until or a.dodge_ticks > 0:
                    continue
                a_top = a.y - (26 if getattr(a, 'crouching', False) else 52)
                if abs(a.x - bx) <= radius + 6 and a.y >= by - radius * 0.6 and a_top <= by + radius * 0.8:
                    a.take_hit((bx, by), clock * 1000 // 60, fallen=False, cooperative=len(alive) > 1)
            # Despawn if off-screen behind or rolled into a pit or timed out
            in_pit = any(p.x0 + 18 <= bx <= p.x1 - 18 for p in self.terrain.pits)
            if in_pit:
                encounter.effect('evac_dust', (bx, by), (195, 165, 120))
                continue
            if clock - born < 420 and bx > lead.x - 580 and bx > 40:
                b[0], b[1], b[2], b[4] = bx, by, vx, angle
                kept_boulders.append(b)
        self.boulders = kept_boulders

        # 4. Spawn Seismic Fissures (stages 7 Volcano, 8 Temple/Desert, 9 Abyss)
        # Only spawn on open walkable ground (never buried inside a rock pillar under a bridge, pit, or pool).
        if self.stage in (7, 8, 9) and not in_boss_zone and clock >= self.next_fissure_tick:
            self.next_fissure_tick = clock + (380 if self.stage == 7 else 440)
            chosen_fissure = None
            for offset in (0, 95, -95, 185, -185):
                fx = max(320, min(encounter.exit - 1400, lead.x + lead.facing * 135 + offset))
                if self.terrain.pit_at(fx) is not None or self.terrain.water_at(fx)[1] is not None:
                    continue
                fy = self.terrain.floor_y(fx)
                # Ensure no solid elevated span/deck is covering this exact ground spot
                covered = any(s.x - 16 <= fx <= s.x + s.width + 16 and 0 < fy - s.y < 145
                              for s in self.terrain.spans)
                if not covered:
                    chosen_fissure = (float(fx), float(fy))
                    break
            if chosen_fissure is not None:
                fx, fy = chosen_fissure
                self.fissures.append([fx, fy, clock + 80, clock + 170])
                self.shake_until = max(self.shake_until, clock + 45)
                encounter.effect('evac_warning', (fx, fy - 34), (255, 118, 66))

        kept_fissures = []
        for f in self.fissures:
            fx, fy, onset, end = f
            if clock >= end:
                continue
            if clock == onset:
                self.shake_until = max(self.shake_until, clock + 24)
                encounter.effect('evac_blast', (fx, fy - 24), (255, 106, 48), heavy=True)
            if onset <= clock < end:
                for a in alive:
                    if a.tick < a.safe_until or a.dodge_ticks > 0:
                        continue
                    if abs(a.x - fx) <= 34 and abs(a.y - fy) <= 52:
                        a.take_hit((fx, fy - 24), clock * 1000 // 60, fallen=False, cooperative=len(alive) > 1)
                        a.vy = min(a.vy, -320.0)
                if clock % 20 == 0:
                    for u in encounter.units:
                        if u['hp'] > 0 and u['kind'] != 'boss' and abs(u['x'] - fx) <= 50 and abs(u['y'] - fy) <= 68:
                            encounter.damage(u, 2.0, (u['x'], u['y']), (255, 118, 56), 'fire')
            kept_fissures.append(f)
        self.fissures = kept_fissures

        # 5. Volcanic Eruptions (stage 7 Geothermal Rift: parabolic magma bombs!)
        if self.stage == 7 and not in_boss_zone and clock >= self.next_eruption_tick:
            self.next_eruption_tick = clock + 360
            self.shake_until = max(self.shake_until, clock + 22)
            for k in range(2):
                tx = max(260, min(encounter.exit - 1350, lead.x + 110 + (k * 2 - 1) * 145))
                sx = tx - 85 + k * 45
                self.lava_bombs.append([float(sx), -18.0 - k * 34.0, (tx - sx) / 58.0, 2.0 + k * 0.3, 16.0, clock])

        kept_bombs = []
        for lb in self.lava_bombs:
            lx, ly, vx, vy, rad, born = lb
            lx += vx
            vy += 0.13
            ly += vy
            fy = self.terrain.floor_y(lx)
            hit_player = False
            for a in alive:
                if a.tick < a.safe_until or a.dodge_ticks > 0:
                    continue
                if abs(a.x - lx) <= rad + 10 and abs((a.y - 26) - ly) <= rad + 18:
                    a.take_hit((lx, ly), clock * 1000 // 60, fallen=False, cooperative=len(alive) > 1)
                    hit_player = True
            if ly >= fy - 8 or hit_player:
                encounter.effect('evac_blast', (lx, fy - 14), (255, 116, 46), heavy=True)
                # Leave a brief burning lava patch on impact
                encounter.zones.append(['lava', lx, fy, clock, clock + 65])
                continue
            if clock - born < 240:
                lb[0], lb[1], lb[3] = lx, ly, vy
                kept_bombs.append(lb)
        self.lava_bombs = kept_bombs
