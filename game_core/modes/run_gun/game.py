"""Side-view harbor evacuation. Positions use feet-center world coordinates."""
import math

import pygame

from ... import config
from ...entities import Bullet, Player
from .art import draw_scene
from .controls import (AIM_LOCK, INTERACT, JUMP, KEYPAD_AIM, LOCK, SHOOT, SKILLS, USE,
                       bindings_for, command_for, control_point, portrait_controls, scene_bounds, sortie_actions)
from .encounter import Encounter
from .feedback import CombatFeedback
from .menu import overlay_layout, picker_layout
from .mission import CORE_DAMAGE, CORE_STAGES, Evacuation
from .pose import GUN_ART, armed_pose, hand_position, muzzle_position
from .radiation import RadiationSkills
from .skills import (CAST_POSE_MS, WATER_JUMP_MULTIPLIER, WATER_MOVE_MULTIPLIER, advance_effects,
                     cast_skill, damage_area, shatter_ice)
from .stage import CRABS, STAGES as STAGE_SPECS
from .terrain import build_terrain, moving_decks
from .supplies import fire_support
from . import tactical


class RunGun:
    WIDTH, HEIGHT = 960, 540
    SHOT_RANGE = {'pistol': WIDTH * 2, 'rifle': 1620, 'shotgun': 610, 'sniper': 2400}
    SHOT_SPEED_SCALE = 1.6
    MISSILE_COLOR = (113, 197, 255)
    MISSILE_SPEED = 11.2
    SUBMISSILE_SPREAD = (-48, 0, 48)
    STAGES = STAGE_SPECS

    def __init__(self, stage=0, *, practice=False, player=None, touch=False, controls=None, auto_fire=None):
        self.player = Player()
        self.slot = 1
        if player is not None:
            self.player.current_weapon = player.current_weapon
            self.player.character = player.character
            self.player.owned_weapons = player.owned_weapons.copy()
            self.player.owned_characters = player.owned_characters.copy()
            self.player.weapon_upgrades = player.weapon_upgrades.copy()
        self.player.last_shot_time = -1000
        self.cast_ready = {}
        self.effects = []
        self.tactical_rounds = []
        self.ice_wall_hits = set()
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
        self.touch_aim={}
        self.x, self.y = 85., 400.
        self.vx = self.vy = self.camera = self.accumulator = 0.
        self.tick = self.safe_until = 0
        self.hp, self.facing = 3, 1
        self.grounded = True
        self.support = 0
        self.coyote = self.jump_buffer = 0
        self.floor_at = {}
        self.keys = set()
        self.touches = {}
        self.move_pointer = None
        self.thumb_direction = (0, 0)
        self.controls = controls if controls is not None else {}
        self.bindings = bindings_for(self.controls)
        self.held_keys = {
            'left': (self.bindings['left'], pygame.K_LEFT), 'right': (self.bindings['right'], pygame.K_RIGHT),
            'up': (self.bindings['up'], pygame.K_UP), 'down': (self.bindings['down'], pygame.K_DOWN),
            'shoot': (self.bindings['shoot'],), 'jump': (self.bindings['jump'],),
            'use': (INTERACT,), 'lock': AIM_LOCK,
        }
        self.bullets = []
        self.support_ammo = 0
        self.crabs = [[x, 2] for x in CRABS[stage]]
        self.state = 'playing'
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
        self.touches.clear()
        self.move_pointer = None
        self.thumb_direction = (0, 0)
        self.jump_buffer = 0
        self.manual_aim=None
        self.touch_aim.clear()

    def buttons(self, portrait=False):
        bounds = scene_bounds(config.SCR)
        gutter = int(min(140, bounds.left * 960 / bounds.w))
        landscape = {
            'move': pygame.Rect(12 - gutter, 379, 150, 150),
            'skill1': pygame.Rect(308, 469, 84, 58), 'skill2': pygame.Rect(401, 469, 84, 58),
            'weapon': pygame.Rect(500, 476, 75, 49), 'hero': pygame.Rect(585, 476, 75, 49),
            'use': pygame.Rect(824 + gutter, 401, 112, 55), 'jump': pygame.Rect(709 + gutter, 468, 102, 60),
            'shoot': pygame.Rect(824 + gutter, 466, 112, 62), 'pause': pygame.Rect(253, 14, 46, 36),
            'auto_fire': pygame.Rect(687 + gutter, 403, 122, 49),
        }
        buttons = landscape
        if portrait:
            space = (config.SCR.get_height() - bounds.bottom) * 540 / bounds.h
            gap = max(8, min(172, round((space - 280) * .4)))
            row = min(120, int((space - gap - 8) / 3))
            top, h = 540 + gap, row - 8
            buttons = {
                'move': pygame.Rect(18, top, row + h, row + h),
                'jump': pygame.Rect(578, top + row, 158, h), 'shoot': pygame.Rect(755, top + row, 185, h),
                'use': pygame.Rect(755, top, 185, h), 'auto_fire': pygame.Rect(578, top, 158, h),
                'skill1': pygame.Rect(18, top + 2 * row, 153, h), 'skill2': pygame.Rect(185, top + 2 * row, 153, h),
                'weapon': pygame.Rect(621, top + 2 * row, 151, h), 'hero': pygame.Rect(787, top + 2 * row, 153, h),
                'pause': pygame.Rect(785, -219, 139, 64),
            }
        if self.mission.sortie.episode is not None:
            if not portrait:
                buttons['pause'] = pygame.Rect(884, 10, 58, 40)
            actions = sortie_actions(self.mission.sortie.episode)
            return {key: rect for key, rect in buttons.items()
                    if key in ('move', 'pause') or key in actions}
        if self.player.character is None:
            del buttons['skill2']
        if not self.player.owned_characters:
            del buttons['hero']
        if len(self.player.owned_weapons) == 1:
            del buttons['weapon']
        return buttons

    def touch_down(self, pointer, pos, bounds, origin):
        portrait = portrait_controls(config.SCR.get_height(), bounds.h)
        point = control_point(pos, bounds)
        for name, rect in self.buttons(portrait).items():
            if rect.collidepoint(point):
                if name == 'move':
                    if self.move_pointer is None:
                        self.move_pointer = pointer
                        self.steer_thumb(point, rect)
                    return None
                self.touches[pointer] = name
                if name == 'shoot' and origin is not None:
                    self.touch_aim[pointer] = origin
                return name
        return None

    def steer_thumb(self, point, rect):
        dx, dy = point[0] - rect.centerx, point[1] - rect.centery
        self.thumb_direction = self.octant(dx, dy) if math.hypot(dx, dy) > rect.w * .14 else (0, 0)

    def touch_motion(self, pointer, pos, bounds):
        if self.move_pointer == pointer:
            portrait = portrait_controls(config.SCR.get_height(), bounds.h)
            self.steer_thumb(control_point(pos, bounds), self.buttons(portrait)['move'])

    def touch_up(self, pointer):
        if self.move_pointer == pointer:
            self.move_pointer = None
            self.thumb_direction = (0, 0)
        if self.touch_aim.pop(pointer, None) is not None:
            self.manual_aim = None
        self.touches.pop(pointer, None)

    def start_stage(self, stage, *, practice=False, carry_loadout=False):
        self.__init__(stage, practice=practice, player=self.player if carry_loadout else None, touch=self.touch,
                      controls=self.controls, auto_fire=self.auto_fire)

    def practice_midsection(self):
        self.start_stage(self.selection, practice=True)
        self.sortie_practice = True
        self.x = self.mission.sortie.station.x
        self.y = self.terrain.floor_y(self.x)
        self.camera = self.x - 345
        self.mission.sortie.board((self,), self)

    def frame(self, events, elapsed, suspended, font, target=None, *, menu_game=None, touch_active=None):
        canvas = config.SCR
        bounds = scene_bounds(canvas)
        paused = self.state == 'paused'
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
                action, key = command_for(self.bindings, event.key)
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
                            target = (row + dy) * columns + column + dx
                            if 0 <= column + dx < columns and 0 <= target < len(self.STAGES):
                                self.selection = target
                    continue
                if fresh and (action == 'pause' or event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)):
                    if self.state in ('lost', 'won'):
                        self.choose_stage()
                        continue
                    self.state = 'playing' if self.state == 'paused' else 'paused'
                    self.reset_input()
                elif self.state == 'playing' and fresh and not suspended:
                    self.command(action, key)
                self.keys.add(event.key)
            elif event.type == pygame.KEYUP:
                self.keys.discard(event.key)
            elif event.type in (pygame.FINGERDOWN, pygame.MOUSEBUTTONDOWN):
                if event.type == pygame.MOUSEBUTTONDOWN and (event.button != 1 or getattr(event, 'touch', False)):
                    continue
                if event.type == pygame.FINGERDOWN:
                    size = pygame.display.get_surface().get_size()
                    pos = config.window_to_game((event.x * size[0], event.y * size[1]))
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
                    elif not leave.collidepoint(pos):
                        menu_game._handle_pause_settings(pos, visual_only=True)
                    continue
                if not self.touch:
                    continue
                action = self.touch_down(pointer, pos, bounds, (event.x, event.y) if event.type == pygame.FINGERDOWN else None)
                if action:
                    self.command(action)
                    if action == 'pause':
                        self.state = 'paused'
                        self.reset_input()
            elif event.type == pygame.FINGERMOTION:
                if event.finger_id in self.touch_aim:
                    self.drag_aim(event)
                elif event.finger_id == self.move_pointer:
                    w, h = pygame.display.get_surface().get_size()
                    self.touch_motion(event.finger_id, config.window_to_game((event.x*w, event.y*h)), bounds)
            elif event.type == pygame.MOUSEMOTION and self.move_pointer == 'mouse' and not getattr(event, 'touch', False):
                self.touch_motion('mouse', config.window_to_game(event.pos), bounds)
            elif event.type == pygame.FINGERUP:
                self.touch_up(event.finger_id)
            elif event.type == pygame.MOUSEBUTTONUP:
                self.touch_up('mouse')
        if paused and self.state != 'paused' and menu_game is not None:
            menu_game.check_exit_hold(interrupted=True)
        if suspended:
            self.reset_input()
        if self.state == 'playing' and not suspended:
            self.accumulator += min(elapsed, 4/60)
            while self.accumulator + 1e-10 >= 1/60 and self.state == 'playing':
                self.accumulator -= 1/60
                self.step()
        else:
            self.accumulator = 0
        self.combat_feedback.sync(self.encounter.events, self.encounter.clock, self.camera, self.WIDTH,
                                  audible=not suspended and self.state != 'paused', touch=self.touch)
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
        if self.move_pointer is not None:
            dx, dy = self.thumb_direction
            if ((action == 'left' and dx < 0) or (action == 'right' and dx > 0) or
                    (action == 'up' and dy < 0) or (action == 'down' and dy > 0)):
                return True
        return action in self.touches.values() or not self.keys.isdisjoint(self.held_keys[action])

    def movement(self):
        return (int(self.pressed('right')) - int(self.pressed('left')),
                int(self.pressed('down')) - int(self.pressed('up')))

    def shooting(self):
        return self.auto_fire or self.pressed('shoot')

    def room_input(self):
        dx, dy = self.movement()
        shoot = self.pressed('shoot') if self.mission.sortie.episode is not None else self.shooting()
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

    def drag_aim(self, event):
        # SDL normalizes finger coordinates against the entire window, including the control area.
        ox, oy = self.touch_aim[event.finger_id]
        width, height = pygame.display.get_window_size()
        dx, dy = (event.x - ox) * width, (event.y - oy) * height
        self.manual_aim = self.octant(dx, dy) if math.hypot(dx, dy) > 8 * config.VIEW_SCALE else None

    def aim_override(self):
        if self.manual_aim:
            return self.manual_aim
        left, right, up, down = KEYPAD_AIM
        pad = (int(right in self.keys) - int(left in self.keys), int(down in self.keys) - int(up in self.keys))
        return pad if any(pad) else None

    def aim_direction(self):
        override = self.aim_override()
        if override is not None:
            return override
        x, y = self.movement()
        if y > 0 and not x and self.grounded:
            return self.facing, 0
        return x or (0 if y else self.facing), y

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
        down, up = dy > 0, dy < 0
        duck = down and not dx
        if dx:
            self.facing = dx
        speed = 245 * WATER_MOVE_MULTIPLIER if boosted else 245
        target = dx * (0 if self.pressed('lock') else speed)
        self.vx += max(-30, min(30, target-self.vx))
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
            self.coyote = 6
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
            self.vy = max(-310 * jump_multiplier, self.vy)
        self.vy += 1550/60
        self.y += self.vy/60
        stay_on_ladder = self.climbing and (not dx or self.pressed('lock'))
        self.climbing = False
        if not started_jump and self.vy >= 0 and (dy or stay_on_ladder):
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
        self.jump_buffer = max(0, self.jump_buffer-1)
        self.coyote = max(0, self.coyote-1)
        self.crouching = duck and self.grounded
        self.aim = aim_x, aim_y = self.aim_direction()
        if aim_x:
            self.facing = aim_x
        cast = self.player.animation_skill_at
        casting = cast is not None and now - cast < CAST_POSE_MS
        laser_mode = now < self.radiation.laser_until
        laser_muzzle = None
        if self.shooting() and not casting and (laser_mode or self.player.can_shoot(now)):
            pose = armed_pose(self.tick, self.crouching, abs(self.vx) > 5, self.grounded,
                              climb_y=self.y if self.climbing else None)
            feet = self.y - (1 if pose == 'run' else 0)
            hand = hand_position(self.x, feet, self.player.character, pose, self.facing)
            gun = GUN_ART[self.player.current_weapon]
            muzzle = muzzle_position(hand, gun, self.aim, self.facing)
            if laser_mode:
                laser_muzzle = muzzle
            else:
                bearing = math.degrees(math.atan2(aim_x, -aim_y))
                self.encounter.effect(f'shoot_{self.player.current_weapon}', muzzle)
                if self.player.current_weapon == 'shotgun':
                    tactical.clear_scatter_cone(self, muzzle, bearing)
                if self.player.current_weapon == 'sniper':
                    self.player.sniper_shots = (self.player.sniper_shots + 1) % config.SNIPER_MISSILE_INTERVAL
                for shot in self.player.shoot(now):
                    shot.angle += bearing
                    shot.x, shot.y = muzzle
                    shot.speed *= self.SHOT_SPEED_SCALE
                    shot.damage = config.CAMPAIGN_BULLET_DAMAGE[shot.weapon_name]
                    shot.shatters_ice = shot.weapon_name in ('shotgun', 'sniper')
                    if shot.weapon_name == 'sniper' and self.player.sniper_shots == 0:
                        shot.sniper_missile = True
                        shot.speed, shot.radius, shot.color = self.MISSILE_SPEED, 12, self.MISSILE_COLOR
                        shot.damage = config.SNIPER_MISSILE_DAMAGE[0]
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
            self.x, self.y = self.checkpoint
            self.vx = self.vy = 0
            self.ignore_platform = None
        if self.hp <= 0:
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
        self.bullets.clear()
        self.effects.clear()
        self.tactical_rounds.clear()
        self.ice_wall_hits.clear()
        self.player.fire_shield_until = self.player.fire_shield_hits = 0
        self.radiation.clear()

    def restore_checkpoint(self):
        self.x, self.y = self.checkpoint
        self.hp, self.state = 3, 'playing'
        self.vx = self.vy = 0
        self.safe_until = self.tick + 72
        self.support = self.ignore_platform = None
        self.on_ramp = False
        self.climbing = False
        self.clear_attacks()

    def advance_bullets(self, now):
        for bullet in self.bullets[:]:
            missile = getattr(bullet, 'sniper_missile', False)
            if missile or (getattr(bullet, 'sniper_submissile', False) and now >= bullet.guide_at):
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
                    self.split_missile(bullet, now, impact if impact is not None else start if outside else end)

    def guide_missile(self, bullet):
        targets = (box for _, _, box in self.enemy_targets(bullet.x, 520))
        target = min(targets, key=lambda box: math.dist(box.center, (bullet.x, bullet.y)), default=None)
        if target is not None:
            desired = math.degrees(math.atan2(target.centerx - bullet.x, bullet.y - target.centery))
            turn = (desired - bullet.angle + 180) % 360 - 180
            bullet.angle += max(-7, min(7, turn))

    def split_missile(self, missile, now, point):
        self.encounter.effect('evac_blast', point, self.MISSILE_COLOR, heavy=True)
        # Fan away from the impact first so the children can clear the target or wall.
        for offset in self.SUBMISSILE_SPREAD:
            child = Bullet(*point, config.WEAPON_DEFS['sniper'], 'sniper', missile.character,
                           angle=missile.angle + 180 + offset)
            child.sniper_submissile = True
            child.color, child.radius, child.speed = self.MISSILE_COLOR, 6, self.MISSILE_SPEED
            child.damage = missile.damage * .5
            child.spawn_time, child.max_lifetime, child.guide_at = now, 1300, now + 100
            self.bullets.append(child)

    def visible_effects(self):
        yield from self.effects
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
        for point, kind, target, box in sorted(contacts, key=lambda contact: math.dist(start, contact[0])):
            if kind in ('unit', 'crab') and getattr(bullet, 'shatters_ice', False):
                shatter_ice(self, kind, target, point)
            rifle_target_hp = target['hp'] if kind == 'unit' and bullet.weapon_name == 'rifle' else None
            self.apply_shot_hit(kind, target, box, point, bullet.damage, bullet.color, bullet.character)
            if rifle_target_hp is not None and target['hp'] < rifle_target_hp:
                tactical.suppress(self.encounter, target, point)
            if (bullet.weapon_name == 'sniper' and not bullet.hit_targets and
                    not (getattr(bullet, 'sniper_missile', False) or getattr(bullet, 'sniper_submissile', False)) and
                    (kind == 'crab' or kind == 'unit' and target['kind'] != 'boss')):
                bullet.hit_targets.add(id(target))
                continue
            return point
        if ground is not None:
            self.encounter.effect('cover', ground, (204, 156, 116))
        return ground

    def apply_shot_hit(self, kind, target, box, point, damage, color, element):
        x, y = point
        point = (max(box.left, min(box.right - 1, x)), max(box.top, min(box.bottom - 1, y)))
        if kind == 'charge':
            tactical.trigger_charge(self, target)
        elif kind == 'unit':
            self.encounter.damage(target, damage, point, color, element)
        elif kind == 'crab':
            self.damage_crab(target, damage, point, color, element)
        elif kind == 'canister':
            self.encounter.damage_canister(target, damage)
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

    def damage_crab(self, crab, amount, point, color, element=None):
        if crab[1] <= 0:
            return
        crab[1] = max(0, crab[1] - amount)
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
            if key is None:
                key = characters[(characters.index(self.player.character) + 1) % len(characters)]
            if key in characters:
                self.player.character = key
        elif action in ('weapon', 'weapon_prev', 'weapon_next'):
            weapons = [weapon for weapon in config._WEAPON_KEYS_ORDERED if weapon in self.player.owned_weapons]
            if key is None:
                offset = -1 if action == 'weapon_prev' else 1
                key = weapons[(weapons.index(self.player.current_weapon) + offset) % len(weapons)]
            if key in weapons:
                self.player.current_weapon = key
        elif action == 'jump':
            self.jump_buffer = 6
        elif action == 'auto_fire':
            self.auto_fire = not self.auto_fire
        elif action in SKILLS:
            cast_skill(self, action)
