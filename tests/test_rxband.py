"""RX-band noise: the analytic budgets, checked against the time domain.

The budgets used to be taken on trust, on the stated ground that levels
this low are beyond what a PSD estimate resolves on a feasible record.
They are not: these tests read -140 to -155 dBc/Hz floors off a second of
simulation.  What the time domain cannot do is see past half its own
sample rate, and what it shows below that is the aliased spectrum -- so
the ADPLL checks rebuild the engine's continuous-time waveform first.
"""
from dataclasses import replace

import numpy as np
import pytest
from scipy.signal import welch

from polartx.metrics.rxband import adpll_rxband, dtc_rxband
from polartx.phasemod import ADPLLTwoPoint
from polartx.presets import lte20_adpll, wifi_dtc
from polartx.vendor.pllsim.arch.adpll import ADPLL

SETTLED = 4000          # samples dropped after the engine's own settling


def _ldbc(phase_err, fs, offsets, nper=1024, rel=0.03):
    """L(f) of a phase-error record, averaged over +-rel of each offset."""
    f, pxx = welch(phase_err - phase_err.mean(), fs=fs, nperseg=nper,
                   noverlap=nper // 2, detrend="linear")
    out = []
    for o in offsets:
        band = (f > (1 - rel) * o) & (f < (1 + rel) * o)
        assert band.any(), f"no PSD bin within {rel:.0%} of {o:g} Hz"
        out.append(10 * np.log10(pxx[band].mean() / 2.0))
    return np.array(out)


def _ldbc_continuous(phase_err, fref, offsets, m=8):
    """The same for the engine's continuous-time waveform.  The DCO's
    tuning word, and the modulation with it, is held for a reference
    cycle, so the phase error between two reference instants is the
    straight line joining them -- exactly, not as an approximation."""
    fine = np.interp(np.arange(phase_err.size * m) / m,
                     np.arange(phase_err.size), phase_err)
    return _ldbc(fine, fref * m, offsets, nper=1024 * m)


@pytest.fixture(scope="module")
def lte():
    p = lte20_adpll(dpd=False, mode="event")
    cmd = lte20_adpll(dpd=False).tx.run(
        p.make_waveform(n_symbols=10, seed=0), noise=False).phase_cmd
    return p.tx.phasemod, cmd


def _event(pm, cfg):
    return ADPLLTwoPoint(ADPLL(cfg), mode="event",
                         settle_cycles=pm.settle_cycles)


def _without_dco_noise(cfg, **kw):
    """The engine has the oscillator's own noise only at reference
    instants, so nothing it produces says what that noise does between
    them.  Set aside, everything left reaches the output through the
    tuning word, which the engine does have in continuous time."""
    return replace(cfg, osc=replace(cfg.osc, pn_dbchz=-250.0,
                                    pn_floor_dbchz=-300.0, **kw))


# ------------------------------------------------------------ open-loop DTC

def test_dtc_rxband_components():
    cfg = wifi_dtc(bw=160e6).tx.phasemod.cfg
    out = dtc_rxband(cfg, 640e6, offsets_hz=(45e6, 120e6))
    assert -170.0 < out[45e6]["ldbc_hz"] < -120.0
    # dither-shaped quantization rises with offset; LO Leeson falls -
    # both present, so just require sane bounded levels
    assert -170.0 < out[120e6]["ldbc_hz"] < -120.0


def test_dtc_phase_path_reads_its_budget_in_the_time_domain():
    """Quantization, dither, jitter and LO noise, as the chain produces
    them: the phase the modulator put out against the phase it was
    asked for.  Its grid is its own rate, so the sampled record is the
    whole story here."""
    p = wifi_dtc(bw=160e6)
    r = p.tx.run(p.make_waveform(n_symbols=12, seed=0), noise=True, seed=1)
    offs = (45e6, 120e6, 300e6)
    err = np.angle(np.exp(1j * (r.phase_out - r.phase_cmd)))
    got = _ldbc(err, r.fs, offs)
    want = dtc_rxband(p.tx.phasemod.cfg, r.fs, offsets_hz=offs)
    for o, g in zip(offs, got):
        assert abs(g - want[o]["ldbc_hz"]) < 1.0, o          # measured 0.1
    assert want[300e6]["ldbc_hz"] > want[45e6]["ldbc_hz"] + 1.0  # shaped


# -------------------------------------------------------------------- ADPLL

def test_adpll_rxband_is_a_continuous_time_budget(lte):
    pm, _ = lte
    fref = pm.pll.cfg.fref
    offs = (1e6, 20e6, 45e6, 80e6, 120e6)
    out = adpll_rxband(pm, offsets_hz=offs)
    vendored = pm.pll.analyze(np.array(offs)).pn_breakdown["total"]
    for o, s in zip(offs, vendored):
        assert out[o]["ldbc_hz_sampled_model"] == pytest.approx(
            10 * np.log10(s / 2.0), abs=1e-9)
        assert out[o]["beyond_fnyq"] == (o > fref / 2)
    # far inside the reference rate a held word and a sample are the same
    assert out[1e6]["ldbc_hz"] == pytest.approx(
        out[1e6]["ldbc_hz_sampled_model"], abs=0.05)
    # the hold only takes away, and takes more the further out
    gap = [out[o]["ldbc_hz_sampled_model"] - out[o]["ldbc_hz"] for o in offs]
    assert all(b > a for a, b in zip(gap, gap[1:]))          # 0/0.3/1.7/4.3/17
    assert gap[2] > 1.0 and gap[3] > 3.0
    assert out[20e6]["ldbc_hz"] > out[45e6]["ldbc_hz"] > out[80e6]["ldbc_hz"]
    # beyond fref/2 a loop acting once a cycle corrects nothing: the
    # oscillator term is its free-running curve, not the model's image dip
    free = pm.pll.cfg.osc.leeson("dco").psd(np.array([120e6]))[0]
    assert out[120e6]["breakdown"]["dco"] == pytest.approx(
        10 * np.log10(free / 2.0), abs=1e-9)
    assert out[120e6]["ldbc_hz"] == pytest.approx(
        out[120e6]["breakdown"]["dco"], abs=0.5)


def test_adpll_engine_on_a_carrier_reads_the_budget(lte):
    """The cross-check ROADMAP B3 said could not be afforded: the
    cycle-accurate engine against the linear budget, every source on,
    from 0.8 ms of signal.  Close to the carrier a held word and a
    sample agree, so the record is compared as it is."""
    pm, _ = lte
    fref = pm.pll.cfg.fref
    offs = (1e6, 3e6, 10e6, 20e6)
    m = pm.modulate(np.zeros(100_000), fref, noise=True, seed=1)
    got = _ldbc(m.phase_out[SETTLED:], fref, offs, rel=0.1)
    want = adpll_rxband(pm, offsets_hz=offs)
    for o, g in zip(offs, got):
        assert abs(g - want[o]["ldbc_hz"]) < 3.0, o    # -0.3/+0.3/+1.8/+0.3


def test_the_far_out_floor_is_that_of_a_held_tuning_word(lte):
    """LTE-20: the far-out floor is the DCO's quantization.  The engine's
    own continuous-time waveform sits on the held law, and by 80 MHz
    that is 7 dB under the vendored budget; next to fref the budget
    shows an image of the in-band noise that the waveform does not
    have at all."""
    pm, cmd = lte
    fref = pm.pll.cfg.fref
    quiet = _event(pm, _without_dco_noise(pm.pll.cfg))
    offs = (30e6, 45e6, 60e6, 80e6, 120e6)
    m = quiet.modulate(cmd, fref, noise=True, seed=1)
    got = dict(zip(offs, _ldbc_continuous(
        (m.phase_out - cmd)[SETTLED:], fref, offs)))
    want = adpll_rxband(quiet, offsets_hz=offs)
    for o in offs[:4]:
        assert abs(got[o] - want[o]["ldbc_hz"]) < 1.5, o     # measured 0.4-0.9
    assert got[80e6] < want[80e6]["ldbc_hz_sampled_model"] - 5.0     # 6.9
    assert got[120e6] < want[120e6]["ldbc_hz_sampled_model"] - 30.0  # 48


def test_the_hold_acts_twice_on_what_comes_through_the_tdc(lte):
    """A loop whose far-out floor is TDC quantization instead (20 ps
    TDC, a 30x finer DCO, quiet reference).  Sampled at the reference
    the engine reads the vendored budget, which is therefore a correct
    SAMPLED model of this path; in continuous time it reads sinc^4
    lower -- one sinc^2 for the held frequency, one for the phase that
    integrates it."""
    pm, cmd = lte
    c = pm.pll.cfg
    fref = c.fref
    cfg = replace(_without_dco_noise(c, gain=c.osc.gain / 30.0),
                  tdc=replace(c.tdc, t_res=20e-12, n_bits=5),
                  ref_pn_dbchz=-200.0)
    loop = _event(pm, cfg)
    offs = (20e6, 30e6, 45e6, 55e6)
    want = adpll_rxband(loop, offsets_hz=offs)
    assert want[45e6]["breakdown"]["tdc_quant"] == pytest.approx(
        want[45e6]["ldbc_hz"], abs=0.1)              # it is the floor
    m = loop.modulate(cmd, fref, noise=True, seed=1)
    err = (m.phase_out - cmd)[SETTLED:]
    sampled = _ldbc(err, fref, offs)
    held = _ldbc_continuous(err, fref, offs)
    for o, s, h in zip(offs, sampled, held):
        assert abs(s - want[o]["ldbc_hz_sampled_model"]) < 1.5, o   # 0.4
        assert abs(h - want[o]["ldbc_hz"]) < 1.5, o                 # 0.4
    assert sampled[2] - held[2] > 3.0                # measured 4.0 at 45 MHz
