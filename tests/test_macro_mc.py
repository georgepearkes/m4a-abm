import numpy as np

from m4a.config import Config
from m4a.macro.internal import InternalMacro
from m4a.montecarlo import draw_params

ZERO = dict(gdp0=30000.0, d_health_real=0.0, d_cons=0.0, d_invest=0.0, d_return_work=0.0, d_unearned=0.0,
            comp_after_tax0=12000.0, dL_health_k=0.0, displaced_k=0.0, emp0_k=163000.0, lf0_k=170000.0,
            avg_product_nonhealth=0.18, d_health_income=0.0, health_price_log=0.0, health_pce_share=0.17, deficit_abm=0.0)


def test_macro_zero_shock_is_zero():
    m = InternalMacro(Config())
    for _ in range(40):
        r = m.step(dict(ZERO))
    assert all(abs(v) < 1e-12 for v in r.values() if isinstance(v, float) and v != r["mpl"])


def test_macro_demand_impulse_raises_gdp_and_rates():
    m = InternalMacro(Config())
    out = [m.step(dict(ZERO, d_cons=300.0)) for _ in range(12)]
    assert out[3]["gdp_pct"] > 0 and out[-1]["ffr_pp"] > 0 and out[-1]["du_cyclical"] < 0


def test_labor_tax_lowers_hours_and_potential():
    m = InternalMacro(Config())
    out = [m.step(dict(ZERO, d_return_work=-1200.0)) for _ in range(40)]
    assert out[-1]["hours_pct"] < -2 and out[-1]["potential_pct"] < 0


def test_common_random_numbers():
    a, b = Config(), Config()
    b.policy.hospital_rate = 1.4                     # a different scenario draws the same parameters
    assert draw_params(a, 7) == draw_params(b, 7)
    assert draw_params(a, 7) != draw_params(a, 8)
