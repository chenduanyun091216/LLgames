"""
游戏主逻辑：GameState, Game 类——难度选择、关卡系统、Boss战、商店、UI。
P1: WASD移动 J射击 K/L技能 1-4切换角色 Q/E切换武器
P2: 方向键移动 小键盘1射击 小键盘2/3技能 小键盘Enter激光 小键盘+飞镖 小键盘7/8/9/4切换角色 小键盘5/6切换武器
"""
import math, random, pygame
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from . import bitmap_ui
from . import asset_loader, boss_hud, config, keycaps, menu_dialogs, menu_ui, salvage
from .render import Draw, RenderSurface, blit_effect, effect_layer, trim_transparent, scale_rect, scaled_surface
from .asset_loader import image_asset, scale_surface_cached
from .skill_art import skill_sprite, skill_strip
from .background import scrolling_background_art, trench_boss_art
from .combat_stats import CombatStats, attack_credit
from .config import (
    WEAPON_SWITCH_COOLDOWN,
    WHITE, GOLD_COLOR, OCEAN_BLUE, SAND_COLOR, PLAYER_HP_GREEN, HEALTH_RED, HEALTH_GREEN,
    make_font, WEAPON_DEFS, CHARACTER_DEFS, _WEAPON_KEYS_ORDERED, _CHAR_KEYS_ORDERED,
    NORMAL_ENEMIES, LARGE_ENEMIES, ENEMY_DEFS,
    DIFFICULTY_PRESETS, BOSS_DEFS, LEVEL_CONFIGS,
    get_level_enemy_defs,
)
from .controls import (CONTROL_DEFS, DEFAULT_CONTROLS, DESKTOP_BATTLE_KEYS,
                       DESKTOP_RADIATION_SHORTCUTS, DESKTOP_WEAPON_KEYS, key_name)
from .sprites import (
    _circle, _rect, _ellipse, _line, _polygon, _aaline,
    make_player_surface, make_fire_player_surface, make_ice_player_surface,
    make_water_player_surface, make_radiation_player_surface,
    make_weapon_icon, make_coin_surface,
)
from .mobile_controls import MobileControls
from .menu_style import GOLD, INK, MUTED, PAPER, SURFACE
from .ending import Ending
from .opening import CUTS as OPENING_CUTS, Opening
from .visuals import (blit_label, draw_electric_arc, draw_glow, draw_muzzle_flash, draw_player_impact,
                      draw_tidal_surge, draw_water_drift, draw_water_heal, panel_surface)
from .sounds import music_volume_percent, play_sound, set_music_volume_percent, start_music
from .entities import (
    Player, Enemy, Bullet, Coin, GiftBoat, Particle, Explosion, DefeatBurst,
    FireWall, IceFloor, SkillProjectile,
    MagneticStorm, RadiationLaser, Lightning, Boss, BossProjectile,
    SpinningDarts, DragonFireball, add_hit_effect, draw_ice_status,
)
from .bosses.skills import BOSS_COLORS, CRAB_BUBBLE_BURST_MS, CRAB_BUBBLE_COLORS, BossSignature, SIGNATURES, circle_hits_rect
from .bosses.orochi import OrochiBoss, OrochiSideOrb
from .bosses.abyss import AbyssProjectile, MechaLizardBoss, AncientWhaleBoss
from .bosses.leviathan import LeviathanBoss
from .bosses import whale_motion, whale_scene
from .bosses.trench import (ShieldfishBoss, TrenchBolt, TrenchSpire, cannon_shots, draw_cannon_charge,
                     draw_whale_cannon, enemy_shots as trench_enemy_shots, wave_key as trench_wave_key)
from .bosses.special import CrescentWave, NiuBoss, NiuShieldShard, ReturningAxe, ZongBomb, ZongBoss, ZongReflectBullet
from .character_fields import (FIELD_TIMER_SIZE, delay_boss_actions, draw_air_wave, draw_player_fields,
                               draw_player_fire_armor, draw_swift_tide, is_flying_enemy_shot)
from .nameplate_hud import draw_nameplate, record_nameplate
from . import minion_encounters, submarine
from .minion_warning_art import draw_leak_warning, draw_minion_link
from .ocean_skills import (OCEAN_BLIND_MS, OCEAN_GRIP_GRACE_MS, OCEAN_GRIP_MS, OceanSkillShot,
                           draw_legacy_minion_windups, draw_linked_needles, draw_ocean_blindness, draw_player_ocean_stain,
                           make_ocean_shots, ocean_skill_origin)

class GameState:
    DIFFICULTY_SELECT = 0; MENU = 1; PLAYING = 2; SHOP = 3
    BOSS_FIGHT = 4; LEVEL_TRANSITION = 5; GAME_OVER = 6; VICTORY = 7
    PAUSED = 8; CUSTOM_DIFFICULTY = 9; INFINITE_CONTINUE = 11
    INFINITE_COUNTDOWN = 12; KEY_SETTINGS = 13; PAID_REVIVE = 14; OPENING = 15; ENDING = 16
    INFINITE_REVIVING = 17


LEVEL_TITLE_DURATION_MS = 3000

# Representative enemies and accent colors for each campaign backdrop.
LEVEL_TITLE_ART = (
    (('lobster', 'goldfish', 'starfish'), (154, 255, 221)),
    (('crab', 'turtle', 'jellyfish'), (154, 229, 250)),
    (('octopus', 'puffer', 'cuttlefish'), (120, 215, 255)),
    (('shark', 'nudibranch', 'seahorse'), (255, 167, 179)),
    (('anglerfish', 'flounder', 'scallop'), (209, 183, 162)),
    (('shark', 'octopus', 'anglerfish'), (167, 237, 189)),
    (('crab_red', 'mantis_shrimp', 'puffer'), (255, 177, 119)),
    (('goldfish', 'octopus_pink', 'sea_cucumber'), (240, 214, 161)),
    (('mecha_crab', 'mecha_ray', 'mecha_jelly'), (255, 193, 129)),
    (('ancient_nautilus', 'ancient_turtle', 'ancient_ray'), (230, 209, 149)),
    (('trench_angler', 'trench_anomalocaris', 'trench_jelly'), (150, 226, 236)),
    (('jellyfish', 'cuttlefish', 'ancient_ray'), (255, 156, 120)),
)


def level_title_assets(level):
    enemies, _ = LEVEL_TITLE_ART[level - 1]
    info = LEVEL_CONFIGS[level - 1]
    boss = BOSS_DEFS[info['boss_idx']]
    art = boss.get('sprite_asset', f"bosses/{boss['key']}.png")
    return (*(f'enemies/enemy_{key}.png' for key in enemies),
            info.get('boss_art', art))


def level_title_image(filename, *, web):
    if web:
        preview = image_asset(asset_loader.level_title_preview_path(filename))
        if preview is not None:
            return preview
    return image_asset(filename)


TEMPLE_WORM = {'key': 'ancient_worm', 'name': '远古虫', 'is_large': False,
               'gold': 0, 'base_speed': 2.5, 'size': (42, 42),
               'sprite_asset': 'enemies/enemy_ancient_worm.png'}
TEMPLE_RIFT = {'key': 'ancient_rift', 'name': '裂隙之眼', 'is_large': False,
               'gold': 0, 'base_speed': 0, 'size': (378, 126),
               'sprite_asset': 'enemies/enemy_ancient_rift.png'}

CONTACT_DAMAGE_COOLDOWN = 1000
HIT_INVINCIBILITY_MS = 500
INVINCIBLE_BLINK_MS = 80
REVIVE_INVINCIBILITY_MS = 1500
INFINITE_CONTINUE_MS = 5000
INFINITE_REVIVE_MS = 1000
INFINITE_REVIVE_PROTECTION_MS = 1000
RAGE_DURATION_MS = 20000
INFINITE_RAGE_COOLDOWN_MS = 40000
WINDOW_INPUT_INTERRUPTED = (pygame.WINDOWFOCUSLOST, pygame.WINDOWHIDDEN, pygame.WINDOWMINIMIZED)
FISHER_GRENADE_COOLDOWN = 2000
FISHER_GRENADE_RADIUS = 90
GIFT_DROP_MIN_MS = 15000
GIFT_DROP_MAX_MS = 15000
GIFT_BUFF_MS = 10000
GIFT_LIGHTNING_DAMAGE = 5
BG_FADE_MS = 900
BOSS_CLEAR_DELAY_MS = 2000
LEVEL_FADE_MS = 450
BACKGROUND_SCROLL_TICKS = 40 * config.FPS
SHOP_KEYPAD_KEYS = (pygame.K_KP1, pygame.K_KP2, pygame.K_KP3, pygame.K_KP4,
                    pygame.K_KP5, pygame.K_KP6, pygame.K_KP7, pygame.K_KP8)
DESKTOP_HUD_KEYS = (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET)
RAGE_KEY = pygame.K_p
ACTOR_SCALE_MIN, ACTOR_SCALE_MAX, ACTOR_SCALE_STEP = 50, 150, 5


@dataclass(frozen=True)
class ExitHold:
    control: tuple[str, int]
    started_at: int
    button: pygame.Rect


class Game:
    _projected_field_badge_obstacles = None
    _status_badge_scale = 1
    project_boss_arena = False
    enemy_hp_mult = 1
    online_view = False
    presentation_scale = 1
    presentation_actor_scale = 1
    presentation_boss_scale = 1

    def __init__(self, *, desktop_controls=False, scroll_campaign_backgrounds=False, web=False,
                 mobile_web=False, campaign_ending=False):
        self.web = web
        self.mobile_web = mobile_web
        self.scroll_campaign_backgrounds = scroll_campaign_backgrounds
        self.desktop_controls = desktop_controls
        self.desktop_quality = 2
        self.campaign_ending = campaign_ending
        self.actor_scale_percent = 100
        self.on_return_home = None
        self.clock = pygame.time.Clock()
        self._ui_labels = None
        self._pixel_fonts = {}
        self._label_images = lru_cache(maxsize=512)(self._rasterize_label)
        self._ui_font_styles = {}
        self.font_large = self._ui_font(48, 'title')
        self.font_heading = self._ui_font(28, 'title')
        self.font_med = self._ui_font(28, 'bold')
        self.font_entrance = self._ui_font(25, 'bold')
        self.font_button = self._ui_font(20, 'bold')
        self.font_button_small = self._ui_font(16, 'bold')
        self.font_small = self._ui_font(20)
        self.font_tiny = self._ui_font(16)
        self.font_home_hint = self._ui_font(13)
        self.font_hold_hint = self._ui_font(11, 'medium')
        self.font_web_entry = self._ui_font(9, 'medium')
        self.font_countdown = self._ui_font(FIELD_TIMER_SIZE, 'number')
        self.font_number = self._ui_font(20, 'number')
        self.font_stat = self._ui_font(28, 'number')
        self.font_large_number = self._ui_font(48, 'number')
        if self.desktop_controls:
            self.font_skill_status = self.font_home_hint
        self.title_image = image_asset('ui/title.png')
        self.custom_fields = [
            ('spawn_interval_start', '初始刷怪间隔', 200, 4000, 100),
            ('spawn_interval_min', '最小刷怪间隔', 100, 2000, 50),
            ('spawn_decrease', '每次击杀加速', 0, 30, 1),
            ('enemy_speed_mult', '敌人速度倍率', 0.50, 3.00, 0.05),
            ('weapon_cost_mult', '武器价格倍率', 0.20, 3.00, 0.05),
            ('character_cost_mult', '角色价格倍率', 0.20, 3.00, 0.05),
            ('skill_cd_mult', '技能冷却倍率', 0.20, 3.00, 0.05),
            ('bullet_cost_rifle', '步枪每发金币', 0, 5, 1),
            ('bullet_cost_shotgun', '散弹枪每次射击金币', 0, 8, 1),
            ('bullet_cost_sniper', '狙击每发金币', 0, 8, 1),
            ('boss_hp_mult', 'Boss 血量倍率', 0.30, 4.00, 0.05),
            ('enemy_attack_interval_min', '小怪最短开火间隔', 1000, 10000, 250),
            ('enemy_attack_interval_max', '小怪最长开火间隔', 1500, 14000, 250),
            ('boss_attack_mult', 'Boss 攻击间隔倍率', 0.50, 2.50, 0.05),
            ('boss_homing_mult', 'Boss追击倍率', 0.50, 3.00, 0.05),
        ]
        self.controls = DEFAULT_CONTROLS.copy()
        self.setting_key_action = None
        self.mobile_controls = MobileControls()
        self._last_touch_event = -9999
        self.reset()

    def reset(self):
        if getattr(self, 'opening', None) is not None:
            self.opening.close()
        if getattr(self, 'ending', None) is not None:
            self.ending.close()
        self.opening = None
        self.ending = None
        self.state = GameState.MENU
        self.exit_prompt = None
        self.application_exiting = False
        self.selected_difficulty = 'easy'
        self.selected_level = 1
        self.shop_category = 'weapon'
        self.shop_weapon = 'pistol'
        self.shop_character = 'ice'
        self.shop_notice = ''
        self.background_scroll_ticks = 0
        self.mobile_controls.reset()
        self.mobile_controls.auto_fire = True
        self.difficulty = None
        self.infinite_mode = False
        self.selecting_infinite_mode = False
        self.infinite_boss_index = 0
        self.infinite_start_time = 0
        self.infinite_rage_ready_at = 0
        self.infinite_deaths = 0
        self.infinite_music_variant = 0
        self.infinite_background_level = 1
        self.temple_rifts_at = 0
        self.player_invincible_until = 0
        self.infinite_continue_end = None
        self._exit_hold = None
        self.infinite_countdown_end = 0
        self.infinite_resume_state = GameState.PLAYING
        self.player = Player()
        self._reset_combat_stats()
        self.damage_bonus_percent = 0
        self.submarine_purchases = 0
        self._clear_character_fields()
        self.player.x = config.battle_center_x() - 80
        self.player.surface = make_player_surface('players/player1.png')
        self.player.sprite_asset = 'players/player1.png'
        self.enemies = []; self.bullets = []; self.coins = []; self.particles = []
        self.gift_boxes = []
        self.submarine = None
        self.submarine_torpedoes = []
        self.submarine_sonars = []
        self.gift_boats = []
        self.salvage_at = None
        self.salvage = None
        self.explosions = []
        self.fire_walls = []; self.ice_floors = []; self.skill_projectiles = []
        self.magnetic_storms = []; self.radiation_lasers = []; self.lightnings = []
        self.radiation_lightning_bursts = []
        self.dart_shields = []
        self.laser_impacts = []; self.last_laser_hit_sound = -220; self.last_skill_hit_sound = -80
        self.water_heal_effects = []
        self.muzzle_flashes = []
        self.skill_flash = None
        self.boss = None; self.boss_projectiles = []
        self.finale_whale = None
        self.warned_boss_shots = []
        self.warned_boss_shots_at = 0
        self.enemy_projectiles = []
        self.current_level = 1; self.level_kills = 0; self.kill_count = 0; self.score = 0
        self.chapter = 1
        self.lives = 3
        self.revive_count = 0
        self._reset_campaign_totals(1)
        self.spawn_interval = 2000; self.min_spawn_interval = 800; self.spawn_decrease = 5
        self.last_spawn_time = 0; self.last_switch_time = -9999
        self.game_over_reason = ''
        self.level_checkpoint = None
        self.pause_prev_state = GameState.PLAYING
        self.shop_prev_state = GameState.PLAYING
        self.cursor_pos = (config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2)
        self.player_hp = 5; self.max_player_hp = 5
        self.player_hit_impact = None
        self.player_defeat_visual_at = None
        self.water_temp_hp_until = 0; self.water_passive_kills = 0
        self.leak_count = 0
        self.last_attack_gift = None
        self.level_spawn_count = 0
        self.trench_cannon_at = self.trench_cannon_side = 0
        self.large_enemy_slots = set()
        self.last_spawn_was_elite = False
        self.enemy_volley_times = []
        self.next_ocean_skill_at = 0
        self.gift_fire_until = 0; self.gift_ice_until = 0; self.gift_lightning_remaining = 0; self.gift_lightning_next = 0; self.gift_lightning_icon_until = 0
        self.rage_banner_until = 0; self.next_gift_time = 0
        self.level_transition_end = 0
        self.level_fade_in_until = 0
        self.victory_end = 0
        self.level_title_until = 0
        self.bg_transition_until = 0
        self.bg_transition_prev = None
        self.custom_values = self._difficulty_to_values(DIFFICULTY_PRESETS['medium'])
        self.custom_row = 0
        self.key_settings_row = 0
        self.bg = self._load_bg()
        self.weapon_icons = {k: make_weapon_icon(k) for k in WEAPON_DEFS}
        self.coin_surface = make_coin_surface()
        self.button_images = {}
        self.difficulty_card_images = {}
        self.level_enemy_defs = ENEMY_DEFS

    @property
    def bg(self):
        if self._bg is None:
            self._bg = self._load_bg()
        return self._bg

    @bg.setter
    def bg(self, image):
        self._bg = image

    def _load_bg(self):
        from .background import make_background
        level = self.infinite_background_level if self.infinite_mode else getattr(self, 'current_level', 1)
        if level == 12:
            return (whale_scene.background('intro', (config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
                    or make_background(level))
        desktop_4k = self.desktop_controls and asset_loader.pc_4k_assets
        if not self.online_view and (desktop_4k or (not self.infinite_mode and self._scrolls_background())):
            return make_background(level, art_size=config.VIEW_SIZE, scrolling=self._scrolls_background())
        return make_background(level)

    def _boss_starts_immediately(self):
        level = self.infinite_background_level if self.infinite_mode else self.current_level
        return LEVEL_CONFIGS[level - 1].get('boss_on_start', False)

    def _scrolls_background(self):
        return self.scroll_campaign_backgrounds and self.difficulty

    def trench_boss_background(self, size):
        return trench_boss_art(size) if isinstance(self.boss, ShieldfishBoss) else None

    def scrolling_background(self, size, *, room_size=None):
        level = self.infinite_background_level if self.infinite_mode else self.current_level
        if level == 12:
            whale = self.finale_whale
            now = config.game_ticks()
            return whale_scene.background(whale.phase if whale else 'intro', size, room_size=room_size,
                                          gate=whale.gate if whale else 0,
                                          swallow=whale.swallow_progress(now) if whale and whale.swallowing else 0.)
        boss_background = self.trench_boss_background(size)
        if boss_background is not None:
            return boss_background
        if self._scrolls_background():
            return scrolling_background_art(
                level, size, self.background_scroll_ticks / BACKGROUND_SCROLL_TICKS)
        return None

    def _player_visual_scale(self, player):
        mobile_scale = 1.18 if self.mobile_web and player.character in CHARACTER_DEFS else 1
        zoom = 1 if self.web or self.online_view else self.actor_scale_percent / 100
        return config.ACTOR_BASE_SCALE * zoom * mobile_scale

    def _combat_zoom(self):
        if not (self.web or self.online_view):
            return 1
        return self.presentation_scale * self.actor_scale_percent / 100

    def _combat_surface(self, anchor, *, actor=False, boss=False):
        scale = self._combat_zoom()
        if boss:
            scale *= self.presentation_boss_scale
        elif actor:
            scale *= self.presentation_actor_scale * whale_scene.actor_scale(self.finale_whale, config.game_ticks())
        return scaled_surface(config.SCR, anchor, scale)

    def _draw_combat_entity(self, entity):
        if not (self.web or self.online_view):
            entity.draw(config.SCR)
            return
        if isinstance(entity, (Lightning, Particle, SpinningDarts)):
            entity.draw(config.SCR, visual_scale=self._combat_zoom())
            return
        if hasattr(entity, 'x') and hasattr(entity, 'y'):
            anchor = entity.x, entity.y
        elif hasattr(entity, 'owner'):
            anchor = entity.owner.x, entity.owner.y
        else:
            anchor = entity.start_x, entity.start_y
        entity.draw(self._combat_surface(anchor))

    def fit_battlefield(self):
        config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT = self.mobile_controls.battlefield_bounds(self)

    def _horizontal_actor_scale(self, player):
        if (self.desktop_controls or self.web) and not self.online_view:
            return self._player_visual_scale(player) * self._combat_zoom()
        return None

    def _player_horizontal_limits(self, player):
        return player.horizontal_limits(self._horizontal_actor_scale(player))

    def _clamp_player_x(self, player):
        left, right = self._player_horizontal_limits(player)
        player.x = max(left, min(right, player.x))

    def _move_player(self, player, dx, dy):
        player.move(dx, dy, visual_scale=self._player_visual_scale(player),
                    horizontal_scale=self._horizontal_actor_scale(player))

    def resize_view(self, previous_area=None):
        self._pixel_fonts.clear()
        self._label_images.cache_clear()
        arena_changed = previous_area and previous_area != (
            config.GAME_AREA_LEFT, config.GAME_AREA_RIGHT, config.GAME_AREA_BOTTOM)
        if arena_changed and self.salvage is not None:
            salvage.place_targets(self.salvage, self.chapter if self.infinite_mode else self.current_level)
        if arena_changed:
            if self.submarine and self.submarine.pilot is None:
                self.submarine.x = config.battle_center_x()
                self.submarine.y = config.SCREEN_HEIGHT / 2
                self.submarine.boarding = None
            old_left, old_right, old_bottom = previous_area
            horizontal_scale = (config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT) / (old_right - old_left)
            vertical_scale = max(1, config.GAME_AREA_BOTTOM) / max(1, old_bottom)
            resized_entities = (self.coins, self.gift_boxes, self.submarine_torpedoes, self.submarine_sonars)
            if not self.infinite_mode:
                resized_entities += (self.players, self.enemies, self.bullets,
                                     self.enemy_projectiles, self.boss_projectiles)
            for entities in resized_entities:
                for entity in entities:
                    entity.x = config.GAME_AREA_LEFT + (entity.x - old_left) * horizontal_scale
                    entity.y *= vertical_scale
                    if isinstance(entity, Enemy):
                        entity.speed *= vertical_scale
                    elif isinstance(entity, submarine.Torpedo):
                        entity.trail = [
                            (round(config.GAME_AREA_LEFT + (x - old_left) * horizontal_scale),
                             round(y * vertical_scale)) for x, y in getattr(entity, 'trail', ())]
                    elif isinstance(entity, Player):
                        entity.geyser_lift_y *= vertical_scale
                        if entity.ocean_push:
                            dx, dy = entity.ocean_push
                            entity.ocean_push = dx * horizontal_scale, dy * vertical_scale

        self.bg_transition_prev = None
        self.bg_transition_until = 0
        self.bg = self._load_bg()
        size_scale = (config.MOBILE_LANDSCAPE_ENTITY_SCALE
                      if config.MOBILE_LANDSCAPE_VIEW else
                      config.MOBILE_PORTRAIT_ENTITY_SCALE)
        for player in self.players:
            self._clamp_player_x(player)
            player.y = max(80, min(player.bottom_limit(self._player_visual_scale(player)), player.y))
        player_bounds = self._player_horizontal_limits(self.player)
        left, right = player_bounds
        for drop in (*self.coins, *self.gift_boxes):
            drop.x = max(left, min(right, drop.x))
        for enemy in self.enemies:
            if arena_changed:
                self._interrupt_ocean_skill(enemy, config.game_ticks())
            if enemy.temple_kind == 'rift':
                self._size_temple_rift(enemy)
                low, high = self._temple_rift_y_range(enemy, enemy.temple_side or -1)
                enemy.y = max(low, min(high, enemy.y))
            else:
                enemy.set_size_scale(size_scale)
            left, right = enemy.horizontal_limits(player_bounds)
            enemy.x = max(left, min(right, enemy.x))
        if self.boss:
            if arena_changed and isinstance(self.boss, (MechaLizardBoss, AncientWhaleBoss, ShieldfishBoss)):
                # A telegraph belongs to the arena in which it was announced.
                # On solo rotation, cancel only these new attacks and give a
                # full recovery interval instead of stretching a live hitbox
                # onto the player. Online rooms never change layout mid-match.
                self.boss_projectiles[:] = [shot for shot in self.boss_projectiles
                                            if not isinstance(shot, (AbyssProjectile, TrenchSpire))]
                self.warned_boss_shots[:] = [shot for shot in self.warned_boss_shots
                                             if not isinstance(shot, (AbyssProjectile, TrenchSpire))]
                self.boss.last_attack_time = config.game_ticks()
                self.boss.current_skill = ''
                if isinstance(self.boss, ShieldfishBoss):
                    self.boss.skill_end_at = 0
            boss_scale = config.MOBILE_LANDSCAPE_BOSS_SCALE if config.MOBILE_LANDSCAPE_VIEW else size_scale
            if self.boss.signature:
                self.boss.signature.stop(self.boss)
                self.boss.signature = None
            self.boss.set_size_scale(boss_scale)
            boss_rect = self.boss.rect()
            left_extent = max(0, int(self.boss.x) - boss_rect.left)
            right_extent = max(0, boss_rect.right - int(self.boss.x))
            self.boss.x = max(config.GAME_AREA_LEFT + left_extent,
                              min(config.GAME_AREA_RIGHT - right_extent, self.boss.x))

    @property
    def players(self):
        return (self.player,)

    def _key(self, action):
        return self.controls.get(action, DEFAULT_CONTROLS[action])

    def _battle_input_key(self, key):
        action = DESKTOP_RADIATION_SHORTCUTS.get(key)
        if (action and self.desktop_controls and self.player.character == 'radiation'
                and all(key != self._key(binding) for binding in DEFAULT_CONTROLS)):
            return self._key(action)
        return key

    def _key_name(self, key):
        return key_name(key)

    def _control_name(self, action):
        return self._key_name(self._key(action))

    def _keycap_text(self, key):
        return {pygame.K_RETURN: 'Enter', pygame.K_ESCAPE: 'Esc',
                pygame.K_LEFT: '←', pygame.K_RIGHT: '→',
                pygame.K_UP: '↑', pygame.K_DOWN: '↓'}.get(key, pygame.key.name(key).upper())

    def desktop_button_key(self, action):
        group, _, item = action.partition(':')
        if group == 'weapon':
            return DESKTOP_WEAPON_KEYS[item]
        if group == 'character':
            return self._key(f'p1_char_{item}')
        return DESKTOP_BATTLE_KEYS[action]

    def _key_pressed(self, keys, action):
        key = self._key(action)
        return self._pressed_key(keys, key)

    def _pressed_key(self, keys, key):
        try:
            return keys[key]
        except (IndexError, KeyError):
            return False

    # ═══ Events ═══════════════════════════════════════════════════════════════
    def handle_events(self, events=None, *, touch_active=None, interrupted=False):
        if not self._uses_battlefield_view():
            return self._handle_events(events, touch_active=touch_active, interrupted=interrupted)
        scale, offset, insets = config.VIEW_SCALE, config.VIEW_OFFSET, config.WEB_SAFE_INSETS
        size = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
        viewport = self.boss_arena_rect(pygame.Rect(offset, [round(value * scale) for value in size]))
        config.VIEW_SCALE, config.VIEW_OFFSET = viewport.w / size[0], viewport.topleft
        config.WEB_SAFE_INSETS = insets[0], 0, insets[2], insets[3]
        try:
            return self._handle_events(events, touch_active=touch_active, interrupted=interrupted)
        finally:
            config.VIEW_SCALE, config.VIEW_OFFSET, config.WEB_SAFE_INSETS = scale, offset, insets

    def _handle_events(self, events=None, *, touch_active=None, interrupted=False):
        events = pygame.event.get() if events is None else tuple(events)
        if any(event.type == pygame.QUIT for event in events):
            self._close_cutscenes()
            return False
        if self.exit_prompt is not None:
            self.handle_exit_prompt(events, touch_active, interrupted=interrupted)
            return not self.application_exiting

        state = self.state
        if state == GameState.MENU:
            if self.handle_exit_holds(events, (self._mobile_menu_rects()['quit'], (pygame.K_ESCAPE,)),
                                      touch_active=touch_active, interrupted=interrupted) is not None:
                self._exit_application()
                return False
        elif state == GameState.PAUSED:
            if self.handle_exit_holds(events, (self._choice_rects()[1], (pygame.K_n,)),
                                      touch_active=touch_active, interrupted=interrupted) is not None:
                self.reset()
                return True

        if interrupted:
            self.stats_peek = False
        for event in events:
            if event.type in WINDOW_INPUT_INTERRUPTED:
                self.mobile_controls.reset()
                self._exit_hold = None
                self.stats_peek = False
                continue
            if event.type == pygame.KEYUP and event.key == pygame.K_TAB:
                self.stats_peek = False
                continue
            if self.state in (GameState.INFINITE_CONTINUE, GameState.PAID_REVIVE):
                self._handle_revive_choice(event)
                continue
            if self.state == GameState.INFINITE_REVIVING:
                continue
            if self.state in (GameState.OPENING, GameState.ENDING):
                if (event.type == pygame.KEYDOWN and event.key in
                        (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
                        or event.type == pygame.FINGERDOWN
                        or (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                            and not getattr(event, 'touch', False))):
                    if self.state == GameState.OPENING:
                        self._finish_opening()
                    else:
                        self.ending.skip()
                continue
            if self.web_level_intro_active() or self.campaign_boss_intro_active():
                continue
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.mobile_controls.release(-1)
            if not self.desktop_controls and event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                self._last_touch_event = pygame.time.get_ticks()
                if self.state in (GameState.PLAYING, GameState.BOSS_FIGHT):
                    if event.type == pygame.FINGERDOWN and self._handle_hud_click(self.mobile_controls.event_position(event)):
                        continue
                    action = self.mobile_controls.handle_touch(event, self)
                    if action:
                        self._handle_mobile_action(action)
                elif event.type == pygame.FINGERUP:
                    self.mobile_controls.release(event.finger_id)
                elif event.type == pygame.FINGERDOWN:
                    self._handle_click(self.mobile_controls.event_position(event))
                continue
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
                if getattr(event, 'touch', False) or pygame.time.get_ticks() - self._last_touch_event < 120:
                    continue
                if self.state in (GameState.PLAYING, GameState.BOSS_FIGHT):
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self._handle_hud_click(config.window_to_game(event.pos)):
                        continue
                    action = self.mobile_controls.handle_mouse(event, self)
                    if action:
                        self._handle_mobile_action(action)
                    if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                        continue
            if event.type == pygame.KEYDOWN:
                infinite = self.infinite_mode or self.selecting_infinite_mode
                level = (event.key - pygame.K_0 if pygame.K_1 <= event.key <= pygame.K_9
                         else {pygame.K_0: 12 if infinite else 10,
                               pygame.K_MINUS: 10 if infinite else 11,
                               pygame.K_RIGHTBRACKET: 11 if infinite else 12}.get(event.key, 0))
                jump_limit = len(config.INFINITE_BOSS_HP) if infinite else len(LEVEL_CONFIGS)
                shop_number = self.desktop_controls and self.state == GameState.SHOP and 1 <= level <= 8
                if 1 <= level <= jump_limit and event.mod & pygame.KMOD_SHIFT and not shop_number:
                    self._jump_to_level(level)
                    continue
                if self.setting_key_action:
                    if event.key != pygame.K_ESCAPE:
                        if self.desktop_controls and (
                                event.key in DESKTOP_BATTLE_KEYS.values() or
                                event.key in DESKTOP_WEAPON_KEYS.values() or
                                event.key in DESKTOP_HUD_KEYS or
                                event.key == RAGE_KEY or
                                any(event.key == self._key(action) for action in DEFAULT_CONTROLS
                                    if action != self.setting_key_action)):
                            continue
                        self.controls[self.setting_key_action] = event.key
                    self.setting_key_action = None
                    continue
                if event.key == pygame.K_ESCAPE:
                    if not getattr(event, 'repeat', False):
                        self._handle_escape()
                    continue
                self._handle_keydown(event)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self._handle_click(config.window_to_game(event.pos))
            if event.type == pygame.MOUSEMOTION:
                self.cursor_pos = config.window_to_game(event.pos)
        if state in (GameState.MENU, GameState.PAUSED) and self.state != state:
            self._exit_hold = None
        self.check_exit_hold(touch_active, interrupted=interrupted)
        return True

    def _handle_revive_choice(self, event):
        infinite = self.state == GameState.INFINITE_CONTINUE
        primary, end = menu_dialogs.results_actions(infinite=True) if infinite else self._choice_rects()
        can_end = (not infinite or self.infinite_continue_end is None
                   or pygame.time.get_ticks() < self.infinite_continue_end)
        if (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE
                and not getattr(event, 'repeat', False)):
            self._exit_hold = None
        position = self._handle_exit_hold(event, ((end, (pygame.K_n,)),), can_start=can_end)
        continue_keys = (pygame.K_y, pygame.K_RETURN, pygame.K_KP_ENTER)
        if infinite:
            continue_keys += (pygame.K_SPACE,)
        if ((position is not None and primary.collidepoint(position))
                or (event.type == pygame.KEYDOWN and event.key in continue_keys
                    and not getattr(event, 'repeat', False))):
            if infinite:
                self._continue_infinite()
            else:
                self._paid_revive()

    def _handle_exit_hold(self, event, buttons, *, can_start=True):
        kind = event.type
        if kind in (*WINDOW_INPUT_INTERRUPTED, pygame.WINDOWLEAVE, pygame.WINDOWSIZECHANGED, pygame.VIDEORESIZE):
            self._exit_hold = None
            return
        if kind in (pygame.KEYDOWN, pygame.KEYUP):
            control = ('key', event.key)
            if kind == pygame.KEYUP:
                self._release_exit_hold(control)
            elif can_start and not getattr(event, 'repeat', False):
                for button, keys in buttons:
                    if event.key in keys:
                        self._start_exit_hold(control, button)
                        break
            return

        if kind in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            self._last_touch_event = pygame.time.get_ticks()
            position = self.mobile_controls.event_position(event)
            control = ('finger', event.finger_id)
        elif kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP):
            if getattr(event, 'touch', False) or (kind != pygame.MOUSEMOTION and event.button != 1):
                return
            if kind == pygame.MOUSEBUTTONDOWN and pygame.time.get_ticks() - self._last_touch_event < 120:
                return
            position = self.cursor_pos = config.window_to_game(event.pos)
            control = ('mouse', 1)
        else:
            return

        if kind in (pygame.FINGERDOWN, pygame.MOUSEBUTTONDOWN):
            if can_start:
                for button, _ in buttons:
                    if button.collidepoint(position):
                        self._start_exit_hold(control, button)
                        break
            return position
        if (kind in (pygame.FINGERUP, pygame.MOUSEBUTTONUP)
                or self._exit_hold is not None and not self._exit_hold.button.collidepoint(position)):
            self._release_exit_hold(control)

    def _start_exit_hold(self, control, button):
        if self._exit_hold is None:
            self._exit_hold = ExitHold(control, pygame.time.get_ticks(), button)

    def _release_exit_hold(self, control):
        if self._exit_hold is not None and self._exit_hold.control == control:
            self._exit_hold = None

    def check_exit_hold(self, touch_active=None, *, interrupted=False):
        if self._exit_hold is not None:
            source, identifier = self._exit_hold.control
            if interrupted or (source == 'finger' and touch_active is not None and not touch_active(identifier)):
                self._exit_hold = None

    def exit_hold_progress(self, now, button=None):
        hold = self._exit_hold
        if hold is None or button is not None and hold.button != button:
            return None
        return min(1, (now - hold.started_at) / config.EXIT_HOLD_MS)

    def handle_exit_holds(self, events, *buttons, touch_active=None, interrupted=False):
        if self.exit_prompt is not None:
            return None
        if interrupted or (self._exit_hold is not None
                           and all(self._exit_hold.button != button for button, _ in buttons)):
            self._exit_hold = None
        if interrupted:
            return None
        for event in events:
            self._handle_exit_hold(event, buttons)
        self.check_exit_hold(touch_active)
        if self.exit_hold_progress(pygame.time.get_ticks()) == 1:
            button = self._exit_hold.button
            self._exit_hold = None
            return button
        return None

    def _update_infinite_continue(self, now):
        progress = self.exit_hold_progress(now)
        # A hold started before the deadline can finish even if the countdown has expired.
        if progress is not None:
            if progress >= 1:
                self._exit_hold = None
                self.infinite_continue_end = None
                self._end_infinite_game()
        elif self.infinite_continue_end is not None and now >= self.infinite_continue_end:
            self._continue_infinite()

    def _end_infinite_game(self):
        self.reset()

    def request_application_exit(self, message='确认后将关闭游戏。'):
        if not self.confirming_application_exit:
            self._exit_hold = None
            self.mobile_controls.reset()
            self.exit_prompt = message

    @property
    def confirming_application_exit(self):
        return self.exit_prompt is not None

    def _close_cutscenes(self):
        if self.opening is not None:
            self.opening.close()
        if self.ending is not None:
            self.ending.close()

    def _exit_application(self):
        self._close_cutscenes()
        self.application_exiting = True

    def dismiss_exit_prompt(self):
        self.exit_prompt = None
        self._exit_hold = None

    def handle_exit_prompt(self, events, touch_active=None, *, interrupted=False):
        if interrupted:
            self.check_exit_hold(interrupted=True)
            return
        _, (cancel, confirm) = menu_dialogs.exit_layout()
        for event in events:
            position = self._handle_exit_hold(event, ((confirm, (pygame.K_n,)),))
            if ((position is not None and cancel.collidepoint(position))
                    or (event.type == pygame.KEYDOWN and not getattr(event, 'repeat', False)
                        and event.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER))):
                self.dismiss_exit_prompt()
                return
        self.check_exit_hold(touch_active)
        if self.exit_hold_progress(pygame.time.get_ticks()) == 1:
            self.dismiss_exit_prompt()
            self._exit_application()

    def _hud_controls(self):
        width = 170 if config.MOBILE_LANDSCAPE_VIEW else 108
        health = pygame.Rect(0, config.SCREEN_HEIGHT - config.WEB_SAFE_INSETS[3] - 43, width, 28)
        health.centerx = config.battle_center_x() if config.MOBILE_LANDSCAPE_VIEW else config.SCREEN_WIDTH // 2 - 8
        return (pygame.Rect(health.left - 36, health.y, 32, health.h),
                health,
                pygame.Rect(health.right + 4, health.y, 32, health.h))

    def _handle_hud_click(self, position):
        left, health, right = self._hud_controls()
        if health.collidepoint(position):
            if self.infinite_mode:
                self._activate_rage()
            return True
        if not (left.collidepoint(position) or right.collidepoint(position)):
            return False
        delta = -1 if left.collidepoint(position) else 1
        current = self.chapter if self.infinite_mode else self.current_level
        target = max(1, current + delta) if self.infinite_mode else max(1, min(len(LEVEL_CONFIGS), current + delta))
        if target != current:
            if self.infinite_mode:
                now = config.game_ticks()
                self.level_transition_end = self.level_fade_in_until = 0
                self.chapter = target
                self.infinite_boss_index = target - 1
                self._set_infinite_background((target - 1) % len(config.INFINITE_BOSS_HP) + 1, now)
                self.boss = None
                self.boss_projectiles.clear(); self.enemy_projectiles.clear()
                self.enemies.clear(); self.bullets.clear()
                self.spawn_interval = self._infinite_spawn_interval()
                self.last_spawn_time = now + 1200 - self.spawn_interval
                self._start_infinite_chapter(now)
            else:
                self.state = GameState.PLAYING
                self._start_level(target)
        return True

    def _activate_rage(self):
        now = config.game_ticks()
        rage_until = now + RAGE_DURATION_MS
        if self.infinite_mode:
            if (self.state not in (GameState.PLAYING, GameState.BOSS_FIGHT)
                    or now < self.infinite_rage_ready_at or self._whale_transition_active()):
                return
            self.infinite_rage_ready_at = rage_until + INFINITE_RAGE_COOLDOWN_MS
        elif self.difficulty is DIFFICULTY_PRESETS['medium']:
            return
        for player in self.players:
            player.rage_until = rage_until
        self.rage_banner_until = now + 3000
        play_sound('level_up')

    def _add_shortcut_gold(self):
        self.player.gold += 100

    def _handle_gold_shortcut(self, event):
        if event.type != pygame.KEYDOWN or self.state not in (GameState.PLAYING, GameState.BOSS_FIGHT, GameState.SHOP):
            return False
        modifiers = getattr(event, 'mod', 0)
        if (event.key not in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS)
                or not modifiers & pygame.KMOD_SHIFT
                or modifiers & (pygame.KMOD_CTRL | pygame.KMOD_ALT | pygame.KMOD_GUI)):
            return False
        if not getattr(event, 'repeat', False) and not self._whale_transition_active():
            self._add_shortcut_gold()
        return True

    def _handle_mobile_action(self, action):
        if self._whale_transition_active() and action != 'pause':
            return
        if action == 'shop':
            self._open_shop()
        elif action == 'pause':
            if self.state == GameState.PAUSED:
                self._exit_hold = None
                self.state = self.pause_prev_state
            else:
                self.pause_prev_state = self.state
                self.state = GameState.PAUSED
        elif action.startswith('weapon:'):
            self.try_switch_weapon(action.split(':', 1)[1])
        elif action == 'auto_fire':
            self.mobile_controls.auto_fire = not self.mobile_controls.auto_fire
        elif action == 'skill1':
            self._handle_skill_key(self.player, self._key('p1_skill1'), self._key('p1_skill1'), self._key('p1_skill2'))
        elif action == 'skill2':
            self._handle_skill_key(self.player, self._key('p1_skill2'), self._key('p1_skill1'), self._key('p1_skill2'))
        elif action == 'laser':
            self._activate_radiation_laser(self.player)
        elif action == 'dart':
            self._activate_dart_shield(self.player)
        elif action.startswith('character:'):
            self.try_switch_character(action.split(':', 1)[1], self.player)

    def _handle_escape(self):
        if self.state == GameState.DIFFICULTY_SELECT:
            self.state = GameState.MENU
        elif self.state == GameState.PAUSED:
            self._handle_mobile_action('pause')
        elif self.state == GameState.KEY_SETTINGS:
            self.setting_key_action = None
            self.state = GameState.MENU
        elif self.state == GameState.CUSTOM_DIFFICULTY:
            self.state = GameState.MENU
        elif self.state == GameState.SHOP:
            self._close_shop()
        elif self.state in (GameState.PLAYING, GameState.BOSS_FIGHT, GameState.LEVEL_TRANSITION,
                            GameState.INFINITE_COUNTDOWN):
            self._handle_mobile_action('pause')
        elif self.state in (GameState.GAME_OVER, GameState.VICTORY):
            self.reset()

    def _handle_keydown(self, event):
        if self._handle_gold_shortcut(event):
            return
        s, k = self.state, event.key
        if k == RAGE_KEY and (
                (getattr(event, 'mod', 0) | pygame.key.get_mods()) & pygame.KMOD_CTRL
                or self.desktop_controls and s in (GameState.PLAYING, GameState.BOSS_FIGHT)):
            if not self.infinite_mode or not getattr(event, 'repeat', False):
                self._activate_rage()
            return
        if k == DESKTOP_BATTLE_KEYS['pause'] and s in (GameState.PLAYING, GameState.BOSS_FIGHT, GameState.PAUSED):
            if not getattr(event, 'repeat', False):
                self.stats_peek = False
                self._handle_mobile_action('pause')
            return
        if k == pygame.K_TAB and self.desktop_controls and s in (GameState.PLAYING, GameState.BOSS_FIGHT):
            self.stats_peek = True
            return
        if s == GameState.PAUSED:
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER) and not getattr(event, 'repeat', False):
                self._handle_mobile_action('pause')
            return
        if self.desktop_controls and s in (GameState.PLAYING, GameState.BOSS_FIGHT):
            if k in DESKTOP_HUD_KEYS:
                left, _, right = self._hud_controls()
                self._handle_hud_click((left if k == pygame.K_LEFTBRACKET else right).center)
                return
            if k == DESKTOP_BATTLE_KEYS['auto_fire']:
                self._handle_mobile_action('auto_fire')
                return
            for weapon, key in DESKTOP_WEAPON_KEYS.items():
                if k == key:
                    self._handle_mobile_action(f'weapon:{weapon}')
                    return
        if s == GameState.DIFFICULTY_SELECT:
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self._start_selected_campaign()
            elif k in (pygame.K_LEFT, pygame.K_a):
                self.selected_level = max(1, self.selected_level - 1)
            elif k in (pygame.K_RIGHT, pygame.K_d):
                self.selected_level = min(len(LEVEL_CONFIGS), self.selected_level + 1)
            elif k in (pygame.K_UP, pygame.K_w) and self.selected_level > 3:
                self.selected_level -= 3
            elif k in (pygame.K_DOWN, pygame.K_s) and self.selected_level + 3 <= len(LEVEL_CONFIGS):
                self.selected_level += 3
            elif self.on_return_home is not None:
                for action, _, shortcut in menu_ui.CAMPAIGN_OPTIONS:
                    if k == shortcut:
                        self._activate_campaign_option(action)
                        break
        elif s == GameState.CUSTOM_DIFFICULTY:
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE): self._select_campaign('custom')
            elif k in (pygame.K_UP, pygame.K_DOWN):
                self.custom_row = (self.custom_row + (1 if k == pygame.K_DOWN else -1)) % len(self.custom_fields)
            elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                self._change_custom_value(self.custom_fields[self.custom_row][0], -1 if k == pygame.K_LEFT else 1)
            elif k == pygame.K_r:
                self.custom_values = self._difficulty_to_values(DIFFICULTY_PRESETS['medium'])
        elif s == GameState.MENU:
            if getattr(event, 'repeat', False):
                return
            if not self.web and k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                k = pygame.K_1
            for action, _, shortcut in menu_ui.HOME_ACTIONS:
                if k == shortcut:
                    self._activate_home_action(action)
                    break
        elif s == GameState.KEY_SETTINGS:
            if k == pygame.K_r: self.controls = DEFAULT_CONTROLS.copy()
            elif k in (pygame.K_UP, pygame.K_DOWN):
                self.key_settings_row = (self.key_settings_row + (1 if k == pygame.K_DOWN else -1)) % len(CONTROL_DEFS)
            elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.setting_key_action = CONTROL_DEFS[self.key_settings_row][0]
        elif s == GameState.GAME_OVER:
            if getattr(event, 'repeat', False):
                return
            if k in (pygame.K_RETURN, pygame.K_SPACE): self._retry_level()
            elif k == pygame.K_n: self.reset()
        elif s in (GameState.PLAYING, GameState.BOSS_FIGHT):
            if self._whale_transition_active():
                return
            k = self._battle_input_key(k)
            if k == self._key('p1_weapon_prev'): self.cycle_weapon(self.player, -1)
            elif k == self._key('p1_weapon_next'): self.cycle_weapon(self.player, 1)
            elif k == self._key('p1_char_ice'): self.try_switch_character('ice', self.player)
            elif k == self._key('p1_char_water'): self.try_switch_character('water', self.player)
            elif k == self._key('p1_char_fire'): self.try_switch_character('fire', self.player)
            elif k == self._key('p1_char_radiation'): self.try_switch_character('radiation', self.player)
            elif k == self._key('p1_laser'): self._activate_radiation_laser(self.player)
            elif k == self._key('p1_dart'): self._activate_dart_shield(self.player)
            elif k == pygame.K_b: self._open_shop()
            self._handle_skill_key(self.player, k, self._key('p1_skill1'), self._key('p1_skill2'))
        elif s == GameState.SHOP:
            if self.desktop_controls and k in SHOP_KEYPAD_KEYS:
                k = pygame.K_1 + SHOP_KEYPAD_KEYS.index(k)
            upgrade = self.desktop_controls and event.mod & pygame.KMOD_SHIFT
            if k == pygame.K_b: self._close_shop()
            elif pygame.K_1 <= k <= pygame.K_4:
                weapon = _WEAPON_KEYS_ORDERED[k - pygame.K_1]
                if not upgrade:
                    self._buy_or_equip_shop_item('weapon', weapon)
                elif not getattr(event, 'repeat', False):
                    self._upgrade_weapon(weapon)
            elif pygame.K_5 <= k <= pygame.K_8:
                character = _CHAR_KEYS_ORDERED[k - pygame.K_5]
                if not upgrade:
                    self._buy_or_equip_shop_item('character', character)
                elif not getattr(event, 'repeat', False):
                    self._upgrade_character(character)
            elif self.desktop_controls and k == pygame.K_q and not getattr(event, 'repeat', False):
                self._upgrade_damage()
            elif self.desktop_controls and k == pygame.K_e and not getattr(event, 'repeat', False):
                self._buy_submarine()

    def _handle_click(self, pos):
        mx, my = pos; s = self.state
        if s == GameState.DIFFICULTY_SELECT: self._click_difficulty(mx, my)
        elif s == GameState.CUSTOM_DIFFICULTY: self._click_custom_difficulty(mx, my)
        elif s == GameState.MENU:
            for action, rect in self._mobile_menu_rects().items():
                if action != 'quit' and rect.collidepoint(pos):
                    self._activate_home_action(action)
                    break
        elif s == GameState.PLAYING: self.cursor_pos = (mx, my)
        elif s == GameState.SHOP: self._handle_shop_click(mx, my)
        elif s == GameState.PAUSED:
            resume, exit_run = self._choice_rects()
            if resume.collidepoint(pos):
                self._handle_mobile_action('pause')
            elif not exit_run.collidepoint(pos):
                self._handle_pause_settings(pos)
        elif s == GameState.PAID_REVIVE:
            revive, _ = self._choice_rects()
            if revive.collidepoint(pos): self._paid_revive()
        elif s == GameState.KEY_SETTINGS: self._handle_key_settings_click(mx, my)
        elif s == GameState.INFINITE_CONTINUE:
            resume, _ = menu_dialogs.results_actions(infinite=True)
            if resume.collidepoint(pos): self._continue_infinite()
        elif s == GameState.GAME_OVER:
            retry, home = self._game_over_choice_rects()
            if retry.collidepoint(pos): self._retry_level()
            elif home.collidepoint(pos): self.reset()

    def _click_difficulty(self, mx, my):
        rects = self._campaign_rects()
        for key, rect in rects.items():
            if key == 'detail' or not rect.collidepoint(mx, my):
                continue
            if key.startswith('level:'):
                self.selected_level = int(key.split(':', 1)[1])
            elif key == 'start':
                self._start_selected_campaign()
            elif key == 'home':
                self.state = GameState.MENU
            else:
                self._activate_campaign_option(key)
            return

    def _hit(self, mx, my, rx, ry, rw, rh):
        return rx <= mx <= rx+rw and ry <= my <= ry+rh

    # ═══ Game Flow ════════════════════════════════════════════════════════════
    def _activate_home_action(self, action):
        self._exit_hold = None
        if action == 'modes':
            from .arcade import RunGunMenu
            self.side_game = RunGunMenu(self)
        elif action == 'infinite':
            self._start_infinite_game()
        elif action == 'keys':
            self.state = GameState.KEY_SETTINGS
        elif action in DIFFICULTY_PRESETS:
            self._select_campaign(action)

    def _activate_campaign_option(self, action):
        if action == 'infinite':
            self._start_infinite_game()
        else:
            self.selected_difficulty = action

    def _select_campaign(self, difficulty):
        self.selected_difficulty = difficulty
        self.selected_level = 1
        self.state = GameState.DIFFICULTY_SELECT

    def _start_selected_campaign(self):
        if self.selected_difficulty == 'custom':
            self._start_custom_game()
        else:
            self._start_game(self.selected_difficulty, self.selected_level, keep_loadout=True, show_opening=True)

    def _start_game(self, diff_key, start_level=1, *, keep_loadout=False, show_opening=False):
        self.selecting_infinite_mode = False
        self.difficulty = DIFFICULTY_PRESETS[diff_key]
        self._begin_selected_run(start_level, keep_loadout=keep_loadout, show_opening=show_opening)

    def _start_custom_game(self):
        v = self.custom_values
        self.difficulty = config.DifficultyConfig(
            '自定义',
            int(v['spawn_interval_start']),
            int(v['spawn_interval_min']),
            int(v['spawn_decrease']),
            float(v['enemy_speed_mult']),
            float(v['weapon_cost_mult']),
            float(v['character_cost_mult']),
            float(v['skill_cd_mult']),
            int(v['bullet_cost_rifle']),
            int(v['bullet_cost_shotgun']),
            int(v['bullet_cost_sniper']),
            float(v['boss_hp_mult']),
            int(v['enemy_attack_interval_min']),
            int(v['enemy_attack_interval_max']),
            float(v['boss_attack_mult']),
            float(v['boss_homing_mult']),
        )
        self.selecting_infinite_mode = False
        self._begin_selected_run(self.selected_level, keep_loadout=True, show_opening=True)

    def _start_infinite_game(self):
        self.selecting_infinite_mode = True
        self.difficulty = DIFFICULTY_PRESETS['hard']
        self._begin_selected_run()

    def _begin_selected_run(self, start_level=1, *, keep_loadout=False, show_opening=False):
        if self.selecting_infinite_mode:
            self._begin_infinite_run()
        else:
            if show_opening and start_level == 1:
                try:
                    self.opening = Opening()
                except (OSError, pygame.error):
                    pass
                else:
                    self.opening_keep_loadout = keep_loadout
                    self.state = GameState.OPENING
                    return
            self._begin_run(start_level, keep_loadout=keep_loadout)

    def _finish_opening(self):
        self.opening.close()
        self.opening = None
        self._begin_run(1, keep_loadout=self.opening_keep_loadout)
        self.level_fade_in_until = self._level_title_ticks() + LEVEL_FADE_MS

    def draw_opening(self, target):
        try:
            self.opening.draw(target)
        except (OSError, pygame.error):
            self._finish_opening()

    def draw_ending(self, target):
        try:
            self.ending.draw(target)
        except (OSError, pygame.error):
            self.ending.close()
            self.ending = None
            self.state = GameState.VICTORY
            self.victory_end = config.game_ticks() + 4000

    def _draw_ending_results(self, target, seconds):
        screen, labels = config.SCR, self._ui_labels
        try:
            logical_size = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
            config.SCR = RenderSurface(target, logical_size, target.get_size(), (0, 0), desktop_ui=True)
            self._ui_labels = None
            self._draw_victory(seconds=seconds)
        finally:
            config.SCR, self._ui_labels = screen, labels

    def _jump_to_level(self, level):
        self.setting_key_action = None
        if self.infinite_mode or self.selecting_infinite_mode:
            self._begin_infinite_run(level)
            return
        if self.difficulty is None:
            self.difficulty = DIFFICULTY_PRESETS['medium']
        self._begin_run(level)

    def _reset_campaign_totals(self, start_level):
        self.campaign_start_level = start_level
        self.campaign_started_at = config.game_ticks()
        self.campaign_elapsed_ms = 0
        self.campaign_enemies_defeated = 0
        self.campaign_bosses_defeated = 0
        self.campaign_deaths = 0
        self.campaign_restarts = 0

    def _reset_combat_stats(self):
        self.combat_stats = CombatStats()
        for index, player in enumerate(self.players, 1):
            self.combat_stats.join(player, getattr(player, 'slot', index))
        self.gift_lightning_credit = None

    def _begin_run(self, start_level=1, *, keep_loadout=False):
        self._reset_campaign_totals(start_level)
        self._reset_combat_stats()
        self._reset_submarine()
        self.submarine_purchases = 0
        self.player_hit_impact = None
        self.selecting_infinite_mode = False
        self.player.x = config.battle_center_x()
        self.player.y = config.GAME_AREA_BOTTOM - 14
        self.player.revive_protection_until = 0
        if not keep_loadout:
            self.player.current_weapon = 'pistol'
            self.player.character = None
            self.player.surface = make_player_surface('players/player1.png')
            self.player.sprite_asset = 'players/player1.png'
        self.player.skill_cooldowns = {}
        self.player.skill_display_duration.clear()
        self.player.skill_active_until = {}
        self.player.skill_active_cd = {}
        self.player.water_boost_until = 0
        self.player.water_haste_until = 0
        self.player.gift_speed_until = 0
        self.player.rage_until = 0
        self.player.fire_speed_layers.clear()
        self.player.weapon_ammo = {}
        self.infinite_mode = False
        self.player.campaign = True
        self.player.hazard_slow = (0.85, 0.80, 0.75)[self._campaign_tier()]
        self.lives = 3
        self.revive_count = 0
        if LEVEL_CONFIGS[start_level - 1].get('boss_on_start'):
            self.player.gold = max(self.player.gold, self._weapon_cost('rifle'))
        self._apply_difficulty(start_level)
    
    def _begin_infinite_run(self, start_chapter=1):
        self._reset_combat_stats()
        self.finale_whale = None
        self.player_hit_impact = None
        self.selecting_infinite_mode = False
        self.infinite_mode = True
        self.player.campaign = False
        self.difficulty = DIFFICULTY_PRESETS['hard']
        self.player.x = config.battle_center_x()
        self.player.y = config.GAME_AREA_BOTTOM - 14
        self.player.owned_weapons = list(_WEAPON_KEYS_ORDERED)
        self.player.owned_characters = list(_CHAR_KEYS_ORDERED)
        self.player.current_weapon = 'pistol'
        self.player.character = None
        self.player.surface = make_player_surface('players/player1.png')
        self.player.sprite_asset = 'players/player1.png'
        self.player.skill_cooldowns = {}
        self.player.skill_display_duration.clear()
        self.player.skill_active_until = {}
        self.player.skill_active_cd = {}
        self.player.water_boost_until = 0
        self.player.water_haste_until = 0
        self.player.gift_speed_until = 0
        self.player.rage_until = 0
        self.player.fire_speed_layers.clear()
        self.player.weapon_ammo = {}
        self.player.gold = 0
        self.damage_bonus_percent = 0
        self.submarine_purchases = 0
        self.current_level = 1; self.level_kills = 0; self.kill_count = 0; self.score = 0
        self.chapter = start_chapter
        self.lives = 3
        self.revive_count = 0
        self.infinite_boss_index = start_chapter - 1
        self.infinite_background_level = self.infinite_boss_index % len(config.INFINITE_BOSS_HP) + 1
        self.infinite_deaths = 0
        self.background_scroll_ticks = 0
        self.max_player_hp = 5; self.player_hp = self.max_player_hp
        self.spawn_interval = self._infinite_spawn_interval()
        self.min_spawn_interval = config.INFINITE_PROGRESSION['wave_spawn_min_ms']
        self.spawn_decrease = 0
        self.boss = None; self.boss_projectiles.clear(); self.enemy_projectiles.clear()
        self.enemies.clear(); self.bullets.clear(); self.coins.clear(); self.gift_boxes.clear(); self.explosions.clear()
        self.gift_boats.clear()
        self._reset_submarine()
        self.factory_link_attempts = set()
        self.temple_rifts_at = 0
        self.enemy_volley_times = []
        self.leak_count = 0
        self.fire_walls.clear(); self.ice_floors.clear(); self.skill_projectiles.clear()
        self.magnetic_storms.clear(); self.radiation_lasers.clear(); self.lightnings.clear()
        self.radiation_lightning_bursts.clear()
        self.dart_shields.clear(); self.laser_impacts.clear()
        self.gift_fire_until = 0; self.gift_ice_until = 0; self.gift_lightning_remaining = 0; self.gift_lightning_next = 0; self.gift_lightning_icon_until = 0
        self.rage_banner_until = 0
        self.bg = self._load_bg()
        now = config.game_ticks()
        self.last_spawn_time = now + 1200 - self.spawn_interval
        self._schedule_next_gift(now)
        self.infinite_start_time = now
        self.infinite_rage_ready_at = 0
        self.infinite_music_variant = 0
        self.player_invincible_until = 0
        self.player.revive_protection_until = 0
        # 常规海域共用第 8 关怪池，工厂、神庙和海沟由 spawn_enemy 选用本关物种。
        self.level_enemy_defs = get_level_enemy_defs(LEVEL_CONFIGS[7])
        self.bg_transition_until = 0
        self.bg_transition_prev = None
        self.level_transition_end = self.level_fade_in_until = 0
        self._start_infinite_chapter(now)

    def _start_infinite_chapter(self, now):
        self.submarine_torpedoes.clear()
        self.submarine_sonars.clear()
        self.finale_whale = None
        self.next_ocean_skill_at = 0
        self._clear_character_fields()
        for player in self.players:
            player.clear_ocean_effects()
            player.knockback = None
        self._schedule_salvage(now)
        if self._boss_starts_immediately():
            self._trigger_infinite_boss()
        else:
            self.state = GameState.PLAYING
            start_music(self.infinite_background_level, infinite=True, variant=self.infinite_music_variant)
        self.level_title_until = self._level_title_ticks() + LEVEL_TITLE_DURATION_MS

    def _apply_difficulty(self, start_level=1):
        self.spawn_interval = self.difficulty.spawn_interval_start
        self.min_spawn_interval = self.difficulty.spawn_interval_min
        self.spawn_decrease = self.difficulty.spawn_decrease
        self.current_level = 1; self.level_kills = 0; self.kill_count = 0
        self.chapter = start_level
        self.max_player_hp = (6, 5, 4)[self._campaign_tier()]
        self.player_hp = self.max_player_hp
        self.boss = None; self.boss_projectiles.clear()
        self.enemy_projectiles.clear()
        self.gift_boxes.clear()
        self.gift_fire_until = 0; self.gift_ice_until = 0; self.gift_lightning_remaining = 0; self.gift_lightning_next = 0; self.gift_lightning_icon_until = 0
        self.rage_banner_until = 0
        self.state = GameState.PLAYING
        self._start_level(start_level)

    def _difficulty_to_values(self, diff):
        values = {name: getattr(diff, name) for name, _, _, _, _ in self.custom_fields}
        if diff is DIFFICULTY_PRESETS['medium']:
            values.update(spawn_interval_start=config.CAMPAIGN_SPAWN_MS[0][1], spawn_interval_min=1800, spawn_decrease=0,
                          enemy_speed_mult=1.0, weapon_cost_mult=1.0, skill_cd_mult=1.0,
                          bullet_cost_sniper=0, boss_hp_mult=1.0, boss_attack_mult=1.0,
                          boss_homing_mult=1.0, enemy_attack_interval_min=config.CAMPAIGN_ENEMY_ATTACK_MS[1][0],
                          enemy_attack_interval_max=config.CAMPAIGN_ENEMY_ATTACK_MS[1][1])
        return values

    def _change_custom_value(self, key, delta):
        _label, min_v, max_v, step = next(item[1:] for item in self.custom_fields if item[0] == key)
        value = max(min_v, min(max_v, self.custom_values[key] + delta * step))
        self.custom_values[key] = int(value) if isinstance(min_v, int) and isinstance(step, int) else value

    def _click_custom_difficulty(self, mx, my):
        for index, (key, row, minus, plus) in enumerate(self._mobile_custom_rows()):
            if row.collidepoint(mx, my):
                self.custom_row = index
            if minus.collidepoint(mx, my):
                self._change_custom_value(key, -1)
                return
            if plus.collidepoint(mx, my):
                self._change_custom_value(key, 1)
                return
        actions = self._mobile_custom_action_rects()
        if actions['reset'].collidepoint(mx, my):
            self.custom_values = self._difficulty_to_values(DIFFICULTY_PRESETS['medium'])
        elif actions['back'].collidepoint(mx, my):
            self.state = GameState.MENU
        elif actions['select'].collidepoint(mx, my):
            self._select_campaign('custom')

    def _key_settings_rects(self):
        return menu_dialogs.key_settings_layout()[2]

    def _key_settings_buttons(self):
        return menu_dialogs.key_settings_layout()[3]

    def _handle_key_settings_click(self, mx, my):
        for index, (action, _, rect) in enumerate(self._key_settings_rects()):
            if rect.collidepoint(mx, my):
                self.key_settings_row = index
                self.setting_key_action = action
                return
        reset, back = self._key_settings_buttons()
        if reset.collidepoint(mx, my):
            self.controls = DEFAULT_CONTROLS.copy()
            self.setting_key_action = None
        elif back.collidepoint(mx, my):
            self.setting_key_action = None
            self.state = GameState.MENU

    def _campaign_tier(self):
        if self.difficulty is None and self.state == GameState.SHOP:
            return {'easy': 0, 'medium': 1, 'hard': 2}[self.selected_difficulty]
        name = self.difficulty.name if self.difficulty else '中等'
        return {'简单': 0, '困难': 2}.get(name, 1)

    def _enemy_speed_multiplier(self):
        if not self.infinite_mode:
            return config.CAMPAIGN_MOVE_MULT[self._campaign_tier()]
        progression = config.INFINITE_PROGRESSION
        return min(progression['enemy_move_max'],
                   progression['enemy_move_start'] + self.infinite_boss_index * progression['enemy_move_per_chapter'])

    def _boss_skill_damage(self, skill):
        if self.infinite_mode and skill == 'abyss_rush':
            return self.player_hp
        if self.infinite_mode and skill == 'niu_slam' and self.infinite_boss_index >= 2 * len(BOSS_DEFS):
            return 2
        tier = 1 if self.infinite_mode else self._campaign_tier()
        return config.CAMPAIGN_BOSS_SKILL_DAMAGE[skill][tier]

    def _campaign_value(self, table):
        return table[self.current_level - 1][self._campaign_tier()]

    def _start_level(self, n, *, checkpoint=True):
        self.finale_whale = None
        self._clear_character_fields()
        for player in self.players:
            player.geyser_lift_until = 0
            player.clear_ocean_effects()
            player.knockback = None
        self.state = GameState.PLAYING
        self.level_transition_end = self.level_fade_in_until = 0
        self.current_level = n; self.level_kills = 0
        self.background_scroll_ticks = 0
        # Layered rendering uses the viewport art. Build the logical fallback only on demand.
        self.bg = None
        self.boss = None; self.boss_projectiles.clear()
        self.fire_walls.clear(); self.ice_floors.clear()
        self.skill_projectiles.clear(); self.magnetic_storms.clear(); self.radiation_lasers.clear(); self.lightnings.clear()
        self.radiation_lightning_bursts.clear()
        self.dart_shields.clear(); self.laser_impacts.clear()
        self.enemies.clear(); self.bullets.clear(); self.gift_boxes.clear(); self.explosions.clear(); self.muzzle_flashes.clear()
        self.gift_boats.clear()
        self.enemy_projectiles.clear()
        self.factory_link_attempts = set()
        self.temple_rifts_at = 0
        self.skill_flash = None
        self.level_enemy_defs = get_level_enemy_defs(LEVEL_CONFIGS[n-1])
        self.gift_fire_until = 0; self.gift_ice_until = 0; self.gift_lightning_remaining = 0; self.gift_lightning_next = 0; self.gift_lightning_icon_until = 0
        self.rage_banner_until = 0
        now = config.game_ticks()
        self.spawn_interval = self._campaign_value(config.CAMPAIGN_SPAWN_MS)
        self.spawn_decrease = 0
        if self.difficulty and self.difficulty.name == '自定义':
            self.spawn_interval = round(self.spawn_interval * self.difficulty.spawn_interval_start / config.CAMPAIGN_SPAWN_MS[0][1])
            self.min_spawn_interval = min(self.spawn_interval, self.difficulty.spawn_interval_min)
            self.spawn_decrease = self.difficulty.spawn_decrease
        self.last_spawn_time = now + 1200 - self.spawn_interval
        self.leak_count = 0
        self.last_attack_gift = None
        self.level_spawn_count = 0
        self.large_enemy_slots = self._campaign_large_enemy_slots()
        self.next_ocean_skill_at = 0
        self.last_spawn_was_elite = False
        self.enemy_volley_times = []
        self.water_passive_kills = 0
        self.next_gift_time = now + 18000
        self._schedule_salvage(now)
        start_music(n)
        if checkpoint and not self.infinite_mode:
            self._save_level_checkpoint(now)
        self.level_title_until = self._level_title_ticks() + LEVEL_TITLE_DURATION_MS

    def _save_level_checkpoint(self, now):
        player = {}
        for key, value in vars(self.player).items():
            if key in ('surface', 'breath_base', '_breath_src', '_sprite_bottom_ratio'):
                continue
            if key in ('last_shot_time', 'animation_move_at', 'animation_skill_at', 'animation_hit_at') and value is not None:
                value -= now
            elif key.endswith('_until') and isinstance(value, (int, float)):
                value = max(0, value - now)
            elif key in ('skill_cooldowns', 'skill_active_until'):
                value = {name: max(0, deadline - now) for name, deadline in value.items()}
            elif key == 'fire_speed_layers':
                value = {name: [end - now for end in layers if end > now]
                         for name, layers in value.items()}
            player[key] = deepcopy(value)
        fields = ('player_hp', 'max_player_hp', 'kill_count', 'score', 'damage_bonus_percent',
                  'submarine_purchases', 'chapter', 'water_passive_kills', 'leak_count')
        timers = ('player_invincible_until', 'water_temp_hp_until')
        self.level_checkpoint = {
            'level': self.current_level, 'player': player, 'surface': self.player.surface,
            'fields': {key: getattr(self, key) for key in fields},
            'timers': {key: max(0, getattr(self, key) - now) for key in timers},
        }

    def _retry_level(self):
        checkpoint = self.level_checkpoint
        if self.infinite_mode or checkpoint is None:
            self.reset()
            return
        self.campaign_restarts += 1
        self._reset_submarine()
        now = config.game_ticks()
        for key, value in checkpoint['fields'].items():
            setattr(self, key, value)
        self.lives = 3
        self.revive_count = 0
        for key, value in checkpoint['player'].items():
            value = deepcopy(value)
            if key in ('last_shot_time', 'animation_move_at', 'animation_skill_at', 'animation_hit_at') and value is not None:
                value += now
            elif key.endswith('_until') and isinstance(value, (int, float)):
                value = now + value if value else 0
            elif key in ('skill_cooldowns', 'skill_active_until'):
                value = {name: now + remaining for name, remaining in value.items() if remaining > 0}
            elif key == 'fire_speed_layers':
                value = {name: [now + remaining for remaining in layers] for name, layers in value.items()}
            setattr(self.player, key, value)
        self.player.surface = checkpoint['surface']
        self.player.breath_base = None
        self.player._breath_src = None
        for key, remaining in checkpoint['timers'].items():
            setattr(self, key, now + remaining if remaining else 0)
        self.coins.clear()
        self.particles.clear()
        self.water_heal_effects.clear()
        self.warned_boss_shots.clear()
        self.game_over_reason = ''
        self.state = GameState.PLAYING
        self._start_level(checkpoint['level'], checkpoint=False)

    def _trigger_boss(self):
        if self.boss:
            self._settle_boss_if_killed()
            return
        self.salvage_at = self.salvage = None
        bdef = self._campaign_boss_definition(self.current_level)
        self.boss = self._make_boss(bdef)
        self.warned_boss_shots.clear()
        self.boss_projectiles.clear()
        self.last_spawn_time = config.game_ticks()
        start_music(self.current_level, boss=True)
        play_sound('whale_call' if self.finale_whale else 'boss_appear')
        self.state = GameState.BOSS_FIGHT

    def _campaign_boss_definition(self, level, *, tier=None, fixed_hp=None):
        bdef = BOSS_DEFS[LEVEL_CONFIGS[level-1]['boss_idx']]
        if tier is None:
            tier = self._campaign_tier()
        custom = self.difficulty.name == '自定义'
        attack_mult = self.difficulty.boss_attack_mult if custom else 1
        homing_mult = self.difficulty.boss_homing_mult if custom else 1
        health = self._campaign_boss_hp(level) if fixed_hp is None else fixed_hp
        bdef = {
            **bdef,
            'fixed_hp': config.round_boss_hp(health),
            'attack_interval': round(config.CAMPAIGN_BOSS_ATTACK_MS[level - 1][tier] * attack_mult),
            'campaign_tier': tier,
            'campaign_level': level,
            'homing_chance': (0.10, 0.16, 0.22)[tier] * homing_mult if level >= 4 else 0,
            'damage_cap': (1, 2, 2)[tier],
        }
        if bdef['key'] == 'boss_niu':
            bdef.update(shield_thresholds=((0.5,), (0.65, 0.30), (0.75, 0.5, 0.25))[tier])
        elif bdef['key'] == 'boss_zongzong':
            bdef['easy_campaign'] = tier < 2
        return bdef

    def _campaign_boss_hp(self, level=None):
        multiplier = self.difficulty.boss_hp_mult if self.difficulty.name == '自定义' else 1
        solo_hp = math.ceil(config.CAMPAIGN_BOSS_HP[(level or self.current_level) - 1][self._campaign_tier()] * multiplier)
        return solo_hp * self.enemy_hp_mult

    def _infinite_boss_hp(self):
        first_round = config.INFINITE_BOSS_HP
        if self.infinite_boss_index < len(first_round):
            return first_round[self.infinite_boss_index] * self.enemy_hp_mult
        rounds = self.infinite_boss_index // len(first_round)
        chapters_past_first_round = self.infinite_boss_index + 1 - len(first_round)
        progression = config.INFINITE_PROGRESSION
        return (first_round[-1] + rounds * progression['boss_hp_repeat_bonus']
                + chapters_past_first_round * progression['boss_hp_per_chapter']) * self.enemy_hp_mult

    def _trigger_infinite_boss(self):
        self.salvage_at = self.salvage = None
        boss_number = self.infinite_boss_index
        rounds, index = divmod(boss_number, len(LEVEL_CONFIGS))
        bdef = BOSS_DEFS[LEVEL_CONFIGS[index]['boss_idx']]
        progression = config.INFINITE_PROGRESSION
        interval = config.INFINITE_BOSS_ATTACK_MS[index]
        if rounds:
            past_first_round = boss_number + 1 - len(LEVEL_CONFIGS)
            interval = max(progression['boss_attack_min_ms'], config.INFINITE_BOSS_ATTACK_MS[-1]
                           - past_first_round * progression['boss_attack_step_ms'])
        bdef = {**bdef,
                'fixed_hp': config.round_boss_hp(self._infinite_boss_hp()),
                'attack_interval': interval,
                'campaign_tier': 2 if rounds and index >= 8 else 1,
                'campaign_level': index + 1, 'damage_cap': 2}
        if index < 6:
            bdef['speed'] = min(progression['classic_boss_move_max'], progression['classic_boss_move_start']
                                + boss_number * progression['classic_boss_move_per_chapter'])
            if bdef['key'] == 'boss_crab' and rounds == 1:
                bdef['crab_summon_health_mult'] = 3
        elif bdef['key'] == 'boss_niu':
            thresholds = (0.75, 0.50, 0.25) if rounds >= 2 else (0.65, 0.30)
            bdef.update(shield_thresholds=thresholds, opening_lightning_warning_ms=1000)
        elif bdef['key'] == 'boss_zongzong':
            bdef['easy_campaign'] = True
        elif bdef['key'] == 'boss_mecha_lizard' or (rounds and bdef['key'] == 'boss_shieldfish'):
            bdef['damage_cap'] = 1
        elif bdef['key'] == 'boss_ancient_whale':
            bdef['encounter_hp'] = bdef['fixed_hp']
        elif bdef['key'] == 'boss_orochi':
            head_health = progression['orochi_head_health_cap'] + rounds * progression['orochi_head_health_per_round']
            bdef.update(head_health_cap=min(progression['orochi_head_health_max'], head_health),
                        side_head_interval_ms=10500 if rounds else 12000)
        self.boss = self._make_boss(bdef)
        key = bdef['key']
        damage_taken = config.INFINITE_BOSS_DAMAGE_TAKEN.get(key, 1.0)
        if rounds:
            damage_taken = config.INFINITE_RETURN_BOSS_DAMAGE_TAKEN.get(key, damage_taken)
        if rounds >= 2:
            damage_taken = config.INFINITE_LATE_BOSS_DAMAGE_TAKEN.get(key, damage_taken)
        self.boss.damage_mult = damage_taken
        self.boss_projectiles.clear()
        self.last_spawn_time = config.game_ticks()
        start_music(self.infinite_background_level, boss=True, infinite=True)
        play_sound('whale_call' if self.finale_whale else 'boss_appear')
        self.state = GameState.BOSS_FIGHT

    def _make_boss(self, bdef):
        if 'head_health_cap' in bdef:
            bdef = {**bdef, 'head_health_cap': bdef['head_health_cap'] * self.enemy_hp_mult}
        cls = {'boss_niu': NiuBoss, 'boss_zongzong': ZongBoss,
               'boss_orochi': OrochiBoss, 'boss_mecha_lizard': MechaLizardBoss,
               'boss_ancient_whale': AncientWhaleBoss, 'boss_shieldfish': ShieldfishBoss}.get(bdef['key'], Boss)
        if cls is AncientWhaleBoss and bdef.get('campaign_level') == 12:
            bdef = {**bdef, 'health_mult': self.enemy_hp_mult}
            boss = self.finale_whale = LeviathanBoss(bdef, self.difficulty)
        else:
            boss = cls(bdef, self.difficulty)
        now = config.game_ticks()
        if isinstance(boss, (LeviathanBoss, ShieldfishBoss)):
            self._reset_trench_cannons(now)
        boss.intro_until = now + 950
        return boss

    def _player_defeated(self, reason):
        self.combat_stats.record_death(self.player)
        self.player.knockback = None
        self.player_defeat_visual_at = pygame.time.get_ticks()
        self.game_over_reason = reason
        self._exit_hold = None
        if self.infinite_mode:
            self.player_hp = 0
            self.infinite_deaths += 1
            self._show_infinite_continue()
        else:
            self.campaign_deaths += 1
            self.lives -= 1
            if self.lives > 0:
                self._resume_after_defeat()
                return
            self.state = (GameState.PAID_REVIVE if self._can_buy_revive()
                          else GameState.GAME_OVER)
            self.mobile_controls.reset()
        play_sound('game_over')

    def _show_infinite_continue(self):
        self.state = GameState.INFINITE_CONTINUE
        self.infinite_continue_end = pygame.time.get_ticks() + INFINITE_CONTINUE_MS
        self._exit_hold = None
        self.mobile_controls.reset()

    def _revive_cost(self):
        return (50, 75, 100)[self._campaign_tier()]

    def _paid_revives_remaining(self):
        revive_limit = (5, 4, 3)[self._campaign_tier()]
        return max(0, revive_limit - self.revive_count)

    def _can_buy_revive(self):
        return self._paid_revives_remaining() > 0 and self.player.gold >= self._revive_cost()

    def _paid_revive(self):
        if self.state != GameState.PAID_REVIVE or not self._can_buy_revive():
            return
        self._exit_hold = None
        self.player.gold -= self._revive_cost()
        self.revive_count += 1
        self.lives = 1
        self._resume_after_defeat()

    def _clear_invaded_enemies(self):
        self.enemies = [e for e in self.enemies if not e.reached_bottom()]

    def _continue_infinite(self):
        if self.state != GameState.INFINITE_CONTINUE:
            return
        self.infinite_continue_end = None
        self._exit_hold = None
        self.score = 0
        self.revive_count += 1
        self._resume_after_defeat()

    def _place_revived_player(self, player, now):
        player.clear_ocean_effects()
        player.knockback = None
        player.geyser_lift_until = 0
        player.animation_hit_at = None
        player.animation_skill_at = None
        player.x, player.y = config.battle_center_x(), config.GAME_AREA_BOTTOM - 14
        if self.infinite_mode:
            player.revive_protection_until = now + INFINITE_REVIVE_PROTECTION_MS
            return player.revive_protection_until
        return now + REVIVE_INVINCIBILITY_MS

    def _resume_after_defeat(self):
        now = config.game_ticks()
        self._clear_invaded_enemies()
        if self.boss and self.boss.signature:
            signature = self.boss.signature
            # A lethal bite must not cancel the rest of the dive.
            if not (signature.key == 'boss' and signature.origin is not None):
                signature.stop(self.boss)
                self.boss.signature = None
        if not self.infinite_mode:
            self.player_hp = self.max_player_hp
            for projectiles in (self.enemy_projectiles, self.boss_projectiles):
                projectiles[:] = [p for p in projectiles if math.hypot(
                    p.x - self.player.x, p.y - self.player.y) > 150]
        self.infinite_resume_state = GameState.BOSS_FIGHT if self.boss else GameState.PLAYING
        self.last_spawn_time = now
        if self.infinite_mode:
            self.infinite_countdown_end = pygame.time.get_ticks() + INFINITE_REVIVE_MS
            self.state = GameState.INFINITE_REVIVING
        else:
            self.infinite_countdown_end = pygame.time.get_ticks() + 3000
            self.state = GameState.INFINITE_COUNTDOWN

    def _finish_revive(self, now):
        self.player_invincible_until = self._place_revived_player(self.player, now)
        if self.infinite_mode:
            self.player_hp = self.max_player_hp
        self.state = self.infinite_resume_state

    def _level_complete(self):
        self.submarine_torpedoes.clear()
        self.submarine_sonars.clear()
        self.salvage_at = self.salvage = None
        self.gift_boats.clear()
        self.explosions[:] = [ex for ex in self.explosions if ex.element in submarine.IMPACT_EFFECTS or ex.element == 'sniper_plasma']
        self._burst_remaining_enemies()
        self.bullets.clear()
        self.enemy_projectiles.clear()
        self.boss_projectiles.clear()
        self.warned_boss_shots.clear()
        self.player.gold += config.CAMPAIGN_REWARDS[self.current_level - 1]
        play_sound('level_up')
        if self.current_level >= len(LEVEL_CONFIGS):
            now = config.game_ticks()
            self.campaign_elapsed_ms = max(0, now - self.campaign_started_at)
            self.state = GameState.VICTORY
            self.victory_end = now + 4000
        else:
            self.state = GameState.LEVEL_TRANSITION
            self.level_transition_end = config.game_ticks() + BOSS_CLEAR_DELAY_MS + LEVEL_FADE_MS

    # ═══ Weapons & Skills ═════════════════════════════════════════════════════
    def _equipped_by_other(self, player, attr, key):
        if attr == 'current_weapon' and key == 'pistol':
            return False
        return any(other is not player and getattr(other, attr) == key for other in self.players)

    def _handle_skill_key(self, player, key, skill1_key, skill2_key):
        if config.game_ticks() < player.geyser_lift_until:
            return
        if not player.character:
            if key == skill1_key:
                self._activate_fisher_grenade(player)
            return
        cdef = CHARACTER_DEFS.get(player.character)
        if not cdef:
            return
        for sk in cdef.skills:
            if (sk.key_name == 'K' and key == skill1_key) or (sk.key_name == 'L' and key == skill2_key):
                self._activate_skill(sk, player)

    def _activate_fisher_grenade(self, player):
        now = config.game_ticks()
        skill_type = 'fisher_grenade'
        if not self._skill_ready(player, skill_type, now):
            return
        if self.infinite_mode:
            self._start_skill_effect(player, skill_type, FISHER_GRENADE_COOLDOWN, 900, now)
        else:
            self._start_skill_effect(player, skill_type, self._skill_cooldown(4000, FISHER_GRENADE_COOLDOWN), 0, now)
        self.skill_projectiles.append(SkillProjectile(player.x, player.y - 28, 0, 6, 'grenade', owner=player, skill_type=skill_type))
        play_sound('grenade')

    def _skill_ready(self, player, skill_type, now):
        return (now >= player.skill_cooldowns.get(skill_type, 0) and
                skill_type not in player.skill_active_until)

    def _start_skill_effect(self, player, skill_type, cd_ms, active_ms, now=None):
        now = config.game_ticks() if now is None else now
        self._roll_character_field(player, now)
        player.animation_skill = skill_type
        player.animation_skill_at = now
        player.skill_display_duration[skill_type] = cd_ms + max(0, active_ms)
        if active_ms <= 0:
            player.skill_cooldowns[skill_type] = now + cd_ms
            return
        if skill_type != 'water_boost':
            self._flash_skill(player, now)
        player.skill_active_until[skill_type] = now + active_ms
        player.skill_active_cd[skill_type] = cd_ms

    def _finish_skill_effect(self, player, skill_type, now=None):
        if not player or skill_type not in getattr(player, 'skill_active_until', {}):
            return
        now = config.game_ticks() if now is None else now
        cd_ms = player.skill_active_cd.pop(skill_type, 0)
        player.skill_active_until.pop(skill_type, None)
        player.skill_display_duration[skill_type] = cd_ms
        player.skill_cooldowns[skill_type] = now + cd_ms

    def _finish_projectile_skill_if_gone(self, sp, now=None):
        owner = getattr(sp, 'owner', None)
        skill_type = getattr(sp, 'skill_type', None)
        if not owner or not skill_type:
            return
        for other in self.skill_projectiles:
            if other is not sp and getattr(other, 'owner', None) is owner and getattr(other, 'skill_type', None) == skill_type:
                return
        self._finish_skill_effect(owner, skill_type, now)

    def _skill_has_active_artifact(self, player, skill_type):
        for group in (self.skill_projectiles, self.fire_walls, self.ice_floors, self.magnetic_storms, self.dart_shields):
            for obj in group:
                if getattr(obj, 'owner', None) is player and getattr(obj, 'skill_type', None) == skill_type:
                    return True
        return False

    def _remove_skill_projectile(self, sp, now=None):
        if sp in self.skill_projectiles:
            self._finish_projectile_skill_if_gone(sp, now)
            self.skill_projectiles.remove(sp)

    def _expire_active_skills(self, now):
        for player in self.players:
            for skill_type, active_until in list(getattr(player, 'skill_active_until', {}).items()):
                if now >= active_until and not self._skill_has_active_artifact(player, skill_type):
                    self._finish_skill_effect(player, skill_type, active_until)

    def try_switch_weapon(self, key, player=None):
        player = player or self.player
        now = config.game_ticks()
        if now - self.last_switch_time < WEAPON_SWITCH_COOLDOWN: return False
        if self.infinite_mode and key == 'pistol':
            return False  # 无限模式手枪置灰，不可切换
        if key in player.owned_weapons and not self._equipped_by_other(player, 'current_weapon', key):
            player.current_weapon = key; self.last_switch_time = now
            return True
        return False

    def cycle_weapon(self, player=None, direction=1):
        if isinstance(player, int):
            direction = player
            player = self.player
        player = player or self.player
        pool = player.owned_weapons
        if self.infinite_mode:
            # 无限模式手枪置灰：Q/E 只在步枪/散弹枪/狙击枪之间切换
            pool = [key for key in pool if key != 'pistol']
        owned = [key for key in pool if not self._equipped_by_other(player, 'current_weapon', key)]
        if not owned: return
        if player.current_weapon not in owned:
            self.try_switch_weapon(owned[0], player)
            return
        if len(owned) <= 1: return
        try: idx = owned.index(player.current_weapon)
        except ValueError: idx = 0
        self.try_switch_weapon(owned[(idx+direction) % len(owned)], player)

    def try_switch_character(self, key, player=None):
        player = player or self.player
        now = config.game_ticks()
        # 辐射激光持续期间禁止切换角色
        if any(laser.owner is player and not laser.is_expired(now) for laser in self.radiation_lasers):
            play_sound('error')
            return False
        if key not in player.owned_characters or self._equipped_by_other(player, 'character', key):
            return False
        sm = {'fire': make_fire_player_surface, 'ice': make_ice_player_surface, 'water': make_water_player_surface, 'radiation': make_radiation_player_surface}
        player.surface = sm[key](); player.character = key
        if config.MOBILE_LANDSCAPE_VIEW and (self.desktop_controls or self.web) and not self.online_view:
            self._clamp_player_x(player)
        return True

    def _bullet_cost(self, wkey):
        if self.infinite_mode or not self.difficulty or self.difficulty.name != '自定义':
            return 0
        return getattr(self.difficulty, f'bullet_cost_{wkey}', 0)

    def _weapon_cost(self, key):
        price = config.CAMPAIGN_WEAPON_PRICES[key][self._campaign_tier()]
        if self.difficulty and self.difficulty.name == '自定义':
            price *= self.difficulty.weapon_cost_mult
        return math.ceil(price)

    def _weapon_upgrade_cost(self, key):
        level = self.player.weapon_upgrades.get(key, 0)
        if key == 'pistol' or key not in self.player.owned_weapons or level >= config.WEAPON_UPGRADE_LIMIT:
            return None
        return self._weapon_cost(key) * (2 ** level if self.infinite_mode else level + 1)

    def _upgrade_weapon(self, key):
        cost = self._weapon_upgrade_cost(key)
        if cost is None:
            return
        self.shop_category = 'weapon'
        self.shop_weapon = key
        if self.player.gold < cost:
            self.shop_notice = f'金币不足，还差 {cost - self.player.gold}'
            play_sound('error')
            return
        self.player.gold -= cost
        level = self.player.weapon_upgrades.get(key, 0) + 1
        self.player.weapon_upgrades[key] = level
        self.shop_notice = f'已加强至 Lv.{level}'
        play_sound('buy')

    def _character_upgrade_cost(self, key):
        field = config.CHARACTER_FIELDS.get(key)
        if (field is None or key not in self.player.owned_characters
                or getattr(self.player, 'character_upgrades', {}).get(key, 0) >= len(field['duration_ms'])):
            return None
        return self._character_cost(CHARACTER_DEFS[key])

    def _upgrade_character(self, key):
        cost = self._character_upgrade_cost(key)
        self.shop_category, self.shop_character = 'character', key
        if cost is None:
            self.shop_notice = '角色已满级' if key in self.player.owned_characters else '请先购买角色'
            play_sound('error')
        elif self.player.gold < cost:
            self.shop_notice = f'金币不足，还差 {cost - self.player.gold}'
            play_sound('error')
        else:
            self.player.gold -= cost
            level = self.player.character_upgrades.get(key, 0) + 1
            self.player.character_upgrades[key] = level
            self.shop_notice = f'已加强至 Lv.{level}'
            play_sound('buy')

    def _upgrade_damage(self):
        cost = config.DAMAGE_UPGRADE_COST
        if self.player.gold < cost:
            self.shop_notice = f'金币不足，还差 {cost - self.player.gold}'
            play_sound('error')
            return self.shop_notice
        self.player.gold -= cost
        self.damage_bonus_percent += config.DAMAGE_UPGRADE_PERCENT
        self.shop_notice = ''
        play_sound('buy')

    def _clear_character_fields(self):
        self.enemy_freeze_until = self._ice_field_at = self._ice_phase_offset = 0
        self._ice_field_damage_multiplier = 1.0
        self.ice_field_slot = 0
        self._radiation_wave_at = 0
        self._radiation_wave_source = None
        self.radiation_wave = None
        self.skill_nameplates = []
        self.stats_peek = False
        for player in self.players:
            player.swift_field_until = player.fire_shield_until = player.radiation_field_until = 0
            player.fire_shield_hits = 0
            player.radiation_field_damage_multiplier = 1

    def _roll_character_field(self, player, now):
        key = player.character
        level = player.character_upgrades.get(key, 0)
        if not level:
            return
        field = config.CHARACTER_FIELDS[key]
        if random.random() >= field['chance']:
            return
        until = now + field['duration_ms'][level - 1]
        if key == 'ice':
            if now >= self.enemy_freeze_until:
                self._ice_field_at = now
            self.enemy_freeze_until = until
            self._ice_field_damage_multiplier = field['damage'][level - 1]
            self.ice_field_slot = getattr(player, 'slot', 1)
            record_nameplate(self.skill_nameplates, 'ice', player, now)
        elif key == 'water':
            for target in self.players:
                target.swift_field_until = max(target.swift_field_until, until)
        elif key == 'fire':
            hits = field['hits'][level - 1]
            for target in self.players:
                target.fire_shield_until = until
                target.fire_shield_hits = hits
            record_nameplate(self.skill_nameplates, 'fire', player, now)
        elif key == 'radiation':
            multiplier = field['damage'][level - 1]
            for target in self.players:
                target.radiation_field_until = until
                target.radiation_field_damage_multiplier = multiplier
            self._radiation_wave_source = player
            self._radiation_wave_at = until

    def _update_character_fields(self, now):
        # Shift deadlines by the frozen portion of this step. A cast in progress
        # resumes at the same phase while shots already in flight keep moving.
        previous = self._ice_field_at
        elapsed = min(now, self.enemy_freeze_until) - previous
        if elapsed > 0:
            self._ice_field_at += elapsed
            self._ice_phase_offset += elapsed
            for enemy in self.enemies:
                enemy.last_attack_time += elapsed
                if enemy.haste_until > previous:
                    enemy.haste_until += elapsed
                if enemy.ocean_opening_at:
                    enemy.ocean_opening_at += elapsed
                if enemy.special_attack_at:
                    enemy.special_attack_at += elapsed
                if enemy.factory_link_until:
                    enemy.factory_link_until += elapsed
                if enemy.temple_kind == 'rift':
                    enemy.temple_spawn_at += elapsed
            if self.boss:
                delay_boss_actions(self.boss, elapsed)
                if isinstance(self.boss, NiuBoss) and previous < self.boss.lightning_warning_until:
                    self.boss.lightning_warning_until += elapsed
                    self.boss.lightning_until += elapsed
                    self.boss.lightning_next_tick += elapsed
                if self.trench_cannon_at:
                    self.trench_cannon_at += elapsed
                if self.warned_boss_shots:
                    self.warned_boss_shots_at += elapsed
            for shot in (*self.enemy_projectiles, *self.boss_projectiles):
                if (not getattr(shot, 'launched', True) or isinstance(shot, AbyssProjectile)
                        and shot.speed > 0 and previous < shot.spawn_time + shot.warning_ms):
                    shot.spawn_time += elapsed
        if self._radiation_wave_at and now >= self._radiation_wave_at:
            for shots in (self.enemy_projectiles, self.boss_projectiles):
                shots[:] = [shot for shot in shots if not is_flying_enemy_shot(shot, now)]
            source = self._radiation_wave_source
            self.radiation_wave = (source.x, source.y, now)
            self._radiation_wave_at = 0
            self._radiation_wave_source = None
        if self.radiation_wave and now - self.radiation_wave[2] >= config.CHARACTER_FIELDS['radiation']['wave_ms']:
            self.radiation_wave = None

    def _player_speed(self, player, now):
        speed = Player.SPEED
        if now < player.water_boost_until:
            speed *= 1.6 if self.infinite_mode else 1.25
        if now < getattr(player, 'rage_until', 0):
            speed = max(speed, Player.SPEED * 1.25)
        if now >= self.enemy_freeze_until and isinstance(self.boss, NiuBoss) and any(
                rect.colliderect(player.rect()) for rect in self.boss.lightning_rects(now)):
            speed *= 0.6
        if now < player.niu_slow_until:
            speed *= 0.5 if self.infinite_mode else (0.85, 0.80, 0.75)[self._campaign_tier()]
        if now < player.snow_slow_until:
            speed *= 0.5 if self.infinite_mode else (0.85, 0.80, 0.75)[self._campaign_tier()]
        if now < player.swift_field_until:
            speed *= config.CHARACTER_FIELDS['water']['move_speed']
        return speed * 1.3 / self._player_fire_interval_multiplier(now)

    def _player_fire_interval_multiplier(self, now):
        if (isinstance(self.boss, AncientWhaleBoss) and now >= getattr(self, 'enemy_freeze_until', 0)
                and self.boss.suction_active(now)):
            return 2
        return 1

    def _heal_player(self, amount, increase_max=False, temporary_ms=0):
        if increase_max:
            self.max_player_hp = min(5, self.max_player_hp + amount)
        if temporary_ms > 0:
            self.player_hp = min(self.max_player_hp + amount, self.player_hp + amount)
        else:
            self.player_hp = min(self.max_player_hp, self.player_hp + amount)
        if temporary_ms > 0:
            self.water_temp_hp_until = max(self.water_temp_hp_until, config.game_ticks() + temporary_ms)

    def _expire_water_temp_hp(self, now):
        if self.water_temp_hp_until and now >= self.water_temp_hp_until:
            self.player_hp = min(self.player_hp, self.max_player_hp)
            self.water_temp_hp_until = 0

    def _water_temp_hp_duration(self):
        return 15000 if self.infinite_mode else 8000

    def _apply_water_heal(self, target, now):
        if self.player_hp >= self.max_player_hp:
            self._heal_player(1, temporary_ms=self._water_temp_hp_duration())
        else:
            self._heal_player(1)
        self.player_invincible_until = max(self.player_invincible_until, now + (2000 if self.infinite_mode else 800))
        self.water_heal_effects.append((target, now))

    def _water_boost_duration(self):
        return 10000 if self.infinite_mode else 6000

    def _schedule_salvage(self, now):
        self.salvage = None
        self.salvage_at = None if self._boss_starts_immediately() else now + salvage.SPAWN_DELAY_MS

    def _heal_submarine(self, amount, now):
        hull = self.submarine
        if hull is None or (hull.pilot is not None and now >= hull.expires_at):
            return 0, 0
        if hull.hits_left < submarine.HULL_HITS:
            before = hull.hits_left
            hull.hits_left = min(submarine.HULL_HITS, hull.hits_left + amount)
            return hull.hits_left - before, 0
        if hull.pilot is not None:
            hull.expires_at += salvage.SUBMARINE_EXTEND_MS
            return 0, salvage.SUBMARINE_EXTEND_MS // 1000
        return 0, 0

    def _heal_salvage_team(self, now):
        if self.player_hp >= self.max_player_hp:
            return 0
        self._heal_player(salvage.RESCUE_HEAL)
        self.water_heal_effects.append((self.player, now))
        return 1

    def _update_salvage(self, now):
        if self.salvage_at is not None and now >= self.salvage_at:
            chapter = self.chapter if self.infinite_mode else self.current_level
            self.salvage = salvage.new_event(self.salvage_at, chapter, self.infinite_mode)
            self.salvage_at = None
        event = self.salvage
        if event is None:
            return
        if now >= event['expires_at']:
            self.salvage = None
            return
        if event['result']:
            return
        choice = salvage.check_targets(event, self.players, now)
        if choice is None:
            return
        if choice == 'pearl':
            play_sound('coin')
            return
        event.update(result=choice, expires_at=now + salvage.FEEDBACK_MS)
        if choice == 'pearls':
            self._grant_team_haste(now, salvage.PEARL_BUFF_MS)
            return
        if choice == 'rescue':
            event['healed'] = self._heal_salvage_team(now)
            event['sub_healed'], event['sub_extended'] = self._heal_submarine(salvage.SUBMARINE_HEAL, now)
            coins = 0 if (event['healed'] or event['sub_healed'] or event['sub_extended']) else salvage.FULL_HEALTH_GOLD
        else:
            coins = event['gold']
        self.player.gold += coins
        event.update(reward_gold=coins, hold_since=None, holder_slot=0,
                     rescue_hold_since=None, rescue_holder_slot=0)
        play_sound('coin' if coins else 'water_cast')

    def _schedule_next_gift(self, now):
        self.next_gift_time = now + random.randint(GIFT_DROP_MIN_MS, GIFT_DROP_MAX_MS)

    def _maybe_spawn_gift(self, now):
        if self.gift_boats:
            boat = self.gift_boats[0]
            box = boat.release(now)
            if box is not None:
                self.gift_boxes.append(box)
            if boat.advance(now):
                self.gift_boats.clear()
        if not self.next_gift_time:
            self._schedule_next_gift(now)
        if self.gift_boats or now < self.next_gift_time:
            return
        self.gift_boats.append(GiftBoat(now))
        self._schedule_next_gift(now)

    def _is_zongzong(self, e):
        return getattr(e, 'is_zongzong', False)

    def _show_immune(self, e, now=None):
        if (e.y + e.h <= 0 if isinstance(e, Enemy) else e.y < Enemy.ENTRY_DAMAGE_Y):
            return True
        now = config.game_ticks() if now is None else now
        if isinstance(e, Enemy) and e.trench_shielded(now):
            return True
        if self.infinite_mode and self._is_zongzong(e):
            if now < getattr(e, 'immune_text_until', 0):
                return True
            e.show_immune(now)
            self._spawn_hit_effect(e.x, e.y + e.h // 2, (255, 230, 150), False)
            self._play_skill_hit_sound(now)
            return True
        return False

    def _handle_bullet_gift_hit(self, b, now):
        if not self.gift_boxes:
            return False
        br = b.rect()
        for box in self.gift_boxes[:]:
            if not box.is_tossing() and br.colliderect(box.rect()):
                self.gift_boxes.remove(box)
                self._open_gift_box(box, now, credit=self._bullet_combat_credit(b))
                if b in self.bullets:
                    self.bullets.remove(b)
                return True
        return False

    def _open_gift_box(self, box, now, *, credit=None):
        self.explosions.append(Explosion(box.x, box.y, (255, 215, 80), 26))
        self.particles.append(Particle(box.x, box.y, (255, 235, 130), 22))
        if self.submarine is None and random.random() < submarine.DROP_CHANCE:
            self.submarine = submarine.Submarine()
            play_sound('water_cast')
        if box.kind == 'lightning':
            self.gift_lightning_credit = credit
            self.gift_lightning_remaining = 3 if self.infinite_mode else 2
            self.gift_lightning_next = now
            self.gift_lightning_icon_until = now + self.gift_lightning_remaining * 3000
            play_sound('lightning')
        elif box.kind == 'fire':
            self.gift_fire_until = now + (GIFT_BUFF_MS if self.infinite_mode else 7000)
            self.gift_ice_until = 0
            play_sound('fire_cast')
        elif box.kind == 'ice':
            self.gift_ice_until = now + GIFT_BUFF_MS
            self.gift_fire_until = 0
            play_sound('ice_cast')
        elif box.kind == 'heal':
            self._heal_player(1)
            play_sound('coin')
        elif box.kind == 'haste':
            self._grant_team_haste(now, GIFT_BUFF_MS)

    def _reset_submarine(self):
        self.submarine = None
        self.submarine_torpedoes.clear()
        self.submarine_sonars.clear()

    def _break_submarine(self, player):
        self.submarine = None
        self.explosions.append(Explosion(*player.rect().center, (255, 163, 74), 28, element='fire'))
        play_sound('grenade')

    def _block_with_submarine(self, player, amount, now):
        hull = self.submarine
        if (amount <= 0 or hull is None or hull.pilot is not player or now >= hull.expires_at):
            return False
        hull.hits_left -= 1
        x, y = player.rect().center
        self._spawn_hit_effect(x, y, (255, 210, 109), True)
        play_sound('player_hit')
        if not hull.hits_left:
            self._break_submarine(player)
        return True

    def _update_submarine(self, now):
        hull = self.submarine
        if hull is not None:
            pilot = hull.pilot
            if pilot is not None and (now >= hull.expires_at or pilot not in self.players):
                self._break_submarine(pilot)
                hull = None
            else:
                hull.update(self.players, now)
                if hull.pilot is not None:
                    x, y = hull.pilot.rect().center
                    origin = (x, y - submarine.HULL_SIZE[1] // 2)
                    credit = attack_credit(hull.pilot, hull.pilot.character)
                    if now >= hull.next_torpedo:
                        for offset in submarine.TORPEDO_OFFSETS:
                            launch = (x + offset[0], max(20, y + offset[1]))
                            self.submarine_torpedoes.append(
                                submarine.Torpedo(launch, now, credit, offset=offset, owner=hull.pilot)
                            )
                        hull.next_torpedo = now + submarine.TORPEDO_INTERVAL_MS
                    if now >= hull.next_sonar:
                        self.submarine_sonars.append(submarine.Sonar(origin, now, credit))
                        hull.next_sonar = now + submarine.SONAR_INTERVAL_MS
                        play_sound('water_cast')
        if not self.submarine_torpedoes and not self.submarine_sonars:
            return False
        claimed_targets = set()
        for shot in self.submarine_torpedoes[:]:
            if now < shot.launch_at:
                if hull is not None and hull.pilot is not None:
                    shot.follow(hull.pilot.rect().center)
                continue
            if now >= shot.launch_at + shot.LIFE_MS:
                self.submarine_torpedoes.remove(shot)
                if self._explode_submarine_torpedo(shot, now):
                    return True
                continue
            units = [(enemy, (enemy.rect(),)) for enemy in self.enemies if enemy.y + enemy.h > 0]
            if self.boss:
                boss_rects = tuple(self.boss.hitboxes())
                if boss_rects:
                    units.append((self.boss, boss_rects))
            targets = [rect for _, rects in units for rect in rects]
            if units:
                available = [(unit, rects) for unit, rects in units if unit not in claimed_targets]
                if not available:
                    claimed_targets.clear()
                    available = units
                locked = next(((unit, rects) for unit, rects in available if unit is shot.target), None)
                if locked is not None:
                    chosen_unit, chosen_rects = locked
                else:
                    chosen_unit, chosen_rects = min(
                        available,
                        key=lambda item: min(math.dist(rect.center, (shot.x, shot.y)) for rect in item[1]),
                    )
                shot.target = chosen_unit
                claimed_targets.add(chosen_unit)
                aim_targets = chosen_rects
            else:
                shot.target = None
                aim_targets = targets
            if shot.advance(targets, aim_hitboxes=aim_targets):
                self.submarine_torpedoes.remove(shot)
                if self._explode_submarine_torpedo(shot, now):
                    return True
        for wave in self.submarine_sonars[:]:
            if now <= wave.started_at:
                continue
            if hull is not None and hull.pilot is not None:
                wave.follow(hull.pilot.rect().center)
            if now >= wave.started_at + wave.TRAVEL_MS:
                self.submarine_sonars.remove(wave)
            sector = [(wave.x, wave.y), *wave.outline(now)]
            for enemy in self.enemies[:]:
                if enemy.y + enemy.h > 0 and wave.intersects(enemy.rect(), sector):
                    self._record_combat_damage(enemy, wave.credit, enemy.remaining_health('pistol'))
                    self._kill_enemy(enemy, linked=True, defeat_effect='sonar_break')
            if self.boss and self.boss not in wave.hit:
                hitbox = next((rect for rect in self.boss.hitboxes() if wave.intersects(rect, sector)), None)
                if hitbox is not None:
                    wave.hit.add(self.boss)
                    damage = self._hit_target(self.boss, wave.credit, 'pistol', 10 + round(self.boss.max_hp * .15),
                                              hit_rect=pygame.Rect(*hitbox.center, 1, 1))
                    if damage > 0:
                        self.explosions.append(Explosion(*hitbox.center, (115, 251, 239), 22,
                                                         element='sonar_hit'))
            if self._settle_boss_if_killed():
                return True
        return False

    def _explode_submarine_torpedo(self, shot, now=None):
        now = config.game_ticks() if now is None else now
        radius = shot.BLAST_RADIUS
        damage = shot.BASE_DAMAGE * self._attack_damage_mult(getattr(shot, 'owner', None), now)
        explosion = Explosion(shot.x, shot.y, (255, 159, 61), 36, element='torpedo')
        explosion.shockwave_radius = radius
        self.particles.append(Particle(shot.x, shot.y, (255, 211, 112), 26))
        play_sound('grenade')
        for enemy in self.enemies[:]:
            if circle_hits_rect(enemy.rect(), shot.x, shot.y, radius):
                self._hit_target(enemy, shot.credit, 'pistol', damage)
                if enemy.is_killed('pistol'):
                    self._kill_enemy(enemy)
        if self.boss:
            hitbox = next((rect for rect in self.boss.hitboxes()
                           if circle_hits_rect(rect, shot.x, shot.y, radius)), None)
            if hitbox is not None:
                self._hit_target(self.boss, shot.credit, 'pistol', damage,
                                 hit_rect=pygame.Rect(*hitbox.center, 1, 1))
        self.explosions.append(explosion)
        return self._settle_boss_if_killed()

    def _grant_team_haste(self, now, duration):
        for player in self.players:
            player.apply_fire_speed_buff('gift_speed_until', now, duration)
        play_sound('level_up')

    def _nearby_lightning_targets(self, x, y, *, reach=None):
        targets = self.enemies[:]
        if self.boss and self.boss.entered:
            targets.append(self.boss)
        if reach is None:
            reach = min(280, config.SCREEN_HEIGHT * .55)
        def point(target):
            if isinstance(target, OrochiBoss):
                return target.lightning_target(x, y)
            return target.x, target.y + target.h // 2
        targets = [e for e in targets if e.y + e.h > 0 and math.dist(point(e), (x, y)) <= reach
                   and (not isinstance(e, OrochiBoss) or e.hitboxes())]
        return sorted(targets, key=lambda e: math.dist(point(e), (x, y)))

    def _fire_radiation_lightning(self, player, now):
        targets = self._nearby_lightning_targets(player.x, player.y, reach=math.inf)[:3]
        if not targets:
            return None
        bolt = Lightning(player.x, player.y, targets,
                         config.SKILL_DAMAGE['lightning'] * self._gift_damage_mult(now)
                         * self._character_skill_damage_mult(player, 'radiation'),
                         enhanced=True)
        bolt.owner = player
        self.lightnings.append(bolt)
        play_sound('lightning')
        return bolt

    def _update_radiation_lightnings(self, now):
        for burst in self.radiation_lightning_bursts[:]:
            owner = burst['owner']
            if (burst['remaining'] <= 0 or owner not in self.players
                    or not getattr(owner, 'alive', True) or owner.character != 'radiation'):
                self.radiation_lightning_bursts.remove(burst)
                continue
            if now < burst['next_at']:
                continue
            burst['remaining'] -= 1
            burst['next_at'] = now + 800
            self._fire_radiation_lightning(owner, now)
            if burst['remaining'] <= 0:
                self.radiation_lightning_bursts.remove(burst)

    def _maybe_fire_gift_lightning(self, now):
        if (self.gift_lightning_remaining <= 0 or now < self.gift_lightning_next
                or now >= self.gift_lightning_icon_until):
            return
        x, y = config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2
        targets = self._nearby_lightning_targets(x, y)[:5 if self.infinite_mode else 3]
        if not targets:
            return
        self.gift_lightning_remaining -= 1
        self.gift_lightning_next = now + 3000
        damage = GIFT_LIGHTNING_DAMAGE * self._gift_damage_mult(now) if self.infinite_mode else 3
        bolt = Lightning(x, y, targets, damage, gift=True)
        bolt.combat_credit = self.gift_lightning_credit
        self.lightnings.append(bolt)
        if not self.gift_lightning_remaining:
            self.gift_lightning_icon_until = now + self.lightnings[-1].lifetime
        play_sound('lightning')

    def _update_lightnings(self, now):
        self.lightnings[:] = [bolt for bolt in self.lightnings if not bolt.is_expired()]
        for bolt in self.lightnings[:]:
            if not bolt.damage or now < bolt.spawn_time + bolt.TRAVEL_MS:
                continue
            boost = self._field_damage_mult(getattr(bolt, 'owner', None), now)
            damage, bolt.damage = bolt.damage * boost, 0
            credit = (getattr(bolt, 'combat_credit', None) if bolt.gift
                      else attack_credit(getattr(bolt, 'owner', None), 'radiation'))
            for target in bolt.targets:
                boss = target is self.boss
                if not boss and target not in self.enemies:
                    continue
                if self._show_immune(target, now):
                    continue
                amount = 2 * boost if boss and bolt.gift and not self.infinite_mode else damage
                if isinstance(target, OrochiBoss):
                    hitbox = target.lightning_hitbox(bolt.start_x, bolt.start_y)
                    if hitbox is None:
                        continue
                    self._hit_target(target, credit, 'sniper', amount, hit_rect=hitbox)
                else:
                    self._hit_target(target, credit, 'sniper', amount)
                if not boss:
                    self._spawn_hit_effect(target.x, target.y + target.h // 2, (255, 95, 45), target.is_large)
                    self._play_skill_hit_sound(now)
                if boss:
                    if self._settle_boss_if_killed():
                        return
                elif target.is_killed('sniper'):
                    self._kill_enemy(target)
                    if self.state not in (GameState.PLAYING, GameState.BOSS_FIGHT):
                        return

    def _explode_enemy_bomb(self, p, now):
        radius = getattr(p, 'explode_radius', 72)
        if hasattr(p, 'minion_bomb_lane'):
            blast = Explosion(p.x, p.y, (255, 126, 58), 0, element='minion_bomb')
            blast.shockwave_radius = radius
        else:
            blast = Explosion(p.x, p.y, (255, 95, 35), 34)
        self.explosions.append(blast)
        self.particles.append(Particle(p.x, p.y, (255, 210, 80), 26))
        hit_player = None
        for player in self.players:
            pr = player.rect()
            closest_x = max(pr.left, min(p.x, pr.right))
            closest_y = max(pr.top, min(p.y, pr.bottom))
            if math.hypot(p.x - closest_x, p.y - closest_y) <= radius:
                hit_player = player
                break
        if hit_player and not self._player_is_invincible(now):
            self._apply_niu_ice_axe_effect(p, hit_player, now)
            return self._damage_player(now, getattr(p, 'damage', 1),
                                       getattr(p, 'blast_reason', '被小粽粽炸弹击败！'), hit_feedback=True,
                                       knockback=self._blast_knockback(p, hit_player.rect()))
        return False

    @staticmethod
    def _blast_knockback(projectile, rect):
        distance = getattr(projectile, 'blast_knockback_distance', 0)
        if not distance:
            return None
        dx, dy = rect.centerx - projectile.x, rect.centery - projectile.y
        if not (dx or dy):
            dx, dy = projectile.x - projectile.prev_x, projectile.y - projectile.prev_y
            if not (dx or dy):
                angle = math.radians(projectile.angle)
                dx, dy = math.sin(angle), math.cos(angle)
        return dx, dy, distance

    def _apply_niu_ice_axe_effect(self, projectile, player, now):
        if (isinstance(self.boss, NiuBoss) and isinstance(projectile, ReturningAxe)
                and not projectile.red and not self._player_is_invincible(now)):
            freeze = 1000 if self.infinite_mode else (0, 300, 500)[self._campaign_tier()]
            player.niu_freeze_until = max(player.niu_freeze_until, now + freeze)
            player.niu_slow_until = max(player.niu_slow_until, now + (3000 if self.infinite_mode else 1500))

    def _gift_damage_mult(self, now):
        if now >= self.gift_fire_until:
            return 1.0
        return 2.0 if self.infinite_mode else 1.25

    @property
    def _damage_bonus_multiplier(self):
        return 1 + self.damage_bonus_percent / 100

    def _field_damage_mult(self, player, now):
        multiplier = self._damage_bonus_multiplier
        if player:
            multiplier *= player.damage_multiplier(now)
        if now < self.enemy_freeze_until:
            multiplier *= self._ice_field_damage_multiplier
        return multiplier

    def _character_skill_damage_mult(self, player, character_key=None):
        if not player:
            return 1.0
        key = character_key or getattr(player, 'character', None)
        level = getattr(player, 'character_upgrades', {}).get(key, 0) if key else 0
        return 1.0 + config.CHARACTER_SKILL_DAMAGE_PER_LEVEL * level

    def _attack_damage_mult(self, player, now):
        return self._field_damage_mult(player, now) * self._gift_damage_mult(now)

    def _blocked_by_fire_wall(self, rect, wall_rects=None):
        wall_rects = wall_rects if wall_rects is not None else [fw.rect() for fw in self.fire_walls]
        return any(rect.colliderect(fr) for fr in wall_rects)

    def _block_enemy_with_fire_walls(self, e, wall_rects=None):
        if e.temple_kind == 'rift':
            return
        er = e.rect()
        wall_rects = wall_rects if wall_rects is not None else [fw.rect() for fw in self.fire_walls]
        for fr in wall_rects:
            if er.colliderect(fr):
                e.y = fr.top - e.h
                self._interrupt_ocean_skill(e, config.game_ticks())
                return

    def _pull_projectiles_to_storms(self, projectiles):
        if not self.magnetic_storms or not projectiles:
            return
        now = config.game_ticks()
        for p in projectiles[:]:
            if getattr(p, 'unblockable', False) or getattr(p, 'detonate_at', 0):
                continue
            for ms in self.magnetic_storms:
                if not ms.can_pull(now):
                    continue
                if ms.contains_projectile(p):
                    ms.pull_projectile(p)
                    if math.hypot(ms.x - p.x, ms.y - p.y) < 18:
                        projectiles.remove(p)
                    break

    def _blocked_by_ice_floor(self, projectile):
        if not self.ice_floors:
            return False
        now = config.game_ticks()
        for ice in self.ice_floors[:]:
            if ice.block_projectile(projectile):
                if not ice.alive:
                    self._shatter_ice_floor(ice, now)
                return True
        return False

    def _shatter_ice_floor(self, ice, now):
        if ice in self.ice_floors:
            self.ice_floors.remove(ice)
        self._finish_skill_effect(getattr(ice, 'owner', None), getattr(ice, 'skill_type', None), now)
        sx, sy = ice.x, ice.y
        slow_radius = ice.freeze_radius + 50
        for e in self.enemies[:]:
            if math.hypot(e.x - sx, e.y + e.h // 2 - sy) <= slow_radius:
                if self._show_immune(e, now):
                    continue
                e.apply_slow(now, 3000, 0.5)
        self.particles.append(Particle(sx, sy, (120, 205, 255), 22))
        self.explosions.append(Explosion(sx, sy, (105, 195, 255), 20))

    def _explode_magnetic_storm(self, ms, include_boss=False):
        now = config.game_ticks()
        damage = config.SKILL_DAMAGE['infinite_storm' if self.infinite_mode else 'magnetic_storm']
        owner = getattr(ms, 'owner', None)
        damage *= self._attack_damage_mult(owner, now) * self._character_skill_damage_mult(owner, 'radiation')
        credit = attack_credit(owner, 'radiation')
        color = MagneticStorm.COLOR
        explosion = Explosion(ms.x, ms.y, color, 34, element='magnetic_storm')
        explosion.shockwave_radius = ms.radius
        self.explosions.append(explosion)
        self.particles.append(Particle(ms.x, ms.y, color, 30))
        self.particles.append(Particle(ms.x, ms.y, (120, 235, 255), 14))
        player_bounds = self._player_horizontal_limits(self.player)
        for e in self.enemies[:]:
            ex, ey = e.x, e.y + e.h // 2
            dist = math.hypot(ex - ms.x, ey - ms.y)
            if dist >= ms.radius:
                continue
            if self._show_immune(e):
                continue
            self._hit_target(e, credit, 'pistol', damage)
            if e.temple_kind != 'rift' and now >= self.enemy_freeze_until:
                if dist < 1:
                    dx, dy = 0, -1
                else:
                    dx, dy = (ex - ms.x) / dist, (ey - ms.y) / dist
                force = int(92 * (1 - dist / ms.radius)) + 28
                left, right = e.horizontal_limits(player_bounds)
                previous = e.x, e.y
                e.x = max(left, min(right, e.x + dx * force))
                e.y = max(-e.h, min(config.GAME_AREA_BOTTOM - e.h, e.y + dy * force))
                if (e.x, e.y) != previous:
                    self._interrupt_ocean_skill(e, now)
                e.apply_slow(now, 900, 0.45)
            self._spawn_hit_effect(ex, ey, color, e.is_large)
            if e.is_killed('pistol'):
                self._kill_enemy(e)
        hitbox = self._boss_hitbox_in_radius(ms.x, ms.y, ms.radius) if include_boss and self.boss else None
        play_sound('storm_blast')
        if hitbox:
            self._hit_target(self.boss, credit, 'pistol', damage, hit_rect=hitbox)
            self._settle_boss_if_killed()

    def _update_magnetic_storms(self, now, include_boss=False):
        for ms in self.magnetic_storms[:]:
            if ms.should_explode(now):
                ms.exploded = True
                self._explode_magnetic_storm(ms, include_boss)
                if ms in self.magnetic_storms:
                    self.magnetic_storms.remove(ms)
                    self._finish_skill_effect(getattr(ms, 'owner', None), getattr(ms, 'skill_type', None), now)
                continue
            if ms.is_expired():
                self.magnetic_storms.remove(ms)
                self._finish_skill_effect(getattr(ms, 'owner', None), getattr(ms, 'skill_type', None), now)
                continue
            damage_now = ms.can_damage(now)
            owner = getattr(ms, 'owner', None)
            multiplier = self._attack_damage_mult(owner, now) * self._character_skill_damage_mult(owner, 'radiation')
            credit = attack_credit(owner, 'radiation')
            hitbox = self._boss_hitbox_in_radius(ms.x, ms.y, ms.radius) if include_boss and damage_now and self.boss else None
            if hitbox:
                self._hit_target(self.boss, credit, 'pistol', 1.0 * multiplier, hit_rect=hitbox)
                if self._settle_boss_if_killed():
                    return
            for e in self.enemies[:]:
                if ms.contains(e):
                    if self._show_immune(e, now):
                        continue
                    if e.temple_kind != 'rift' and now >= self.enemy_freeze_until and ms.can_pull(now):
                        previous = e.x, e.y
                        ms.pull(e)
                        if (e.x, e.y) != previous:
                            self._interrupt_ocean_skill(e, now)
                    if damage_now:
                        self._hit_target(e, credit, 'pistol', 1.0 * multiplier)
                        self._spawn_hit_effect(*e.rect().center, MagneticStorm.COLOR, e.is_large)
                        self._play_skill_hit_sound(now)
                        if e.is_killed('pistol'):
                            self._kill_enemy(e)

    def _boss_hitbox_in_radius(self, x, y, radius, *, source='skill'):
        if not self.boss:
            return None
        boxes = self.boss.hitboxes(source=source) if isinstance(self.boss, ZongBoss) else self.boss.hitboxes()
        for br in boxes:
            closest_x = max(br.left, min(x, br.right))
            closest_y = max(br.top, min(y, br.bottom))
            if math.hypot(x - closest_x, y - closest_y) <= radius:
                return br
        return None

    def _skill_cooldown(self, campaign_ms, infinite_ms):
        if self.infinite_mode:
            return infinite_ms
        if self.difficulty and self.difficulty.name == '自定义':
            return round(campaign_ms * self.difficulty.skill_cd_mult)
        return campaign_ms + (-1000, 0, 1000)[self._campaign_tier()]

    def _activate_skill(self, sk, player=None):
        player = player or self.player
        now = config.game_ticks()
        base_cooldowns = {'fire_wall': 6000, 'fireball': 8000, 'ice_floor': 6000, 'ice_balls': 8000,
                          'lightning': 7000, 'magnetic_storm': 10000, 'water_heal': 10000,
                          'water_boost': 10000}
        infinite_cooldowns = {'fire_wall': 3000, 'fireball': 4000, 'ice_floor': 3000, 'ice_balls': 4000,
                              'lightning': 3000, 'magnetic_storm': 5000, 'water_heal': 6000,
                              'water_boost': 5000}
        cd_ms = self._skill_cooldown(base_cooldowns[sk.skill_type], infinite_cooldowns[sk.skill_type])
        if not self._skill_ready(player, sk.skill_type, now): return
        px, py = player.x, player.y - 28
        st = sk.skill_type
        if st == 'fire_wall':
            lifetime = 2500 if self.infinite_mode else 4000
            fw = FireWall(px, max(100, py - 40), lifetime)
            fw.owner = player; fw.skill_type = st
            self._start_skill_effect(player, st, cd_ms, lifetime, now)
            self.fire_walls.append(fw)
            play_sound('fire_cast')
        elif st == 'fireball':
            self._start_skill_effect(player, st, cd_ms, 2500, now)
            cast_damage = {}
            shot_speed = 7
            for angle in (-32, 0, 32):
                shot = SkillProjectile(px, py, angle, shot_speed, 'fireball', piercing=True, owner=player, skill_type=st)
                shot.cast_damage = cast_damage
                self.skill_projectiles.append(shot)
            for angle in (-16, 16):
                self.skill_projectiles.append(SkillProjectile(
                    px, py, angle, shot_speed, 'fire_rocket', owner=player, skill_type=st))
            play_sound('fire_cast')
        elif st == 'ice_floor':
            ice = IceFloor(px, py)
            ice.owner = player; ice.skill_type = st
            self._start_skill_effect(player, st, cd_ms, 8000 if self.infinite_mode else 5000, now)
            self.ice_floors.append(ice)
            play_sound('ice_cast')
        elif st == 'ice_balls':
            self._start_skill_effect(player, st, cd_ms, 2500, now)
            cast_damage = {}
            for angle in (-56, -40, -24, -8, 8, 24, 40, 56):
                shot = SkillProjectile(px, py, angle, 6, 'ice_ball', owner=player, skill_type=st)
                shot.cast_damage = cast_damage
                self.skill_projectiles.append(shot)
            play_sound('ice_cast')
        elif st == 'lightning':
            bolt = self._fire_radiation_lightning(player, now)
            if bolt:
                self._start_skill_effect(player, st, cd_ms, 3200 + bolt.lifetime, now)
                self.radiation_lightning_bursts.append({
                    'owner': player,
                    'remaining': 4,
                    'next_at': now + 800,
                })
        elif st == 'magnetic_storm':
            ms = MagneticStorm(px, max(120, player.y - 170))
            ms.owner = player; ms.skill_type = st
            self._start_skill_effect(player, st, cd_ms, 3000, now)
            self.magnetic_storms.append(ms)
            play_sound('storm')
        elif st == 'water_heal':
            self._start_skill_effect(player, st, cd_ms, 0, now)
            for target in self.players:
                self._apply_water_heal(target, now)
            record_nameplate(self.skill_nameplates, 'water_k', player, now)
            play_sound('water_cast')
        elif st == 'water_boost':
            duration = self._water_boost_duration()
            self._start_skill_effect(player, st, cd_ms, duration, now)
            for target in self.players:
                target.apply_fire_speed_buff('water_boost_until', now, duration)
            record_nameplate(self.skill_nameplates, 'water_l', player, now)
            play_sound('level_up')

    def _activate_radiation_laser(self, player=None):
        now = config.game_ticks()
        cd_mult = self.difficulty.skill_cd_mult if self.difficulty else 1.0
        self._expire_radiation_lasers(now, cd_mult)
        candidates = (player,) if player else self.players
        for player in candidates:
            if player.character != 'radiation' or now < player.geyser_lift_until:
                continue
            active = next((laser for laser in self.radiation_lasers if laser.owner is player and not laser.is_expired(now)), None)
            if active:
                active.whip(now)
                play_sound('laser')
                return
            skill_type = 'radiation_laser'
            cd_ms = self._skill_cooldown(12000, 6000)
            if now < player.skill_cooldowns.get(skill_type, 0):
                return
            player.animation_skill = 'radiation_laser'
            player.animation_skill_at = now
            laser = RadiationLaser(player, 3000)
            laser.muzzle_effect = random.randrange(len(laser.MUZZLE_COLORS))
            laser.damage_interval = 250
            laser.cooldown_ms = cd_ms
            self.radiation_lasers.append(laser)
            self._roll_character_field(player, now)
            self._flash_skill(player, now)
            play_sound('laser')
            return

    def _activate_dart_shield(self, player):
        """辐射工程师 R 技能：8 个齿纹飞盘环绕自身 4 秒，结束后向外飞出。"""
        if not player or player.character != 'radiation':
            return
        now = config.game_ticks()
        skill_type = 'dart_shield'
        if now < player.geyser_lift_until or not self._skill_ready(player, skill_type, now):
            return
        if any(s.owner is player and not s.is_gone(now) for s in self.dart_shields):
            return
        cd_ms = self._skill_cooldown(12000, 6000)
        duration = 4000
        self._start_skill_effect(player, skill_type, cd_ms, duration, now)
        self.dart_shields.append(SpinningDarts(player, duration))
        play_sound('dart_cast')

    # ═══ Update ═══════════════════════════════════════════════════════════════
    def update(self):
        now = config.game_ticks()
        if self.state == GameState.OPENING:
            if self.opening.elapsed() >= OPENING_CUTS[-1]:
                self._finish_opening()
            return
        if self.state == GameState.ENDING:
            if self.ending.elapsed() >= self.ending.duration:
                self.reset()
                start_music()
            return
        if self.state == GameState.VICTORY:
            self._update_combat_effects()
            if now >= self.victory_end:
                self.reset()
                start_music()
            return
        if self.state == GameState.INFINITE_CONTINUE:
            self._update_infinite_continue(pygame.time.get_ticks())
            return
        if self.state == GameState.PAID_REVIVE:
            if self.exit_hold_progress(pygame.time.get_ticks()) == 1:
                self._exit_hold = None
                self.state = GameState.GAME_OVER
            return
        if self.state in (GameState.INFINITE_COUNTDOWN, GameState.INFINITE_REVIVING):
            if pygame.time.get_ticks() >= self.infinite_countdown_end:
                self._finish_revive(now)
            return
        if self.state == GameState.PLAYING and not self.infinite_mode and self._boss_starts_immediately():
            if not self.campaign_boss_intro_active():
                self._trigger_boss()
            return
        in_combat = self.state in (GameState.PLAYING, GameState.BOSS_FIGHT)
        if in_combat:
            self._update_character_fields(now)
        if self.infinite_mode or in_combat:
            self._expire_active_skills(now)
        if self.state == GameState.BOSS_FIGHT and self.finale_whale:
            whale = self.finale_whale
            if whale.swallowing:
                if not whale.origins:
                    play_sound('whale_call')
                whale.advance_inhale(self, now)
                return
            if whale.phase == 'escaping':
                if now - whale.phase_at >= 550:
                    whale.emerge(self, now)
                    self.last_spawn_time = now
                    self._reset_trench_cannons(now)
                return
        if in_combat and not self._whale_is_swallowing():
            for player in self.players:
                player.update_geyser_lift(now, visual_scale=self._player_visual_scale(player))
        if self.infinite_mode or in_combat:
            self._maybe_fire_gift_lightning(now)
            if in_combat and not self._whale_is_swallowing():
                self._update_radiation_lightnings(now)
            self._update_lightnings(now)
        if self.state == GameState.LEVEL_TRANSITION:
            self._update_combat_effects()
            if now >= self.level_transition_end:
                if self.infinite_mode:
                    self._finish_infinite_level_transition(now)
                else:
                    self._start_level(self.current_level + 1)
                    self.level_fade_in_until = self._level_title_ticks() + LEVEL_FADE_MS
            return
        if self.state == GameState.PLAYING and self.difficulty and not self._boss_starts_immediately():
            self.background_scroll_ticks += 1
            if self.background_scroll_ticks >= BACKGROUND_SCROLL_TICKS:
                if self.infinite_mode:
                    self._trigger_infinite_boss()
                else:
                    self._trigger_boss()
                return
        elif (self.state == GameState.BOSS_FIGHT and self._scrolls_background()
              and self._boss_starts_immediately() and self.background_scroll_ticks < BACKGROUND_SCROLL_TICKS):
            self.background_scroll_ticks += 1
        if self.state == GameState.PLAYING: self._update_playing(now)
        elif self.state == GameState.BOSS_FIGHT: self._update_boss_fight(now)

    def _nearest_player(self, x, y=None):
        players = self.players
        if len(players) == 1:
            return players[0]
        if y is None:
            return min(players, key=lambda player: abs(player.x - x))
        return min(players, key=lambda player: (player.x - x) ** 2 + (player.y - y) ** 2)

    def _hit_player(self, rect):
        for player in self.players:
            if rect.colliderect(player.rect()):
                return player
        return None

    def _hit_by_projectile(self, projectile):
        """Use the same precise telegraph/ring/beam collision in every runtime."""
        hits_rect = getattr(projectile, 'hits_rect', None)
        if hits_rect is None:
            return self._hit_player(projectile.rect())
        hit_players = getattr(projectile, '_hit_players', ())
        return next((player for player in self.players
                     if player not in hit_players and hits_rect(player.rect())), None)

    def _player_invincible_until(self, player):
        if self.online_view:
            return getattr(player, 'invincible_until', 0)
        return self.player_invincible_until

    def _player_is_invincible(self, now):
        return now < self.player_invincible_until

    def _fire_shield_impact(self, player, now, *, sound=False):
        player.animation_hit_at = now
        x, y = player.rect().center
        self.explosions.append(Explosion(x, y, (255, 188, 85), 0, element='fire_shield'))
        if sound:
            play_sound('player_hit')

    def _damage_player(self, now, amount, reason, *, hit_feedback=False, knockback=None):
        if self._player_is_invincible(now):
            return False
        if self.player.block_with_fire_shield(amount, now):
            self._fire_shield_impact(self.player, now, sound=hit_feedback)
            return False
        self.player_invincible_until = now + HIT_INVINCIBILITY_MS
        if self._block_with_submarine(self.player, amount, now):
            return False
        self.player_hp -= amount
        if amount > 0:
            self.player.animation_hit_at = now
        if hit_feedback and amount > 0:
            self.player_hit_impact = (pygame.time.get_ticks(), self.player.rect().center)
            play_sound('player_hit')
        if self.player_hp <= 0:
            self._player_defeated(reason)
            return True
        if amount > 0 and knockback is not None:
            self.player.start_knockback(now, knockback)
        return False

    def _resolve_leak(self, enemy, now):
        reason = f'{enemy.edef["name"]} 入侵成功！'
        self.enemies.remove(enemy)
        if enemy.trench_partner:
            enemy.trench_partner.trench_partner = None
            enemy.trench_partner = None
        group = enemy.trench_comb_group
        if group is not None:
            if group.leaked:
                return False
            group.leaked = True
        self.leak_count += 1
        damage = 1 if self.infinite_mode else (1, 1, 2)[self._campaign_tier()]
        return self._damage_player(now, damage, reason)

    def _enemy_contact_damage(self, e):
        if not e.is_large:
            return 1
        return 2 if self.infinite_mode else (1, 2, 2)[self._campaign_tier()]

    def _play_contact_impact(self, player, contact, *, heavy=False):
        x, y = player.rect().clip(contact).center
        self._spawn_hit_effect(x, y, (255, 100, 55), heavy)
        play_sound('player_hit')

    def _boss_contact_boxes(self, now):
        boss = self.boss
        if not boss or (boss.signature and boss.signature.origin is not None):
            return ()
        if isinstance(boss, OrochiBoss) and boss.skill in ('split', 'storm', 'laser'):
            return ()
        if isinstance(boss, ShieldfishBoss) and now < boss.skill_end_at and not boss.rolling(now):
            return ()
        return boss.hitboxes()

    def _damage_boss_contact(self, player, contact, now, reason):
        boss = self.boss
        knockback = boss.contact_knockback(now)
        vulnerable = not self._player_is_invincible(now)
        if knockback is not None:
            if not vulnerable or player in boss.knockback_contacts:
                return False
            boss.knockback_contacts.add(player)
        if vulnerable:
            self._play_contact_impact(player, contact, heavy=True)
        if knockback is None:
            self._move_player(player, 0, contact.bottom - player.rect().top + 2)
        return self._damage_player(now, 2, reason, knockback=knockback)

    def _damage_player_on_contacts(self, now):
        for e in self.enemies[:]:
            if now - e.last_contact_damage_time < CONTACT_DAMAGE_COOLDOWN:
                continue
            contact = e.contact_rect(now)
            if contact is None:
                continue
            if not self._player_is_invincible(now) and self._hit_player(contact):
                e.last_contact_damage_time = now
                amount = self._enemy_contact_damage(e)
                self._play_contact_impact(self.player, contact, heavy=e.is_large)
                if self._damage_player(now, amount, f'被{e.edef["name"]}撞击击败！'):
                    return True
        contact = next((box for box in self._boss_contact_boxes(now) if self._hit_player(box)), None)
        if contact and not self._player_is_invincible(now):
            return self._damage_boss_contact(self.player, contact, now, f'被{self.boss.name}撞击击败！')
        return False

    def _skill_projectile_damage(self, projectile, target, now):
        char_key = {'fireball': 'fire', 'fire_rocket': 'fire', 'ice_ball': 'ice'}.get(projectile.ptype)
        skill_mult = self._character_skill_damage_mult(projectile.owner, char_key)
        damage = projectile.damage * skill_mult * self._gift_damage_mult(now)
        ledger = getattr(projectile, 'cast_damage', None)
        if ledger is not None:
            cap = config.CAMPAIGN_CAST_DAMAGE_CAP[projectile.ptype] * skill_mult
            dealt = ledger.get(target, 0)
            damage = min(damage, cap - dealt)
            ledger[target] = dealt + damage
        return damage * self._field_damage_mult(projectile.owner, now)

    def _hit_enemy_with_fireball(self, sp, e, now):
        if id(e) in sp.hit_targets:
            return
        if self._show_immune(e, now):
            sp.hit_targets.add(id(e))
            return
        self._hit_target(e, sp.combat_credit, 'sniper', self._skill_projectile_damage(sp, e, now))
        sp.hit_targets.add(id(e))
        sp.damage *= 0.7
        self._spawn_hit_effect(sp.x, sp.y, (255, 130, 35), e.is_large, element='fire')
        self._play_skill_hit_sound(now)
        if e.is_killed('sniper'):
            self._kill_enemy(e)

    def _hit_boss_with_fireball(self, sp):
        if not self.boss or id(self.boss) in sp.hit_targets:
            return
        now = config.game_ticks()
        damage = self._skill_projectile_damage(sp, self.boss, now)
        self._hit_target(self.boss, sp.combat_credit, 'sniper', damage, hit_rect=sp.rect())
        sp.hit_targets.add(id(self.boss))
        sp.damage *= 0.7
        self._settle_boss_if_killed()

    def _explode_fire_rocket(self, sp, now, include_boss=False, *, radius=44):
        weapon_shot = isinstance(sp, Bullet)
        owner = sp.source_player if weapon_shot else sp.owner
        credit = self._bullet_combat_credit(sp) if weapon_shot else sp.combat_credit
        damage = sp.damage * self._attack_damage_mult(owner, now)
        if not weapon_shot:
            damage *= self._character_skill_damage_mult(owner, 'fire')
        if weapon_shot:
            explosion = Explosion(sp.x, sp.y, (70, 176, 255), 28, element='sniper_plasma')
        else:
            explosion = Explosion(sp.x, sp.y, (255, 123, 36), 16, element='fire')
        explosion.shockwave_radius = radius
        self.explosions.append(explosion)
        for enemy in self.enemies[:]:
            rect = enemy.rect()
            x = max(rect.left, min(sp.x, rect.right))
            y = max(rect.top, min(sp.y, rect.bottom))
            if math.hypot(x - sp.x, y - sp.y) <= radius and not self._show_immune(enemy, now):
                self._hit_target(enemy, credit, 'sniper', damage)
                if not weapon_shot:
                    self._spawn_hit_effect(x, y, (255, 123, 36), enemy.is_large, element='fire')
                if enemy.is_killed('sniper'):
                    self._kill_enemy(enemy)
        if include_boss and self.boss:
            source = 'bullet' if weapon_shot else 'skill'
            hitbox = self._boss_hitbox_in_radius(sp.x, sp.y, radius, source=source)
            if hitbox:
                self._hit_target(self.boss, credit, 'sniper', damage, source=source, hit_rect=hitbox)
                self._settle_boss_if_killed()
        play_sound('hit')

    def _explode_grenade(self, sp, include_boss=False):
        multiplier = self._attack_damage_mult(sp.owner, config.game_ticks())
        self.explosions.append(Explosion(sp.x, sp.y, (120, 145, 80), 26))
        self.particles.append(Particle(sp.x, sp.y, (225, 210, 130), 18))
        for e in self.enemies[:]:
            if math.hypot(e.x - sp.x, e.y + e.h // 2 - sp.y) <= FISHER_GRENADE_RADIUS:
                if self._show_immune(e):
                    continue
                self._hit_target(e, sp.combat_credit, 'pistol', config.SKILL_DAMAGE['grenade'] * multiplier)
                self._spawn_hit_effect(e.x, e.y + e.h // 2, (225, 210, 130), e.is_large)
                if e.is_killed('pistol'):
                    self._kill_enemy(e)
        if include_boss and self.boss:
            boss_hitbox = self._boss_hitbox_in_radius(sp.x, sp.y, FISHER_GRENADE_RADIUS)
            if boss_hitbox:
                damage = config.SKILL_DAMAGE['grenade' if self.infinite_mode else 'grenade_boss'] * multiplier
                self._hit_target(self.boss, sp.combat_credit, 'pistol', damage, hit_rect=boss_hitbox)
                self._settle_boss_if_killed()
        play_sound('hit')

    def _move_player_from_controls(self, player, keys, now):
        if player.movement_locked(now):
            return
        dx, dy = self.mobile_controls.axis
        if self.desktop_controls:
            key_dx = self._key_pressed(keys, 'p1_right') - self._key_pressed(keys, 'p1_left')
            key_dy = self._key_pressed(keys, 'p1_down') - self._key_pressed(keys, 'p1_up')
            if key_dx or key_dy:
                dx, dy = key_dx, key_dy
        speed = self._player_speed(player, now)
        self._move_player(player, dx * speed, dy * speed)

    def _mobile_fire_active(self):
        return self.mobile_controls.auto_fire or self.mobile_controls.is_pressed('attack')

    def _infinite_density(self):
        return min(14, 6 + self.infinite_boss_index // 2)

    def _infinite_spawn_interval(self):
        progression = config.INFINITE_PROGRESSION
        return max(progression['wave_spawn_min_ms'], progression['wave_spawn_start_ms']
                   - progression['wave_spawn_step_ms'] * self.infinite_boss_index)

    def _wave_enemy_hp(self, definition):
        if self.infinite_mode:
            return self._infinite_enemy_hp(definition)
        solo_hp = config.wave_enemy_hp(definition) + self._campaign_value(config.CAMPAIGN_ENEMY_HP_BONUS)
        return config.round_enemy_hp(solo_hp * self.enemy_hp_mult)

    def _infinite_enemy_hp(self, definition, *, base_mult=1):
        progression = config.INFINITE_PROGRESSION
        first_round_steps = min(self.infinite_boss_index, len(config.INFINITE_BOSS_HP) - 1)
        later_steps = self.infinite_boss_index - first_round_steps
        chapter_bonus = (progression['enemy_hp_start_bonus']
                         + first_round_steps // progression['enemy_hp_first_round_every']
                         + later_steps // progression['enemy_hp_later_every'])
        base_hp = config.wave_enemy_hp(definition) * base_mult
        return config.round_enemy_hp((base_hp + chapter_bonus) * self.enemy_hp_mult)

    def _expire_radiation_lasers(self, now, cd_mult=None):
        if cd_mult is None:
            cd_mult = self.difficulty.skill_cd_mult if self.difficulty else 1.0
        for laser in self.radiation_lasers[:]:
            if not laser.is_expired(now):
                continue
            cd_ms = getattr(laser, 'cooldown_ms', 6000 if self.infinite_mode else 12000)
            laser.owner.skill_display_duration['radiation_laser'] = cd_ms
            laser.owner.skill_cooldowns['radiation_laser'] = now + cd_ms
            self.radiation_lasers.remove(laser)

    def _update_dart_shields(self, now):
        """飞盘环绕：持续伤害触碰的敌人；5秒结束后向外飞出继续伤害，全部离屏后进入CD。"""
        for shield in self.dart_shields[:]:
            shield.update()
            if shield.is_gone(now):
                self.dart_shields.remove(shield)
                self._finish_skill_effect(shield.owner, 'dart_shield', now)
                continue
            if not shield.released and shield.is_expired(now):
                shield.release(now)
                shield.last_damage_times.clear()
                play_sound('dart_burst')
                continue
            damage = (2.0 if shield.released else 1.0) * self._attack_damage_mult(shield.owner, now) * self._character_skill_damage_mult(shield.owner, 'radiation')
            credit = attack_credit(shield.owner, 'radiation')
            for e in self.enemies[:]:
                if shield.hits(e.rect(), now) and shield.can_damage(e, now):
                    if self._show_immune(e, now):
                        continue
                    self._hit_target(e, credit, 'sniper', damage)
                    self._spawn_hit_effect(e.x, e.y + e.h // 2, (180, 60, 80), e.is_large, element='radiation')
                    self._play_skill_hit_sound(now)
                    if e.is_killed('sniper'):
                        self._kill_enemy(e)
                        if self.state not in (GameState.PLAYING, GameState.BOSS_FIGHT):
                            break
            boss_hitbox = next((br for br in self.boss.hitboxes() if shield.hits(br, now)), None) if self.boss else None
            if boss_hitbox and shield.can_damage(self.boss, now):
                previous_hp = self.boss.hp
                self._hit_target(self.boss, credit, 'sniper', damage, hit_rect=boss_hitbox)
                if self.boss.hp < previous_hp:
                    self.boss.apply_slow(now, 300, 0.9)
                if self._settle_boss_if_killed():
                    return

    def _blocked_by_dart_shield(self, rect, now):
        """敌方子弹被旋转飞镖抵挡。"""
        for shield in self.dart_shields:
            if shield.hits(rect, now):
                return shield
        return None

    def _update_radiation_lasers(self, now):
        self._expire_radiation_lasers(now)
        for laser in self.radiation_lasers[:]:
            lr = laser.rect(now)
            multiplier = self._attack_damage_mult(laser.owner, now) * self._character_skill_damage_mult(laser.owner, 'radiation')
            credit = attack_credit(laser.owner, 'radiation')
            for e in self.enemies[:]:
                if lr.colliderect(e.rect()) and laser.can_damage(e, now):
                    if self._show_immune(e, now):
                        continue
                    self._hit_target(e, credit, 'sniper', 1.0 * multiplier)
                    if now >= self.enemy_freeze_until and e.temple_kind != 'rift':
                        laser.push(e, player_bounds=self._player_horizontal_limits(self.player))
                        if e.y < Enemy.ENTRY_END_Y or e.ocean_dash:
                            self._interrupt_ocean_skill(e, now)
                    self._spawn_hit_effect(e.x, e.y + e.h // 2, (120, 255, 120), e.is_large, element='radiation')
                    self._play_laser_hit_sound(now)
                    if e.is_killed('sniper'):
                        self._kill_enemy(e)
                        if self.state not in (GameState.PLAYING, GameState.BOSS_FIGHT):
                            return
            if self.boss and self.boss.collides(lr) and laser.can_damage(self.boss, now):
                previous_hp = self.boss.hp
                self._hit_target(self.boss, credit, 'sniper', 1.0 * multiplier,
                                 hit_rect=lr)
                if self.boss.hp < previous_hp:
                    self.boss.apply_slow(now, 600, 0.85)
                # 激光命中 Boss：灼烧冲击特效 + 音效（节流）
                impact_x = self.boss.x + random.randint(-24, 24)
                impact_y = self.boss.y + self.boss.h // 2 + random.randint(-14, 22)
                self.laser_impacts.append((impact_x, impact_y, now))
                self._play_laser_hit_sound(now)
                if self._settle_boss_if_killed():
                    return

    def _shoot(self, now, player=None):
        player = player or self.player
        if not player.current_weapon:
            return False
        wkey = player.current_weapon; cost = self._bullet_cost(wkey)
        if cost > self.player.gold:
            player.current_weapon = 'pistol'
            return False
        self.player.gold -= cost
        shots = player.shoot(now)
        level = player.weapon_upgrades.get(wkey, 0)
        if wkey == 'shotgun':
            center_count = len(shots) - 2
            base_center_share = center_count / len(shots)
            max_center_share = config.SHOTGUN_MAX_CENTER_DAMAGE_SHARE
            center_share = base_center_share + (max_center_share - base_center_share) * level / config.WEAPON_UPGRADE_LIMIT
        missile = False
        if wkey == 'sniper' and level:
            player.sniper_shots = (player.sniper_shots + 1) % config.SNIPER_MISSILE_INTERVAL
            missile = player.sniper_shots == 0
        for b in shots:
            b.source_player = player
            b.damage = config.CAMPAIGN_BULLET_DAMAGE[wkey]
            b.speed *= config.CAMPAIGN_BULLET_SPEED_MULT
            if now < self.gift_fire_until:
                b.gift_kind = 'fire'
                b.radius = 6
            elif now < self.gift_ice_until:
                b.gift_kind = 'ice'
                b.radius = 6
                if self.infinite_mode:
                    b.damage = max(b.damage, 1 if wkey == 'shotgun' else 2)
            if wkey == 'pistol' and level >= 2:
                b.damage *= 1 + config.PISTOL_DAMAGE_BONUS
                if level >= 3:
                    b.damage *= config.PISTOL_DUAL_SHOT_DAMAGE_MULT
            elif wkey == 'rifle':
                b.damage *= 1 + config.RIFLE_DAMAGE_PER_LEVEL * level
                if level and random.random() < config.RIFLE_RED_CHANCES[level - 1]:
                    b.rifle_explosive = True
                    b.color = (255, 55, 45)
                    b.radius = 30
            elif wkey == 'shotgun':
                share = center_share / center_count if abs(b.angle) <= 6 else (1 - center_share) / 2
                b.damage *= len(shots) * (1 + config.SHOTGUN_DAMAGE_PER_LEVEL * level) * share
            elif missile:
                b.sniper_missile = True
                b.split_count = level
                b.speed = 7
                b.radius = 12
                b.angle = 28 if b.x < config.SCREEN_WIDTH / 2 else -28
                b.max_lifetime = 4500
                b.damage = config.SNIPER_MISSILE_DAMAGE[level - 1]
            elif wkey == 'sniper':
                b.damage += config.SNIPER_DAMAGE_PER_LEVEL * level
        self.bullets.extend(shots)
        self.muzzle_flashes.append((player, now, wkey))
        play_sound(f'shoot_{wkey}')
        return True

    def _advance_bullet(self, bullet, now):
        guided = getattr(bullet, 'sniper_missile', False) or getattr(bullet, 'sniper_submissile', False)
        if guided and now >= getattr(bullet, 'guide_at', 0):
            original = getattr(bullet, 'sniper_original_target', None)
            targets = [box.rect() for box in self.gift_boxes
                       if not box.is_tossing() and box.y + box.radius > 0 and not box.is_offscreen()]
            if not targets:
                targets = [e.rect() for e in self.enemies if e is not original and e.y + e.h > 0
                           and not (self.infinite_mode and self._is_zongzong(e))]
                if self.boss and self.boss is not original and self.boss.hp > 0:
                    targets.extend(box for box in self.boss.hitboxes() if box.bottom > 0)
            if original is not None:
                if original is self.boss and original.hp > 0:
                    original_boxes = original.hitboxes()
                elif original in self.enemies and not (self.infinite_mode and self._is_zongzong(original)):
                    original_boxes = [original.rect()]
                else:
                    original_boxes = []
                bullet.sniper_left_original |= bullet.rect().collidelist(original_boxes) == -1
                bullet.sniper_can_hit_original = bool(original_boxes) and bullet.sniper_left_original and not targets
                if bullet.sniper_can_hit_original:
                    targets = [box for box in original_boxes if box.bottom > 0]
            nearest = min(targets, key=lambda r: (r.centerx - bullet.x) ** 2
                          + (r.centery - bullet.y) ** 2, default=None)
            if nearest:
                desired = math.degrees(math.atan2(nearest.centerx - bullet.x, bullet.y - nearest.centery))
                turn = (desired - bullet.angle + 180) % 360 - 180
                max_turn = 18 if original is not None and bullet.sniper_can_hit_original else 7
                bullet.angle += max(-max_turn, min(max_turn, turn))
        start = bullet.x, bullet.y
        bullet.update()
        return self._blocked_by_trench_shield(bullet, start, now)

    def _blocked_by_trench_shield(self, shot, start, now):
        level = self.infinite_background_level if self.infinite_mode else self.current_level
        if level != 11 or not minion_encounters.hits_trench_shield(self.enemies, shot, start, now):
            return False
        self._spawn_hit_effect(shot.x, shot.y, (116, 232, 252), False, element='radiation')
        return True

    def _detonate_sniper_missile(self, bullet, now, target=None):
        self.bullets.remove(bullet)
        launch_angle = bullet.angle + (180 if target is not None else 0)
        for i in range(bullet.split_count):
            angle = launch_angle + (i - (bullet.split_count - 1) / 2) * 48
            child = Bullet(bullet.x, bullet.y, WEAPON_DEFS['sniper'], 'sniper', bullet.character, angle)
            child.sniper_submissile = True
            child.sniper_original_target = target
            child.sniper_left_original = child.sniper_can_hit_original = False
            child.guide_at = now + 100
            child.spawn_time = now
            child.source_player = bullet.source_player
            child.gift_kind = bullet.gift_kind
            child.damage = bullet.damage * config.SNIPER_SUBMISSILE_DAMAGE_MULT
            child.radius = 6
            child.speed = 7
            self.bullets.append(child)
        if self.infinite_mode and now < bullet.source_player.water_boost_until:
            bullet.damage *= 1.5
        self._explode_fire_rocket(bullet, now, self.state == GameState.BOSS_FIGHT,
                                  radius=config.SNIPER_MISSILE_RADIUS)

    def _bullet_damage(self, b, now, target=None):
        damage = b.damage
        if target is not None and target is getattr(b, 'sniper_original_target', None):
            damage *= config.SNIPER_RETURN_DAMAGE_MULT
        shooter = getattr(b, 'source_player', self.player)
        if self.infinite_mode and now < shooter.water_boost_until:
            damage *= 1.5
        return damage * self._attack_damage_mult(shooter, now)

    def _bullet_combat_credit(self, bullet):
        return attack_credit(getattr(bullet, 'source_player', self.player), bullet.character)

    def _record_combat_damage(self, target, credit, damage):
        if damage > 0:
            target.last_combat_credit = credit
            self.combat_stats.record(credit, damage)

    def _hit_target(self, target, credit, weapon, damage, **kwargs):
        if config.game_ticks() < getattr(target, 'fire_mark_until', 0):
            damage *= 1.2
        if isinstance(target, Enemy):
            before = target.remaining_health(weapon)
            target.hit_by(weapon, damage, **kwargs)
            loss = before - target.remaining_health(weapon)
        else:
            # Orochi's temporary heads have their own HP except during the whale's split trial.
            parts = None
            if isinstance(target, OrochiBoss):
                if target.skill == 'storm':
                    parts = target.head_hp
                elif target.skill == 'split' and not target.bdef.get('whale_trial'):
                    parts = target.split_hp
            before = sum(parts) if parts is not None else max(0, target.hp)
            target.hit_by(weapon, damage, **kwargs)
            loss = before - (sum(parts) if parts is not None else max(0, target.hp))
        self._record_combat_damage(target, credit, loss)
        return loss

    def _detonate_rifle_bullet(self, b, now, target):
        self.bullets.remove(b)
        damage = self._bullet_damage(b, now)
        credit = self._bullet_combat_credit(b)
        if target is self.boss:
            previous_hp = self.boss.hp
            self._hit_target(self.boss, credit, 'rifle', damage, source='bullet', hit_rect=b.rect())
            if self.boss.hp < previous_hp:
                if b.character == 'ice':
                    self.boss.apply_slow(now, 2000, 0.5)
                elif getattr(b, 'gift_kind', None) == 'ice':
                    self.boss.apply_slow(now, 4000, 0.7)
                elif b.character == 'fire':
                    self.boss.fire_mark_until = now + 2000
        else:
            self._apply_bullet_passive(target, b, now)
        explosion = Explosion(b.x, b.y, (255, 80, 35), 26, element='fire')
        explosion.shockwave_radius = config.RIFLE_BLAST_RADIUS
        self.explosions.append(explosion)
        for enemy in self.enemies[:]:
            rect = enemy.rect()
            x = max(rect.left, min(b.x, rect.right))
            y = max(rect.top, min(b.y, rect.bottom))
            if math.hypot(x - b.x, y - b.y) <= config.RIFLE_BLAST_RADIUS and not self._show_immune(enemy, now):
                self._hit_target(enemy, credit, 'rifle', damage)
                self._spawn_hit_effect(x, y, (255, 80, 35), enemy.is_large, element='fire')
                if enemy.is_killed('rifle'):
                    self._kill_enemy(enemy)
        if self.boss:
            hitbox = self._boss_hitbox_in_radius(b.x, b.y, config.RIFLE_BLAST_RADIUS, source='bullet')
            if hitbox:
                self._hit_target(self.boss, credit, 'rifle', damage, source='bullet', hit_rect=hitbox)
                self._settle_boss_if_killed()
        play_sound('grenade')

    def _apply_bullet_passive(self, e, b, now):
        shooter = getattr(b, 'source_player', self.player)
        credit = self._bullet_combat_credit(b)
        if getattr(b, 'gift_kind', None) == 'ice' and self.infinite_mode:
            e.frozen = True
            e.frozen_until = now + 2000
        self._hit_target(e, credit, b.weapon_name, self._bullet_damage(b, now, e))
        if b.character == 'fire':
            e.fire_mark_until = now + 2000
        elif b.character == 'ice':
            e.apply_slow(now, 2000, 0.5)
            e.snowflake_until = now + 900
        elif b.character == 'water':
            e.water_mark_until = now + 2000
        elif b.character == 'radiation':
            e.infected = True
            e.infected_weapon = b.weapon_name
            e.infected_owner = shooter
            e.infected_credit = credit
        if not self.infinite_mode and getattr(b, 'gift_kind', None) == 'ice':
            e.apply_slow(now, 2500, 0.75)
            if not e.is_large and not e.is_zongzong and not e.frozen:
                e.frozen = True
                e.frozen_until = now + 800

    def _bullet_hit_color(self, b):
        if getattr(b, 'gift_kind', None) == 'fire':
            return (255, 105, 35)
        if getattr(b, 'gift_kind', None) == 'ice':
            return (45, 115, 230)
        return WEAPON_DEFS[b.weapon_name].color

    def _character_cost(self, cdef):
        key = next(key for key, item in CHARACTER_DEFS.items() if item is cdef)
        price = config.CAMPAIGN_CHARACTER_PRICES[key][self._campaign_tier()]
        if self.difficulty and self.difficulty.name == '自定义':
            price *= self.difficulty.character_cost_mult
        return math.ceil(price)

    def _advance_ocean_grips(self, now):
        for player in self.players:
            if player.knockback is not None:
                continue
            if player.ocean_push is None:
                if now >= player.ocean_grip_until:
                    player.ocean_grip = None
                continue
            dx, dy = player.ocean_push
            end_x, end_y = player.x + dx, player.y + dy
            self._move_player(player, dx, dy)
            if not (math.isclose(player.x, end_x) and math.isclose(player.y, end_y)):
                player.ocean_push = player.ocean_grip = None
                player.ocean_grip_until = 0
                player.ocean_grace_until = now + OCEAN_GRIP_GRACE_MS

    def _update_enemies(self, now, fire_wall_rects):
        self._advance_ocean_grips(now)
        for player in self.players:
            if player.knockback is not None:
                before = (player.x, player.y)
                dx, dy = player.knockback_step(now)
                self._move_player(player, dx, dy)
                if (dx or dy) and (player.x, player.y) == before:
                    player.knockback = None
        frozen = now < self.enemy_freeze_until
        if not frozen:
            self._update_temple_enemies(now)
        speed_multiplier = self._enemy_speed_multiplier()
        player_bounds = self._player_horizontal_limits(self.player)
        burn_damage_mult = self._field_damage_mult(None, now) * self._gift_damage_mult(now)
        for e in self.enemies[:]:
            left, right = e.horizontal_limits(player_bounds)
            if not left <= e.x <= right:
                e.x = max(left, min(right, e.x))
                self._interrupt_ocean_skill(e, now)
            elif ((e.ocean_dash_target and not left <= e.ocean_dash_target[0] <= right)
                  or (e.ocean_dash and not left <= e.ocean_dash[2] <= right)):
                self._interrupt_ocean_skill(e, now)
            target = self._nearest_player(e.x, e.y) if e.chase_color is not None or e.temple_kind == 'worm' else None
            previous_burn_hits = e.burn_hits
            previous_hp = e.remaining_health('pistol') if e.burning and e.burn_damage else None
            # A warning holds movement, so cancel it if the enemy needs to re-enter the field.
            invalid_warning = e.special_attack_at and (e.y < Enemy.ENTRY_END_Y or not self._special_enemy_attack(e))
            if (e.frozen and now < e.frozen_until) or invalid_warning:
                self._interrupt_ocean_skill(e, now)
            if frozen and e.ocean_dash:
                e.ocean_dash = None
                e.ocean_action_until = 0
            dashing = e.ocean_dash is not None
            holding = bool(e.special_attack_at or dashing or now < e.ocean_action_until and
                           e.edef['key'] in ('octopus', 'shark', 'ancient_nautilus'))
            e.update(target, speed_multiplier=0 if holding else speed_multiplier, field_frozen=frozen,
                     burn_damage_mult=burn_damage_mult * self._character_skill_damage_mult(e.burn_owner, 'fire'),
                     player_bounds=player_bounds)
            if e.burn_hits > previous_burn_hits:
                if previous_hp is not None:
                    self._record_combat_damage(e, getattr(e, 'burn_credit', None),
                                               previous_hp - e.remaining_health('pistol'))
                self._spawn_hit_effect(*e.rect().center, (255, 130, 35), e.is_large, element='fire')
                self._play_skill_hit_sound(now)
            if frozen:
                continue
            if dashing:
                self.enemy_projectiles.extend(minion_encounters.advance_rush(e, now))
            self._block_enemy_with_fire_walls(e, fire_wall_rects)
            if not dashing:
                if e.ocean_burst_left:
                    self._advance_ocean_burst(e, now)
                elif self._enemy_can_attack(e, now):
                    self.enemy_projectiles.extend(self._enemy_shots(e, now))
            if e.reached_bottom() and self._resolve_leak(e, now):
                return True
        return False

    @staticmethod
    def _interrupt_ocean_skill(enemy, now):
        if enemy.special_attack_at or enemy.ocean_burst_left or enemy.ocean_dash:
            enemy.ocean_opening_at = enemy.special_attack_at = enemy.ocean_burst_left = 0
            enemy.ocean_burst_at = 0
            enemy.special_target = enemy.ocean_dash = enemy.ocean_dash_target = None
            enemy.last_attack_time = now
        enemy.ocean_action_until = 0

    @staticmethod
    def _aim_ocean_skill(enemy, skill):
        x, y = ocean_skill_origin(enemy)
        px, py = enemy.special_target.rect().center
        aim = math.degrees(math.atan2(px - x, py - y))
        # Point one of the two inner shots of an even spread directly at the target.
        angles = skill['angles']
        center = (len(angles) - 1) // 2 if aim < 0 else len(angles) // 2
        enemy.special_aim = aim - angles[center]

    def _advance_ocean_burst(self, enemy, now):
        if now < enemy.ocean_burst_at or enemy.frozen:
            return
        skill = self._special_enemy_attack(enemy)
        if not skill:
            self._interrupt_ocean_skill(enemy, now)
            return
        if skill['retarget']:
            if enemy.special_target not in self.players:
                enemy.special_target = self._nearest_player(enemy.x, enemy.y)
            self._aim_ocean_skill(enemy, skill)
        self.enemy_projectiles.extend(make_ocean_shots(enemy, skill))
        enemy.ocean_action_until = now + 260
        enemy.ocean_burst_left -= 1
        enemy.ocean_burst_at = now + skill['burst'][1]
        if not enemy.ocean_burst_left:
            enemy.special_target = None

    def _update_enemy_projectiles(self, now, fire_wall_rects):
        self._pull_projectiles_to_storms(self.enemy_projectiles)
        for ep in self.enemy_projectiles[:]:
            target = self._nearest_player(ep.x, ep.y)
            ocean_shot = isinstance(ep, OceanSkillShot)
            if ocean_shot and ep.homing:
                tracked = ep.homing_target
                target_x, target_y = tracked.rect().center if tracked in self.players else (None, None)
            else:
                target_x, target_y = target.x, target.y
            ep.update(target_x=target_x, target_y=target_y)
            if not ep.alive:
                if (getattr(ep, 'bomb', False)
                        and (not hasattr(ep, 'minion_bomb_lane') or getattr(ep, 'proximity_detonated', False))
                        and self._explode_enemy_bomb(ep, now)):
                    return True
                self.enemy_projectiles.remove(ep)
            elif not getattr(ep, 'unblockable', False) and fire_wall_rects and self._blocked_by_fire_wall(ep.rect(), fire_wall_rects):
                self.enemy_projectiles.remove(ep)
            elif not getattr(ep, 'unblockable', False) and self.ice_floors and self._blocked_by_ice_floor(ep):
                self.enemy_projectiles.remove(ep)
            elif not getattr(ep, 'unblockable', False) and self.dart_shields and self._blocked_by_dart_shield(ep.block_rect(), now):
                self._spawn_hit_effect(ep.x, ep.y, (140, 255, 150), False)
                self.enemy_projectiles.remove(ep)
            elif ocean_shot and (fragments := ep.shatter_near(target)):
                self.enemy_projectiles.remove(ep)
                self.enemy_projectiles.extend(fragments)
                self._spawn_hit_effect(ep.x, ep.y, (255, 226, 159), element='pearl')
            elif getattr(ep, 'bomb', False) and self._hit_player(ep.rect()):
                self.enemy_projectiles.remove(ep)
                if self._explode_enemy_bomb(ep, now): return True
            elif (hit_player := (self._hit_by_projectile(ep) if ocean_shot
                                 else self._hit_player(ep.rect()))):
                if ocean_shot and ep.motion == 'strike':
                    ep.strike_spent = True
                else:
                    self.enemy_projectiles.remove(ep)
                if self._resolve_enemy_shot(ep, hit_player, now):
                    return True
        return False

    def _update_fire_walls(self, now):
        for fw in self.fire_walls[:]:
            if fw.is_expired():
                self.fire_walls.remove(fw)
                self._finish_skill_effect(getattr(fw, 'owner', None), getattr(fw, 'skill_type', None), now)
        return False

    def _update_playing(self, now):
        if self.desktop_controls:
            # Refresh held keys during catch-up updates without draining queued events.
            pygame.event.pump()
        keys = pygame.key.get_pressed()
        self._move_player_from_controls(self.player, keys, now)
        self._expire_water_temp_hp(now)
        if self._update_submarine(now):
            return
        self._update_salvage(now)
        if (self._mobile_fire_active() or self._key_pressed(keys, 'p1_shoot')) and self.player.can_shoot(now):
            self._shoot(now, self.player)
        if now - self.last_spawn_time >= self.spawn_interval:
            if self.infinite_mode:
                if sum(not enemy.temple_kind for enemy in self.enemies) < self._infinite_density():
                    self.spawn_enemy()
                self.last_spawn_time = now
            elif sum(not e.temple_kind for e in self.enemies) < self._campaign_value(config.CAMPAIGN_ENEMY_CAP):
                self.spawn_enemy()
                self.last_spawn_time = now
        self._maybe_spawn_gift(now)
        factory = self._is_factory_stage()
        if factory and now >= self.enemy_freeze_until:
            self._settle_factory_link(now)
            self._start_factory_link(now)
        fire_wall_rects = [fw.rect() for fw in self.fire_walls]
        for b in self.bullets[:]:
            blocked = self._advance_bullet(b, now)
            if blocked or b.is_offscreen():
                self.bullets.remove(b)
        if self._update_enemies(now, fire_wall_rects):
            return
        if now >= self.enemy_freeze_until and self._damage_player_on_contacts(now):
            return
        if self._update_enemy_projectiles(now, fire_wall_rects):
            return
        for b in self.bullets[:]:
            if now < getattr(b, 'guide_at', 0):
                continue
            br = b.rect()
            if self._handle_bullet_gift_hit(b, now):
                continue
            for e in self.enemies[:]:
                if e is getattr(b, 'sniper_original_target', None) and not b.sniper_can_hit_original:
                    continue
                if (e.y + e.h <= 0 or br.right < e.x - e.w // 2 or br.left > e.x + e.w // 2 or
                        br.bottom < e.y or br.top > e.y + e.h):
                    continue
                if id(e) not in b.hit_targets and br.colliderect(e.rect()):
                    if getattr(b, 'sniper_missile', False):
                        self._detonate_sniper_missile(b, now, e)
                        break
                    if getattr(b, 'rifle_explosive', False):
                        self._detonate_rifle_bullet(b, now, e)
                        break
                    self._apply_bullet_passive(e, b, now); b.hit_targets.add(id(e)); play_sound('hit')
                    self._spawn_hit_effect(b.x, b.y, self._bullet_hit_color(b), e.is_large, element=b.gift_kind or b.character)
                    if e.is_killed(b.weapon_name):
                        self._kill_enemy(e)
                        if self.state != GameState.PLAYING:
                            break
                    if b in self.bullets: self.bullets.remove(b)
                    break
            if self.state != GameState.PLAYING:
                return
        for sp in self.skill_projectiles[:]:
            start = sp.x, sp.y
            sp.update()
            if self._blocked_by_trench_shield(sp, start, now):
                self._remove_skill_projectile(sp, now)
                continue
            if not sp.alive or sp.is_offscreen():
                if sp.ptype == 'grenade':
                    self._explode_grenade(sp)
                    self._remove_skill_projectile(sp, now)
                    continue
                if sp.ptype == 'fireball' and sp.piercing and not sp.is_offscreen():
                    for e in self.enemies[:]:
                        if math.hypot(e.x-sp.x, e.y+e.h//2-sp.y) < 80:
                            self._hit_enemy_with_fireball(sp, e, now)
                    self.particles.append(Particle(sp.x, sp.y, (255, 160, 40), 15))
                self._remove_skill_projectile(sp, now); continue
            sr = sp.rect()
            for e in self.enemies[:]:
                if (e.y + e.h <= 0 or sr.right < e.x - e.w // 2 or sr.left > e.x + e.w // 2 or
                        sr.bottom < e.y or sr.top > e.y + e.h):
                    continue
                if sr.colliderect(e.rect()):
                    if sp.ptype == 'grenade':
                        self._explode_grenade(sp)
                        self._remove_skill_projectile(sp, now); break
                    elif sp.ptype == 'fire_rocket':
                        self._remove_skill_projectile(sp, now)
                        self._explode_fire_rocket(sp, now)
                        break
                    elif sp.ptype == 'fireball':
                        self._hit_enemy_with_fireball(sp, e, now)
                        if not sp.piercing: self._remove_skill_projectile(sp, now); break
                    elif sp.ptype == 'ice_ball':
                        if self._show_immune(e, now):
                            self._remove_skill_projectile(sp, now); break
                        self._hit_target(e, sp.combat_credit, 'pistol', self._skill_projectile_damage(sp, e, now))
                        if self.infinite_mode or not e.is_zongzong:
                            e.frozen = True
                            e.frozen_until = now + 4000
                        else:
                            e.apply_slow(now, 2500, 0.75)
                        self._spawn_hit_effect(sp.x, sp.y, (150, 220, 255), e.is_large, element='ice')
                        self._play_skill_hit_sound(now)
                        if e.is_killed('pistol'): self._kill_enemy(e)
                        self._remove_skill_projectile(sp, now); break
        if self._update_fire_walls(now):
            return
        for ice in self.ice_floors[:]:
            if not self.infinite_mode and getattr(ice, 'owner', None) and now >= ice.owner.skill_active_until.get('ice_floor', now):
                self.ice_floors.remove(ice)
                self._finish_skill_effect(ice.owner, ice.skill_type, now)
                continue
            ice.update()
            if ice.is_offscreen() or not ice.alive:
                if not ice.alive:
                    self._shatter_ice_floor(ice, now)
                else:
                    self.ice_floors.remove(ice)
                    self._finish_skill_effect(getattr(ice, 'owner', None), getattr(ice, 'skill_type', None), now)
                continue
            hit = None
            for e in self.enemies[:]:
                if ice.collides(e): hit = e; break
            if hit:
                hx, hy = hit.x, hit.y + hit.h//2
                if self._show_immune(hit, now):
                    ice.hit(hx)
                    continue
                owner = getattr(ice, 'owner', None)
                self._hit_target(hit, attack_credit(owner, 'ice'), 'pistol', 1 * self._attack_damage_mult(owner, now))
                self._spawn_hit_effect(hx, hy, (150, 220, 255), hit.is_large, element='ice')
                self._play_skill_hit_sound(now)
                for e in self.enemies[:]:
                    if math.hypot(e.x-hx, e.y+e.h//2-hy) < ice.freeze_radius:
                        if self._is_zongzong(e):
                            self._show_immune(e, now)
                            continue
                        e.frozen = True; e.frozen_until = now + 4000
                ice.hit(hx)
                if not ice.alive:
                    self._shatter_ice_floor(ice, now)
        self._update_magnetic_storms(now)
        self._pull_projectiles_to_storms(self.enemy_projectiles)
        self._update_radiation_lasers(now)
        self._update_dart_shields(now)
        if self.state != GameState.PLAYING:
            return
        for e in self.enemies[:]:
            w = self.player.current_weapon
            if w and e.is_killed(w): self._kill_enemy(e)
        if factory:
            self._settle_factory_link(now)
        self._update_drops()
        self._update_combat_effects()

    def _update_drops(self):
        self._update_coins()
        left, right = self._player_horizontal_limits(self.player)
        for box in self.gift_boxes[:]:
            box.update()
            box.x = max(left, min(right, box.x))
            if box.is_offscreen():
                self.gift_boxes.remove(box)

    def _update_coins(self):
        if not self.coins:
            return
        player = self.player
        left, right = self._player_horizontal_limits(player)
        for coin in self.coins[:]:
            coin.x = max(left, min(right, coin.x))
            coin.update()
            if self._hit_player(coin.rect()):
                player.gold += coin.value
                play_sound('coin')
                self.coins.remove(coin)
            elif coin.is_offscreen():
                self.coins.remove(coin)

    def _update_combat_effects(self):
        for p in self.particles[:]:
            p.update()
            if p.is_dead(): self.particles.remove(p)
        for ex in self.explosions[:]:
            ex.update()
            if ex.is_dead(): self.explosions.remove(ex)

    def _update_special_boss_hazards(self, now):
        boss = self.boss
        if isinstance(boss, OrochiBoss):
            self.boss_projectiles.extend(boss.shots)
            boss.shots.clear()
            if boss.impacts:
                play_sound('hit')
                boss.impacts.clear()
            if boss.skill in ('slam', 'split', 'laser', 'storm'):
                age = boss.age(now)
                hit = boss.hazard_strike(age)
                if (boss.hazard_hit != hit and not self._player_is_invincible(now)
                        and any(boss.hazard_hits(player.rect(), age) for player in self.players)):
                    boss.hazard_hit = hit
                    return self._damage_player(now, self._boss_skill_damage('orochi_hazard'),
                                               f'被{boss.name}击败！', hit_feedback=True,
                                               knockback=boss.hazard_knockback(self.player.rect(), now, age))
            return False
        if not isinstance(boss, NiuBoss):
            return False
        if boss.shield_break_at is not None and boss.shield_break_at != boss.shield_shards_launched_at:
            self._add_boss_projectiles(boss.launch_shield_shards())
        slam = boss.axe_slam_rect(now)
        strike = (now - boss.axe_slam_start) // boss.AXE_SLAM_CYCLE_MS if slam is not None else -1
        if slam is not None:
            cycle_start = boss.axe_slam_start + strike * boss.AXE_SLAM_CYCLE_MS
            if (now >= cycle_start + boss.AXE_SLAM_LAND_MS
                    and (boss.axe_slam_impact is None or boss.axe_slam_impact[2] < cycle_start)):
                boss.axe_slam_impact = (slam.centerx, slam.bottom, now)
                play_sound('niu_axe_impact')
        if (slam is not None and strike != boss.axe_slam_hit and not self._player_is_invincible(now)
                and self._hit_player(slam)):
            boss.axe_slam_hit = strike
            if self._damage_player(now, self._boss_skill_damage('niu_slam'), '被牛魔王的巨斧击败！',
                                   hit_feedback=True, knockback=boss.axe_slam_knockback(self.player.rect(), slam, now)):
                return True
        if now >= boss.lightning_warning_until and now >= boss.lightning_next_tick and boss.lightning_rects(now):
            boss.lightning_next_tick = now + 650
            if any(self._hit_player(rect) for rect in boss.lightning_rects(now)):
                if self._damage_player(now, min(2, boss.bdef.get('damage_cap', 2)),
                                       '被牛魔王的雷电击败！', hit_feedback=True):
                    return True
        return False

    def _hazard_warning_ms(self, zones, now, minimum=None):
        """Find a clear lane on either axis, including the player's collision box."""
        tier = self._campaign_tier()
        if minimum is None:
            minimum = (1200, 1000, 850)[tier]
        player = self.player
        body = player.rect()
        if not body.collidelistall(zones):
            return minimum
        left = max(40, config.GAME_AREA_LEFT + body.w // 2)
        right = min(config.SCREEN_WIDTH - 40, config.GAME_AREA_RIGHT - (body.w + 1) // 2)
        bottom = max(80, player.bottom_limit(self._player_visual_scale(player)))
        distances = []
        for position, low, high, half_size, blocked in (
            (player.x, left, right, body.w / 2,
             [(zone.left, zone.right) for zone in zones if zone.top < body.bottom and zone.bottom > body.top]),
            (player.y, 80, bottom, body.h / 2,
             [(zone.top, zone.bottom) for zone in zones if zone.left < body.right and zone.right > body.left]),
        ):
            cursor = low
            for start, end in sorted(blocked) + [(high + half_size, high + half_size)]:
                if end + half_size < cursor:
                    continue
                lane_end = min(high, start - half_size)
                if lane_end - cursor >= body.w / 2:
                    # Leave a pixel between the player's collision box and the hazard.
                    destination = max(cursor + 1, min(lane_end - 1, position))
                    distances.append(abs(destination - position))
                cursor = max(cursor, end + half_size)
        if not distances:
            return None
        # A temporary movement buff may expire before the player clears the warning.
        speed = min(self._player_speed(player, now), player.SPEED * 1.3) * config.FPS
        freeze_ms = max(0, player.niu_freeze_until - now)
        reaction_ms = (350, 300, 250)[tier]
        return max(minimum, math.ceil(min(distances) / speed * 1000) + freeze_ms + reaction_ms)

    def _extend_ground_warning(self, boss, now):
        if boss.lightning_warning_until > now:
            fields = ('lightning_warning_until', 'lightning_until', 'lightning_next_tick')
            zones = list(boss.lightning_rects(now))
        else:
            return
        warning = self._hazard_warning_ms(zones, now)
        if warning is None:
            for field in fields:
                setattr(boss, field, now)
            boss.next_hazard_time = now
            return
        extra = max(0, now + warning - getattr(boss, fields[0]))
        for field in (*fields, 'next_hazard_time', 'next_death_laser_time'):
            setattr(boss, field, getattr(boss, field) + extra)

    def _shot_warning_zone(self, shot):
        if isinstance(shot, ReturningAxe):
            radius = shot.explode_radius
            return pygame.Rect(round(shot.target_x - radius), shot.landing_y - radius,
                               radius * 2, radius * 2)
        # Project the shot across the current player's row, including its hit radius.
        body = self.player.rect()
        top = max(shot.y, body.top - shot.r)
        bottom = max(top, body.bottom + shot.r)
        slope = math.tan(math.radians(shot.angle))
        xs = (shot.x + (top - shot.y) * slope, shot.x + (bottom - shot.y) * slope)
        radius = shot.r
        return pygame.Rect(math.floor(min(xs) - radius), 0,
                           math.ceil(abs(xs[0] - xs[1]) + 2 * radius), config.SCREEN_HEIGHT)

    def _queue_boss_shots(self, shots, now):
        if self.infinite_mode or not any(shot.big_fireball or isinstance(shot, (CrescentWave, ReturningAxe))
                                         for shot in shots):
            self._add_boss_projectiles(shots)
            return
        warning = self._hazard_warning_ms([self._shot_warning_zone(shot) for shot in shots], now)
        if warning is None:
            return
        self.warned_boss_shots = shots
        for shot in shots:
            if shot.big_fireball:
                shot.launch_offset = (shot.x - self.boss.x, shot.y - self.boss.y)
        self.warned_boss_shots_at = now + warning
        if self.boss.can_laser():
            self.boss.next_death_laser_time = max(self.boss.next_death_laser_time,
                                                 self.warned_boss_shots_at + 1400)

    def _infinite_signature_repeat_ms(self):
        progression = config.INFINITE_PROGRESSION
        interval = progression['boss_signature_repeat_ms'] - self.infinite_boss_index * progression['boss_signature_step_ms']
        if self.boss.bdef['key'] == 'boss_lobster' and self.infinite_boss_index >= len(BOSS_DEFS):
            interval -= 650
        return max(progression['boss_signature_min_ms'], interval)

    def _try_boss_signature(self, now, *, opening=False):
        boss = self.boss
        key = boss.bdef.get('key')
        if key not in SIGNATURES:
            return False
        if key == 'boss_crab' and self.finale_whale and self.finale_whale.phase == 'inside':
            return False
        if (not self.infinite_mode and not boss.signature_half_health_cast
                and boss.max_hp * .4 <= boss.hp <= boss.max_hp * .6):
            boss.signature_health_pending = True
        if boss.signature is not None:
            return False
        health_cast = not self.infinite_mode and boss.signature_health_pending
        timed_cast = opening or now >= boss.next_signature_time
        if not self.infinite_mode and key == 'boss_crab':
            live_groups = {enemy.crab_summon_group for enemy in self.enemies if enemy.chase_color is not None}
            if len(live_groups) >= self._campaign_tier() + 1:
                return False
        if (key == 'boss'
                and (boss.laser_warning_start or now < boss.laser_active_until)):
            return False
        if not (timed_cast or health_cast):
            return False
        boss.signature = BossSignature(boss, self.player, now, 0, campaign=True)
        if timed_cast:
            if not self.infinite_mode:
                boss.next_signature_time = now + 8000 if opening else boss.next_signature_time + 8000
            elif key != 'boss':
                boss.next_signature_time = now + self._infinite_signature_repeat_ms()
        else:
            boss.signature_health_pending = False
            boss.signature_half_health_cast = True
        boss.animation_attack_at = now
        boss.signature_opening_pending = False
        return True

    def _update_boss_signature(self, now):
        boss = self.boss
        signature = boss.signature
        if signature is None or now < signature.impact_at:
            return False
        if signature.key == 'boss_crab' and now >= signature.impact_at + CRAB_BUBBLE_BURST_MS:
            for index in range(2):
                self._release_crab_bubble(index, now)
        if now >= signature.end_at:
            signature.stop(boss)
            boss.signature = None
            if self.infinite_mode and signature.key == 'boss':
                boss.next_signature_time = now + self._infinite_signature_repeat_ms()
            return False
        if signature.key == 'boss_dragon' and now >= signature.next_fireball_at:
            signature.next_fireball_at = now + 400
            boss.animation_attack_at = now - 300
            self._add_boss_projectiles([
                DragonFireball(boss.x, boss.y + boss.h * .65, signature.damage)
            ])
        signature.move(boss, now, self.player)
        if (not self._player_is_invincible(now)
                and (knockback := signature.hit(boss, self.player.rect(), now)) is not None):
            damage = (self._boss_skill_damage('abyss_rush') if signature.key == 'boss' else
                      min(signature.damage, boss.bdef.get('damage_cap', 2)))
            return self._damage_player(now, damage, f'被{signature.name}击败！',
                                       hit_feedback=True, knockback=knockback)
        return False

    def _release_crab_bubble(self, index, now):
        signature = self.boss.signature
        if signature.bubble_released[index]:
            return
        x, y, _ = signature._bubbles(now - signature.impact_at)[index]
        signature.bubble_released[index] = (now, x, y)
        self._spawn_hit_effect(x, y, CRAB_BUBBLE_COLORS[index], False)
        definition = next(edef for edef in ENEMY_DEFS if edef['key'] == 'crab')
        crab = Enemy(definition)
        crab.chase_color = CRAB_BUBBLE_COLORS[index]
        crab.crab_summon_group = signature.impact_at
        crab.chase_side = (-1, 1)[index]
        # 召唤蟹按小怪曲线成长，进到后续轮次也能及时清掉。
        if self.infinite_mode:
            multiplier = self.boss.bdef.get('crab_summon_health_mult', 2)
            crab.max_hp = self._infinite_enemy_hp(definition, base_mult=multiplier)
        else:
            crab.max_hp = config.round_enemy_hp(self.boss.max_hp * (.15, .20, .25)[self._campaign_tier()])
        crab.speed = 1.9 * .70
        player_bounds = self._player_horizontal_limits(self.player)
        left, right = crab.horizontal_limits(player_bounds)
        crab.x = max(left, min(right, x))
        crab.y = max(Enemy.ENTRY_DAMAGE_Y, y - crab.h / 2)
        crab.last_contact_damage_time = now - CONTACT_DAMAGE_COOLDOWN + 450
        partner = signature.bubble_crabs[1 - index]
        if partner in self.enemies:
            partner_left, partner_right = partner.horizontal_limits(player_bounds)
            left, right = max(left, partner_left), min(right, partner_right)
            gap = min(max(crab.w, partner.w) * 1.42 + 12, right - left)
            center = max(left + gap / 2, min(right - gap / 2, (crab.x + partner.x) / 2))
            crab.x = center + crab.chase_side * gap / 2
            partner.x = center + partner.chase_side * gap / 2
            crab.chase_partner = partner
            partner.chase_partner = crab
        signature.bubble_crabs[index] = crab
        self.enemies.append(crab)

    def _hit_crab_bubble(self, rect, now):
        signature = self.boss.signature if self.boss else None
        if not signature or signature.key != 'boss_crab' or not signature.impact_at <= now < signature.impact_at + CRAB_BUBBLE_BURST_MS:
            return False
        for index, (x, y, radius) in enumerate(signature._bubbles(now - signature.impact_at)):
            if not signature.bubble_released[index] and circle_hits_rect(rect, x, y, radius):
                self._release_crab_bubble(index, now)
                return True
        return False

    def _add_boss_projectiles(self, projectiles):
        color = BOSS_COLORS.get(self.boss.bdef.get('key'))
        if color:
            for projectile in projectiles:
                projectile.tint = color
        cap = self.boss.bdef.get('damage_cap')
        if cap is not None:
            for projectile in projectiles:
                projectile.damage = min(projectile.damage, cap)
        if not self.infinite_mode:
            for projectile in projectiles:
                if projectile.homing and not projectile.bomb:
                    projectile.homing_duration = (550, 650, 750)[self._campaign_tier()]
        self.boss_projectiles.extend(projectiles)

    def _defeat_players_by_suction(self, now):
        if now < self.player.revive_protection_until:
            self.player.x, self.player.y = self.boss.swallow_origins[0][1]
            return
        if self.player.block_with_fire_shield(self.player_hp, now):
            self.player.x, self.player.y = self.boss.swallow_origins[0][1]
            self._fire_shield_impact(self.player, now, sound=True)
            return
        if self._block_with_submarine(self.player, self.player_hp, now):
            self.player.x, self.player.y = self.boss.swallow_origins[0][1]
            return
        self.player_hp = 0
        self._player_defeated('被远古巨鲸吸入！')
        if self.state == GameState.INFINITE_COUNTDOWN:
            self.player.x, self.player.y = self.boss.swallow_origins[0][1]

    def _whale_transition_active(self):
        return self._whale_is_swallowing() or (self.finale_whale is not None and self.finale_whale.phase == 'escaping')

    def _whale_is_swallowing(self):
        return isinstance(self.boss, AncientWhaleBoss) and self.boss.swallowing

    def _update_whale_suction(self, now):
        boss = self.boss
        if isinstance(boss, LeviathanBoss):
            return boss.swallowing
        if not isinstance(boss, AncientWhaleBoss):
            return False
        if boss.swallowing:
            progress = boss.swallow_progress(now)
            travel = progress * progress
            for player, (x, y) in boss.swallow_origins:
                player.x = x + (boss.x - x) * travel
                player.y = y + (boss.y + boss.h * .81 - y) * travel
            if progress >= 1:
                boss.current_skill = ''
                boss.last_attack_time = now
                self._defeat_players_by_suction(now)
                boss.swallow_origins.clear()
            return True
        if boss.current_skill != 'whale_suction':
            return False
        if boss.suction_interrupted():
            boss.current_skill = ''
            boss.last_attack_time = now
            return False
        age = now - boss.skill_started_at
        if age >= boss.SUCTION_MS:
            boss.current_skill = 'whale_swallow'
            boss.skill_started_at = now
            boss.swallow_origins = [(player, (player.x, player.y)) for player in self.players]
            return True
        mouth_y = boss.y + boss.h * .81
        pull = .012 + .014 * age / boss.SUCTION_MS
        for player in self.players:
            dx, dy = boss.x - player.x, mouth_y - player.y
            distance = math.hypot(dx, dy)
            # Keep the player outside the mouth until the final gulp.
            if distance > boss.h * .4:
                strength = min(pull, 1 - boss.h * .4 / distance)
                self._move_player(player, dx * strength, dy * strength)
        for enemy in self.enemies:
            if enemy.temple_kind == 'rift':
                continue
            enemy.x += (boss.x - enemy.x) * pull
            enemy.y += (mouth_y - enemy.h / 2 - enemy.y) * pull
        return False

    def _update_boss_actor(self, now):
        signature = self.boss.signature
        if not (signature and signature.key == 'boss' and now >= signature.impact_at):
            if isinstance(self.boss, (ZongBoss, OrochiBoss)):
                target = self._nearest_player(self.boss.x, self.boss.y)
                self.boss.update(target.x, target.y)
            elif isinstance(self.boss, ShieldfishBoss):
                self.boss.update(self._nearest_player(self.boss.x, self.boss.y))
            else:
                self.boss.update()
        if not self.infinite_mode and now and getattr(self.boss, 'laser_warning_start', 0) == now:
            zones = self.boss.death_laser_zones()
            warning = self._hazard_warning_ms(list(zones), now)
            if warning is None:
                self.boss.laser_warning_start = 0
        if isinstance(self.boss, ZongBoss) and now < self.boss.snow_until:
            for player in self.players:
                player.snow_slow_until = max(player.snow_slow_until, self.boss.snow_until)
        if isinstance(self.boss, ZongBoss) and self.boss.crescent_projectiles:
            self._add_boss_projectiles(self.boss.crescent_projectiles[:])
            self.boss.crescent_projectiles.clear()
        if isinstance(self.boss, ZongBoss) and self.boss.pending_projectiles:
            if not self.warned_boss_shots or self.infinite_mode:
                self._queue_boss_shots(self.boss.pending_projectiles[:], now)
            self.boss.pending_projectiles.clear()
        if getattr(self.boss, 'burning', False):
            if now - self.boss.last_burn_tick >= 500:
                burn_owner = getattr(self.boss, 'burn_owner', None)
                burn_credit = getattr(self.boss, 'burn_credit', None)
                burn_damage = (1.0 * self._attack_damage_mult(burn_owner, now)
                               * self._character_skill_damage_mult(burn_owner, 'fire'))
                self.boss.last_burn_tick = now
                self._hit_target(self.boss, burn_credit, 'sniper', burn_damage,
                                 hit_rect=getattr(self.boss, 'burn_hit_rect', None))
                if self._settle_boss_if_killed():
                    return True
            if now - self.boss.burn_start >= getattr(self.boss, 'burn_duration', 1000):
                self.boss.burning = False
        if self._damage_player_on_contacts(now):
            return True
        death_lasers = self.boss.death_laser_rects(now)
        if self.boss.last_laser_hit_until != self.boss.laser_active_until:
            laser_hit = any(self._hit_player(rect) for rect in death_lasers)
            if laser_hit and not self._player_is_invincible(now):
                self.boss.last_laser_hit_until = self.boss.laser_active_until
                if self._damage_player(now, 1, f'被{self.boss.name}毁灭激光击败！', hit_feedback=True):
                    return True
        return False

    def _infinite_reinforcements(self):
        rounds, index = divmod(self.infinite_boss_index, len(BOSS_DEFS))
        interval = config.INFINITE_REINFORCEMENT_MS[index]
        if not interval:
            return 0, 0
        cap = config.INFINITE_REINFORCEMENT_CAP[index]
        progression = config.INFINITE_PROGRESSION
        if rounds:
            interval = min(interval, progression['reinforcement_repeat_ms'])
            cap += min(progression['reinforcement_extra_cap'], rounds)
        return (max(progression['reinforcement_min_ms'],
                    interval - progression['reinforcement_step_ms'] * self.infinite_boss_index), cap)

    def _infinite_aimed_shots(self, target):
        boss = self.boss
        x, y = boss.x, boss.y + boss.h * .7
        if target.y - y <= 90:
            return []
        aim = math.degrees(math.atan2(target.x - x, target.y - y))
        key = boss.bdef['key']
        speed, offsets = config.INFINITE_BOSS_AIMED_FANS.get(key, (4.6, (-12, 12)))
        shots = [BossProjectile(x, y, aim + offset, speed) for offset in offsets]
        late_round = self.infinite_boss_index >= 2 * len(BOSS_DEFS)
        if late_round or key in ('boss_lobster', 'boss_crab'):
            shot = BossProjectile(x, y, 0, 5.0, homing=True)
            shot.homing_duration = 650 if late_round else 500
            shots.append(shot)
        return shots

    def _update_boss_fight(self, now):
        if not self.boss: return
        if self._settle_boss_if_killed():
            return
        if isinstance(self.boss, OrochiBoss) and self.boss.death_at is not None:
            self.boss_projectiles.clear()
            return
        frozen = now < self.enemy_freeze_until
        if not frozen:
            self._update_trench_cannons(now)
            if isinstance(self.boss, ShieldfishBoss) and self.boss.armor_pending:
                self._add_boss_projectiles(self.boss.armor_shots())
        if self.desktop_controls:
            pygame.event.pump()
        keys = pygame.key.get_pressed()
        if not frozen and self._update_whale_suction(now):
            return
        self._move_player_from_controls(self.player, keys, now)
        self._expire_water_temp_hp(now)
        if self._update_submarine(now):
            return
        if not frozen and self._update_boss_actor(now):
            return
        if self.infinite_mode:
            interval, cap = self._infinite_reinforcements()
        else:
            interval = self._campaign_value(config.CAMPAIGN_REINFORCEMENT_MS)
            cap = self._campaign_value(config.CAMPAIGN_REINFORCEMENT_CAP)
        whale = self.finale_whale
        if whale:
            if whale.phase == 'outside':
                self._spawn_whale_minions(now)
            elif (whale.phase == 'inside' and len(self.enemies) < config.WHALE_MINIONS['trial_alive_cap']
                  and now - self.last_spawn_time >= config.WHALE_MINIONS['trial_spawn_ms']):
                self.spawn_enemy()
                self.last_spawn_time = now
        elif (interval and (not self.infinite_mode or self.boss.entered) and now - self.last_spawn_time >= interval
                and not self.warned_boss_shots and not self.boss.laser_warning_start
                and now >= self.boss.laser_active_until
                and sum(not e.temple_kind for e in self.enemies) < cap):
            self.spawn_enemy()
            self.last_spawn_time = now
        self._maybe_spawn_gift(now)
        factory = self._is_factory_stage()
        if factory and not frozen:
            self._settle_factory_link(now)
            self._start_factory_link(now)
        fire_wall_rects = [fw.rect() for fw in self.fire_walls]
        if self._update_enemies(now, fire_wall_rects):
            return
        if not frozen:
            if self._update_boss_signature(now) or self._update_special_boss_hazards(now):
                return
            if self._damage_player_on_contacts(now):
                return
            self._try_boss_absorb_minions(now)
        if self._update_enemy_projectiles(now, fire_wall_rects):
            return
        opening_delay_elapsed = now - self.boss.fight_start_time >= config.BOSS_OPENING_DELAY_MS
        if not frozen and self.boss.entered and opening_delay_elapsed:
            self._try_boss_signature(now, opening=self.boss.signature_opening_pending)
        if self.warned_boss_shots:
            if not frozen and now >= self.warned_boss_shots_at:
                for shot in self.warned_boss_shots:
                    shot.spawn_time = now
                    if shot.big_fireball:
                        shot.x = shot.prev_x = self.boss.x + shot.launch_offset[0]
                        shot.y = shot.prev_y = self.boss.y + shot.launch_offset[1]
                self._add_boss_projectiles(self.warned_boss_shots)
                self.warned_boss_shots.clear()
                self.boss.last_attack_time = now
                self.boss.animation_attack_at = now
        elif (not frozen and isinstance(self.boss, NiuBoss) and self.boss.entered
              and self.boss.opening_skill_pending and opening_delay_elapsed):
            self.boss.opening_skill_pending = False
            self.boss.animation_attack_at = now
            shots = self.boss.attack(now, self._nearest_player(self.boss.x, self.boss.y).x, opening=True)
            if self.infinite_mode:
                self._extend_ground_warning(self.boss, now)
            self._add_boss_projectiles(shots)
        elif not frozen and opening_delay_elapsed and self.boss.should_attack(now):
            self.boss.animation_attack_at = now
            target = self._nearest_player(self.boss.x, self.boss.y)
            if isinstance(self.boss, (ZongBoss, MechaLizardBoss, AncientWhaleBoss, ShieldfishBoss)):
                shots = self.boss.attack(now, target.x, target.y)
            else:
                shots = self.boss.attack(now, target.x)
            if self.infinite_mode and interval and self.infinite_boss_index >= len(BOSS_DEFS):
                shots.extend(self._infinite_aimed_shots(target))
            if isinstance(self.boss, ShieldfishBoss) and self.boss.current_skill == 'trench_spires':
                play_sound('boss_appear')
            if isinstance(self.boss, NiuBoss):
                self._extend_ground_warning(self.boss, now)
            self._queue_boss_shots(shots, now)
        self._pull_projectiles_to_storms(self.boss_projectiles)
        for bp in self.boss_projectiles[:]:
            if isinstance(self.boss, MechaLizardBoss) and isinstance(bp, AbyssProjectile):
                self.boss.sync_weapon_mount(bp, now)
            if isinstance(bp, NiuShieldShard):
                bp.follow_shield(self.boss)
            target = self._nearest_player(bp.x, bp.y)
            was_armed = getattr(bp, 'detonate_at', 0)
            target_x, target_y = target.rect().center if isinstance(bp, ZongBomb) else (target.x, target.y)
            bp.update(target_x=target_x, target_y=target_y)
            if not self.infinite_mode and not was_armed and getattr(bp, 'detonate_at', 0):
                zones = []
                for armed in self.boss_projectiles:
                    if getattr(armed, 'detonate_at', 0) > now:
                        radius = armed.explode_radius
                        zones.append(pygame.Rect(round(armed.x - radius), round(armed.y - radius),
                                                 2 * radius, 2 * radius))
                warning = self._hazard_warning_ms(zones, now, bp.warning_ms)
                if warning is None:
                    self.boss_projectiles.remove(bp)
                    continue
                bp.detonate_at = now + warning
            if getattr(bp, 'impact_pending', False):
                bp.impact_pending = False
                if self._explode_enemy_bomb(bp, now): return
            if not bp.alive:
                self.boss_projectiles.remove(bp)
                if isinstance(bp, AbyssProjectile) and bp.pearl_burst_at and now >= bp.pearl_burst_at:
                    self.explosions.append(Explosion(bp.x, bp.y, (255, 220, 145), 36))
                    self._add_boss_projectiles(bp.pearl_fragments())
                if (getattr(bp, 'bomb', False) and (not isinstance(bp, ZongBomb) or bp.proximity_detonated)
                        and self._explode_enemy_bomb(bp, now)): return
            elif not getattr(bp, 'unblockable', False) and fire_wall_rects and self._blocked_by_fire_wall(bp.block_rect(), fire_wall_rects):
                self.boss_projectiles.remove(bp)
            elif not getattr(bp, 'unblockable', False) and self.ice_floors and self._blocked_by_ice_floor(bp):
                self.boss_projectiles.remove(bp)
            elif not getattr(bp, 'unblockable', False) and self.dart_shields and self._blocked_by_dart_shield(bp.block_rect(), now):
                self._spawn_hit_effect(bp.x, bp.y, (140, 255, 150), False)
                self.boss_projectiles.remove(bp)
            elif getattr(bp, 'bomb', False) and self._hit_player(bp.rect()):
                self.boss_projectiles.remove(bp)
                if self._explode_enemy_bomb(bp, now): return
            elif (hit_player := self._hit_by_projectile(bp)):
                if not hasattr(bp, 'impact_pending') and not getattr(bp, 'persistent', False):
                    self.boss_projectiles.remove(bp)
                if (not self._player_is_invincible(now)
                        and (getattr(bp, 'persistent', False)
                             or now - getattr(bp, 'last_player_hit', -9999) >= 800)):
                    bp.last_player_hit = now
                    if getattr(bp, 'persistent', False):
                        bp._hit_players.add(hit_player)
                    if isinstance(bp, ReturningAxe) and not bp.red:
                        self._apply_niu_ice_axe_effect(bp, hit_player, now)
                    if isinstance(bp, OrochiSideOrb) and bp.ice:
                        hit_player.niu_freeze_until = max(hit_player.niu_freeze_until,
                                                          now + config.TRENCH_CANNON['freeze'])
                    if isinstance(bp, AbyssProjectile) and bp.skill == 'rune_geyser':
                        hit_player.start_geyser_lift(now)
                    if self._damage_player(now, bp.damage, f'被{self.boss.name}击败！', hit_feedback=True,
                                           knockback=bp.impact_knockback(hit_player.rect())):
                        return
        if ((self._mobile_fire_active() or self._key_pressed(keys, 'p1_shoot'))
                and self.player.can_shoot(now, self._player_fire_interval_multiplier(now))):
            self._shoot(now, self.player)
        # An infinite chapter can replace the boss while keeping BOSS_FIGHT.
        boss = self.boss
        for b in self.bullets[:]:
            blocked = self._advance_bullet(b, now)
            if blocked or b.is_offscreen():
                self.bullets.remove(b)
            elif now >= getattr(b, 'guide_at', 0):
                if self._handle_bullet_gift_hit(b, now):
                    if self.state != GameState.BOSS_FIGHT:
                        return
                    continue
                br = b.rect()
                if self._hit_crab_bubble(br, now):
                    if getattr(b, 'sniper_missile', False):
                        self._detonate_sniper_missile(b, now)
                        if self.boss is not boss:
                            return
                        continue
                    play_sound('hit')
                    self._spawn_hit_effect(b.x, b.y, self._bullet_hit_color(b), False, element=b.gift_kind or b.character)
                    self.bullets.remove(b)
                    continue
                hit_enemy = False
                for e in self.enemies[:]:
                    if e is getattr(b, 'sniper_original_target', None) and not b.sniper_can_hit_original:
                        continue
                    if (e.y + e.h <= 0 or br.right < e.x - e.w // 2 or br.left > e.x + e.w // 2 or
                            br.bottom < e.y or br.top > e.y + e.h):
                        continue
                    if id(e) not in b.hit_targets and br.colliderect(e.rect()):
                        hit_enemy = True
                        if getattr(b, 'sniper_missile', False):
                            self._detonate_sniper_missile(b, now, e)
                            if self.boss is not boss:
                                return
                            break
                        if getattr(b, 'rifle_explosive', False):
                            self._detonate_rifle_bullet(b, now, e)
                            if self.boss is not boss:
                                return
                            break
                        self._apply_bullet_passive(e, b, now); b.hit_targets.add(id(e)); play_sound('hit')
                        self._spawn_hit_effect(b.x, b.y, self._bullet_hit_color(b), e.is_large, element=b.gift_kind or b.character)
                        if e.is_killed(b.weapon_name):
                            self._kill_enemy(e)
                        if b in self.bullets: self.bullets.remove(b)
                        break
                if (not hit_enemy) and self.boss and b in self.bullets and self.boss.collides(br):
                    if self.boss is getattr(b, 'sniper_original_target', None) and not b.sniper_can_hit_original:
                        continue
                    if getattr(b, 'sniper_missile', False):
                        self._detonate_sniper_missile(b, now, self.boss)
                        if self.boss is not boss:
                            return
                        continue
                    if getattr(b, 'rifle_explosive', False):
                        self._detonate_rifle_bullet(b, now, self.boss)
                        if self.boss is not boss:
                            return
                        continue
                    damage = self._bullet_damage(b, now, self.boss)
                    reflected = not frozen and isinstance(self.boss, ZongBoss) and self.boss.reflects_bullet()
                    if reflected:
                        self._add_boss_projectiles([ZongReflectBullet(b.x, b.y)])
                    previous_hp = self.boss.hp
                    self._hit_target(self.boss, self._bullet_combat_credit(b), b.weapon_name, damage,
                                     source='bullet', hit_rect=br)
                    self.bullets.remove(b)
                    damaged = self.boss.hp < previous_hp
                    if damaged:
                        if b.character == 'ice':
                            self.boss.apply_slow(now, 2000, 0.5)
                        elif getattr(b, 'gift_kind', None) == 'ice':
                            self.boss.apply_slow(now, 4000, 0.7)
                        elif b.character == 'fire':
                            self.boss.fire_mark_until = now + 2000
                    if damaged or reflected:
                        play_sound('hit')
                        self._spawn_hit_effect(b.x, b.y, self._bullet_hit_color(b), True, element=b.gift_kind or b.character)
                    if self._settle_boss_if_killed():
                        return
        for sp in self.skill_projectiles[:]:
            start = sp.x, sp.y
            sp.update()
            if self._blocked_by_trench_shield(sp, start, now):
                self._remove_skill_projectile(sp, now)
                continue
            if not sp.alive or sp.is_offscreen():
                if sp.ptype == 'grenade':
                    self._explode_grenade(sp, include_boss=True)
                    if self.state != GameState.BOSS_FIGHT:
                        self._remove_skill_projectile(sp, now)
                        return
                self._remove_skill_projectile(sp, now); continue
            sr = sp.rect()
            for e in self.enemies[:]:
                if (e.y + e.h <= 0 or sr.right < e.x - e.w // 2 or sr.left > e.x + e.w // 2 or
                        sr.bottom < e.y or sr.top > e.y + e.h):
                    continue
                if sr.colliderect(e.rect()):
                    if sp.ptype == 'grenade':
                        self._explode_grenade(sp, include_boss=True)
                        self._remove_skill_projectile(sp, now)
                        if self.state != GameState.BOSS_FIGHT:
                            return
                        break
                    elif sp.ptype == 'fire_rocket':
                        self._remove_skill_projectile(sp, now)
                        self._explode_fire_rocket(sp, now, include_boss=True)
                        if self.state != GameState.BOSS_FIGHT:
                            return
                        break
                    elif sp.ptype == 'fireball':
                        self._hit_enemy_with_fireball(sp, e, now)
                        if not sp.piercing: self._remove_skill_projectile(sp, now); break
                    elif sp.ptype == 'ice_ball':
                        if self._show_immune(e, now):
                            self._remove_skill_projectile(sp, now); break
                        self._hit_target(e, sp.combat_credit, 'pistol', self._skill_projectile_damage(sp, e, now))
                        if self.infinite_mode or not e.is_zongzong:
                            e.frozen = True
                            e.frozen_until = now + 4000
                        else:
                            e.apply_slow(now, 2500, 0.75)
                        self._spawn_hit_effect(sp.x, sp.y, (150, 220, 255), e.is_large, element='ice')
                        self._play_skill_hit_sound(now)
                        if e.is_killed('pistol'): self._kill_enemy(e)
                        self._remove_skill_projectile(sp, now); break
            if sp not in self.skill_projectiles:
                continue
            if self.boss and self.boss.collides(sr):
                previous_hp = self.boss.hp
                if sp.ptype == 'grenade':
                    self._explode_grenade(sp, include_boss=True)
                    if self.state != GameState.BOSS_FIGHT:
                        self._remove_skill_projectile(sp, now)
                        return
                elif sp.ptype == 'fire_rocket':
                    self._remove_skill_projectile(sp, now)
                    self._explode_fire_rocket(sp, now, include_boss=True)
                    if self.state != GameState.BOSS_FIGHT:
                        return
                    continue
                elif sp.ptype == 'fireball':
                    self._hit_boss_with_fireball(sp)
                else:
                    damage = self._skill_projectile_damage(sp, self.boss, now)
                    self._hit_target(self.boss, sp.combat_credit, 'sniper', damage, hit_rect=sr)
                if sp.ptype == 'ice_ball' and self.boss:
                    if self.boss.hp < previous_hp:
                        self.boss.apply_slow(now, 4000, 0.7)
                if not (sp.ptype == 'fireball' and sp.piercing): self._remove_skill_projectile(sp, now)
                if self._settle_boss_if_killed():
                    return
        if self._update_fire_walls(now):
            return
        self._update_magnetic_storms(now, include_boss=True)
        if self.state != GameState.BOSS_FIGHT:
            return
        self._pull_projectiles_to_storms(self.boss_projectiles)
        self._pull_projectiles_to_storms(self.enemy_projectiles)
        for ice in self.ice_floors[:]:
            if not self.infinite_mode and getattr(ice, 'owner', None) and now >= ice.owner.skill_active_until.get('ice_floor', now):
                self.ice_floors.remove(ice)
                self._finish_skill_effect(ice.owner, ice.skill_type, now)
                continue
            ice.update()
            if ice.is_offscreen() or not ice.alive:
                if not ice.alive:
                    self._shatter_ice_floor(ice, now)
                else:
                    self.ice_floors.remove(ice)
                    self._finish_skill_effect(getattr(ice, 'owner', None), getattr(ice, 'skill_type', None), now)
                continue
            hit = None
            for e in self.enemies[:]:
                if ice.collides(e): hit = e; break
            if hit:
                hx, hy = hit.x, hit.y + hit.h//2
                if self._show_immune(hit, now):
                    ice.hit(hx)
                    continue
                owner = getattr(ice, 'owner', None)
                self._hit_target(hit, attack_credit(owner, 'ice'), 'pistol', 1 * self._attack_damage_mult(owner, now))
                self._spawn_hit_effect(hx, hy, (150, 220, 255), hit.is_large, element='ice')
                self._play_skill_hit_sound(now)
                for e in self.enemies[:]:
                    if math.hypot(e.x-hx, e.y+e.h//2-hy) < ice.freeze_radius:
                        if self._is_zongzong(e):
                            self._show_immune(e, now)
                            continue
                        e.frozen = True; e.frozen_until = now + 4000
                ice.hit(hx)
                if not ice.alive:
                    self._shatter_ice_floor(ice, now)
                continue
            if self.boss and self.boss.collides(ice.rect()):
                previous_hp = self.boss.hp
                owner = getattr(ice, 'owner', None)
                damage = 1 * self._attack_damage_mult(owner, now)
                self._hit_target(self.boss, attack_credit(owner, 'ice'), 'pistol', damage, hit_rect=ice.rect())
                if self.boss.hp < previous_hp:
                    self.boss.apply_slow(now, 4000, 0.7)
                ice.hit(self.boss.x)
                if not ice.alive:
                    self._shatter_ice_floor(ice, now)
                if self._settle_boss_if_killed():
                    return
        self._update_radiation_lasers(now)
        self._update_dart_shields(now)
        if self.state != GameState.BOSS_FIGHT:
            return
        for e in self.enemies[:]:
            w = self.player.current_weapon
            if w and e.is_killed(w): self._kill_enemy(e)
        if self.finale_whale is boss and self._settle_boss_if_killed():
            return
        if factory:
            self._settle_factory_link(now)
        self._update_drops()
        self._update_combat_effects()

    def _settle_boss_if_killed(self):
        if self.finale_whale and self.finale_whale.phase in ('inhaling', 'escaping'):
            return True
        if self.boss and self.boss.is_killed():
            self._kill_boss()
            return True
        return False

    def _advance_infinite_background(self, now):
        self._set_infinite_background(self.infinite_background_level % len(config.INFINITE_BOSS_HP) + 1, now)

    def _set_infinite_background(self, level, now):
        if self.bg is not None:
            desktop_4k = self.desktop_controls and asset_loader.pc_4k_assets and not self.online_view
            size = config.VIEW_SIZE if desktop_4k else self.bg.get_size()
            background = self.scrolling_background(size)
            if desktop_4k and background is not None:
                # The fade needs its own alpha, but the panorama pixels are immutable.
                self.bg_transition_prev = background.subsurface(background.get_rect())
            else:
                self.bg_transition_prev = (background if background is not None else self.bg).copy()
        self.infinite_background_level = level
        self.level_spawn_count = 0
        self.background_scroll_ticks = 0
        self.temple_rifts_at = 0
        self.bg = self._load_bg()
        self.bg_transition_until = now + BG_FADE_MS

    def _burst_remaining_enemies(self):
        for enemy in self.enemies:
            x, y = enemy.rect().center
            self.particles.append(Particle(x, y, (255, 185, 95), 16))
        self.enemies.clear()

    def _finish_infinite_level_transition(self, now):
        self.level_transition_end = 0
        self.chapter += 1
        self.infinite_boss_index += 1
        self.infinite_music_variant += 1
        self.spawn_interval = self._infinite_spawn_interval()
        self.last_spawn_time = now + 1200 - self.spawn_interval
        self.infinite_background_level = self.infinite_background_level % len(config.INFINITE_BOSS_HP) + 1
        self.level_spawn_count = 0
        self.background_scroll_ticks = 0
        self.temple_rifts_at = 0
        self.bg = None
        self.bg_transition_prev = None
        self.bg_transition_until = 0
        self._start_infinite_chapter(now)
        self.level_fade_in_until = self._level_title_ticks() + LEVEL_FADE_MS

    def _kill_boss(self):
        if not self.boss:
            return
        b = self.boss
        credit = getattr(b, 'last_combat_credit', None)
        if self.finale_whale and self.boss is not self.finale_whale:
            if self.finale_whale.phase == 'inside':
                self.combat_stats.record(credit, defeated=True)
                self.finale_whale.finish_trial(config.game_ticks(), b)
                play_sound('kill')
            return
        self.combat_stats.record(credit, defeated=True)
        self.particles.append(DefeatBurst(*b.rect().center, boss=True))
        if not isinstance(b, OrochiBoss):
            self.particles.append(Particle(b.x, b.y+b.h//2, (255, 200, 50), 30))
            self.explosions.append(Explosion(b.x, b.y+b.h//2, (255, 130, 70), 28))
        self.boss_projectiles.clear()
        if self.infinite_mode:
            self.score += 100
            self.kill_count += 1
            self.boss = self.finale_whale = None
            self.submarine_torpedoes.clear()
            self.submarine_sonars.clear()
            self.salvage_at = self.salvage = None
            self.gift_boats.clear()
            self._burst_remaining_enemies()
            self.enemy_projectiles.clear()
            self.bullets.clear()
            self.warned_boss_shots.clear()
            self._heal_player(1)
            play_sound('kill')
            self.state = GameState.LEVEL_TRANSITION
            self.level_transition_end = config.game_ticks() + BOSS_CLEAR_DELAY_MS + LEVEL_FADE_MS
            return
        self.chapter += 1
        self.campaign_bosses_defeated += 1
        self._heal_player((2, 2, 1)[self._campaign_tier()])
        play_sound('kill')
        self.boss = self.finale_whale = None
        self._level_complete()
        if self.campaign_ending and self.state == GameState.VICTORY:
            try:
                self.ending = Ending(self._draw_ending_results)
            except (OSError, pygame.error):
                return
            self.state = GameState.ENDING

    def _try_boss_absorb_minions(self, now):
        if self.infinite_mode or self.current_level != 6 or not self.boss.entered:
            return
        boss = self.boss
        tier = self._campaign_tier()
        if boss.absorb_count >= 2:
            return
        if not boss.next_absorb_time:
            boss.next_absorb_time = boss.fight_start_time + 14000
        if now < boss.next_absorb_time:
            return
        target = boss.absorb_target
        if target is None:
            targets = [e for e in self.enemies if not e.is_large]
            if targets:
                boss.absorb_target = min(targets, key=lambda e: math.hypot(e.x - boss.x, e.y - boss.y))
                boss.next_absorb_time = now + (1600, 1300, 1100)[tier]
            return
        boss.absorb_target = None
        boss.next_absorb_time = now + (15000, 13000, 11000)[tier]
        if target not in self.enemies:
            return
        self.enemies.remove(target)
        amount = min(boss.max_hp - boss.hp, max(1, round(boss.max_hp * (0.04, 0.06, 0.08)[tier])))
        boss.hp += amount
        boss.absorb_count += 1
        boss.last_attack_time = now
        boss.next_death_laser_time = max(boss.next_death_laser_time, now + 2000)
        self.explosions.append(Explosion(target.x, target.y + target.h // 2, (145, 45, 220), 16))
        play_sound('coin')

    def _campaign_large_enemy_slots(self):
        level = self.current_level
        wave_size = self._campaign_value(config.CAMPAIGN_KILLS)
        expected = wave_size * config.CAMPAIGN_LARGE_CHANCE[level - 1]
        if not expected:
            return set()
        count = math.floor(expected)
        if random.random() < expected - count:
            count += 1
        slots = {3} if level == 2 else set()
        count = max(0, count - len(slots))
        first_slot = 5 if slots else 1
        # Sample from compressed positions, then leave one normal spawn between slots.
        positions = sorted(random.sample(range(first_slot, wave_size - count + 1), count))
        return slots.union(position + index for index, position in enumerate(positions))

    def _spawn_campaign_enemy(self):
        level = self.current_level
        tier = self._campaign_tier()
        count = self.level_spawn_count
        ordinary = [e for e in self.level_enemy_defs if not e['is_large'] and not e.get('zongzong')]
        large = [e for e in self.level_enemy_defs if e['is_large']]
        rare = next((e for e in self.level_enemy_defs if e.get('zongzong')), None)
        elite_chance = config.CAMPAIGN_LARGE_CHANCE[level - 1]
        rare_chance = 0 if level < 4 else 0.05 if level == 8 else 0.03
        wave = self.state == GameState.PLAYING
        scheduled_wave = wave and count < self._campaign_value(config.CAMPAIGN_KILLS)
        if level == 11:
            key = trench_wave_key(count)
            definition = next(e for e in ordinary if e['key'] == key)
        elif wave and level == 1 and count < 2:
            key = ('lobster', 'crab')[count]
            definition = next(e for e in ordinary if e['key'] == key)
        elif wave and level == 2 and count == 3:
            definition = next(e for e in large if e['key'] == 'octopus')
        elif (not self.last_spawn_was_elite and large and
              (count in self.large_enemy_slots if scheduled_wave else random.random() < elite_chance)):
            definition = random.choice(large)
        elif (not self.last_spawn_was_elite and rare and random.random() < rare_chance
              and not (scheduled_wave and count + 1 in self.large_enemy_slots)
              and not any(e.is_zongzong for e in self.enemies)):
            definition = rare
        else:
            if wave and level == 1 and count < 6:
                ordinary = [e for e in ordinary if e['key'] != 'goldfish']
            definition = random.choice(ordinary)

        enemy = Enemy(definition, player_bounds=self._player_horizontal_limits(self.player))
        if level == 9 and definition['key'] in config.FACTORY_ENEMY_KEYS:
            enemy.factory_kind = 'original'
        self.last_spawn_was_elite = enemy.is_large or enemy.is_zongzong
        self.level_spawn_count += 1
        enemy.max_hp = self._wave_enemy_hp(definition)
        enemy.speed = definition['base_speed'] * random.uniform(0.88, 1.12)
        enemy.speed *= config.CAMPAIGN_SPEED[level - 1]
        enemy.speed *= (0.88, 1, 1.08)[tier]
        enemy.speed *= config.CAMPAIGN_ENEMY_MOVE_BOOST.get(definition['key'], 1)
        if self.difficulty and self.difficulty.name == '自定义':
            enemy.speed *= self.difficulty.enemy_speed_mult
        enemy.haste_pending = (not self.last_spawn_was_elite and level >= (2, 1, 1)[tier]
                               and (level != 1 or count >= 6)
                               and random.random() < config.CAMPAIGN_ENEMY_HASTE['chance'][tier])
        distance = config.GAME_AREA_BOTTOM + 20 + enemy.h
        reference_height = round(enemy.unscaled_base_h * config.MOBILE_LANDSCAPE_ENTITY_SCALE)
        enemy.speed *= distance / (384 + reference_height)
        enemy.speed = min(enemy.speed, (config.GAME_AREA_BOTTOM + 20) / (60 * (5, 4.5, 4)[tier]))
        minimum, maximum = config.CAMPAIGN_ENEMY_ATTACK_MS[tier]
        if self.difficulty and self.difficulty.name == '自定义':
            minimum, maximum = sorted((self.difficulty.enemy_attack_interval_min,
                                       self.difficulty.enemy_attack_interval_max))
        enemy.attack_interval_min = minimum
        enemy.attack_interval_max = maximum
        enemy.attack_interval = (4500, 3800, 3200)[tier] + math.ceil(enemy.h / enemy.speed * 1000 / 60)
        enemy.last_attack_time = config.game_ticks()
        self._set_enemy_opening(enemy, enemy.last_attack_time)
        self.enemies.append(enemy)
        if definition['key'] == 'trench_hermit':
            self.enemies.append(minion_encounters.spawn_hermit_partner(
                enemy, enemy.last_attack_time, player_bounds=self._player_horizontal_limits(self.player)))
        return enemy

    def _spawn_temple_worm(self, parent, hp, offset, speed):
        worm = Enemy(TEMPLE_WORM)
        worm.temple_kind = 'worm'
        worm.max_hp = hp
        worm.speed = speed
        worm.x = max(config.GAME_AREA_LEFT + worm.w / 2,
                     min(config.GAME_AREA_RIGHT - worm.w / 2, parent.x + offset))
        worm.y = min(config.GAME_AREA_BOTTOM - worm.h, parent.y + parent.h * .65)
        self.enemies.append(worm)

    def _size_temple_rift(self, rift):
        width = config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT
        base_width, base_height = TEMPLE_RIFT['size']
        height = config.SCREEN_HEIGHT * .215 - 8
        rift.set_size_scale(min(1, (width - 24) / base_width, height / base_height))

    def _temple_rift_y_range(self, rift, side):
        top = config.SCREEN_HEIGHT * .07
        middle = config.SCREEN_HEIGHT * .285
        bottom = config.SCREEN_HEIGHT / 2
        if side < 0:
            return top, middle - rift.h - 8
        return middle + 8, bottom - rift.h

    def _spawn_temple_rift(self, now, side):
        rift = Enemy(TEMPLE_RIFT)
        rift.temple_kind = 'rift'
        rift.temple_side = side
        rift.max_hp = config.round_enemy_hp(self._wave_enemy_hp(TEMPLE_RIFT) * config.TEMPLE_RIFT_HP_RATIO)
        self._open_temple_rift(rift, now, side or -1)
        self.enemies.append(rift)

    def _open_temple_rift(self, rift, now, side):
        self._size_temple_rift(rift)
        width = config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT
        center = config.GAME_AREA_LEFT + width / 2
        outer = (config.GAME_AREA_LEFT + rift.w / 2 + 8 if side < 0
                 else config.GAME_AREA_RIGHT - rift.w / 2 - 8)
        inner = center + side * rift.w / 2
        rift.x = random.uniform(outer, inner) if side * (outer - inner) >= 0 else outer
        rift.y = random.uniform(*self._temple_rift_y_range(rift, side))
        rift.breath_start_time = now
        tier = 1 if self.infinite_mode else self._campaign_tier()
        rift.temple_spawn_at = now + (800, 650, 480)[tier] + (650 if side > 0 else 0)
        rift.temple_worms_left = (3, 4, 6)[tier]

    def _update_temple_enemies(self, now):
        level = self.infinite_background_level if self.infinite_mode else self.current_level
        if level != 10:
            return
        if not (self.infinite_mode and self.boss):
            if not self.temple_rifts_at:
                self.temple_rifts_at = now + 8500
            elif now >= self.temple_rifts_at and self.temple_rifts_at != math.inf:
                self.temple_rifts_at = math.inf
                self._spawn_temple_rift(now, 0)
        tier = 1 if self.infinite_mode else self._campaign_tier()
        worm_cap = (6, 8, 10)[tier]
        worms = sum(e.temple_kind == 'worm' for e in self.enemies)
        for enemy in self.enemies[:]:
            if enemy.temple_kind == 'rift':
                if now < enemy.temple_spawn_at:
                    continue
                if enemy.temple_worms_left:
                    if worms >= worm_cap:
                        continue
                    offset = (enemy.temple_worms_left - ((3, 4, 6)[tier] + 1) / 2) * enemy.w / 7
                    hp = config.round_enemy_hp(self._wave_enemy_hp(TEMPLE_WORM) * config.TEMPLE_WORM_HP_RATIO)
                    self._spawn_temple_worm(enemy, hp, offset, (2.8, 3.1, 3.4)[tier])
                    worms += 1
                    enemy.temple_worms_left -= 1
                    enemy.temple_spawn_at = now + ((420, 350, 280)[tier] if enemy.temple_worms_left
                                                   else (10000, 8500, 7000)[tier])
                else:
                    # Only the original eye can open the second rift.
                    if enemy.temple_side == 0:
                        enemy.temple_side = -1
                        self._spawn_temple_rift(now, 1)
                    self._open_temple_rift(enemy, now, enemy.temple_side)
            elif (enemy.edef['key'] in config.TEMPLE_ENEMY_KEYS and enemy.temple_spawn_at == 0
                  and enemy.y >= 70 and not enemy.frozen):
                enemy.temple_spawn_at = now or 1
                if worms < worm_cap and random.random() < (.18, .24, .28)[tier]:
                    hp = enemy.max_hp
                    if hp is None:
                        pistol = config.WEAPON_DEFS['pistol']
                        hits = pistol.large_shots if enemy.is_large else pistol.normal_shots
                        hp = math.ceil(hits * enemy.health_mult) * self.enemy_hp_mult
                    count = min(random.randint(1, (2, 2, 3)[tier]), worm_cap - worms)
                    for index in range(count):
                        offset = (index - (count - 1) / 2) * enemy.w / 3
                        self._spawn_temple_worm(enemy, config.round_enemy_hp(hp * config.TEMPLE_WORM_HP_RATIO), offset, 2.5)
                    worms += count

    def _reset_trench_cannons(self, now):
        self.trench_cannon_side = 0
        whale = self.finale_whale
        opening = 'whale_outside_opening' if whale and whale.phase == 'outside' else 'opening'
        self.trench_cannon_at = now + config.TRENCH_CANNON[opening]

    def _update_trench_cannons(self, now):
        whale = self.finale_whale
        active = whale.phase in whale.COMBAT_PHASES if whale else isinstance(self.boss, ShieldfishBoss)
        if not active or now < self.trench_cannon_at:
            return
        fire_damage = 1 if not self.infinite_mode and self._campaign_tier() == 0 else 2
        self.enemy_projectiles.extend(
            cannon_shots(self.trench_cannon_side, whale=whale is not None, fire_damage=fire_damage))
        self.trench_cannon_side ^= 1
        outside_whale = bool(whale and whale.phase == 'outside')
        if self.infinite_mode:
            base = config.TRENCH_CANNON['whale_outside_interval' if outside_whale else 'interval']
            floor = config.TRENCH_CANNON['infinite_whale_outside_min_interval' if outside_whale
                                         else 'infinite_min_interval']
            interval = max(floor, base - 12 * self.infinite_boss_index)
        else:
            tier = self._campaign_tier()
            key = ('campaign_whale_outside_interval' if outside_whale
                   else 'campaign_whale_inside_interval' if whale
                   else 'campaign_trench_interval')
            interval = config.TRENCH_CANNON[key][tier]
        self.trench_cannon_at = now + interval

    def _resolve_enemy_shot(self, shot, player, now):
        if isinstance(shot, TrenchBolt):
            if shot.kind == 'ice' and not self._player_is_invincible(now):
                player.niu_freeze_until = max(player.niu_freeze_until, now + config.TRENCH_CANNON['freeze'])
            source = '海沟炮台'
            if self.finale_whale:
                source = '鲸头火球' if shot.kind == 'fire' else '鲸头冰球'
            return self._damage_player(now, shot.damage, f'被{source}击败！', hit_feedback=True)
        if not isinstance(shot, OceanSkillShot):
            return self._damage_player(now, 1, '被怪物子弹击败！', hit_feedback=True)
        before = getattr(player, 'hp', self.player_hp)
        defeated = self._damage_player(now, 1, shot.defeat_reason, hit_feedback=True)
        remaining = getattr(player, 'hp', self.player_hp)
        if remaining < before and shot.shape == 'ember':
            self._spawn_hit_effect(shot.x, shot.y, shot.tint, element='minion_fire')
        if 0 < remaining < before:
            self._apply_ocean_hit_effect(player, shot, now)
        return defeated

    @staticmethod
    def _apply_ocean_hit_effect(player, shot, now):
        effect = getattr(shot, 'effect', None)
        if effect == 'blind':
            player.ocean_blind_until = now + OCEAN_BLIND_MS
            return
        if effect not in ('bubble', 'pink_ink', 'slime'):
            return
        if player.ocean_move_locked(now) or now < player.ocean_grace_until:
            return
        player.ocean_grip = effect
        if effect == 'slime':
            rad = math.radians(shot._heading())
            speed = max(6.8, shot.speed)
            player.ocean_push = math.sin(rad) * speed, math.cos(rad) * speed
        else:
            player.ocean_grip_until = now + OCEAN_GRIP_MS[effect]
            player.ocean_grace_until = player.ocean_grip_until + OCEAN_GRIP_GRACE_MS

    def _is_factory_stage(self):
        return (self.infinite_background_level if self.infinite_mode else self.current_level) == 9

    def _start_factory_link(self, now):
        if any(e.factory_link_until or e.factory_kind == 'mini_boss' for e in self.enemies):
            return
        candidates = [e for e in self.enemies if e.factory_kind == 'original'
                      and e.y + e.h > 0 and e.y < config.GAME_AREA_BOTTOM]
        visible = set(candidates)
        self.factory_link_attempts = {trio for trio in self.factory_link_attempts if trio <= visible}
        if len(candidates) < 3:
            return
        trio = frozenset(candidates[-3:])
        if trio in self.factory_link_attempts:
            return
        self.factory_link_attempts.add(trio)
        if random.random() < .5:
            for enemy in trio:
                enemy.factory_link_until = now + 2000
                enemy._clamp_factory_health()

    def _settle_factory_link(self, now):
        linked = [e for e in self.enemies if e.factory_link_until]
        if not linked:
            return
        if all(e._damage_progress() >= .99 - 1e-9 for e in linked):
            for enemy in linked:
                self._kill_enemy(enemy, linked=True)
        elif now >= max(linked[0].factory_link_until, self.enemy_freeze_until):
            x = sum(e.x for e in linked) / len(linked)
            y = sum(e.rect().centery for e in linked) / len(linked)
            for enemy in linked:
                self.enemies.remove(enemy)
            definition = dict(key='mecha_crab', name='机械蜥蜴·熔芯（小型）', is_large=True,
                              base_speed=1.6, size=(86, 75), gold=sum(e.gold_value for e in linked),
                              sprite_asset='bosses/boss_mecha_lizard.png')
            mini = Enemy(definition)
            mini.factory_kind = 'mini_boss'
            if self.infinite_mode:
                mini.max_hp = config.round_enemy_hp(self._infinite_boss_hp() * .16)
            else:
                mini.max_hp = config.round_enemy_hp(self._campaign_boss_hp() * (.12, .16, .20)[self._campaign_tier()])
            mini.factory_patrol_direction = 1
            left, right = mini.horizontal_limits(self._player_horizontal_limits(self.player))
            mini.x = max(left, min(right, x))
            mini.y = max(Enemy.ENTRY_END_Y, min(config.GAME_AREA_BOTTOM * .46, y - mini.h / 2))
            mini.last_attack_time, mini.attack_interval = now, 1000
            self.enemies.append(mini)
            self._spawn_hit_effect(mini.x, mini.rect().centery, (120, 220, 255), True)

    def _split_factory_enemy(self, parent, now):
        count = random.randint(1, 3)
        player_bounds = self._player_horizontal_limits(self.player)
        for index in range(count):
            child = Enemy(parent.edef)
            child.factory_kind = 'fragment'
            child.unscaled_base_w = round(parent.unscaled_base_w * .74)
            child.unscaled_base_h = round(parent.unscaled_base_h * .74)
            child.base_w = child.w = round(child.unscaled_base_w * child.size_scale)
            child.base_h = child.h = round(child.unscaled_base_h * child.size_scale)
            child.max_hp = config.round_enemy_hp(parent.max_hp * .25)
            child.gold_value = 0
            child.speed = parent.speed
            left, right = child.horizontal_limits(player_bounds)
            step = min(child.w * 1.65, (right - left) / max(1, count - 1))
            half_spread = step * (count - 1) / 2
            center = max(left + half_spread, min(right - half_spread, parent.x))
            offset = index - (count - 1) / 2
            child.x = center + offset * step
            lift = max(0, 1 - abs(offset)) * child.h / 2
            child.y = max(0, min(config.GAME_AREA_BOTTOM - child.h, parent.y - lift))
            child.last_attack_time, child.attack_interval = now, parent.attack_interval
            self.enemies.append(child)

    def _special_enemy_attack(self, enemy):
        key = enemy.edef['key']
        skill = config.CAMPAIGN_SPECIAL_ENEMY_ATTACKS.get(key)
        if not skill:
            if enemy.factory_kind or (key == 'trench_comb' and enemy.trench_comb_group is not None):
                return None
            return config.REGIONAL_MINION_SKILLS.get(key)
        if 'motion' in skill and not enemy.whale_summoned:
            chapter = self.infinite_boss_index + 1 if self.infinite_mode else self.current_level
            return skill if self.state == GameState.PLAYING and not self.boss and chapter >= skill['level'] else None
        return skill if self.infinite_mode or self.current_level >= skill['level'] else None

    def _set_enemy_opening(self, enemy, now):
        skill = self._special_enemy_attack(enemy)
        if not skill:
            return
        if 'motion' in skill:
            tier = 1 if self.infinite_mode else self._campaign_tier()
            enemy.ocean_opening_at = now + config.OCEAN_SKILL_OPENING_MS[tier]
            if enemy.edef['key'] in config.REGIONAL_MINION_SKILLS:
                enemy.ocean_opening_at += 600
        else:
            reduction = config.INFINITE_PROGRESSION['enemy_special_opening_reduction_ms'] if self.infinite_mode else 0
            enemy.last_attack_time = now
            enemy.attack_interval = skill['opening_ms'] - reduction

    def _enemy_shots(self, enemy, now):
        if not enemy.factory_kind:
            tier = (min(2, 1 + self.infinite_boss_index // len(config.INFINITE_BOSS_HP))
                    if self.infinite_mode else self._campaign_tier())
            key = enemy.edef['key']
            ordinary_at = enemy.last_attack_time + enemy.attack_interval
            earlier_opening = enemy.ocean_opening_at
            enemy.ocean_opening_at = 0
            if enemy.special_attack_at:
                skill = self._special_enemy_attack(enemy)
                enemy.special_attack_at = 0
                enemy.last_attack_time = now
                enemy.attack_interval = random.randint(enemy.attack_interval_min, enemy.attack_interval_max)
                # Spend the upcoming attack: the earlier cast cannot also move up the next volley.
                if earlier_opening:
                    enemy.attack_interval += max(0, ordinary_at - now)
                if 'motion' in skill:
                    gaps = config.WHALE_MINIONS['skill_gap_ms'] if enemy.whale_summoned else config.OCEAN_SKILL_GAP_MS
                    skill_tier = 1 if self.infinite_mode and not enemy.whale_summoned else tier
                    self.next_ocean_skill_at = now + gaps[skill_tier]
                shots = self._release_ocean_skill(enemy, skill, now)
                if not enemy.ocean_burst_left:
                    enemy.special_target = None
                return shots
            target = self._nearest_player(enemy.x, enemy.y)
            if key in config.TRENCH_ATTACKS:
                return trench_enemy_shots(enemy, target, now, tier)
            if key in config.CAMPAIGN_TEMPLE_FAN_ENEMIES:
                return enemy.attack(now, target.x, config.CAMPAIGN_TEMPLE_FAN_ANGLES[tier])
            return enemy.attack(now, target.x, config.CAMPAIGN_ELITE_FANS.get(key))
        mini = enemy.factory_kind == 'mini_boss'
        enemy.last_attack_time = now
        enemy.attack_interval = 3000 if mini else random.randint(enemy.attack_interval_min, enemy.attack_interval_max)
        shots = []
        for angle in (-24, 0, 24) if mini else (0,):
            missile = AbyssProjectile('guided_missile', enemy.x + angle * enemy.size_scale,
                                      enemy.y + enemy.h, angle=angle, speed=3.6 if mini else 3,
                                      warning_ms=180, active_ms=None,
                                      scale=enemy.size_scale * (.68 if mini else .56))
            missile.missile_pass = 2
            missile.missile_turn_rate = 125 if mini else 42
            missile.missile_trail = []
            missile.unblockable = mini
            missile.persistent = False
            shots.append(missile)
        return shots

    def _release_ocean_skill(self, enemy, skill, now):
        enemy.ocean_action_until = now + 260
        action = skill.get('action')
        if action in ('rush', 'dive'):
            minion_encounters.start_rush(enemy, skill, now)
            return ()
        if action == 'guard':
            tier = 1 if self.infinite_mode else self._campaign_tier()
            enemy.ocean_guard_until = now + (2300, 2700, 3100)[tier]
            return ()
        if action == 'divide':
            self.enemies.extend(minion_encounters.divide_trench_comb(
                enemy, now, player_bounds=self._player_horizontal_limits(self.player)))
            return ()
        self._aim_ocean_skill(enemy, skill)
        if skill.get('burst'):
            count, interval = skill['burst']
            enemy.ocean_burst_left = count - 1
            enemy.ocean_burst_at = now + interval
        return make_ocean_shots(enemy, skill)

    def _waiting_for_enemy_skill(self, enemy, skill, now):
        if enemy.frozen or enemy.y < Enemy.ENTRY_END_Y:
            return True
        if enemy.special_attack_at:
            if enemy.special_target not in self.players:
                self._interrupt_ocean_skill(enemy, now)
                return True
            waiting = now < enemy.special_attack_at
            if waiting and skill.get('action') is None:
                self._aim_ocean_skill(enemy, skill)
            return waiting
        motion = skill.get('motion')
        regional = enemy.edef['key'] in config.REGIONAL_MINION_SKILLS
        if motion and now < self.next_ocean_skill_at:
            return regional
        if any(other.special_attack_at for other in self.enemies):
            return regional or not motion
        if enemy.y + enemy.h >= config.GAME_AREA_BOTTOM - 55:
            return True
        x, y = ocean_skill_origin(enemy)
        forward_only = skill.get('forward_only')
        reach = skill.get('reach')
        target = None
        nearest_distance = math.inf
        for player in self.players:
            px, py = player.rect().center
            dx, dy = px - x, py - y
            if forward_only and dy < 0:
                continue
            distance = math.hypot(dx, dy)
            if distance >= nearest_distance or (reach is not None and distance > reach):
                continue
            target, nearest_distance = player, distance
        if target is None:
            return regional
        enemy.special_target = target
        enemy.special_attack_at = now + skill['warning_ms']
        action = skill.get('action')
        if action in ('rush', 'dive'):
            enemy.ocean_dash_target = minion_encounters.rush_destination(
                enemy, skill, target, player_bounds=self._player_horizontal_limits(self.player))
            cx, cy = enemy.rect().center
            px, py = target.rect().center
            enemy.special_aim = math.degrees(math.atan2(px - cx, py - cy))
        elif action is None:
            self._aim_ocean_skill(enemy, skill)
        return True

    def _enemy_can_attack(self, enemy, now):
        if (enemy.temple_kind or enemy.chase_color is not None
                or enemy.factory_kind == 'mini_boss' and enemy.y < Enemy.ENTRY_END_Y):
            return False
        ready = enemy.should_attack(now)
        if not ready and not (enemy.special_attack_at or 0 < enemy.ocean_opening_at <= now):
            return False
        skill = self._special_enemy_attack(enemy)
        if enemy.whale_summoned:
            cap = config.WHALE_MINIONS['volley_cap'][self.finale_whale.bdef['campaign_tier']]
        else:
            cap = 1 if self.boss else 2 if self.infinite_mode else (1, 2, 2)[self._campaign_tier()]
        if skill and self._waiting_for_enemy_skill(enemy, skill, now):
            if enemy.special_attack_at and len(self.enemy_volley_times) >= cap:
                # Announce a release time that already-fired volleys can accommodate.
                earliest = self.enemy_volley_times[-cap] + 1000
                enemy.special_attack_at = max(enemy.special_attack_at, earliest)
            return False
        if not ready and not (skill and enemy.special_attack_at):
            return False
        self.enemy_volley_times[:] = [t for t in self.enemy_volley_times if now - t < 1000]
        full = len(self.enemy_volley_times) >= cap
        if not full and not enemy.special_attack_at:
            # Only spend a slot now if the advertised attack can still fire on time.
            release = next((e.special_attack_at for e in self.enemies if e.special_attack_at), 0)
            if release and release < now + 1000:
                cutoff = max(now, release) - 1000
                full = sum(t > cutoff for t in self.enemy_volley_times) + 1 >= cap
        if full:
            if not enemy.special_attack_at:
                enemy.last_attack_time += 180
            return False
        self.enemy_volley_times.append(now)
        return True

    def _spawn_whale_minions(self, now):
        whale = self.finale_whale
        tier = whale.bdef['campaign_tier']
        balance = config.WHALE_MINIONS
        # Each threshold adds one enemy to the batch after entering the exterior arena.
        age = now - whale.phase_at
        batch_size = sum(age >= step for step in balance['batch_steps_ms'])
        if not batch_size or now - self.last_spawn_time < balance['spawn_ms'][tier]:
            return
        available = balance['alive_cap'][tier] - len(self.enemies)
        distance = config.GAME_AREA_BOTTOM + 20 - Enemy.ENTRY_END_Y
        speed = distance * 1000 / (config.FPS * balance['crossing_ms'][tier])
        if not self.infinite_mode:
            speed *= balance['campaign_speed_mult']
        if self.difficulty.name == '自定义':
            speed *= self.difficulty.enemy_speed_mult
        opening = balance['opening_ms'][tier]
        for _ in range(min(available, batch_size)):
            enemy = self.spawn_enemy()
            enemy.whale_summoned = True
            enemy.speed = speed * random.uniform(.92, 1.08)
            enemy.last_attack_time = now
            enemy.attack_interval_min, enemy.attack_interval_max = balance['attack_ms'][tier]
            enemy.attack_interval = opening
            if enemy.edef['key'] in config.OCEAN_WAVE_SKILLS:
                enemy.ocean_opening_at = now + opening
                enemy.attack_interval = enemy.attack_interval_min
        self.last_spawn_time = now

    def spawn_enemy(self):
        if not self.infinite_mode:
            return self._spawn_campaign_enemy()
        level = self.infinite_background_level
        pool = get_level_enemy_defs(LEVEL_CONFIGS[level - 1]) if level in (9, 10, 11, 12) else self.level_enemy_defs
        large_pool = [e for e in pool if e['is_large']]
        zong_pool = [e for e in pool if e['key'] == 'zongzong']
        normal_pool = [e for e in pool if not e['is_large'] and e['key'] != 'zongzong']
        progression = config.INFINITE_PROGRESSION
        zong_chance = progression['zong_spawn_chance'] * (2 if level == 8 else 1)
        if level == 11:
            key = trench_wave_key(self.level_spawn_count)
            edef = next(e for e in normal_pool if e['key'] == key)
            self.level_spawn_count += 1
        elif zong_pool and random.random() < zong_chance:
            edef = random.choice(zong_pool)
        elif large_pool and random.random() < progression['large_spawn_chance']:
            edef = random.choice(large_pool)
        else: edef = random.choice(normal_pool or pool)
        e = Enemy(edef, player_bounds=self._player_horizontal_limits(self.player))
        if self.difficulty:
            e.speed *= self.difficulty.enemy_speed_mult
        e.max_hp = self._wave_enemy_hp(edef)
        if level == 9:
            e.factory_kind = 'original'
        e.speed *= 0.82
        e.speed *= config.CAMPAIGN_ENEMY_MOVE_BOOST.get(edef['key'], 1)
        e.haste_pending = not (e.is_large or e.is_zongzong) and random.random() < progression['fast_spawn_chance']
        attack_reduction = min(progression['enemy_attack_max_reduction_ms'],
                               progression['enemy_attack_step_ms'] * self.infinite_boss_index)
        e.attack_interval_min, e.attack_interval_max = (ms - attack_reduction for ms in config.INFINITE_ENEMY_ATTACK_MS)
        e.attack_interval = random.randint(e.attack_interval_min, e.attack_interval_max)
        now = config.game_ticks()
        self._set_enemy_opening(e, now)
        self.enemies.append(e)
        if edef['key'] == 'trench_hermit':
            self.enemies.append(minion_encounters.spawn_hermit_partner(
                e, now, player_bounds=self._player_horizontal_limits(self.player)))
        return e

    def _kill_enemy(self, e, *, linked=False, defeat_effect=None):
        if e not in self.enemies or (e.factory_link_until and not linked): return
        attacker = getattr(e, 'last_combat_credit', None)
        self.combat_stats.record(attacker, defeated=True)
        if e.chase_partner:
            e.chase_partner.chase_partner = None
            e.chase_partner = None
        if e.trench_partner:
            e.trench_partner.trench_partner = None
            e.trench_partner = None
        credit = 0 if e.temple_kind or e.factory_kind == 'fragment' else 3 if e.factory_kind == 'mini_boss' else 1
        gold = e.gold_value
        group = e.trench_comb_group
        if group is not None:
            gold, credit = (0, 0) if group.rewarded else (group.gold, 1)
            group.rewarded = True
        self.enemies.remove(e); self.kill_count += credit; self.level_kills += credit
        if not self.infinite_mode:
            self.campaign_enemies_defeated += 1
        now = config.game_ticks()
        if credit and now < getattr(e, 'water_mark_until', 0):
            self.water_passive_kills += 1
            if self.water_passive_kills % 20 == 0:
                if self.player_hp >= self.max_player_hp:
                    self._heal_player(1, temporary_ms=self._water_temp_hp_duration())
                else:
                    self._heal_player(1)
                self.water_heal_effects.append((self.player, now))
        self.score += gold * (10 if self.infinite_mode else 1)
        if self.spawn_decrease:
            self.spawn_interval = max(self.min_spawn_interval, self.spawn_interval - self.spawn_decrease)
        play_sound('kill')
        cx, cy = e.x, e.y+e.h//2
        left, right = self._player_horizontal_limits(self.player)
        if group is not None and gold:
            self.coins.append(Coin(max(left, min(right, cx)), cy, gold))
        elif group is None:
            for _ in range(gold):
                x = max(left, min(right, cx + random.randint(-10, 10)))
                self.coins.append(Coin(x, cy + random.randint(-5, 5), 1))
        sonar = defeat_effect == 'sonar_break'
        compact = sum(isinstance(effect, DefeatBurst) for effect in self.particles) >= 6
        self.particles.append(DefeatBurst(cx, cy, heavy=e.is_large, frozen=e.frozen,
                                          sonar=sonar, compact=compact))
        if sonar:
            self.explosions.append(Explosion(cx, cy, (115, 251, 239), 16 if e.is_large else 11,
                                             element=defeat_effect))
        whale = self.finale_whale
        if whale and self.boss is whale and e.whale_summoned:
            balance = config.WHALE_MINIONS
            ratio = (balance['infinite_damage_ratio'] if self.infinite_mode
                     else balance['damage_ratio'][whale.bdef['campaign_tier']])
            previous_hp = whale.hp
            whale.on_minion_defeated(config.game_ticks(), max(1, round(e.max_hp * ratio)))
            self._record_combat_damage(whale, attacker, previous_hp - whale.hp)
        if self._is_zongzong(e):
            for color, count in (
                ((255, 90, 35), 48),
                ((255, 225, 80), 38),
                ((80, 255, 130), 34),
                ((255, 255, 245), 26),
            ):
                self.explosions.append(Explosion(cx + random.randint(-8, 8), cy + random.randint(-8, 8), color, count))
            for _ in range(5):
                ox = random.randint(-38, 38)
                oy = random.randint(-28, 28)
                self.explosions.append(Explosion(cx + ox, cy + oy, (255, 150, 45), 24))
            self.particles.append(Particle(cx, cy, (255, 230, 80), 48))
            self.particles.append(Particle(cx, cy, (90, 255, 150), 38))
        if e.is_large and self.difficulty and self.difficulty.name == '简单' and random.random() < 0.25:
            self._heal_player(1)
            self.particles.append(Particle(cx, cy, (100, 255, 120), 18))
        if e.infected:
            blast_weapon = 'pistol'
            damage = 2.0 + 0.10 * e.max_health('pistol')
            self.explosions.append(Explosion(cx, cy, (120, 255, 80), 32))
            self.explosions.append(Explosion(cx, cy, (190, 80, 255), 24))
            self.particles.append(Particle(cx, cy, (120, 255, 80), 28))
            self.particles.append(Particle(cx, cy, (190, 80, 255), 18))
            for other in self.enemies[:]:
                if math.hypot(other.x - cx, other.y + other.h // 2 - cy) <= 120:
                    if self._show_immune(other):
                        continue
                    self._hit_target(other, getattr(e, 'infected_credit', None), blast_weapon, damage)
                    self._spawn_hit_effect(other.x, other.y + other.h // 2, (120, 255, 80), other.is_large)
                    self._play_skill_hit_sound(now)
                    if other.is_killed(blast_weapon):
                        self._kill_enemy(other)
            if self.boss:
                hitbox = self._boss_hitbox_in_radius(cx, cy, 120, source='skill')
                if hitbox:
                    self._hit_target(self.boss, getattr(e, 'infected_credit', None), blast_weapon, damage,
                                     source='skill', hit_rect=hitbox)
                    self._settle_boss_if_killed()
        if e.factory_kind == 'original' and not linked:
            self._split_factory_enemy(e, config.game_ticks())

    def _play_skill_hit_sound(self, now):
        if now - self.last_skill_hit_sound >= 80:
            play_sound('hit')
            self.last_skill_hit_sound = now

    def _play_laser_hit_sound(self, now):
        if now - self.last_laser_hit_sound >= 220:
            play_sound('laser_hit')
            self.last_laser_hit_sound = now

    def _spawn_hit_effect(self, x, y, color, heavy=False, *, element=None):
        add_hit_effect(self.explosions, self.particles, x, y, color, heavy, element=element)

    # ═══ Shop ═════════════════════════════════════════════════════════════════
    def _buy_or_equip_shop_item(self, category, key):
        self.shop_category = category
        if category == 'weapon':
            self.shop_weapon = key
            owned = self.player.owned_weapons
            equipped = self.player.current_weapon
            switch = self.try_switch_weapon
            cost = self._weapon_cost(key)
        else:
            self.shop_character = key
            owned = self.player.owned_characters
            equipped = self.player.character
            switch = self.try_switch_character
            cost = self._character_cost(CHARACTER_DEFS[key])
        self.shop_notice = ''
        if key == equipped:
            return
        buying = key not in owned
        if buying and self.player.gold < cost:
            self.shop_notice = f'金币不足，还差 {cost - self.player.gold}'
            play_sound('error')
            return
        if buying:
            owned.append(key)
        if not switch(key, self.player):
            if buying:
                owned.remove(key)
            self.shop_notice = '暂时无法装备'
            play_sound('error')
            return
        if buying:
            self.player.gold -= cost
            self.shop_notice = '已购买并装备'
            play_sound('buy')
        else:
            self.shop_notice = '已装备'

    def _open_shop(self):
        self.shop_prev_state = self.state
        self.shop_category = 'weapon'
        self.shop_weapon = self.player.current_weapon or 'pistol'
        self.shop_character = self.player.character or 'ice'
        self.shop_notice = ''
        self.state = GameState.SHOP

    def _close_shop(self):
        self.state = self.shop_prev_state

    def _submarine_cost(self):
        costs = config.SUBMARINE_PURCHASE_COSTS
        return costs[min(self.submarine_purchases, len(costs) - 1)]

    def _buy_submarine(self):
        if self.submarine is not None:
            self.shop_notice = '场上已有潜艇'
            play_sound('error')
            return
        cost = self._submarine_cost()
        if self.player.gold < cost:
            self.shop_notice = f'金币不足，还差 {cost - self.player.gold}'
            play_sound('error')
            return
        self.player.gold -= cost
        self.submarine_purchases += 1
        self.submarine = submarine.Submarine()
        self.shop_notice = '已购买潜艇，靠近登艇'
        play_sound('buy')

    def _handle_shop_click(self, mx, my):
        for target, rect in self._mobile_shop_rects().items():
            if target in ('panel', 'feature') or not rect.collidepoint(mx, my):
                continue
            if target == 'close':
                self._close_shop()
            elif target == 'damage_upgrade':
                self._upgrade_damage()
            elif target == 'submarine_buy':
                self._buy_submarine()
            else:
                category, key = target.split(':', 1)
                if category in ('upgrade', 'upgrade_detail'):
                    self._upgrade_weapon(key)
                elif category in ('character_upgrade', 'character_upgrade_detail'):
                    self._upgrade_character(key)
                else:
                    self._buy_or_equip_shop_item(category, key)
            return

    # ═══ Draw ═════════════════════════════════════════════════════════════════
    def level_fade_alpha(self):
        if self.state == GameState.LEVEL_TRANSITION:
            remaining = self.level_transition_end - config.game_ticks()
            fade = 1 - remaining / LEVEL_FADE_MS
        elif self.state in (GameState.PLAYING, GameState.BOSS_FIGHT):
            now = self._level_title_ticks()
            if now < self.level_title_until:
                remaining = self.level_title_until - now
                if remaining < LEVEL_FADE_MS:
                    fade = 1 - remaining / LEVEL_FADE_MS
                else:
                    fade = (self.level_fade_in_until - now) / LEVEL_FADE_MS
            elif now < self.level_title_until + LEVEL_FADE_MS:
                fade = 1 - (now - self.level_title_until) / LEVEL_FADE_MS
            else:
                fade = (self.level_fade_in_until - now) / LEVEL_FADE_MS
        else:
            return 0
        t = max(0, min(1, fade))
        return round(255 * t * t * (3 - 2 * t))

    def _uses_battlefield_view(self):
        return (self.project_boss_arena and self.difficulty is not None
                and self.state in (GameState.PLAYING, GameState.BOSS_FIGHT, GameState.LEVEL_TRANSITION,
                                   GameState.SHOP, GameState.PAUSED, GameState.PAID_REVIVE,
                                   GameState.INFINITE_CONTINUE, GameState.INFINITE_COUNTDOWN,
                                   GameState.INFINITE_REVIVING, GameState.VICTORY, GameState.GAME_OVER)
                and not (self.web_level_intro_active() or self.campaign_boss_intro_active()))

    def boss_arena_rect(self, viewport):
        return self._fit_battlefield(viewport) if self._uses_battlefield_view() else viewport

    def _fit_battlefield(self, viewport):
        size = config.SCREEN_WIDTH, config.SCREEN_HEIGHT
        header = config.WEB_SAFE_INSETS[1] + boss_hud.HEIGHT
        below = boss_hud.battlefield(viewport, round(header * viewport.w / size[0]))
        return pygame.Rect((0, 0), size).fit(below)

    def draw(self, ui_labels=None, draw_background=True, *, draw_level_fade=True, draw_intro_scrim=True,
             draw_whale_motion=True, blank_foreground=False):
        options = dict(draw_background=draw_background, draw_level_fade=draw_level_fade,
                       draw_intro_scrim=draw_intro_scrim, draw_whale_motion=draw_whale_motion,
                       blank_foreground=blank_foreground)
        if not self._uses_battlefield_view():
            self._draw_scene(ui_labels, **options)
            return

        screen, insets = config.SCR, config.WEB_SAFE_INSETS
        root = (screen if isinstance(screen, RenderSurface) else
                RenderSurface(screen, screen.get_size(), screen.get_size(), (0, 0),
                              desktop_ui=self.desktop_controls))
        viewport = self.boss_arena_rect(pygame.Rect(root.offset, root.view_size))
        arena = root.project(viewport)
        clip = root.surface.get_clip()
        arena_labels = [] if ui_labels is not None else None
        if draw_background:
            self._draw_background(root)
            options['draw_background'] = False
        now = config.game_ticks()
        draw_swift_tide(root, now, max((player.swift_field_until for player in self.players), default=0))
        try:
            # Reserve the same play area during waves and Boss entry.
            root.surface.set_clip(clip.clip(viewport))
            config.SCR = arena
            config.WEB_SAFE_INSETS = insets[0], 0, insets[2], insets[3]
            self._draw_scene(arena_labels, **options)
        finally:
            root.surface.set_clip(clip)
            config.SCR, config.WEB_SAFE_INSETS = screen, insets
        if arena_labels:
            offset = tuple((a - b) / root.scale for a, b in zip(arena.offset, root.offset))
            ui_labels.extend(boss_hud.project_labels(arena_labels, arena.scale / root.scale, offset))
        if self.boss is not None:
            self._ui_labels = ui_labels if self.state in (GameState.PLAYING, GameState.BOSS_FIGHT) else None
            self._draw_boss_hud()
            self._ui_labels = None

    def _draw_background(self, target):
        background = self.scrolling_background(target.get_size())
        target.blit(background if background is not None else self.bg, (0, 0))

    def _draw_scene(self, ui_labels, *, draw_background, draw_level_fade, draw_intro_scrim,
                    draw_whale_motion, blank_foreground):
        s = self.state
        fade = self.level_fade_alpha()
        self._ui_labels = None if fade > 0 else ui_labels
        if s == GameState.OPENING:
            self.draw_opening(config.SCR)
            return
        if s == GameState.ENDING:
            self.draw_ending(config.SCR)
            return
        intro_active = self.web_level_intro_active() or self.campaign_boss_intro_active()
        if draw_background:
            self._draw_background(config.SCR)
        if draw_whale_motion and not intro_active:
            whale_scene.draw_motion(config.SCR, self.finale_whale, blank_layer=blank_foreground)
        if self.bg_transition_prev:
            now = config.game_ticks()
            if now < self.bg_transition_until:
                remaining = (self.bg_transition_until - now) / BG_FADE_MS
                alpha = round(255 * remaining * remaining * (3 - 2 * remaining))
                prev, target = self.bg_transition_prev, config.SCR
                if alpha > 0:
                    dst = target.surface if isinstance(target, RenderSurface) else target
                    if isinstance(target, RenderSurface) and prev.get_size() == target.view_size:
                        if dst.get_masks()[3] and not prev.get_masks()[3]:
                            prev = self.bg_transition_prev = prev.convert_alpha()
                        prev.set_alpha(alpha)
                        target.blit_pixels(prev, target.offset)
                    else:
                        prev = scale_surface_cached(prev, target.get_size())
                        if dst.get_masks()[3] and not prev.get_masks()[3]:
                            prev = prev.convert_alpha()
                        prev.set_alpha(alpha)
                        target.blit(prev, (0, 0))
            else:
                self.bg_transition_prev = None
        if intro_active:
            if draw_intro_scrim:
                self._draw_scrim(100)
            self._draw_level_title()
        elif s == GameState.DIFFICULTY_SELECT: self._draw_difficulty_select()
        elif s == GameState.CUSTOM_DIFFICULTY: self._draw_custom_difficulty()
        elif s == GameState.MENU: self._draw_menu()
        elif s == GameState.KEY_SETTINGS: self._draw_key_settings()
        elif s in (GameState.PLAYING, GameState.BOSS_FIGHT):
            self._draw_game()
            if getattr(self, 'stats_peek', False) and self.exit_prompt is None:
                self._draw_pause_overlay(shade=90, peek=True)
        elif s == GameState.SHOP:
            if self.shop_prev_state in (GameState.PLAYING, GameState.BOSS_FIGHT) and self.difficulty is not None:
                self._draw_game()
            self._draw_shop_overlay()
        elif s in (GameState.LEVEL_TRANSITION, GameState.INFINITE_REVIVING): self._draw_game()
        elif s == GameState.GAME_OVER: self._draw_game(); self._draw_game_over()
        elif s == GameState.INFINITE_CONTINUE: self._draw_game(); self._draw_infinite_continue()
        elif s == GameState.INFINITE_COUNTDOWN: self._draw_game(); self._draw_infinite_countdown()
        elif s == GameState.VICTORY: self._draw_game(); self._draw_victory()
        elif s == GameState.PAUSED:
            self._draw_game()
            if self.exit_prompt is None:
                self._draw_pause_overlay()
        elif s == GameState.PAID_REVIVE: self._draw_game(); self._draw_pause_overlay()
        if self.player_hit_impact is not None:
            self._draw_player_hit_impact()
        if fade and draw_level_fade:
            self._draw_scrim(fade, (0, 0, 0))
        if self.exit_prompt is not None:
            menu_dialogs.draw_exit_confirmation(self)
        self._ui_labels = None

    def _draw_player_hit_impact(self):
        started, position = self.player_hit_impact
        progress = (pygame.time.get_ticks() - started) / 380
        if progress >= 1:
            self.player_hit_impact = None
            return

        draw_player_impact(config.SCR, position, progress, (255, 65, 35))

    def _draw_difficulty_select(self):
        menu_ui.draw_campaign(self)

    def _campaign_rects(self):
        return menu_ui.campaign_rects(self)

    def _mobile_custom_rows(self):
        width = config.SCREEN_WIDTH
        columns = 3 if width >= 640 and config.SCREEN_HEIGHT < 460 else 2
        column_width = (width - (columns + 1) * 16) // columns
        row_step = 66 if width < 640 else 36
        row_height = 58 if width < 640 else 30
        start_y = 98 if width < 640 else 82
        rows_per_column = (len(self.custom_fields) + columns - 1) // columns
        result = []
        for index, (key, _label, _min_v, _max_v, _step) in enumerate(self.custom_fields):
            col, row = divmod(index, rows_per_column)
            x, y = 16 + col * (column_width + 16), start_y + row * row_step
            panel = pygame.Rect(x, y, column_width, row_height)
            if width < 640:
                minus = pygame.Rect(x + 8, y + 26, 32, 28)
                plus = pygame.Rect(x + column_width - 40, y + 26, 32, 28)
            else:
                minus = pygame.Rect(x + column_width - 82, y, 34, 30)
                plus = pygame.Rect(x + column_width - 42, y, 34, 30)
            result.append((key, panel, minus, plus))
        return result

    def _mobile_custom_action_rects(self):
        y = config.SCREEN_HEIGHT - 66
        width = min(132, (config.SCREEN_WIDTH - 48) // 3)
        return {
            'reset': pygame.Rect(16, y, width, 48),
            'back': pygame.Rect(config.SCREEN_WIDTH // 2 - width // 2, y, width, 48),
            'select': pygame.Rect(config.SCREEN_WIDTH - width - 16, y, width, 48),
        }

    def _mobile_menu_rects(self):
        return menu_ui.home_rects()

    def _mobile_shop_rects(self):
        return menu_ui.shop_rects(self)

    def _draw_custom_difficulty(self):
        menu_ui._draw_entrance_scene(title_visible=False)
        self._draw_scrim(177, PAPER)
        self._draw_text_fit('自定义难度', self.font_heading, GOLD,
                            pygame.Rect(16, 18, config.SCREEN_WIDTH - 32, 44), align='center')
        hint = pygame.Rect(16, 62, config.SCREEN_WIDTH - 32, 20)
        keycaps.draw_key_hints(config.SCR, hint, (('↑', '↓'), '选项 ·', ('←', '→'), '调整 ·',
                                                ('Enter',), '选关 ·', ('R',), '重置 ·', ('Esc',), '返回'),
                               align='center')
        for index, (key, row, minus, plus) in enumerate(self._mobile_custom_rows()):
            focused = index == self.custom_row
            menu_ui._panel(self, row, selected=focused, fill=SURFACE if focused else PAPER)
            label = next(item[1] for item in self.custom_fields if item[0] == key)
            value = self.custom_values[key]
            value_text = f'{value:.2f}' if isinstance(value, float) else str(value)
            if config.SCREEN_WIDTH < 640:
                self._draw_text_fit(label, self.font_tiny, INK, pygame.Rect(row.x + 6, row.y + 2, row.w - 12, 22))
                value_rect = pygame.Rect(minus.right + 4, minus.y, plus.x - minus.right - 8, 28)
                self._draw_text_fit(value_text, self.font_tiny, GOLD_COLOR, value_rect, align='center')
            else:
                label_w = min(168, row.w - 160)
                self._draw_text_fit(label, self.font_tiny, INK, pygame.Rect(row.x + 8, row.y + 4, label_w, row.h - 8))
                value_rect = pygame.Rect(row.x + label_w + 10, row.y + 4, row.w - label_w - 108, row.h - 8)
                self._draw_text_fit(value_text, self.font_tiny, GOLD_COLOR, value_rect, align='right')
            menu_ui._button(self, minus, '←' if focused else '-')
            menu_ui._button(self, plus, '→' if focused else '+')
        actions = self._mobile_custom_action_rects()
        menu_ui._button(self, actions['reset'], '重置', hint='R')
        menu_ui._button(self, actions['back'], '返回', hint='Esc')
        menu_ui._button(self, actions['select'], '选关', primary=True, hint='Enter')

    def _draw_menu(self):
        menu_ui.draw_home(self)

    def _draw_key_settings(self):
        menu_dialogs.draw_key_settings(self)

    def _player_downed_age(self, player, now):
        if self.player_defeat_visual_at is not None and self.state in (
                GameState.GAME_OVER, GameState.PAID_REVIVE,
                GameState.INFINITE_CONTINUE, GameState.INFINITE_COUNTDOWN):
            return pygame.time.get_ticks() - self.player_defeat_visual_at
        return None

    def _players_to_draw(self):
        return self.players

    def _player_is_reviving(self, player):
        return self.state == GameState.INFINITE_REVIVING

    def _field_badge_obstacles(self):
        return [pygame.Rect(x - radius, y - radius, radius * 2, radius * 2)
                for _, (x, y), radius, _, _ in self.mobile_controls._buttons(self)]

    def _draw_game(self):
        ui_labels = self._ui_labels
        visual_only = self.web or self.online_view
        actor_scale = config.ACTOR_BASE_SCALE * (1 if visual_only else self.actor_scale_percent / 100)
        now = config.game_ticks()
        freeze_until = self.enemy_freeze_until
        active = self.state in (GameState.PLAYING, GameState.BOSS_FIGHT)
        if not active:
            self._ui_labels = None  # Keep all labels behind the modal, like the scene itself.
        if isinstance(self.boss, OrochiBoss) and self.boss.skill == 'storm':
            self.boss.draw_storm_lightning(self._combat_surface((self.boss.x, self.boss.y)), now)
        draw_water_drift(config.SCR, now)
        if not self._uses_battlefield_view():
            draw_swift_tide(config.SCR, now, max((player.swift_field_until for player in self.players), default=0))
        if self.finale_whale:
            whale_scene.draw_water(config.SCR, self.finale_whale, now)
            if self.finale_whale.phase in self.finale_whale.COMBAT_PHASES:
                draw_whale_cannon(config.SCR, now, self.trench_cannon_at, self.trench_cannon_side,
                                  self.enemy_projectiles, visual_scale=self._combat_zoom())
        elif isinstance(self.boss, ShieldfishBoss):
            draw_cannon_charge(config.SCR, now, self.trench_cannon_at, self.trench_cannon_side,
                               visual_scale=self._combat_zoom())
        if self.boss and self.boss.signature:
            self.boss.signature.draw(self._combat_surface((self.boss.x, self.boss.y)), self.boss, config.game_ticks())
        for ms in self.magnetic_storms: self._draw_combat_entity(ms)
        legacy_hazards = getattr(self, 'ocean_hazards', ())
        for hazard in legacy_hazards:
            if hazard.shape != 'claws':
                hazard.draw(config.SCR)
        linked = [e.rect().center for e in self.enemies if getattr(e, 'factory_link_until', 0)]
        for index, start in enumerate(linked):
            for end in linked[index + 1:]:
                draw_minion_link(config.SCR, start, end, (112, 208, 251), now, index, art='mecha-link')
        for index, (start, end) in enumerate(minion_encounters.trench_shield_links(self.enemies, now)):
            draw_minion_link(config.SCR, start, end, (115, 244, 251), now, index, shield=True)
        mobile_solo = self.mobile_web and not self.online_view
        combat_zoom = self._combat_zoom()
        warning_seconds = None if self.infinite_mode else (1.4, 1.2, 1.0)[self._campaign_tier()]
        for e in self.enemies:
            enemy_scale = actor_scale * 1.10 if mobile_solo and e.edef['key'] == 'octopus' else actor_scale
            erect = e.rect()
            e.draw(self._combat_surface(erect.center, actor=True), visual_scale=enemy_scale,
                   warning_surface=config.SCR)
            if freeze_until > e.frozen_until and now < freeze_until + 420:
                bounds = scale_rect(erect, enemy_scale)
                draw_ice_status(self._combat_surface(bounds.center, actor=True), *bounds.center, bounds.w, bounds.h, now,
                                frozen=now < freeze_until, frozen_until=freeze_until)
            if warning_seconds is not None:
                if self.boss and self.boss.absorb_target is e:
                    Draw.rect(config.SCR, (190, 85, 255), erect.inflate(12, 12), 2)
                if (not getattr(e, 'factory_link_until', 0)
                        and getattr(e, 'factory_kind', '') != 'mini_boss'
                        and config.GAME_AREA_BOTTOM + 20 - e.y <= e.movement_speed(now) * 60 * warning_seconds):
                    draw_leak_warning(config.SCR, erect.left, erect.right, config.GAME_AREA_BOTTOM - 3, now)
        for c in self.coins: c.draw(config.SCR)
        for boat in self.gift_boats: boat.draw(config.SCR)
        for box in self.gift_boxes: box.draw(config.SCR)
        if self.submarine and self.submarine.pilot is None:
            x, y = self.submarine.x, self.submarine.y
            surface = self._combat_surface((x, y))
            self.submarine.draw(surface, now)
            blit_label(surface, self.font_tiny, '靠近并停留 1 秒登艇', (185, 255, 245),
                       (x, y - submarine.HULL_SIZE[1] // 2 - 11), 16, bold=True)
        for attack in (*self.submarine_torpedoes, *self.submarine_sonars):
            attack.draw(config.SCR, now)
        if self.salvage and not self.salvage['result']:
            self._draw_salvage_items(now)
        for b in self.bullets: self._draw_combat_entity(b)
        draw_legacy_minion_windups(config.SCR, self.enemy_projectiles, now)
        draw_linked_needles(config.SCR, self.enemy_projectiles, now)
        for ep in self.enemy_projectiles:
            if isinstance(ep, OceanSkillShot):
                ep.draw(config.SCR)
            else:
                self._draw_combat_entity(ep)
        for p in self.particles: self._draw_combat_entity(p)
        armor_impacts = []
        foreground_impacts = []
        for ex in self.explosions:
            if ex.element == 'fire_shield':
                armor_impacts.append(ex)
            elif ex.element in submarine.IMPACT_EFFECTS or ex.element == 'sniper_plasma':
                foreground_impacts.append(ex)
            else:
                self._draw_combat_entity(ex)
        for fw in self.fire_walls: self._draw_combat_entity(fw)
        for ice in self.ice_floors: self._draw_combat_entity(ice)
        ice_casts = {}
        for sp in self.skill_projectiles:
            if sp.ptype == 'ice_ball':
                ice_casts.setdefault((sp.owner, sp.spawn_time), []).append(sp)
        for shots in ice_casts.values():
            for left, right in zip(shots, shots[1:]):
                start, end = (left.x, left.y), (right.x, right.y)
                if not skill_strip(config.SCR, 'ice-link', start, end, 13 * self._combat_zoom(), opacity=220):
                    draw_electric_arc(config.SCR, start, end, (88, 199, 255), 220, now, left.angle,
                                      visual_scale=self._combat_zoom())
        for sp in self.skill_projectiles: self._draw_combat_entity(sp)
        for laser in self.radiation_lasers: self._draw_combat_entity(laser)
        for shield in self.dart_shields: self._draw_combat_entity(shield)
        self._draw_laser_impacts()
        for lt in self.lightnings:
            if not lt.is_expired(): self._draw_combat_entity(lt)
        if self.boss_projectiles:
            bp_ids = {id(bp) for bp in self.boss_projectiles}
            for bp in self.boss_projectiles:
                previous = getattr(bp, 'lightning_previous', None)
                if previous is not None and id(previous) in bp_ids:
                    draw_electric_arc(config.SCR, (previous.x, previous.y), (bp.x, bp.y),
                                      (255, 190, 75), 230, now, bp.angle, visual_scale=combat_zoom)
            for bp in self.boss_projectiles:
                self._draw_combat_entity(bp)
        if self.boss:
            signature = self.boss.signature
            boss_surface = (config.SCR if isinstance(self.boss, LeviathanBoss)
                            else self._combat_surface(self.boss.rect().center, boss=True))
            if not signature or not signature.draw_bite(boss_surface, self.boss, visual_scale=actor_scale):
                self.boss.draw(boss_surface, visual_scale=actor_scale)
            if freeze_until and now < freeze_until + 420:
                for bounds in self.boss.hitboxes():
                    draw_ice_status(self._combat_surface(bounds.center, boss=True), *bounds.center, bounds.w, bounds.h, now,
                                    frozen=now < freeze_until, frozen_until=freeze_until)
            self.boss._draw_hit_flashes(boss_surface, now)
            if not self.infinite_mode:
                now = config.game_ticks()
                for shot in self.warned_boss_shots:
                    if shot.big_fireball or isinstance(shot, ReturningAxe):
                        continue
                    if isinstance(shot, CrescentWave):
                        zone = self._shot_warning_zone(shot)
                        _rect(config.SCR, (255, 112, 53, 44), zone)
                        Draw.rect(config.SCR, (255, 174, 83), zone, 2)
                        continue
                    angle = math.radians(shot.angle)
                    distance = max(0, config.SCREEN_HEIGHT - shot.y)
                    Draw.line(config.SCR, (255, 150, 65), (int(shot.x), int(shot.y)),
                                     (int(shot.x + math.tan(angle) * distance), config.SCREEN_HEIGHT), 3)
        for impact in foreground_impacts:
            impact.draw(config.SCR)
        self._draw_muzzle_flashes()
        self._draw_skill_flash()
        slow_until = max((player.snow_slow_until for player in self.players), default=0)
        if now >= slow_until:
            ZongBoss.draw_snow(config.SCR, freeze_until)
        wave_anchor = self.radiation_wave[:2] if self.radiation_wave else (0, 0)
        draw_air_wave(self._combat_surface(wave_anchor), self.radiation_wave, now)
        players = self._players_to_draw()
        reviving_players = [player for player in players if self._player_is_reviving(player)]
        swallowing = self._whale_is_swallowing()
        if not swallowing:
            for player in players:
                if now >= player.fire_shield_until or not player.fire_shield_hits:
                    continue
                if player in reviving_players:
                    continue
                if self._player_downed_age(player, now) is not None and player.character in CHARACTER_DEFS:
                    continue
                visual_scale = config.ACTOR_BASE_SCALE if self.online_view else self._player_visual_scale(player)
                player_surface = self._combat_surface((player.x, player.y), actor=True)
                draw_player_fire_armor(player_surface, player.rect(), visual_scale, now,
                                       hits=player.fire_shield_hits)
        self._draw_hud()
        if self.boss is not None and not self.online_view:
            self._draw_boss_hud()
        badge_obstacles = self._projected_field_badge_obstacles
        if badge_obstacles is None:
            badge_obstacles = self._field_badge_obstacles() if active else ()
        status_badges = []
        timer_font = (self.font_countdown if self._status_badge_scale == 1 else
                      self._ui_font(round(FIELD_TIMER_SIZE * self._status_badge_scale), 'number'))
        queue_text = self.queue_ui_text if self._ui_labels is not None else None
        for i, player in enumerate(players, 1):
            if player in reviving_players:
                continue
            visual_scale = config.ACTOR_BASE_SCALE if self.online_view else self._player_visual_scale(player)
            player_surface = self._combat_surface((player.x, player.y), actor=True)
            downed_age = self._player_downed_age(player, now)
            if downed_age is not None and player.character in CHARACTER_DEFS:
                player.draw(player_surface, visual_scale=visual_scale, downed_age=downed_age)
                continue
            if swallowing:
                progress = self.boss.swallow_progress(now)
                travel = (whale_motion.suction(progress) if isinstance(self.boss, LeviathanBoss)
                          else progress ** 2)
                if travel < .92:
                    player.draw(player_surface, visual_scale=visual_scale * max(.08, 1 - travel))
                continue
            invincible_until = self._player_invincible_until(player)
            blink_hidden = now < invincible_until and (now // INVINCIBLE_BLINK_MS) % 2 == 1
            if not blink_hidden:
                if self.submarine and self.submarine.pilot is player and now < self.submarine.expires_at:
                    self.submarine.draw(player_surface, now)
                else:
                    player.draw(player_surface, visual_scale=visual_scale)
            self._draw_invincible_shield(player)
            draw_player_ocean_stain(player_surface, player, now, visual_scale)
            hitbox = player.rect()
            draw_ice_status(player_surface, player.x, player.y, hitbox.w * visual_scale,
                            hitbox.h * visual_scale, now, frozen=now < player.niu_freeze_until,
                            frozen_until=player.niu_freeze_until)
            water_badge = self._draw_water_boost_status(player, status_badges)
            if water_badge:
                status_badges.append(water_badge)
            ice_until = freeze_until if getattr(player, 'slot', i) == self.ice_field_slot else 0
            field_badge = draw_player_fields(
                player_surface, player, hitbox, visual_scale, now, timer_font,
                badge_surface=config.SCR, badge_scale=self._status_badge_scale, ice_until=ice_until,
                obstacles=(*badge_obstacles, *status_badges) if status_badges else badge_obstacles,
                queue_text=queue_text)
            if field_badge:
                status_badges.append(field_badge)
            self._draw_player_label(player, f'P{i}')
        for impact in armor_impacts:
            self._draw_combat_entity(impact)
        for hazard in legacy_hazards:
            if hazard.shape == 'claws':
                hazard.draw(config.SCR)
        self._draw_water_heal_effects()
        if self.salvage:
            self._draw_salvage_labels(now)
        ZongBoss.draw_snow(config.SCR, slow_until, self.font_small,
                           50 if self.infinite_mode else (15, 20, 25)[self._campaign_tier()])
        draw_ocean_blindness(config.SCR, self.player, now)
        if self.finale_whale is None:
            self._draw_level_title()
        self._draw_gift_lightning_icon()
        self._draw_rage_banner()
        self._draw_skill_nameplate()
        for player in reviving_players:
            self._draw_reviving_player(player)
        if active:
            self.mobile_controls.draw(config.SCR, self)
            if self.desktop_controls:
                fps = round(self.clock.get_fps())
                self._draw_text_fit(f'FPS {fps or "--"}', self.font_tiny, (180, 220, 232),
                                    self.hud_fps_rect, align='right')
        self._ui_labels = ui_labels

    def _draw_salvage_items(self, now):
        target = config.SCR
        event = self.salvage
        if event['kind'] == 'pearls':
            collected = event['collected']
            items = [(position, 'salvage_pearl', 54 if i == collected else 32)
                     for i, position in enumerate(event['pearl_positions']) if i >= collected]
        else:
            items = [(event['rescue_pos'], 'salvage_rescue', 60),
                     (event['chest_pos'], 'salvage_cache', 60)]
        for (x, y), asset, size in items:
            image = image_asset(f'props/{asset}.png')
            if image is None:
                continue
            slot = pygame.Rect(0, 0, size, size)
            slot.center = (x, y + round(2 * math.sin(now / 360)))
            rect = image.get_rect().fit(slot)
            if isinstance(target, RenderSurface):
                target.blit(image, rect.topleft, logical_size=rect.size, static=True)
            else:
                target.blit(scale_surface_cached(image, rect.size), rect.topleft)

    def _draw_salvage_labels(self, now):
        event = self.salvage
        teal, gold = (158, 253, 232), (255, 219, 139)

        def caption(text, x, y, width, color):
            box = pygame.Rect(0, 0, width, 22)
            box.center = (x, y)
            Draw.rect(config.SCR, (12, 35, 49), box, border_radius=6)
            self._draw_text_fit(text, self.font_tiny, color, box.inflate(-6, -2), align='center')

        result = event['result']
        seconds = max(0, math.ceil((event['expires_at'] - now) / 1000))
        timer_color = gold if seconds <= 3 else WHITE
        if event['kind'] == 'pearls':
            positions = event['pearl_positions']
            pearl_color = (239, 210, 255)
            if result:
                x, y = config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2
                caption(f'集齐三珠 · 全队射速提升 {salvage.PEARL_BUFF_MS / 1000:g} 秒',
                        x, y, 195, pearl_color)
                return
            caption(f'潮汐寻珠 · 集齐提射速 · {seconds}秒',
                    positions[1][0], min(y for _, y in positions) - 50, 210, timer_color)
            for i, (x, y) in enumerate(positions):
                if i == event['collected']:
                    caption(f'靠近采珠 · {i + 1}/3', x, y + 40, 108, pearl_color)
                elif i > event['collected']:
                    caption(str(i + 1), x, y + 25, 25, pearl_color)
            return

        rescue_x, rescue_y = event['rescue_pos']
        chest_x, chest_y = event['chest_pos']
        if result:
            x, y = event[result + '_pos']
            sub_healed = event.get('sub_healed', 0)
            sub_extended = event.get('sub_extended', 0)
            box_w = 148
            if event['healed'] and sub_healed:
                message = f'救援成功 · 生命 +{salvage.RESCUE_HEAL} / 潜艇 +{sub_healed}'
                box_w = 192
            elif event['healed'] and sub_extended:
                message = f'救援成功 · 生命 +{salvage.RESCUE_HEAL} / 潜艇 +{sub_extended}s'
                box_w = 200
            elif event['healed']:
                message = f'救援成功 · 全队生命 +{salvage.RESCUE_HEAL}'
                box_w = 164
            elif sub_healed:
                message = f'维修成功 · 潜艇 +{sub_healed}'
            elif sub_extended:
                message = f'续航延长 · 潜艇 +{sub_extended}s'
                box_w = 164
            elif result == 'rescue':
                message = f"全员满血 · 金币 +{event['reward_gold']}"
            else:
                message = f"打捞成功 · 金币 +{event['reward_gold']}"
            caption(message, x, y - 47, box_w, teal if result == 'rescue' else gold)
            return

        caption(f'深海打捞 · 二选一 · {seconds}秒', (rescue_x + chest_x) / 2,
                min(rescue_y, chest_y) - 50, 174, timer_color)
        rescue_holding = event.get('rescue_hold_since') is not None
        rescue_label = '打捞中' if rescue_holding else f'停留 {salvage.RESCUE_HOLD_MS / 1000:g} 秒'
        caption(f'{rescue_label} · 生命+{salvage.RESCUE_HEAL}/艇+{salvage.SUBMARINE_HEAL}',
                rescue_x, rescue_y + 40, 156, teal)
        if rescue_holding:
            progress = max(0, min(1, (now - event['rescue_hold_since']) / salvage.RESCUE_HOLD_MS))
            bar = pygame.Rect(rescue_x - 46, rescue_y + 51, 92, 5)
            Draw.rect(config.SCR, (16, 37, 48), bar)
            Draw.rect(config.SCR, teal, (*bar.topleft, round(bar.w * progress), bar.h))
        holding = event['hold_since'] is not None
        label = '打捞中' if holding else f'停留 {salvage.HOLD_MS / 1000:g} 秒'
        caption(f"{label} · {event['gold']}金", chest_x, chest_y + 40, 132, gold)
        if holding:
            progress = max(0, min(1, (now - event['hold_since']) / salvage.HOLD_MS))
            bar = pygame.Rect(chest_x - 46, chest_y + 51, 92, 5)
            Draw.rect(config.SCR, (16, 37, 48), bar)
            Draw.rect(config.SCR, gold, (*bar.topleft, round(bar.w * progress), bar.h))

    def _draw_boss_hud(self):
        boss = self.boss
        safe_left, safe_top, safe_right, _ = config.WEB_SAFE_INSETS
        width = min(boss_hud.WIDTH, config.SCREEN_WIDTH - safe_left - safe_right - 12)
        if width <= 16:
            return
        panel = pygame.Rect(0, safe_top + boss_hud.TOP_MARGIN, width, boss_hud.ROW_HEIGHT)
        panel.centerx = config.SCREEN_WIDTH // 2
        panel.x = max(safe_left + 6, min(panel.x, config.SCREEN_WIDTH - safe_right - width - 6))
        self._draw_panel(*panel, accent=(74, 132, 148), fill=(7, 23, 36), r=6, alpha=125)
        row = panel.inflate(-14, -4)
        now = config.game_ticks()
        entering = now < boss.intro_until
        name = boss.name
        hints = []
        if isinstance(boss, ZongBoss):
            name = f'小粽粽 × {sum(hp > 0 for hp in boss.body_hp)}'
            if boss.fusion_mode:
                name += ' · 护盾' if boss.fusion_mode == 'shield' else ' · 狂暴'
        if isinstance(boss, OrochiBoss) and boss.skill == 'storm':
            heads = sum(hp > 0 for hp in boss.head_hp)
            seconds = max(0, boss.STORM_DURATION - boss.age(now)) / 1000
            hints.append((f'击碎气泡 {heads} · {seconds:.1f}s', (255, 229, 181)))

        remaining_hp = math.ceil(max(0, min(boss.hp, boss.max_hp)))
        hp_text = f'{remaining_hp} / {math.ceil(boss.max_hp)}'
        name_width, hp_width = row.w * 39 // 100, row.w * 32 // 100
        gap = min(8, row.w // 12)
        name_rect = pygame.Rect(row.x, row.y, name_width, row.h)
        hp_rect = pygame.Rect(row.right - hp_width, row.y, hp_width, row.h)
        self._draw_text_fit(name, self.font_tiny, WHITE, name_rect)
        self._draw_text_fit(hp_text, self.font_number, (209, 237, 246), hp_rect, align='right')

        bar = pygame.Rect(0, 0, hp_rect.left - name_rect.right - 2 * gap, 6)
        ratio = max(0, min(1, boss.hp / boss.max_hp))
        color = (40, 200, 80) if ratio > 0.5 else (240, 200, 40) if ratio > 0.25 else (240, 60, 50)
        filled = round(bar.w * ratio)
        gate = boss.gate if isinstance(boss, LeviathanBoss) else None
        rendered = isinstance(config.SCR, RenderSurface)
        bar_px = (config.SCR.length(bar.w), config.SCR.length(bar.h)) if rendered else bar.size
        bar_key = (bar_px, filled, color, gate)
        cached_bar = getattr(self, '_boss_hp_bar_cache', None)
        if cached_bar is None or cached_bar[0] != bar_key:
            surf_bar = pygame.Surface(bar_px, pygame.SRCALPHA)
            view_bar = RenderSurface(surf_bar, bar.size, bar_px, (0, 0)) if rendered else surf_bar
            Draw.rect(view_bar, (13, 28, 44, 125), bar, border_radius=2)
            if filled:
                Draw.rect(view_bar, (*color, 185), (0, 0, filled, bar.h), border_radius=2)
            if gate is not None:
                for index, threshold in enumerate(boss.THRESHOLDS):
                    mark = round(bar.w * threshold)
                    ink = (248, 223, 144) if index >= gate else (112, 125, 132)
                    Draw.line(view_bar, ink, (mark, 0), (mark, bar.h - 1), 2)
            self._boss_hp_bar_cache = (bar_key, surf_bar)
        pos = (name_rect.right + gap, row.centery - bar.h // 2)
        if rendered:
            config.SCR.blit_pixels(self._boss_hp_bar_cache[1], config.SCR.point(pos))
        else:
            config.SCR.blit(self._boss_hp_bar_cache[1], pos)

        label, label_color = '', (255, 229, 181)
        whale = self.finale_whale
        remaining = self.warned_boss_shots_at - now if self.warned_boss_shots else 0
        if whale:
            label, label_color = whale.hud_hint(now, boss), (249, 220, 160)
        elif boss.signature:
            countdown = max(0, boss.signature.impact_at - now)
            label = f'{boss.signature.name} · {countdown / 1000:.1f}s' if countdown else boss.signature.name
        elif isinstance(boss, OrochiBoss) and now < boss.invincible_until:
            label, label_color = f'再生护盾 · {(boss.invincible_until - now) / 1000:.1f}s', (180, 215, 255)
        elif isinstance(boss, AncientWhaleBoss) and boss.suction_active(now):
            damage = math.ceil(boss.suction_damage_remaining)
            seconds = (boss.skill_started_at + boss.SUCTION_MS - now) / 1000
            label = f'打断还差 {damage} 伤害 · {seconds:.1f}s'
        elif isinstance(boss, ShieldfishBoss) and now < boss.skill_end_at:
            label = '下颌暴露 · 反击' if now >= boss.recovery_at and boss.exposed(now) else boss.LABELS[boss.current_skill]
            label_color = (179, 234, 248)
        elif remaining > 0:
            label, label_color = f'危险 · {remaining / 1000:.1f}s', (255, 205, 139)
        elif entering:
            label, label_color = '首领来袭', (255, 184, 112)
        if label:
            hints.append((label, label_color))
        if isinstance(boss, ZongBoss) and not self.infinite_mode:
            warning = ''
            if boss.fusion_warning_mode:
                warning = '反射预警 · 停火' if boss.fusion_warning_mode == 'shield' else '融合预警 · 躲避火弹'
            elif 0 < boss.next_revive_check - now <= 2000 and not boss.campaign_revived:
                warning = '分身即将复活'
            if warning:
                hints.append((warning, GOLD_COLOR))
        if hints:
            hint = '  ·  '.join(text for text, _ in hints)
            self._draw_text_fit(hint, self.font_home_hint, hints[-1][1],
                                pygame.Rect(row.x, panel.bottom + 1, row.w, 13), align='center')

    def _draw_rage_banner(self):
        """显示熔核破阵提示。"""
        now = config.game_ticks()
        if now >= self.rage_banner_until:
            return
        w, h = 408, 96
        rendered = isinstance(config.SCR, RenderSurface)
        banner_px = (config.SCR.length(w), config.SCR.length(h)) if rendered else (w, h)
        cached = getattr(self, '_rage_banner_cache', None)
        if cached is None or cached[0] != banner_px:
            canvas = pygame.Surface(banner_px, pygame.SRCALPHA)
            layer = RenderSurface(canvas, (w, h), banner_px, (0, 0)) if rendered else canvas
            outline = ((18, 0), (w - 1, 0), (w - 1, h - 21),
                       (w - 23, h - 1), (0, h - 1), (0, 20))
            Draw.polygon(layer, (49, 21, 23), outline)
            Draw.polygon(layer, (101, 40, 25), ((18, 0), (126, 0), (81, h - 1), (0, h - 1), (0, 20)))
            Draw.polygon(layer, (255, 171, 87), outline, 2)
            Draw.line(layer, (137, 71, 48), (320, 22), (320, 74))

            badge = ((32, 23), (60, 23), (74, 48), (60, 73), (32, 73), (18, 48))
            Draw.polygon(layer, (144, 57, 32), badge)
            Draw.polygon(layer, (229, 126, 65), badge, 1)
            flame = ((46, 29), (54, 41), (57, 36), (63, 50), (59, 61),
                     (51, 66), (40, 65), (33, 58), (31, 49), (37, 39), (40, 46))
            Draw.polygon(layer, (255, 187, 102), flame)
            Draw.polygon(layer, (255, 231, 169), ((47, 48), (54, 57), (51, 63), (43, 63), (40, 57)))

            title, detail = '终极狂暴', '射速与移速提升'
            blit_label(layer, self.font_large, title, (255, 232, 181),
                       (95 + self.font_large.size(title)[0] // 2, 35), 48, face='title')
            blit_label(layer, self.font_small, detail, (255, 205, 160),
                       (97 + self.font_small.size(detail)[0] // 2, 70), 20)
            blit_label(layer, self.font_stat, str(RAGE_DURATION_MS // 1000), (255, 193, 112), (351, 47), 28, face='number')
            blit_label(layer, self.font_tiny, '秒', (255, 193, 112), (378, 51), 16)
            self._rage_banner_cache = (banner_px, canvas)
        canvas = self._rage_banner_cache[1]
        alpha = min(255, round((self.rage_banner_until - now) * 255 / 650))
        canvas.set_alpha(None if alpha >= 255 else alpha)
        pos = ((config.SCREEN_WIDTH - w) // 2, (config.SCREEN_HEIGHT - h) // 2)
        if rendered:
            config.SCR.blit_pixels(canvas, config.SCR.point(pos))
        else:
            config.SCR.blit(canvas, pos)
        canvas.set_alpha(None)

    def _draw_skill_nameplate(self):
        items = getattr(self, 'skill_nameplates', None)
        if not items:
            return
        now = config.game_ticks()
        has_boss = self.boss is not None and self.state == GameState.BOSS_FIGHT
        draw_nameplate(config.SCR, items, now, has_boss_hud=has_boss)

    def _draw_gift_lightning_icon(self):
        """闪电礼包激活期间在屏幕正中心显示脉动反应堆。"""
        now = config.game_ticks()
        if now >= self.gift_lightning_icon_until:
            return
        cx, cy = config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2
        s = 1 + 0.10 * math.sin(now * 0.009)
        # 光晕
        _circle(config.SCR, (255, 220, 90, 40), (cx, cy), int(46 * s), 3)
        _circle(config.SCR, (255, 235, 160, 30), (cx, cy), int(56 * s), 1)
        width, height = round(96 * s), round(64 * s)
        size = (width, height)
        position = (cx - width // 2, cy - height // 2)
        reactor = image_asset('effects/lightning_reactor.png')
        if reactor is not None:
            if isinstance(config.SCR, RenderSurface):
                config.SCR.blit(reactor, position, logical_size=size, static=True)
            else:
                config.SCR.blit(scale_surface_cached(reactor, size), position)
        else:
            _circle(config.SCR, (113, 30, 24), (cx, cy), round(29 * s))
            _circle(config.SCR, (255, 163, 48), (cx, cy), round(24 * s), 4)
            _circle(config.SCR, (255, 227, 115), (cx, cy), round(12 * s))
        # 环绕星点
        for i in range(6):
            a = now * 0.008 + i * math.tau / 6
            px = cx + math.cos(a) * 42 * s
            py = cy + math.sin(a) * 42 * s
            _circle(config.SCR, (255, 240, 160, 150), (int(px), int(py)), 2)

    def _draw_invincible_shield(self, player):
        now = config.game_ticks()
        invincible_until = self._player_invincible_until(player)
        if now >= invincible_until:
            return
        target = self._combat_surface((player.x, player.y), actor=True)
        rem = invincible_until - now
        pulse = 1 + 0.12 * math.sin(now * 0.02)
        alpha = min(170, 70 + rem // 18)
        _circle(target, (190, 235, 255, alpha), (int(player.x), int(player.y)), int(48 * pulse), 3)
        _circle(target, (255, 255, 255, alpha // 2), (int(player.x), int(player.y)), int(36 * pulse), 2)

    def _level_title_ticks(self):
        # Online snapshots carry deadlines in the host's simulation time.
        return pygame.time.get_ticks() if not self.online_view else config.game_ticks()

    def campaign_boss_intro_active(self):
        return (not self.infinite_mode and self.state == GameState.PLAYING
                and self._boss_starts_immediately()
                and self._level_title_ticks() < self.level_title_until)

    def web_level_intro_active(self):
        return (self.state in (GameState.PLAYING, GameState.BOSS_FIGHT)
                and not (self.online_view and self.finale_whale is not None)
                and self._level_title_ticks() < self.level_title_until)

    def _draw_level_title(self):
        if self._level_title_ticks() >= self.level_title_until:
            return
        level = self.infinite_background_level if self.infinite_mode else self.current_level
        lcfg = LEVEL_CONFIGS[level - 1]
        label = f'第{self.chapter}章' if self.infinite_mode else f'第{level}关'
        top = 68 if config.MOBILE_LANDSCAPE_VIEW and config.SCREEN_HEIGHT < 480 else 102
        if self.infinite_mode and not config.MOBILE_LANDSCAPE_VIEW:
            top = self.hud_diagnostics_y + 4
        compact = not config.MOBILE_LANDSCAPE_VIEW and not self.desktop_controls
        width = 224 if compact else 354
        plaque = pygame.Rect(0, top, width, 106)
        plaque.center = (config.SCREEN_WIDTH // 2, config.SCREEN_HEIGHT // 2)
        top = plaque.top
        target = config.SCR
        self._draw_panel(*plaque, accent=(49, 68, 82), fill=(12, 23, 33), r=6, alpha=246)
        Draw.rect(target, (219, 234, 246), (plaque.left, top, 3, plaque.height))

        boss = BOSS_DEFS[lcfg['boss_idx']]
        boss_width = 104 if compact else 132
        boss_x = plaque.right - boss_width // 2 + (0 if compact else 7)
        text_left = plaque.left + (10 if compact else 16)
        text_width = plaque.width - boss_width - (14 if compact else 20)
        if compact:
            label_rect = pygame.Rect(text_left, top + 9, text_width, 19)
            title_rect = pygame.Rect(text_left, top + 28, text_width, 33)
        else:
            label_rect = pygame.Rect(text_left, top + 20, 50, 32)
            divider_x = label_rect.right + 6
            Draw.line(target, (76, 101, 120), (divider_x, top + 20), (divider_x, top + 52))
            title_rect = pygame.Rect(divider_x + 8, top + 12, text_width - 64, 48)
        self._draw_text_fit(label, self.font_tiny, (178, 202, 220), label_rect, align='center')
        self._draw_text_fit(lcfg['title'], self.font_large, (245, 249, 255), title_rect, align='center')
        name_rect = pygame.Rect(boss_x - boss_width // 2 + 2, top + 81, boss_width - 5, 21)
        if compact:
            name_rect.x -= 10
            name_rect.w += 10
        self._draw_text_fit(boss['name'], self.font_small if compact else self.font_tiny,
                            (225, 237, 247), name_rect, align='center')
        enemy_center = (text_left + text_width // 2, top + 80)
        if not lcfg['enemy_pool']:
            self._draw_text_fit('直接挑战', self.font_tiny, (178, 202, 220),
                                pygame.Rect(text_left, top + 68, text_width, 24), align='center')
        boss_slot = pygame.Rect(boss_x - boss_width // 2, top - (28 if compact else 67),
                                boss_width + (12 if compact else 20), 100 if compact else 146)
        if compact and level == 12:
            boss_slot.centery = top + 5
        self._draw_level_title_art(level, enemy_center, boss_slot, compact)

    def _draw_level_title_art(self, level, center, boss_slot, compact):
        *enemies, boss = level_title_assets(level)
        art = [level_title_image(name, web=self.web) for name in enemies]
        icon_width = 28 if compact else 30
        step = icon_width + 5
        art = [image for image in art if image is not None]
        x = center[0] - (len(art) * step - 5) // 2
        slots = [(image, pygame.Rect(x + i * step, center[1] - 14, icon_width, 28))
                 for i, image in enumerate(art)]
        boss_art = level_title_image(boss, web=self.web)
        if boss_art is not None:
            slots.append((boss_art, boss_slot))

        target = config.SCR
        for image, slot in slots:
            is_boss = image is boss_art
            image = trim_transparent(image)[0]
            if image.get_width() and image.get_height():
                rect = image.get_rect().fit(slot)
                if is_boss:
                    shadow = pygame.Rect(0, 0, max(1, rect.w * 3 // 4), 12)
                    shadow.center = (rect.centerx, rect.bottom - 2)
                    Draw.ellipse(target, (5, 10, 16), shadow)
                if isinstance(target, RenderSurface):
                    target.blit(image, rect.topleft, logical_size=rect.size, static=True)
                else:
                    target.blit(scale_surface_cached(image, rect.size), rect.topleft)

    def _draw_laser_impacts(self):
        """激光命中 Boss 的灼烧冲击动画：扩散双环 + 放射火花 + 灼烧亮点。"""
        now = config.game_ticks()
        for impact in self.laser_impacts[:]:
            ix, iy, t0 = impact
            age = now - t0
            if age > 300:
                self.laser_impacts.remove(impact)
                continue
            target = self._combat_surface((ix, iy))
            p = age / 300
            fade = 1.0 - p
            diameter = 28 + 104 * p
            if skill_sprite(target, 'radiation-hit', (ix, iy), (diameter, diameter),
                            angle=t0 % 360, opacity=round(255 * fade)):
                continue
            draw_glow(target, (ix, iy), 30, (120, 255, 140), int(255 * fade))
            ring_r = int(12 + p * 52)
            _circle(target, (120, 255, 140, int(200 * fade)), (ix, iy), ring_r, 3)
            _circle(target, (200, 90, 255, int(120 * fade)), (ix, iy), int(ring_r * 0.65), 2)
            for si in range(6):
                a = si * math.tau / 6 + t0 * 0.02
                d = 10 + p * 40
                _circle(target, (210, 255, 170, int(220 * fade)),
                        (ix + int(math.cos(a) * d), iy + int(math.sin(a) * d)), 3)
            _circle(target, (255, 255, 220, int(230 * fade)), (ix, iy), int(9 * fade) + 2)

    def _draw_water_heal_effects(self):
        now = config.game_ticks()
        for player, start in self.water_heal_effects[:]:
            age = now - start
            if age >= 800:
                self.water_heal_effects.remove((player, start))
                continue
            target = self._combat_surface((player.x, player.y))
            draw_water_heal(target, (player.x, player.y - 8), max(0, age) / 800)

    def _flash_skill(self, player, now):
        if player.character in CHARACTER_DEFS:
            self.skill_flash = (player.x, player.y - 22, now, CHARACTER_DEFS[player.character].color)

    def _draw_skill_flash(self):
        if self.skill_flash is None:
            return
        x, y, start, color = self.skill_flash
        progress = max(0, config.game_ticks() - start) / 340
        if progress >= 1:
            self.skill_flash = None
            return
        target = self._combat_surface((x, y))
        radius = round(16 + 42 * progress)
        alpha = round(205 * (1 - progress))
        center = (round(x), round(y))
        if config.reduced_effects:
            _circle(target, (*color, alpha), center, radius, 2)
            return
        draw_glow(target, center, 38, color, alpha)
        _circle(target, (*color, alpha // 2), center, radius + 4, 3)
        _circle(target, (*color, alpha), center, radius, 2)
        for ray in range(6):
            angle = ray * math.tau / 6 + progress * 0.5
            dx, dy = math.cos(angle), math.sin(angle)
            _line(target, (235, 248, 255, alpha), (x + dx * radius, y + dy * radius),
                  (x + dx * (radius + 9), y + dy * (radius + 9)), 2)

    def _draw_muzzle_flashes(self):
        now = config.game_ticks()
        scale = whale_scene.actor_scale(self.finale_whale, now)
        for player, start, weapon in self.muzzle_flashes[:]:
            progress = max(0, now - start) / 90
            if progress >= 1:
                self.muzzle_flashes.remove((player, start, weapon))
                continue
            target = self._combat_surface((player.x, player.y))
            draw_muzzle_flash(target, (player.x, player.y - 34 * scale), (0, -1), weapon, 1 - progress)

    def _draw_reviving_player(self, player):
        visual_scale = config.ACTOR_BASE_SCALE if self.online_view else self._player_visual_scale(player)
        surface = self._combat_surface((player.x, player.y), actor=True)
        player.draw(surface, visual_scale=visual_scale, reviving=True)
        bounds = scale_rect(player.rect(), visual_scale * self._combat_zoom())
        badge = pygame.Rect(0, 0, 64, 20)
        badge.midbottom = bounds.centerx, bounds.top - 12
        if badge.top < 0:
            badge.midtop = bounds.centerx, bounds.bottom + 12
        badge.clamp_ip(pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
        _rect(config.SCR, (5, 18, 34, 220), badge, border_radius=5)
        self._draw_text_fit('复活中', self.font_tiny, (190, 246, 255), badge, align='center')

    def _draw_player_label(self, player, label):
        now = config.game_ticks()
        bounds = scale_rect(player.rect(), whale_scene.actor_scale(self.finale_whale, now))
        piloting = bool(self.submarine and self.submarine.pilot is player and now < self.submarine.expires_at)
        avatar = submarine.pilot_avatar(getattr(player, 'character', None)) if piloting else None
        badge = pygame.Rect(0, 0, 28, 16)
        badge.bottomright = (bounds.left - 4, bounds.bottom + 8)
        if avatar is not None:
            avatar_size = submarine.PILOT_AVATAR_SIZE
            overlap = 6
            total_left = badge.left - avatar_size + overlap
            if config.MOBILE_LANDSCAPE_VIEW and total_left < config.GAME_AREA_LEFT:
                badge.left = bounds.right + 4 + avatar_size - overlap
            elif total_left < 0:
                badge.left = avatar_size - overlap
            badge.clamp_ip(pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
            pill = badge.copy()
            pill.left = max(0, badge.left - (avatar_size // 2 - overlap))
            pill.width = badge.right - pill.left
            _rect(config.SCR, (5, 18, 34, 195), pill, border_radius=5)
            avatar_pos = (badge.left - avatar_size + overlap, badge.centery - avatar_size // 2)
            if isinstance(config.SCR, RenderSurface):
                config.SCR.blit(avatar, avatar_pos, logical_size=(avatar_size, avatar_size), static=True)
            else:
                config.SCR.blit(scale_surface_cached(avatar, (avatar_size, avatar_size)), avatar_pos)
        else:
            if config.MOBILE_LANDSCAPE_VIEW and badge.left < config.GAME_AREA_LEFT:
                badge.left = bounds.right + 4
            badge.clamp_ip(pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
            _rect(config.SCR, (5, 18, 34, 185), badge, border_radius=5)
        color = (255, 230, 160) if label == 'P1' else (170, 230, 255)
        self._draw_text_fit(label, self.font_tiny, color, badge, align='center')

    def _draw_water_status_badge(self, badge, label, bg, border, text_color):
        _rect(config.SCR, (*bg, 235), badge, border_radius=6)
        _rect(config.SCR, (*border, 160), badge, border_radius=6, width=1)
        size = round(FIELD_TIMER_SIZE * self._status_badge_scale)
        font = self._ui_font(size, 'medium')
        self._draw_text_fit(label, font, text_color, badge.inflate(-12, -4),
                            align='center')

    def _draw_water_boost_status(self, player, occupied_badges=()):
        now = config.game_ticks()
        rem = player.water_boost_until - now
        if rem <= 0:
            return
        pulse = 1 + 0.12 * math.sin(now * 0.014)
        cx, cy = int(player.x), int(player.y - 4)
        width = round(108 * self._status_badge_scale)
        height = round(24 * self._status_badge_scale)
        left = max(8, min(config.SCREEN_WIDTH - width - 8, cx - width // 2))
        gap = 3
        badge = pygame.Rect(left, cy - 50 - height, width, height)
        if badge.top < 56:
            badge.top = cy + 36
        initial_top = badge.top
        while (index := badge.collidelist(occupied_badges)) >= 0:
            badge.bottom = occupied_badges[index].top - gap
        if badge.top < 56:
            badge.top = initial_top
            while (index := badge.collidelist(occupied_badges)) >= 0:
                badge.top = occupied_badges[index].bottom + gap
        # Recover the cast time from the replicated deadline for every recipient.
        age = self._water_boost_duration() - rem
        if 0 <= age < 460:
            draw_tidal_surge(self._combat_surface((cx, cy)), (cx, cy), age / 460)
        else:
            _circle(config.SCR, (255, 35, 35, 70), (cx, cy), int(38 * pulse), 4)
            _circle(config.SCR, (255, 80, 60, 45), (cx, cy), int(48 * pulse), 2)
            for a in range(0, 360, 60):
                rad = math.radians(a + now * 0.08)
                _circle(config.SCR, (255, 50, 35, 150), (cx + math.cos(rad) * 34, cy + math.sin(rad) * 24), 4)
        self._draw_water_status_badge(
            badge, f'水增益 {rem/1000:.1f}s', (90, 12, 18), (255, 95, 80), (255, 235, 220))
        return badge

    @property
    def hud_top_inset(self):
        top = config.WEB_SAFE_INSETS[1]
        if not self._uses_battlefield_view() and not self.online_view and config.SCREEN_WIDTH < 684:
            return top + boss_hud.HEIGHT
        return top

    @property
    def hud_fps_rect(self):
        x = config.WEB_SAFE_INSETS[0]
        y = self.hud_top_inset
        return pygame.Rect(x + 111, y + (88 if self.infinite_mode else 66), 49, 21)

    @property
    def hud_diagnostics_y(self):
        return 141 if self.infinite_mode else 119

    def _draw_gift_hud(self, now, slots):
        effects = (
            ('火弹', self.gift_fire_until, (255, 153, 92)),
            ('冰弹', self.gift_ice_until, (122, 198, 255)),
            ('极速', max(p.gift_speed_until for p in self.players), (134, 244, 181)),
            ('闪电', self.gift_lightning_icon_until, (255, 219, 116)),
        )
        active = (effect for effect in reversed(effects) if effect[1] > now)
        for (name, end, color), rect in zip(active, slots):
            self._draw_panel(*rect, accent=color, fill=(6, 23, 37), r=6, alpha=219)
            seconds = (end - now + 999) // 1000
            self._draw_text_fit(f'{name} {seconds}s', self.font_tiny, color,
                                rect.inflate(-4, -2), align='center')

    def _diagnostics_rect(self):
        return pygame.Rect(config.WEB_SAFE_INSETS[0] + 8, self.hud_top_inset + 8, 162, self.hud_diagnostics_y - 9)

    def _draw_hud_stat(self, label, value, color, rect):
        label_width = self.font_tiny.size(label)[0] + 3
        self._draw_text_fit(label, self.font_tiny, color,
                            pygame.Rect(rect.x, rect.y, label_width, rect.h))
        self._draw_text_fit(str(value), self.font_countdown, color,
                            pygame.Rect(rect.x + label_width, rect.y, rect.w - label_width, rect.h))

    def _draw_hud(self):
        now = config.game_ticks()
        sx, sy = config.WEB_SAFE_INSETS[0], self.hud_top_inset
        scr = config.SCR
        diag = self._diagnostics_rect()
        if isinstance(scr, RenderSurface) and self._ui_labels is None:
            elapsed_sec = (now - self.infinite_start_time) // 1000 if self.infinite_mode else 0
            diag_key = (
                diag.x, diag.y, diag.w, diag.h, sx, sy, scr._ox, scr._oy, round(scr.scale, 4), scr.desktop_ui,
                self.player.gold, self.player.current_weapon, self.chapter, self.kill_count,
                self.infinite_mode, self.score if self.infinite_mode else self.current_level,
                self.infinite_deaths if self.infinite_mode else self.lives, elapsed_sec,
                self.difficulty.name if self.difficulty else '', self.desktop_controls,
                asset_loader.image_variant(), config.visual_style,
            )
            cached = getattr(self, '_hud_diag_cache', None)
            if cached is None or cached[0] != diag_key:
                px_rect = pygame.Rect(scr.rect(diag)).inflate(2, 2)
                buf = pygame.Surface(px_rect.size, pygame.SRCALPHA)
                local_scr = RenderSurface(buf, scr.logical_size, scr.view_size,
                                          (scr._ox - px_rect.x, scr._oy - px_rect.y),
                                          desktop_ui=scr.desktop_ui)
                config.SCR = local_scr
                try:
                    self._draw_panel(*diag, accent=(89, 188, 206), fill=(6, 23, 37), r=10, alpha=219)
                    if self.desktop_controls:
                        source = image_asset('ui/coin.png') or self.coin_surface
                        config.SCR.blit(source, (sx + 16, sy + 13),
                                        logical_size=self.coin_surface.get_size(), static=True)
                    else:
                        config.SCR.blit(self.coin_surface, (sx + 16, sy + 13))
                    self._draw_text_fit(str(self.player.gold), self.font_number, GOLD_COLOR,
                                        pygame.Rect(sx + 42, sy + 10, 46, 26))
                    if self.player.current_weapon:
                        self._draw_text_fit(WEAPON_DEFS[self.player.current_weapon].name, self.font_tiny,
                                            (166, 213, 228), pygame.Rect(sx + 77, sy + 11, 83, 24), align='right')
                    Draw.line(config.SCR, (55, 102, 121), (sx + 17, sy + 38), (sx + 160, sy + 38))
                    self._draw_text_fit(f'第 {self.chapter} 章  ·  击杀 {self.kill_count}', self.font_tiny, WHITE,
                                        pygame.Rect(sx + 17, sy + 43, 143, 21))
                    if self.infinite_mode:
                        self._draw_hud_stat('积分', self.score, (180, 220, 232),
                                            pygame.Rect(sx + 17, sy + 66, 68, 21))
                        self._draw_text_fit(f'死亡次数 {self.infinite_deaths}', self.font_tiny, (180, 220, 232),
                                            pygame.Rect(sx + 87, sy + 66, 73, 21), align='right')
                        minutes, seconds = divmod(elapsed_sec, 60)
                        self._draw_hud_stat('用时', f'{minutes:02d}:{seconds:02d}', (180, 220, 232),
                                            pygame.Rect(sx + 17, sy + 88, 90, 21))
                    else:
                        self._draw_text_fit(f'第 {self.current_level} 关  ·  生命 {self.lives}', self.font_tiny,
                                            (180, 220, 232), pygame.Rect(sx + 17, sy + 66, 90, 21))
                    if self.difficulty:
                        y = 110 if self.infinite_mode else 88
                        difficulty_label = '无限' if self.infinite_mode else self.difficulty.name
                        self._draw_text_fit(f'难度 {difficulty_label}', self.font_tiny,
                                            (180, 220, 232), pygame.Rect(sx + 17, sy + y, 143, 21))
                finally:
                    config.SCR = scr
                self._hud_diag_cache = (diag_key, buf, px_rect.topleft)
            scr.blit_pixels(self._hud_diag_cache[1], self._hud_diag_cache[2])
        else:
            self._draw_panel(*diag, accent=(89, 188, 206), fill=(6, 23, 37), r=10, alpha=219)
            if self.desktop_controls and isinstance(config.SCR, RenderSurface):
                source = image_asset('ui/coin.png') or self.coin_surface
                config.SCR.blit(source, (sx + 16, sy + 13), logical_size=self.coin_surface.get_size(), static=True)
            else:
                config.SCR.blit(self.coin_surface, (sx + 16, sy + 13))
            self._draw_text_fit(str(self.player.gold), self.font_number, GOLD_COLOR, pygame.Rect(sx + 42, sy + 10, 46, 26))
            if self.player.current_weapon:
                self._draw_text_fit(WEAPON_DEFS[self.player.current_weapon].name, self.font_tiny,
                                    (166, 213, 228), pygame.Rect(sx + 77, sy + 11, 83, 24), align='right')
            Draw.line(config.SCR, (55, 102, 121), (sx + 17, sy + 38), (sx + 160, sy + 38))
            self._draw_text_fit(f'第 {self.chapter} 章  ·  击杀 {self.kill_count}', self.font_tiny, WHITE,
                                pygame.Rect(sx + 17, sy + 43, 143, 21))
            if self.infinite_mode:
                self._draw_hud_stat('积分', self.score, (180, 220, 232), pygame.Rect(sx + 17, sy + 66, 68, 21))
                self._draw_text_fit(f'死亡次数 {self.infinite_deaths}', self.font_tiny, (180, 220, 232),
                                    pygame.Rect(sx + 87, sy + 66, 73, 21), align='right')
                minutes, seconds = divmod((now - self.infinite_start_time) // 1000, 60)
                self._draw_hud_stat('用时', f'{minutes:02d}:{seconds:02d}', (180, 220, 232),
                                    pygame.Rect(sx + 17, sy + 88, 90, 21))
            else:
                self._draw_text_fit(f'第 {self.current_level} 关  ·  生命 {self.lives}', self.font_tiny,
                                    (180, 220, 232), pygame.Rect(sx + 17, sy + 66, 90, 21))
            if self.difficulty:
                y = 110 if self.infinite_mode else 88
                difficulty_label = '无限' if self.infinite_mode else self.difficulty.name
                self._draw_text_fit(f'难度 {difficulty_label}', self.font_tiny,
                                    (180, 220, 232), pygame.Rect(sx + 17, sy + y, 143, 21))
        left, health, right = self._hud_controls()
        labels = self._ui_labels
        # Keep the bottom controls and their text behind the player on every frame.
        self._ui_labels = None
        if isinstance(scr, RenderSurface):
            show_rage = self.desktop_controls and (self.infinite_mode or self.difficulty is not DIFFICULTY_PRESETS['medium'])
            hovered = (self._hit(*self.cursor_pos, *left), self._hit(*self.cursor_pos, *right))
            hp_key = (
                tuple(left), tuple(health), tuple(right), scr._ox, scr._oy, round(scr.scale, 4), scr.desktop_ui,
                self.desktop_controls, show_rage, hovered, self.player_hp, self.max_player_hp,
                config.visual_style,
            )
            cached_hp = getattr(self, '_hud_hp_cache', None)
            if cached_hp is None or cached_hp[0] != hp_key:
                union = left.union(health).union(right)
                top_pad = 22 if self.desktop_controls else 2
                logical_box = pygame.Rect(union.x - 4, union.y - top_pad, union.w + 8, union.h + top_pad + 6)
                px_rect = pygame.Rect(scr.rect(logical_box))
                buf = pygame.Surface(px_rect.size, pygame.SRCALPHA)
                local_scr = RenderSurface(buf, scr.logical_size, scr.view_size,
                                          (scr._ox - px_rect.x, scr._oy - px_rect.y),
                                          desktop_ui=scr.desktop_ui)
                config.SCR = local_scr
                try:
                    self._draw_button('-', *left, (50, 105, 125))
                    self._draw_button('+', *right, (50, 105, 125))
                    if self.desktop_controls:
                        for rect, key in zip((left, right), DESKTOP_HUD_KEYS):
                            self._draw_keycap(key, (rect.centerx, rect.top - 11))
                        if show_rage:
                            self._draw_keycap(RAGE_KEY, (health.centerx, health.top - 11))
                    width = health.w - 12
                    x, y = health.x + 6, health.y + 2
                    self._draw_panel(*health, accent=(89, 188, 206), fill=(6, 23, 37), r=8, alpha=225)
                    bar = pygame.Rect(x, y + 16, width, 7)
                    Draw.rect(config.SCR, (66, 41, 57), bar, border_radius=4)
                    Draw.rect(config.SCR, (128, 94, 108), bar, width=1, border_radius=4)
                    fill = bar.inflate(-2, -2)
                    fill.w = max(0, min(fill.w, int(fill.w * self.player_hp / self.max_player_hp)))
                    if fill.w > 0:
                        Draw.rect(config.SCR, (78, 216, 166), fill, border_radius=3)
                        if fill.w > 5:
                            Draw.line(config.SCR, (166, 255, 216),
                                             (fill.left + 2, fill.top + 1), (fill.right - 3, fill.top + 1))
                    self._draw_text_fit(f'HP {self.player_hp}/{self.max_player_hp}', self.font_tiny, WHITE,
                                        pygame.Rect(x, y, width, 16), align='center')
                finally:
                    config.SCR = scr
                self._hud_hp_cache = (hp_key, buf, px_rect.topleft)
            scr.blit_pixels(self._hud_hp_cache[1], self._hud_hp_cache[2])
        else:
            self._draw_button('-', *left, (50, 105, 125))
            self._draw_button('+', *right, (50, 105, 125))
            if self.desktop_controls:
                for rect, key in zip((left, right), DESKTOP_HUD_KEYS):
                    self._draw_keycap(key, (rect.centerx, rect.top - 11))
                if self.infinite_mode or self.difficulty is not DIFFICULTY_PRESETS['medium']:
                    self._draw_keycap(RAGE_KEY, (health.centerx, health.top - 11))
            width = health.w - 12
            x, y = health.x + 6, health.y + 2
            self._draw_panel(*health, accent=(89, 188, 206), fill=(6, 23, 37), r=8, alpha=225)
            bar = pygame.Rect(x, y + 16, width, 7)
            Draw.rect(config.SCR, (66, 41, 57), bar, border_radius=4)
            Draw.rect(config.SCR, (128, 94, 108), bar, width=1, border_radius=4)
            fill = bar.inflate(-2, -2)
            fill.w = max(0, min(fill.w, int(fill.w * self.player_hp / self.max_player_hp)))
            if fill.w > 0:
                Draw.rect(config.SCR, (78, 216, 166), fill, border_radius=3)
                if fill.w > 5:
                    Draw.line(config.SCR, (166, 255, 216),
                                     (fill.left + 2, fill.top + 1), (fill.right - 3, fill.top + 1))
            self._draw_text_fit(f'HP {self.player_hp}/{self.max_player_hp}', self.font_tiny, WHITE,
                                pygame.Rect(x, y, width, 16), align='center')
        self._ui_labels = labels

    def _draw_shop_overlay(self):
        menu_ui.draw_shop(self)

    def _choice_rects(self):
        if self.exit_prompt is not None:
            return menu_dialogs.exit_layout()[1]
        return menu_dialogs.pause_layout(self, paid=self.state == GameState.PAID_REVIVE)[1]

    def _pause_settings_rects(self):
        return menu_dialogs.pause_layout(self)[2]

    def _web_pause_quality_rect(self):
        return menu_dialogs.pause_layout(self)[3]

    def _pause_quality_rects(self):
        return menu_dialogs.native_quality_buttons(menu_dialogs.pause_layout(self)[3])

    def _pause_effects_rect(self):
        return menu_dialogs.pause_effects_rect(self)

    def _pause_style_rect(self):
        return menu_dialogs.pause_style_rect(self)

    def _handle_pause_settings(self, pos, *, visual_only=False):
        (quieter, louder), (zoom_out, zoom_in) = self._pause_settings_rects()
        effects_rect = self._pause_effects_rect()
        style_rect = self._pause_style_rect()
        if quieter.collidepoint(pos):
            set_music_volume_percent(music_volume_percent() - 10)
        elif louder.collidepoint(pos):
            set_music_volume_percent(music_volume_percent() + 10)
        elif zoom_out.collidepoint(pos) or zoom_in.collidepoint(pos):
            delta = ACTOR_SCALE_STEP if zoom_in.collidepoint(pos) else -ACTOR_SCALE_STEP
            self.actor_scale_percent = max(ACTOR_SCALE_MIN, min(ACTOR_SCALE_MAX, self.actor_scale_percent + delta))
            if config.MOBILE_LANDSCAPE_VIEW and not visual_only:
                self._clamp_player_x(self.player)
        elif effects_rect is not None and effects_rect.collidepoint(pos):
            config.set_reduced_effects(not config.reduced_effects)
        elif style_rect is not None and style_rect.collidepoint(pos):
            config.cycle_visual_style()
            if not self.web:
                from . import animation
                from .background import clear_background_cache
                asset_loader.clear_style_caches()
                clear_background_cache()
                animation.clear_sprite_cache()
                self.title_image = image_asset('ui/title.png')
                self.bg = self._load_bg()
        elif self.desktop_controls and not self.web:
            for quality, rect in zip((2, 4), self._pause_quality_rects()):
                if rect.collidepoint(pos):
                    self.desktop_quality = quality
                    break

    def _draw_pause_overlay(self, *, shade=145, status=None, room_code=None, stats=None,
                            stage_label=None, multiplayer=False, local_slot=None, peek=False):
        if self.online_view:
            multiplayer = True
            stats = self.pause_combat_stats
        elif not multiplayer and stats is None:
            stats = self.combat_stats.snapshot()
        if stage_label is None:
            stage_label = f'第 {self.chapter} 章' if self.infinite_mode else f'第 {self.current_level} 关'
        if local_slot is None:
            local_slot = getattr(self.player, 'slot', 1)
        menu_dialogs.draw_pause(self, shade=shade, paid=self.state == GameState.PAID_REVIVE,
                                scale_bounds=(ACTOR_SCALE_MIN, ACTOR_SCALE_MAX),
                                status=status, room_code=room_code, stats=stats, local_slot=local_slot,
                                stage_label=stage_label, multiplayer=multiplayer, peek=peek)

    def _game_over_choice_rects(self):
        return menu_dialogs.results_actions()

    def _draw_game_over(self, *, active_match=False):
        menu_dialogs.draw_defeat(self, active_match=active_match)

    def _draw_infinite_continue(self):
        menu_dialogs.draw_defeat(self, infinite=True)

    def _draw_infinite_countdown(self):
        menu_dialogs.draw_countdown(self)

    def _draw_victory(self, *, seconds=None):
        if seconds is None:
            seconds = max(0, (self.victory_end - config.game_ticks() + 999) // 1000)
        menu_dialogs.draw_victory(self, seconds)

    def _ui_font(self, size, face='regular'):
        font = self._pixel_font(size, face)
        self._ui_font_styles[font] = (size, face)
        return font

    def queue_ui_text(self, text, font, color, rect, align='left'):
        style = self._ui_font_styles.get(font)
        if self._ui_labels is None or style is None:
            return False
        if rect.w > 0 and rect.h > 0:
            self._ui_labels.append((str(text), *style, tuple(color[:3]), *rect, align))
        return True

    def _draw_text_fit(self, text, font, color, rect, align='left', *, center_ink_y=False, target=None):
        if not text or rect.w <= 0 or rect.h <= 0:
            return
        if not center_ink_y and self.queue_ui_text(text, font, color, rect, align):
            return
        if target is None:
            target = config.SCR
        size, face = self._ui_font_styles[font]
        blit = target.blit
        if isinstance(target, RenderSurface):
            rect = pygame.Rect(target.rect(rect))
            size = target.length(size)
            blit = target.blit_pixels
        s, shadow = self._label_images(str(text), size, face, tuple(color), rect.size)
        if align == 'center':
            pos = s.get_rect(center=rect.center)
        elif align == 'right':
            pos = s.get_rect(midright=(rect.right, rect.centery))
        else:
            pos = s.get_rect(midleft=(rect.left, rect.centery))
        blit(shadow, pos.move(1, 1))
        blit(s, pos)

    def _rasterize_label(self, text, size, face, color, bounds):
        width, height = bounds
        while True:
            font = self._pixel_font(size, face)
            text_width = font.size(text)[0]
            if size > 1 and text_width > width:
                size = max(1, int(size * width / text_width))
                continue
            image = font.render(text, True, color)
            ink = image.get_bounding_rect()
            if size == 1 or ink.h <= height:
                break
            size = max(1, int(size * height / ink.h))
        # CJK fonts reserve extra line height around the glyphs. Fit the visible text.
        row = pygame.Rect(0, ink.y, min(width, image.get_width()), min(height, ink.h))
        shadow = font.render(text, True, (0, 8, 20))
        return image.subsurface(row), shadow.subsurface(row)

    def _pixel_font(self, size, face):
        key = size, face
        if key not in self._pixel_fonts:
            self._pixel_fonts[key] = make_font(size, face=face)
        return self._pixel_fonts[key]

    def _draw_title_text(self, text, rect, color=WHITE, accent=(90, 220, 255), font=None):
        font = font or self.font_large
        if not isinstance(config.SCR, RenderSurface) and self._ui_labels is None:
            for dx, dy, alpha in ((0, 4, 120), (0, -2, 80), (3, 0, 80), (-3, 0, 80)):
                s = font.render(str(text), True, (*accent[:3], alpha))
                config.SCR.blit(s, s.get_rect(center=rect.center).move(dx, dy))
        self._draw_text_fit(text, font, color, rect, align='center')

    def _draw_scrim(self, alpha, color=(2, 16, 25)):
        target = config.SCR
        size = target.get_size()
        if bitmap_ui.evacuation_menu.get():
            bitmap_ui.stamp(target, 'scrim', (0, 0, *size), (*color, alpha))
            return
        rendered = isinstance(target, RenderSurface)
        dst = target.surface if rendered else target
        transparent_layer = bool(dst.get_masks()[3])
        if rendered:
            size = tuple(target.length(value) for value in size)
        key = size, color, transparent_layer
        if getattr(self, '_scrim_key', None) != key:
            self._scrim_key = key
            self._scrim = pygame.Surface(size, pygame.SRCALPHA) if transparent_layer else pygame.Surface(size).convert()
            self._scrim.fill(color)
        self._scrim.set_alpha(alpha)
        if rendered:
            target.blit_pixels(self._scrim, target.offset)
        else:
            target.blit(self._scrim, (0, 0))

    def _draw_panel(self, x, y, w, h, accent=(90, 210, 255), fill=(10, 26, 48), r=12, alpha=214):
        target = config.SCR
        make_panel = bitmap_ui.panel_image if bitmap_ui.evacuation_menu.get() else panel_surface
        if isinstance(target, RenderSurface):
            panel = make_panel(target.length(w), target.length(h), tuple(accent[:3]),
                                  tuple(fill[:3]), target.length(r), alpha,
                                  target.length(1) if self.desktop_controls else 1)
            target.blit_pixels(panel, target.point((x, y)))
        else:
            panel = make_panel(w, h, tuple(accent[:3]), tuple(fill[:3]), r, alpha)
            target.blit(panel, (x, y))

    def _keycap_width(self, key):
        return min(48, max(16, keycaps.key_width(self._keycap_text(key), 11)))

    def _draw_keycap(self, key, center, *, target=None):
        if target is None:
            target = config.SCR
        rect = pygame.Rect(0, 0, self._keycap_width(key), 16)
        rect.center = center
        keycaps.draw_keycap(target, self._keycap_text(key), rect, size=11, palette=keycaps.BATTLE_KEYS)

    def _draw_button(self, text, x, y, w, h, color=(40, 130, 210), *, key=None, palette=None):
        btn = pygame.Rect(x, y, w, h)
        hovered = self._hit(*self.cursor_pos, x, y, w, h)
        if palette is None:
            fill = tuple((26 if hovered else 10) + c // 4 for c in color)
            border = tuple(min(255, (96 if hovered else 62) + c * 3 // 4) for c in color)
            ink = WHITE
            Draw.rect(config.SCR, (3, 13, 22), btn.move(0, 2), border_radius=9)
        else:
            fill, border, ink = palette
            if hovered:
                fill = tuple(min(255, channel + 12) for channel in fill)
        self._draw_panel(*btn, accent=border, fill=fill, r=9, alpha=251)
        label_rect = btn.inflate(-12, -6)
        if self.desktop_controls and key is not None:
            cap_width = self._keycap_width(key)
            if w >= 80:
                self._draw_keycap(key, (btn.right - 7 - cap_width // 2, btn.centery))
                label_rect.w -= cap_width + 5
            else:
                self._draw_keycap(key, (btn.centerx, btn.bottom + 10))
        if self.desktop_controls and isinstance(config.SCR, RenderSurface) and text in ('-', '+', '×'):
            cx, cy = btn.center
            if text == '×':
                Draw.line(config.SCR, WHITE, (cx - 6, cy - 6), (cx + 6, cy + 6), 2)
                Draw.line(config.SCR, WHITE, (cx - 6, cy + 6), (cx + 6, cy - 6), 2)
            else:
                Draw.line(config.SCR, ink, (cx - 7, cy), (cx + 7, cy), 2)
                if text == '+':
                    Draw.line(config.SCR, ink, (cx, cy - 7), (cx, cy + 7), 2)
            return
        self._draw_text_fit(text, self.font_med, ink, label_rect, align='center')
