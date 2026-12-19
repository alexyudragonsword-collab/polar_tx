"""The static model both extraction paths fit: a complex gain that
depends only on the drive amplitude.

    y ≈ u · G(a),        a = |u| / full scale in [0, 1]

``G`` is a cubic B-spline with complex coefficients, solved in closed
form.  It is used by ``measured.extract_polar_characteristics`` (a bench
capture of a PA/DPA) and by ``cal.polar_dpd.PolarDPD.fit`` (the chain's
own self-cal measurement), and the reasons it is this model and not a
binned AM-AM/AM-PM curve are the same in both places:

* ``G`` is fitted in the complex domain, so whatever of ``y`` the drive
  does not explain (noise, memory, a path skew) averages out.  The mean
  of ``|y|`` in an amplitude bin does not: the modulus of a disturbed
  sample is biased upward, most where the signal is smallest.
* It carries the phase as it is — no reference is removed and has to be
  put back.
* Every sample is weighted by its own amplitude instead of being paired
  with the centre of a bin it does not sit at the centre of, and nothing
  is dropped for being in a thinly populated bin.
* Where the measurement has no samples at all, the first-difference
  penalty (``HOLD``) makes the gain hold its nearest determined value
  rather than leaving the solve singular.

Measured numbers behind each of those are in ``cairn/measured-memory.md``
and ``cairn/polar-dpd-fit.md``.
"""
from __future__ import annotations

import numpy as np

from .vendor.padpd.pa import bspline_design_matrix
from .vendor.padpd.pa.base import lstsq_fit

#: relative weight of the first-difference penalty on the spline's
#: coefficients.  Far too small to move a coefficient the measurement
#: determines; it only decides the ones it does not (an amplitude range
#: with no samples): those hold their neighbour's gain or bridge a gap
#: linearly, instead of being left to a singular solve.
HOLD = 1e-9


def n_coefficients(n_knots: int) -> int:
    """Complex coefficients of a cubic gain spline on ``n_knots``
    breakpoints — what a caller checks its sample count against."""
    return n_knots + 2


def fit_gain_spline(drive: np.ndarray, y: np.ndarray, amp: np.ndarray,
                    n_knots: int) -> tuple[list[float], np.ndarray]:
    """Least-squares ``G`` with ``y ≈ drive · G(amp)``.

    ``amp`` is the amplitude the gain is indexed by, already normalized
    to [0, 1] of the caller's full scale (the caller decides what full
    scale is: a capture's peak, or the chain's command 1).  The
    breakpoints are uniform on [0, 1].  Returns ``(knots, coeffs)`` for
    ``gain_spline``.
    """
    if n_knots < 2:
        raise ValueError("n_knots must be >= 2")
    knots = [float(k) for k in np.linspace(0.0, 1.0, n_knots)]
    phi = (np.asarray(drive, complex)[:, None]
           * bspline_design_matrix(amp, knots, 3))
    coeffs = lstsq_fit(
        phi, np.asarray(y, complex),
        penalty=np.diff(np.eye(n_coefficients(n_knots)), axis=0),
        penalty_weight=HOLD)
    return knots, coeffs


def gain_spline(knots: list[float], coeffs: np.ndarray,
                amp: np.ndarray) -> np.ndarray:
    """``G`` at normalized amplitude ``amp`` (held at its end value
    above 1)."""
    return bspline_design_matrix(amp, knots, 3) @ coeffs
