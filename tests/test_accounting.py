"""Regression tests for the pre-publication review fixes: financing, phase-in by payer, labor base, wages, sensitivity."""
import numpy as np
import pytest

from m4a.calibrate import MEPS_SERVICES, build_base
from m4a.config import ROOT, load_yaml, set_dotted
from m4a.coverage import coverage_quarterly
from m4a.macro.internal import InternalMacro
from m4a.montecarlo import DEFAULT_UNCERTAIN, draw_params
from m4a.scenarios import POLICY_TORNADO, tornado
from m4a.simulation import first_full_year, run
from m4a.static import coverage_path, identity_gap, score_full, score_path


@pytest.fixture(scope="module")
def cb():
    cfg = load_yaml(ROOT / "configs" / "default.yaml")
    return cfg, build_base(cfg)


@pytest.fixture(scope="module")
def central(cb):
    return run(*cb)


# --- employer payroll tax lowers taxable wages
def test_payroll_tax_base_loss(cb, central):
    cfg, b = cb
    st, q = cfg.structure, central.q
    c = cfg.copy()
    set_dotted(c, "policy.financing", {"employer_payroll": 1.0, "employee_payroll": 0.0, "income_surtax": 0.0,
                                       "high_income": 0.0, "deficit": 0.0})
    L = score_full(b, c, 2032, "naive").lines
    tax = L["tax_employer_payroll"][1]
    feedback = L["wage_passthrough"][1] * st.marginal_tax_rate_wages + L["employer_retained"][1] * st.corp_tax_rate
    # fully financed: the tax net of 25% lost on lower wages covers the whole cost, so nothing is borrowed
    assert L["new_federal_cost_gross"][1] == pytest.approx(feedback + tax * (1 - st.marginal_tax_rate_wages))
    assert L["deficit_financing"][1] == 0
    # simulation: the deficit rebuilt from its parts
    spend = q.sp_benefits + q.sp_admin + q.worker_assistance + q.transition_fund - q.fed_existing - q.state_moe
    fb = q.wage_passthrough * st.marginal_tax_rate_wages + q.employer_retained * st.corp_tax_rate
    assert np.allclose(q.deficit, spend - q.taxes - fb + q.payroll_tax_base_loss)
    assert (q.payroll_tax_base_loss > 0).all() and (q.payroll_tax_base_loss < 0.25 * q.taxes).all()


# --- economy-wide employment grows at its own rate
def test_labor_base_growth(cb, monkeypatch):
    cfg, b = cb
    seen = []
    step = InternalMacro.step
    monkeypatch.setattr(InternalMacro, "step", lambda self, x: (seen.append((x["emp0_k"], x["lf0_k"])), step(self, x))[1])
    run(cfg, b)
    yrs = cfg.time.start_year - cfg.time.base_year + (cfg.time.quarters - 1) / 4
    g = (1 + cfg.macro.baseline_lf_growth) ** yrs
    assert seen[-1] == pytest.approx((cfg.macro.emp0_k * g, cfg.macro.lf0_k * g))
    assert seen[-1][0] < 175_000        # BLS projects ~175m jobs in 2034 on a broader (jobs, not persons) count


# --- phase-in differs by payer
def test_phase_in_by_payer(cb):
    cfg, b = cb
    c1, c4 = coverage_quarterly(b, cfg)[0], coverage_quarterly(b, cfg)[-1]
    assert c1.payer["medicare"] > 0.97          # existing enrollees of any age are covered from year 1
    assert c1.payer["chip"] == pytest.approx(1.0, abs=1e-3)   # (18-year-olds can be imputed undocumented)
    assert c1.esi < 0.55 and c1.esi < c1.volume < c1.payer["medicare"]
    p = b.persons                                # independent count of employer-plan dollars moved in year 1
    phi = sum(p[k] for k in p.columns if k.startswith("s_") and k.endswith("_phi")) * p.w
    m = ((p.age.fillna(40) >= 55) | (p.age.fillna(40) < 19)) & ~p.undoc & (p["cov"] == "esi")
    young = phi[m].sum() / phi[p["cov"] == "esi"].sum()
    assert young <= c1.esi < young + 0.12        # a little higher: retirees' employer coverage moves too
    assert 0.92 < min(c4.payer.values()) and max(c4.payer.values()) <= 1.0


@pytest.mark.parametrize("scen", ["default.yaml", "scenarios/sanders_s1129.yaml", "scenarios/variants/central_no_ltc.yaml"])
def test_payment_identity_through_phase_in(cb, scen):
    _, scores = score_path(cb[1], load_yaml(ROOT / "configs" / scen), "delivered")
    assert max(abs(identity_gap(s)) for s in scores.values()) < 1e-6


@pytest.mark.parametrize("mode", ["age_stepdown", "linear"])
def test_dynamic_reproduces_static_through_phase_in(cb, mode):
    cfg, b = cb
    c = cfg.copy()
    c.policy.phase_in_mode, c.policy.bir_reduction = mode, 0.0
    c.structure.uplift_scale, c.structure.ltc_demand_uplift = 0.0, 0.0
    c.behavior.supply_elasticity = {k: 0.0 for k in c.behavior.supply_elasticity}
    c.behavior.gap_close = {k: 1.0 for k in c.behavior.gap_close}
    c.behavior.rent_sharing_elasticity = c.behavior.provider_wage_tightness_response = 0.0
    c.behavior.wait_elasticity, c.behavior.capacity_slack, c.behavior.clinical_hire_speed = 0.0, 10.0, 1.0
    c.behavior.closure_margin, c.behavior.distress_cost_cut_max = -9.0, 0.0
    a = run(c, b).q.groupby("year").mean(numeric_only=True)
    _, sc = score_path(b, c, "naive")
    tol = 1e-6 if mode == "age_stepdown" else 1e-4     # coverage moves within the year: mean of ratios vs ratio of means
    for y in a.index:
        L = sc[y].lines
        for col, key in (("nhe", "nhe"), ("sp_benefits", "sp_benefits"), ("employer_saved", "employer_premiums_saved"),
                         ("fed_existing", "src_federal_existing_to_sp"), ("state_moe", "src_state_moe")):
            assert a.loc[y, col] == pytest.approx(L[key][1], rel=tol), (y, col)


# --- single-payer staff cost rises with wages
def test_sp_admin_jobs_use_current_wages(cb, central):
    cfg, b = cb
    q, y = central.q, 2036
    cost_per_job = (q.sp_admin - (-q.stream_public_admin)) * cfg.structure.sp_admin_labor_share / q.sp_admin_jobs_k * 1e3
    growth = float(cost_per_job[q.year == y].iloc[-1]) / cfg.structure.sp_admin_comp_k
    assert 1.02 ** 11 < growth < 1.045 ** 11


# --- sensitivity plumbing
def test_transition_fund_tornado_has_effect(cb):
    k = "policy.transition_fund_bn"
    df = tornado(*cb, policy_knobs={k: POLICY_TORNADO[k]}, behavior_knobs={}, n_jobs=1).set_index("side")
    assert df.loc["low", "d_closures"] == 0 and df.loc["high", "d_closures"] < 0
    assert df.loc["high", "transition_fund_bn_total"] > 0


def test_mc_keeps_scenario_settings(cb):
    sk = load_yaml(ROOT / "configs" / "scenarios" / "skeptic_mercatus.yaml")
    k = "structure.uplift_scale"
    assert sk.structure.uplift_scale > cb[0].structure.uplift_scale
    d = np.array([[draw_params(c, i)[k] for c in (cb[0], sk)] for i in range(200)])
    assert (d[:, 1] >= d[:, 0]).all() and d[:, 1].mean() > d[:, 0].mean()


def test_mc_modes_are_central_values(cb):
    from m4a.config import get_dotted
    for k, (lo, mode, hi) in DEFAULT_UNCERTAIN.items():
        assert get_dotted(cb[0], k) == pytest.approx(mode) and lo <= mode <= hi, k


# --- hospitals, timing
def test_negative_margin_share_excludes_closed(cb, central):
    h, q = central.hospitals_final, central.q
    open_ = h.margin_final.notna()
    assert open_.sum() < len(h)
    assert q.hosp_share_neg.iloc[-1] == pytest.approx((h.margin_final[open_] < 0).mean())


def test_tax_rates_exclude_temporary_programs(cb):
    cfg, b = cb
    assert first_full_year(cfg) == 2030
    big = cfg.copy()
    big.policy.worker_assistance_share = 0.10
    r0, r1 = run(cfg, b), run(big, b)
    assert r0.meta["tax_rate"] == r1.meta["tax_rate"]             # permanent rates do not depend on it
    a0, a1 = (r.q.groupby("year").taxes.mean() for r in (r0, r1))
    assert a1[2027] > a0[2027] and a1[2036] == pytest.approx(a0[2036], rel=1e-3)   # but it is financed while it runs


def test_coverage_path_is_annual_mean(cb):
    cfg, b = cb
    c = cfg.copy()
    c.policy.phase_in_mode = "linear"
    cq = coverage_quarterly(b, c)
    assert coverage_path(b, c)[2027].esi == pytest.approx(np.mean([x.esi for x in cq[:4]]))


# --- central values match the project's literature file and CMS data
def test_central_values_match_literature(cb):
    cfg, b = cb
    lit = {k: v for sec in b.lit.values() if isinstance(sec, dict) for k, v in sec.items()}
    st, pol, mpc = cfg.structure, cfg.policy, cfg.behavior.mpc_by_decile
    pairs = {
        "hospital_commercial_to_medicare": st.rel_price["hospital"]["phi"],
        "hospital_medicaid_to_medicare": st.rel_price["hospital"]["medicaid"],
        "physician_commercial_to_medicare": st.rel_price["physician_clinical"]["phi"],
        "physician_medicaid_to_medicare": st.rel_price["physician_clinical"]["medicaid"],
        "oregon_medicaid_spending_effect": st.uplift_by_cov["uninsured"] * st.uplift_scale,
        "single_payer_plan_admin_share": pol.sp_admin_share,
        "mpc_transitory_income_q1": np.mean(mpc[:2]), "mpc_transitory_income_q3": np.mean(mpc[4:6]),
        "mpc_transitory_income_q5": np.mean(mpc[8:]),
    }
    for k, v in pairs.items():
        assert v == pytest.approx(lit[k]["value"]), k
    assert 0.32 < pol.bir_reduction < 0.41          # about 1/3 (literature file); CBO 33-40%


def test_premium_payers_match_cms_table_5_6(cb):
    s = cb[1].sponsors                              # 2025 $bn as published
    assert s["employer_esi_premiums"] == pytest.approx(817.3 + 50.1 + 270.0, abs=0.5)
    assert s["households_esi_premiums"] == pytest.approx(392.4, abs=0.5)
    assert s["households_nongroup_premiums"] == pytest.approx(90.5, abs=0.5)
    assert s["federal_nongroup_subsidies"] == pytest.approx(126.1, abs=0.5)


def test_public_program_funding_matches_cms(cb):
    s = cb[1].sponsors                              # Tables 5-3, 5-4, 5-5, 2025
    assert s["households_medicare_premiums"] == pytest.approx(141.3, abs=0.5)
    fed, state = s["federal_medicaid"], s["state_medicaid"]
    assert fed / (fed + state) == pytest.approx(658.8 / (658.8 + 371.4), abs=1e-3)


def test_demand_uplift_rationale(cb):
    cfg, b = cb
    u, p = cfg.structure.uplift_by_cov, b.persons
    sv = list(MEPS_SERVICES.values())
    tot = lambda pat: (sum(p[pat.format(s)] for s in sv) * p.w).groupby(p["cov"]).sum()
    oop = tot("s_{}_oop") / tot("spend_{}")
    ratio = {k: u[k] / oop[k] for k in ("nongroup", "esi", "medicare", "medicaid", "medicare_medicaid")}
    assert max(ratio.values()) / min(ratio.values()) < 1.06      # proportional to out-of-pocket share
    assert max(u.values()) == u["uninsured"]                     # nobody responds more than the uninsured
    r = load_yaml(ROOT / "configs/scenarios/variants/central_rand_demand.yaml").structure.uplift_by_cov
    assert (r["esi"], r["medicare"], r["uninsured"]) == (0.026, 0.022, 0.25)
