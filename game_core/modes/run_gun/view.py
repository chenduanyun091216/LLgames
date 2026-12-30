"""Local controls and rendering for the authoritative platform game."""
import math
from time import monotonic
import pygame

from game_core import config
from game_core.entities import Bullet
from game_core.sounds import start_music
from .controls import KEYPAD_AIM
from .game import RunGun
from .mech import TitanMech
from .feedback import RIFLE_FIREBALL_COLOR
from .art import draw_scene
from .menu import draw_overlay, handle_pause_controls, menu_target, overlay_layout, pause_controls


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
        self._boss_music_active = False

    def _positions(self, state, reset):
        world = state['world']
        tick = world['clock']
        now = monotonic()
        end = {p['slot']: (p['x'], p['y']) for p in state['players']}
        for unit in world.get('encounter', {}).get('units', ()):
            if 'id' in unit:
                end['unit', unit['id']] = unit['x'], unit['y']
        end['camera'] = (world['camera'], 0)
        for kind, x, y, dx, dy, start in world.get('effects', ()):
            if kind in ('airstrike_plane', 'airstrike_bomb'):
                end[kind, start] = (x - world['camera'], y) if kind == 'airstrike_plane' else (x, y)
        cart_state = world.get('encounter', {}).get('rail_cart')
        if cart_state is not None:
            end['rail_cart'] = (cart_state[0], 0)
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
        air_art = dict(world.get('bullet_air_art', ()))
        missiles = {index: (child, trail) for index, child, trail in world.get('bullet_missiles', ())}
        for i, (x, y, dx, dy, weapon, _) in enumerate(world['bullets']):
            heading = math.degrees(math.atan2(dx, -dy))
            # Older rooms only sent velocity. Their shot spread is relative to the closest 45° aim.
            spread = round(heading - round(heading / 45) * 45)
            bullet = Bullet(x, y, config.WEAPON_DEFS[weapon], weapon, angle=spread)
            bullet.angle = heading
            if styles is not None and i < len(styles):
                bullet.radius, color = styles[i]
                bullet.color = tuple(color)
                bullet.rifle_explosive = weapon == 'rifle' and bullet.color == RIFLE_FIREBALL_COLOR
            if i in missiles:
                child, bullet.sniper_trail = missiles[i]
                bullet.sniper_missile = not child
                bullet.sniper_submissile = child
            if i in air_art:
                bullet.air_art = air_art[i]
            yield bullet

    def frame(self, lan, game, state, events, away, window, *, touch_active=None, resized=False):
        world=state['world']
        context=state['match_id'],world['epoch']
        changed = self.context != context
        if changed:
            previous = self.actor
            same_match = previous is not None and self.context[0] == context[0]
            auto_fire = previous.auto_fire if same_match else None
            self.actor = RunGun(world['stage'], touch=game.mobile_web, controls=game.controls, auto_fire=auto_fire,
                                web_controls=getattr(game, 'web', None))
            if (same_match and previous.move_pointer is not None and previous.stage == world['stage']
                    and world['epoch'] == self.context[1] + 1 and 'sortie' in world
                    and (previous.mission.sortie.episode is None) != (world['sortie']['scene'] is None)):
                # A finger already on the stick receives motion/up but no second down.
                self.actor.touch = previous.touch
                self.actor.move_pointer = previous.move_pointer
                self.actor.move_origin = previous.move_origin
                self.actor.thumb_axis = previous.thumb_axis
                self.actor.thumb_direction = previous.thumb_direction
            self.context=context
            self.last_input=None
        a=self.actor
        me=next((p for p in state['players'] if p['slot']==int(lan.transport.slot)), None)
        if me is None:
            return
        a.slot = me['slot']
        points = self._positions(state, changed or away or state['paused'] or state['phase'] != 'playing')
        a.x, a.y = points[me['slot']]
        prev_hp = a.hp
        a.hp = me['hp']
        if not changed and a.hp < prev_hp:
            a.last_hurt_tick = world['clock']
        a.facing,a.crouching=me['facing'],me['crouching']
        a.grounded = me.get('grounded', True)
        a.climbing = me.get('climbing', False)
        a.radiation_view = me.get('radiation', (None, None))
        a.camera,a.tick=points['camera'][0],world['clock']
        a.bullets, a.crabs = list(self.snapshot_bullets(world)), world['crabs']
        a.mission.objectives, a.mission.elapsed = world['objectives'], world['winch']
        a.mission.winch_at = world.get('winch_at')
        if 'sortie' in world:
            a.mission.sortie.load_snapshot(world['sortie'])
        a.combat_feedback.sortie_audio(a.mission.sortie.episode, not away and not state['paused'])
        if 'operations' in world:
            a.mission.operations.load_snapshot(world['operations'])
        else:
            a.mission.operations.index = len(a.mission.operations.route)
        a.mission.cargo = world.get('cargo', False)
        a.mission.crew_released = world.get('crew_released', ())
        a.mission.crew_recruits = world.get('crew_recruits', (None,) * len(a.mission.crew_released))
        a.mission.weapon_collected = world.get('weapon_collected', ())
        if 'weapon_upgrades' in me:
            a.player.weapon_upgrades = dict(me['weapon_upgrades'])
        a.support_ammo = me.get('support_ammo', 0)
        a.heavy_weapon = me.get('heavy_weapon')
        a.heavy_ammo = me.get('heavy_ammo', 0)
        a.air_buff = me.get('air_buff')
        a.air_buff_until = me.get('air_buff_until', 0)
        a.air_shield = me.get('air_shield', 0)
        a.dodge_ticks = me.get('dodge_ticks', 0)
        a.dodge_cd = me.get('dodge_cd', 0)
        a.melee_ticks = me.get('melee_ticks', 0)
        a.retries = world.get('retries', a.retries)
        a.extra_life_until = world.get('extra_life_until', 0)
        a.score, a.cargo_secured = world.get('score', 0), world.get('cargo_secured', False)
        a.total_ticks = world.get('total_ticks', state['tick'])
        a.player.character=me.get('character')
        a.player.current_weapon=me.get('weapon','pistol')
        a.player.owned_characters = world.get('owned_characters', [])
        a.player.character_upgrades = dict(world.get('character_upgrades', {}))
        a.player.owned_weapons = me.get('owned_weapons', world.get('owned_weapons', ['pistol']))
        a.player.animation_skill=me.get('skill')
        a.player.animation_skill_at=me.get('cast')
        a.player.last_shot_time=me.get('shot',-1000)
        a.player.water_boost_until = me.get('boost', 0)
        a.player.fire_shield_until, a.player.fire_shield_hits = me.get('shield', (0, 0))
        a.skill_nameplates = list(world.get('skill_nameplates', ()))
        a.radiation.active_until = me.get('laser_until', 0)
        a.radiation.charge = me.get('dart_charge', 0)
        a.safe_until = me.get('guard', 0)
        a.view_alive = me['alive']
        a.view_party = len(state['players']) > 1
        a.marker_index = me.get('marker', 0)
        a.rescue_progress = me.get('rescue', 0)
        a.vx=245 if me.get('moving') else 0
        a.cast_ready=me.get('cooldowns',{})
        a.aim=me.get('aim')
        a.effects = []
        for kind, x, y, dx, dy, start in world.get('effects', ()):
            if (kind, start) in points:
                x, y = points[kind, start]
                if kind == 'airstrike_plane':
                    x += a.camera
            a.effects.append((kind, x, y, dx, dy, start))
        if 'encounter' in world:
            encounter = world['encounter']
            for key in ('boss', 'shots', 'clock'):
                setattr(a.encounter, key, encounter[key])
            a.encounter.rays = encounter.get('rays', ())
            a.encounter.zones = list(encounter['zones'])
            a.encounter.airstrikes = encounter.get('airstrikes', ())
            for index, origin_x, origin_y in encounter.get('mortar_origins', ()):
                if 0 <= index < len(a.encounter.zones):
                    a.encounter.zones[index] = ['mortar', *encounter['zones'][index][1:], origin_x, origin_y]
            a.encounter.canisters = encounter.get('canisters', [])
            if 'destructibles_hp' in encounter:
                for crate, hp in zip(a.encounter.destructibles, encounter['destructibles_hp']):
                    crate[1] = hp
            a.encounter.pickups = encounter.get('pickups', [])
            a.encounter.sky_pods = encounter.get('sky_pods', [])
            if 'destructible_terrain' in encounter:
                a.encounter.destructible_terrain.load_snapshot(encounter['destructible_terrain'], a.encounter)
            if 'mechs' in encounter:
                existing = {m.id: m for m in a.encounter.mechs}
                synced = []
                for mech_data in encounter['mechs']:
                    mid = mech_data['id']
                    mech_obj = existing.get(mid)
                    if mech_obj is None:
                        mech_obj = TitanMech(mid, mech_data['x'], mech_data['y'])
                    mech_obj.load_snapshot(mech_data)
                    synced.append(mech_obj)
                a.encounter.mechs = synced
            a.encounter.mech_missiles = encounter.get('mech_missiles', [])
            my_mech_id = me.get('mech_id')
            a.mech = (next((m for m in a.encounter.mechs if m.id == my_mech_id), None)
                      if my_mech_id is not None else None)
            cart_state = encounter.get('rail_cart')
            if cart_state is None:
                a.encounter.rail_cart = None
            elif a.encounter.rail_cart is not None:
                a.encounter.rail_cart.x = points['rail_cart'][0]
                a.encounter.rail_cart.speed = cart_state[1]
                if len(cart_state) > 2:
                    a.encounter.rail_cart.armor = cart_state[2]
            a.encounter.units = []
            for unit in encounter['units']:
                x, y = points.get(('unit', unit.get('id')), (unit['x'], unit['y']))
                a.encounter.units.append(dict(unit, kind=unit.get('variant', unit['kind']), x=x, y=y))
            a.encounter.frozen_crabs = {x: (since, until) for x, since, until in encounter.get('frozen_crabs', ())}
            if 'mushroom_bounce_tick' in encounter:
                a.encounter.terrain_runtime.mushroom_bounce_tick = list(encounter['mushroom_bounce_tick'])
            a.sync_combat_feedback(encounter.get('feedback', ()), audible=not away and not state['paused'])
            if not away and not state['paused']:
                boss = a.encounter.boss
                if boss['hp'] > 0 and boss.get('engaged'):
                    if not self._boss_music_active:
                        self._boss_music_active = True
                        start_music(a.stage + 1, boss=True)
                elif self._boss_music_active:
                    self._boss_music_active = False
                    start_music(a.stage + 1, boss=False)
        a.state='playing'
        def action(name, key=None):
            message = dict(type='mode_action', epoch=world['epoch'], action=name)
            if key is not None:
                message['key'] = key
            lan.transport.send(message)
        overlay = state['phase']
        if overlay == 'playing':
            if world['choice']:
                overlay = 'departed'
            elif state['paused']:
                overlay = 'paused'
        if overlay != 'paused':
            a.pause_controls_open = False
        if overlay in ('paused', 'departed'):
            leave = game._choice_rects()[1] if overlay == 'paused' else overlay_layout(overlay)[1]
            if changed and game.exit_prompt is None:
                game.check_exit_hold(interrupted=True)
            if game.handle_exit_holds(events, (leave, (pygame.K_n,)), touch_active=touch_active,
                                      interrupted=away or resized) is not None:
                lan.leave()
                return
        commands = []
        for e in events:
            command = key = None
            if e.type==pygame.KEYDOWN:
                if getattr(e, 'repeat', False):
                    continue
                if e.key == pygame.K_ESCAPE:
                    command = {'playing': 'pause', 'paused': 'pause', 'won': 'leave', 'lost': 'leave'}.get(overlay)
                elif e.key == pygame.K_n and overlay in ('paused', 'departed'):
                    continue
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and overlay in ('won', 'lost'):
                    command = 'leave'
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and overlay == 'paused':
                    command = 'pause'
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and world['choice']:
                    command = 'continue_solo'
                elif (overlay == 'playing' and not away and not resized
                      and e.key == pygame.K_p and ((getattr(e, 'mod', 0) | pygame.key.get_mods()) & pygame.KMOD_SHIFT)):
                    command = 'summon_mech'
                else:
                    command, key = a.key_command(e.key)
                    if overlay == 'playing' and not away and not resized:
                        a.record_key_press(e.key)
            elif e.type in (pygame.FINGERDOWN,pygame.MOUSEBUTTONDOWN):
                if e.type==pygame.MOUSEBUTTONDOWN and (e.button != 1 or getattr(e,'touch',False)):continue
                pos=(game.mobile_controls.event_position(e) if e.type==pygame.FINGERDOWN
                     else config.window_to_game(e.pos))
                if overlay == 'paused':
                    resume, leave = game._choice_rects()
                    if resume.collidepoint(pos):
                        command = 'pause'
                    elif not leave.collidepoint(pos) and not handle_pause_controls(game, a, pos):
                        game._handle_pause_settings(pos, visual_only=True)
                elif overlay != 'playing':
                    _, _, right = overlay_layout(overlay)
                    if overlay in ('won', 'lost'):
                        if right.collidepoint(pos):
                            command = 'leave'
                    elif right.collidepoint(pos):
                        command = 'continue_solo'
                else:
                    if e.type == pygame.FINGERDOWN:
                        a.touch = True
                    if away or resized:
                        continue
                    name = a.play_pointer_down(getattr(e, 'finger_id', 'mouse'), pos)
                    if name and ':' in name:
                        command, key = name.split(':', 1)
                    elif name not in a.held_keys or name == 'jump':
                        command = name
            elif e.type == pygame.FINGERMOTION:
                if e.finger_id == a.move_pointer or e.finger_id in a.touches:
                    a.touch_motion(e.finger_id, game.mobile_controls.event_position(e))
            elif e.type == pygame.MOUSEMOTION and not getattr(e, 'touch', False):
                pos = game.cursor_pos = config.window_to_game(e.pos)
                a.mouse_motion(pos)
            elif e.type == pygame.FINGERUP:
                a.touch_up(e.finger_id)
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1 and not getattr(e, 'touch', False):
                a.mouse_up()
            elif e.type == pygame.MOUSEWHEEL and overlay == 'playing' and not away:
                command = a.wheel_command(e)
            elif e.type == pygame.WINDOWLEAVE:
                a.mouse_up()
                a.mouse_tap = None
            elif e.type == pygame.WINDOWFOCUSLOST:
                a.reset_input()
                commands.clear()
            if command == 'leave':
                lan.leave()
                return
            if overlay in ('paused', 'departed') and command in ('pause', 'continue_solo'):
                game.check_exit_hold(interrupted=True)
            if command == 'pause':
                lan.send('unpause' if state['paused'] else 'pause')
            elif command == 'auto_fire':
                a.command(command)
            elif command and not state['paused'] and not away:
                commands.append((command, key))
        if resized:
            a.reset_input()
        elif touch_active is not None:
            a.release_inactive_touches(touch_active)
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
        a.consume_presses()
        for command, key in commands:
            action(command, key)
        if overlay == 'playing' and not away and not resized:
            if a.web_controls:
                a.displayed_fps = getattr(lan, 'displayed_fps', 0) or None
            else:
                clock = getattr(game, 'clock', None)
                fps = round(clock.get_fps()) if clock is not None else 0
                a.displayed_fps = fps if fps > 0 else None
        elif overlay == 'playing':
            a.displayed_fps = None
        target=window.subsurface((config.VIEW_OFFSET,config.VIEW_SIZE))
        teammates = [dict(p, x=points[p['slot']][0], y=points[p['slot']][1])
                     for p in state['players'] if p['slot'] != me['slot']]
        if overlay != 'playing':
            from game_core.asset_loader import image_variant
            key = (target.get_size(), a.stage, a.tick, round(a.camera, 2),
                   game.actor_scale_percent, overlay, image_variant(), a.touch)
            cached = getattr(self, '_frozen_scene', None)
            if cached is None or cached[0] != key:
                snap = pygame.Surface(target.get_size())
                if pygame.display.get_surface() is not None:
                    try:
                        snap = snap.convert(target)
                    except pygame.error:
                        pass
                draw_scene(a, snap, teammates=teammates, actor_scale=game.actor_scale_percent / 100)
                self._frozen_scene = (key, snap)
            target.blit(self._frozen_scene[1], (0, 0))
        else:
            self._frozen_scene = None
            draw_scene(a, target, teammates=teammates, actor_scale=game.actor_scale_percent / 100)
        if overlay != 'playing' and game.exit_prompt is None:
            with menu_target(target):
                if overlay == 'paused':
                    from online.client.integrated import PAUSE_STATUS

                    game._draw_pause_overlay(shade=82, status=PAUSE_STATUS.get(state['pause_reason'], ''),
                                             room_code=lan.room_code, stats=state.get('combat_stats'),
                                             stage_label=f'第 {a.stage + 1} 幕', multiplayer=True, local_slot=me['slot'])
                    pause_controls(game, a)
                else:
                    draw_overlay(game, a, overlay, online=True, stats=state.get('combat_stats'))
        lan.ui_state = (overlay == 'playing', overlay == 'paused' and game.exit_prompt is None)
        lan.drawn_to_window=True
