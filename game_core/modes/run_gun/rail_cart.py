"""Mainline rideable combat vehicles (Metal Slug-style armored carts/mechs) across stages."""
import math
import pygame

from ...asset_loader import image_asset
from .effect_art import effect_sprite
from .hud import AMBER, MINT, bar
from .scenery import scenery_strip


class RailCart:
    START, END = 2758, 4430
    TOP, WIDTH = 420, 144

    def __init__(self, start=START, end=END, top=TOP, name='冲锋轨道车', tint=None):
        self.START = start
        self.END = end
        self.TOP = top
        self.name = name
        self.tint = tint
        self.x = float(self.START)
        self.speed = self.travel = 0.
        self.armor = 3
        self.max_armor = 3
        self.cannon_ready = 0

    @property
    def deck(self):
        return pygame.Rect(round(self.x), self.TOP, self.WIDTH, 13)

    def advance(self, world, actors):
        # Only the shared world moves the vehicle. Each passenger takes the same displacement.
        riders = [actor for actor in actors
                  if actor.support == len(actor.platforms) + 1 and actor.grounded and
                  self.deck.left - 14 < actor.x < self.deck.right + 14]
        occupied = bool(riders)
        if occupied:
            dx = riders[0].movement()[0]
            if dx < 0:
                self.speed = max(-3.6, self.speed - .22)
            else:
                self.speed = min(6.2, self.speed + .18)
            # Vehicle mounted autocannon fires heavy support shells when rider shoots.
            rider = riders[0]
            if (rider.pressed('shoot') or rider.auto_fire) and world.clock >= self.cannon_ready:
                self.cannon_ready = world.clock + 26
                muzzle = (self.x + self.WIDTH - 6, self.TOP - 10)
                rider.effects.append(['fire_rocket', muzzle[0], muzzle[1], 10.5, -0.4, world.clock])
        else:
            if self.speed > 0:
                self.speed = max(0., self.speed - .28)
            elif self.speed < 0:
                self.speed = min(0., self.speed + .28)
        new_x = max(self.START, min(self.END, self.x + self.speed))
        self.travel = round(new_x) - round(self.x)
        self.x = new_x
        if self.x in (self.START, self.END):
            self.speed = 0.
        if not self.travel:
            return

        # Match the plow to its drawing. The upper catwalk remains open to enemies.
        plow_x = self.deck.right - max(0, self.travel) if self.travel > 0 else self.deck.left + self.travel
        plow = pygame.Rect(plow_x, self.TOP + 4, 15 + abs(self.travel), 48)
        for canister in world.canisters:
            if canister[2] and plow.colliderect(world.canister_box(canister)):
                world.damage_canister(canister, canister[2])
        for crate in getattr(world, 'destructibles', ()):
            if crate[1] > 0 and plow.colliderect(crate[0]):
                world.damage_destructible(crate, crate[1], crate[0].center)
        for unit in world.units:
            if unit['hp'] and unit['kind'] != 'boss' and plow.colliderect(world.box(unit)):
                world.damage(unit, unit['hp'], world.box(unit).center, (255, 182, 82))
        actor = actors[0]
        for crab in actor.crabs:
            if crab[1] and abs(crab[0] - plow.centerx) < 85 and plow.colliderect(actor.crab_rect(crab[0])):
                actor.damage_crab(crab, crab[1], plow.midright, (255, 182, 82))


def draw_rail_cart(surface, cart, camera, tick):
    rail_end = cart.END + cart.WIDTH + 23
    width = surface.get_size()[0]
    if camera + width < cart.START - 28 or camera > rail_end:
        return
    start = cart.START - 28
    scenery_strip(surface, 'maintenance_track', (start - camera, cart.TOP + 47, rail_end - start, 9), 35)

    x, y, w = round(cart.x) - camera, cart.TOP, cart.WIDTH
    if x > width + 10 or x + w < -20:
        return
    image = image_asset('modes/run_gun/rail_cart.png', (surface.length(w + 16), surface.length(48)))
    if image is not None:
        surface.blit_pixels(image, surface.point((x - 2, y)))
    # Mounted turret barrel & armor bar above vehicle.
    effect_sprite(surface, 'muzzle', x + w - 4, y - 8, 18, 9,
                  opacity=140 + 40 * math.sin(tick * 0.2), tint=cart.tint or (255, 198, 98))
    bar(surface, (x + 24, y - 16, 92, 4), cart.armor / max(1, cart.max_armor), MINT if cart.armor > 1 else AMBER)
    if abs(cart.speed) > 1.8:
        for i in range(3):
            age = (tick + i * 5) % 16
            px = x + (22 - age * 1.7 if cart.speed > 0 else w - 22 + age * 1.7)
            py = cart.TOP + 46 - age * (16 - age) * .09
            tint = (249, 176, 94) if age < 8 else (249, 148, 94)
            effect_sprite(surface, 'muzzle', px, py, 8, 4, opacity=210-age*7, tint=tint)
