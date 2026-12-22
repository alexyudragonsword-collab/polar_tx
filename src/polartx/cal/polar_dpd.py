"""Polar DPD: the two-LUT predistorter of every digital polar TX.

AM-AM: an inverse-amplitude LUT re-maps the envelope command so the DPA
output amplitude is linear in the command.  AM-PM: the code-dependent
phase is subtracted from the phase command.  Built either from the known
DPA model (``from_dpa`` - factory calibration) or from a chain
measurement (``fit`` - what a TX self-cal observes through its feedback
receiver).

``fit`` estimates the forward curve as a complex gain versus the
envelope command, ``y ~= u · G(cmd)`` with ``u = cmd · exp(j·phase_out)``
(``polartx.gainspline``, the estimator the measured-capture path uses),
and inverts that.  It replaced per-bin means of ``|y|`` and of the phase
error, which stopped ~18 dB short of ``from_dpa`` on a DPA that is
exactly static and gave away output power; what the bins got wrong, in
measured numbers, is in ``cairn/polar-dpd-fit.md``.
"""
from __future__ import annotations

import numpy as np

from ..gainspline import fit_gain_spline, gain_spline, n_coefficients

#: breakpoints of the forward complex-gain spline ``fit`` estimates,
#: uniform on [0, 1] of the envelope command.  Eight is where every
#: smooth DPA law tried (Rapp p = 2..6, drive up to 1.5, a 4th-order
#: AM-PM) lands within 0.2 dB of the exact inverse at 14 bit; six (what
#: a noisy bench capture gets in ``measured``) is 1.7 dB short on the
#: hardest of them.  No knot count follows cell mismatch: that is fine
#: structure per code, and a smooth curve leaves it (0.6 dB at 10 bit
#: with 1 % cells) to ``from_dpa``.
FIT_KNOTS = 8
#: command grid the fitted forward curve is sampled on before it is
#: inverted (linear interpolation between the points).  Not a sensitive
#: number: 257 points already give the same EVM to 0.01 dB at 14 bit.
_FIT_GRID = 1025


class PolarDPD:
    """Static polar predistortion: an AM-AM inverse plus an AM-PM
    correction, both indexed by the envelope command.

    This is the correction a real polar TX can actually implement in two
    small LUTs, and it is exact for a memoryless DPA.  Its limits are the
    interesting part and are pinned by tests: it cannot fix supply-pushing
    AM->PM (envelope-correlated PM with memory) and it cannot fix AM/PM
    path skew.  Those need the Cartesian ILA/GMP path
    (``cal.memory_dpd``) or a skew calibrator (``cal.skew``).
    """

    def __init__(self, amp_in: np.ndarray, amp_out: np.ndarray,
                 phase_corr_rad: np.ndarray):
        """amp_in -> amp_out: inverse AM-AM (both normalized [0,1]);
        phase_corr_rad: per-point AM-PM correction sampled on amp_in."""
        self.amp_in = np.asarray(amp_in, float)
        self.amp_out = np.asarray(amp_out, float)
        self.phase_corr = np.asarray(phase_corr_rad, float)
        #: set by ``fit``: how the tables were estimated and how much of
        #: the measurement the static model left unexplained
        self.fit_info: dict | None = None

    # ------------------------------------------------------------ build
    @classmethod
    def from_dpa(cls, dpa, n: int = 1024) -> "PolarDPD":
        """Exact inversion of a known DPA's code tables."""
        code_norm = np.arange(dpa.cfg.n_codes) / (dpa.cfg.n_codes - 1)
        amp = dpa.amp_table / dpa.amp_table[-1]
        r = np.linspace(0.0, 1.0, n)
        # invert the (monotone) AM-AM: desired amp r -> command
        cmd = np.interp(r, amp, code_norm)
        ph = np.interp(cmd, code_norm, dpa.phase_table)
        return cls(r, cmd, ph)

    @classmethod
    def fit(cls, res, n_knots: int = FIT_KNOTS, n: int = 256) -> "PolarDPD":
        """From a chain measurement: the forward complex gain versus the
        envelope command, inverted.

        ``res`` is a ``PolarResult`` of the chain WITHOUT a DPD.  The
        model is ``y ~= u · G(env_cmd)`` with ``u = env_cmd ·
        exp(j·phase_out)``: amplitude and phase error against the command
        the DSP issued and the phase the modulator delivered.  The DPD is
        ``G`` inverted on ``n`` points.  The linearized gain is the
        measured gain at the largest command the measurement reached, so
        that peak maps onto itself: the predistorted chain drives the DPA
        exactly as hard as the open-loop one did, and never into a range
        nobody measured.  (A chain at ``env_headroom`` 1 reaches command
        1, and command 1 maps to command 1, as in ``from_dpa``.)

        Commands above the measured peak (a later run with less headroom)
        land on the extrapolated curve — the spline's end coefficients
        held at their neighbour's value — and saturate at command 1.

        What it cannot do, and says so rather than hiding it:
        ``fit_info["static_nmse_db"]`` is how much of the measurement the
        static model leaves unexplained.  On a static DPA it sits at the
        quantization floor.  A path skew or memory raises it, and the
        fitted curve is then biased (a delayed envelope regresses toward
        the mean of the command it is paired with).  Calibrate the skew
        first: one pass of ``cal.estimate_env_skew`` leaves under 0.5 ps
        on the wideband chains, and the fit does not feel a residual
        below ~10 ps (50 ps costs 4.5 dB at 14 bit).  The leftover is
        also the acceptance test of that calibration — 1 ps of skew
        already lifts it 11 dB off the 14-bit floor.  Expect a static
        table to be the wrong tool for memory.

        Raises ``ValueError`` for a measurement taken through a DPD (the
        fit would be the residual of that DPD, not the DPA's curve), for
        one on a grid finer than the update clock (the output is not
        sample-for-sample against the command), and for too few samples.
        """
        cmd = np.asarray(res.env_cmd, float)
        y = np.asarray(res.y, complex)
        if res.info.get("dpd"):
            raise ValueError(
                "this measurement was taken through a DPD: fitting it "
                "gives that DPD's residual, not the DPA's curve.  Measure "
                "the chain with dpd=None")
        if y.size != cmd.size:
            raise ValueError(
                f"the output has {y.size} samples and the envelope "
                f"command {cmd.size}: the run's grid is finer than its "
                "update clock, so the output is not sample-for-sample "
                "against the command.  Measure on the update clock "
                "(oversampling == update_oversampling)")
        n_coeffs = n_coefficients(n_knots)
        cmd_max = float(cmd.max()) if cmd.size else 0.0
        if cmd_max <= 0.0 or cmd.size < 8 * n_coeffs:
            raise ValueError(
                f"the measurement has {cmd.size} samples and peak command "
                f"{cmd_max:g}: a forward model with {n_coeffs} "
                f"coefficients needs at least {8 * n_coeffs} samples of a "
                "non-zero command")
        drive = cmd * np.exp(1j * np.asarray(res.phase_out, float))
        knots, coeffs = fit_gain_spline(drive, y, cmd, n_knots)
        grid = np.linspace(0.0, 1.0, _FIT_GRID)
        gain = gain_spline(knots, coeffs, grid)
        amp = np.maximum.accumulate(grid * np.abs(gain))   # enforce monotone
        # the linearized gain is the measured gain AT the measured peak,
        # so that peak maps onto itself whatever was extrapolated above it
        peak = float(np.interp(cmd_max, grid, amp))
        if peak <= 0.0:
            raise ValueError("the fitted forward gain is zero: the "
                             "measurement carries no output")
        r = np.linspace(0.0, 1.0, n)
        cmd_for_r = np.interp(r * peak / cmd_max, amp, grid)
        ph_for_r = np.interp(cmd_for_r, grid, np.unwrap(np.angle(gain)))
        dpd = cls(r, cmd_for_r, ph_for_r)
        err = y - drive * gain_spline(knots, coeffs, cmd)
        dpd.fit_info = {
            "n_knots": n_knots,
            "cmd_max": cmd_max,
            "static_nmse_db": float(10.0 * np.log10(
                np.sum(np.abs(err) ** 2) / np.sum(np.abs(y) ** 2))),
        }
        return dpd

    # ------------------------------------------------------------ apply
    def predistort(self, env_cmd: np.ndarray
                   ) -> tuple[np.ndarray, np.ndarray]:
        """(predistorted envelope command, phase correction to subtract)."""
        e = np.clip(env_cmd, 0.0, 1.0)
        return (np.interp(e, self.amp_in, self.amp_out),
                np.interp(e, self.amp_in, self.phase_corr))
