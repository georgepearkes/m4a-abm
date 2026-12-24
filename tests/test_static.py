import numpy as np
import pytest

from m4a.calibrate import build_base, check_table
from m4a.config import ROOT, Config, load_yaml
from m4a.static import (covered_share_path, hospital_static, identity_gap, score_full)


@pytest.fixture(scope="module")
def base():
    return build_base(Config())


def test_calibration_hits_targets(base):
    ct = check_table(base)
    assert ct.err_pct.abs().max() < 0.01


@pytest.mark.parametrize("mode", ["naive", "demand", "delivered"])
def test_payment_identity(base, mode):
    for yaml in ("default.yaml", "scenarios/cbo/cbo_opt1.yaml", "scenarios/cbo/cbo_opt5.yaml"):
        cfg = load_yaml(ROOT / "configs" / yaml)
        s = score_full(base, cfg, 2030, mode)
        assert abs(identity_gap(s)) < 1e-6


def test_policy_off_is_baseline(base):
    cfg = Config().baseline()
    s = score_full(base, cfg, 2030, "naive", cover_share=0.0)
    for k, (b, p) in s.lines.items():
        assert p == pytest.approx(b, abs=1e-6), k
    assert np.allclose(s.ledger.delta, 0, atol=1e-6)
    assert covered_share_path(base, cfg).max() == 0


def test_naive_holds_utilization(base):
    s = score_full(base, Config(), 2030, "naive")
    assert (s.blocks.loc[s.blocks.index != "hospital", "volume_effect"].abs() < 1e-6).all()


def test_higher_rate_raises_hospital_margins(base):
    lo, hi = Config(), Config()
    lo.policy.hospital_rate, hi.policy.hospital_rate = 1.0, 1.3
    assert hospital_static(base, hi).margin1.median() > hospital_static(base, lo).margin1.median()


def test_zero_passthrough(base):
    cfg = Config()
    cfg.behavior.passthrough = 0.0
    s = score_full(base, cfg, 2030, "naive")
    assert s.lines["wage_passthrough"][1] == 0
