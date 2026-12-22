"""AM/PM path delay-skew estimation and correction.

Polar TX EVM/ACLR collapses when the envelope and phase paths are not
time-aligned (different pipeline depths, DPA vs modulator group delay).
The estimator reuses the vendored padpd alignment stack — complex
cross-correlation for the integer part, parabolic + cross-spectrum
phase-slope refinement for the fraction.

How good it has to be is set by what runs after it.  ``PolarDPD.fit``
through a residual skew is biased: at 14 bit 10 ps is free, 20 ps costs
0.4 dB, 50 ps 4.5 dB.  ``estimate_env_skew`` lands within 0.5 ps in one
pass on the 160 / 320 MHz chains and within 10 ps on LTE-20 (0.0012
sample at worst), through a compressive DPA, a real modulator and
its noise; a second pass is within 1 ps everywhere.  The measured
numbers are in ``cairn/polar-dpd-fit.md``.

Two estimators, two observation paths.  ``estimate_env_skew`` needs an
envelope detector and reads the envelope's delay against its command:
the skew, as long as nothing after the DPA delays the output.
``estimate_skew_joint`` needs the complex output and the delivered
phase, and returns the skew and that common delay separately.
"""
from __future__ import annotations

import numpy as np

from ..chain import PolarResult
from ..gainspline import bspline_design_matrix, n_coefficients
from ..vendor.padpd.data.align import align_delay

#: Samples dropped at each end of a record by the joint estimator: both
#: delays are circular over the burst, and what wraps around is not the
#: chain's doing.
_EDGE = 64
#: Breakpoints of the forward gain inside the joint estimator (the same
#: count ``PolarDPD.fit`` uses by default).
_JOINT_KNOTS = 8


def estimate_env_skew(res: PolarResult, max_lag: int = 256) -> dict:
    """Estimate the envelope-path delay [s] from a chain result.

    Correlates the (AC-coupled) commanded envelope against the output
    envelope |y| — exactly what a TX self-calibration does with its
    envelope-detector observation path.  Positive skew_s = envelope late.

    What it measures is the delay of the ENVELOPE against its own
    command.  That is the AM/PM skew when the phase path has no delay
    against its command, which is how the chain is built.  A delay
    common to both paths — a post-DPA ``memory`` with group delay, an
    observation path — is read here as a skew just the same, and
    "correcting" it creates the skew it reported (a pure 0.3-sample
    output delay: +469 ps reported, per-tone EVM -32.4 -> -26.9 dB once
    applied).  The check is the fit that follows: after a real skew is
    corrected, ``PolarDPD.fit``'s ``static_nmse_db`` falls to the
    quantization floor (-20.9 -> -79.9 dB); after a common delay is
    "corrected" it does not (-17.6 -> -20.2).  ``estimate_skew_joint``
    separates the two beforehand, given the complex output and the
    delivered phase.

    Raises ``ValueError`` for a run on a grid finer than its update
    clock: the command is on the clock and the output on the grid, and
    correlating the two as if they were sample-for-sample returns a
    number that means nothing (it read -213 ns for an injected 1 ns).
    """
    if res.y.size != res.env_cmd.size:
        raise ValueError(
            f"the output has {res.y.size} samples and the envelope "
            f"command {res.env_cmd.size}: the run's grid is finer than "
            "its update clock, so the two are not sample-for-sample.  "
            "Measure on the update clock (oversampling == "
            "update_oversampling)")
    x = res.env_cmd - res.env_cmd.mean()
    y = np.abs(res.y)
    y = y - y.mean()
    _, _, info = align_delay(x.astype(complex), y.astype(complex),
                             max_lag=max_lag)
    lag = info["lag_total"]       # positive = output envelope late = skew > 0
    return {"skew_samples": float(lag), "skew_s": float(lag / res.fs),
            "gain": info["gain"]}


def _envelope_lag(res: PolarResult, max_lag: int) -> float:
    x = res.env_cmd - res.env_cmd.mean()
    y = np.abs(res.y)
    y = y - y.mean()
    return float(align_delay(x.astype(complex), y.astype(complex),
                             max_lag=max_lag)[2]["lag_total"])


class _JointModel:
    """``advance(y, common)[n] ~= a[n] e^{j phase[n]} G(a[n])`` with
    ``a = clip(delay(env_cmd, skew))`` -- the chain's own way of applying
    a skew, a static complex gain, and one delay for everything after
    it.  ``G`` is solved in closed form at every trial pair of delays, so
    only the two delays are searched."""

    def __init__(self, res: PolarResult, phase: np.ndarray, step: int = 1):
        # Both delays are the FFT phase ramp the chain itself uses
        # (``chain.advance``, ``impairments.fractional_delay``); the
        # spectra are kept so a trial costs one inverse transform each.
        n = res.y.size
        self.ramp = 2j * np.pi * np.fft.fftfreq(n)
        self.y_f = np.fft.fft(np.asarray(res.y, complex))
        self.cmd_f = np.fft.fft(np.asarray(res.env_cmd, float))
        self.keep = slice(_EDGE, n - _EDGE, step)
        self.rot = np.exp(1j * np.asarray(phase, float))[self.keep]
        self.knots = [float(k) for k in np.linspace(0.0, 1.0, _JOINT_KNOTS)]

    def residual(self, common: float, skew: float) -> np.ndarray:
        k = self.keep
        y = np.fft.ifft(self.y_f * np.exp(self.ramp * common))[k]
        a = np.clip(np.fft.ifft(self.cmd_f * np.exp(-self.ramp * skew)).real,
                    0.0, 1.0)[k]
        phi = (a * self.rot)[:, None] * bspline_design_matrix(
            a, self.knots, 3)
        # normal equations: ten columns, and lstsq on the small Gram
        # matrix copes with a basis function the record never excites
        gram = phi.conj().T @ phi
        coeffs = np.linalg.lstsq(gram, phi.conj().T @ y, rcond=None)[0]
        return (y - phi @ coeffs) / np.linalg.norm(y)

    def cost(self, common: float, skew: float) -> float:
        r = self.residual(common, skew)
        return float(np.real(np.vdot(r, r)))


def estimate_skew_joint(res: PolarResult, *, phase: np.ndarray | None = None,
                        max_skew_samples: float = 8.0,
                        max_lag: int = 256) -> dict:
    """The AM/PM skew AND the delay common to both paths, from one run.

    ``estimate_env_skew`` reads the envelope's delay against its
    command, which is the skew only while nothing after the DPA delays
    the output.  This one separates the two.  It needs more to do it:
    the complex output and the phase the modulator actually delivered,
    where the other needs an envelope detector.

    The model is the chain's own: the envelope command delayed by the
    skew, a static complex gain, then one delay for everything after it.
    The gain is solved in closed form (the spline ``PolarDPD.fit``
    uses) and the two delays are those that leave the least of the
    measurement unexplained.  Returned ``static_nmse_db`` is that
    leftover, and it is the estimate's own credential: at the
    quantization floor the model is the whole story; well above it
    something else is in the measurement (a dispersive path, memory)
    and the skew read here is biased by it.

    Measured (``cairn/polar-dpd-fit.md``): pure skew, pure common delay
    and both together within 0.01 ps on a static chain; within 0.3 ps
    through the DTC and ADPLL modulators with their noise.  After a
    mildly dispersive path the single reading is off by a fraction of
    the skew but reads zero at zero, so estimate-correct-estimate
    closes on it.  NOT a skew measurement under nonlinear memory, which
    is no delay: on the measured DPA with its fitted memory and no skew
    it reads +18 ps where ``estimate_env_skew`` reads -40 ps, with
    20 dB of leftover saying so in both cases.

    ``phase`` is the phase reference, by default ``res.phase_out``.  It
    has to be the DELIVERED phase.  Against the commanded phase a 3 %
    two-point gain error of the ADPLL is read as over a nanosecond of
    skew: a chip that can only observe its command must calibrate that
    gain first.

    Positive ``skew_s`` = envelope late, as in ``estimate_env_skew``;
    positive ``common_delay_s`` = output late.  Raises ``ValueError``
    for a run on a grid finer than its update clock, for a record too
    short to trim its edges, when the search ends on the edge of
    ``max_skew_samples`` (no minimum was found inside it), and when the
    best fit still leaves more than half of the measurement unexplained.
    """
    if res.y.size != res.env_cmd.size:
        raise ValueError(
            f"the output has {res.y.size} samples and the envelope "
            f"command {res.env_cmd.size}: the run's grid is finer than "
            "its update clock, so the two are not sample-for-sample.  "
            "Measure on the update clock (oversampling == "
            "update_oversampling)")
    need = 2 * _EDGE + 8 * n_coefficients(_JOINT_KNOTS)
    if res.y.size < need:
        raise ValueError(
            f"the record has {res.y.size} samples; the joint estimate "
            f"needs at least {need}")
    if phase is None:
        phase = res.phase_out
    phase = np.asarray(phase, float)
    if phase.size != res.y.size:
        raise ValueError(
            f"the phase reference has {phase.size} samples and the "
            f"output {res.y.size}")

    # the envelope's delay is the SUM of the two; which share is the skew
    # is what the phase path decides.  Scan the split on a thinned record,
    # then polish both delays on the whole of it.
    total = _envelope_lag(res, max_lag)
    coarse = _JointModel(res, phase, step=4)
    grid = np.arange(-max_skew_samples, max_skew_samples + 0.125, 0.25)
    cost = [coarse.cost(total - s, s) for s in grid]
    i = int(np.argmin(cost))
    if i in (0, grid.size - 1):
        raise ValueError(
            f"no skew within +-{max_skew_samples:g} samples explains the "
            "measurement better than the edge of that range does; widen "
            "max_skew_samples or check that the phase reference belongs "
            "to this run")
    model = _JointModel(res, phase)
    p = np.array([total - grid[i], grid[i]])
    r = model.residual(*p)
    c = float(np.real(np.vdot(r, r)))
    h = 1e-3
    for _ in range(30):
        jac = np.stack([(model.residual(p[0] + h, p[1]) - r) / h,
                        (model.residual(p[0], p[1] + h) - r) / h], axis=1)
        step = np.linalg.lstsq(
            np.concatenate([jac.real, jac.imag]),
            -np.concatenate([r.real, r.imag]), rcond=None)[0]
        for _ in range(12):                      # never accept a worse point
            r_new = model.residual(*(p + step))
            c_new = float(np.real(np.vdot(r_new, r_new)))
            if c_new <= c:
                break
            step = step / 2.0
        else:
            break
        p, r, moved = p + step, r_new, float(np.max(np.abs(step)))
        done = moved < 1e-7 or c - c_new <= 1e-12 * c
        c = c_new
        if done:
            break
    if c > 0.5:
        raise ValueError(
            "the best pair of delays leaves "
            f"{10.0 * np.log10(c):.1f} dB of the measurement unexplained: "
            "more than half of it is not this command through a static "
            "gain, so there is no skew to read.  Check that the phase "
            "reference belongs to this run")
    return {"skew_samples": float(p[1]), "skew_s": float(p[1] / res.fs),
            "common_delay_samples": float(p[0]),
            "common_delay_s": float(p[0] / res.fs),
            "static_nmse_db": float(10.0 * np.log10(max(c, 1e-30)))}


def corrected_chain_config(cfg, skew_est_s: float):
    """New ChainConfig with the estimated skew pre-compensated."""
    from dataclasses import replace
    return replace(cfg, env_skew_s=cfg.env_skew_s - skew_est_s)


def estimate_skew_by_acp(tx, wf, *, span_s: float = 6e-9, n_grid: int = 7,
                         noise: bool = False, seed: int = 0) -> dict:
    """Power-detector-style skew search: no waveform-domain observation.

    AM/PM skew is the dominant creator of adjacent-channel power in a
    polar TX, so a chip with only a band-power detector can calibrate it
    by sweeping a digital trial delay and minimizing ACP.  Grid search
    over +/-span_s, then a parabolic fit through the best three points
    gives sub-grid resolution.  Returns the estimated skew (= minus the
    optimal correction) and the search trace.
    """
    from dataclasses import replace

    from ..vendor.padpd.metrics import aclr

    trials = np.linspace(-span_s, span_s, n_grid)
    cost = np.empty(n_grid)
    cfg0 = tx.cfg
    try:
        for i, t in enumerate(trials):
            tx.cfg = replace(cfg0, env_skew_s=cfg0.env_skew_s + t)
            res = tx.run(wf, noise=noise, seed=seed)
            a = aclr(res.y, res.fs, wf.bw)
            cost[i] = 10 ** (a["lower_dbc"] / 10) + 10 ** (a["upper_dbc"] / 10)
    finally:
        tx.cfg = cfg0
    k = int(np.argmin(cost))
    if 0 < k < n_grid - 1:                     # parabolic refinement
        c = 10 * np.log10(cost[k - 1: k + 2])
        denom = c[0] - 2 * c[1] + c[2]
        frac = 0.5 * (c[0] - c[2]) / denom if abs(denom) > 1e-12 else 0.0
        t_opt = trials[k] + frac * (trials[1] - trials[0])
    else:
        t_opt = trials[k]
    return {"skew_s": float(-t_opt), "trials_s": trials,
            "acp_db": 10 * np.log10(cost)}
