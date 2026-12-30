"""Campaign routes, their sectors and the population of each battlefield."""

from .sorties import STATIONS


STAGES = (
    ('港口货轮', 20000, (2300, 4650, 7050, 9400, 11750, 14100, 16450, 18800)),
    ('钻井平台', 20900, (2200, 4700, 7200, 9700, 12200, 14700, 17200, 19700)),
    ('海底隧道', 21800, (2150, 4800, 7400, 10050, 12700, 15350, 17950, 20600)),
    ('潮蚀船坞', 22700, (1750, 4550, 7400, 10200, 13050, 15850, 18700, 21500)),
    ('极光冰峡', 23600, (1850, 4400, 7000, 9550, 12100, 14700, 17250, 19850, 22400)),
    ('熔炉列车', 24500, (1900, 4600, 7250, 9900, 12600, 15300, 17950, 20600, 23300)),
    ('风暴灯塔', 25400, (1900, 4700, 7500, 10250, 13050, 15850, 18600, 21400, 24200)),
    ('地热裂谷', 26300, (1950, 4850, 7750, 10650, 13500, 16400, 19300, 22200, 25100)),
    ('珊瑚神殿', 27200, (2000, 4650, 7350, 10000, 12650, 15350, 18000, 20650, 23350, 26000)),
    ('深渊升降站', 28100, (2100, 4850, 7600, 10350, 13100, 15900, 18650, 21400, 24150, 26900)),
    ('荧光菌林', 29000, (2150, 5000, 7850, 10700, 13550, 16400, 19250, 22100, 24950, 27800)),
    ('云端浮岛', 30000, (2200, 5150, 8100, 11050, 14000, 17000, 19950, 22900, 25850, 28800)),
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
    ((645, 474), (4070, 337), (16020, 355)), ((675, 326), (4860, 474), (16600, 336)),
    ((1070, 400), (5190, 340), (17920, 345)),
    ((1050, 345), (5750, 310), (11630, 355), (18360, 350)),
    ((930, 350), (6250, 310), (12270, 356), (18930, 329)),
    ((1070, 338), (6580, 320), (12510, 348), (19930, 350)),
    ((970, 335), (6750, 305), (13000, 350), (20530, 345)),
    ((1140, 350), (5480, 326), (12230, 352), (20290, 336)),
    ((1160, 330), (5950, 340), (13100, 355), (21440, 329)),
    ((1230, 350), (6070, 337), (13810, 355), (21800, 340)),
    ((1320, 345), (6490, 330), (13740, 350), (22370, 336)),
    ((1380, 340), (6770, 325), (14170, 345), (23140, 332)),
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
    (('rifle', 915), ('shotgun', 2850), ('sniper', 6300), ('rifle', 9950), ('shotgun', 13750), ('rifle', 18650)),
    (('rifle', 640), ('shotgun', 935), ('sniper', 6200), ('rifle', 10450), ('sniper', 14250), ('rifle', 19550)),
    (('rifle', 720), ('sniper', 1450), ('shotgun', 5800), ('rifle', 10900), ('shotgun', 14750), ('rifle', 20450)),
    (('rifle', 760), ('shotgun', 1650), ('sniper', 4250), ('rifle', 9500), ('sniper', 14350), ('rifle', 21350)),
    (('rifle', 740), ('shotgun', 1350), ('sniper', 4350), ('rifle', 9650), ('shotgun', 14750), ('rifle', 22250)),
    (('rifle', 680), ('sniper', 1100), ('shotgun', 4000), ('rifle', 9800), ('sniper', 15100), ('rifle', 23150)),
    (('rifle', 820), ('shotgun', 1500), ('sniper', 4550), ('rifle', 9800), ('shotgun', 15500), ('rifle', 24050)),
    (('rifle', 690), ('shotgun', 1150), ('sniper', 4050), ('rifle', 9950), ('sniper', 16250), ('rifle', 24950)),
    (('rifle', 680), ('shotgun', 1600), ('sniper', 4400), ('rifle', 10100), ('shotgun', 16350), ('rifle', 25850)),
    (('rifle', 730), ('shotgun', 1200), ('sniper', 3150), ('rifle', 10150), ('sniper', 16550), ('rifle', 26750)),
    (('rifle', 780), ('shotgun', 1350), ('sniper', 3400), ('rifle', 10350), ('shotgun', 17150), ('rifle', 27650)),
    (('rifle', 800), ('shotgun', 1450), ('sniper', 3650), ('rifle', 10550), ('sniper', 17800), ('rifle', 28650)),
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
     (7500, '船腹龙骨', 'hold'), (9350, '断裂艏楼', 'slip'), (11300, '船尾起重井', 'gantry'),
     (12550, '双壳压舱舱', 'basin'), (15550, '转运吊臂桥', 'cantilever')),
    ((0, '外侧栈桥', 'gantry'), (2470, '蒸汽轨道', 'truss'), (5340, '冷凝池', 'culvert'),
     (7950, '燃烧塔桥', 'gantry'), (10000, '泵站管廊', 'hold'), (12150, '泄压阀区', 'truss'),
     (13600, '落差排水井', 'cascade'), (16500, '防火隔离列', 'boiler')),
    ((0, '检修入口', 'culvert'), (2470, '潮汐井', 'reef'), (5650, '防洪拱廊', 'culvert'),
     (8250, '倒灌裂谷', 'rift'), (10350, '珊瑚暗河', 'reef'), (12750, '深水闸室', 'bastion'),
     (14150, '沉降式水渠', 'cascade'), (17300, '排海斜井', 'spiral')),
    ((0, '搁浅船首', 'slip'), (2050, '桁架船台', 'truss'), (4200, '干船坞底', 'basin'),
     (6950, '沉船肋骨', 'hull'), (9750, '潮蚀拱桥', 'bastion'), (12250, '排水闸坝', 'culvert'),
     (13700, '双舰断桥', 'cantilever'), (17450, '潮穴溢洪口', 'cascade')),
    ((0, '蓝冰裂谷', 'rift'), (2200, '极光冰脊', 'ridge'), (4650, '雪桥洞穴', 'grotto'),
     (7250, '断冰瀑布', 'rift'), (10000, '风蚀石柱', 'reef'), (12700, '冰峰观测站', 'ridge'),
     (14250, '冰瀑阶地', 'cascade'), (18250, '雪崩避难廊', 'grotto')),
    ((0, '装甲货车', 'freight'), (2050, '制动客桥', 'truss'), (4500, '翻斗煤车', 'hopper'),
     (7150, '双层熔炉', 'boiler'), (9850, '重载车组', 'freight'), (12700, '牵引机车', 'boiler'),
     (14700, '断轨转盘', 'cantilever'), (19100, '装甲押运车', 'hopper')),
    ((0, '迎风海崖', 'bastion'), (2050, '断裂悬桥', 'truss'), (4550, '塔基环廊', 'spiral'),
     (7250, '暴风崖穴', 'grotto'), (10000, '旋梯塔身', 'spiral'), (13350, '灯室穹顶', 'beacon'),
     (15300, '悬索观测廊', 'cantilever'), (20050, '雷暴指挥塔', 'spiral')),
    ((0, '玄武岩栈道', 'vent'), (2300, '热泉管桥', 'gantry'), (5000, '蒸汽断层', 'vent'),
     (7950, '沉降泵井', 'cascade'), (11100, '地热回流巷', 'vent'), (14050, '冷凝水槽', 'culvert'),
     (17350, '蓄压炉室', 'boiler'), (21350, '裂谷总闸', 'vent')),
    ((0, '珊瑚外庭', 'reef'), (2550, '覆潮拱廊', 'sanctum'), (5500, '沉沙古道', 'desert_ruin'),
     (8700, '风蚀石阶', 'desert_dune'), (11650, '回声柱厅', 'sanctum'), (14650, '流沙回廊', 'desert_ruin'),
     (18500, '护殿水道', 'culvert'), (22300, '潮印祭台', 'sanctum')),
    ((0, '深潜驳接桥', 'truss'), (2550, '压力隔舱', 'caisson'), (5550, '悬吊货轨', 'cantilever'),
     (8900, '配重横井', 'caisson'), (11800, '回收机库', 'gantry'), (15200, '深压观测廊', 'caisson'),
     (18900, '备用通风井', 'cascade'), (22700, '撤离舱发射台', 'caisson')),
    ((0, '菌林入口', 'canopy'), (2650, '藤蔓湿地', 'jungle_swamp'), (5750, '古树菌廊', 'jungle_canopy'),
     (9050, '菌丝悬桥', 'mycelia'), (12200, '深潭荆棘', 'jungle_swamp'), (15550, '巨伞高台', 'canopy'),
     (19300, '苔藓遗迹', 'jungle_canopy'), (23200, '排风总口', 'canopy')),
    ((0, '云港栈桥', 'skybridge'), (2750, '风蚀浮台', 'desert_dune'), (5950, '悬空拱桥', 'cantilever'),
     (9350, '晴空阶地', 'skybridge'), (12600, '沙岩遗廊', 'desert_ruin'), (16200, '云瀑悬桥', 'skybridge'),
     (20000, '天穹塔群', 'beacon'), (24100, '云巅停机坪', 'citadel')),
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

# Two bespoke animated enemies per stage matching each stage's theme.
# Stage 10 (index 9, 深渊升降站) intentionally adds no new mobs and instead introduces Contra mechanical traps/switches.
STAGE_SIGNATURE_MOBS = (
    ('harbor_welder', 'cargo_drone'),      # S01 港口货轮
    ('rig_piston', 'flare_wasp'),          # S02 钻井平台
    ('sub_robodog', 'tunnel_bot'),         # S03 海底隧道
    ('barnacle_walker', 'dock_sawfly'),    # S04 潮蚀船坞
    ('polar_bear', 'ice_penguin'),         # S05 极光冰峡
    ('magma_lizard', 'ember_drake'),       # S06 熔炉列车
    ('volt_jelly', 'storm_manta'),         # S07 风暴灯塔
    ('basalt_gecko', 'cinder_wyvern'),     # S08 地热裂谷
    ('ancient_raptor', 'relic_ptero'),     # S09 珊瑚神殿
    (),                                    # S10 深渊升降站 (机械盾牌 / 机械钩爪 / 机械开关)
    ('spore_shroom', 'fairy_cap'),         # S11 荧光菌林
    ('sky_elf_archer', 'gale_pixie'),      # S12 云端浮岛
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
        sigs = STAGE_SIGNATURE_MOBS[stage] if stage < len(STAGE_SIGNATURE_MOBS) else ()
        if sigs:
            for sig_idx, pos in enumerate((.31, .64)):
                sx = round(start + (stop - start) * pos)
                if sx > 950:
                    enemies.append((sigs[(i + sig_idx) % len(sigs)], sx))
        x = round(start + (stop - start) * .67)
        if x > cutoff:
            crabs.append(x)
            if theme in ('gantry', 'boiler', 'hopper', 'freight', 'hold', 'vent', 'citadel'):
                hazards.append(('steam', x + 170))
            tanks.append((x + 50, None))
    return tuple(enemies), tuple(crabs), tuple(tanks), tuple(hazards), tuple(patrols(stage, cutoff))


ENEMIES, CRABS, CANISTERS, HAZARDS, PATROLS = zip(*(populate(i) for i in range(len(STAGES))))
