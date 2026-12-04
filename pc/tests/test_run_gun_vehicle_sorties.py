import json
import unittest
from types import SimpleNamespace

from game_core.modes.run_gun.sorties import SortieInput
from game_core.modes.run_gun.vehicle_sorties import (
    ArmoredLaunch, GantryCrane, HARBOR_EXIT, LAUNCH_MISSILE_RELOAD, LIFTS, LOCKS, NETS, ROOFS,
    YARDS, make,
)


def steer(delta, margin=5):
    return (delta > margin) - (delta < -margin)


def pilot(e):
    """Drive via ordinary held buttons; also used by the continuous-campaign check."""
    keys = dict(dx=0, dy=0, shoot=True, use=True, jump=False)
    if isinstance(e, ArmoredLaunch):
        if e.phase == 'dock':
            keys['dx'] = steer((797 if e.pilot else 365) - e.x)
            return keys
        x, y = HARBOR_EXIT + 10, e.y
        if e.lock < len(LOCKS):
            gate, pins = LOCKS[e.lock]
            if pins:
                y = next((pin for pin, hp in zip(pins, e.bolts) if hp),e.y)
                x = gate-106
            elif e.tow:
                x, y = gate-595, 232
            else:
                x, y = gate-130, 388
        for net, gap in NETS:
            if 0 <= net-e.x < 265 and x > net:
                y = gap
                break
        keys['dx'], keys['dy'] = steer(x-e.x), steer(y-e.y)
    elif isinstance(e, GantryCrane):
        if e.phase == 'repair':
            keys['dx'] = steer((548,194,832)[e.repair]-e.x)
        elif e.phase in ('service','cross'):
            if e.phase == 'service':
                x,y = ((118,427),(519,304),(835,427))[e.service]
                ladders = (218,753)
            elif not all(e.jacks):
                x,y = (699 if e.jacks[0] else 398),306
                ladders = (186,767)
            else:
                x,y = e.cart-26,432
                ladders = (186,767)
            if e.y != y:
                ladder = min(ladders,key=lambda lx:abs(lx-e.x)+abs(lx-x))
                keys['dx'] = steer(ladder-e.x)
                keys['dy'] = steer(y-e.y,0) if abs(ladder-e.x)<19 else 0
            elif e.phase=='cross' and all(e.jacks):
                keys['dx'] = 1 if abs(e.cart-e.x)<58 else steer(x-e.x)
            else:
                keys['dx'] = steer(x-e.x)
            if e.phase=='cross' and not all(e.jacks) and e.y==432:
                keys['use'] = False
        else:
            px,py,tx,ty,mast,clearance,_ = LIFTS[e.lift]
            x,y = (tx,ty) if e.carry else (px,py)
            if e.carry and ((tx > mast and e.x < mast+60) or (tx < mast and e.x > mast-60)):
                y = clearance - 7
            keys['dx'],keys['dy'] = steer(x-e.x),steer(y-e.y)
    elif e.phase == 'roofs':
        keys['dx'] = 1
        keys['jump'] = any(8 < end-e.x < 34 for _, end in ROOFS[:-1])
    else:
        keys['dx'] = -1 if e.hitched else 1
        keys['dy'] = 1 if e.yard in (1,3) else -1
        if e.yard < len(YARDS) and not e.lane:
            gate = YARDS[e.yard][0]
            beam = gate-60-(e.clock%156)*6
            keys['jump'] = gate-780 < e.x < gate-170 and abs(beam-e.x)<36
    return keys


class VehicleSortiesTest(unittest.TestCase):
    def test_hook_inside_landing_indicator_can_release_the_load(self):
        crane = GantryCrane()
        crane.phase, crane.carry = 'gantry', True
        _, _, tx, ty, *_ = LIFTS[0]
        crane.x, crane.y = tx, ty + 26
        pad = SimpleNamespace(dx=0,dy=0,shoot=False,use=True,jump=False)
        crane.step(pad)
        self.assertTrue(crane.carry)
        pad.dy = -1
        crane.step(pad)
        self.assertFalse(crane.carry)
        self.assertEqual(crane.lift,1)

    def test_three_machines_can_be_driven_from_their_foot_approaches(self):
        for stage in (0, 1, 5):
            with self.subTest(stage=stage):
                episode = make(stage)
                for tick in range(11000):
                    if episode.step(SimpleNamespace(**pilot(episode))):
                        break
                else:
                    self.fail(str(vars(episode)))
                self.assertGreater(tick, 45 * 60)
                if stage == 5:
                    self.assertEqual(episode.passed, [0,1,0,1])

    def test_lock_pins_require_shots_in_both_depth_lanes(self):
        boat = make(0)
        boat.phase = 'canal'
        boat.x, boat.y = LOCKS[0][0]-105, LOCKS[0][1][0]
        for _ in range(175):
            boat.step(SimpleNamespace(dx=1,dy=0,shoot=True,use=True,jump=False))
        self.assertEqual(boat.lock, 0)
        self.assertEqual(boat.bolts, [0,3])

    def test_guided_missile_damages_the_nearby_lock_and_reloads_in_the_room_snapshot(self):
        boat = ArmoredLaunch()
        gate, (upper, lower) = LOCKS[0]
        boat.phase = 'canal'
        boat.x, boat.y = gate - 180, upper + 35
        held = SortieInput(jump=True)
        boat.step(held)
        self.assertEqual(len(boat.missiles), 1)
        ready_at = boat.missile_ready_at
        self.assertEqual(ready_at, boat.clock + LAUNCH_MISSILE_RELOAD)

        resumed = ArmoredLaunch()
        vars(resumed).update(json.loads(json.dumps(vars(boat))))
        for _ in range(20):
            resumed.step(held)
        self.assertEqual(resumed.bolts, [1, 3])
        self.assertEqual(resumed.missile_spark[:2], [gate, upper])
        self.assertEqual(resumed.missile_ready_at, ready_at)
        self.assertFalse(resumed.missiles)

        # The other lock stays out of the launch lane until the boat moves.
        resumed.y = lower
        for _ in range(ready_at - resumed.clock + 20):
            resumed.step(held)
        self.assertEqual(resumed.bolts, [1, 1])

    def test_snapshot_during_lift_keeps_load_and_collision(self):
        crane = make(1)
        for _ in range(1400):
            crane.step(SimpleNamespace(**pilot(crane)))
            if crane.carry:
                break
        self.assertTrue(crane.carry)
        resumed = make(1)
        resumed.__dict__.update(json.loads(json.dumps(vars(crane))))
        for _ in range(200):
            resumed.step(SimpleNamespace(dx=1,dy=0,shoot=False,use=False,jump=False))
        self.assertLess(resumed.x, LIFTS[0][4])
        self.assertTrue(resumed.carry)
        self.assertEqual(resumed.lift, 0)
