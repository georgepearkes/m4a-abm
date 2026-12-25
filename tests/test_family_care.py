"""Family-care module: off is inert, arithmetic by hand, each route on its own, ledger adds up."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from m4a.calibrate import build_base
from m4a.config import load_yaml, set_dotted
from m4a.family_care import RANGES, FamilyCare, FamilyCareConfig, ledger, preset
from m4a.macro.frbus_bridge import export_shocks
from m4a.simulation import run

DEFAULT = Path(__file__).resolve().parents[1] / "configs" / "default.yaml"
NO_ELDER, NO_CHILD = dict(switch_share=0.0), dict(spill=0.0)


@pytest.fixture(scope="module")
def sim():
    base, cache = build_base(load_yaml(DEFAULT)), {}

    def go(fc=None, **dotted):
        key = repr((fc, sorted(dotted.items())))
        if key not in cache:
            c = load_yaml(DEFAULT)
            for k, v in dotted.items():
                set_dotted(c, k.replace("__", "."), v)
            if fc is not None:
                c.family = fc
            cache[key] = run(c, base)
        return cache[key]
    return go


def end(r, col):
    return r.q[r.q.year == 2036][col].mean()


def test_step_by_hand():
    fc = FamilyCareConfig(enabled=True, older_women_share=.2, has_daughter_young_child=.5, spill=.5, unpaid_users_m=10,
                          unpaid_users_growth=0, switch_share=.5, hours_per_user=1000, kin_paid=.4, reentry_per_user=.1,
                          ramp_q=1.0, care_wage_2024=20, hours_per_worker=2000, reentry_productivity=.5)
    o = FamilyCare(fc, True, .05).step(2030, 1.0, -4.0, 100_000, 1.5)
    # 4,000k workers lost x .2 x .5 x .5 = 200k back. 5m switchers x 1,000 h = 5bn h = 2,500k workers, 1,000k of them kin
    assert o["reentry_child_k"] == pytest.approx(200)
    assert (o["kin_k"], o["aide_k"]) == (pytest.approx(1000), pytest.approx(1500))
    assert o["reentry_elder_k"] == pytest.approx(5000 * .6 * .1)
    assert o["kin_pay"] == pytest.approx(2e9 * 30 / 1e9)          # 2bn hours x $30
    assert o["outlay"] == pytest.approx((60 + 90) * 1.05) == pytest.approx(o["new_taxable"])
    assert o["reentry_eff_k"] == pytest.approx(.5 * 500)


def test_more_hours_worked_gives_no_grandmother_effect():
    assert FamilyCare(preset("middle"), False, 0).step(2030, 1, +2.0, 1e5, 1)["reentry_child_k"] == 0


def test_disabled_ignores_every_setting(sim):
    a, b = sim(), sim(FamilyCareConfig(enabled=False, spill=.9, switch_share=.9))
    pd.testing.assert_frame_equal(a.q, b.q)
    assert (a.q.filter(like="fc_") == 0).all().all()


def test_zero_routes_equal_off(sim):
    a, b = sim(), sim(preset("middle", **NO_ELDER, **NO_CHILD))
    memo = "fc_already_budgeted"          # reported whether or not anyone switches
    pd.testing.assert_frame_equal(a.q.drop(columns=memo), b.q.drop(columns=memo))


def test_no_long_term_care_no_elder_route(sim):
    r = sim(preset("middle"), policy__ltc=False)
    assert (r.q[["fc_kin_k", "fc_aide_k", "fc_reentry_elder_k", "fc_outlay"]] == 0).all().all()
    assert end(r, "fc_reentry_child_k") > 0


def test_child_route_raises_potential_by_effective_workers_only(sim):
    off, on = sim(), sim(preset("middle", **NO_ELDER))
    want = 100 * end(on, "fc_reentry_eff_k") * end(on, "mac_mpl") / end(on, "gdp")
    assert end(on, "mac_potential_pct") - end(off, "mac_potential_pct") == pytest.approx(want, rel=1e-3)
    assert end(on, "mac_hours_pct") == pytest.approx(end(off, "mac_hours_pct"))      # no cost, so no new taxes


def test_hired_aides_change_potential_only_through_labor_supply(sim):
    off, on = sim(), sim(preset("middle", **NO_CHILD, kin_paid=0.0, reentry_per_user=0.0))
    dh = end(on, "mac_hours_pct") - end(off, "mac_hours_pct")
    assert dh < 0 and end(on, "fc_aide_pay") > 0
    want = dh / 100 * end(on, "mac_emp0_k") * end(on, "mac_mpl") / end(on, "gdp") * 100
    assert end(on, "mac_potential_pct") - end(off, "mac_potential_pct") == pytest.approx(want, rel=2e-2)


def test_paid_relatives_raise_potential_by_their_pay(sim):
    off, on = sim(), sim(preset("middle", **NO_CHILD, kin_paid=1.0))
    assert end(on, "fc_aide_pay") == end(on, "fc_reentry_elder_k") == 0
    lost = (end(on, "mac_hours_pct") - end(off, "mac_hours_pct")) / 100 * end(on, "mac_emp0_k") * end(on, "mac_mpl")
    want = 100 * (end(on, "fc_kin_pay") + lost) / end(on, "gdp")
    assert end(on, "mac_potential_pct") - end(off, "mac_potential_pct") == pytest.approx(want, rel=1e-2)


def test_first_quarter_demand_counts_each_dollar_once():
    """Macro block alone: paid relatives add their pay once; aides add their pay less the after-tax pay they left behind."""
    from m4a.config import Config
    from m4a.macro.internal import InternalMacro
    x = dict(gdp0=30000.0, d_health_real=0.0, d_cons=0.0, d_invest=0.0, d_return_work=0.0, d_unearned=0.0, comp_after_tax0=12000.0,
             dL_health_k=0.0, displaced_k=0.0, emp0_k=163000.0, lf0_k=170000.0, avg_product_nonhealth=0.18, d_health_income=0.0,
             health_price_log=0.0, health_pce_share=0.17, deficit_abm=0.0)
    m = Config().macro
    kin = InternalMacro(Config()).step({**x, "fc_kin_pay": 300.0})
    assert kin["potential_pct"] == pytest.approx(1.0) and kin["impulse_pct"] == pytest.approx(1.0)   # no investment boom
    aide = InternalMacro(Config()).step({**x, "fc_aide_pay": 300.0})
    assert aide["potential_pct"] == 0
    assert aide["impulse_pct"] == pytest.approx(1 - (1 - m.import_share) * m.mpc_permanent * (1 - m.avg_tax_labor))


def test_money_is_financed_once(sim):
    off, on = sim(), sim(preset("high"))
    f, q0, q1 = on.cfg.policy.financing, off.q, on.q
    new = q1.fc_new_taxable
    assert (new <= q1.fc_outlay).all() and new.iloc[-1] > 0
    base_loss = q1.payroll_tax_base_loss - q0.payroll_tax_base_loss
    # gross new taxes, less the income and payroll tax lost on lower wages, cover the tax-financed share of the NEW need only
    net = (q1.taxes - q0.taxes) - base_loss
    gross_need = new / (1 - base_loss.iloc[-1] / (q1.taxes - q0.taxes).iloc[-1] * (1 - f.deficit))
    np.testing.assert_allclose(net, gross_need * (1 - f.deficit) - base_loss, rtol=1e-6, atol=1e-6)
    np.testing.assert_allclose(q1.deficit - q0.deficit, q1.fc_outlay - net, atol=1e-6)
    np.testing.assert_allclose(q1.nhe - q0.nhe, q1.fc_outlay, atol=1e-6)


def test_frbus_shocks(sim):
    off, on = sim(), sim(preset("middle"))
    a, b = export_shocks(off.q, off.cfg), export_shocks(on.q, on.cfg)
    np.testing.assert_allclose(b.net_outlays_pct - a.net_outlays_pct, 100 * on.q.fc_outlay / on.q.gdp, atol=1e-9)
    np.testing.assert_allclose((b.hours_pct - on.q.mac_hours_pct) / 100 * on.q.mac_emp0_k * on.q.mac_mpl,
                               on.q.fc_reentry_eff_k * on.q.mac_mpl + on.q.fc_kin_pay)
    net = (on.q.taxes - off.q.taxes) - (on.q.payroll_tax_base_loss - off.q.payroll_tax_base_loss)
    np.testing.assert_allclose(b.taxes_pct - a.taxes_pct, 100 * net / on.q.gdp, atol=1e-9)
    for c in ("comp_loss_pct", "realloc_pct"):
        np.testing.assert_allclose(a[c], b[c], atol=1e-9)


def test_taxes_already_budget_full_home_care_demand(sim):
    """The claim behind already_budgeted: tax rates come from a projection that delivers home care at full demand."""
    from m4a.static import service_uplift
    r = sim()
    base = build_base(r.cfg)
    full, taxed = (service_uplift(base, r.cfg, k)["other_hpc"] for k in ("demand", "delivered"))
    assert taxed == full == pytest.approx(.30)
    s = r.services["other_hpc"].iloc[-1]
    assert s.v - 1 < .5 * (s.d - 1)                       # the model delivers less than half of that growth
    q = sim(preset("middle")).q.iloc[-1]
    assert q.fc_already_budgeted == pytest.approx((s.d - s.v) * s.rev0 * (1 + r.cfg.policy.sp_admin_share))
    assert q.fc_new_taxable == pytest.approx(max(0, q.fc_outlay - q.fc_already_budgeted))


def test_reported_jobs_include_returners(sim):
    r = sim(preset("middle")).q.iloc[-1]
    want = (r.mac_emp0_k * r.mac_hours_pct / 100 - r.mac_du_total / 100 * 170000 / 163000 * r.mac_emp0_k
            + r.fc_kin_k + r.fc_reentry_elder_k + r.fc_reentry_child_k)
    assert r.mac_d_employment_k == pytest.approx(want, rel=1e-6)


def test_ledger_by_hand():
    from types import SimpleNamespace as N
    from m4a.config import Config
    c = Config()
    c.family = FamilyCareConfig(enabled=True, time_value=.5, relief_value=.6, relative_surplus=.25, hours_per_worker=2000)
    q = pd.DataFrame([dict(year=2030, gdp=1000.0, mac_gdp_pct=-2.0, mac_avg_product_nonhealth=.1, mac_hours_pct=-4.0,
                           mac_emp0_k=10_000.0, mac_d_employment_k=-1.0, fc_kin_pay=5.0, fc_aide_pay=10.0, fc_admin_pay=1.0,
                           fc_reentry_eff_k=100.0, fc_outlay=16.0, fc_switched_m=1.0, fc_kin_k=1.0, fc_reentry_child_k=2.0,
                           fc_reentry_elder_k=3.0, fc_aide_k=4.0, fc_already_budgeted=0.0, fc_new_taxable=16.0)])
    s = ledger(N(cfg=c, q=q), year=2030)
    # after-tax pay = .1 x .6 x .7 = .042 per thousand workers; 400 thousand lost -> 16.8; half counted -> 8.4 = .84% of 1,000
    assert s.time_of_leavers == pytest.approx(.84)
    assert s.care_relabelled == pytest.approx(-.5)
    assert s.home_time_given_up == pytest.approx(-.75 * .042 * 100 / 10)
    assert s.aides_net == pytest.approx(-.4 * 1.0 - .1)
    assert s.time_adjusted == pytest.approx(-2 + .84 - .5 - .315 - .5)
    assert ledger(N(cfg=c, q=q), gdp_pct=-3.0, year=2030).time_adjusted == pytest.approx(s.time_adjusted - 1)
    assert s.memo_unpaid_care_hours_bn == pytest.approx(400_000 * 2000 / 1e9 * .10)


def test_income_effect_of_the_benefit(sim):
    """With no new taxes, hours move only through the income elasticity on free care and after-tax pay for care already given."""
    off, on = sim(), sim(preset("low", **NO_CHILD))
    assert (on.q.fc_new_taxable.iloc[-8:] == 0).all()
    m = on.cfg.macro
    x = on.q.fc_aide_pay + on.q.fc_kin_pay * (1 - m.avg_tax_labor)
    want = 100 * m.labor_supply_income * x / (m.labor_share * on.q.gdp * (1 - m.avg_tax_labor))
    np.testing.assert_allclose((on.q.mac_hours_target_pct - off.q.mac_hours_target_pct).iloc[-8:], want.iloc[-8:], rtol=1e-6)


def test_ramp_and_growth():
    fc = FamilyCareConfig(enabled=True, ramp_q=.25, unpaid_users_growth=.10, unpaid_users_m=8, switch_share=.5)
    f = FamilyCare(fc, True, 0.0)
    got = [f.step(2031, c, 0.0, 1e5, 1.0)["switched_m"] for c in (1.0, 1.0, .5)]
    assert got == pytest.approx([4.4 * .25, 4.4 * .4375, 4.4 * (.4375 + .25 * (.5 - .4375))])


def test_needs_a_macro_block(sim):
    with pytest.raises(ValueError, match="macro block"):
        sim(preset("middle"), macro__closure="none")


def test_ranges_ordered_and_bad_values_refused():
    assert all(min(a, c) <= b <= max(a, c) for a, b, c in RANGES.values())
    for bad in (dict(spill=1.2), dict(kin_paid=-.1), dict(hours_per_worker=0), dict(spill=float("nan"))):
        with pytest.raises(ValueError):
            FamilyCare(FamilyCareConfig(enabled=True, **bad), True, 0)


def test_same_defaults_as_middle():
    m, d = preset("middle"), FamilyCareConfig(enabled=True)
    assert m == d
