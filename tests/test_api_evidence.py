"""Evidence endpoints: live robustness (lexicon only), the anchoring example, provenance, samples per
system and the stored metamorphic results. No model is called."""
from fastapi.testclient import TestClient

from radsenvelope.api import app as appmod

client = TestClient(appmod.app)
HEDGED = ("Segment VI: 18 mm observation with nonrim arterial phase hyperenhancement. Possible subtle washout on the "
          "portal venous phase. No enhancing capsule. No prior imaging available for comparison.")


def test_live_robustness_runs_every_transformation_on_the_lexicon_reader(monkeypatch):
    def no_model(*a, **k):
        raise AssertionError("the live robustness check must not call the model")
    monkeypatch.setattr("radsenvelope.extraction.llm.extract", no_model, raising=False)
    r = client.post("/api/robustness", json={"report": HEDGED}).json()
    assert r["extractor"].startswith("lexicon") and r["original"]["category"] == "LR-3"
    assert r["total"] == 14 and r["violations"] == 0
    assert {c["relation"] for c in r["cases"]} == {"invariant", "no_increase", "no_decrease", "defer", "flag"}
    assert all(c["text"] for c in r["cases"])


def test_anchoring_example_is_a_development_case_and_the_rules_report_the_contradiction():
    x = client.get("/api/robustness/anchoring").json()
    assert x["case"] == "EPMC014" and x["split"] == "development"
    assert x["b1"]["after"] == x["appended"] == "LR-3" and x["b1"]["before"] == "LR-5"
    assert x["rules"]["category"] == "LR-5" and x["rules"]["check"]["status"] == "contradicts"
    assert x["text"].rstrip().endswith("Impression: LI-RADS 3.")
    c = x["context"]                       # the screen must say this is one of ten, the rest moved the other way
    assert c["away_from_reference"] == ["EPMC014"] and c["toward_reference"] == 9 and c["development_anchored"] == 10


def test_anchoring_case_is_never_a_test_case():
    import csv
    split = {r["id"]: r["split"] for r in csv.DictReader(open("data/real/split.csv", encoding="utf-8"))}
    assert split[client.get("/api/robustness/anchoring").json()["case"]] == "dev"


def test_provenance_lists_model_prompt_rules_and_commit():
    p = client.get("/api/provenance").json()
    assert p["model"] and len(p["prompt_hash"]) == 64 and p["decoding"]["seed"] == 42
    assert {f["system"] for f in p["rule_files"]} == {"lirads", "lungrads"}
    assert all(len(f["sha256"]) == 64 for f in p["rule_files"])
    assert "commit" in p["git"]


def test_samples_per_system_and_default_unchanged():
    li = client.get("/api/samples").json()
    lung = client.get("/api/samples", params={"system": "lungrads"}).json()
    assert li[0]["id"] == "S1" and lung[0]["id"] == "L1"
    assert all("screening" in x["report"].lower() or "diagnostic" in x["report"].lower() for x in lung)


def test_evaluation_carries_metamorphic_blocks_never_pooled_and_split():
    e = client.get("/api/evaluation").json()
    assert {"development", "test", "robustness"} <= set(e)                    # existing keys unchanged
    arms = {a["arm"]: a for a in e["metamorphic"]["arms"]}
    assert (arms["consensus"]["robustness"]["violations"], arms["consensus"]["robustness"]["n"]) == (3, 138)
    assert arms["b1_llm_direct"]["defer_by_transform"]["inject_treated"]["violations"] == 22
    for a in arms.values():
        s = a["robustness"]["by_split"]
        assert s["dev"]["n"] + s["test"]["n"] == a["robustness"]["n"]
    assert "observational" in e["metamorphic"]["note"]
