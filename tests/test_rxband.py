"""RX-band noise: the analytic budgets, checked against the time domain.

The budgets used to be taken on trust, on the stated ground that levels
this low are beyond what a PSD estimate resolves on a feasible record.
They are not: these tests read -140 to -155 dBc/Hz floors off a second of
simulation.  What the time domain cannot do is see past half its own
sample rate, and what it shows below that is the aliased spectrum -- so
the ADPLL checks read the engine twice: its record against the budget's
reference-rate reading, and its waveform rebuilt in continuous time
against the output's.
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

def test_adpll_rxband_returns_the_output_and_the_record(lte):
    """Two spectra of one loop.  Far inside the reference rate they are
    the same; toward fref/2 the output falls under the record, by the
    hold of the tuning word; beyond fref/2 the record only repeats."""
    pm, _ = lte
    fref = pm.pll.cfg.fref
    offs = (1e6, 20e6, 45e6, 60e6, 80e6, 120e6)
    out = adpll_rxband(pm, offsets_hz=offs)
    ana = pm.pll.analyze(np.array(offs))
    for i, o in enumerate(offs):
        assert out[o]["ldbc_hz"] == pytest.approx(
            10 * np.log10(ana.pn_breakdown["total"][i] / 2.0), abs=1e-9)
        assert out[o]["ldbc_hz_sampled_model"] == pytest.approx(
            10 * np.log10(ana.pn_sampled["total"][i] / 2.0), abs=1e-9)
        assert out[o]["beyond_fnyq"] == (o > fref / 2)
        # the per-source lines are the output's, and add up to it
        parts = 10 * np.log10(sum(10 ** (v / 10)
                                  for v in out[o]["breakdown"].values()))
        assert parts == pytest.approx(out[o]["ldbc_hz"], abs=1e-6)
    assert out[1e6]["ldbc_hz"] == pytest.approx(
        out[1e6]["ldbc_hz_sampled_model"], abs=0.05)
    gap = [out[o]["ldbc_hz_sampled_model"] - out[o]["ldbc_hz"] for o in offs]
    assert all(b > a for a, b in zip(gap, gap[1:]))      # 0/0.7/3.6/6.4/10.6/26
    assert 2.5 < gap[2] < 5.0                            # 45 MHz: measured 3.6
    # a sequence at fref cannot tell 80 MHz from fref - 80 MHz ...
    alias = adpll_rxband(pm, offsets_hz=(fref - 80e6,))[fref - 80e6]
    assert out[80e6]["ldbc_hz_sampled_model"] == pytest.approx(
        alias["ldbc_hz_sampled_model"], abs=1e-6)
    # ... the output can: next to fref it is the oscillator alone, not an
    # image of the in-band noise (which is what the record repeats there)
    assert out[120e6]["ldbc_hz"] == pytest.approx(
        out[120e6]["breakdown"]["dco"], abs=0.5)
    assert out[120e6]["ldbc_hz"] < out[120e6]["ldbc_hz_sampled_model"] - 20.0


def test_what_comes_through_the_tuning_word_is_held(lte):
    """The claim the continuous-time reading rests on, as a property of
    the budget: a term that reaches the DCO through the word is its
    reference-rate sequence times sinc^4(f/fref) -- one sinc^2 for the
    held frequency, one for the phase that integrates it."""
    pm, _ = lte
    fref = pm.pll.cfg.fref
    offs = np.array([20e6, 45e6, 80e6, 150e6])
    ana = pm.pll.analyze(offs)
    hold = np.sinc(offs / fref) ** 4
    for name in ("tdc_quant", "ref", "dco_quant"):
        ratio = ana.pn_breakdown[name] / ana.pn_sampled[name]
        assert np.max(np.abs(ratio / hold - 1.0)) < 1e-6, name
    # the oscillator's own noise is the one term that is not: it is at the
    # output without going through the word
    dco = ana.pn_breakdown["dco"] / ana.pn_sampled["dco"]
    assert np.max(np.abs(dco / hold - 1.0)) > 0.1


def test_adpll_engine_on_a_carrier_reads_the_budget(lte):
    """The cross-check ROADMAP B3 said could not be afforded: the
    cycle-accurate engine against the linear budget, every source on,
    from 0.8 ms of signal.  The engine's record is the phase at the
    reference instants, so it is read against that."""
    pm, _ = lte
    fref = pm.pll.cfg.fref
    offs = (1e6, 3e6, 10e6, 20e6)
    m = pm.modulate(np.zeros(100_000), fref, noise=True, seed=1)
    got = _ldbc(m.phase_out[SETTLED:], fref, offs, rel=0.1)
    want = adpll_rxband(pm, offsets_hz=offs)
    for o, g in zip(offs, got):
        assert abs(g - want[o]["ldbc_hz_sampled_model"]) < 3.0, o
        #                                       measured -0.3/+0.3/+1.6/-0.3


def test_modulated_engine_reads_both_readings_and_a_carrier_reads_less(lte):
    """Every source on, at the offsets where a receiver sits.  Under LTE
    modulation the record meets the reference-rate reading and the
    waveform rebuilt in continuous time meets the output's.  Parked on a
    carrier the same engine reads less: the budget takes the DCO's
    quantization as white, and a tuning word that barely moves makes it
    a correlated sequence instead (pll_simulator's measurement on this
    loop, polar_tx#38, reproduced here)."""
    pm, cmd = lte
    fref = pm.pll.cfg.fref
    offs = (30e6, 45e6, 55e6)
    want = adpll_rxband(pm, offsets_hz=offs)
    rec = np.array([want[o]["ldbc_hz_sampled_model"] for o in offs])
    out = np.array([want[o]["ldbc_hz"] for o in offs])
    assert np.all(rec - out > 1.0)          # two readings: 1.5/3.6/5.3 apart

    m = pm.modulate(cmd, fref, noise=True, seed=1)
    err = (m.phase_out - cmd)[SETTLED:]
    assert np.max(np.abs(_ldbc(err, fref, offs) - rec)) < 1.2
    #                                          measured +0.7/+0.2/+0.3
    assert np.max(np.abs(_ldbc_continuous(err, fref, offs) - out)) < 1.2
    #                                          measured +0.5/-0.2/-0.4

    cw = pm.modulate(np.zeros(cmd.size), fref, noise=True, seed=1)
    low = _ldbc(cw.phase_out[SETTLED:], fref, offs) - rec
    assert np.all(low < -0.8) and np.all(low > -4.0)    # -1.5/-2.0/-2.2


def test_the_far_out_floor_is_that_of_a_held_tuning_word(lte):
    """LTE-20: the far-out floor is the DCO's quantization.  With the
    oscillator's own noise set aside the engine's continuous-time
    waveform sits on the output reading, and by 80 MHz that is 14 dB
    under what the record holds; next to fref the record repeats the
    in-band noise as an image the waveform does not have at all."""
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
    assert got[80e6] < want[80e6]["ldbc_hz_sampled_model"] - 8.0     # 13.8
    assert got[120e6] < want[120e6]["ldbc_hz_sampled_model"] - 30.0  # 49


def test_the_hold_acts_twice_on_what_comes_through_the_tdc(lte):
    """A loop whose far-out floor is TDC quantization instead (20 ps
    TDC, a 30x finer DCO, quiet reference).  Sampled at the reference
    the engine reads the record's budget; in continuous time it reads
    sinc^4 lower -- one sinc^2 for the held frequency, one for the phase
    that integrates it -- and that is the output's."""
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
        assert abs(s - want[o]["ldbc_hz_sampled_model"]) < 1.0, o   # 0.1-0.4
        assert abs(h - want[o]["ldbc_hz"]) < 1.0, o                 # 0.1-0.4
    assert sampled[2] - held[2] > 3.0                # measured 4.0 at 45 MHz


def test_response_engine_draws_the_record_not_the_output(lte):
    """The linearized engine returns a sequence at the update instants,
    as the cycle-accurate one does, so the noise it adds is the record's.
    Drawn from the output's reading it would be 3.5 dB short at 45 MHz
    and 5.4 dB at 55 MHz."""
    pm, cmd = lte
    fref = pm.pll.cfg.fref
    resp = lte20_adpll(dpd=False).tx.phasemod
    assert resp.mode == "response"
    offs = (3e6, 20e6, 30e6, 45e6, 55e6)
    want = adpll_rxband(resp, offsets_hz=offs)
    m = resp.modulate(np.zeros(100_000), fref, noise=True, seed=1)
    got = _ldbc(m.phase_out[SETTLED:], fref, offs)
    for o, g in zip(offs, got):
        assert abs(g - want[o]["ldbc_hz_sampled_model"]) < 1.0, o   # <= 0.4
    assert got[-1] > want[55e6]["ldbc_hz"] + 3.0                    # 5.4
    # and the two engines agree where the record's floor is, modulated
    far = (30e6, 45e6, 55e6)
    a = _ldbc((resp.modulate(cmd, fref, noise=True, seed=1).phase_out
               - cmd)[SETTLED:], fref, far)
    b = _ldbc((pm.modulate(cmd, fref, noise=True, seed=1).phase_out
               - cmd)[SETTLED:], fref, far)
    assert np.max(np.abs(a - b)) < 1.5               # measured 0.7/0.2/0.2
    # the jitter it reports is of that record, over the budget's band
    c = resp.pll.cfg
    assert m.diagnostics["pn_jitter_fs"] > resp.analyze().jitter_fs
    assert m.diagnostics["pn_jitter_fs"] == pytest.approx(
        np.std(m.phase_out[SETTLED:]) / (2 * np.pi * c.fout) * 1e15, rel=0.1)
