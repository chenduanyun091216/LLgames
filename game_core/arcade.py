"""Entry menu and presentation helpers for the side-scrolling game."""
from functools import lru_cache

import pygame

from . import config
from .modes.run_gun import TITLE


@lru_cache(maxsize=32)
def font_at(size, bold):
    return config.make_font(size,bold)


@lru_cache(maxsize=128)
def flipped(image):
    return pygame.transform.flip(image,True,False)


def viewport(surface):
    target=surface.get_rect().fit(config.SCR.get_rect())
    target.center=config.SCR.get_rect().center
    return target


def pointer(event,surface,*,motion=False):
    if event.type==pygame.FINGERDOWN or (motion and event.type==pygame.FINGERMOTION):
        w,h=pygame.display.get_surface().get_size()
        point=config.window_to_game((w*event.x,h*event.y))
    elif event.type==pygame.MOUSEBUTTONDOWN and not getattr(event,'touch',False):
        point=config.window_to_game(event.pos)
    else:
        return None
    r=viewport(surface)
    return ((point[0]-r.x)*surface.get_width()/r.w,(point[1]-r.y)*surface.get_height()/r.h)


def present(surface):
    r=viewport(surface)
    config.SCR.fill((7,22,32))
    config.SCR.blit(pygame.transform.scale(surface,r.size),r)


class ArcadeMenu:
    def __init__(self, title, options):
        self.title=title
        self.options=options
        self.index=0
        self.surface=pygame.Surface((800,540))

    def frame(self,events,elapsed,suspended,font):
        canvas=self.surface
        canvas.fill((13,37,53))
        canvas.blit(font.render(self.title,True,(226,239,227)),(75,36))
        rects=[pygame.Rect(75,90+i*54,650,46) for i in range(len(self.options))]
        for i,((label,callback),r) in enumerate(zip(self.options,rects)):
            pygame.draw.rect(canvas,(44,107,117) if i==self.index else (29,65,82),r,border_radius=5)
            canvas.blit(font.render(label,True,(232,245,237)),(r.x+16,r.y+10))
        present(canvas)
        for e in events:
            pos=pointer(e,canvas)
            if pos is not None:
                picked=next((i for i,r in enumerate(rects) if r.collidepoint(pos)),None)
                if picked is not None:
                    self.index = picked
                    self.options[picked][1]()
                    break
            elif e.type==pygame.KEYDOWN:
                if e.key==pygame.K_ESCAPE:return False
                if e.key in (pygame.K_UP,pygame.K_w):self.index=(self.index-1)%len(rects)
                if e.key in (pygame.K_DOWN,pygame.K_s):self.index=(self.index+1)%len(rects)
                if e.key in (pygame.K_RETURN,pygame.K_KP_ENTER):
                    self.options[self.index][1]()
                    break
        return True


class RunGunMenu:
    def __init__(self, game):
        self.game = game
        self.lan = getattr(game, 'arcade_lan', None)
        self.closed = False
        options = [('单人出发', self.solo)]
        if self.lan is not None:
            options.extend([('创建双人房间', self.create), ('加入房间', self.join)])
        options.append(('返回首页', self.close))
        self.menu = self.active = ArcadeMenu(TITLE, options)

    def solo(self):
        from .modes.run_gun.game import RunGun

        self.active = RunGun(player=self.game.player, touch=self.game.mobile_web, controls=self.game.controls)
        self.active.choose_stage()

    def create(self):
        self.lan.requested_mode = 'run_gun'
        self.lan.start_room('create')
        self.close()

    def join(self):
        self.lan.join_form()
        self.close()

    def close(self):
        self.closed = True

    def frame(self, events, elapsed, suspended, font, target=None):
        self.direct = self.active is not self.menu and target is not None
        if self.active is self.menu:
            return self.menu.frame(events, elapsed, suspended, font) and not self.closed
        if not self.active.frame(events, elapsed, suspended, font, target):
            self.active = self.menu
        return not self.closed
