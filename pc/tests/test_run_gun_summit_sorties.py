"""Drive the glacier and beacon scene transitions with the public action pad."""
import json
import math
import unittest
from types import SimpleNamespace

from game_core.modes.run_gun.summit_sorties import (
    BeaconWatch, CHANNELS, FINISH, FORKS, GATE_X, GlacierRun, HARBOR, SCOUTS, SLED, make,
)


def towards(value, goal, tolerance=2.3):
    return int(value < goal-tolerance) - int(value > goal+tolerance)


def glacier_pilot(scene):
    if scene.phase == 'rescue':
        goal = next((x for x, saved in zip(SCOUTS, scene.saved) if not saved), SLED)
        return dict(dx=towards(scene.x, goal), shoot=True, use=True)
    lane = round(scene.lane)
    for i,x in enumerate(FORKS):
        if 0 < x-scene.distance < 215:
            return dict(dx=1, dy=towards(scene.lane, 2 if i==0 else 0, .04), shoot=True)
    obstacles = sorted((x,lanes,kind) for x,lanes,kind in scene.obstacles()
                       if scene.distance < x < scene.distance+255 and x not in scene.broken)
    if not obstacles:
        return dict(dx=1, shoot=True)
    x,lanes,kind = obstacles[0]
    distance = x-scene.distance
    if kind=='cache':
        return dict(dx=-1 if distance<100 else 1,dy=towards(scene.lane,lanes[0],.04),use=True)
    if kind=='wall':
        return dict(dx=1,shoot=True)
    if len(lanes)==3:
        return dict(dx=1,shoot=True,jump=78<distance<113)
    closest = min((i for i in range(3) if i not in lanes), key=lambda i:abs(i-lane))
    return dict(dx=1,dy=towards(scene.lane,closest,.04),shoot=True)


def beacon_pilot(scene):
    contact, depths, _, _ = CHANNELS[scene.ship]
    if scene.phase == 'search':
        x,y = scene.contacts()[contact]
        return dict(dx=towards(scene.cx,x),dy=towards(scene.cy,y),use=True)
    marker = (GATE_X[scene.gates]+27,depths[scene.gates]) if scene.gates<len(GATE_X) else HARBOR
    mine = next(((x,y) for _,x,y in scene.mines() if scene.sx-15<x<scene.sx+185),None)
    aim = mine or marker
    return dict(dx=towards(scene.cx,aim[0]),dy=towards(scene.cy,aim[1]),
                shoot=bool(mine),use=not mine and math.dist((scene.cx,scene.cy),marker)<7)


def pilot(episode):
    return glacier_pilot(episode) if isinstance(episode,GlacierRun) else beacon_pilot(episode)


def pad(**values):
    return SimpleNamespace(**(dict(dx=0,dy=0,jump=False,shoot=False,use=False,aim=None)|values))


class SummitEpisodes(unittest.TestCase):
    def test_convoy_can_correct_an_overshot_harbour_waypoint(self):
        scene = BeaconWatch()
        for _ in range(4000):
            scene.step(pad(**pilot(scene)))
            if scene.gates == len(GATE_X):
                break
        self.assertEqual(scene.gates,len(GATE_X))
        for x,y in ((915,171),HARBOR):
            for _ in range(500):
                aligned = math.dist((scene.cx,scene.cy),(x,y)) < 4
                scene.step(pad(dx=towards(scene.cx,x),dy=towards(scene.cy,y),use=aligned))
            if x == 915:
                self.assertGreater(scene.sx,HARBOR[0]+25)
        self.assertEqual((scene.ship,scene.phase),(1,'search'))

    def test_rescue_steer_brake_and_jump_across_both_forks(self):
        scene = make(4)
        for _ in range(7000):
            if scene.step(pad(**pilot(scene))):
                break
        self.assertEqual(scene.saved,[True,True])
        self.assertEqual(scene.forks,[1,0])
        self.assertGreaterEqual(scene.distance,FINISH)
        self.assertTrue(scene.caches)
        self.assertTrue(scene.broken)

    def test_beacon_convoy_survives_snapshot_mid_escort(self):
        scene = make(6)
        for frame in range(8000):
            if frame == 1000:
                self.assertEqual(scene.phase,'guide')
                clone = make(6)
                clone.__dict__.update(json.loads(json.dumps(vars(scene))))
                scene = clone
            if scene.step(pad(**pilot(scene))):
                break
        else:
            self.fail('convoy did not reach the harbour')
        self.assertEqual(scene.ship,2)
        self.assertEqual(scene.gates,3)
        self.assertEqual(scene.misses,0)
        self.assertGreater(scene.bonus,3)

    def test_wrong_call_sign_and_reef_collision_are_recoverable(self):
        scene = BeaconWatch()
        scene.cx,scene.cy = scene.contacts()[0]
        for _ in range(50):
            scene.step(pad(use=True))
        self.assertEqual(scene.phase,'search')
        for _ in range(150):
            scene.step(pad(**pilot(scene)))
            if scene.phase=='guide':
                break
        self.assertEqual(scene.phase,'guide')
        scene.cx,scene.cy=380,431
        for _ in range(550):
            scene.step(pad(use=True))
            if scene.recover:
                break
        self.assertEqual((scene.misses,scene.gates),(1,0))
        self.assertGreater(scene.hp,0)
