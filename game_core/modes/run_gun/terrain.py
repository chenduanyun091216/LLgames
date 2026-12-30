"""Walkable ground profiles and elevated routes for the side-scrolling campaign."""
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
import math

import pygame

from .stage import CHAPTERS, DECK_PROPS, RESCUE_BERTHS, STAGES, UPPER_DECKS
from .terrain_features import build_stage_features


# Winch loads, tidal floats, ice ferries and counterweight lifts are deterministic
# in room time so clients can ride and draw them without sending extra positions.
MOVERS = (
    ((845, 320, 50, 0, 90, 55), (7100, 345, 154, 21, 119, 92), (11380, 341, 0, 85, 103, 88)),
    ((874, 333, 0, 62, 92, 60), (7600, 347, 0, 83, 134, 64), (9910, 332, 190, 13, 106, 84)),
    ((845, 320, 50, 0, 90, 55), (7380, 372, 144, 40, 113, 91), (12400, 354, 0, 77, 108, 70)),
    ((805, 371, 64, 55, 117, 80), (5510, 362, 138, 24, 121, 78), (11020, 349, 0, 79, 128, 77)),
    ((860, 387, 120, 21, 107, 86), (5920, 352, 154, 40, 108, 73), (11780, 356, 174, 19, 121, 92)),
    ((835, 367, 135, 0, 125, 75), (5100, 364, 165, 0, 128, 70), (11300, 347, 0, 76, 124, 67)),
    ((845, 351, 0, 89, 104, 74), (5540, 336, 0, 100, 115, 71), (11980, 319, 38, 103, 109, 70)),
    ((930, 368, 48, 62, 120, 70), (6870, 334, 150, 44, 101, 96), (12940, 351, 0, 75, 126, 81)),
    ((665, 370, 120, 20, 111, 93), (6060, 357, 0, 83, 112, 79), (12290, 345, 132, 30, 114, 87)),
    ((897, 350, 0, 90, 115, 79), (6650, 356, 165, 18, 125, 84), (13050, 342, 0, 95, 104, 76)),
    ((920, 355, 115, 32, 116, 82), (7060, 340, 145, 36, 112, 86), (13110, 348, 0, 86, 118, 78)),
    ((950, 348, 130, 28, 120, 76), (7400, 336, 165, 24, 114, 80), (13670, 340, 60, 92, 116, 74)),
)


@lru_cache(maxsize=16)
def moving_decks(stage, tick):
    return tuple(pygame.Rect(x + round(ax * math.sin(tick / rate)), y + round(ay * math.sin(tick / rate)), w, 18)
                 for x, y, ax, ay, w, rate in MOVERS[stage])


# Pairs in thousandths of a sector give each location its own horizontal scale.
# Repeated heights are level footing, and the intervening slopes are fully walkable.
PROFILES = {
    'cantilever': ((0, 452), (85, 397), (170, 397), (320, 480), (376, 480), (504, 505),
                   (625, 505), (712, 454), (795, 454), (880, 410), (950, 410), (1000, 452)),
    'cascade': ((0, 452), (82, 388), (167, 388), (218, 421), (290, 421), (344, 467),
                (420, 467), (483, 505), (641, 505), (719, 454), (793, 454), (875, 410), (933, 410), (1000, 452)),
    'hull': ((0, 452), (110, 452), (220, 402), (370, 402), (480, 474), (690, 474), (870, 422), (1000, 452)),
    'hold': ((0, 452), (120, 482), (305, 482), (403, 443), (560, 443), (632, 496), (803, 496), (1000, 452)),
    'truss': ((0, 452), (105, 452), (180, 473), (430, 473), (535, 402), (666, 402), (787, 478), (905, 478), (1000, 452)),
    'slip': ((0, 452), (150, 407), (225, 407), (435, 500), (605, 500), (740, 434), (860, 434), (1000, 452)),
    'gantry': ((0, 452), (85, 422), (230, 422), (295, 480), (530, 480), (640, 410), (782, 410), (895, 468), (1000, 452)),
    'culvert': ((0, 452), (95, 413), (185, 413), (292, 493), (525, 493), (650, 418), (705, 418), (845, 480), (1000, 452)),
    'reef': ((0, 452), (100, 482), (230, 456), (310, 397), (415, 397), (545, 489), (665, 489), (810, 416), (1000, 452)),
    'rift': ((0, 452), (140, 394), (200, 394), (327, 465), (460, 500), (545, 500), (666, 436), (780, 400), (845, 400), (1000, 452)),
    'basin': ((0, 452), (100, 418), (195, 418), (328, 475), (435, 505), (650, 505), (820, 427), (920, 427), (1000, 452)),
    'ridge': ((0, 452), (110, 462), (215, 421), (320, 373), (405, 373), (495, 416), (625, 476), (720, 476), (847, 398), (1000, 452)),
    'grotto': ((0, 452), (75, 429), (160, 429), (285, 489), (420, 489), (520, 453), (588, 420), (705, 420), (850, 499), (1000, 452)),
    'freight': ((0, 452), (105, 462), (320, 462), (375, 487), (544, 487), (645, 442), (785, 442), (840, 478), (1000, 452)),
    'hopper': ((0, 452), (138, 442), (240, 442), (305, 493), (440, 493), (520, 454), (626, 454), (702, 496), (845, 496), (1000, 452)),
    'boiler': ((0, 452), (170, 465), (260, 465), (355, 420), (480, 420), (570, 483), (655, 483), (750, 430), (842, 430), (1000, 452)),
    'bastion': ((0, 452), (110, 412), (240, 412), (350, 466), (450, 493), (575, 493), (710, 423), (846, 423), (1000, 452)),
    'spiral': ((0, 452), (100, 481), (187, 481), (310, 426), (430, 426), (555, 379), (665, 379), (797, 437), (895, 437), (1000, 452)),
    'beacon': ((0, 452), (88, 481), (175, 481), (350, 410), (483, 410), (610, 371), (730, 371), (820, 415), (917, 415), (1000, 452)),
    'vent': ((0, 452), (105, 412), (196, 412), (326, 492), (458, 492), (538, 438),
             (626, 438), (751, 503), (842, 503), (927, 427), (1000, 452)),
    'sanctum': ((0, 452), (110, 429), (224, 429), (340, 481), (479, 481), (575, 413),
                (683, 413), (784, 484), (870, 484), (952, 438), (1000, 452)),
    'caisson': ((0, 452), (92, 467), (192, 467), (282, 418), (426, 418), (494, 459),
                (584, 492), (679, 492), (802, 405), (905, 405), (1000, 452)),
    'canopy': ((0, 452), (70, 405), (195, 405), (265, 488), (390, 488), (455, 376),
               (595, 376), (675, 466), (785, 466), (855, 412), (940, 412), (1000, 452)),
    'mycelia': ((0, 452), (95, 495), (210, 495), (315, 424), (415, 424), (520, 504),
                (645, 504), (745, 416), (835, 416), (925, 474), (1000, 452)),
    'skybridge': ((0, 452), (80, 392), (185, 392), (245, 370), (355, 370), (445, 496),
                  (575, 496), (655, 382), (770, 382), (845, 434), (935, 434), (1000, 452)),
    'citadel': ((0, 452), (90, 472), (180, 472), (260, 426), (380, 426), (460, 374),
                (610, 374), (690, 438), (795, 438), (875, 390), (945, 390), (1000, 452)),
    'jungle_canopy': ((0, 452), (90, 412), (200, 412), (290, 486), (415, 486), (505, 396),
                      (625, 396), (720, 472), (835, 472), (915, 418), (1000, 452)),
    'jungle_swamp': ((0, 452), (105, 486), (235, 486), (345, 426), (460, 426), (560, 498),
                     (695, 498), (795, 422), (890, 422), (1000, 452)),
    'desert_dune': ((0, 452), (115, 408), (225, 408), (340, 478), (475, 478), (585, 398),
                    (705, 398), (815, 484), (910, 484), (1000, 452)),
    'desert_ruin': ((0, 452), (95, 476), (210, 476), (310, 414), (445, 414), (545, 490),
                    (670, 490), (775, 408), (885, 408), (1000, 452)),
}

# A span can be a ship roof, pierced arch, rock shelf, gallery, or railway car.
# Crossings are longer over the lowest points. Climbing/descending at either end is optional.
SPANS = {
    'cantilever': ((55, 194, 328), (215, 386, 350), (410, 548, 318), (602, 737, 358), (802, 925, 302)),
    'cascade': ((75, 151, 305), (182, 284, 344), (317, 433, 372), (478, 621, 404),
                (676, 781, 346), (817, 917, 302)),
    'hull': ((24, 143, 345), (377, 611, 340), (675, 804, 316)),
    'hold': ((72, 282, 368), (361, 527, 300), (617, 857, 347)),
    'truss': ((140, 457, 343), (510, 634, 309), (753, 910, 368)),
    'slip': ((51, 154, 333), (329, 490, 397), (504, 676, 348), (744, 854, 297)),
    'gantry': ((92, 213, 340), (277, 455, 302), (572, 724, 354), (800, 940, 288)),
    'culvert': ((111, 268, 343), (275, 554, 338), (674, 851, 315)),
    'reef': ((147, 288, 359), (373, 465, 296), (535, 740, 386), (746, 872, 321)),
    'rift': ((95, 201, 315), (277, 425, 374), (488, 655, 341), (710, 821, 296)),
    'basin': ((136, 248, 319), (330, 512, 375), (567, 723, 354), (774, 913, 308)),
    'ridge': ((76, 172, 358), (246, 380, 297), (532, 737, 375), (765, 866, 309)),
    'grotto': ((178, 300, 348), (301, 480, 328), (536, 688, 303), (748, 895, 374)),
    'freight': ((41, 236, 355), (256, 423, 322), (455, 671, 364), (699, 922, 330)),
    'hopper': ((70, 246, 326), (291, 454, 369), (487, 637, 332), (667, 853, 375)),
    'boiler': ((50, 201, 342), (236, 410, 292), (477, 660, 362), (702, 875, 320)),
    'bastion': ((90, 231, 332), (270, 552, 350), (650, 825, 304)),
    'spiral': ((114, 268, 384), (285, 430, 337), (461, 627, 273), (717, 878, 317)),
    'beacon': ((55, 181, 393), (205, 352, 343), (386, 535, 295), (599, 739, 230), (803, 941, 292)),
    'vent': ((55, 178, 337), (258, 441, 367), (467, 613, 320), (728, 899, 360)),
    'sanctum': ((104, 232, 342), (296, 460, 371), (509, 658, 306), (690, 797, 277), (833, 948, 325)),
    'caisson': ((76, 223, 373), (252, 423, 318), (465, 613, 359), (675, 798, 298), (839, 947, 331)),
    'canopy': ((60, 195, 326), (255, 410, 376), (465, 610, 294), (665, 810, 358), (845, 955, 318)),
    'mycelia': ((85, 235, 382), (295, 445, 334), (505, 665, 392), (725, 875, 322)),
    'skybridge': ((70, 210, 308), (245, 380, 286), (435, 595, 368), (645, 795, 298), (835, 955, 342)),
    'citadel': ((75, 215, 374), (255, 405, 336), (455, 625, 288), (685, 825, 346), (860, 960, 304)),
    'jungle_canopy': ((65, 210, 326), (265, 430, 372), (485, 635, 310), (695, 845, 364), (870, 965, 324)),
    'jungle_swamp': ((80, 240, 376), (305, 465, 334), (525, 695, 384), (755, 905, 326)),
    'desert_dune': ((70, 225, 322), (285, 455, 368), (520, 680, 312), (745, 905, 366)),
    'desert_ruin': ((75, 225, 370), (280, 445, 322), (510, 675, 378), (735, 895, 318)),
}


@dataclass(frozen=True)
class Span:
    x: int
    y: int
    width: int
    style: str


PASSAGE_X = ((6360, 12150), (7140, 11410), (7750, 13350), (2310, 8960), (1990, 8880),
             (2290, 10350), (2180, 9000, 14580), (2520, 9510, 19800),
             (2740, 9790, 20490), (2960, 10170, 20980),
             (3090, 10400, 21550), (3260, 10790, 22450))
PASSAGE_WIDTHS = (146, 125, 160, 178, 155, 196, 147, 172, 158, 184, 166, 176)


class Terrain:
    def __init__(self, ground, spans, props, sections, transfer_ramps, barriers=(), *,
                 water_pools=(), pits=(), quicksands=(), crumbles=(), mushrooms=(), thorns=(),
                 mech_traps=(), fantasy_props=()):
        self.ground = tuple(ground)
        self.stations = tuple(x for x, _ in ground)
        self.min_floor_y = min(y for _, y in ground) if ground else 0
        self.spans = tuple(spans)
        self.props = tuple(props)
        self.sections = tuple(sections)
        self.barriers = tuple(barriers)
        self.water_pools = tuple(water_pools)
        self.pits = tuple(pits)
        self.quicksands = tuple(quicksands)
        self.crumbles = tuple(crumbles)
        self.mushrooms = tuple(mushrooms)
        self.thorns = tuple(thorns)
        self.mech_traps = tuple(mech_traps)
        self.fantasy_props = tuple(fantasy_props)
        self.ramps = list(transfer_ramps)
        self.decks = [pygame.Rect(s.x, s.y, s.width, 14) for s in spans]
        cutouts = sorted([(p.x0, p.x1) for p in self.pits]
                         + [(w.x0, w.x1) for w in self.water_pools]
                         + [(q.x0, q.x1) for q in self.quicksands])
        for (x, y), (end, top) in zip(ground, ground[1:]):
            if y == top:
                segs = [(x, end)]
                for cx0, cx1 in cutouts:
                    next_segs = []
                    for sx0, sx1 in segs:
                        if cx1 <= sx0 or cx0 >= sx1:
                            next_segs.append((sx0, sx1))
                        else:
                            if sx0 < cx0:
                                next_segs.append((sx0, cx0))
                            if cx1 < sx1:
                                next_segs.append((cx1, sx1))
                    segs = next_segs
                for sx0, sx1 in segs:
                    if sx1 > sx0:
                        self.decks.append(pygame.Rect(sx0, y, sx1 - sx0, 540 - y))
        for kind, x, y, w, h in props:
            if kind == 'crate':
                self.decks.append(pygame.Rect(x, y - h, w, 9))

    def pit_at(self, x):
        for p in self.pits:
            if p.x0 <= x <= p.x1:
                return p
        return None

    def water_at(self, x):
        for idx, w in enumerate(self.water_pools):
            if w.x0 <= x <= w.x1:
                return idx, w
        return None, None

    def quicksand_at(self, x):
        for q in self.quicksands:
            if q.x0 <= x <= q.x1:
                return q
        return None

    def visual_floor_y(self, x):
        """Floor height used for ground baking & player footing (carves out pits and natural curved water basins)."""
        if self.pit_at(x) is not None:
            return 575
        _, pool = self.water_at(x)
        if pool is not None:
            # Smooth natural concave lagoon basin (smoothstep bank + gentle organic bed undulation)
            bank = 44.0
            d_edge = min(x - pool.x0, pool.x1 - x)
            u = max(0.0, min(1.0, d_edge / bank))
            t = u * u * (3.0 - 2.0 * u)
            base = self.floor_y(x)
            bed = pool.bottom_y - round(3.0 * math.sin(x * 0.045) * t)
            return round(base + (bed - base) * t)
        qs = self.quicksand_at(x)
        if qs is not None:
            bank = 36.0
            d_edge = min(x - qs.x0, qs.x1 - x)
            u = max(0.0, min(1.0, d_edge / bank))
            t = u * u * (3.0 - 2.0 * u)
            base = self.floor_y(x)
            bed = min(534, qs.surface_y + qs.max_sink)
            return round(base + (bed - base) * t)
        return self.floor_y(x)

    def segment(self, x):
        i = max(0, min(len(self.ground) - 2, bisect_right(self.stations, x) - 1))
        return self.ground[i], self.ground[i + 1]

    def floor_y(self, x):
        (left, low), (right, high) = self.segment(x)
        return round(low + (high - low) * max(0, min(1, (x - left) / (right - left))))

    def ground_deck(self, x):
        (left, _), (right, _) = self.segment(x)
        return pygame.Rect(left, self.floor_y(x), right - left, 24)

    def ground_contact(self, start, end):
        x, y = start
        if end[1] < self.min_floor_y and y < self.min_floor_y:
            return None
        dx, dy = end[0] - x, end[1] - y
        if y > self.floor_y(x) + 1 or end[1] < self.floor_y(end[0]):
            return None
        # Side-view projectiles move only a few pixels each tick. Solve against the
        # surface crossed this step, including an endpoint at a ridge or valley.
        low, high = 0., 1.
        for _ in range(7):
            t = (low + high) / 2
            if y + dy * t >= self.floor_y(x + dx * t):
                high = t
            else:
                low = t
        return x + dx * high, self.floor_y(x + dx * high)


EARLY_GROUND = (
    ((0, 400), (475, 400), (560, 474), (1380, 474), (1500, 448), (1940, 474), (3570, 474),
     (3750, 450), (3950, 450), (4150, 474), (4760, 474), (5030, 438), (5350, 474)),
    ((0, 400), (320, 400), (540, 474), (1760, 474), (1960, 421), (2220, 421),
     (2520, 474), (5010, 474), (5240, 447), (5480, 474)),
    ((0, 400), (340, 400), (560, 474), (1200, 474), (1470, 438), (1720, 438),
     (1950, 474), (3370, 474), (3590, 444), (3780, 444), (4090, 474), (5290, 474)),
)


@lru_cache(maxsize=len(STAGES))
def build_terrain(stage):
    length = STAGES[stage][1]
    chapters = CHAPTERS[stage]
    authored = EARLY_GROUND[stage] if stage < 3 else ((0, 400), (235, 400))
    ground = dict(authored)
    min_profile_x = authored[-1][0] + (120 if stage >= 3 else 0)
    ground_end = length - 1750
    spans, props, sections, ramps = [], [], [], []
    for i, (start, _, style) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else ground_end
        sections.append((start, end if i + 1 < len(chapters) else length, style))
        for t, y in PROFILES[style]:
            x = start + (end - start) * t // 1000
            if x > min_profile_x:
                ground[x] = y
        for a, b, y in SPANS[style]:
            x, stop = start + (end - start) * a // 1000, start + (end - start) * b // 1000
            if stage < 3 and x < (6000, 7000, 7670)[stage]:
                continue
            spans.append(Span(x, y, stop - x, style))

    # Both the lower road and a long approach ramp meet the boss platform.
    ground.update({ground_end: 452, length - 1530: 474, length: 474})
    ground = sorted(ground.items())
    terrain = Terrain(ground, [], [], sections, [])
    procedural_spans = set(spans)

    if stage < 3:
        intro = ((0, 400, 475), (580, 345, 285), (970, 400, 420), (1510, 365, 340), (1950, 400, 555))
        if stage == 1:
            intro = ((0, 400, 475), (565, 326, 285), *intro[2:])
        if stage == 2:
            intro = ((0, 400, 475), (578, 346, 315), *intro[2:])
        legacy = (*intro, *UPPER_DECKS[stage])
        spans[:0] = [Span(x, y, w, next(style for a, b, style in sections if a <= x < b)) for x, y, w in legacy]
        props.extend(DECK_PROPS[stage])
        props.extend((('ladder', 710, 474, 38, 474 - intro[1][1]), ('ladder', 1750, 474, 38, 109)))
        if stage == 0:
            props.extend((('crate', 510, 474, 65, 47), ('crane', 140, 400, 190, 170)))
        elif stage == 1:
            props.extend((('lift', 385, 400, 82, 125), ('crane', 55, 400, 230, 210)))
        else:
            props.append(('tunnel', 40, 400, 245, 155))
        ramps.extend(((945, 452, 1175, 400), (1510, 465, 1780, 365)))
    for x, y in RESCUE_BERTHS[stage]:
        if stage < 3 and x < 8000:
            continue
        spans = [s for s in spans if s.x + s.width <= x - 76 or s.x > x + 76 or abs(y - s.y) >= 52]
        style = next(style for start, end, style in sections if start <= x < end)
        spans.append(Span(x - 85, y, 180, style))
        bottom = terrain.floor_y(x - 57 + 14)
        props.append(('ladder', x - 57, bottom, 28, bottom - y))
    barriers = []
    for x in PASSAGE_X[stage]:
        floor = terrain.floor_y(x)
        top = min(floor - 145, 309)
        width = PASSAGE_WIDTHS[stage]
        wall = pygame.Rect(x, top, width, max(floor + 35, terrain.floor_y(x + width) + 8) - top)
        barriers.append(wall)
        spans = [s for s in spans if s.x + s.width < x - 122 or s.x >= wall.right or s.y < top - 24]
        spans.extend((Span(x - 169, floor - 56, 85, 'step'),
                      Span(x - 85, top + 54, 76, 'step'), Span(x, top, width, 'parapet')))
        # A ladder is flush with each face, including the return journey on a lower route.
        for ladder_x in (x - 29, wall.right - 1):
            base = terrain.floor_y(ladder_x + 12)
            props.append(('ladder', ladder_x, base, 27, base - top))
    for s in spans:
        if s in procedural_spans:
            ladder_x = s.x + min(62, s.width // 3)
            bottom = terrain.floor_y(ladder_x + 15)
            props.append(('ladder', ladder_x, bottom, 30, bottom - s.y))
    spans.append(Span(length - 1130, 400, 1140, sections[-1][2]))
    # Two symmetric drop-through elevated platforms above the Boss arena for vertical combat.
    exit_x = length - 110
    boss_style = sections[-1][2]
    spans.append(Span(exit_x - 620, 316, 140, boss_style))
    spans.append(Span(exit_x - 350, 316, 140, boss_style))
    ramps.append((length - 1375, 474, length - 1090, 400))
    props.extend((('ladder', length - 1065, 474, 38, 74), ('lift', length - 160, 400, 120, 155)))
    base_terrain = Terrain(ground, spans, props, sections, ramps, barriers)
    water_pools, pits, quicksands, crumbles, mushrooms, thorns, mech_traps, fantasy_props = build_stage_features(
        stage, base_terrain, length)
    return Terrain(ground, spans, props, sections, ramps, barriers,
                   water_pools=water_pools, pits=pits, quicksands=quicksands,
                   crumbles=crumbles, mushrooms=mushrooms, thorns=thorns,
                   mech_traps=mech_traps, fantasy_props=fantasy_props)
