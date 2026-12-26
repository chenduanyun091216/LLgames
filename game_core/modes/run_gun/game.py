"""Side-view harbor evacuation. Positions use feet-center world coordinates."""
import math
import random
import sys

import pygame

from ... import config
from ...combat_stats import CombatStats, attack_credit
from ...entities import Bullet, Player
from ...mobile_controls import touch_position
from .art import draw_scene
from .controls import (AIM_LOCK, INTERACT, JUMP, KEYPAD_AIM, LOCK, SHOOT, SKILLS, USE,
                       bindings_for, command_for, scene_projection, sortie_actions, touch_layout, web_stick_area)
from .encounter import Encounter
from .feedback import CombatFeedback, RIFLE_FIREBALL_COLOR
from .menu import handle_pause_controls, overlay_layout, picker_layout
from .mission import CORE_DAMAGE, CORE_STAGES, Evacuation
from .pose import GUN_ART, aim_at_point, aim_facing, aim_vector, armed_pose, hand_position, muzzle_position
from .radiation import RadiationSkills
from .skills import (CAST_POSE_MS, WATER_JUMP_MULTIPLIER, WATER_MOVE_MULTIPLIER, advance_effects,
                     cast_skill, damage_area, near_point, shatter_ice, skills_for)
from .stage import CRABS, STAGES as STAGE_SPECS
from .terrain import build_terrain, moving_decks
from .supplies import fire_support
from . import tactical


class RunGun:
    WIDTH, HEIGHT = 960, 540
    SHOT_RANGE = {'pistol': WIDTH * 2, 'rifle': 1620, 'shotgun': 610, 'sniper': 2400}
    SHOT_SPEED_SCALE = 0.8
    FIRE_RATE_SCALE = 0.7
    SHOT_BUFFER_TICKS = 5
    SHOTGUN_SPREAD = (-18, -9, 0, 9, 18)
    RIFLE_FIREBALL_CHANCE = .20
    MISSILE_COLOR = (113, 197, 255)
    MISSILE_SPEED = 8.0
    STAGES = STAGE_SPECS

    def __init__(self, stage=0, *, practice=False, player=None, touch=False, controls=None, auto_fire=None,
                 web_controls=None, slot=1, combat_stats=None, combat_id=None):
        # The side-view painter owns the player's pose and weapon sprites.
        self.player = Player(load_sprite=False)
        self.slot = slot
        self.combat_stats = CombatStats() if combat_stats is None else combat_stats
        if combat_id is None:
            self.combat_stats.join(self.player, slot)
        else:
            self.player.combat_id = combat_id
        if player is not None:
            self.player.current_weapon = player.current_weapon
            self.player.character = player.character
            self.player.owned_weapons = player.owned_weapons.copy()
            self.player.owned_characters = player.owned_characters.copy()
            self.player.weapon_upgrades = player.weapon_upgrades.copy()
        self.player.last_shot_time = -2000
        self.cast_ready = {}
        self.effects = []
        self.tactical_rounds = []
        self.party=(self,)
        self.stage = stage
        self.practice = practice
        self.sortie_practice = False
        self.title, self.length, self.markers = self.STAGES[stage]
        self.EXIT = self.length - 110
        self.terrain = build_terrain(stage)
        self.platforms, self.props = self.terrain.decks, self.terrain.props
        self.ramps = self.terrain.ramps
        self.on_ramp=False
        self.climbing = False
        self.encounter=Encounter(self)
        self.mission = Evacuation(stage, self.EXIT, self.terrain, self.player.owned_characters)
        self.combat_feedback = CombatFeedback()
        self.radiation = RadiationSkills(self)
        self.manual_aim=None
        self.aim_pitch = None
        self.touch_aim={}
        self.web_controls = sys.platform == 'emscripten' if web_controls is None else web_controls
        self.mouse_target = self.mouse_tap = None
        self.x, self.y = 85., 400.
        self.vx = self.vy = self.camera = self.accumulator = 0.
        self.tick = self.safe_until = 0
        self.hp, self.facing = 3, 1
        self.grounded = True
        self.support = 0
        self.coyote = self.jump_buffer = 0
        self.floor_at = {}
        self.keys = set()
        self.horizontal_key_order = {}
        self.touches = {}
        self.pending_presses = {}
        self.pending_shot_aim = None
        self.buffered_shot = None
        self.move_pointer = None
        self.move_origin = None
        self.thumb_axis = (0., 0.)
        self.thumb_direction = (0, 0)
        self.room_stride = 1.
        self.controls = controls if controls is not None else {}
        self.bindings = bindings_for(self.controls)
        self.web_shortcuts = {action: key for action, key in (
            ('jump', pygame.K_SPACE), ('skill1', pygame.K_r), ('skill2', pygame.K_v)
        ) if (self.web_controls or action == 'jump') and key not in self.bindings.values()}
        self.held_keys = {
            'left': (self.bindings['left'], pygame.K_LEFT), 'right': (self.bindings['right'], pygame.K_RIGHT),
            'up': (self.bindings['up'], pygame.K_UP), 'down': (self.bindings['down'], pygame.K_DOWN),
            'shoot': (self.bindings['shoot'],), 'jump': (self.bindings['jump'],),
            'use': (INTERACT,), 'lock': AIM_LOCK,
        }
        if 'jump' in self.web_shortcuts:
            self.held_keys['jump'] += (self.web_shortcuts['jump'],)
        self.bullets = []
        self.support_ammo = 0
        self.crabs = [[x, 2] for x in CRABS[stage]]
        self.state = 'playing'
        self.pause_controls_open = False
        self.checkpoint = (85., 400.)
        self.touch = touch
        self.auto_fire = True if auto_fire is None else auto_fire
        self.ignore_platform = None
        self.retries = 2
        self.marker_index = 0
        self.total_ticks = 0
        self.score = 0
        self.cargo_secured = False

    @property
    def objectives(self):
        return self.mission.objectives

    def cargo(self):
        return self.moving_decks(self.tick)[0]

    def moving_decks(self, tick):
        return moving_decks(self.stage, tick)

    def reset_input(self):
        self.keys.clear()
        self.horizontal_key_order.clear()
        self.touches.clear()
        self.consume_presses()
        self.buffered_shot = None
        self.move_pointer = None
        self.move_origin = None
        self.thumb_axis = (0., 0.)
        self.thumb_direction = (0, 0)
        self.room_stride = 1.
        self.jump_buffer = 0
        self.manual_aim=None
        self.aim_pitch = None
        self.touch_aim.clear()
        self.mouse_target = None

    def consume_presses(self):
        self.pending_presses.clear()
        self.pending_shot_aim = self.mouse_tap = None

    def web_shortcut(self, action):
        return self.web_shortcuts.get(action)

    def key_command(self, key):
        for action, shortcut in self.web_shortcuts.items():
            if key == shortcut:
                return action, None
        return command_for(self.bindings, key)

    def record_key_press(self, key):
        direction = int(key in self.held_keys['right']) - int(key in self.held_keys['left'])
        if direction:
            self.horizontal_key_order.pop(key, None)
            self.horizontal_key_order[key] = direction
        for action in ('shoot', 'use'):
            if key in self.held_keys[action]:
                self.pending_presses['key', action] = action

    def play_pointer_down(self, pointer, pos):
        if self.touch:
            action = self.touch_down(pointer, pos)
            if action is not None or self.move_pointer == pointer:
                return action
        if pointer == 'mouse' and config.SCR.get_rect().collidepoint(pos):
            # Keep a quick down/up until the next simulation step or outgoing room input.
            self.mouse_target = self.mouse_tap = pos
        return None

    def mouse_motion(self, pos):
        if self.move_pointer == 'mouse':
            self.touch_motion('mouse', pos)
        elif self.mouse_target is not None:
            self.mouse_target = pos
            if self.mouse_tap is not None:
                self.mouse_tap = pos

    def mouse_up(self):
        self.mouse_target = None
        self.touch_up('mouse')

    def wheel_command(self, event):
        if event.y and len(self.player.owned_weapons) > 1 and self.mission.sortie.episode is None:
            return 'weapon_prev' if event.y > 0 else 'weapon_next'
        return None

    def buttons(self):
        buttons = touch_layout(config.SCR, web=self.web_controls)
        if self.mission.sortie.episode is not None:
            actions = sortie_actions(self.mission.sortie.episode)
            return {key: rect for key, rect in buttons.items()
                    if key in ('move', 'pause') or key in actions}
        for action in SKILLS[len(skills_for(self.player.character)):]:
            del buttons[action]
        if not self.player.owned_characters:
            del buttons['hero']
        if len(self.player.owned_weapons) == 1:
            del buttons['weapon']
        return buttons

    def touch_down(self, pointer, pos):
        buttons = self.buttons()
        for name, rect in buttons.items():
            if name != 'move' and rect.collidepoint(pos):
                if name == 'shoot' and self.touch_aim:
                    return None
                self.touches[pointer] = name
                if pointer != 'mouse' and name in ('shoot', 'use'):
                    self.pending_presses[pointer] = name
                if name == 'shoot' and pointer != 'mouse':
                    self.touch_aim[pointer] = pos
                return name
        move = buttons['move']
        if self.web_controls:
            area = web_stick_area(config.SCR, move)
            if self.move_pointer is None and area.collidepoint(pos):
                self.move_pointer, self.move_origin = pointer, pos
        elif self.move_pointer is None and move.inflate(move.w // 2, move.h // 2).collidepoint(pos):
            self.move_pointer, self.move_origin = pointer, pos
        return None

    def touch_motion(self, pointer, pos):
        if self.move_pointer == pointer:
            x, y = self.move_origin
            dx, dy = pos[0] - x, pos[1] - y
            distance = math.hypot(dx, dy)
            self.thumb_direction = self.octant(dx, dy) if distance > 6 else (0, 0)
            travel = max(34, distance)
            self.thumb_axis = (dx / travel, dy / travel) if distance > 6 else (0., 0.)
        elif pointer in self.touch_aim:
            x, y = self.touch_aim[pointer]
            dx, dy = pos[0] - x, pos[1] - y
            self.manual_aim = aim_vector(dx, dy) if math.hypot(dx, dy) > 8 else None
        elif (self.mission.sortie.episode is None and not self.touch_aim
              and self.touches.get(pointer) in ('jump', *SKILLS)
              and self.buttons()['shoot'].collidepoint(pos)):
            self.touches[pointer] = 'shoot'
            self.touch_aim[pointer] = pos
            self.pending_presses[pointer] = 'shoot'

    def touch_up(self, pointer):
        if self.move_pointer == pointer:
            self.move_pointer = None
            self.move_origin = None
            self.thumb_axis = (0., 0.)
            self.thumb_direction = (0, 0)
        if self.touch_aim.pop(pointer, None) is not None:
            if pointer in self.pending_presses:
                self.pending_shot_aim = self.manual_aim
            self.manual_aim = None
        self.touches.pop(pointer, None)

    def release_inactive_touches(self, touch_active):
        for pointer in (*self.touches, self.move_pointer):
            if pointer not in (None, 'mouse') and not touch_active(pointer):
                self.pending_presses.pop(pointer, None)
                self.touch_up(pointer)

    def start_stage(self, stage, *, practice=False, carry_loadout=False):
        self.__init__(stage, practice=practice, player=self.player if carry_loadout else None, touch=self.touch,
                      controls=self.controls, auto_fire=self.auto_fire, web_controls=self.web_controls,
                      slot=self.slot, combat_stats=self.combat_stats if carry_loadout else None,
                      combat_id=self.player.combat_id if carry_loadout else None)

    def practice_midsection(self):
        self.start_stage(self.selection, practice=True)
        self.sortie_practice = True
        self.x = self.mission.sortie.station.x
        self.y = self.terrain.floor_y(self.x)
        self.camera = self.x - 345
        self.mission.sortie.board((self,), self)

    def sync_combat_feedback(self, events, *, audible):
        camera, width = self.camera, self.WIDTH
        if self.web_controls:
            projection = scene_projection(config.SCR, self)
            camera, width = projection.camera, projection.width
        self.combat_feedback.sync(events, self.encounter.clock, camera, width, audible=audible, touch=self.touch)

    def frame(self, events, elapsed, suspended, font, target=None, *, menu_game=None, touch_active=None):
        canvas = config.SCR
        paused = self.state == 'paused'
        if not paused:
            self.pause_controls_open = False
        if paused and menu_game is not None:
            leave = menu_game._choice_rects()[1]
            if menu_game.handle_exit_holds(events, (leave, (pygame.K_n,)), touch_active=touch_active,
                                           interrupted=suspended) is not None:
                return False
        for event in events:
            if event.type == pygame.WINDOWFOCUSLOST:
                self.reset_input()
                if self.state == 'playing':
                    self.state = 'paused'
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if getattr(event, 'repeat', False):
                        continue
                    if self.state == 'select':
                        return False
                    if self.state in ('lost', 'won'):
                        self.choose_stage()
                    else:
                        self.state = 'playing' if self.state == 'paused' else 'paused'
                        self.reset_input()
                    continue
                action, key = self.key_command(event.key)
                fresh = not getattr(event, 'repeat', False) and event.key not in self.keys
                if self.state == 'select':
                    if event.key == pygame.K_p and fresh:
                        self.practice = not self.practice
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE) and fresh:
                        self.start_stage(self.selection, practice=self.practice)
                    elif event.key == pygame.K_m and fresh:
                        self.practice_midsection()
                    else:
                        directions = {
                            self.bindings['left']: (0, -1), self.bindings['right']: (0, 1),
                            self.bindings['up']: (-1, 0), self.bindings['down']: (1, 0),
                            pygame.K_LEFT: (0, -1), pygame.K_a: (0, -1),
                            pygame.K_RIGHT: (0, 1), pygame.K_d: (0, 1),
                            pygame.K_UP: (-1, 0), pygame.K_w: (-1, 0),
                            pygame.K_DOWN: (1, 0), pygame.K_s: (1, 0),
                        }
                        if event.key in directions:
                            columns = picker_layout().columns
                            row, column = divmod(self.selection, columns)
                            dy, dx = directions[event.key]
                            selection = (row + dy) * columns + column + dx
                            if 0 <= column + dx < columns and 0 <= selection < len(self.STAGES):
                                self.selection = selection
                    continue
                if fresh and (action == 'pause' or event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)):
                    if self.state in ('lost', 'won'):
                        self.choose_stage()
                        continue
                    self.state = 'playing' if self.state == 'paused' else 'paused'
                    self.reset_input()
                elif self.state == 'playing' and fresh and not suspended:
                    self.record_key_press(event.key)
                    self.command(action, key)
                self.keys.add(event.key)
            elif event.type == pygame.KEYUP:
                self.keys.discard(event.key)
            elif event.type in (pygame.FINGERDOWN, pygame.MOUSEBUTTONDOWN):
                if event.type == pygame.MOUSEBUTTONDOWN and (event.button != 1 or getattr(event, 'touch', False)):
                    continue
                if event.type == pygame.FINGERDOWN:
                    pos = touch_position(event)
                    pointer = event.finger_id
                    self.touch = True
                else:
                    pos = config.window_to_game(event.pos)
                    pointer = 'mouse'
                if self.state == 'select':
                    layout = picker_layout()
                    campaign, practice, drill, start = layout.actions
                    if layout.back.collidepoint(pos):
                        return False
                    if campaign.collidepoint(pos):
                        self.practice = False
                    elif practice.collidepoint(pos):
                        self.practice = True
                    elif drill.collidepoint(pos):
                        self.practice_midsection()
                    elif start.collidepoint(pos):
                        self.start_stage(self.selection, practice=self.practice)
                    else:
                        for i, stage in enumerate(layout.cards):
                            if stage.collidepoint(pos):
                                self.selection = i
                                break
                    continue
                if self.state in ('lost', 'won'):
                    _, _, action = overlay_layout(self.state)
                    if action.collidepoint(pos):
                        self.choose_stage()
                    continue
                if self.state == 'paused':
                    if menu_game is None:
                        continue
                    resume, leave = menu_game._choice_rects()
                    if resume.collidepoint(pos):
                        self.state = 'playing'
                    elif not leave.collidepoint(pos) and not handle_pause_controls(menu_game, self, pos):
                        menu_game._handle_pause_settings(pos, visual_only=True)
                    continue
                if suspended:
                    continue
                action = self.play_pointer_down(pointer, pos)
                if action:
                    self.command(action)
                    if action == 'pause':
                        self.state = 'paused'
                        self.reset_input()
            elif event.type == pygame.FINGERMOTION:
                if event.finger_id == self.move_pointer or event.finger_id in self.touches:
                    self.touch_motion(event.finger_id, touch_position(event))
            elif event.type == pygame.MOUSEMOTION and not getattr(event, 'touch', False):
                self.mouse_motion(config.window_to_game(event.pos))
            elif event.type == pygame.FINGERUP:
                self.touch_up(event.finger_id)
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and not getattr(event, 'touch', False):
                self.mouse_up()
            elif event.type == pygame.MOUSEWHEEL and self.state == 'playing' and not suspended:
                self.command(self.wheel_command(event))
            elif event.type == pygame.WINDOWLEAVE:
                self.mouse_up()
                self.mouse_tap = None
        if paused and self.state != 'paused' and menu_game is not None:
            menu_game.check_exit_hold(interrupted=True)
        if suspended:
            self.reset_input()
        elif touch_active is not None:
            self.release_inactive_touches(touch_active)
        if self.state == 'playing' and not suspended:
            self.accumulator += min(elapsed, 4/60)
            while self.accumulator + 1e-10 >= 1/60 and self.state == 'playing':
                self.accumulator -= 1/60
                self.step()
                self.consume_presses()
        else:
            self.accumulator = 0
        self.sync_combat_feedback(self.encounter.events, audible=not suspended and self.state != 'paused')
        self.combat_feedback.sortie_audio(self.mission.sortie.episode, not suspended and self.state == 'playing')
        if self.state != 'select':
            actor_scale = 1 if menu_game is None else menu_game.actor_scale_percent / 100
            draw_scene(self, canvas if target is None else target, actor_scale=actor_scale)
        return True

    def choose_stage(self):
        self.selection = self.stage
        self.state = 'select'
        self.reset_input()

    def pressed(self, action):
        if action == 'shoot' and (self.mouse_target is not None or self.mouse_tap is not None):
            return True
        if self.move_pointer is not None:
            dx, dy = self.thumb_direction
            if ((action == 'left' and dx < 0) or (action == 'right' and dx > 0) or
                    (action == 'up' and dy < 0) or (action == 'down' and dy > 0)):
                return True
        return (action in self.touches.values() or action in self.pending_presses.values()
                or not self.keys.isdisjoint(self.held_keys[action]))

    def movement(self):
        left, right = self.pressed('left'), self.pressed('right')
        dx = int(right) - int(left)
        if left and right:
            # A new direction takes over even if the other key is still coming up.
            dx = next((direction for key, direction in reversed(self.horizontal_key_order.items())
                       if key in self.keys), 0)
        return dx, int(self.pressed('down')) - int(self.pressed('up'))

    def walking_axis(self, dx):
        if not dx:
            return 0
        if (self.move_pointer is not None and self.keys.isdisjoint(self.held_keys['left'])
                and self.keys.isdisjoint(self.held_keys['right'])):
            # A small nudge walks up to a ledge. A deliberate drag reaches a full run.
            return dx * min(1, max(.26, round(abs(self.thumb_axis[0]) * 1.5, 3)))
        return dx * self.room_stride

    def shooting(self):
        return self.auto_fire or self.pressed('shoot')

    def room_input(self):
        dx, dy = self.movement()
        if self.mission.sortie.episode is None:
            dx = self.walking_axis(dx)
            shoot = self.shooting()
        else:
            shoot = self.pressed('shoot')
        held = (SHOOT * shoot + LOCK * self.pressed('lock') + USE * self.pressed('use') +
                JUMP * self.pressed('jump'))
        return dx, dy, held, self.aim_override()

    def crab_rect(self, origin):
        if origin not in self.floor_at:
            self.floor_at[origin] = self.encounter.floor(origin).top
        ground = self.floor_at[origin]
        tick = self.encounter.frozen_crabs.get(origin, (self.tick, 0))[0]
        return pygame.Rect(origin + round(44 * math.sin(tick / 42 + origin)) - 19, ground - 25, 38, 25)

    @staticmethod
    def octant(x,y):
        a=round(math.atan2(y,x)/(math.pi/4))*(math.pi/4)
        return (round(math.cos(a)),round(math.sin(a)))

    def aim_override(self):
        if self.pending_shot_aim is not None and self.bindings['shoot'] not in self.keys:
            return self.pending_shot_aim
        if self.manual_aim:
            return self.manual_aim
        target = self.mouse_target or self.mouse_tap
        if target is not None:
            projection = scene_projection(config.SCR, self)
            tx, ty = projection.scene_point(target)
            episode = self.mission.sortie.episode
            if episode is None:
                tx += projection.camera
                gun = GUN_ART[self.player.current_weapon]
                for facing in (self.facing, -self.facing):
                    aim = aim_at_point(self.gun_hand(facing), gun, facing, (tx, ty))
                    if aim and aim_facing(aim, self.facing) == facing:
                        return aim
                # Within the character's silhouette neither shoulder has a clear line.
                return (0, -1 if ty < self.gun_hand(self.facing)[1] else 1)
            origin = getattr(episode, 'gun_origin', None)
            if origin and math.dist(origin, (tx, ty)) > 6:
                return aim_vector(tx - origin[0], ty - origin[1])
        left, right, up, down = KEYPAD_AIM
        pad = (int(right in self.keys) - int(left in self.keys), int(down in self.keys) - int(up in self.keys))
        return pad if any(pad) else None

    def aim_direction(self):
        override = self.aim_override()
        if override is not None:
            return override
        if self.aim_pitch is not None and self.pressed('lock'):
            return aim_vector(self.facing * math.cos(self.aim_pitch), math.sin(self.aim_pitch))
        x, y = self.movement()
        if y > 0 and not x and self.grounded:
            return self.facing, 0
        return x or (0 if y else self.facing), y

    def gun_hand(self, facing):
        pose = armed_pose(self.tick, getattr(self, 'crouching', False), abs(self.vx) > 5, self.grounded,
                          climb_y=self.y if self.climbing else None)
        return hand_position(self.x, self.y - (pose == 'run'), self.player.character, pose, facing)

    def _shot_aim(self, aim, now, *, casting, laser_mode):
        if casting or laser_mode or (self.buffered_shot is not None and self.tick > self.buffered_shot[0]):
            self.buffered_shot = None
        manual = self.pressed('shoot')
        if casting or not (manual or self.auto_fire or self.buffered_shot is not None):
            return None
        if laser_mode or self.player.can_shoot(now, interval_multiplier=1 / self.FIRE_RATE_SCALE):
            # A held trigger tracks live aim. A released tap keeps its original aim.
            if self.buffered_shot is not None and not manual:
                aim = self.buffered_shot[1]
            self.buffered_shot = None
            return aim
        if self.mouse_tap is not None or 'shoot' in self.pending_presses.values():
            self.buffered_shot = (self.tick + self.SHOT_BUFFER_TICKS, aim)
        return None

    def step(self, *, cooperative=False):
        self.total_ticks += 1
        sortie = self.mission.sortie
        if not cooperative and sortie.tick((self,)):
            if self.sortie_practice and sortie.finished_at is not None:
                self.state = 'won'
            return
        previous_movers = self.moving_decks(self.tick)
        if not cooperative:
            self.encounter.advance((self,))
        self.tick = self.encounter.clock
        now = self.tick * 1000 // 60
        boosted = now < self.player.water_boost_until
        jump_multiplier = WATER_JUMP_MULTIPLIER if boosted else 1.
        movers = self.moving_decks(self.tick)
        cargo = movers[0]
        if self.support == len(self.platforms):
            self.x += cargo.x - previous_movers[0].x
            self.y += cargo.y - previous_movers[0].y
        cart = self.encounter.rail_cart
        if cart and self.support == len(self.platforms) + 1:
            self.x += cart.travel
        extra_start = len(self.platforms) + 1 + int(cart is not None)
        if self.support is not None and self.support >= extra_start:
            i = 1 + self.support - extra_start
            self.x += movers[i].x - previous_movers[i].x
            self.y += movers[i].y - previous_movers[i].y
        dx, dy = self.movement()
        locked = self.pressed('lock')
        down, up = dy > 0 and not locked, dy < 0 and not locked
        duck = down and not dx
        if dx:
            self.facing = dx
        speed = 245 * WATER_MOVE_MULTIPLIER if boosted else 245
        target = self.walking_axis(dx) * (0 if locked else speed)
        # Brake and reverse more firmly than starting, with less grip in the air.
        acceleration, braking = (64, 96) if self.grounded else (52, 68)
        change = braking if self.vx and target * self.vx <= 0 else acceleration
        self.vx += max(-change, min(change, target - self.vx))
        old_x=self.x
        self.x = max(14, min(self.length-14, self.x+self.vx/60))
        height = 26 if duck and self.grounded else 54
        for wall in self.encounter.cover:
            if self.y<=wall.top or self.y-height>=wall.bottom:continue
            if old_x+14<=wall.left<self.x+14:self.x,self.vx=wall.left-14,0
            elif old_x-14>=wall.right>self.x-14:self.x,self.vx=wall.right+14,0
        if self.encounter.boss['hp']>0:
            self.x=min(self.x,self.EXIT-135)
        operation = self.mission.operations.current
        if operation and self.x > operation.gate - 18:
            self.x, self.vx = operation.gate - 18, min(0., self.vx)
        if sortie.finished_at is None and self.x > sortie.station.x + 36:
            self.x, self.vx = sortie.station.x + 36, min(0., self.vx)
        if self.grounded:
            self.coyote = 8
        started_jump = self.jump_buffer and (self.grounded or self.coyote or self.climbing)
        if started_jump:
            if down and self.support is not None and self.terrain.floor_y(self.x) > self.y + 12 and not any(
                    wall.top == self.y and wall.left - 14 < self.x < wall.right + 14
                    for wall in self.encounter.cover):
                self.ignore_platform = self.support
            else:
                self.vy = -590 * jump_multiplier
                self.ignore_platform = None
            self.jump_buffer = self.coyote = 0
            self.grounded = False
        old_y = self.y
        if not self.pressed('jump'):
            self.vy = max(-375 * jump_multiplier, self.vy)
        self.vy += 1550/60
        self.y += self.vy/60
        stay_on_ladder = self.climbing and (not dx or self.pressed('lock'))
        self.climbing = False
        if not started_jump and self.vy >= 0 and ((dy and not locked) or stay_on_ladder):
            ladders = [(y - h, y) for kind, x, y, w, h in self.props if kind == 'ladder'
                       and x - 12 <= self.x <= x + w + 12 and y - h - 4 <= old_y <= y + 7]
            if ladders:
                top, bottom = min(ladders) if up else max(ladders, key=lambda span: span[1])
                climb = 0 if self.pressed('lock') else dy
                if climb or stay_on_ladder:
                    self.vy = 0
                    self.y = max(top, min(bottom, old_y + climb * 2.8))
                    self.climbing = top < self.y < bottom
                    if climb > 0 and self.support is not None and old_y < bottom - 3:
                        self.ignore_platform = self.support
        self.support = None
        self.grounded = False
        decks = [*self.platforms, cargo]
        if cart:
            decks.append(cart.deck)
        decks.extend(movers[1:])
        for i, rect in enumerate(decks):
            if i != self.ignore_platform and old_y <= rect.top <= self.y and self.x+14 > rect.left and self.x-14 < rect.right:
                self.y, self.vy = float(rect.top), 0.
                self.grounded, self.support = True, i
                self.ignore_platform = None
        ground = self.terrain.floor_y(self.x)
        previous_ground = self.terrain.floor_y(old_x)
        if self.vy >= 0 and self.y >= old_y and old_y <= previous_ground + 2 and (
                self.y >= ground or abs(old_y - previous_ground) <= 2 and not self.grounded):
            self.y, self.vy, self.grounded = ground, 0., True
        was_on_ramp=self.on_ramp
        self.on_ramp=False
        for left,low,right,high in self.ramps:
            if self.vy < 0:
                continue
            if was_on_ramp and old_x <= right < self.x and right - old_x < 6:
                landing = next((i for i, deck in enumerate(self.platforms)
                                if deck.top == high and deck.left <= self.x < deck.right), None)
                if landing is not None:
                    self.y, self.vy = float(high), 0.
                    self.grounded, self.support = True, landing
                    break
            if not left <= self.x <= right:
                continue
            height=low+(self.x-left)*(high-low)/(right-left)
            previous_height=low+(old_x-left)*(high-low)/(right-left)
            if (old_y<=previous_height+2 and self.y>=height) or (was_on_ramp and abs(self.y-height)<6):
                self.y,self.vy=height,0
                self.grounded=self.on_ramp=True
                break
        # A landing on the final buffered tick still makes the jump available next tick.
        if not (self.grounded or self.climbing):
            self.jump_buffer = max(0, self.jump_buffer - 1)
        self.coyote = max(0, self.coyote-1)
        self.crouching = duck and self.grounded
        if locked:
            if self.aim_pitch is None:
                ax, ay = getattr(self, 'aim', (self.facing, 0))
                self.aim_pitch = math.atan2(ay, abs(ax))
            self.aim_pitch = max(-math.pi / 2, min(math.pi / 2, self.aim_pitch + dy * math.radians(2)))
        else:
            self.aim_pitch = None
        aim = self.aim_direction()
        cast = self.player.animation_skill_at
        casting = cast is not None and now - cast < CAST_POSE_MS
        laser_mode = now < self.radiation.laser_until
        if self.climbing:
            self.buffered_shot = None
            shot_aim = None
        else:
            shot_aim = self._shot_aim(aim, now, casting=casting, laser_mode=laser_mode)
        self.aim = aim_x, aim_y = shot_aim or aim
        self.facing = aim_facing(self.aim, self.facing)
        laser_muzzle = None
        if shot_aim is not None:
            gun = GUN_ART[self.player.current_weapon]
            muzzle = muzzle_position(self.gun_hand(self.facing), gun, self.aim, self.facing)
            if laser_mode:
                laser_muzzle = muzzle
            else:
                bearing = math.degrees(math.atan2(aim_x, -aim_y))
                self.encounter.effect(f'shoot_{self.player.current_weapon}', muzzle)
                if self.player.current_weapon == 'shotgun':
                    tactical.clear_scatter_cone(self, muzzle, bearing)
                    self.player.last_shot_time = now
                    shots = [Bullet(*muzzle, config.WEAPON_DEFS['shotgun'], 'shotgun',
                                    self.player.character, angle=offset) for offset in self.SHOTGUN_SPREAD]
                else:
                    shots = self.player.shoot(now)
                for shot in shots:
                    shot.angle += bearing
                    shot.x, shot.y = muzzle
                    shot.speed *= self.SHOT_SPEED_SCALE
                    shot.damage = config.CAMPAIGN_BULLET_DAMAGE[shot.weapon_name]
                    shot.shatters_ice = shot.weapon_name in ('shotgun', 'sniper')
                    if shot.weapon_name == 'sniper':
                        self.player.sniper_shots = (self.player.sniper_shots + 1) % config.SNIPER_MISSILE_INTERVAL
                        if self.player.sniper_shots == 0:
                            shot.sniper_missile = True
                            shot.speed, shot.radius, shot.color = self.MISSILE_SPEED, 12, self.MISSILE_COLOR
                            shot.damage = config.SNIPER_MISSILE_DAMAGE[0]
                    elif shot.weapon_name == 'rifle' and random.random() < self.RIFLE_FIREBALL_CHANCE:
                        shot.rifle_explosive = True
                        shot.radius, shot.color = 16, RIFLE_FIREBALL_COLOR
                    shot.spawn_time = now
                    shot.max_lifetime = math.ceil(self.SHOT_RANGE[shot.weapon_name] * 1000 / (60 * shot.speed))
                    self.bullets.append(shot)
                fire_support(self, muzzle, bearing, now)
        advance_effects(self)
        for shot in self.tactical_rounds[:]:
            if shot.spent or tactical.advance(self, shot):
                self.tactical_rounds.remove(shot)
        self.advance_bullets(now)
        self.radiation.step(now, laser_muzzle)
        height = 26 if self.crouching else 54
        body = pygame.Rect(self.x - 14, self.y - height, 28, height)
        fallen = self.y > 590
        if fallen or (self.tick >= self.safe_until and (self.encounter.strikes(body) or any(
                hp and origin not in self.encounter.frozen_crabs and abs(origin - self.x) < 80 and
                self.crab_rect(origin).colliderect(body) for origin, hp in self.crabs))):
            self.take_hit(body.center, now, fallen=fallen, cooperative=cooperative)
        if self.grounded and self.marker_index<len(self.markers) and self.x>=self.markers[self.marker_index]:
            self.checkpoint = (self.x,self.y)
            self.marker_index += 1
            self.hp=min(3,self.hp+1)
        self.camera = max(0, min(self.length - self.WIDTH, self.x - 345))
        if not cooperative and self.state == 'playing':
            self.mission.advance(self.encounter, (self,))
            if self.mission.ready(self.encounter) and self.in_evacuation_zone():
                self.stage_cleared()

    def take_hit(self, point, now, *, fallen, cooperative):
        if not fallen and self.player.block_with_fire_shield(1, now):
            self.safe_until = self.tick + 24
            damage_area(self, 'fire_rocket', point, 72)
            self.encounter.effect('evac_fire_block', point, (255, 167, 73), element='fire')
            return
        self.hp -= 1
        self.encounter.effect('player_hit', point, (255, 100, 55))
        self.safe_until = self.tick + 72
        if fallen:
            self._return_to_checkpoint()
        if self.hp <= 0:
            self.combat_stats.record_death(self.player)
            if cooperative:
                self.state = 'down'
                self.clear_attacks()
            elif self.retries:
                self.retries -= 1
                self.restore_checkpoint()
                self.mission.reset_defense(self.encounter)
            else:
                self.state = 'lost'

    def in_evacuation_zone(self):
        return self.x >= self.EXIT and self.grounded and abs(self.y - 400) <= 20

    def stage_cleared(self):
        self.cargo_secured = self.cargo_secured or self.mission.cargo
        self.score += 1000 + 500 * self.mission.cargo
        if self.practice or self.stage == len(self.STAGES) - 1:
            self.state = 'won'
            return
        total, score, secured = self.total_ticks, self.score, self.cargo_secured
        self.start_stage(self.stage + 1, carry_loadout=True)
        self.total_ticks, self.score, self.cargo_secured = total, score, secured

    def clear_attacks(self):
        self.buffered_shot = None
        self.bullets.clear()
        self.effects.clear()
        self.tactical_rounds.clear()
        self.player.fire_shield_until = self.player.fire_shield_hits = 0
        self.radiation.clear()

    def _return_to_checkpoint(self):
        self.x, self.y = self.checkpoint
        self.vx = self.vy = 0.
        self.coyote = self.jump_buffer = 0
        self.buffered_shot = None
        self.support = self.ignore_platform = None
        self.grounded = self.on_ramp = self.climbing = False

    def restore_checkpoint(self):
        self._return_to_checkpoint()
        self.hp, self.state = 3, 'playing'
        self.safe_until = self.tick + 72
        self.clear_attacks()

    def advance_bullets(self, now):
        for bullet in self.bullets[:]:
            missile = getattr(bullet, 'sniper_missile', False)
            if missile:
                self.guide_missile(bullet)
            start = bullet.x, bullet.y
            bullet.update()
            end = bullet.x, bullet.y
            impact = self.bullet_hit(start, end, bullet)
            radius = bullet.radius
            outside = not (-radius < bullet.x < self.length + radius and -radius < bullet.y < self.HEIGHT + radius)
            if impact is not None or now - bullet.spawn_time >= bullet.max_lifetime or outside:
                self.bullets.remove(bullet)
                if missile:
                    point = impact if impact is not None else start if outside else end
                    self.encounter.effect('evac_blast', point, self.MISSILE_COLOR, heavy=True, element='sniper_plasma')

    def guide_missile(self, bullet):
        targets = (box for _, _, box in self.enemy_targets(bullet.x, 520))
        target = min(targets, key=lambda box: math.dist(box.center, (bullet.x, bullet.y)), default=None)
        if target is not None:
            desired = math.degrees(math.atan2(target.centerx - bullet.x, bullet.y - target.centery))
            turn = (desired - bullet.angle + 180) % 360 - 180
            bullet.angle += max(-7, min(7, turn))

    def visible_effects(self):
        previous_ice_ball = None
        for effect in self.effects:
            if effect[0] == 'ice_ball':
                if previous_ice_ball is not None and previous_ice_ball[5] == effect[5]:
                    yield ['ice_link', *previous_ice_ball[1:3], *effect[1:3], effect[5]]
                previous_ice_ball = effect
            yield effect[:6] if len(effect) > 6 else effect
        for shot in self.tactical_rounds:
            if not shot.spent:
                yield shot.visual()

    def bullet_targets(self, x, reach=115):
        yield from self.encounter.ordnance_targets(x, reach)
        for ally in self.party:
            for charge in ally.tactical_rounds:
                if charge.kind == 'magnet_charge' and not charge.spent and abs(charge.x - x) < reach:
                    yield 'charge', charge, charge.charge_box()
        for wall in self.encounter.cover:
            yield 'cover', None, wall
        for canister in self.encounter.canisters:
            if canister[2] > 0 and abs(canister[0] - x) < reach:
                yield 'canister', canister, self.encounter.canister_box(canister)
        yield from self.enemy_targets(x, reach)
        for relay in self.mission.operations.relays:
            if relay[2] > 0 and abs(relay[0] - x) < reach:
                yield 'relay', relay, self.mission.operations.relay_box(relay)
        if self.stage in CORE_STAGES:
            for i, health in enumerate(self.objectives):
                if health < CORE_DAMAGE:
                    yield 'core', i, self.core_rect(i)

    def enemy_targets(self, x, reach):
        for unit in self.encounter.units:
            if unit['hp'] > 0 and unit.get('engaged', True) and abs(unit['x'] - x) < reach:
                yield 'unit', unit, self.encounter.box(unit)
        for crab in self.crabs:
            if crab[1] and abs(crab[0] - x) < reach:
                yield 'crab', crab, self.crab_rect(crab[0]).inflate(10, 12).move(0, -3)

    def bullet_hit(self, start, end, bullet):
        diameter = 2 * round(bullet.radius * .65)
        ground = self.terrain.ground_contact(start, end)
        if ground is not None:
            end = ground
        contacts = ((segment[0], kind, target, box) for kind, target, box in self.bullet_targets(end[0])
                    if id(target) not in bullet.hit_targets and
                    (segment := box.inflate(diameter, diameter).clipline(start, end)))
        credit = getattr(bullet, 'combat_credit', None) or attack_credit(self.player, bullet.character)
        for point, kind, target, box in sorted(contacts, key=lambda contact: math.dist(start, contact[0])):
            if kind in ('unit', 'crab') and getattr(bullet, 'shatters_ice', False):
                shatter_ice(self, kind, target, point, credit=credit)
            rifle_target_hp = target['hp'] if kind == 'unit' and bullet.weapon_name == 'rifle' else None
            self.apply_shot_hit(kind, target, box, point, bullet.damage, bullet.color, bullet.character, credit=credit)
            if rifle_target_hp is not None and target['hp'] < rifle_target_hp:
                tactical.suppress(self.encounter, target, point)
            if getattr(bullet, 'rifle_explosive', False):
                self.rifle_blast(point, bullet.damage, credit)
            if kind in ('unit', 'crab') and getattr(bullet, 'pierces_one_enemy', False) and not bullet.hit_targets:
                bullet.hit_targets.add(id(target))
                continue
            return point
        if ground is not None:
            if getattr(bullet, 'rifle_explosive', False):
                self.rifle_blast(ground, bullet.damage, credit)
            else:
                self.encounter.effect('cover', ground, (204, 156, 116))
        return ground

    def rifle_blast(self, point, damage, credit):
        radius = config.RIFLE_BLAST_RADIUS
        self.encounter.effect('evac_rifle_blast', point, RIFLE_FIREBALL_COLOR, heavy=True, element='fire')
        for kind, target, box in self.enemy_targets(point[0], radius + 88):
            contact = near_point(box, point)
            if math.dist(point, contact) <= radius:
                self.apply_shot_hit(kind, target, box, contact, damage,
                                    RIFLE_FIREBALL_COLOR, 'fire', credit=credit)

    def apply_shot_hit(self, kind, target, box, point, damage, color, element, *, credit=None):
        x, y = point
        point = (max(box.left, min(box.right - 1, x)), max(box.top, min(box.bottom - 1, y)))
        credit = credit or attack_credit(self.player, element)
        if kind == 'charge':
            tactical.trigger_charge(self, target)
        elif kind == 'unit':
            self.encounter.damage(target, damage, point, color, element, credit=credit)
        elif kind == 'crab':
            self.damage_crab(target, damage, point, color, element, credit=credit)
        elif kind == 'canister':
            self.encounter.damage_canister(target, damage, credit=credit)
        elif kind == 'ordnance':
            self.encounter.disarm(target, point)
        elif kind == 'relay':
            self.mission.operations.strike_relay(self.encounter, target, damage, point)
        elif kind == 'core':
            self.objectives[target] = min(CORE_DAMAGE, self.objectives[target] + damage)
            self.encounter.effect('hit', point, color, element=element)
            if self.objectives[target] >= 10:
                self.encounter.effect('evac_objective', box.center, (135, 237, 218))
                self.encounter.effect('kill', box.center)
        else:
            self.encounter.effect('cover', point, (204, 156, 116))

    def damage_crab(self, crab, amount, point, color, element=None, *, credit=None):
        if crab[1] <= 0:
            return
        before = crab[1]
        crab[1] = max(0, crab[1] - amount)
        self.combat_stats.record(credit, before - crab[1], defeated=not crab[1])
        self.encounter.effect('hit', point, color, element=element)
        if not crab[1]:
            self.encounter.effect('kill', self.crab_rect(crab[0]).center,
                                  element='ice' if crab[0] in self.encounter.frozen_crabs else element)

    def core_rect(self, i):
        if self.stage == 5:
            return pygame.Rect(self.EXIT - 258 + i * 191, 350, 48, 48)
        if self.stage == 8:
            return pygame.Rect(self.EXIT - 230 + i * 162, 276 + i * 74, 45, 40)
        return pygame.Rect(self.EXIT - 25, 260 + 100 * i, 50, 35)

    def command(self, action, key=None):
        if self.state != 'playing' or (self.mission.sortie.episode is not None and action != 'jump'):
            return
        if action == 'hero':
            characters = [None, *(role for role in config._CHAR_KEYS_ORDERED if role in self.player.owned_characters)]
            self.player.character = self.select_equipment('character', characters, key)
        elif action in ('weapon', 'weapon_prev', 'weapon_next'):
            weapons = [weapon for weapon in config._WEAPON_KEYS_ORDERED if weapon in self.player.owned_weapons]
            direction = -1 if action == 'weapon_prev' else 1
            weapon = self.select_equipment('current_weapon', weapons, key, direction)
            if weapon != self.player.current_weapon:
                self.player.current_weapon = weapon
                self.buffered_shot = None
        elif action == 'jump':
            self.jump_buffer = 8
        elif action == 'auto_fire':
            self.auto_fire = not self.auto_fire
        elif action in SKILLS:
            cast_skill(self, action)

    def select_equipment(self, attribute, options, key, direction=1):
        current = getattr(self.player, attribute)
        occupied = {getattr(ally.player, attribute) for ally in self.party if ally is not self}
        if key is not None:
            return key if key in options and key not in occupied else current
        index = options.index(current)
        for offset in range(1, len(options)):
            candidate = options[(index + direction * offset) % len(options)]
            if candidate not in occupied:
                return candidate
        return current
