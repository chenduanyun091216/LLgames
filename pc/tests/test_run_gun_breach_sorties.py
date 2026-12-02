"""Drive both sides of the demolition decision and the submarine using only game controls."""
import json
from types import SimpleNamespace
import unittest

from game_core.modes.run_gun.breach_sorties import (BELLS, CASES, CRADLE, CRANES, DAVIT, FANS, GAPS, PIER_LOCK_X,
                                                   SALVAGE_SILLS, SILLS, SUB_END, UPPER, WORKER,
                                                   CutawayDock, FloodedTunnel)


def steer(distance, tolerance=4):
    return 0 if abs(distance) < tolerance else (1 if distance > 0 else -1)


def pilot(episode, route='upper'):
    e = episode
    pad = dict(dx=1, dy=0, jump=False, use=True, shoot=True)
    if isinstance(e, FloodedTunnel):
        if e.phase == 'pier':
            return pad
        goal_y = 284
        if e.bell < len(BELLS):
            x, y = BELLS[e.bell]
            if e.x > x-295:
                goal_y = y
                pad['dx'] = steer(x-e.x,18)
        elif e.x > SUB_END-295:
            goal_y = 186
            pad['dx'] = steer(SUB_END-e.x,18)
        for i,(x, gap, seam) in enumerate(SILLS):
            if x-300 < e.x < x+116:
                goal_y = seam if i in SALVAGE_SILLS else gap
                break
        pad['dy'] = steer(goal_y-e.y,5)
    elif e.phase=='wire':
        if route=='upper' and e.y!=UPPER:
            pad['dx'] = steer(347-e.x,7)
            pad['dy'] = -1 if abs(e.x-347)<21 else 0
    elif e.phase=='armed':
        pad['dx'] = -1
    elif e.phase=='davit':
        tx,ty=CRADLE if e.lifted else WORKER
        if e.lifted and e.hook[0] < DAVIT+318:
            ty=245
        pad['dx'],pad['dy']=steer(tx-e.hook[0]),steer(ty-e.hook[1])
    elif e.route=='upper':
        if e.riding < 0:
            for i,(a,b) in enumerate(GAPS):
                if i not in CRANES and a-15 < e.x < a and e.grounded:
                    pad['jump'] = True
    else:
        goal_y = 344
        for i,(x,y) in enumerate(CASES):
            if x-145 < e.x < x+18 and not e.cases[i]:
                goal_y=y
        for i,(x,y) in enumerate(FANS):
            if not e.fans[i] and x-250 < e.x < x:
                goal_y=y
        pad['dy'] = steer(goal_y-e.y,3)
    return pad


def play(episode, route='upper'):
    for _ in range(7800):
        if episode.step(SimpleNamespace(**pilot(episode, route))):
            return episode.tick
    raise AssertionError((episode.brief(),episode.__dict__))


class BreachSortiesTests(unittest.TestCase):
    def test_pier_trace_reaches_the_lock_and_stays_at_the_fired_position(self):
        e = FloodedTunnel()
        pad = SimpleNamespace(dx=1,shoot=False,use=False)
        for _ in range(21):
            e.step(pad)
        pad.dx, pad.shoot = 0, True
        e.step(pad)
        self.assertEqual(e.lock,3)
        self.assertEqual(e.pier_trace,[e.x+14,PIER_LOCK_X])
        trace = list(e.pier_trace)
        pad.dx, pad.shoot = -1, False
        e.step(pad)
        self.assertEqual(e.pier_trace,trace)

    def test_leaving_the_dock_gate_interrupts_wiring(self):
        e = CutawayDock()
        pad = SimpleNamespace(dx=1,dy=0,jump=False,shoot=False,use=False)
        while e.x < 525:
            e.step(pad)
        pad.dx, pad.use = 0, True
        for _ in range(19):
            e.step(pad)
        pad.dx = -1
        e.step(pad)
        self.assertEqual(e.arm,0)
        pad.dx = 1
        e.step(pad)
        self.assertEqual(e.arm,1)

    def test_pilot_frees_the_sub_breaks_bypasses_and_recovers_all_three_bells(self):
        e = FloodedTunnel()
        self.assertLess(play(e), 6500)
        self.assertEqual(e.bell,3)
        self.assertEqual([e.shells[i] for i in SALVAGE_SILLS],[0,0])
        self.assertEqual(e.relics,[True,True])

    def test_rigging_and_flooded_hold_have_distinct_traversal_and_rewards(self):
        upper, lower = CutawayDock(), CutawayDock()
        play(upper)
        play(lower, 'lower')
        self.assertEqual((upper.route,lower.route),('upper','lower'))
        self.assertTrue(upper.saved)
        self.assertTrue(all(not x for x in upper.fans))
        self.assertTrue(all(lower.fans))
        self.assertTrue(all(lower.cases))
        self.assertGreater(lower.bonus,upper.bonus)

    def test_submarine_and_riding_crane_continue_after_json_roundtrip(self):
        for e in (FloodedTunnel(),CutawayDock()):
            for _ in range(3000):
                e.step(SimpleNamespace(**pilot(e)))
                if isinstance(e,FloodedTunnel) and e.bell or isinstance(e,CutawayDock) and e.riding >= 0:
                    break
            remote=type(e)()
            remote.__dict__.update(json.loads(json.dumps(e.__dict__)))
            play(remote)
            play(e)
            self.assertEqual(e.__dict__,remote.__dict__)
