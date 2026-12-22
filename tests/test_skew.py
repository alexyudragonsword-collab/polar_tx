"""AM/PM path skew: EVM impact, estimation accuracy, correction."""
import pytest

from polartx.cal import corrected_chain_config, estimate_env_skew
from polartx.presets import wifi_dtc

BW = 160e6


@pytest.fixture(scope="module")
def wf():
    return wifi_dtc(bw=BW).make_waveform(n_symbols=4, seed=2)


def test_skew_degrades_evm_monotonically(wf):
    e = [wifi_dtc(bw=BW, env_skew_s=t).tx.run(wf, noise=False).evm().db
         for t in (0.0, 1e-9, 2e-9, 4e-9)]
    assert all(b > a + 2.0 for a, b in zip(e, e[1:]))


def test_skew_estimation_accuracy(wf):
    """The tolerance is what the consumer needs, not what the estimator
    happens to do: a polar DPD fitted through a residual skew is biased,
    and at 14 bit it does not feel 10 ps but loses 4.5 dB at 50 ps
    (tests/test_polar_dpd.py).  0.005 sample is 7.8 ps here.  The old
    bound, 0.05 sample = 78 ps, let through an estimator that would have
    cost that fit 10 dB."""
    fs = BW * 4
    for skew in (0.8e-9, 2.3e-9, -1.5e-9):
        for noise in (False, True):
            res = wifi_dtc(bw=BW, env_skew_s=skew).tx.run(wf, noise=noise)
            est = estimate_env_skew(res)
            assert abs(est["skew_samples"] - skew * fs) < 0.005  # 0.0001


def test_skew_estimate_refuses_a_grid_finer_than_the_clock():
    """On such a run the command is on the update clock and the output
    on the grid.  Correlated as if sample-for-sample they gave -213 ns
    for an injected 1 ns, without a word."""
    p = wifi_dtc(bw=80e6, oversampling=8, env_skew_s=1e-9)
    res = p.tx.run(p.make_waveform(n_symbols=2, seed=2), noise=False)
    assert res.y.size > res.env_cmd.size
    with pytest.raises(ValueError, match="finer than its update clock"):
        estimate_env_skew(res)
    # the same chip measured on its clock is fine
    p = wifi_dtc(bw=80e6, env_skew_s=1e-9)
    res = p.tx.run(p.make_waveform(n_symbols=2, seed=2), noise=False)
    assert estimate_env_skew(res)["skew_s"] == pytest.approx(1e-9, abs=1e-11)


def test_skew_correction_restores_evm(wf):
    base = wifi_dtc(bw=BW).tx.run(wf, noise=False).evm().db
    p = wifi_dtc(bw=BW, env_skew_s=2e-9)
    res = p.tx.run(wf, noise=False)
    est = estimate_env_skew(res)
    p.tx.cfg = corrected_chain_config(p.tx.cfg, est["skew_s"])
    fixed = p.tx.run(wf, noise=False).evm().db
    assert fixed < base + 1.0
