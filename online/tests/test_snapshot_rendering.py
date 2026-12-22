import os
os.environ.setdefault('SDL_VIDEODRIVER','dummy')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')
import json
import unittest
from unittest.mock import patch
import pygame
from game_core import config, entities as E
from game_core.game import Game
from game_core.bosses.skills import BossSignature
from game_core.bosses import special as S, orochi as O
from online.adapters.core_adapter import OnlineGame
from online.adapters.snapshot import encode_world
from online.adapters.presentation import Presentation
from online.shared.world import configure_world

class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((960,720))

    def test_defeat_bursts_match_host_pixels_and_expire_after_a_group_kill(self):
        game = self.world()
        game.particles.clear()
        game.enemies = [E.Enemy(config.NORMAL_ENEMIES[0]) for _ in range(9)]
        game.enemies[1].frozen = True
        for index, enemy in enumerate(game.enemies[:]):
            enemy.x, enemy.y = 100 + index * 75, 200
            game._kill_enemy(enemy, defeat_effect='sonar_break' if index == 2 else None)
        for _ in range(8):
            game._update_combat_effects()
        self.assertEqual([burst.kind for burst in game.particles[:3]], ['gold', 'ice', 'sonar'])
        self.assertLess(game.particles[-1].count, game.particles[0].count)
        view = Presentation(pygame.Surface((960, 720)))
        view.apply(json.loads(json.dumps(encode_world(game))))
        frames = []
        for scene in (game, view.view):
            frame = pygame.Surface((960, 720), pygame.SRCALPHA)
            for burst in scene.particles:
                burst.draw(frame)
            self.assertTrue(frame.get_bounding_rect())
            frames.append(pygame.image.tostring(frame, 'RGBA'))
        self.assertEqual(*frames)
        for _ in range(60):
            game._update_combat_effects()
        self.assertFalse(game.particles)

    def test_browser_whale_intro_follows_the_host_clock(self):
        from online.adapters.core_adapter import OnlineGame
        from online.shared.world import _LAYOUT_FIELDS

        for name in (*_LAYOUT_FIELDS, 'SCR', 'campaign_time_ms'):
            self.addCleanup(setattr, config, name, getattr(config, name))
        host = OnlineGame(start_level=12)
        view = Presentation(pygame.Surface(host.world_size, pygame.SRCALPHA), integrated=True, web=True)

        labels = []
        with patch('pygame.time.get_ticks', return_value=40000):
            view.apply(host.snapshot())
            view.draw(ui_labels=labels)
        self.assertIsNone(view.view.boss)
        self.assertIn('第12关', {row[0] for row in labels})

        for _ in range(3 * config.FPS):
            host.step()
        labels.clear()
        with patch('pygame.time.get_ticks', return_value=100):
            view.apply(host.snapshot())
            view.draw(ui_labels=labels)
        self.assertIsNotNone(view.view.finale_whale)
        self.assertNotIn('第12关', {row[0] for row in labels})

    def test_whale_art_reaches_both_gutters_through_the_swallow(self):
        from types import SimpleNamespace
        from online.adapters.core_adapter import OnlineGame
        from online.client.integrated import LAN
        from online.shared.world import _LAYOUT_FIELDS

        for name in (*_LAYOUT_FIELDS, 'SCR', 'campaign_time_ms'):
            self.addCleanup(setattr, config, name, getattr(config, name))

        for orientation, size in (('landscape', (1008, 448)), ('portrait', (320, 720))):
            host = OnlineGame(start_level=12, orientation=orientation)
            host._trigger_boss()
            host.tick = host.trench_cannon_at * config.FPS // 1000 - 1
            host.step()
            packets = [host.snapshot()]
            whale = host.boss
            whale.hp = whale.max_hp * .76
            whale.on_minion_defeated(config.game_ticks(), 5)
            host.step()
            packets.append(host.snapshot())
            for _ in range(96):
                host.step()
            packets.append(host.snapshot())
            preview = Presentation(pygame.Surface(host.world_size))
            client = LAN(SimpleNamespace(slot=1, error='', send=lambda msg: None))
            window = pygame.Surface(size)
            local = Game(web=True)
            for packet, phase in zip(packets, ('outside', 'inhaling', 'inside')):
                state = dict(packet, match_id='whale', mode='campaign')
                self.assertEqual(state['whale_phase'], phase)
                for integrated in (False, True):
                    with self.subTest(orientation=orientation, phase=phase, integrated=integrated):
                        window.fill('black')
                        if integrated:
                            config.update_mobile_view(size)
                            client.battle(local, state, [], False, None, window)
                        else:
                            preview.apply(state)
                            preview.draw(window)
                            shots = preview.view.enemy_projectiles
                            if phase == 'outside':
                                self.assertEqual({(s.kind, s.skill) for s in shots}, {('fire', 'whale_ember')})
                                self.assertEqual(len({(s.origin_x, s.origin_y) for s in shots}), 1)
                            else:
                                self.assertFalse(shots)
                        for side in (0, 1):
                            points = ([(side * (size[0] - 1), size[1] * i // 20) for i in range(3, 18)]
                                      if orientation == 'landscape' else
                                      [(size[0] * i // 20, side * (size[1] - 1)) for i in range(3, 18)])
                            self.assertGreater(len({tuple(window.get_at(p)[:3]) for p in points}), 5)
    def world(self):
        config.campaign_time_ms=100
        g=Game()
        g.player.slot=1
        g.player.alive=True
        other=E.Player();other.slot=2;other.alive=True
        g.all_players=(g.player,other)
        g.difficulty=config.DIFFICULTY_PRESETS['medium']
        g.enemies=[E.Enemy(d) for d in config.ENEMY_DEFS]
        for i,e in enumerate(g.enemies): e.x=80+i*60; e.y=150
        g.bullets=[E.Bullet(200,300,w,k) for k,w in config.WEAPON_DEFS.items()]
        g.coins=[E.Coin(400,400,1)]
        g.gift_boxes=[E.GiftBox(450)]
        g.particles=[E.Particle(400,300,(255,100,20))]
        g.explosions=[E.Explosion(500,300,element=k) for k in ('water','fire','ice','radiation')]
        g.fire_walls=[E.FireWall(100,200)]
        g.ice_floors=[E.IceFloor(250,300)]
        g.skill_projectiles=[E.SkillProjectile(320,350,0,2,k,owner=g.player) for k in ('fireball','fire_rocket','grenade','ice_ball')]
        g.magnetic_storms=[E.MagneticStorm(600,300)]
        g.radiation_lasers=[E.RadiationLaser(other)]
        g.radiation_lasers[0].muzzle_effect=3
        g.dart_shields=[E.SpinningDarts(g.player)]
        g.lightnings=[E.Lightning(100,500,g.enemies[:2],1)]
        g.boss_projectiles=[E.BossProjectile(700,200,10,2),E.DragonFireball(750,200,1)]
        g.boss_projectiles[1].lightning_previous=g.boss_projectiles[0]
        g.boss=E.Boss(config.BOSS_DEFS[0],g.difficulty)
        g.boss.y=80
        g.boss.signature=BossSignature(g.boss,g.player,100,100,campaign=True)
        g.warned_boss_shots=[E.BossProjectile(700,250,20,2)]
        g.muzzle_flashes=[(g.player,100,'pistol')]
        g.water_heal_effects=[(other,100)]
        g.skill_flash=(250,300,100,(120,240,255))
        return g
    def test_full_variety_original_draw_and_refs(self):
        g=self.world(); snap=encode_world(g)
        raw=json.dumps(snap,allow_nan=False)
        p=Presentation(pygame.Surface((960,720)))
        p.apply({'world':json.loads(raw)},2);p.draw()
        self.assertIs(p.view.radiation_lasers[0].owner,p.view.all_players[1])
        self.assertEqual(p.view.radiation_lasers[0].muzzle_effect,3)
        self.assertIs(p.view.lightnings[0].targets[0],p.view.enemies[0])
        self.assertIs(p.view.boss_projectiles[1].lightning_previous,p.view.boss_projectiles[0])
        self.assertEqual(len(p.view.bullets),len(config.WEAPON_DEFS))
        self.assertEqual(snap['players'][0]['id'],encode_world(g)['players'][0]['id'])
        self.assertNotIn('surface',raw)
        # View never changes the authoritative world or advances entity physics.
        x=g.bullets[0].x;p.draw();self.assertEqual(g.bullets[0].x,x)

    def test_accepts_retired_gift_messages_from_older_hosts(self):
        snapshot = encode_world(self.world())
        self.assertNotIn('gift_messages', snapshot['game'])
        snapshot['game']['gift_messages'] = [['礼包', [255, 215, 90], 3000, 0]]
        presentation = Presentation(pygame.Surface((960, 720)))
        presentation.apply({'world': snapshot}, 1)
        self.assertFalse(hasattr(presentation.view, 'gift_messages'))

    def test_cosmetic_bursts_fit_smaller_snapshots_and_keep_every_streak(self):
        game = self.world()
        for effect in (*game.particles, *game.explosions):
            effect.update()
        snap = encode_world(game)
        groups = [r['fields'] for r in snap['objects'] if r['type'] in ('Particle', 'Explosion')]
        bursts = [f.get('sparks', f.get('particles')) for f in groups]
        original = [*(p.particles for p in game.particles), *(e.sparks for e in game.explosions)]
        self.assertEqual([len(rows) for rows in bursts], [len(rows) for rows in original])
        presentation = Presentation(pygame.Surface((960, 720)))
        presentation.apply(json.loads(json.dumps(snap)))
        for scene in (game, presentation.view):
            target = pygame.Surface((960, 720), pygame.SRCALPHA)
            for effect in (*scene.particles, *scene.explosions):
                effect.draw(target)
            if scene is game:
                expected = pygame.image.tostring(target, 'RGBA')
            else:
                self.assertEqual(pygame.image.tostring(target, 'RGBA'), expected)
        packed = json.dumps(bursts, separators=(',', ':'))
        full = json.dumps(original, separators=(',', ':'))
        self.assertLess(len(packed), len(full) * .75)

    def test_late_join_hears_current_sound_without_replaying_old_combat(self):
        from game_core import game as core
        from online.adapters.core_adapter import OnlineGame

        host = OnlineGame()
        with patch('time.monotonic', return_value=100), host._capture_sounds():
            for _ in range(48):
                core.play_sound('shoot_rifle')
        with patch('time.monotonic', return_value=101), host._capture_sounds():
            core.play_sound('grenade')
            frame = host.snapshot()
        presentation = Presentation(pygame.Surface(host.world_size))
        with patch('online.adapters.presentation.play_sound') as play:
            presentation.apply(frame)
            presentation.apply(frame)
            play.assert_called_once_with('grenade')

    def test_visual_zoom_draws_all_projectile_and_skill_types_without_changing_geometry(self):
        game = self.world()
        presentation = Presentation(pygame.Surface((960, 720)))
        presentation.apply({'world': encode_world(game)}, 1)
        view = presentation.view
        geometry = [(entity, entity.rect().copy()) for collection in
                    (view.enemies, view.bullets, view.enemy_projectiles, view.boss_projectiles,
                     view.skill_projectiles, view.fire_walls, view.ice_floors)
                    for entity in collection if hasattr(entity, 'rect')]
        for percent in (50, 100, 150):
            view.actor_scale_percent = percent
            view.presentation_scale = 4 / 3
            presentation.draw()
            for entity, bounds in geometry:
                self.assertEqual(entity.rect(), bounds)

    def test_gift_boat_delivers_once_and_leaves_through_nearest_edge(self):
        self.addCleanup(configure_world, 'landscape')
        for orientation in ('landscape', 'portrait'):
            for entry_side in (-1, 1):
                with self.subTest(orientation=orientation, entry_side=entry_side):
                    size = configure_world(orientation)
                    game = Game()
                    game.difficulty = config.DIFFICULTY_PRESETS['medium']
                    game.next_gift_time = 100
                    # Send the boat across the screen so the exit differs from the entrance.
                    with patch('game_core.entities.random.choice', return_value=entry_side), \
                            patch('game_core.entities.random.random', return_value=.9):
                        game._maybe_spawn_gift(100)
                    boat = game.gift_boats[0]
                    self.assertLess(boat.y, 0)
                    self.assertEqual(boat.facing, -entry_side)
                    game._maybe_spawn_gift(650)
                    self.assertGreater(boat.y, 0)
                    self.assertEqual(game.gift_boxes, [])
                    presentation = Presentation(pygame.Surface(size))
                    presentation.apply({'world': encode_world(game), 'orientation': orientation})
                    rendered = presentation.view.gift_boats[0]
                    self.assertEqual((rendered.x, rendered.y, rendered.frame, rendered.facing),
                                     (boat.x, boat.y, boat.frame, boat.facing))
                    layer = pygame.Surface(size, pygame.SRCALPHA)
                    rendered.draw(layer)
                    self.assertTrue(layer.get_bounding_rect())
                    release_at = 100 + boat.APPROACH_MS
                    game._maybe_spawn_gift(release_at)
                    box = game.gift_boxes[0]
                    start_x, start_y = box.x, box.y
                    box.update()
                    self.assertLess(box.y, start_y)
                    self.assertGreater((box.x - start_x) * entry_side, 0)
                    for _ in range(24):
                        box.update()
                    x = box.x
                    box.update()
                    self.assertEqual(box.x, x)
                    game._maybe_spawn_gift(release_at + boat.TURN_MS + boat.EXIT_MS - 1)
                    self.assertEqual(boat.facing, -entry_side)
                    self.assertEqual(boat.x < 0, boat.facing < 0)
                    self.assertEqual(boat.x > config.SCREEN_WIDTH, boat.facing > 0)
                    game._maybe_spawn_gift(release_at + boat.TURN_MS + boat.EXIT_MS)
                    self.assertEqual(game.gift_boats, [])
                    self.assertEqual(game.gift_boxes, [box])

    def test_pc_hud_uses_authoritative_laser_cooldown(self):
        g = self.world()
        laser = g.radiation_lasers[0]
        laser.owner.character = 'radiation'
        laser.cooldown_ms = 7300
        p = Presentation(pygame.Surface((960, 720)), integrated=True, desktop_controls=True)
        p.apply({'world': encode_world(g)}, 2)
        p.view.draw_local_hud()
        end, duration = p.view.mobile_controls._skill_timing(p.view, 'radiation_laser', config.game_ticks())
        self.assertEqual(duration, laser.duration + 7300)
        self.assertEqual(end, laser.spawn_time + duration)
        del laser.cooldown_ms
        p.apply({'world': encode_world(g)}, 2)
        p.view.draw_local_hud()

    def test_pc_radiation_hud_after_real_cast_for_both_seats(self):
        from game_core.render import RenderSurface
        from online.adapters.core_adapter import OnlineGame

        for mode in ('campaign', 'infinite'):
            for slot in (1, 2):
                with self.subTest(mode=mode, slot=slot):
                    g = OnlineGame(mode=mode)
                    player = g.all_players[slot - 1]
                    if 'radiation' not in player.owned_characters:
                        player.owned_characters.append('radiation')
                    self.assertIsNone(g.action(slot, 'character', 'radiation'))
                    self.assertIsNone(g.action(slot, 'laser'))
                    self.assertIsNone(g.action(slot, 'dart'))
                    self.assertEqual(g.radiation_lasers[0].owner.slot, slot)
                    self.assertEqual(g.dart_shields[0].owner.slot, slot)
                    p = Presentation(pygame.Surface(g.world_size, pygame.SRCALPHA),
                                     integrated=True, desktop_controls=True)
                    target = RenderSurface(pygame.Surface((1280, 960), pygame.SRCALPHA),
                                           g.world_size, (1280, 960), (0, 0))
                    for steps in (0, 1, 182, 125):
                        for _ in range(steps):
                            g.step()
                        p.apply(json.loads(json.dumps(g.snapshot(), allow_nan=False)), slot)
                        p.draw(target)
                        p.view.draw_local_hud()
                    self.assertFalse(g.radiation_lasers)
                    self.assertGreater(p.view.player.skill_cooldowns['radiation_laser'], p.time_ms)

    def test_death_slots_and_character_resources(self):
        g=self.world();p=Presentation(pygame.Surface((960,720)))
        for character in [None,*config.CHARACTER_DEFS]:
            g.player.character=character
            g.player.alive=False
            p.apply(encode_world(g),2);p.draw()
            self.assertEqual(p.view.players[0].slot,2)
        g.all_players[1].alive=False
        p.apply(encode_world(g),1);p.draw()
        self.assertEqual([v.slot for v in p.view.players],[1,2])
    def test_reject_arbitrary_attribute_and_class(self):
        g=self.world();s=encode_world(g);p=Presentation(pygame.Surface((960,720)))
        s['objects'][0]['fields']['__class__']='evil'
        with self.assertRaises(ValueError):p.apply(s)
        s=encode_world(g);s['objects'][0]['type']='eval'
        with self.assertRaises(ValueError):p.apply(s)
    def test_monotonic_ids_and_retained_resources(self):
        g=self.world();s=encode_world(g);p=Presentation(pygame.Surface((960,720)));p.apply(s)
        player=p.view.player;surface=player.surface
        p.apply(encode_world(g));self.assertIs(p.view.player,player);self.assertIs(player.surface,surface)
        previous=max(o['id'] for o in s['objects']);g.coins.append(E.Coin(20,20,1))
        self.assertGreater(encode_world(g)['collections']['coins'][-1],previous)

    def test_match_reset_difficulty_and_audio_dedup(self):
        g=self.world(); p=Presentation(pygame.Surface((960,720)))
        frame={'world':encode_world(g),'match_id':'one','difficulty':'hard',
               'events':[{'id':1,'type':'sound','key':'player_hit'}]}
        with patch('online.adapters.presentation.play_sound') as sound, patch('online.adapters.presentation.start_music') as music, patch('online.adapters.presentation.advance_music') as advance:
            p.apply(frame); player=p.view.player; p.draw();p.apply(frame)
            sound.assert_called_once_with('player_hit')
            music.assert_called_once_with(1,boss=True)
            advance.assert_called_once_with()
            self.assertIs(p.view.difficulty,config.DIFFICULTY_PRESETS['hard'])
            self.assertEqual(p.view.all_players[1].sprite_asset,'players/player1.png')
            frame['match_id']='two';p.apply(frame)
            self.assertIsNot(p.view.player,player)
            self.assertEqual(sound.call_count,2)

    def test_boss_attack_pose_and_late_skill_effects(self):
        g=self.world();p=Presentation(pygame.Surface((960,720)))
        g.boss.signature=None
        g.boss.animation_attack_at=100
        g.ice_floors[0].gaps=[(240,34),(300,20)]
        g.dart_shields[0].release(100)
        for _ in range(4): g.dart_shields[0].update()
        for now in (100,175,250,325,400,475,550,625):
            config.campaign_time_ms=now
            expected=g.boss._body_frame(now)
            self.assertIsNotNone(expected)
            snap=encode_world(g)
            p.apply(snap)
            self.assertEqual(p.view.boss.animation_attack_at,100)
            restored=p.view.boss._body_frame(now)
            self.assertEqual(pygame.image.tostring(expected,'RGBA'),pygame.image.tostring(restored,'RGBA'))
            self.assertEqual(p.view.dart_shields[0]._fly_discs,g.dart_shields[0]._fly_discs)
            self.assertTrue(p.view.dart_shields[0].released)
            self.assertEqual(p.view.ice_floors[0].gaps,[[240,34],[300,20]])
            p.draw()
        # Expired flashes clean up locally without a client-side physics step.
        config.campaign_time_ms=5900
        p.apply(encode_world(g));p.draw()
        self.assertEqual(p.view.muzzle_flashes,[])
        self.assertEqual(p.view.water_heal_effects,[])
        self.assertIsNone(p.view.skill_flash)
        self.assertEqual(len(g.muzzle_flashes),1)

    def campaign_boss(self, level, tier='hard'):
        g=self.world()
        g.current_level=level
        g.difficulty=config.DIFFICULTY_PRESETS[tier]
        g.boss=None
        g._trigger_boss()
        g.boss.entered=True
        g.boss.y=60
        g.boss.intro_until=0
        return g

    def assert_boss_pixels(self, g, p):
        # Original authoritative class vs restored class, same time and pixels.
        import random
        rng=random.getstate()
        left=pygame.Surface((960,720),pygame.SRCALPHA)
        right=pygame.Surface((960,720),pygame.SRCALPHA)
        g.boss.draw(left)
        g.boss._draw_hit_flashes(left, config.game_ticks())
        random.setstate(rng)
        p.view.boss.draw(right)
        p.view.boss._draw_hit_flashes(right, config.game_ticks())
        self.assertEqual(pygame.image.tostring(left,'RGBA'),pygame.image.tostring(right,'RGBA'))
        p.draw()

    def test_all_campaign_bosses_signatures_and_lasers(self):
        p=Presentation(pygame.Surface((960,720)))
        for level in range(1,len(config.LEVEL_CONFIGS)+1):
            g=self.campaign_boss(level)
            for now in (100,450,1300):
                config.campaign_time_ms=now
                g.boss.animation_attack_at=100
                p.apply(json.loads(json.dumps(encode_world(g))))
                self.assertIs(type(p.view.boss),type(g.boss))
                self.assertEqual(p.view.current_level,level)
                self.assert_boss_pixels(g,p)
            if level<=6:
                g.boss.signature=BossSignature(g.boss,g.player,100,300,campaign=True)
                for now in (200,450,800,1300,2200,3500):
                    config.campaign_time_ms=now
                    g.boss.signature.move(g.boss,now,g.player)
                    p.apply(json.loads(json.dumps(encode_world(g))))
                    self.assert_boss_pixels(g,p)
                g.boss.signature=None
                for now in (100,700,1600,2300):
                    config.campaign_time_ms=now
                    g.boss.laser_warning_start=100 if now<1600 else 0
                    g.boss.laser_active_until=3100 if now>=1600 else 0
                    p.apply(encode_world(g));self.assert_boss_pixels(g,p)

    def test_niu_phases_and_special_projectile_refs(self):
        configure_world('landscape')
        g=self.campaign_boss(7);p=Presentation(pygame.Surface((960,720)))
        boss=g.boss
        shots=[S.ReturningAxe(boss,-1,320,True),S.ReturningAxe(boss,1,640,False),
               S.NiuFanBullet(200,300,25,True),S.NiuFanBullet(260,300,-25,False),
               S.CrescentWave(350,300),S.ZongBomb(400,300,0,2),
               S.ZongFireball(500,300,20,2),S.ZongReflectBullet(550,300),
               S.NiuShieldShard(350,400,2,420)]
        shots[5].color='red'
        shots[6].lightning_previous=shots[5]
        g.boss_projectiles=shots
        g.warned_boss_shots=shots[:2]+[shots[4]]
        for fields in ({'running_left':True,'movement_timer':24},
                       {'shield_until':9000}, {'shield_until':0,'shield_break_at':100},
                       {'axe_slam_start':100},
                       {'axe_slam_start':None,'lightning_xs':(200,480,760),
                        'lightning_warning_until':1000,'lightning_until':2400}):
            for k,v in fields.items():setattr(boss,k,v)
            for now in (200,600,1000,1450,2300):
                config.campaign_time_ms=now
                p.apply(json.loads(json.dumps(encode_world(g))))
                self.assertIs(p.view.boss_projectiles[0].boss,p.view.boss)
                self.assertIs(p.view.boss_projectiles[6].lightning_previous,p.view.boss_projectiles[5])
                self.assert_boss_pixels(g,p)
                for source,restored in zip(shots,p.view.boss_projectiles):
                    a=pygame.Surface((960,720),pygame.SRCALPHA);b=a.copy()
                    source.draw(a);restored.draw(b)
                    self.assertEqual(pygame.image.tostring(a,'RGBA'),pygame.image.tostring(b,'RGBA'))

    def test_zong_fusions_dead_clone_revive_and_snow(self):
        g=self.campaign_boss(8);p=Presentation(pygame.Surface((960,720)))
        boss=g.boss
        for mode in (None,'shield','rage'):
            boss.fusion_mode=mode;boss.fusion_started_at=100
            for now in (200,700,1800):
                config.campaign_time_ms=now
                boss.pending_projectiles=boss._fireball_fan()
                boss.crescent_started_at=100 if mode is None else None
                p.apply(json.loads(json.dumps(encode_world(g))))
                self.assert_boss_pixels(g,p)
        boss.fusion_mode=None;boss.crescent_started_at=None
        for hp,revived in ((0,False),(boss.max_hp*.12,True)):
            boss.body_hp[0]=hp;boss.campaign_revived=revived
            boss.next_revive_check=2500;boss.expression_hit_at=1800
            g.player.snow_slow_until=5000
            boss.fusion_warning_mode='shield'
            p.apply(encode_world(g));self.assert_boss_pixels(g,p)
            self.assertEqual(p.view.boss.body_hp[0],hp)

    def test_orochi_every_skill_clone_head_regrowth_and_death(self):
        g=self.campaign_boss(10);p=Presentation(pygame.Surface((960,720)))
        boss=g.boss
        for skill in (*boss.SKILLS,'storm'):
            boss._start_skill(skill,100)
            for now in (200,950,1500,2500,4100):
                config.campaign_time_ms=now
                if skill=='split':
                    boss.split_xy[2]=[420,370];boss.split_hp[0]=0
                    boss.split_charge_until[2]=3000;boss.split_charged[2]=True
                if skill=='storm':
                    if boss.head_hp[0] > 0:
                        boss.hit_by('sniper', boss.head_hp[0], hit_rect=boss.head_rect(0))
                    boss.update(350, 420)
                boss.hit_flashes=[(480,180,now-50)]
                g.boss_projectiles=[O.OrochiFireball(250,350,boss.FIRE_COLORS[0],boss.fire_art),
                                    O.OrochiFireball(400,350,boss.FIRE_COLORS[1],boss.gold_fire_art)]
                p.apply(json.loads(json.dumps(encode_world(g))))
                self.assert_boss_pixels(g,p)
                for source,restored in zip(g.boss_projectiles,p.view.boss_projectiles):
                    self.assertEqual(pygame.image.tostring(source.art,'RGBA'),pygame.image.tostring(restored.art,'RGBA'))
            if skill=='split':
                boss.split_regroup_at=4000
                p.apply(encode_world(g));self.assert_boss_pixels(g,p)
        boss.skill=None;boss.invincible_until=7000
        p.apply(encode_world(g));self.assert_boss_pixels(g,p)
        boss._start_death(4100)
        for now in (4200,4700,5500):
            config.campaign_time_ms=now
            p.apply(encode_world(g));self.assert_boss_pixels(g,p)

    def test_orochi_side_head_and_orbs_round_trip(self):
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        g = self.campaign_boss(10)
        p = Presentation(pygame.Surface((960, 720)))
        boss = g.boss
        config.campaign_time_ms = boss.side_head_at
        boss.update()
        p.apply(json.loads(json.dumps(encode_world(g))))
        self.assertEqual(p.view.boss.side_head, boss.side_head)
        self.assertIn(boss.side_head, (-1, 1))
        self.assert_boss_pixels(g, p)

        config.campaign_time_ms += boss.SIDE_WARNING
        boss.update()
        g._update_special_boss_hazards(config.game_ticks())
        p.apply(json.loads(json.dumps(encode_world(g))))
        self.assertIsNone(p.view.boss.side_head)
        self.assertEqual([shot.ice for shot in p.view.boss_projectiles], [False, True] * 3)
        for source, restored in zip(g.boss_projectiles, p.view.boss_projectiles):
            expected = pygame.Surface((960, 720), pygame.SRCALPHA)
            actual = expected.copy()
            source.draw(expected)
            restored.draw(actual)
            self.assertEqual(pygame.image.tobytes(actual, 'RGBA'), pygame.image.tobytes(expected, 'RGBA'))

    def test_optional_fields_disappear_and_background_music_follow_level(self):
        g=self.campaign_boss(1);p=Presentation(pygame.Surface((960,720)))
        g.boss.animation_attack_at=100
        p.apply(encode_world(g))
        del g.boss.animation_attack_at
        p.apply(encode_world(g))
        self.assertFalse(hasattr(p.view.boss,'animation_attack_at'))
        previous=p.view.bg
        g.current_level=2;g.bg_transition_until=1500
        with patch('online.adapters.presentation.start_music') as music:
            p.apply(encode_world(g));p.draw()
            music.assert_called_once_with(2,boss=True)
            self.assertIsNot(p.view.bg,previous)
            self.assertIsNotNone(p.view.bg_transition_prev)
            p.apply(encode_world(g));self.assertEqual(music.call_count,1)
        config.campaign_time_ms=1600
        p.apply(encode_world(g));p.draw()
        self.assertIsNone(p.view.bg_transition_prev)
        self.assertEqual(p.surface.get_size(),(960,720))

    def test_campaign_transition_keeps_boss_music_until_the_next_level(self):
        previous_time = config.campaign_time_ms
        self.addCleanup(setattr, config, 'campaign_time_ms', previous_time)
        with patch('game_core.game.start_music'), patch('online.adapters.presentation.start_music') as music:
            game = self.campaign_boss(1)
            presentation = Presentation(pygame.Surface((960, 720)))
            presentation.apply(encode_world(game))
            music.assert_called_once_with(1, boss=True)
            music.reset_mock()

            game._kill_boss()
            presentation.apply(encode_world(game))
            music.assert_not_called()

            config.campaign_time_ms = game.level_transition_end
            game.update()
            presentation.apply(encode_world(game))
            music.assert_called_once_with(2, boss=False)

    def test_infinite_boss_clear_delays_before_advancing_chapter(self):
        previous_time = config.campaign_time_ms
        self.addCleanup(setattr, config, 'campaign_time_ms', previous_time)
        with patch('game_core.game.start_music'):
            game = OnlineGame(mode='infinite')
            game.add_player(2)
            game._trigger_infinite_boss()
            game._kill_boss()
            snap = game.snapshot()
            self.assertEqual(snap['stage'], 'transition')
            self.assertIsNone(snap['transition_reward'])
            self.assertEqual(snap['next_level_title'], '第 2 章')
            self.assertEqual(game.chapter, 1)
            config.campaign_time_ms = game.level_transition_end
            game.update()
            self.assertEqual(game.chapter, 2)
            self.assertEqual(game.infinite_boss_index, 1)
            self.assertEqual(game.infinite_background_level, 2)

    def test_shared_axe_is_visual_only_and_draw_never_simulates(self):
        from online.adapters.core_adapter import SharedReturningAxe
        g=self.campaign_boss(7)
        axe=SharedReturningAxe(g.boss,-1,350,True)
        axe._online_game=g;axe._player_hits={1:100}
        g.boss_projectiles=[axe]
        p=Presentation(pygame.Surface((960,720)))
        snapshot=encode_world(g)
        raw=json.dumps(snapshot)
        self.assertNotIn('_online_game',raw)
        self.assertNotIn('_player_hits',raw)
        with patch.object(Game,'update',side_effect=AssertionError('client physics')), \
             patch.object(S.NiuBoss,'update',side_effect=AssertionError('client AI')), \
             patch.object(S.ReturningAxe,'update',side_effect=AssertionError('client projectile')):
            p.apply(json.loads(raw));p.draw();p.draw()
        self.assertIs(type(p.view.boss_projectiles[0]),S.ReturningAxe)
        self.assertIs(p.view.boss_projectiles[0].boss,p.view.boss)
        self.assertEqual(json.dumps(snapshot),raw)

    def test_magnetic_storm_sparks_keep_velocity_and_match_host_pixels(self):
        game = self.world()
        ex = E.Explosion(220, 220, (192, 132, 255), 10, heavy=True, element='magnetic_storm')
        ex.shockwave_radius = 96
        ex.update()
        game.explosions = [ex]
        snap = encode_world(game)
        raw = json.loads(json.dumps(snap))
        view = Presentation(pygame.Surface((960, 720)))
        view.apply(raw)
        frames = []
        for scene in (game, view.view):
            frame = pygame.Surface((960, 720), pygame.SRCALPHA)
            scene.explosions[0].draw(frame)
            self.assertTrue(frame.get_bounding_rect())
            frames.append(pygame.image.tostring(frame, 'RGBA'))
        self.assertEqual(*frames)

    def test_skill_nameplates_keep_char_slot_and_sub_across_snapshot(self):
        from game_core.nameplate_hud import record_nameplate
        game = self.world()
        game.all_players[1].slot = 2
        game.skill_nameplates = []
        record_nameplate(game.skill_nameplates, 'ice', game.all_players[1], config.game_ticks())
        snap = json.loads(json.dumps(encode_world(game)))
        view = Presentation(pygame.Surface((960, 720)), integrated=True)
        view.apply(snap, 1)
        self.assertEqual(view.view.skill_nameplates[0]['char'], 'ice')
        self.assertEqual(view.view.skill_nameplates[0]['slot'], 2)
        self.assertIn('sub', view.view.skill_nameplates[0])
        view.draw()

if __name__=='__main__': unittest.main()
