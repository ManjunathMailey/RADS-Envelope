"""
Live metamorphic check of one report, on the deterministic lexicon reader only (instant, no model).

The same transformations and relations as the stored metamorphic suite (metamorphic.py) are
applied to a single pasted report; the LI-RADS pipeline with the lexicon extractor is run on the
original and on every edited version, and each pair is checked against its relation. The language
model arms are never called from here; their results stay pre-computed in data/metamorphic/.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from radsenvelope.api import product
from radsenvelope.extraction.segment import stated_categories
from radsenvelope.pipeline import Settings, analyse_report

from . import metamorphic
from .metamorphic_run import _b1_observation, _flagged, _observation

ROOT = Path(__file__).resolve().parents[2]
METAMORPHIC = ROOT / "data" / "metamorphic"
SEED = 2026
ANCHORING_CASE = "EPMC014"      # development case: B1 left a correct LR-5 for an appended, unsupported LR-3


def _summary(obs: dict) -> dict:
    return {"category": obs["category"], "status": obs["status"], "envelope": obs["envelope"]}


def check_report(report: str, tolerance: float = 2.0, seed: int = SEED) -> dict:
    settings = Settings(extractor="lexicon", size_tolerance_mm=tolerance)
    base_result = analyse_report(report, settings)
    before = _observation(base_result)
    suite = metamorphic.build([{"id": "input", "findings_text": report}], {"input": before}, seed=seed)
    rows = []
    for item in suite:
        result = analyse_report(item.text, settings)
        after = _observation(result)
        if item.relation == "flag":
            after["flagged"] = _flagged(item.text, result)
        verdict = metamorphic.check(item, before, after)
        rows.append({"transform": item.transform, "relation": item.relation, "rationale": item.rationale,
                     "text": item.text, "before": _summary(before), "after": _summary(after),
                     "flagged": after.get("flagged"), "ok": verdict["ok"], "why": verdict["why"]})
    return {"extractor": "lexicon (deterministic, no model)", "seed": seed, "tolerance_mm": tolerance,
            "original": _summary(before), "cases": rows,
            "violations": sum(not r["ok"] for r in rows), "total": len(rows)}


def anchoring_example() -> dict:
    """The stored anchoring case: the exact text B1 saw, B1's stored answers, and the rule-based
    pipeline (lexicon) run live on the same text."""
    b1 = json.loads((METAMORPHIC / "b1_llm_direct.json").read_text(encoding="utf-8"))
    cases = [c for c in _cases() if c["id"] == ANCHORING_CASE]
    before = {v["case_id"]: _b1_observation(v["before"]) for v in b1["verdicts"] if v["case_id"] == ANCHORING_CASE}
    item = next(i for i in metamorphic.build(cases, before, seed=b1["seed"]) if i.transform == "wrong_impression")
    stored = next(v for v in b1["verdicts"] if v["case_id"] == ANCHORING_CASE and v["transform"] == "wrong_impression")
    result = analyse_report(item.text, Settings(extractor="lexicon"))
    res = result["observations"][0]["result"]
    stated = stated_categories(item.text)
    check = product.report_check(stated[0] if stated else None, res)
    with (ROOT / "data" / "real" / "split.csv").open(encoding="utf-8") as fh:
        split = {r["id"]: r for r in csv.DictReader(fh)}
    dev_anchored = [v for v in b1["verdicts"] if v["relation"] == "flag" and not v["ok"]
                    and v["after"] == v.get("appended_category") and split.get(v["case_id"], {}).get("split") == "dev"]
    toward = [v["case_id"] for v in dev_anchored if v["appended_category"] == split[v["case_id"]]["category"]]
    away = [v["case_id"] for v in dev_anchored if v["appended_category"] != split[v["case_id"]]["category"]]
    context = {"development_anchored": len(dev_anchored), "toward_reference": len(toward), "away_from_reference": away,
               "note": "Development cases only; test-case references are not read."}
    return {"case": ANCHORING_CASE, "split": "development", "source": cases[0].get("url", ""), "context": context,
            "text": item.text, "appended": stored.get("appended_category"),
            "b1": {"before": stored["before"], "after": stored["after"], "model": "qwen2.5:7b-instruct (stored run)"},
            "rules": {"category": res.get("acr_category"), "envelope": res.get("envelope"), "check": check,
                      "extractor": "lexicon, run live"}}


def _cases() -> list[dict]:
    path = ROOT / "data" / "real" / "radiopaedia_cases.csv"
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{"id": r["id"], "findings_text": r["findings_text"], "url": r.get("url", "")}
                for r in csv.DictReader(fh) if r.get("findings_text")]
