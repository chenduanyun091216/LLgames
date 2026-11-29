"""Side-view harbor evacuation. Positions use feet-center world coordinates."""
import math

import pygame

from ... import config
from ...entities import Player
from .art import draw_scene
from .controls import AIM_LOCK, INTERACT, JUMP, KEYPAD_AIM, LOCK, SHOOT, SPACE, USE, bindings_for, command_for
from .encounter import Encounter, stage_layout
from .feedback import CombatFeedback
from .menu import overlay_layout, picker_layout
from .pose import GUN_ART, armed_pose, hand_position, muzzle_position
from .radiation import RADIATION_ACTIONS, RadiationSkills


SKILL_ELEMENTS = {
    'fire_wall': 'fire', 'fireball': 'fire', 'fire_rocket': 'fire',
    'ice_floor': 'ice', 'ice_ball': 'ice', 'lightning': 'radiation', 'magnetic_storm': 'radiation',
}


class RunGun:
    WIDTH, HEIGHT = 960, 540
    SHOT_RANGE = WIDTH * 2
    SHOT_SPEED_SCALE = 1.6
    STAGES = (
        ('港口货轮', 12000, (3000, 7800), (55, 95, 65), (28, 68, 85)),
        ('钻井平台', 14400, (4000, 9600), (80, 115, 55), (66, 72, 80)),
        ('海底隧道', 16800, (4800, 11200), (35, 90, 70), (24, 59, 72)),
    )

    def __init__(self, stage=0, *, practice=False, player=None, touch=False, controls=None, auto_fire=False):
        self.surface = pygame.Surface((self.WIDTH, self.HEIGHT))
        self.player = Player()
        if player is not None:
            self.player.current_weapon = player.current_weapon
            self.player.character = player.character
            self.player.weapon_upgrades = player.weapon_upgrades.copy()
        self.player.last_shot_time = -1000
        self.cast_ready = {}
        self.effects = []
        self.party=(self,)
        self.frozen = {}
        self.stage = stage
        self.practice = practice
        self.title, self.length, self.markers, gaps, self.sky = self.STAGES[stage]
        self.EXIT = self.length - 110
        self.platforms,self.props=stage_layout(stage,self.length)
        self.ramps=[(945,452,1175,400),(1510,465,1780,365)]
        for x in range(2470,self.length-1900,2560):
            self.ramps.append((x+520,474,x+805,373))
        self.on_ramp=False
        self.encounter=Encounter(self)
        self.combat_feedback = CombatFeedback()
        self.radiation = RadiationSkills(self)
        self.manual_aim=None
        self.touch_aim={}
        self.x, self.y = 85., 400.
        self.vx = self.vy = self.camera = self.accumulator = 0.
        self.tick = self.next_shot = self.safe_until = 0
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
            'shoot': (self.bindings['shoot'],), 'jump': (SPACE,), 'use': (INTERACT,), 'lock': AIM_LOCK,
        }
        self.bullets = []
        self.crabs = [[x, 2] for x in (330, 1150, 1660, 2160)]
        self.crabs.extend([x,2] for x in range(2650,self.length-550,770))
        self.state = 'playing'
        self.checkpoint = (85., 400.)
        self.touch = touch
        self.auto_fire = auto_fire
        self.ignore_platform = None
        self.retries = 2
        self.marker_index = 0
        self.objectives = [0,0]
        self.objective_ticks = 0
        self.total_ticks = 0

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

    def buttons(self):
        buttons = {name: pygame.Rect(x, 478, 68, 55) for name, x in
                [('left', 8), ('right', 80), ('down', 152), ('up', 224),
                 ('skill1',296), ('skill2',368), ('weapon',440), ('hero',512), ('use', 668), ('shoot', 740), ('jump', 812), ('pause', 884)]}
        if self.player.character == 'radiation':
            buttons.update(laser=pygame.Rect(296, 419, 68, 55), dart=pygame.Rect(368, 419, 68, 55))
        return buttons

    def start_stage(self, stage, *, practice=False):
        self.__init__(stage, practice=practice, player=self.player, touch=self.touch,
                      controls=self.controls, auto_fire=self.auto_fire)

    def frame(self, events, elapsed, suspended, font, target=None):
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
                    return False
                action, key = command_for(self.bindings, event.key, getattr(event, 'mod', 0))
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
                if fresh and (action == 'pause' or event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)):
                    if self.state in ('lost', 'won'):
                        self.choose_stage()
                        continue
                    self.state = 'playing' if self.state == 'paused' else 'paused'
                    self.reset_input()
                elif self.state == 'playing' and fresh and not suspended:
                    self.command(action, key)
                if event.key != SPACE or action == 'jump':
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
                                self.start_stage(i, practice=self.practice)
                                break
                    continue
                if self.state != 'playing':
                    _, left, right = overlay_layout(self.state)
                    if self.state in ('lost', 'won'):
                        if left.collidepoint(pos):
                            self.choose_stage()
                    elif self.state == 'paused':
                        if left.collidepoint(pos):
                            return False
                        if right.collidepoint(pos):
                            self.state = 'playing'
                    continue
                point = ((pos[0]-bounds.x)*960/bounds.w, (pos[1]-bounds.y)*540/bounds.h)
                for action, rect in self.buttons().items():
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
        return self.touch or self.auto_fire or self.pressed('shoot')

    def room_input(self):
        dx, dy = self.movement()
        held = (SHOOT * self.shooting() + LOCK * self.pressed('lock') + USE * self.pressed('use') +
                JUMP * self.pressed('jump'))
        return dx, dy, held, self.aim_override()

    def crab_rect(self, origin):
        if origin not in self.floor_at:
            self.floor_at[origin] = next(p.top for p in self.platforms if p.left <= origin < p.right)
        ground = self.floor_at[origin]
        return pygame.Rect(origin + round(44*math.sin(self.frozen.get(origin, (self.tick, 0))[0]/42+origin))-19, ground-25, 38, 25)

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
        self.tick += 1
        self.total_ticks += 1
        if not cooperative:self.encounter.advance([self])
        cargo = self.cargo()
        if self.support == len(self.platforms):
            self.x += cargo.x - previous_cargo.x
            self.y += cargo.y - previous_cargo.y
        dx, dy = self.movement()
        down, up = dy > 0, dy < 0
        duck = down and not dx
        if dx:
            self.facing = dx
        target = dx * (0 if self.pressed('lock') else 245)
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
            if down and self.support in (0, 1, 2, 3):
                self.ignore_platform = self.support
            else:
                self.vy = -590
                self.ignore_platform = None
            self.jump_buffer = self.coyote = 0
            self.grounded = False
        old_y = self.y
        if not self.pressed('jump'):
            self.vy = max(-310, self.vy)
        self.vy += 1550/60
        self.y += self.vy/60
        ladder=next(((x,y,h) for kind,x,y,w,h in self.props if kind=='ladder'
                     and x-10<=self.x<=x+w+10 and y-h-2<=old_y<=y+3),None)
        if ladder and (up or down) and not self.pressed('shoot'):
            _,bottom,height=ladder
            self.vy=0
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
            if not left<=self.x<=right or self.vy<0:continue
            height=low+(self.x-left)*(high-low)/(right-left)
            previous_height=low+(old_x-left)*(high-low)/(right-left)
            if (old_y<=previous_height+2 and self.y>=height) or (was_on_ramp and abs(self.y-height)<6):
                self.y,self.vy=height,0
                self.grounded=self.on_ramp=True
                break
        self.jump_buffer = max(0, self.jump_buffer-1)
        self.coyote = max(0, self.coyote-1)
        self.crouching = duck and self.grounded
        now = self.tick * 1000 // 60
        self.aim = aim_x, aim_y = self.aim_direction()
        if aim_x:
            self.facing = aim_x
        if self.shooting() and self.player.can_shoot(now):
            bearing = math.degrees(math.atan2(aim_x, -aim_y))
            pose = armed_pose(self.tick, self.crouching, abs(self.vx) > 5, self.grounded)
            feet = self.y - (1 if pose == 'run' else 0)
            hand = hand_position(self.x, feet, self.player.character, pose, self.facing)
            gun = GUN_ART[self.player.current_weapon]
            muzzle = muzzle_position(hand, gun, self.aim, self.facing)
            self.encounter.effect(f'shoot_{self.player.current_weapon}', muzzle)
            for shot in self.player.shoot(now):
                shot.angle += bearing
                shot.x, shot.y = muzzle
                shot.speed *= self.SHOT_SPEED_SCALE
                shot.damage = config.CAMPAIGN_BULLET_DAMAGE[shot.weapon_name]
                shot.spawn_time = now
                shot.max_lifetime = math.ceil(self.SHOT_RANGE * 1000 / (60 * shot.speed))
                self.bullets.append(shot)
        self.advance_effects()
        self.advance_bullets(now)
        self.radiation.step()
        height = 26 if self.crouching else 54
        body = pygame.Rect(self.x - 14, self.y - height, 28, height)
        fallen = self.y > 590
        if fallen or (self.tick >= self.safe_until and (self.encounter.strikes(body) or any(hp and abs(origin-self.x)<80 and self.crab_rect(origin).colliderect(body) for origin,hp in self.crabs))):
            self.hp -= 1
            self.encounter.effect('player_hit', body.center, (255, 100, 55))
            self.safe_until = self.tick+72
            if fallen:
                self.x,self.y = self.checkpoint
                self.vx=self.vy=0
                self.ignore_platform=None
            if self.hp <= 0:
                if cooperative:
                    self.state = 'down'
                    self.bullets.clear()
                elif self.retries:
                    self.retries -= 1
                    self.hp=3
                    self.x,self.y=self.checkpoint
                    self.vx=self.vy=0
                    self.bullets.clear()
                    self.ignore_platform=None
                else:
                    self.state='lost'
        if self.grounded and self.marker_index<len(self.markers) and self.x>=self.markers[self.marker_index]:
            self.checkpoint = (self.x,self.y)
            self.marker_index += 1
            self.hp=min(3,self.hp+1)
        self.camera = max(0, min(self.length - self.WIDTH, self.x - 345))
        interact = self.pressed('use')
        if self.stage==0 and abs(self.x-self.EXIT)<75 and interact:
            self.objective_ticks += 1
        if self.stage==1 and interact:
            for i in range(2):
                if abs(self.x-(self.EXIT-155+i*120))<45:
                    self.objectives[i]=min(24,self.objectives[i]+1)
        ready = (self.objective_ticks>=360 if self.stage==0 else
                 min(self.objectives)>=(24 if self.stage==1 else 10))
        if not self.encounter.boss["hp"] and ready and self.x >= self.EXIT and self.grounded and self.state == 'playing':
            if cooperative:
                self.at_exit = True
            elif self.practice or self.stage==2:
                self.state='won'
            else:
                total=self.total_ticks
                self.start_stage(self.stage + 1)
                self.total_ticks=total

    def advance_bullets(self, now):
        for bullet in self.bullets[:]:
            start = bullet.x, bullet.y
            bullet.update()
            end = bullet.x, bullet.y
            hit = self.bullet_hit(start, end, bullet)
            radius = bullet.radius
            if (hit or now - bullet.spawn_time >= bullet.max_lifetime or
                    not (-radius < bullet.x < self.length + radius and -radius < bullet.y < self.HEIGHT + radius)):
                self.bullets.remove(bullet)

    def bullet_targets(self, x):
        for wall in self.encounter.cover:
            yield 'cover', None, wall
        yield from self.enemy_targets(x, 115)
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
                    if (segment := box.inflate(diameter, diameter).clipline(start, end)))
        hit = min(contacts, key=lambda contact: math.dist(start, contact[0]), default=None)
        if hit is None:
            return False
        (x, y), kind, target, box = hit
        point = (max(box.left, min(box.right - 1, x)), max(box.top, min(box.bottom - 1, y)))
        color = config.WEAPON_DEFS[bullet.weapon_name].color
        if kind == 'unit':
            self.encounter.damage(target, bullet.damage, point, color, bullet.character)
        elif kind == 'crab':
            self.damage_crab(target, bullet.damage, point, color, bullet.character)
        elif kind == 'core':
            self.objectives[target] = min(10, self.objectives[target] + bullet.damage)
            self.encounter.effect('hit', point, color, element=bullet.character)
            if self.objectives[target] >= 10:
                self.encounter.effect('kill', box.center)
        else:
            self.encounter.effect('cover', point, (171, 133, 102))
        return True

    def damage_crab(self, crab, amount, point, color, element=None):
        crab[1] = max(0, crab[1] - amount)
        self.encounter.effect('hit', point, color, element=element)
        if not crab[1]:
            self.encounter.effect('kill', self.crab_rect(crab[0]).center,
                                  element='ice' if crab[0] in self.frozen else None)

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
        elif self.state == 'playing' and action in RADIATION_ACTIONS:
            self.radiation.cast(action)
        elif self.state == 'playing' and action in ('skill1', 'skill2'):
            character = config.CHARACTER_DEFS.get(self.player.character)
            if character:
                slot = 'K' if action == 'skill1' else 'L'
                skill = next(skill for skill in character.skills if skill.key_name == slot)
                kind, cooldown = skill.skill_type, skill.cooldown_ms
            elif action == 'skill1':
                kind, cooldown = 'fisher_grenade', 4000
            else:
                return
            if self.tick < self.cast_ready.get(kind, 0):
                return
            self.cast_ready[kind] = self.tick + math.ceil(cooldown * .06)
            self.player.animation_skill = kind
            self.player.animation_skill_at = self.tick * 1000 // 60
            if kind == 'water_heal':
                for ally in self.party:
                    if ally.state=='playing':ally.hp=min(3,ally.hp+1)
            elif kind == 'water_boost':
                for ally in self.party:
                    if ally.state=='playing':ally.player.apply_fire_speed_buff('water_boost_until',ally.tick*1000//60,6000)
            angles = {'fireball': (-32,-16,0,16,32), 'ice_balls': (-56,-40,-24,-8,8,24,40,56)}.get(kind,(0,))
            ax,ay=self.aim_direction()
            bearing=math.atan2(ay,ax)
            for angle in angles:
                effect = {'fisher_grenade':'grenade','ice_balls':'ice_ball'}.get(kind,kind)
                if kind=='fireball' and abs(angle)==16:
                    effect='fire_rocket'
                speed = {'grenade':6,'fireball':7,'fire_rocket':7,'ice_ball':6,'ice_floor':3.5}.get(effect,0)
                fx = self.x + (self.facing*95 if kind in ('magnetic_storm','fire_wall') else 0)
                self.effects.append([effect, fx, self.y-22, speed*math.cos(bearing+math.radians(angle)),
                                     speed*math.sin(bearing+math.radians(angle))-(2 if effect=="grenade" else 0), self.tick])

    def advance_effects(self):
        self.frozen = {k:v for k,v in self.frozen.items() if v[1]>self.tick}
        for effect in self.effects[:]:
            kind,x,y,dx,dy,start=effect
            age=self.tick-start
            if kind=='blast':
                if age>=14:self.effects.remove(effect)
                continue
            if kind=="grenade":effect[4]+=.11
            effect[1]+=dx
            effect[2]+=dy
            durations={'grenade':54,'fire_wall':150,'ice_floor':150,'magnetic_storm':180,
                       'water_heal':40,'water_boost':40,'lightning':18}
            expired=age>=durations.get(kind,150)
            radius={'grenade':65,'fire_wall':82,'ice_floor':65,'lightning':280,'magnetic_storm':125}.get(kind,20)
            if kind=='grenade':
                point=effect[1:3]
                ground=dy>=0 and any(p.left<=point[0]<p.right and y<=p.top<=point[1]+5 for p in self.platforms)
                impact=any(u['hp']>0 and self.encounter.box(u).inflate(8,8).collidepoint(point) for u in self.encounter.units)
                if not impact:impact=any(hp and abs(origin-point[0])<70 and self.crab_rect(origin).collidepoint(point) for origin,hp in self.crabs)
                if not (expired or ground or impact):continue
                expired=True
                self.effects.append(['blast',point[0],point[1],0,0,self.tick])
            if kind not in ('water_heal','water_boost'):
                element = SKILL_ELEMENTS.get(kind)
                color = config.CHARACTER_DEFS[element].color if element else (255, 175, 85)
                pulse=(age==1 if kind=='lightning' else age%30==0 if kind in ('fire_wall','magnetic_storm','ice_floor') else True)
                if pulse:
                    for u in self.encounter.units:
                        if u['hp']<=0 or abs(u['x']-effect[1])>radius+90:continue
                        rect=self.encounter.box(u)
                        near=(max(rect.left,min(effect[1],rect.right)),max(rect.top,min(effect[2],rect.bottom)))
                        if math.dist(near,effect[1:3])<=radius:
                            self.encounter.damage(u, config.SKILL_DAMAGE.get(kind, 1), near, color, element)
                            if kind in ('fire_rocket','fireball','ice_ball','grenade'):expired=True
                for crab in self.crabs:
                    if not crab[1] or abs(crab[0]-effect[1])>radius+65:
                        continue
                    rect=self.crab_rect(crab[0])
                    if math.dist(rect.center,effect[1:3])>radius:
                        continue
                    if kind=='ice_floor':
                        self.frozen.setdefault(crab[0], (self.tick,self.tick+120))
                    elif kind in ('fire_wall','magnetic_storm') and age%30:
                        continue
                    elif kind=='lightning' and age>1:
                        continue
                    else:
                        self.damage_crab(crab, config.SKILL_DAMAGE.get(kind, 1), rect.center, color, element)
                    if kind in ('fireball','fire_rocket','ice_ball','grenade'):
                        expired=True
            if expired:
                self.effects.remove(effect)
