"""The sound chain that runs after a sampled piano renderer.

The order is fixed: level -> 7-band equalizer -> room -> loudness normalization with a soft
limiter. Everything is plain numpy/scipy, deterministic, and works on float32 arrays of shape
``(n, 2)`` (stereo) at any sample rate ``sr``.

Ported from the research code ``ddsp_eq.py`` (smooth zero-phase equalizer) and ``atlas_env.py``
(synthetic three-band room, wet level set by measurement). Nothing in this module moves the
signal in time: the equalizer is zero phase, the dry part of the room is never delayed and the
limiter looks ahead and behind symmetrically, so the cursor of the app stays in time.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.fft import irfft, next_fast_len, rfft, rfftfreq
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, lfilter, oaconvolve, resample_poly, sosfilt

# Equalizer: the bands are split at these frequencies, the gain curve goes through each band at its
# geometric centre (the two outer bands use 88.4 Hz and 5.7 kHz).
EQ_EDGES_HZ = (125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0)
EQ_CENTRES_HZ = (88.4, 176.8, 353.6, 707.1, 1414.2, 2828.4, 5656.9)

# Synthetic room: three bands, fixed seeds (one per channel, so the two channels are decorrelated).
ROOM_BANDS_HZ = ((80.0, 400.0), (400.0, 2000.0), (2000.0, 8000.0))
ROOM_SEED = 20261215
ROOM_MAX_S = 4.0
LOW_RATIO = 1.25  # RT60 of the low band, relative to the mid band
HIGH_RATIO = 0.75  # RT60 of the high band at brightness 0

# Learned rooms: the right channel is the left one through a Schroeder all-pass (delay 0.37 ms).
DECORRELATION_DELAY_MS = 0.37
DECORRELATION_GAIN = 0.5

# Loudness (ITU-R BS.1770-4).
BLOCK_S = 0.4
BLOCK_STEP_S = 0.1
ABSOLUTE_GATE_LUFS = -70.0
RELATIVE_GATE_LU = -10.0

# Soft limiter.
KNEE_DB = 3.0
LIMITER_LOOKAHEAD_MS = 5.0


def _check_stereo(x: np.ndarray, name: str = "x") -> None:
    if x.ndim != 2 or x.shape[1] != 2:
        raise ValueError(f"{name} must have shape (n, 2), got {x.shape}")


def _rms(x: np.ndarray) -> float:
    """RMS over the whole array (all channels)."""
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if x.size else 0.0


# ----------------------------------------------------------------------------------------------
# level


def gain(x: np.ndarray, db: float) -> np.ndarray:
    """Multiply the signal by ``db`` decibels (float32 in, float32 out)."""
    return (x * (10.0 ** (db / 20.0))).astype(np.float32)


# ----------------------------------------------------------------------------------------------
# equalizer


def eq_curve_db(freqs_hz: np.ndarray, gains_db: Sequence[float]) -> np.ndarray:
    """Gain in dB at each frequency: smooth-step interpolation in log frequency through the seven
    band gains placed at the band centres, constant below the first and above the last centre."""
    x = np.log2(np.maximum(np.asarray(freqs_hz, dtype=np.float64), 1.0))
    c = np.log2(np.asarray(EQ_CENTRES_HZ))
    g = np.asarray(gains_db, dtype=np.float64)
    i = np.clip(np.searchsorted(c, x, side="right") - 1, 0, len(c) - 2)
    t = np.clip((x - c[i]) / (c[i + 1] - c[i]), 0.0, 1.0)
    s = t * t * (3.0 - 2.0 * t)
    return g[i] + s * (g[i + 1] - g[i])


def equalize(x: np.ndarray, sr: int, gains_db: Sequence[float]) -> np.ndarray:
    """Zero-phase 7-band equalizer.

    ``gains_db`` has seven values: below 125 Hz, 125-250, 250-500, 500-1k, 1k-2k, 2k-4k and above
    4k. The curve multiplies the FFT of the whole signal (padded by one second), so nothing moves
    in time. All-zero gains return the input unchanged.
    """
    _check_stereo(x)
    g = np.asarray(gains_db, dtype=np.float64)
    if g.shape != (7,):
        raise ValueError(f"gains_db needs 7 values, got {g.shape}")
    if not np.any(g) or len(x) == 0:
        return x.astype(np.float32, copy=True)
    n = len(x)
    n_fft = next_fast_len(n + int(sr))
    spectrum = rfft(x.astype(np.float64), n_fft, axis=0)
    h = 10.0 ** (eq_curve_db(rfftfreq(n_fft, 1.0 / sr), g) / 20.0)
    return irfft(spectrum * h[:, None], n_fft, axis=0)[:n].astype(np.float32)


# ----------------------------------------------------------------------------------------------
# rooms


def _fade_in(m: int, n_fade: int) -> np.ndarray:
    """A raised-cosine ramp from 0 to 1 over ``n_fade`` samples, then ones, ``m`` samples long."""
    w = np.ones(m)
    k = min(n_fade, m)
    if k > 0:
        w[:k] = 0.5 - 0.5 * np.cos(np.pi * (np.arange(k) + 0.5) / k)
    return w


def _decorrelated_pair(left: np.ndarray, sr: int) -> np.ndarray:
    """Stereo (m, 2) from a mono IR: the left channel is the IR itself, the right channel the same
    IR through a Schroeder all-pass (delay 0.37 ms, gain 0.5): flat magnitude, different phase.
    Deterministic; the right channel is cut to the length of the left one."""
    d = max(1, int(round(DECORRELATION_DELAY_MS * 1e-3 * sr)))
    b = np.zeros(d + 1)
    a = np.zeros(d + 1)
    b[0], b[d] = -DECORRELATION_GAIN, 1.0
    a[0], a[d] = 1.0, -DECORRELATION_GAIN
    right = lfilter(b, a, left)
    return np.stack([left, right], axis=1).astype(np.float32)


def maestro_room_ir(path: Path, sr: int, skip_ms: float = 10.0) -> np.ndarray:
    """A learned room IR as a stereo (m, 2) float32 array at ``sr``.

    The file is a mono float WAV (24 kHz, 2 s). The part before ``skip_ms`` is dropped (the first
    8 ms are an early FIR that is colour, not room), a 2 ms fade-in smooths the cut, and the rest
    is resampled to ``sr``. The two channels are made slightly different with a fixed all-pass on
    the right one (see ``_decorrelated_pair``).
    """
    data, file_sr = sf.read(str(path), dtype="float64", always_2d=True)
    ir = data[:, 0]
    start = int(round(skip_ms * 1e-3 * file_sr))
    ir = ir[start:]
    if len(ir) == 0:
        raise ValueError(f"{path}: the IR is shorter than skip_ms={skip_ms}")
    ir = ir * _fade_in(len(ir), int(round(2e-3 * file_sr)))
    if int(sr) != int(file_sr):
        g = math.gcd(int(sr), int(file_sr))
        ir = resample_poly(ir, int(sr) // g, int(file_sr) // g)
    return _decorrelated_pair(ir, sr)


def _band_noise(rng: np.random.Generator, n: int, sr: int, lo: float, hi: float) -> np.ndarray:
    """Band-limited white noise of unit RMS (order-3 Butterworth band-pass)."""
    hi = min(hi, 0.45 * sr)
    sos = butter(3, [lo, hi], btype="bandpass", fs=sr, output="sos")
    x = sosfilt(sos, rng.standard_normal(2 * n))[n:]  # drop the start of the filter
    return x / np.sqrt(np.mean(x**2))


def synthetic_room_ir(sr: int, rt60_s: float, predelay_ms: float, brightness: float) -> np.ndarray:
    """A synthetic three-band room as a stereo (m, 2) float32 array of unit energy per channel.

    Bands: 80-400 Hz, 400 Hz-2 kHz, 2-8 kHz, each exponentially decaying noise (-60 dB at its own
    RT60), all at the same RMS before the decay. ``rt60_s`` is the RT60 of the middle band; the low
    band is 1.25 times that. The high band is 0.75 times at ``brightness`` 0 (the research default:
    1.25 / 1.0 / 0.75 s for 1 s); +1 makes it as slow as the mid band (ratio 1.0); -1 halves the
    default (ratio 0.375). Values in between are linear, values outside are clipped. The left and
    right channels use different fixed seeds, so they are decorrelated. The length is the predelay
    plus 1.5 * ``rt60_s``, at most 4 s.
    """
    b = float(np.clip(brightness, -1.0, 1.0))
    high_ratio = HIGH_RATIO + 0.25 * b if b >= 0 else HIGH_RATIO * (1.0 + 0.5 * b)
    rt60 = (LOW_RATIO * rt60_s, rt60_s, high_ratio * rt60_s)
    predelay = int(round(predelay_ms * 1e-3 * sr))
    length = min(int(round(sr * (predelay_ms * 1e-3 + 1.5 * rt60_s))), int(ROOM_MAX_S * sr))
    n = max(length - predelay, 1)
    t = np.arange(n) / sr
    out = np.zeros((predelay + n, 2))
    for ch in range(2):
        rng = np.random.default_rng(ROOM_SEED + ch)
        ir = np.zeros(n)
        for (lo, hi), rt in zip(ROOM_BANDS_HZ, rt60):
            ir += _band_noise(rng, n, sr, lo, hi) * np.exp(-np.log(1000.0) * t / rt)
        out[predelay:, ch] = ir / math.sqrt(np.sum(ir**2))
    return out[:length].astype(np.float32)


def add_room(x: np.ndarray, ir: np.ndarray, wet_db: float) -> np.ndarray:
    """Dry plus wet, with the wet level set by measurement.

    The wet part is ``x`` convolved with ``ir`` per channel, and it is scaled so that its RMS over
    the length of the input (both channels) is ``wet_db`` dB re the RMS of the dry signal. The tail
    is kept: the output has ``len(x) + len(ir) - 1`` samples. The dry part is not delayed. A silent
    input gives silence (no division by zero).
    """
    _check_stereo(x)
    ir = np.asarray(ir, dtype=np.float64)
    if ir.ndim == 1:
        ir = ir[:, None]
    n, m = len(x), len(ir)
    out = np.zeros((n + m - 1, 2), dtype=np.float64)
    out[:n] = x
    if n == 0 or m == 0:
        return out.astype(np.float32)
    wet = oaconvolve(x.astype(np.float64), ir, axes=0)
    wet_rms = _rms(wet[:n])
    if wet_rms > 0.0:
        wet *= _rms(x) * 10.0 ** (wet_db / 20.0) / wet_rms
        out += wet
    return out.astype(np.float32)


# ----------------------------------------------------------------------------------------------
# loudness


def _k_weighting(sr: int) -> tuple[np.ndarray, np.ndarray]:
    """The two biquads of the K-weighting of ITU-R BS.1770-4 (high shelf, then high-pass) for any
    sample rate, from the analogue prototypes by the bilinear transform. Returns ``(b1, a1)`` and
    ``(b2, a2)`` stacked as ``(2, 3)`` arrays."""
    # Stage 1: the high shelf of the head (+4 dB above about 2 kHz).
    g, q, fc = 3.999843853973347, 0.7071752369554196, 1681.9744509555319
    k = math.tan(math.pi * fc / sr)
    vh = 10.0 ** (g / 20.0)
    vb = vh**0.4996667741545416
    a0 = 1.0 + k / q + k * k
    b1 = np.array([vh + vb * k / q + k * k, 2.0 * (k * k - vh), vh - vb * k / q + k * k]) / a0
    a1 = np.array([1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0])
    # Stage 2: the RLB high-pass (about 38 Hz).
    q2, fc2 = 0.5003270373238773, 38.13547087602444
    k = math.tan(math.pi * fc2 / sr)
    a0 = 1.0 + k / q2 + k * k
    b2 = np.array([1.0, -2.0, 1.0])
    a2 = np.array([1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q2 + k * k) / a0])
    return np.stack([b1, b2]), np.stack([a1, a2])


def loudness_lufs(x: np.ndarray, sr: int) -> float:
    """Integrated loudness in LUFS by ITU-R BS.1770-4: K-weighting, 400 ms blocks with 75 %
    overlap, absolute gate at -70 LUFS and relative gate 10 LU under the gated mean. Both channels
    have weight 1. Returns ``-inf`` for silence. A signal shorter than one block counts as one
    block."""
    _check_stereo(x)
    b, a = _k_weighting(int(sr))
    y = x.astype(np.float64)
    for i in range(2):
        y = lfilter(b[i], a[i], y, axis=0)
    n = len(y)
    if n == 0:
        return -math.inf
    block = min(int(round(BLOCK_S * sr)), n)
    step = max(1, int(round(BLOCK_STEP_S * sr)))
    starts = np.arange(0, n - block + 1, step)
    csum = np.vstack([np.zeros((1, 2)), np.cumsum(y * y, axis=0)])
    z = ((csum[starts + block] - csum[starts]) / block).sum(axis=1)  # channel weights are 1
    with np.errstate(divide="ignore"):
        loud = -0.691 + 10.0 * np.log10(z)
    keep = loud > ABSOLUTE_GATE_LUFS
    if not keep.any():
        return -math.inf
    relative = -0.691 + 10.0 * math.log10(float(z[keep].mean())) + RELATIVE_GATE_LU
    keep &= loud > relative
    if not keep.any():
        return -math.inf
    return float(-0.691 + 10.0 * math.log10(float(z[keep].mean())))


def soft_limit(x: np.ndarray, sr: int, peak_dbfs: float = -1.0) -> np.ndarray:
    """Keep every sample at or under ``peak_dbfs`` with a smooth knee.

    The curve is linear up to 3 dB under the ceiling and then bends toward the ceiling like a tanh
    (same slope at the knee, never reaches it). The gain it asks for (the same for both channels,
    from the larger absolute value) is applied with a look-ahead: a centred minimum over 5 ms each
    side followed by a centred moving average of the same width, so the gain never exceeds what
    each sample needs and the signal does not move in time.
    """
    ceiling = 10.0 ** (peak_dbfs / 20.0)
    knee = ceiling * 10.0 ** (-KNEE_DB / 20.0)
    peak = np.max(np.abs(x.astype(np.float64)), axis=1)
    over = peak > knee
    wanted = np.ones_like(peak)
    p = peak[over]
    wanted[over] = (knee + (ceiling - knee) * np.tanh((p - knee) / (ceiling - knee))) / p
    if over.any():
        half = max(1, int(round(LIMITER_LOOKAHEAD_MS * 1e-3 * sr)))
        wanted = minimum_filter1d(wanted, 2 * half + 1, mode="nearest")
        wanted = uniform_filter1d(wanted, 2 * half + 1, mode="nearest")
    y = x * wanted[:, None]
    return np.clip(y, -ceiling, ceiling).astype(np.float32)


def normalize(
    x: np.ndarray, sr: int, target_lufs: float = -18.0, peak_dbfs: float = -1.0
) -> np.ndarray:
    """Gain to ``target_lufs`` (integrated), then the soft limiter at ``peak_dbfs``. Silent input
    returns silence."""
    _check_stereo(x)
    loud = loudness_lufs(x, sr)
    if not math.isfinite(loud):
        return np.zeros_like(x, dtype=np.float32)
    return soft_limit(gain(x, target_lufs - loud), sr, peak_dbfs)


# ----------------------------------------------------------------------------------------------
# the chain


def chain(
    x: np.ndarray,
    sr: int,
    *,
    level_db: float,
    eq_db: Sequence[float],
    ir: np.ndarray | None,
    wet_db: float,
    target_lufs: float = -18.0,
    peak_dbfs: float = -1.0,
) -> np.ndarray:
    """Level -> equalizer -> room (skipped when ``ir`` is None) -> normalization. float32 (n', 2);
    n' is ``len(x)`` without a room, ``len(x) + len(ir) - 1`` with one."""
    y = gain(x, level_db)
    y = equalize(y, sr, eq_db)
    if ir is not None:
        y = add_room(y, ir, wet_db)
    return normalize(y, sr, target_lufs, peak_dbfs)
