"""Shared Pygame entry and room UI for native and browser transports."""
import asyncio
from contextlib import nullcontext
import gc
from itertools import chain
import json
from subprocess import SubprocessError
from time import monotonic

import pygame

from game_core import bitmap_ui, boss_hud, config, menu_dialogs, menu_ui
from game_core.entities import Player
from game_core.menu_style import BRASS, GOLD, MUTED, PAPER, SIGNAL
from game_core.modes.run_gun.menu import draw_room_backdrop, menu_target
from game_core.render import RenderSurface
from game_core.game import BACKGROUND_SCROLL_TICKS, BG_FADE_MS, GameState
from game_core.main import _BrowserBossEntryPreload
from game_core.sounds import start_music
from online.shared.protocol import COOP_MODES, COOP_WIRE_IDS
from .interpolation import PositionBuffer, LocalPrediction


ROOM_MODES = {'campaign': '战役', 'infinite': '无限模式', **COOP_MODES}
OLD_ROUTE_HOST = '房主的横版撤离版本较旧，请更新游戏后重新组队。'
PAUSE_STATUS = {'orientation_mismatch': '请将屏幕转至房间方向', 'disconnected': '等待队友重连',
                'suspended': '等待队友返回游戏', 'shop': '等待开店玩家关闭商店',
                'server_error': '联机服务发生错误'}
JOIN_ERRORS = {
    'update_required': '请更新游戏后重连，原席位暂时保留',
    'unsupported_version': '请更新游戏后加入房间',
    'unsupported_mode': '请更新游戏后加入当前玩法',
    'wrong_room_code': '房间不存在，请核对房主提供的房间号或邀请链接',
    'room_full': '房间已满，请等队友腾出席位',
    'match_ended': '这局已结束，请在房主开新房后加入',
    'invalid_reconnect_token': '原席位已释放，可输入房间码重新加入',
    'server_error': '联机服务发生错误',
}


class BrowserTransport:
    def __init__(self, bridge):
        self.bridge = bridge
        self._revision = None
        self._snapshot = None
        self._gc_threshold = None
        self._entry_qr = ''
        self.perf = bool(getattr(bridge, 'perf', False))
        self.decode_ms = 0

    def __getattr__(self, name):
        return getattr(self.bridge, name)

    @property
    def state(self):
        revision = int(self.bridge.stateRevision)
        if revision != self._revision:
            started = monotonic()
            raw = str(self.bridge.state)
            self._snapshot = json.loads(raw) if raw else None
            self._revision = revision
            self.decode_ms = (monotonic() - started) * 1000
        return self._snapshot

    def battle_gc(self, active):
        # Decoding a full snapshot temporarily keeps two frames of JSON containers
        # alive. Let short-lived records expire before promoting them into older generations.
        if active and self._gc_threshold is None:
            young, middle, old = gc.get_threshold()
            if 0 < young < 4096:
                self._gc_threshold = (young, middle, old)
                gc.set_threshold(4096, middle, old)
        elif not active and self._gc_threshold is not None:
            gc.set_threshold(*self._gc_threshold)
            self._gc_threshold = None

    @property
    def address(self):
        return str(self.bridge.address)

    @property
    def entry_url(self):
        return str(self.bridge.entryUrl)

    @property
    def entry_qr(self):
        if not self._entry_qr:
            self._entry_qr = str(self.bridge.entryQr)
        return self._entry_qr

    def open_home_link(self, url):
        self.bridge.openHomeLink(url)

    @property
    def ready(self):
        return bool(self.bridge.ready)

    def send(self, message):
        result = self.bridge.send(json.dumps(message))
        return int(result) if result is not None else None

    def prompt_join(self):
        self.bridge.promptJoin()

    def copy_invite(self):
        self.bridge.copyInvite()
        return False


class LAN:
    def __init__(self, transport):
        self.transport = transport
        self.can_create_rooms = (not isinstance(transport, BrowserTransport)
                                 or not bool(getattr(transport.bridge, 'joinOnly', False)))
        self.page = 'home'
        self.text = ''
        self.join_side_menu = None
        self.evacuation_ui = False
        self.last_send = 0
        self.last_input = None
        self.settings_sent = False
        self.caps_sent = False
        self.host_modes = None
        self.leaving_old_routes = False
        self.side_view = None
        self.requested_mode = None
        self.presentation = None
        self.state = None
        self.shop_art_key = None
        self.shop_art = iter(())
        self.trench_art_variant = None
        self.trench_art = iter(())
        self.trench_next_load = 0
        self.desktop_level_art = None
        self.panorama_key = None
        self.panorama_steps = None
        self.boss_entry_art = _BrowserBossEntryPreload()
        self.prepared_shop_art = set()
        self.scene = None
        self.scene_layout = None
        self.scene_labels = ()
        self.browser_viewport = None
        self.render_density = 1.75
        self.positions = PositionBuffer()
        self.prediction = LocalPrediction()
        self.prediction_context = None
        self.render_positions = {}
        self.render_scroll = None
        self.applied = None
        self.leave_task = None
        self.orientation = None
        self.hidden = None
        self.notice = ''
        self.notice_until = 0
        self.seen = set()
        self.victory_left = None
        self.ui_state = (False, False)
        self.ui_labels = ()
        self.displayed_fps = 0
        self._fps_started = None
        self._fps_frames = 0
        self.perf_at = self.perf_frame = None
        self.perf_max = [0, 0, 0]
        self.perf_text = ''
        if isinstance(transport, BrowserTransport) and str(transport.resumeCode):
            self.start_room('join', str(transport.resumeCode))

    def message(self, text):
        self.notice = text
        self.notice_until = monotonic() + 4

    @property
    def room_code(self):
        return str(getattr(self.transport, 'code', ''))

    @property
    def application_exit_message(self):
        host = getattr(self.transport, 'host', None)
        if host is not None and host.returncode is None:
            return '关闭游戏会停止本机托管的联机服务。'
        if getattr(self.transport, 'slot', 0):
            return '关闭游戏会离开当前房间。'
        return ''

    def send(self, action, key=None):
        msg = {'type': 'action', 'action': action}
        if key is not None:
            msg['key'] = key
        self.transport.send(msg)

    def home(self):
        if isinstance(self.transport, BrowserTransport):
            self.transport.battle_gc(False)
        self.panorama_key = self.panorama_steps = None
        self.transport.reset()
        self.caps_sent = False
        self.side_view = None
        self.requested_mode = None
        self.join_side_menu = None
        self.evacuation_ui = False
        self.page = 'home'
        self.presentation = None
        self.scene = None
        self.scene_layout = None
        self.scene_labels = ()
        self.last_input = None
        self.last_send = 0
        self.positions = PositionBuffer()
        self.prediction = LocalPrediction()
        self.prediction_context = None
        self.render_positions = {}
        self.render_scroll = None
        self.applied = None
        self.victory_left = None
        self.settings_sent = False
        pygame.key.stop_text_input()

    def leave(self):
        if not self.transport.slot:
            self.home()
        elif isinstance(self.transport, BrowserTransport):
            self.transport.leave()
        elif not self.leave_task or self.leave_task.done():
            self.leave_task = asyncio.create_task(self.transport.leave())

    def _draw_join_backdrop(self, game):
        if self.join_side_menu is not None:
            self.join_side_menu.menu.frame((), None)
        elif self.evacuation_ui:
            draw_room_backdrop()
        else:
            menu_ui.draw_home(game, entrances=True, can_create=self.can_create_rooms)

    def _cancel_join(self):
        if self.join_side_menu is None:
            self.home()
        else:
            side_menu, self.join_side_menu = self.join_side_menu, None
            pygame.key.stop_text_input()
            side_menu.resume()

    def draw_join_form(self, game, events):
        for event in events:
            if event.type == pygame.TEXTINPUT:
                self.text = (self.text + event.text)[:300]
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self._cancel_join()
                    return
                if event.key == pygame.K_BACKSPACE:
                    self.text = self.text[:-1]
                elif event.key == pygame.K_v and event.mod & (pygame.KMOD_CTRL | pygame.KMOD_GUI):
                    self.text = pygame.scrap.get_text().strip()[:300]
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.join_value():
                    self.start_room('join', self.join_value())
                    return

        panel = menu_dialogs.centered_panel(420, 218)
        field = pygame.Rect(panel.x + 16, panel.y + 101, panel.w - 32, 44)
        cancel, join = menu_dialogs.action_pair(panel)
        value = self.join_value()

        self._draw_join_backdrop(game)
        game._draw_scrim(159)
        menu_ui._panel(game, panel, fill=PAPER, edge=BRASS, radius=14)
        menu_ui._text(game, '加入房间', pygame.Rect(field.x, panel.y + 13, field.w, 42),
                      font=game.font_heading, color=GOLD)
        menu_ui._text(game, '房间码或邀请链接', pygame.Rect(field.x, field.y - 30, field.w, 24),
                      font=game.font_tiny, color=SIGNAL)
        menu_ui._panel(game, field, edge=BRASS)
        input_text = field.inflate(-20, -8)
        display_value = menu_ui.link_preview(self.text, game.font_small, input_text.w, typing=True)
        menu_ui._text(game, display_value or '输入四位房间码', input_text,
                      color=GOLD if self.text else MUTED)
        menu_ui._button(game, cancel, '取消', hint='Esc')
        menu_ui._button(game, join, '加入房间', style='primary' if value else 'disabled', hint='Enter')
        for event in events:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = config.window_to_game(event.pos)
                if cancel.collidepoint(pos):
                    self._cancel_join()
                    return
                if value and join.collidepoint(pos):
                    self.start_room('join', value)
                    return
            elif event.type == pygame.MOUSEMOTION:
                game.cursor_pos = config.window_to_game(event.pos)

    def join_value(self):
        value = self.text.strip()
        if (len(value) == 4 and value.isascii() and value.isdigit()
                or '?room=' in value):
            return value
        return ''

    def start_room(self, mode, value=''):
        pygame.key.stop_text_input()
        self.join_side_menu = None
        self.host_modes = None
        self.leaving_old_routes = False
        self.page = 'room'
        self.transport.begin(mode, value)

    def join_form(self, *, side_menu=None):
        self.text = ''
        self.join_side_menu = side_menu
        if side_menu is not None:
            self.evacuation_ui = True
        self.notice_until = 0
        self.page = 'join'
        if isinstance(self.transport, BrowserTransport):
            self.transport.prompt_join()
        else:
            pygame.key.start_text_input()

    def lobby(self, game, events, state, direction, *, touch_active=None, interrupted=False):
        reset = self.home if not self.transport.slot else self.leave
        rows = []
        error = str(self.transport.error)
        detail = '' if error == 'orientation_mismatch' else JOIN_ERRORS.get(error, error)
        if error == 'room_in_use':
            detail = '已有房间。加入请输入房主的四位房间号，重新创建需等原房间关闭。'
            rows.append(('重新创建', lambda: self.start_room('create')))
        if not state and not self.transport.slot and error in (
                'room_in_use', 'wrong_room_code', 'room_full', 'match_ended', 'invalid_reconnect_token'):
            rows.append(('输入房间号', self.join_form))
        if state:
            if 'extra_modes' in state and not self.caps_sent:
                self.transport.send({'type': 'mode_caps', 'modes': [
                    mode for mode, wire_id in COOP_WIRE_IDS.items() if wire_id in state['extra_modes']]})
                self.caps_sent = True
            orientation = state['orientation']
            wrong_direction = [f"P{p['slot']}" for p in state['players']
                               if p['connected'] and p['orientation'] != orientation]
            if orientation and wrong_direction:
                target = '横屏' if orientation == 'landscape' else '竖屏'
                detail = f"请 {'、'.join(wrong_direction)} 切换至{target}\n电脑调整窗口，手机旋转屏幕"

            slot = int(self.transport.slot)
            me = next((p for p in state['players'] if p['slot'] == slot), None)
            host = slot == state.get('owner_slot', 1)
            def settings(**changes):
                msg = {'type': 'room_settings', 'mode': state['mode'], 'orientation': state['orientation'] or direction}
                msg.update(changes)
                if msg['mode'] == 'campaign':
                    msg.setdefault('difficulty', state['difficulty'])
                    msg.setdefault('start_level', state['start_level'])
                self.transport.send(msg)
            if host and not state['orientation'] and not self.settings_sent:
                settings()
                self.settings_sent = True
            if host:
                modes = ['campaign', 'infinite', *(m for m in state.get('available_modes', []) if m in COOP_MODES)]
                requested = self.requested_mode
                if requested in modes and orientation:
                    self.requested_mode = None
                    settings(mode=requested)
                if state['mode'] not in modes:
                    modes.append(state['mode'])
                next_mode = modes[(modes.index(state['mode']) + 1) % len(modes)]
                rows.append((ROOM_MODES[state['mode']], lambda: settings(mode=next_mode)))
                rows.append((('竖屏' if state['orientation'] == 'portrait' else '横屏'),
                             lambda: settings(orientation='portrait' if state['orientation'] != 'portrait' else 'landscape')))
                if state['mode'] == 'campaign':
                    levels = len(config.LEVEL_CONFIGS)
                    difficulties = ('easy', 'medium', 'hard')
                    rows.extend([
                        (config.DIFFICULTY_PRESETS[state['difficulty']].name,
                         lambda: settings(difficulty=difficulties[(difficulties.index(state['difficulty']) + 1) % 3])),
                        (f"第 {state['start_level']} 关",
                         lambda: settings(start_level=state['start_level'] % levels + 1)),
                    ])
            if me:
                if isinstance(self.transport, BrowserTransport) and me['ready'] and state['mode'] == 'campaign':
                    level = state['start_level']
                    if not self.boss_entry_art.advance(level, config.VIEW_SIZE) and level == 11:
                        self._warm_trench_art()
                revision = state['settings_revision']
                rows.append(('取消准备' if me['ready'] else '准备', lambda: self.transport.send(
                    {'type': 'ready', 'ready': not me['ready'], 'settings_revision': revision})))
                if host:
                    can_start = state.get('can_start', not (orientation and wrong_direction))
                    rows.append(('开始对局', (lambda: self.transport.send(
                        {'type': 'start', 'settings_revision': revision})) if can_start else None))
        disband = bool(state and self.transport.slot == state.get('owner_slot', 1))
        if disband:
            rows.append(('解散房间', self.leave))
        else:
            rows.append(('返回首页' if not self.transport.slot else '离开房间', reset))
        if state:
            labels = [f"P{p['slot']} " + ('已断线' if not p['connected'] else '已准备' if p['ready'] else '未准备')
                      for p in state['players']]
            address = str(getattr(self.transport, 'address', ''))
            if not detail and host and address.startswith('联机证书'):
                detail = address
            elif not detail and host and self.requested_mode in COOP_MODES:
                detail = f'等待支持{ROOM_MODES[self.requested_mode]}的队友加入后切换玩法'
            elif not detail and len(labels) < 2:
                detail = '至少 2 人可开局'
            if monotonic() < self.notice_until and self.notice.startswith('邀请链接'):
                detail = self.notice
            roster = f"{len(labels)}/{state.get('max_players', 2)} 人"
            detail = '\n'.join(filter(None, (' · '.join([roster, *labels[:2]]), ' · '.join(labels[2:]), detail)))
        invite = str(self.transport.invite) if state else ''
        title = f"{ROOM_MODES[state['mode']]}房间" if state else '联机房间'
        self.draw_room(game, rows, events, detail or '正在连接房间…', invite, title=title,
                       hold_last=disband, touch_active=touch_active, interrupted=interrupted)

    def draw_room(self, game, rows, events, detail, invite, *, title='联机房间', hold_last=False,
                  touch_active=None, interrupted=False):
        rects = menu_ui.room_action_rects(len(rows), hold_last=hold_last)
        keys = menu_ui.room_shortcuts(len(rows))
        completed = False
        if hold_last:
            hold_keys = (keys[-1],) if game.desktop_controls else ()
            completed = game.handle_exit_holds(events, (rects[-1], hold_keys), touch_active=touch_active,
                                               interrupted=interrupted) is not None
        copy_rect = menu_ui.draw_room(game, rows, rects, detail, invite, title=title, hold_last=hold_last)
        if completed:
            rows[-1][1]()
            return
        ordinary_rows = rows[:-1] if hold_last else rows
        shortcuts = dict(zip(keys, (action for _, action in ordinary_rows)))
        for event in events:
            pos = None
            if event.type == pygame.KEYDOWN and game.desktop_controls and not getattr(event, 'repeat', False):
                action = shortcuts.get(event.key)
                if action:
                    if hold_last:
                        game.check_exit_hold(interrupted=True)
                    action()
                    return
            elif event.type == pygame.FINGERDOWN:
                pos = game.mobile_controls.event_position(event)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and not getattr(event, 'touch', False):
                pos = config.window_to_game(event.pos)
            elif event.type == pygame.MOUSEMOTION and not getattr(event, 'touch', False):
                game.cursor_pos = config.window_to_game(event.pos)
            if pos is not None:
                if copy_rect is not None and copy_rect.collidepoint(pos):
                    if hold_last:
                        game.check_exit_hold(interrupted=True)
                    try:
                        if self.transport.copy_invite():
                            self.message('邀请链接已复制')
                    except (OSError, SubprocessError, pygame.error):
                        self.message('邀请链接复制失败，请重试')
                    return
                for rect, (_, action) in zip(rects, ordinary_rows):
                    if action and rect.collidepoint(pos):
                        if hold_last:
                            game.check_exit_hold(interrupted=True)
                        action()
                        return

    def frame(self, game, events, window, hidden, touch_active, *, resized=False):
        if any(event.type == pygame.QUIT for event in events):
            return False
        self.ui_state = (False, False)
        self.ui_labels = ()
        self.drawn_to_window = False
        started = monotonic()
        if isinstance(self.transport, BrowserTransport) and self.transport.perf:
            if self.perf_frame is not None:
                self.perf_max[0] = max(self.perf_max[0], (started - self.perf_frame) * 1000)
            self.perf_frame = started
        previous_state, state = self.state, self.transport.state
        self.state = state
        if state and 'extra_modes' in state:
            self.host_modes = state['extra_modes']
        if not game.confirming_application_exit and previous_state and state:
            changed = any(previous_state.get(key) != state.get(key)
                          for key in ('match_id', 'phase', 'owner_slot', 'paused'))
            previous_choice = (previous_state.get('world') or {}).get('choice')
            choice = (state.get('world') or {}).get('choice')
            if changed or previous_choice != choice:
                game.check_exit_hold(interrupted=True)
        if isinstance(self.transport, BrowserTransport):
            self.transport.battle_gc(bool(state and state.get('world') and state.get('phase') == 'playing'))
            if self.page == 'join':
                result = str(self.transport.bridge.joinResult)
                if result == 'join':
                    self.join_side_menu = None
                    self.page = 'room'
                    events = ()
                elif result == 'cancel':
                    side_menu = self.join_side_menu
                    self._cancel_join()
                    if side_menu is not None:
                        self.draw_illustrated(window, lambda: side_menu.menu.frame((), None))
                        return True
                    events = ()
        direction = 'landscape' if config.MOBILE_LANDSCAPE_VIEW else 'portrait'
        away = hidden or (not game.web and not pygame.key.get_focused()
                          and not any(event.type == pygame.WINDOWFOCUSGAINED for event in events))
        interrupted = away or resized
        if not isinstance(self.transport, BrowserTransport):
            self.transport.orientation = direction
        if self.orientation != direction:
            self.orientation = direction
            self.transport.send({'type': 'orientation', 'orientation': direction})
        if away != self.hidden and state:
            self.hidden = away
            self.send('suspend' if away else 'resume')
        if self.transport.ended:
            detail = OLD_ROUTE_HOST if self.leaving_old_routes else JOIN_ERRORS.get(str(self.transport.error), '房间已关闭')
            self.home()
            self.message(detail)
            state = None
            events = ()
            if not game.confirming_application_exit:
                game.check_exit_hold(interrupted=True)
        if (self.leave_task and self.leave_task.done() and self.leave_task.result()
                or isinstance(self.transport, BrowserTransport) and self.transport.leaveResult):
            self.leave_task = None
            self.home()
            if self.leaving_old_routes:
                self.message(OLD_ROUTE_HOST)
            state = None
            events = ()
            if not game.confirming_application_exit:
                game.check_exit_hold(interrupted=True)
        if game.exit_prompt is not None:
            game.handle_exit_prompt(events, touch_active, interrupted=interrupted)
            if game.application_exiting:
                return False
            events = ()
        if self.page in ('home', 'join') or not (state and state.get('world')):
            start_music()
        if self.requested_mode == 'run_gun':
            self.evacuation_ui = True
        elif self.page == 'room' and state:
            # The confirmed room mode takes over once the server responds.
            self.evacuation_ui = state['mode'] == 'run_gun'
        with menu_target(None) if self.evacuation_ui else nullcontext():
            self._draw_page(game, events, window, state, direction, away, touch_active, resized, interrupted)
        return not game.application_exiting

    def _draw_page(self, game, events, window, state, direction, away, touch_active, resized, interrupted):
        if self.page == 'home':
            self.draw_home(game, events, window, touch_active=touch_active, interrupted=interrupted)
        elif self.page == 'join':
            if isinstance(self.transport, BrowserTransport):
                self.draw_illustrated(window, lambda: self._draw_join_backdrop(game))
            else:
                self.draw_illustrated(window, lambda: self.draw_join_form(game, events))
        elif state and state['mode'] not in ROOM_MODES:
            self.draw_illustrated(window, lambda: self.draw_room(
                game, [('离开房间', self.leave)], events, '此玩法已下线，请房主更新游戏', '',
                hold_last=True, touch_active=touch_active, interrupted=interrupted))
        elif (state and state.get('world', {}).get('kind') == 'run_gun' and self.host_modes is not None
              and COOP_WIRE_IDS['run_gun'] not in self.host_modes):
            # Older hosts restore an existing seat by token before checking its map catalog.
            if not self.leaving_old_routes:
                self.leaving_old_routes = True
                self.leave()
            self.draw_illustrated(window, lambda: self.draw_room(
                game, [('离开房间', self.leave)], events, OLD_ROUTE_HOST, ''))
        elif state and state.get('world'):
            if state['world'].get('kind') == 'run_gun':
                from game_core.modes.run_gun.view import SideView
                if self.side_view is None:
                    self.side_view=SideView()
                self.side_view.frame(self, game, state, events, away, window, touch_active=touch_active, resized=resized)
            else:
                self.battle(game, state, events, away, touch_active, window, resized=resized)
        else:
            self.draw_illustrated(window, lambda: self.lobby(
                game, events, state, direction, touch_active=touch_active, interrupted=interrupted))
        if game.exit_prompt is not None:
            if self.drawn_to_window:
                self.draw_illustrated(window, lambda: menu_dialogs.draw_exit_confirmation(game), clear_borders=False)
            else:
                menu_dialogs.draw_exit_confirmation(game)
            self.ui_state = (False, False)
            self.ui_labels = ()

    def record_rendered_frame(self, now, *, reset=False):
        if reset or not self.ui_state[0]:
            self._fps_started = None
            self._fps_frames = self.displayed_fps = 0
        elif self._fps_started is None:
            self._fps_started = now
        else:
            self._fps_frames += 1
            elapsed = now - self._fps_started
            if elapsed >= 1:
                self.displayed_fps = round(self._fps_frames / elapsed)
                self._fps_started = now
                self._fps_frames = 0

    def draw_home(self, game, events, window, *, touch_active=None, interrupted=False):
        requested = str(getattr(self.transport.bridge, 'requestedMode', '')) if isinstance(self.transport, BrowserTransport) else ''
        if requested == 'run_gun' and game.exit_prompt is None:
            self.transport.bridge.requestedMode = ''
            self.page = 'single'
            game._activate_home_action('modes')
            return
        entry_url = getattr(self.transport, 'entry_url', '')
        entry_qr = getattr(self.transport, 'entry_qr', '') if entry_url else ''
        web_version = getattr(self.transport, 'web_version', '') if entry_qr and not game.web else ''
        rects = menu_ui.entrance_rects(can_create=self.can_create_rooms, show_web=bool(entry_url),
                                       entry_qr=entry_qr, web_version=web_version)
        quit_keys = (menu_ui.ENTRANCE_SHORTCUTS['quit'],)
        if game.handle_exit_holds(events, (rects['quit'], quit_keys), touch_active=touch_active,
                                  interrupted=interrupted) is not None:
            game._exit_application()
            return
        action = None
        for event in events:
            pos = None
            if event.type == pygame.KEYDOWN and not getattr(event, 'repeat', False):
                action = {pygame.K_RETURN: 'single', pygame.K_KP_ENTER: 'single',
                          pygame.K_k: 'keys'}.get(event.key)
                action = next((name for name, key in menu_ui.ENTRANCE_SHORTCUTS.items()
                               if key == event.key and name in rects), action)
            elif event.type == pygame.FINGERDOWN:
                pos = game.mobile_controls.event_position(event)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and not getattr(event, 'touch', False):
                pos = config.window_to_game(event.pos)
            elif event.type == pygame.MOUSEMOTION and not getattr(event, 'touch', False):
                game.cursor_pos = config.window_to_game(event.pos)
            if pos is not None:
                action = next((key for key, rect in rects.items() if rect.collidepoint(pos)), None)
            if action:
                break

        detail = self.notice if monotonic() < self.notice_until else ''
        if not detail and not isinstance(self.transport, BrowserTransport):
            status = str(self.transport.address)
            if status.startswith(('联机', '离线下载')):
                detail = status
        self.draw_illustrated(window, lambda: menu_ui.draw_home(
            game, entrances=True, detail=detail, entry_url=entry_url, entry_qr=entry_qr, web_version=web_version,
            can_create=self.can_create_rooms))

        if not action or action == 'quit':
            return
        game.check_exit_hold(interrupted=True)
        if action in ('single', 'modes', 'keys'):
            self.page = 'single'
            game._activate_home_action('easy' if action == 'single' else action)
        elif action == 'create':
            self.start_room('create')
        elif action == 'join':
            self.join_form()
        elif action == 'web':
            self.transport.open_home_link(entry_url)

    def draw_illustrated(self, window, draw, *, clear_borders=True):
        scene = config.SCR
        if clear_borders and window.get_size() != config.VIEW_SIZE:
            if self.evacuation_ui:
                bitmap_ui.stamp(window, 'scrim', window.get_rect(), config.OCEAN_DEEP)
            else:
                window.fill(config.OCEAN_DEEP)
        config.SCR = RenderSurface(window, scene.get_size(), config.VIEW_SIZE,
                                   config.VIEW_OFFSET, desktop_ui=True)
        try:
            draw()
        finally:
            config.SCR = scene
        self.drawn_to_window = True

    def battle(self, game, state, events, away, touch_active, window=None, *, resized=False):
        from online.adapters.presentation import Presentation
        slot = int(self.transport.slot)
        me = next((p for p in state['players'] if p['slot'] == slot), None)
        if me is None:
            self.home()
            return
        size = tuple(state['world_size'])
        local_names = ('SCR', 'SCREEN_WIDTH', 'SCREEN_HEIGHT', 'GAME_AREA_LEFT', 'GAME_AREA_RIGHT',
                       'GAME_AREA_BOTTOM', 'MOBILE_LANDSCAPE_VIEW', 'VIEW_SCALE', 'VIEW_SIZE', 'VIEW_OFFSET',
                       'campaign_time_ms')
        local = {name: getattr(config, name) for name in local_names}
        if self.presentation is None:
            try:
                self.presentation = Presentation(
                    pygame.Surface(size, pygame.SRCALPHA), integrated=True, desktop_controls=game.desktop_controls,
                    web=game.web, mobile_web=game.mobile_web)
            finally:
                for name, value in local.items():
                    setattr(config, name, value)
        presentation = self.presentation
        view = presentation.view
        waiting_to_continue = (view.state == GameState.INFINITE_CONTINUE
                               and presentation.match_id == state['match_id'])
        new_state = self.applied is not state
        if new_state:
            try:
                presentation.apply(state, slot)
            finally:
                for name, value in local.items():
                    setattr(config, name, value)
        view.desktop_controls, view.web, view.mobile_web = game.desktop_controls, game.web, game.mobile_web
        view.desktop_quality = game.desktop_quality
        view.controls = game.controls
        view.clock = game.clock
        view.lan = self
        view.menu_game = game
        view.supports_weapon_cycle = state.get('weapon_cycle', False)
        view.match_active = state['phase'] == 'playing'
        local_surface = config.SCR
        view.player_hp, view.max_player_hp = me['hp'], max(1, me['max_hp'])
        view.player.gold = state['gold']
        view.shop_notice = str(self.transport.error)
        view.player.owned_weapons = [p['key'] for p in state['catalog']['weapons'] if p['owned']]
        view.player.owned_characters = [p['key'] for p in state['catalog']['characters'] if p['owned']]
        paused = state['paused'] and state['pause_reason'] != 'revive'
        mode = state['mode']
        view.state = GameState.PLAYING if state['stage'] != 'boss' else GameState.BOSS_FIGHT
        if state['phase'] == 'won':
            view.state = GameState.VICTORY
        elif state['phase'] == 'lost':
            view.state = GameState.GAME_OVER
        elif mode == 'infinite' and not me['alive']:
            if me['continue_ms']:
                view.state = GameState.INFINITE_REVIVING
            elif waiting_to_continue:
                view.state = GameState.INFINITE_CONTINUE
            else:
                view._show_infinite_continue()
        elif me['shop_open']:
            view.state = GameState.SHOP
        elif paused and state['pause_reason'] != 'shop':
            view.state = GameState.PAUSED
        elif not me['alive']:
            view.state = GameState.INFINITE_COUNTDOWN if me['continue_ms'] else GameState.GAME_OVER
        view.game_over_reason = me.get('defeat_reason') or ''
        reason = PAUSE_STATUS.get(state['pause_reason'], '')
        view.pause_status = reason
        view.pause_room_code = self.room_code
        config.campaign_time_ms = presentation.time_ms
        try:
            active, current_input = self._battle_input(view, state, me, events, away, touch_active, resized=resized)
            game.desktop_quality = view.desktop_quality
            now = monotonic()
            self._update_battle_prediction(state, me, now, active, new_state, current_input)
            self._draw_battle_world(state, me['slot'], size, local, window, new_state, now,
                                    current_input[:2], active)
            self.ui_state = (view.state in (GameState.PLAYING, GameState.BOSS_FIGHT),
                             view.state == GameState.PAUSED and game.exit_prompt is None)
            if active and self.browser_viewport is not None and window is not None:
                self.ui_labels = list(self.ui_labels)
                view._ui_labels = self.ui_labels
            view.draw_local_hud(self.displayed_fps if isinstance(self.transport, BrowserTransport) else None)
            for notice in state.get('notices', []):
                if notice['recipient_slot'] != slot:
                    continue
                key = 'lan-notice:' + state['match_id'] + ':' + notice['event_id'] + ':' + str(slot)
                browser = isinstance(self.transport, BrowserTransport)
                if key not in self.seen and not away and not (browser and self.transport.noticeSeen(key)):
                    self.message('队友已退出，你可以继续游戏')
                    self.seen.add(key)
                    if browser:
                        self.transport.markNotice(key)
                if key in self.seen or browser and self.transport.noticeSeen(key):
                    self.transport.send({'type': 'ack_notice', 'match_id': state['match_id'], 'event_id': notice['event_id']})
            if game.exit_prompt is None:
                view.draw_local_overlay(me)
            if view.web and state['pause_reason'] == 'shop' and not away:
                self._warm_shop_art(view.all_players, view.player.owned_characters)
            if view.state == GameState.VICTORY and view.victory_end <= config.game_ticks() and self.victory_left != state['match_id']:
                self.victory_left = state['match_id']
                self.leave()
            if view.state == GameState.PAUSED:
                reason = ''  # The pause panel already displays this status.
            others = [f"P{p['slot']}  HP {p['hp']}/{p['max_hp']}" for p in state['players'] if p['slot'] != slot]
            error = str(self.transport.error)
            if error == 'paused':
                error = ''
            status = self.notice if monotonic() < self.notice_until else (reason or error or '　'.join(others))
            if isinstance(self.transport, BrowserTransport) and self.transport.perf:
                self.perf_max[2] = max(self.perf_max[2], self.transport.decode_ms)
                now = monotonic()
                if self.perf_at is None or now - self.perf_at >= 1:
                    gap = float(self.transport.maxSnapshotGap)
                    frame, draw, decode = self.perf_max
                    self.perf_text = f'NET3 P{int(self.predicting)} F{frame:.0f} D{draw:.0f} J{decode:.0f} N{gap:.0f}ms'
                    self.perf_at = now
                    self.perf_max = [0, 0, 0]
                status = self.perf_text
            if status:
                _, health, _ = view._hud_controls()
                width = min(320, config.SCREEN_WIDTH - 32)
                rect = pygame.Rect(0, health.top - 46, width, 20)
                rect.centerx = health.centerx
                if status == reason:
                    menu_ui._panel(view, rect.inflate(0, 10), fill=PAPER, edge=BRASS)
                    menu_ui._text(view, status, rect.inflate(-12, 0), font=view.font_tiny,
                                  color=SIGNAL, align='center')
                else:
                    rect.w = min(width, view.font_tiny.size(status)[0] + 18)
                    rect.centerx = health.centerx
                    view._draw_panel(*rect, accent=(69, 116, 138), fill=(6, 23, 37), r=6, alpha=235)
                    view._draw_text_fit(status, view.font_tiny, (224, 244, 253),
                                        rect.inflate(-10, -2), align='center')
        finally:
            view._ui_labels = None
            config.SCR = local_surface
            config.campaign_time_ms = local['campaign_time_ms']

    def _prepare_next_panorama(self, view, level, size):
        from game_core.asset_loader import image_variant
        from game_core.background import is_web_panorama_reduction, prepare_web_panorama

        next_level = level % len(config.INFINITE_BOSS_HP) + 1 if view.infinite_mode else level + 1
        if next_level > len(config.LEVEL_CONFIGS):
            return
        if self.desktop_level_art is not None:
            self.desktop_level_art.advance(next_level, size, browser_ready=False, logical_background=False)
            return
        key = next_level, size, image_variant()
        if key != self.panorama_key:
            keep_bands = is_web_panorama_reduction(self.panorama_key, key)
            self.panorama_key = key
            if not keep_bands:
                self.panorama_steps = prepare_web_panorama(*key)
                if next_level == 12:
                    from game_core.main import _load_browser_level_art

                    self.panorama_steps = chain(self.panorama_steps, _load_browser_level_art(*key, ()))
        if self.panorama_steps is not None and next(self.panorama_steps, True) is True:
            self.panorama_steps = None

    def _warm_trench_art(self, wave_time=None):
        from game_core.asset_loader import image_variant
        from game_core.bosses.trench import ShieldfishBoss

        variant = image_variant()
        if variant != self.trench_art_variant:
            self.trench_art_variant = variant
            self.trench_art = ShieldfishBoss.warm_web_attack_art()
            return  # The background can already require a decode on this frame.
        if wave_time is not None:
            if wave_time < self.trench_next_load:
                return
            self.trench_next_load = wave_time + .5
        next(self.trench_art, None)

    def _warm_shop_art(self, players, owned_characters):
        from game_core import asset_loader
        from game_core.animation import frame, player_combat_sheets

        characters = tuple(dict.fromkeys(p.character for p in players))
        owned = tuple(owned_characters)
        key = asset_loader.image_variant(), characters, owned
        if key != self.shop_art_key:
            if self.shop_art_key is None or key[0] != self.shop_art_key[0]:
                self.prepared_shop_art.clear()
            self.shop_art_key = key
            # Teammates can switch to any owned character after the shop closes.
            sheets = [f'player_{character}_down' for character in owned if character in config.CHARACTER_DEFS]
            for character in characters:
                sheets.extend(player_combat_sheets(character))
            self.shop_art = (name for name in sheets if name not in self.prepared_shop_art)
        if name := next(self.shop_art, None):
            frame(name, 0)
            self.prepared_shop_art.add(name)

    def _battle_input(self, view, state, me, events, away, touch_active, *, resized=False):
        if view.menu_game.exit_prompt is not None:
            view.check_exit_hold(interrupted=True)
            view.mobile_controls.reset()
            return False, (0, 0, False)
        if view.state == GameState.INFINITE_CONTINUE:
            if not away:
                view.handle_local_events(events)
            view.check_exit_hold(touch_active, interrupted=away or resized)
            if not away:
                view._update_infinite_continue(pygame.time.get_ticks())
            return False, (0, 0, False)
        if state['pause_reason'] == 'shop' and not me['shop_open']:
            events = [event for event in events if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE]
        view.handle_local_events(events, touch_active=touch_active, interrupted=away or resized)
        if touch_active is not None:
            view.mobile_controls.release_inactive_touches(touch_active)
        active = (view.state in (GameState.PLAYING, GameState.BOSS_FIGHT) and state['stage'] != 'transition'
                  and not state['paused'] and not away and view.menu_game.exit_prompt is None
                  and (not isinstance(self.transport, BrowserTransport) or self.transport.ready))
        if not active:
            view.mobile_controls.reset()
            return False, (0, 0, False)
        x, y = view.mobile_controls.axis
        shoot = view._mobile_fire_active()
        if not view.mobile_web:
            keys = pygame.key.get_pressed()
            dx = int(view._key_pressed(keys, 'p1_right')) - int(view._key_pressed(keys, 'p1_left'))
            dy = int(view._key_pressed(keys, 'p1_down')) - int(view._key_pressed(keys, 'p1_up'))
            if dx or dy:
                x, y = dx, dy
            shoot = shoot or view._key_pressed(keys, 'p1_shoot')
        return True, (x, y, bool(shoot))

    def _update_battle_prediction(self, state, me, now, active, new_state, current_input):
        self.prediction_speed = me.get('move_speed', 0)
        self.predicting = (active and self.prediction_speed > 0
                           and 'input_seq' in me and 'input_age_ms' in me)
        context = (state['match_id'], state['orientation'], state.get('current_level'), state.get('whale_phase'), self.predicting)
        context_changed = context != self.prediction_context
        if context_changed:
            self.prediction = LocalPrediction()
            self.prediction_context = context
        if self.predicting and (new_state or context_changed):
            self.prediction.reconcile((me['x'], me['y']), me['input_seq'], me['input_age_ms'], now)
        age = now - self.last_send
        # Small refresh jitters should still allow one input change per 60 Hz frame.
        if not state['paused'] and (age >= .05 or (age >= 1 / 60 - .002 and current_input != self.last_input)):
            self.last_send = now
            self.last_input = current_input
            x, y, shoot = current_input
            sequence = self.transport.send({'type': 'input', 'dx': x, 'dy': y, 'shoot': shoot})
            self.prediction.sent_input(sequence, now)

    def _draw_battle_world(self, state, slot, size, local, window, new_state, now, axis, active):
        view = self.presentation.view
        local_surface = config.SCR
        stamp = now * 1000
        if new_state:
            self.positions.push(state, stamp)
        positions, scroll = self.positions.sample(stamp)
        # Keep reviving characters at their authoritative defeat positions.
        for player in state['world']['players']:
            if player['slot'] == slot or player['slot'] in view.reviving_slots:
                positions.pop(player['id'], None)
        moving = positions != self.render_positions or scroll != self.render_scroll
        self.render_positions, self.render_scroll = positions, scroll
        show_labels = active and self.browser_viewport is not None and window is not None
        direct = window is not None and self.predicting
        layout = None if window is None else (window.get_size(), local_surface.get_size(), config.VIEW_SIZE,
                                              config.VIEW_OFFSET, show_labels, self.browser_viewport,
                                              self.render_density, view.actor_scale_percent, config.WEB_SAFE_INSETS,
                                              local['GAME_AREA_LEFT'], local['GAME_AREA_RIGHT'])
        if new_state or moving or self.predicting or layout is None or layout != self.scene_layout:
            if window is None:
                target = local_surface
            elif direct:
                target = window
            else:
                if self.scene is None or self.scene.get_size() != layout[0]:
                    self.scene = pygame.Surface(layout[0]).convert(window)
                target = self.scene
            draw_started = monotonic()
            self._compose_battle(size, local, target, window is not None, axis, now, show_labels)
            self.perf_max[1] = max(self.perf_max[1], (monotonic() - draw_started) * 1000)
            self.applied = state
            self.scene_layout = None if direct else layout
        self.ui_labels = self.scene_labels if show_labels else ()
        if window is not None:
            if not direct:
                window.blit(self.scene, (0, 0))
            config.SCR = RenderSurface(window, local_surface.get_size(), config.VIEW_SIZE, config.VIEW_OFFSET,
                                       desktop_ui=True, blit_flags=pygame.BLEND_ALPHA_SDL2 if view.web else 0)
            self.drawn_to_window = True

    def _compose_battle(self, size, local, target, projected, axis, now, show_labels):
        presentation = self.presentation
        view = presentation.view
        local_surface = config.SCR
        view_size = config.VIEW_SIZE if projected else local_surface.get_size()
        offset = config.VIEW_OFFSET if projected else (0, 0)
        hud_scale = view_size[0] / local_surface.get_width()
        viewport = pygame.Rect(offset, view_size)
        arena = boss_hud.battlefield(viewport, round(view.hud_top_inset * hud_scale))
        rect = pygame.Rect(0, 0, *size).fit(arena)
        local_landscape = local['MOBILE_LANDSCAPE_VIEW']
        room_landscape = presentation.orientation == 'landscape'
        if local_landscape and room_landscape:
            left, right = local['GAME_AREA_LEFT'], local['GAME_AREA_RIGHT']
            world_left, world_right = config.default_battle_bounds(size[0], True)
            hitbox_width = round(Player.SIZE[0] * config.MOBILE_LANDSCAPE_ENTITY_SCALE)
            center_span = world_right - world_left - hitbox_width
            radius = Player.sprite_half_width(config.ACTOR_BASE_SCALE * view.actor_scale_percent / 100)
            # Fit the room's travel range with room for the character art at either edge.
            scale = min(rect.w / size[0], max(1, right - left - 2 * radius) * hud_scale / center_span)
            rect.size = (max(1, int(size[0] * scale)), max(1, round(size[1] * scale)))
            rect.center = (offset[0] + round((left + right) * hud_scale / 2), arena.centery)
        room_scale = rect.w / size[0]
        # Keep the complete room; compensate object sizes for its letterboxing.
        view.presentation_scale = hud_scale / room_scale
        entity_scale = lambda landscape: (config.MOBILE_LANDSCAPE_ENTITY_SCALE if landscape
                                           else config.MOBILE_PORTRAIT_ENTITY_SCALE)
        boss_scale = lambda landscape: (config.MOBILE_LANDSCAPE_BOSS_SCALE if landscape
                                         else config.MOBILE_PORTRAIT_ENTITY_SCALE)
        view.presentation_actor_scale = entity_scale(local_landscape) / entity_scale(room_landscape)
        view.presentation_boss_scale = boss_scale(local_landscape) / boss_scale(room_landscape)
        labels = [] if show_labels else None
        world_target = None
        if projected:
            world_target = getattr(self, 'world_target', None)
            if (world_target is None or world_target.get_size() != size
                    or self.projected.get_size() != rect.size
                    or world_target.desktop_ui != view.desktop_controls):
                self.projected = pygame.Surface(rect.size, pygame.SRCALPHA)
                world_target = self.world_target = RenderSurface(
                    self.projected, size, rect.size, (0, 0), track_damage=True,
                    desktop_ui=view.desktop_controls)
        try:
            # Map the local buttons onto the fitted room canvas used by the actors.
            if self.browser_viewport is not None:
                css_scale = room_scale * self.browser_viewport[1] / view_size[1]
                # Keep the base 16 px status font legible when the room is letterboxed on a phone.
                view._status_badge_scale = max(1, min(1.75, 12 / (16 * css_scale)))
            view._projected_field_badge_obstacles = [
                pygame.Rect(round((button.x * hud_scale + offset[0] - rect.x) / room_scale),
                            round((button.y * hud_scale + offset[1] - rect.y) / room_scale),
                            round(button.w * hud_scale / room_scale), round(button.h * hud_scale / room_scale))
                for button in view._field_badge_obstacles()]
            restored = []
            restored_previous = []
            restored_trails = []
            if self.predicting:
                from online.shared.world import configure_world
                configure_world(presentation.orientation)
                player = view.player
                left, right = player.horizontal_limits()
                bottom = player.bottom_limit()
                def clamp(point):
                    return max(left, min(right, point[0])), max(80, min(bottom, point[1]))
                predicted = self.prediction.advance(now, axis, self.prediction_speed, clamp)
                if predicted is not None:
                    restored.append((player, player.x, player.y))
                    player.x, player.y = predicted
            for ident, position in self.render_positions.items():
                obj = presentation.objects.get(ident)
                if obj is not None and position != (obj.x, obj.y):
                    restored.append((obj, obj.x, obj.y))
                    dx, dy = position[0] - obj.x, position[1] - obj.y
                    # Keep projectile geometry in the same frame as the interpolated head.
                    if hasattr(obj, 'prev_x') and hasattr(obj, 'prev_y'):
                        restored_previous.append((obj, obj.prev_x, obj.prev_y))
                        obj.prev_x += dx
                        obj.prev_y += dy
                    for attr in ('sniper_trail', 'missile_trail'):
                        trail = getattr(obj, attr, None)
                        if trail:
                            restored_trails.append((obj, attr, trail))
                            setattr(obj, attr, [(x + dx, y + dy) for x, y in trail])
                    obj.x, obj.y = position
            try:
                presentation.draw(world_target, clear=world_target is None, ui_labels=labels)
            finally:
                for obj, x, y in restored:
                    obj.x, obj.y = x, y
                for obj, x, y in restored_previous:
                    obj.prev_x, obj.prev_y = x, y
                for obj, attr, trail in restored_trails:
                    setattr(obj, attr, trail)
        finally:
            view._projected_field_badge_obstacles = None
            for name, value in local.items():
                setattr(config, name, value)
            config.campaign_time_ms = presentation.time_ms
        self.scene_labels = ()
        if labels:
            ui_x = local_surface.get_width() / target.get_width()
            ui_y = local_surface.get_height() / target.get_height()
            self.scene_labels = tuple(
                (text, font_size * room_scale * ui_y, bold, color,
                 (rect.x + x * room_scale) * ui_x, (rect.y + y * room_scale) * ui_y,
                 w * room_scale * ui_x, h * room_scale * ui_y, align)
                for text, font_size, bold, color, x, y, w, h, align in labels)
        from game_core.background import background_art, draw_scrolling_background_art, scrolling_background_art
        level = view.infinite_background_level if view.infinite_mode else view.current_level
        finale = level == 12
        intro = view.web_level_intro_active()
        entry_loading = (view.web and (view.boss is None or intro)
                         and (not intro or view.level_title_until - presentation.time_ms < 2000)
                         and self.boss_entry_art.advance(level, view_size))
        if not finale and not entry_loading and (view.web or self.desktop_level_art is not None):
            self._prepare_next_panorama(view, level, view_size)
        if view.web and not entry_loading and level == 11 and view.boss is None and not intro:
            self._warm_trench_art(now)
        if target.get_size() != view_size:
            target.fill(config.OCEAN_DEEP)
        background = (view.scrolling_background(view_size, room_size=size) if finale
                      else view.trench_boss_background(view_size))
        scrolling = background is None and self.render_scroll is not None and view._scrolls_background()
        progress = self.render_scroll / BACKGROUND_SCROLL_TICKS if scrolling else None
        if not (scrolling and draw_scrolling_background_art(
                target, offset, level, view_size, progress)):
            if background is None:
                background = (scrolling_background_art(level, view_size, progress) if scrolling
                              else view.scrolling_background(view_size))
            if background is None:
                background = background_art(level, view_size)
            if background is not None:
                target.blit(background, offset)
                if finale:
                    from game_core.bosses.whale_scene import draw_motion
                    draw_motion(target.subsurface(arena), view.finale_whale, room_size=size)
            else:
                target.fill(config.OCEAN_DEEP)
        if view.bg_transition_prev is not None:
            from game_core.asset_loader import scale_surface_cached
            previous = scale_surface_cached(view.bg_transition_prev, view_size)
            remaining = (view.bg_transition_until - presentation.time_ms) / BG_FADE_MS
            prev_alpha = previous.get_alpha()
            previous.set_alpha(round(255 * min(1, remaining) ** 3))
            try:
                target.blit(previous, offset)
            finally:
                previous.set_alpha(prev_alpha)
        config.SCR = (RenderSurface(target, local_surface.get_size(), view_size, offset, desktop_ui=True)
                      if world_target is not None else local_surface)
        try:
            for alpha, color in presentation.scrims:
                view._draw_scrim(alpha, color)
        finally:
            config.SCR = local_surface
        if world_target is not None:
            blit_flags = 0 if not target.get_masks()[3] else pygame.BLEND_ALPHA_SDL2
            world_target.composite_onto(target, offset=rect.topleft, blit_flags=blit_flags)
        else:
            target.blit(pygame.transform.smoothscale(presentation.surface, rect.size), rect)
