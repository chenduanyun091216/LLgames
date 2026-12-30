"""Pack the shared Pygbag renderer for the main site or the online preview."""
from base64 import b64encode
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import errno
from functools import partial
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PYGBAG_VERSION = '0.9.3'
PYBUILD = '3.12'
CDN_COMMIT = '3aa22420805e9b1603a6b950ffae45d6560fac09'
CDN_URL = f'https://pygame-web.github.io/cdn/{PYGBAG_VERSION}/'
CDN_RAW_URL = f'https://raw.githubusercontent.com/pygame-web/cdn/{CDN_COMMIT}/'
PYGBAG_SOURCE_COMMIT = 'df678453b3c9090f1ba659a0a8f740b4437ad8d3'
PYGBAG_RAW_URL = f'https://raw.githubusercontent.com/pygame-web/pygbag/{PYGBAG_SOURCE_COMMIT}/'
WEB_SOURCE = ROOT / 'web'
GAME_SOURCE = ROOT / 'game_core'
IMAGE_SOURCE = ROOT / 'assets' / 'images'
HOME_ART_SOURCE = ROOT / 'assets' / 'home'
FONT_SOURCE = ROOT / 'assets' / 'fonts'
FONT_FACES = (
    ('NotoSansSC-Regular.otf', 'TTgames UI', 400),
    ('NotoSansSC-Medium.otf', 'TTgames UI', 500),
    ('GlowSansSC-Normal-Bold.otf', 'TTgames UI', 700),
    ('GlowSansSC-Normal-Heavy.otf', 'TTgames Title', 900),
    ('TTgamesNumbers-SemiBold.ttf', 'TTgames Numbers', 600),
)
APP_ICON_SOURCE = ROOT / 'assets' / 'icons' / 'app.png'
CUTSCENE_SOURCES = tuple(ROOT / 'assets' / name for name in ('opening', 'ending'))
MODE_PACKAGES = GAME_SOURCE / 'modes'
SOURCE_FILES = tuple(path for path in sorted(GAME_SOURCE.rglob('*.py'))
                     if not (path.name == 'room.py' and path.is_relative_to(MODE_PACKAGES)))
PYGAME_WHEEL = 'cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl'
PACKAGE_INDEX = f'index-{PYGBAG_VERSION}-cp{PYBUILD.replace(".", "")}.json'
RUNTIME_VERSION = hashlib.sha256(
    f'{CDN_COMMIT}:{PYGBAG_SOURCE_COMMIT}:{PYGAME_WHEEL}:local-index-v1'.encode()
).hexdigest()[:16]
RUNTIME_PATH = f'runtime-{RUNTIME_VERSION}/cdn'
CDN_FILES = (
    PYGAME_WHEEL,
    '0.9.3/cpython312/main.data', '0.9.3/cpython312/main.js', '0.9.3/cpython312/main.wasm',
    '0.9.3/cpythonrc.py', '0.9.3/default.tmpl', '0.9.3/empty.html', '0.9.3/empty.ogg',
    '0.9.3/favicon.png', '0.9.3/index.html', '0.9.3/pythons.html', '0.9.3/pythons.js',
    'lib/dlfcn.js', 'lib/index.html', 'lib/main.html', 'lib/sub.html',
    'lib/enginesound/engine.js', 'lib/enginesound/engine.ogg', 'lib/enginesound/index.html',
    'lib/espeak/index.html', 'lib/espeak/speakClient.js', 'lib/espeak/speakGenerator.js', 'lib/espeak/speakWorker.js',
)



@dataclass(frozen=True)
class BuildTarget:
    work_dir: Path
    webroot: Path
    manifest: Path
    shell_dir: Path
    offline: bool
    entry: Path | None = None
    early_scripts: tuple[Path, ...] = ()
    deferred_scripts: tuple[Path, ...] = ()

    @property
    def staging(self):
        return self.work_dir / 'ttgames'

    @property
    def resources(self):
        return self.work_dir / 'resources'

    @property
    def shell_files(self):
        return tuple(self.shell_dir / name for name in ('shell.css', 'shell.js', 'sw.js'))


MAIN_BUILD = BuildTarget(
    work_dir=ROOT / '.web-build',
    webroot=ROOT / 'build' / 'web-offline',
    manifest=ROOT / 'build' / '.web-offline-manifest.json',
    shell_dir=WEB_SOURCE,
    offline=True,
    deferred_scripts=(
        ROOT / 'online/web/bridge.js',
        ROOT / 'online/web/app_lan.js',
        ROOT / 'online/web/integrated.js',
    ),
)

BROWSER_MODULES = tuple(ROOT / path for path in (
    'online/adapters/__init__.py',
    'online/adapters/presentation.py',
    'online/adapters/snapshot.py',
    'online/client/integrated.py',
    'online/client/interpolation.py',
    'online/shared/protocol.py',
    'online/shared/world.py',
))


def _python_files(target):
    files = (*SOURCE_FILES, *BROWSER_MODULES)
    return files + (target.entry,) if target.entry else files


def _standard_images():
    return sorted(IMAGE_SOURCE.rglob('*.png'))


def source_manifest(target):
    entries = []
    paths = [*_python_files(target), *target.shell_files, Path(__file__), APP_ICON_SOURCE,
             ROOT / 'requirements.txt', *target.early_scripts, *target.deferred_scripts, *_standard_images(),
             *sorted(path for path in FONT_SOURCE.iterdir() if path.is_file())]
    if target.offline:
        paths.extend(sorted(HOME_ART_SOURCE.glob('*.png')))
    for source in CUTSCENE_SOURCES:
        paths.extend(sorted(path for path in source.iterdir() if path.is_file()))
    for path in paths:
        stat = path.stat()
        entries.append([str(path.relative_to(ROOT)), stat.st_size, stat.st_mtime_ns])
    return {
        'pygbag': PYGBAG_VERSION, 'python': PYBUILD, 'cdn': CDN_COMMIT,
        'pygbag_source': PYGBAG_SOURCE_COMMIT, 'files': entries,
    }


def download(url, target, min_size):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size >= min_size:
        return
    print(f'下载构建资源：{url}')
    request = urllib.request.Request(url, headers={'User-Agent': 'TTgames-web-builder'})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, target.open('wb') as output:
            shutil.copyfileobj(response, output)
    except OSError:
        target.unlink(missing_ok=True)
        curl = shutil.which('curl')
        if not curl:
            raise
        subprocess.run([
            curl, '--fail', '--location', '--silent', '--show-error', '--retry', '3',
            '--retry-all-errors', '--connect-timeout', '15', '--max-time', '300',
            '--output', str(target), url,
        ], check=True)
    if target.stat().st_size < min_size:
        target.unlink(missing_ok=True)
        raise RuntimeError(f'下载文件不完整：{target}')


def _atlas_layout(image, name):
    if name.startswith('anim_enemy_trench_'):
        return max(1, image.width // image.height), 1, 512
    if name == 'anim_boss_shieldfish':
        return 6, 5, 576
    if name == 'anim_boss_ancient_whale':
        return 8, 6, 448
    if name == 'anim_boss_orochi_idle':
        return 6, 4, 624
    if name == 'anim_boss_orochi_split':
        return 4, 3, 384
    if re.fullmatch(r'anim_boss_(lobster|crab|octopus|shark|dragon)_(attack|laser)', name):
        return max(1, image.width // image.height), 1, 512
    return max(1, image.width // image.height), 1, 384


def _resize_atlas(image, columns, rows, max_edge):
    from PIL import Image

    width, height = image.width // columns, image.height // rows
    if max(width, height) <= max_edge:
        return image
    scale = max_edge / max(width, height)
    size = max(1, round(width * scale)), max(1, round(height * scale))
    atlas = Image.new('RGBA', (size[0] * columns, size[1] * rows))
    for row in range(rows):
        for column in range(columns):
            frame = image.crop((column * width, row * height,
                                (column + 1) * width, (row + 1) * height))
            atlas.paste(frame.resize(size, Image.Resampling.LANCZOS),
                        (column * size[0], row * size[1]))
    return atlas


DEFAULT_ASSET_SCALE = 0.75


def prepare_image(path, target_images, hd_images):
    from PIL import Image

    evacuation = path.stem.startswith('evacuation-') or path.stem == 'sortie-flooded'
    ground = path.parent == IMAGE_SOURCE / 'modes/run_gun/ground'
    if evacuation or ground or path.parent == IMAGE_SOURCE / 'modes/run_gun/skin':
        target_images.mkdir(parents=True, exist_ok=True)
        with Image.open(path) as source:
            if evacuation and source.width > 1672:
                size = (1672, round(source.height * 1672 / source.width))
                source.resize(size, Image.Resampling.LANCZOS).save(target_images / path.name)
            elif ground and source.width > (1920 if path.stem.startswith('floor_') else 480):
                source.resize((source.width // 2, source.height // 2), Image.Resampling.NEAREST).save(
                    target_images / path.name)
            else:
                shutil.copy2(path, target_images / path.name)
                return
        # High-detail PNGs remain lossless, while the default browser tier keeps its original footprint.
        hd_images.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, hd_images / path.name)
        return
    background = re.fullmatch(
        r'bg[0-9]+|background|trench-boss-(wide|portrait)|whale-(water|mouth(-closed)?|belly)',
        path.stem)
    atlas = path.stem.startswith('anim_')
    # UI icons are small on both tiers. A single copy also keeps the startup title shared.
    limits = {'enemies': 512, 'players': 512, 'bosses': 1024, 'effects': 768, 'skills': 512,
              'weapons': 384, 'ui': 1280, 'animations': 768}
    category = path.parent.name
    if category != 'effects' and path.is_relative_to(IMAGE_SOURCE):
        root_category = path.relative_to(IMAGE_SOURCE).parts[0]
        if root_category in ('players', 'bosses'):
            category = root_category
    name = path.with_suffix('.jpg').name if background else path.name
    with Image.open(path) as source:
        original = source.convert('RGB' if background else 'RGBA')
        if background:
            max_size = (1600, 2400) if source.height > source.width else (2160, 2160)
        elif atlas:
            columns, rows, edge = _atlas_layout(source, path.stem)
            if path.parent == IMAGE_SOURCE / 'modes/run_gun/enemies':
                edge = 512
        else:
            limit = 512 if (path.name == 'coin.png' or path.stem.startswith('titan_mech')) else limits.get(category)
            max_size = (limit, limit) if limit else source.size

        previous_size = None
        shared_effect = path.is_relative_to(IMAGE_SOURCE / 'effects' / 'skills')
        default_scale = 1 if shared_effect or category in ('ui', 'weapons') else DEFAULT_ASSET_SCALE
        variants = [(target_images, default_scale)]
        if default_scale < 1:
            variants.append((hd_images, 1))
        for directory, scale in variants:
            if atlas:
                image = _resize_atlas(original, columns, rows, round(edge * scale))
            else:
                image = original.copy()
                image.thumbnail(tuple(round(value * scale) for value in max_size), Image.Resampling.LANCZOS)
            if image.size == previous_size:
                continue
            previous_size = image.size
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / name
            if (path.stem == 'anim_boss_shieldfish' or path.stem.startswith('anim_enemy_trench_')
                    or (path.stem.startswith('anim_player') and columns == 4)):
                # Decode just the visible pose on first use, including on the boss entrance frame.
                frames = directory / path.stem
                frames.mkdir(exist_ok=True)
                w, h = image.width // columns, image.height // rows
                for index in range(columns * rows):
                    x, y = index % columns * w, index // columns * h
                    image.crop((x, y, x + w, y + h)).save(frames / f'{index}.png')
            elif background:
                image.save(target, quality=94, subsampling=0, optimize=True)
                if re.fullmatch(r'bg[0-9]+|whale-water', path.stem):
                    # Independent JPEG bands let the browser prepare the next background across frames.
                    bands = directory / (path.stem + '-bands')
                    bands.mkdir(exist_ok=True)
                    (bands / 'size.txt').write_text(f'{image.width} {image.height} 64', encoding='ascii')
                    for y in range(0, image.height, 64):
                        band = image.crop((0, y, image.width, min(y + 64, image.height)))
                        band.save(bands / f'{y}.jpg', quality=94, subsampling=0, optimize=True)
            elif image.size == source.size:
                shutil.copy2(path, target)
            else:
                options = {'icc_profile': source.info['icc_profile']} if 'icc_profile' in source.info else {}
                image.save(target, optimize=True, **options)


def prepare_game_images(staging):
    target_images = staging / 'assets' / 'images'
    hd_images = staging / 'assets' / 'images-hd'
    # Downsample shared originals for browser decoding while keeping sprite alpha lossless.
    for path in _standard_images():
        if path.stem.startswith('ui_'):
            continue  # The web UI does not load these desktop assets.
        category = path.parent.relative_to(IMAGE_SOURCE)
        prepare_image(path, target_images / category, hd_images / category)

    prepare_level_title_images(target_images, hd_images)


def prepare_level_title_images(images, hd_images):
    from PIL import Image
    from game_core.asset_loader import _image_path, level_title_preview_path
    from game_core.config import LEVEL_CONFIGS
    from game_core.game import level_title_assets

    sizes = {}
    for level in range(1, len(LEVEL_CONFIGS) + 1):
        *enemies, boss = level_title_assets(level)
        sizes.update(dict.fromkeys(enemies, 80))
        sizes[boss] = 416
    for name, edge in sizes.items():
        source = _image_path(str(images), name, hd_images.name)
        if source is None:
            continue
        with Image.open(source) as original:
            art = original.convert('RGBA')
            bounds = art.getbbox()
            if not bounds:
                continue
            art = art.crop(bounds)
            art.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            destination = images / level_title_preview_path(name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            art.save(destination, optimize=True)


def prepare_sound_effects(staging):
    from game_core.sounds import _SOUND_BUILDERS, effect_pcm

    directory = staging / 'assets' / 'sounds'
    directory.mkdir(parents=True, exist_ok=True)
    for name in (*_SOUND_BUILDERS, 'kill'):
        (directory / (name + '.pcm')).write_bytes(effect_pcm(name))


def prepare_sources(target):
    staging = target.staging
    # Windows can keep the staging directory open even when its contents can be removed.
    if staging.is_symlink() or staging.is_junction():
        raise RuntimeError(f'构建暂存目录不能是链接：{staging}')
    staging.mkdir(parents=True, exist_ok=True)
    for path in staging.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
    for source in _python_files(target):
        destination = staging / source.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    entry = staging / 'main.py'
    if target.entry:
        shutil.copy2(target.entry, entry)
    else:
        entry.write_text(
            'import asyncio\nimport pygame\nfrom game_core.main import main\nasyncio.run(main())\n',
            encoding='utf-8',
        )
    (staging / 'online' / '__init__.py').touch()
    prepare_game_images(staging)
    prepare_sound_effects(staging)
    if target.offline:
        shutil.copytree(HOME_ART_SOURCE, staging / 'assets' / HOME_ART_SOURCE.name)
    for source in CUTSCENE_SOURCES:
        shutil.copytree(source, staging / 'assets' / source.name)
    font_dir = staging / 'assets' / 'fonts'
    shutil.copytree(FONT_SOURCE, font_dir)
    from fontTools import subset
    # The shared menu labels and browser dialogs draw from the same subset.
    font_sources = (*_python_files(target), *target.early_scripts, *target.deferred_scripts,
                    *target.shell_files, Path(__file__))
    text = ''.join(path.read_text(encoding='utf-8') for path in font_sources)
    text += ''.join(chr(code) for code in range(32, 127))
    options = subset.Options()
    for name, family, _ in FONT_FACES:
        if family != 'TTgames Numbers':
            path = str(font_dir / name)
            with subset.load_font(path, options) as font:
                subsetter = subset.Subsetter(options=options)
                subsetter.populate(text=text)
                subsetter.subset(font)
                subset.save_font(font, path, options)
    template = target.resources / 'default.tmpl'
    download(CDN_RAW_URL + f'{PYGBAG_VERSION}/default.tmpl', template, 10_000)
    shutil.copy2(template, staging / 'default.tmpl')


def build_pygbag(target):
    try:
        import pygbag
    except ImportError as exc:
        raise RuntimeError('缺少网页构建器，请在项目根目录执行 python -m pip install -r requirements.txt') from exc
    if pygbag.VERSION != PYGBAG_VERSION:
        raise RuntimeError(f'需要 pygbag=={PYGBAG_VERSION}，当前是 {pygbag.VERSION}')
    command = [
        sys.executable, '-m', 'pygbag', '--build', '--PYBUILD', PYBUILD,
        '--cdn', CDN_URL, '--template', 'default.tmpl', '--can_close', '1',
        '--icon', 'assets/images/ui/title.png', '--title', '海洋生物入侵', '.',
    ]
    subprocess.run(command, cwd=target.staging, check=True)
    result = target.staging / 'build' / 'web'
    if not (result / 'index.html').is_file():
        raise RuntimeError(f'Pygbag 没有生成预期文件：{result / "index.html"}')
    return result


def package_runtime(target):
    for relative_path in CDN_FILES:
        minimum_size = 1_000_000 if relative_path.endswith(('.wasm', '.data')) else 1
        cached = target.resources / 'cdn' / relative_path
        download(CDN_RAW_URL + relative_path, cached, minimum_size)
        destination = target.webroot / RUNTIME_PATH / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cached, destination)
    cached = target.resources / 'cdn' / PYGBAG_VERSION / 'browserfs.min.js'
    download(PYGBAG_RAW_URL + 'static/browserfs.min.js', cached, 10_000)
    destination = target.webroot / RUNTIME_PATH / PYGBAG_VERSION / 'browserfs.min.js'
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cached, destination)
    runtime = target.webroot / RUNTIME_PATH
    (runtime / PACKAGE_INDEX).write_text(json.dumps({'-CDN-': './', 'pygame': PYGAME_WHEEL}),
                                         encoding='utf-8')
    pyrc = runtime / PYGBAG_VERSION / 'cpythonrc.py'
    source = pyrc.read_text(encoding='utf-8')
    anchor = '        from platform import window, document, ffi'
    if source.count(anchor) != 1:
        raise RuntimeError('Pygbag 本地索引插入点已变更')
    pyrc.write_text(source.replace(anchor, anchor +
        '\n        from urllib.parse import urljoin\n'
        f'        os.environ["PYGPI"] = urljoin(str(window.location.href), "{RUNTIME_PATH}/")'),
        encoding='utf-8')


def package_browser_fonts(target):
    directory = target.webroot / 'fonts'
    directory.mkdir()
    staged = target.staging / 'assets' / 'fonts'
    rules, files = [], []
    for name, family, weight in FONT_FACES:
        source = staged / name
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()[:16]
        filename = f'{source.stem}-{digest}{source.suffix}'
        (directory / filename).write_bytes(data)
        url = f'fonts/{filename}'
        files.append(url)
        rules.append(f'@font-face {{ font-family: "{family}"; font-weight: {weight}; '
                     f'src: url("{url}"); font-display: swap; }}')
    for source in sorted(staged.glob('*-OFL.txt')):
        shutil.copy2(source, directory)
        files.append(f'fonts/{source.name}')
    return ('\n'.join(rules) + '\n').encode(), files


def finalize_webroot(target, pygbag_output, manifest):
    webroot = target.webroot
    style, shell, worker = target.shell_files
    # The browser loads the tarball, so discard the other Pygbag archive before copying.
    for unused_archive in pygbag_output.glob('*.apk'):
        unused_archive.unlink()
    shutil.rmtree(webroot, ignore_errors=True)
    shutil.copytree(pygbag_output, webroot)
    html = (webroot / 'index.html').read_text(encoding='utf-8')
    cdn = f'{RUNTIME_PATH}/{PYGBAG_VERSION}/'
    html = html.replace(CDN_URL, cdn).replace(f'{cdn}/browserfs.min.js', f'{cdn}browserfs.min.js')
    # Fetch and compile pygame while the game archive is downloading; only then invite the first tap.
    html = html.replace('    bundle = "ttgames"', '    from aio import pep0723\n'
                        '    pygame_ready = asyncio.create_task(pep0723.pip_install("pygame"))\n'
                        '    bundle = "ttgames"')
    html = html.replace('    # test/wait user media interaction',
                        '    await pygame_ready\n    import pygame\n'
                        '    if not hasattr(pygame, "init"):\n'
                        '        raise RuntimeError("Local pygame runtime did not load")\n\n'
                        '    # test/wait user media interaction')
    html = html.replace(f'src="{cdn}empty.html"', 'src="about:blank"')
    html = html.replace('data-os="vtx,snd,gui"', 'data-os="snd,gui"')
    html = html.replace('user_canvas : 0,', 'user_canvas : 1,')
    html = html.replace('<html lang="en-us">', '<html lang="zh-CN">')
    html = re.sub(r'<meta name="viewport"[^>]*>', '', html)
    html = html.replace('Loading, please wait ...', '正在加载游戏…')
    html = html.replace('    bundle = "ttgames"',
                        '    platform.window.ttgamesLoadStage(1)\n    bundle = "ttgames"')
    html = html.replace('    # preloader will change',
                        '    platform.window.ttgamesLoadStage(2)\n    # preloader will change')
    html = html.replace('    # test/wait user media interaction',
                        '    platform.window.ttgamesLoadStage(3)\n    # test/wait user media interaction')
    from PIL import Image
    startup_files = []
    startup_art = ''
    if target.offline:
        for variant, bounds in (('landscape', (1280, 720)), ('landscape-wide', (1280, 576)),
                                ('portrait', (640, 1140))):
            with Image.open(HOME_ART_SOURCE / f'{variant}.png') as source:
                art = source.convert('RGB')
                art.thumbnail(bounds, Image.Resampling.LANCZOS)
                with BytesIO() as image:
                    art.save(image, format='JPEG', quality=82, optimize=True)
                    payload = image.getvalue()
            name = f'startup-{hashlib.sha256(payload).hexdigest()[:16]}.jpg'
            (webroot / name).write_bytes(payload)
            startup_files.append(name)
        landscape, wide, portrait = startup_files
        shutil.copyfile(webroot / landscape, webroot / 'launcher-art.jpg')
        startup_art = ('<picture id="ttgames-startup-art">'
                       f'<source media="(min-aspect-ratio: 2/1)" srcset="{wide}">'
                       f'<source media="(orientation: portrait)" srcset="{portrait}">'
                       f'<img src="{landscape}" alt="" fetchpriority="high"></picture>')
    html = html.replace('<div id="infobox">正在加载游戏…</div>',
                        startup_art + '<div id="infobox">正在加载游戏…</div>'
                        '<div id="ttgames-loading"><progress max="100" value="0" aria-label="游戏加载进度（估计）"></progress>'
                        '<div class="loading-details"><span class="loading-status" role="status">正在加载浏览器运行环境</span>'
                        '<span class="loading-percent">约 0%</span></div></div>')

    html = html.replace('platform.document.body.style.background = "#7f7f7f"', 'pass')
    font_css, font_files = package_browser_fonts(target)
    shell_names = {}
    for path in (style, shell):
        payload = path.read_bytes()
        if path == style:
            skin = IMAGE_SOURCE / 'modes/run_gun/skin'
            def evacuation_png(match):
                name = match[1].decode('ascii')
                return b'data:image/png;base64,' + b64encode((skin / f'{name}.png').read_bytes())

            payload = font_css + re.sub(rb'__EVACUATION_PNG_([a-z_]+)__', evacuation_png, payload)
        name = f'{path.stem}-{hashlib.sha256(payload).hexdigest()[:16]}{path.suffix}'
        (webroot / name).write_bytes(payload)
        shell_names[path.suffix] = name
    html = html.replace('</head>',
                        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
                        f'<link rel="stylesheet" href="{shell_names[".css"]}">'
                        f'<script defer src="{shell_names[".js"]}"></script></head>')
    deferred_names = []
    for source in target.deferred_scripts:
        payload = source.read_bytes()
        name = f'{source.stem}-{hashlib.sha256(payload).hexdigest()[:16]}.js'
        (webroot / name).write_bytes(payload)
        deferred_names.append(name)
    html = html.replace('</head>', ''.join(f'<script defer src="{name}"></script>' for name in deferred_names) + '</head>')
    for source in target.early_scripts:
        shutil.copy2(source, webroot / source.name)
    if target.early_scripts:
        html = html.replace('<head>', '<head>' + ''.join(
            f'<script src="{source.name}"></script>' for source in target.early_scripts), 1)
    html = html.replace('</body>', '<canvas id="ttgames-ui" aria-hidden="true"></canvas>'
                        '<div id="ttgames-safe-area" aria-hidden="true"></div>'
                        '<small id="ttgames-version" hidden>Web __BUILD_VERSION__</small>'
                        '<div id="ttgames-offline" role="status"></div>'
                        '<button id="ttgames-fullscreen" type="button" aria-label="进入全屏" title="进入全屏">⛶</button>'
                        '<fieldset id="ttgames-quality" aria-label="画质设置" hidden>'
                        '<label><input type="radio" name="quality" value="1.5">标准 <span></span></label>'
                        '<label><input type="radio" name="quality" value="1.75" checked>默认 <span></span></label>'
                        '<label><input type="radio" name="quality" value="2">高清 <span></span></label>'
                        '</fieldset></body>')
    icon_version = hashlib.sha256(APP_ICON_SOURCE.read_bytes()).hexdigest()[:16]
    favicon = f'favicon-{icon_version}.png'
    touch_icon = f'apple-touch-icon-{icon_version}.png'
    with Image.open(APP_ICON_SOURCE) as icon:
        icon.resize((96, 96), Image.Resampling.LANCZOS).save(webroot / favicon, optimize=True)
        icon.resize((180, 180), Image.Resampling.LANCZOS).save(webroot / touch_icon, optimize=True)
    shutil.copyfile(webroot / favicon, webroot / 'favicon.png')
    html = re.sub(r'<link\s+rel="icon"[^>]*>', '', html)
    html = html.replace('</head>', f'<link rel="icon" type="image/png" href="{favicon}" sizes="96x96">'
                        f'<link rel="apple-touch-icon" href="{touch_icon}" sizes="180x180"></head>')
    remote_resources = [
        token for token in ('src="http://', 'src="https://', 'href="http://', 'href="https://')
        if token in html
    ]
    if remote_resources:
        raise RuntimeError(f'网页入口仍引用外部资源：{remote_resources}')
    archive = webroot / 'ttgames.tar.gz'
    with archive.open('rb') as package:
        digest = hashlib.file_digest(package, 'sha256').hexdigest()[:16]
    archive.rename(webroot / f'ttgames-{digest}.tar.gz')
    html = html.replace('ttgames.tar.gz', f'ttgames-{digest}.tar.gz')
    package_runtime(target)
    for path in (webroot / RUNTIME_PATH).rglob('*'):
        if path.suffix in ('.wasm', '.data', '.js', '.py'):
            path.with_name(path.name + '.gz').write_bytes(gzip.compress(path.read_bytes(), compresslevel=6, mtime=0))
    precache = [
        './', 'favicon.png', favicon, touch_icon, *startup_files, *shell_names.values(), *font_files,
        *deferred_names, f'ttgames-{digest}.tar.gz',
        f'{RUNTIME_PATH}/{PACKAGE_INDEX}', f'{RUNTIME_PATH}/{PYGAME_WHEEL}',
        *(cdn + name for name in ('pythons.js', 'browserfs.min.js', 'cpythonrc.py', 'empty.ogg',
                                  f'cpython{PYBUILD.replace(".", "")}/main.js',
                                  f'cpython{PYBUILD.replace(".", "")}/main.wasm',
                                  f'cpython{PYBUILD.replace(".", "")}/main.data')),
    ]
    sw = worker.read_text(encoding='utf-8')
    built_at = datetime.fromtimestamp(time.time(), timezone(timedelta(hours=8)))
    html = html.replace('__BUILD_VERSION__', built_at.strftime('%Y%m%d%H%M%S'))
    cache_version = hashlib.sha256(html.encode() + sw.encode()).hexdigest()[:16]
    (webroot / 'index.html').write_text(html, encoding='utf-8')
    if target.offline:
        # Older workers intercept only the root and index.html.
        (webroot / 'play.html').write_text(html, encoding='utf-8')
        # Keep this entry outside the worker's navigation fallback so it always opens the server build.
        (webroot / 'latest.html').write_text(html, encoding='utf-8')
    sw = sw.replace('__BUILD_VERSION__', cache_version).replace('__PRECACHE__', json.dumps(precache))
    (webroot / 'sw.js').write_text(sw, encoding='utf-8')
    target.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')


@contextmanager
def _build_lock(work_dir):
    work_dir.mkdir(parents=True, exist_ok=True)
    # All builders open the same persistent file. Closing the descriptor (also
    # on process exit) releases its OS lock; deleting it could split waiters.
    with (work_dir / '.build.lock').open('a+b') as handle:
        handle.seek(0)
        if sys.platform == 'win32':
            import msvcrt
            acquire = partial(msvcrt.locking, handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            acquire = partial(fcntl.flock, handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        waiting = False
        while True:
            try:
                acquire()
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                if not waiting:
                    print(f'正在等待同一目录的网页构建完成：{work_dir}', flush=True)
                    waiting = True
                time.sleep(.25)
        yield


def build_web(target, *, force=False):
    with _build_lock(target.work_dir):
        manifest = source_manifest(target)
        if not force and (target.webroot / 'index.html').is_file() and target.manifest.is_file():
            try:
                cached_manifest = json.loads(target.manifest.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                cached_manifest = None
            if cached_manifest == manifest:
                print('复用已构建的离线网页包。')
                return
        prepare_sources(target)
        output = build_pygbag(target)
        # An interrupted publish must not leave the previous manifest blessing
        # a partially replaced webroot, even on a forced build of the same inputs.
        target.manifest.unlink(missing_ok=True)
        finalize_webroot(target, output, manifest)
