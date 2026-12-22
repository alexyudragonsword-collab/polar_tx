"""AM/PM path skew: EVM impact, estimation accuracy, correction."""
from dataclasses import replace

import numpy as np
import pytest
from scipy.signal import lfilter

from polartx.cal import (
    corrected_chain_config,
    estimate_env_skew,
    estimate_skew_joint,
)
from polartx.chain import advance
from polartx.presets import lte20_adpll, wifi_dtc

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


# ------------------------------------------------- skew vs common delay

def _late(samples):
    """Everything after the DPA late by ``samples``: envelope and phase
    alike, so no skew at all."""
    return lambda y: advance(y, -samples)


def _measured(skew=0.0, after=None, noise=True):
    p = wifi_dtc(bw=BW, env_skew_s=skew)
    p.tx.memory = after
    return p, p.tx.run(p.make_waveform(n_symbols=4, seed=2), noise=noise,
                       seed=3)


def test_joint_estimate_tells_a_common_delay_from_a_skew():
    """What ``estimate_env_skew`` cannot do by construction: it reads the
    envelope's delay against its command, which is skew + common delay.
    The joint estimate returns the two separately.  Tolerance as above:
    what the fit that follows can take (0.005 sample = 7.8 ps)."""
    fs = BW * 4
    for skew, late in ((0.0, 0.3), (200e-12, 0.3), (-2e-9, 1.7),
                       (0.8e-9, 0.0)):
        _, res = _measured(skew, _late(late) if late else None)
        got = estimate_skew_joint(res)
        assert abs(got["skew_samples"] - skew * fs) < 0.005, (skew, late)  # 3e-5
        assert abs(got["common_delay_samples"] - late) < 0.005, (skew, late)
        assert got["static_nmse_db"] < -55.0          # measured -62.2
        # the envelope-only reading takes the delay for skew
        miss = estimate_env_skew(res)["skew_samples"] - skew * fs
        assert miss == pytest.approx(late, abs=0.05), (skew, late)


def test_joint_correction_leaves_a_common_delay_alone():
    """The damage the distinction prevents, at the receiver's own
    equalization.  A pure output delay costs a per-tone receiver
    nothing; "correcting" it as a skew does."""
    def per_tone(p):
        return p.tx.run(p.make_waveform(n_symbols=4, seed=7),
                        noise=False).evm(equalize="per_tone").db

    p, res = _measured(0.0, _late(0.3))
    clean = per_tone(p)
    cfg = p.tx.cfg
    p.tx.cfg = corrected_chain_config(cfg, estimate_env_skew(res)["skew_s"])
    assert per_tone(p) > clean + 3.0                  # measured +18.7
    p.tx.cfg = corrected_chain_config(cfg, estimate_skew_joint(res)["skew_s"])
    assert abs(per_tone(p) - clean) < 0.1             # measured 0.00

    # and with a real skew under the same delay it takes out the skew
    p, res = _measured(300e-12, _late(0.3))
    assert per_tone(p) > clean + 1.0                  # measured +14.9
    p.tx.cfg = corrected_chain_config(p.tx.cfg,
                                      estimate_skew_joint(res)["skew_s"])
    assert abs(per_tone(p) - clean) < 0.1


def test_joint_estimate_needs_the_delivered_phase():
    """An ADPLL whose two-point gain is 3 % off does not deliver the
    phase it was commanded.  Against the delivered phase the estimate is
    unaffected; against the command that error is read as more than a
    nanosecond of skew -- and the leftover says the model does not fit.
    A chip that observes only its command calibrates the gain first."""
    p = lte20_adpll(dpd=False, mode="event", dp_gain=1.03)
    p.tx.cfg = replace(p.tx.cfg, env_skew_s=200e-12)
    p.tx.memory = _late(0.3)
    res = p.tx.run(p.make_waveform(n_symbols=6, seed=1), noise=True, seed=3)
    good = estimate_skew_joint(res)
    assert good["skew_s"] == pytest.approx(200e-12, abs=5e-12)   # 0.08 ps
    assert good["static_nmse_db"] < -55.0                        # -62.9
    bad = estimate_skew_joint(res, phase=res.phase_cmd)
    assert abs(bad["skew_s"] - 200e-12) > 500e-12                # 1170 ps
    assert bad["static_nmse_db"] > -40.0                         # -21.4


def test_joint_estimate_closes_on_zero_after_a_dispersive_path():
    """A filter after the DPA is not one delay, and the model has only
    one.  A single reading then misses by a fraction of the skew -- but
    it reads zero at zero, which is what a calibration loop needs:
    estimate, correct, estimate again."""
    lagrange = np.array([-0.0455, 0.8645, 0.2015, -0.0205])   # 1.3 samples

    def after(y):
        return lfilter(lagrange, [1.0], y)

    _, res = _measured(0.0, after, noise=False)
    zero = estimate_skew_joint(res)
    assert abs(zero["skew_s"]) < 2e-12                # measured 0.02 ps
    # the leftover is well off the floor: the estimate says it is biased
    assert zero["static_nmse_db"] > -58.0             # -62.1 without the filter

    skew = 200e-12
    first = None
    for _ in range(3):
        _, res = _measured(skew, after, noise=False)
        est = estimate_skew_joint(res)["skew_s"]
        first = est if first is None else first
        skew -= est
    assert abs(first - 200e-12) > 5e-12               # one reading: 16 ps off
    assert abs(skew) < 2e-12                          # three passes: 0.1 ps


def test_joint_estimate_refuses_what_it_cannot_read():
    _, res = _measured(200e-12, noise=False)
    # the true skew is 0.128 sample: outside this range there is no minimum
    with pytest.raises(ValueError, match="no skew within"):
        estimate_skew_joint(res, max_skew_samples=0.1)
    with pytest.raises(ValueError, match="phase reference has"):
        estimate_skew_joint(res, phase=res.phase_out[:-1])
    # the phase of another burst: nothing left to fit
    other = wifi_dtc(bw=BW)
    foreign = other.tx.run(other.make_waveform(n_symbols=4, seed=9),
                           noise=False).phase_out
    with pytest.raises(ValueError, match="unexplained"):
        estimate_skew_joint(res, phase=foreign)
    p = wifi_dtc(bw=80e6, oversampling=8, env_skew_s=1e-9)
    fine = p.tx.run(p.make_waveform(n_symbols=2, seed=2), noise=False)
    with pytest.raises(ValueError, match="finer than its update clock"):
        estimate_skew_joint(fine)
