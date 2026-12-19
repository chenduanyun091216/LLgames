import json
import unittest
from unittest.mock import patch

from game_core.modes.run_gun.feedback import AIRSTRIKE_IMPACT_TICKS, CombatFeedback, FEEDBACK_TICKS, KICK_TICKS
from game_core.modes.run_gun.room import RunGunRoom


class ImpactFeedbackTests(unittest.TestCase):
    def test_airstrike_impact_keeps_one_plume_and_sound_across_repeated_snapshots(self):
        feedback = CombatFeedback()
        events = [(1, 10, 'evac_airstrike_impact', 240, 340, (255, 158, 68), True, None)]
        with patch('game_core.modes.run_gun.feedback.play_sound') as sound:
            for _ in range(2):
                feedback.sync(events, 10, 0, 960, touch=True)
            sound.assert_called_once_with('evac_airstrike_impact')
        self.assertEqual(feedback.camera_kick(), -6)
        self.assertEqual(feedback.airstrike_impacts, [(10, 240, 340, 1)])
        feedback.sync((), 10 + FEEDBACK_TICKS, 0, 960)
        self.assertEqual(len(feedback.airstrike_impacts), 1)
        feedback.sync((), 10 + AIRSTRIKE_IMPACT_TICKS, 0, 960)
        self.assertFalse(feedback.airstrike_impacts)

    def test_touch_blast_keeps_each_contact_and_cue_with_fewer_sparks(self):
        events = [(1, 0, 'evac_grenade_blast', 200, 340, (255, 158, 68), True, None)]
        for i in range(8):
            x = 205 + i * 7
            events.append((len(events) + 1, 0, 'hit', x, 360, (255, 176, 96), False, None))
            events.append((len(events) + 1, 0, 'kill', x, 360, None, False, None))
        desktop, touch = CombatFeedback(), CombatFeedback()
        desktop.sync(events, 0, 0, 960, audible=False)
        touch.sync(events, 0, 0, 960, audible=False, touch=True)

        def spark_count(fx):
            return sum(len(e.sparks) for e in fx.explosions) + sum(len(p.particles) for p in fx.particles)

        self.assertLess(spark_count(touch), spark_count(desktop) // 2)
        self.assertEqual({(e.x, e.y) for e in touch.explosions}, {(e.x, e.y) for e in desktop.explosions})
        self.assertEqual((touch.rings, touch.fragments, touch.camera_kick()),
                         (desktop.rings, desktop.fragments, desktop.camera_kick()))
        touch.sync(events, 0, 0, 960, audible=False, touch=True)
        self.assertEqual(len(touch.fragments), 8)
        touch.sync((), FEEDBACK_TICKS, 0, 960, touch=True)
        self.assertFalse(touch.explosions or touch.particles or touch.fragments)
        self.assertTrue(touch.rings)

    def test_armor_break_keeps_one_impulse_after_a_same_tick_kill_and_repeated_snapshots(self):
        room = RunGunRoom()
        world = room.actors[0].encounter
        guard = next(unit for unit in world.units if unit['kind'] == 'bulwark')
        turret = next(unit for unit in world.units if unit['kind'] == 'turret')
        world.damage(guard, guard['armor'], world.box(guard).midleft, (150, 220, 240))
        world.damage(turret, turret['hp'], world.box(turret).midleft, (255, 182, 80))
        encounter = json.loads(json.dumps(room.snapshot()))['world']['encounter']
        feedback = CombatFeedback()
        with patch('game_core.modes.run_gun.feedback.play_sound') as sound:
            for _ in range(2):
                feedback.sync(encounter['feedback'], encounter['clock'], 0, 960)
            self.assertEqual([call.args[0] for call in sound.call_args_list].count('evac_shield_break'), 1)
        self.assertEqual(feedback.camera_kick(), 3)
        self.assertEqual(len(feedback.fragments), 2)
        feedback.sync((), KICK_TICKS, 0, 960)
        self.assertEqual(feedback.camera_kick(), 0)
        feedback.sync((), FEEDBACK_TICKS, 0, 960)
        self.assertFalse(feedback.fragments)
