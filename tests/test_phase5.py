"""Phase 5 protocol changes: the lexicon table-cell reader with clause-scoped growth negation, and the
schema evidence check (present or absent must quote its words). Plus the named regression tests for the
deferral stage (RP003, EPMC009). Development cases only."""
import csv
from pathlib import Path

import pytest

from radsenvelope.extraction import lexicon
from radsenvelope.extraction.schema import Extraction, Feature, require_evidence
from radsenvelope.pipeline import Settings, analyse_report

ROOT = Path(__file__).resolve().parents[1]
ROW = ("Target-HCC No.: 7; HCC Size (mm): 18.7; APHE: Yes; Enhancing \u201cCapsule\u201d: No; "
       "Non-Peripheral \u201cWashout\u201d in Portal Phase: Yes; Threshold Growth *: Yes")


def _cases():
    split = {r["id"]: r["split"] for r in csv.DictReader(open(ROOT / "data" / "real" / "split.csv", encoding="utf-8"))}
    rows = {r["id"]: r["findings_text"] for r in csv.DictReader(open(ROOT / "data" / "real" / "radiopaedia_cases.csv",
                                                                        encoding="utf-8-sig"))}
    return {i: t for i, t in rows.items() if split.get(i) == "dev"}


# ---------- table-cell reader ----------
@pytest.mark.parametrize("appended", ["", " No focal splenic lesion.", " The spleen is normal in size.",
                                      "\nNo ascites."])
def test_a_sentence_after_the_last_cell_does_not_flip_it(appended):
    e = lexicon.extract(ROW + appended)
    assert (e.aphe.state, e.washout.state, e.capsule.state, e.growth.state) == ("present", "present", "absent", "present")


def test_cell_values_yes_no_present_absent():
    assert lexicon.extract("Threshold Growth *: No").growth.state == "absent"
    assert lexicon.extract("APHE: Absent; Washout: Present").aphe.state == "absent"
    assert lexicon.extract("APHE: Absent; Washout: Present").washout.state == "present"
    assert lexicon.extract("Threshold Growth *: No prior examination").growth.state == "not_documented"


def test_rim_and_peripheral_exclusions_still_win_over_a_cell_value():
    assert lexicon.extract("Rim APHE: Yes; size 20 mm").aphe.state == "absent"
    assert lexicon.extract("Peripheral washout: Yes; size 20 mm").washout.state == "absent"


def test_growth_negation_is_scoped_to_its_clause():
    assert lexicon.extract("Grown from 10 mm, no washout.").growth.state == "present"
    assert lexicon.extract("No interval growth.").growth.state == "absent"


def test_cell_reader_keeps_the_previous_evidence_span():
    assert lexicon.extract(ROW).aphe.evidence == "APHE: Yes"


# ---------- schema evidence check ----------
def _ex(**states):
    base = {k: Feature(state="not_documented") for k in ("aphe", "washout", "capsule", "growth", "af_malignant",
                                                           "af_benign")}
    base.update(states)
    return Extraction(size_mm=18.0, **base)


def test_present_and_absent_without_evidence_are_rejected_symmetrically():
    ex, rejected = require_evidence(_ex(aphe=Feature(state="absent"), washout=Feature(state="present")))
    assert rejected == ["aphe", "washout"]
    assert (ex.aphe.state, ex.washout.state) == ("not_documented", "not_documented")


def test_supported_and_uncertain_features_are_untouched():
    ex, rejected = require_evidence(_ex(aphe=Feature(state="present", evidence="arterial phase hyperenhancement"),
                                        washout=Feature(state="uncertain")))
    assert rejected == [] and (ex.aphe.state, ex.washout.state) == ("present", "uncertain")


def test_the_pipeline_applies_the_check_to_a_model_extraction(monkeypatch):
    import radsenvelope.pipeline as pipe
    monkeypatch.setattr(pipe.llm, "available", lambda *a: (True, "test-model"))
    monkeypatch.setattr(pipe.llm, "extract", lambda text, *a: (_ex(aphe=Feature(state="absent"),
                                                                   washout=Feature(state="present", evidence="washout")), 0.1))
    out = analyse_report("Segment VI: 18 mm observation with washout.", Settings(extractor="llm"))
    o = out["observations"][0]
    assert o["features"]["aphe"] == "not_documented" and o["features"]["washout"] == "present"
    assert "LR-5" in o["result"]["envelope"]                     # unsupported absence no longer hides LR-5


# ---------- named regression tests: deferral runs before categorisation ----------
def test_rp003_defers_on_rim_aphe_before_any_category():
    r = analyse_report(_cases()["RP003"], Settings(extractor="lexicon"))["observations"][0]["result"]
    assert r["status"] == "defer" and any("LR-M" in x for x in r["reasons"])


def test_epmc009_is_not_assignable_without_a_size():
    r = analyse_report(_cases()["EPMC009"], Settings(extractor="lexicon"))["observations"][0]["result"]
    assert r["status"] == "not_assignable"
