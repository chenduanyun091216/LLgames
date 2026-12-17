"""Hand and barrel positions measured on the original side-view artwork."""
import math
from dataclasses import dataclass


# Each row has the sprite's aspect ratio and the grip position in its transparent bounds.
HERO_GRIPS = {
    'fisher': {'idle': (257 / 363, .88, .494), 'run': (286 / 348, .88, .496), 'low': (281 / 339, .88, .569)},
    'ice': {'idle': (265 / 364, .90, .484), 'run': (299 / 356, .90, .512), 'low': (303 / 331, .90, .576)},
    'fire': {'idle': (242 / 358, .91, .474), 'run': (297 / 350, .91, .498), 'low': (270 / 324, .91, .568)},
    'water': {'idle': (243 / 356, .91, .488), 'run': (293 / 349, .91, .490), 'low': (259 / 324, .91, .573)},
    'radiation': {'idle': (241 / 355, .91, .483), 'run': (290 / 348, .91, .496), 'low': (288 / 321, .91, .568)},
}
CLIMB_POSES = ('climb0', 'climb1', 'climb2', 'climb3')
CLIMB_GRIP = (184 / 260, .87, .39)


@dataclass(frozen=True)
class GunArt:
    asset: str
    width: int
    height: float
    flip: bool
    grip: tuple[float, float]
    muzzle: tuple[float, float]


# Gun anchors are normalized to the trimmed image facing right.
GUN_ART = {
    'pistol': GunArt('pistol', 24, 24 * 52 / 77, True, (.28, .63), (.98, .24)),
    'rifle': GunArt('rifle', 38, 38 * 36 / 108, False, (.34, .58), (.99, .22)),
    'shotgun': GunArt('shortgun', 36, 36 * 28 / 108, True, (.29, .61), (.98, .32)),
    'sniper': GunArt('awm', 44, 44 * 37 / 108, True, (.23, .67), (.99, .45)),
}


def hero_asset(character, pose):
    if character == 'water' and pose == 'idle':
        return 'props/water_idle.png'
    if pose in CLIMB_POSES:
        return f"modes/run_gun/climb/{character or 'fisher'}_{CLIMB_POSES.index(pose)}.png"
    return f"modes/run_gun/{character or 'fisher'}_{pose}.png"


def climb_pose(feet):
    # Use travelled height so a stopped climber holds the same rung and pose.
    return CLIMB_POSES[math.floor(-feet / 11) % len(CLIMB_POSES)]


def armed_pose(tick, crouching, moving, grounded, *, climb_y=None):
    if climb_y is not None:
        return climb_pose(climb_y)
    if crouching:
        return 'low'
    return 'run' if not grounded or (moving and (tick // 8) % 2 == 0) else 'idle'


def hand_position(x, feet, character, pose, facing):
    ratio, px, py = CLIMB_GRIP if pose in CLIMB_POSES else HERO_GRIPS[character or 'fisher'][pose]
    height = 43 if pose == 'low' else 65
    return x + facing * (px - .5) * height * ratio, feet - (1 - py) * height


def gun_offset(gun, point, aim, facing):
    """Rotate a gun-space offset about its grip before mirroring the pose."""
    ax, ay = aim
    length = math.hypot(ax, ay)
    cosine, sine = facing * ax / length, ay / length
    x = (point[0] - gun.grip[0]) * gun.width
    y = (point[1] - gun.grip[1]) * gun.height
    return facing * (x * cosine - y * sine), x * sine + y * cosine


def muzzle_position(hand, gun, aim, facing):
    mx, my = gun_offset(gun, gun.muzzle, aim, facing)
    return hand[0] + mx, hand[1] + my


def aim_vector(x, y):
    """Keep direction proportional and compact on the wire, including legacy diagonals."""
    scale = max(abs(x), abs(y))
    return round(x / scale, 4), round(y / scale, 4)


def aim_facing(aim, previous):
    x, y = aim
    # Keep the same shoulder while sweeping the barrel through the vertical.
    return previous if abs(x) <= .30 * abs(y) else (1 if x > 0 else -1)


def aim_at_point(hand, gun, facing, target):
    dx, dy = (target[0] - hand[0]) * facing, target[1] - hand[1]
    distance = math.hypot(dx, dy)
    # The artwork's barrel is above the grip. Aim the barrel's line through the point.
    offset = (gun.muzzle[1] - gun.grip[1]) * gun.height
    if distance < max(6, abs(offset)):
        return None
    angle = math.atan2(dy, dx) - math.asin(offset / distance)
    return aim_vector(facing * math.cos(angle), math.sin(angle))
