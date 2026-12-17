"""Rideable maintenance cart on the drilling rig's lower track."""
import pygame

from ...asset_loader import image_asset
from .effect_art import effect_sprite
from .scenery import scenery_strip


class RailCart:
    START, END = 2758, 4430
    TOP, WIDTH = 420, 144

    def __init__(self):
        self.x = float(self.START)
        self.speed = self.travel = 0.

    @property
    def deck(self):
        return pygame.Rect(round(self.x), self.TOP, self.WIDTH, 13)

    def advance(self, world, actors):
        # Only the shared world moves the cart. Each passenger takes the same displacement.
        occupied = any(actor.support == len(actor.platforms) + 1 and actor.grounded and
                       self.deck.left - 14 < actor.x < self.deck.right + 14 for actor in actors)
        self.speed = min(5., self.speed + .14) if occupied else max(0., self.speed - .28)
        new_x = min(self.END, self.x + self.speed)
        self.travel = round(new_x) - round(self.x)
        self.x = new_x
        if self.x == self.END:
            self.speed = 0.
        if not self.travel:
            return

        # Match the plow to its drawing. The upper catwalk remains open to enemies.
        plow = pygame.Rect(self.deck.right - self.travel, self.TOP + 4, 13 + self.travel, 48)
        for canister in world.canisters:
            if canister[2] and plow.colliderect(world.canister_box(canister)):
                world.damage_canister(canister, canister[2])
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
    scenery_strip(surface, 'maintenance_track', (start - camera, 467, rail_end - start, 9), 35)

    x, y, w = round(cart.x) - camera, cart.TOP, cart.WIDTH
    if x > width + 10 or x + w < -20:
        return
    image = image_asset('modes/run_gun/rail_cart.png', (surface.length(w + 16), surface.length(48)))
    if image is not None:
        surface.blit_pixels(image, surface.point((x - 2, y)))
    if cart.speed > 2:
        for i in range(3):
            age = (tick + i * 5) % 16
            px = x + 22 - age * 1.7
            py = 466 - age * (16 - age) * .09
            effect_sprite(surface, 'muzzle', px, py, 8, 4, opacity=210-age*7, tint=(249,185-age*3,94))
