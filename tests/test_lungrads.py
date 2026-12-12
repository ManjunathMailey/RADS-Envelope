"""Lung-RADS v2022 rule file: every cell, every deferral, the review decisions, the extractor.

A generality demonstration with full table coverage; there is no real-case Lung-RADS evaluation.
The reference below is transcribed independently from docs/LUNGRADS_SPECS.md and
docs/LUNGRADS_SPEC_ADDENDUM.md (the addendum wins), not from the YAML."""
import copy
from decimal import ROUND_HALF_UP, Decimal

import pytest

from radsenvelope.engine.envelope import ABSENT, NOT_DOCUMENTED, PRESENT, UNCERTAIN, Observation, analyse
from radsenvelope.engine.exam import summarise
from radsenvelope.engine.ruleset import DEFER, LUNGRADS_RULESET, RULES_DIR, RuleSet, RuleSetError, get_ruleset
from radsenvelope.extraction import lungrads_lexicon as lex
from radsenvelope.lungrads import analyse_report

RS = get_ruleset(LUNGRADS_RULESET)
STABLE_REASON = ("a stable nodule is categorised from the prior assessment category and the screening interval, "
                 "which this report does not supply.")
AIRWAY_REASON = ("airway nodules are categorised by location relative to the segmental bronchi, which this engine "
                 "does not extract.")
CYST_REASON = ("cystic lesions require wall and locularity assessment across examinations, which is outside this "
               "engine's scope.")
GGN_REASON = ("growth above the slow-growth threshold in a non-solid nodule of 30 mm or more is not covered by the "
              "categorisation table.")


def r1(x):
    return None if x is None else float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def reference(nt, ctx, scc, benign, jux, size, solid):
    """Independent transcription. Returns a category, or ('defer', reason)."""
    size, solid = r1(size), r1(solid)
    if nt == "airway":
        return (DEFER, AIRWAY_REASON)
    if nt == "cyst":
        return (DEFER, CYST_REASON)
    if benign:
        return "1"
    if nt == "juxtapleural" and jux and size < 10 and ctx in ("baseline", "new"):
        return "2"
    if nt in ("solid", "juxtapleural"):
        if ctx == "stable":
            return (DEFER, STABLE_REASON)
        if ctx == "baseline":
            return "2" if size < 6 else "3" if size < 8 else "4A" if size < 15 else "4B"
        if ctx == "new":
            return "2" if size < 4 else "3" if size < 6 else "4A" if size < 8 else "4B"
        return "4A" if size < 8 else "4B"                        # growing: < 8 mm 4A (addendum item 1)
    if nt == "part_solid":
        if ctx == "baseline":
            if size < 6:
                return "2"
            return "3" if solid < 6 else "4A" if solid < 8 else "4B"
        if ctx == "new":
            if size < 6:
                return "3"
            return "4A" if solid < 4 else "4B"
        if scc == "stable":
            return (DEFER, STABLE_REASON)
        return "4A" if solid < 4 else "4B"                       # existing nodule, solid component new or growing
    if nt == "ground_glass":
        if size < 30:
            return "2"
        if ctx in ("baseline", "new"):
            return "3"
        if ctx == "stable":
            return "2"
        return (DEFER, GGN_REASON)
    raise AssertionError(nt)


def _vals(nt, ctx="baseline", size=5.0, solid=None, scc=None, benign=False, jux=False):
    return {"nodule_type": nt, "context": ctx, "solid_component_context": scc, "benign_features": benign,
            "juxtapleural_morphology": jux, "suspicious_features": [], "size_mm": size, "solid_component_mm": solid}


def outcome(nt, ctx="baseline", size=5.0, solid=None, scc=None, benign=False, jux=False):
    o = RS.evaluate(_vals(nt, ctx, size, solid, scc, benign, jux))
    return (DEFER, o.reason) if o.deferred else o.category


# ---------- the whole domain against the independent reference ----------
def test_every_point_of_the_domain_matches_the_reference():
    n = 0
    for v in RS.domain():
        want = reference(v["nodule_type"], v["context"], v["solid_component_context"], v["benign_features"],
                         v["juxtapleural_morphology"], v["size_mm"], v["solid_component_mm"])
        o = RS.evaluate(v)
        got = (DEFER, o.reason) if o.deferred else o.category
        assert got == want, v
        n += 1
    assert n > 20000


def test_rule_file_declares_the_agreed_policies():
    r = RS.raw
    assert r["precedence"] == "highest_category"
    assert r["missing_variable_policy"] == "required_when_outcome_depends"
    assert r["variables"]["size_mm"]["tolerance_mm"] == 1.5
    assert r["variables"]["solid_component_mm"]["not_greater_than"] == "size_mm"
    assert r["variables"]["size_mm"]["round_decimals"] == 1
    assert r["unresolved_policy"]["hedged_categorical"] == "highest_category"
    header = (RULES_DIR / LUNGRADS_RULESET).read_text(encoding="utf-8").lower()
    assert "addendum wins" in header and "lungrads_spec_addendum.md" in header and "lungrads_specs.md" in header


# ---------- every cell: one named example per rule, and the rule that fires ----------
CELLS = [
    ("cat1-benign-features", dict(nt="solid", ctx="baseline", size=20, benign=True), "1"),
    ("cat1-benign-features", dict(nt="ground_glass", ctx="growing", size=35, benign=True), "1"),
    ("solid-baseline-lt6", dict(nt="solid", ctx="baseline", size=5.9), "2"),
    ("solid-new-lt4", dict(nt="solid", ctx="new", size=3.9), "2"),
    ("solid-baseline-6to8", dict(nt="solid", ctx="baseline", size=6.0), "3"),
    ("solid-baseline-6to8", dict(nt="solid", ctx="baseline", size=7.9), "3"),
    ("solid-new-4to6", dict(nt="solid", ctx="new", size=4.0), "3"),
    ("solid-new-4to6", dict(nt="solid", ctx="new", size=5.9), "3"),
    ("solid-baseline-8to15", dict(nt="solid", ctx="baseline", size=8.0), "4A"),
    ("solid-baseline-8to15", dict(nt="solid", ctx="baseline", size=14.9), "4A"),
    ("solid-growing-lt8", dict(nt="solid", ctx="growing", size=3.0), "4A"),       # addendum item 1: any size < 8
    ("solid-growing-lt8", dict(nt="solid", ctx="growing", size=7.9), "4A"),
    ("solid-new-6to8", dict(nt="solid", ctx="new", size=6.0), "4A"),
    ("solid-baseline-ge15", dict(nt="solid", ctx="baseline", size=15.0), "4B"),
    ("solid-new-growing-ge8", dict(nt="solid", ctx="new", size=8.0), "4B"),
    ("solid-new-growing-ge8", dict(nt="solid", ctx="growing", size=8.0), "4B"),
    ("juxtapleural-benign", dict(nt="juxtapleural", ctx="baseline", size=9.9, jux=True), "2"),
    ("juxtapleural-benign", dict(nt="juxtapleural", ctx="new", size=9.9, jux=True), "2"),
    ("part-solid-baseline-lt6", dict(nt="part_solid", ctx="baseline", size=5.9, solid=3.0), "2"),
    ("part-solid-baseline-solid-lt6", dict(nt="part_solid", ctx="baseline", size=6.0, solid=5.9), "3"),
    ("part-solid-new-lt6", dict(nt="part_solid", ctx="new", size=5.0, solid=2.0), "3"),
    ("part-solid-baseline-solid-6to8", dict(nt="part_solid", ctx="baseline", size=10, solid=6.0), "4A"),
    ("part-solid-new-growing-solid-lt4", dict(nt="part_solid", ctx="new", size=8.0, solid=3.0), "4A"),
    ("part-solid-new-growing-solid-lt4", dict(nt="part_solid", ctx="growing", size=9.0, solid=2.0, scc="growing"), "4A"),
    ("part-solid-baseline-solid-ge8", dict(nt="part_solid", ctx="baseline", size=12, solid=8.0), "4B"),
    ("part-solid-new-growing-solid-ge4", dict(nt="part_solid", ctx="new", size=8.0, solid=5.0), "4B"),
    ("part-solid-new-growing-solid-ge4", dict(nt="part_solid", ctx="stable", size=9.0, solid=4.0, scc="new"), "4B"),
    ("ground-glass-lt30", dict(nt="ground_glass", ctx="baseline", size=29.9), "2"),
    ("ground-glass-lt30", dict(nt="ground_glass", ctx="growing", size=20), "2"),
    ("ground-glass-stable-lt30-extension", dict(nt="ground_glass", ctx="stable", size=20), "2"),
    ("ground-glass-ge30-baseline-new", dict(nt="ground_glass", ctx="new", size=30.0), "3"),
    ("ground-glass-ge30-stable", dict(nt="ground_glass", ctx="stable", size=45), "2"),
]


@pytest.mark.parametrize("rule_id,kw,category", CELLS, ids=[f"{c[0]}-{i}" for i, c in enumerate(CELLS)])
def test_cell(rule_id, kw, category):
    o = RS.evaluate(_vals(**kw))
    assert o.category == category
    assert rule_id in o.rules


def test_every_rule_has_a_cell_test():
    assert {r["id"] for r in RS.raw["rules"]} == {c[0] for c in CELLS}


# ---------- every deferral: its own test and its own reason ----------
DEFERRALS = [
    ("defer-airway", dict(nt="airway", ctx="baseline", size=5), AIRWAY_REASON),
    ("defer-cyst", dict(nt="cyst", ctx="growing", size=12), CYST_REASON),
    ("defer-solid-stable", dict(nt="solid", ctx="stable", size=5), STABLE_REASON),
    ("defer-solid-stable", dict(nt="juxtapleural", ctx="stable", size=5, jux=True), STABLE_REASON),
    ("defer-part-solid-stable-component", dict(nt="part_solid", ctx="growing", size=9, solid=3, scc="stable"), STABLE_REASON),
    ("defer-ground-glass-ge30-growing", dict(nt="ground_glass", ctx="growing", size=30), GGN_REASON),
]


@pytest.mark.parametrize("deferral_id,kw,reason", DEFERRALS, ids=[d[0] + f"-{i}" for i, d in enumerate(DEFERRALS)])
def test_deferral(deferral_id, kw, reason):
    o = RS.evaluate(_vals(**kw))
    assert o.deferred and o.reason == reason and o.rules == (deferral_id,)


def test_every_deferral_has_a_test_and_a_reason():
    ids = {d["id"] for d in RS.raw["deferrals"]}
    assert ids == {d[0] for d in DEFERRALS}
    assert all(d["reason"] for d in RS.raw["deferrals"])


def test_benign_features_beat_a_deferral_that_only_concerns_categorisable_nodules():
    assert outcome("solid", "stable", 5, benign=True) == "1"           # a calcified stable nodule is category 1
    assert outcome("airway", "baseline", 5, benign=True)[0] == DEFER   # airway and cyst stay out of scope


# ---------- part-solid (addendum item 6) ----------
def obs(size, tol=1.5, **f):
    return analyse(Observation(f, size, tol, rules=LUNGRADS_RULESET))


def test_new_part_solid_under_6mm_total_is_category_3_not_4a():
    r = obs(5.0, nodule_type="part_solid", context="new", solid_component_mm=2.0)
    assert r["acr_category"] == "3"


def test_existing_part_solid_by_solid_component():
    for ctx in ("growing", "stable"):
        for scc in ("new", "growing"):
            assert obs(9.0, 0.0, nodule_type="part_solid", context=ctx, solid_component_context=scc,
                       solid_component_mm=2.0)["acr_category"] == "4A"
            assert obs(9.0, 0.0, nodule_type="part_solid", context=ctx, solid_component_context=scc,
                       solid_component_mm=4.0)["acr_category"] == "4B"


def test_existing_part_solid_with_solid_component_context_not_documented_is_not_assignable():
    r = obs(9.0, nodule_type="part_solid", context="growing", solid_component_mm=3.0)
    assert r["status"] == "not_assignable" and r["missing"] == ["solid_component_context"]


def test_new_part_solid_6mm_or_more_is_categorised_by_its_solid_component():
    assert obs(8.0, 0.0, nodule_type="part_solid", context="new", solid_component_mm=3.0)["acr_category"] == "4A"
    assert obs(8.0, 0.0, nodule_type="part_solid", context="new", solid_component_mm=5.0)["acr_category"] == "4B"


def test_existing_part_solid_with_stable_solid_component_defers_with_the_item_2_reason():
    r = obs(9.0, nodule_type="part_solid", context="stable", solid_component_context="stable", solid_component_mm=3.0)
    assert r["status"] == "defer" and r["reasons"] == [STABLE_REASON]


def test_solid_component_context_does_not_apply_at_baseline_or_to_a_new_nodule():
    for ctx in ("baseline", "new"):
        r = obs(8.0, nodule_type="part_solid", context=ctx, solid_component_mm=3.0)
        assert r["status"] == "assigned" and "solid_component_context" not in r["unresolved_features"]


# ---------- missing variables: required only when the outcome depends on them ----------
def test_baseline_part_solid_5mm_solid_missing_is_category_2_and_4b_is_unreachable():
    r = obs(5.0, nodule_type="part_solid", context="baseline")
    assert r["status"] == "assigned" and r["acr_category"] == "2"
    assert "4B" not in r["envelope"]                    # the not_greater_than constraint is wired in
    assert "solid_component_mm" in r["unresolved_features"]


def test_new_part_solid_under_6mm_solid_missing_is_category_3():
    r = obs(5.0, nodule_type="part_solid", context="new")
    assert r["status"] == "assigned" and r["acr_category"] == "3"


def test_baseline_part_solid_under_6mm_is_assignable_with_the_solid_size_missing():
    r = obs(4.0, 0.0, nodule_type="part_solid", context="baseline")
    assert r["status"] == "assigned" and r["acr_category"] == "2" and r["envelope"] == ["2"]


def test_without_the_constraint_the_baseline_5mm_case_would_reach_4b():
    raw = copy.deepcopy(RS.raw)
    del raw["variables"]["solid_component_mm"]["not_greater_than"]
    loose = RuleSet(raw)
    r = analyse(Observation({"nodule_type": "part_solid", "context": "baseline"}, 5.0, 1.5, rules=LUNGRADS_RULESET),
                loose)
    # Unbounded, a solid component of 8 mm fires "baseline AND solid >= 8" (4B), so the category now
    # depends on the missing size and the case is no longer assignable.
    assert r["status"] == "not_assignable" and r["missing"] == ["solid_component_mm"]


def test_baseline_part_solid_8mm_solid_missing_is_not_assignable():
    r = obs(8.0, nodule_type="part_solid", context="baseline")
    assert r["status"] == "not_assignable" and r["missing"] == ["solid_component_mm"]


def test_missing_context_is_required_only_when_the_category_depends_on_it():
    assert obs(20.0, nodule_type="ground_glass")["acr_category"] == "2"           # 2 in every context
    r = obs(5.0, nodule_type="solid")
    assert r["status"] == "not_assignable" and r["missing"] == ["context"]


def test_missing_nodule_type_is_not_assignable():
    r = obs(5.0, context="baseline")
    assert r["status"] == "not_assignable" and "nodule_type" in r["missing"]


# ---------- rounding (addendum item 13) and tolerance (item 12) ----------
def test_mean_596_rounds_to_60_and_lands_in_category_3_not_2():
    assert obs(5.96, 0.0, nodule_type="solid", context="baseline")["acr_category"] == "3"
    assert obs(5.94, 0.0, nodule_type="solid", context="baseline")["acr_category"] == "2"


def test_tolerance_is_1_5_mm_and_widens_the_envelope():
    r = obs(7.0, nodule_type="solid", context="baseline")
    assert r["size_tolerance_mm"] == 1.5 and r["acr_category"] == "3" and r["envelope"] == ["2", "3", "4A"]


def test_rounded_interval_does_not_reach_below_a_cutoff_it_never_crosses():
    # 7.46 - 1.5 = 5.96, which rounds to 6.0: the interval starts in the 6-8 bucket, so 2 is not reachable.
    assert obs(7.46, nodule_type="solid", context="baseline")["envelope"] == ["3", "4A"]


# ---------- precedence, hedges, deferral inside the envelope ----------
def test_highest_category_wins_when_hedged_between_types():
    r = obs(7.0, 0.0, nodule_type=["solid", "ground_glass"], context="new")
    assert r["acr_category"] == "4A" and r["envelope"] == ["2", "4A"]


def test_hedged_context_takes_the_most_suspicious_candidate():
    assert obs(5.0, 0.0, nodule_type="solid", context=["baseline", "growing"])["acr_category"] == "4A"


def test_a_deferral_is_never_outranked_by_a_category():
    r = obs(7.0, 0.0, nodule_type="solid", context=["growing", "stable"])
    assert r["status"] == "defer" and r["reasons"] == [STABLE_REASON]


def test_deferral_inside_the_envelope_is_its_own_entry_and_management_class():
    r = obs(29.0, nodule_type="ground_glass", context="growing")
    assert r["acr_category"] == "2" and r["envelope"] == ["2", DEFER]
    assert r["decision_critical"] is True
    assert r["envelope_deferrals"] == [GGN_REASON]
    assert {"category": DEFER, "action": RS.management(DEFER)} in r["management"]


def test_juxtapleural_outside_the_carve_out_falls_back_to_the_solid_rules():
    assert outcome("juxtapleural", "baseline", 12, jux=True) == "4A"                # >= 10 mm
    assert outcome("juxtapleural", "baseline", 7, jux=False) == "3"                 # morphology not benign
    assert outcome("juxtapleural", "growing", 5, jux=True) == "4A"                  # growing is not in the carve-out
    r = obs(7.0, 0.0, nodule_type="juxtapleural", context="baseline", juxtapleural_morphology=UNCERTAIN)
    assert r["acr_category"] == "3" and r["envelope"] == ["2", "3"]                  # uncertain -> absent, enumerated


def test_benign_features_uncertain_resolve_to_absent_and_widen_the_envelope():
    r = obs(9.0, 0.0, nodule_type="solid", context="baseline", benign_features=UNCERTAIN)
    assert r["acr_category"] == "4A" and r["envelope"] == ["1", "4A"]
    assert obs(9.0, 0.0, nodule_type="solid", context="baseline", benign_features=NOT_DOCUMENTED)["envelope"] == ["4A"]


# ---------- category 4X (post-check) ----------
def test_4x_feature_on_a_category_3_or_4_nodule_defers():
    r = obs(12.0, nodule_type="solid", context="baseline", suspicious_features=["spiculation"])
    assert r["status"] == "defer" and "Category 4X" in r["reasons"][0] and "spiculation" in r["reasons"][0]


def test_4x_feature_defers_when_only_the_envelope_reaches_3():
    r = obs(5.0, nodule_type="solid", context="baseline", suspicious_features=["lymphadenopathy"])
    assert r["status"] == "defer"                         # point 2, but 6.5 mm is reachable -> 3


def test_4x_feature_on_a_clean_category_2_is_noted_not_hidden():
    r = obs(3.0, nodule_type="solid", context="baseline", suspicious_features=["spiculation"])
    assert r["status"] == "assigned" and r["acr_category"] == "2" and r["envelope"] == ["2"]
    assert r["noted"] and "spiculation" in r["noted"][0] and "did not change the category" in r["noted"][0]


# ---------- the rule file is validated ----------
def test_a_combination_left_uncovered_is_rejected_at_load():
    raw = copy.deepcopy(RS.raw)
    raw["deferrals"] = [d for d in raw["deferrals"] if d["id"] != "defer-ground-glass-ge30-growing"]
    with pytest.raises(RuleSetError, match="no rule"):
        RuleSet(raw).validate()


def test_a_missing_management_entry_is_rejected():
    raw = copy.deepcopy(RS.raw)
    del raw["management"][DEFER]
    with pytest.raises(RuleSetError, match="management"):
        RuleSet(raw).validate()


def test_rank_orders_lungrads_categories_and_puts_a_deferral_last():
    assert sorted(["4B", "1", "4A", "3", "2"], key=RS.rank) == ["1", "2", "3", "4A", "4B"]
    assert RS.rank(DEFER) > RS.rank("4B")


def test_exam_summary_ranks_lungrads_categories():
    a = obs(9.0, 0.0, nodule_type="solid", context="baseline", label="N1")
    b = analyse(Observation({"nodule_type": "solid", "context": "baseline"}, 16.0, 0.0, label="N2",
                            rules=LUNGRADS_RULESET))
    c = obs(5.0, nodule_type="solid", context="stable")
    s = summarise([a, b, c], RS)
    assert (s["highest_category"], s["highest_possible"], s["assigned"]) == ("4B", "4B", 2)


# ---------- text scope gates (extractor), each with its own reason ----------
SCREEN = "Low-dose screening CT, baseline. Solid nodule 9 mm. "
TEXT_GATES = [
    ("Diagnostic contrast-enhanced chest CT, baseline. Solid nodule 9 mm.", "Not a screening examination"),
    (SCREEN + "Lung-RADS category 0.", "Category 0"),
    (SCREEN + "The prior CT is not available for comparison.", "Category 0"),
    (SCREEN + "Patchy consolidation in the right lower lobe.", "Category 0"),
    (SCREEN + "Clinically significant incidental finding: 4.5 cm abdominal aortic aneurysm.", "S modifier"),
    (SCREEN + "The nodule has been slowly growing across several examinations.", "more than one prior examination"),
]


@pytest.mark.parametrize("text,reason", TEXT_GATES)
def test_text_gate(text, reason):
    r = analyse_report(text)["observations"][0]["result"]
    assert r["status"] == "defer" and any(reason in x for x in r["reasons"]), r


def test_negated_infection_and_4x_terms_do_not_defer():
    r = analyse_report(SCREEN + "No consolidation. No lymphadenopathy. No spiculation.")["observations"][0]["result"]
    assert r["status"] == "assigned" and r["acr_category"] == "4A"


# ---------- the lexicon extractor ----------
def test_mean_diameter_is_the_average_of_long_and_short_axes():
    assert lex.extract("Solid nodule 9 x 6 mm.")["size_mm"] == 7.5
    assert lex.extract("Solid nodule 1.2 x 0.8 cm.")["size_mm"] == 10.0


def test_extractor_reads_part_solid_nodule_and_solid_component():
    v = lex.extract("New part-solid nodule 8 x 6 mm with a 3 mm solid component.")
    assert v["values"]["nodule_type"] == "part_solid" and v["values"]["context"] == "new"
    assert v["size_mm"] == 7.0 and v["values"]["solid_component_mm"] == 3.0


def test_extractor_reads_solid_component_context_separately_from_the_nodule():
    v = lex.extract("Previously seen part-solid nodule, stable overall, with an enlarging solid component of 5 mm. "
                    "Total 12 x 10 mm.")["values"]
    assert v["context"] == "stable" and v["solid_component_context"] == "growing"


def test_extractor_hedges_and_missing_values():
    v = lex.extract("Nodule, solid or part-solid, 7 mm, new or growing.")["values"]
    assert set(v["nodule_type"]) == {"solid", "part_solid"} and set(v["context"]) == {"new", "growing"}
    assert lex.extract("Nodule 7 mm.")["values"]["nodule_type"] == NOT_DOCUMENTED


def test_extractor_benign_features_and_juxtapleural_morphology():
    assert lex.extract("Solid nodule with popcorn calcification.")["values"]["benign_features"] == PRESENT
    assert lex.extract("Non-calcified solid nodule.")["values"]["benign_features"] == ABSENT
    assert lex.extract("Possibly central calcification.")["values"]["benign_features"] == UNCERTAIN
    v = lex.extract("Perifissural nodule, smooth margins, lentiform, 6 mm.")["values"]
    assert v["nodule_type"] == "juxtapleural" and v["juxtapleural_morphology"] == PRESENT


def test_end_to_end_reports():
    cases = [
        ("Low-dose screening CT, baseline. Right upper lobe solid nodule 9 x 7 mm.", "4A"),
        ("Low-dose screening CT. New part-solid nodule, 6 x 4 mm, with a 2 mm solid component.", "3"),
        ("Low-dose screening CT, baseline. Perifissural nodule, smooth, triangular, 6 x 4 mm.", "2"),
        ("Low-dose screening CT. Pure ground-glass nodule 18 mm, unchanged.", "2"),
        ("Low-dose screening CT, baseline. 7 mm solid nodule with central calcification.", "1"),
    ]
    for text, cat in cases:
        r = analyse_report(text)
        assert r["observations"][0]["result"]["acr_category"] == cat, text
        assert r["exam"]["highest_category"] == cat


# ---------- HTTP API: one engine, one path, the system is a parameter ----------
def test_api_one_path_for_both_systems():
    from fastapi.testclient import TestClient

    from radsenvelope.api.app import app
    client = TestClient(app)
    lung = client.post("/api/analyse", json={"system": "lungrads", "report": "Low-dose screening CT. New part-solid "
                                             "nodule, 6 x 4 mm, with a 2 mm solid component."}).json()
    assert lung["system"] == "Lung-RADS" and lung["observations"][0]["result"]["acr_category"] == "3"
    assert lung["observations"][0]["result"]["size_tolerance_mm"] == 1.5           # the rule file's own tolerance
    li = client.post("/api/analyse", json={"report": "Segment VI: 18 mm observation with nonrim arterial phase "
                                           "hyperenhancement and washout.", "extractor": "lexicon"}).json()
    assert li["observations"][0]["result"]["acr_category"] == "LR-5"              # default system is LI-RADS
    assert li["observations"][0]["result"]["size_tolerance_mm"] == 2.0
    bad = client.post("/api/analyse", json={"system": "lungrads", "extractor": "llm", "report": "Low-dose screening CT."})
    assert bad.status_code == 422                                                  # Lung-RADS is lexicon-only


def test_api_rules_for_both_systems_through_one_route():
    from fastapi.testclient import TestClient

    from radsenvelope.api.app import app
    client = TestClient(app)
    li = client.get("/api/rules").json()
    assert li["label"].startswith("LI-RADS") and li["table"]["nonrim_aphe"][">=20"] == ["LR-4", "LR-5", "LR-5"]
    assert li["rule_file"]["precedence"] == "single_match"
    assert li["rule_file"]["missing_variable_policy"] == "required_always"
    lung = client.get("/api/rules", params={"system": "lungrads"}).json()
    rf = lung["rule_file"]
    assert lung["label"].startswith("Lung-RADS") and rf["precedence"] == "highest_category"
    assert rf["missing_variable_policy"] == "required_when_outcome_depends"
    assert len(rf["rules"]) == len(RS.raw["rules"]) and len(rf["deferrals"]) == len(RS.raw["deferrals"])
    assert rf["variables"]["size_mm"]["tolerance_mm"] == 1.5 and "growth threshold" in rf["variables"]["size_mm"]["tolerance_source"]
    assert "no real-case evaluation" in rf["evaluation"]
    assert client.get("/api/rules", params={"system": "birads"}).status_code == 422
    assert client.get("/api/lungrads/rules").status_code == 404                   # no per-system routes
    assert client.post("/api/lungrads/analyse", json={"report": "x" * 20}).status_code in (404, 405)
