"""RX-band noise at the duplex offset — the classic FDD polar-TX budget.

At 45-120 MHz duplex spacing the TX's own phase noise lands in its
receiver's band.  The numbers here are analytic budgets (pllsim
convention: S_phi is double-sideband, L(f) = S_phi/2), and they are
cross-checked against the time domain by tests/test_rxband.py.

That check is cheap.  This module used to say that -150 dBc/Hz-class
levels are "far below what Welch on feasible record lengths resolves";
that was never measured and is not so.  Working on the phase error
itself there is no carrier to leak, and a hundred averages settle a
flat floor to +-0.6 dB: the open-loop DTC path reads within 0.2 dB of
its budget at 45-300 MHz from 0.06 s of simulation, the cycle-accurate
ADPLL within 1.8 dB at 1-20 MHz from 0.4 s.  What limits the time
domain is not the record but the grid: an engine stepping once per
reference cycle says nothing direct about offsets beyond fref/2, and
what its samples say below that is the ALIASED spectrum.

Which is why ``adpll_rxband`` is a continuous-time budget and says so,
and why it returns the reference-rate reading beside it.  Both come
from the vendored ``analyze()``, which has told them apart since
pll_simulator 59c3adf.
"""
from __future__ import annotations

import numpy as np

TWOPI = 2.0 * np.pi


def adpll_rxband(pm, offsets_hz=(45e6, 80e6, 120e6)) -> dict:
    """Continuous-time L(f) [dBc/Hz] of an ADPLLTwoPoint phase path.

    A receiver sees the continuous-time output, and that is what the
    vendored ``analyze().pn_breakdown`` reports since pll_simulator
    59c3adf (pll_simulator#94, raised from here): the loop reaches the
    DCO through a tuning word it holds for a reference cycle, so
    everything that comes through the word is its reference-rate
    sequence times ``sinc^4(f/fref)``, and the oscillator's own noise
    passes directly, less what the held correction takes back.  This
    function used to apply that hold itself, on top of a budget that
    had none; the two were written independently and agree within
    0.04 dB from 1 to 200 MHz on the LTE-20 loop.  It now reads the
    budget as it stands.

    The same loop has a second spectrum, the phase AT the reference
    instants (``analyze().pn_sampled``): what the TDC sees and what a
    record taken once per cycle holds.  It is periodic in fref, and it
    is above the output toward fref/2 -- 3.6 dB at 45 MHz for LTE-20
    (fref 122.88 MHz), where the DCO's quantization sets the floor.

    Checked against the cycle-accurate engine under LTE modulation
    (tests/test_rxband.py): its record reads ``pn_sampled`` within
    0.6 dB at 30-55 MHz, and its waveform rebuilt in continuous time --
    the straight line between reference instants, which is exactly what
    a held word produces -- reads this function within 0.5 dB.  On a
    loop whose floor is TDC quantization the two readings are 4 dB
    apart at 45 MHz and each is met within 0.4 dB.  The oscillator's
    own noise beyond fref/2 is checked upstream against a loop stepped
    inside the period, not here: the engine has it only at the
    reference instants.

    Returned per offset: ``ldbc_hz`` (continuous time, the number to
    use), ``ldbc_hz_sampled_model`` (the reference-rate record; beyond
    fref/2 it is the record's alias of ``f - fref``, not a level a
    receiver sees), ``breakdown`` (continuous time, per source) and
    ``beyond_fnyq``.

    This is the budget of a LOCKED, MODULATED loop: the DCO quantization
    is taken as white, which modulation makes it.  Parked on a carrier
    the tuning word moves much less than an LSB per cycle, the dither's
    error is correlated from one cycle to the next, and the engine reads
    1.5-2.9 dB UNDER both readings at 30-55 MHz (and 1.5 dB over at
    10 MHz).  Within a few loop bandwidths a modulated loop also carries
    the TDC's period-normalization error (``ADPLLTwoPoint`` docstring),
    which grows as (df/f)^2 and is not in any budget: +8 dB at 1 MHz
    for LTE-20, gone by 30 MHz.
    """
    fref = pm.pll.cfg.fref
    offs = np.asarray(list(offsets_hz), dtype=float)
    ana = pm.pll.analyze(offs)            # at the offsets, not interpolated
    if ana.pn_sampled is None:
        raise ValueError("the vendored analyze() returned no reference-rate "
                         "reading (pn_sampled); this budget needs both")
    beyond = offs > fref / 2

    def db(s):
        return float(10.0 * np.log10(max(float(s), 1e-40) / 2.0))

    out = {}
    for i, off in enumerate(offsets_hz):
        out[off] = {
            "ldbc_hz": db(ana.pn_breakdown["total"][i]),
            "ldbc_hz_sampled_model": db(ana.pn_sampled["total"][i]),
            "breakdown": {k: db(v[i]) for k, v in ana.pn_breakdown.items()
                          if k != "total"},
            "beyond_fnyq": bool(beyond[i]),
        }
    return out


def dtc_rxband(cfg, fs_bb: float, offsets_hz=(45e6, 80e6, 120e6)) -> dict:
    """L(f) [dBc/Hz] of the open-loop DTC phase path: locked-LO Leeson
    plus the (flat or dither-shaped) phase-quantization floor and the
    white jitter floor, all far-out."""
    out = {}
    q = cfg.lsb_rad
    for off in offsets_hz:
        s = 0.0
        if cfg.lo_pn is not None:
            s += float(cfg.lo_pn.leeson("lo").psd(
                np.array([max(off, cfg.lo_loop_bw)]))[0])
        s_q = q * q / 12.0 * 2.0 / fs_bb          # DSB white
        if cfg.dither:
            s_q *= 4.0 * np.sin(np.pi * off / fs_bb) ** 2
        s += s_q
        if cfg.jitter_rms_s > 0.0:
            s += (TWOPI * cfg.fout * cfg.jitter_rms_s) ** 2 * 2.0 / fs_bb
        out[off] = {"ldbc_hz": float(10 * np.log10(s / 2.0))}
    return out
