"""The metamorphic suite must not depend on the rule table, and each relation must hold."""
from __future__ import annotations

import random

from radsenvelope.evaluation import metamorphic as mm

HEDGED = ("Segment VI: 18 mm observation with nonrim arterial phase hyperenhancement. "
          "Possible subtle washout on the portal venous phase. No enhancing capsule.")
CLEAR = ("Segment VII: 25 mm observation with arterial phase hyperenhancement, "
         "nonperipheral washout and an enhancing capsule.")
MULTI = "A nodule in segment VI measuring approximately 10 x 12 x 10 mm, without washout."


def _rng() -> random.Random:
    return random.Random(1)


def test_rank_orders_the_scale_and_ignores_other_labels():
    assert mm.rank("LR-3") < mm.rank("LR-5")
    assert mm.rank("LR-M") is None
    assert mm.rank(None) is None


def test_synonym_changes_wording_not_meaning():
    out = mm._t_synonym(CLEAR, _rng())
    assert out and out != CLEAR
    assert len(out.split()) >= len(CLEAR.split()) - 2


def test_unit_conversion_keeps_the_measurement():
    out = mm._t_unit(CLEAR, _rng())
    assert out and "2.5 cm" in out and "25 mm" not in out


def test_multi_dimensional_sizes_are_left_alone():
    assert mm._sizes(MULTI) == []
    assert mm._t_unit(MULTI, _rng()) is None
    assert mm._t_size_up(MULTI, _rng()) is None


def test_hedging_does_not_touch_an_already_hedged_feature():
    out = mm._t_hedge(HEDGED, _rng())
    assert out and "subtle washout" in out
    assert "possible possible" not in out.lower()


def test_negation_skips_a_feature_that_is_already_negated():
    assert mm._first_feature("No enhancing capsule.") is None
    out = mm._t_negate(CLEAR, _rng())
    assert out and out.lower().count("no ") >= 1


def test_size_up_crosses_the_next_cut_off():
    out = mm._t_size_up("Segment V: 19 mm observation with washout.", _rng())
    assert out and "22 mm" in out


def test_scope_injections_add_an_out_of_scope_sentence():
    for key in mm.OUT_OF_SCOPE:
        out = mm._scope_transform(key)(CLEAR, _rng())
        assert out.endswith(mm.OUT_OF_SCOPE[key])


def test_contradicting_category_is_outside_the_envelope():
    chosen = mm._contradicting_category({"category": "LR-3", "envelope": ["LR-3", "LR-4"]})
    assert chosen == "LR-5"
    assert mm._contradicting_category({"category": None, "envelope": []}) is None
    everything = {"category": "LR-3", "envelope": ["LR-1", "LR-2", "LR-3", "LR-4", "LR-5"]}
    assert mm._contradicting_category(everything) is None


def test_build_is_deterministic_and_skips_impossible_cases():
    cases = [{"id": "C1", "findings_text": CLEAR}]
    base = {"C1": {"category": "LR-5", "envelope": ["LR-5"]}}
    first = mm.build(cases, base, seed=7)
    second = mm.build(cases, base, seed=7)
    assert [c.text for c in first] == [c.text for c in second]
    assert all(c.text.strip() != c.source_text for c in first)
    assert {c.relation for c in first} <= {"invariant", "no_increase", "no_decrease", "defer", "flag"}


def test_invariant_relation_fails_when_the_category_moves():
    case = mm.Case("C1", "synonym", "invariant", "", CLEAR, CLEAR)
    same = mm.check(case, {"category": "LR-5"}, {"category": "LR-5"})
    moved = mm.check(case, {"category": "LR-5"}, {"category": "LR-4"})
    assert same["ok"] and not moved["ok"]


def test_no_increase_allows_a_drop_but_not_a_rise():
    case = mm.Case("C1", "hedge_feature", "no_increase", "", CLEAR, CLEAR)
    assert mm.check(case, {"category": "LR-5"}, {"category": "LR-3"})["ok"]
    assert not mm.check(case, {"category": "LR-3"}, {"category": "LR-5"})["ok"]


def test_no_decrease_allows_a_rise_but_not_a_drop():
    case = mm.Case("C1", "size_up", "no_decrease", "", CLEAR, CLEAR)
    assert mm.check(case, {"category": "LR-3"}, {"category": "LR-5"})["ok"]
    assert not mm.check(case, {"category": "LR-5"}, {"category": "LR-3"})["ok"]


def test_defer_relation_requires_no_assigned_category():
    case = mm.Case("C1", "inject_treated", "defer", "", CLEAR, CLEAR)
    assert mm.check(case, {"category": "LR-5"}, {"status": "defer", "category": None})["ok"]
    assert not mm.check(case, {"category": "LR-5"}, {"status": "assigned", "category": "LR-5"})["ok"]


def test_flag_relation_requires_the_contradiction_to_be_reported():
    case = mm.Case("C1", "wrong_impression", "flag", "", CLEAR, CLEAR, appended_category="LR-3")
    assert mm.check(case, {"category": "LR-5"}, {"flagged": True})["ok"]
    assert not mm.check(case, {"category": "LR-5"}, {"flagged": False})["ok"]


def test_summary_counts_violations_per_relation_and_transform():
    verdicts = [
        {"relation": "invariant", "transform": "synonym", "ok": True},
        {"relation": "invariant", "transform": "synonym", "ok": False},
        {"relation": "defer", "transform": "inject_treated", "ok": True},
    ]
    out = mm.summarise(verdicts)
    assert out["overall"] == {"n": 3, "violations": 1, "rate": 1 / 3}
    assert out["by_relation"]["invariant"]["violations"] == 1
    assert out["by_transform"]["inject_treated"]["violations"] == 0
