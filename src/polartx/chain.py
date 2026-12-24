"""The composable polar TX chain shared by both flavors.

Waveform -> [CFR] -> polar split -> envelope path (normalize, skew, DPA
amplitude code) | phase path (PhaseModulator) -> DPA recombine -> metrics.
Swap the PhaseModulator to move between the narrowband (ADPLL two-point)
and wideband (open-loop DTC) transmitters.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from .dpa.dpa import DPA
from .impairments import fractional_delay, zoh_hold
from .phasemod.base import PhaseModulator
from .polar.split import polar_split
from .vendor.padpd.cfr import cfr_clip_filter
from .vendor.padpd.metrics import (aclr, check_mask, evm_of_signal, psd)
from .waveforms.base import Waveform


@dataclass
class SupplyConfig:
    """DPA supply network and LO pushing: the polar-specific AM->PM.

    The class-D DPA draws current ∝ envelope code; through the supply
    impedance (1-pole R / tau decoupling model) that becomes a voltage
    ripple, and LO/DCO supply pushing turns it into phase — an
    envelope-correlated PM with memory that the static polar LUTs
    cannot correct (test-locked; the Cartesian ILA partially can)."""

    r_ohm: float = 0.15            # effective supply impedance
    tau_s: float = 50e-9           # decoupling time constant
    i_fs_a: float = 0.25           # DPA full-scale current draw
    k_push_hz_v: float = 2e6       # LO/DCO pushing [Hz/V]


@dataclass
class ChainConfig:
    """Everything about the chain that is not the phase modulator or the PA.

    Impairments and processing options are architecture-agnostic: the same
    ChainConfig drives the narrowband ADPLL and the wideband DTC flavors,
    which is what makes their results directly comparable.

    The knobs that most often matter:

    env_skew_s
        AM-path delay relative to the PM path — the polar architecture's
        sharpest impairment.  It is an ENVELOPE-path effect, so it scales
        with envelope variation, not with the architecture: WiFi 160 MHz
        fails its mask at 0.2 ns, LTE-20 at 1 ns (about 8x more tolerant,
        in proportion to bandwidth), and constant-envelope BLE is immune.
    env_floor
        Hole-punch clamp as a fraction of rms.  Bounds the envelope's
        dynamic range and its bandwidth, at a computable EVM cost.
    f_clock
        The DTC / DPA update clock, when the waveform's grid is finer than
        it (an integer multiple).  The whole digital chain -- CFR, polar
        split, DPD, quantization and dither, DPA encode -- then runs at
        ``f_clock`` on every ``fs/f_clock``-th input sample, and its
        output is zero-order held onto the grid with the random phase
        terms added there (``DTCPhaseModulator.noise_phase``).  That is
        the only thing a finer grid adds: the hold's sinc droop and its
        images at multiples of ``f_clock``, which a grid equal to the
        clock folds onto the signal and cannot show.  ``None`` = the grid
        is the clock (one sample per update), the historical behaviour.
        See ``cairn/wideband-grid.md``.
    cfr_papr_db
        Crest-factor-reduction target.  None disables it.  On a high-order
        QAM chain the clipping residual can BE the EVM floor (identical
        with noise on and off), so this trades EVM for efficiency directly.
    fs_scale_fixed
        Pin the full-scale in absolute envelope units instead of taking a
        per-run maximum.  Required for ILA/DPD fitting: without it the
        chain is not a static system across runs and the fit's benefit
        caps out.
    phase_slew_max_hz
        Bound the phase-path deviation (vector hole punching).  Useful for
        quasi-constant-envelope payloads; destructive for OFDM, whose
        phase slews to several times the channel bandwidth everywhere.
    """

    env_skew_s: float = 0.0        # AM-path delay relative to PM path (signed)
    cfr_papr_db: float | None = None
    env_floor: float = 0.0         # hole-punch clamp, fraction of rms
    phase_slew_max_hz: float | None = None   # bound phase-path deviation
    phase_interp_win: int = 4      # interp widening around fast runs
    phase_interp: str = "linear"   # "linear" | "smooth" transition shape
    env_headroom: float = 1.0      # full-scale = env_headroom * max envelope
    fs_scale_fixed: float | None = None   # absolute full-scale (envelope
                                   # units): makes the chain a STATIC
                                   # system across runs — required for
                                   # ILA/DPD fitting; None = per-run max
    f_dpa: float | None = None     # DPA amplitude update clock; None = fs_bb
    interleave: int = 1            # staggered DPA banks sharing f_dpa:
                                   # first amplitude image moves to
                                   # interleave * f_dpa (comb-filtered)
    supply: SupplyConfig | None = None   # DPA supply pushing AM->PM
    f_clock: float | None = None   # DTC/DPA update clock below the grid;
                                   # None = the grid is the clock


@dataclass
class PolarResult:
    """One chain run: the output plus every intermediate tap.

    Nothing is thrown away, so a stage can be examined on its own —
    ``env_cmd`` vs ``env_code`` shows the amplitude quantization,
    ``phase_cmd`` vs ``phase_out`` isolates the phase modulator, and
    ``info`` carries each stage's diagnostics (including the phase
    modulator's, under ``info["phasemod"]``).

    The metric methods dispatch on the waveform kind: ``evm()`` returns an
    EVMResult for OFDM, a differential-EVM dict for DPSK, and a
    phase-trajectory dict for GFSK.

    A note on the EVM convention: ``evm_equalize_default`` names the
    equalization this result is scored with ("scalar" here, "per_tone" for
    the dual-tap FIR chain).  The report layer reads it so the
    constellation it draws uses the same equalizer as the number it
    prints — a plot drawn under a different convention silently
    contradicts the metric.
    """

    y: np.ndarray                  # chain output, complex baseband @ fs
    fs: float
    wf: Waveform
    # The taps below are at the update clock: on the waveform's grid when
    # the grid is the clock, every ``info["clock_hold"]``-th grid sample
    # when ``ChainConfig.f_clock`` is below it (and then ``phase_out``
    # carries no random terms -- they are added on the grid).
    env_cmd: np.ndarray            # normalized envelope command [0,1]
    env_code: np.ndarray           # DPA amplitude codes
    phase_cmd: np.ndarray          # commanded phase [rad]
    phase_out: np.ndarray          # phase-modulator output [rad]
    info: dict = field(default_factory=dict)

    #: EVM equalization this result is scored with by default.  Deliberately
    #: NOT a dataclass field — the report layer reads it so the constellation
    #: it draws uses the same equalizer as the EVM it prints (a plot drawn
    #: with a different convention silently contradicts the number).
    evm_equalize_default = "scalar"

    # ------------------------------------------------------------ metrics
    def evm(self, equalize: str = "scalar"):
        """OFDM: constellation EVM vs the reference grid.  GFSK:
        phase-trajectory EVM dict.  DPSK (EDR): differential EVM dict."""
        if self.wf.kind == "ofdm":
            return evm_of_signal(self.y, self.wf.require_ofdm_ref(),
                                 equalize=equalize)
        if self.wf.kind == "dpsk":
            from .metrics.dpsk import devm
            return devm(self.y, self.wf)
        from .metrics.ble_metrics import phase_evm
        return phase_evm(self.y, self.wf)

    @property
    def grid_hold(self) -> int:
        """Grid samples per update (1 when the grid is the clock)."""
        return int(self.info.get("clock_hold", 1))

    def aclr(self):
        """Adjacent-channel leakage vs this waveform's channel bandwidth.

        The FFT grows with ``grid_hold`` so the resolution bandwidth is the
        update-rate grid's: the adjacent band starts at the channel edge,
        and at a fixed 4096 points a 4x finer grid smears that edge into it
        (WiFi 80 MHz read 4 dB worse on a 16x grid for that reason alone)."""
        return aclr(self.y, self.fs, self.wf.bw, nfft=4096 * self.grid_hold)

    def psd(self, nfft: int = 4096):
        """Welch PSD ``(f, p_db)`` of the chain output."""
        return psd(self.y, self.fs, nfft=nfft)

    def check_mask(self, mask=None, nfft: int = 4096):
        """Per-bin comparison against a spectral template (default: this
        waveform's).

        This is the legacy per-bin check, kept because it is cheap and
        matches the vendored format.  For a verdict that is independent
        of ``nfft`` and separates in-band tangency from the informative
        out-of-band margin, use ``polartx.metrics.sem.check_sem`` with
        ``default_mask_spec(wf)`` instead.
        """
        from .metrics.masks import default_mask
        if mask is None:
            mask = default_mask(self.wf)
        f, p = self.psd(nfft=nfft)
        return check_mask(f, p, mask)

    def avg_efficiency(self, dpa) -> dict:
        """Modulated average drain efficiency of this run's code stream."""
        return dpa.average_efficiency(self.env_code)


class PolarTX:
    """A complete digital polar transmitter: config + phase path + digital PA.

    The architecture lives entirely in ``phasemod``.  Swap an
    ``ADPLLTwoPoint`` for a ``DTCPhaseModulator`` and the same chain
    becomes the wideband transmitter — every other stage, impairment and
    metric is shared, so narrowband and wideband results are measured the
    same way and can be compared without a caveat.

        from polartx import wifi_dtc
        p = wifi_dtc(bw=160e6, qam=1024)
        res = p.tx.run(p.make_waveform(), seed=1)
        print(res.evm().db, res.aclr(), res.check_mask()[0])

    Most users should start from ``polartx.presets`` rather than building
    this by hand; the presets fix a coherent frequency plan, DPA and LO
    class per standard.

    Parameters
    ----------
    cfg : ChainConfig
        Impairments and processing (skew, CFR, hole punching, DPA clock).
    phasemod : PhaseModulator
        The phase path — this is what selects the architecture.
    dpa : DPA
        The digital PA: unit-cell array, AM-AM/AM-PM, efficiency law.
    dpd : PolarDPD, optional
        Polar predistortion (AM-AM inverse + AM-PM correction LUTs).
    memory : optional
        Post-DPA memory model, for studying effects the static polar LUTs
        cannot correct.  A callable ``y -> y`` applied to the chain output
        AFTER the DPA sum has been multiplied back by ``fs_scale`` — i.e.
        on the same scale as the chain's input envelope (nominal gain
        one).  A model fitted from measurements (``measured.
        fit_residual_memory``) is only valid at the scale it was fitted
        at: build the chain with ``fs_scale_fixed`` equal to that
        capture's full scale, or its |y|^k terms are evaluated at the
        wrong amplitude.

    ``run()`` returns a :class:`PolarResult` carrying every intermediate
    tap, so any stage can be inspected or scored on its own.
    """

    def __init__(self, cfg: ChainConfig, phasemod: PhaseModulator, dpa: DPA,
                 dpd=None, memory=None):
        self.cfg = cfg
        self.phasemod = phasemod
        self.dpa = dpa
        self.dpd = dpd                 # PolarDPD or None
        self.memory = memory           # post-DPA memory model: callable y->y

    def run(self, wf: Waveform, *, noise: bool = True, seed: int = 0
            ) -> PolarResult:
        """Run one burst end to end and return every tap.

        ``noise=False`` gates only the RANDOM impairments (phase noise,
        jitter, mismatch draws are fixed at construction); deterministic
        ones — quantization, INL, AM-AM/AM-PM, skew — always apply.  The
        pair therefore separates "how much of this EVM is noise" from
        "how much is the datapath", which is the first question to ask of
        any result here.

        ``seed`` feeds the phase modulator's noise synthesis, so two runs
        with the same seed are comparable sample for sample.
        """
        c = self.cfg
        info: dict = {}
        wf_grid = wf
        per_update = 1
        if c.f_clock is not None:
            per_update = clock_hold(wf.fs, c.f_clock)
        if per_update > 1:
            if noise and not hasattr(self.phasemod, "noise_phase"):
                raise ValueError(
                    "a grid finer than f_clock needs a phase modulator "
                    "that hands over its random terms (noise_phase); "
                    f"{type(self.phasemod).__name__} does not")
            # the digital chain sees the samples at the update instants
            wf = replace(wf, x=wf.x[::per_update], fs=wf.fs / per_update)
        x = wf.x
        if c.cfr_papr_db is not None:
            x = cfr_clip_filter(x, c.cfr_papr_db, wf.fs, wf.bw)
            info["cfr_papr_db"] = c.cfr_papr_db

        env, phase, split_info = polar_split(
            x, c.env_floor, phase_slew_max_hz=c.phase_slew_max_hz,
            fs=wf.fs, phase_interp_win=c.phase_interp_win,
            phase_interp=c.phase_interp)
        info["split"] = split_info

        # envelope path: normalize to DPA full scale, skew, quantize.
        # env_cmd is the ideal DSP-side command (pre-skew) — the reference
        # a skew calibrator correlates against; the skew is an analog
        # path impairment applied on the way to the DPA.
        fs_scale = (c.fs_scale_fixed if c.fs_scale_fixed is not None
                    else c.env_headroom * float(env.max()))
        env_cmd = np.clip(env / fs_scale, 0.0, 1.0)
        env_path = env_cmd
        if self.dpd is not None:
            env_path, ph_corr = self.dpd.predistort(env_cmd)
            phase = phase - ph_corr
            info["dpd"] = True
        if c.env_skew_s:
            env_path = np.clip(
                fractional_delay(env_path, c.env_skew_s * wf.fs), 0.0, 1.0)
        code = self.dpa.encode(env_path)
        codes = [code]
        if c.f_dpa is not None:
            hold = int(round(wf.fs / c.f_dpa))
            if abs(wf.fs / c.f_dpa - hold) > 1e-9:
                raise ValueError("fs/f_dpa must be an integer")
            if hold % c.interleave:
                raise ValueError("hold count must divide by interleave")
            codes = [zoh_hold(code, hold, k * (hold // c.interleave))
                     for k in range(c.interleave)]
            info["dpa_hold"] = hold
            code = codes[0]

        # phase path
        pm = self.phasemod.modulate(phase, wf.fs, noise=noise and per_update == 1,
                                    seed=seed)
        info["phasemod"] = pm.diagnostics
        phase_tx = pm.phase_out

        # DPA supply pushing: envelope current -> ripple -> LO phase
        if c.supply is not None:
            from scipy.signal import lfilter
            s = c.supply
            i_dpa = s.i_fs_a * self.dpa.amp_table[code]
            a1 = 1.0 / (1.0 + s.tau_s * wf.fs)      # 1-pole IIR
            v = lfilter([a1], [1.0, -(1.0 - a1)], s.r_ohm * i_dpa)
            v = v - v.mean()
            dphi = 2.0 * np.pi * s.k_push_hz_v * np.cumsum(v) / wf.fs
            phase_tx = phase_tx + dphi
            info["supply_phase_rms_mrad"] = float(1e3 * np.std(dphi))

        y = np.mean([self.dpa(ck, phase_tx) for ck in codes],
                    axis=0) * fs_scale
        if self.memory is not None:
            y = self.memory(y)
            info["memory"] = True
        if per_update > 1:
            y = self._onto_grid(y, per_update, wf.fs, noise, seed)
            info["clock_hold"] = per_update
            info["f_clock"] = wf.fs
        return PolarResult(y=y, fs=wf_grid.fs, wf=wf_grid, env_cmd=env_cmd,
                           env_code=code, phase_cmd=phase,
                           phase_out=pm.phase_out, info=info)

    def _onto_grid(self, y: np.ndarray, hold: int, f_clock: float,
                   noise: bool, seed: int) -> np.ndarray:
        """The update-rate output held ``hold`` grid samples per update,
        with the random phase terms where they physically act: edge jitter
        on each update, before the hold; the LO on the grid, after it.

        The hold is centred -- advanced by its own group delay, (hold-1)/2
        grid samples -- so the output stays sample-aligned with the
        waveform, as a receiver's timing recovery would align it; the
        droop and the images stay in."""
        jit = pn = None
        if noise:
            # not on the PhaseModulator protocol: only a modulator whose
            # noise is a separable phase (the DTC) has it, and run() has
            # already refused the others
            noise_phase = getattr(self.phasemod, "noise_phase")
            jit, pn = noise_phase(y.size, f_clock, seed, m=hold)
        return hold_onto_grid(y, hold, jit, pn)


def hold_onto_grid(y: np.ndarray, hold: int, jit: np.ndarray | None = None,
                   pn: np.ndarray | None = None) -> np.ndarray:
    """An update-rate output zero-order held ``hold`` grid samples per
    update and centred (advanced by the hold's group delay, (hold-1)/2
    grid samples).  ``jit`` [rad, one per update] rotates each update
    before the hold; ``pn`` [rad, on the grid] rotates the held output.
    The one definition of "on a grid finer than the clock" that the
    polar, outphasing and RF-DAC chains share."""
    u = y if jit is None else y * np.exp(1j * jit)
    out = advance(np.repeat(u, hold), (hold - 1) / 2.0)
    if pn is not None:
        out = out * np.exp(1j * pn)
    return out


def clock_hold(fs: float, f_clock: float) -> int:
    """Grid samples per update, ``fs / f_clock``, which must be a whole
    number >= 1 (a clock above the grid has nothing to hold)."""
    if not f_clock > 0:
        raise ValueError("f_clock must be > 0")
    ratio = fs / f_clock
    hold = int(round(ratio))
    if hold < 1 or abs(ratio - hold) > 1e-9:
        raise ValueError(
            f"fs/f_clock must be a whole number >= 1, got {ratio:g} "
            f"(grid {fs / 1e6:g} MS/s, update clock {f_clock / 1e6:g} MHz): "
            "the burst is not on this chain's frequency plan.  A WiFi "
            "preset's clock is bw x update_oversampling; an NR burst is on "
            "the FFT grid -- use nr_dtc / nr_outphasing / nr_rfdac, or tie "
            "the clock to the grid (update_oversampling=None)")
    return hold


def advance(y: np.ndarray, d: float) -> np.ndarray:
    """``y`` advanced by ``d`` samples (fractional: a linear phase across
    the FFT, so circular over the burst)."""
    if d == 0:
        return y
    f = np.fft.fftfreq(y.size)
    return np.fft.ifft(np.fft.fft(y) * np.exp(2j * np.pi * f * d))
