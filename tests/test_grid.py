"""The simulation grid and the DTC / DPA update clock are separate
(polar_tx#22).  These pin what the separation must do -- leave every
default run alone, change nothing but the grid when the grid is refined --
and the physics a finer grid shows: the hold's images at the level the
sinc predicts, ACLR1 at the update instants pessimistic beyond the
pre-registered tolerance, per-tone EVM converged.  The polar chain first
(E1), then outphasing and the RF-DAC, which hold the same way (B8)."""
import numpy as np
import pytest

from polartx.chain import advance
from polartx.grid import (CONVERGED_HOLD, NOT_EVIDENCE, grid_disclaimer,
                          grid_verdict)
from polartx.metrics.aclr_ext import aclr_multi
from polartx.presets import (nr_dtc, nr_outphasing, nr_rfdac, wifi_dtc,
                             wifi_outphasing, wifi_rfdac)
from polartx.vendor.padpd.metrics import evm_of_signal, psd

#: ex22's tolerances (array_tx's for ACLR and EVM), not tuned here
TOL = {"aclr1": 0.3, "evm_tone": 0.1}


def _wifi80(**kw):
    return wifi_dtc(bw=80e6, qam=1024, **kw)


def _run(p, noise, n_symbols=4):
    wf = p.make_waveform(n_symbols=n_symbols, seed=1)
    return p.tx.run(wf, noise=noise, seed=3)


@pytest.mark.parametrize("noise", [False, True])
def test_the_clock_on_the_grid_is_the_old_chain(noise):
    """At the defaults the clock equals the grid: the pinned preset and
    the tied one (the behaviour before the split) agree bit for bit."""
    a = _run(_wifi80(), noise)
    b = _run(_wifi80(update_oversampling=None), noise)
    assert np.array_equal(a.y, b.y)
    assert "clock_hold" not in a.info


def test_a_finer_grid_is_the_held_update_rate_output():
    """Noise off, a 4x grid on the 4x clock is the os-4 output held four
    samples per update (advanced by the hold's group delay), and the
    digital taps are the os-4 ones exactly."""
    r4 = _run(_wifi80(), False)
    r16 = _run(_wifi80(oversampling=16), False)
    assert r16.info["clock_hold"] == 4 and r16.fs == 4 * r4.fs
    assert np.array_equal(r16.env_code, r4.env_code)
    assert np.array_equal(r16.phase_out, r4.phase_out)
    ref = advance(np.repeat(r4.y, 4), 1.5)
    assert np.max(np.abs(r16.y - ref)) < 1e-12 * np.max(np.abs(ref))


def test_the_lo_below_the_clock_nyquist_is_the_update_rate_sample():
    """The grid adds LO noise above the clock's Nyquist without re-rolling
    the noise below it; jitter is one draw per update either way."""
    pm = _wifi80().tx.phasemod
    n, fs = 4096, 320e6
    j1, pn1 = pm.noise_phase(n, fs, seed=7, m=1)
    j4, pn4 = pm.noise_phase(n, fs, seed=7, m=4)
    noisy = pm.modulate(np.zeros(n), fs, noise=True, seed=7).phase_out
    clean = pm.modulate(np.zeros(n), fs, noise=False).phase_out
    assert np.allclose(noisy - clean, j1 + pn1, rtol=0, atol=1e-12)
    assert np.array_equal(j1, j4) and j4.size == n and pn4.size == 4 * n
    lo = np.fft.rfft(pn1)[:n // 2]
    assert np.allclose(np.fft.rfft(pn4)[:n // 2], 4 * lo,
                       rtol=1e-9, atol=1e-9 * np.max(np.abs(lo)))
    # and the band above holds what the PSD puts there, not zeros
    assert np.std(np.fft.rfft(pn4)[n // 2 + 1:]) > 0


def test_the_hold_puts_its_image_where_the_sinc_says():
    """On a 16x grid the first image of the 4x-clocked output sits around
    f_clock at the level the hold predicts relative to the channel -- an
    image the 4x grid folds onto the signal and cannot show.  The
    prediction is the 4-sample hold on this grid (sin(pi f m/fs) /
    (m sin(pi f/fs))); the continuous sinc it tends to is 0.9 dB lower,
    which is the image level's own grid convergence."""
    bw, m = 80e6, 4
    r = _run(_wifi80(oversampling=16), False, n_symbols=8)
    f, p = psd(r.y, r.fs, nfft=16384)
    lin = 10 ** (p / 10)
    f_clk = 4 * bw
    band = np.abs(f) <= 0.45 * bw
    image = np.abs(f - f_clk) <= 0.45 * bw
    measured = 10 * np.log10(lin[image].sum() / lin[band].sum())

    def hold(x):                      # x = f / fs, never 0 on these grids
        return np.sin(np.pi * x * m) / (m * np.sin(np.pi * x))
    g = np.linspace(-0.45 * bw, 0.45 * bw, 2000)     # even count: no f = 0
    predicted = 10 * np.log10(np.sum(hold((f_clk + g) / r.fs) ** 2)
                              / np.sum(hold(g / r.fs) ** 2))
    assert abs(measured - predicted) < 0.3, (measured, predicted)
    assert _wifi80().fs_bb / 2 < f_clk      # the os-4 grid ends below it


def _readings(p, noise, n_symbols=4):
    r = _run(p, noise, n_symbols=n_symbols)
    bw = r.wf.bw
    a = aclr_multi(r.y, r.fs, bw, offsets=(1,), nfft=1024 * int(r.fs / bw))
    ref = r.wf.require_ofdm_ref()
    return {"aclr1": max(a["aclr1_lower_dbc"], a["aclr1_upper_dbc"]),
            "evm_tone": evm_of_signal(r.y, ref, equalize="per_tone").db}


def test_the_os4_grid_reads_aclr1_pessimistic_and_per_tone_evm_right():
    """ex22's finding, on the cheapest wideband preset: with the clock
    pinned, ACLR1 at the update instants is pessimistic by more than the
    0.3 dB tolerance, os 16 is converged (os 32 within it), and per-tone
    EVM is converged already at os 4."""
    s = {k: _readings(_wifi80(oversampling=k), noise=False)
         for k in (4, 16, 32)}
    v = grid_verdict(s, TOL)
    assert v["aclr1"]["d_base"] > TOL["aclr1"]        # pessimistic, not noise
    assert v["aclr1"]["base_ok"] is False and v["aclr1"]["ref_ok"] is True
    assert v["evm_tone"]["base_ok"] is True and v["evm_tone"]["ref_ok"] is True


def test_the_verdict_is_against_the_tolerance():
    """grid_verdict on numbers chosen either side of the tolerance, and a
    reading the grid cannot hold -- None, never a pass."""
    tol = {"a": 0.3, "b": 0.1}
    s = {4: {"a": -60.0, "b": None}, 16: {"a": -60.31, "b": -40.0},
         32: {"a": -60.0, "b": -40.05}}
    v = grid_verdict(s, tol)
    assert v["a"]["base_ok"] is False            # 0.31 > 0.3
    assert v["a"]["ref_ok"] is False             # os 32 also 0.31 away
    assert v["b"]["base_ok"] is None and v["b"]["ref_ok"] is True
    s[4]["a"] = -60.2
    assert grid_verdict(s, tol)["a"]["base_ok"] is True


def test_nr_dtc_builds_its_burst_on_its_own_grid():
    """nr_dtc(oversampling=k).make_waveform() is on the preset's grid (it
    used to ignore k and always build the os-4 burst)."""
    for kw in ({"oversampling": 8}, {"oversampling": 8,
                                     "update_oversampling": None}):
        p = nr_dtc(bw=100e6, **kw)
        wf = p.make_waveform(n_symbols=2, seed=1)
        assert abs(wf.fs - p.fs_bb) < 1.0, (kw, wf.fs, p.fs_bb)
    p4, p8 = nr_dtc(bw=100e6), nr_dtc(bw=100e6, oversampling=8)
    assert p8.tx.cfg.f_clock == p4.fs_bb      # the clock stayed at 4x


def test_the_clock_must_divide_the_grid():
    with pytest.raises(ValueError, match="divide"):
        wifi_dtc(bw=80e6, oversampling=6, update_oversampling=4)


# ---- the other two topologies hold the same way (ROADMAP B8)
def _outph80(**kw):
    return wifi_outphasing(bw=80e6, qam=1024, **kw)


def _rfdac80(**kw):
    return wifi_rfdac(bw=80e6, qam=1024, **kw)


@pytest.mark.parametrize("make", [_outph80, _rfdac80])
@pytest.mark.parametrize("noise", [False, True])
def test_outphasing_and_rfdac_at_the_default_grid_are_the_tied_chain(make, noise):
    """Giving these two the plan's 4x clock moves no default number: at
    os 4 the clock is the grid, bit for bit the chain whose clock was tied
    to it (their only behaviour until 2026-12)."""
    a = _run(make(), noise, n_symbols=2)
    b = _run(make(update_oversampling=None), noise, n_symbols=2)
    assert np.array_equal(a.y, b.y)
    assert a.grid_hold == 1 and "clock_hold" not in a.info


@pytest.mark.parametrize("make", [_outph80, _rfdac80])
def test_outphasing_and_rfdac_on_a_finer_grid_are_the_held_output(make):
    """Noise off, the 16x grid on the 4x clock is the os-4 output held four
    samples per update -- for outphasing the two held branches summed by
    the combiner, which is the same thing to rounding (measured 1e-15) --
    and the digital side is the os-4 one exactly: the decomposition's
    angle, the DAC codes."""
    r4 = _run(make(), False)
    r16 = _run(make(oversampling=16), False)
    assert r16.grid_hold == 4 and r16.fs == 4 * r4.fs
    ref = advance(np.repeat(r4.y, 4), 1.5)
    assert np.max(np.abs(r16.y - ref)) < 1e-12 * np.max(np.abs(ref))
    if make is _outph80:
        assert np.array_equal(r16.theta, r4.theta)
        assert np.array_equal(r16.taps[1].phase_out, r4.taps[1].phase_out)
    else:
        assert np.array_equal(r16.i_code, r4.i_code)
        assert np.array_equal(r16.q_code, r4.q_code)
    # read at one resolution bandwidth on either grid, as PolarResult is
    a4, a16 = r4.aclr()["upper_dbc"], r16.aclr()["upper_dbc"]
    assert 0.0 < a4 - a16 < 2.0, (a4, a16)


def test_the_two_outphasing_branches_share_one_lo_on_the_grid():
    """With the DTC edge jitter off, the only random term is the LO, and
    there is one LO: both held branches carry the same grid-rate phase, so
    the combined output is the clean one rotated by it.  Two LO draws, or
    an LO held with the code instead of running on the grid, break this."""
    from dataclasses import replace
    p = _outph80(oversampling=16, jitter_rms_s=0.0)
    wf = p.make_waveform(n_symbols=2, seed=1)
    clean = p.tx.run(wf, noise=False, seed=3).y
    noisy = p.tx.run(wf, noise=True, seed=3).y
    pm = p.tx.tx.phasemod
    lo = type(pm)(replace(pm.cfg, lo_pn_seed=3))
    _, pn = lo.noise_phase(wf.n // 4, wf.fs / 4, seed=3, m=4)
    assert np.std(pn) > 0
    assert np.allclose(noisy, clean * np.exp(1j * pn), rtol=0,
                       atol=1e-9 * np.max(np.abs(clean)))


def test_the_rfdac_noise_is_one_jitter_per_update_and_an_lo_on_the_grid():
    """RFDAC.noise_phase is the DTC's contract: at m = 1 it is the draw
    __call__ makes; on a finer grid the jitter stays one per update and
    the LO below the clock's Nyquist is the update-rate sample bin for
    bin, with the band above it filled, not zero."""
    dac = _rfdac80().tx.rfdac
    n, fs = 4096, 320e6
    code = np.full(n, dac.cfg.full_scale_code)
    j1, pn1 = dac.noise_phase(n, fs, seed=7, m=1)
    j4, pn4 = dac.noise_phase(n, fs, seed=7, m=4)
    noisy = dac(code, 0 * code, noise=True, seed=7, fs=fs)
    clean = dac(code, 0 * code, noise=False)
    assert np.allclose(noisy, clean * np.exp(1j * (j1 + pn1)), rtol=0, atol=1e-12)
    assert np.std(j1) > 0 and np.array_equal(j1, j4) and pn4.size == 4 * n
    lo = np.fft.rfft(pn1)[:n // 2]
    assert np.allclose(np.fft.rfft(pn4)[:n // 2], 4 * lo,
                       rtol=1e-9, atol=1e-9 * np.max(np.abs(lo)))
    assert np.std(np.fft.rfft(pn4)[n // 2 + 1:]) > 0
    # and the chain puts them where they act: the jitter on each update
    # before the hold, the LO on the held output
    p4, p16 = _rfdac80(), _rfdac80(oversampling=16)
    c4 = _run(p4, False, n_symbols=2).y
    r16 = _run(p16, True, n_symbols=2)
    j, pn = dac.noise_phase(c4.size, p4.fs_bb, seed=3, m=4)
    ref = advance(np.repeat(c4 * np.exp(1j * j), 4), 1.5) * np.exp(1j * pn)
    assert np.max(np.abs(r16.y - ref)) < 1e-12 * np.max(np.abs(ref))


@pytest.mark.parametrize("make", [_outph80, _rfdac80])
def test_the_other_topologies_read_the_same_way_at_os4(make):
    """ex22's finding holds for outphasing and the RF-DAC too, noise on:
    ACLR1 at the update instants is pessimistic beyond the tolerance,
    os 16 is converged, per-tone EVM is converged at os 4."""
    s = {k: _readings(make(oversampling=k), noise=True) for k in (4, 16, 32)}
    v = grid_verdict(s, TOL)
    assert v["aclr1"]["d_base"] > TOL["aclr1"]
    assert v["aclr1"]["base_ok"] is False and v["aclr1"]["ref_ok"] is True
    assert v["evm_tone"]["base_ok"] is True and v["evm_tone"]["ref_ok"] is True


# ---- the same two topologies on the NR plan (array_tx E2, polar_tx#22)
NR_PAIRS = [(nr_outphasing, wifi_outphasing), (nr_rfdac, wifi_rfdac)]


def _chain_cfg(p):
    """The ChainConfig that carries the clock: the wrapped polar chain's
    for outphasing, the Cartesian chain's own for the RF-DAC."""
    return (p.tx.tx if hasattr(p.tx, "tx") else p.tx).cfg


@pytest.mark.parametrize("wifi", [wifi_outphasing, wifi_rfdac])
def test_a_wifi_preset_refuses_an_nr_burst_and_says_where_to_go(wifi):
    """The WiFi plan clocks at bw x 4; an NR burst is on the FFT grid,
    1.2288 times that at every (bw, scs) of the table -- no whole hold.
    The refusal names the presets whose clock is on the FFT grid."""
    from polartx.waveforms.ofdm import NR_NUMEROLOGY, nr_waveform
    for (bw, scs), (fft, _) in NR_NUMEROLOGY.items():
        assert fft * scs / bw == pytest.approx(1.2288)
    wf = nr_waveform(100e6, 30e3, 256, n_symbols=1, oversampling=4, seed=1)
    with pytest.raises(ValueError, match=r"1\.2288.*nr_outphasing"):
        wifi(bw=100e6, qam=256).tx.run(wf, noise=False, seed=0)


@pytest.mark.parametrize("nr", [nr_outphasing, nr_rfdac])
def test_the_nr_presets_clock_at_4x_the_fft_rate_on_any_grid(nr):
    """Every (bw, scs) of the table runs at the defaults, with the clock
    at fft x scs x 4 -- the grid itself at os 4 -- and a finer grid leaves
    the clock where it was and holds two samples per update."""
    from polartx.waveforms.ofdm import NR_NUMEROLOGY
    for (bw, scs), (fft, _) in sorted(NR_NUMEROLOGY.items()):
        p = nr(bw=bw, scs=scs)
        wf = p.make_waveform(n_symbols=1, seed=1)
        assert _chain_cfg(p).f_clock == fft * scs * 4 == p.fs_bb == wf.fs
        r = p.tx.run(wf, noise=False, seed=0)
        assert r.grid_hold == 1 and np.all(np.isfinite(r.y))
        assert 0.5 < np.sqrt(np.mean(np.abs(r.y) ** 2)) < 1.5
        p8 = nr(bw=bw, scs=scs, oversampling=8)
        assert _chain_cfg(p8).f_clock == fft * scs * 4 and p8.fs_bb == 2 * p.fs_bb
    r8 = _run(nr(oversampling=8), False, n_symbols=1)
    assert r8.grid_hold == 2


@pytest.mark.parametrize("nr,wifi", NR_PAIRS)
@pytest.mark.parametrize("bw", [100e6, 400e6])
@pytest.mark.parametrize("noise", [False, True])
def test_the_nr_presets_at_the_default_grid_are_the_tied_wifi_chain(nr, wifi, bw, noise):
    """Nothing but the clock's plan differs from the WiFi preset: at os 4,
    on the same NR burst, the NR preset is bit for bit the WiFi one with
    its clock tied to the grid (how array_tx ran these two on NR bursts),
    in FR1 and with the FR2 LO."""
    p = nr(bw=bw)
    pm = p.polar_tx.phasemod.cfg
    q = wifi(bw=bw, qam=p.make_waveform(n_symbols=1).ofdm_ref.config.qam_order,
             fout=pm.fout, lo_pn=pm.lo_pn, update_oversampling=None)
    wf = p.make_waveform(n_symbols=2, seed=1)
    a = p.tx.run(wf, noise=noise, seed=3)
    b = q.tx.run(wf, noise=noise, seed=3)
    assert np.array_equal(a.y, b.y)
    assert _chain_cfg(q).f_clock is None and _chain_cfg(p).f_clock == wf.fs


@pytest.mark.parametrize("nr", [nr_outphasing, nr_rfdac])
def test_the_nr_presets_on_a_finer_grid_are_the_held_output(nr):
    """Noise off, the 16x grid on the 4x clock is the os-4 output held four
    samples per update, and the digital side is the os-4 one exactly --
    the WiFi presets' contract, on the FFT grid."""
    r4 = _run(nr(), False)
    r16 = _run(nr(oversampling=16), False)
    assert r16.grid_hold == 4 and r16.fs == 4 * r4.fs
    ref = advance(np.repeat(r4.y, 4), 1.5)
    assert np.max(np.abs(r16.y - ref)) < 1e-12 * np.max(np.abs(ref))
    if nr is nr_outphasing:
        assert np.array_equal(r16.theta, r4.theta)
    else:
        assert np.array_equal(r16.i_code, r4.i_code)
        assert np.array_equal(r16.q_code, r4.q_code)


@pytest.mark.parametrize("nr,wifi", NR_PAIRS)
def test_the_nr_presets_converge_and_a_tied_clock_is_a_faster_chip(nr, wifi):
    """Noise on.  With the clock held at 4x, ACLR1 is pessimistic at os 4
    beyond the tolerance and converged at os 16, per-tone EVM converged at
    os 4 -- ex22's finding.  With the clock tied to the grid there is
    nothing to converge to: at os 16 it is a DAC four times faster, and
    its ACLR1 is better by decibels, not by the tolerance (measured 6.8 dB
    outphasing, 2.9 dB RF-DAC).

    Eight symbols, as ex22 reads NR: the per-tone equaliser is estimated
    from the burst, and on a four-symbol NR burst its os-4 reading is off
    the os-16 one by up to 0.17 dB depending on the burst (five seeds:
    -0.17 ... +0.06; eight symbols: within 0.03) -- ROADMAP B10."""
    s = {k: _readings(nr(oversampling=k), noise=True, n_symbols=8)
         for k in (4, 16, 32)}
    v = grid_verdict(s, TOL)
    assert v["aclr1"]["d_base"] > TOL["aclr1"]
    assert v["aclr1"]["base_ok"] is False and v["aclr1"]["ref_ok"] is True
    assert v["evm_tone"]["base_ok"] is True and v["evm_tone"]["ref_ok"] is True
    tied = _readings(nr(oversampling=16, update_oversampling=None),
                     noise=True, n_symbols=8)
    assert s[16]["aclr1"] - tied["aclr1"] > 1.5, (s[16], tied)


def test_the_report_says_whether_the_grid_converged():
    held = grid_disclaimer(_wifi80().tx, 320e6)
    assert held["converged"] is False and NOT_EVIDENCE in held["zh"]
    assert "采样网格未收敛" in held["zh"] and "not evidence" in held["en"]
    p16 = _wifi80(oversampling=4 * CONVERGED_HOLD)
    assert grid_disclaimer(p16.tx, p16.fs_bb)["converged"] is True
    # outphasing and the RF-DAC hold like the polar chain; a clock left on
    # the grid, and the FIR chain whose clock is its grid, are "tied"
    for make in (wifi_outphasing, wifi_rfdac):
        d = grid_disclaimer(make(bw=80e6).tx, 320e6)
        assert d["converged"] is False and d["zh"] == held["zh"]
        p16 = make(bw=80e6, oversampling=4 * CONVERGED_HOLD)
        assert grid_disclaimer(p16.tx, p16.fs_bb)["converged"] is True
    tied = grid_disclaimer(wifi_outphasing(bw=80e6, update_oversampling=None).tx,
                           320e6)
    assert tied["converged"] is False and "tied" in tied["en"]
    from polartx.presets import bench_wifi7_mlo_fir_borokhovich26
    fir = bench_wifi7_mlo_fir_borokhovich26()
    assert "tied" in grid_disclaimer(fir.tx, fir.fs_bb)["en"]
    from polartx.presets import ble_1m_adpll
    p = ble_1m_adpll()
    assert grid_disclaimer(p.tx, p.fs_bb) is None


def test_the_result_reads_aclr_at_one_resolution_on_any_grid():
    """PolarResult.aclr() scales its FFT with the hold, so a finer grid is
    read at the same resolution bandwidth: on the 16x grid ACLR is the
    held output's (a few tenths of a dB better than the update instants),
    not the channel edge smeared into the adjacent band by a 4x coarser
    FFT (which read WiFi 80 MHz 4 dB worse)."""
    r4 = _run(_wifi80(), False, n_symbols=8)
    r16 = _run(_wifi80(oversampling=16), False, n_symbols=8)
    a4, a16 = r4.aclr()["upper_dbc"], r16.aclr()["upper_dbc"]
    assert r16.grid_hold == 4 and r4.grid_hold == 1
    assert 0.0 < a4 - a16 < 2.0, (a4, a16)

