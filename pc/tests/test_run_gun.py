"""Regression checks for the PC, browser and room's shared side-view rules."""
import json
import math
import unittest
from unittest.mock import patch

import pygame

from game_core.entities import Player, Bullet
from game_core import config
from game_core.controls import DEFAULT_CONTROLS
from game_core.modes.run_gun.controls import SHOOT, scene_projection
from game_core.modes.run_gun.feedback import CombatFeedback, draw_skill
from game_core.modes.run_gun.game import RunGun
from game_core.modes.run_gun.mission import WAVE_TIMES, WINCH_TICKS
from game_core.modes.run_gun.room import RunGunRoom
from game_core.modes.run_gun.skills import shatter_ice
from game_core.modes.run_gun.stage import CARGO_FLOOR, CARGO_X
from game_core.modes.run_gun.view import SideView
from game_core.render import RenderSurface
from online.shared.protocol import UNIFIED_VERSION, decode


class SideViewTests(unittest.TestCase):
    def test_off_angle_pointer_rounds_reach_and_damage_the_target_on_both_clients(self):
        for web, size in ((False, (960, 540)), (True, (960, 720)), (True, (480, 1039))):
            for position in ((387, 282), (305, 220), (260, 306)):
                with self.subTest(web=web, size=size, target=position), patch.object(config, 'SCR', pygame.Surface(size)):
                    actor = RunGun(web_controls=web, auto_fire=False)
                    unit = actor.encounter.units[0]
                    unit['x'], unit['y'] = position
                    hp = unit['hp']
                    tx, ty = actor.encounter.box(unit).center
                    lens = scene_projection(config.SCR, actor)
                    pos = (round((tx - lens.camera) * lens.scale + lens.origin[0]),
                           round(ty * lens.scale + lens.origin[1]))
                    actor.play_pointer_down('mouse', pos)
                    actor.step()
                    actor.mouse_up()
                    actor.consume_presses()
                    angle = actor.bullets[0].angle
                    self.assertGreater(abs(angle - 45 * round(angle / 45)), 8)
                    for _ in range(43):
                        actor.step()
                    self.assertEqual(unit['hp'], hp - config.CAMPAIGN_BULLET_DAMAGE['pistol'])

    def test_keyboard_can_hold_an_intermediate_pitch_and_release_stops_quickly(self):
        actor = RunGun(auto_fire=False)
        actor.keys = {pygame.K_LCTRL, pygame.K_UP}
        for _ in range(13):
            actor.step()
        self.assertAlmostEqual(math.degrees(math.atan2(actor.aim[1], actor.aim[0])), -26, places=2)
        actor.keys = {pygame.K_LCTRL, pygame.K_j}
        actor.step()
        self.assertAlmostEqual(actor.bullets[0].angle, 64, places=2)
        actor.keys = {pygame.K_d}
        for _ in range(12):
            actor.step()
        actor.keys.clear()
        stop = actor.x
        for _ in range(4):
            actor.step()
        self.assertEqual(actor.vx, 0)
        self.assertLess(actor.x - stop, 7)

    def test_portrait_aim_follows_the_physical_diagonal_swipe(self):
        actor = RunGun(touch=True)
        canvas = pygame.Surface((480, 1039))
        size = (390, 844)
        scale = size[0] / canvas.get_width()
        with patch.multiple(config, SCR=canvas, VIEW_SCALE=scale, VIEW_OFFSET=(0, 0), WEB_SAFE_INSETS=(0, 0, 0, 0)), \
             patch.object(pygame.display, 'get_window_size', return_value=size), \
             patch('game_core.modes.run_gun.game.draw_scene'):
            x, y = (pos * scale for pos in actor.buttons()['shoot'].center)
            start = pygame.event.Event(pygame.FINGERDOWN, finger_id=7, x=x / size[0], y=y / size[1])
            swipe = pygame.event.Event(pygame.FINGERMOTION, finger_id=7,
                                       x=(x + 32) / size[0], y=(y - 32) / size[1])
            actor.frame([start, swipe], 0, False, None)
        ax, ay = actor.room_input()[-1]
        self.assertAlmostEqual(math.degrees(math.atan2(ay, ax)), -45, delta=1)

    def test_escape_pauses_and_exit_hold_returns_to_the_side_mode_menu(self):
        from game_core.arcade import RunGunMenu
        from game_core.game import Game

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        app = Game(desktop_controls=True)
        app.player.character, app.player.current_weapon = 'fire', 'sniper'
        app.player.owned_characters.append('fire')
        app.player.owned_weapons.append('sniper')
        menu = RunGunMenu(app)
        menu.solo()
        actor = menu.active
        self.assertEqual((actor.player.character, actor.player.current_weapon), (None, 'pistol'))
        self.assertEqual((actor.player.owned_characters, actor.player.owned_weapons), ([], ['pistol']))
        actor.start_stage(0)

        def frame(*events):
            self.assertTrue(menu.frame(events, 1 / 60, False, app.font_small, window))

        escape = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n)
        release = pygame.event.Event(pygame.KEYUP, key=pygame.K_n)
        frame(escape)
        self.assertEqual(actor.state, 'paused')
        with patch.object(pygame.time, 'get_ticks', return_value=1000) as ticks:
            frame(press, release)
            ticks.return_value += config.EXIT_HOLD_MS
            frame()
            self.assertIs(menu.active, actor)
            frame(press)
            self.assertIsNone(app.exit_prompt)
            ticks.return_value += config.EXIT_HOLD_MS - 1
            frame()
            self.assertIs(menu.active, actor)
            ticks.return_value += 1
            frame()
        self.assertIs(menu.active, menu.menu)

    def test_pause_settings_apply_without_moving_the_side_view_character(self):
        from game_core.arcade import RunGunMenu
        from game_core.game import Game
        from game_core.modes.run_gun.art import draw_hero
        from game_core.sounds import music_volume_percent, set_music_volume_percent

        pygame.init()
        self.addCleanup(pygame.quit)
        self.addCleanup(set_music_volume_percent, music_volume_percent())
        set_music_volume_percent(60)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        app = Game(desktop_controls=True)
        menu = RunGunMenu(app)
        menu.solo()
        actor = menu.active
        actor.start_stage(0)
        actor.state = 'paused'

        def frame(*buttons):
            events = [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.center) for button in buttons]
            self.assertTrue(menu.frame(events, 0, False, app.font_small, window))

        (_, louder), (_, zoom_in) = app._pause_settings_rects()
        position = actor.x, actor.y, actor.camera
        with patch('game_core.modes.run_gun.art.draw_hero', wraps=draw_hero) as hero:
            frame()
            before, x, y, *_ = hero.call_args.args
            frame(louder, zoom_in, app._pause_quality_rects()[1])
            after, *_ = hero.call_args.args
        self.assertEqual((music_volume_percent(), app.actor_scale_percent, app.desktop_quality), (70, 105, 4))
        self.assertAlmostEqual(after.scale, before.scale * 1.05)
        self.assertEqual(after.point((x, y)), before.point((x, y)))
        self.assertEqual((actor.x, actor.y, actor.camera), position)
        self.assertEqual(actor.state, 'paused')

    def test_reaching_the_end_ramp_from_the_low_deck_lands_on_the_evacuation_platform(self):
        for stage in range(3):
            with self.subTest(stage=stage):
                game = RunGun(stage)
                game.mission.operations.index = len(game.mission.operations.route)
                game.mission.sortie.finished_at = 0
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
        game.mission.operations.index = len(game.mission.operations.route)
        game.x, game.y = game.mission.winch_x, 400
        game.mission.sortie.finished_at = 0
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
        lead.mission.operations.index = len(lead.mission.operations.route)
        lead.mission.sortie.finished_at = 0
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
        self.assertCountEqual([unit['kind'] for unit in reinforcements], ['sentry', 'jelly'])
        for unit in reinforcements:
            self.assertEqual(unit['max_hp'], {'sentry': 6, 'jelly': 4}[unit['kind']])

        for actor in room.actors:
            actor.state, actor.hp = 'down', 0
        room.step()
        self.assertIsNone(lead.mission.winch_at)
        self.assertFalse(any(unit.get('reinforcement') for unit in lead.encounter.units))
        self.assertTrue(all(actor.state == 'playing' for actor in room.actors))

    def test_field_freeze_and_linked_ice_fan_are_visible_in_room(self):
        room = RunGunRoom()
        ice, water = room.actors
        world = ice.encounter
        ice.player.character, water.player.character = 'ice', 'water'
        ice.x, ice.y, ice.hp = 371, 400, 2
        turret = world.units[0]
        distant = world.add('sentry', 1400, 390, 3)
        incoming = world.spawn('sentry', 1450)
        world.boss['engaged'] = True
        ice.command('skill1')
        self.assertEqual((turret['frozen_until'], distant['frozen_until']), (120, 120))
        self.assertEqual(world.boss['frozen_until'], 60)
        self.assertEqual(incoming['frozen_until'], 0)
        self.assertEqual(turret['hp'], turret['max_hp'])
        shatter_ice(ice, 'unit', turret, world.box(turret).center)
        self.assertEqual(turret['frozen_until'], 120)
        self.assertTrue(all(until == 120 for _, until in world.frozen_crabs.values()))
        units = room.snapshot()['world']['encounter']['units']
        self.assertEqual(next(unit for unit in units if unit['id'] == turret['id'])['frozen_until'], 120)
        self.assertIn('ice_cast', [row[2] for row in world.events])

        ice.manual_aim = (1, -1)
        ice.command('skill2')
        ice_rounds = [effect for effect in ice.effects if effect[0] == 'ice_ball']
        self.assertEqual(len(ice_rounds), 8)
        links = [row for row in room.snapshot()['world']['effects'] if row[0] == 'ice_link']
        self.assertEqual(len(links), 7)
        for link, left, right in zip(links, ice_rounds, ice_rounds[1:]):
            self.assertEqual(link[1:5], left[1:3] + right[1:3])
        self.assertTrue(all(dx - dy > 0 for _, _, _, dx, dy, _ in ice_rounds))
        self.assertLess(ice_rounds[0][3] + ice_rounds[0][4], 0)
        self.assertGreater(ice_rounds[-1][3] + ice_rounds[-1][4], 0)

        water.command('skill1')
        water.command('skill2')
        self.assertEqual(ice.hp, 3)
        self.assertEqual([p['boost'] for p in room.snapshot()['players']], [world.clock * 1000 // 60 + 6000] * 2)

    def test_throw_lifts_and_falls_before_one_grenade_blast(self):
        game = RunGun()
        world = game.encounter
        world.units.clear()
        game.crabs.clear()
        target = world.add('turret', 730, 450, 2)
        game.command('skill1')
        start_y = game.effects[0][2]
        trajectory = []
        for _ in range(84):
            game.step()
            if not game.effects:
                break
            trajectory.append(game.effects[0][2])
        self.assertLess(min(trajectory), start_y - 70)
        self.assertGreater(trajectory[-1], start_y + 30)
        self.assertEqual(target['hp'], 0)
        blasts = [event for event in world.events if event[2] == 'evac_grenade_blast']
        self.assertEqual(len(blasts), 1)
        feedback = CombatFeedback()
        feedback.sync(blasts, world.clock, 0, 960, audible=False)
        self.assertTrue(feedback.rings and feedback.explosions and feedback.particles)

    def test_fire_shield_blocks_two_hits_and_fireball_keeps_its_fan(self):
        room = RunGunRoom(player_slots=(1, 2, 3))
        fire, ally, down = room.actors
        world = fire.encounter
        world.units.clear()
        fire.player.character = 'fire'
        down.state, down.hp = 'down', 0
        fire.command('skill1')
        self.assertEqual([player['shield'] for player in room.snapshot()['players']],
                         [(3000, 2), (3000, 2), (0, 0)])
        ally.take_hit((ally.x, ally.y - 25), 0, fallen=False, cooperative=True)
        self.assertEqual((ally.hp, ally.player.fire_shield_hits, fire.player.fire_shield_hits), (3, 1, 2))
        for hp, shields in ((3, 1), (3, 0), (2, 0)):
            world.shots.append([fire.x, fire.y - 26, 0, 0, world.clock + 10, 0])
            room.step()
            self.assertEqual((fire.hp, fire.player.fire_shield_hits), (hp, shields))
            self.assertEqual(world.events[-1][2], 'evac_fire_block' if hp == 3 else 'player_hit')
            for _ in range(24):
                room.step()
        fire.command('skill2')
        self.assertEqual([effect[0] for effect in fire.effects],
                         ['fireball', 'fire_rocket', 'fireball', 'fire_rocket', 'fireball'])
        slopes = [dy / dx for _, _, _, dx, dy, _ in fire.effects]
        self.assertEqual(slopes, sorted(slopes))
        self.assertAlmostEqual(slopes[0], -slopes[-1])

    def test_water_boost_increases_fire_rate_running_speed_and_jump_height(self):
        normal, boosted = RunGun(auto_fire=False), RunGun(auto_fire=False)
        boosted.player.character = 'water'
        boosted.command('skill2')
        travel = []
        for game in (normal, boosted):
            game.player.last_shot_time = 0
            game.keys = {pygame.K_d, pygame.K_k}
            game.command('jump')
            ys = [game.y]
            for _ in range(31):
                game.step()
                ys.append(game.y)
            travel.append((game.vx, ys[0] - min(ys)))
        self.assertAlmostEqual(travel[1][0] / travel[0][0], 1.25)
        self.assertAlmostEqual(travel[1][1] / travel[0][1], 1.20, delta=.02)
        self.assertFalse(normal.player.can_shoot(350))
        self.assertTrue(boosted.player.can_shoot(350))

    def test_radiation_airstrike_syncs_three_bombs_and_credits_the_caster(self):
        if not pygame.display.get_surface():
            pygame.display.set_mode((640, 360), pygame.HIDDEN)
            self.addCleanup(pygame.display.quit)
        room = RunGunRoom()
        engineer, ally = room.party
        world = engineer.encounter
        engineer.player.owned_characters.extend(('radiation', 'ice'))
        engineer.command('hero', 'radiation')
        engineer.crabs.clear()
        world.units.clear()
        targets = [world.add('turret', x, 300, 8) for x in (145, 370, 680)]
        for target in targets:
            target['frozen_until'] = 300
        message = dict(type='mode_action', epoch=room.epoch, seq=1, match_id='test', action='skill3')
        room.mode_input(ally.slot, decode(json.dumps(message), UNIFIED_VERSION))
        self.assertFalse(world.skill_airstrikes)
        room.mode_input(engineer.slot, decode(json.dumps(message), UNIFIED_VERSION))
        engineer.command('skill3')
        self.assertEqual(len(world.skill_airstrikes), 1)
        engineer.command('hero', 'ice')
        impacts = set()

        with patch('game_core.modes.run_gun.skills.random.choice',
                   side_effect=[world.box(target).center for target in targets]) as pick:
            for _ in range(26):
                room.step()
            state = json.loads(json.dumps(room.snapshot()))
            effects = state['world']['effects']
            self.assertEqual([row[0] for row in effects], ['airstrike_plane', 'airstrike_bomb'])
            canvas = pygame.Surface((960, 540))
            surface = RenderSurface(canvas, canvas.get_size(), canvas.get_size(), (0, 0))
            for effect in effects:
                draw_skill(surface, effect, state['world']['camera'], state['world']['clock'])
            self.assertNotEqual(canvas.get_at((round(effects[0][1]), round(effects[0][2])))[:3], (0, 0, 0))
            for _ in range(114):
                room.step()
                impacts.update(event[0] for event in world.events if event[2] == 'evac_airstrike_impact')

        self.assertEqual(pick.call_count, 3)
        self.assertEqual(len(impacts), 3)
        for target in targets:
            self.assertEqual(target['max_hp'] - target['hp'], 4)
        self.assertEqual(room.combat_stats.snapshot()['characters'], [('radiation', 0, 12)])
        self.assertFalse(world.skill_airstrikes)

    def test_radiation_airstrike_has_keyboard_and_touch_controls(self):
        for web, size in ((False, (960, 540)), (True, (960, 540)), (True, (480, 1039))):
            with self.subTest(web=web, size=size), patch.object(config, 'SCR', pygame.Surface(size)):
                actor = RunGun(touch=True, web_controls=web)
                self.assertNotIn('skill3', actor.buttons())
                actor.player.character = 'radiation'
                self.assertEqual(actor.key_command(pygame.K_o), ('skill3', None))
                button = actor.buttons()['skill3']
                self.assertEqual(actor.touch_down(1, button.center), 'skill3')
                actor.command('skill3')
                self.assertEqual(len(actor.encounter.skill_airstrikes), 1)

    def test_radiation_slot_arms_directional_laser_until_bullets_return(self):
        room = RunGunRoom()
        engineer = room.actors[0]
        world = engineer.encounter
        engineer.player.character = 'radiation'
        engineer.safe_until = 400
        world.cover.append(pygame.Rect(250, 320, 35, 75))
        target, turret = world.add('turret', 190, 374, 3), world.units[0]
        room.mode_input(1, dict(type='mode_action', action='skill1'))
        for _ in range(12):
            room.step()
        player = room.snapshot()['players'][0]
        self.assertEqual(player['laser_until'], 4000)
        self.assertIsNone(player['radiation'][0])
        self.assertEqual(target['hp'], target['max_hp'])

        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=SHOOT))
        room.step()
        start, end = room.snapshot()['players'][0]['radiation'][0][5]
        self.assertEqual((end[0], end[1]), (250, int(start[1])))
        self.assertLess(target['hp'], target['max_hp'])
        self.assertEqual(turret['hp'], turret['max_hp'])
        self.assertFalse(engineer.bullets)

        room.mode_input(1, dict(type='mode_input', x=0, y=-1, held=SHOOT))
        room.step()
        start, end = engineer.radiation.beam
        self.assertEqual(start[0], end[0])
        self.assertLess(end[1], start[1])
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=0))
        room.mode_input(1, dict(type='mode_action', action='skill2'))
        room.step()
        beam, darts = room.snapshot()['players'][0]['radiation']
        self.assertIsNone(beam)
        self.assertIsNotNone(darts)
        while world.clock * 1000 // 60 < player['laser_until']:
            room.step()
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=SHOOT))
        room.step()
        self.assertIsNone(engineer.radiation.beam)
        self.assertTrue(engineer.bullets)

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
        for _ in range(260):
            game.step()
        self.assertEqual(game.encounter.units[0]['hp'], 0)

    def test_pistol_round_covers_two_screen_widths_even_if_the_shooter_turns_back(self):
        game = RunGun(auto_fire=False)
        game.x, game.y = 3000, 150
        game.keys = {pygame.K_j}
        game.step()
        shot = game.bullets[0]
        muzzle = game.encounter.events[0][3]
        game.keys = {pygame.K_a}
        for _ in range(shot.max_lifetime * 60 // 1000 + 3):
            if not game.bullets:
                break
            game.step()
        self.assertFalse(game.bullets)
        self.assertLess(game.x, 2800)
        self.assertAlmostEqual(shot.x - muzzle, 2 * game.WIDTH, delta=2 * shot.speed)

    def test_original_projectile_appearance_survives_the_coop_snapshot(self):
        for weapon in ('pistol', 'rifle', 'sniper'):
            with self.subTest(weapon=weapon), patch('game_core.modes.run_gun.game.random.random', return_value=.20):
                player = Player()
                room = RunGunRoom()
                actor = room.actors[0]
                for equipped in (player, actor.player):
                    equipped.current_weapon = weapon
                actor.keys = {pygame.K_j}
                room.step()
                expected = [(shot.radius, shot.color) for shot in player.shoot(0)]
                self.assertEqual([(shot.radius, shot.color) for shot in actor.bullets], expected)
                world = room.snapshot()['world']
                self.assertTrue(all(len(row) == 6 for row in world['bullets']))
                self.assertEqual([(shot.radius, shot.color) for shot in SideView.snapshot_bullets(world)], expected)

    def test_shotgun_fires_five_evenly_spaced_pellets_in_coop(self):
        room = RunGunRoom()
        actor = room.actors[0]
        actor.player.current_weapon = 'shotgun'
        actor.keys = {pygame.K_j}
        room.step()
        shots = list(SideView.snapshot_bullets(room.snapshot()['world']))
        self.assertEqual([round(shot.angle) for shot in shots], [72, 81, 90, 99, 108])
        self.assertTrue(all(shot.weapon_name == 'shotgun' for shot in shots))

    def test_base_rifle_can_fire_a_red_round_that_blasts_nearby_enemies(self):
        room = RunGunRoom()
        actor = room.actors[0]
        world = actor.encounter
        world.units.clear()
        world.cover.clear()
        actor.crabs.clear()
        actor.player.current_weapon = 'rifle'
        actor.keys = {pygame.K_j}
        with patch('game_core.modes.run_gun.game.random.random', return_value=.199):
            room.step()
        shot, = actor.bullets
        rendered, = SideView.snapshot_bullets(room.snapshot()['world'])
        self.assertTrue(shot.rifle_explosive)
        self.assertEqual(rendered.color, (255, 55, 45))
        target = world.add('turret', shot.x + 135, shot.y, 20)
        nearby = world.add('turret', shot.x + 135, shot.y - 75, 20)
        actor.keys.clear()
        for _ in range(30):
            room.step()
            if not actor.bullets:
                break
        self.assertLess(target['hp'], target['max_hp'])
        self.assertLess(nearby['hp'], nearby['max_hp'])
        self.assertTrue(any(event[2] == 'evac_rifle_blast' for event in world.events))

    def test_sniper_round_stops_at_first_side_view_target(self):
        actor = RunGun(auto_fire=False)
        bullet = Bullet(100, 100, config.WEAPON_DEFS['sniper'], 'sniper')
        first = {'hp': 20, 'kind': 'turret'}
        second = {'hp': 20, 'kind': 'turret'}
        targets = [('unit', first, pygame.Rect(120, 90, 10, 20)),
                   ('unit', second, pygame.Rect(150, 90, 10, 20))]
        with patch.object(actor.terrain, 'ground_contact', return_value=None), \
             patch.object(actor, 'bullet_targets', return_value=targets), \
             patch.object(actor, 'apply_shot_hit') as hit:
            impact = actor.bullet_hit((100, 100), (180, 100), bullet)
        self.assertIsNotNone(impact)
        self.assertEqual(hit.call_count, 1)
        self.assertIs(hit.call_args.args[1], first)

    def test_every_fourth_sniper_shot_guides_without_splitting_in_coop(self):
        room = RunGunRoom()
        actor = room.actors[0]
        encounter = actor.encounter
        encounter.units.clear()
        encounter.cover.clear()
        encounter.canisters.clear()
        actor.crabs.clear()
        actor.player.owned_weapons.append('sniper')
        room.mode_input(1, dict(type='mode_action', action='weapon', key='sniper'))
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=SHOOT))

        fired = []
        for _ in range(720):
            previous = actor.player.last_shot_time
            room.step()
            if actor.player.last_shot_time != previous:
                fired.append(getattr(actor.bullets[-1], 'sniper_missile', False))
                if len(fired) == 8:
                    break
        self.assertEqual(fired, [False, False, False, True] * 2)
        missile = actor.bullets[-1]
        actor.bullets[:] = [missile]
        room.mode_input(1, dict(type='mode_input', x=0, y=0, held=0))
        rendered, = SideView.snapshot_bullets(room.snapshot()['world'])
        self.assertTrue(rendered.sniper_missile)
        target = encounter.add('turret', missile.x + 135, missile.y - 58, 20)

        room.step()
        self.assertLess(missile.angle, 90)
        for _ in range(45):
            room.step()
            if missile not in actor.bullets:
                break
        self.assertLess(target['hp'], target['max_hp'])
        self.assertTrue(any(event[2] == 'evac_blast' for event in encounter.events))
        self.assertFalse(actor.bullets)
        self.assertFalse(list(SideView.snapshot_bullets(room.snapshot()['world'])))

    def test_lower_core_accepts_standing_horizontal_fire(self):
        game=RunGun(2)
        game.encounter.boss['hp']=0
        game.mission.operations.index = len(game.mission.operations.route)
        game.x,game.y=game.EXIT-115,400
        game.mission.sortie.finished_at = 0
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
        for count, factor in enumerate((1, 1.3, 1.6, 1.9), 1):
            room = RunGunRoom(player_slots=tuple(range(1, count + 1)))
            for stage in range(3):
                with self.subTest(count=count, stage=stage):
                    room.start_stage(stage)
                    solo = RunGun(stage)
                    actor = room.actors[0]
                    for unit, base in zip(actor.encounter.units, solo.encounter.units, strict=True):
                        self.assertEqual(unit['max_hp'], config.round_enemy_hp(base['max_hp'] * factor))
                        self.assertEqual(unit['hp'], unit['max_hp'])
                    for (x, hp), (base_x, base_hp) in zip(actor.crabs, solo.crabs, strict=True):
                        self.assertEqual(x, base_x)
                        self.assertEqual(hp, config.round_enemy_hp(base_hp * factor))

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
        for _ in range(200):
            game.step()
        self.assertEqual(turret['hp'], 0)

    def test_hits_and_defeats_render_and_play_once_per_snapshot(self):
        room = RunGunRoom()
        turret = room.actors[0].encounter.units[0]
        room.actors[0].keys = {pygame.K_j}
        for _ in range(480):
            room.step()
            if not turret['hp']:
                break
        world = room.snapshot()['world']['encounter']
        events = [event for event in world['feedback'] if event[2] in ('hit', 'kill')]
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

    def test_desktop_keys_move_shoot_jump_and_cast_in_side_view(self):
        game = RunGun(controls=DEFAULT_CONTROLS.copy())
        game.player.owned_characters.extend(('ice', 'radiation'))
        game.player.character = 'ice'

        def press(key, modifiers=0):
            game.frame([pygame.event.Event(pygame.KEYDOWN, key=key, mod=modifiers),
                        pygame.event.Event(pygame.KEYUP, key=key)], 0, False, None)

        canvas = pygame.Surface((game.WIDTH, game.HEIGHT))
        with patch.object(config, 'SCR', canvas), patch('game_core.modes.run_gun.game.draw_scene'):
            for key, direction in ((pygame.K_w, (0, -1)), (pygame.K_s, (0, 1)),
                                   (pygame.K_a, (-1, 0)), (pygame.K_d, (1, 0))):
                game.frame([pygame.event.Event(pygame.KEYDOWN, key=key)], 0, False, None)
                self.assertEqual(game.movement(), direction)
                game.frame([pygame.event.Event(pygame.KEYUP, key=key)], 0, False, None)

            self.assertTrue(game.shooting())
            press(pygame.K_t)
            self.assertFalse(game.shooting())
            game.frame([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j)], 1/60, False, None)
            self.assertTrue(game.bullets)
            game.frame([pygame.event.Event(pygame.KEYUP, key=pygame.K_j)], 0, False, None)
            press(pygame.K_l)
            press(pygame.K_SPACE)
            self.assertFalse(game.cast_ready)
            self.assertGreater(game.jump_buffer, 0)

            game.frame([pygame.event.Event(pygame.KEYDOWN, key=pygame.K_k)], 1/60, False, None)
            self.assertLess(game.vy, -500)
            self.assertFalse(game.cast_ready)
            game.frame([pygame.event.Event(pygame.KEYUP, key=pygame.K_k)], 0, False, None)
            press(pygame.K_u)
            press(pygame.K_i)
            self.assertEqual(set(game.cast_ready), {'ice_freeze', 'ice_balls'})
            self.assertEqual(game.jump_buffer, 0)
            self.assertFalse(game.pressed('lock'))
            press(pygame.K_4)
            self.assertEqual(game.player.character, 'radiation')
            press(pygame.K_r)
            press(pygame.K_SPACE, pygame.KMOD_LSHIFT)
            self.assertEqual(set(game.cast_ready), {'ice_freeze', 'ice_balls'})
            press(pygame.K_u)
            press(pygame.K_i)
            self.assertEqual(set(game.cast_ready) - {'ice_freeze', 'ice_balls'}, {'radiation_laser', 'dart_shield'})
            self.assertIsNotNone(game.radiation.darts)
            self.assertGreater(game.radiation.laser_until, 0)
            self.assertGreater(game.jump_buffer, 0)

    def test_side_view_retains_compatible_custom_bindings(self):
        game = RunGun(controls=DEFAULT_CONTROLS | {'p1_skill1': pygame.K_v, 'p1_shoot': pygame.K_k,
                                                  'p1_weapon_next': pygame.K_i})
        self.assertEqual(game.bindings['skill1'], pygame.K_v)
        self.assertEqual(game.bindings['shoot'], pygame.K_j)
        self.assertEqual(game.bindings['weapon_next'], pygame.K_e)

    def test_airborne_reversal_and_shot_use_the_last_pressed_direction(self):
        canvas = pygame.Surface((960, 540))
        with patch.object(config, 'SCR', canvas), patch('game_core.modes.run_gun.game.draw_scene'):
            for web in (False, True):
                with self.subTest(web=web):
                    game = RunGun(auto_fire=False, web_controls=web)

                    def press(key, *, repeat=False):
                        return pygame.event.Event(pygame.KEYDOWN, key=key, repeat=repeat)

                    game.frame([press(pygame.K_d)], 4 / 60, False, None)
                    game.frame([press(pygame.K_SPACE)], 1 / 60, False, None)
                    game.frame([press(pygame.K_LEFT), press(pygame.K_j), press(pygame.K_d, repeat=True)],
                               1 / 60, False, None)
                    self.assertFalse(game.grounded)
                    self.assertEqual(game.aim, (-1, 0))
                    self.assertLess(game.bullets[-1].angle, 0)
                    game.frame([], 3 / 60, False, None)
                    self.assertLess(game.vx, 0)
                    game.frame([pygame.event.Event(pygame.KEYUP, key=pygame.K_LEFT)], 0, False, None)
                    self.assertEqual(game.room_input()[0], 1)

    def test_airborne_pointer_tap_just_before_cooldown_uses_its_original_aim(self):
        canvas = pygame.Surface((960, 540))
        with patch.multiple(config, SCR=canvas, VIEW_OFFSET=(0, 0), VIEW_SCALE=1), \
                patch('game_core.modes.run_gun.game.draw_scene'):
            for web in (False, True):
                with self.subTest(web=web):
                    game = RunGun(auto_fire=False, web_controls=web)
                    game.x = 200
                    game.frame([pygame.event.Event(pygame.KEYDOWN, key=key)
                                for key in (pygame.K_d, pygame.K_SPACE, pygame.K_j)], 1 / 60, False, None)
                    game.frame([pygame.event.Event(pygame.KEYUP, key=pygame.K_j)], 4 / 60, False, None)
                    for _ in range(8):
                        game.frame([], 4 / 60, False, None)
                    previous = game.player.last_shot_time
                    game.frame([pygame.event.Event(kind, pos=(100, 160), button=1)
                                for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)], 1 / 60, False, None)
                    aimed = game.aim
                    self.assertLess(aimed[0], 0)
                    self.assertFalse(game.grounded)
                    self.assertEqual(game.player.last_shot_time, previous)
                    game.frame([], 2 / 60, False, None)
                    self.assertEqual(game.player.last_shot_time, previous + 650)
                    self.assertEqual(game.aim, aimed)
                    self.assertGreater(game.vx, 0)
                    self.assertFalse(game.pressed('shoot'))

    def test_room_late_shot_waits_once_and_reset_cancels_it(self):
        for tap_tick, reset, second_shot in ((35, False, True), (20, False, False), (35, True, False)):
            with self.subTest(tap_tick=tap_tick, reset=reset):
                room = RunGunRoom()
                actor = room.actors[0]

                def change(held, aim=None):
                    room.mode_input(1, dict(type='mode_input', x=1, y=0, held=held, aim=aim))

                change(SHOOT)
                room.step()
                first_shot = actor.player.last_shot_time
                change(0)
                for _ in range(tap_tick - 1):
                    room.step()
                change(SHOOT, (-1, -.5))
                change(0)
                room.step()
                if reset:
                    room.set_input(1, 0, 0, False)
                for _ in range(4):
                    room.step()
                self.assertEqual(actor.player.last_shot_time, first_shot + 650 if second_shot else first_shot)
                if second_shot:
                    self.assertEqual(actor.aim, (-1, -.5))
                for _ in range(42):
                    room.step()
                self.assertEqual(actor.player.last_shot_time, first_shot + 650 if second_shot else first_shot)

    def test_fire_rate_is_reduced_by_thirty_percent(self):
        for weapon, spec in config.WEAPON_DEFS.items():
            with self.subTest(weapon=weapon):
                game = RunGun(auto_fire=False)
                game.player.current_weapon = weapon
                game.keys = {pygame.K_j}
                game.step()
                first = game.player.last_shot_time
                self.assertEqual(first, 16)
                expected_delay = spec.fire_rate / 0.7
                while game.player.last_shot_time == first:
                    game.step()
                second = game.player.last_shot_time
                prev_now = (game.tick - 1) * 1000 // 60
                self.assertLess(prev_now - first, expected_delay)
                self.assertGreaterEqual(second - first, expected_delay)

    def test_keyboard_jump_holds_through_the_room_input(self):
        client = RunGun()
        client.keys.add(pygame.K_k)
        dx, dy, held, _ = client.room_input()
        room = RunGunRoom()
        room.mode_input(1, {'type': 'mode_action', 'action': 'jump'})
        room.mode_input(1, {'type': 'mode_input', 'x': dx, 'y': dy, 'held': held})
        room.step()
        self.assertLess(room.actors[0].vy, -500)
