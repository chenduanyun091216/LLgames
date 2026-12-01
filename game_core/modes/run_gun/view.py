"""Local controls and rendering for the authoritative platform game."""
import math
from time import monotonic
import pygame

from game_core import config
from game_core.entities import Bullet
from .controls import KEYPAD_AIM, command_for, portrait_controls
from .game import RunGun
from .art import draw_scene
from .menu import draw_overlay, menu_target, overlay_layout


class SideView:
    def __init__(self):
        self.actor=None
        self.context=None
        self.last_input=None
        self.sent=0
        self.motion_tick = None
        self.motion_start = {}
        self.motion_end = {}
        self.motion_at = self.motion_span = 0.

    def _positions(self, state, reset):
        world = state['world']
        tick = world['clock']
        now = monotonic()
        end = {p['slot']: (p['x'], p['y']) for p in state['players']}
        for unit in world.get('encounter', {}).get('units', ()):
            if 'id' in unit:
                end['unit', unit['id']] = unit['x'], unit['y']
        end['camera'] = (world['camera'], 0)
        if reset or self.motion_tick is None or tick < self.motion_tick or now - self.motion_at > .2:
            self.motion_start = self.motion_end = end
            self.motion_span = 0.
            self.motion_tick, self.motion_at = tick, now
        elif tick != self.motion_tick:
            self.motion_start = self._sample_motion(now)
            self.motion_end = end
            self.motion_span = min(.1, (tick - self.motion_tick) / 60)
            self.motion_tick, self.motion_at = tick, now
        return self._sample_motion(now)

    def _sample_motion(self, now):
        alpha = min(1., (now - self.motion_at) / self.motion_span) if self.motion_span else 1.
        points = {}
        for key, (x, y) in self.motion_end.items():
            px, py = self.motion_start.get(key, (x, y))
            if abs(px-x) + abs(py-y) > 160:
                px, py = x, y
            points[key] = (px + (x-px)*alpha, py + (y-py)*alpha)
        return points

    @staticmethod
    def snapshot_bullets(world):
        styles = world.get('bullet_styles')
        missiles = {index: (child, trail) for index, child, trail in world.get('bullet_missiles', ())}
        for i, (x, y, dx, dy, weapon, _) in enumerate(world['bullets']):
            heading = math.degrees(math.atan2(dx, -dy))
            # Older rooms only sent velocity. Their shot spread is relative to the closest 45° aim.
            spread = round(heading - round(heading / 45) * 45)
            bullet = Bullet(x, y, config.WEAPON_DEFS[weapon], weapon, angle=spread)
            bullet.angle = heading
            if styles is not None:
                bullet.radius, color = styles[i]
                bullet.color = tuple(color)
            if i in missiles:
                child, bullet.sniper_trail = missiles[i]
                bullet.sniper_missile = not child
                bullet.sniper_submissile = child
            yield bullet

    def frame(self,lan,game,state,events,away,window):
        world=state['world']
        context=state['match_id'],world['epoch']
        changed = self.context != context
        if changed:
            auto_fire = self.actor.auto_fire if self.actor is not None and self.context[0] == context[0] else None
            self.actor = RunGun(world['stage'], touch=game.mobile_web, controls=game.controls, auto_fire=auto_fire)
            self.context=context
            self.last_input=None
        a=self.actor
        me=next(p for p in state['players'] if p['slot']==int(lan.transport.slot))
        points = self._positions(state, changed or away or state['paused'] or state['phase'] != 'playing')
        a.x, a.y = points[me['slot']]
        a.hp = me['hp']
        a.facing,a.crouching=me['facing'],me['crouching']
        a.grounded = me.get('grounded', True)
        a.radiation_view = me.get('radiation', (None, None))
        a.camera,a.tick=points['camera'][0],world['clock']
        a.bullets, a.crabs = list(self.snapshot_bullets(world)), world['crabs']
        a.mission.objectives, a.mission.elapsed = world['objectives'], world['winch']
        a.mission.winch_at = world.get('winch_at')
        a.mission.cargo = world.get('cargo', False)
        a.score, a.cargo_secured = world.get('score', 0), world.get('cargo_secured', False)
        a.total_ticks = world.get('total_ticks', state['tick'])
        a.player.character=me.get('character')
        a.player.current_weapon=me.get('weapon','pistol')
        a.player.animation_skill=me.get('skill')
        a.player.animation_skill_at=me.get('cast')
        a.player.last_shot_time=me.get('shot',-1000)
        a.player.water_boost_until = me.get('boost', 0)
        a.player.fire_shield_until, a.player.fire_shield_hits = me.get('shield', (0, 0))
        a.radiation.active_until = me.get('laser_until', 0)
        a.safe_until = me.get('guard', 0)
        a.view_alive = me['alive']
        a.view_party = len(state['players']) > 1
        a.marker_index = me.get('marker', 0)
        a.rescue_progress = me.get('rescue', 0)
        a.vx=245 if me.get('moving') else 0
        a.cast_ready=me.get('cooldowns',{})
        a.aim=me.get('aim')
        a.effects=world.get('effects',[])
        if 'encounter' in world:
            encounter = world['encounter']
            for key in ('boss', 'shots', 'zones', 'clock'):
                setattr(a.encounter, key, encounter[key])
            a.encounter.canisters = encounter.get('canisters', [])
            a.encounter.units = []
            for unit in encounter['units']:
                x, y = points.get(('unit', unit.get('id')), (unit['x'], unit['y']))
                a.encounter.units.append(dict(unit, x=x, y=y))
            a.encounter.frozen_crabs = {x: (since, until) for x, since, until in encounter.get('frozen_crabs', ())}
            a.combat_feedback.sync(encounter.get('feedback', ()), a.encounter.clock, a.camera, a.WIDTH,
                                   audible=not away and not state['paused'])
        a.state='playing'
        def action(name, key=None):
            message = dict(type='mode_action', epoch=world['epoch'], action=name)
            if key is not None:
                message['key'] = key
            lan.transport.send(message)
        bounds=a.surface.get_rect().fit(config.SCR.get_rect())
        bounds.center=config.SCR.get_rect().center
        overlay = state['phase']
        if overlay == 'playing':
            if world['choice']:
                overlay = 'departed'
            elif state['paused']:
                overlay = 'paused'
        commands = []
        for e in events:
            command = key = None
            if e.type==pygame.KEYDOWN:
                if getattr(e, 'repeat', False):
                    continue
                if e.key == pygame.K_ESCAPE:
                    command = {'playing': 'pause', 'paused': 'pause', 'won': 'leave', 'lost': 'leave'}.get(overlay)
                elif e.key == pygame.K_n and overlay in ('paused', 'departed'):
                    command = 'confirm_leave'
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and overlay in ('won', 'lost'):
                    command = 'leave'
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and world['choice']:
                    command = 'continue_solo'
                else:
                    command, key = command_for(a.bindings, e.key)
            elif e.type in (pygame.FINGERDOWN,pygame.MOUSEBUTTONDOWN):
                if e.type==pygame.MOUSEBUTTONDOWN and (e.button != 1 or getattr(e,'touch',False)):continue
                pos=(game.mobile_controls.event_position(e) if e.type==pygame.FINGERDOWN
                     else config.window_to_game(e.pos))
                if overlay != 'playing':
                    _, left, right = overlay_layout(overlay)
                    if left.collidepoint(pos):
                        command = 'leave' if overlay in ('won', 'lost') else 'confirm_leave'
                    elif right.collidepoint(pos):
                        command = {'departed': 'continue_solo', 'paused': 'pause'}.get(overlay)
                else:
                    pt=((pos[0]-bounds.x)*960/bounds.w,(pos[1]-bounds.y)*540/bounds.h)
                    if e.type == pygame.FINGERDOWN:
                        a.touch = True
                    if not a.touch:
                        continue
                    portrait = portrait_controls(config.SCR.get_height(), bounds.h)
                    for name,r in a.buttons(portrait).items():
                        if r.collidepoint(pt):
                            a.touches[getattr(e,'finger_id','mouse')]=name
                            if name=='shoot' and e.type==pygame.FINGERDOWN:a.touch_aim[e.finger_id]=(e.x,e.y)
                            if name not in a.held_keys or name == 'jump':
                                command = name
                            break
            elif e.type==pygame.FINGERMOTION and e.finger_id in a.touch_aim:
                ox,oy=a.touch_aim[e.finger_id]
                if abs(e.x-ox)+abs(e.y-oy)>.015:a.manual_aim=a.octant((e.x-ox)*bounds.w,(e.y-oy)*bounds.h)
            elif e.type in (pygame.FINGERUP,pygame.MOUSEBUTTONUP):
                if a.touch_aim.pop(getattr(e,'finger_id','mouse'),None) is not None:a.manual_aim=None
                a.touches.pop(getattr(e,'finger_id','mouse'),None)
            if command == 'leave':
                lan.leave()
                return
            if command == 'confirm_leave':
                lan.request_leave(game)
                commands.clear()
                break
            if command == 'pause':
                lan.send('unpause' if state['paused'] else 'pause')
            elif command == 'auto_fire':
                a.command(command)
            elif command and not state['paused'] and not away:
                commands.append((command, key))
        keys=pygame.key.get_pressed()
        a.keys = {key for bindings in a.held_keys.values() for key in bindings if keys[key]}
        a.keys.update(key for key in KEYPAD_AIM if keys[key])
        inputs = a.room_input()
        if game.exit_prompt is not None:
            a.reset_input()
            inputs = (0, 0, 0, None)
        if state['paused'] or away:
            a.reset_input()
            self.last_input=None
        elif state['phase']=='playing' and (inputs!=self.last_input or monotonic()-self.sent>.05):
            msg = dict(type='mode_input', epoch=world['epoch'], x=inputs[0], y=inputs[1], held=inputs[2])
            if inputs[3] is not None:
                msg['aim'] = list(inputs[3])
            lan.transport.send(msg)
            self.sent=monotonic()
            self.last_input=inputs
        for command, key in commands:
            action(command, key)
        target=window.subsurface((config.VIEW_OFFSET,config.VIEW_SIZE))
        teammates = [dict(p, x=points[p['slot']][0], y=points[p['slot']][1])
                     for p in state['players'] if p['slot'] != me['slot']]
        draw_scene(a, target, teammates=teammates)
        if overlay != 'playing' and game.exit_prompt is None:
            from online.client.integrated import PAUSE_STATUS

            with menu_target(target):
                draw_overlay(game, a, overlay, online=True, status=PAUSE_STATUS.get(state['pause_reason'], ''),
                             room_code=lan.room_code)
        lan.ui_state = (True, False)
        lan.drawn_to_window=True
