"""The twelfth stage's whale and its four timed trials."""
import math
import random

from .. import config
from . import whale_motion, whale_scene
from .abyss import AncientWhaleBoss


class LeviathanBoss(AncientWhaleBoss):
    THRESHOLDS = (.75, .50, .25, .01)
    TRIAL_HP_PERCENT = (60, 70, 80, 90)
    SHELL_CLOSED_MS = 4200
    RIFT_OPEN_MS = 2400
    TRIAL_MS = 30000
    HEAL_FRACTION = .08
    SKILLS = ('whale_embers', 'fluke_wake', 'tidal_crescent', 'rune_geyser', 'ancient_pearl')
    OPENING_SKILLS = ('whale_embers',)
    CAST_SKILLS = SKILLS
    CAST_MS = {**AncientWhaleBoss.CAST_MS, 'whale_embers': 1800, 'fluke_wake': 2300}

    def __init__(self, bdef, difficulty):
        if 'encounter_hp' in bdef:
            # Endless chapters budget the exterior and its four opponents together.
            bdef = {**bdef, 'fixed_hp': bdef['encounter_hp'] * 100 / (100 + sum(self.TRIAL_HP_PERCENT))}
        super().__init__(bdef, difficulty)
        self.trial_hp = tuple(self.max_hp * percent / 100 for percent in self.TRIAL_HP_PERCENT)
        self.phase = 'outside'
        self.phase_at = self.fight_start_time = config.game_ticks()
        self.entered = True
        self.gate = 0
        self.inhale_wake_age = None
        self.last_eye_volley_cycle = -1
        self.trial_levels = []
        self.deadline = 0
        self.overdue = False
        self.origins = {}
        self.update()

    @property
    def swallowing(self):
        return self.phase == 'inhaling'

    def swallow_progress(self, now):
        return max(0., min(1., (now - self.phase_at) / 1550))

    def swim_time(self, now):
        pass_index = self.gate - (self.phase == 'inhaling')
        return max(0, now - self.fight_start_time) + pass_index * 5500

    def wake_age(self, now):
        if self.phase == 'inhaling' and self.inhale_wake_age is not None:
            return self.inhale_wake_age + now - self.phase_at
        if self.current_skill == 'fluke_wake' and self._casting(now):
            return now - self.skill_started_at
        return None

    def update(self):
        # The painted marking and the target for bullets/auto-aim share one camera path.
        width = config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT
        self.w = round(width * .19)
        self.h = max(20, round(self.w * .33))
        now = config.game_ticks()
        mark = whale_scene.swim_mark(self.swim_time(now), self.wake_age(now))
        self.x, y = whale_scene.arena_point(mark)
        self.y = y - self.h / 2

    def set_size_scale(self, scale):
        self.size_scale = scale
        self.update()

    def rift_open(self, now):
        elapsed = max(0, now - self.fight_start_time)
        return (self.phase == 'outside' and
                elapsed % (self.SHELL_CLOSED_MS + self.RIFT_OPEN_MS) >= self.SHELL_CLOSED_MS)

    def eye_volley(self, now, target):
        if not self.rift_open(now):
            return []
        cycle = (now - self.fight_start_time) // (self.SHELL_CLOSED_MS + self.RIFT_OPEN_MS)
        if cycle == self.last_eye_volley_cycle:
            return []
        self.last_eye_volley_cycle = cycle
        x, y = self.rect().center
        aim = math.degrees(math.atan2(target.x - x, target.y - y))
        return [self._shot('whale_ember', x, y, angle=aim + offset, speed=4.8,
                           warning_ms=0, active_ms=4500)
                for offset in (-45, -27, -9, 9, 27, 45)]

    def collides(self, rect):
        return self.rift_open(config.game_ticks()) and self.rect().colliderect(rect)

    def hitboxes(self):
        return (self.rect(),) if self.rift_open(config.game_ticks()) else ()

    def hit_by(self, weapon_name, amount=1., source='skill', hit_rect=None):
        if not self.rift_open(config.game_ticks()) or amount <= 0:
            return
        if hit_rect is not None and not self.rect().colliderect(hit_rect):
            return
        super().hit_by(weapon_name, amount, source, hit_rect)
        if self.gate < len(self.THRESHOLDS):
            floor = self.max_hp * self.THRESHOLDS[self.gate]
            if self.hp <= floor + 1e-9:
                self.hp = floor
                self.phase_at = config.game_ticks()
                self.inhale_wake_age = self.wake_age(self.phase_at)
                self.gate += 1
                self.phase = 'inhaling'
                self.current_skill = ''
                self.origins.clear()

    def should_attack(self, now):
        return self.phase == 'outside' and super().should_attack(now)

    def _next_attack_skill(self):
        if self._pending_attack_skill is None and self._used_attack_skills == {'whale_embers'}:
            self._pending_attack_skill = self._choose_attack_skill(('fluke_wake',))
        return super()._next_attack_skill()

    def _skill_shots(self, skill, player_x, player_y):
        if skill == 'whale_embers':
            # The bright tell fixes both fans' aim before either volley leaves the whale.
            x, y = self.rect().center
            target_y = config.GAME_AREA_BOTTOM if player_y is None else player_y
            aim = math.degrees(math.atan2(player_x - x, target_y - y))
            return [self._shot('whale_ember', x, y, angle=aim + offset, speed=4.8,
                               warning_ms=delay, active_ms=4500)
                    for delay, offsets in ((850, (-27, 0, 27)), (1430, (-14, 14)))
                    for offset in offsets]
        if skill == 'fluke_wake':
            # Two ranks leave a full lane open. The second gap is adjacent to the first.
            left = config.GAME_AREA_LEFT
            lane = (config.GAME_AREA_RIGHT - left) / 5
            first_gap = 1 if player_x < self.x else 3
            shots = []
            for gap, delay in zip((first_gap, 2), whale_motion.WAKE_RELEASES):
                for index in range(5):
                    if index != gap:
                        shot = self._shot('fluke_wave', left + (index + .5) * lane,
                                          config.SCREEN_HEIGHT * .20, speed=6, warning_ms=delay, active_ms=4000)
                        shot.width = lane * .80
                        shots.append(shot)
            return shots
        return super()._skill_shots(skill, player_x, player_y)

    def draw(self, surf, *, visual_scale=1):
        if self.phase != 'outside':
            return
        now = config.game_ticks()
        opened = self.rift_open(now)
        aperture = 0
        if opened:
            age = (now - self.fight_start_time) % (self.SHELL_CLOSED_MS + self.RIFT_OPEN_MS) - self.SHELL_CLOSED_MS
            aperture = 1 + round(7 * min(1., age / 160, (self.RIFT_OPEN_MS - age) / 180))
        whale_scene.draw_rift_eye(surf, self.rect(), aperture)

    def advance_inhale(self, game, now):
        if not self.origins:
            self.clear_arena(game, now)
        progress = self.swallow_progress(now)
        mouth_x, mouth_y = whale_scene.arena_point(whale_scene.MOUTH)
        travel = whale_motion.suction(progress)
        for player in game.players:
            origin = self.origins.setdefault(player, (player.x / config.SCREEN_WIDTH,
                                                       player.y / config.SCREEN_HEIGHT))
            x, y = origin[0] * config.SCREEN_WIDTH, origin[1] * config.SCREEN_HEIGHT
            # Drift inward in a current that straightens at the throat.
            arc = math.sin(math.pi * travel) * config.SCREEN_WIDTH * .055
            player.x = x + (mouth_x - x) * travel + (arc if x <= mouth_x else -arc)
            player.y = y + (mouth_y - y) * travel
        if progress < 1:
            return
        pool = range(1, 7) if self.gate <= 2 else range(7, 12)
        level = random.choice([n for n in pool if n not in self.trial_levels])
        self.trial_levels.append(level)
        definition = game._campaign_boss_definition(
            level, tier=self.bdef['campaign_tier'], fixed_hp=self.trial_hp[self.gate - 1])
        if definition['key'] == 'boss_orochi':
            definition.update(whale_trial=True, head_health_cap=32)
        echo = game._make_boss(definition)
        if level == 6:
            # Its double rush takes it offscreen during the same 30-second trial.
            echo.damage_mult = 1.25
        echo.y = 59
        echo.update()  # Cross the normal entry boundary before starting the clock.
        echo.y = min(126, max(85, config.SCREEN_HEIGHT * .18))
        game.boss = echo
        self.phase = 'inside'
        self.phase_at = now
        self.deadline = now + self.TRIAL_MS
        self.overdue = False
        self.place_players(game)

    def finish_trial(self, now, opponent):
        # Orochi plays a death animation after the lethal hit.
        hit_at = getattr(opponent, 'death_at', None)
        self.overdue = (now if hit_at is None else hit_at) > self.deadline
        self.phase = 'escaping'
        self.phase_at = now

    def emerge(self, game, now):
        self.clear_arena(game, now)
        if self.overdue:
            self.hp = min(self.max_hp, self.hp + self.max_hp * self.HEAL_FRACTION)
        self.place_players(game)
        self.origins.clear()
        self.phase = 'outside'
        self.last_eye_volley_cycle = -1
        self.phase_at = self.last_attack_time = self.fight_start_time = now
        self.hit_flashes.clear()
        self.update()
        game.boss = self

    def place_players(self, game):
        for player in game.players:
            x, _ = self.origins.get(player, (.5, 1.))
            player.x = min(config.GAME_AREA_RIGHT - 32, max(config.GAME_AREA_LEFT + 32, x * config.SCREEN_WIDTH))
            player.y = player.bottom_limit(game._player_visual_scale(player))
            player.geyser_lift_until = 0

    @staticmethod
    def clear_arena(game, now):
        # Removing a beam early must not grant the engineer a fresh cast.
        for beam in game.radiation_lasers:
            beam.owner.skill_display_duration['radiation_laser'] = beam.cooldown_ms
            beam.owner.skill_cooldowns['radiation_laser'] = beam.spawn_time + beam.duration + beam.cooldown_ms
        for group in (game.bullets, game.enemies, game.enemy_projectiles, game.boss_projectiles,
                      game.warned_boss_shots, game.fire_walls, game.ice_floors, game.skill_projectiles,
                      game.magnetic_storms, game.lightnings, game.radiation_lasers, game.dart_shields,
                      game.laser_impacts, game.particles, game.explosions, game.gift_boxes,
                      game.gift_boats, game.coins, game.muzzle_flashes):
            group.clear()
        game.warned_boss_shots_at = 0
        game._expire_active_skills(now)

    def hud_hint(self, now, opponent):
        if self.phase == 'inhaling':
            return f'巨鲸吞入 · {self.gate}/4'
        if self.phase == 'inside':
            hit_at = getattr(opponent, 'death_at', None)
            remaining = self.deadline - (now if hit_at is None else hit_at)
            if remaining < 0:
                return '已超时 · 脱困后巨鲸回血 8%'
            tenths = math.ceil(remaining / 100)
            return f'鲸腹 {self.gate}/4 · {tenths / 10:.1f} 秒'
        if self.phase == 'escaping' or self.gate and now - self.phase_at < 2200:
            return '超时脱困 · 巨鲸回血 8%' if self.overdue else '及时脱困 · 重返海域'
        hint = '血瞳睁开 · 穿过火隙反击' if self.rift_open(now) else '血瞳闭合 · 清理小怪'
        if self.current_skill in ('whale_embers', 'fluke_wake') and self._casting(now):
            skill = '鲸火齐射' if self.current_skill == 'whale_embers' else '尾鳍拍浪'
            return f'{skill} · {hint}'
        return hint
