import json
import unittest
from online.shared.protocol import UNIFIED_VERSION, ProtocolError, decode
from online.server.app import allowed_host

class ProtocolTests(unittest.TestCase):
    def test_side_view_aim_accepts_fractional_angles_within_the_wire_bounds(self):
        msg = dict(type='mode_input', seq=1, match_id='a', epoch=1, x=0, y=0, held=1)
        for aim in ([1, -.2714], [-.42, 1], [1, -1]):
            self.assertEqual(decode(json.dumps(dict(msg, aim=aim)), UNIFIED_VERSION)['aim'], aim)
        for aim in ([0, 0], [True, .5], [2, .5], [1, float('inf')], [1], 'aim'):
            with self.subTest(aim=aim), self.assertRaises(ProtocolError):
                decode(json.dumps(dict(msg, aim=aim)), UNIFIED_VERSION)

    def test_valid(self):
        self.assertEqual(decode('{"type":"hello","version":1,"code":"0123"}')['version'], 1)
        decode(json.dumps(dict(type='input',seq=1,match_id='a',dx=0.3,dy=-1,shoot=False)))

    def test_invalid(self):
        messages = [None, '[]', '{"type":"ready","ready":1}', '{"type":"hello","version":2,"code":"0123"}', '{"type":"ready","ready":true,"slot":1}', '{"type":"ready","ready":true,"ready":false}', '{"type":"hello","version":true,"code":"a"}']
        for code in ['', '123', '12345', 'ABCD', '１２３４', 1234]:
            messages.append(json.dumps(dict(type='hello', version=1, code=code)))
        for axis in [True, float('nan'), float('inf'), 2, '0', 10**1000]:
            messages.append(json.dumps(dict(type='input',seq=1,match_id='a',dx=axis,dy=0,shoot=False)))
        for raw in messages:
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(ProtocolError):
                decode(raw)

    def test_hosts(self):
        for host in ['localhost:80', '127.0.0.1:123', '192.168.1.10:8765', '[::1]:80', '10.0.0.5']:
            self.assertTrue(allowed_host(host), host)
        for host in ['evil.com', '127.0.0.1.evil.com', '8.8.8.8', '0.0.0.0', 'localhost@evil.com', '127.0.0.1/foo', '127.0.0.1:bad']:
            self.assertFalse(allowed_host(host), host)

    def test_unified_room_accepts_side_scrolling_and_rejects_removed_modes(self):
        settings = {'type': 'room_settings', 'mode': 'run_gun', 'orientation': 'landscape'}
        self.assertEqual(decode(json.dumps(settings), UNIFIED_VERSION), settings)
        for mode in ('boss_duel', 'deep_dive', 'sub_courier', 'tide_race'):
            with self.subTest(mode=mode), self.assertRaisesRegex(ProtocolError, 'invalid_settings'):
                decode(json.dumps(dict(settings, mode=mode)), UNIFIED_VERSION)
