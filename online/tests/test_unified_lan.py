import asyncio
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from online.server.app import HOST_KEY
from online.server.host import create_host
from online.shared.protocol import UNIFIED_VERSION


class UnifiedLANTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.client = TestClient(TestServer(create_host(Path(self.tmp.name))))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.host = self.client.app[HOST_KEY]
        self.headers = {'Origin': str(self.client.make_url('/')).rstrip('/')}

    async def post(self, path, data):
        return await self.client.post(path, json=data, headers=self.headers)

    async def prepare(self):
        response = await self.post('/rooms', {'request_id': 'a' * 32})
        self.assertEqual(response.status, 200)
        return await response.json()

    async def join(self, room, host=False, *, token=None, error=None):
        ws = await self.client.ws_connect('/ws', headers=self.headers)
        hello = dict(type='hello', version=UNIFIED_VERSION, code=room['code'])
        if host:
            hello['host_token'] = room['host_token']
        if token is not None:
            hello['token'] = token
        await ws.send_json(hello)
        result = await ws.receive_json(timeout=2)
        if error is None:
            self.assertEqual(result['type'], 'welcome')
            await ws.send_json(dict(type='orientation', orientation='landscape'))
        else:
            self.assertEqual(result, {'type': 'error', 'error': error})
            await ws.close()
        return ws, result

    async def wait_for(self, predicate):
        for _ in range(200):
            if predicate():
                return
            await asyncio.sleep(.01)
        self.fail('server state did not converge')

    async def start(self, mode, level=1, *, players=None):
        if players is None:
            room = await self.prepare()
            p2 = await self.join(room)
            p1 = await self.join(room, host=True)
            self.assertEqual([p1[1]['slot'], p2[1]['slot']], [1, 2])
            players = (p1, p2)
        p1, p2 = players[:2]
        settings = dict(type='room_settings', mode=mode, orientation='landscape')
        if mode == 'campaign':
            settings.update(difficulty='medium', start_level=level)
        await p1[0].send_json(settings)
        await self.wait_for(lambda: self.host.room.revision == 1)
        await p2[0].send_json(dict(type='ready', ready=True, settings_revision=0))
        await p1[0].send_json(dict(type='ready', ready=True, settings_revision=1))
        await self.wait_for(lambda: any(p.ready for p in self.host.room.players))
        self.assertFalse(next(p for p in self.host.room.players if p.slot == 2).ready)
        for ws, _ in players[1:]:
            await ws.send_json(dict(type='ready', ready=True, settings_revision=1))
        await self.wait_for(lambda: all(p.ready for p in self.host.room.players))
        await p1[0].send_json(dict(type='start', settings_revision=1))
        await self.wait_for(lambda: self.host.room.game is not None)
        return players

    async def test_native_host_closing_lobby_allows_immediate_creation(self):
        from online.client.native import NativeTransport
        native = NativeTransport()
        native.origin = self.headers['Origin']
        native.local_tls = True
        try:
            native.begin('create')
            await self.wait_for(lambda: native.slot == 1)
        finally:
            await native.close()
        await self.prepare()

    async def test_creation_retry_and_slot_reservation(self):
        self.assertIsNone(self.host.room)
        room = await self.prepare()
        self.assertEqual(room, await self.prepare())
        response = await self.post('/rooms', {'request_id': 'b' * 32})
        self.assertEqual(response.status, 409)
        _, guest = await self.join(room)
        self.assertEqual(guest['slot'], 2)
        _, owner = await self.join(room, host=True)
        self.assertEqual(owner['slot'], 1)

    async def test_new_host_can_create_after_all_previous_players_disconnect(self):
        room = await self.prepare()
        owner, _ = await self.join(room, host=True)
        guest, _ = await self.join(room)
        await owner.close()
        self.assertEqual((await self.post('/rooms', {'request_id': 'b' * 32})).status, 409)
        await guest.close()
        await self.wait_for(lambda: all(p.dropped_at is not None for p in self.host.room.players))
        responses = await asyncio.gather(*(self.post('/rooms', {'request_id': char * 32}) for char in 'bc'))
        self.assertEqual(sorted(r.status for r in responses), [200, 409])
        new_room = await next(r for r in responses if r.status == 200).json()
        self.assertNotEqual(room['room_id'], new_room['room_id'])
        await self.join(new_room, host=True)

    async def test_campaign_start_level(self):
        await self.start('campaign', 11)
        self.assertEqual(self.host.room.game.current_level, 11)
        self.assertEqual(self.host.room.snapshot()['start_level'], 11)

    async def test_all_seats_receive_the_party_enemy_and_boss_health(self):
        for count, enemy_hp, boss_hp in ((2, 4.5, 36), (3, 6, 48), (4, 7.5, 60)):
            with self.subTest(count=count):
                info = await self.prepare()
                room = self.host.room
                try:
                    players = [await self.join(info, host=True)]
                    for _ in range(count - 1):
                        players.append(await self.join(info))
                    await self.start('campaign', players=players)
                    room.game.spawn_enemy()
                    room.game._trigger_boss()
                    for ws, _ in players:
                        async with asyncio.timeout(3):
                            while True:
                                world = (await ws.receive_json()).get('world', {})
                                if world.get('boss'):
                                    break
                        objects = {obj['id']: obj['fields'] for obj in world['objects']}
                        enemy = objects[world['collections']['enemies'][0]]
                        boss = objects[world['boss']]
                        self.assertEqual((enemy['max_hp'], boss['hp'], boss['max_hp']),
                                         (enemy_hp, boss_hp, boss_hp))
                finally:
                    await self.host.dispose(room)

    async def test_four_player_room_requires_a_ready_host_and_every_ready_guest(self):
        info = await self.prepare()
        owner, _ = await self.join(info, host=True)
        room = self.host.room
        await owner.send_json(dict(type='room_settings', mode='campaign', orientation='landscape',
                                   difficulty='medium', start_level=1))
        await self.wait_for(lambda: room.revision == 1)
        await owner.send_json(dict(type='ready', ready=True, settings_revision=1))
        await self.wait_for(lambda: room.players[0].ready)
        self.assertFalse(room.snapshot()['can_start'])
        self.assertEqual(room.handle(room.players[0], {'type': 'start', 'settings_revision': 1}),
                         'players_not_ready')

        guests = [await self.join(info) for _ in range(3)]
        self.assertEqual([data['slot'] for _, data in guests], [2, 3, 4])
        await self.join(info, error='room_full')
        for ws in (owner, *(ws for ws, _ in guests)):
            await ws.send_json(dict(type='mode_caps', modes=['run_gun']))
        await self.wait_for(lambda: 'run_gun' in room.snapshot()['available_modes'])
        await owner.send_json(dict(type='room_settings', mode='run_gun', orientation='landscape'))
        await self.wait_for(lambda: room.revision == 2)
        start = dict(type='start', settings_revision=2)
        for ws, _ in guests:
            await ws.send_json(dict(type='ready', ready=True, settings_revision=2))
        await self.wait_for(lambda: all(p.ready for p in room.players[1:]))
        self.assertFalse(room.snapshot()['can_start'])
        self.assertEqual(room.handle(room.players[0], start), 'players_not_ready')
        self.assertEqual(room.handle(room.players[3], start), 'host_only')

        last_ws, last = guests[2]
        await last_ws.send_json(dict(type='ready', ready=False, settings_revision=2))
        await owner.send_json(dict(type='ready', ready=True, settings_revision=2))
        await self.wait_for(lambda: room.players[0].ready and not room.players[3].ready)
        self.assertFalse(room.snapshot()['can_start'])
        self.assertEqual(room.handle(room.players[0], start), 'players_not_ready')
        await last_ws.send_json(dict(type='ready', ready=True, settings_revision=2))
        await self.wait_for(lambda: room.snapshot()['can_start'])
        await owner.send_json(start)
        await self.wait_for(lambda: room.game is not None and room.game.tick > 0)
        self.assertEqual([p['slot'] for p in room.game.snapshot()['players']], [1, 2, 3, 4])

        await last_ws.close()
        await self.wait_for(lambda: room.pause_reason() == 'disconnected')
        tick = room.game.tick
        rejoined, data = await self.join(info, token=last['token'])
        self.assertEqual((data['slot'], data['match_id']), (4, room.match_id))
        await self.wait_for(lambda: room.game.tick > tick)
        x = room.game.actors[3].x
        await rejoined.send_json(dict(type='mode_input', epoch=room.game.epoch, seq=1,
                                      match_id=room.match_id, x=1, y=0, held=0))
        await self.wait_for(lambda: room.game.actors[3].x > x)

    async def test_three_player_campaign_keeps_seats_and_restarts_with_the_same_team(self):
        info = await self.prepare()
        p1 = await self.join(info, host=True)
        p2, p3, p4 = [await self.join(info) for _ in range(3)]
        response = await self.post('/rooms/leave', dict(
            room_id=p3[1]['room_id'], token=p3[1]['token'], request_id='q' * 32))
        self.assertEqual(response.status, 200)
        await self.start('campaign', players=(p1, p2, p4))
        room = self.host.room
        self.assertEqual(list(room.game.players_by_slot), [1, 2, 4])
        player = room.game.players_by_slot[4]
        x = player.x
        await p4[0].send_json(dict(type='input', seq=1, match_id=room.match_id, dx=-1, dy=0, shoot=False))
        await self.wait_for(lambda: player.x < x)
        await p4[0].send_json(dict(type='action', seq=2, match_id=room.match_id, action='shop_open'))
        await self.wait_for(lambda: all(p.shop_open for p in room.game.all_players))
        await p4[0].send_json(dict(type='action', seq=3, match_id=room.match_id, action='shop_close'))
        await self.wait_for(lambda: not room.game.paused)
        match = room.match_id
        await p1[0].send_json(dict(type='action', action='restart', seq=1, match_id=match))
        await self.wait_for(lambda: room.match_id != match)
        self.assertEqual([p['slot'] for p in room.snapshot()['world']['players']], [1, 2, 4])

    async def test_gold_shortcut_credits_shared_wallet_in_battle_and_shop(self):
        p1, p2 = await self.start('infinite')
        room = self.host.room

        def action(name, seq):
            return dict(type='action', action=name, seq=seq, match_id=room.match_id)

        await p1[0].send_json(action('add_gold', 1))
        await self.wait_for(lambda: room.game.gold == 100)
        await p1[0].send_json(action('shop_open', 2))
        await self.wait_for(lambda: room.game.paused)
        await p2[0].send_json(action('add_gold', 1))
        await self.wait_for(lambda: room.game.gold == 200)
        await p2[0].send_json(action('add_gold', 1))
        await p2[0].send_json(action('shop_close', 2))
        await self.wait_for(lambda: not room.game.all_players[1].shop_open)
        self.assertEqual([p['gold'] for p in room.snapshot()['world']['players']], [200, 200])

    async def test_defeated_campaign_player_can_leave_without_stopping_teammate(self):
        p1, p2 = await self.start('campaign')
        room = self.host.room
        game = room.game
        game.lives = 0
        game.player.gold = 0
        game._damage_target = game.all_players[0]
        game.all_players[0].invincible_until = 0
        game._damage_player(0, 100, 'test')
        response = await self.post('/rooms/leave', dict(
            room_id=p1[1]['room_id'], token=p1[1]['token'], request_id='q' * 32))
        self.assertEqual(response.status, 200)
        tick = game.tick
        await self.wait_for(lambda: game.tick > tick)
        self.assertFalse(room.snapshot()['paused'])
        self.assertTrue(game.all_players[1].alive)

    async def test_infinite_departure_keeps_p2_and_notice(self):
        p1, p2 = await self.start('infinite')
        room = self.host.room
        match = room.match_id
        data = dict(room_id=p1[1]['room_id'], token=p1[1]['token'], request_id='z' * 32)
        for _ in range(2):
            response = await self.post('/rooms/leave', data)
            self.assertEqual(response.status, 200)
        tick = room.game.tick
        await self.wait_for(lambda: room.game.tick > tick)
        state = room.snapshot()
        self.assertEqual(state['match_id'], match)
        self.assertFalse(state['paused'])
        self.assertEqual([p['slot'] for p in state['world']['players']], [2])
        self.assertEqual(len(state['notices']), 1)
        await p2[0].send_json(dict(type='ack_notice', match_id=match, event_id=state['notices'][0]['event_id']))
        await self.wait_for(lambda: not room.notices)

    async def test_independent_continue_and_pause(self):
        p1, p2 = await self.start('infinite')
        room = self.host.room
        game = room.game
        now = game.tick * 1000 // 60
        for player in game.all_players:
            with game._for_player(player):
                game._damage_player(now, 100, '测试阵亡')
        self.assertFalse(game.players)
        self.assertEqual(game.infinite_deaths, 2)
        def action(name, seq):
            return dict(type='action', action=name, seq=seq, match_id=room.match_id)
        await p2[0].send_json(action('pause', 1))
        await self.wait_for(lambda: room.pause_reason() == 'manual_pause')
        await p1[0].send_json(action('continue', 1))
        await self.wait_for(lambda: game.continuing.get(1) == 180)
        await p1[0].send_json(action('continue', 2))
        await asyncio.sleep(.05)
        self.assertEqual(game.continuing[1], 180)
        await p2[0].send_json(action('unpause', 2))
        await self.wait_for(lambda: game.continuing[1] < 180)
        game.continuing[1] = 1
        await self.wait_for(lambda: bool(game.players))
        self.assertEqual([p.slot for p in game.players], [1])

    async def test_shared_view_restores_local_ui_and_disables_level_switch(self):
        from types import SimpleNamespace
        import pygame
        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        await self.start('campaign', 9)
        room = self.host.room
        size = (1280, 720)
        window = pygame.display.set_mode(size)
        names = ('SCR', 'SCREEN_WIDTH', 'SCREEN_HEIGHT', 'VIEW_SIZE', 'VIEW_OFFSET')
        saved = {name: getattr(config, name) for name in names}
        try:
            config.update_mobile_view(size)
            local = Game(desktop_controls=True)
            sent = []
            client = LAN(SimpleNamespace(slot=2, error='', send=sent.append))
            local_rects = local._hud_controls()
            px, py = local_rects[0].center
            event = pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, button=1, touch=False,
                pos=(round(px * config.VIEW_SCALE), round(py * config.VIEW_SCALE)))
            client.battle(local, room.snapshot(), [event], False, None)
            self.assertEqual(config.SCR.get_size(), (960, 540))
            self.assertEqual(client.presentation.view._hud_controls(), local_rects)
            self.assertEqual(client.notice, '仅开局可选关')
            self.assertFalse(any(message['type'] == 'action' for message in sent))
            self.assertEqual(room.game.current_level, 9)
        finally:
            for name, value in saved.items():
                setattr(config, name, value)



class LobbyOrientationTests(unittest.TestCase):
    def test_lobby_explains_orientation_and_starts_after_rotation(self):
        for mode in ('campaign', 'infinite'):
            with self.subTest(mode=mode):
                self.check_orientation_blocks_start(mode)

    def check_orientation_blocks_start(self, mode):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        room = MatchRoom('a' * 32, 0)
        room.mode, room.orientation = mode, 'landscape'
        owner = Peer(slot=1, ws=object(), ready=True, orientation='landscape')
        guest = Peer(slot=2, ws=object(), ready=True, orientation='portrait')
        room.players = [owner, guest]
        transport = SimpleNamespace(slot=1, error='orientation_mismatch', invite='', send=Mock())
        ui = LAN(transport)
        ui.draw_room = Mock()
        ui.lobby(None, [], room.snapshot(), 'landscape')
        _, rows, _, detail, _ = ui.draw_room.call_args.args
        self.assertIn(('开始对局', None), rows)
        self.assertIn('请 P2 切换至横屏', detail)
        self.assertNotIn('orientation_mismatch', detail)
        self.assertEqual(room.handle(owner, {'type': 'start', 'settings_revision': 0}),
                         'orientation_mismatch')

        room.handle(guest, {'type': 'orientation', 'orientation': 'landscape'})
        ui.lobby(None, [], room.snapshot(), 'landscape')
        _, rows, _, detail, _ = ui.draw_room.call_args.args
        self.assertNotIn('orientation_mismatch', detail)
        self.assertIn('P2 已准备', detail)
        dict(rows)['开始对局']()
        self.assertIsNone(room.handle(owner, transport.send.call_args.args[0]))
        self.assertIsNotNone(room.game)


class IntegratedShopTests(unittest.TestCase):
    def test_shop_purchase_and_opener_closes_both_at_display_resolution(self):
        from types import SimpleNamespace

        import pygame

        from game_core import config
        from game_core.game import Game, GameState
        from online.client.integrated import LAN
        from online.server.app import Peer
        from online.server.host import MatchRoom

        pygame.init()
        window = pygame.display.set_mode((780, 1688))
        room = MatchRoom('a' * 32, 0)
        room.orientation = 'portrait'
        room.players = [Peer(slot=slot, ws=object(), orientation='portrait') for slot in (1, 2)]
        room.start('medium')
        room.game.player.gold = 1000
        config.update_mobile_view(window.get_size(), (390, 844))
        game = Game(web=True, mobile_web=True)
        game.clock = SimpleNamespace(get_fps=lambda: 54.6)
        seq = {1: 0, 2: 0}
        errors = []
        def send(slot, message):
            if message['type'] in ('input', 'action'):
                seq[slot] += 1
                error = room.handle(room.players[slot - 1], dict(
                    message, match_id=room.match_id, seq=seq[slot]))
                if error:
                    errors.append(error)
        clients = [LAN(SimpleNamespace(slot=slot, error='', send=lambda message, slot=slot: send(slot, message)))
                   for slot in (1, 2)]
        clients[0].send('shop_open')

        def draw(client, action=None):
            config.update_mobile_view(window.get_size(), (390, 844))
            events = []
            if action is not None:
                rect = client.presentation.view._mobile_shop_rects()[action]
                x, y = rect.center
                pos = (round(x * config.VIEW_SCALE + config.VIEW_OFFSET[0]),
                       round(y * config.VIEW_SCALE + config.VIEW_OFFSET[1]))
                if client.transport.slot == 2:
                    width, height = window.get_size()
                    events = [pygame.event.Event(pygame.FINGERDOWN, finger_id=1,
                                                 x=pos[0] / width, y=pos[1] / height)]
                else:
                    events = [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)]
            client.battle(game, room.snapshot(), events, False, None, window)
            return client.presentation.view.state

        self.assertEqual(draw(clients[0]), GameState.SHOP)
        self.assertEqual(draw(clients[1]), GameState.SHOP)
        draw(clients[0], 'weapon:rifle')
        self.assertEqual(room.game.player.current_weapon, 'rifle')
        draw(clients[0], 'character:fire')
        draw(clients[1], 'character:water')
        draw(clients[0], 'character:fisher')
        draw(clients[1], 'character:fire')
        draw(clients[0], 'character:water')
        self.assertEqual([p.character for p in room.game.all_players], ['water', 'fire'])
        room.players[0].suspended = True
        draw(clients[0], 'close')
        self.assertFalse(any(p.shop_open for p in room.game.all_players))
        self.assertEqual(room.snapshot()['pause_reason'], 'suspended')
        room.players[0].suspended = False
        self.assertFalse(room.snapshot()['paused'])
        self.assertEqual(draw(clients[0]), GameState.PLAYING)
        previous_tick = room.game.tick
        room.game.step()
        self.assertEqual(room.game.tick, previous_tick + 1)
        from unittest.mock import patch
        view = clients[1].presentation.view
        with patch.object(view, '_draw_text_fit', wraps=view._draw_text_fit) as draw_text:
            self.assertEqual(draw(clients[1]), GameState.PLAYING)
        self.assertIn('FPS 55', [call.args[0] for call in draw_text.call_args_list if call.args])
        self.assertTrue(clients[1].drawn_to_window)
        self.assertGreater(clients[1].projected.get_width(), 480)
        self.assertEqual(errors, [])


class IntegratedPauseTests(unittest.TestCase):
    def test_reuses_composed_world_until_snapshot_or_layout_changes(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.adapters.core_adapter import OnlineGame
        from online.adapters.presentation import Presentation
        from online.client.integrated import LAN

        pygame.init()
        window = pygame.display.set_mode((450, 970))
        host = OnlineGame(orientation='portrait')
        state = dict(host.snapshot(), match_id='one', mode='campaign')
        config.update_mobile_view(window.get_size(), (390, 844))
        game = Game(web=True, mobile_web=True)
        client = LAN(SimpleNamespace(slot=1, error='', send=lambda message: None))

        with patch.object(Presentation, 'draw', autospec=True, side_effect=Presentation.draw) as draw:
            client.battle(game, state, [], False, None, window)
            expected = pygame.image.tobytes(window, 'RGB')
            window.fill('red')
            view = client.presentation.view
            event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
            with patch.object(view, 'handle_local_events') as handle:
                client.battle(game, state, [event], False, None, window)
                handle.assert_called_once_with([event])
            self.assertEqual(draw.call_count, 1)
            self.assertEqual(pygame.image.tobytes(window, 'RGB'), expected)

            host.step()
            state = dict(host.snapshot(), match_id='one', mode='campaign')
            config.update_mobile_view(window.get_size(), (390, 844))
            client.battle(game, state, [], False, None, window)
            self.assertEqual(draw.call_count, 2)

            window = pygame.display.set_mode((420, 910))
            config.update_mobile_view(window.get_size(), (390, 844))
            client.battle(game, state, [], False, None, window)
            self.assertEqual(draw.call_count, 3)

    def test_repeated_world_draw_does_not_render_local_pause_or_exit_overlay(self):
        from unittest.mock import patch

        import pygame

        from game_core.game import GameState
        from online.adapters.core_adapter import OnlineGame
        from online.adapters.presentation import Presentation

        game = OnlineGame()
        snapshot = game.snapshot()
        presentation = Presentation(pygame.Surface(game.world_size, pygame.SRCALPHA), integrated=True)
        presentation.apply(snapshot)
        view = presentation.view
        for exit_confirmation in (False, True):
            view.state = GameState.PAUSED
            view.exit_confirmation = exit_confirmation
            with patch.object(view, '_draw_pause_overlay', wraps=view._draw_pause_overlay) as overlay:
                presentation.draw()
                presentation.draw()
            overlay.assert_not_called()
            self.assertEqual(view.state, GameState.PAUSED)
            self.assertEqual(view.exit_confirmation, exit_confirmation)
            with patch.object(view, '_draw_pause_overlay', wraps=view._draw_pause_overlay) as overlay:
                view.draw_local_overlay({})
            overlay.assert_called_once_with(shade=82)


class IllustratedHomeTests(unittest.TestCase):
    def test_number_four_opens_the_side_scrolling_menu_on_pc_and_web(self):
        from types import SimpleNamespace

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        self.addCleanup(pygame.quit)
        window = pygame.display.set_mode((960, 540))
        config.update_mobile_view(window.get_size())
        for web, touch in ((False, False), (True, False), (True, True)):
            with self.subTest(web=web, touch=touch):
                game = Game(desktop_controls=not web, web=web, mobile_web=touch)
                client = LAN(SimpleNamespace(address=''))
                game.arcade_lan = client
                event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4)
                client.draw_home(game, [event], window)
                self.assertEqual(client.page, 'single')
                self.assertEqual(game.side_game.active.title, '横版撤离')
                self.assertEqual([label for label, _ in game.side_game.active.options],
                                 ['单人出发', '创建房间', '加入房间', '返回首页'])

    def test_4k_home_art_covers_the_native_pixel_frame(self):
        from unittest.mock import patch

        import pygame
        from game_core import config, menu_ui
        from game_core.render import RenderSurface

        pygame.font.init()
        for pixels, layout in (((3840, 2160), (960, 540)), ((2160, 3840), (480, 853))):
            with self.subTest(pixels=pixels):
                target = pygame.Surface(pixels)
                scene = pygame.Surface(pixels)
                scene.fill('teal')
                scene.set_at((pixels[0] - 1, pixels[1] - 1), 'gold')
                view = RenderSurface(target, layout, pixels, (0, 0))
                with patch.multiple(config, SCREEN_WIDTH=layout[0], SCREEN_HEIGHT=layout[1],
                                    VIEW_SIZE=pixels, SCR=view), patch.object(menu_ui, 'home_art', return_value=scene) as load:
                    menu_ui._draw_entrance_scene()
                load.assert_called_once_with(pixels[0] < pixels[1])
                self.assertEqual(target.get_at((pixels[0] - 1, pixels[1] - 1)), pygame.Color('gold'))
                self.assertEqual(target.get_at((1, pixels[1] - 1)), pygame.Color('teal'))
        menu_ui._entrance_backdrop.cache_clear()

    def test_landscape_home_extends_the_painting_to_all_four_edges(self):
        from unittest.mock import patch

        import pygame
        from game_core import config, menu_ui

        pygame.font.init()
        scene = pygame.Surface((320, 180))
        scene.fill('teal')
        for size in ((960, 600), (960, 720), (1120, 480), (960, 540)):
            with self.subTest(size=size):
                target = pygame.Surface(size)
                with patch.multiple(config, SCREEN_WIDTH=size[0], SCREEN_HEIGHT=size[1], SCR=target), \
                        patch.object(menu_ui, 'home_art', return_value=scene):
                    menu_ui._draw_entrance_scene()
                bounds = target.get_rect().inflate(-2, -2)
                for point in (bounds.midtop, bounds.midbottom, bounds.midleft, bounds.midright):
                    self.assertEqual(target.get_at(point), scene.get_at((0, 0)))

    def test_pc_join_dialog_submits_four_digits_and_preserves_leading_zero(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import pygame

        from game_core import config
        from game_core.game import Game
        from online.client.integrated import LAN

        pygame.init()
        window = pygame.display.set_mode((1280, 720))
        config.update_mobile_view(window.get_size())
        game = Game(desktop_controls=True)
        transport = SimpleNamespace(state=None, ended=False, error='', send=Mock(), begin=Mock(), reset=Mock())
        client = LAN(transport)
        client.join_form()
        enter = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_KP_ENTER)
        for text in ('01', '23'):
            client.frame(game, [pygame.event.Event(pygame.TEXTINPUT, text=text), enter],
                         window, False, False)
            if text == '01':
                self.assertEqual(client.page, 'join')
                self.assertTrue(client.drawn_to_window)
                transport.begin.assert_not_called()
        transport.begin.assert_called_once_with('join', '0123')
        self.assertEqual(client.page, 'room')

    def test_home_buttons_match_layout_and_dispatch_actions(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        import pygame

        from game_core import config, menu_ui
        from game_core.game import Game, GameState
        from online.client.integrated import LAN

        pygame.init()
        for size in ((1280, 720), (390, 844)):
            with self.subTest(size=size):
                web = size[0] < size[1]
                window = pygame.display.set_mode(size)
                config.update_mobile_view(size)
                game = Game(desktop_controls=not web, web=web, mobile_web=web)
                setup_url = 'http://192.168.1.2:8123/'
                game_url = 'https://192.168.1.2:8001/'
                transport = SimpleNamespace(address='', begin=Mock(), reset=Mock(),
                                            setup_url=setup_url, game_url=game_url, open_home_link=Mock())
                layout = menu_ui.entrance_rects()
                self.assertEqual(len({layout[key].width for key in ('single', 'create', 'join')}), 1)
                if web:
                    self.assertGreaterEqual(min(rect.h for rect in layout.values()), 44)
                    self.assertGreater(layout['keys'].top, layout['modes'].bottom)
                else:
                    self.assertEqual(layout['single'].left, layout['modes'].left)
                    self.assertGreater(layout['keys'].top, layout['modes'].bottom)
                links = dict(zip((setup_url, game_url), menu_ui.home_link_rects(2)))
                controls = [*layout.values(), *links.values()]
                for i, rect in enumerate(controls):
                    self.assertTrue(config.SCR.get_rect().contains(rect))
                    self.assertEqual(rect.collidelist(controls[i + 1:]), -1)

                def click(rect):
                    x, y = rect.center
                    if web:
                        return pygame.event.Event(pygame.FINGERDOWN, finger_id=1,
                                                  x=x / config.SCREEN_WIDTH, y=y / config.SCREEN_HEIGHT)
                    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                              pos=(round(x * config.VIEW_SCALE), round(y * config.VIEW_SCALE)))

                for action, rect in {**layout, **links}.items():
                    client = LAN(transport)
                    game.on_return_home = client.home
                    client.draw_home(game, [click(rect)], window)
                    self.assertTrue(client.drawn_to_window)
                    if action == 'single':
                        self.assertEqual(client.page, 'single')
                        self.assertEqual(game.state, GameState.DIFFICULTY_SELECT)
                        self.assertEqual((game.selected_level, game.selected_difficulty), (1, 'easy'))
                        picker = game._campaign_rects()
                        actionable = [rect for key, rect in picker.items() if key != 'detail']
                        for index, button in enumerate(actionable):
                            self.assertTrue(config.SCR.get_rect().contains(button))
                            self.assertEqual(button.collidelist(actionable[index + 1:]), -1)
                        game.handle_events([click(picker['level:7']), click(picker['hard'])])
                        self.assertEqual((game.selected_level, game.selected_difficulty), (7, 'hard'))
                        game.handle_events([click(picker['home'])])
                        self.assertEqual(game.state, GameState.MENU)
                    elif action == 'modes':
                        self.assertEqual(client.page, 'single')
                        self.assertIsNotNone(game.side_game)
                    elif action == 'create':
                        self.assertEqual(client.page, 'room')
                        transport.begin.assert_called_once_with('create', '')
                    elif action == 'join':
                        self.assertEqual(client.page, 'join')
                    elif action == 'keys':
                        self.assertEqual(client.page, 'single')
                        self.assertEqual(game.state, GameState.KEY_SETTINGS)
                    else:
                        self.assertEqual(client.page, 'home')
                        transport.open_home_link.assert_called_with(action)

    def test_pc_lobby_shortcuts_dispatch_only_enabled_buttons(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        import pygame

        from online.client.integrated import LAN

        client = LAN(SimpleNamespace())
        game = SimpleNamespace(desktop_controls=True)
        actions = [Mock() for _ in range(7)]
        rows = [(str(index), action) for index, action in enumerate(actions)]
        keys = (*range(pygame.K_1, pygame.K_7), pygame.K_ESCAPE)
        with patch('game_core.menu_ui.draw_room'):
            for key in keys:
                client.draw_room(game, rows, [pygame.event.Event(pygame.KEYDOWN, key=key)], '', '')
            rows[5] = ('开始对局', None)
            client.draw_room(game, rows, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_6)], '', '')
        for action in actions:
            action.assert_called_once_with()


class SnapshotCadenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_room_sends_thirty_snapshots_per_sixty_simulation_steps(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from online.server.app import Room

        room = Room(code='0123')
        room.game = Mock()
        room.pause_reason = Mock(return_value=None)
        steps_at_broadcast = []
        room.broadcast = Mock(side_effect=lambda: steps_at_broadcast.append(room.game.step.call_count))
        now = 0

        async def advance(delay):
            nonlocal now
            now += delay
            if room.game.step.call_count == 60:
                raise asyncio.CancelledError

        with patch('online.server.app.time', SimpleNamespace(monotonic=lambda: now)), \
                patch('online.server.app.asyncio', SimpleNamespace(sleep=advance)), \
                self.assertRaises(asyncio.CancelledError):
            await room.run()

        self.assertAlmostEqual(now, 1)
        self.assertEqual(steps_at_broadcast, list(range(2, 61, 2)))
