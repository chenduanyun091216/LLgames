"""Authority for a cooperative side-scrolling evacuation."""
import math

from ... import config
from ...combat_stats import CombatStats
from .boss_patterns import boss_arena_bounds, boss_arena_camera, boss_arena_locked
from .controls import AIM_LOCK, INTERACT, JUMP, LOCK, SHOOT, USE
from .game import RunGun
from .pose import aim_vector
from .mission import REVIVE_REACH
from .stage_mechanics import EXTRA_LIFE_SCORE, difficulty_spec


STARTER_ROLES = (None, 'water', 'ice', 'fire', 'radiation')


class RunGunRoom:
    def __init__(self, *, start_level=1, player_slots=(1, 2), **options):
        self.tick = 0
        self.epoch = 0
        self.departed = set()
        self.choice = False
        self.phase = 'playing'
        self.player_slots = player_slots
        self.difficulty = options.get('difficulty', 'medium')
        self.actors = []
        self._actors_by_slot = {}
        self.score = 0
        self.next_extra_life_score = EXTRA_LIFE_SCORE
        self.extra_life_until = 0
        self.retries = difficulty_spec(self.difficulty).retries
        self.combat_stats = CombatStats()
        self.cargo_secured = False
        initial_stage = max(0, min(len(RunGun.STAGES) - 1, int(start_level) - 1))
        self.start_stage(initial_stage)

    def start_stage(self, stage):
        self.stage = stage
        previous = self._actors_by_slot
        self.actors = []
        for slot in self.player_slots:
            player = previous[slot].player if slot in previous else None
            self.actors.append(RunGun(stage, player=player, auto_fire=False, slot=slot,
                                      combat_stats=self.combat_stats, combat_id=getattr(player, 'combat_id', None),
                                      difficulty=self.difficulty))
        self._actors_by_slot = dict(zip(self.player_slots, self.actors))
        lead = self.actors[0]
        for actor in self.actors[1:]:
            self._share_stage(actor, lead)
        equipped = []
        for actor in self.actors:
            if actor.slot not in self.departed:
                self._assign_loadout(actor, equipped)
                equipped.append(actor)
        self._sync_party()
        hp_mult = lead.encounter.hp_scale
        boss_mult = 1.0 + (max(1, len(self.party)) - 1) * 0.4
        for unit in lead.encounter.units:
            mult = boss_mult if unit['kind'] == 'boss' else hp_mult
            unit['hp'] = unit['max_hp'] = config.round_enemy_hp(unit['max_hp'] * mult)
        for crab in lead.crabs:
            crab[1] = config.round_enemy_hp(crab[1] * hp_mult)
        if len(self.party) > 2:
            for index, actor in enumerate(self.party):
                actor.x += index * 48
                actor.checkpoint = (actor.x, actor.y)
        self.retries = max(self.retries, difficulty_spec(self.difficulty).retries)
        self.rescue = dict.fromkeys(self.player_slots, 0)
        self.camera = 0
        self.epoch += 1

    @staticmethod
    def _share_stage(actor, lead):
        actor.crabs, actor.mission, actor.encounter = lead.crabs, lead.mission, lead.encounter
        actor.platforms = lead.platforms
        actor.player.owned_characters = lead.player.owned_characters
        actor.player.character_upgrades = lead.player.character_upgrades

    @staticmethod
    def _assign_loadout(actor, teammates):
        player = actor.player
        if 'pistol' not in player.owned_weapons:
            player.owned_weapons.insert(0, 'pistol')
        if player.current_weapon not in player.owned_weapons:
            player.current_weapon = 'pistol'
        # Co-op default: all players start as Fisher (None) with Pistol.
        if player.character is not None and player.character not in player.owned_characters:
            player.character = None

    def _sync_party(self):
        self.party = tuple(actor for slot, actor in self._actors_by_slot.items() if slot not in self.departed)
        self.actors[0].encounter.hp_scale = config.coop_enemy_hp_multiplier(max(1, len(self.party)))
        for actor in self.party:
            actor.party = self.party
            actor.consume_presses()

    def set_input(self, slot, dx, dy, shoot):
        self._actors_by_slot[slot].reset_input()

    def mode_input(self, slot, msg):
        if slot in self.departed:
            return
        actor = self._actors_by_slot[slot]
        if msg['type']=='mode_action':
            action = msg['action']
            key = msg.get('key')
            if key is not None and key not in (config.WEAPON_DEFS if action == 'weapon'
                                               else (*config.CHARACTER_DEFS, 'fisher')):
                return 'invalid_equipment'
            if self.choice and action in ('continue_solo','end_run'):
                self.choice = False
                if action=='end_run':
                    self.phase='lost'
            elif actor.state == 'playing':
                # Clients using the previous bindings still send these action names.
                if actor.player.character == 'radiation':
                    action = {'laser': 'skill1', 'dart': 'skill2'}.get(action, action)
                actor.command(action, key)
            return
        if self.phase != 'playing':
            return
        held = msg['held']
        bindings = actor.bindings
        previous = actor.keys
        actor.room_stride = abs(msg['x'])
        actor.keys = {key for active, key in (
            (msg['x'] < -.25, bindings['left']), (msg['x'] > .25, bindings['right']),
            (msg['y'] < -.25, bindings['up']), (msg['y'] > .25, bindings['down']),
            (held & SHOOT, bindings['shoot']), (held & LOCK, AIM_LOCK[0]),
            (held & USE, INTERACT), (held & JUMP, bindings['jump']),
        ) if active}
        actor.manual_aim = aim_vector(*msg['aim']) if msg.get('aim') else None
        # A release/heartbeat may arrive before the simulation consumes the press.
        for bit, name, binding in ((USE, 'use', INTERACT), (SHOOT, 'shoot', bindings['shoot'])):
            if held & bit and binding not in previous and actor.state == 'playing' and not self.choice:
                actor.pending_presses[name] = name
        if held & SHOOT and 'shoot' in actor.pending_presses:
            actor.pending_shot_aim = actor.aim_direction()

    def action(self,slot,action,key=None):
        return 'unsupported_action'

    def add_player(self, slot):
        lead = self.actors[0]
        previous = self._actors_by_slot.get(slot)
        teammate = max((actor for actor in self.party if actor is not previous),
                       key=lambda actor: (actor.state == 'playing', actor.marker_index, actor.x), default=None)
        if previous is not None:
            self.combat_stats.leave(previous.player)
        actor = RunGun(self.stage, player=previous.player if previous is not None else None, auto_fire=False,
                       slot=slot, combat_stats=self.combat_stats)
        if previous is not None:
            actor.support_ammo = previous.support_ammo
        self._share_stage(actor, lead)
        self._assign_loadout(actor, [ally for ally in self.party if ally is not previous])
        actor.tick = actor.encounter.clock
        actor.safe_until = actor.tick + 72
        if teammate is not None:
            actor.x, actor.y = teammate.x, teammate.y
            actor.grounded, actor.support, actor.on_ramp = teammate.grounded, teammate.support, teammate.on_ramp
            actor.climbing = teammate.climbing
            actor.checkpoint, actor.marker_index = teammate.checkpoint, teammate.marker_index
        self._actors_by_slot[slot] = actor
        self._actors_by_slot = dict(sorted(self._actors_by_slot.items()))
        self.player_slots = tuple(self._actors_by_slot)
        self.actors = list(self._actors_by_slot.values())
        self.departed.discard(slot)
        self.rescue[slot] = 0
        self._sync_party()
        self.choice = False
        self.epoch += 1

    def remove_player(self,slot):
        self.combat_stats.leave(self._actors_by_slot[slot].player)
        self._actors_by_slot[slot].reset_input()
        self.departed.add(slot)
        self._actors_by_slot[slot].clear_attacks()
        self._sync_party()
        self.choice = self.phase=='playing'
        self.epoch+=1

    def step(self):
        if self.phase!='playing' or self.choice:
            return
        self.tick+=1
        actors = self.party
        if not actors:
            self.phase = 'lost'
            return
        self._step_party(actors)
        for actor in actors:
            actor.consume_presses()

    def _step_party(self, actors):
        world, mission = actors[0].encounter, actors[0].mission
        previous_episode = mission.sortie.episode
        if mission.sortie.tick(actors):
            if (previous_episode is None) != (mission.sortie.episode is None):
                self.epoch += 1
                self.camera = actors[0].camera
                self.rescue = dict.fromkeys(self.player_slots, 0)
            return
        world.advance(actors)
        world.collect_pickups(actors)
        marker=max(a.marker_index for a in actors)
        for a in actors:
            if a.state=='playing':
                a.step(cooperative=True)
        alive=[a for a in actors if a.state=='playing']
        if not alive:
            if not self.retries:
                self.phase='lost'
                return
            self.retries-=1
            self.epoch+=1
            mission.reset_defense(world)
            if len(actors) == 1:
                # Single player inside a room follows the solo death rule: lose only equipped weapon & character.
                solo = actors[0]
                solo.tick = world.clock
                solo.lose_equipped_on_death()
                solo.respawn_with_rollback()
                solo.reset_input()
                solo.spawn_respawn_rifle()
            else:
                # Multi-player full-team wipe: lose ALL unlocked characters & weapons; everyone resets to Fisher + Pistol.
                actors[0].player.owned_characters.clear()
                actors[0].player.character_upgrades.clear()
                for a in actors:
                    a.tick = world.clock
                    a.player.character = None
                    a.reset_life_weapons()
                    a.restore_checkpoint()
                    a.reset_input()
                actors[0].spawn_respawn_rifle()
            return
        leader=max(alive,key=lambda a:a.marker_index)
        for slot, a in self._actors_by_slot.items():
            if slot in self.departed or a.state!='down':
                continue
            near=any(other.pressed('use') and math.hypot(a.x-other.x,a.y-other.y)<REVIVE_REACH for other in alive)
            self.rescue[slot] = self.rescue[slot] + 1 if near else 0
            if self.rescue[slot]>=72 or leader.marker_index>marker:
                if self.rescue[slot] < 72:
                    a.x, a.y = leader.x, leader.y
                a.tick = world.clock
                a.hp,a.state=1,'playing'
                a.safe_until=a.tick+72
                self.rescue[slot]=0
                world.effect('evac_objective', (a.x, a.y - 25), (133, 236, 200))
                a.spawn_respawn_rifle()
                alive.append(a)
        if boss_arena_locked(world):
            arena_left, arena_right = boss_arena_bounds(self.stage, leader.length, leader.EXIT, 960)
            for actor in alive:
                actor.x = max(arena_left, min(arena_right, actor.x))
            self.camera = boss_arena_camera(leader.length, 960)
        else:
            rear = min(a.x for a in alive)
            for actor in alive:
                actor.x = min(actor.x, rear + 720)
            self.camera = max(0, min(leader.length - 960, (rear + max(a.x for a in alive)) / 2 - 480))
        mission.advance(world, alive)
        self._sync_team_score_and_extra_lives(actors)
        if mission.ready(world) and all(a.in_evacuation_zone() for a in alive):
            self.cargo_secured = self.cargo_secured or mission.cargo
            self.score += 1000 + 500 * mission.cargo
            self._sync_team_score_and_extra_lives(alive)
            if self.stage == len(leader.STAGES) - 1:
                self.phase='won'
            else:
                self.start_stage(self.stage+1)

    def _sync_team_score_and_extra_lives(self, actors):
        for actor in actors:
            if actor.score:
                self.score += actor.score
                actor.score = 0
        gained = 0
        while self.score >= self.next_extra_life_score:
            self.next_extra_life_score += EXTRA_LIFE_SCORE
            self.retries += 1
            gained += 1
        if gained and actors:
            world = actors[0].encounter
            self.extra_life_until = max(self.extra_life_until, world.clock + 120)
            for actor in actors:
                if actor.state == 'playing':
                    world.effect('evac_objective', (actor.x, actor.y - 36), (255, 224, 108), heavy=True)

    def snapshot(self):
        players=[dict(slot=slot,x=a.x,y=a.y,hp=a.hp,alive=a.state=='playing',
                      character=a.player.character,weapon=a.player.current_weapon,
                      owned_weapons=a.player.owned_weapons.copy(),
                      weapon_upgrades=a.player.weapon_upgrades.copy(),
                      moving=abs(a.vx)>5,
                      cooldowns=a.cast_ready,aim=getattr(a,"aim",None),skill=a.player.animation_skill,cast=a.player.animation_skill_at,shot=a.player.last_shot_time,
                      facing=a.facing,crouching=getattr(a,'crouching',False),grounded=a.grounded,climbing=a.climbing,
                      boost=a.player.water_boost_until, guard=a.safe_until, rescue=self.rescue[slot], marker=a.marker_index,
                      support_ammo=a.support_ammo,
                      heavy_weapon=a.heavy_weapon, heavy_ammo=a.heavy_ammo,
                      air_buff=a.air_buff, air_buff_until=a.air_buff_until, air_shield=a.air_shield,
                      dodge_ticks=a.dodge_ticks, dodge_cd=a.dodge_cd, melee_ticks=a.melee_ticks,
                      mech_id=a.mech.id if a.mech is not None else None,
                      shield=(a.player.fire_shield_until, a.player.fire_shield_hits),
                      laser_until=a.radiation.laser_until, radiation=a.radiation.snapshot(), dart_charge=a.radiation.charge)
                 for slot,a in self._actors_by_slot.items() if slot not in self.departed]
        a=self.actors[0]
        bullets = [bullet for actor in self.actors for bullet in actor.bullets]
        # Keep the original snapshot rows readable by clients that are still open.
        rounds, missiles = [], []
        for index, bullet in enumerate(bullets):
            angle = math.radians(bullet.angle)
            rounds.append((bullet.x, bullet.y, math.sin(angle) * bullet.speed, -math.cos(angle) * bullet.speed,
                           bullet.weapon_name, bullet.damage))
            child = getattr(bullet, 'sniper_submissile', False)
            if child or getattr(bullet, 'sniper_missile', False):
                missiles.append((index, child, getattr(bullet, 'sniper_trail', ())[-8:]))
        return dict(tick=self.tick,phase=self.phase,players=players,combat_stats=self.combat_stats.snapshot(),world=dict(
            kind='run_gun',stage=self.stage,epoch=self.epoch,choice=self.choice,
            camera=self.camera,clock=a.encounter.clock,
            encounter=a.encounter.snapshot(self.camera),crabs=a.crabs,objectives=a.objectives,winch=a.mission.elapsed,
            winch_at=a.mission.winch_at,cargo=a.mission.cargo,cargo_secured=self.cargo_secured,score=self.score,
            retries=self.retries,
            extra_life_until=self.extra_life_until,
            operations=a.mission.operations.snapshot(),
            sortie=a.mission.sortie.snapshot(),
            crew_released=a.mission.crew_released, crew_recruits=a.mission.crew_recruits,
            weapon_collected=a.mission.weapon_collected.copy(),
            owned_characters=a.player.owned_characters.copy(), owned_weapons=a.player.owned_weapons.copy(),
            character_upgrades=a.player.character_upgrades.copy(),
            skill_nameplates=list(a.skill_nameplates),
            total_ticks=self.tick,
            effects=[*((kind, x - dx + self.camera, y, self.camera, dy, start)
                       if kind == 'airstrike_plane' else (kind, x, y, dx, dy, start)
                       for kind, x, y, dx, dy, start in a.encounter.skill_airstrike_effects()), *(e for actor in self.actors for e in actor.visible_effects())],
            bullets=rounds, bullet_styles=[(bullet.radius, bullet.color) for bullet in bullets],
            bullet_missiles=missiles,
            bullet_air_art=[(index, bullet.air_art) for index, bullet in enumerate(bullets)
                            if getattr(bullet, 'air_art', None)]))
