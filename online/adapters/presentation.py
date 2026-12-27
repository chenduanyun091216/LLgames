"""Display authoritative visual snapshots using the unchanged original pygame renderer."""
import pygame
from functools import lru_cache
from game_core import boss_hud, config, entities as E
from game_core.bosses import special as S, orochi as O
from game_core.bosses import whale_scene
from game_core.background import make_background
from game_core.controls import weapon_cycle_target
from game_core.sounds import play_sound, start_music, advance_music
from game_core.game import Game, GameState
from game_core.render import RenderSurface
from game_core.asset_loader import scale_surface_cached
from game_core.bosses.skills import BossSignature
from game_core.sprites import (make_player_surface, make_fire_player_surface,
    make_ice_player_surface, make_water_player_surface, make_radiation_player_surface)
from online.shared.world import WORLD_SIZES, configure_world
from .snapshot import SCHEMA, CLASSES, COLLECTIONS, GAME_FIELDS, DATA_KEYS, DEFINITION_KEYS

_VISUAL_FIELDS = {name: frozenset(fields) for name, fields in SCHEMA.items()}


def _restore_value(v, live):
    # A recursive local closure retains the whole visual frame until cyclic GC.
    if isinstance(v,dict):
        if len(v) == 1 and 'ref' in v: return live[v['ref']]
        if not DATA_KEYS.issuperset(v): raise ValueError('Unknown data field')
        return {k:_restore_value(item, live) for k,item in v.items()}
    if isinstance(v,list): return [_restore_value(item, live) for item in v]
    if v is None or type(v) in (bool,str,int,float): return v
    raise ValueError('Non-JSON visual value')

@lru_cache(maxsize=2)
def _orochi_fire_art(gold):
    # Rebuild the two original resource variants once, never once per frame.
    art = O._load_art('bosses/orochi/effects/orochi_fireball.png')
    if art is not None and gold:
        return O._gold_fireball(art)
    return art

class _View(Game):
    online_view = True
    reviving_slots = frozenset()
    pause_combat_stats = None

    @property
    def players(self):
        players = getattr(self, 'all_players', (self.player,))
        return [p for p in players if getattr(p,'alive',True)] or list(players)
    def _players_to_draw(self):
        return [p for p in getattr(self, 'all_players', self.players)
                if (getattr(p, 'alive', True) or p.character in config.CHARACTER_DEFS
                    or self._player_is_reviving(p))] or self.players

    def _player_is_reviving(self, player):
        return getattr(player, 'slot', None) in self.reviving_slots

    def _player_downed_age(self, player, now):
        if getattr(player, 'alive', True):
            return None
        return 360 if player.animation_hit_at is None else now - player.animation_hit_at
    def _draw_hud(self): pass
    def _draw_player_label(self, player, label):
        super()._draw_player_label(player, 'P' + str(getattr(player,'slot',1)))
    def _draw_invincible_shield(self, player):
        before = self.player_invincible_until
        self.player_invincible_until = getattr(player,'invincible_until',before)
        super()._draw_invincible_shield(player)
        self.player_invincible_until = before

class _IntegratedView(_View):
    world_scrims = None
    project_boss_arena = False
    supports_weapon_cycle = False

    @property
    def hud_top_inset(self):
        return super().hud_top_inset + boss_hud.HEIGHT

    def _draw_scrim(self, alpha, color=(2, 16, 25)):
        if self.world_scrims is not None:
            self.world_scrims.append((alpha, color))
        else:
            super()._draw_scrim(alpha, color)

    def _draw_salvage_labels(self, now):
        # The fitted room can be offset inside the local viewport.
        if self.salvage['result'] != 'pearls':
            super()._draw_salvage_labels(now)

    def draw_local_hud(self, fps=None):
        super(_View, self)._draw_hud()
        if self.boss:
            self._draw_boss_hud()
        if self.state in (GameState.PLAYING, GameState.BOSS_FIGHT):
            self.mobile_controls.draw(config.SCR, self)
            if fps is None:
                fps = round(self.clock.get_fps())
            self._draw_text_fit(f'FPS {fps or "--"}', self.font_tiny, (180, 220, 232),
                                self.hud_fps_rect, align='right')
        if self.salvage and self.salvage['result'] == 'pearls':
            super()._draw_salvage_labels(config.game_ticks())

    def draw_local_overlay(self, player):
        if self.state in (GameState.PAUSED, GameState.PAID_REVIVE):
            self._draw_pause_overlay(shade=82 if self.state == GameState.PAUSED else 145)
        elif self.state in (GameState.PLAYING, GameState.BOSS_FIGHT) and getattr(self, 'stats_peek', False):
            self._draw_pause_overlay(shade=90, peek=True)
        elif self.state == GameState.SHOP:
            self._draw_shop_overlay()
        elif self.state == GameState.INFINITE_CONTINUE:
            self._draw_infinite_continue()
        elif self.state == GameState.INFINITE_COUNTDOWN:
            self.infinite_countdown_end = pygame.time.get_ticks() + player['continue_ms']
            self._draw_infinite_countdown()
        elif self.state == GameState.GAME_OVER:
            self._draw_game_over(active_match=self.match_active)
        elif self.state == GameState.VICTORY:
            self._draw_victory()

    def _handle_hud_click(self, position):
        left, health, right = self._hud_controls()
        if left.collidepoint(position) or right.collidepoint(position):
            self.lan.message('仅开局可选关')
            return True
        if health.collidepoint(position):
            if self.infinite_mode:
                self.lan.send('rage')
            return True
        return False

    def _buy_or_equip_shop_item(self, category, key):
        if category == 'character' and key == 'fisher':
            self.lan.send(category, key)
            return
        self.shop_category = category
        if category == 'character':
            self.shop_character = key
        else:
            self.shop_weapon = key
        self.lan.send(category, key)

    def _open_shop(self):
        self.lan.send('shop_open')

    def _close_shop(self):
        self.lan.send('shop_close')

    def _paid_revive(self):
        self.lan.send('revive')

    def _show_infinite_continue(self):
        super()._show_infinite_continue()
        self._infinite_continue_sent_at = None

    def _continue_infinite(self):
        now = pygame.time.get_ticks()
        # Retry an interrupted request while waiting for the host to show us alive.
        if self._infinite_continue_sent_at is None or now - self._infinite_continue_sent_at >= 500:
            self._exit_hold = None
            self.infinite_continue_end = now
            self._infinite_continue_sent_at = now
            self.lan.send('continue')

    def _end_infinite_game(self):
        self.lan.leave()

    def _upgrade_weapon(self, key):
        self.shop_category, self.shop_weapon = 'weapon', key
        self.lan.send('upgrade', key)

    def _upgrade_damage(self):
        self.lan.send('upgrade', 'damage')

    def _upgrade_character(self, key):
        self.shop_category, self.shop_character = 'character', key
        self.lan.send('upgrade', key)

    def _add_shortcut_gold(self):
        self.lan.send('add_gold')

    def _handle_mobile_action(self, action):
        if action == 'pause':
            self.lan.send('pause')
        elif action.startswith(('weapon:', 'character:')):
            category, key = action.split(':', 1)
            self.lan.send(category, key)
        elif action in ('skill1', 'skill2', 'laser', 'dart'):
            self.lan.send(action)
        elif action == 'auto_fire':
            self.mobile_controls.auto_fire = not self.mobile_controls.auto_fire
        elif action == 'shop':
            self._open_shop()

    def _cycle_local_weapon(self, direction):
        if self.supports_weapon_cycle:
            self.lan.send('weapon_prev' if direction < 0 else 'weapon_next')
            return
        occupied = {p.current_weapon for p in self.all_players if p is not self.player}
        occupied.discard('pistol')
        available = [key for key in self.player.owned_weapons if key not in occupied]
        target = weapon_cycle_target(self.player.current_weapon, available, direction)
        if target is not None:
            self.lan.send('weapon', target)

    def _resume_match(self):
        self.check_exit_hold(interrupted=True)
        self.lan.send('unpause')

    def _handle_click(self, pos):
        if self.state == GameState.PAUSED:
            resume, leave = self._choice_rects()
            if resume.collidepoint(pos):
                self._resume_match()
                return
            if leave.collidepoint(pos):
                return
        if self.state == GameState.GAME_OVER:
            if not self.match_active:
                retry, quit_rect = self._game_over_choice_rects()
                if retry.collidepoint(pos):
                    self.lan.send('restart')
                elif quit_rect.collidepoint(pos):
                    self.lan.leave()
            return
        super()._handle_click(pos)

    def handle_local_events(self, events, *, touch_active=None, interrupted=False):
        from game_core.game import RAGE_KEY, DESKTOP_HUD_KEYS, DESKTOP_BATTLE_KEYS, DESKTOP_WEAPON_KEYS
        if self.state == GameState.INFINITE_CONTINUE:
            self.handle_events(events)
            return
        if self.state == GameState.PAUSED:
            leave = self._choice_rects()[1]
            if self.handle_exit_holds(events, (leave, (pygame.K_n,)), touch_active=touch_active,
                                      interrupted=interrupted) is not None:
                self.lan.leave()
                return
        elif self.state == GameState.GAME_OVER and self.match_active:
            retry, leave = self._game_over_choice_rects()
            completed = self.handle_exit_holds(events, (retry, (pygame.K_RETURN, pygame.K_SPACE)),
                                               (leave, (pygame.K_n, pygame.K_ESCAPE)),
                                               touch_active=touch_active, interrupted=interrupted)
            if completed == retry:
                self.lan.send('restart')
                return
            if completed == leave:
                self.lan.leave()
                return
        else:
            self.check_exit_hold(interrupted=True)
        active = self.state in (GameState.PLAYING, GameState.BOSS_FIGHT)
        for event in events:
            if self.menu_game.exit_prompt is not None:
                break
            pos = None
            if event.type == pygame.FINGERDOWN:
                pos = self.mobile_controls.event_position(event)
            elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION) and not getattr(event, 'touch', False):
                pos = config.window_to_game(event.pos)
            clicked = event.type == pygame.FINGERDOWN or event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
            key = event.key if event.type == pygame.KEYDOWN else None
            if self._handle_gold_shortcut(event):
                continue
            if key == pygame.K_ESCAPE:
                if getattr(event, 'repeat', False):
                    continue
                if self.state == GameState.SHOP:
                    self._close_shop()
                elif self.state == GameState.PAUSED:
                    self._resume_match()
                elif active:
                    self.lan.send('pause')
                elif self.state == GameState.GAME_OVER and not self.match_active:
                    self.lan.leave()
                elif self.state == GameState.VICTORY:
                    self.lan.leave()
                continue
            if active:
                if key in DESKTOP_HUD_KEYS:
                    self.lan.message('仅开局可选关')
                    continue
                if key == RAGE_KEY:
                    if not self.infinite_mode or not getattr(event, 'repeat', False):
                        self.lan.send('rage')
                    continue
                if pos is not None and clicked and self._handle_hud_click(pos):
                    continue
                if event.type == pygame.MOUSEMOTION and pos is not None:
                    left, _, right = self._hud_controls()
                    if left.collidepoint(pos) or right.collidepoint(pos):
                        self.lan.message('仅开局可选关')
                if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                    action = self.mobile_controls.handle_touch(event, self)
                elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION) and not getattr(event, 'touch', False):
                    action = self.mobile_controls.handle_mouse(event, self)
                else:
                    key = self._battle_input_key(key)
                    action = next((name for name, binding in DESKTOP_BATTLE_KEYS.items() if key == binding), None)
                    if action is None:
                        for name in ('skill1', 'skill2', 'laser', 'dart'):
                            if key == self._key('p1_' + name):
                                action = name
                                break
                    for weapon, binding in DESKTOP_WEAPON_KEYS.items():
                        if key == binding:
                            action = 'weapon:' + weapon
                            break
                    for name in config.CHARACTER_DEFS:
                        if key == self._key('p1_char_' + name):
                            self.lan.send('character', name)
                            break
                    if (key in (self._key('p1_weapon_prev'), self._key('p1_weapon_next'))
                            and not getattr(event, 'repeat', False)):
                        self._cycle_local_weapon(-1 if key == self._key('p1_weapon_prev') else 1)
                if action:
                    self._handle_mobile_action(action)
            elif clicked and pos is not None:
                self._handle_click(pos)
            elif key is not None:
                if self.state == GameState.SHOP and key == pygame.K_0:
                    self._buy_or_equip_shop_item('character', 'fisher')
                elif self.state == GameState.PAUSED and not getattr(event, 'repeat', False):
                    if key in (pygame.K_RETURN, pygame.K_KP_ENTER, DESKTOP_BATTLE_KEYS['pause']):
                        self._resume_match()
                elif self.state == GameState.GAME_OVER:
                    if not self.match_active and not getattr(event, 'repeat', False):
                        if key == pygame.K_n:
                            self.lan.leave()
                        elif key in (pygame.K_RETURN, pygame.K_SPACE):
                            self.lan.send('restart')
                elif self.state == GameState.VICTORY and key in (pygame.K_RETURN, pygame.K_n):
                    self.lan.leave()
                else:
                    self._handle_keydown(event)


_ALLOWED_SOUNDS = frozenset((
    'shoot_pistol', 'shoot_rifle', 'shoot_shotgun', 'shoot_sniper', 'hit', 'boss_hit',
    'niu_shield_hit', 'niu_axe_impact', 'coin', 'buy', 'error', 'level_up', 'game_over',
    'boss_appear', 'fire_cast', 'ice_cast', 'player_hit', 'water_cast', 'grenade', 'lightning',
    'whale_call', 'orochi_thunder', 'storm', 'laser', 'laser_hit', 'dart_cast', 'dart_burst', 'kill',
))


class Presentation:
    def __init__(self, surface, *, integrated=False, **view_options):
        self.orientation = next((key for key, size in WORLD_SIZES.items()
                                 if size == surface.get_size()), None)
        if self.orientation is None:
            raise ValueError('Expected an authoritative room-sized logical surface')
        configure_world(self.orientation)
        config.SCR = surface
        self.surface = surface
        self.view = (_IntegratedView if integrated else _View)(scroll_campaign_backgrounds=True, **view_options)
        self.scene_state = self.view.state
        self.integrated = integrated
        if not integrated:
            self.view.mobile_controls.draw = lambda *args: None
        self.objects = {}
        self.time_ms = 0
        self.local_slot = 1
        self.match_id = None
        self._last_sound_id = -1
        self._music_boss = None
        self._background_level = None

    def _construct(self, record):
        name, f = record['type'], record['fields']
        if name not in CLASSES: raise ValueError('Unknown visual type')
        if name == 'Player': return E.Player()
        if name == 'Enemy': return E.Enemy(record['edef'])
        if issubclass(CLASSES[name], E.Boss):
            boss = CLASSES[name](record['bdef'], self.view.difficulty)
            boss.intro_until = 0
            return boss
        if name == 'BossSignature':
            # Data-only signature has no fonts/surfaces; only allowlisted fields applied below.
            return BossSignature.__new__(BossSignature)
        if name == 'Bullet': return E.Bullet(0,0,config.WEAPON_DEFS[f['weapon_name']],f['weapon_name'])
        if name == 'Coin': return E.Coin(0,0,1)
        if name == 'GiftBox': return E.GiftBox(0)
        if name == 'GiftBoat': return E.GiftBoat.__new__(E.GiftBoat)
        if name == 'Particle': return E.Particle(0,0,(255,255,255),0)
        if name == 'Explosion': return E.Explosion(0,0,count=0)
        if name in ('FireWall','IceFloor','MagneticStorm'): return CLASSES[name](0,0)
        if name == 'SkillProjectile': return E.SkillProjectile(0,0,0,0,f['ptype'])
        if name == 'Lightning': return E.Lightning(0,0,[],0)
        if name in ('RadiationLaser','SpinningDarts'): return CLASSES[name](self.view.player)
        if name in ('AbyssProjectile', 'TrenchSpire', 'TrenchBolt', 'ZongIcicle', 'OceanSkillShot', 'OceanHazard',
                    'Submarine', 'Torpedo', 'Sonar', 'DefeatBurst'):
            return CLASSES[name].__new__(CLASSES[name])
        if name == 'BossProjectile': return E.BossProjectile(0,0,0,0)
        if name == 'DragonFireball': return E.DragonFireball(0,0,0)
        if name == 'ReturningAxe':
            # Reference to the restored boss is installed in the second pass.
            return S.ReturningAxe(self.view.boss or E.Boss(config.BOSS_DEFS[6], self.view.difficulty), 1, 0, False)
        if name == 'CrescentWave': return S.CrescentWave(0, 0)
        if name in ('ZongBomb', 'ZongFireball'): return CLASSES[name](0, 0, 0, 0)
        if name == 'ZongReflectBullet': return S.ZongReflectBullet(0, 0)
        if name == 'NiuShieldShard': return S.NiuShieldShard(0, 0, f['index'], f['width'])
        if name == 'NiuFanBullet': return S.NiuFanBullet(0, 0, 0, False)
        if name == 'OrochiFireball': return O.OrochiFireball(0, 0, f['color'], None)
        if name == 'OrochiSideOrb': return O.OrochiSideOrb(0, 0, 0, f['ice'])
        raise ValueError('Unsupported constructor')

    def apply(self, full_snapshot, local_slot=1):
        snap = full_snapshot.get('world',full_snapshot)
        orientation = full_snapshot.get('orientation', self.orientation)
        if orientation not in WORLD_SIZES:
            raise ValueError('Unknown room orientation')
        if tuple(full_snapshot.get('world_size', WORLD_SIZES[orientation])) != WORLD_SIZES[orientation]:
            raise ValueError('Room geometry does not match orientation')
        size = configure_world(orientation)
        if self.surface.get_size() != size:
            # The client may replace this with its SDL display surface before
            # apply; headless consumers still get a correctly sized renderer.
            self.surface = pygame.Surface(size, pygame.SRCALPHA if self.integrated else 0)
            self.objects.clear()
            self._background_level = None
            self.view.bg_transition_prev = None
        self.orientation = orientation
        config.SCR = self.surface
        match_id = full_snapshot.get('match_id')
        if match_id != self.match_id:
            self.objects.clear()
            self._last_sound_id = -1
            self._music_boss = None
            self.match_id = match_id
            self._background_level = None
            self.view.bg_transition_prev = None
            self.view.check_exit_hold(interrupted=True)
        difficulty = full_snapshot.get('difficulty','medium')
        self.view.difficulty = config.DIFFICULTY_PRESETS.get(difficulty,config.DIFFICULTY_PRESETS['medium'])
        self.view.damage_bonus_percent = full_snapshot.get('damage_bonus_percent', 0)
        self.view.submarine_purchases = full_snapshot.get('submarine_purchases', 0)
        if snap.get('version') != 1: raise ValueError('Unknown visual protocol')
        self.time_ms = snap['time_ms']
        config.campaign_time_ms = self.time_ms
        self.local_slot = local_slot
        records = snap['objects']
        if len(records) > 12000: raise ValueError('Too many visual records')
        live = {}
        for r in records:
            if r['type'] not in SCHEMA: raise ValueError('Unknown visual type')
            if not _VISUAL_FIELDS[r['type']].issuperset(r['fields']): raise ValueError('Unknown visual field')
            for attr in ('edef','bdef'):
                if any(k not in DEFINITION_KEYS for k in r.get(attr,{})): raise ValueError('Unknown definition field')
            old = self.objects.get(r['id'])
            if old is not None and type(old) is CLASSES[r['type']]:
                same_definition = (
                    ('edef' not in r or getattr(old, 'edef', None) == r['edef'])
                    and ('bdef' not in r or getattr(old, 'bdef', None) == r['bdef'])
                )
                live[r['id']] = old if same_definition else self._construct(r)
            else:
                live[r['id']] = self._construct(r)
        def value(v):
            return _restore_value(v, live)
        for r in records:
            obj = live[r['id']]
            old_character = getattr(obj,'character',None)
            # Full frames replace optional fields, rather than retaining a past
            # attack/clone phase when its authoritative attribute disappears.
            fields = r['fields']
            schema = _VISUAL_FIELDS[r['type']]
            if len(fields) != len(schema):
                for k in schema:
                    if k not in fields and hasattr(obj, k):
                        delattr(obj, k)
            for attr in ('edef', 'bdef'):
                if attr in r and getattr(obj, attr, None) != r[attr]:
                    setattr(obj, attr, value(r[attr]))
            for k,v in r['fields'].items(): setattr(obj,k,value(v))
            if r['type'] == 'BossSignature':
                # The second bite travels upward once the host selects its return target.
                obj.chasing_up = obj.chasing and getattr(obj, 'second_target_x', None) is not None
            if isinstance(obj,E.Boss) and 'intro_until' not in r['fields']:
                obj.intro_until=0
            if r['type']=='OrochiFireball':
                obj.art = _orochi_fire_art(tuple(obj.color) == O.OrochiBoss.FIRE_COLORS[1])
            if r['type']=='Enemy' and obj.is_zongzong:
                grow = obj.w / max(1, obj.base_w)
                size = tuple(max(1, round(v * obj.size_scale * grow)) for v in obj.base_surface_size)
                obj.surface = scale_surface_cached(obj.base_surface, size)
            if r['type']=='Player':
                asset = 'players/player1.png'
                if old_character != obj.character or obj.sprite_asset != asset:
                    factories = {'fire':make_fire_player_surface,'ice':make_ice_player_surface,
                                 'water':make_water_player_surface,'radiation':make_radiation_player_surface}
                    obj.surface = factories[obj.character]() if obj.character in factories else make_player_surface(asset)
                    obj.sprite_asset = asset
                    obj.breath_base = None
        previous_background = None
        game_fields = snap['game']
        self.view.salvage = value(snap.get('salvage'))
        self.view.submarine = value(snap.get('submarine'))
        level = game_fields.get('infinite_background_level' if game_fields.get('infinite_mode') else 'current_level')
        if (self._background_level is not None and level != self._background_level
                and self.time_ms < game_fields.get('bg_transition_until', 0)):
            previous = self.view.scrolling_background(self.view.bg.get_size())
            previous_background = (previous if previous is not None else make_background(self._background_level)).copy()
        self.objects = live
        for k in COLLECTIONS: setattr(self.view,k,[live[i] for i in snap['collections'].get(k,[])])
        for k,v in snap['game'].items():
            if k == 'gift_messages':
                continue  # Older hosts still send this retired field.
            if k not in GAME_FIELDS: raise ValueError('Unknown world field')
            converted = value(v)
            if k in ('water_heal_effects','muzzle_flashes'): converted = [tuple(row) for row in converted]
            setattr(self.view,k,converted)
        player_states = {p['slot']: p for p in full_snapshot.get('players', ())}
        self.view.pause_combat_stats = full_snapshot.get('combat_stats')
        self.view.reviving_slots = {slot for slot, p in player_states.items()
                                   if self.view.infinite_mode and p.get('continue_ms')}
        for p in snap['players']:
            player = live[p['id']]
            player.slot = p['slot']
            player.alive = p['alive']
            player.revive_protection_until = player_states.get(player.slot, {}).get('revive_protection_until', 0)
        self.view.all_players = tuple(live[p['id']] for p in snap['players'])
        if self.view.all_players: self.view.player = next((p for p in self.view.all_players if getattr(p,'slot',1)==local_slot),self.view.all_players[0])
        self.view.boss = live.get(snap.get('boss'))
        if self.time_ms < snap['game'].get('level_transition_end', 0):
            self.scene_state = GameState.LEVEL_TRANSITION
        else:
            self.scene_state = GameState.BOSS_FIGHT if self.view.boss else GameState.PLAYING
        self.view.state = self.scene_state
        level = self.view.infinite_background_level if self.view.infinite_mode else self.view.current_level
        if level != self._background_level:
            if not self.integrated:
                self.view.bg = make_background(level)
            self.view.bg_transition_prev = previous_background if self.time_ms < self.view.bg_transition_until else None
            self._background_level = level
        music = (level, bool(self.view.boss), self.view.infinite_mode, self.view.infinite_music_variant)
        # The defeated boss disappears before the next level replaces the scene.
        if self.scene_state != GameState.LEVEL_TRANSITION and music != self._music_boss:
            if self.view.infinite_mode:
                start_music(level, boss=music[1], infinite=True, variant=music[3])
            else:
                start_music(level, boss=music[1])
            self._music_boss = music
        for event in full_snapshot.get('events',[]):
            ident = event.get('id')
            if type(ident) is not int or ident <= self._last_sound_id:
                continue
            self._last_sound_id = ident
            if event.get('type') == 'sound' and event.get('key') in _ALLOWED_SOUNDS:
                play_sound(event['key'])

    def draw(self, target=None, *, clear=True, ui_labels=None):
        configure_world(self.orientation)
        config.SCR = target if target is not None else self.surface
        config.campaign_time_ms = self.time_ms
        if self.integrated:
            controls = self.view.mobile_controls
            draw = controls.draw
            controls.draw = lambda *args: None
            self.scrims = []
            self.view.world_scrims = self.scrims
            previous_background = self.view.bg_transition_prev
            self.view.bg_transition_prev = None
            local_state = self.view.state
            exit_prompt = self.view.exit_prompt
            was_desktop = self.view.desktop_controls
            try:
                self.view.state = self.scene_state
                self.view.exit_prompt = None
                self.view.desktop_controls = False
                if clear:
                    (target.surface if target is not None else self.surface).fill((0, 0, 0, 0))
                self.view.draw(ui_labels, draw_background=False, draw_whale_motion=False)
            finally:
                controls.draw = draw
                self.view.world_scrims = None
                self.view.state = local_state
                self.view.exit_prompt = exit_prompt
                if self.time_ms < self.view.bg_transition_until:
                    self.view.bg_transition_prev = previous_background
                self.view.desktop_controls = was_desktop
        else:
            if target is not None and target.get_size() != self.surface.get_size():
                size = self.surface.get_size()
                rect = pygame.Rect((0, 0), size).fit(target.get_rect())
                background = self.view.scrolling_background(target.get_size(), room_size=size)
                if background is not None:
                    target.blit(background, (0, 0))
                    arena = self.view.boss_arena_rect(rect)
                    whale_scene.draw_motion(target.subsurface(arena), self.view.finale_whale, room_size=size)
                else:
                    target.fill(config.OCEAN_DEEP)
                config.SCR = RenderSurface(target, size, rect.size, rect.topleft)
                self.view.draw(draw_background=background is None, draw_whale_motion=False)
            else:
                self.view.draw()
            advance_music()
