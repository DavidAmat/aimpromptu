"""Tests of the sound chain after a sampled renderer (aitu_backend.sound.effects)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from scipy.signal import butter, sosfilt

from aitu_backend.sound import effects as fx

SR = 44100
EDGES = (125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0)
REAL_ROOM = Path("/mnt/ssd2/aimpromptu/home/sound/rooms/maestro-2011.wav")


def noise(seconds: float, seed: int = 1, sr: int = SR) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_normal((int(seconds * sr), 2)).astype(np.float32) * 0.1


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def peak_dbfs(x: np.ndarray) -> float:
    return 20 * math.log10(float(np.max(np.abs(x))))


# ----------------------------------------------------------------------------------------------
# equalizer


def band_ranges() -> list[tuple[float, float]]:
    """The middle third (in log frequency) of each of the seven bands."""
    lows = (20.0,) + EDGES
    highs = EDGES + (20000.0,)
    out = []
    for lo, hi in zip(lows, highs):
        r = hi / lo
        out.append((lo * r ** (1 / 3), lo * r ** (2 / 3)))
    return out


def test_equalize_band_gains_on_white_noise() -> None:
    x = noise(10.0)
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    spec_in = np.abs(np.fft.rfft(x[:, 0].astype(np.float64))) ** 2
    worst = 0.0
    for gains in ([-6, 0, 3, 0, -3, 6, 9], [9, -9, 0, 6, -6, 0, 3], [3, 3, 3, 3, 3, 3, 3]):
        y = fx.equalize(x, SR, gains)
        assert y.dtype == np.float32 and y.shape == x.shape
        spec_out = np.abs(np.fft.rfft(y[:, 0].astype(np.float64))) ** 2
        for g, (lo, hi) in zip(gains, band_ranges()):
            sel = (freqs >= lo) & (freqs <= hi)
            change = 10 * math.log10(spec_out[sel].sum() / spec_in[sel].sum())
            worst = max(worst, abs(change - g))
    print(f"worst equalizer band error: {worst:.3f} dB")
    assert worst < 0.5


def test_equalize_zero_gains_is_identity() -> None:
    x = noise(1.0)
    y = fx.equalize(x, SR, [0.0] * 7)
    assert y.dtype == np.float32
    assert np.max(np.abs(y - x)) <= 1e-6


def test_equalize_impulse_stays_centred() -> None:
    x = np.zeros((SR, 2), dtype=np.float32)
    x[30000] = 1.0
    y = fx.equalize(x, SR, [-6, 0, 3, 0, -3, 6, 9])
    assert np.argmax(np.abs(y[:, 0])) == 30000
    assert np.argmax(np.abs(y[:, 1])) == 30000


def test_equalize_other_sample_rate_and_bad_gains() -> None:
    x = noise(1.0, sr=48000)
    y = fx.equalize(x, 48000, [3, 0, 0, 0, 0, 0, -3])
    assert y.shape == x.shape
    with pytest.raises(ValueError):
        fx.equalize(x, 48000, [0, 0, 0])


# ----------------------------------------------------------------------------------------------
# rooms


def test_add_room_wet_level_length_and_dry_part() -> None:
    x = noise(3.0, seed=2)
    ir = fx.synthetic_room_ir(SR, 1.0, 10.0, 0.0)
    for wet_db in (-18.0, -6.0, -24.0):
        y = fx.add_room(x, ir, wet_db)
        assert y.dtype == np.float32
        assert y.shape == (len(x) + len(ir) - 1, 2)
        # the dry part is not delayed: before the first wet sample, output == input (the float32 FFT of the wet
        # part leaves noise of about 1e-9 there)
        pre = int(0.010 * SR) - 5
        assert np.allclose(y[:pre], x[:pre], rtol=0, atol=1e-7)
        wet = y[: len(x)].astype(np.float64) - x
        measured = 20 * math.log10(rms(wet) / rms(x))
        assert abs(measured - wet_db) < 0.1


def test_add_room_silent_input() -> None:
    x = np.zeros((1000, 2), dtype=np.float32)
    y = fx.add_room(x, fx.synthetic_room_ir(SR, 0.6, 5.0, 0.0), -18.0)
    assert np.all(y == 0) and not np.isnan(y).any()


def write_test_ir(path: Path, sr: int = 24000) -> None:
    """A mono IR: a loud early FIR (8 ms), then decaying noise."""
    rng = np.random.default_rng(3)
    n = 2 * sr
    t = np.arange(n) / sr
    ir = rng.standard_normal(n) * np.exp(-6.9 * t / 1.2) * 0.1
    ir[: int(0.008 * sr)] *= 20
    sf.write(str(path), ir.astype(np.float32), sr, subtype="FLOAT")


def test_maestro_room_ir_synthetic_file(tmp_path: Path) -> None:
    path = tmp_path / "room.wav"
    write_test_ir(path)
    ir = fx.maestro_room_ir(path, SR)
    assert ir.dtype == np.float32 and ir.ndim == 2 and ir.shape[1] == 2
    assert abs(len(ir) - round((2.0 - 0.010) * SR)) <= 2
    # the early FIR is gone and the cut starts with a fade-in
    assert abs(ir[0, 0]) < 0.01 * np.max(np.abs(ir[:, 0]))
    assert np.max(np.abs(ir[: int(0.002 * SR), 0])) < np.max(np.abs(ir[:, 0]))
    # deterministic, decorrelated but with the same energy
    again = fx.maestro_room_ir(path, SR)
    assert np.array_equal(ir, again)
    left, right = ir[:, 0].astype(np.float64), ir[:, 1].astype(np.float64)
    corr = float(np.dot(left, right) / math.sqrt(np.dot(left, left) * np.dot(right, right)))
    assert abs(corr) < 0.7
    assert abs(10 * math.log10(np.dot(right, right) / np.dot(left, left))) < 0.5
    # other sample rate
    assert abs(len(fx.maestro_room_ir(path, 48000)) - round(1.99 * 48000)) <= 2


@pytest.mark.skipif(not REAL_ROOM.exists(), reason="the learned rooms are not installed")
def test_maestro_room_ir_real_file_smoke() -> None:
    ir = fx.maestro_room_ir(REAL_ROOM, SR)
    assert ir.shape[1] == 2 and abs(len(ir) - round(1.99 * SR)) <= 2
    assert np.isfinite(ir).all() and np.max(np.abs(ir)) > 0


def schroeder_rt60(ir: np.ndarray, sr: int, lo: float, hi: float) -> float:
    """RT60 from the T30 slope (-5 to -35 dB) of the Schroeder curve of a band of the IR."""
    sos = butter(4, [lo, hi], btype="bandpass", fs=sr, output="sos")
    y = sosfilt(sos, ir.astype(np.float64))
    edc = np.cumsum((y**2)[::-1])[::-1]
    db = 10 * np.log10(edc / edc[0])
    i0, i1 = np.argmax(db < -5.0), np.argmax(db < -35.0)
    slope = np.polyfit(np.arange(i0, i1) / sr, db[i0:i1], 1)[0]
    return -60.0 / slope


@pytest.mark.parametrize("rt60", [0.6, 1.0, 2.0])
def test_synthetic_room_ir_decay(rt60: float) -> None:
    ir = fx.synthetic_room_ir(SR, rt60, 10.0, 0.0)
    assert ir.dtype == np.float32 and ir.shape == (round(SR * (0.010 + 1.5 * rt60)), 2)
    for ch in range(2):
        measured = schroeder_rt60(ir[:, ch], SR, 700.0, 1200.0)
        assert abs(measured - rt60) < 0.15 * rt60, (ch, measured)
    # the predelay is silent, the energy is one, the channels differ, the call is deterministic
    assert np.all(ir[: int(0.010 * SR) - 1] == 0)
    assert np.allclose(np.sum(ir.astype(np.float64) ** 2, axis=0), 1.0, atol=1e-4)
    assert not np.array_equal(ir[:, 0], ir[:, 1])
    assert np.array_equal(ir, fx.synthetic_room_ir(SR, rt60, 10.0, 0.0))


def test_synthetic_room_ir_brightness_and_cap() -> None:
    dark = fx.synthetic_room_ir(SR, 1.0, 10.0, -1.0)[:, 0]
    bright = fx.synthetic_room_ir(SR, 1.0, 10.0, 1.0)[:, 0]
    # (the mid band leaks a little into this band, so the measured ratio is far under 1 / 0.375)
    assert schroeder_rt60(bright, SR, 3000.0, 6000.0) > 1.2 * schroeder_rt60(
        dark, SR, 3000.0, 6000.0
    )
    assert len(fx.synthetic_room_ir(SR, 10.0, 10.0, 0.0)) == 4 * SR


# ----------------------------------------------------------------------------------------------
# loudness


@pytest.mark.parametrize("sr", [44100, 48000])
@pytest.mark.parametrize("amplitude_db", [-20.0, -10.0])
def test_loudness_of_a_stereo_sine(sr: int, amplitude_db: float) -> None:
    """BS.1770: a sine of peak A in both channels has a K-weighted mean square of A^2/2 per
    channel (K-weighting gain at 1 kHz is +0.691 dB), so L = -0.691 + 0.691 + 10 log10(2 * A^2 / 2)
    = 20 log10(A): a stereo sine at -20 dBFS peak measures -20 LUFS (as in EBU Tech 3341)."""
    t = np.arange(10 * sr) / sr
    s = (10 ** (amplitude_db / 20) * np.sin(2 * np.pi * 997.0 * t)).astype(np.float32)
    x = np.stack([s, s], axis=1)
    measured = fx.loudness_lufs(x, sr)
    print(f"sine {amplitude_db} dBFS at {sr}: {measured:.3f} LUFS")
    assert abs(measured - amplitude_db) < 0.1
    # one channel only: 3.01 dB less
    mono = np.stack([s, np.zeros_like(s)], axis=1)
    assert abs(fx.loudness_lufs(mono, sr) - (amplitude_db - 3.01)) < 0.1


def test_loudness_gating_and_silence() -> None:
    sr = SR
    t = np.arange(10 * sr) / sr
    s = (0.1 * np.sin(2 * np.pi * 997.0 * t)).astype(np.float32)
    loud = np.stack([s, s], axis=1)
    quiet_tail = np.concatenate([loud, loud * 1e-3], axis=0)  # -60 dB: under the relative gate
    # (the few blocks that straddle the change are louder than the gate, hence a little under)
    assert abs(fx.loudness_lufs(quiet_tail, sr) - fx.loudness_lufs(loud, sr)) < 0.1
    assert fx.loudness_lufs(np.zeros((sr, 2), np.float32), sr) == -math.inf


def test_loudness_matches_pyloudnorm_when_installed() -> None:
    pyln = pytest.importorskip("pyloudnorm")
    x = noise(8.0, seed=5)
    expected = pyln.Meter(SR).integrated_loudness(x.astype(np.float64))
    assert abs(fx.loudness_lufs(x, SR) - expected) < 0.05


def test_normalize_hits_target() -> None:
    x = noise(6.0, seed=6)
    for target in (-18.0, -23.0):
        y = fx.normalize(x, SR, target_lufs=target)
        err = fx.loudness_lufs(y, SR) - target
        print(f"normalize error at {target}: {err:.4f} LU")
        assert abs(err) < 0.2
        assert y.dtype == np.float32 and len(y) == len(x)


def test_normalize_limits_a_loud_transient() -> None:
    x = noise(6.0, seed=7) * 0.1
    x[SR * 3 : SR * 3 + 20] = 1.0  # a 20-sample click, much louder than the body
    x[SR * 4, 1] = -1.0
    for peak in (-1.0, -6.0):
        y = fx.normalize(x, SR, target_lufs=-12.0, peak_dbfs=peak)
        print(f"peak {peak}: {peak_dbfs(y):.4f} dBFS")
        assert peak_dbfs(y) <= peak + 1e-6
        assert not np.isnan(y).any()
    # the limiter does not move the signal: the click is still at the same place
    assert abs(int(np.argmax(np.abs(y[:, 0]))) - (SR * 3 + 10)) <= 12


def test_soft_limit_leaves_quiet_signal_untouched() -> None:
    x = noise(1.0) * 0.5  # peaks below the knee
    assert np.max(np.abs(x)) < 10 ** (-4 / 20)
    assert np.array_equal(fx.soft_limit(x, SR), x)


def test_normalize_silence() -> None:
    y = fx.normalize(np.zeros((SR, 2), np.float32), SR)
    assert y.shape == (SR, 2) and not np.any(y)
    assert fx.normalize(np.zeros((0, 2), np.float32), SR).shape == (0, 2)


# ----------------------------------------------------------------------------------------------
# chain


def test_chain_end_to_end() -> None:
    x = noise(4.0, seed=8)
    ir = fx.synthetic_room_ir(SR, 1.0, 10.0, 0.0)
    y = fx.chain(x, SR, level_db=6.0, eq_db=[-3.5, -3.5, 0, 1.5, 1.5, 3, 6], ir=ir, wet_db=-18.0)
    assert y.dtype == np.float32 and y.shape == (len(x) + len(ir) - 1, 2)
    assert np.isfinite(y).all()
    assert peak_dbfs(y) <= -1.0 + 1e-6
    assert abs(fx.loudness_lufs(y, SR) - (-18.0)) < 0.5
    # without a room the length is unchanged
    dry = fx.chain(x, SR, level_db=0.0, eq_db=[0.0] * 7, ir=None, wet_db=-18.0)
    assert dry.shape == x.shape and dry.dtype == np.float32


# ----------------------------------------------------------------------------------------------
# speed: the pieces and threads give the same answer as the plain computation


def test_convolve_long_equals_one_oaconvolve() -> None:
    from scipy.signal import oaconvolve

    x = noise(12.0, seed=3)
    ir = np.random.default_rng(4).standard_normal((20_000, 2)).astype(np.float32) * 0.01
    got = fx.convolve_long(x, ir)
    want = np.stack(
        [oaconvolve(x[:, c].astype(np.float64), ir[:, c].astype(np.float64)) for c in range(2)],
        axis=1,
    )
    assert got.shape == want.shape and got.dtype == np.float32
    assert np.max(np.abs(got - want)) < 1e-5 * np.max(np.abs(want))
    mono = fx.convolve_long(x, ir[:, 0])  # a mono response is used for both channels
    assert np.allclose(mono[:, 1], mono[:, 0] * 0 + fx.convolve_long(x, ir[:, [0, 0]])[:, 1])


def test_equalizer_fir_equals_the_curve_on_the_fft_of_the_whole() -> None:
    from scipy.fft import irfft, next_fast_len, rfft, rfftfreq

    gains = (12.0, -12.0, 12.0, -12.0, 12.0, -12.0, 12.0)  # the hardest curve the setting allows
    x = noise(15.0, seed=5)
    n_fft = next_fast_len(len(x) + SR)
    h = 10.0 ** (fx.eq_curve_db(rfftfreq(n_fft, 1.0 / SR), gains) / 20.0)
    want = irfft(rfft(x.astype(np.float64), n_fft, axis=0) * h[:, None], n_fft, axis=0)[: len(x)]
    got = fx.equalize(x, SR, gains)
    assert np.max(np.abs(got - want)) < 1e-4 * np.max(np.abs(want))


def test_loudness_in_pieces_equals_the_filter_on_the_whole() -> None:
    from scipy.signal import lfilter

    x = noise(30.0, seed=6) * np.linspace(0.2, 1.5, 30 * SR)[:, None].astype(
        np.float32
    )  # it changes along the way
    b, a = fx._k_weighting(SR)
    y = x.astype(np.float64)
    for i in range(2):
        y = lfilter(b[i], a[i], y, axis=0)
    assert np.allclose(fx._weighted_energy(x, SR), np.sum(y * y, axis=1), rtol=1e-9, atol=1e-14)


def test_the_limiter_touches_only_the_stretches_around_the_peaks() -> None:
    from scipy.ndimage import minimum_filter1d, uniform_filter1d

    x = noise(20.0, seed=7) * 0.3
    for at in (
        3,
        44_100 * 5 + 17,
        44_100 * 5 + 300,
        44_100 * 12,
        len(x) - 2,
    ):  # two peaks close together, one at an edge
        x[at] = 0.99
    y = fx.soft_limit(x, SR, -1.0)
    ceiling = 10.0 ** (-1.0 / 20.0)
    knee = ceiling * 10.0 ** (-fx.KNEE_DB / 20.0)
    peak = np.max(np.abs(x.astype(np.float64)), axis=1)  # the plain way, on the whole signal
    wanted = np.ones_like(peak)
    over = peak > knee
    wanted[over] = (
        knee + (ceiling - knee) * np.tanh((peak[over] - knee) / (ceiling - knee))
    ) / peak[over]
    half = int(round(fx.LIMITER_LOOKAHEAD_MS * 1e-3 * SR))
    wanted = uniform_filter1d(
        minimum_filter1d(wanted, 2 * half + 1, mode="nearest"), 2 * half + 1, mode="nearest"
    )
    want = np.clip(x * wanted[:, None], -ceiling, ceiling).astype(np.float32)
    assert np.array_equal(y, want)
    assert np.array_equal(
        fx.soft_limit(x * 0.1, SR, -1.0), (x * 0.1).astype(np.float32)
    )  # no peak: unchanged
