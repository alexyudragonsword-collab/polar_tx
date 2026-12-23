# Vendored from pll_simulator@59c3adf: src/pllsim/core/noise.py
# Adapted-copy policy: see src/polartx/vendor/__init__.py
"""Noise source PSD models and output noise budgeting.

Every source exposes .psd(f) in its native unit^2/Hz; the architecture supplies
the noise transfer function (NTF, a FreqResponse) that converts it to output
phase, forming a NoisePath.  output_psd() then produces the per-source
breakdown in rad^2/Hz (double-sideband, see core.jitter for the convention).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .freqresp import FreqResponse
from .jitter import sphi_from_ldbc

KB = 1.380649e-23
TWO_PI = 2.0 * np.pi
T0 = 290.0


@dataclass
class NoiseSource:
    """Base class: white PSD of `level` unit^2/Hz."""

    name: str
    unit: str = "rad^2/Hz"
    level: float = 0.0

    def psd(self, f: np.ndarray) -> np.ndarray:
        return np.full(np.asarray(f).shape, self.level)


@dataclass
class FlickerFloorPhase(NoiseSource):
    """Phase noise with a flat floor and a close-in rise below a corner.

    S_phi(f) = floor * (1 + (fc/f)^(slope/10))   [rad^2/Hz, DSB]

    ``slope`` is the rise below the corner in dB/decade: 10 is flicker
    (1/f) and the default; a crystal oscillator inside its resonator
    bandwidth is 20 to 30.  Whatever the slope, the source reads 3.01 dB
    over its floor at ``fc`` -- the corner is where the two asymptotes
    cross, so changing the slope pivots the spectrum about that point.

    Construct from a spot L(f) in dBc/Hz via from_spot().
    """

    fc: float = 0.0      # corner [Hz]
    slope: float = 10.0  # rise below the corner [dB/dec]

    @classmethod
    def from_spot(cls, name: str, l_floor_dbchz: float, fc: float = 0.0,
                  slope: float = 10.0) -> FlickerFloorPhase:
        return cls(name=name, unit="rad^2/Hz", level=float(sphi_from_ldbc(l_floor_dbchz)),
                   fc=fc, slope=slope)

    def psd(self, f: np.ndarray) -> np.ndarray:
        f = np.asarray(f, dtype=float)
        if self.slope == 10.0:
            # the expression every published number came from, kept as it
            # was.  (fc/f) ** 1.0 gave the same bits here (numpy 2, glibc,
            # 200k offsets); the branch is so that this does not rest on
            # the libm of the Android and Windows builds doing the same
            return self.level * (1.0 + self.fc / f)
        return self.level * (1.0 + (self.fc / f) ** (self.slope / 10.0))


@dataclass
class LeesonOscillator(NoiseSource):
    """Oscillator phase noise: 1/f^3 + 1/f^2 + floor.

    S_phi(f) = k2/f^2 * (1 + f_1f3/f) + floor   [rad^2/Hz DSB]

    Built from a spot phase noise L(f_spot) dominated by the 1/f^2 region.
    """

    k2: float = 0.0        # rad^2*Hz  (S_phi = k2/f^2 in the 20 dB/dec region)
    f_1f3: float = 0.0     # 1/f^3 corner [Hz]
    floor: float = 0.0     # rad^2/Hz

    @classmethod
    def from_spot(cls, name: str, l_dbchz: float, f_offset: float,
                  f_1f3: float = 0.0, floor_dbchz: float = -170.0) -> LeesonOscillator:
        """Spot L at f_offset assumed on the 1/f^2 asymptote."""
        s_spot = float(sphi_from_ldbc(l_dbchz))
        k2 = s_spot * f_offset**2
        return cls(name=name, unit="rad^2/Hz", k2=k2, f_1f3=f_1f3,
                   floor=float(sphi_from_ldbc(floor_dbchz)))

    def psd(self, f: np.ndarray) -> np.ndarray:
        f = np.asarray(f, dtype=float)
        return self.k2 / f**2 * (1.0 + self.f_1f3 / f) + self.floor


@dataclass
class CurrentNoise(NoiseSource):
    """Current noise: thermal floor + flicker.  S_i(f) = i2 * (1 + fc/f)  [A^2/Hz].

    `duty` scales the PSD for sources active only a fraction of the period
    (e.g. charge-pump on-time): effective S = duty * S_on.

    Convention warning: this models a source that runs CONTINUOUSLY at a
    reduced duty cycle.  A gated source that injects one charge packet per
    reference cycle is a *sampled* sequence and carries an extra factor of 2
    from aliasing into [0, fs/2] — use SampledChargeNoise for that, or the
    result lands 3 dB below what the time domain injects.
    """

    i2: float = 0.0
    fc: float = 0.0
    duty: float = 1.0

    def psd(self, f: np.ndarray) -> np.ndarray:
        f = np.asarray(f, dtype=float)
        return self.duty * self.i2 * (1.0 + self.fc / f)


@dataclass
class SampledChargeNoise(NoiseSource):
    """One charge packet per cycle from a current gated for `tau` seconds.

    Per-cycle charge variance is i2*tau, and a sampled sequence aliases into
    [0, fs/2], so the one-sided PSD is S_q = 2*i2*tau/fs  [C^2/Hz] — the same
    factor 2 SampledKTC carries, and the reason this is a separate class from
    CurrentNoise rather than another `duty` value.

    Pair it with a rad/C transfer, i.e. 1/(A*gm*tau) for a sampling PD.
    """

    i2: float = 0.0        # current noise density while gated [A^2/Hz]
    tau: float = 0.0       # gate width [s]
    fs: float = 100e6      # sampling (reference) rate [Hz]

    def psd(self, f: np.ndarray) -> np.ndarray:
        return np.full(np.asarray(f).shape, 2.0 * self.i2 * self.tau / self.fs)


@dataclass
class ResistorNoise(NoiseSource):
    """Thermal voltage noise of resistance r_ohm: 4kTR [V^2/Hz]."""

    r_ohm: float = 0.0
    temp_k: float = T0

    def psd(self, f: np.ndarray) -> np.ndarray:
        return np.full(np.asarray(f).shape, 4.0 * KB * self.temp_k * self.r_ohm)


@dataclass
class SampledKTC(NoiseSource):
    """Sampled kT/C noise, aliased into [0, fs/2]:  S_v = 2kT/(C*fs)  [V^2/Hz]."""

    c_farad: float = 1e-12
    fs: float = 100e6
    temp_k: float = T0

    def psd(self, f: np.ndarray) -> np.ndarray:
        return np.full(np.asarray(f).shape, 2.0 * KB * self.temp_k / (self.c_farad * self.fs))


@dataclass
class QuantizationPhase(NoiseSource):
    """Flat quantization noise.

    Total power q^2/12 spread uniformly over the Nyquist band [0, fs/2] on our
    one-sided frequency grid: S = (q^2/12)/(fs/2) = q^2/(6*fs), so that
    ∫ S df over [0, fs/2] = q^2/12.
    """

    q: float = 0.0   # quantization step in the native unit (rad or s)
    fs: float = 100e6

    def psd(self, f: np.ndarray) -> np.ndarray:
        return np.full(np.asarray(f).shape, self.q**2 / (6.0 * self.fs))


@dataclass
class ShapedQuantization(NoiseSource):
    """Noise-shaped quantization: S(f) = q^2/(6*fs) * |2 sin(pi f/fs)|^(2m)."""

    q: float = 0.0
    fs: float = 100e6
    order: int = 1   # shaping order m

    def psd(self, f: np.ndarray) -> np.ndarray:
        f = np.asarray(f, dtype=float)
        return self.q**2 / (6.0 * self.fs) * np.abs(2.0 * np.sin(np.pi * f / self.fs)) ** (2 * self.order)


#: Smallest |sin(pi f/fs)| and smallest folded offset (as a fraction of fs)
#: the sampled-sequence spectra are evaluated at.  They are infinite at the
#: multiples of fs -- the images of DC -- and every use multiplies them by a
#: hold that is zero there, so the product is finite and the limit is zero;
#: the clamp is what keeps inf * 0 from being nan on a grid that contains
#: fs itself (100 MHz on the default grid of a 100 MHz loop).
_FOLD_FLOOR = 1e-12


def fold_offset(f: np.ndarray, fs: float) -> np.ndarray:
    """Distance from ``f`` to the nearest multiple of ``fs`` [Hz], > 0.

    A sequence sampled at ``fs`` has one spectrum, repeated: what it holds
    at 0.7 fs is what it holds at 0.3 fs.  A source that describes such a
    sequence has to be read at the folded offset, or beyond fs/2 it returns
    the analogue source's own value at an offset the sequence cannot tell
    from another.
    """
    f = np.asarray(f, dtype=float)
    return np.maximum(np.abs(f - np.round(f / fs) * fs), _FOLD_FLOOR * fs)


@dataclass
class Folded(NoiseSource):
    """A source as the sequence sampled at ``fs`` holds it: periodic in fs.

    Inside fs/2 it is the source itself.  It does not add the source's own
    content from beyond fs/2 -- the time domain synthesizes these sequences
    from the PSD up to fs/2 and nothing else, and this is that sequence.
    """

    inner: NoiseSource | None = None
    fs: float = 100e6

    def psd(self, f: np.ndarray) -> np.ndarray:
        assert self.inner is not None
        return self.inner.psd(fold_offset(f, self.fs))


@dataclass
class SampledOscillator(NoiseSource):
    """A free-running oscillator's phase, read once per ``fs`` period.

    S(f) = k2/f'^2 (1 + f_1f3/f') / sinc^2(f'/fs) + floor,   f' = fold(f)

    The random walk does not stop at fs/2: sampling folds all of it down,
    and for white FM the sum over the images is exact,
    sum_k k2/(f - k fs)^2 = k2 (pi/fs)^2 / sin^2(pi f/fs) = k2/(f^2 sinc^2).
    At fs/4 that is 0.9 dB over the Leeson line, at 0.45 fs 3.1 dB.  This is
    what the engines' per-cycle random walk has always produced
    (core.colored.OscPhaseNoiseGen); the linear models compared it with the
    Leeson line itself.

    Two things are the time domain's choices rather than physics, and are
    kept so that the two domains describe one thing.  The 1/f^3 part gets
    the same 1/sinc^2 (its increments are synthesized at fs and summed); the
    exact sum over its images differs, by under 1 dB of a term that is
    f_1f3/f below the white FM where the two part.  The floor is not folded
    at all: the engine draws it with variance floor * fs/2, which is the
    floor in one band of width fs/2.  A white floor has no bandwidth of its
    own to say how many bands a real sampler would fold.
    """

    osc: LeesonOscillator | None = None
    fs: float = 100e6

    def psd(self, f: np.ndarray) -> np.ndarray:
        assert self.osc is not None
        ff = fold_offset(f, self.fs)
        walk = self.osc.k2 / ff**2 * (1.0 + self.osc.f_1f3 / ff)
        return walk / np.sinc(ff / self.fs) ** 2 + self.osc.floor


#: Images summed explicitly on each side by HeldOscillatorImages; the rest is
#: an integral.  The flicker sum converges as 1/k^3, so 32 leaves 1e-7.
_N_IMAGES = 32


@dataclass
class HeldOscillatorImages(NoiseSource):
    """The oscillator's walk at every other multiple of ``fs``, as a held
    correction returns it at f.

    A loop that samples the oscillator at ``fs`` and holds its frequency
    correction for a period cannot tell the walk at f from the walk at
    f - k fs: it corrects for all of them, and the part that was not at f
    comes out at f as new noise.  This is

        hold^2 * sum_{k != 0} walk(|f - k fs|),      hold = sinc^2(f/fs)

    per unit |H|^2 -- pair it with the closed-loop transfer H.  The hold is
    inside because the sum is infinite at every multiple of fs and the hold
    is zero there; the product is finite and is evaluated as such.

    White FM has the closed form sinc^2 (1 - sinc^2) k2/f^2.  Inside a loop's
    bandwidth it is a white floor, k2 pi^2 / (3 fs^2) = 3.3 times the walk
    at fs: what the sampler folded to DC and |H| = 1 passed on.  The phase
    at the sampling instants does not show it -- there it cancels against
    the walk it came from -- so this is a term the output has and a
    reference-rate record does not.  It is small where the loop is slow and
    the largest oscillator term in band where the loop is fast (0.8 dB at
    fs/100 for unity gain at fs/7, measured on a stepped loop).

    The 1/f^3 part is summed over its real images and comes to almost
    nothing.  It is deliberately not ``SampledOscillator`` less the Leeson
    line: the engine's sampled flicker is the line over sinc^2, which is not
    a sum of images, and read as one it is a 1/f term in band.  The floor
    has no images here for the reason given there.
    """

    osc: LeesonOscillator | None = None
    fs: float = 100e6

    def psd(self, f: np.ndarray) -> np.ndarray:
        assert self.osc is not None
        f = np.asarray(f, dtype=float)
        x = f / self.fs
        s2 = np.sinc(x) ** 2
        img = s2 * (1.0 - s2) * self.osc.k2 / f**2
        if self.osc.f_1f3 > 0.0:
            # distance to each image in units of fs, clamped: the one image
            # that f sits on is infinite and the hold beside it is zero
            a3 = np.zeros_like(x)
            for k in range(1, _N_IMAGES + 1):
                a3 += (np.maximum(np.abs(x - k), _FOLD_FLOOR) ** -3
                       + np.maximum(np.abs(x + k), _FOLD_FLOOR) ** -3)
            # the rest, as the integral from the midpoint past the last term
            edge = _N_IMAGES + 0.5
            a3 += 0.5 * (np.maximum(edge - x, 1.0) ** -2 + (edge + x) ** -2)
            img = img + s2**2 * self.osc.k2 * self.osc.f_1f3 / self.fs**3 * a3
        return np.maximum(img, 0.0)


@dataclass
class DcoQuantPhase(NoiseSource):
    """DCO frequency-quantization noise, as phase at the update instants.

    The tuning word is quantized once per ``fs`` period and held, so the
    frequency error is a sequence
        S_df(f) = kdco^2/(6*fs) * |2 sin(pi f/fs)|^(2*order)   [Hz^2/Hz]
    (order=0: plain quantization; order=m: m-th order dithered at fs) and
    the phase it has accumulated at each update is its running sum:
        S_phi(f) = S_df(f) * (2 pi/fs)^2 / |2 sin(pi f/fs)|^2  [rad^2/Hz]
    which is S_df/f^2 well inside fs/2 and is periodic in fs, as a sequence
    has to be.  First order is flat.

    Until 2026-12 this returned S_df/f^2 at every offset, which is neither
    this sequence (short by sinc^2(f/fs)) nor the continuous-time phase of
    the held frequency (that is this times the hold, sinc^4) -- issue #94.
    """

    kdco: float = 1e3      # Hz per LSB
    fs: float = 100e6      # dither/update rate
    order: int = 1

    def psd(self, f: np.ndarray) -> np.ndarray:
        f = np.asarray(f, dtype=float)
        two_sin = np.maximum(np.abs(2.0 * np.sin(np.pi * f / self.fs)), 2.0 * _FOLD_FLOOR)
        return self.kdco**2 / (6.0 * self.fs) * (TWO_PI / self.fs) ** 2 \
            * two_sin ** (2 * self.order - 2)


@dataclass
class TabulatedPhase(NoiseSource):
    """Piecewise log-log interpolated S_phi from (f, L_dbc) pairs."""

    f_pts: tuple = field(default_factory=tuple)
    l_dbc_pts: tuple = field(default_factory=tuple)

    def psd(self, f: np.ndarray) -> np.ndarray:
        lf = np.log10(np.asarray(f, dtype=float))
        li = np.interp(lf, np.log10(np.asarray(self.f_pts, dtype=float)),
                       np.asarray(self.l_dbc_pts, dtype=float))
        return sphi_from_ldbc(li)


# ------------------------------------------------------------------ budgeting
@dataclass
class NoisePath:
    source: NoiseSource
    ntf: FreqResponse   # converts source unit -> output phase [rad]


def output_psd(paths: list[NoisePath], f: np.ndarray) -> dict[str, np.ndarray]:
    """Per-source output phase PSD [rad^2/Hz DSB] plus 'total'."""
    out: dict[str, np.ndarray] = {}
    total = np.zeros(np.asarray(f).shape)
    for p in paths:
        s = p.source.psd(f) * p.ntf.mag2()
        # two paths may carry one name: a source that reaches the output by
        # two uncorrelated routes (an oscillator's noise directly, and its
        # folded images through a sampling loop) is still one line of the
        # budget
        out[p.source.name] = out[p.source.name] + s if p.source.name in out else s
        total = total + s
    out["total"] = total
    return out
