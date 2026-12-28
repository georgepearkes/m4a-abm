"""Family-care module: off is inert, arithmetic by hand, each route on its own, ledger adds up."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from m4a.calibrate import build_base
from m4a.config import ROOT, load_yaml, set_dotted
from m4a.family_care import LEDGER_ONLY, RANGES, FamilyCare, FamilyCareConfig, compare, ledger, preset
from m4a.macro.frbus_bridge import export_shocks
from m4a.metrics import gross_flows, jobs_table, prior_test
from m4a.montecarlo import draw_params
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


BY_HAND = dict(enabled=True, older_women_share=.2, has_daughter_young_child=.5, spill=.5, unpaid_users_m=10, unpaid_users_growth=0,
               switch_share=.5, hours_per_user=1000, kin_paid=.4, reentry_per_user=.1, ramp_q=1.0, kin_wage_2024=20, aide_price_2024=30,
               hours_per_worker=2000, reentry_productivity=.5)


def test_step_by_hand():
    o = FamilyCare(FamilyCareConfig(**BY_HAND), True, .05).step(2030, 1.0, -4.0, 100_000, 1.5)
    # 4,000k workers lost x .2 x .5 x .5 = 200k back. 5m switchers x 1,000 h = 5bn h = 2,500k workers, 1,000k of them kin
    assert o["reentry_child_k"] == pytest.approx(200)
    assert (o["kin_k"], o["aide_k"]) == (pytest.approx(1000), pytest.approx(1500))
    elder = 3e9 / 1400 * .1 / 1e3                                 # 3bn hours moved to aides, .1 jobs per 1,400 hours
    assert o["reentry_elder_k"] == pytest.approx(elder)
    assert o["kin_pay"] == pytest.approx(2e9 * 30 / 1e9)          # 2bn hours x $20 x 1.5
    assert o["aide_pay"] == pytest.approx(3e9 * 45 / 1e9)         # 3bn hours x $30 x 1.5
    assert o["care_lifted"] == pytest.approx(3e9 * 30 / 1e9)      # the same hours at the rate paid to relatives
    assert o["outlay"] == pytest.approx((60 + 135) * 1.05) and o["new_taxable"] == 0
    assert o["reentry_eff_k"] == pytest.approx(.5 * (200 + elder))


def test_cap_at_unmet_demand_by_hand():
    free = FamilyCare(FamilyCareConfig(**BY_HAND), True, .05).step(2030, 1.0, -4.0, 100_000, 1.5)
    half = FamilyCare(FamilyCareConfig(**BY_HAND, tax_full_cost=True), True, .05).step(2030, 1.0, -4.0, 100_000, 1.5, unmet=195 / 2)
    for k in ("kin_k", "aide_k", "reentry_elder_k", "kin_pay", "aide_pay", "admin_pay", "outlay", "care_lifted", "switched_m"):
        assert half[k] == pytest.approx(free[k] / 2), k
    assert half["wanted_m"] == free["wanted_m"] == pytest.approx(5) and half["reentry_child_k"] == free["reentry_child_k"]
    assert half["new_taxable"] == pytest.approx(half["outlay"])
    loose = FamilyCare(FamilyCareConfig(**BY_HAND), True, .05).step(2030, 1.0, -4.0, 100_000, 1.5, unmet=500.0)
    assert loose["outlay"] == pytest.approx(free["outlay"])
    none = FamilyCare(FamilyCareConfig(**BY_HAND), True, .05).step(2030, 1.0, -4.0, 100_000, 1.5, unmet=0.0)
    assert none["outlay"] == none["switched_m"] == none["reentry_elder_k"] == 0
    # once the cap binds, the care delivered is fixed, so hours per person must not change the jobs relatives take
    few = FamilyCare(FamilyCareConfig(**{**BY_HAND, "hours_per_user": 800}), True, .05).step(2030, 1.0, -4.0, 100_000, 1.5, unmet=195 / 2)
    assert few["reentry_elder_k"] == pytest.approx(half["reentry_elder_k"]) and few["switched_m"] > half["switched_m"]


def test_more_hours_worked_gives_no_grandmother_effect():
    assert FamilyCare(preset("middle"), False, 0).step(2030, 1, +2.0, 1e5, 1)["reentry_child_k"] == 0


def test_disabled_ignores_every_setting(sim):
    a, b = sim(), sim(FamilyCareConfig(enabled=False, spill=.9, switch_share=.9))
    pd.testing.assert_frame_equal(a.q, b.q)
    assert (a.q.filter(like="fc_") == 0).all().all()


def test_zero_routes_equal_off(sim):
    a, b = sim(), sim(preset("middle", **NO_ELDER, **NO_CHILD))
    memo = "fc_unmet"                     # reported whether or not anyone switches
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


def test_default_money_falls_on_the_deficit(sim):
    off, on = sim(), sim(preset("high"))
    np.testing.assert_allclose(on.q.taxes, off.q.taxes, rtol=1e-12)
    np.testing.assert_allclose(on.q.deficit - off.q.deficit, on.q.fc_outlay, atol=1e-6)
    np.testing.assert_allclose(on.q.nhe - off.q.nhe, on.q.fc_outlay, atol=1e-6)
    assert on.q.fc_outlay.iloc[-1] > 0


def test_full_cost_is_taxed_once(sim):
    off, on = sim(), sim(preset("high", tax_full_cost=True))
    f, q0, q1 = on.cfg.policy.financing, off.q, on.q
    new = q1.fc_new_taxable
    np.testing.assert_allclose(new, q1.fc_outlay)
    base_loss = q1.payroll_tax_base_loss - q0.payroll_tax_base_loss
    # gross new taxes, less the income and payroll tax lost on lower wages, cover the tax-financed share of the cost only
    net = (q1.taxes - q0.taxes) - base_loss
    gross_need = new / (1 - base_loss.iloc[-1] / (q1.taxes - q0.taxes).iloc[-1] * (1 - f.deficit))
    np.testing.assert_allclose(net, gross_need * (1 - f.deficit) - base_loss, rtol=1e-6, atol=1e-6)
    np.testing.assert_allclose(q1.deficit - q0.deficit, q1.fc_outlay - net, atol=1e-6)
    np.testing.assert_allclose(q1.nhe - q0.nhe, q1.fc_outlay, atol=1e-6)
    assert end(on, "mac_gdp_pct") < end(sim(preset("high")), "mac_gdp_pct")


@pytest.mark.parametrize("taxed", [False, True])
def test_frbus_shocks(sim, taxed):
    off, on = sim(), sim(preset("middle", tax_full_cost=taxed))
    a, b = export_shocks(off.q, off.cfg), export_shocks(on.q, on.cfg)
    np.testing.assert_allclose(b.net_outlays_pct - a.net_outlays_pct, 100 * on.q.fc_outlay / on.q.gdp, atol=1e-9)
    np.testing.assert_allclose((b.hours_pct - on.q.mac_hours_pct) / 100 * on.q.mac_emp0_k * on.q.mac_mpl,
                               on.q.fc_reentry_eff_k * on.q.mac_mpl + on.q.fc_kin_pay)
    net = (on.q.taxes - off.q.taxes) - (on.q.payroll_tax_base_loss - off.q.payroll_tax_base_loss)
    np.testing.assert_allclose(b.taxes_pct - a.taxes_pct, 100 * net / on.q.gdp, atol=1e-9)
    assert (net.iloc[-1] > 0) == taxed
    for c in ("comp_loss_pct", "realloc_pct"):
        np.testing.assert_allclose(a[c], b[c], atol=1e-9)


def test_taxes_already_budget_full_home_care_demand(sim):
    """Why the default raises no new taxes: tax rates come from a projection that delivers home care at full demand."""
    from m4a.static import service_uplift
    r = sim()
    base = build_base(r.cfg)
    full, taxed = (service_uplift(base, r.cfg, k)["other_hpc"] for k in ("demand", "delivered"))
    assert taxed == full == pytest.approx(.30)
    s = r.services["other_hpc"].iloc[-1]
    assert s.v - 1 < .5 * (s.d - 1)                       # the model delivers less than half of that growth


@pytest.mark.parametrize("level", ["low", "middle", "high"])
def test_home_care_demand_is_counted_once(sim, level):
    """Care delivered by the base model plus care delivered by the module never exceeds the base model's demand."""
    off, r = sim(), sim(preset(level))
    s, s0 = r.services["other_hpc"], off.services["other_hpc"]
    pd.testing.assert_series_equal(s.d, s0.d)
    pd.testing.assert_series_equal(s.v, s0.v)
    care = r.q.fc_kin_pay + r.q.fc_aide_pay
    np.testing.assert_allclose(r.q.fc_unmet, (s.d - s.v).clip(lower=0) * s.rev0, atol=1e-9)
    assert (care <= r.q.fc_unmet + 1e-9).all() and (care.iloc[4:] > 0).all()
    q = r.q.iloc[-1]
    if level == "low":
        assert q.fc_switched_m == pytest.approx(q.fc_wanted_m) and care.iloc[-1] < q.fc_unmet
    else:
        assert q.fc_switched_m < q.fc_wanted_m and care.iloc[-1] == pytest.approx(q.fc_unmet)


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
                           fc_reentry_eff_k=100.0, fc_outlay=16.0, fc_switched_m=1.0, fc_wanted_m=2.0, fc_kin_k=1.0,
                           fc_reentry_child_k=2.0, fc_reentry_elder_k=3.0, fc_aide_k=4.0, fc_unmet=20.0, fc_new_taxable=0.0,
                           fc_care_lifted=7.0, deficit=9.0, mac_deficit_total=12.0)])
    s = ledger(N(cfg=c, q=q), year=2030)
    # after-tax pay = .1 x .6 x .7 = .042 per thousand workers; 400 thousand lost -> 16.8; half counted -> 8.4 = .84% of 1,000
    assert s.time_of_leavers == pytest.approx(.84)
    assert s.care_relabelled == pytest.approx(-.5)
    assert s.home_time_given_up == pytest.approx(-.75 * .042 * 100 / 10)
    assert s.aides_net == pytest.approx(.6 * .7 - 1.0 - .1)
    assert s.time_adjusted == pytest.approx(-2 + .84 - .5 - .315 - .68)
    assert (s.memo_deficit_pct, s.memo_deficit_with_macro_pct) == (pytest.approx(.9), pytest.approx(1.2))
    assert ledger(N(cfg=c, q=q), gdp_pct=-3.0, year=2030).time_adjusted == pytest.approx(s.time_adjusted - 1)
    assert s.memo_unpaid_care_hours_bn == pytest.approx(400_000 * 2000 / 1e9 * .10)


def test_income_effect_of_the_benefit(sim):
    """With no new taxes, hours move only through the income elasticity on free care and after-tax pay for care already given."""
    off, on = sim(), sim(preset("middle", **NO_CHILD))
    m = on.cfg.macro
    x = on.q.fc_aide_pay + on.q.fc_kin_pay * (1 - m.avg_tax_labor)
    want = 100 * m.labor_supply_income * x / (m.labor_share * on.q.gdp * (1 - m.avg_tax_labor))
    np.testing.assert_allclose(on.q.mac_hours_target_pct - off.q.mac_hours_target_pct, want, atol=1e-9)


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
    for bad in (dict(spill=1.2), dict(kin_paid=-.1), dict(hours_per_worker=0), dict(spill=float("nan")), dict(time_value=1.25), dict(aide_price_2024=0)):
        with pytest.raises(ValueError):
            FamilyCare(FamilyCareConfig(enabled=True, **bad), True, 0)


def test_same_defaults_as_middle():
    m, d = preset("middle"), FamilyCareConfig(enabled=True)
    assert m == d


def test_compare_values_time_the_same_way(sim):
    off, on = sim(), sim(preset("high"))
    c = compare(off, on)
    np.testing.assert_allclose(c.effect, c.on - c.off)
    # same value per hour on both sides, so the time of leavers differs only by the change in hours
    ratio = end(on, "mac_hours_pct") / end(off, "mac_hours_pct")
    assert c.on.time_of_leavers / c.off.time_of_leavers == pytest.approx(ratio, rel=1e-6)
    assert c.off.time_of_leavers == pytest.approx(ledger(off).time_of_leavers * RANGES["time_value"][2] / FamilyCareConfig().time_value)
    assert c.off.time_adjusted == pytest.approx(c.off.gdp + c.off.time_of_leavers)


def test_prior_test_leaves_out_hired_aides(sim):
    off, on = sim(), sim(preset("middle"))
    a, b, q = prior_test(off), prior_test(on), on.q.iloc[-1]
    assert not any("aides" in k or "relatives" in k for k in a)             # nothing new with the module off
    jobs0 = jobs_table(off).query("kind == 'provider' and not group.str.startswith('  ')").baseline.sum()
    for k in ("provider_jobs_pct_end", "provider_jobs_pct_worst", "provider_clinical_pct_end"):              # headline: no aides
        assert b[k] == pytest.approx(a[k])
    assert b["provider_jobs_pct_end_with_aides"] == pytest.approx(a["provider_jobs_pct_end"] + 100 * q.fc_aide_k / jobs0)
    assert b["provider_jobs_pct_end_with_relatives"] == pytest.approx(b["provider_jobs_pct_end_with_aides"] + 100 * q.fc_kin_k / jobs0)
    clin0 = jobs_table(off).query("group == '  of which clinical'").baseline.sum()
    assert b["provider_clinical_pct_end_with_aides"] == pytest.approx(a["provider_clinical_pct_end"] + 100 * q.fc_aide_k / clin0)
    assert b["acute_jobs_pct_end"] == a["acute_jobs_pct_end"]
    assert b["prior_holds"] == a["prior_holds"] and b["prior_holds_with_aides"] != a["prior_holds"]   # counting aides changes the verdict
    by_group = lambda r: jobs_table(r).query("kind != 'memo' and not group.str.startswith('  ')").set_index("group").policy
    d = by_group(on) - by_group(off)
    assert d["LTC/home providers"] == pytest.approx(0) and d["acute providers"] == 0
    memo = jobs_table(on).set_index("group").policy
    assert memo["hired aides, family-care module (not in LTC/home)"] == q.fc_aide_k
    np.testing.assert_allclose(gross_flows(on).gross_bn - gross_flows(off).gross_bn, on.q.groupby("year").fc_outlay.mean(), atol=1e-6)


def test_households_receive_relatives_pay(sim):
    off, on = sim(), sim(preset("middle"))
    pay = on.q.fc_kin_pay * (1 - on.cfg.macro.avg_tax_labor)
    assert pay.iloc[-1] > 0
    np.testing.assert_allclose(on.q.hh_d_disposable - off.q.hh_d_disposable, pay, atol=1e-6)       # no new taxes by default
    d = on.deciles.assign(x=on.deciles.d_disposable - off.deciles.d_disposable)
    np.testing.assert_allclose(d.groupby("t").x.sum(), pay, atol=1e-6)
    last = d[d.t == d.t.max()].x
    assert (last > 0).all() and last.max() < .15 * last.sum()               # spread over working-age adults
    assert (on.q.hh_d_consumption - off.q.hh_d_consumption).iloc[-1] > 0


def test_relatives_pay_reaches_the_macro_block_once(sim, monkeypatch):
    """The macro block counts this pay as demand itself (fc_kin_pay), so it must not also arrive as household consumption."""
    from m4a.macro.internal import InternalMacro
    real, seen = InternalMacro.step, []
    monkeypatch.setattr(InternalMacro, "step", lambda self, x: (seen.append((x["d_cons"], x.get("fc_kin_pay", 0.0))), real(self, x))[1])
    c = load_yaml(DEFAULT)
    base = build_base(c)
    run(c, base)
    n = len(seen)
    c.family = preset("middle", kin_paid=1.0)
    run(c, base)
    off, on = np.array(seen[:n]), np.array(seen[n:])
    np.testing.assert_allclose(on[:, 0], off[:, 0], atol=1e-9)
    assert on[-1, 1] > 0


def test_cap_follows_the_home_care_rate(sim):
    a, b = sim(preset("high")), sim(preset("high"), policy__other_rate=1.1)
    s, x, y = b.services["other_hpc"].iloc[-1], a.q.iloc[-1], b.q.iloc[-1]
    assert y.fc_unmet == pytest.approx((s.d - s.v) * s.rev0 * 1.1)
    # pay and cap both follow the rate, so hours change only as far as the gap itself does
    assert y.fc_aide_k / x.fc_aide_k == pytest.approx((y.fc_unmet / 1.1) / x.fc_unmet)
    assert y.fc_aide_pay / y.fc_aide_k == pytest.approx(1.1 * x.fc_aide_pay / x.fc_aide_k)


def test_monte_carlo_summary_keeps_both_verdicts(sim):
    from m4a.montecarlo import summarize_run
    off, on = summarize_run(sim()), summarize_run(sim(preset("middle")))
    assert set(on) - set(off) == {"prior_holds_with_aides", "provider_jobs_pct_end_with_aides", "provider_clinical_pct_end_with_aides",
                                  "provider_jobs_pct_end_with_relatives"}
    assert set(off) <= set(on) and on["prior_holds"] == off["prior_holds"]


def test_monte_carlo_draws(sim):
    c = load_yaml(DEFAULT)
    off = draw_params(c, 3)
    assert not any(k.startswith("family.") for k in off)
    c.family = preset("middle")
    on = draw_params(c, 3)
    assert {k: v for k, v in on.items() if not k.startswith("family.")} == off      # paired with the run without the module
    fam = {k[7:]: v for k, v in on.items() if k.startswith("family.")}
    assert set(fam) == set(RANGES) - set(LEDGER_ONLY)
    assert all(min(RANGES[k]) <= v <= max(RANGES[k]) for k, v in fam.items())
    c.mc.uncertain = {"family.spill": [.1, .1, .1]}
    own = draw_params(c, 3)
    assert own["family.spill"] == .1 and {k: own[k] for k in off} == off
    c.mc.uncertain = {"family.kin_paid": [.70, .35, .15]}                    # written high to low, as in RANGES
    assert len({draw_params(c, i)["family.kin_paid"] for i in range(5)}) == 5
    c.mc.uncertain = {"family.kin_paid": [.15, .70, .35]}
    with pytest.raises(ValueError, match="low, mode, high"):
        draw_params(c, 0)


@pytest.mark.parametrize("level", ["low", "middle", "high"])
def test_scenario_files_match_presets(level):
    c = load_yaml(ROOT / "configs" / "scenarios" / "variants" / f"central_family_{level}.yaml")
    assert c.family == preset(level)
