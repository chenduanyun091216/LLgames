"""Presentation only: simulation and gameplay decisions live on the LAN host."""
import asyncio
import json
import platform
import traceback
import pygame


async def main():
    pygame.init()
    screen = pygame.display.set_mode((960, 720))
    pygame.display.set_caption('海洋生物入侵 · 双人联机')
    from online.adapters.presentation import Presentation
    from game_core.main import HD_MAX_VIEW, _sdl_browser_size
    renderer = Presentation(pygame.Surface(screen.get_size()))
    window = platform.window
    bridge = window.LLOnline
    canvas = window.document.getElementById('canvas')
    bridge.readyRenderer()
    while True:
        pygame.event.get()  # Drain SDL events; DOM owns input, never accumulate them.
        payload = str(bridge.takeState())
        if payload:
            snapshot = json.loads(payload)
            if snapshot.get("world"):
                renderer.apply(snapshot, int(bridge.slot))
        view = renderer.view
        finale = (view.infinite_background_level if view.infinite_mode else view.current_level) == 12
        canvas.classList.toggle('whale-view', finale)
        viewport = int(canvas.clientWidth), int(canvas.clientHeight)
        short, long = sorted(viewport)
        if short > 0:
            density = min(window.devicePixelRatio or 1, HD_MAX_VIEW[0] / long, HD_MAX_VIEW[1] / short)
            size = _sdl_browser_size(viewport, density)
            if screen.get_size() != size:
                screen = pygame.display.set_mode(size)
        renderer.draw(screen)
        pygame.display.flip()
        await asyncio.sleep(1 / 60)


async def guarded():
    try:
        await main()
    except Exception:
        traceback.print_exc()
        platform.window.LLOnline.reportError('游戏画面加载失败，请刷新重试。')

asyncio.run(guarded())
