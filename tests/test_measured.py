"""Measured-data DPA modeling: synthetic round-trip (always) and the
real OpenDPD captures (skipped when the dataset clone is absent)."""
import numpy as np
import pytest

from polartx.dpa import DPA, DPAConfig
from polartx.measured import (dpa_from_measured, extract_polar_characteristics,
                              find_opendpd_root, load_measured_dpa,
                              static_prediction)
from polartx.vendor.padpd.pa import nmse_db


def test_synthetic_roundtrip():
    """Feed a known Rapp+AM-PM device; the extraction recovers it, down
    to the reference device's own 12-bit code floor."""
    rng = np.random.default_rng(3)
    n = 1 << 16
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 0.25
    x = np.clip(np.abs(x), 0, 1.0) * np.exp(1j * np.angle(x))
    ref = DPA(DPAConfig(n_bits=12, amam=("rapp", 2.5, 1.2),
                        ampm_deg_poly=(0.0, 3.0, 4.0)))
    y = 2.0 * ref(ref.encode(np.abs(x)), np.angle(x))
    ch = extract_polar_characteristics(x, y)
    # a static device is explained by the static model.  Measured -73.8:
    # the reference rounds |x| to 12 bits (1/4095/sqrt(12) of an rms 0.35)
    assert ch["static_nmse_db"] < -65.0
    # median |y/x|: 2.0 scale x the Rapp small-signal slope (~1.56) since
    # most samples sit well below compression
    assert 2.0 < ch["gain"] < 3.6
    # the device's phase, 3r + 4r^2 deg, is the table plus the rotation
    # taken out of it (measured: within 8e-4 deg)
    r = ch["r_in"]
    seen = r > 0.1
    got = ch["ampm_deg"] + ch["rotation_deg"]
    assert np.max(np.abs(got - (3.0 * r + 4.0 * r ** 2))[seen]) < 0.02
    # and the gain at full scale is the reference's: Rapp normalized to 1
    # at its top code, x 2.0 (measured 2.0004)
    assert abs(ch["chain_gain"] - 2.0) < 0.01


def _exact_static_device(rotation_deg=0.0, n_symbols=16):
    """Analytic Rapp + AM-PM (no code quantization) on a band-limited OFDM
    drive whose peak is one sample: the top of the range is as thinly
    populated as in a real capture (4 samples in 1e5 above 0.95)."""
    from polartx.waveforms.ofdm import wifi_waveform
    wf = wifi_waveform(80e6, 256, n_symbols=n_symbols, seed=1)
    x = wf.x / np.abs(wf.x).max()

    def gain(r):
        return (2.0 * 1.2 / (1.0 + (1.2 * r) ** 5) ** 0.2
                * np.exp(1j * np.deg2rad(3.0 * r + 4.0 * r ** 2 + rotation_deg)))
    return wf, x, x * gain(np.abs(x)), gain


def test_the_static_model_keeps_the_rotation_and_follows_the_device_to_full_scale():
    """What the per-bin averages could not do, and why a static device
    used to read -35 dB "static".  Two floors, measured separately on this
    device: the capture's rotation (1.0 deg by the median the old code
    removed = -35.2 dB) was taken out of the model and never put back, and
    bins with < 8 samples were dropped so the curve clamped at 0.87 of
    full scale (-55.0 dB once the rotation was restored).  Bin count was
    not the limit: 64 / 128 / 256 bins all read -35."""
    wf, x, y, gain = _exact_static_device()
    ch = extract_polar_characteristics(x, y)
    assert ch["static_nmse_db"] < -75.0                       # measured -88.0
    # the top of the curve is the device's, not a clamp (measured 0.03 %;
    # the clamped bins were 5 % low)
    assert abs(ch["chain_gain"] / abs(gain(1.0)) - 1.0) < 2e-3
    # a capture that is not phase aligned: the rotation is reported, the
    # AM-PM table and the fit do not move, and nothing wraps
    _, _, y_rot, _ = _exact_static_device(rotation_deg=137.0)
    ch_rot = extract_polar_characteristics(x, y_rot)
    assert abs(ch_rot["rotation_deg"] - ch["rotation_deg"] - 137.0) < 1e-6
    assert np.max(np.abs(ch_rot["ampm_deg"] - ch["ampm_deg"])) < 1e-6
    assert abs(ch_rot["static_nmse_db"] - ch["static_nmse_db"]) < 0.01
    # and the chain built from it reproduces the capture in PHASE as well
    # as amplitude: 14-bit codes, measured -83.0 dB for both (the code
    # floor; the 257-point tables are not the limit)
    from dataclasses import replace
    from polartx.chain import ChainConfig, PolarTX
    from polartx.phasemod import IdealPhaseModulator
    drive = replace(wf, x=x)                    # the captured input itself
    for y_meas in (y, y_rot):
        dpa, c = dpa_from_measured(x, y_meas, n_bits=14)
        out = PolarTX(ChainConfig(fs_scale_fixed=c["fs_scale"]),
                      IdealPhaseModulator(), dpa).run(drive, noise=False).y
        assert nmse_db(y_meas / c["chain_gain"], out) < -75.0


def test_the_static_gain_is_not_inflated_by_a_disturbance_the_input_does_not_explain():
    """The model averages the complex gain, so whatever is uncorrelated
    with the input (noise, most of a device's memory) averages out.  The
    per-bin mean of |y/x| did not: under a -20 dB white disturbance it
    read the gain at 0.1 of full scale 2.3 % high and at 0.02, 3.5x
    (a Rician mean).  Measured here: 0.2 % and 1.7 % rms over seeds, and
    the fitted curve explains the TRUE static output to -58.9 dB."""
    wf, x, y0, gain = _exact_static_device()
    rng = np.random.default_rng(100)
    sigma = np.sqrt(np.mean(np.abs(y0) ** 2) / 2.0) * 10 ** (-20.0 / 20.0)
    y = y0 + sigma * (rng.standard_normal(x.size) + 1j * rng.standard_normal(x.size))
    ch = extract_polar_characteristics(x, y)
    assert -20.5 < ch["static_nmse_db"] < -19.5               # it reads the disturbance
    assert nmse_db(y0, static_prediction(ch, x)) < -50.0      # and the curve under it
    small = static_prediction(ch, np.array([0.1 + 0j]))[0] / 0.1
    assert abs(abs(small) / abs(gain(0.1)) - 1.0) < 0.01


def test_amplitudes_the_capture_never_visits_hold_the_nearest_gain():
    """A constant-envelope capture determines ONE point of the curve.  The
    rest holds it (a linear device is the only thing the data supports)
    instead of being left to a singular solve; a capture too short to
    determine anything raises."""
    rng = np.random.default_rng(0)
    x = 0.7 * np.exp(1j * rng.uniform(0.0, 2.0 * np.pi, 4096))
    y = (1.8 * np.exp(0.3j)) * x
    dpa, ch = dpa_from_measured(x, y)
    assert ch["static_nmse_db"] < -100.0
    assert np.allclose(ch["r_out"], ch["r_in"], atol=1e-6)    # a straight line
    assert np.allclose(ch["ampm_deg"], 0.0, atol=1e-4)
    assert abs(ch["rotation_deg"] - np.rad2deg(0.3)) < 1e-6
    assert np.all(np.diff(dpa.amp_table) > 0)
    with pytest.raises(ValueError, match="needs at least 64 samples"):
        extract_polar_characteristics(x[:20], y[:20])


def test_dpa_from_measured_builds():
    rng = np.random.default_rng(4)
    n = 1 << 14
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 0.3
    y = 1.5 * x * np.exp(1j * 0.05 * np.abs(x))
    dpa, ch = dpa_from_measured(x, y)
    assert dpa.amp_table.size == 1 << 10
    assert np.all(np.diff(dpa.amp_table) >= -1e-9)


needs_data = pytest.mark.skipif(find_opendpd_root() is None,
                                reason="OpenDPD dataset clone not found")


@needs_data
def test_real_dpa_160mhz():
    """The real OpenDPD DPA: memory-dominated (static-polar NMSE ~ -20 dB
    vs GMP-510's published -39 dB) — the number that motivates the
    Cartesian memory DPD."""
    dpa, ch = load_measured_dpa("DPA_160MHz")
    assert -24.0 < ch["static_nmse_db"] < -16.0  # measured: -19.9
    assert abs(ch["align"]["lag_total"]) < 0.5   # capture pre-aligned
    assert abs(ch["rotation_deg"]) < 0.5         # in phase too (0.000)
    span = ch["ampm_deg"].max() - ch["ampm_deg"].min()
    assert 4.0 < span < 15.0                     # measured: 6.4 deg


@needs_data
def test_real_dpa_chain_with_polar_dpd():
    from polartx.cal.polar_dpd import PolarDPD
    from polartx.chain import ChainConfig, PolarTX
    from polartx.phasemod import IdealPhaseModulator
    from polartx.waveforms.ofdm import wifi_waveform
    dpa, _ = load_measured_dpa("DPA_160MHz")
    wf = wifi_waveform(160e6, 1024, n_symbols=4, seed=1)
    r0 = PolarTX(ChainConfig(env_floor=0.02), IdealPhaseModulator(),
                 dpa).run(wf, noise=False)
    r1 = PolarTX(ChainConfig(env_floor=0.02), IdealPhaseModulator(),
                 dpa, dpd=PolarDPD.from_dpa(dpa)).run(wf, noise=False)
    # measured -32.5 -> -64.6, the 10-bit code floor (-76.0 at 12 bits,
    # -83.1 at 14).  On the binned tables it stopped at -50 whatever the
    # word length: the DPD was inverting a 64-segment polyline.
    assert r1.evm().db < r0.evm().db - 25.0


# ------------------------------------------------ residual memory model
def _synthetic_dut(n_symbols=16, seed=1):
    """Rapp + AM-PM static device followed by a known 2-tap FIR and a cubic
    term: the memory the residual model has to recover.  Band-limited
    (OFDM at 4x oversampling) so the device's sub-sample group delay is
    a legitimate linear-memory feature, not a resampling artefact."""
    from polartx.waveforms.ofdm import wifi_waveform
    wf = wifi_waveform(80e6, 256, n_symbols=n_symbols, seed=seed)
    x = wf.x / np.abs(wf.x).max()
    ref = DPA(DPAConfig(n_bits=14, amam=("rapp", 2.5, 1.2),
                        ampm_deg_poly=(0.0, 3.0, 4.0)))
    s = 2.0 * ref(ref.encode(np.abs(x)), np.angle(x))
    fir = np.array([1.0, 0.12 + 0.04j])
    lin = np.convolve(s, fir, mode="full")[:s.size]
    return wf, x, lin + 0.05 * lin * np.abs(lin) ** 2, fir


def test_static_prediction_is_the_nmse_code_path():
    rng = np.random.default_rng(5)
    n = 1 << 14
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 0.3
    y = 1.5 * x * np.exp(1j * 0.05 * np.abs(x))
    ch = extract_polar_characteristics(x, y)
    assert nmse_db(ch["y_aligned"], static_prediction(ch, ch["x_aligned"])) == ch["static_nmse_db"]
    assert ch["fs_scale"] == np.abs(ch["x_aligned"]).max()
    assert ch["align"]["fractional_removed"] is False


def test_synthetic_dut_residual_recovers_the_injected_memory():
    """Process correctness, no data needed.  Static extraction + residual
    GMP on a device with a KNOWN memory: the composite must explain the
    output to < -50 dB and the residual's linear taps must be the injected
    FIR (relative tap) within 5 %.  Integer-only alignment is what makes
    this possible: with the sub-sample group delay resampled away the
    composite stalls at -46.6 dB (measured) because a short FIR cannot
    undo a sinc interpolator."""
    from polartx.measured import fit_residual_memory, linear_taps
    from polartx.vendor.padpd.pa import GMPModel
    wf, x, y, fir = _synthetic_dut()
    dpa, ch = dpa_from_measured(x, y, n_bits=12)
    assert abs(ch["align"]["lag_total"] - 0.10) < 0.05  # the FIR's group delay, left in
    assert ch["y_aligned"].size == y.size                 # nothing resampled
    model, rep = fit_residual_memory(
        ch, lambda: GMPModel(order=5, memory_depth=3, lag_order=0, lag_memory=0,
                             lag_span=0, lead_order=0, lead_memory=0, lead_span=0),
        regularization=1e-12)
    assert rep["residual_nmse_db"] < -50.0, rep           # measured -57.2
    assert rep["static_nmse_db"] > -30.0                  # the memory is visible
    taps = linear_taps(model)
    rel = taps[1] / taps[0]
    assert abs(rel - fir[1]) / abs(fir[1]) < 0.05, (rel, fir[1])   # measured 3.2 %
    assert abs(taps[2]) < 0.02 * abs(taps[0])             # no third tap was injected


def test_residual_model_round_trips_through_npz_bit_exactly(tmp_path):
    """Save with PAModel.save, read with the vendored load_model, put both
    in the chain: identical output.  The chain is built the way the
    docstring demands -- fs_scale_fixed at the capture's full scale, the
    waveform peaking there, same sample rate."""
    from dataclasses import replace
    from polartx.chain import ChainConfig, PolarTX
    from polartx.measured import fit_residual_memory
    from polartx.phasemod import IdealPhaseModulator
    from polartx.vendor.padpd.pa import GMPModel, load_model
    wf, x, y, _ = _synthetic_dut(n_symbols=8)
    dpa, ch = dpa_from_measured(x, y, n_bits=12)
    model, _ = fit_residual_memory(
        ch, lambda: GMPModel(order=3, memory_depth=2, lag_order=0, lag_memory=0,
                             lag_span=0, lead_order=0, lead_memory=0, lead_span=0))
    path = tmp_path / "residual.npz"
    model.save(str(path))
    back = load_model(str(path))
    cfg = ChainConfig(fs_scale_fixed=ch["fs_scale"])
    drive = replace(wf, x=wf.x / np.abs(wf.x).max() * ch["fs_scale"])
    y1 = PolarTX(cfg, IdealPhaseModulator(), dpa, memory=model).run(drive, noise=False).y
    y2 = PolarTX(cfg, IdealPhaseModulator(), dpa, memory=back).run(drive, noise=False).y
    assert np.array_equal(y1, y2)
    assert type(back) is type(model) and back.get_config() == model.get_config()


@pytest.fixture(scope="module")
def dpa160():
    pytest.importorskip("numpy")
    if find_opendpd_root() is None:
        pytest.skip("OpenDPD dataset clone not found")
    return load_measured_dpa("DPA_160MHz", with_memory=True)


@needs_data
def test_real_dpa_160mhz_residual_memory(dpa160):
    """Acceptance on the real device.  Validation-set numbers, chain scale.
    GMP-510 residual on top of the static spline must reach -37.5 dB
    (OpenDPD's direct GMP-510 fit is -39.2 published, -38.7 here with the
    same split: the two-stage model now gives nothing away to the direct
    one); the memoryless control must buy nothing, which is what makes
    '19 dB is memory' a fair statement; and the chain built as documented
    must reproduce the measured output to the model's own accuracy."""
    from dataclasses import replace
    from polartx.chain import ChainConfig, PolarTX
    from polartx.measured import residual_training_pair
    from polartx.phasemod import IdealPhaseModulator
    from polartx.vendor.padpd.pa import GMPModel
    from polartx.waveforms.base import Waveform
    dpa, ch = dpa160
    rep = ch["memory_report"]
    assert isinstance(ch["memory"], GMPModel) and rep["n_coeffs"] == 255
    assert -24.0 < rep["static_nmse_db"] < -16.0               # -19.99
    assert abs(rep["static_nmse_db"] - rep["memoryless_nmse_db"]) < 0.1   # measured 0.003 dB
    assert rep["residual_nmse_db"] <= -37.5, rep               # measured -38.68
    assert abs(rep["residual_train_nmse_db"] - rep["residual_nmse_db"]) < 1.0  # no over-fit
    # the chain, driven with the captured input, reproduces the capture
    u, v = residual_training_pair(ch)
    wf = Waveform(x=ch["x_aligned"], fs=ch["fs"], bw=160e6, kind="ofdm")
    cfg = ChainConfig(fs_scale_fixed=ch["fs_scale"])
    val = slice(rep["n_train"], None)
    y0 = PolarTX(cfg, IdealPhaseModulator(), dpa).run(wf, noise=False).y
    y1 = PolarTX(cfg, IdealPhaseModulator(), dpa, memory=ch["memory"]).run(wf, noise=False).y
    assert nmse_db(u[val], y0[val]) < -50.0                    # static path == u (10-bit quant): -61.2
    assert nmse_db(v[val], y1[val]) <= -37.0                   # measured -38.64
    assert abs(nmse_db(v[val], y1[val]) - rep["residual_nmse_db"]) < 1.0
    _ = replace  # noqa: F841 - keep the import grouped with the chain ones


@needs_data
def test_real_dpa_200mhz_residual_memory():
    dpa, ch = load_measured_dpa("DPA_200MHz", with_memory=True)
    rep = ch["memory_report"]
    assert rep["residual_nmse_db"] <= -32.5, rep               # measured -33.80 (published -33.7)
    assert abs(rep["static_nmse_db"] - rep["memoryless_nmse_db"]) < 0.1   # 0.008 dB


@needs_data
def test_spline_gmp_residual_matches_gmp_with_a_better_conditioned_basis(dpa160):
    """Same 255-coefficient budget: SplineGMP within 0.5 dB of GMP-510 and
    a condition number at least an order of magnitude lower.  The design
    note expected 2-3 orders (PA_DPD's direct x->y fits); on the residual
    problem the input is an already-compressed envelope and the
    polynomial basis is far less collinear, so the gap is ~1.4 orders
    (2.2e5 vs 9.5e3) -- asserted at what is measured, recorded in
    cairn/measured-memory.md."""
    from polartx.measured import fit_residual_memory, residual_training_pair, spline_gmp_residual
    dpa, ch = dpa160
    rep = ch["memory_report"]
    u, _ = residual_training_pair(ch)
    model_s, rep_s = fit_residual_memory(ch, lambda: spline_gmp_residual(u[:rep["n_train"]]))
    assert rep_s["n_coeffs"] == rep["n_coeffs"] == 255
    assert abs(rep_s["residual_nmse_db"] - rep["residual_nmse_db"]) <= 0.5   # -38.64 vs -38.68
    assert rep["condition_number"] / rep_s["condition_number"] >= 10.0       # 23x


@needs_data
def test_memory_in_chain_starves_the_polar_dpd(dpa160):
    """Acceptance: with the residual memory in the chain the polar LUT DPD,
    which fixes AM-AM/AM-PM only, buys almost nothing -- the proof that
    the memory really reaches the output and is not code-static."""
    from dataclasses import replace
    from polartx.cal.polar_dpd import PolarDPD
    from polartx.chain import ChainConfig, PolarTX
    from polartx.phasemod import IdealPhaseModulator
    from polartx.waveforms.ofdm import wifi_waveform
    dpa, ch = dpa160
    wf = wifi_waveform(160e6, 1024, n_symbols=4, seed=1)
    wf = replace(wf, x=wf.x / np.abs(wf.x).max() * ch["fs_scale"])
    cfg = ChainConfig(env_floor=0.02, fs_scale_fixed=ch["fs_scale"])
    dpd = PolarDPD.from_dpa(dpa)
    e = {(d, m): PolarTX(cfg, IdealPhaseModulator(), dpa, dpd=dpd if d else None,
                         memory=ch["memory"] if m else None).run(wf, noise=False).evm().db
         for d in (0, 1) for m in (0, 1)}
    gain_static = e[0, 0] - e[1, 0]
    gain_memory = e[0, 1] - e[1, 1]
    assert gain_static > 25.0                 # measured -32.5 -> -64.6
    assert gain_memory < 3.0                  # measured -19.74 -> -19.94
    assert e[0, 1] > e[0, 0] + 8.0            # the memory costs > 8 dB of EVM (12.7)
