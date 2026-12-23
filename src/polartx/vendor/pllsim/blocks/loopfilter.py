# Vendored from pll_simulator@59c3adf: src/pllsim/blocks/loopfilter.py
# Adapted-copy policy: see src/polartx/vendor/__init__.py
"""Passive loop-filter state-space model with exact discrete-time updates.

Topologies (charge-pump drives node 1, vctrl taken at node 1):
  2nd order:  C2 from node1 to gnd, series (R2 + C1) from node1 to gnd
  3rd order:  2nd order + series R3 to node2 with C3 to gnd (vctrl at node2)

States are capacitor voltages.  The CP current is treated as an impulse of
charge dq per reference cycle near lock (|t_on| << Tref); during acquisition a
pulse-width-aware two-segment update is available (update_pulse).

Exact discretization: x(t+T) = e^{AT} x(t) + (charge impulse enters as an
instantaneous state jump dq/C_eff distributed by the input vector).

The three per-cycle updates are kernels (core.jit) over the state vector and
the precomputed matrices, shared with the analog engines' compiled loops.
They are written element by element on purpose: ``ad @ x`` goes to BLAS,
whose fused multiply-add differs from the explicit sum in the last bit for
about half of all 2x2 products, and the compiled and interpreted paths have
to agree bit for bit.
"""
from __future__ import annotations

import cmath
import math
from dataclasses import dataclass

import numpy as np
from scipy.linalg import expm
from scipy.signal import lfilter

from ..core.freqresp import FreqResponse
from ..core.jit import kernel
from ..core.noise import KB, NoisePath, ResistorNoise

RESISTOR_STREAM = 0x4C46
"""Second word of the seed the resistors' draws come from: their own stream,
so a run's other draws are the ones it made before the resistors were in it."""


@dataclass
class FilterDesign:
    """Component values; c3/r3 = 0 disables the third pole."""
    c1: float
    r2: float
    c2: float
    r3: float = 0.0
    c3: float = 0.0

    def __post_init__(self):
        if not self.c1 > 0 or not self.c2 > 0:
            raise ValueError(f"FilterDesign c1 and c2 must be positive, got c1={self.c1}, c2={self.c2}")
        if self.r2 < 0:
            raise ValueError(f"FilterDesign r2 cannot be negative, got {self.r2}")
        if (self.r3 > 0) != (self.c3 > 0) or self.r3 < 0 or self.c3 < 0:
            # order() reads "third pole present" as both positive; one of the
            # two set is a filter that reads as third-order and is not
            raise ValueError("FilterDesign r3 and c3 must both be positive (a "
                             f"third pole) or both zero, got r3={self.r3}, c3={self.c3}")

    @property
    def order(self) -> int:
        return 3 if (self.c3 > 0 and self.r3 > 0) else 2


@kernel
def cdiv(a: complex, b: complex) -> complex:
    """a / b in real arithmetic, CPython's algorithm (_Py_c_quot).

    Written out because the interpreted path reads the eigenvalues out of a
    numpy array, and numpy's complex division multiplies by a reciprocal
    where CPython and numba divide: one bit apart once in a few thousand
    cycles, which is enough to fail the bit-identity test.  Float ops on
    numpy scalars are IEEE-identical; complex division is the exception.
    """
    ar, ai, br, bi = a.real, a.imag, b.real, b.imag
    if abs(br) >= abs(bi):
        if br == 0.0:
            return complex(math.nan, math.nan)
        ratio = bi / br
        denom = br + bi * ratio
        return complex((ar + ai * ratio) / denom, (ai - ar * ratio) / denom)
    ratio = br / bi
    denom = br * ratio + bi
    return complex((ar * ratio + ai) / denom, (ai * ratio - ar) / denom)


@kernel
def cmag(z: complex) -> float:
    """|z| in real arithmetic, for a branch threshold.

    Not `abs(z)`: Cython lowers that to `cabs()`, and the NDK's clang -- unlike
    the host compiler, which only warns -- rejects the implicit declaration,
    so the Android APK's compiled half failed to build while everything else
    was green.  A plain sqrt is also the one form all three lowerings
    (CPython, numba, Cython) agree on: CPython's `abs(complex)` is libm
    `hypot`, `math.hypot` is CPython's own correctly-rounded version, and
    they differ in 48 of 100 000 draws.

    Only ever compared against a threshold here, so the last bit does not
    reach a result; the two branches it selects agree to 1e-16 where they
    meet (test_seg_integral_branches_agree_where_they_meet).  It would
    overflow above |z| ~ 1e154, which a passive RC filter's eigenvalues
    cannot reach.
    """
    return math.sqrt(z.real * z.real + z.imag * z.imag)


@kernel
def cexpm1(z: complex) -> complex:
    """expm1 of a complex number, computed the way numpy computes it."""
    s = math.sin(z.imag / 2.0)
    return complex(math.expm1(z.real) * math.cos(z.imag) - 2.0 * s * s,
                   math.exp(z.real) * math.sin(z.imag))


@kernel
def cphi1(z: complex) -> complex:
    """(e^z - 1) / z, the integral of e^{zs} over [0, 1].

    The integrator mode sits at z = 0, where the quotient is 0/0; expm1
    carries every other argument without cancellation.
    """
    if cmag(z) < 1e-8:
        return 1.0 + 0.5 * z + cdiv(z * z, complex(6.0, 0.0))
    return cdiv(cexpm1(z), z)


@kernel
def cphi2(z: complex) -> complex:
    """(e^z - 1 - z) / z^2, the integral of (1 - s) e^{zs} over [0, 1].

    What the *time integral* of a driven mode needs.  Below |z| = 0.5 the
    numerator is mostly cancellation (at 1e-4 it keeps eight digits of
    sixteen), so the series is used there: twenty terms leave 0.5^20/22!,
    far under one ulp.

    The series multiplies by 1/k rather than dividing by k: the interpreted
    path hands this a numpy complex scalar, and numpy's complex division is
    the one operation that is not bit-identical to CPython's and numba's
    (see cdiv).
    """
    if cmag(z) < 0.5:
        term = complex(0.5, 0.0)
        acc = term
        for k in range(3, 23):
            term = term * z * (1.0 / k)
            nxt = acc + term
            if nxt == acc:              # the integrator mode stops at once
                break
            acc = nxt
        return acc
    return cdiv(cexpm1(z) - z, z * z)


@kernel
def lf_impulse(x: np.ndarray, ad: np.ndarray, b: np.ndarray, dq: float,
               tmp: np.ndarray) -> None:
    """One tstep with the CP charge dq applied as an impulse at the start.

    Impulse response: state jump x += b * dq (b in 1/C units), then free
    evolution over tstep.  Valid when the CP on-time << tstep.  ``tmp`` is
    left holding the state just after the jump, which is what the step's
    mean output is a fixed row of (LoopFilter.cm).
    """
    n = x.shape[0]
    for i in range(n):
        tmp[i] = x[i] + b[i] * dq
    for i in range(n):
        s = 0.0
        for j in range(n):
            s += ad[i, j] * tmp[j]
        x[i] = s


@kernel
def lf_pulse(x: np.ndarray, ad: np.ndarray, b: np.ndarray, w: np.ndarray,
             v: np.ndarray, vinv: np.ndarray, vinv_b: np.ndarray, cm: np.ndarray,
             i_cp: float, t_on: float, tstep: float, tmp: np.ndarray,
             xe: np.ndarray) -> float:
    """One tstep with constant current i_cp for t_on, then free evolution.
    Returns the control voltage's MEAN over the step.

    The mean is what an oscillator integrates: its phase advances by
    2 pi Kvco times the time integral of the control voltage, not by the
    value the step happens to end on.  It is one more output row of the same
    exact discretisation (LoopFilter.cm for the free response; the driven
    part in closed form below), so it costs a dot product.

    For a mode with eigenvalue w, x' = w x + b i integrates to
    int x dt = (x(T) - x(0) - b Q) / w with Q the charge delivered: the
    integral comes free with the state.  That quotient is all cancellation
    when |w| T is small -- and 0/0 for the integrator -- so slow modes take
    the phi-functions instead.

    A is singular (the type-II integrator pole: total charge is conserved
    with zero input); the input integral is evaluated per eigenvalue with
    the d->0 limit handled explicitly.  For t_on << tstep the charge
    impulse approximation (precomputed e^{A T}) is exact to O(t_on/tau)
    and avoids the per-cycle eigen-reconstruction entirely.
    """
    t_on = min(abs(t_on), tstep)
    n = x.shape[0]
    if t_on < 0.02 * tstep:
        lf_impulse(x, ad, b, i_cp * t_on, tmp)
        m = 0.0
        for j in range(n):
            m += cm[j] * tmp[j]
        return m
    # e^{A t_on} and gamma = int_0^t e^{As} ds b via the eigenbasis;
    # (e^{wt}-1)/w cancels catastrophically for the near-zero (type-II)
    # eigenvalue, so use the Taylor branch there
    rest = tstep - t_on
    mean = 0j
    for k in range(n):
        wk = complex(w[k])      # see lf_drive_fine
        wt = wk * t_on
        ew = cmath.exp(wt)
        if cmag(wt) < 1e-8:
            g = t_on * (1.0 + wt / 2.0 + cdiv(wt * wt, complex(6.0, 0.0)))
        else:
            g = cdiv(ew - 1.0, wk)
        s = 0j
        for j in range(n):
            s += complex(vinv[k, j]) * x[j]
        drive = complex(vinv_b[k]) * i_cp
        val = ew * s + g * drive
        slow = cmag(wk) * tstep < 0.5
        integ = 0j
        if slow:
            # the free response and the driven one over the pulse, then
            # what the pulse left decaying
            integ = s * t_on * cphi1(wt) + drive * t_on * t_on * cphi2(wt)
        if rest > 0:
            wr = wk * rest
            if slow:
                integ += val * rest * cphi1(wr)
            val = cmath.exp(wr) * val
        if not slow:
            integ = cdiv(val - s - drive * t_on, wk)
        xe[k] = val
        mean += complex(v[n - 1, k]) * integ
    for i in range(n):
        s = 0j
        for j in range(n):
            s += v[i, j] * xe[j]
        x[i] = s.real
    return mean.real / tstep


@kernel
def seg_integral(t: float, a: float, b: float, wk: complex, tstep: float) -> complex:
    """(e^{w(t-a)+} - e^{w(t-b)+}) / w for one eigenvalue.

    The convolution of e^{At} with a unit current over [a, b], written so
    that both exponents are of *clipped elapsed* time and therefore never
    positive: the algebraically equivalent e^{wt}(e^{-wa} - e^{-wb})/w
    overflows for a fast pole, since e^{-w*tstep} is the reciprocal of a
    number the stable dynamics have already made tiny.  Clipping at zero
    also makes the term vanish identically before the segment starts.

    The type-II integrator sits exactly at w = 0, where the expression is
    0/0; that branch is the elapsed duration itself, plus one correction
    term for the case where |w*t| is merely small rather than zero.  One
    term is enough and the next would be unreachable: at the 1e-8 switch
    point the linear correction is already only ~6e-9 of the answer, so
    the quadratic one lands at ~1e-17 -- under the double-precision floor,
    where no test could tell it from nothing.
    """
    p = max(t - a, 0.0)
    q = max(t - b, 0.0)
    if cmag(wk) * tstep < 1e-8:
        return (p - q) + 0.5 * wk * (p * p - q * q)
    # expm1 rather than exp: for a slow pole the two exponentials are both
    # near 1 and their difference is all cancellation
    return cdiv(cexpm1(wk * p) - cexpm1(wk * q), wk)


@kernel
def lf_drive_fine(x: np.ndarray, w: np.ndarray, v: np.ndarray, vinv: np.ndarray,
                  vinv_b: np.ndarray, tstep: float, seg_amp: np.ndarray,
                  seg_dur: np.ndarray, n_seg: int, m: int, i_bias: float,
                  dq_impulse: float, out: np.ndarray, vm: np.ndarray,
                  xe0: np.ndarray, xe: np.ndarray) -> None:
    """One tstep driven by a piecewise-constant current, sampled m times.

    ``seg_amp``/``seg_dur`` hold ``n_seg`` (amplitude [A], duration [s])
    segments applied back to back from the start of the step; ``i_bias``
    (leakage) flows for the whole step and ``dq_impulse`` (noise charge)
    lands at t=0.  Samples are written to ``out`` (length m) at the END of
    each of the m equal sub-intervals, so the last one is the state the
    step leaves behind.  ``vm`` (length m) gets the MEAN of the output over
    each sub-interval -- the quantity an oscillator integrates; its own
    mean is the whole step's, whatever m is.

    Sampling inside the step is what makes the reference spur visible: the
    control node's ripple lives entirely within one reference period, so a
    record taken once per reference edge sees one point on it and reports no
    ripple at all.  The segments matter for the same reason -- see
    ChargePump.segments.

    Evaluated in closed form at all m sample times rather than by stepping.
    The system is LTI and diagonal in the eigenbasis, so each segment's
    contribution at time t is a difference of two exponentials of *elapsed*
    time -- see seg_integral.
    """
    # clip the drive to one step and build sub-interval boundaries
    amp2 = np.empty(n_seg + 1)
    dur2 = np.empty(n_seg + 1)
    used = 0.0
    ns = 0
    for sg in range(n_seg):
        dur = min(max(seg_dur[sg], 0.0), tstep - used)
        if dur <= 0.0:
            break
        amp2[ns] = seg_amp[sg] + i_bias
        dur2[ns] = dur
        ns += 1
        used += dur
    if used < tstep:
        amp2[ns] = i_bias
        dur2[ns] = tstep - used
        ns += 1
    n = x.shape[0]
    for k in range(n):
        s = 0j
        for j in range(n):
            s += vinv[k, j] * x[j]
        xe0[k] = s + vinv_b[k] * dq_impulse
    theta_prev = 0.0
    for si in range(m):
        t = tstep * (si + 1) / m
        # charge delivered up to t (the impulse is already in xe0)
        qsum = 0.0
        start = 0.0
        for sg in range(ns):
            qsum += amp2[sg] * min(max(t - start, 0.0), dur2[sg])
            start += dur2[sg]
        theta = 0j              # time integral of the output from 0 to t
        for k in range(n):
            # plain complex, not numpy scalars: the same arithmetic (only
            # division differs, and that goes through cdiv) at a third of
            # the interpreter's cost; a no-op when compiled
            wk = complex(w[k])
            x0 = complex(xe0[k])
            bk = complex(vinv_b[k])
            acc = 0j
            start = 0.0
            for sg in range(ns):
                a = amp2[sg]
                if a != 0.0:
                    acc += a * seg_integral(t, start, start + dur2[sg], wk, tstep)
                start += dur2[sg]
            xk = cmath.exp(t * wk) * x0 + bk * acc
            xe[k] = xk
            z = wk * t
            if cmag(z) >= 0.5:
                # x' = w x + b i, so the integral comes with the state
                th = cdiv(xk - x0 - bk * qsum, wk)
            else:
                # ... except where that quotient is all cancellation.  Each
                # segment contributes F(t - its start) - F(t - its end) with
                # F(u) = u^2 phi2(w u), and one segment's end is the next
                # one's start, so the sum telescopes onto the steps in the
                # current
                iacc = 0j
                start = 0.0
                a_prev = 0.0
                for sg in range(ns):
                    p = t - start
                    if p <= 0.0:
                        break
                    a = amp2[sg]
                    if a != a_prev:
                        iacc += (a - a_prev) * (p * p * cphi2(wk * p))
                    a_prev = a
                    start += dur2[sg]
                th = x0 * t * cphi1(z) + bk * iacc
            theta += complex(v[n - 1, k]) * th
        s = 0j
        for j in range(n):
            s += v[n - 1, j] * xe[j]
        out[si] = s.real
        vm[si] = (theta.real - theta_prev) * m / tstep
        theta_prev = theta.real
    for i in range(n):
        s = 0j
        for j in range(n):
            s += v[i, j] * xe[j]
        x[i] = s.real


def pulse_response(f: np.ndarray, tau: float) -> np.ndarray:
    """(1 - e^{-s tau}) / (s tau) at s = j2πf: a unit charge delivered as a
    rectangular pulse of width tau instead of an impulse.  Unity at DC, a
    delay of tau/2 to first order."""
    x = 2j * np.pi * np.asarray(f, dtype=float) * max(float(tau), 0.0)
    out = np.ones(x.shape, dtype=complex)
    nz = np.abs(x) > 1e-12
    out[nz] = -np.expm1(-x[nz]) / x[nz]
    return out


def _psd_factor(q: np.ndarray) -> np.ndarray:
    """L with L L^T = q for a covariance that may be singular (the phase
    row is nearly dependent on the modes when a pole is far above 1/tstep,
    where Cholesky gives up)."""
    w, v = np.linalg.eigh(0.5 * (q + q.T))
    return v * np.sqrt(np.clip(w, 0.0, None))


class LoopFilter:
    """Exact discrete state-space integrator for the passive CP filter."""

    def __init__(self, design: FilterDesign, tstep: float):
        self.d = design
        self.tstep = tstep
        self._build()

    def _build(self):
        d = self.d
        if d.order == 2:
            # states: v1 (C1 voltage), v2 (C2 = node voltage)
            # node eq: i_in = C2 dv2/dt + (v2 - v1)/R2 ; C1 dv1/dt = (v2 - v1)/R2
            a = np.array([
                [-1.0 / (d.r2 * d.c1), 1.0 / (d.r2 * d.c1)],
                [1.0 / (d.r2 * d.c2), -1.0 / (d.r2 * d.c2)],
            ])
            b = np.array([0.0, 1.0 / d.c2])       # per amp of input current
            c = np.array([0.0, 1.0])              # vctrl = v2 (node voltage)
        else:
            # states: v1 (C1), v2 (C2 node), v3 (C3 node = vctrl)
            a = np.array([
                [-1.0 / (d.r2 * d.c1), 1.0 / (d.r2 * d.c1), 0.0],
                [1.0 / (d.r2 * d.c2), -1.0 / d.c2 * (1.0 / d.r2 + 1.0 / d.r3), 1.0 / (d.r3 * d.c2)],
                [0.0, 1.0 / (d.r3 * d.c3), -1.0 / (d.r3 * d.c3)],
            ])
            b = np.array([0.0, 1.0 / d.c2, 0.0])
            c = np.array([0.0, 0.0, 1.0])
        self.a, self.b, self.c = a, b, c
        self.ad = expm(a * self.tstep)
        n = a.shape[0]
        self.x = np.zeros(n)
        # eigendecomposition for cheap per-cycle e^{At}: A = V diag(w) V^-1
        # (passive RC: distinct eigenvalues incl. the type-II zero eigenvalue);
        # kept complex whatever eig returns, so the kernels see one dtype
        w, v = np.linalg.eig(a)
        self._w = np.asarray(w, dtype=complex)
        self._v = np.asarray(v, dtype=complex)
        self._vinv = np.asarray(np.linalg.inv(v), dtype=complex)
        self._vinv_b = np.asarray(self._vinv @ b, dtype=complex)
        # the mean of the output over one free step, as a row on the state
        # the step starts from: (1/T) C int_0^T e^{As} ds
        phi = np.array([cphi1(complex(wk) * self.tstep) for wk in self._w])
        self.cm = np.ascontiguousarray(((self._v[n - 1] * phi) @ self._vinv).real)
        self.vmean = 0.0
        # scratch for the kernels
        self._tmp = np.empty(n)
        self._xe = np.empty(n, dtype=complex)
        self._xe0 = np.empty(n, dtype=complex)

    def reset(self, vctrl: float = 0.0):
        self.x[:] = vctrl
        self.vmean = float(vctrl)

    @property
    def vctrl(self) -> float:
        # both topologies take vctrl at the last state (C @ x == x[-1])
        return float(self.x[-1])

    def update_impulse(self, dq: float) -> float:
        """One tstep with the CP charge dq applied as an impulse at the start."""
        lf_impulse(self.x, self.ad, self.b, float(dq), self._tmp)
        self.vmean = float(self.cm @ self._tmp)
        return self.vctrl

    def update_pulse(self, i_cp: float, t_on: float) -> float:
        """One tstep with constant current i_cp for t_on, then free evolution.
        Returns the voltage the step ends on; its mean over the step is left
        in ``vmean``."""
        self.vmean = lf_pulse(self.x, self.ad, self.b, self._w, self._v, self._vinv,
                              self._vinv_b, self.cm, float(i_cp), float(t_on),
                              self.tstep, self._tmp, self._xe)
        return self.vctrl

    def drive_fine(self, segments, m: int, i_bias: float = 0.0,
                   dq_impulse: float = 0.0) -> np.ndarray:
        """One tstep driven by a piecewise-constant current, sampled m times;
        see lf_drive_fine.  Returns the m end-of-sub-interval samples; the m
        sub-interval means are left in ``vmean_fine``."""
        m = max(int(m), 1)
        segs = list(segments)
        amp = np.array([float(a) for a, _ in segs], dtype=float)
        dur = np.array([float(d) for _, d in segs], dtype=float)
        out = np.empty(m)
        self.vmean_fine = np.empty(m)
        lf_drive_fine(self.x, self._w, self._v, self._vinv, self._vinv_b,
                      self.tstep, amp, dur, len(segs), m, float(i_bias),
                      float(dq_impulse), out, self.vmean_fine, self._xe0, self._xe)
        self.vmean = float(np.mean(self.vmean_fine))
        return out

    def _seg_integral(self, t: np.ndarray, a: float, b: float) -> np.ndarray:
        """seg_integral over a vector of sample times, one column per
        eigenvalue -- the array form the branch-agreement test drives."""
        t = np.asarray(t, dtype=float)
        out = np.empty((t.size, self._w.size), dtype=complex)
        for i, ti in enumerate(t):
            for k, wk in enumerate(self._w):
                out[i, k] = seg_integral(float(ti), float(a), float(b), complex(wk),
                                         self.tstep)
        return out

    # --------------------------------------------------------- resistor noise
    # One description of the resistors' thermal noise for both domains.  Each
    # resistor carries an EMF in series with it, white, 4kTR one-sided
    # (2kTR two-sided, which is what a time-domain intensity is).  It is a
    # *continuous* source: nothing samples it, so there is no per-cycle
    # charge convention to pick and no factor of 2 to get wrong.
    def resistor_inputs(self) -> tuple[list[str], np.ndarray, list[float]]:
        """(names, G, ohms): column k of G is how resistor k's EMF enters
        dx/dt.  R2's EMF drives the current through the R2-C1 branch, so it
        charges C1 and discharges the node by the same charge; R3's moves
        charge between the two nodes.  Either way the total charge is left
        alone -- every column is orthogonal to (C1, C2, C3), which is why
        the type-II integrator mode is never excited."""
        d = self.d
        if d.order == 2:
            return (["r2"], np.array([[1.0 / (d.r2 * d.c1)],
                                      [-1.0 / (d.r2 * d.c2)]]), [d.r2])
        return (["r2", "r3"],
                np.array([[1.0 / (d.r2 * d.c1), 0.0],
                          [-1.0 / (d.r2 * d.c2), -1.0 / (d.r3 * d.c2)],
                          [0.0, 1.0 / (d.r3 * d.c3)]]), [d.r2, d.r3])

    def resistor_tf(self, f: np.ndarray, which: str) -> np.ndarray:
        """Resistor EMF -> vctrl [V/V], exact: C (jwI - A)^-1 g.

        The whole filter loads the resistor here.  The expressions this
        replaces took R2's noise at node 1 of a filter with no third pole,
        and R3's as if node 1 were a short: 12 % high on the stock CPPLL's
        R2 term."""
        names, g, _ = self.resistor_inputs()
        gk = g[:, names.index(which)]
        w = 2j * np.pi * np.asarray(f, dtype=float)
        n = self.a.shape[0]
        lhs = w.reshape(-1, 1, 1) * np.eye(n) - self.a
        x = np.linalg.solve(lhs, np.broadcast_to(gk.reshape(1, n, 1), (w.size, n, 1)))
        return (x[:, :, 0] @ self.c).reshape(w.shape)

    def resistor_paths(self, f: np.ndarray, temp_k: float,
                       tail: FreqResponse) -> list[NoisePath]:
        """One linear path per resistor, ``lf_r2`` and (third order)
        ``lf_r3``: its 4kTR, the exact transfer to vctrl, then ``tail`` --
        whatever the loop does to a control-voltage disturbance."""
        names, _, ohms = self.resistor_inputs()
        return [NoisePath(ResistorNoise(name=f"lf_{nm}", unit="V^2/Hz", r_ohm=r,
                                        temp_k=temp_k),
                          FreqResponse(f, self.resistor_tf(f, nm)) * tail)
                for nm, r in zip(names, ohms, strict=True)]

    def _resistor_step(self, kvco_hz_v: float, temp_k: float
                       ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """The resistors' noise over one tstep, in the filter's own modes.

        With y the amplitudes of the decaying modes and theta the open-loop
        VCO phase the control-voltage noise integrates to (theta' = 2 pi K
        vctrl), one step is exactly

            y[k+1]   = decay * y[k] + w[k]
            dtheta[k] = carry . y[k] + u[k]

        with (w, u) jointly Gaussian, covariance ``qd``, independent from
        step to step.  ``p0`` is the stationary covariance of y.  Nothing is
        held or sampled inside the step: the phase is the integral of the
        continuous voltage, which is the point (adding the noise to the
        capacitor voltages once a cycle, where the engines read them, aliases
        R3's wideband part into the loop -- measured 61 fs for 45).
        """
        _, g, ohms = self.resistor_inputs()
        lam_all = self._w.real
        live = np.abs(lam_all) > 1e-9 * np.max(np.abs(lam_all))
        lam = lam_all[live]
        gam = self._vinv.real[live] @ g
        s = gam @ np.diag([2.0 * KB * temp_k * r for r in ohms]) @ gam.T
        t = self.tstep
        # kappa * (C V)_i / lambda_i: phase per unit of int (e^{lambda u} - 1)
        cg = (self.c @ self._v.real)[live] * (2.0 * np.pi * kvco_hz_v) / lam
        lsum = lam[:, None] + lam[None, :]
        m = lam.size
        qd = np.empty((m + 1, m + 1))
        qd[:m, :m] = s * (np.expm1(lsum * t) / lsum)
        # the two integrals with (e^{lambda u} - 1) in them cancel in closed
        # form when a mode is slow against the step, so they are done by
        # Gauss-Legendre on panels graded toward u = 0, with expm1: smooth on
        # every panel whatever |lambda| t is
        xg, wg = np.polynomial.legendre.leggauss(10)
        edges = np.concatenate([[0.0], np.geomspace(t * 1e-9, t, 240)])
        half = 0.5 * np.diff(edges)
        u = (half[:, None] * xg[None, :] + 0.5 * (edges[:-1] + edges[1:])[:, None]).ravel()
        wu = (half[:, None] * wg[None, :]).ravel()
        ex = np.exp(lam[:, None] * u[None, :])             # (m, nodes)
        em = np.expm1(lam[:, None] * u[None, :])
        j_cross = (ex * wu) @ em.T                         # int e^{li u}(e^{lj u}-1)
        j_var = (em * wu) @ em.T                           # int (e^{li u}-1)(e^{lj u}-1)
        qd[:m, m] = qd[m, :m] = (s * j_cross) @ cg
        qd[m, m] = cg @ (s * j_var) @ cg
        decay = np.exp(lam * t)
        return decay, cg * (decay - 1.0), qd, -s / lsum

    def resistor_phase(self, n_cycles: int, kvco_hz_v: float, temp_k: float,
                       rng: np.random.Generator) -> np.ndarray:
        """Open-loop VCO phase [rad] the resistors' noise has accumulated by
        the end of each cycle -- cumulative, the shape OscModel.noise_steps
        returns, so an engine adds the two and its kernel is untouched.

        ``kvco_hz_v`` is the tuning slope where the loop parks.  The noise is
        microvolts, so the law's curvature does not come into it; a run still
        acquiring sees the slope of its lock point, not of where it is.
        The filter starts in thermal equilibrium (a draw from ``p0``), not
        from rest, so there is no warm-up in the record."""
        decay, carry, qd, p0 = self._resistor_step(kvco_hz_v, temp_k)
        m = decay.size
        y0 = _psd_factor(p0) @ rng.standard_normal(m)
        xi = rng.standard_normal((n_cycles, m + 1)) @ _psd_factor(qd).T
        dtheta = xi[:, m].copy()
        drive = np.empty(n_cycles)
        for i in range(m):
            drive[0] = y0[i]
            drive[1:] = xi[:-1, i]
            dtheta += carry[i] * lfilter([1.0], [1.0, -decay[i]], drive)
        return np.cumsum(dtheta)

    # ------------------------------------------------------------ freq domain
    def transimpedance(self, f: np.ndarray) -> np.ndarray:
        """Z(f) = C (jwI - A)^-1 B  [V/A], vectorized over the grid."""
        w = 2j * np.pi * np.asarray(f, dtype=float)
        n = self.a.shape[0]
        z = np.empty(w.shape, dtype=complex)
        eye = np.eye(n)
        for i, wi in enumerate(w):
            z[i] = self.c @ np.linalg.solve(wi * eye - self.a, self.b)
        return z

    def charge_mean_tf_z(self, f: np.ndarray, tau: float = 0.0) -> np.ndarray:
        """Exact discrete transfer [V/C] at z = e^{j2πf·tstep} from the charge
        of a cycle to the control voltage's MEAN over that cycle.

        The charge arrives as a rectangular pulse of width ``tau`` starting
        at the sample (tau = 0: an impulse).  The mean is what the loop
        closes through: the oscillator's phase at the next sample is ahead
        by 2 pi Kvco tstep times it.  In the eigenbasis, per unit charge,

            s[n+1] = e^{wT} s[n] + vinv_b e^{w(T-tau)} phi1(w tau)
            mean[n] = sum_k V[-1,k] (phi1(wT) s[n] + vinv_b g_k)
            g_k = (T^2 phi2(wT) - (T-tau)^2 phi2(w(T-tau))) / (tau T)

        which is lf_pulse's arithmetic, so the engine and the model cannot
        drift apart.  Against charge_tf_z, which takes the voltage the cycle
        ENDS on: equal when every time constant is long against tstep, and
        up to tens of percent apart when the ripple pole (R2 C2) is about
        one period.
        """
        t = self.tstep
        tau = min(max(float(tau), 0.0), t)
        z = np.exp(2j * np.pi * np.asarray(f, dtype=float) * t)
        out = np.zeros(z.shape, dtype=complex)
        for k, wk in enumerate(self._w):
            wk = complex(wk)
            p1 = cphi1(wk * t)
            if tau > 0.0:
                beta = np.exp(wk * (t - tau)) * cphi1(wk * tau)
                g = (t * t * cphi2(wk * t)
                     - (t - tau) ** 2 * cphi2(wk * (t - tau))) / (tau * t)
            else:
                beta = np.exp(wk * t)
                g = p1
            out = out + self._v[-1, k] * self._vinv_b[k] * (
                p1 * beta / (z - np.exp(wk * t)) + g)
        return out

    def charge_tf_z(self, f: np.ndarray) -> np.ndarray:
        """Exact discrete charge -> vctrl transfer [V/C] at z = e^{j2πf·tstep}.

        Matches update_impulse exactly: x[n] = Ad (x[n-1] + b dq[n])
        => H(z) = C (I - Ad z^-1)^-1 Ad b.  Use this for loops with aggressive
        BW/fref ratios where the continuous 1/s approximation misses the
        sampled-loop rolloff.
        """
        zinv = np.exp(-2j * np.pi * np.asarray(f, dtype=float) * self.tstep)
        n = self.a.shape[0]
        adb = self.ad @ self.b
        eye = np.eye(n)
        out = np.empty(zinv.shape, dtype=complex)
        for i, zi in enumerate(zinv):
            out[i] = self.c @ np.linalg.solve(eye - self.ad * zi, adb)
        return out
