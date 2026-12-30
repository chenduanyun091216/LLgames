"""Pilotable Titan Mech Warrior and destructible terrain system for run_gun."""
import math
import random
import pygame

from ... import config
from ...combat_stats import attack_credit
from ...entities import Bullet
from ...nameplate_hud import record_nameplate
from .skills import near_point
from .stage import RESCUE_BERTHS
from .terrain import PASSAGE_X

# Mech gameplay tuning (aligned with Submarine in campaign/endless mode)
BOARD_TICKS = 60              # 1.0s standing at cockpit entry to auto-board
EJECT_HOLD_TICKS = 60         # 1.0s holding F/use to manually dismount mech
BOARD_REACH = 52
DROP_TRIGGER_REACH = 520
DROP_SPEED = 14.5
DRIVE_TICKS = 45 * 60         # 45 seconds of mech power
MAX_ARMOR = 5                 # Breaks after 5 hits
MECH_HURT_INVULN_TICKS = 60   # 1.0s invulnerability + blink on hit
MECH_SPEED = 225.0            # Heavy armored stride (slightly slower than nimble human)
MECH_JUMP_VY = -790.0         # High jet-assisted jump (~200px) so mech can reach upper decks without ladders
MECH_HOVER_VY = 105.0         # Max downward speed while holding jump (hover jets)
MECH_STOMP_VY = 780.0
MECH_STOMP_DAMAGE = 4.0
MECH_STOMP_GRACE_TICKS = 24   # 0.4s post-stomp invulnerability so landing on enemies never hurts the mech
MECH_RAM_TICKS = 22
MECH_RAM_GRACE_TICKS = 15     # 0.25s post-ram grace window so colliding with surviving enemies never hurts the mech
MECH_RAM_COOLDOWN = 90        # 1.5s ram cooldown
MECH_RAM_SPEED = 600.0
MECH_RAM_DAMAGE = 8.0         # Massive impact damage when ramming into enemy units
MECH_FIRE_COOLDOWN_TICKS = 20 # Heavy, rhythmic twin plasma autocannon (~3 shots/sec)
MECH_MISSILE_INTERVAL = 120   # 2.0s passive homing torpedo missile
MECH_RAIL_COOLDOWN = 8 * 60          # 8s Skill 1 (U): Siege Railcannon
MECH_QUAKE_COOLDOWN = 12 * 60        # 12s Skill 2 (I): Seismic Overdrive
DUALCORE_RAIL_COOLDOWN = 8 * 60      # 8s per charge for Skill 1 (U): Dual-Core Short Laser
DUALCORE_RAIL_CHARGES = 3            # 3 independent charges for Dual-Core Skill 1 (U)
DUALCORE_RAIL_RANGE = 260.0          # Short-range twin-helix laser burst
DUALCORE_FLIGHT_COOLDOWN = 15 * 60   # 15s Skill 2 (I): Aurora Flight
MECH_FLIGHT_TICKS = 8 * 60
MECH_NAMEPLATE_MS = 2200

# Destructible map object tuning (barriers/壁板 are indestructible!)
SPAN_MAX_HP = 10.0
PROP_MAX_HP = 8.0
LANDMARK_MAX_HP = 12.0
MAX_CRATER_DEPTH = 42.0
MAX_CRATERS = 28

# Pilot-matched mech armor palettes: (primary_armor, trim_accent, glow_core)
MECH_PALETTES = {
    None: ((56, 78, 96), (235, 192, 92), (96, 244, 255)),
    'fisher': ((56, 78, 96), (235, 192, 92), (96, 244, 255)),
    'fire': ((118, 42, 46), (255, 152, 72), (255, 214, 102)),
    'ice': ((48, 76, 122), (134, 224, 255), (195, 248, 255)),
    'water': ((24, 96, 118), (98, 242, 222), (160, 255, 244)),
    'radiation': ((74, 58, 98), (198, 242, 76), (218, 148, 255)),
}


def mech_palette(character):
    return MECH_PALETTES.get(character, MECH_PALETTES[None])


def safe_landmark_anchor(terrain, start, end, ordinal, length=None):
    """Return a ground anchor clear of bulkhead barriers, pits, and water pools, or None."""
    base = start + 460 if ordinal == 0 else start + (end - start) * 0.62
    half_w = 95 if ordinal == 0 else 70
    low = max(420, start + half_w + 20)
    high = min(end - half_w - 20, (length - 1200) if length is not None else end)
    for offset in (0, 140, -140, 260, -260, 380, -380):
        anchor = base + offset
        if not (low <= anchor <= high):
            continue
        left, right = anchor - half_w, anchor + half_w
        if any(left < b.right + 16 and right > b.left - 16 for b in terrain.barriers):
            continue
        if any(left < p.x1 + 12 and right > p.x0 - 12 for p in terrain.pits):
            continue
        if any(left < wp.x1 + 12 and right > wp.x0 - 12 for wp in terrain.water_pools):
            continue
        return anchor
    return None


class DestructibleTerrain:
    """Per-match destructible map objects & ground craters layered over immutable Terrain.
    Note: Bulkhead walls (terrain.barriers / 壁板) are intentionally INDESTRUCTIBLE."""

    def __init__(self, terrain, stage, length):
        self.terrain = terrain
        self.stage = stage
        self.length = length
        self.span_hp = {}
        self.broken_spans = set()
        self.damaged_spans = set()
        self.prop_hp = {}          # index into terrain.props for destructible props (crane, lift, tunnel)
        self.broken_props = set()
        self.damaged_props = set()
        self.landmark_hp = {}      # (section_idx, ordinal) -> hp
        self.broken_landmarks = set()
        self.damaged_landmarks = set()
        self._landmark_rects = {}
        self.craters = []          # list of [cx, radius, depth]
        self.debris = []           # dissolving building particles: [x, y, vx, vy, size, color, born_tick, life, grav]
        self.rail_beams = []       # visual beams: [x0, y0, x1, y1, color, born_tick, duration]
        self.shockwaves = []       # visual ground shockwaves: [cx, cy, max_r, color, born_tick, duration]
        self.sparks = []           # unused legacy list kept empty for compatibility

        # Identify safe destructible elevated spans (never destroy exit deck, rescue berths, or barrier steps/parapets).
        rescue_xs = tuple(x for x, _ in RESCUE_BERTHS[stage])
        for i, span in enumerate(terrain.spans):
            if span.x + span.width >= length - 1250:
                continue
            if span.style in ('parapet', 'step'):
                continue
            if any(span.x - 10 <= rx <= span.x + span.width + 10 for rx in rescue_xs):
                continue
            if span.x < 520:
                continue
            self.span_hp[i] = SPAN_MAX_HP

        # Destructible map props (cranes, lifts, tunnels — never ladders or exit lift!)
        for i, (kind, x, y, w, h) in enumerate(terrain.props):
            if kind in ('crane', 'lift', 'tunnel') and x < length - 900:
                self.prop_hp[i] = PROP_MAX_HP

        # Destructible background/midground landmarks (wrecks, cranes, locomotives, rock formations, etc.)
        self._landmark_anchors = {}
        for idx, (start, end, _style) in enumerate(terrain.sections):
            for ordinal in (0, 1):
                anchor = safe_landmark_anchor(terrain, start, end, ordinal, length)
                if anchor is not None:
                    self._landmark_anchors[(idx, ordinal)] = anchor
                    self.landmark_hp[(idx, ordinal)] = LANDMARK_MAX_HP

    def floor_y(self, x):
        # Bottom ground terrain is never deformed or destroyed.
        return self.terrain.floor_y(x)

    def is_span_intact(self, index):
        return index not in self.broken_spans

    def is_barrier_intact(self, index):
        # Bulkhead walls (壁板) are always indestructible
        return True

    def is_prop_intact(self, index):
        return index not in self.broken_props

    def is_landmark_intact(self, section_idx, ordinal):
        return (section_idx, ordinal) not in self.broken_landmarks

    def landmark_rect(self, section_idx, ordinal):
        key = (section_idx, ordinal)
        rect = self._landmark_rects.get(key)
        if rect is None:
            start, end, _ = self.terrain.sections[section_idx]
            anchor = self._landmark_anchors.get(key)
            if anchor is None:
                anchor = start + 460 if ordinal == 0 else start + (end - start) * 0.62
            floor = self.terrain.floor_y(anchor)
            w, h = (180, 150) if ordinal == 0 else (130, 110)
            rect = pygame.Rect(round(anchor - w / 2), round(floor - h), w, h)
            self._landmark_rects[key] = rect
        return rect

    def carve_crater(self, cx, radius, depth, clock, *, color=(146, 134, 118)):
        # Bottom ground is indestructible; only emit impact sparks/debris without deforming the floor.
        self._spawn_debris(cx, self.terrain.floor_y(cx) - 4, 6, color, clock, speed_scale=1.0)
        return False

    def spawn_structure_dissolve(self, rect, image_name, clock, *, fallback_color=(148, 152, 146), count=64):
        """Sample quantized colors from a destroyed structure PNG and dissolve it into drifting particles."""
        from ...asset_loader import image_asset
        art = image_asset(image_name) if image_name else None
        cols = max(5, round(math.sqrt(count * max(0.4, rect.w / max(1, rect.h)))))
        rows = max(4, round(count / cols))
        aw, ah = art.get_size() if art is not None else (0, 0)
        cx, cy = rect.center
        q_fallback = (fallback_color[0] & 0xE0, fallback_color[1] & 0xE0, fallback_color[2] & 0xE0)
        for r in range(rows):
            for c in range(cols):
                u = (c + 0.5) / cols
                v = (r + 0.5) / rows
                if art is not None and aw > 0 and ah > 0:
                    sx = min(aw - 1, max(0, int(u * aw)))
                    sy = min(ah - 1, max(0, int(v * ah)))
                    cr, cg, cb, ca = art.get_at((sx, sy))
                    if ca < 40:
                        continue
                    # Quantize RGB to 3-bit/channel (32-step palette) so particle sprite caches hit >98%!
                    color = (cr & 0xE0, cg & 0xE0, cb & 0xE0)
                else:
                    color = q_fallback
                wx = rect.x + u * rect.w
                wy = rect.y + v * rect.h
                seed = (clock * 37 + r * 97 + c * 53 + int(wx)) & 0xFFFF
                # Scatter outward from structure center with gentle upward lift & wind drift
                dx = (wx - cx) / max(18.0, rect.w * 0.5)
                dy = (wy - cy) / max(18.0, rect.h * 0.5)
                vx = dx * (1.4 + (seed % 18) * 0.12) + ((seed % 11) - 5) * 0.22
                vy = dy * 0.9 - (1.0 + ((seed >> 4) % 16) * 0.14)
                size = 3.5 + (seed % 6) * 0.75
                life = 34 + (seed % 26)
                grav = 0.04 if (seed % 3 == 0) else -0.025  # Mix of falling fragments & upward-dissolving dust
                self.debris.append([float(wx), float(wy), vx, vy, size, color, clock, life, grav])
        if len(self.debris) > 260:
            del self.debris[:-260]

    def _spawn_debris(self, x, y, count, color, clock, *, speed_scale=1.0):
        qcolor = (color[0] & 0xE0, color[1] & 0xE0, color[2] & 0xE0)
        for i in range(count):
            seed = (clock * 31 + i * 73 + int(x)) & 0xFFFF
            angle = -math.pi * (0.12 + 0.76 * ((seed % 100) / 100.0))
            spd = (2.2 + (seed % 36) * 0.12) * speed_scale
            vx = math.cos(angle) * spd
            vy = math.sin(angle) * spd - 1.2 * speed_scale
            size = 3.5 + (seed % 5) * 0.7
            life = 28 + (seed % 18)
            self.debris.append([float(x), float(y), vx, vy, size, qcolor, clock, life, 0.14])
        if len(self.debris) > 220:
            del self.debris[:-220]

    def advance_fx(self, clock):
        kept = []
        for d in self.debris:
            if clock - d[6] >= d[7]:
                continue
            d[0] += d[2]
            d[1] += d[3]
            d[2] *= 0.96
            d[3] = d[3] * 0.97 + d[8]
            kept.append(d)
        self.debris[:] = kept
        self.rail_beams[:] = [b for b in self.rail_beams if clock - b[5] < b[6]]
        self.shockwaves[:] = [s for s in self.shockwaves if clock - s[4] < s[5]]

    def damage_prop(self, encounter, index, amount, point, clock):
        if index in self.broken_props or index not in self.prop_hp:
            return False
        self.prop_hp[index] = max(0.0, self.prop_hp[index] - amount)
        self.damaged_props.add(index)
        kind, wx, y, w, h = self.terrain.props[index]
        encounter.effect('cover', point, (240, 188, 118))
        self._spawn_debris(point[0], point[1], 5, (156, 146, 134), clock, speed_scale=0.8)
        if self.prop_hp[index] <= 0:
            self.broken_props.add(index)
            self.damaged_props.discard(index)
            rect = pygame.Rect(wx, y - h, w, h)
            encounter.effect('evac_blast', rect.center, (255, 178, 86), heavy=True)
            encounter.effect('evac_cover_break', rect.center, (245, 206, 138), heavy=True)
            self.spawn_structure_dissolve(rect, f'modes/run_gun/{kind}.png', clock, count=72)
            encounter.pickups.append([float(rect.centerx), float(y - 16), 'GOLD', clock])
            return True
        return False

    def damage_landmark(self, encounter, key, amount, point, clock):
        if key in self.broken_landmarks or key not in self.landmark_hp:
            return False
        self.landmark_hp[key] = max(0.0, self.landmark_hp[key] - amount)
        self.damaged_landmarks.add(key)
        rect = self.landmark_rect(*key)
        encounter.effect('cover', point, (238, 184, 114))
        self._spawn_debris(point[0], point[1], 5, (152, 142, 132), clock, speed_scale=0.85)
        if self.landmark_hp[key] <= 0:
            self.broken_landmarks.add(key)
            self.damaged_landmarks.discard(key)
            from .terrain_art import LANDMARK
            _, _, style = self.terrain.sections[key[0]]
            lm_name = LANDMARK[style][0]
            encounter.effect('evac_blast', rect.center, (255, 168, 76), heavy=True)
            encounter.effect('evac_cover_break', (rect.centerx, rect.centery - 24), (255, 214, 132), heavy=True)
            self.spawn_structure_dissolve(rect, f'modes/run_gun/{lm_name}.png', clock, count=96)
            encounter.pickups.append([float(rect.centerx), float(rect.bottom - 16), 'GOLD', clock])
            return True
        return False

    def damage_span(self, encounter, index, amount, point, clock):
        if index in self.broken_spans or index not in self.span_hp:
            return False
        self.span_hp[index] = max(0.0, self.span_hp[index] - amount)
        self.damaged_spans.add(index)
        span = self.terrain.spans[index]
        encounter.effect('cover', point, (214, 176, 122))
        self._spawn_debris(point[0], span.y + 6, 4, (148, 152, 144), clock, speed_scale=0.75)
        if self.span_hp[index] <= 0:
            self.broken_spans.add(index)
            self.damaged_spans.discard(index)
            self._disable_span_deck(encounter, index)
            rect = pygame.Rect(span.x, span.y, span.width, 36)
            encounter.effect('evac_cover_break', rect.center, (238, 192, 124), heavy=True)
            self.spawn_structure_dissolve(rect, 'modes/run_gun/scenery/walkway.png', clock,
                                          fallback_color=(148, 144, 132), count=64)
            # Drop any ground-based enemies standing on this span and deal collapse damage!
            for unit in encounter.units:
                if unit['hp'] > 0 and span.x - 12 <= unit['x'] <= span.x + span.width + 12:
                    box = encounter.box(unit)
                    if abs(box.bottom - span.y) <= 22:
                        new_floor = self.floor_y(unit['x'])
                        unit['y'] = new_floor - box.h / 2
                        unit['home_y'] = unit['y']
                        unit['follows_ground'] = True
                        encounter.damage(unit, 3.0, (unit['x'], unit['y']), (255, 190, 96))
            return True
        return False

    @staticmethod
    def _disable_span_deck(encounter, span_index):
        # Move the collapsed deck rect off-world instead of deleting from list so support indices stay valid!
        if 0 <= span_index < len(encounter.platforms):
            encounter.platforms[span_index] = pygame.Rect(-9999, -9999, 0, 0)

    def damage_area(self, encounter, center, radius, power, *, carve_ground=True, clock=None):
        """Damage destructible map objects (spans, props, landmarks, crates, canisters, ground) within radius.
        Bulkhead walls (terrain.barriers / 壁板) are never destroyed."""
        clock = encounter.clock if clock is None else clock
        cx, cy = center
        destroyed = 0
        # 1. Destructible elevated spans (fast X-interval cull)
        lo_x, hi_x = cx - radius, cx + radius
        for i in list(self.span_hp):
            if i in self.broken_spans:
                continue
            span = self.terrain.spans[i]
            if span.x > hi_x or span.x + span.width < lo_x:
                continue
            rect = pygame.Rect(span.x, span.y, span.width, 18)
            pt = near_point(rect, center)
            if math.dist(center, pt) <= radius:
                if self.damage_span(encounter, i, power, pt, clock):
                    destroyed += 1
        # 2. Destructible map props (cranes, lifts, tunnels)
        for i in list(self.prop_hp):
            if i in self.broken_props:
                continue
            _, wx, y, w, h = self.terrain.props[i]
            if wx > hi_x or wx + w < lo_x:
                continue
            rect = pygame.Rect(wx, y - h, w, h)
            pt = near_point(rect, center)
            if math.dist(center, pt) <= radius:
                if self.damage_prop(encounter, i, power, pt, clock):
                    destroyed += 1
        # 3. Destructible map landmarks (wrecks, glaciers, locomotives, windmills, etc.)
        for key in list(self.landmark_hp):
            if key in self.broken_landmarks:
                continue
            rect = self.landmark_rect(*key)
            if rect.left > hi_x or rect.right < lo_x:
                continue
            pt = near_point(rect, center)
            if math.dist(center, pt) <= radius:
                if self.damage_landmark(encounter, key, power, pt, clock):
                    destroyed += 1
        # 4. Crates & canisters
        for crate in getattr(encounter, 'destructibles', ()):
            if crate[1] > 0 and crate[0].left <= hi_x and crate[0].right >= lo_x:
                pt = near_point(crate[0], center)
                if math.dist(center, pt) <= radius:
                    if encounter.damage_destructible(crate, power, pt):
                        self.spawn_structure_dissolve(crate[0], 'modes/run_gun/crate.png', clock, count=36)
                        destroyed += 1
        for canister in getattr(encounter, 'canisters', ()):
            if canister[2] > 0 and lo_x - 20 <= canister[0] <= hi_x + 20:
                box = encounter.canister_box(canister)
                pt = near_point(box, center)
                if math.dist(center, pt) <= radius:
                    encounter.damage_canister(canister, power)
                    destroyed += 1
        # 5. Carve ground crater if blast reaches the ground surface
        if carve_ground:
            ground_y = self.floor_y(cx)
            if abs(cy - ground_y) <= radius + 24 or cy >= ground_y - 36:
                crater_depth = min(MAX_CRATER_DEPTH, 12.0 + power * 2.4)
                crater_r = min(92.0, max(32.0, radius * 0.65))
                if self.carve_crater(cx, crater_r, crater_depth, clock):
                    destroyed += 1
        return destroyed

    def damage_beam(self, encounter, start, end, power, *, clock=None):
        """Carve a destructible swath along a Railcannon beam segment (barriers stay intact)."""
        clock = encounter.clock if clock is None else clock
        destroyed = 0
        lo_x = min(start[0], end[0]) - 24
        hi_x = max(start[0], end[0]) + 24
        for i in list(self.span_hp):
            if i in self.broken_spans:
                continue
            span = self.terrain.spans[i]
            if span.x > hi_x or span.x + span.width < lo_x:
                continue
            rect = pygame.Rect(span.x, span.y, span.width, 20)
            seg = rect.inflate(14, 18).clipline(start, end)
            if seg:
                if self.damage_span(encounter, i, power, seg[0], clock):
                    destroyed += 1
        for i in list(self.prop_hp):
            if i in self.broken_props:
                continue
            _, wx, y, w, h = self.terrain.props[i]
            if wx > hi_x or wx + w < lo_x:
                continue
            rect = pygame.Rect(wx, y - h, w, h)
            seg = rect.inflate(16, 16).clipline(start, end)
            if seg:
                if self.damage_prop(encounter, i, power, seg[0], clock):
                    destroyed += 1
        for key in list(self.landmark_hp):
            if key in self.broken_landmarks:
                continue
            rect = self.landmark_rect(*key)
            if rect.left > hi_x or rect.right < lo_x:
                continue
            seg = rect.inflate(16, 16).clipline(start, end)
            if seg:
                if self.damage_landmark(encounter, key, power, seg[0], clock):
                    destroyed += 1
        for crate in getattr(encounter, 'destructibles', ()):
            if crate[1] > 0 and crate[0].left <= hi_x and crate[0].right >= lo_x and crate[0].inflate(14, 14).clipline(start, end):
                if encounter.damage_destructible(crate, power, crate[0].center):
                    destroyed += 1
        for canister in getattr(encounter, 'canisters', ()):
            if canister[2] > 0 and lo_x <= canister[0] <= hi_x:
                box = encounter.canister_box(canister)
                if box.inflate(14, 14).clipline(start, end):
                    encounter.damage_canister(canister, power)
        hit = self.terrain.ground_contact(start, end)
        if hit is not None:
            self.carve_crater(hit[0], 62.0, 28.0, clock)
        return destroyed

    def snapshot(self):
        return {
            'broken_spans': sorted(self.broken_spans),
            'span_hp': {str(k): round(v, 1) for k, v in self.span_hp.items()
                        if k not in self.broken_spans and v < SPAN_MAX_HP},
            'broken_props': sorted(self.broken_props),
            'prop_hp': {str(k): round(v, 1) for k, v in self.prop_hp.items()
                        if k not in self.broken_props and v < PROP_MAX_HP},
            'broken_landmarks': [list(k) for k in sorted(self.broken_landmarks)],
            'landmark_hp': {f'{k[0]}:{k[1]}': round(v, 1) for k, v in self.landmark_hp.items()
                            if k not in self.broken_landmarks and v < LANDMARK_MAX_HP},
            'craters': [(round(c[0], 1), round(c[1], 1), round(c[2], 1)) for c in self.craters],
            'rail_beams': [list(b) for b in self.rail_beams],
            'shockwaves': [list(s) for s in self.shockwaves],
        }

    def load_snapshot(self, data, encounter):
        if not data:
            return
        new_spans = set(data.get('broken_spans', ()))
        for idx in new_spans - self.broken_spans:
            self._disable_span_deck(encounter, idx)
        self.broken_spans = new_spans
        self.damaged_spans.clear()
        for k, v in data.get('span_hp', {}).items():
            ik = int(k)
            self.span_hp[ik] = float(v)
            if ik not in self.broken_spans and self.span_hp[ik] < SPAN_MAX_HP:
                self.damaged_spans.add(ik)
        self.broken_props = set(data.get('broken_props', ()))
        self.damaged_props.clear()
        for k, v in data.get('prop_hp', {}).items():
            ik = int(k)
            self.prop_hp[ik] = float(v)
            if ik not in self.broken_props and self.prop_hp[ik] < PROP_MAX_HP:
                self.damaged_props.add(ik)
        self.broken_landmarks = {tuple(k) for k in data.get('broken_landmarks', ())}
        self.damaged_landmarks.clear()
        for k, v in data.get('landmark_hp', {}).items():
            a, b = k.split(':')
            lk = (int(a), int(b))
            self.landmark_hp[lk] = float(v)
            if lk not in self.broken_landmarks and self.landmark_hp[lk] < LANDMARK_MAX_HP:
                self.damaged_landmarks.add(lk)
        self.craters = [[float(cx), float(r), float(d)] for cx, r, d in data.get('craters', ())]
        self.rail_beams = [list(b) for b in data.get('rail_beams', ())]
        self.shockwaves = [list(s) for s in data.get('shockwaves', ())]


class MechMissile:
    """Passive homing missile launched every 2s by the Titan Mech (uses campaign torpedo art)."""

    SPEED = 9.5
    DAMAGE = 2.5
    BLAST_RADIUS = 58.0
    LIFE_TICKS = 150
    SEEK_RANGE = 720.0

    def __init__(self, x, y, facing, clock, credit, color, *, owner_slot=None):
        self.x = float(x)
        self.y = float(y)
        self.angle = -math.pi / 2 + facing * 0.42
        self.born = clock
        self.credit = credit
        self.color = color
        self.owner_slot = owner_slot
        self.trail = [(round(x), round(y))]
        self.alive = True

    def step(self, encounter, actor):
        if encounter.clock - self.born >= self.LIFE_TICKS:
            self.alive = False
            return
        # Seek nearest living, active enemy within homing range
        best = None
        best_d = self.SEEK_RANGE
        for kind, target, box in actor.enemy_targets(self.x, self.SEEK_RANGE):
            if kind == 'unit' and target.get('arrives', 0) > encounter.clock:
                continue
            d = math.hypot(box.centerx - self.x, box.centery - self.y)
            if d < best_d:
                best_d = d
                best = (kind, target, box)
        if best is not None:
            tx, ty = best[2].center
            desired = math.atan2(ty - self.y, tx - self.x)
            turn = math.remainder(desired - self.angle, math.tau)
            limit = 0.22 if best_d > 4 * self.SPEED else math.pi
            self.angle += max(-limit, min(limit, turn))
        else:
            # Gently arc forward
            desired = 0.0 if math.cos(self.angle) >= 0 else math.pi
            turn = math.remainder(desired - self.angle, math.tau)
            self.angle += max(-0.07, min(0.07, turn))

        nx = self.x + math.cos(self.angle) * self.SPEED
        ny = self.y + math.sin(self.angle) * self.SPEED
        start, end = (self.x, self.y), (nx, ny)
        hit_pt = None

        # Check enemy collision
        for kind, target, box in actor.enemy_targets(nx, 140):
            if box.inflate(14, 14).clipline(start, end):
                hit_pt = box.center
                break
        # Check cover / destructible barriers / ground
        if hit_pt is None:
            for wall in encounter.cover:
                seg = wall.inflate(8, 8).clipline(start, end)
                if seg:
                    hit_pt = seg[0]
                    break
        if hit_pt is None:
            floor = encounter.destructible_terrain.floor_y(nx)
            if ny >= floor:
                hit_pt = (nx, float(floor))

        self.x, self.y = hit_pt if hit_pt is not None else (nx, ny)
        self.trail.append((round(self.x), round(self.y)))
        if len(self.trail) > 10:
            del self.trail[0]

        if hit_pt is not None:
            self.alive = False
            self._detonate(encounter, actor, hit_pt)

    def _detonate(self, encounter, actor, point):
        encounter.effect('evac_rocket', point, self.color, heavy=True)
        for kind, target, box in actor.enemy_targets(point[0], self.BLAST_RADIUS + 64):
            pt = near_point(box, point)
            if math.dist(point, pt) <= self.BLAST_RADIUS:
                actor.apply_shot_hit(kind, target, box, pt, self.DAMAGE, self.color,
                                     actor.player.character, credit=self.credit)
        encounter.destructible_terrain.damage_area(
            encounter, point, self.BLAST_RADIUS * 0.9, 5.5, carve_ground=True)

    def snapshot(self):
        return (round(self.x, 1), round(self.y, 1), round(self.angle, 2),
                self.color, self.trail[-6:])


class TitanMech:
    """A deployable, pilotable Titan Mech Warrior unit in a run_gun stage."""

    def __init__(self, mech_id, x, floor_y, variant='titan'):
        self.variant = variant
        self.id = mech_id
        self.x = float(x)
        self.y = float(floor_y)
        self.drop_y = -110.0
        # States: 'dormant' -> 'dropping' -> 'standby' -> 'piloted' -> 'spent'
        self.state = 'dormant'
        self.facing = 1
        self.pilot_slot = None
        self.pilot_character = None
        self.boarding_slot = None
        self.boarding_since = 0
        self.armor = MAX_ARMOR
        self.max_armor = MAX_ARMOR
        self.energy_remaining = DRIVE_TICKS
        self.energy_until = 0
        self.last_shot_tick = -100
        self.next_missile_tick = 0
        self.resonance_hits = 0
        self.rail_ready = 0
        self.rail_charges_ready = [0] * DUALCORE_RAIL_CHARGES
        self.quake_ready = 0
        self.flight_until = 0
        self.ram_ticks = 0
        self.ram_cd = 0
        self.ram_dir = 1
        self.ram_hit_ids = set()
        self.stomping = False
        self.stomp_hit_ids = set()
        self.hovering = False
        self.barrel_toggle = 0
        self.transform_tick = -1000
        self.hurt_blink_until = 0
        self.eject_lock_until = 0
        self.eject_hold_ticks = 0

    @property
    def is_standby(self):
        return self.state == 'standby'

    @property
    def is_piloted(self):
        return self.state == 'piloted'

    def energy_fraction(self, clock):
        if not self.is_piloted:
            return max(0.0, min(1.0, self.energy_remaining / DRIVE_TICKS)) if self.is_standby else 0.0
        return max(0.0, min(1.0, (self.energy_until - clock) / DRIVE_TICKS))

    def boarding_fraction(self, clock):
        if not self.is_standby or self.boarding_slot is None:
            return 0.0
        return max(0.0, min(1.0, (clock - self.boarding_since) / BOARD_TICKS))

    def eject_fraction(self):
        if not self.is_piloted or self.eject_hold_ticks <= 0:
            return 0.0
        return max(0.0, min(1.0, self.eject_hold_ticks / EJECT_HOLD_TICKS))

    def can_board(self, actor):
        boss = actor.encounter.boss
        if boss['hp'] > 0 and (actor.x >= actor.EXIT - 980 or boss.get('engaged')):
            return False
        return (self.is_standby and actor.state == 'playing'
                and getattr(actor, 'mech', None) is None
                and abs(actor.x - self.x) <= BOARD_REACH
                and abs(actor.y - self.y) <= 68)

    def board(self, actor, encounter):
        self.state = 'piloted'
        self.pilot_slot = actor.slot
        self.pilot_character = actor.player.character
        self.boarding_slot = None
        self.energy_until = encounter.clock + max(1, self.energy_remaining)
        self.next_missile_tick = encounter.clock + MECH_MISSILE_INTERVAL
        self.rail_ready = encounter.clock + 15
        self.rail_charges_ready = [encounter.clock + 15] * DUALCORE_RAIL_CHARGES
        self.quake_ready = encounter.clock + 15
        self.transform_tick = encounter.clock
        self.eject_lock_until = encounter.clock + 24
        self.eject_hold_ticks = 0
        self.facing = actor.facing
        actor.mech = self
        actor.x, actor.y = self.x, self.y
        actor.vx = actor.vy = 0.0
        actor.climbing = False
        actor.crouching = False
        # Mech does not inherit personal hero buffs/shields (fire shield, water boost, radiation darts/turret).
        actor.player.fire_shield_until = actor.player.fire_shield_hits = 0
        actor.player.water_boost_until = 0
        if hasattr(actor, 'radiation'):
            actor.radiation.clear()
        actor.safe_until = max(actor.safe_until, encounter.clock + 45)
        _, accent, glow = mech_palette(self.pilot_character)
        encounter.effect('evac_boss_phase', (self.x, self.y - 44), glow, heavy=True)
        encounter.effect('evac_wave', (self.x, self.y - 30), accent, heavy=True)
        encounter.destructible_terrain.shockwaves.append(
            [self.x, self.y - 26, 135.0, glow, encounter.clock, 26]
        )
        now = encounter.clock * 1000 // 60
        plates = getattr(actor, 'skill_nameplates', None)
        if plates is not None:
            record_nameplate(plates, 'titan_mech', actor, now, duration_ms=MECH_NAMEPLATE_MS)

    def eject(self, actor, encounter, *, explode=False, retire=False):
        if actor is not None and getattr(actor, 'mech', None) is self:
            actor.mech = None
            actor.vy = -340.0 if retire else -440.0
            actor.grounded = False
            actor.safe_until = max(actor.safe_until, encounter.clock + 66)
        self.pilot_slot = None
        self.eject_hold_ticks = 0
        self.stomping = False
        self.stomp_hit_ids.clear()
        self.hovering = False
        self.flight_until = 0
        self.ram_ticks = 0
        _, accent, glow = mech_palette(self.pilot_character)
        if retire:
            self.state = 'spent'
            self.y = float(encounter.destructible_terrain.floor_y(self.x))
            encounter.effect('evac_wave', (self.x, self.y - 30), glow, heavy=True)
            return
        if explode or self.armor <= 0 or encounter.clock >= self.energy_until:
            self.state = 'spent'
            point = (self.x, self.y - 40)
            encounter.effect('evac_blast', point, accent, heavy=True)
            encounter.destructible_terrain.shockwaves.append(
                [self.x, self.y - 30, 155.0, (255, 168, 86), encounter.clock, 26]
            )
            if actor is not None:
                credit = attack_credit(actor.player, actor.player.character)
                for kind, target, box in actor.enemy_targets(self.x, 160):
                    pt = near_point(box, point)
                    if math.dist(point, pt) <= 125:
                        actor.apply_shot_hit(kind, target, box, pt, 4.0, (255, 178, 88),
                                             actor.player.character, credit=credit)
            encounter.destructible_terrain.damage_area(encounter, point, 105.0, 9.0, carve_ground=True)
        else:
            # Manual dismount: mech stays in standby with its remaining armor & energy!
            self.energy_remaining = max(0, self.energy_until - encounter.clock)
            self.state = 'standby'
            self.y = float(encounter.destructible_terrain.floor_y(self.x))
            encounter.effect('evac_wave', (self.x, self.y - 30), glow)

    def advance_world(self, encounter, actors):
        """Update dormant/dropping/standby mech state in world step."""
        clock = encounter.clock
        if self.state == 'dormant':
            if any(a.state == 'playing' and abs(a.x - self.x) <= DROP_TRIGGER_REACH for a in actors):
                self.state = 'dropping'
                self.drop_y = -90.0
                encounter.effect('evac_alarm', (self.x, 80), (112, 238, 255))
        elif self.state == 'dropping':
            target_y = float(encounter.destructible_terrain.floor_y(self.x))
            self.drop_y = min(target_y, self.drop_y + DROP_SPEED)
            if self.drop_y >= target_y:
                self.y = target_y
                self.state = 'standby'
                encounter.effect('evac_mortar_impact', (self.x, self.y - 10), (112, 238, 255), heavy=True)
                encounter.destructible_terrain.shockwaves.append(
                    [self.x, self.y - 8, 95.0, (112, 238, 255), clock, 22]
                )
                encounter.destructible_terrain.carve_crater(self.x, 42.0, 10.0, clock)
        elif self.state == 'standby':
            self.y = float(encounter.destructible_terrain.floor_y(self.x))
            # Submarine-style automatic boarding: stand at cockpit entry for 1.0s (BOARD_TICKS = 60)
            boarder = next((a for a in actors if a.slot == self.boarding_slot and self.can_board(a)), None)
            if boarder is None:
                boarder = next((a for a in actors if self.can_board(a)), None)
                self.boarding_slot = boarder.slot if boarder is not None else None
                self.boarding_since = clock
            elif clock - self.boarding_since >= BOARD_TICKS:
                self.board(boarder, encounter)

    def step_piloted(self, actor, encounter, *, cooperative=False):
        """Step mech-specific abilities, weapons, ramming, stomping, and timer."""
        clock = encounter.clock
        self.x, self.y = actor.x, actor.y
        self.facing = actor.facing
        self.pilot_character = actor.player.character

        if clock >= self.energy_until or self.armor <= 0:
            self.eject(actor, encounter, explode=(self.armor <= 0))
            return

        if self.flight_until and clock >= self.flight_until:
            self.flight_until = 0
            # Ensure mech is not left embedded inside solid cover when free-flight ends.
            for wall in encounter.cover:
                if wall.left - 24 < actor.x < wall.right + 24 and wall.top < actor.y and actor.y - 84 < wall.bottom:
                    actor.y = float(wall.top)
                    self.y = actor.y
                    break
            encounter.shots.clear()
            encounter.effect('evac_boss_phase', (self.x, self.y - 40), (55, 205, 255), heavy=True)
            encounter.destructible_terrain.shockwaves.append(
                [self.x, self.y - 40, 650.0, (55, 205, 255), clock, 26, 'aurora_clear']
            )

        if self.ram_cd > 0:
            self.ram_cd -= 1

        # Siege Ram collision: smash enemies, crates, canisters, and emit dissipating plasma embers!
        if self.ram_ticks > 0:
            self.ram_ticks -= 1
            # Keep skill invulnerability active through the entire ram plus a short post-ram grace window.
            actor.safe_until = max(actor.safe_until, clock + MECH_RAM_GRACE_TICKS)
            plow_x = self.x - 24 if self.ram_dir > 0 else self.x - 58
            plow = pygame.Rect(round(plow_x), round(self.y - 86), 82, 86)
            credit = attack_credit(actor.player, actor.player.character)
            _, accent, glow = mech_palette(self.pilot_character)
            for kind, target, box in actor.enemy_targets(self.x, 128):
                tid = id(target)
                if tid not in self.ram_hit_ids and plow.colliderect(box):
                    self.ram_hit_ids.add(tid)
                    actor.apply_shot_hit(kind, target, box, box.center, MECH_RAM_DAMAGE, accent,
                                         actor.player.character, credit=credit)
                    encounter.effect('evac_blast', box.center, accent, heavy=True)
            encounter.destructible_terrain.damage_area(
                encounter, plow.center, 44.0, 4.0, carve_ground=False, clock=clock)

        # Seismic Stomp dive: immune while plunging and crush enemies directly in the downward path.
        if self.stomping:
            actor.safe_until = max(actor.safe_until, clock + 2)
            stomp_box = pygame.Rect(round(self.x - 28), round(self.y - 84), 56, 88)
            credit = attack_credit(actor.player, actor.player.character)
            _, accent, _ = mech_palette(self.pilot_character)
            for kind, target, box in actor.enemy_targets(self.x, 110):
                tid = id(target)
                if tid not in self.stomp_hit_ids and stomp_box.colliderect(box):
                    self.stomp_hit_ids.add(tid)
                    actor.apply_shot_hit(kind, target, box, box.center, MECH_STOMP_DAMAGE, accent,
                                         actor.player.character, credit=credit)
                    encounter.effect('evac_blast', box.center, accent)

        # Passive skill: launch 1 homing torpedo missile every 2.0s while piloted
        if self.variant != 'dualcore' and clock >= self.next_missile_tick:
            self.next_missile_tick = clock + MECH_MISSILE_INTERVAL
            credit = attack_credit(actor.player, actor.player.character)
            _, accent, glow = mech_palette(self.pilot_character)
            crouching = getattr(actor, 'crouching', False) and actor.grounded and self.ram_ticks <= 0
            shoulder_y = self.y - (52 if crouching else 74)
            launch_x = self.x - self.facing * 8
            encounter.mech_missiles.append(
                MechMissile(launch_x, shoulder_y, self.facing, clock, credit, glow, owner_slot=actor.slot)
            )
            encounter.effect('evac_rocket', (launch_x, shoulder_y), accent)

    def register_resonance_hit(self, actor, encounter):
        """Four cannon hits charge twin seeking bolts, at most once per two seconds."""
        self.resonance_hits = min(4, self.resonance_hits + 1)
        if self.resonance_hits < 4 or encounter.clock < self.next_missile_tick:
            return
        self.resonance_hits = 0
        self.next_missile_tick = encounter.clock + MECH_MISSILE_INTERVAL
        credit = attack_credit(actor.player, actor.player.character)
        for offset, color in ((-7, (55, 205, 255)), (7, (255, 65, 75))):
            encounter.mech_missiles.append(MechMissile(
                self.x - self.facing * 8, self.y - 70 + offset, self.facing,
                encounter.clock, credit, color, owner_slot=actor.slot))
        encounter.effect('evac_rocket', (self.x, self.y - 70), (55, 205, 255))

    def start_ram(self, actor, encounter):
        if self.ram_cd > 0 or self.ram_ticks > 0:
            return False
        dx, _ = actor.movement()
        self.ram_dir = dx or actor.facing
        actor.facing = self.ram_dir
        self.ram_ticks = MECH_RAM_TICKS
        self.ram_cd = MECH_RAM_COOLDOWN
        self.ram_hit_ids.clear()
        actor.safe_until = max(actor.safe_until, encounter.clock + MECH_RAM_TICKS + MECH_RAM_GRACE_TICKS)
        _, _, glow = mech_palette(self.pilot_character)
        encounter.effect('evac_wave', (self.x, self.y - 36), glow)
        return True

    def start_stomp(self, actor, encounter):
        self.stomping = True
        self.hovering = False
        self.stomp_hit_ids.clear()
        actor.vy = MECH_STOMP_VY
        actor.jump_buffer = 0
        actor.safe_until = max(actor.safe_until, encounter.clock + 2)

    def trigger_stomp_impact(self, actor, encounter):
        """Seismic Stomp landing: crater the ground, shatter terrain & bullets, crush enemies!"""
        self.stomping = False
        clock = encounter.clock
        # Stomp is an offensive skill: grant brief impact invulnerability so landing on enemies never hurts the mech.
        actor.safe_until = max(actor.safe_until, clock + MECH_STOMP_GRACE_TICKS)
        point = (self.x, self.y - 6)
        _, accent, glow = mech_palette(self.pilot_character)
        encounter.effect('evac_blast', point, accent, heavy=True)
        encounter.destructible_terrain.shockwaves.append(
            [self.x, self.y - 4, 185.0, accent, clock, 26, 'stomp']
        )
        encounter.destructible_terrain._spawn_debris(self.x, self.y - 4, 12, (196, 152, 92), clock, speed_scale=1.25)
        # Clear nearby enemy bullets
        encounter.shots[:] = [s for s in encounter.shots if math.dist(point, s[:2]) > 95]
        # Damage nearby enemies (avoid double-hitting targets already crushed mid-dive)
        credit = attack_credit(actor.player, actor.player.character)
        for kind, target, box in actor.enemy_targets(self.x, 150):
            tid = id(target)
            if tid in self.stomp_hit_ids:
                continue
            pt = near_point(box, point)
            if math.dist(point, pt) <= 110:
                self.stomp_hit_ids.add(tid)
                actor.apply_shot_hit(kind, target, box, pt, MECH_STOMP_DAMAGE, accent,
                                     actor.player.character, credit=credit)
        self.stomp_hit_ids.clear()
        # Shatter surrounding destructible map objects
        encounter.destructible_terrain.damage_area(
            encounter, point, 100.0, 8.0, carve_ground=True, clock=clock)

    def fire_autocannon(self, actor, encounter, aim, now):
        """Fire twin heavy plasma autocannon bolts with splash terrain damage."""
        clock = encounter.clock
        if clock - self.last_shot_tick < MECH_FIRE_COOLDOWN_TICKS:
            return False
        self.last_shot_tick = clock
        self.barrel_toggle ^= 1
        ax, ay = aim
        length = math.hypot(ax, ay) or 1.0
        ax, ay = ax / length, ay / length
        shoulder_x = self.x + self.facing * (28.0 if self.variant == 'dualcore' else 12.0)
        crouching = getattr(actor, 'crouching', False) and actor.grounded and self.ram_ticks <= 0
        shoulder_y = self.y - ((42.0 if crouching else 61.0) if self.variant == 'dualcore' else (36.5 if crouching else 55.5))
        muzzle = (shoulder_x + ax * 33.0, shoulder_y + ay * 33.0)
        bearing = math.degrees(math.atan2(ax, -ay))
        _, accent, glow = mech_palette(self.pilot_character)
        if self.variant == 'dualcore':
            accent, glow = (255, 65, 75), (55, 205, 255)
        credit = attack_credit(actor.player, actor.player.character)

        dualcore_colors = ((55, 205, 255), (255, 65, 75)) if self.barrel_toggle else ((255, 65, 75), (55, 205, 255))
        for idx, spread_deg in enumerate((-2.6, 2.6)):
            shot = Bullet(*muzzle, config.WEAPON_DEFS['rifle'], 'rifle',
                          actor.player.character, angle=bearing + spread_deg)
            shot.speed = 13.0
            shot.damage = 1.5
            shot.radius = 8
            shot.color = dualcore_colors[idx] if self.variant == 'dualcore' else glow
            shot.mech_heavy = True
            if self.variant == 'dualcore':
                shot.mech_style = 'dualcore'
                shot.mech_resonance = self
            shot.combat_credit = credit
            shot.spawn_time = now
            shot.max_lifetime = 1400
            actor.bullets.append(shot)

        encounter.effect('shoot_shotgun', muzzle)
        encounter.effect('shell_eject', (shoulder_x, shoulder_y - 4), heavy=self.facing > 0)
        return True

    def rail_cooldown_ticks(self):
        return DUALCORE_RAIL_COOLDOWN if self.variant == 'dualcore' else MECH_RAIL_COOLDOWN

    def quake_cooldown_ticks(self):
        return DUALCORE_FLIGHT_COOLDOWN if self.variant == 'dualcore' else MECH_QUAKE_COOLDOWN

    def rail_status(self, clock):
        """Return (ready_count, next_ready_tick) for Skill 1 (U)."""
        if self.variant == 'dualcore':
            ready_count = sum(1 for t in self.rail_charges_ready if t <= clock)
            return ready_count, min(self.rail_charges_ready)
        return (1 if self.rail_ready <= clock else 0), self.rail_ready

    def cast_railcannon(self, actor, encounter):
        """Skill 1 (U): Titan Siege Railcannon (long beam) / Dual-Core Short Laser (3 independent charges)."""
        clock = encounter.clock
        is_dualcore = self.variant == 'dualcore'
        if is_dualcore:
            open_idx = next((i for i, t in enumerate(self.rail_charges_ready) if t <= clock), None)
            if open_idx is None:
                return False
            self.rail_charges_ready[open_idx] = clock + self.rail_cooldown_ticks()
            self.rail_ready = min(self.rail_charges_ready)
        else:
            if clock < self.rail_ready:
                return False
            self.rail_ready = clock + self.rail_cooldown_ticks()
        ax, ay = actor.aim_direction()
        length = math.hypot(ax, ay) or 1.0
        ax, ay = ax / length, ay / length
        crouching = getattr(actor, 'crouching', False) and actor.grounded and self.ram_ticks <= 0
        pivot_y = self.y - ((42.0 if crouching else 61.0) if is_dualcore else (36.5 if crouching else 55.5))
        pivot_x = self.x + self.facing * (28.0 if is_dualcore else 12.0)
        start = (pivot_x + ax * 33.0, pivot_y + ay * 33.0)
        beam_range = DUALCORE_RAIL_RANGE if is_dualcore else 680.0
        end = (start[0] + ax * beam_range, start[1] + ay * beam_range)
        _, accent, glow = mech_palette(self.pilot_character)
        if is_dualcore:
            accent, glow = (255, 65, 75), (55, 205, 255)
        credit = attack_credit(actor.player, actor.player.character)

        beam = [start[0], start[1], end[0], end[1], glow, clock, 20 if is_dualcore else 32]
        if is_dualcore:
            beam.append('dualcore')
        encounter.destructible_terrain.rail_beams.append(beam)
        encounter.effect('evac_blast', start, glow, heavy=True)
        if is_dualcore:
            encounter.effect('evac_wave', start, accent, heavy=True)
        encounter.effect('laser', start)

        # Piercing damage to enemies along the beam
        search_reach = (beam_range / 2.0 + 80.0) if is_dualcore else 420.0
        for kind, target, box in actor.enemy_targets((start[0] + end[0]) / 2, search_reach):
            seg = box.inflate(34, 34).clipline(start, end)
            if seg:
                actor.apply_shot_hit(kind, target, box, seg[0], 5.5, glow,
                                     actor.player.character, credit=credit)
        # Shatter destructible map objects along the beam
        encounter.destructible_terrain.damage_beam(encounter, start, end, 14.0, clock=clock)
        # Recoil pushback
        actor.vx = -ax * (65.0 if is_dualcore else 140.0)
        return True

    def cast_seismic_overdrive(self, actor, encounter):
        """Skill 2 (I): Seismic Overdrive — massive 360° EMP & terrain-shattering shockwave!"""
        clock = encounter.clock
        if clock < self.quake_ready:
            return False
        self.quake_ready = clock + self.quake_cooldown_ticks()
        if self.variant == 'dualcore':
            self.flight_until = clock + MECH_FLIGHT_TICKS
            self.stomping = False
            self.ram_ticks = 0
            actor.y -= 8.0
            actor.vy = 0.0
            actor.grounded = False
            encounter.effect('evac_boss_phase', (self.x, self.y - 40), (55, 205, 255), heavy=True)
            return True
        point = (self.x, self.y - 10)
        _, accent, glow = mech_palette(self.pilot_character)
        credit = attack_credit(actor.player, actor.player.character)

        encounter.effect('evac_boss_phase', (self.x, self.y - 26), accent, heavy=True)
        encounter.effect('evac_canister_blast', point, accent, heavy=True, element='fire')
        encounter.destructible_terrain.shockwaves.append(
            [point[0], point[1] + 6, 285.0, accent, clock, 36, 'quake']
        )
        encounter.destructible_terrain._spawn_debris(self.x, self.y - 4, 20, (235, 168, 76), clock, speed_scale=1.55)
        # Wipe nearby enemy shots in a moderate radius
        encounter.shots[:] = [s for s in encounter.shots if math.dist(point, s[:2]) > 180]
        # Damage & briefly stun enemies in radius
        for kind, target, box in actor.enemy_targets(point[0], 220):
            pt = near_point(box, point)
            if math.dist(point, pt) <= 175:
                actor.apply_shot_hit(kind, target, box, pt, 4.5, accent,
                                     actor.player.character, credit=credit)
                if kind == 'unit' and target['kind'] != 'boss':
                    target['frozen_until'] = max(target['frozen_until'], clock + 45)
        # Shatter surrounding destructible map objects
        encounter.destructible_terrain.damage_area(
            encounter, point, 165.0, 14.0, carve_ground=True, clock=clock)
        return True

    def take_hit(self, actor, encounter, point):
        """Absorb a hit with mech armor plates; explode & eject if depleted."""
        self.armor = max(0, self.armor - 1)
        self.hurt_blink_until = encounter.clock + MECH_HURT_INVULN_TICKS
        actor.safe_until = max(actor.safe_until, self.hurt_blink_until)
        _, accent, glow = mech_palette(self.pilot_character)
        encounter.effect('evac_shield_block', point, glow, heavy=(self.armor == 0))
        # Retaliatory energy pulse clears immediate point-blank bullets
        encounter.shots[:] = [s for s in encounter.shots if math.dist(point, s[:2]) > 95]
        if self.armor <= 0:
            self.eject(actor, encounter, explode=True)

    def snapshot(self):
        return {
            'id': self.id,
            'variant': self.variant,
            'x': round(self.x, 1),
            'y': round(self.y, 1),
            'drop_y': round(self.drop_y, 1),
            'state': self.state,
            'facing': self.facing,
            'pilot_slot': self.pilot_slot,
            'pilot_character': self.pilot_character,
            'boarding_slot': self.boarding_slot,
            'boarding_since': self.boarding_since,
            'armor': self.armor,
            'max_armor': self.max_armor,
            'energy_remaining': self.energy_remaining,
            'energy_until': self.energy_until,
            'last_shot_tick': self.last_shot_tick,
            'next_missile_tick': self.next_missile_tick,
            'resonance_hits': self.resonance_hits,
            'rail_ready': self.rail_ready,
            'rail_charges_ready': list(self.rail_charges_ready),
            'quake_ready': self.quake_ready,
            'flight_until': self.flight_until,
            'ram_ticks': self.ram_ticks,
            'stomping': self.stomping,
            'hovering': self.hovering,
            'transform_tick': self.transform_tick,
            'hurt_blink_until': self.hurt_blink_until,
        }

    def load_snapshot(self, data):
        for key in ('variant', 'x', 'y', 'drop_y', 'state', 'facing', 'pilot_slot', 'pilot_character',
                    'boarding_slot', 'boarding_since', 'armor', 'max_armor', 'energy_remaining',
                    'energy_until', 'last_shot_tick', 'next_missile_tick', 'resonance_hits', 'rail_ready',
                    'rail_charges_ready', 'quake_ready', 'flight_until', 'ram_ticks',
                    'stomping', 'hovering', 'transform_tick', 'hurt_blink_until'):
            if key in data:
                setattr(self, key, list(data[key]) if key == 'rail_charges_ready' else data[key])


def spawn_stage_mechs(stage, terrain, length):
    """Create 3 well-paced Titan Mechs per stage so players encounter them more often."""
    early_x = 1040 if stage < 3 else 1160
    mid_x = max(early_x + 1500, int(length * 0.44))
    late_x = max(mid_x + 1500, min(length - 1650, int(length * 0.72)))
    spots = (early_x, mid_x, late_x)
    return [TitanMech(i, x, terrain.floor_y(x), random.choice(('titan', 'dualcore'))) for i, x in enumerate(spots)]


def summon_mech(encounter, x, facing=1):
    """Orbital-drop an additional Titan Mech ahead of the caller (multiple mechs may coexist)."""
    drop_x = max(80.0, min(encounter.length - 120.0, float(x) + facing * 72.0))
    floor_y = float(encounter.destructible_terrain.floor_y(drop_x))
    next_id = max((m.id for m in encounter.mechs), default=-1) + 1
    mech = TitanMech(next_id, drop_x, floor_y, random.choice(('titan', 'dualcore')))
    mech.state = 'dropping'
    mech.drop_y = -90.0
    encounter.mechs.append(mech)
    encounter.effect('evac_alarm', (drop_x, 80), (112, 238, 255))
    return mech
