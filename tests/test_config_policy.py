import numpy as np
import pytest

from m4a.config import Config, from_dict, load_yaml, set_dotted, ROOT
from m4a.policy import build_schedule


def test_default_yaml_loads():
    c = load_yaml(ROOT / "configs" / "default.yaml")
    assert c.policy.enabled and c.name == "central"


def test_strict_keys():
    with pytest.raises(KeyError):
        from_dict({"policy": {"no_such_knob": 1}})
    with pytest.raises(KeyError):
        from_dict({"behavior": {"price_elasticity": {"no_such_service": -0.1}}})


def test_financing_must_sum_to_one():
    with pytest.raises(ValueError):
        from_dict({"policy": {"financing": {"deficit": 0.9}}})


def test_baseline_has_no_policy():
    s = build_schedule(Config().baseline())
    assert not s.active.any() and not s.full.any()
    assert np.all(s.drug_discount == 0)


def test_sanders_stepdown():
    c = Config()
    c.policy.phase_in_years = 4
    s = build_schedule(c)
    assert list(s.age_threshold[::4][:4]) == [55, 45, 35, 0]
    age = np.array([5, 30, 50, 60, 70])
    m0 = s.covered_mask(0, age, np.zeros(5), None, "age_stepdown", False)
    assert m0.tolist() == [True, False, False, True, True]
    assert s.covered_mask(12, age, np.zeros(5), None, "age_stepdown", False).all()


def test_undocumented_excluded():
    c = Config()
    c.policy.phase_in_mode = "immediate"
    s = build_schedule(c)
    undoc = np.array([False, True])
    m = s.covered_mask(0, np.array([30, 30]), np.zeros(2), undoc, "immediate", False)
    assert m.tolist() == [True, False]


def test_set_dotted_nested_dict():
    c = Config()
    set_dotted(c, "behavior.price_elasticity.rx", -0.3)
    assert c.behavior.price_elasticity["rx"] == -0.3
    assert c.behavior.price_elasticity["hospital"] == -0.10
