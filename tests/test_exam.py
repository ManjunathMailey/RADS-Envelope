"""Exam-level summary (engine/exam.py). Written before exam.py moved from the LI-RADS-only rank()
to RuleSet.rank: neither LI-RADS reference covers it (the grid digest calls analyse() only, and the
replayed development rows carry no exam field), so the LI-RADS ordering is pinned here."""
from radsenvelope.engine.envelope import ABSENT, NOT_DOCUMENTED, PRESENT, Observation, analyse
from radsenvelope.engine.exam import summarise


def _assigned(label, category, envelope, critical=False):
    return {"status": "assigned", "label": label, "acr_category": category, "envelope": envelope,
            "decision_critical": critical}


def _other(label, status):
    return {"status": status, "label": label, "reasons": ["x"]}


def test_highest_category_is_by_lirads_rank_not_by_position():
    # The most suspicious category sits in the middle, and the last one is not the highest.
    results = [_assigned("Obs 1", "LR-3", ["LR-3"]), _assigned("Obs 2", "LR-5", ["LR-5"]),
               _assigned("Obs 3", "LR-4", ["LR-4"])]
    s = summarise(results)
    assert s["highest_category"] == "LR-5"
    assert s["highest_possible"] == "LR-5"


def test_highest_possible_comes_from_the_envelopes_and_can_exceed_every_point_category():
    results = [_assigned("Obs 1", "LR-3", ["LR-3", "LR-5"], critical=True),
               _assigned("Obs 2", "LR-4", ["LR-4"])]
    s = summarise(results)
    assert s["highest_category"] == "LR-4"
    assert s["highest_possible"] == "LR-5"
    assert s["decision_critical"] == ["Obs 1"]


def test_lr2_ranks_below_lr3_and_ties_keep_the_category():
    s = summarise([_assigned("A", "LR-2", ["LR-2", "LR-3"]), _assigned("B", "LR-2", ["LR-2"])])
    assert (s["highest_category"], s["highest_possible"]) == ("LR-2", "LR-3")
    s = summarise([_assigned("A", "LR-4", ["LR-4"]), _assigned("B", "LR-4", ["LR-4"])])
    assert (s["highest_category"], s["highest_possible"]) == ("LR-4", "LR-4")


def test_deferred_and_not_assignable_are_excluded_from_the_ranking_and_listed_for_review():
    results = [_other("Obs 1", "defer"), _assigned("Obs 2", "LR-3", ["LR-3", "LR-4"], critical=True),
               _other("Obs 3", "not_assignable"), _other("Obs 4", "not_applicable")]
    s = summarise(results)
    assert s == {"observations": 4, "assigned": 1, "highest_category": "LR-3", "highest_possible": "LR-4",
                 "decision_critical": ["Obs 2"], "needs_review": ["Obs 1", "Obs 3", "Obs 4"]}


def test_nothing_assigned_gives_no_highest_category():
    s = summarise([_other("Obs 1", "defer"), _other("Obs 2", "not_assignable")])
    assert s["highest_category"] is None and s["highest_possible"] is None
    assert s["assigned"] == 0 and s["needs_review"] == ["Obs 1", "Obs 2"]
    assert summarise([])["highest_category"] is None


def test_summary_of_real_engine_results():
    """The same ordering on results produced by analyse(), as the pipeline passes them."""
    base = {k: ABSENT for k in ("aphe", "washout", "capsule", "growth")}
    base.update(af_malignant=NOT_DOCUMENTED, af_benign=NOT_DOCUMENTED)
    lr3 = analyse(Observation(dict(base), 8.0, label="Obs 1"))                                   # LR-3
    lr5 = analyse(Observation(dict(base, aphe=PRESENT, washout=PRESENT), 25.0, label="Obs 2"))   # LR-5
    near = analyse(Observation(dict(base, aphe=PRESENT), 19.0, label="Obs 3"))                    # LR-3, envelope to LR-4
    deferred = analyse(Observation(dict(base), 15.0, defer_reasons=["Tumour in vein (LR-TIV)"], label="Obs 4"))
    missing = analyse(Observation(dict(base), None, label="Obs 5"))
    assert [r["status"] for r in (lr3, lr5, near, deferred, missing)] == \
        ["assigned", "assigned", "assigned", "defer", "not_assignable"]
    assert (lr3["acr_category"], lr5["acr_category"], near["acr_category"]) == ("LR-3", "LR-5", "LR-3")
    assert near["envelope"] == ["LR-3", "LR-4"]
    s = summarise([near, deferred, lr3, missing])
    assert (s["highest_category"], s["highest_possible"]) == ("LR-3", "LR-4")
    assert s["decision_critical"] == ["Obs 3"] and s["needs_review"] == ["Obs 4", "Obs 5"]
    s = summarise([lr3, lr5, near, deferred, missing])
    assert (s["highest_category"], s["highest_possible"], s["assigned"]) == ("LR-5", "LR-5", 3)
