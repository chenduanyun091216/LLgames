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
    mount: tuple[float, float] = (0.0, 0.0)
    forend: tuple[float, float] | None = None


# Gun anchors are normalized to the trimmed image facing right.
GUN_ART = {
    'pistol': GunArt('pistol', 28, 28 * 184 / 269, True, (.26, .66), (.99, .20), (-1.0, 3.0), (.30, .74)),
    'rifle': GunArt('rifle', 54, 54 * 128 / 376, False, (.31, .66), (.99, .31), (-4.5, 5.2), (.55, .54)),
    'shotgun': GunArt('shortgun', 52, 52 * 101 / 376, True, (.30, .70), (.99, .38), (-4.5, 5.2), (.54, .60)),
    'sniper': GunArt('awm', 64, 64 * 132 / 376, True, (.31, .72), (.99, .51), (-4.0, 6.2), (.52, .62)),
}


# Near-side shoulder socket in normalized sprite bounds (aspect, px, py).
HERO_SHOULDERS = {
    'fisher': {'idle': (.51, .50), 'run': (.52, .51), 'low': (.50, .57)},
    'ice': {'idle': (.49, .49), 'run': (.51, .52), 'low': (.49, .57)},
    'fire': {'idle': (.48, .48), 'run': (.50, .51), 'low': (.49, .57)},
    'water': {'idle': (.48, .49), 'run': (.51, .51), 'low': (.49, .57)},
    'radiation': {'idle': (.48, .49), 'run': (.50, .51), 'low': (.49, .57)},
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


def shoulder_position(x, feet, character, pose, facing):
    if pose in CLIMB_POSES:
        ratio = CLIMB_GRIP[0]
        px, py = (.48, .47)
    else:
        key = character or 'fisher'
        ratio = HERO_GRIPS[key][pose][0]
        px, py = HERO_SHOULDERS[key][pose]
    height = 43 if pose == 'low' else 65
    return x + facing * (px - .5) * height * ratio, feet - (1 - py) * height


def solve_ik_2bone(origin, target, len1, len2, bend_hint=(0, 1)):
    """Analytical 2-bone law-of-cosines IK returning the elbow position."""
    ox, oy = origin
    tx, ty = target
    dx, dy = tx - ox, ty - oy
    dist = math.hypot(dx, dy)
    if dist < 1e-4:
        bx, by = bend_hint
        bl = math.hypot(bx, by) or 1.0
        return ox + bx / bl * len1, oy + by / bl * len1
    min_d = abs(len1 - len2) + 0.5
    max_d = len1 + len2 - 0.1
    d = max(min_d, min(max_d, dist))
    cos_a = max(-1.0, min(1.0, (len1 * len1 + d * d - len2 * len2) / (2.0 * len1 * d)))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    ux, uy = dx / dist, dy / dist
    # Pick the perpendicular most aligned with bend_hint in screen space (Y down).
    px, py = -uy, ux
    if px * bend_hint[0] + py * bend_hint[1] < 0:
        px, py = -px, -py
    return ox + (ux * cos_a + px * sin_a) * len1, oy + (uy * cos_a + py * sin_a) * len1


def gun_offset(gun, point, aim, facing):
    """Rotate a gun-space offset about its grip before mirroring the pose."""
    ax, ay = aim
    length = math.hypot(ax, ay)
    if length < 1e-6:
        cosine, sine = 1.0, 0.0
    else:
        cosine, sine = facing * ax / length, ay / length
    x = (point[0] - gun.grip[0]) * gun.width
    y = (point[1] - gun.grip[1]) * gun.height
    return facing * (x * cosine - y * sine), x * sine + y * cosine


def gun_pivot(hand, gun, facing, aim=None):
    dx, dy = gun.mount
    if aim is not None:
        length = math.hypot(aim[0], aim[1])
        if length > 1e-6:
            sin_a = aim[1] / length
            cos_a = max(0.0, facing * aim[0] / length)
            up = max(0.0, -sin_a)
            down = max(0.0, sin_a)
            arc = 1.0 - cos_a
            if gun.width >= 40:
                # Keep shouldered rifles tucked closer to torso at steep angles to avoid arm hyperextension.
                dx += 3.2 * up + 2.0 * down - 2.2 * arc
                dy += -7.5 * up + 1.5 * down
            else:
                dx += 1.0 * up - 2.4 * arc * down
                dy += -11.0 * up + 6.5 * down
    return hand[0] + facing * dx, hand[1] + dy


def muzzle_position(hand, gun, aim, facing):
    pivot = gun_pivot(hand, gun, facing, aim)
    mx, my = gun_offset(gun, gun.muzzle, aim, facing)
    return pivot[0] + mx, pivot[1] + my


def shell_eject_position(hand, gun, aim, facing):
    """Receiver ejection port position in world coordinates."""
    pivot = gun_pivot(hand, gun, facing, aim)
    ex, ey = gun_offset(gun, (0.46, 0.34), aim, facing)
    return pivot[0] + ex, pivot[1] + ey


def body_tilt_degrees(aim, facing, grounded, vy=0.0):
    """Subtle torso lean for jumping/falling and steep aim elevation."""
    tilt = 0.0
    if aim is not None:
        length = math.hypot(aim[0], aim[1])
        if length > 1e-6:
            sin_a = aim[1] / length
            tilt += -sin_a * 4.5
    if not grounded:
        tilt += -5.5 if vy < -120 else (4.5 if vy > 120 else -1.5)
    return max(-9.0, min(9.0, tilt))


def aim_vector(x, y):
    """Keep direction proportional and compact on the wire, including legacy diagonals."""
    scale = max(abs(x), abs(y))
    if scale < 1e-6:
        return 1.0, 0.0
    return round(x / scale, 4), round(y / scale, 4)


def aim_facing(aim, previous):
    x, y = aim
    # Keep the same shoulder while sweeping the barrel through the vertical.
    return previous if abs(x) <= .30 * abs(y) else (1 if x > 0 else -1)


def aim_at_point(hand, gun, facing, target):
    offset = (gun.muzzle[1] - gun.grip[1]) * gun.height
    aim = None
    # Fixed-point refinement keeps the angle-adaptive pivot aligned with target.
    for _ in range(6):
        pivot = gun_pivot(hand, gun, facing, aim)
        dx, dy = (target[0] - pivot[0]) * facing, target[1] - pivot[1]
        distance = math.hypot(dx, dy)
        if distance < max(6, abs(offset)):
            return None
        angle = math.atan2(dy, dx) - math.asin(offset / distance)
        aim = aim_vector(facing * math.cos(angle), math.sin(angle))
    return aim
