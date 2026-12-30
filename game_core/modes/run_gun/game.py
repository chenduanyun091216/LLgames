"""Side-view harbor evacuation. Positions use feet-center world coordinates."""
import math
import random
import sys
from time import perf_counter

import pygame

from ... import config
from ...combat_stats import CombatStats, attack_credit
from ...entities import Bullet, Player
from ...sounds import start_music
from ...mobile_controls import touch_position
from .art import draw_scene
from .boss_patterns import boss_arena_bounds, boss_arena_camera, boss_arena_locked
from .controls import (AIM_LOCK, INTERACT, JUMP, KEYPAD_AIM, LOCK, SHOOT, SKILLS, USE,
                       bindings_for, command_for, scene_bounds, scene_projection, sortie_actions, touch_layout,
                       web_stick_area, web_toolbar)
from .hud import desktop_hud_slots
from .encounter import Encounter
from .feedback import CombatFeedback, RIFLE_FIREBALL_COLOR
from .mech import EJECT_HOLD_TICKS, MECH_HOVER_VY, MECH_JUMP_VY, MECH_RAM_SPEED, MECH_SPEED, summon_mech
from .menu import handle_pause_controls, overlay_layout, picker_difficulty_rect, picker_layout
from .mission import CORE_DAMAGE, CORE_STAGES, Evacuation
from .pose import (GUN_ART, aim_at_point, aim_facing, aim_vector, armed_pose, hand_position, muzzle_position,
                   shell_eject_position)
from .radiation import RadiationSkills
from .skills import (CAST_POSE_MS, WATER_JUMP_MULTIPLIER, WATER_MOVE_MULTIPLIER, advance_effects,
                     cast_skill, damage_area, near_point, shatter_ice, skills_for)
from .stage import CRABS, STAGES as STAGE_SPECS
from .stage_mechanics import (AIR_BUFFS, DIFFICULTY_ORDER, EXTRA_LIFE_SCORE, active_air_buff, apply_air_buff_fire,
                              apply_heavy_augmentation, difficulty_spec, stage_mechanic,
                              step_stage_environment, weapon_fire_rate_bonus)
from .terrain import build_terrain, moving_decks
from .supplies import fire_support
from . import tactical


class RunGun:
    WIDTH, HEIGHT = 960, 540
    CAMERA_DEADZONE_LEFT = 240.0
    CAMERA_DEADZONE_RIGHT = 440.0
    CAMERA_ANCHOR_X = 345.0
    CAMERA_SMOOTHING = 0.16
    SHOT_RANGE = {'pistol': WIDTH * 2, 'rifle': 1620, 'shotgun': 610, 'sniper': 2400}
    SHOT_SPEED_SCALE = 0.92
    FIRE_RATE_SCALE = 0.85
    WEAPON_FIRE_RATE_SCALE = {'sniper': 1.28}
    MAX_HP = 5
    SHOT_BUFFER_TICKS = 5
    DODGE_TICKS = 16
    DODGE_COOLDOWN = 60
    DODGE_SPEED = 445.0
    SWAP_COOLDOWN_TICKS = 42
    MELEE_REACH = 52
    MELEE_DAMAGE = 3.0
    SHOTGUN_SPREAD = (-18, -9, 0, 9, 18)
    RIFLE_FIREBALL_CHANCE = .20
    MISSILE_COLOR = (113, 197, 255)
    MISSILE_SPEED = 8.0
    STAGES = STAGE_SPECS

    def __init__(self, stage=0, *, practice=False, player=None, touch=False, controls=None, auto_fire=None,
                 web_controls=None, slot=1, combat_stats=None, combat_id=None, difficulty='medium'):
        # The side-view painter owns the player's pose and weapon sprites.
        self.difficulty = difficulty if difficulty in DIFFICULTY_ORDER else 'medium'
        self.diff_spec = difficulty_spec(self.difficulty)
        self.MAX_HP = self.diff_spec.max_hp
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
            self.player.character_upgrades = player.character_upgrades.copy()
        self.player.last_shot_time = -2000
        self.cast_ready = {}
        self.effects = []
        self.tactical_rounds = []
        self.party=(self,)
        self.stage = stage
        self.selection = stage
        self.practice = practice
        self.sortie_practice = False
        self.title, self.length, self.markers = self.STAGES[stage]
        self.EXIT = self.length - 110
        self.terrain = build_terrain(stage)
        self.platforms, self.props = list(self.terrain.decks), self.terrain.props
        self.ramps = self.terrain.ramps
        self.mech = None
        self._boss_music_active = False
        self.on_ramp=False
        self.climbing = False
        self.encounter=Encounter(self)
        self.mission = Evacuation(stage, self.EXIT, self.terrain, self.player.owned_characters)
        self.combat_feedback = CombatFeedback()
        self.radiation = RadiationSkills(self)
        self.skill_nameplates = []
        self.manual_aim=None
        self.aim = (1, 0)
        self.aim_pitch = None
        self.touch_aim={}
        self.web_controls = sys.platform == 'emscripten' if web_controls is None else web_controls
        self.mouse_target = self.mouse_tap = None
        self.x, self.y = 85., 400.
        self.vx = self.vy = self.camera = self.camera_target = self.accumulator = 0.
        self._prev_x, self._prev_y, self._prev_camera = self.x, self.y, self.camera
        self.render_x = self.render_y = self.render_camera = None
        self.displayed_fps = None
        self._fps_started = None
        self._fps_frames = 0
        self.tick = self.safe_until = 0
        self.hp, self.facing = self.MAX_HP, 1
        self.grounded = True
        self.support = 0
        self.coyote = self.jump_buffer = 0
        self.mushroom_boost_until = 0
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
        self.crabs = [[x, 2] for x in CRABS[stage]
                      if self.terrain.pit_at(x) is None and self.terrain.water_at(x)[1] is None]
        self.state = 'playing'
        self.pause_controls_open = False
        self.checkpoint = (85., 400.)
        self.touch = touch
        self.auto_fire = True if auto_fire is None else auto_fire
        self.ignore_platform = None
        self.retries = self.diff_spec.retries
        self.marker_index = 0
        self.total_ticks = 0
        self.score = 0
        self.next_extra_life_score = EXTRA_LIFE_SCORE
        self.extra_life_until = 0
        self.cargo_secured = False
        self.dodge_ticks = 0
        self.dodge_cd = 0
        self.dodge_dir = 1
        self.last_hurt_tick = -999
        self.in_water = False
        self.next_water_hurt_tick = 0
        self.in_quicksand = False
        self.last_safe_pos = (self.x, self.y)
        self.melee_ticks = 0
        self.swap_ready = 0
        self.global_skill_ready = 0
        self.hitstop = 0
        self.heavy_weapon = None
        self.heavy_ammo = 0
        self.air_buff = None
        self.air_buff_until = 0
        self.air_shield = 0
        self.air_shot_count = 0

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

    def start_dodge(self):
        if self.state != 'playing':
            return
        if self.mech is not None:
            self.mech.start_ram(self, self.encounter)
            return
        if self.dodge_cd > 0 or self.dodge_ticks > 0 or self.climbing:
            return
        dx, _ = self.movement()
        self.dodge_dir = dx or self.facing
        self.facing = self.dodge_dir
        self.dodge_ticks = self.DODGE_TICKS
        self.dodge_cd = self.DODGE_COOLDOWN
        self.safe_until = max(self.safe_until, self.tick + self.DODGE_TICKS - 1)
        self.encounter.effect('cover', (self.x, self.y - 12), (170, 228, 255))

    def desktop_hud_hit(self, pos):
        if self.touch or self.mission.sortie.episode is not None:
            return None
        canvas = config.SCR
        if self.web_controls:
            w, h = canvas.get_size()
            left, top, right, bottom = config.WEB_SAFE_INSETS
            safe = pygame.Rect(left, top, w - left - right, h - top - bottom)
            tool = web_toolbar(canvas, touch=False)[1]
            gap = w - right - tool.right
            hud_right = tool.left - gap
            available = hud_right - safe.left
            scale = min(available / 960, safe.h / 540)
            if scale <= 0:
                return None
            origin_x = min(safe.centerx - round(480 * scale), hud_right - round(960 * scale))
            origin_y = safe.top
        else:
            bounds = scene_bounds(canvas)
            scale = bounds.w / 960
            if scale <= 0:
                return None
            origin_x, origin_y = bounds.left, bounds.top
        hx = (pos[0] - origin_x) / scale
        hy = (pos[1] - origin_y) / scale
        for action, rect in desktop_hud_slots(self).items():
            if rect.collidepoint(hx, hy):
                return action
        return None

    @staticmethod
    def secret_mech_rect(canvas=None):
        """Hidden bottom-center tap zone on web clients to summon a Titan Mech (mirrors rage trigger)."""
        canvas = config.SCR if canvas is None else canvas
        w, h = canvas.get_size()
        bottom = config.WEB_SAFE_INSETS[3]
        width = 170 if config.MOBILE_LANDSCAPE_VIEW else 120
        rect = pygame.Rect(0, h - bottom - 48, width, 44)
        rect.centerx = w // 2
        return rect

    def play_pointer_down(self, pointer, pos):
        if self.touch:
            action = self.touch_down(pointer, pos)
            if action is not None or self.move_pointer == pointer:
                return action
            if (self.web_controls and self.mission.sortie.episode is None
                    and self.secret_mech_rect(config.SCR).collidepoint(pos)):
                return 'summon_mech'
        if pointer == 'mouse' and config.SCR.get_rect().collidepoint(pos):
            hit = self.desktop_hud_hit(pos)
            if hit is not None:
                return hit
            if (self.web_controls and self.mission.sortie.episode is None
                    and self.secret_mech_rect(config.SCR).collidepoint(pos)):
                return 'summon_mech'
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
        if self.mech is not None:
            for action in SKILLS[2:]:
                del buttons[action]
        else:
            for action in SKILLS[len(skills_for(self.player.character)):]:
                del buttons[action]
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
                      combat_id=self.player.combat_id if carry_loadout else None,
                      difficulty=self.difficulty)

    def cycle_difficulty(self):
        idx = DIFFICULTY_ORDER.index(self.difficulty) if self.difficulty in DIFFICULTY_ORDER else 1
        self.difficulty = DIFFICULTY_ORDER[(idx + 1) % len(DIFFICULTY_ORDER)]
        self.diff_spec = difficulty_spec(self.difficulty)
        self.MAX_HP = self.diff_spec.max_hp

    def practice_midsection(self):
        """Jump straight into the mainline vehicle/climax assault without any cutaway minigame."""
        self.start_stage(self.selection, practice=True)
        mech = stage_mechanic(self.stage)
        target_x = float(mech.vehicle_span[0] - 80) if mech.vehicle_span else float(self.EXIT - 1350)
        self.x = max(120.0, min(self.EXIT - 400.0, target_x))
        self.y = self.terrain.floor_y(self.x)
        self.checkpoint = (self.x, self.y)
        self.update_camera(snap=True)
        ops = self.mission.operations
        while ops.current is not None and ops.current.gate <= self.x + 120:
            ops.index += 1
        for w in ('rifle', 'shotgun'):
            if w not in self.player.owned_weapons:
                self.player.owned_weapons.append(w)
        self.player.current_weapon = 'rifle'

    def sync_combat_feedback(self, events, *, audible):
        camera, width = self.camera, self.WIDTH
        if self.web_controls:
            projection = scene_projection(config.SCR, self)
            camera, width = projection.camera, projection.width
        self.combat_feedback.sync(events, self.encounter.clock, camera, width, audible=audible, touch=self.touch)

    def _sync_released_keys(self, frame_down_keys):
        """Reconcile self.keys with live desktop keyboard state so missed KEYUP events never cause auto-sliding."""
        if not self.keys or self.web_controls:
            return
        try:
            if pygame.display.get_driver() in ('dummy', 'emscripten'):
                return
            if not pygame.key.get_focused():
                self.reset_input()
                return
            pressed = pygame.key.get_pressed()
        except pygame.error:
            return
        stale = [key for key in self.keys if key not in frame_down_keys and not pressed[key]]
        for key in stale:
            self.keys.discard(key)
            self.horizontal_key_order.pop(key, None)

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
        frame_down_keys = set()
        for event in events:
            if event.type == pygame.WINDOWFOCUSLOST:
                self.reset_input()
                if self.state == 'playing':
                    self.state = 'paused'
            if event.type == pygame.KEYDOWN:
                frame_down_keys.add(event.key)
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
                mods = getattr(event, 'mod', 0) | pygame.key.get_mods()
                if (self.state == 'playing' and fresh and not suspended
                        and event.key == pygame.K_p and (mods & pygame.KMOD_SHIFT)):
                    self.command('summon_mech')
                    self.keys.add(event.key)
                    continue
                if self.state == 'select':
                    if event.key == pygame.K_p and fresh:
                        self.practice = not self.practice
                    elif event.key == pygame.K_TAB and fresh:
                        self.cycle_difficulty()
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
                if fresh and self.state in ('lost', 'won') and event.key == pygame.K_r:
                    if self.state == 'lost':
                        self.start_stage(self.stage, practice=self.practice)
                    elif self.stage < len(self.STAGES) - 1:
                        self.start_stage(self.stage + 1, practice=self.practice)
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
                    if picker_difficulty_rect(layout).collidepoint(pos):
                        self.cycle_difficulty()
                    elif campaign.collidepoint(pos):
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
                    _, left_btn, action = overlay_layout(self.state)
                    if left_btn.collidepoint(pos):
                        if self.state == 'lost':
                            self.start_stage(self.stage, practice=self.practice)
                        elif self.stage < len(self.STAGES) - 1:
                            self.start_stage(self.stage + 1, practice=self.practice)
                    elif action.collidepoint(pos):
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
        else:
            self._sync_released_keys(frame_down_keys)
            if touch_active is not None:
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
            self.update_fps(None if menu_game is None else menu_game.clock,
                            reset=suspended or self.state != 'playing')
            actor_scale = 1 if menu_game is None else menu_game.actor_scale_percent / 100
            dst = canvas if target is None else target
            if self.state in ('paused', 'won', 'lost'):
                self.render_x = self.render_y = self.render_camera = None
                from ...asset_loader import image_variant
                key = (dst.get_size(), self.stage, self.tick, round(self.camera, 2),
                       actor_scale, self.state, image_variant(), self.touch)
                cached = getattr(self, '_frozen_scene', None)
                if cached is None or cached[0] != key:
                    snap = pygame.Surface(dst.get_size())
                    if pygame.display.get_surface() is not None:
                        try:
                            snap = snap.convert(dst)
                        except pygame.error:
                            pass
                    draw_scene(self, snap, actor_scale=actor_scale)
                    self._frozen_scene = (key, snap)
                dst.blit(self._frozen_scene[1], (0, 0))
            else:
                self._frozen_scene = None
                if self.state == 'playing' and not suspended:
                    alpha = max(0.0, min(1.0, self.accumulator * 60.0))
                    if abs(self.x - self._prev_x) + abs(self.y - self._prev_y) > 160:
                        alpha = 1.0
                    self.render_x = self._prev_x + (self.x - self._prev_x) * alpha
                    self.render_y = self._prev_y + (self.y - self._prev_y) * alpha
                    self.render_camera = self._prev_camera + (self.camera - self._prev_camera) * alpha
                else:
                    self.render_x = self.render_y = self.render_camera = None
                draw_scene(self, dst, actor_scale=actor_scale)
        return True

    def update_fps(self, clock=None, *, now=None, reset=False):
        if reset:
            self._fps_started = None
            self._fps_frames = 0
            self.displayed_fps = None
            return
        if not self.web_controls and clock is not None:
            fps = round(clock.get_fps())
            self.displayed_fps = fps if fps > 0 else None
            return
        sample_at = perf_counter() if now is None else now
        if self._fps_started is None:
            self._fps_started = sample_at
            self._fps_frames = 0
        else:
            self._fps_frames += 1
            duration = sample_at - self._fps_started
            if duration >= 1.0:
                self.displayed_fps = round(self._fps_frames / duration)
                self._fps_started = sample_at
                self._fps_frames = 0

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
        if (self.mech is not None and self.mech.variant == 'dualcore'
                and self.encounter.clock < self.mech.flight_until):
            return x or self.facing, 0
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
        fire_rate_mult = (self.FIRE_RATE_SCALE
                          * self.WEAPON_FIRE_RATE_SCALE.get(self.player.current_weapon, 1.0)
                          * weapon_fire_rate_bonus(self, now))
        if laser_mode or self.player.can_shoot(now, interval_multiplier=1 / fire_rate_mult):
            # A held trigger tracks live aim. A released tap keeps its original aim.
            if self.buffered_shot is not None and not manual:
                aim = self.buffered_shot[1]
            self.buffered_shot = None
            return aim
        if self.mouse_tap is not None or 'shoot' in self.pending_presses.values():
            self.buffered_shot = (self.tick + self.SHOT_BUFFER_TICKS, aim)
        return None

    def floor_y(self, x):
        return self.encounter.destructible_terrain.floor_y(x)

    def _near_mission_interactable(self):
        mission = self.mission
        sortie = mission.sortie
        if sortie.finished_at is None and abs(self.x - sortie.station.x) <= sortie.BOARD_REACH:
            return True
        from .supplies import CREW_SUPPLIES
        from .mission import SUPPLY_REACH, VALVE_REACH, VALVE_STAGES, SIGNAL_REACH, SIGNAL_STAGES, WINCH_REACH
        from .stage import CARGO_X, CARGO_FLOOR
        for site, released in zip(CREW_SUPPLIES[self.stage].sites, mission.crew_released):
            if released is None and mission.operated((self,), *site, SUPPLY_REACH):
                return True
        if self.stage == 0 and not mission.cargo and mission.operated((self,), CARGO_X, CARGO_FLOOR, SUPPLY_REACH):
            return True
        if self.encounter.boss['hp'] <= 0:
            if self.stage == 0 and mission.winch_at is None and mission.operated((self,), mission.winch_x, 400, WINCH_REACH):
                return True
            if self.stage in VALVE_STAGES:
                for i in range(2):
                    if mission.operated((self,), self.EXIT - 155 + i * 120, 400, VALVE_REACH):
                        return True
            if self.stage in SIGNAL_STAGES and mission.operated((self,), self.EXIT - 130, 400, SIGNAL_REACH):
                return True
        return False

    def step(self, *, cooperative=False):
        self._prev_x, self._prev_y, self._prev_camera = self.x, self.y, self.camera
        self.total_ticks += 1
        if self.hitstop > 0 and not cooperative:
            self.hitstop -= 1
            return
        sortie = self.mission.sortie
        if not cooperative and sortie.tick((self,)):
            if self.sortie_practice and sortie.finished_at is not None:
                self.state = 'won'
            return
        previous_movers = self.moving_decks(self.tick)
        if not cooperative:
            self.encounter.advance((self,))
            self.encounter.collect_pickups((self,))
            if self.encounter.pending_hitstop > 0:
                self.hitstop = max(self.hitstop, self.encounter.pending_hitstop)
                self.encounter.pending_hitstop = 0
        self.tick = self.encounter.clock
        now = self.tick * 1000 // 60
        mech = stage_mechanic(self.stage)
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
        if self.mech is not None:
            if self.encounter.boss['hp'] > 0 and (
                    self.x >= self.EXIT - 980 or self.encounter.boss.get('engaged')):
                self.mech.eject(self, self.encounter, explode=False, retire=True)
            elif (self.tick >= self.mech.eject_lock_until and self.pressed('use')
                  and not self._near_mission_interactable()):
                self.mech.eject_hold_ticks += 1
                if self.mech.eject_hold_ticks >= EJECT_HOLD_TICKS:
                    self.mech.eject(self, self.encounter, explode=False)
            else:
                self.mech.eject_hold_ticks = 0
        dx, dy = self.movement()
        locked = self.pressed('lock')
        down, up = dy > 0 and not locked, dy < 0 and not locked
        mech_flying = self.mech is not None and self.tick < self.mech.flight_until
        duck = down and not dx and not mech_flying and not (self.mech is not None and self.mech.ram_ticks > 0)
        if self.dodge_cd > 0:
            self.dodge_cd -= 1
        if self.melee_ticks > 0:
            self.melee_ticks -= 1
        if self.mech is not None and self.mech.ram_ticks > 0:
            self.vx = self.mech.ram_dir * MECH_RAM_SPEED
        elif self.dodge_ticks > 0:
            self.dodge_ticks -= 1
            self.vx = self.dodge_dir * self.DODGE_SPEED
        else:
            if dx:
                self.facing = dx
            speed = MECH_SPEED if self.mech is not None else (245 * WATER_MOVE_MULTIPLIER if boosted else 245)
            if active_air_buff(self, now) == 'OVERDRIVE':
                speed *= 1.12
            if getattr(self, 'in_water', False) and self.mech is None:
                speed *= 1.32 if self.player.character == 'water' else 0.78
            elif getattr(self, 'in_quicksand', False) and not mech_flying:
                speed *= 0.85 if self.player.character == 'water' else 0.54
            target = self.walking_axis(dx) * (0 if locked else speed)
            if self.tick < self.mushroom_boost_until and not locked:
                if not dx or (dx * self.vx > 0 and abs(self.vx) > speed):
                    target = self.vx
            # Brake and reverse more firmly than starting, with less grip in the air or on ice.
            acceleration, braking = ((64, 96) if self.grounded else (52, 68))
            if self.grounded and mech.friction_scale != 1.0:
                acceleration *= mech.friction_scale
                braking *= mech.friction_scale
            change = braking if self.vx and target * self.vx <= 0 else acceleration
            self.vx += max(-change, min(change, target - self.vx))
        old_x=self.x
        self.x = max(14, min(self.length-14, self.x+self.vx/60))
        height = (54 if duck and self.grounded else 84) if self.mech is not None else (26 if duck and self.grounded else 54)
        half_w = 24 if self.mech is not None else 14
        tr = getattr(self.encounter, 'terrain_runtime', None)
        if not mech_flying:
            for wall in self.encounter.cover:
                if self.y<=wall.top or self.y-height>=wall.bottom:continue
                if old_x+half_w<=wall.left<self.x+half_w:self.x,self.vx=wall.left-half_w,0
                elif old_x-half_w>=wall.right>self.x-half_w:self.x,self.vx=wall.right+half_w,0
            if tr is not None:
                for _, trect in tr.active_thorn_rects():
                    if self.y <= trect.top or self.y - height >= trect.bottom:
                        continue
                    if old_x + half_w <= trect.left < self.x + half_w:
                        self.x, self.vx = trect.left - half_w, 0
                        self.take_hit((self.x, self.y - 26), now, fallen=False, cooperative=cooperative)
                    elif old_x - half_w >= trect.right > self.x - half_w:
                        self.x, self.vx = trect.right + half_w, 0
                        self.take_hit((self.x, self.y - 26), now, fallen=False, cooperative=cooperative)
                for _, srect in tr.active_mech_shield_rects(self.encounter.clock):
                    if self.y <= srect.top or self.y - height >= srect.bottom:
                        continue
                    if old_x + half_w <= srect.left < self.x + half_w:
                        self.x, self.vx = srect.left - half_w, 0
                    elif old_x - half_w >= srect.right > self.x - half_w:
                        self.x, self.vx = srect.right + half_w, 0
        if boss_arena_locked(self.encounter):
            arena_left, arena_right = boss_arena_bounds(self.stage, self.length, self.EXIT, self.WIDTH)
            if self.x < arena_left:
                self.x, self.vx = arena_left, max(0., self.vx)
            elif self.x > arena_right:
                self.x, self.vx = arena_right, min(0., self.vx)
        elif self.encounter.boss['hp'] > 0:
            _, arena_right = boss_arena_bounds(self.stage, self.length, self.EXIT, self.WIDTH)
            self.x = min(self.x, arena_right)
        operation = self.mission.operations.current
        if operation and self.x > operation.gate - 18:
            self.x, self.vx = operation.gate - 18, min(0., self.vx)
        if sortie.finished_at is None and self.x > sortie.station.x + 36:
            self.x, self.vx = sortie.station.x + 36, min(0., self.vx)
        if self.grounded:
            self.coyote = 8
        started_jump = not mech_flying and self.jump_buffer and (self.grounded or self.coyote or self.climbing)
        if self.mech is not None and not mech_flying and not self.grounded and not started_jump and down and (
                self.jump_buffer or self.pressed('jump')) and not self.mech.stomping:
            self.mech.start_stomp(self, self.encounter)
        if started_jump:
            if down and self.support is not None and self.floor_y(self.x) > self.y + 12 and not any(
                    wall.top == self.y and wall.left - 14 < self.x < wall.right + 14
                    for wall in self.encounter.cover):
                self.ignore_platform = self.support
            else:
                self.vy = (MECH_JUMP_VY if self.mech is not None else -590 * jump_multiplier)
                self.ignore_platform = None
            self.jump_buffer = self.coyote = 0
            self.grounded = False
        old_y = self.y
        was_in_water = getattr(self, 'in_water', False)
        water_idx, pool = self.terrain.water_at(self.x)
        pool_frozen = (tr is not None and water_idx is not None and self.tick < tr.pool_frozen_until[water_idx])
        self.in_water = (pool is not None and not pool_frozen and self.y > pool.surface_y + 2)
        if self.in_water != was_in_water and pool is not None:
            self.encounter.effect('evac_wave', (self.x, pool.surface_y), (146, 244, 248))
        elif self.in_water and abs(self.vx) > 40 and self.tick % 18 == 0 and pool is not None:
            self.encounter.effect('evac_wave', (self.x, min(self.y - 6, pool.surface_y + 6)), (128, 236, 242))
        # Water pool hazard: mech is completely unaffected; normal heroes take 1 HP on entry, then 1 HP every 2s.
        if self.in_water and self.mech is None:
            if not was_in_water or self.tick >= self.next_water_hurt_tick:
                self.take_hit((self.x, self.y - 24), now, fallen=False, cooperative=cooperative)
                self.next_water_hurt_tick = self.tick + 120
        else:
            self.next_water_hurt_tick = 0
        qsand = self.terrain.quicksand_at(self.x)
        self.in_quicksand = (qsand is not None and self.y >= qsand.surface_y - 4)
        if self.in_water and self.mech is None:
            if self.jump_buffer and self.y <= pool.surface_y + 34:
                self.vy = (-640.0 if self.mech is not None else -560.0) * jump_multiplier
                self.jump_buffer = 0
                self.in_water = False
                self.encounter.effect('evac_wave', (self.x, pool.surface_y), (124, 238, 255))
            elif self.pressed('jump') or up:
                self.vy = max(-250.0, self.vy - 28.0)
                self.jump_buffer = 0
            elif down:
                self.vy = min(210.0, self.vy + 22.0)
            else:
                self.vy += (1550 * 0.22) / 60
                self.vy = max(-220.0, min(145.0, self.vy * 0.94))
        elif self.in_quicksand:
            if self.jump_buffer:
                self.vy = -495.0 * jump_multiplier
                self.jump_buffer = 0
                self.grounded = False
            else:
                self.vy += (1550 * 0.35) / 60
                self.vy = min(56.0, self.vy)
        else:
            if not self.pressed('jump') and self.tick >= self.mushroom_boost_until:
                min_cut = -480 if self.mech is not None else -375 * jump_multiplier
                self.vy = max(min_cut, self.vy)
            self.vy += (1550 * mech.gravity_scale) / 60
        if mech_flying:
            self.vy = (dy * 225.0) if not locked else 0.0
            self.jump_buffer = 0
        if self.mech is not None:
            if mech_flying:
                self.mech.hovering = True
            elif not self.grounded and self.vy > 0 and self.pressed('jump') and not self.mech.stomping:
                self.vy = min(self.vy, MECH_HOVER_VY)
                self.mech.hovering = True
            else:
                self.mech.hovering = False
        self.y += self.vy/60
        if mech_flying:
            self.y = max(90.0, min(510.0, self.y))
        stay_on_ladder = self.climbing and (not dx or self.pressed('lock'))
        self.climbing = False
        climbed_top = None
        if self.mech is None and not started_jump and (self.vy >= 0 or up) and ((dy and not locked) or stay_on_ladder):
            ladders = [(y - h, y, x + w / 2) for kind, x, y, w, h in self.props if kind == 'ladder'
                       and x - 14 <= self.x <= x + w + 14 and y - h - 4 <= old_y <= y + 7]
            if ladders:
                top, bottom, ladder_cx = min(ladders) if up else max(ladders, key=lambda span: span[1])
                climb = 0 if self.pressed('lock') else dy
                next_x = self.x + (ladder_cx - self.x) * 0.38
                ladder_bottom = min(bottom, self.terrain.floor_y(next_x))
                ground_here = self.terrain.floor_y(self.x)
                can_climb = (
                    stay_on_ladder
                    or (climb < 0 and old_y > top + 1)
                    or (climb > 0 and old_y < ladder_bottom - 1 and old_y < ground_here - 2)
                )
                if can_climb:
                    self.vy = 0
                    self.x = next_x
                    self.y = max(top, min(ladder_bottom, old_y + climb * 2.8))
                    self.climbing = top < self.y < ladder_bottom
                    if climb < 0 and self.y <= top:
                        climbed_top = float(top)
                    if climb > 0 and self.support is not None and old_y < ladder_bottom - 3:
                        self.ignore_platform = self.support
        self.support = None
        self.grounded = False
        decks = [*self.platforms, cargo]
        if cart:
            decks.append(cart.deck)
        decks.extend(movers[1:])
        if not self.climbing and not mech_flying:
            for i, rect in enumerate(decks):
                if i != self.ignore_platform and old_y <= rect.top <= self.y and self.x+14 > rect.left and self.x-14 < rect.right:
                    self.y, self.vy = float(rect.top), 0.
                    self.grounded, self.support = True, i
                    self.ignore_platform = None
            if climbed_top is not None:
                self.y, self.vy, self.grounded = climbed_top, 0., True
                for i, rect in enumerate(decks):
                    if abs(rect.top - climbed_top) <= 2 and rect.left - 18 <= self.x <= rect.right + 18:
                        self.support = i
                        break
            elif not self.grounded and self.vy >= 0 and not down:
                # Top rung of a ladder acts as a one-way standable cap so climbing flush against a wall lets the player step onto the roof.
                for kind, lx, ly, lw, lh in self.props:
                    if kind == 'ladder' and lx - 14 <= self.x <= lx + lw + 14:
                        l_top = ly - lh
                        if old_y <= l_top <= self.y:
                            self.y, self.vy, self.grounded = float(l_top), 0., True
                            break
        ground = self.terrain.visual_floor_y(self.x) if self.terrain.pit_at(self.x) or self.terrain.water_at(self.x)[1] else self.floor_y(self.x)
        previous_ground = self.terrain.visual_floor_y(old_x) if self.terrain.pit_at(old_x) or self.terrain.water_at(old_x)[1] else self.floor_y(old_x)
        if qsand is not None and not self.in_water:
            ground = max(ground, qsand.surface_y + qsand.max_sink)
        if not self.climbing and not mech_flying and tr is not None:
            # Stand on intact crumbling platforms (triggers collapse timer on contact)
            if not self.grounded and self.vy >= 0:
                for c_idx, crect in tr.active_crumble_rects(self.tick):
                    if old_y <= crect.top + 4 <= self.y + 4 and self.x + 14 > crect.left and self.x - 14 < crect.right:
                        self.y, self.vy, self.grounded = float(crect.top), 0., True
                        tr.touch_crumble(c_idx, self.tick)
                        break
            # Stand on Ice-hero frozen water bridges
            if not self.grounded and self.vy >= 0:
                for brect in tr.active_ice_bridge_rects(self.tick):
                    if old_y <= brect.top + 4 <= self.y + 4 and self.x + 14 > brect.left and self.x - 14 < brect.right:
                        self.y, self.vy, self.grounded = float(brect.top), 0., True
                        break
            # Auto-launch bounce mushrooms
            if self.vy >= 0:
                for m_idx, m in enumerate(self.terrain.mushrooms):
                    if m.kind != 'bounce':
                        continue
                    cap_top = m.y - m.height + 6
                    if abs(self.x - m.x) <= m.width * 0.48 and old_y <= cap_top + 14 and self.y >= cap_top - 4:
                        self.y = float(cap_top)
                        self.vy = m.power
                        if m.launch_speed:
                            direction = dx or (1 if self.vx > 1 else -1 if self.vx < -1 else self.facing)
                            self.vx = direction * max(abs(self.vx), m.launch_speed)
                            self.mushroom_boost_until = self.tick + 48
                        self.grounded = False
                        tr.mushroom_bounce_tick[m_idx] = self.tick
                        self.encounter.effect('evac_wave', (m.x, cap_top), (112, 252, 214))
                        break
        pit = self.terrain.pit_at(self.x)
        if not self.climbing and not mech_flying:
            if pit is None and self.y >= ground and self.vy >= 0:
                # Solid terrain & water-basin banks never let the player clip under the right edge.
                self.y, self.vy, self.grounded = float(ground), 0., True
            elif (pit is None and self.vy >= 0 and self.y >= old_y and old_y <= previous_ground + 2
                  and abs(old_y - previous_ground) <= 2 and abs(ground - previous_ground) <= 12
                  and not self.grounded):
                self.y, self.vy, self.grounded = float(ground), 0., True
            elif pit is None and self.y > ground:
                # Smoothly step up out of steep water-pool right banks even while jumping upward.
                self.y = float(ground)
        # Safe ledge tracking & bottomless pit instant death
        if self.grounded:
            self.mushroom_boost_until = 0
        if self.grounded and not self.in_water and not self.in_quicksand and pit is None:
            on_crumble = tr is not None and any(
                abs(self.y - r.top) <= 3 and r.left <= self.x <= r.right for _, r in tr.active_crumble_rects(self.tick))
            if not on_crumble:
                self.last_safe_pos = (self.x, self.y)
        if not mech_flying and pit is not None and self.y > 534:
            # Bottomless chasm / open pit kills the player directly (including piloted mech).
            if self.mech is not None:
                self.mech.eject(self, self.encounter, explode=True)
            self.hp = min(self.hp, 1)
            self.take_hit((self.x, 534.0), now, fallen=True, cooperative=cooperative)
            self.encounter.effect('evac_blast' if pit.kind == 'lava' else 'evac_dust', (self.x, self.y), (255, 132, 64))
        # Ice hero synergy: active ice skills freeze nearby water pools into temporary walkable bridges
        if tr is not None and self.player.character == 'ice' and any(e[0] == 'ice_ball' for e in self.effects):
            tr.freeze_pools_near(self.x, 340, self.tick, duration=300)
        was_on_ramp=self.on_ramp
        self.on_ramp=False
        if not self.climbing and not mech_flying:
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
        if self.mech is not None and self.mech.stomping and self.grounded:
            self.mech.trigger_stomp_impact(self, self.encounter)
        step_stage_environment(self, cooperative=cooperative)
        if boss_arena_locked(self.encounter):
            arena_left, arena_right = boss_arena_bounds(self.stage, self.length, self.EXIT, self.WIDTH)
            self.x = max(arena_left, min(arena_right, self.x))
        # A landing on the final buffered tick still makes the jump available next tick.
        if not (self.grounded or self.climbing):
            self.jump_buffer = max(0, self.jump_buffer - 1)
        self.coyote = max(0, self.coyote-1)
        self.crouching = duck and self.grounded
        if locked:
            if self.aim_pitch is None:
                ax, ay = getattr(self, 'aim', (self.facing, 0))
                self.aim_pitch = math.atan2(ay, abs(ax))
            self.aim_pitch = max(-math.pi / 2, min(math.pi / 2, self.aim_pitch + dy * math.radians(5)))
        else:
            self.aim_pitch = None
        aim = self.aim_direction()
        cast = self.player.animation_skill_at
        casting = cast is not None and now - cast < CAST_POSE_MS
        if self.mech is not None:
            self.aim = aim
            self.facing = aim_facing(self.aim, self.facing)
            if self.pressed('shoot') or self.auto_fire:
                self.mech.fire_autocannon(self, self.encounter, self.aim, now)
            self.mech.step_piloted(self, self.encounter, cooperative=cooperative)
            shot_aim = None
        elif self.climbing or self.dodge_ticks > 0:
            self.buffered_shot = None
            shot_aim = None
        else:
            shot_aim = self._shot_aim(aim, now, casting=casting, laser_mode=False)
            self.aim = aim_x, aim_y = shot_aim or aim
            if not self.climbing:
                self.facing = aim_facing(self.aim, self.facing)
        if shot_aim is not None:
            gun = GUN_ART[self.player.current_weapon]
            hand = self.gun_hand(self.facing)
            muzzle = muzzle_position(hand, gun, self.aim, self.facing)
            if self._try_melee_slash(now):
                pass
            else:
                bearing = math.degrees(math.atan2(aim_x, -aim_y))
                self.encounter.effect(f'shoot_{self.player.current_weapon}', muzzle)
                eject = shell_eject_position(hand, gun, self.aim, self.facing)
                self.encounter.effect('shell_eject', eject, heavy=self.facing > 0)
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
                    if shot.weapon_name == 'shotgun':
                        shotgun_lv = self.player.weapon_upgrades.get('shotgun', 0)
                        if shotgun_lv > 0:
                            shot.damage *= 1.0 + 0.10 * shotgun_lv
                    shot.shatters_ice = shot.weapon_name in ('shotgun', 'sniper')
                    if shot.weapon_name == 'sniper':
                        self.player.sniper_shots = (self.player.sniper_shots + 1) % config.SNIPER_MISSILE_INTERVAL
                        if self.player.sniper_shots == 0:
                            shot.sniper_missile = True
                            shot.split_count = self.player.weapon_upgrades.get('sniper', 0)
                            shot.speed, shot.radius, shot.color = self.MISSILE_SPEED, 12, self.MISSILE_COLOR
                            shot.damage = config.SNIPER_MISSILE_DAMAGE[0]
                    elif shot.weapon_name == 'rifle' and random.random() < self.RIFLE_FIREBALL_CHANCE:
                        shot.rifle_explosive = True
                        shot.radius, shot.color = 16, RIFLE_FIREBALL_COLOR
                    shot.spawn_time = now
                    shot.max_lifetime = math.ceil(self.SHOT_RANGE[shot.weapon_name] * 1000 / (60 * shot.speed))
                    self.bullets.append(shot)
                apply_heavy_augmentation(self, muzzle, bearing, shots, now)
                apply_air_buff_fire(self, muzzle, bearing, shots, now)
                fire_support(self, muzzle, bearing, now)
        advance_effects(self)
        for shot in self.tactical_rounds[:]:
            if shot.spent or tactical.advance(self, shot):
                self.tactical_rounds.remove(shot)
        self.advance_bullets(now)
        self.radiation.step(now)
        height = (54 if self.crouching else 84) if self.mech is not None else (26 if self.crouching else 54)
        half_w = 24 if self.mech is not None else 14
        body = pygame.Rect(self.x - half_w, self.y - height, half_w * 2, height)
        fallen = self.y > 590
        mech_skill_invuln = self.mech is not None and (self.mech.stomping or self.mech.ram_ticks > 0)
        if fallen or (self.tick >= self.safe_until and not mech_skill_invuln and (self.encounter.strikes(body) or any(
                hp and origin not in self.encounter.frozen_crabs and abs(origin - self.x) < 80 and
                self.crab_rect(origin).colliderect(body) for origin, hp in self.crabs))):
            self.take_hit(body.center, now, fallen=fallen, cooperative=cooperative)
        if self.grounded and self.marker_index<len(self.markers) and self.x>=self.markers[self.marker_index]:
            self.checkpoint = (self.x,self.y)
            self.marker_index += 1
            if self.diff_spec.checkpoint_heal:
                self.hp = min(self.MAX_HP, self.hp + 1)
        self.update_camera()
        if not cooperative:
            boss = self.encounter.boss
            if boss['hp'] > 0 and boss.get('engaged'):
                if not self._boss_music_active:
                    self._boss_music_active = True
                    start_music(self.stage + 1, boss=True)
            elif self._boss_music_active:
                self._boss_music_active = False
                start_music(self.stage + 1, boss=False)
        if not cooperative and self.state == 'playing':
            self.grant_extra_lives()
            self.mission.advance(self.encounter, (self,))
            if self.mission.ready(self.encounter) and self.in_evacuation_zone():
                self.stage_cleared()

    def _try_melee_slash(self, now):
        """Metal Slug-style automatic close-quarters combat slash when an enemy is right in front."""
        if self.melee_ticks > 0:
            return False
        slash_box = pygame.Rect(self.x if self.facing > 0 else self.x - self.MELEE_REACH,
                                self.y - 56, self.MELEE_REACH, 56)
        hits = [(kind, target, box) for kind, target, box in self.enemy_targets(self.x, self.MELEE_REACH + 36)
                if slash_box.colliderect(box)]
        if not hits:
            return False
        self.melee_ticks = 10
        self.hitstop = max(self.hitstop, 1)
        self.player.last_shot_time = now
        credit = attack_credit(self.player, self.player.character)
        for kind, target, box in hits:
            self.apply_shot_hit(kind, target, box, box.center, self.MELEE_DAMAGE, (255, 240, 175),
                                self.player.character, credit=credit)
        self.encounter.effect('evac_shield_break', slash_box.center, (255, 236, 165))
        return True

    def take_hit(self, point, now, *, fallen, cooperative):
        mech_skill_invuln = self.mech is not None and (self.mech.stomping or self.mech.ram_ticks > 0)
        if not fallen and (self.tick < self.safe_until or self.dodge_ticks > 0 or mech_skill_invuln):
            return
        if self.mech is not None:
            if fallen:
                self.mech.eject(self, self.encounter, explode=True)
            else:
                self.mech.take_hit(self, self.encounter, point)
                return
        cart = self.encounter.rail_cart
        if (not fallen and cart is not None and cart.armor > 0 and
                self.support == len(self.platforms) + 1 and self.grounded):
            cart.armor -= 1
            self.safe_until = self.tick + 36
            self.encounter.effect('evac_shield_block', point, (143, 220, 241), heavy=not cart.armor)
            return
        if not fallen and active_air_buff(self, now) == 'AEGIS' and self.air_shield > 0:
            self.air_shield -= 1
            if self.air_shield <= 0:
                self.air_buff = None
                self.air_buff_until = 0
            self.safe_until = self.tick + 30
            for shot in self.encounter.shots[:]:
                if math.dist(point, shot[:2]) <= 170:
                    self.encounter.shots.remove(shot)
                    self.encounter.effect('cover', shot[:2], AIR_BUFFS['AEGIS'].color)
            damage_area(self, 'grenade', point, 105)
            self.encounter.effect('evac_wave', point, AIR_BUFFS['AEGIS'].color, heavy=True)
            return
        if not fallen and self.player.block_with_fire_shield(1, now):
            self.safe_until = self.tick + 24
            damage_area(self, 'fire_rocket', point, 72)
            self.encounter.effect('evac_fire_block', point, (255, 167, 73), element='fire')
            return
        self.hp -= 1
        self.last_hurt_tick = self.tick
        self.encounter.effect('player_hit', point, (255, 100, 55))
        self.encounter.effect('evac_player_hit', point)
        self.hitstop = max(self.hitstop, 3)
        self.safe_until = max(self.safe_until, self.tick + max(60, self.diff_spec.hurt_iframes))
        if fallen and self.hp > 0:
            self._return_to_checkpoint()
        if self.hp <= 0:
            self.combat_stats.record_death(self.player)
            if cooperative:
                # Co-op keeps individual loadout while downed; full-team wipe resets everyone to Fisher + Pistol.
                self.state = 'down'
                self.clear_attacks()
            elif self.retries:
                self.retries -= 1
                self.lose_equipped_on_death()
                self.respawn_with_rollback()
                self.mission.reset_defense(self.encounter)
                self.spawn_respawn_rifle()
            else:
                self.state = 'lost'

    def lose_equipped_on_death(self):
        """Death reverts to Fisher + Pistol and clears all weapon and character upgrades."""
        self.player.owned_weapons = ['pistol']
        self.player.current_weapon = 'pistol'
        self.player.weapon_upgrades.clear()
        self.player.owned_characters.clear()
        self.player.character = None
        self.player.character_upgrades.clear()

        self.buffered_shot = None
        self.heavy_weapon = None
        self.heavy_ammo = 0
        self.air_buff = None
        self.air_buff_until = 0
        self.air_shield = 0
        self.air_shot_count = 0

    def _safe_respawn_pos(self, target_x):
        """Find a safe solid ground position near target_x (no pit, water, or cover collision)."""
        min_x = 85.0
        max_x = float(self.length - 85)
        if boss_arena_locked(self.encounter):
            arena_left, arena_right = boss_arena_bounds(self.stage, self.length, self.EXIT, self.WIDTH)
            min_x, max_x = arena_left + 36.0, arena_right - 36.0
        base_x = max(min_x, min(max_x, float(target_x)))
        for delta in (0, -40, 40, -90, 90, -150, 150, -220, 220):
            cx = max(min_x, min(max_x, base_x + delta))
            if self.terrain.pit_at(cx) is not None or self.terrain.water_at(cx)[1] is not None:
                continue
            fy = float(self.floor_y(cx))
            body = pygame.Rect(round(cx) - 14, round(fy) - 54, 28, 54)
            if body.collidelist(self.encounter.cover) < 0:
                return cx, fy
        return self.checkpoint

    def respawn_with_rollback(self, rollback=240.0):
        """Respawn slightly behind the death location with full HP and brief invulnerability."""
        if self.mech is not None:
            self.mech.eject(self, self.encounter, explode=False)
        rx, ry = self._safe_respawn_pos(self.x - rollback)
        self.x, self.y = rx, ry
        self._prev_x, self._prev_y = rx, ry
        self.vx = self.vy = 0.0
        self.coyote = self.jump_buffer = 0
        self.mushroom_boost_until = 0
        self.buffered_shot = None
        self.support = self.ignore_platform = None
        self.on_ramp = self.climbing = False
        self.grounded = True
        self.hp, self.state = self.MAX_HP, 'playing'
        self.in_water = False
        self.next_water_hurt_tick = 0
        self.safe_until = self.tick + 90
        self.clear_attacks()
        self.update_camera(snap=True)

    def spawn_respawn_rifle(self):
        """Spawn a rifle pickup on safe ground right beside the respawn point."""
        rx, ry = self._safe_respawn_pos(self.x + 92.0)
        self.encounter.pickups.append([float(rx), float(ry - 14.0), 'WEAPON:rifle', self.encounter.clock])
        self.encounter.effect('evac_objective', (rx, ry - 24.0), config.WEAPON_DEFS['rifle'].color)

    def reset_life_weapons(self):
        """Rifle, shotgun, and sniper only last for the current life; death reverts to pistol."""
        self.player.owned_weapons = ['pistol']
        self.player.current_weapon = 'pistol'
        self.player.weapon_upgrades.clear()
        self.buffered_shot = None
        self.heavy_weapon = None
        self.heavy_ammo = 0
        self.air_buff = None
        self.air_buff_until = 0
        self.air_shield = 0
        self.air_shot_count = 0

    def in_evacuation_zone(self):
        return self.x >= self.EXIT and self.grounded and abs(self.y - 400) <= 20

    def grant_extra_lives(self):
        """Award +1 extra life (retry) for every EXTRA_LIFE_SCORE (5,000) score milestone."""
        gained = 0
        while self.score >= self.next_extra_life_score:
            self.next_extra_life_score += EXTRA_LIFE_SCORE
            self.retries += 1
            gained += 1
        if gained:
            self.extra_life_until = max(self.extra_life_until, self.tick + 120)
            self.encounter.effect('evac_objective', (self.x, self.y - 36), (255, 224, 108), heavy=True)
        return gained

    def stage_cleared(self):
        self.cargo_secured = self.cargo_secured or self.mission.cargo
        self.score += round((1000 + 500 * self.mission.cargo) * self.diff_spec.score_mult)
        self.grant_extra_lives()
        if self.practice or self.stage == len(self.STAGES) - 1:
            self.state = 'won'
            return
        total, score, secured = self.total_ticks, self.score, self.cargo_secured
        next_life, retries = self.next_extra_life_score, self.retries
        self.start_stage(self.stage + 1, carry_loadout=True)
        self.total_ticks, self.score, self.cargo_secured = total, score, secured
        self.next_extra_life_score = next_life
        self.retries = max(self.retries, retries)

    def clear_attacks(self):
        self.buffered_shot = None
        self.bullets.clear()
        self.effects.clear()
        self.tactical_rounds.clear()
        self.player.fire_shield_until = self.player.fire_shield_hits = 0
        self.radiation.clear()

    def update_camera(self, *, snap=False):
        """Smoothly follow outside a horizontal deadzone; lock camera to the boss arena once engaged."""
        max_cam = max(0.0, self.length - self.WIDTH)
        if boss_arena_locked(self.encounter):
            self.camera_target = boss_arena_camera(self.length, self.WIDTH)
            if snap:
                self.camera = self._prev_camera = self.camera_target
                return
            delta = self.camera_target - self.camera
            if abs(delta) < 0.25:
                self.camera = self.camera_target
            else:
                self.camera += delta * max(self.CAMERA_SMOOTHING, 0.22)
            self.camera = max(0.0, min(max_cam, self.camera))
            return
        if snap:
            self.camera = self.camera_target = max(0.0, min(max_cam, self.x - self.CAMERA_ANCHOR_X))
            self._prev_camera = self.camera
            return
        screen_x = self.x - self.camera_target
        if screen_x > self.CAMERA_DEADZONE_RIGHT:
            self.camera_target = self.x - self.CAMERA_DEADZONE_RIGHT
        elif screen_x < self.CAMERA_DEADZONE_LEFT:
            self.camera_target = self.x - self.CAMERA_DEADZONE_LEFT
        self.camera_target = max(0.0, min(max_cam, self.camera_target))
        delta = self.camera_target - self.camera
        if abs(delta) < 0.05:
            self.camera = self.camera_target
        else:
            self.camera += delta * self.CAMERA_SMOOTHING
        self.camera = max(0.0, min(max_cam, self.camera))

    def _return_to_checkpoint(self):
        self.x, self.y = self.checkpoint
        self._prev_x, self._prev_y = self.x, self.y
        self.vx = self.vy = 0.
        self.coyote = self.jump_buffer = 0
        self.mushroom_boost_until = 0
        self.buffered_shot = None
        self.support = self.ignore_platform = None
        self.on_ramp = self.climbing = False
        self.grounded = abs(self.y - self.floor_y(self.x)) <= 2 or any(
            abs(self.y - d.top) <= 2 and d.left <= self.x < d.right for d in self.platforms
        )
        self.update_camera(snap=True)

    def restore_checkpoint(self):
        if self.mech is not None:
            self.mech.eject(self, self.encounter, explode=False)
        self._return_to_checkpoint()
        self.hp, self.state = self.MAX_HP, 'playing'
        self.in_water = False
        self.next_water_hurt_tick = 0
        self.safe_until = self.tick + 72
        self.clear_attacks()

    def advance_bullets(self, now):
        if not self.bullets:
            return
        min_bx = min(b.x for b in self.bullets) - 160
        max_bx = max(b.x for b in self.bullets) + 160
        box_fn = self.encounter.box
        self._tick_unit_boxes = tuple(
            (unit, box_fn(unit)) for unit in self.encounter.units
            if unit['hp'] > 0 and unit.get('engaged', True) and min_bx <= unit['x'] <= max_bx
        )
        self._tick_cover = tuple(
            wall for wall in self.encounter.cover if wall.right >= min_bx and wall.left <= max_bx
        )
        self._tick_crabs = tuple(
            crab for crab in self.crabs if crab[1] and min_bx <= crab[0] <= max_bx
        )
        kept = []
        spawned_children = []
        try:
            for bullet in self.bullets:
                missile = getattr(bullet, 'sniper_missile', False)
                submissile = getattr(bullet, 'sniper_submissile', False)
                if missile or (submissile and now >= getattr(bullet, 'guide_at', 0)):
                    self.guide_missile(bullet, now=now)
                start = bullet.x, bullet.y
                bullet.update()
                end = bullet.x, bullet.y
                impact = self.bullet_hit(start, end, bullet)
                radius = bullet.radius
                outside = not (-radius < bullet.x < self.length + radius and -radius < bullet.y < self.HEIGHT + radius)
                if impact is not None or now - bullet.spawn_time >= bullet.max_lifetime or outside:
                    if missile:
                        point = impact if impact is not None else start if outside else end
                        self._detonate_sniper_missile(
                            bullet, point, now, spawned_children,
                            direct_target=getattr(bullet, '_last_hit_target', None),
                        )
                    elif submissile:
                        point = impact if impact is not None else start if outside else end
                        self.encounter.effect('evac_rocket', point, self.MISSILE_COLOR, element='sniper_plasma')
                else:
                    kept.append(bullet)
        finally:
            self._tick_unit_boxes = None
            self._tick_cover = None
            self._tick_crabs = None
        self.bullets[:] = kept + spawned_children

    def _detonate_sniper_missile(self, bullet, point, now, spawned_children, *, direct_target=None):
        """Explode a sniper missile with AoE splash and spawn homing mini-bombs per duplicate upgrade."""
        self.encounter.effect('evac_blast', point, self.MISSILE_COLOR, heavy=True, element='sniper_plasma')
        # Do not split NOVA aerial drone bolts; only split genuine upgraded sniper missiles.
        if getattr(bullet, 'air_art', None) is not None:
            return
        credit = getattr(bullet, 'combat_credit', None) or attack_credit(self.player, bullet.character)
        radius = config.SNIPER_MISSILE_RADIUS
        for kind, target, box in self.enemy_targets(point[0], radius + 88):
            if target is direct_target:
                continue
            contact = near_point(box, point)
            if math.dist(point, contact) <= radius:
                self.apply_shot_hit(kind, target, box, contact, bullet.damage * 0.5,
                                    self.MISSILE_COLOR, bullet.character, credit=credit)
        split_count = getattr(bullet, 'split_count', 0)
        if split_count <= 0:
            return
        launch_angle = bullet.angle + (180 if direct_target is not None else 0)
        sub_dmg = max(0.8, bullet.damage * config.SNIPER_SUBMISSILE_DAMAGE_MULT)
        for i in range(split_count):
            angle = launch_angle + (i - (split_count - 1) / 2) * 48
            child = Bullet(point[0], point[1], config.WEAPON_DEFS['sniper'], 'sniper',
                           bullet.character, angle=angle)
            child.x, child.y = point
            child.sniper_submissile = True
            child.sniper_original_target = direct_target
            child.guide_at = now + 90
            child.return_at = now + 260
            child.spawn_time = now
            child.max_lifetime = 1400
            child.damage = sub_dmg
            child.radius = 6
            child.speed = 7.5
            child.color = self.MISSILE_COLOR
            child.shatters_ice = True
            child.combat_credit = credit
            spawned_children.append(child)

    def guide_missile(self, bullet, *, now=0):
        original = getattr(bullet, 'sniper_original_target', None)
        avoid_original = (original is not None and now < getattr(bullet, 'return_at', 0))
        candidates = [(target, box) for _, target, box in self.enemy_targets(bullet.x, 520)
                      if not (avoid_original and target is original)]
        if not candidates and original is not None:
            candidates = [(target, box) for _, target, box in self.enemy_targets(bullet.x, 520)]
        chosen = min(candidates, key=lambda pair: math.dist(pair[1].center, (bullet.x, bullet.y)), default=None)
        if chosen is not None:
            box = chosen[1]
            desired = math.degrees(math.atan2(box.centerx - bullet.x, bullet.y - box.centery))
            turn = (desired - bullet.angle + 180) % 360 - 180
            max_turn = 14 if getattr(bullet, 'sniper_submissile', False) else 7
            bullet.angle += max(-max_turn, min(max_turn, turn))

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
        for pod in getattr(self.encounter, 'sky_pods', ()):
            if abs(pod[0] - x) < reach + 36:
                yield 'sky_pod', pod, pygame.Rect(round(pod[0]) - 24, round(pod[1]) - 15, 48, 30)
        for crate in getattr(self.encounter, 'destructibles', ()):
            if crate[1] > 0 and abs(crate[0].centerx - x) < reach + crate[0].w:
                yield 'destructible', crate, crate[0]
        cover_list = getattr(self, '_tick_cover', None)
        if cover_list is None:
            cover_list = self.encounter.cover
        for wall in cover_list:
            if wall.right >= x - reach and wall.left <= x + reach:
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
        cached = getattr(self, '_tick_unit_boxes', None)
        if cached is not None:
            for unit, box in cached:
                if unit['hp'] > 0 and abs(unit['x'] - x) < reach:
                    yield 'unit', unit, box
        else:
            box_fn = self.encounter.box
            for unit in self.encounter.units:
                if unit['hp'] > 0 and unit.get('engaged', True) and abs(unit['x'] - x) < reach:
                    yield 'unit', unit, box_fn(unit)
        crab_list = getattr(self, '_tick_crabs', None)
        if crab_list is None:
            crab_list = self.crabs
        for crab in crab_list:
            if crab[1] and abs(crab[0] - x) < reach:
                yield 'crab', crab, self.crab_rect(crab[0]).inflate(10, 12).move(0, -3)

    def bullet_hit(self, start, end, bullet):
        tr = getattr(self.encounter, 'terrain_runtime', None)
        if tr is not None and tr.hit_point(
                end[0], end[1], bullet.damage, self.encounter,
                is_fire=(bullet.character == 'fire'),
                is_explosive=getattr(bullet, 'rifle_explosive', False),
                is_radiation=(bullet.character == 'radiation')):
            return end
        diameter = 2 * round(bullet.radius * .65)
        ground = self.terrain.ground_contact(start, end)
        if ground is not None:
            end = ground
        hit_targets = bullet.hit_targets
        contacts = [
            (segment[0], kind, target, box)
            for kind, target, box in self.bullet_targets(end[0])
            if id(target) not in hit_targets and
            (segment := box.inflate(diameter, diameter).clipline(start, end))
        ]
        if len(contacts) > 1:
            contacts.sort(key=lambda contact: math.dist(start, contact[0]))
        credit = getattr(bullet, 'combat_credit', None) or attack_credit(self.player, bullet.character)
        for point, kind, target, box in contacts:
            if kind in ('unit', 'crab') and getattr(bullet, 'shatters_ice', False):
                shatter_ice(self, kind, target, point, credit=credit)
            rifle_target_hp = target['hp'] if kind == 'unit' and bullet.weapon_name == 'rifle' else None
            hit_damage = bullet.damage
            if (getattr(bullet, 'sniper_submissile', False)
                    and target is getattr(bullet, 'sniper_original_target', None)):
                hit_damage *= config.SNIPER_RETURN_DAMAGE_MULT
            bullet._last_hit_target = target if kind in ('unit', 'crab') else None
            self.apply_shot_hit(kind, target, box, point, hit_damage, bullet.color, bullet.character, credit=credit)
            if kind in ('unit', 'crab') and self.mech is not None and getattr(bullet, 'mech_resonance', None) is self.mech:
                self.mech.register_resonance_hit(self, self.encounter)
            if rifle_target_hp is not None and target['hp'] < rifle_target_hp:
                tactical.suppress(self.encounter, target, point)
            if getattr(bullet, 'rifle_explosive', False):
                self.rifle_blast(point, bullet.damage, credit, direct_target=target)
            if kind == 'cover' and getattr(bullet, 'mech_heavy', False):
                self.encounter.destructible_terrain.damage_area(
                    self.encounter, point, 46.0, 3.2, carve_ground=False)
            if kind in ('unit', 'crab') and getattr(bullet, 'pierces_one_enemy', False) and not bullet.hit_targets:
                bullet.hit_targets.add(id(target))
                continue
            return point
        if ground is not None:
            if getattr(bullet, 'mech_heavy', False):
                self.encounter.destructible_terrain.damage_area(
                    self.encounter, ground, 42.0, 2.8, carve_ground=True)
            elif getattr(bullet, 'rifle_explosive', False):
                self.rifle_blast(ground, bullet.damage, credit)
            else:
                self.encounter.effect('cover', ground, (204, 156, 116))
        return ground

    def rifle_blast(self, point, damage, credit, *, direct_target=None):
        radius = config.RIFLE_BLAST_RADIUS
        self.encounter.effect('evac_rifle_blast', point, RIFLE_FIREBALL_COLOR, heavy=True, element='fire')
        for kind, target, box in self.enemy_targets(point[0], radius + 88):
            contact = near_point(box, point)
            if math.dist(point, contact) <= radius:
                splash_dmg = damage * 0.5 if target is direct_target else damage
                self.apply_shot_hit(kind, target, box, contact, splash_dmg,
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
        elif kind == 'sky_pod':
            if self.encounter.damage_sky_pod(target, point):
                self.score += 200
        elif kind == 'destructible':
            if self.encounter.damage_destructible(target, damage, point):
                self.score += 150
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
        if isinstance(action, str) and ':' in action:
            action, key = action.split(':', 1)
        if self.state != 'playing' or (self.mission.sortie.episode is not None and action != 'jump'):
            return
        if action == 'hero':
            if self.tick < self.swap_ready:
                return
            characters = [None, *(role for role in config._CHAR_KEYS_ORDERED if role in self.player.owned_characters)]
            target_key = None if key == 'fisher' else key
            if key == 'fisher':
                chosen = None
            else:
                chosen = self.select_equipment('character', characters, target_key)
            if chosen != self.player.character:
                self.player.character = chosen
                self.swap_ready = self.tick + self.SWAP_COOLDOWN_TICKS
        elif action in ('weapon', 'weapon_prev', 'weapon_next'):
            weapons = [weapon for weapon in config._WEAPON_KEYS_ORDERED if weapon in self.player.owned_weapons]
            direction = -1 if action == 'weapon_prev' else 1
            weapon = self.select_equipment('current_weapon', weapons, key, direction)
            if weapon != self.player.current_weapon:
                self.player.current_weapon = weapon
                self.buffered_shot = None
        elif action == 'dodge':
            self.start_dodge()
        elif action == 'jump':
            self.jump_buffer = 8
        elif action == 'auto_fire':
            self.auto_fire = not self.auto_fire
        elif action == 'summon_mech':
            summon_mech(self.encounter, self.x, self.facing)
        elif action in SKILLS:
            if self.mech is not None:
                if action == 'skill1':
                    self.mech.cast_railcannon(self, self.encounter)
                elif action == 'skill2':
                    self.mech.cast_seismic_overdrive(self, self.encounter)
            else:
                cast_skill(self, action)

    def select_equipment(self, attribute, options, key, direction=1):
        current = getattr(self.player, attribute)
        occupied = {getattr(ally.player, attribute) for ally in self.party if ally is not self}
        if attribute == 'current_weapon':
            occupied.discard('pistol')
        if key is not None:
            return key if key in options and key not in occupied else current
        index = options.index(current) if current in options else 0
        for offset in range(1, len(options)):
            candidate = options[(index + direction * offset) % len(options)]
            if candidate not in occupied:
                return candidate
        return current
