"""Campaign routes, their sectors and the population of each battlefield."""

from .sorties import STATIONS


STAGES = (
    ('港口货轮', 27800, (2320, 4680, 7100, 9900, 12480, 15250, 17200, 19700, 22200, 24700, 26700)),
    ('钻井平台', 29200, (2220, 4760, 7200, 9990, 12900, 15900, 18400, 20800, 23200, 25700, 28000)),
    ('海底隧道', 30600, (2150, 4870, 7450, 10300, 13300, 16200, 19000, 21500, 24000, 26500, 29400)),
    ('潮蚀船坞', 31800, (2450, 5200, 8100, 11000, 13700, 16700, 19800, 22300, 24800, 27400, 30100)),
    ('极光冰峡', 33400, (2600, 5400, 8300, 11400, 14600, 17600, 20700, 23200, 25800, 28200, 30700, 32500)),
    ('熔炉列车', 35200, (2700, 5800, 8900, 12100, 15300, 18400, 21800, 24200, 26700, 29200, 31700, 34000)),
    ('风暴灯塔', 37400, (2800, 5900, 9100, 12400, 15700, 19000, 23000, 25400, 27900, 30400, 32900, 35500)),
    ('地热裂谷', 39200, (2900, 6200, 9700, 12800, 16100, 19000, 21800, 24400, 27200, 30300, 33500, 36400)),
    ('珊瑚神殿', 41000, (3000, 6550, 10100, 13550, 16900, 19900, 22400, 25300, 28200, 31900, 35300, 38200)),
    ('深渊升降站', 43200, (3200, 7000, 10700, 14700, 18200, 21500, 24000, 26900, 29900, 33200, 36700, 40300)),
    ('荧光菌林', 45000, (3300, 7200, 11100, 15100, 18900, 22600, 25600, 28900, 32300, 35800, 39200, 42100)),
    ('云端浮岛', 46800, (3400, 7500, 11600, 15800, 19800, 23600, 26900, 30400, 34000, 37600, 41200, 44100)),
)

BRIEFINGS = (
    ('走甲板迎战盾钳卫，或下货舱救人取弹。', '启动绞盘，守到救援艇靠岸。'),
    ('跳上检修轨道车，撞穿下层封锁线。', '击败熔炉守卫，打开两只泄压阀。'),
    ('救出潜水员取得爆破弹，倒灌时登上高台。', '摧毁上下两枚阀芯，从防水门撤离。'),
    ('穿过断船的肋骨，从坞底或拱桥突围。', '突破潮蚀码头，夺回船坞出口。'),
    ('沿冰脊越过裂隙，也可下到冰川洞穴。', '穿过极光观测站，打开冰峡出口。'),
    ('在炉车车顶和车轮旁的检修路间切换。', '穿过装甲列车，夺回牵引机组。'),
    ('沿悬桥穿过海崖，逐层攀登信号塔。', '点亮风暴灯塔，照出通往地热裂谷的航线。'),
    ('沿玄武岩栈道前进，在蒸汽喷发间隙过桥。', '击败熔甲龙虾，关闭两只地热阀。'),
    ('穿过珊瑚拱廊，寻找沉在回廊内的潮纹。', '击败潮印大蛇，打碎高低两枚潮印。'),
    ('沿竖井检修廊深入，夺回撤离舱发射台。', '击败深渊盾鱼，呼叫撤离舱完成总撤离。'),
    ('踏过荧光巨伞与丛林藤桥，游过深潭、焚毁荆棘突围。', '击败沧龙潜王，关闭两只排风阀。'),
    ('跃上晴空浮岛与风蚀砂岩断桥，直抵云巅停机坪。', '击败天穹粽皇，呼叫空运艇完成终极撤离。'),
)

CARGO_X, CARGO_FLOOR = 3290, 474

RESCUE_BERTHS = (
    ((645, 474), (4070, 337), (22370, 355)), ((675, 326), (4860, 474), (23160, 336)),
    ((1070, 400), (5190, 340), (25200, 345)),
    ((1510, 345), (8250, 310), (16680, 355), (26330, 350)),
    ((1350, 350), (9060, 310), (17780, 356), (27420, 329)),
    ((1580, 338), (9680, 320), (18400, 348), (29300, 350)),
    ((1460, 335), (10180, 305), (19600, 350), (30950, 345)),
    ((1740, 350), (8360, 326), (18650, 352), (30950, 336)),
    ((1790, 330), (9180, 340), (20210, 355), (33060, 329)),
    ((1940, 350), (9550, 337), (21730, 355), (34300, 340)),
    ((2100, 345), (10300, 330), (21800, 350), (35500, 336)),
    ((2200, 340), (10800, 325), (22600, 345), (36900, 332)),
)

# Named rescues match the berths above. Later routes give missed crew another chance to join.
CREW_RECRUITS = (
    ('water', 'ice', None),
    ('fire', None, None),
    ('radiation', 'water', None),
    ('radiation', None, None, None),
    ('ice', None, None, None),
    ('fire', None, None, None),
    ('water', 'ice', 'fire', 'radiation'),
    ('fire', 'radiation', None, None),
    ('water', 'ice', None, None),
    ('radiation', 'water', 'ice', 'fire'),
    ('water', 'ice', None, None),
    ('fire', 'radiation', 'water', 'ice'),
)

WEAPON_PICKUPS = (
    (('rifle', 915), ('shotgun', 2850), ('sniper', 6400), ('rifle', 12400), ('shotgun', 18600), ('rifle', 26450)),
    (('rifle', 640), ('shotgun', 935), ('sniper', 6200), ('rifle', 12800), ('sniper', 19200), ('rifle', 27850)),
    (('rifle', 720), ('sniper', 1450), ('shotgun', 5800), ('rifle', 13200), ('shotgun', 19800), ('rifle', 29250)),
    (('rifle', 760), ('shotgun', 2400), ('sniper', 6100), ('rifle', 13600), ('sniper', 20600), ('rifle', 30450)),
    (('rifle', 740), ('shotgun', 1950), ('sniper', 6300), ('rifle', 14000), ('shotgun', 21400), ('rifle', 32050)),
    (('rifle', 680), ('sniper', 1240), ('shotgun', 5900), ('rifle', 14400), ('sniper', 22200), ('rifle', 33850)),
    (('rifle', 820), ('shotgun', 2260), ('sniper', 6830), ('rifle', 14800), ('shotgun', 23400), ('rifle', 36050)),
    (('rifle', 690), ('shotgun', 1750), ('sniper', 6180), ('rifle', 15200), ('sniper', 24800), ('rifle', 37850)),
    (('rifle', 680), ('shotgun', 2430), ('sniper', 6800), ('rifle', 15600), ('shotgun', 25200), ('rifle', 39650)),
    (('rifle', 730), ('shotgun', 1890), ('sniper', 4950), ('rifle', 16000), ('sniper', 26000), ('rifle', 41850)),
    (('rifle', 780), ('shotgun', 2150), ('sniper', 5400), ('rifle', 16400), ('shotgun', 27200), ('rifle', 43650)),
    (('rifle', 800), ('shotgun', 2350), ('sniper', 5800), ('rifle', 16800), ('sniper', 28400), ('rifle', 45450)),
)

# Upper routes and low decks are laid out separately. Heights and gaps leave
# room for a full jump, and ladders give the longer drops a route back up.
UPPER_DECKS = (
    ((2470, 396, 380), (2900, 343, 264), (3220, 379, 318),
     (3610, 326, 312), (3980, 337, 267), (4320, 397, 300),
     (4690, 348, 248), (4995, 383, 332), (5380, 407, 238), (5680, 379, 268)),
    ((2470, 403, 280), (2810, 351, 210), (3080, 296, 228),
     (3365, 365, 216), (3650, 406, 284), (4000, 346, 424),
     (4490, 310, 208), (4770, 365, 270), (5120, 398, 264),
     (5450, 330, 354), (5870, 377, 285), (6220, 400, 420), (6700, 365, 248)),
    ((2470, 391, 220), (2745, 338, 280), (3090, 294, 236),
     (3390, 341, 385), (3840, 383, 270), (4175, 332, 329),
     (4565, 288, 425), (5055, 340, 231), (5350, 386, 325),
     (5740, 333, 432), (6240, 383, 316), (6620, 326, 250),
     (6950, 380, 248), (7260, 348, 340)),
)

DECK_PROPS = (
    (('ladder', 2795, 474, 38, 78), ('ladder', 3420, 474, 38, 95),
     ('crane', 3690, 326, 205, 156), ('ladder', 4890, 474, 38, 126),
     ('crate', 4440, 474, 74, 53), ('crane', 5560, 407, 165, 136)),
    (('lift', 2510, 403, 160, 182), ('ladder', 2900, 474, 38, 123),
     ('crane', 3400, 365, 220, 178), ('ladder', 4050, 474, 38, 128),
     ('lift', 4530, 310, 120, 185), ('ladder', 5220, 474, 38, 76),
     ('crane', 5900, 377, 180, 163), ('ladder', 6500, 474, 38, 74)),
    (('tunnel', 2490, 474, 263, 170), ('ladder', 2760, 474, 38, 136),
     ('tunnel', 3650, 474, 260, 145), ('ladder', 3990, 474, 38, 91),
     ('tunnel', 4770, 474, 285, 195), ('ladder', 5140, 474, 38, 134),
     ('tunnel', 6010, 474, 250, 195), ('ladder', 6320, 474, 38, 91),
     ('ladder', 7340, 474, 38, 126)),
)

ENEMIES = (
    (('turret', 465), ('bulwark', 755), ('mortar', 1310), ('jelly', 1980),
     ('sentry', 2770), ('jelly', 3050), ('turret', 3830), ('jelly', 4230),
     ('bulwark', 4560), ('mortar', 4815), ('sentry', 5500), ('jelly', 5840)),
    (('sentry', 420), ('mortar', 778), ('jelly', 1140), ('bulwark', 1680), ('turret', 2220),
     ('turret', 2670), ('bulwark', 2960), ('mortar', 3240), ('jelly', 3710),
     ('sentry', 4130), ('turret', 4630), ('sentry', 5030), ('jelly', 5560),
     ('turret', 6100), ('sentry', 6480), ('jelly', 6810)),
    (('jelly', 429), ('bulwark', 768), ('turret', 1210), ('jelly', 1715), ('mortar', 2080),
     ('jelly', 2590), ('sentry', 2920), ('mortar', 3220), ('jelly', 3590),
     ('sentry', 4030), ('jelly', 4440), ('turret', 4810), ('jelly', 5260),
     ('bulwark', 5510), ('turret', 5960), ('jelly', 6390), ('mortar', 7080), ('jelly', 7520)),
)

CRABS = (
    (330, 1150, 1660, 2160, 2600, 3505, 4450, 5080, 5700),
    (330, 1150, 1660, 2240, 2780, 3590, 4290, 5340, 5880, 6620),
    (330, 1150, 1660, 2160, 2930, 3590, 4250, 4920, 5680, 6510, 7260),
)

HAZARDS = ((), (('steam', 3140), ('steam', 4660), ('steam', 5700)), ())

CANISTERS = (((1080, 400), (3120, 474), (6480, 400)),
             ((725, 326), (3065, 474), (5410, 474), (7390, 400)),
             ((1180, 400), (3570, 341), (4820, 474), (7920, 400)))

CHAPTERS = (
    ((0, '登船舷梯', 'hull'), (2460, '下层货舱', 'hold'), (5440, '集装箱吊桥', 'truss'),
     (8310, '船腹龙骨', 'hold'), (11400, '断裂艏楼', 'slip'), (14600, '船尾起重井', 'gantry'),
     (16650, '双壳压舱舱', 'basin'), (21600, '转运吊臂桥', 'cantilever')),
    ((0, '外侧栈桥', 'gantry'), (2470, '蒸汽轨道', 'truss'), (5340, '冷凝池', 'culvert'),
     (8670, '燃烧塔桥', 'gantry'), (12080, '泵站管廊', 'hold'), (15700, '泄压阀区', 'truss'),
     (18150, '落差排水井', 'cascade'), (23000, '防火隔离列', 'boiler')),
    ((0, '检修入口', 'culvert'), (2470, '潮汐井', 'reef'), (5650, '防洪拱廊', 'culvert'),
     (8670, '倒灌裂谷', 'rift'), (12200, '珊瑚暗河', 'reef'), (16350, '深水闸室', 'bastion'),
     (18750, '沉降式水渠', 'cascade'), (24100, '排海斜井', 'spiral')),
    ((0, '搁浅船首', 'slip'), (2960, '桁架船台', 'truss'), (6040, '干船坞底', 'basin'),
     (9980, '沉船肋骨', 'hull'), (14000, '潮蚀拱桥', 'bastion'), (17540, '排水闸坝', 'culvert'),
     (19650, '双舰断桥', 'cantilever'), (25000, '潮穴溢洪口', 'cascade')),
    ((0, '蓝冰裂谷', 'rift'), (3220, '极光冰脊', 'ridge'), (6720, '雪桥洞穴', 'grotto'),
     (10480, '断冰瀑布', 'rift'), (14450, '风蚀石柱', 'reef'), (18420, '冰峰观测站', 'ridge'),
     (20650, '冰瀑阶地', 'cascade'), (26400, '雪崩避难廊', 'grotto')),
    ((0, '装甲货车', 'freight'), (3020, '制动客桥', 'truss'), (6640, '翻斗煤车', 'hopper'),
     (10520, '双层熔炉', 'boiler'), (14500, '重载车组', 'freight'), (18700, '牵引机车', 'boiler'),
     (21650, '断轨转盘', 'cantilever'), (28100, '装甲押运车', 'hopper')),
    ((0, '迎风海崖', 'bastion'), (3100, '断裂悬桥', 'truss'), (6880, '塔基环廊', 'spiral'),
     (10900, '暴风崖穴', 'grotto'), (15100, '旋梯塔身', 'spiral'), (20100, '灯室穹顶', 'beacon'),
     (23050, '悬索观测廊', 'cantilever'), (30200, '雷暴指挥塔', 'spiral')),
    ((0, '玄武岩栈道', 'vent'), (3500, '热泉管桥', 'gantry'), (7600, '蒸汽断层', 'vent'),
     (12120, '沉降泵井', 'cascade'), (16900, '地热回流巷', 'vent'), (21400, '冷凝水槽', 'culvert'),
     (26500, '蓄压炉室', 'boiler'), (32600, '裂谷总闸', 'vent')),
    ((0, '珊瑚外庭', 'reef'), (3950, '覆潮拱廊', 'sanctum'), (8450, '沉沙古道', 'desert_ruin'),
     (13400, '风蚀石阶', 'desert_dune'), (18000, '回声柱厅', 'sanctum'), (22600, '流沙回廊', 'desert_ruin'),
     (28500, '护殿水道', 'culvert'), (34400, '潮印祭台', 'sanctum')),
    ((0, '深潜驳接桥', 'truss'), (4000, '压力隔舱', 'caisson'), (8700, '悬吊货轨', 'cantilever'),
     (14000, '配重横井', 'caisson'), (18600, '回收机库', 'gantry'), (23900, '深压观测廊', 'caisson'),
     (29700, '备用通风井', 'cascade'), (35700, '撤离舱发射台', 'caisson')),
    ((0, '菌林入口', 'canopy'), (4200, '藤蔓湿地', 'jungle_swamp'), (9100, '古树菌廊', 'jungle_canopy'),
     (14400, '菌丝悬桥', 'mycelia'), (19400, '深潭荆棘', 'jungle_swamp'), (24700, '巨伞高台', 'canopy'),
     (30600, '苔藓遗迹', 'jungle_canopy'), (36800, '排风总口', 'canopy')),
    ((0, '云港栈桥', 'skybridge'), (4400, '风蚀浮台', 'desert_dune'), (9500, '悬空拱桥', 'cantilever'),
     (14900, '晴空阶地', 'skybridge'), (20100, '沙岩遗廊', 'desert_ruin'), (25800, '云瀑悬桥', 'skybridge'),
     (31900, '天穹塔群', 'beacon'), (38400, '云巅停机坪', 'citadel')),
)
SECTORS = tuple(tuple((x, label) for x, label, _ in route) for route in CHAPTERS)

# Each later sector gets a deliberate mixture of ground pressure and elevated fire.
# Positions are offsets within a sector, so an encounter stays with its architecture.
FORMATIONS = {
    'cantilever': ('skimmer', 'mortar', 'sniper', 'bulwark', 'hanger', 'sapper'),
    'cascade': ('burrower', 'roller', 'splitter', 'prism', 'jelly', 'mortar'),
    'hull': ('sentry', 'skimmer', 'mortar', 'bulwark', 'jelly', 'heavy'),
    'hold': ('sapper', 'bulwark', 'roller', 'mortar', 'burrower', 'hanger'),
    'truss': ('mortar', 'hanger', 'turret', 'bulwark', 'sniper', 'sapper'),
    'slip': ('burrower', 'sentry', 'roller', 'skimmer', 'burrower', 'heavy'),
    'gantry': ('skimmer', 'turret', 'sapper', 'sniper', 'bulwark', 'prism'),
    'culvert': ('jelly', 'prism', 'hanger', 'burrower', 'splitter', 'bulwark'),
    'reef': ('splitter', 'skimmer', 'prism', 'burrower', 'jelly', 'heavy'),
    'rift': ('skimmer', 'hanger', 'burrower', 'splitter', 'sniper', 'skimmer'),
    'bastion': ('mortar', 'bulwark', 'sniper', 'sapper', 'roller', 'heavy'),
    'basin': ('burrower', 'roller', 'bulwark', 'splitter', 'prism', 'sapper'),
    'ridge': ('prism', 'hanger', 'turret', 'sniper', 'burrower', 'heavy'),
    'grotto': ('burrower', 'hanger', 'splitter', 'sapper', 'roller', 'mortar'),
    'freight': ('sapper', 'roller', 'bulwark', 'sniper', 'turret', 'heavy'),
    'hopper': ('burrower', 'sapper', 'roller', 'bulwark', 'prism', 'skimmer'),
    'boiler': ('sapper', 'turret', 'hanger', 'mortar', 'sniper', 'heavy'),
    'spiral': ('prism', 'hanger', 'sniper', 'burrower', 'bulwark', 'splitter'),
    'beacon': ('skimmer', 'sniper', 'hanger', 'mortar', 'bulwark', 'heavy'),
    'vent': ('sapper', 'roller', 'burrower', 'turret', 'hanger', 'heavy'),
    'sanctum': ('prism', 'splitter', 'hanger', 'burrower', 'sniper', 'heavy'),
    'caisson': ('sentry', 'sniper', 'hanger', 'bulwark', 'roller', 'heavy'),
    'canopy': ('burrower', 'hanger', 'splitter', 'jelly', 'sniper', 'heavy'),
    'mycelia': ('splitter', 'burrower', 'sapper', 'hanger', 'roller', 'heavy'),
    'skybridge': ('hanger', 'sniper', 'turret', 'splitter', 'bulwark', 'heavy'),
    'citadel': ('prism', 'hanger', 'bulwark', 'sniper', 'roller', 'heavy'),
    'jungle_canopy': ('burrower', 'hanger', 'spitter', 'splitter', 'sniper', 'heavy'),
    'jungle_swamp': ('burrower', 'jelly', 'sapper', 'rusher', 'roller', 'heavy'),
    'desert_dune': ('roller', 'burrower', 'sniper', 'skimmer', 'sapper', 'heavy'),
    'desert_ruin': ('prism', 'bulwark', 'burrower', 'roller', 'sniper', 'heavy'),
}

# Fill the gaps between the existing formations. The first three stages have
# hand-placed patrols around the early pickups and the rig's rail-cart route.
INTRO_PATROLS = (
    (('stinger', 1840), ('rusher', 2390), ('spitter', 3910), ('roller', 5180)),
    (('rusher', 1480), ('hanger', 1920), ('spitter', 4400), ('roller', 6290)),
    (('stinger', 1880), ('roller', 2390), ('spitter', 3860), ('splitter', 6180)),
)
PATROL_FORMATIONS = (
    ('rusher', 'stinger', 'spitter', 'roller'),
    ('spitter', 'rusher', 'hanger', 'sniper'),
    ('stinger', 'spitter', 'roller', 'splitter'),
    ('rusher', 'hanger', 'stinger', 'heavy'),
    ('stinger', 'roller', 'spitter', 'splitter'),
    ('rusher', 'sniper', 'stinger', 'roller'),
    ('stinger', 'hanger', 'spitter', 'sniper'),
    ('spitter', 'roller', 'rusher', 'heavy'),
    ('stinger', 'splitter', 'roller', 'sniper'),
    ('roller', 'hanger', 'splitter', 'sniper'),
    ('spitter', 'splitter', 'hanger', 'rusher'),
    ('hanger', 'splitter', 'sniper', 'heavy'),
)


def patrols(stage, cutoff):
    route = CHAPTERS[stage]
    station = STATIONS[stage]
    group = PATROL_FORMATIONS[stage]
    if stage < len(INTRO_PATROLS):
        yield from INTRO_PATROLS[stage]
    for i, (start, _, _) in enumerate(route):
        stop = route[i + 1][0] if i + 1 < len(route) else STAGES[stage][1] - 1750
        for j, position in enumerate((.19, .49, .81)):
            x = round(start + (stop - start) * position)
            if x > max(cutoff, 980) and not (station.x - 180 <= x <= station.exit_x + 100):
                yield group[(i + j) % len(group)], x


def populate(stage):
    route = CHAPTERS[stage]
    length = STAGES[stage][1]
    enemies = list(ENEMIES[stage]) if stage < 3 else []
    if stage < 3:
        enemies.insert(4, (('skimmer', 'sapper', 'prism')[stage], (1590, 1360, 1500)[stage]))
    crabs = list(CRABS[stage]) if stage < 3 else []
    tanks = list(CANISTERS[stage]) if stage < 3 else []
    hazards = list(HAZARDS[stage]) if stage < 3 else []
    cutoff = (6200, 6950, 7700)[stage] if stage < 3 else 0
    for i, (start, _, theme) in enumerate(route):
        stop = route[i + 1][0] if i + 1 < len(route) else length - 1050
        for position, kind in zip((.12, .25, .39, .58, .72, .89), FORMATIONS[theme]):
            x = round(start + (stop - start) * position)
            if x > cutoff:
                enemies.append((kind, x))
        x = round(start + (stop - start) * .67)
        if x > cutoff:
            crabs.append(x)
            if theme in ('gantry', 'boiler', 'hopper', 'freight', 'hold', 'vent', 'citadel'):
                hazards.append(('steam', x + 170))
            tanks.append((x + 50, None))
    return tuple(enemies), tuple(crabs), tuple(tanks), tuple(hazards), tuple(patrols(stage, cutoff))


ENEMIES, CRABS, CANISTERS, HAZARDS, PATROLS = zip(*(populate(i) for i in range(len(STAGES))))
