"""Polar DPD (AM-AM/AM-PM inverse LUTs): exact inversion and measured fit."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from polartx.cal import corrected_chain_config, estimate_env_skew
from polartx.cal.polar_dpd import FIT_KNOTS, PolarDPD
from polartx.chain import ChainConfig, PolarTX, advance
from polartx.dpa import DPA, DPAConfig
from polartx.phasemod import IdealPhaseModulator
from polartx.presets import lte20_adpll, wifi_dtc
from polartx.waveforms.ofdm import lte_waveform, wifi_waveform

DPA_CFG = DPAConfig(n_bits=10, n_thermo=6, amam=("rapp", 2.5, 1.1),
                    ampm_deg_poly=(0.0, 2.0, 3.0))

# a DPA that is exactly static, at a word length where the quantization
# floor is far below anything a table error could hide behind
STATIC_CFG = DPAConfig(n_bits=14, amam=("rapp", 2.0, 1.0),
                       ampm_deg_poly=(0.0, 3.0, 8.0))
CHAIN = ChainConfig(env_floor=0.02)


def _run(dpd):
    wf = lte_waveform(20e6, 64, n_symbols=6, seed=1)
    tx = PolarTX(ChainConfig(env_floor=0.05), IdealPhaseModulator(),
                 DPA(DPA_CFG), dpd=dpd)
    return tx.run(wf, noise=False)


def _wifi(seed):
    return wifi_waveform(160e6, 1024, n_symbols=6, seed=seed)


def _static(dpa_cfg, dpd=None, *, seed=7, cfg=CHAIN, fit_cfg=None):
    """The static chain on waveform ``seed``.  ``dpd="fit"`` fits the
    tables on a DIFFERENT waveform (seed 1) first, through ``fit_cfg``
    if the measurement chain differs from the one being scored."""
    dpa = DPA(dpa_cfg)
    if dpd == "fit":
        meas = PolarTX(fit_cfg or cfg, IdealPhaseModulator(), dpa).run(
            _wifi(1), noise=False)
        dpd = PolarDPD.fit(meas)
    elif dpd == "exact":
        dpd = PolarDPD.from_dpa(dpa)
    res = PolarTX(cfg, IdealPhaseModulator(), dpa, dpd=dpd).run(
        _wifi(seed), noise=False)
    return res, dpd


def test_from_dpa_linearizes():
    e0 = _run(None).evm().db
    e1 = _run(PolarDPD.from_dpa(DPA(DPA_CFG))).evm().db
    assert e1 < e0 - 12.0          # >= 12 dB EVM improvement
    assert e1 < -50.0


def test_fit_from_measurement_close_to_exact():
    """The fit from a chain measurement lands on the exact model
    inversion (it was allowed 6 dB when it was per-bin means)."""
    res0 = _run(None)
    dpd_fit = PolarDPD.fit(res0)
    e_fit = _run(dpd_fit).evm().db
    e_exact = _run(PolarDPD.from_dpa(DPA(DPA_CFG))).evm().db
    assert e_fit < res0.evm().db - 10.0
    assert abs(e_fit - e_exact) < 0.5          # measured 0.1


def test_fit_reaches_the_exact_inverse_at_every_word_length():
    """On a DPA that is exactly static the self-cal tables have nothing
    to lose to the factory ones, so they must follow them down as the
    array gets finer.  Per-bin means did not: -62.4 / -65.3 / -65.6 dB
    at 10 / 12 / 14 bit against -65.8 / -77.1 / -83.9 exact — a floor of
    the estimator (bin means paired with bin centres, no end points),
    not of the DPA."""
    evm = {}
    for bits in (10, 12, 14):
        cfg = replace(STATIC_CFG, n_bits=bits)
        e_exact = _static(cfg, "exact")[0].evm().db
        evm[bits] = _static(cfg, "fit")[0].evm().db
        assert abs(evm[bits] - e_exact) < 0.5, bits     # measured <= 0.1
    # the quantization floor shows through the fitted tables
    assert evm[14] < evm[10] - 12.0                     # measured 18.1


def test_fit_follows_a_hard_driven_dpa():
    """Deep compression is where a curve with too few breakpoints gives
    up first: six are 1.7 dB short here, the default is not."""
    cfg = replace(STATIC_CFG, amam=("rapp", 2.0, 1.5))
    e_exact = _static(cfg, "exact")[0].evm().db
    e_fit = _static(cfg, "fit")[0].evm().db
    assert abs(e_fit - e_exact) < 0.5                   # measured 0.1


def test_fit_drives_the_dpa_as_hard_as_the_exact_tables():
    """A linearizer that maps full scale short of full scale gives away
    output power.  The binned fit ended at its top populated bin (command
    0.898 here): 0.52 dB less output than the exact tables for the same
    EVM-equalized result."""
    exact, _ = _static(STATIC_CFG, "exact")
    fit, dpd = _static(STATIC_CFG, "fit")
    assert dpd.predistort(np.array([1.0]))[0][0] == pytest.approx(1.0,
                                                                  abs=1e-6)
    p_db = 10 * np.log10(np.mean(np.abs(fit.y) ** 2)
                         / np.mean(np.abs(exact.y) ** 2))
    assert abs(p_db) < 0.02                             # measured 0.000


def test_fit_maps_the_measured_peak_onto_itself():
    """With envelope headroom the measurement stops short of command 1
    and the curve above it is a guess.  The fit must not lean on the
    guess: the largest command measured maps to itself, so the
    predistorted chain peaks where the open-loop one did — whatever the
    spline did with the range it never saw (which depends on the knot
    count; the peak must not).  A 64-point table is already too coarse
    for that: the peak then lands 1.4e-4 off."""
    cfg = replace(CHAIN, env_headroom=1.2)
    dpa = DPA(STATIC_CFG)
    meas = PolarTX(cfg, IdealPhaseModulator(), dpa).run(_wifi(1),
                                                        noise=False)
    open_peak = np.abs(_static(STATIC_CFG, cfg=cfg)[0].y).max()
    e_exact = _static(STATIC_CFG, "exact", cfg=cfg)[0].evm().db
    for n_knots in (6, FIT_KNOTS, 12):
        dpd = PolarDPD.fit(meas, n_knots=n_knots)
        top = dpd.fit_info["cmd_max"]
        assert top == pytest.approx(1 / 1.2, rel=1e-6)
        assert dpd.predistort(np.array([top]))[0][0] == pytest.approx(
            top, abs=1e-4)                              # measured 1e-6
        # just above it the curve carries on (the spline's unmeasured
        # coefficients hold their neighbour's value) instead of jumping
        # to full scale, which is what an undetermined solve gives
        assert dpd.predistort(np.array([1.05 * top]))[0][0] < 0.95  # 0.90
        res, _ = _static(STATIC_CFG, dpd, cfg=cfg)
        assert np.abs(res.y).max() == pytest.approx(open_peak, rel=1e-3)
        assert res.evm().db < e_exact + 1.0             # measured -0.2


def test_fit_through_a_real_modulator_matches_the_exact_tables():
    """The self-cal case the fit exists for: a real ADPLL in the phase
    path, its noise on, the tables taken from one noisy run and scored on
    another.  They do as well as the factory tables (the binned fit was
    0.9 dB short here).

    The reference for the phase is what the modulator DELIVERED.  The
    tables come out the same against the commanded phase (the loop's
    error is uncorrelated with the envelope and averages out), but the
    leftover would then blame the ADPLL's 2.3 mrad on the DPA model:
    -52.3 dB instead of the DPA's own -62.1."""
    wf = lte20_adpll().make_waveform(n_symbols=8, seed=0)
    meas = lte20_adpll(qam=64, dpd=False).tx.run(wf, noise=True, seed=5)
    exact = lte20_adpll(qam=64, dpd=True).tx.run(wf, noise=True, seed=1)
    p = lte20_adpll(qam=64, dpd=False)
    p.tx.dpd = PolarDPD.fit(meas)
    fit = p.tx.run(wf, noise=True, seed=1)
    assert abs(fit.evm().db - exact.evm().db) < 0.2     # measured 0.00
    assert p.tx.dpd.fit_info["static_nmse_db"] < -58.0  # measured -62.1


def test_fit_reports_what_a_static_table_cannot_explain():
    """A path skew is not a static curve.  Fitted through one, the
    tables are biased (a delayed envelope regresses toward the mean of
    the command it is paired with) and nothing in two LUTs shows it —
    except how much of the measurement the model left over, which is
    what ``fit_info`` is for."""
    clean_res, clean = _static(STATIC_CFG, "fit")
    skew_res, skewed = _static(STATIC_CFG, "fit",
                               fit_cfg=replace(CHAIN, env_skew_s=200e-12))
    assert clean.fit_info["static_nmse_db"] < -75.0     # measured -84.9
    assert skewed.fit_info["static_nmse_db"] > -35.0    # measured -28.2
    # and the bias is real: scored on the chain WITHOUT the skew
    assert skew_res.evm().db > clean_res.evm().db + 15  # measured 26.2


def _measure(cfg, memory=None, seed=1):
    return PolarTX(cfg, IdealPhaseModulator(), DPA(STATIC_CFG),
                   memory=memory).run(_wifi(seed), noise=False)


def test_skew_calibration_then_fit_reaches_the_exact_tables():
    """The order a self-cal has to run in, end to end: estimate the
    AM/PM skew, take it out, THEN fit the tables.  Fitted through the
    200 ps the tables are 26 dB off; one pass of the estimator leaves
    0.4 ps, which the fit does not feel (leftover back at -80 dB) though
    the chain itself still does at a 14-bit floor (-80.7 against -83.9);
    a second pass closes that."""
    dpa = DPA(STATIC_CFG)
    e_exact = _static(STATIC_CFG, "exact")[0].evm().db
    cfg = replace(CHAIN, env_skew_s=200e-12)
    evm, leftover = [], []
    for _ in range(2):
        est = estimate_env_skew(_measure(cfg))
        cfg = corrected_chain_config(cfg, est["skew_s"])
        dpd = PolarDPD.fit(_measure(cfg))
        leftover.append(dpd.fit_info["static_nmse_db"])
        evm.append(PolarTX(cfg, IdealPhaseModulator(), dpa, dpd=dpd).run(
            _wifi(7), noise=False).evm().db)
        if len(evm) == 1:
            assert abs(cfg.env_skew_s) < 2e-12          # measured 0.42 ps
    assert leftover[0] < -70.0                          # measured -80.1
    assert evm[0] < e_exact + 5.0                       # measured +3.2
    assert evm[1] < e_exact + 0.5                       # measured 0.0


def test_fit_does_not_feel_the_skew_the_estimator_leaves():
    """Where the bound on the skew estimator comes from: the tables
    fitted through a residual skew, scored on the chain without it."""
    def through(skew_s):
        return _static(STATIC_CFG, "fit",
                       fit_cfg=replace(CHAIN, env_skew_s=skew_s))
    e_exact = _static(STATIC_CFG, "exact")[0].evm().db
    assert through(10e-12)[0].evm().db < e_exact + 0.5  # measured 0.1
    assert through(50e-12)[0].evm().db > e_exact + 3.0  # measured 4.5
    # and the leftover sees a skew long before the tables do
    assert (through(1e-12)[1].fit_info["static_nmse_db"]
            > through(0.0)[1].fit_info["static_nmse_db"] + 6.0)   # 11.0


def test_a_delay_common_to_both_paths_is_not_a_skew_and_the_fit_says_so():
    """The skew estimator measures the envelope's delay against its
    command.  A delay AFTER the DPA delays envelope and phase alike: no
    skew at all, yet it reads as one, and applying the "correction"
    creates the skew it reported.  Nothing in the estimate tells the two
    apart; the fit that follows does: after a real skew is corrected the
    static model explains the measurement, after a common delay is
    "corrected" it still does not."""
    late = 0.3                                    # samples, 469 ps here
    def common(y):
        return advance(y, -late)

    est = estimate_env_skew(_measure(CHAIN, common))
    assert est["skew_samples"] == pytest.approx(late, abs=0.01)
    wrong = corrected_chain_config(CHAIN, est["skew_s"])
    after_common = PolarDPD.fit(_measure(wrong, common))
    assert after_common.fit_info["static_nmse_db"] > -30.0   # measured -20.2

    real = replace(CHAIN, env_skew_s=est["skew_s"])  # the same size, a skew
    fixed = corrected_chain_config(real,
                                   estimate_env_skew(_measure(real))["skew_s"])
    after_skew = PolarDPD.fit(_measure(fixed))
    assert after_skew.fit_info["static_nmse_db"] < -70.0     # measured -79.9

    # and the damage of believing it, at the receiver's own equalization
    def per_tone(cfg):
        return PolarTX(cfg, IdealPhaseModulator(), DPA(STATIC_CFG),
                       memory=common).run(_wifi(7), noise=False).evm(
                           equalize="per_tone").db
    assert per_tone(wrong) > per_tone(CHAIN) + 3.0           # measured 5.5


def test_fit_refuses_measurements_it_would_misread():
    dpa = DPA(STATIC_CFG)
    through_dpd = PolarTX(CHAIN, IdealPhaseModulator(), dpa,
                          dpd=PolarDPD.from_dpa(dpa)).run(_wifi(1),
                                                          noise=False)
    with pytest.raises(ValueError, match="through a DPD"):
        PolarDPD.fit(through_dpd)

    p = wifi_dtc(bw=80e6, oversampling=8)       # grid finer than the clock
    fine = p.tx.run(p.make_waveform(n_symbols=2, seed=0), noise=False)
    assert fine.y.size > fine.env_cmd.size
    with pytest.raises(ValueError, match="finer than its update clock"):
        PolarDPD.fit(fine)

    few = SimpleNamespace(env_cmd=np.linspace(0.1, 1.0, 20),
                          y=np.linspace(0.1, 1.0, 20) + 0j,
                          phase_out=np.zeros(20), info={})
    with pytest.raises(ValueError, match="at least"):
        PolarDPD.fit(few)
    silent = SimpleNamespace(env_cmd=np.zeros(500), y=np.zeros(500, complex),
                             phase_out=np.zeros(500), info={})
    with pytest.raises(ValueError, match="non-zero command"):
        PolarDPD.fit(silent)


def test_luts_monotone():
    dpd = PolarDPD.from_dpa(DPA(DPA_CFG))
    assert (np.diff(dpd.amp_out) >= -1e-12).all()
    fit = _static(STATIC_CFG, "fit")[1]
    assert (np.diff(fit.amp_out) >= -1e-12).all()
