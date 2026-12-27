"""Mid-mission handovers and the shared controls inside each playable scene."""
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass


@dataclass(frozen=True)
class Station:
    x: int
    exit_x: int
    name: str
    order: str


STATIONS = (
    Station(12840, 13920, '两栖艇船台', '用舰炮打开船闸，驾驶救援艇出港'),
    Station(13750, 14840, '龙门吊机房', '把悬吊的桥梁放到亮灯的桥座上'),
    Station(14180, 15620, '潜航器气闸', '驾驶潜航器回收一只救生舱'),
    Station(15000, 16500, '干船坞绞盘', '启动绞盘，放下救生艇'),
    Station(15880, 17040, '冰峡救援站', '驾驶雪橇去求援旗旁接回侦察员'),
    Station(17720, 18165, '列车接驳台', '驾驶机车接上补给车厢'),
    Station(19080, 19515, '灯塔引航室', '沿两座灯浮标把引航艇开进港'),
    Station(20080, 21040, '冷却泵站', '扳动主阀，让冷却水恢复循环'),
    Station(20700, 21900, '潮纹阵室', '依次点亮沿路两枚潮印，打开石门'),
    Station(22160, 23460, '配重升降井', '乘升降台上行，避开或击碎三波落石'),
    Station(23100, 24400, '孢子过滤站', '沿菌桥净化两枚孢囊，重启排风'),
    Station(24200, 25500, '浮空飞艇坞', '驾驶滑翔艇穿过两道风环，接应空运艇'),
)


def make_episode(stage):
    from .rescue_scenes import RescueScene
    return RescueScene(stage)


def _legacy_episode(stage):
    """Read an in-progress handover from a snapshot predating the illustrated routes."""
    if stage in (0, 1, 5):
        from .vehicle_sorties import make
    elif stage in (2, 3):
        from .breach_sorties import make
    elif stage in (4, 6):
        from .summit_sorties import make
    else:
        from .finale_sorties import make
    return make(stage)


def cue(episode, sound):
    """Retain the most recent interaction sound across network snapshots."""
    serial = getattr(episode, 'audio', (0, None))[0]
    episode.audio = (serial + 1, sound)


@dataclass(frozen=True)
class SortieInput:
    dx: int = 0
    dy: int = 0
    shoot: bool = False
    jump: bool = False
    use: bool = False
    aim: tuple | None = None

    @classmethod
    def from_party(cls, party):
        # The first crew member steering an axis controls it. Another can operate the gun or winch.
        directions = [actor.movement() for actor in party]
        return cls(next((dx for dx, _ in directions if dx), 0),
                   next((dy for _, dy in directions if dy), 0),
                   any(actor.pressed('shoot') for actor in party),
                   any(actor.pressed('jump') or actor.jump_buffer for actor in party),
                   any(actor.pressed('use') for actor in party),
                   next((aim for actor in party if (aim := actor.aim_override()) is not None), None))


class Sortie:
    BOARD_REACH = 90

    def __init__(self, stage):
        self.stage = stage
        self.station = STATIONS[stage]
        self.episode = None
        # Mainline integration: mid-stage cutaway scenes are disabled so gameplay flows continuously.
        self.finished_at = 0
        self.bonus = 0

    def tick(self, party):
        """Return True for every tick spent off the main route, including boarding and disembarking."""
        if self.finished_at is not None:
            return False
        if self.episode is None:
            operator = next((a for a in party if a.state == 'playing' and abs(a.x - self.station.x) <= self.BOARD_REACH
                             and a.pressed('use')), None)
            if operator is None:
                return False
            self.board(party, operator)
            return True
        done = self.episode.step(SortieInput.from_party(party))
        for actor in party:
            actor.jump_buffer = 0
        if done:
            self.bonus = getattr(self.episode, 'bonus', 3)
            self.finished_at = party[0].encounter.clock
            self.episode = None
            for i, actor in enumerate(party):
                actor.x = self.station.exit_x + i * 22
                actor.y = actor.terrain.floor_y(actor.x)
                actor.checkpoint = (actor.x, actor.y)
                actor.marker_index = bisect_right(actor.markers, actor.x)
                actor.vx = actor.vy = 0
                actor.support = actor.ignore_platform = None
                actor.grounded, actor.on_ramp = True, False
                actor.climbing = False
                actor.safe_until = actor.tick + 120
                actor.support_ammo += self.bonus
                actor.camera = max(0, actor.x - 345)
            party[0].encounter.effect('evac_objective', party[0].checkpoint, (119, 235, 212))
        return True

    def board(self, party, operator):
        self.episode = make_episode(self.stage)
        self.episode.operator = operator.player.character or 'fisher'
        for actor in party:
            actor.clear_attacks()
            actor.jump_buffer = 0
            if actor.state == 'down':
                actor.hp, actor.state = 1, 'playing'

    def snapshot(self):
        return dict(finished_at=self.finished_at, bonus=self.bonus,
                    scene=deepcopy(vars(self.episode)) if self.episode is not None else None)

    def load_snapshot(self, row):
        self.finished_at, self.bonus = row['finished_at'], row['bonus']
        if row['scene'] is None:
            self.episode = None
        else:
            scene = row['scene']
            illustrated = 'stage' in scene
            if self.episode is None or illustrated != hasattr(self.episode, 'stage'):
                self.episode = make_episode(self.stage) if illustrated else _legacy_episode(self.stage)
            vars(self.episode).update(scene)
