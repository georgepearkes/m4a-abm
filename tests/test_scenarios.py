"""Phase 5: presets load, new policy knobs behave, grid and tornado plumbing."""
import numpy as np
import pytest

from m4a.calibrate import build_base
from m4a.config import ROOT, load_yaml, set_dotted
from m4a.scenarios import FINANCING_PRESETS, _grid_point, preset_paths, tornado
from m4a.simulation import run
from m4a.static import covered_services


@pytest.fixture(scope="module")
def cb():
    cfg = load_yaml(ROOT / "configs" / "default.yaml")
    return cfg, build_base(cfg)


def test_presets_load():
    paths = preset_paths()
    assert len(paths) >= 15
    for p in paths:
        c = load_yaml(p)
        assert c.name == p.stem


def test_financing_presets_sum_to_one():
    for v in FINANCING_PRESETS.values():
        assert abs(sum(v.values()) - 1) < 1e-9


def test_ltc_institutional_split():
    c = load_yaml(ROOT / "configs" / "scenarios" / "sanders_s1129.yaml")
    s = covered_services(c)
    assert "other_hpc" in s and "nursing_ccrc" not in s


def test_global_budget_baseline_exact(cb):
    cfg, b = cb
    c = cfg.copy()
    set_dotted(c, "policy.payment_model", "global_budget")
    c.policy.enabled = False
    r = run(c, b)
    assert np.allclose(r.services["hospital"].v, 1.0) and r.q.hosp_closed.iloc[-1] == 0


def test_global_budget_cuts_closures(cb):
    cfg, b = cb
    ffs = run(cfg, b)
    c = cfg.copy()
    set_dotted(c, "policy.payment_model", "global_budget")
    gb = run(c, b)
    assert gb.q.hosp_closed.iloc[-1] < ffs.q.hosp_closed.iloc[-1]
    assert np.isfinite(gb.q.hospital_rate).all()


def test_transition_fund_monotone_and_capped(cb):
    cfg, b = cb
    out = {}
    for bn in (0.0, 25.0, 100.0):
        c = cfg.copy()
        set_dotted(c, "policy.transition_fund_bn", bn)
        set_dotted(c, "policy.transition_fund_years", 5)
        r = run(c, b)
        out[bn] = r
        assert (r.q.transition_fund <= bn + 1e-9).all()
    c5 = {bn: int(r.q.hosp_closed.iloc[19]) for bn, r in out.items()}
    assert c5[100.0] <= c5[25.0] <= c5[0.0]
    assert (out[0.0].q.transition_fund == 0).all()


def test_grid_point(cb):
    cfg, b = cb
    s, paths = _grid_point(cfg, b, {"policy.hospital_rate": 1.3, "financing": "deficit"})
    assert s["policy.hospital_rate"] == 1.3 and len(paths) == cfg.time.quarters // 4
    assert {"gdp_pct", "provider_jobs_pct", "deficit_pct_gdp"} <= set(paths.columns)


def test_tornado_small(cb):
    cfg, b = cb
    df = tornado(cfg, b, policy_knobs={"policy.hospital_rate": (1.0, 1.3)}, behavior_knobs={}, n_jobs=1)
    assert set(df.side) == {"central", "low", "high"}
    hi = df[df.side == "high"].iloc[0]
    assert hi.d_closures < 0          # higher hospital rate -> fewer closures
