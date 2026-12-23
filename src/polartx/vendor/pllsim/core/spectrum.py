# Vendored from pll_simulator@59c3adf: src/pllsim/core/spectrum.py
# Adapted-copy policy: see src/polartx/vendor/__init__.py
"""Phase-sequence spectrum estimation and spur extraction."""
from __future__ import annotations

import numpy as np
from scipy import signal as sps


def phase_psd(phase_rad: np.ndarray, fs: float, nfft: int | None = None,
              window: str = "hann", detrend: str = "linear"):
    """One-sided PSD of a phase sequence sampled at fs.

    Returns (f, s_phi) with s_phi in rad^2/Hz, directly comparable to the
    linear-model DSB S_phi.  `detrend='linear'` removes residual frequency
    offset (phase ramp) so it does not leak across the spectrum.
    """
    phase_rad = np.asarray(phase_rad, dtype=float)
    n = phase_rad.size
    if nfft is None:
        nfft = min(n, max(1024, n // 8))
    f, pxx = sps.welch(phase_rad, fs=fs, window=window, nperseg=nfft,
                       detrend=detrend, scaling="density")
    return f[1:], pxx[1:]


def periodogram_psd(phase_rad: np.ndarray, fs: float, detrend: str = "linear"):
    """Single full-length periodogram — best frequency resolution for spurs."""
    f, pxx = sps.periodogram(np.asarray(phase_rad, dtype=float), fs=fs,
                             window="blackmanharris", detrend=detrend,
                             scaling="density")
    return f[1:], pxx[1:]


#: How ``postprocess`` words the caveat on a line at half the record rate;
#: ``attach_fine`` removes the note by this phrase once an oversampled record
#: has re-read the line.
HALF_RATE_PHRASE = "is half the reference-edge record rate"


def at_half_rate(fo: float, fs: float, df: float) -> bool:
    """Whether an offset is the record's own Nyquist frequency."""
    return abs(fo - fs / 2.0) <= df / 2.0


def find_spurs(f: np.ndarray, s_phi: np.ndarray, expected_offsets,
               rbw_bins: int = 5, guard_bins: int = 20,
               fs: float | None = None) -> dict[float, float]:
    """Spur levels [dBc] at expected offset frequencies.

    Integrates the PSD over a +/-rbw_bins cluster around each offset, subtracts
    the local noise floor (median PSD in the surrounding guard band times the
    cluster width), and converts the residual discrete power to dBc:
        spur_dbc = 10*log10(P_spur/2)   (per sideband, DSB phase convention)

    ``fs`` is the record's sampling rate, and matters for one offset only: a
    line at fs/2.  There the two sidebands are the same bin, so a sequence
    A*(-1)^n carries A^2 where a tone of the same amplitude anywhere else
    carries A^2/2, and the level is P_spur/4.  Without ``fs`` the line reads
    3.01 dB high.  What that bin holds is still not the line alone: every odd
    multiple of fs/2 folds into it, in phase with the sampling instants
    (``postprocess`` says so on the result).
    """
    f = np.asarray(f, dtype=float)
    s = np.asarray(s_phi, dtype=float)
    df = f[1] - f[0] if f.size > 1 else 1.0
    out: dict[float, float] = {}
    for fo in np.atleast_1d(expected_offsets):
        idx = int(round((fo - f[0]) / df))
        if idx < 0 or idx >= f.size:
            out[float(fo)] = float("nan")
            continue
        lo = max(0, idx - rbw_bins)
        hi = min(f.size, idx + rbw_bins + 1)
        p_cluster = np.sum(s[lo:hi]) * df
        glo = max(0, idx - guard_bins)
        ghi = min(f.size, idx + guard_bins + 1)
        noise_bins = np.concatenate([s[glo:lo], s[hi:ghi]])
        noise = float(np.median(noise_bins)) if noise_bins.size else 0.0
        p_spur = p_cluster - noise * (hi - lo) * df
        if p_spur <= 0:
            out[float(fo)] = float("nan")   # below local noise floor
        else:
            sidebands = 4.0 if fs is not None and at_half_rate(fo, fs, df) else 2.0
            out[float(fo)] = float(10.0 * np.log10(p_spur / sidebands))
    return out
