"""Optional salvage and pearl routes in ordinary combat waves."""
from . import config
from .bosses.skills import circle_hits_rect


SPAWN_DELAY_MS = 8000
WINDOW_MS = 12000
HOLD_MS = 1000
RESCUE_HOLD_MS = 1000
FEEDBACK_MS = 1500
CHEST_RADIUS = 52
RESCUE_RADIUS = 52
RESCUE_HEAL = 2
SUBMARINE_HEAL = 1
SUBMARINE_EXTEND_MS = 20000
FULL_HEALTH_GOLD = 4
PEARL_BUFF_MS = 10000


def place_targets(event, chapter):
    width = config.GAME_AREA_RIGHT - config.GAME_AREA_LEFT
    if event['kind'] == 'pearls':
        route = ((.26, .69), (.50, .41), (.74, .60))
        event['pearl_positions'] = tuple(
            (config.GAME_AREA_LEFT + round(width * (x if chapter % 2 else 1 - x)),
             max(80, round(config.GAME_AREA_BOTTOM * y))) for x, y in route)
        return
    left = config.GAME_AREA_LEFT + round(width * .27)
    right = config.GAME_AREA_RIGHT - round(width * .27)
    rescue_x, chest_x = (left, right) if chapter % 2 else (right, left)
    event['rescue_pos'] = (rescue_x, max(80, round(config.GAME_AREA_BOTTOM * .66)))
    event['chest_pos'] = (chest_x, max(80, round(config.GAME_AREA_BOTTOM * .54)))
    event['holder_slot'] = 0
    event['hold_since'] = None
    event['rescue_holder_slot'] = 0
    event['rescue_hold_since'] = None


def new_event(spawn_at, chapter, infinite):
    event = {'expires_at': spawn_at + WINDOW_MS, 'result': ''}
    if chapter % 3 == 2:
        event.update(kind='pearls', collected=0)
    else:
        gold = 8 + (min(8, chapter - 1) if infinite else 0)
        event.update(kind='salvage', gold=gold, reward_gold=0, healed=0, sub_healed=0, sub_extended=0)
    place_targets(event, chapter)
    return event


def check_targets(event, players, now):
    if event['kind'] == 'pearls':
        positions = event['pearl_positions']
        point = positions[event['collected']]
        if any(circle_hits_rect(p.rect(), *point, 18) for p in players):
            event['collected'] += 1
            return 'pearls' if event['collected'] == len(positions) else 'pearl'
        return None
    # A simultaneous rescue and chest completion resolves in favor of rescue.
    rx, ry = event['rescue_pos']
    rescue_nearby = [getattr(p, 'slot', 1) for p in players
                     if (p.x - rx) ** 2 + (p.y - ry) ** 2 <= RESCUE_RADIUS ** 2]
    if event.get('rescue_holder_slot', 0) not in rescue_nearby:
        event['rescue_holder_slot'] = rescue_nearby[0] if rescue_nearby else 0
        event['rescue_hold_since'] = now if rescue_nearby else None
    if event.get('rescue_hold_since') is not None and now - event['rescue_hold_since'] >= RESCUE_HOLD_MS:
        return 'rescue'
    x, y = event['chest_pos']
    nearby = [getattr(p, 'slot', 1) for p in players
              if (p.x - x) ** 2 + (p.y - y) ** 2 <= CHEST_RADIUS ** 2]
    if event['holder_slot'] not in nearby:
        event['holder_slot'] = nearby[0] if nearby else 0
        event['hold_since'] = now if nearby else None
    if event['hold_since'] is not None and now - event['hold_since'] >= HOLD_MS:
        return 'chest'
    return None
