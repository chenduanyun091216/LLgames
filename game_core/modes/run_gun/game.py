"""Side-view harbor evacuation. Positions use feet-center world coordinates."""
import math

import pygame

from ... import config
from ...entities import Bullet, Player
from .art import draw_scene
from .controls import (AIM_LOCK, INTERACT, JUMP, KEYPAD_AIM, LOCK, SHOOT, SKILLS, USE,
                       bindings_for, command_for, portrait_controls)
from .encounter import Encounter
from .feedback import CombatFeedback
from .menu import overlay_layout, picker_layout
from .mission import Evacuation
from .pose import GUN_ART, armed_pose, hand_position, muzzle_position
from .radiation import RadiationSkills
from .skills import CAST_POSE_MS, WATER_JUMP_MULTIPLIER, WATER_MOVE_MULTIPLIER, advance_effects, cast_skill
from .stage import CRABS, STAGES as STAGE_SPECS, stage_layout


class RunGun:
    WIDTH, HEIGHT = 960, 540
    SHOT_RANGE = {'pistol': WIDTH * 2, 'rifle': 1620, 'shotgun': 610, 'sniper': 2400}
    SHOT_SPEED_SCALE = 1.6
    MISSILE_COLOR = (113, 197, 255)
    MISSILE_SPEED = 11.2
    SUBMISSILE_SPREAD = (-48, 0, 48)
    STAGES = STAGE_SPECS

    def __init__(self, stage=0, *, practice=False, player=None, touch=False, controls=None, auto_fire=None):
        self.surface = pygame.Surface((self.WIDTH, self.HEIGHT))
        self.player = Player()
        if player is not None:
            self.player.current_weapon = player.current_weapon
            self.player.character = player.character
            self.player.weapon_upgrades = player.weapon_upgrades.copy()
        self.player.last_shot_time = -1000
        self.cast_ready = {}
        self.effects = []
        self.ice_wall_hits = set()
        self.party=(self,)
        self.stage = stage
        self.practice = practice
        self.title, self.length, self.markers = self.STAGES[stage]
        self.EXIT = self.length - 110
        self.platforms,self.props=stage_layout(stage,self.length)
        self.ramps = [(945, 452, 1175, 400), (1510, 465, 1780, 365),
                      (self.length - 1375, 474, self.length - 1090, 400)]
        self.on_ramp=False
        self.encounter=Encounter(self)
        self.mission = Evacuation(stage, self.EXIT)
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
        self.controls = controls if controls is not None else {}
        self.bindings = bindings_for(self.controls)
        self.held_keys = {
            'left': (self.bindings['left'], pygame.K_LEFT), 'right': (self.bindings['right'], pygame.K_RIGHT),
            'up': (self.bindings['up'], pygame.K_UP), 'down': (self.bindings['down'], pygame.K_DOWN),
            'shoot': (self.bindings['shoot'],), 'jump': (self.bindings['jump'],),
            'use': (INTERACT,), 'lock': AIM_LOCK,
        }
        self.bullets = []
        self.crabs = [[x, 2] for x in CRABS[stage]]
        self.state = 'playing'
        self.checkpoint = (85., 400.)
        self.touch = touch
        self.auto_fire = touch if auto_fire is None else auto_fire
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
        if self.stage==1:
            return pygame.Rect(874,333+round(62*math.sin(self.tick/60)),92,22)
        return pygame.Rect(845 + round(50 * math.sin(self.tick / 55)), 320, 90, 20)

    def reset_input(self):
        self.keys.clear()
        self.touches.clear()
        self.jump_buffer = 0
        self.manual_aim=None
        self.touch_aim.clear()

    def buttons(self, portrait=False):
        landscape = {
            'up': pygame.Rect(105, 413, 82, 48), 'left': pygame.Rect(14, 470, 82, 58),
            'down': pygame.Rect(105, 470, 82, 58), 'right': pygame.Rect(196, 470, 82, 58),
            'skill1': pygame.Rect(308, 469, 84, 58), 'skill2': pygame.Rect(401, 469, 84, 58),
            'weapon': pygame.Rect(500, 476, 75, 49), 'hero': pygame.Rect(585, 476, 75, 49),
            'use': pygame.Rect(824, 401, 112, 55), 'jump': pygame.Rect(709, 468, 102, 60),
            'shoot': pygame.Rect(824, 466, 112, 62), 'pause': pygame.Rect(253, 14, 46, 36),
            'auto_fire': pygame.Rect(687, 403, 122, 49),
        }
        tall = {
            'up': pygame.Rect(134, 578, 103, 86), 'left': pygame.Rect(18, 674, 105, 96),
            'down': pygame.Rect(134, 674, 103, 96), 'right': pygame.Rect(249, 674, 105, 96),
            'jump': pygame.Rect(578, 674, 158, 96), 'shoot': pygame.Rect(755, 674, 185, 96),
            'use': pygame.Rect(755, 578, 185, 86), 'auto_fire': pygame.Rect(578, 578, 158, 86),
            'skill1': pygame.Rect(18, 798, 153, 74), 'skill2': pygame.Rect(185, 798, 153, 74),
            'weapon': pygame.Rect(621, 798, 151, 74), 'hero': pygame.Rect(787, 798, 153, 74),
            'pause': pygame.Rect(785, -219, 139, 64),
        }
        buttons = tall if portrait else landscape
        if self.player.character is None:
            del buttons['skill2']
        return buttons

    def start_stage(self, stage, *, practice=False):
        self.__init__(stage, practice=practice, player=self.player, touch=self.touch,
                      controls=self.controls, auto_fire=self.auto_fire)

    def frame(self, events, elapsed, suspended, font, target=None, *, request_exit=None):
        canvas = config.SCR
        bounds = self.surface.get_rect().fit(canvas.get_rect())
        bounds.center = canvas.get_rect().center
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
                    if event.key in (*self.held_keys['up'], *self.held_keys['down']):
                        delta = -1 if event.key in self.held_keys['up'] else 1
                        self.selection = (self.selection + delta) % len(self.STAGES)
                    elif event.key in (*self.held_keys['left'], *self.held_keys['right']):
                        self.practice = not self.practice
                    elif event.key in (pygame.K_RETURN,pygame.K_KP_ENTER):
                        self.start_stage(self.selection, practice=self.practice)
                    elif fresh and action in ('hero', 'weapon', 'weapon_prev', 'weapon_next'):
                        self.command(action, key)
                    continue
                if fresh and self.state == 'paused' and event.key == pygame.K_n and request_exit is not None:
                    request_exit()
                    break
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
                    back, stages, _, (campaign, practice, start) = picker_layout()
                    if back.collidepoint(pos):
                        return False
                    if campaign.collidepoint(pos):
                        self.practice = False
                    elif practice.collidepoint(pos):
                        self.practice = True
                    elif start.collidepoint(pos):
                        self.start_stage(self.selection, practice=self.practice)
                    else:
                        for i, stage in enumerate(stages):
                            if stage.collidepoint(pos):
                                self.selection = i
                                break
                    continue
                if self.state != 'playing':
                    _, left, right = overlay_layout(self.state)
                    if self.state in ('lost', 'won'):
                        if left.collidepoint(pos):
                            self.choose_stage()
                    elif self.state == 'paused':
                        if left.collidepoint(pos):
                            if request_exit is not None:
                                request_exit()
                            break
                        if right.collidepoint(pos):
                            self.state = 'playing'
                    continue
                point = ((pos[0]-bounds.x)*960/bounds.w, (pos[1]-bounds.y)*540/bounds.h)
                if not self.touch:
                    continue
                portrait = portrait_controls(canvas.get_height(), bounds.h)
                for action, rect in self.buttons(portrait).items():
                    if rect.collidepoint(point):
                        self.touches[pointer] = action
                        if action=='shoot' and event.type==pygame.FINGERDOWN:
                            self.touch_aim[pointer]=(event.x,event.y)
                        self.command(action)
                        if action == 'pause':
                            self.state = 'paused'
                            self.reset_input()
                        break
            elif event.type == pygame.FINGERMOTION and event.finger_id in self.touch_aim:
                ox,oy=self.touch_aim[event.finger_id]
                v=pygame.Vector2((event.x-ox)*bounds.w,(event.y-oy)*bounds.h)
                if v.length()>8:
                    self.manual_aim=self.octant(v.x,v.y)
            elif event.type == pygame.FINGERUP:
                if self.touch_aim.pop(event.finger_id,None) is not None:self.manual_aim=None
                self.touches.pop(event.finger_id, None)
            elif event.type == pygame.MOUSEBUTTONUP:
                self.touches.pop('mouse', None)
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
                                  audible=not suspended and self.state != 'paused')
        if self.state != 'select':
            draw_scene(self, canvas if target is None else target)
        return True

    def choose_stage(self):
        self.selection = self.stage
        self.state = 'select'
        self.reset_input()

    def pressed(self, action):
        return action in self.touches.values() or not self.keys.isdisjoint(self.held_keys[action])

    def movement(self):
        return (int(self.pressed('right')) - int(self.pressed('left')),
                int(self.pressed('down')) - int(self.pressed('up')))

    def shooting(self):
        return self.auto_fire or self.pressed('shoot')

    def room_input(self):
        dx, dy = self.movement()
        held = (SHOOT * self.shooting() + LOCK * self.pressed('lock') + USE * self.pressed('use') +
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
        previous_cargo = self.cargo()
        self.total_ticks += 1
        if not cooperative:
            self.encounter.advance((self,))
        self.tick = self.encounter.clock
        now = self.tick * 1000 // 60
        boosted = now < self.player.water_boost_until
        jump_multiplier = WATER_JUMP_MULTIPLIER if boosted else 1.
        cargo = self.cargo()
        if self.support == len(self.platforms):
            self.x += cargo.x - previous_cargo.x
            self.y += cargo.y - previous_cargo.y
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
        if self.grounded:
            self.coyote = 6
        if self.jump_buffer and (self.grounded or self.coyote):
            if down and self.support is not None and any(
                    p.top > self.y + 12 and p.left <= self.x < p.right for p in self.platforms):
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
        ladder=next(((x,y,h) for kind,x,y,w,h in self.props if kind=='ladder'
                     and x-10<=self.x<=x+w+10 and y-h-2<=old_y<=y+3),None)
        if ladder and (up or down) and not self.pressed('shoot'):
            _,bottom,height=ladder
            self.vy=0
            if down and self.support is not None and old_y < bottom - 3:
                self.ignore_platform = self.support
            self.y=max(bottom-height,min(bottom,old_y+(int(down)-int(up))*2.8))
        self.support = None
        self.grounded = False
        for i, rect in enumerate([*self.platforms, cargo]):
            if i != self.ignore_platform and old_y <= rect.top <= self.y and self.x+14 > rect.left and self.x-14 < rect.right:
                self.y, self.vy = float(rect.top), 0.
                self.grounded, self.support = True, i
                self.ignore_platform = None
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
            pose = armed_pose(self.tick, self.crouching, abs(self.vx) > 5, self.grounded)
            feet = self.y - (1 if pose == 'run' else 0)
            hand = hand_position(self.x, feet, self.player.character, pose, self.facing)
            gun = GUN_ART[self.player.current_weapon]
            muzzle = muzzle_position(hand, gun, self.aim, self.facing)
            if laser_mode:
                laser_muzzle = muzzle
            else:
                bearing = math.degrees(math.atan2(aim_x, -aim_y))
                self.encounter.effect(f'shoot_{self.player.current_weapon}', muzzle)
                if self.player.current_weapon == 'sniper':
                    self.player.sniper_shots = (self.player.sniper_shots + 1) % config.SNIPER_MISSILE_INTERVAL
                for shot in self.player.shoot(now):
                    shot.angle += bearing
                    shot.x, shot.y = muzzle
                    shot.speed *= self.SHOT_SPEED_SCALE
                    shot.damage = config.CAMPAIGN_BULLET_DAMAGE[shot.weapon_name]
                    if shot.weapon_name == 'sniper' and self.player.sniper_shots == 0:
                        shot.sniper_missile = True
                        shot.speed, shot.radius, shot.color = self.MISSILE_SPEED, 12, self.MISSILE_COLOR
                        shot.damage = config.SNIPER_MISSILE_DAMAGE[0]
                    shot.spawn_time = now
                    shot.max_lifetime = math.ceil(self.SHOT_RANGE[shot.weapon_name] * 1000 / (60 * shot.speed))
                    self.bullets.append(shot)
        advance_effects(self)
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
        if self.practice or self.stage == 2:
            self.state = 'won'
            return
        total, score, secured = self.total_ticks, self.score, self.cargo_secured
        self.start_stage(self.stage + 1)
        self.total_ticks, self.score, self.cargo_secured = total, score, secured

    def clear_attacks(self):
        self.bullets.clear()
        self.effects.clear()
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

    def bullet_targets(self, x, reach=115):
        for wall in self.encounter.cover:
            yield 'cover', None, wall
        for canister in self.encounter.canisters:
            if canister[2] > 0 and abs(canister[0] - x) < reach:
                yield 'canister', canister, self.encounter.canister_box(canister)
        yield from self.enemy_targets(x, reach)
        if self.stage == 2:
            for i, health in enumerate(self.objectives):
                if health < 10:
                    yield 'core', i, self.core_rect(i)

    def enemy_targets(self, x, reach):
        for unit in self.encounter.units:
            if unit['hp'] > 0 and abs(unit['x'] - x) < reach:
                yield 'unit', unit, self.encounter.box(unit)
        for crab in self.crabs:
            if crab[1] and abs(crab[0] - x) < reach:
                yield 'crab', crab, self.crab_rect(crab[0]).inflate(10, 12).move(0, -3)

    def bullet_hit(self, start, end, bullet):
        diameter = 2 * round(bullet.radius * .65)
        contacts = ((segment[0], kind, target, box) for kind, target, box in self.bullet_targets(end[0])
                    if id(target) not in bullet.hit_targets and
                    (segment := box.inflate(diameter, diameter).clipline(start, end)))
        for point, kind, target, box in sorted(contacts, key=lambda contact: math.dist(start, contact[0])):
            self.apply_shot_hit(kind, target, box, point, bullet.damage, bullet.color, bullet.character)
            if (bullet.weapon_name == 'sniper' and not bullet.hit_targets and
                    not (getattr(bullet, 'sniper_missile', False) or getattr(bullet, 'sniper_submissile', False)) and
                    (kind == 'crab' or kind == 'unit' and target['kind'] != 'boss')):
                bullet.hit_targets.add(id(target))
                continue
            return point
        return None

    def apply_shot_hit(self, kind, target, box, point, damage, color, element):
        x, y = point
        point = (max(box.left, min(box.right - 1, x)), max(box.top, min(box.bottom - 1, y)))
        if kind == 'unit':
            self.encounter.damage(target, damage, point, color, element)
        elif kind == 'crab':
            self.damage_crab(target, damage, point, color, element)
        elif kind == 'canister':
            self.encounter.damage_canister(target, damage)
        elif kind == 'core':
            self.objectives[target] = min(10, self.objectives[target] + damage)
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

    def core_rect(self,i):
        return pygame.Rect(self.EXIT - 25, 260 + 100 * i, 50, 35)

    def command(self, action, key=None):
        if action == 'hero':
            characters = [None, *config._CHAR_KEYS_ORDERED]
            self.player.character = key or characters[(characters.index(self.player.character) + 1) % len(characters)]
        elif action in ('weapon', 'weapon_prev', 'weapon_next'):
            weapons = config._WEAPON_KEYS_ORDERED
            offset = -1 if action == 'weapon_prev' else 1
            self.player.current_weapon = key or weapons[(weapons.index(self.player.current_weapon) + offset) % len(weapons)]
        elif action == 'jump':
            self.jump_buffer = 6
        elif action == 'auto_fire':
            self.auto_fire = not self.auto_fire
        elif self.state == 'playing' and action in SKILLS:
            cast_skill(self, action)
