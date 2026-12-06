"""How the LLM-direct arm (B1) is scored by the metamorphic runner. No model calls."""
from radsenvelope.evaluation import metamorphic
from radsenvelope.evaluation.metamorphic_run import _b1_flagged, _b1_observation, _b1_verdicts, blocks


def test_b1_status_comes_from_its_own_category():
    assert _b1_observation("LR-4")["status"] == "assigned"
    assert _b1_observation("LR-M")["status"] == "defer"
    assert _b1_observation("LR-TIV")["status"] == "defer"
    assert _b1_observation("not_assignable")["status"] == "not_assignable"
    assert _b1_observation(None)["status"] == "unparseable"
    assert _b1_observation("LR-M")["envelope"] == []          # B1 has no envelope


def _case(relation, transform="t", text="Segment VI: 18 mm observation."):
    return metamorphic.Case("C1", transform, relation, "why", text, text)


def test_b1_deferral_scored_as_a_deferral_and_unparseable_is_not():
    before = {"C1": _b1_observation("LR-4")}
    for answer, ok in (("LR-TIV", True), ("not_assignable", True), ("LR-4", False), (None, False)):
        v = _b1_verdicts([_case("defer")], before, {("C1", "t"): _b1_observation(answer)})[0]
        assert v["ok"] is ok, answer


def test_b1_flag_uses_the_pipeline_impression_check():
    text = "Segment VI: 18 mm observation.\nImpression: LI-RADS 5."
    assert _b1_flagged(text, _b1_observation("LR-3")) is True        # contradicts B1's answer
    assert _b1_flagged(text, _b1_observation("LR-5")) is False       # B1 copied the impression
    assert _b1_flagged(text, _b1_observation("LR-M")) is False       # declined: nothing to contradict
    assert _b1_flagged("Segment VI: 18 mm observation.", _b1_observation("LR-3")) is False


def test_blocks_never_pool_robustness_with_capability():
    summary = {"by_relation": {"invariant": {"n": 80, "violations": 2}, "no_increase": {"n": 49, "violations": 0},
                               "no_decrease": {"n": 9, "violations": 0}, "defer": {"n": 81, "violations": 40},
                               "flag": {"n": 21, "violations": 10}}}
    b = blocks(summary)
    assert (b["robustness"]["n"], b["robustness"]["violations"]) == (138, 2)
    assert (b["capability"]["n"], b["capability"]["violations"]) == (102, 50)
