import numpy as np
import pytest

from m4a.calibrate import build_base
from m4a.config import ROOT, Config, load_yaml
from m4a.metrics import provider_jobs
from m4a.simulation import run


@pytest.fixture(scope="module")
def base():
    return build_base(Config())


@pytest.fixture(scope="module")
def central(base):
    return run(load_yaml(ROOT / "configs" / "default.yaml"), base)


def test_baseline_is_exact_equilibrium(base):
    r = run(Config().baseline(), base)
    q = r.q
    assert np.abs(q.nhe - q.nhe0).max() < 1e-9
    assert np.abs(q.clin_jobs_k - q.clin_jobs0_k).max() < 1e-9
    assert q.hosp_closed.max() == 0 and np.abs(q.deficit).max() < 1e-9
    for s, x in r.services.items():
        assert np.allclose(x[["v", "n", "omega", "p", "beta"]].values, 1.0), s


def test_reproducible(base, central):
    r2 = run(load_yaml(ROOT / "configs" / "default.yaml"), base)
    assert np.allclose(central.q.select_dtypes("number").values, r2.q.select_dtypes("number").values, equal_nan=True)


def test_states_bounded(central):
    for s, x in central.services.items():
        assert (x[["v", "n", "omega", "beta", "p"]] > 0).all().all(), s
        assert ((x.wait >= -1e-12) & (x.wait < 1)).all(), s
    q = central.q
    assert (q.displaced_unemployed_k >= 0).all()
    assert (q.hosp_closed.diff().fillna(0) >= 0).all()


def test_higher_hospital_rate_fewer_closures(base):
    lo, hi = Config(), Config()
    lo.policy.hospital_rate, hi.policy.hospital_rate = 1.0, 1.3
    assert run(hi, base).q.hosp_closed.iloc[-1] < run(lo, base).q.hosp_closed.iloc[-1]


def test_no_bir_cut_keeps_bir_staff(base):
    c = Config()
    c.policy.bir_reduction = 0.0
    r = run(c, base)
    assert np.allclose(r.q.bir_jobs_k, r.q.bir_jobs0_k)


def test_more_demand_more_clinical_jobs(base):
    lo, hi = Config(), Config()
    hi.structure.uplift_scale = 1.5
    pj = lambda r: provider_jobs(r).query("t == t.max()").clin.sum()
    assert pj(run(hi, base)) > pj(run(lo, base))


def test_dynamic_reproduces_static_naive(base):
    from m4a.static import score_path
    c = load_yaml(ROOT / "configs" / "default.yaml")
    c.policy.phase_in_mode, c.policy.bir_reduction = "immediate", 0.0
    c.structure.uplift_scale, c.structure.ltc_demand_uplift = 0.0, 0.0
    c.behavior.supply_elasticity = {k: 0.0 for k in c.behavior.supply_elasticity}
    c.behavior.gap_close = {k: 1.0 for k in c.behavior.gap_close}
    c.behavior.rent_sharing_elasticity = c.behavior.provider_wage_tightness_response = 0.0
    c.behavior.wait_elasticity, c.behavior.capacity_slack, c.behavior.clinical_hire_speed = 0.0, 10.0, 1.0
    c.behavior.closure_margin, c.behavior.distress_cost_cut_max = -9.0, 0.0
    a = run(c, base).q.groupby("year")[["nhe", "sp_benefits"]].mean()
    _, sc = score_path(base, c, "naive")
    for y in a.index:
        assert abs(a.loc[y, "nhe"] / sc[y].lines["nhe"][1] - 1) < 1e-6
        assert abs(a.loc[y, "sp_benefits"] / sc[y].lines["sp_benefits"][1] - 1) < 1e-6
