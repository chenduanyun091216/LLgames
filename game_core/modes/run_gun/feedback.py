"""Render authoritative combat events once on each side-scrolling client."""
from functools import lru_cache
import math

from ... import config
from ...config import RIFLE_BLAST_RADIUS
from ...entities import Explosion, add_defeat_effect, add_hit_effect
from ...sounds import play_sound
from .effect_art import effect_beam, effect_sprite, effect_trail
from .tactical import ARC


FEEDBACK_TICKS = 26
RIFLE_FIREBALL_COLOR = (255, 55, 45)
# Keep the first impacts at full detail. A dense blast still marks each subsequent contact.
TOUCH_FULL_EXPLOSIONS = 5
DESKTOP_MAX_EXPLOSIONS = 20
DESKTOP_MAX_PARTICLES = 22
DESKTOP_MAX_FRAGMENTS = 16
MAX_CASINGS = 28
RING_EVENTS = {'evac_blast': (88, 27), 'evac_canister_blast': (162, 34),
               'evac_grenade_blast': (90, 29), 'evac_fire_block': (72, 18),
               'evac_mortar_impact': (58, 17), 'evac_cover_break': (44, 16),
               'evac_rocket': (48, 17), 'evac_rifle_blast': (RIFLE_BLAST_RADIUS, 24),
               'evac_boss_phase': (100, 32), 'evac_cargo': (46, 26), 'evac_wave': (48, 24),
               'evac_objective': (58, 28), 'evac_alarm': (44, 27), 'evac_boss_down': (145, 48)}
# Screen shake is intentionally disabled to prevent motion sickness; hit feel relies on
# visual impact flashes, layered explosions, sparks, knockback, and subtle micro-hitstop.
CAMERA_IMPULSES = {}
KICK_TICKS = 11
AIRSTRIKE_IMPACT_TICKS = 39
CANISTER_BLAST_TICKS = 38


class CombatFeedback:
    def __init__(self):
        self.explosions = []
        self.particles = []
        self.rings = []
        self.fragments = []
        self.casings = []
        self.airstrike_impacts = []
        self.canister_blasts = []
        self.kick_at, self.kick_strength = -KICK_TICKS, 0
        self.kick_y_strength = 0
        self.clock = 0
        self.last_event = 0
        self.last_sortie_audio = 0
        self.sound_at = {}

    def spawn_casing(self, x, y, facing, seed=0):
        """Eject a spinning brass shell casing behind the shooter."""
        vx = -facing * (1.8 + (seed % 5) * 0.35)
        vy = -3.4 - (seed % 4) * 0.45
        self.casings.append([self.clock, x, y, vx, vy, (seed * 37) % 360, -facing * (14 + (seed % 3) * 5)])
        if len(self.casings) > MAX_CASINGS:
            del self.casings[:-MAX_CASINGS]

    def sortie_audio(self, episode, audible):
        serial, sound = getattr(episode, 'audio', (0, None))
        if audible and serial > self.last_sortie_audio:
            play_sound(sound)
        self.last_sortie_audio = serial

    def kick_envelope(self, start):
        return max(0, 1 - (self.clock - start) / KICK_TICKS) ** 2

    def camera_kick(self):
        return 0

    def camera_kick_2d(self):
        return 0, 0

    @staticmethod
    def age(effects, ticks):
        if not ticks:
            return
        if ticks >= FEEDBACK_TICKS:
            effects.clear()
            return
        for effect in effects:
            for _ in range(ticks):
                effect.update()
        effects[:] = [effect for effect in effects if not effect.is_dead()]

    def sync(self, events, clock, camera, width, *, audible=True, touch=False):
        if clock > self.clock:
            dt = clock - self.clock
            self.age(self.explosions, dt)
            self.age(self.particles, dt)
            for c in self.casings:
                for _ in range(min(dt, 6)):
                    c[1] += c[3]
                    c[2] += c[4]
                    c[4] += 0.28
                    c[5] = (c[5] + c[6]) % 360
            self.clock = clock
        self.casings[:] = [c for c in self.casings if clock - c[0] < 32]
        self.rings[:] = [ring for ring in self.rings if clock - ring[0] < ring[-1]]
        self.fragments[:] = [fragment for fragment in self.fragments if clock - fragment[0] < FEEDBACK_TICKS]
        self.airstrike_impacts[:] = [impact for impact in self.airstrike_impacts
                                     if clock - impact[0] < AIRSTRIKE_IMPACT_TICKS]
        self.canister_blasts[:] = [blast for blast in self.canister_blasts
                                   if clock - blast[0] < CANISTER_BLAST_TICKS]
        sounds = set()
        for number, at, kind, x, y, color, heavy, element in events:
            if number <= self.last_event:
                continue
            self.last_event = number
            age = clock - at
            if age < 0 or age >= FEEDBACK_TICKS or not camera - 160 < x < camera + width + 160:
                continue
            explosions, particles = [], []
            sound = kind
            if kind == 'kill' and heavy:
                sound = 'evac_boss_down'
                color = (255, 183, 107)
            elif kind in ('evac_grenade_blast', 'evac_rifle_blast', 'evac_cover_break'):
                sound = 'evac_blast'
            elif kind in ('cover', 'evac_fire_block'):
                sound = 'evac_ricochet'
            elif kind in ('evac_warning', 'evac_player_hit', 'evac_shot_heavy'):
                color = None
                if kind in ('evac_player_hit', 'evac_shot_heavy'):
                    sound = None

            if kind == 'shell_eject':
                self.spawn_casing(x, y, 1 if heavy else -1, number)
                continue
            if kind == 'evac_airstrike_impact':
                self.airstrike_impacts.append((at, x, y, number))
            elif kind == 'evac_canister_blast':
                self.canister_blasts.append((at, x, y, number))
                add_defeat_effect(explosions, particles, x, y - 6, heavy=True)
                add_hit_effect(explosions, particles, x, y - 16, (255, 198, 92), True, element='fire')
            elif (touch and len(self.explosions) >= TOUCH_FULL_EXPLOSIONS) or len(self.explosions) >= DESKTOP_MAX_EXPLOSIONS:
                if color is not None or kind == 'kill':
                    tint = color or ((137, 220, 255) if element == 'ice' else (255, 185, 70))
                    explosions.append(Explosion(x, y, tint, 5 if heavy or kind == 'kill' else 2,
                                                heavy=heavy, element=element))
            elif kind == 'kill':
                add_defeat_effect(explosions, particles, x, y, heavy=heavy, frozen=element == 'ice')
                if heavy:
                    add_defeat_effect(explosions, particles, x - 29, y + 18)
                    add_defeat_effect(explosions, particles, x + 37, y - 12)
            elif kind == 'evac_grenade_blast':
                add_defeat_effect(explosions, particles, x, y, heavy=True)
                add_hit_effect(explosions, particles, x, y - 9, (255, 213, 133), True, element='fire')
            elif color is not None:
                add_hit_effect(explosions, particles, x, y, color, heavy, element=element)
            if kind in ('evac_blast', 'evac_canister_blast', 'evac_grenade_blast', 'evac_rifle_blast',
                        'evac_shield_break', 'evac_cover_break', 'kill'):
                self.fragments.append((at, x, y, number, element == 'ice'))
                if len(self.fragments) > DESKTOP_MAX_FRAGMENTS:
                    del self.fragments[:-DESKTOP_MAX_FRAGMENTS]
            strength = CAMERA_IMPULSES.get(sound, 0) or CAMERA_IMPULSES.get(kind, 0)
            if (strength and strength * self.kick_envelope(at) >
                    abs(self.kick_strength) * self.kick_envelope(self.kick_at)):
                self.kick_at = at
                self.kick_strength = strength if x >= camera + width / 2 else -strength
                self.kick_y_strength = strength * 0.72
            ring = RING_EVENTS.get(kind) or RING_EVENTS.get(sound)
            if ring:
                self.rings.append((at, x, y, color, *ring))
            for effect in explosions:
                # CombatFeedback.draw never renders Explosion.sparks — drop them so age() doesn't tick 400+ unused dicts!
                if getattr(effect, 'sparks', None):
                    effect.sparks.clear()
            for group in particles:
                # Keep every 3rd spark for crisp impact feedback without heavy per-frame overhead.
                if len(group.particles) > 1:
                    group.particles = group.particles[::3]
            self.age(explosions, age)
            self.age(particles, age)
            self.explosions.extend(explosions)
            if len(self.explosions) > DESKTOP_MAX_EXPLOSIONS + 6:
                del self.explosions[:-(DESKTOP_MAX_EXPLOSIONS + 6)]
            self.particles.extend(particles)
            if len(self.particles) > DESKTOP_MAX_PARTICLES:
                del self.particles[:-DESKTOP_MAX_PARTICLES]
            if sound and audible and age <= 9 and at >= self.sound_at.get(sound, -10) + 4:
                sounds.add(sound)
                self.sound_at[sound] = at
        for sound in sounds:
            play_sound(sound)

    def draw(self, target):
        for start, x, y, seed in self.airstrike_impacts:
            draw_airstrike_impact(target, x, y, self.clock - start, seed)
        for start, x, y, seed in self.canister_blasts:
            draw_canister_explosion(target, x, y, self.clock - start, seed)
        for effect in self.explosions:
            q_age = (effect.age // 2) * 2 if effect.life >= 10 else effect.age
            t = q_age / effect.life
            if effect.element == 'sniper_plasma':
                diameter = 35 + 96 * (1 - (1 - t) ** 6)
                effect_sprite(target, 'effects/skills/sniper-plasma.png', effect.x, effect.y,
                              diameter, diameter, opacity=255 * min(1, (1 - t) * 1.55) ** 2)
                if t < 0.28:
                    core = 28 * (1 + t * 1.6)
                    effect_sprite(target, 'muzzle', effect.x, effect.y, core, core,
                                  opacity=220 * (1 - t / 0.28), tint=(210, 245, 255))
                continue
            size = (36 if effect.heavy else 18) * (1 + (1.55 if effect.heavy else 1.35) * t)
            art = {'ice': 'ice_blades', 'water': 'water_aura', 'radiation': 'cyan_bolt',
                   'fire': 'blast'}.get(effect.element, 'blast' if effect.heavy else 'muzzle')
            if effect.heavy and 0.22 < t < 0.85:
                smoke = size * 0.92
                effect_sprite(target, 'steam', effect.x, effect.y - t * 12, smoke, smoke * 0.86,
                              opacity=82 * (1 - t), tint=(178, 184, 192))
            effect_sprite(target, art, effect.x, effect.y, size, size, opacity=240 * (1 - t),
                          tint=None if effect.heavy else effect.color)
            if effect.heavy and t < 0.30:
                core = size * 0.60
                effect_sprite(target, 'muzzle', effect.x, effect.y, core, core,
                              opacity=230 * (1 - t / 0.30), tint=(255, 244, 198))
        for group in self.particles:
            for spark in group.particles:
                fade = spark['life'] / spark['max_life']
                size = spark['size'] * 2
                c = spark['color']
                qtint = (c[0] & ~31, c[1] & ~31, c[2] & ~31)
                effect_sprite(target, 'muzzle', spark['x'], spark['y'], size, size,
                              opacity=220 * fade, tint=qtint)
        for start, x, y, color, radius, duration in self.rings:
            q_age = ((self.clock - start) // 2) * 2 if duration >= 10 else (self.clock - start)
            life = q_age / duration
            size = radius * (.48 + life)
            effect_sprite(target, 'water_aura', x, y, size * 1.4, size, opacity=185 * (1 - life) ** 1.15,
                          tint=color)
        for start, x, y, seed, frozen in self.fragments:
            draw_fragments(target, x, y, self.clock - start, seed, frozen)
        for start, cx, cy, _vx, _vy, angle, _spin in self.casings:
            age = self.clock - start
            fade = max(0, 235 * (1 - age / 32))
            q_angle = (15 * round((angle % 360) / 15)) % 360
            q_fade = 64 * max(1, min(4, round(fade / 64))) if fade > 0 else 0
            effect_sprite(target, 'amber_bolt', cx, cy, 8, 3, angle=q_angle, opacity=q_fade, tint=(255, 218, 108))


def draw_canister_explosion(target, x, y, age, seed):
    """Violent multi-stage fuel canister detonation: flash, rising fireball, shockwaves, smoke plume & flying embers."""
    if not 0 <= age < CANISTER_BLAST_TICKS:
        return
    frame = age // 2
    # 1. Rising dark-ember smoke mushroom plume
    smoke = max(0, age - 3)
    if age >= 3:
        smoke_fade = max(0.0, 1.0 - smoke / (CANISTER_BLAST_TICKS - 3))
        effect_sprite(target, 'steam', x + ((seed % 3) - 1) * smoke * 0.45, y - 34 - smoke * 1.18,
                      78 + frame * 4, 78 + frame * 5, tint=(138, 124, 118),
                      opacity=round(220 * smoke_fade))
        effect_sprite(target, 'steam', x - smoke * 0.6, y - 16 - smoke * 0.72,
                      56 + frame * 3, 52 + frame * 3, tint=(168, 132, 108),
                      opacity=round(165 * smoke_fade))
    # 2. Ground shockwave dust + scorching orange blast wave
    if age < 28:
        wave_fade = (1.0 - age / 28.0) ** 1.1
        effect_sprite(target, 'dust', x, y + 18, 124 + frame * 12, 40 + frame * 3,
                      opacity=round(215 * wave_fade))
        effect_sprite(target, 'water_aura', x, y + 10, 96 + frame * 16, 44 + frame * 5,
                      opacity=round(238 * wave_fade), tint=(255, 138, 48))
    # 3. Massive surging main fireball + twin flanking secondary fireballs
    if age < 24:
        flame = 102 + frame * 10
        effect_sprite(target, 'blast', x, y - 18 - age * 0.95, flame, flame * 0.92,
                      opacity=round(255 * min(1.0, (25 - age) / 13.0)))
    if 2 <= age < 20:
        sec_size = 56 + frame * 6
        offset = 24 + age * 2.5
        sec_alpha = round(225 * (20 - age) / 18.0)
        for side in (-1, 1):
            effect_sprite(target, 'blast', x + side * offset, y - 6 - age * 0.55,
                          sec_size, sec_size * 0.88, opacity=sec_alpha)
    # 4. Blinding initial core flash + horizontal blast tongues
    if age < 8:
        flash = 1.0 - age / 8.0
        effect_sprite(target, 'muzzle', x, y - 10, round(136 * (1.0 + age * 0.08)),
                      round(118 * (1.0 + age * 0.08)), opacity=round(255 * flash),
                      tint=(255, 248, 212))
        effect_sprite(target, 'muzzle', x - 30 - age * 3, y - 8, 132, 72, angle=180,
                      opacity=round(240 * flash), tint=(255, 198, 92))
        effect_sprite(target, 'muzzle', x + 30 + age * 3, y - 8, 132, 72, angle=0,
                      opacity=round(240 * flash), tint=(255, 198, 92))
    # 5. High-velocity flying burning embers & canister shrapnel streaks
    if age < 22:
        spark_fade = 1.0 - age / 22.0
        for i in range(8):
            heading = -2.98 + i * 0.42 + (seed % 5) * 0.05
            vx, vy = math.cos(heading), math.sin(heading)
            speed = 5.6 + (seed + i * 3) % 5
            sx = x + vx * (16 + age * speed)
            sy = y - 6 + vy * (14 + age * speed) + 0.17 * age * age
            deg = -math.degrees(math.atan2(vy + 0.03 * age, vx))
            effect_sprite(target, 'amber_bolt', sx, sy, 18, 6, angle=deg,
                          opacity=round(245 * spark_fade), tint=(255, 184, 72))


def draw_airstrike_impact(target, x, y, age, seed):
    # Scale in two-tick steps so the existing sprite cache can reuse textures.
    frame = age // 2
    smoke = max(0, age - 3)
    if age >= 3:
        effect_sprite(target, 'steam', x + smoke * .66, y - 28 - smoke * .94,
                      62 + frame * 3, 63 + frame * 4, tint=(157, 168, 178),
                      opacity=205 * (1 - smoke / (AIRSTRIKE_IMPACT_TICKS - 3)))
    if age < 25:
        effect_sprite(target, 'dust', x, y + 12, 104 + frame * 10, 33 + frame * 2,
                      opacity=196 * (1 - age / 25))
        effect_sprite(target, 'water_aura', x, y + 8, 75 + frame * 14, 34 + frame * 4,
                      opacity=225 * (1 - age / 25), tint=(116, 230, 255))
    if age < 20:
        flame = 86 + frame * 9
        effect_sprite(target, 'blast', x, y - 18 - age * .75, flame, flame * .84,
                      opacity=255 * min(1, (22 - age) / 12))
    if 3 <= age < 17:
        size = 40 + frame * 5
        offset = 20 + age * 2.2
        for side in (-1, 1):
            effect_sprite(target, 'blast', x + side * offset, y - 6 - age * .45,
                          size, size * .8, opacity=205 * (17 - age) / 14)
    if age < 6:
        opacity = 245 * (1 - age / 6)
        effect_sprite(target, 'muzzle', x - 24, y - 15, 118, 64, angle=180, opacity=opacity)
        effect_sprite(target, 'muzzle', x + 24, y - 15, 118, 64, opacity=opacity)
    if age < 19:
        for i in range(6):
            heading = -2.95 + i * .56 + (seed % 5) * .07
            vx, vy = math.cos(heading), math.sin(heading)
            speed = 4.8 + (seed + i * 3) % 4
            spark_x = x + vx * (14 + age * speed)
            spark_y = y + vy * (12 + age * speed) + age * age * .12
            effect_sprite(target, 'amber_bolt', spark_x, spark_y, 27, 8,
                          angle=5 * round(math.degrees(-heading) / 5),
                          opacity=255 * (1 - age / 19))


def draw_fragments(target, x, y, age, seed, frozen):
    # Spinning chips come out above the flash, then fall away from the target.
    size = 11 * min(1, (FEEDBACK_TICKS - age) / 8)
    art = 'ice_blades' if frozen else 'debris'
    for i in range(5):
        heading = -2.86 + i * .62 + .11 * math.sin(seed + i)
        speed = 3 + (seed + 3 * i) % 5
        cx = x + math.cos(heading) * speed * age * .76
        cy = y + math.sin(heading) * speed * age + .13 * age ** 2
        angle = 15 * ((seed + i + age * (1 if i % 2 else -1)) % 24)
        effect_sprite(target, art, cx, cy, size, size * .77, angle=angle)


PLAYER_ROUNDS = {'pistol': ('amber_bolt', 26, 12), 'rifle': ('cyan_bolt', 39, 14),
                 'shotgun': ('amber_bolt', 23, 15), 'sniper': ('beam', 53, 17)}
FLIGHT_ART = {
    'grenade': ('effects/fisher_grenade.png', 27, 27),
    'fireball': ('effects/skills/fireball.png', 36, 36),
    'fire_rocket': ('effects/skills/fire-rocket.png', 18, 54),
    'ice_ball': ('effects/skills/ice-orb.png', 33, 33),
}


AIR_ROUND_ART = {'NOVA': (36, 16), 'PRISM': (46, 12), 'OVERDRIVE': (46, 18), 'METEOR': (62, 28)}


def draw_round(target, bullet):
    code = getattr(bullet, 'air_art', None)
    angle = math.radians(bullet.angle)
    dx, dy = math.sin(angle), -math.cos(angle)
    if code in AIR_ROUND_ART:
        length, height = AIR_ROUND_ART[code]
        effect_trail(target, f'modes/run_gun/supply/round_{code.lower()}.png', bullet.x, bullet.y,
                     dx, dy, length, height)
        return
    if getattr(bullet, 'sniper_missile', False) or getattr(bullet, 'sniper_submissile', False):
        bullet.draw(target)
        return
    if getattr(bullet, 'rifle_explosive', False):
        scale = max(1.0, bullet.radius / 10.0)
        effect_trail(target, 'amber_bolt', bullet.x, bullet.y, dx, dy, round(38 * scale), round(18 * scale),
                     tint=tuple(bullet.color))
        effect_sprite(target, 'muzzle', bullet.x, bullet.y, round(20 * scale), round(20 * scale),
                      opacity=210, tint=(255, 224, 156))
        return
    # Use painted PNG bolt trails for all primary/heavy/mech bullets (replaces opaque-surface raw circles!).
    art_name, length, height = PLAYER_ROUNDS.get(getattr(bullet, 'weapon_name', 'pistol'), ('amber_bolt', 26, 12))
    if getattr(bullet, 'mech_heavy', False):
        if getattr(bullet, 'mech_style', None) == 'dualcore':
            col = tuple(bullet.color)
            effect_trail(target, 'cyan_bolt', bullet.x, bullet.y, dx, dy, 50, 11, tint=col)
            effect_sprite(target, 'effects/skills/sniper-plasma.png', bullet.x, bullet.y, 20, 20,
                          opacity=235, tint=col)
            effect_sprite(target, 'effects/skills/radiation-hit.png', bullet.x + dx * 4, bullet.y + dy * 4, 14, 14,
                          opacity=245, tint=(255, 244, 255))
            return
        effect_trail(target, 'cyan_bolt', bullet.x, bullet.y, dx, dy, 42, 16, tint=tuple(bullet.color))
        return
    tint = tuple(bullet.color) if getattr(bullet, 'color', None) else None
    effect_trail(target, art_name, bullet.x, bullet.y, dx, dy, length, height, tint=tint)


def draw_tactical(target, kind, x, y, dx, dy, age):
    if kind == 'scatter_clear':
        reach = 40 + age * 7
        effect_beam(target, 'muzzle', (x, y), (x + reach * dx, y + reach * dy), reach * .65,
                    opacity=max(0, 225 - age * 16))
    elif kind == 'ice_shatter':
        for i in range(6):
            theta = i * math.tau / 6
            radius = 8 + age * 3.45
            effect_sprite(target, 'ice_blades', x + radius * math.cos(theta), y + radius * math.sin(theta),
                          15, 9, angle=-i * 60, opacity=max(0, 240 - age * 9))
    elif kind == 'return_saw':
        effect_sprite(target, 'dart', x, y, 32, 32, angle=age * 12, tint=(161, 221, 255))
    elif kind in ('magnet_shell', 'magnet_charge'):
        armed = kind == 'magnet_charge'
        effect_sprite(target, 'mine', x, y, 22, 18, angle=0 if armed else age // 3 * 12,
                      opacity=168 if armed and age % 8 < 4 else 255)
    elif kind == 'swarm_pod':
        effect_sprite(target, 'capsule', x, y, 25, 19, angle=age // 3 * 10)
    else:
        effect_trail(target, 'cyan_bolt', x, y, dx, dy, 22, 12)


def draw_skill(target, effect, camera, tick):
    kind, x, y, dx, dy, start = effect
    x -= camera
    age = max(0, tick - start)
    if kind == 'ice_link':
        effect_beam(target, 'effects/skills/ice-link.png', (x, y), (dx - camera, dy), 13, opacity=220)
        return
    if kind == 'ice_freeze_link':
        fade = max(0.0, 1.0 - age / 22.0)
        ex, ey = dx - camera, dy
        view_w = target.get_size()[0]
        if not (-80 <= ex <= view_w + 80) or math.hypot(ex - x, ey - y) > view_w + 160:
            return
        # Fixed beam height keeps scale/rotation caches hot instead of re-scaling every frame.
        effect_beam(target, 'effects/skills/lightning-chain.png', (x, y), (ex, ey),
                    18, tint=(138, 226, 255), opacity=240 * fade)
        effect_sprite(target, 'effects/skills/emp-burst-ring.png', ex, ey,
                      44, 44, tint=(152, 232, 255), opacity=210 * fade)
        return
    if kind == 'arc_link':
        effect_beam(target, 'beam', (x, y), (dx - camera, dy), 16, tint=ARC, opacity=235 - age * 20)
        return
    if not -155 < x < target.get_size()[0] + 155:
        return
    if kind == 'airstrike_plane':
        draw_bomber(target, x, y, age)
    elif kind == 'airstrike_bomb':
        effect_trail(target, 'cyan_bolt', x, y, dx, dy, min(65, 24 + age * 2), 12)
        angle = 5 * round(math.degrees(math.atan2(-dy, dx)) / 5)
        effect_sprite(target, 'capsule', x, y, 29, 19, angle=angle)
    elif kind in ('return_saw', 'magnet_shell', 'magnet_charge', 'arc_bolt', 'swarm_pod', 'interceptor',
                'ice_shatter', 'scatter_clear'):
        draw_tactical(target, kind, x, y, dx, dy, age)
    elif kind in FLIGHT_ART:
        art, width, height = FLIGHT_ART[kind]
        if kind == 'grenade':
            angle = age // 2 * 15
        elif kind == 'fireball':
            angle = (age * 14) % 360
        elif kind == 'fire_rocket':
            # Native fire-rocket.png points straight up (+90° relative to +X).
            angle = 5 * round(math.degrees(math.atan2(-dy, dx)) / 5) - 90
        else:
            angle = 5 * round(math.degrees(math.atan2(-dy, dx)) / 5)
        effect_sprite(target, art, x, y, width, height, angle=angle)
    elif kind == 'ice_freeze':
        size = 54 + 7 * age
        effect_sprite(target, 'effects/skills/emp-burst-ring.png', x, y, size, size * .67,
                      tint=(158, 222, 255), opacity=max(0, 230 - age * 10))
    elif kind in ('water_heal', 'water_boost'):
        width = 38 + age * 2
        tint = (147, 255, 206) if kind == 'water_heal' else (169, 224, 255)
        effect_sprite(target, 'water_aura', x, y - age * .32, width, width * .8,
                      tint=tint, opacity=max(0, 250 - age * 6))


def draw_bomber(target, x, y, age):
    exhaust = (42, 49, 45)[age // 2 % 3]
    effect_sprite(target, 'cyan_bolt', x - 59, y + 25, exhaust, 13, opacity=225)
    effect_sprite(target, 'modes/run_gun/airstrike_bomber.png', x, y, 192, 74)


@lru_cache(maxsize=1)
def _fire_armor_frames(atlas):
    width, height = atlas.get_width() // 6, atlas.get_height() // 4
    return tuple(atlas.subsurface((column * width, row * height, width, height))
                 for row in range(4) for column in range(6))


def draw_fire_shield(target, x, y, tick, low, hits=2):
    center_y = y - (22 if low else 33)
    scale = 0.86 if low else 1.0
    pulse = .90 + .10 * math.sin(tick * .22)
    count = max(1, int(hits))
    # Warm ember underglow so the shield pops clearly against both bright and dark backdrops.
    glow_size = 114 * scale
    effect_sprite(target, 'water_aura', x, center_y, glow_size, glow_size,
                  opacity=int(min(135, 78 + count * 24) * pulse), tint=(255, 118, 42))
    # Primary rotating flame ring for unmistakable fire-shield silhouette.
    ring_size = 112 * scale
    ring_angle = (tick * 2.2) % 360.0
    effect_sprite(target, 'effects/skills/fire-armor-ring.png', x, center_y, ring_size, ring_size,
                  angle=ring_angle, opacity=int(min(255, 200 + count * 26) * pulse))
    # Crisp outer hex-aegis shell layered around the flame ring.
    aura_size = 124 * scale
    effect_sprite(target, 'effects/skills/fire-aegis-aura.png', x, center_y, aura_size, aura_size,
                  opacity=int(min(245, 165 + count * 35) * pulse))
    # Prominent orbiting shield-charge nodes (each node = 1 remaining block).
    orbit = 54 * scale
    node_w, node_h = 20 * scale, 26 * scale
    for n in range(count):
        a = tick * .09 + n * math.tau / count
        nx = x + math.cos(a) * orbit
        ny = center_y + math.sin(a) * orbit
        effect_sprite(target, 'water_aura', nx, ny, 28 * scale, 28 * scale,
                      opacity=155, tint=(255, 152, 56))
        effect_sprite(target, 'effects/skills/fire-aegis-node.png', nx, ny,
                      node_w, node_h, opacity=252)
