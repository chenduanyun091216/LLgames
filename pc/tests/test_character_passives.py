import os
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import pygame

from game_core import config
from game_core.entities import Bullet, Enemy, SkillProjectile
from game_core.game import Game


class CharacterPassiveTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((960, 720))
        self.addCleanup(pygame.quit)
        self.addCleanup(setattr, config, 'campaign_time_ms', config.campaign_time_ms)
        self.now = config.campaign_time_ms = 20000

    def make_game(self, *, endless=False, level=1):
        config.update_mobile_view((960, 720))
        game = Game(desktop_controls=True, web=False, mobile_web=False)
        game._start_game('medium', level)
        if endless:
            game._begin_infinite_run()
        game.enemies.clear()
        game.bullets.clear()
        game.skill_projectiles.clear()
        return game

    def make_enemy(self, *, x=480, y=220, max_hp=None, key='lobster'):
        edef = next(item for item in config.ENEMY_DEFS if item['key'] == key)
        enemy = Enemy(edef)
        enemy.x = x
        enemy.y = y
        enemy.max_hp = max_hp
        return enemy

    def make_bullet(self, game, character, weapon='pistol', x=480, y=220):
        bullet = Bullet(x, y, config.WEAPON_DEFS[weapon], weapon, character)
        bullet.source_player = game.player
        return bullet

    def test_ice_passive_slows_enemies_and_boss_uniformly_without_delaying_boss_attacks(self):
        for endless in (False, True):
            with self.subTest(endless=endless):
                game = self.make_game(endless=endless)
                enemy = self.make_enemy(max_hp=None if endless else 10)
                bullet = self.make_bullet(game, 'ice')
                game._apply_bullet_passive(enemy, bullet, self.now)
                self.assertAlmostEqual(enemy.slow_mult, 0.5)
                self.assertEqual(enemy.slowed_until, self.now + 2000)

                if endless:
                    game._trigger_infinite_boss()
                else:
                    game._trigger_boss()
                boss = game.boss
                boss.y = Enemy.ENTRY_DAMAGE_Y + 40
                boss.entered = True
                boss.last_attack_time = self.now - boss.attack_interval
                shot = self.make_bullet(game, 'ice', x=boss.x, y=boss.y + boss.h // 2)
                game.bullets = [shot]
                game._update_boss_fight(self.now)
                self.assertAlmostEqual(boss.slow_mult, 0.5)
                self.assertEqual(boss.slowed_until, self.now + 2000)
                # Slow must only reduce movement speed, not lengthen Boss attack interval.
                boss.last_attack_time = self.now - boss.attack_interval
                self.assertTrue(boss.should_attack(self.now))

    def test_water_passive_marks_for_2s_and_heals_or_grants_temp_hp_at_20_kills(self):
        for endless in (False, True):
            with self.subTest(endless=endless):
                game = self.make_game(endless=endless)
                enemy = self.make_enemy(max_hp=None if endless else 10)
                bullet = self.make_bullet(game, 'water')
                game._apply_bullet_passive(enemy, bullet, self.now)
                self.assertEqual(enemy.water_mark_until, self.now + 2000)

                # Expired mark does not count.
                expired = self.make_enemy(max_hp=None if endless else 10)
                expired.water_mark_until = self.now
                game.enemies.append(expired)
                game._kill_enemy(expired)
                self.assertEqual(game.water_passive_kills, 0)

                # 20 marked kills while injured restores 1 HP.
                game.player_hp = game.max_player_hp - 1
                game.water_passive_kills = 19
                marked = self.make_enemy(max_hp=None if endless else 10)
                marked.water_mark_until = self.now + 2000
                game.enemies.append(marked)
                game._kill_enemy(marked)
                self.assertEqual(game.water_passive_kills, 20)
                self.assertEqual(game.player_hp, game.max_player_hp)
                self.assertEqual(game.water_temp_hp_until, 0)

                # Another 20 marked kills while at full HP grants 1 temporary HP matching skill duration.
                game.water_passive_kills = 39
                marked2 = self.make_enemy(max_hp=None if endless else 10)
                marked2.water_mark_until = self.now + 2000
                game.enemies.append(marked2)
                game._kill_enemy(marked2)
                self.assertEqual(game.water_passive_kills, 40)
                self.assertEqual(game.player_hp, game.max_player_hp + 1)
                self.assertEqual(game.water_temp_hp_until, self.now + game._water_temp_hp_duration())

    def test_fire_passive_applies_2s_20pct_vulnerability_after_first_hit_and_fireball_does_not_burn(self):
        for endless in (False, True):
            with self.subTest(endless=endless):
                game = self.make_game(endless=endless)
                enemy = self.make_enemy(max_hp=20)
                first = self.make_bullet(game, 'fire')
                game._apply_bullet_passive(enemy, first, self.now)
                # First shot applies mark without +20% bonus or old bullet bonus.
                self.assertAlmostEqual(enemy.damage_taken, 1.0)
                self.assertEqual(enemy.fire_mark_until, self.now + 2000)
                self.assertFalse(enemy.burning)

                # Subsequent hit within 2s gets +20% bonus.
                second = self.make_bullet(game, 'fire')
                game._apply_bullet_passive(enemy, second, self.now + 500)
                self.assertAlmostEqual(enemy.damage_taken, 2.2)
                self.assertEqual(enemy.fire_mark_until, self.now + 2500)

                # Fireball no longer applies burning to enemies.
                fresh_enemy = self.make_enemy(max_hp=20)
                fireball = SkillProjectile(fresh_enemy.x, fresh_enemy.y, 0, 6, 'fireball', owner=game.player)
                fireball.damage = 1.0
                game._hit_enemy_with_fireball(fireball, fresh_enemy, self.now)
                self.assertFalse(fresh_enemy.burning)

                # Same rule for Boss: first hit deals base damage & marks, second hit deals +20%; fireball does not burn.
                if endless:
                    game._trigger_infinite_boss()
                else:
                    game._trigger_boss()
                boss = game.boss
                boss.y = Enemy.ENTRY_DAMAGE_Y + 40
                boss.entered = True
                hp0 = boss.hp
                shot1 = self.make_bullet(game, 'fire', x=boss.x, y=boss.y + boss.h // 2)
                game.bullets = [shot1]
                game._update_boss_fight(self.now)
                self.assertAlmostEqual(hp0 - boss.hp, 1.0)
                self.assertEqual(boss.fire_mark_until, self.now + 2000)

                hp1 = boss.hp
                shot2 = self.make_bullet(game, 'fire', x=boss.x, y=boss.y + boss.h // 2)
                game.bullets = [shot2]
                game._update_boss_fight(self.now + 500)
                self.assertAlmostEqual(hp1 - boss.hp, 1.2)
                self.assertEqual(boss.fire_mark_until, self.now + 2500)

                boss_fb = SkillProjectile(boss.x, boss.y + boss.h // 2, 0, 6, 'fireball', owner=game.player)
                boss_fb.damage = 1.0
                game._hit_boss_with_fireball(boss_fb)
                self.assertFalse(getattr(boss, 'burning', False))

    def test_radiation_passive_explosion_radius_120_fixed_plus_10pct_dead_max_hp_no_spread(self):
        for endless in (False, True):
            with self.subTest(endless=endless):
                game = self.make_game(endless=endless)
                dead_max_hp = None if endless else 10
                dead = self.make_enemy(x=400, y=220, max_hp=dead_max_hp, key='shark' if endless else 'lobster')
                near = self.make_enemy(x=515, y=220, max_hp=20)
                far = self.make_enemy(x=525, y=220, max_hp=20)
                game.enemies.extend([dead, near, far])

                bullet = self.make_bullet(game, 'radiation', weapon='sniper')
                game._apply_bullet_passive(dead, bullet, self.now)
                self.assertTrue(dead.infected)

                expected_dead_max_hp = dead.max_health('pistol')
                expected_damage = 2.0 + 0.10 * expected_dead_max_hp
                game._kill_enemy(dead)

                self.assertAlmostEqual(near.damage_taken, expected_damage)
                self.assertFalse(near.infected)
                self.assertAlmostEqual(far.damage_taken, 0.0)
                self.assertFalse(far.infected)


if __name__ == '__main__':
    unittest.main()
