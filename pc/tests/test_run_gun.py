"""Regression checks for the PC, browser and room's shared side-view rules."""
import unittest
from unittest.mock import patch

import pygame

from game_core.entities import Player
from game_core import config
from game_core.modes.run_gun.feedback import CombatFeedback
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.mission import WAVE_TIMES, WINCH_TICKS
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.stage import CARGO_FLOOR, CARGO_X
from game_core.modes.run_gun.view import SideView


class SideViewTests(unittest.TestCase):
    def test_reaching_the_end_ramp_from_the_low_deck_lands_on_the_evacuation_platform(self):
        for stage in range(3):
            with self.subTest(stage=stage):
                game = RunGun(stage)
                game.x, game.y = game.length - 1410, 474
                game.safe_until = 200
                game.keys = {pygame.K_d}
                for _ in range(130):
                    game.step()
                self.assertGreater(game.x, game.ramps[-1][2] + 95)
                self.assertEqual(game.y, 400)
                self.assertTrue(game.grounded)

    def test_harbor_cargo_and_defense_score_only_after_reaching_the_exit(self):
        game = RunGun(practice=True)
        world = game.encounter
        game.safe_until = 2000
        game.x, game.y = CARGO_X, CARGO_FLOOR
        game.keys = {pygame.K_f}
        for _ in range(3):
            game.step()
        self.assertTrue(game.mission.cargo)
        self.assertEqual(sum(unit.get('reinforcement', False) for unit in world.units), 2)
        self.assertEqual(game.score, 0)

        world.boss['hp'] = 0
        game.x, game.y = game.mission.winch_x, 400
        game.step()
        self.assertEqual(game.mission.winch_at, world.clock)
        game.keys = {pygame.K_d}
        for _ in range(WINCH_TICKS - 1):
            game.step()
        self.assertEqual(game.state, 'playing')
        self.assertEqual(sum(unit.get('reinforcement', False) for unit in world.units), 6)
        game.step()
        self.assertEqual((game.state, game.score, game.cargo_secured), ('won', 1500, True))

    def test_room_uses_one_winch_and_scales_reinforcements_when_they_spawn(self):
        room = RunGunRoom(player_slots=(1, 2, 3, 4))
        lead = room.actors[0]
        lead.encounter.boss['hp'] = 0
        for actor in room.actors:
            actor.x, actor.y = lead.mission.winch_x, 400
            actor.keys = {pygame.K_f}
            actor.safe_until = 500
        room.step()
        for _ in range(WAVE_TIMES[0]):
            room.step()
        world = room.snapshot()['world']
        self.assertEqual(world['winch'], WAVE_TIMES[0])
        self.assertEqual(world['winch_at'], 1)
        reinforcements = [unit for unit in lead.encounter.units if unit.get('reinforcement')]
        self.assertEqual({unit['kind']: unit['max_hp'] for unit in reinforcements}, {'sentry': 7.5, 'jelly': 5})
        self.assertEqual(len(reinforcements), 2)

        for actor in room.actors:
            actor.state, actor.hp = 'down', 0
        room.step()
        self.assertIsNone(lead.mission.winch_at)
        self.assertFalse(any(unit.get('reinforcement') for unit in lead.encounter.units))
        self.assertTrue(all(actor.state == 'playing' for actor in room.actors))

    def test_ice_wall_freezes_and_blocks_and_water_support_is_visible_in_room(self):
        room = RunGunRoom()
        ice, water = room.actors
        world = ice.encounter
        ice.player.character, water.player.character = 'ice', 'water'
        ice.x, ice.y, ice.hp = 371, 400, 2
        ice.command('skill1')
        shot = [441, 370, -2, 0, 80, 0]
        world.shots.append(shot)
        room.step()
        self.assertGreater(world.units[0]['frozen_until'], world.clock)
        self.assertNotIn(shot, world.shots)
        self.assertIn('ice_cast', [row[2] for row in world.events])
        water.command('skill1')
        water.command('skill2')
        self.assertEqual(ice.hp, 3)
        players = room.snapshot()['players']
        self.assertEqual([p['boost'] for p in players], [6016, 6016])

    def test_room_interpolates_both_players_between_snapshots(self):
        room = RunGunRoom()
        for slot in (1, 2):
            room.mode_input(slot, dict(type='mode_input', x=1, y=0, held=0))
        client = SideView()
        local, peer = [], []
        for frame in range(90):
            room.step()
            if frame % 2 == 0:
                state = dict(room.snapshot(), paused=False)
            with patch('game_core.modes.run_gun.view.monotonic', return_value=frame / 60):
                points = client._positions(state, reset=frame == 0)
            local.append(points[1][0])
            peer.append(points[2][0])
        for positions in (local, peer):
            self.assertGreaterEqual(len(set(positions)), 87)
        state['players'][0]['x'] += 500
        state['world']['clock'] += 2
        with patch('game_core.modes.run_gun.view.monotonic', return_value=1.5):
            self.assertEqual(client._positions(state, False)[1][0], state['players'][0]['x'])

    def test_fixed_turret_warns_then_fires_and_cover_stops_the_round(self):
        game = RunGun()
        world = game.encounter
        turret = world.units[0]
        game.x, game.y = 265, 400
        world.cover = [pygame.Rect(356, 342, 65, 58)]
        world.advance([game])
        warning = turret['fire']
        self.assertGreater(warning, world.clock)
        self.assertFalse(world.shots)
        while world.clock < warning:
            world.advance([game])
        self.assertTrue(world.shots)
        self.assertEqual(turret['x'], 465)
        for _ in range(80):
            world.advance([game])
        self.assertFalse(any(b[0] < 350 and abs(b[1]-375)<18 for b in world.shots))

    def test_directional_shots_crouch_on_ground_and_aim_down_in_air(self):
        for grounded in (True,False):
            for x,y in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1)):
                with self.subTest(grounded=grounded,x=x,y=y):
                    game=RunGun()
                    game.grounded=grounded
                    game.y=400 if grounded else 240
                    game.keys={pygame.K_j}
                    if x:game.keys.add(pygame.K_a if x<0 else pygame.K_d)
                    if y:game.keys.add(pygame.K_w if y<0 else pygame.K_s)
                    game.step()
                    crouching = grounded and (x, y) == (0, 1)
                    ax, ay = (1, 0) if crouching else (x, y)
                    self.assertEqual(game.crouching, crouching)
                    self.assertEqual(game.aim, (ax, ay))
                    bullet = game.bullets[0]
                    mx, my = game.encounter.events[0][3:5]
                    dx, dy = bullet.x - mx, bullet.y - my
                    self.assertAlmostEqual(dx * ay - dy * ax, 0)
                    self.assertGreater(dx * ax + dy * ay, 0)

    def test_opening_turret_is_in_the_default_horizontal_firing_lane(self):
        game = RunGun()
        game.keys = {pygame.K_j}
        for _ in range(180):
            game.step()
        self.assertEqual(game.encounter.units[0]['hp'], 0)

    def test_pistol_round_covers_two_screen_widths_even_if_the_shooter_turns_back(self):
        game = RunGun()
        game.x, game.y = 3000, 150
        game.keys = {pygame.K_j}
        game.step()
        shot = game.bullets[0]
        muzzle = game.encounter.events[0][3]
        game.keys = {pygame.K_a}
        for _ in range(180):
            if not game.bullets:
                break
            game.step()
        self.assertFalse(game.bullets)
        self.assertLess(game.x, 2800)
        self.assertAlmostEqual(shot.x - muzzle, 2 * game.WIDTH, delta=2 * shot.speed)

    def test_original_projectile_appearance_survives_the_coop_snapshot(self):
        for weapon in ('pistol', 'rifle', 'shotgun', 'sniper'):
            with self.subTest(weapon=weapon), patch('game_core.entities.random.random', return_value=0):
                player = Player()
                room = RunGunRoom()
                actor = room.actors[0]
                for equipped in (player, actor.player):
                    equipped.current_weapon = weapon
                    equipped.weapon_upgrades['shotgun'] = 1
                actor.keys = {pygame.K_j}
                room.step()
                expected = [(shot.radius, shot.color) for shot in player.shoot(0)]
                self.assertEqual([(shot.radius, shot.color) for shot in actor.bullets], expected)
                world = room.snapshot()['world']
                self.assertTrue(all(len(row) == 6 for row in world['bullets']))
                self.assertEqual([(shot.radius, shot.color) for shot in SideView.snapshot_bullets(world)], expected)

    def test_lower_core_accepts_standing_horizontal_fire(self):
        game=RunGun(2)
        game.encounter.boss['hp']=0
        game.x,game.y=game.EXIT-115,400
        game.keys={pygame.K_j}
        for _ in range(25):
            game.step()
        self.assertGreater(game.objectives[1],0)

    def test_coop_uses_one_encounter_clock_and_one_boss_health_pool(self):
        room=RunGunRoom()
        room.step()
        first,second=room.actors
        self.assertIs(first.encounter,second.encounter)
        self.assertEqual(first.encounter.clock,1)
        boss=first.encounter.boss
        start=(boss['x']-100,boss['y'])
        first.encounter.damage(boss, 3, start, (255, 225, 80))
        self.assertEqual(room.snapshot()['world']['encounter']['boss']['hp'],boss['max_hp']-3)

    def test_coop_enemy_health_by_team_size_across_stages(self):
        for count, factor in enumerate((1, 1.5, 2, 2.5), 1):
            room = RunGunRoom(player_slots=tuple(range(1, count + 1)))
            for stage in range(3):
                with self.subTest(count=count, stage=stage):
                    room.start_stage(stage)
                    solo = RunGun(stage)
                    actor = room.actors[0]
                    for unit, base in zip(actor.encounter.units, solo.encounter.units, strict=True):
                        hp = base['max_hp'] * factor
                        self.assertEqual((unit['hp'], unit['max_hp']), (hp, hp))
                    self.assertEqual(actor.crabs, [[x, hp * factor] for x, hp in solo.crabs])

    def test_four_player_room_shares_camera_rescue_and_stage_progress(self):
        room = RunGunRoom(player_slots=(1, 2, 3, 4))
        first, _, third, fourth = room.actors
        fourth.x = 1200
        room.step()
        self.assertLessEqual(fourth.x - first.x, 720)
        self.assertTrue(all(actor.encounter is first.encounter for actor in room.actors))
        self.assertEqual(first.encounter.clock, 1)

        fourth.x, fourth.y, fourth.hp, fourth.state = first.x, first.y, 0, 'down'
        first.keys = {pygame.K_f}
        for _ in range(72):
            room.step()
        self.assertEqual((fourth.hp, fourth.state), (1, 'playing'))

        room.remove_player(3)
        self.assertTrue(room.snapshot()['world']['choice'])
        self.assertNotIn(third, first.party)
        room.mode_input(4, {'type': 'mode_action', 'action': 'continue_solo'})
        self.assertFalse(room.snapshot()['world']['choice'])
        room.start_stage(1)
        self.assertEqual([p['slot'] for p in room.snapshot()['players']], [1, 2, 4])
        self.assertEqual(room.actors[3].party, (room.actors[0], room.actors[1], room.actors[3]))

    def test_turrets_clear_their_cover_and_the_previous_blocked_turret_can_be_destroyed(self):
        for stage in range(3):
            game = RunGun(stage)
            for unit in game.encounter.units:
                if unit['kind'] == 'turret':
                    self.assertEqual(game.encounter.box(unit).collidelist(game.encounter.cover), -1, (stage, unit))

        game = RunGun()
        turret = next(unit for unit in game.encounter.units if unit['kind'] == 'turret' and abs(unit['x'] - 3830) < 50)
        game.x, game.y = 4080, 337
        game.facing = -1
        game.keys = {pygame.K_j}
        for _ in range(130):
            game.step()
        self.assertEqual(turret['hp'], 0)

    def test_hits_and_defeats_render_and_play_once_per_snapshot(self):
        room = RunGunRoom()
        turret = room.actors[0].encounter.units[0]
        room.actors[0].keys = {pygame.K_j}
        for _ in range(240):
            room.step()
            if not turret['hp']:
                break
        world = room.snapshot()['world']['encounter']
        events = world['feedback']
        self.assertEqual([event[2] for event in events[-2:]], ['hit', 'kill'])
        feedback = CombatFeedback()
        with patch('game_core.modes.run_gun.feedback.play_sound') as sound:
            for _ in range(2):
                feedback.sync(events, world['clock'], 0, 960)
            self.assertEqual([call.args[0] for call in sound.call_args_list].count('hit'), 1)
            self.assertEqual([call.args[0] for call in sound.call_args_list].count('kill'), 1)
        self.assertTrue(feedback.explosions and feedback.particles)
        feedback.sync((), world['clock'] + 26, 0, 960)
        self.assertFalse(feedback.explosions or feedback.particles)

    def test_space_jumps_and_campaign_skill_bindings_are_inherited(self):
        game = RunGun(controls={'p1_skill1': pygame.K_v})
        game.player.character = 'ice'

        def press(key, modifiers=0):
            game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=modifiers),
                        pygame.event.Event(pygame.KEYUP, key=key)], 0, False, None)

        with patch.object(config, 'SCR', game.surface), patch('game_core.modes.run_gun.game.draw_scene'):
            press(pygame.K_k)
            self.assertFalse(game.cast_ready)
            self.assertEqual(game.jump_buffer, 0)
            press(pygame.K_v)
            press(pygame.K_l)
            self.assertEqual(set(game.cast_ready), {'ice_floor', 'ice_balls'})
            self.assertEqual(game.jump_buffer, 0)
            self.assertFalse(game.pressed('lock'))
            press(pygame.K_4)
            self.assertEqual(game.player.character, 'radiation')
            press(pygame.K_r)
            press(pygame.K_SPACE, pygame.KMOD_LSHIFT)
            self.assertIsNotNone(game.radiation.darts)
            self.assertIsNotNone(game.radiation.laser)
            self.assertEqual(game.jump_buffer, 0)
            press(pygame.K_SPACE)
            self.assertEqual(game.jump_buffer, 6)
