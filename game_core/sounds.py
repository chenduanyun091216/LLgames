"""
程序化生成音效——无需外部音频文件。
合成器工具包：带限波形 / 滤波噪声 / 音高扫频 / 包络 / 旋律 / 多轨混音。
"""
import array
from collections import OrderedDict
import math, random, struct
import sys
from io import BytesIO
from pathlib import Path
from time import perf_counter
import pygame

from . import config

_sound_cache = {}
_noise = random.Random()
_PACKED_EFFECTS = (Path(__file__).resolve().parent.parent / 'assets' / 'sounds'
                   if sys.platform == 'emscripten' else None)

SAMPLE_RATE = 22050
_MUSIC_CHANNEL = 0
_MENU_MUSIC_RMS = 1559  # 首页曲目的 16 位 PCM 均方根幅度。


def ensure_audio():
    try:
        if pygame.mixer.get_init() is None:
            pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1)
        if pygame.mixer.get_init() is None:
            return False
        pygame.mixer.set_reserved(_MUSIC_CHANNEL + 1)
        return True
    except (pygame.error, AttributeError):
        return False


# ── 合成器基础 ───────────────────────────────────────────────────────────────

def _clamp16(v):
    return int(max(-32767, min(32767, v)))

def _gen_tone(freq0, freq1, duration, wave='sine', vol=0.3, attack=0.003, decay=12.0,
              tremolo=0.0, trem_rate=8.0):
    generator = _tone_steps(freq0, freq1, duration, wave, vol, attack, decay, tremolo, trem_rate)
    try:
        while True:
            next(generator)
    except StopIteration as finished:
        return finished.value


def _tone_steps(freq0, freq1, duration, wave='sine', vol=0.3, attack=0.003, decay=12.0,
                tremolo=0.0, trem_rate=8.0):
    """单音：音高从 freq0 指数扫到 freq1，起音+指数衰减包络。
    wave: sine / triangle / soft(带限方波，柔和) / saw(带限锯齿)"""
    n = int(SAMPLE_RATE * duration)
    if freq0 == freq1 and tremolo == 0.0:
        out = [0] * n
        w = 2.0 * math.pi * freq0 / SAMPLE_RATE
        decay_mul = math.exp(-decay / SAMPLE_RATE)
        attack_n = min(n, int(attack * SAMPLE_RATE)) if attack > 0 else 0
        inv_attack = (1.0 / attack_n) if attack_n > 0 else 0.0
        amp = vol * 32767.0
        sin = math.sin
        asin = math.asin
        env = amp
        phase = 0.0
        need_clamp = vol > 1.0
        if wave == 'sine':
            for i in range(attack_n):
                phase += w
                v = sin(phase) * env * (i * inv_attack)
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
            for i in range(attack_n, n):
                phase += w
                v = sin(phase) * env
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
        elif wave == 'triangle':
            k = 2.0 / math.pi
            for i in range(attack_n):
                phase += w
                v = asin(sin(phase)) * k * env * (i * inv_attack)
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
            for i in range(attack_n, n):
                phase += w
                v = asin(sin(phase)) * k * env
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
        elif wave == 'soft':
            for i in range(attack_n):
                phase += w
                v = (0.7 * sin(phase) + 0.2 * sin(3.0 * phase) + 0.1 * sin(5.0 * phase)) * env * (i * inv_attack)
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
            for i in range(attack_n, n):
                phase += w
                v = (0.7 * sin(phase) + 0.2 * sin(3.0 * phase) + 0.1 * sin(5.0 * phase)) * env
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
        else:  # saw
            for i in range(attack_n):
                phase += w
                v = (0.5 * sin(phase) + 0.25 * sin(2.0 * phase) + 0.12 * sin(3.0 * phase)) * env * (i * inv_attack)
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
            for i in range(attack_n, n):
                phase += w
                v = (0.5 * sin(phase) + 0.25 * sin(2.0 * phase) + 0.12 * sin(3.0 * phase)) * env
                out[i] = _clamp16(v) if need_clamp else int(v)
                env *= decay_mul
                if (i + 1) & 1023 == 0:
                    yield
        return out
    out = []
    phase = 0.0
    ratio = (freq1 / freq0) if freq0 > 0 else 1.0
    for i in range(n):
        t = i / SAMPLE_RATE
        frac = i / max(1, n - 1)
        f = freq0 * (ratio ** frac)
        phase += 2 * math.pi * f / SAMPLE_RATE
        p = phase % (2 * math.pi)
        if wave == 'sine':
            v = math.sin(p)
        elif wave == 'triangle':
            v = math.asin(math.sin(p)) * (2 / math.pi)
        elif wave == 'soft':
            v = 0.7 * math.sin(p) + 0.2 * math.sin(3 * p) + 0.1 * math.sin(5 * p)
        else:  # saw
            v = 0.5 * math.sin(p) + 0.25 * math.sin(2 * p) + 0.12 * math.sin(3 * p)
        env = min(t / attack, 1.0) if attack > 0 else 1.0
        env *= math.exp(-t * decay)
        if tremolo > 0:
            env *= 1.0 - tremolo * (0.5 + 0.5 * math.sin(2 * math.pi * trem_rate * t))
        out.append(_clamp16(v * vol * env * 32767))
        if (i + 1) % 1024 == 0:
            yield
    return out

def _gen_fnoise(duration, vol=0.3, lp=0.3, attack=0.002, decay=10.0):
    """一阶低通滤波噪声：lp 越小越低沉柔和，越大越明亮。"""
    n = int(SAMPLE_RATE * duration)
    out = []
    prev = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        raw = _noise.uniform(-1, 1)
        prev = prev * (1 - lp) + raw * lp
        env = min(t / attack, 1.0) if attack > 0 else 1.0
        env *= math.exp(-t * decay)
        out.append(_clamp16(prev * vol * env * 32767))
    return out

def _melody(notes, wave='sine', vol=0.22, decay=8.0, attack=0.005):
    """notes: [(freq, dur), ...] 依次拼接成旋律。"""
    out = []
    for freq, dur in notes:
        out.extend(_gen_tone(freq, freq, dur, wave, vol, attack, decay))
    return out

def _mix_layers(layers):
    """layers: [(samples, offset_sec, gain), ...] 多轨混音并防削波。"""
    total = 0
    for samples, off, _g in layers:
        total = max(total, int(off * SAMPLE_RATE) + len(samples))
    out = [0] * total
    for samples, off, g in layers:
        base = int(off * SAMPLE_RATE)
        for i, s in enumerate(samples):
            out[base + i] += int(s * g)
    return [_clamp16(v) for v in out]

def _pack(samples):
    return struct.pack(f'<{len(samples)}h', *samples)


def _sound_from_pcm(pcm):
    if pygame.mixer.get_init() == (SAMPLE_RATE, -16, 1):
        return pygame.mixer.Sound(buffer=pcm)
    # Raw buffers inherit the device format. Give SDL the source format so it
    # can convert the sample rate and channels in native code.
    # Pygbag's minimal Python runtime omits the wave module. This is the
    # standard 44-byte RIFF header for uncompressed signed 16-bit mono.
    header = (b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt '
              + struct.pack('<IHHIIHH', 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16)
              + b'data' + struct.pack('<I', len(pcm)))
    if sys.platform == 'emscripten':
        # Web SDL accepts filenames and raw buffers, but not Python file-like
        # objects. /tmp is the page's in-memory filesystem.
        scratch = Path('/tmp/ttgames-mixer.wav')
        scratch.write_bytes(header + pcm)
        try:
            return pygame.mixer.Sound(str(scratch))
        finally:
            scratch.unlink()
    return pygame.mixer.Sound(file=BytesIO(header + pcm))


# ── 武器音效 ─────────────────────────────────────────────────────────────────

def _snd_shoot_pistol():
    """手枪：清脆短促的'啪'，快速下滑音 + 轻点击。"""
    return _mix_layers([
        (_gen_tone(950, 380, 0.065, 'soft', 0.42, attack=0.001, decay=32), 0.0, 1.0),
        (_gen_fnoise(0.02, 0.12, lp=0.5, decay=70), 0.0, 1.0),
    ])

def _snd_shoot_rifle():
    """步枪：有力的'砰'，中频冲击 + 低频体感 + 点击。"""
    return _mix_layers([
        (_gen_tone(520, 170, 0.085, 'soft', 0.32, attack=0.001, decay=24), 0.0, 1.0),
        (_gen_tone(150, 65, 0.08, 'sine', 0.26, attack=0.001, decay=22), 0.0, 1.0),
        (_gen_fnoise(0.03, 0.11, lp=0.45, decay=50), 0.0, 1.0),
    ])

def _snd_shoot_shotgun():
    """散弹枪：低沉宽厚的'轰'，深低频 + 宽噪声爆发。"""
    return _mix_layers([
        (_gen_tone(105, 42, 0.18, 'sine', 0.44, attack=0.001, decay=11), 0.0, 1.0),
        (_gen_tone(280, 110, 0.10, 'soft', 0.20, attack=0.001, decay=18), 0.0, 1.0),
        (_gen_fnoise(0.13, 0.24, lp=0.32, decay=16), 0.0, 1.0),
    ])

def _snd_shoot_sniper():
    """狙击枪：尖锐枪栓爆响 + 深沉尾音，有分量感。"""
    return _mix_layers([
        (_gen_fnoise(0.045, 0.22, lp=0.6, decay=32), 0.0, 1.0),
        (_gen_tone(130, 38, 0.30, 'sine', 0.42, attack=0.001, decay=8), 0.0, 1.0),
        (_gen_fnoise(0.22, 0.07, lp=0.18, decay=6), 0.02, 1.0),
    ])


# ── 战斗反馈 ─────────────────────────────────────────────────────────────────

def _snd_hit():
    """命中：短促有力的打击感——高频瞬态起音 + 中低频'砰'体感 + 噪声碎裂（播放频繁，音量克制）。"""
    return _mix_layers([
        (_gen_tone(920, 430, 0.035, 'soft', 0.27, attack=0.001, decay=42), 0.0, 1.0),
        (_gen_tone(235, 85, 0.074, 'triangle', 0.29, attack=0.001, decay=30), 0.0, 1.0),
        (_gen_fnoise(0.02, 0.07, lp=0.35, decay=60), 0.0, 1.0),
    ])

def _snd_boss_hit():
    return _mix_layers([
        (_gen_tone(175, 65, 0.10, 'triangle', 0.26, attack=0.001, decay=32), 0.0, 1.0),
        (_gen_tone(1180, 510, 0.035, 'sine', 0.15, attack=0.001, decay=48), 0.0, 1.0),
        (_gen_fnoise(0.025, 0.08, lp=0.4, decay=55), 0.0, 1.0),
    ])


def _snd_niu_shield_hit():
    return _mix_layers([
        (_gen_fnoise(0.025, 0.13, lp=0.45, decay=65), 0.0, 1.0),
        (_gen_tone(1240, 1170, 0.105, 'triangle', 0.21, attack=0.001, decay=26), 0.0, 1.0),
        (_gen_tone(710, 670, 0.13, 'sine', 0.15, attack=0.001, decay=21), 0.0, 1.0),
    ])

def _snd_niu_axe_impact():
    return _mix_layers([
        (_gen_tone(145, 38, 0.28, 'sine', 0.54, attack=0.001, decay=11), 0.0, 1.0),
        (_gen_fnoise(0.19, 0.32, lp=0.40, decay=18), 0.0, 1.0),
        (_gen_tone(680, 160, 0.08, 'triangle', 0.24, attack=0.001, decay=35), 0.0, 1.0),
    ])

def _snd_player_hit():
    return _mix_layers([
        (_gen_fnoise(0.09, 0.38, lp=0.55, decay=32), 0.0, 1.0),
        (_gen_tone(185, 58, 0.24, 'triangle', 0.58, attack=0.001, decay=15), 0.0, 1.0),
    ])

def _gen_kill_wav(duration=0.32, vol=0.34):
    """击败音效：低频下坠'砰'体感 + 柔和碎裂噪声 + 中频泛音尾韵。"""
    n_samples = int(SAMPLE_RATE * duration)
    samples = []
    prev_noise = 0.0
    for i in range(n_samples):
        t = i / SAMPLE_RATE
        f = 45 + 170 * math.exp(-t * 8.5)
        thump = math.sin(2 * math.pi * f * t) * math.exp(-t * 9.0)
        raw = _noise.uniform(-1, 1)
        prev_noise = prev_noise * 0.72 + raw * 0.28
        noise = prev_noise * math.exp(-t * 38.0) * 0.30
        crack = math.sin(2 * math.pi * (260 * math.exp(-t * 10.0) + 90) * t) * math.exp(-t * 16.0) * 0.22
        v = thump * 0.95 + noise + crack
        env = min(t * 250.0, 1.0) * min((duration - t) * 14.0, 1.0)
        s = int(max(-32767, min(32767, v * vol * env * 32767)))
        samples.append(s)
    return _pack(samples)


# ── 经济 / 界面 ─────────────────────────────────────────────────────────────

def _snd_coin():
    """金币：经典两音'叮-叮'，明亮愉悦。"""
    return _mix_layers([
        (_melody([(988, 0.055), (1319, 0.10)], 'sine', 0.26, decay=11), 0.0, 1.0),
        (_melody([(1976, 0.055), (2638, 0.10)], 'sine', 0.08, decay=11), 0.0, 1.0),
    ])

def _snd_buy():
    """购买：收银机'咔-叮'，轻快满足。"""
    return _mix_layers([
        (_gen_fnoise(0.03, 0.07, lp=0.7, decay=45), 0.0, 1.0),
        (_melody([(660, 0.06), (880, 0.12)], 'triangle', 0.24, decay=10), 0.02, 1.0),
    ])

def _snd_error():
    """错误：两声低柔的'嘟'，提示但不烦躁。"""
    return _melody([(155, 0.07), (115, 0.11)], 'triangle', 0.18, decay=13)


# ── 游戏流程 ─────────────────────────────────────────────────────────────────

def _snd_level_up():
    """过关：上行琶音 C-E-G-C，明亮庆祝感。"""
    return _mix_layers([
        (_melody([(523, 0.10), (659, 0.10), (784, 0.10), (1047, 0.22)], 'sine', 0.28, decay=7), 0.0, 1.0),
        (_melody([(1047, 0.10), (1319, 0.10), (1568, 0.10), (2093, 0.22)], 'sine', 0.08, decay=7), 0.0, 1.0),
    ])

def _snd_game_over():
    """失败：缓慢下行的忧伤旋律 A-F-D-A，余音渐弱。"""
    return _mix_layers([
        (_melody([(440, 0.28), (349, 0.28), (294, 0.28), (220, 0.45)], 'sine', 0.22, decay=3.5), 0.0, 1.0),
        (_melody([(220, 0.28), (175, 0.28), (147, 0.28), (110, 0.45)], 'sine', 0.09, decay=3.5), 0.0, 1.0),
    ])

def _snd_boss_appear():
    """Boss登场：深沉隆隆声渐强 + 黑暗上行 + 结尾重锤。"""
    return _mix_layers([
        (_gen_tone(46, 46, 0.95, 'sine', 0.36, attack=0.35, decay=2.2), 0.0, 1.0),
        (_gen_tone(58, 190, 0.75, 'saw', 0.14, attack=0.45, decay=2.5), 0.0, 1.0),
        (_gen_tone(90, 38, 0.22, 'sine', 0.40, attack=0.001, decay=13), 0.72, 1.0),
        (_gen_fnoise(0.10, 0.16, lp=0.3, decay=18), 0.72, 1.0),
    ])


# ── 技能音效 ─────────────────────────────────────────────────────────────────

def _snd_fire_cast():
    """火焰技能：温暖的呼啸上升 + 低频燃烧感。"""
    return _mix_layers([
        (_gen_fnoise(0.26, 0.26, lp=0.30, attack=0.07, decay=7), 0.0, 1.0),
        (_gen_tone(170, 430, 0.20, 'soft', 0.17, attack=0.02, decay=9), 0.0, 1.0),
        (_gen_tone(72, 60, 0.25, 'sine', 0.18, attack=0.01, decay=8), 0.0, 1.0),
    ])

def _snd_ice_cast():
    """冰霜技能：晶莹风铃音 + 寒冷 shimmer。"""
    return _mix_layers([
        (_melody([(1568, 0.07), (2093, 0.08), (1319, 0.13)], 'sine', 0.18, decay=10), 0.0, 1.0),
        (_gen_fnoise(0.16, 0.07, lp=0.7, decay=14), 0.0, 1.0),
        (_gen_fnoise(0.20, 0.12, lp=0.18, attack=0.03, decay=8), 0.0, 1.0),
    ])

def _snd_water_cast():
    """水系技能：上升的气泡音 + 轻柔水流。"""
    return _mix_layers([
        (_melody([(380, 0.06), (520, 0.06), (700, 0.10)], 'sine', 0.22, decay=18), 0.0, 1.0),
        (_gen_fnoise(0.22, 0.08, lp=0.22, attack=0.04, decay=9), 0.0, 1.0),
    ])

def _snd_grenade():
    """榴弹发射：沉闷的'嘭'抛出感。"""
    return _mix_layers([
        (_gen_tone(220, 85, 0.11, 'soft', 0.38, attack=0.001, decay=17), 0.0, 1.0),
        (_gen_fnoise(0.05, 0.12, lp=0.35, decay=30), 0.0, 1.0),
    ])

def _snd_lightning():
    """闪电链：电光'噼啪'，快速下滑啾声 + 电火花香。"""
    return _mix_layers([
        (_gen_tone(2600, 280, 0.11, 'soft', 0.22, attack=0.001, decay=19), 0.0, 1.0),
        (_gen_fnoise(0.09, 0.13, lp=0.55, decay=26), 0.0, 1.0),
        (_gen_tone(130, 60, 0.08, 'sine', 0.16, attack=0.001, decay=20), 0.0, 1.0),
    ])

def _snd_orochi_thunder():
    """Sharp lightning followed by a low rolling thunderclap."""
    return _mix_layers([
        (_snd_lightning(), 0.0, 0.8),
        (_gen_fnoise(0.52, 0.45, lp=0.12, attack=0.025, decay=4.5), 0.03, 1.0),
        (_gen_tone(92, 39, 0.46, 'sine', 0.32, attack=0.02, decay=5), 0.06, 1.0),
    ])


def _snd_storm():
    """磁暴：低频电磁呼啸 + 脉冲震颤 + 高频能量嗡鸣。"""
    return _mix_layers([
        (_gen_fnoise(0.55, 0.26, lp=0.22, attack=0.18, decay=3.5), 0.0, 1.0),
        (_gen_tone(68, 55, 0.55, 'sine', 0.26, attack=0.10, decay=3.5, tremolo=0.55, trem_rate=7), 0.0, 1.0),
        (_gen_tone(320, 480, 0.48, 'triangle', 0.09, attack=0.14, decay=4.0, tremolo=0.4, trem_rate=14), 0.04, 1.0),
    ])


def _snd_storm_blast():
    """磁暴爆发：EMP 低音冲击 + 高压电弧炸裂。"""
    return _mix_layers([
        (_gen_tone(190, 34, 0.42, 'sine', 0.36, attack=0.004, decay=6.0), 0.0, 1.0),
        (_gen_fnoise(0.28, 0.24, lp=0.55, attack=0.002, decay=11.0), 0.0, 1.0),
        (_gen_tone(920, 160, 0.22, 'saw', 0.14, attack=0.003, decay=12.0, tremolo=0.5, trem_rate=32), 0.0, 1.0),
    ])

def _snd_laser():
    """辐射激光：科幻光束'咻'，下行啁啾 + 能量嗡鸣。"""
    return _mix_layers([
        (_gen_tone(1500, 380, 0.20, 'saw', 0.22, attack=0.005, decay=6, tremolo=0.3, trem_rate=30), 0.0, 1.0),
        (_gen_tone(220, 220, 0.24, 'sine', 0.12, attack=0.005, decay=7), 0.0, 1.0),
        (_gen_fnoise(0.03, 0.12, lp=0.6, decay=40), 0.0, 1.0),
    ])

def _snd_laser_hit():
    """激光灼烧命中：短促的'嘶'电击声，适合高频重复播放。"""
    return _mix_layers([
        (_gen_fnoise(0.07, 0.13, lp=0.5, decay=30), 0.0, 1.0),
        (_gen_tone(1700, 420, 0.07, 'saw', 0.10, attack=0.001, decay=28), 0.0, 1.0),
        (_gen_tone(240, 120, 0.05, 'sine', 0.08, attack=0.001, decay=30), 0.0, 1.0),
    ])

def _snd_dart_cast():
    """飞镖释放：金属旋转呼啸，上行动机 + 高速颤音（旋转感）。"""
    return _mix_layers([
        (_gen_fnoise(0.28, 0.15, lp=0.45, attack=0.03, decay=9), 0.0, 1.0),
        (_gen_tone(700, 1500, 0.22, 'triangle', 0.13, attack=0.01, decay=8, tremolo=0.45, trem_rate=18), 0.0, 1.0),
        (_gen_tone(1400, 2800, 0.18, 'sine', 0.05, attack=0.01, decay=9, tremolo=0.45, trem_rate=18), 0.0, 1.0),
    ])

def _snd_dart_burst():
    """飞镖炸开：金属爆裂 + 低频冲击。"""
    return _mix_layers([
        (_gen_fnoise(0.22, 0.24, lp=0.42, decay=15), 0.0, 1.0),
        (_gen_tone(135, 45, 0.22, 'sine', 0.32, attack=0.001, decay=10), 0.0, 1.0),
        (_gen_tone(950, 260, 0.12, 'soft', 0.15, attack=0.001, decay=20), 0.0, 1.0),
    ])


_SOUND_BUILDERS = {
    'evac_alarm': lambda: _melody([(458, .12), (612, .16), (458, .15)], 'triangle', .31, decay=4),
    'evac_wave': lambda: _melody([(338, .14), (253, .19)], 'saw', .2, decay=8),
    'evac_warning': lambda: _gen_tone(180, 550, .28, 'triangle', .25, attack=.055, decay=3),
    'evac_boss_phase': lambda: _gen_tone(115, 360, .48, 'soft', .34, attack=.05, decay=3),
    'evac_enemy_shot': lambda: _gen_tone(300, 103, .095, 'soft', .19, decay=21),
    'evac_ricochet': lambda: _gen_tone(2380, 940, .075, 'triangle', .15, decay=32),
    'evac_shield_block': _snd_niu_shield_hit,
    'evac_shield_break': lambda: _mix_layers([(_gen_fnoise(.10, .37, lp=.74, decay=24), 0, 1),
                                              (_gen_tone(380, 110, .13, 'triangle', .31, decay=20), 0, 1),
                                              (_gen_tone(1430, 640, .14, 'sine', .22, decay=21), .035, 1)]),
    'evac_mortar_impact': _snd_niu_axe_impact,
    'evac_cargo': _snd_coin,
    'evac_objective': _snd_level_up,
    'evac_rocket': lambda: _mix_layers([(_gen_fnoise(.16, .33, lp=.35, decay=18), 0, 1),
                                       (_gen_tone(174, 64, .18, 'soft', .36, decay=14), 0, 1)]),
    'evac_blast': lambda: _mix_layers([(_gen_fnoise(.28, .46, lp=.24, decay=12), 0, 1),
                                      (_gen_tone(125, 37, .31, 'soft', .54, decay=11), 0, 1)]),
    'evac_canister_blast': lambda: _mix_layers([
        (_gen_fnoise(.09, .58, lp=.62, decay=26), 0.0, 1.0),
        (_gen_tone(112, 26, .58, 'soft', .72, attack=.002, decay=6.5), 0.0, 1.0),
        (_gen_fnoise(.52, .64, lp=.28, attack=.004, decay=7.5), 0.015, 1.0),
        (_gen_fnoise(.64, .34, lp=.14, attack=.05, decay=4.5), 0.07, 1.0),
    ]),
    'evac_airstrike_arrival': lambda: _mix_layers([
        (_gen_fnoise(.62, .21, lp=.13, attack=.18, decay=3), 0, 1),
        (_gen_tone(168, 84, .58, 'soft', .21, attack=.16, decay=4, tremolo=.22, trem_rate=22), 0, 1),
    ]),
    'evac_airstrike_impact': lambda: _mix_layers([
        (_gen_fnoise(.10, .28, lp=.58, decay=24), 0, 1),
        (_gen_tone(119, 38, .36, 'soft', .50, decay=9), 0, 1),
        (_gen_fnoise(.38, .34, lp=.18, decay=7), .018, 1),
    ]),
    'evac_boss_down': lambda: _mix_layers([(_gen_fnoise(.57, .55, lp=.27, decay=8), 0, 1),
                                          (_gen_tone(101, 33, .7, 'soft', .55, decay=6), 0, 1),
                                          (_gen_tone(72, 38, .32, 'triangle', .36, decay=8), .17, 1)]),
    'courier_flow': lambda: _gen_fnoise(1.8, 0.1, lp=.06, attack=.15, decay=.9),
    'courier_power': lambda: _gen_tone(150, 380, .18, 'soft', .18),
    'courier_leak': lambda: _gen_tone(920, 690, .35, 'soft', .22),
    'courier_latch': lambda: _gen_tone(520, 220, .12, 'triangle', .23),
    'whale_call': lambda: _gen_tone(148, 46, 1.35, 'soft', .36, attack=.15, decay=2.3),
    'courier_whale': lambda: _gen_tone(230, 95, .61, 'sine', .24),
    'courier_deliver': _snd_level_up,
    'courier_impact': _snd_player_hit,
    'courier_cargo': _snd_error,
    'shoot_pistol': _snd_shoot_pistol,
    'shoot_rifle': _snd_shoot_rifle,
    'shoot_shotgun': _snd_shoot_shotgun,
    'shoot_sniper': _snd_shoot_sniper,
    'hit': _snd_hit,
    'boss_hit': _snd_boss_hit,
    'niu_shield_hit': _snd_niu_shield_hit,
    'niu_axe_impact': _snd_niu_axe_impact,
    'player_hit': _snd_player_hit,
    'coin': _snd_coin,
    'buy': _snd_buy,
    'error': _snd_error,
    'level_up': _snd_level_up,
    'game_over': _snd_game_over,
    'boss_appear': _snd_boss_appear,
    'fire_cast': _snd_fire_cast,
    'ice_cast': _snd_ice_cast,
    'water_cast': _snd_water_cast,
    'grenade': _snd_grenade,
    'lightning': _snd_lightning,
    'orochi_thunder': _snd_orochi_thunder,
    'storm': _snd_storm,
    'storm_blast': _snd_storm_blast,
    'laser': _snd_laser,
    'laser_hit': _snd_laser_hit,
    'dart_cast': _snd_dart_cast,
    'dart_burst': _snd_dart_burst,
}


def effect_pcm(key):
    _noise.seed(key)
    if key == 'kill':
        return _gen_kill_wav()
    return _pack(_SOUND_BUILDERS[key]())


def make_sound(key):
    if not pygame.mixer.get_init():
        # SDL sounds cached before the mixer shut down cannot be played here.
        _sound_cache.clear()
    elif key in _sound_cache:
        return _sound_cache[key]
    if not ensure_audio():
        return None
    try:
        if key == 'kill' or key in _SOUND_BUILDERS:
            buf = ((_PACKED_EFFECTS / (key + '.pcm')).read_bytes()
                   if _PACKED_EFFECTS is not None else effect_pcm(key))
        else:
            buf = _pack(_gen_tone(400, 300, 0.1, 'soft', 0.2))
        snd = _sound_from_pcm(buf)
    except (pygame.error, AttributeError):
        return None
    _sound_cache[key] = snd
    return snd


def play_sound(key):
    snd = make_sound(key)
    if snd:
        snd.play()


# ── 背景音乐：程序化循环乐曲生成 ─────────────────────────────────────────────

# Seconds per eighth note, bass roots (MIDI), lead timbre and an eight-step motif.
# Motif pitches are semitones above the current bass root; None leaves space.
_MUSIC_THEMES = (
    (0.282, (45, 41, 48, 43), 'sine', (24, None, 31, None, 36, 31, None, 27)),   # 菜单
    (0.240, (48, 45, 41, 43), 'triangle', (24, 28, 31, None, 33, 31, 28, None)), # 温柔浅滩
    (0.226, (45, 48, 41, 43), 'sine', (31, None, 27, 24, None, 34, None, 31)),   # 迷失城堡
    (0.177, (50, 50, 46, 48), 'soft', (24, 24, None, 31, 27, None, 34, 31)),    # 海底激战
    (0.202, (43, 47, 48, 45), 'triangle', (None, 31, 36, 40, None, 36, 33, 31)), # 珊瑚礁岛
    (0.255, (43, 39, 46, 41), 'triangle', (31, None, None, 34, 27, None, 26, None)), # 沉船迷航
    (0.268, (40, 41, 36, 35), 'sine', (24, None, 25, None, 31, None, None, 27)), # 黑暗森林
    (0.152, (40, 40, 43, 41), 'saw', (24, 24, 31, None, 30, 27, 24, None)),      # 死亡火山
    (0.189, (49, 45, 52, 47), 'soft', (36, None, 31, 38, 33, None, 40, 31)),     # 粽子星球
)

_pending_music = None
_requested_music = None
_next_campaign_music = None
_music_cache = OrderedDict()
_MUSIC_CACHE_LIMIT = 12
_MENU_TRACK = (0, False, False, 0)
_music_volume = 1.0
_music_volume_percent = 80
_MUSIC_TRACK_GAIN = 0.72


def _cache_music_pcm(builder, track, pcm):
    key = (builder, track)
    _music_cache[key] = pcm
    _music_cache.move_to_end(key)
    while len(_music_cache) > _MUSIC_CACHE_LIMIT:
        for oldest in _music_cache:
            if oldest[1] != _MENU_TRACK:
                del _music_cache[oldest]
                break
        else:
            _music_cache.popitem(last=False)


def music_pending():
    return _pending_music is not None


def music_volume_percent():
    return _music_volume_percent


def _music_sound_volume():
    return _MUSIC_TRACK_GAIN * _music_volume_percent / 100


def set_music_volume_percent(percent):
    global _music_volume_percent
    _music_volume_percent = max(0, min(100, percent))
    if pygame.mixer.get_init():
        sound = pygame.mixer.Channel(_MUSIC_CHANNEL).get_sound()
        if sound is not None:
            sound.set_volume(_music_sound_volume())


def set_music_volume(volume):
    global _music_volume
    _music_volume = volume
    if pygame.mixer.get_init():
        pygame.mixer.Channel(_MUSIC_CHANNEL).set_volume(volume)


def stop_music(fade_ms=0):
    global _pending_music, _requested_music, _next_campaign_music, _music_volume
    _pending_music = _requested_music = _next_campaign_music = None
    _music_volume = 1.0
    if pygame.mixer.get_init():
        channel = pygame.mixer.Channel(_MUSIC_CHANNEL)
        if fade_ms:
            channel.fadeout(fade_ms)
        else:
            channel.stop()


def start_music(level=0, boss=False, infinite=False, variant=0):
    """Activate a prepared track, or queue its remaining synthesis."""
    global _pending_music, _requested_music, _next_campaign_music
    track = (level, boss, infinite, variant)
    if track == _requested_music:
        return
    builder = _music_pcm
    prepared = _music_cache.get((builder, track))
    if prepared is not None:
        _music_cache.move_to_end((builder, track))
    elif _next_campaign_music is not None and _next_campaign_music[0] == track:
        prepared = _next_campaign_music[1]
    previous = _requested_music
    _requested_music = track
    _next_campaign_music = None
    next_level = level + int(boss)
    if not infinite and 1 <= level <= next_level <= len(config.LEVEL_CONFIGS):
        next_track = (next_level, not boss, False, 0)
        cached_next = _music_cache.get((builder, next_track))
        _next_campaign_music = (next_track, cached_next if cached_next is not None else builder(*next_track))
    if isinstance(prepared, bytes):
        _pending_music = None
        _play_music_pcm(prepared)
    else:
        if previous is not None and pygame.mixer.get_init():
            pygame.mixer.Channel(_MUSIC_CHANNEL).stop()
        _pending_music = prepared if prepared is not None else builder(*track)


def advance_music(budget=0.004):
    """Use the frame budget for the requested track, then the next campaign cue."""
    global _pending_music, _next_campaign_music
    deadline = perf_counter() + budget
    if _pending_music is not None:
        pcm = _advance_music_pcm(_pending_music, deadline)
        if pcm is None:
            return
        _pending_music = None
        if _requested_music is not None:
            _cache_music_pcm(_music_pcm, _requested_music, pcm)
        _play_music_pcm(pcm)
    if _next_campaign_music is not None:
        track, work = _next_campaign_music
        if not isinstance(work, bytes):
            pcm = _advance_music_pcm(work, deadline)
            if pcm is not None:
                _cache_music_pcm(_music_pcm, track, pcm)
                _next_campaign_music = (track, pcm)


def _advance_music_pcm(work, deadline):
    try:
        while perf_counter() < deadline:
            next(work)
    except StopIteration as finished:
        return finished.value


def _play_music_pcm(pcm):
    global _requested_music
    if not ensure_audio():
        _requested_music = None
        return
    try:
        # Preserve the original soundtrack's tempo and pitch at each mixer format.
        snd = pygame.mixer.Sound(buffer=pcm)
        snd.set_volume(_music_sound_volume())
        channel = pygame.mixer.Channel(_MUSIC_CHANNEL)
        # SDL captures the channel volume when the fade-in starts.
        channel.stop()
        channel.set_volume(_music_volume)
        channel.play(snd, loops=-1, fade_ms=30)
    except (pygame.error, AttributeError):
        _requested_music = None


def _music_note(cache, midi, seconds, wave, volume, attack, decay):
    key = (midi, seconds, wave, volume, attack, decay)
    if key in cache:
        return cache[key]
    freq = 440 * 2 ** ((midi - 69) / 12)
    samples = yield from _tone_steps(freq, freq, seconds, wave, volume, attack=attack, decay=decay)
    release = min(len(samples), SAMPLE_RATE // 160)
    for i in range(release):
        samples[-1 - i] = int(samples[-1 - i] * i / release)
    cache[key] = samples
    return samples


def _music_pcm(level, boss, infinite, variant):
    if level == 11:
        tempo, roots, wave, motif = (0.244, (37, 35, 32, 40), 'soft',
                                     (24, None, 30, None, 25, None, 28, 23))
    else:
        track = 11 if level == 12 else level
        tempo, roots, wave, motif = _MUSIC_THEMES[max(0, track) % len(_MUSIC_THEMES)]
    if boss:
        tempo *= 0.82
    if infinite:
        tempo *= 0.94
    if variant % 2:
        roots = (roots[0], roots[3], roots[2], roots[1])
    step_len = int(SAMPLE_RATE * tempo)
    note_cache = {}
    bass_cache = {}
    step_cache = {}
    step_keys = []
    energy = 0
    peak_sample = 0
    total_samples = 0
    bass_steps = (0, 2, 4, 6) if boss else (0, 4)
    bass_mul = 2 if boss else 4
    bass_wave = 'soft' if boss else 'sine'
    bass_decay = 4 if boss else 2.2
    for bar in range(8):
        root = roots[bar % len(roots)]
        bass = bass_cache.get(root)
        if bass is None:
            bass = []
            for step in bass_steps:
                pitch = root + (7 if step == 6 else 0)
                note = yield from _music_note(note_cache, pitch, tempo * bass_mul,
                                              bass_wave, 0.105, 0.006, bass_decay)
                bass.extend(note[:step_len * bass_mul])
            bass_cache[root] = bass
        for step, interval in enumerate(motif):
            lead_pitch = None if interval is None else root + interval + (12 if bar >= 4 and step in (2, 5) else 0)
            skey = (root, step, lead_pitch)
            cached = step_cache.get(skey)
            if cached is None:
                offset = step * step_len
                if lead_pitch is None:
                    mixed = bass[offset:offset + step_len]
                else:
                    lead = yield from _music_note(note_cache, lead_pitch, tempo, wave, 0.105, 0.008, 4.5)
                    mixed = []
                    base_slice = bass[offset:offset + step_len]
                    for start in range(0, min(len(base_slice), len(lead)), 1024):
                        end = start + 1024
                        mixed.extend(b + m for b, m in zip(base_slice[start:end], lead[start:end]))
                        yield
                chunk_energy = 0
                chunk_peak = 0
                for start in range(0, len(mixed), 1024):
                    for sample in mixed[start:start + 1024]:
                        chunk_energy += sample * sample
                        mag = -sample if sample < 0 else sample
                        if mag > chunk_peak:
                            chunk_peak = mag
                    yield
                cached = (mixed, chunk_energy, chunk_peak)
                step_cache[skey] = cached
            step_keys.append(skey)
            energy += cached[1]
            if cached[2] > peak_sample:
                peak_sample = cached[2]
            total_samples += len(cached[0])
    gain = (_MENU_MUSIC_RMS / math.sqrt(energy / total_samples)) if energy else 1.0
    unit_gain = abs(gain - 1.0) < 1e-4
    needs_clamp = peak_sample * gain > 32767
    scaled_cache = {}
    pcm = bytearray()
    for skey in step_keys:
        chunk_bytes = scaled_cache.get(skey)
        if chunk_bytes is None:
            mixed = step_cache[skey][0]
            if unit_gain:
                arr = array.array('h', mixed)
                yield
            else:
                arr = array.array('h')
                for start in range(0, len(mixed), 1024):
                    block = mixed[start:start + 1024]
                    if needs_clamp:
                        arr.extend(
                            32767 if (v := int(sample * gain)) > 32767 else (-32767 if v < -32767 else v)
                            for sample in block
                        )
                    else:
                        arr.extend(int(sample * gain) for sample in block)
                    yield
            chunk_bytes = arr.tobytes()
            scaled_cache[skey] = chunk_bytes
        pcm.extend(chunk_bytes)
    # Integer subdivision can trim a sample from the last bass note.
    pcm[-2:] = b'\0\0'
    return bytes(pcm)
