"""
图片素材加载工具。
按画质读取对应的图片目录，缺图时回退到 assets/images。
"""
import os
import sys
from collections import OrderedDict
from functools import lru_cache
from hashlib import file_digest

import pygame

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'assets', 'images')
HOME_ART_DIR = os.path.join(os.path.dirname(ASSET_DIR), 'home')
web_hd_assets = False
pc_4k_assets = False
_IMAGE_CACHE = {}
_FAST_IMAGE_CACHE = {}
_PC_4K_IMAGE_CACHE = OrderedDict()
_ENVIRON_DATA = getattr(os.environ, '_data', None) if sys.platform == 'win32' else None


def _assets_disabled():
    if _ENVIRON_DATA is not None:
        return _ENVIRON_DATA.get('TTGAMES_DISABLE_IMAGE_ASSETS') == '1'
    return os.environ.get('TTGAMES_DISABLE_IMAGE_ASSETS') == '1'
_pc_4k_cache_bytes = 0
PC_4K_IMAGE_CACHE_LIMIT = 512 * 1024 ** 2
_BROWSER = sys.platform in ('emscripten', 'wasi')
SCALE_CACHE_LIMIT = 48 * 1024 ** 2 if _BROWSER else 160 * 1024 ** 2
_SCALED_CACHE = OrderedDict()
_scaled_cache_bytes = 0
_JPEG_FIRST = ('jpg', 'png')
_PNG_FIRST = ('png', 'jpg')
# The old local redraw has a visible matte. Repaired 4K art can still override the standard art.
_LEGACY_4K_MATTE_DIGESTS = {
    'effects/lightning_reactor.png': 'f3aa99898e330ee3c4538c615491e57b5ac4a1426005534b8b9b24f78879b91e',
}


def image_variant():
    if pc_4k_assets:
        return 'images_lg'
    return 'images-hd' if web_hd_assets else ''


def select_pc_image_pack(use_4k):
    global pc_4k_assets, _scaled_cache_bytes
    pc_4k_assets = use_4k
    _image_path.cache_clear()
    _FAST_IMAGE_CACHE.clear()
    _SCALED_CACHE.clear()
    _scaled_cache_bytes = 0


def _player_art_dir(name):
    character = name.split('_', 2)[1] if name.startswith('player_') else 'fisher'
    return f'players/{character}'


@lru_cache(maxsize=128)
def sprite_sheet_path(name):
    if name.startswith('player'):
        directory = _player_art_dir(name)
    elif name.startswith('enemy_'):
        directory = 'animations/enemies'
    else:
        # These sheets are named for the whole boss rather than a single action.
        whole_boss = name in ('boss_mecha_lizard', 'boss_ancient_whale', 'boss_shieldfish')
        key = name if whole_boss else name.rsplit('_', 1)[0]
        directory = f'bosses/{key.removeprefix("boss_")}'
    return f'{directory}/anim_{name}.png'


def _usable_4k_image(path, name):
    bad_digest = _LEGACY_4K_MATTE_DIGESTS.get(name)
    if bad_digest is None:
        return True
    try:
        with open(path, 'rb') as image:
            return file_digest(image, 'sha256').hexdigest() != bad_digest
    except OSError:
        return False


@lru_cache(maxsize=256)
def _image_path(directory, name, variant):
    if name.startswith('backgrounds/') and '.' not in name:
        if variant == 'images_lg':
            # An old 4K pack may have just the PNG. Try both formats in the
            # selected pack before consulting the standard pack.
            for suffix in _JPEG_FIRST:
                alternate = os.path.join(os.path.dirname(directory), variant, f'{name}.{suffix}')
                if os.path.isfile(alternate):
                    return alternate
            variant = ''
        suffixes = _JPEG_FIRST if variant or _BROWSER else _PNG_FIRST
        for suffix in suffixes:
            path = _image_path(directory, f'{name}.{suffix}', variant)
            if path is not None:
                return path
        return None
    # Snapshots carry the original player and boss sprite names as identifiers.
    category, _, filename = name.partition('/')
    if '/' not in filename and filename.endswith('.png'):
        key = filename.removesuffix('.png')
        if category == 'players':
            name = f'{_player_art_dir(key)}/{filename}'
        elif category == 'bosses':
            name = f'bosses/{key.removeprefix("boss_")}/{filename}'
    if variant:
        alternate = os.path.join(os.path.dirname(directory), variant, name)
        if os.path.isfile(alternate) and (variant != 'images_lg' or _usable_4k_image(alternate, name)):
            return alternate
    original = os.path.join(directory, name)
    return original if os.path.isfile(original) else None


def scale_surface_cached(surf, size, smooth=True):
    """Cache repeated integer-size transforms used by animated entities."""
    global _scaled_cache_bytes
    size = (max(1, int(size[0])), max(1, int(size[1])))
    sw, sh = surf.get_size()
    if (sw, sh) == size:
        return surf
    key = (surf, size, smooth)
    cached = _SCALED_CACHE.get(key)
    if cached is not None:
        _SCALED_CACHE.move_to_end(key)
        return cached
    src = surf
    if smooth:
        # Build a cached 2x mipmap pyramid for large sources (e.g. 1536x1024 steam_puff,
        # 1254x1254 skill rings) so each target size scales from <=2x resolution (~10-16x faster).
        while sw >= size[0] * 2 + 2 and sh >= size[1] * 2 + 2 and sw * sh > 131072:
            hw, hh = sw // 2, sh // 2
            mkey = (src, (hw, hh), True)
            mip = _SCALED_CACHE.get(mkey)
            if mip is None:
                mip = pygame.transform.smoothscale(src, (hw, hh))
                mcost = mip.get_pitch() * mip.get_height()
                if mcost <= SCALE_CACHE_LIMIT:
                    while _scaled_cache_bytes + mcost > SCALE_CACHE_LIMIT:
                        _, old = _SCALED_CACHE.popitem(last=False)
                        _scaled_cache_bytes -= old.get_pitch() * old.get_height()
                    _SCALED_CACHE[mkey] = mip
                    _scaled_cache_bytes += mcost
            else:
                _SCALED_CACHE.move_to_end(mkey)
            src, sw, sh = mip, hw, hh
    scaler = pygame.transform.smoothscale if smooth else pygame.transform.scale
    cached = scaler(src, size)
    cost = cached.get_pitch() * cached.get_height()
    if cost <= SCALE_CACHE_LIMIT:
        while _scaled_cache_bytes + cost > SCALE_CACHE_LIMIT:
            _, old = _SCALED_CACHE.popitem(last=False)
            _scaled_cache_bytes -= old.get_pitch() * old.get_height()
        _SCALED_CACHE[key] = cached
        _scaled_cache_bytes += cost
    return cached


def clear_style_caches():
    global _pc_4k_cache_bytes, _scaled_cache_bytes
    _IMAGE_CACHE.clear()
    _FAST_IMAGE_CACHE.clear()
    _PC_4K_IMAGE_CACHE.clear()
    _pc_4k_cache_bytes = 0
    _SCALED_CACHE.clear()
    _scaled_cache_bytes = 0
    _load_home_art.cache_clear()
    for mod_name in (
        'game_core.bitmap_ui',
        'game_core.modes.run_gun.effect_art',
        'game_core.modes.run_gun.terrain_art',
        'game_core.modes.run_gun.mech_art',
        'game_core.modes.run_gun.art',
    ):
        mod = sys.modules.get(mod_name)
        clear_fn = getattr(mod, 'clear_caches', None) if mod is not None else None
        if callable(clear_fn):
            clear_fn()


def _grade_surface_for_style(surf):
    """Apply a one-time color-grade pass on PC when vivid/fresh style is selected."""
    if _BROWSER or surf is None:
        return surf
    from . import config
    style = config.visual_style
    if style == 'default':
        return surf
    try:
        from PIL import Image, ImageEnhance
    except ImportError:
        return surf
    has_alpha = bool(surf.get_masks()[3])
    mode = 'RGBA' if has_alpha else 'RGB'
    raw = pygame.image.tobytes(surf, mode)
    img = Image.frombytes(mode, surf.get_size(), raw)
    if has_alpha:
        rgb, alpha = img.convert('RGB'), img.getchannel('A')
    else:
        rgb, alpha = img, None
    if style == 'vivid':
        rgb = ImageEnhance.Color(rgb).enhance(1.34)
        rgb = ImageEnhance.Contrast(rgb).enhance(1.07)
        rgb = ImageEnhance.Brightness(rgb).enhance(1.02)
    elif style == 'fresh':
        rgb = ImageEnhance.Color(rgb).enhance(0.84)
        rgb = ImageEnhance.Brightness(rgb).enhance(1.09)
        rgb = ImageEnhance.Contrast(rgb).enhance(0.95)
        r, g, b = rgb.split()
        r = r.point(lambda v: min(255, int(v * 0.96)))
        g = g.point(lambda v: min(255, int(v * 1.02)))
        b = b.point(lambda v: min(255, int(v * 1.03)))
        rgb = Image.merge('RGB', (r, g, b))
    if alpha is not None:
        out = rgb.convert('RGBA')
        out.putalpha(alpha)
        graded = pygame.image.frombytes(out.tobytes(), out.size, 'RGBA')
        return graded.convert_alpha()
    graded = pygame.image.frombytes(rgb.tobytes(), rgb.size, 'RGB')
    return graded.convert()


def _load_image(path):
    try:
        return _grade_surface_for_style(pygame.image.load(path).convert_alpha())
    except (pygame.error, FileNotFoundError):
        return None


@lru_cache(maxsize=1)
def _load_home_art(path):
    return pygame.image.load(path).convert() if os.path.isfile(path) else None


def home_art(portrait, *, wide=False):
    if os.environ.get('TTGAMES_DISABLE_IMAGE_ASSETS') == '1':
        return None
    filename = 'portrait.png' if portrait else 'landscape-wide.png' if wide else 'landscape.png'
    return _load_home_art(os.path.join(HOME_ART_DIR, filename))


def _remember_image(path, surf, use_4k):
    global _pc_4k_cache_bytes
    if use_4k:
        if path in _PC_4K_IMAGE_CACHE:
            return _PC_4K_IMAGE_CACHE[path]
        cost = surf.get_pitch() * surf.get_height()
        if cost <= PC_4K_IMAGE_CACHE_LIMIT:
            while _pc_4k_cache_bytes + cost > PC_4K_IMAGE_CACHE_LIMIT:
                _, old = _PC_4K_IMAGE_CACHE.popitem(last=False)
                _pc_4k_cache_bytes -= old.get_pitch() * old.get_height()
            _PC_4K_IMAGE_CACHE[path] = surf
            _pc_4k_cache_bytes += cost
        return surf
    return _IMAGE_CACHE.setdefault(path, surf)


def prepare_images(names, variant):
    """Decode uncached art on a worker without changing the drawing caches."""
    prepared = {}
    if os.environ.get('TTGAMES_DISABLE_IMAGE_ASSETS') == '1':
        return prepared
    for name in names:
        path = _image_path(ASSET_DIR, name, variant)
        if path is None or path in prepared:
            continue
        use_4k = variant == 'images_lg' and not path.startswith(ASSET_DIR + os.sep)
        cache = _PC_4K_IMAGE_CACHE if use_4k else _IMAGE_CACHE
        if path not in cache:
            surf = _load_image(path)
            if surf is not None:
                prepared[path] = surf, use_4k
    return prepared


def remember_prepared_images(prepared):
    for path, (surf, use_4k) in prepared.items():
        _remember_image(path, surf, use_4k)


def web_atlas_frame(sheet_path, index):
    if _BROWSER:
        return image_asset(f'{sheet_path.removesuffix(".png")}/{index}.png')
    return None


def level_title_preview_path(name):
    return f'ui/level-titles/{name}'


def image_asset(name, size=None, *, shared_art=False):
    if _assets_disabled():
        return None
    variant = image_variant()
    if shared_art and variant == 'images_lg':
        variant = ''
    if variant != 'images_lg':
        fast_key = (name, variant)
        surf = _FAST_IMAGE_CACHE.get(fast_key)
        if surf is not None:
            return scale_surface_cached(surf, size) if size else surf
    path = _image_path(ASSET_DIR, name, variant)
    if path is None:
        return None
    use_4k = variant == 'images_lg' and not path.startswith(ASSET_DIR + os.sep)
    cache = _PC_4K_IMAGE_CACHE if use_4k else _IMAGE_CACHE
    surf = cache.get(path)
    if surf is None:
        surf = _load_image(path)
        if surf is None:
            return None
        surf = _remember_image(path, surf, use_4k)
    elif use_4k:
        cache.move_to_end(path)
    if variant != 'images_lg':
        _FAST_IMAGE_CACHE[(name, variant)] = surf
    return scale_surface_cached(surf, size) if size else surf


def load_background_source(name, variant=None):
    """Decode a background in the requested pack without retaining the full-size original."""
    if os.environ.get('TTGAMES_DISABLE_IMAGE_ASSETS') == '1':
        return None
    path = _image_path(ASSET_DIR, name, image_variant() if variant is None else variant)
    if path is None:
        return None
    try:
        source = pygame.image.load(path)
    except (pygame.error, FileNotFoundError):
        return None
    surf = source.convert_alpha() if source.get_masks()[3] or source.get_colorkey() else source.convert()
    return _grade_surface_for_style(surf)


def cover_image_asset(name, size, *, panorama=False, variant=None, focus_x=.5):
    """Scale/crop a large source to a target view without retaining its full-size copy."""
    source = load_background_source(name, variant)
    if source is None:
        return None
    opaque = not source.get_masks()[3]
    width, height = max(1, int(size[0])), max(1, int(size[1]))
    src_w, src_h = source.get_size()
    if panorama:
        # Keep at least half a screen of travel in tall phone layouts.
        scale = max(width / src_w, 1.5 * height / src_h)
        target_size = (width, round(src_h * scale))
        crop_w = min(src_w, max(1, round(width / scale)))
        if opaque and crop_w == src_w and source.get_size() == target_size:
            return source
        crop = source.subsurface(((src_w - crop_w) // 2, 0, crop_w, src_h))
        image = pygame.transform.smoothscale(crop, target_size)
        return image if opaque else image.convert(32)
    crop_w = min(src_w, max(1, round(src_h * width / height)))
    crop_h = min(src_h, max(1, round(src_w * height / width)))
    left = max(0, min(src_w - crop_w, int(src_w * focus_x - crop_w / 2)))
    crop = source.subsurface((left, (src_h - crop_h) // 2, crop_w, crop_h))
    return pygame.transform.smoothscale(crop, (width, height))


def image_asset_supersampled(name, display_size, scale=1.5):
    """从高清 PNG 加载 display_size*scale 的超采样版本，供运行时缩小采样（避免放大模糊）。

    素材缺失时返回 None，调用方应回退到普通 surface 放大。"""
    if os.environ.get('TTGAMES_DISABLE_IMAGE_ASSETS') == '1':
        return None
    surf = image_asset(name)
    if surf is None:
        return None
    target = (max(1, int(display_size[0] * scale)), max(1, int(display_size[1] * scale)))
    return scale_surface_cached(surf, target)
