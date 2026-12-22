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

Which is why ``adpll_rxband`` is a continuous-time budget and says so.
"""
from __future__ import annotations

import numpy as np

TWOPI = 2.0 * np.pi

#: The oscillator's own phase noise in the vendored budget; every other
#: term reaches the output through the tuning word.
_OSC_TERM = "dco"
#: Already carries one of the two sinc^2 factors of a held word (it is
#: written as frequency noise over f^2).
_HALF_HELD_TERM = "dco_quant"


def adpll_rxband(pm, offsets_hz=(45e6, 80e6, 120e6)) -> dict:
    """Continuous-time L(f) [dBc/Hz] of an ADPLLTwoPoint phase path.

    A receiver sees the continuous-time output.  The vendored budget
    (``analyze()``) is a discrete-time model sampled at the reference,
    and the two part company well below fref/2:

    * Everything the loop does reaches the DCO through a tuning word
      that is held for a reference cycle, so the phase it produces is
      piecewise linear between reference instants and its spectrum is
      the sampled one times ``sinc^4(f/fref)``.  The budget has none of
      that for the reference and TDC terms and half of it for the DCO
      quantization.  For LTE-20 (fref 122.88 MHz), where the DCO
      quantization sets the far-out floor, that term is 2.0 dB lower at
      45 MHz and 7.2 dB at 80 MHz; near fref the budget repeats the
      in-band noise as an image (-137 dBc/Hz at 120 MHz) that a held
      word does not have.
    * The oscillator's own noise is not sampled at all.  Below fref/2
      the budget's loop-shaped term stands; beyond it a loop acting once
      per cycle corrects nothing, and the term is the free-running
      Leeson curve (the budget dips it into the image instead).

    Checked against the cycle-accurate engine, whose waveform is exactly
    that held word (tests/test_rxband.py).  With the DCO's own noise set
    aside -- the engine has it only at reference instants -- and the
    waveform rebuilt in continuous time, it reads within 0.9 dB of this
    function at 30-80 MHz, 6.9 dB under the vendored budget at 80 MHz
    and 48 dB under its image at 120 MHz.  On a loop whose floor is TDC
    quantization the sampled record reads the vendored budget (0.4 dB)
    and the continuous one reads sinc^4 lower (0.4 dB): the budget is a
    correct SAMPLED model of that path.  The oscillator's own noise
    beyond fref/2 is a specification, not a result: no simulation here
    validates it.

    Returned per offset: ``ldbc_hz`` (continuous time, the number to
    use), ``ldbc_hz_sampled_model`` (the vendored budget as it stands),
    ``breakdown`` (continuous time, per source) and ``beyond_fnyq``.

    This is the budget of a LOCKED, MODULATED loop: the DCO quantization
    is taken as white, which modulation makes it (parked on a carrier
    the engine reads 1.3-1.7 dB less).  Within a few loop bandwidths a
    modulated loop also carries the TDC's period-normalization error
    (``ADPLLTwoPoint`` docstring), which grows as (df/f)^2 and is not in
    any budget: +8 dB at 1 MHz for LTE-20, gone by 30 MHz.
    """
    c = pm.pll.cfg
    fref = c.fref
    offs = np.asarray(list(offsets_hz), dtype=float)
    ana = pm.pll.analyze(offs)            # at the offsets, not interpolated
    hold = np.sinc(offs / fref) ** 2      # one sinc^2; a held phase has two
    free = c.osc.leeson(_OSC_TERM).psd(offs)
    beyond = offs > fref / 2
    terms = {}
    for name, s in ana.pn_breakdown.items():
        if name == "total":
            continue
        s = np.asarray(s, dtype=float)
        if name == _OSC_TERM:
            terms[name] = np.where(beyond, free, s)
        elif name == _HALF_HELD_TERM:
            terms[name] = s * hold
        else:
            terms[name] = s * hold * hold
    total = np.sum(list(terms.values()), axis=0)

    def db(s):
        return float(10.0 * np.log10(max(float(s), 1e-40) / 2.0))

    out = {}
    for i, off in enumerate(offsets_hz):
        out[off] = {
            "ldbc_hz": db(total[i]),
            "ldbc_hz_sampled_model": db(ana.pn_breakdown["total"][i]),
            "breakdown": {k: db(v[i]) for k, v in terms.items()},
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
