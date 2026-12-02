"""Board, fight and dismount on the rig's shared rail cart."""
import unittest

from game_core.modes.run_gun.controls import JUMP, SHOOT
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.room import RunGunRoom


class RailCartTests(unittest.TestCase):
    def test_jump_from_the_lower_deck_and_ride_through_the_blockade(self):
        game = RunGun(1)
        world = game.encounter
        cart = world.rail_cart
        game.x, game.y = cart.START + 45, 474
        game.safe_until = 500
        game.keys = {game.bindings['jump']}
        game.command('jump')
        for _ in range(38):
            game.step()
        self.assertEqual(cart.x, cart.START)
        for _ in range(385):
            game.step()
        self.assertEqual(cart.x, cart.END)
        self.assertEqual((game.x, game.y), (cart.END + 45, cart.TOP))
        sentries = [unit for unit in world.units if unit['home_x'] in (3020, 3760)]
        self.assertEqual([unit['hp'] for unit in sentries], [0, 0])
        self.assertFalse(next(barrel[2] for barrel in world.canisters if barrel[0] == 3065))

    def test_two_passengers_share_motion_and_can_fire_and_dismount(self):
        room = RunGunRoom(player_slots=(1, 2))
        room.start_stage(1)
        first, second = room.actors
        world = first.encounter
        cart = world.rail_cart
        for slot, actor in enumerate(room.actors, 1):
            actor.x, actor.y = cart.START + 35 * slot, 474
            actor.safe_until = 500
            room.mode_input(slot, dict(type='mode_action', action='jump'))
            room.mode_input(slot, dict(type='mode_input', held=JUMP, x=0, y=0))
        for _ in range(65):
            room.step()
        self.assertEqual((first.y, second.y), (cart.TOP, cart.TOP))
        room.mode_input(1, dict(type='mode_input', held=SHOOT, x=0, y=0))
        for _ in range(22):
            room.step()
        self.assertTrue(any(event[2] == 'shoot_pistol' for event in world.events))
        self.assertEqual((first.x, second.x), (round(cart.x) + 35, round(cart.x) + 70))
        self.assertEqual(room.snapshot()['world']['encounter']['rail_cart'], (cart.x, cart.speed))
        for slot in (1, 2):
            room.mode_input(slot, dict(type='mode_input', held=JUMP, x=-1, y=0))
            room.mode_input(slot, dict(type='mode_action', action='jump'))
        for _ in range(65):
            room.step()
        self.assertLess(second.x, cart.x)
        self.assertEqual(cart.speed, 0.)
