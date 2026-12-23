"""Narrowband phase modulator: ADPLL with two-point injection.

Two-point modulation sums the data at the FCW path (lowpass through the
loop, closed-loop response h) and the direct DCO push (highpass, 1 - h);
matched gains sum to exactly 1 at every offset, so the data rate may
exceed the loop bandwidth.  A direct-path gain error eps leaves
eps * (highpassed phase) as the error trajectory — the EVM-limiting spec.

Two engines, cross-checked by tests:

- mode="response" (default, full-frame fast): filters the commanded phase
  by the exact z-domain composite H_tp(f) = h + g_eff (1 - h) built from
  the vendored ADPLL loop model, then adds phase noise synthesized from
  the analyze() budget -- its reference-rate reading (``pn_sampled``),
  since what this engine returns is a record at the update instants, as
  the event engine's is, and not the continuous-time output between
  them (``pn_breakdown``, which is what a receiver sees:
  ``metrics.rxband.adpll_rxband``).  Linearized: no TDC wrapping or
  dither x modulation coupling.
- mode="event" (validation/noise truth): resamples the frequency
  trajectory onto the fref grid and runs the vendored cycle-accurate
  ADPLL.simulate(mod_freq=...) engine: ~0.3 Mcycles/s interpreted, ~1.5
  with numba installed (the vendored kernel compiles, bit-identical --
  tests/test_kernels_jit.py; measured 2026-11-12 incl. post-processing);
  the comparison floor scales as 1/(fref/BW) samples — use >= 8 samples
  per symbol and validate on short segments (pllsim ex17 convention).
"""
from __future__ import annotations

from typing import Any

import numpy as np
from scipy.signal import resample_poly

from ..vendor.pllsim.arch.adpll import ADPLL
from ..vendor.pllsim.core.colored import synth_from_psd
from ..vendor.pllsim.core.jitter import rms_jitter_fs
from ..vendor.pllsim.core.tdcspurs import code_span
from .base import PhaseModResult, PhaseModulator

TWOPI = 2.0 * np.pi


def _check_tdc_span(pll: ADPLL) -> None:
    """Refuse a TDC that cannot span one DCO period.

    The counter-assisted loop reads the fraction of a DCO cycle with the
    TDC; past its range the code saturates and the phase detector is
    blind for the rest of the cycle.  That is a broken PLL, not a noisy
    one: the LTE-20 preset shipped with 127 ps against 513 ps, read
    0.11 rad rms parked in CW (0.0013 rad once covered) and -15 dB EVM on
    the event engine, which was taken for an engine limit (ROADMAP B1).
    Checked for both engines, because the response engine's noise budget
    describes a TDC that works.  Upstream's ``analyze()`` notes the same
    condition (``code_span``) for a fractional FCW; this refuses it for
    any FCW, since an integer-N loop parks on one fraction that may lie
    past the range just as well."""
    c = pll.cfg
    if c.mode != "tdc":
        return
    span = code_span(c.tdc, c.fout)          # one period / TDC range
    if span > 1.0:
        tdco = 1.0 / c.fout
        need = int(np.ceil(np.log2(tdco / c.tdc.t_res + 1.0)))
        raise ValueError(
            f"TDC range covers {1.0 / span:.2f} of the {tdco * 1e12:.0f} ps "
            f"DCO period: it saturates every cycle. With "
            f"t_res={c.tdc.t_res * 1e12:g} ps use n_bits >= {need}.")


class ADPLLTwoPoint(PhaseModulator):
    """The narrowband transmitter's phase path (see the module docstring).

    The spec that decides everything here is the direct-path gain match.
    A fractional error ``eps`` leaves ``eps * (highpassed phase)`` on the
    output, so EVM is linear in ``eps`` and — when the gains DO match —
    independent of the loop bandwidth.  Both statements are pinned by
    tests, and both are the reason two-point modulation is worth its
    calibration.

    Pick the engine deliberately:

    ``mode="response"``
        Linearized z-domain composite, whole frame in seconds.  Use it
        for EVM/ACLR sweeps.  It cannot show TDC wrapping or
        dither-times-modulation coupling, so never source a spur claim
        from it.
    ``mode="event"``
        Cycle-accurate, and the noise truth.  It needs a TDC that spans
        one DCO period, which the constructor enforces; it does NOT need
        the phase to advance by much less than one UI per reference
        cycle.  The counter takes whole DCO cycles and the FCW path
        carries the modulation, so the TDC only ever sees the residual:
        LTE-20 at 30% of a UI per cycle and a 1 GHz FMCW ramp at 495%
        both track.  (This class used to warn past 10%; the LTE-20 failure
        that rule was drawn from was a 7-bit TDC covering a quarter of the
        period.  ``ui_per_ref_cycle_p99`` stays in the diagnostics as a
        description of the modulation, not a validity test.)

        What remains between the engines is the vendored TDC's
        normalization by the NOMINAL DCO period: a modulated DCO runs
        ``df/f`` off it, so the fractional phase reads ``frac * df/f``
        wrong.  A real ADPLL normalizing by its average period does the
        same, and the linear model omits it.  LTE-20, noise on, phase
        error: event -44 dB, response -53 dB; normalizing by the
        instantaneous period instead brings event to -52.6 dB.  BLE and
        EDR (``df/f`` ~1e-4) agree to 0.1 dB.  ``dco_dev_frac_p99`` in
        the diagnostics is the ``df/f`` that sets it.

        It is also where ``dp_range_hz`` clipping and the online
        ``dp_cal`` calibrator live, both being per-cycle effects.
    """

    def __init__(self, pll: ADPLL, *, dp_gain: float = 1.0,
                 mode: str = "response", settle_cycles: int = 40_000,
                 dp_range_hz: float | None = None):
        """dp_range_hz: tuning range of the direct-modulation DAC (+/-).
        Constant-envelope trajectories need ~ the peak deviation, but
        polar phase paths slew hard at envelope nulls (a pi flip in one
        sample = fs/2 instantaneous deviation) — a finite range clips
        there and splatters the spectrum.  Modeled in event mode (the
        clip is nonlinear); both modes report the required range in
        diagnostics ['dp_required_range_hz']."""
        if mode not in ("response", "event"):
            raise ValueError("mode must be 'response' or 'event'")
        _check_tdc_span(pll)
        self.pll = pll
        self.dp_gain = dp_gain
        self.mode = mode
        self.settle_cycles = settle_cycles
        self.dp_range_hz = dp_range_hz
        # background two-point gain calibrator, event mode only: anything
        # with .step(err, reg) and a writable .value -- SignSignLMS or the
        # bit-true cal.dp_cal_fixed.FixedSignSignLMS.  Its regressor is the
        # commanded frequency, mean-removed by an EMA, so it needs a
        # zero-mean modulation.  A frequency ramp (an FMCW chirp) is not
        # one: the centred regressor is nearly constant, the mismatch only
        # shows for ~25 cycles after each slope change, and fmcw_radar
        # measured it walking away, 1.05 -> 1.066 over 20 chirps
        # (polar_tx#19).  Estimate a ramp offline with
        # cal.twopoint.estimate_dp_gain_error instead.
        self.dp_cal: Any = None
        self._ana = None

    # ----------------------------------------------------------- helpers
    @property
    def _g_eff(self) -> float:
        """Effective direct-path gain: dp DAC gain over the Kdco estimate
        error (the direct point is scaled by 1/kdco_hat but pushes the
        true Kdco)."""
        return self.dp_gain / (1.0 + self.pll.cfg.kdco_est_error)

    def analyze(self):
        """Cached vendored ADPLL small-signal analysis (loop response and
        phase-noise budget).  Both engines source their noise from it."""
        if self._ana is None:
            self._ana = self.pll.analyze()
        return self._ana

    def h_tp(self, f: np.ndarray) -> np.ndarray:
        """Composite two-point phase transfer on offset grid f (f > 0)."""
        c = self.pll.cfg
        if c.mode == "tdc":
            gol, _ = self.pll._gol_tdc(f)
        else:
            gol, _, _ = self.pll._gol_bbpd(f)
        h = gol.feedback().h
        return h + self._g_eff * (1.0 - h)

    def _record_psd(self):
        """(f, S_phi) of the phase at the reference instants.

        The vendored budget has two readings since pll_simulator 59c3adf.
        ``pn_breakdown`` is the continuous-time output, and a record
        drawn from it would be short of what a record holds: the DCO's
        random walk folds into the samples and the tuning word's hold
        has not acted on them, 0.9 dB at fref/4 and 2.9 dB at 0.45 fref
        on every preset here.  Until that pin there was one reading,
        which was neither (pll_simulator#94), and this engine drew from
        it."""
        ana = self.analyze()
        if ana.pn_sampled is None:
            raise ValueError("the vendored analyze() returned no "
                             "reference-rate reading (pn_sampled)")
        return ana.f, ana.pn_sampled["total"]

    def _noise_psd_interp(self):
        f_ana, s_rec = self._record_psd()
        lf = np.log10(f_ana)
        ls = np.log10(np.maximum(s_rec, 1e-30))

        def psd(f):
            return 10.0 ** np.interp(np.log10(np.maximum(f, f_ana[0])), lf, ls)

        return psd

    # ------------------------------------------------------------- modes
    def modulate(self, phase_cmd, fs_bb, *, noise=True, seed=0):
        """Transmit ``phase_cmd`` [rad] @ ``fs_bb`` through the configured
        engine.  ``fs_bb <= fref`` is required: above it the z-domain loop
        model has no meaning and the event grid cannot represent the
        command either."""
        phase_cmd = np.asarray(phase_cmd, dtype=float)
        if fs_bb > self.pll.cfg.fref:
            raise ValueError("fs_bb must be <= fref (z-domain validity)")
        if self.mode == "response":
            return self._mod_response(phase_cmd, fs_bb, noise, seed)
        return self._mod_event(phase_cmd, fs_bb, noise, seed)

    def _mod_response(self, phase_cmd, fs_bb, noise, seed):
        n = phase_cmd.size
        # remove the endpoint-connecting ramp so the FFT filtering is
        # circular-clean; H_tp(0) = 1 exactly, so the ramp passes as-is
        k = np.arange(n)
        ramp = phase_cmd[0] + (phase_cmd[-1] - phase_cmd[0]) * k / max(n - 1, 1)
        resid = phase_cmd - ramp
        spec = np.fft.rfft(resid)
        f = np.fft.rfftfreq(n, 1.0 / fs_bb)
        htp = np.ones(f.size, dtype=complex)
        htp[1:] = self.h_tp(f[1:])
        out = ramp + np.fft.irfft(spec * htp, n=n)
        f_dev = np.diff(phase_cmd) * fs_bb / TWOPI
        diag = {"mode": "response", "g_eff": self._g_eff,
                "dp_required_range_hz": float(np.abs(f_dev).max())}
        if self.dp_range_hz is not None and \
                diag["dp_required_range_hz"] > self.dp_range_hz:
            diag["dp_range_exceeded"] = True   # linear model cannot clip
        if noise:
            rng = np.random.default_rng(seed)
            pn = synth_from_psd(self._noise_psd_interp(), fs_bb, n, rng)
            out = out + pn
            # of the record this engine returned, over the budget's band;
            # analyze().jitter_fs is the continuous-time output's
            f_ana, s_rec = self._record_psd()
            cfg = self.pll.cfg
            diag["pn_jitter_fs"] = rms_jitter_fs(f_ana, s_rec, cfg.fout,
                                                 *cfg.int_band)
        return PhaseModResult(phase_out=out, diagnostics=diag)

    def _mod_event(self, phase_cmd, fs_bb, noise, seed):
        c = self.pll.cfg
        up_f = c.fref / fs_bb
        up = int(round(up_f))
        if abs(up_f - up) > 1e-9:
            raise ValueError(f"fref/fs_bb = {up_f} must be an integer "
                             "for event mode")
        f_dev = np.diff(phase_cmd, prepend=phase_cmd[:1]) * fs_bb / TWOPI
        mod_ref = f_dev if up == 1 else resample_poly(f_dev, up, 1)

        # Describes the modulation; not a validity test (class docstring):
        # the counter takes whole cycles and the TDC sees only the
        # residual, so the advance per cycle may exceed one UI.
        ui = np.abs(mod_ref) / c.fref
        ui99 = float(np.percentile(ui, 99)) if ui.size else 0.0
        # the DCO's fractional frequency excursion, which sets the TDC's
        # nominal-period normalization error -- the one term the response
        # engine does not have
        dev99 = (float(np.percentile(np.abs(mod_ref), 99)) / c.fout
                 if mod_ref.size else 0.0)
        n_mod = mod_ref.size
        settle = self.settle_cycles
        mod = np.zeros(settle + n_mod + 4)
        mod[settle:settle + n_mod] = mod_ref
        mod_dp = mod
        clip_frac = 0.0
        if self.dp_range_hz is not None:
            mod_dp = np.clip(mod, -self.dp_range_hz, self.dp_range_hz)
            clip_frac = float(np.mean(mod_dp[settle:] != mod[settle:]))
        if self.dp_cal is not None:
            self.dp_cal.value = self.dp_gain     # start from the estimate
        sim = self.pll.simulate(mod.size, noise=noise, seed=seed,
                                mod_freq=mod, mod_dp_gain=self.dp_gain,
                                mod_freq_dp=mod_dp, dp_cal=self.dp_cal)
        ideal = TWOPI * np.cumsum(mod) / c.fref
        actual = sim.phase_err_out

        # integer-lag align (record runs ~1 cycle behind the injection),
        # then remove static phase + residual frequency offset — what a
        # receiver's carrier recovery does
        w0 = settle + min(4000, n_mod // 4)
        w1 = settle + n_mod
        best = None
        for lag in range(-2, 3):
            d = np.roll(actual, -lag)[w0:w1] - ideal[w0:w1]
            kk = np.arange(d.size, dtype=float)
            a, b = np.polyfit(kk, d, 1)
            rms = float(np.std(d - (a * kk + b)))
            if best is None or rms < best[0]:
                best = (rms, lag)
        _, lag = best
        seg = np.roll(actual, -lag)[settle:settle + n_mod]
        d = seg - ideal[settle:settle + n_mod]
        kk = np.arange(d.size, dtype=float)
        a, b = np.polyfit(kk, d, 1)
        phase_ref = seg - (a * kk + b)
        out = phase_ref[::up][:phase_cmd.size]
        return PhaseModResult(
            phase_out=out,
            diagnostics={"mode": "event", "lag": lag, "sim": sim,
                         "residual_rms_rad": best[0],
                         "samples_per_ref_cycle": up,
                         # phase advance per reference cycle: a
                         # description of the modulation, not a limit
                         "ui_per_ref_cycle_p99": ui99,
                         "dco_dev_frac_p99": dev99,
                         "dp_required_range_hz": float(np.abs(mod).max()),
                         "dp_clip_frac": clip_frac})
