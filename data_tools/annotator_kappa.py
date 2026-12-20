r"""
Reference reproducibility (--sheets) and a generic two-file label comparison.

    .\.venv\Scripts\python.exe data_tools\annotator_kappa.py --sheets
    .\.venv\Scripts\python.exe data_tools\annotator_kappa.py labels_1.csv labels_2.csv

--sheets runs the reference-reproducibility study: the existing reference category of each
DEVELOPMENT case (radiologist_category in data/real/radiopaedia_cases.csv) against one independent
annotator's blind sheet, data/real/annotator_b_sheet.csv (docs/ANNOTATION_GUIDE.md). The annotator
labels features and size from the published definitions; the published table, applied by the engine
with no judgement, turns those labels into a category, which is compared with the reference
(agreement and quadratic-weighted kappa over LR-2..LR-5). The annotator's feature labels also score
the extractors (single-annotator reference, development only). Writes
data/real/annotations/agreement.json. Held-out test references remain single-reviewer.
The two-file mode compares any two label files with the same columns.
Reports Cohen's kappa per feature over the four states, the quadratic-weighted kappa for the
category, and size agreement (within 1 mm, mean absolute difference). Blank cells are skipped.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from radsenvelope.evaluation.metrics import KAPPA_LABELS, STATES, cohen_kappa  # noqa: E402

FEATURES = ("aphe", "washout", "capsule", "growth")


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data" / "real" / "radiopaedia_cases.csv"
SPLIT = ROOT / "data" / "real" / "split.csv"
SHEET_B = ROOT / "data" / "real" / "annotator_b_sheet.csv"
AGREEMENT = ROOT / "data" / "real" / "annotations" / "agreement.json"
DEV_RESULTS = ROOT / "data" / "real" / "results.comparison.dev.json"
SYNONYMS = {"possible": "uncertain", "unsure": "uncertain", "not_mentioned": "not_documented", "notdocumented": "not_documented",
            "nd": "not_documented", "yes": "present", "no": "absent"}


def _read(path: Path) -> dict[str, dict]:
    """Rows by id; sheet columns (aphe, ..., size_mm) are mapped to gold_* names."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = {r["id"].strip(): r for r in csv.DictReader(fh) if (r.get("id") or "").strip()}
    for r in rows.values():
        for k in (*FEATURES, "size_mm"):
            if k in r and f"gold_{k}" not in r:
                r[f"gold_{k}"] = r[k]
    return rows


def _state(v) -> str:
    s = (v or "").strip().lower().replace(" ", "_").replace("-", "_")
    return SYNONYMS.get(s, s)


def invalid(rows: dict[str, dict]) -> list[str]:
    """Cells that are filled but not one of the four states: reported, never silently dropped."""
    return [f"{i}:{k}={r.get(f'gold_{k}')!r}" for i, r in rows.items() for k in FEATURES
            if (r.get(f"gold_{k}") or "").strip() and _state(r.get(f"gold_{k}")) not in STATES]


def agreement(a: dict[str, dict], b: dict[str, dict]) -> dict:
    ids = sorted(set(a) & set(b))
    out = {"matched_ids": len(ids), "features": {}}
    for k in FEATURES:
        pairs = [(_state(a[i].get(f"gold_{k}")), _state(b[i].get(f"gold_{k}"))) for i in ids]
        pairs = [(x, y) for x, y in pairs if x in STATES and y in STATES]
        out["features"][k] = {"n": len(pairs), "agreement": round(sum(x == y for x, y in pairs) / len(pairs), 4)
                              if pairs else None,
                              "kappa": cohen_kappa([x for x, _ in pairs], [y for _, y in pairs], STATES)}
    cats = [(a[i].get("radiologist_category", "").strip().upper(), b[i].get("radiologist_category", "").strip().upper())
            for i in ids]
    cats = [(x, y) for x, y in cats if x in KAPPA_LABELS and y in KAPPA_LABELS]
    out["category"] = {"n": len(cats), "weighted_kappa": cohen_kappa([x for x, _ in cats], [y for _, y in cats],
                                                                      KAPPA_LABELS, "quadratic")}
    sizes = []
    for i in ids:
        try:
            sizes.append((float(a[i]["gold_size_mm"]), float(b[i]["gold_size_mm"])))
        except (KeyError, TypeError, ValueError):
            continue
    out["size"] = {"n": len(sizes),
                   "within_1mm": round(sum(abs(x - y) <= 1 for x, y in sizes) / len(sizes), 4) if sizes else None,
                   "mean_abs_diff_mm": round(sum(abs(x - y) for x, y in sizes) / len(sizes), 2) if sizes else None}
    return out


def filled(rows: dict[str, dict]) -> int:
    """Number of rows with at least one feature label."""
    return sum(any(_state(r.get(f"gold_{k}")) in STATES for k in FEATURES) for r in rows.values())


def adjudicate(a: dict[str, dict], b: dict[str, dict]) -> dict[str, dict]:
    """Adjudicated gold: a feature label is kept only where both annotators agree."""
    gold = {}
    for i in sorted(set(a) & set(b)):
        g = {k: _state(a[i].get(f"gold_{k}")) for k in FEATURES
             if _state(a[i].get(f"gold_{k}")) in STATES and _state(a[i].get(f"gold_{k}")) == _state(b[i].get(f"gold_{k}"))}
        if g:
            gold[i] = g
    return gold


def report(a: dict[str, dict], b: dict[str, dict], results: dict | None = None) -> dict:
    """Inter-annotator agreement and extractor F1 against adjudicated gold, or the status if not collected."""
    na, nb = filled(a), filled(b)
    if not na or not nb:
        return {"status": "not yet collected (single reviewer)", "annotator_a_filled": na,
                "annotator_b_filled": nb, "matched_ids": len(set(a) & set(b))}
    out = {"status": "collected", "annotator_a_filled": na, "annotator_b_filled": nb,
           "invalid_cells": invalid(a) + invalid(b), **agreement(a, b)}
    gold = adjudicate(a, b)
    out["adjudicated_cases"] = len(gold)
    if results and gold:
        from radsenvelope.evaluation.metrics import feature_scores
        for system in ("B1", "B2", "Ours"):
            rows = {r["id"]: r.get("features") or {} for r in results["systems"].get(system, {}).get("rows", [])}
            pairs = [(g, rows[i]) for i, g in gold.items() if i in rows]
            if pairs:
                out.setdefault("extractor_f1_vs_adjudicated", {})[system] = feature_scores(pairs, FEATURES)
    return out


def derived_category(row: dict) -> str | None:
    """The category the published table gives for the annotator's labels (engine point category)."""
    from radsenvelope.engine.envelope import Observation, analyse
    states = {k: _state(row.get(f"gold_{k}")) for k in FEATURES}
    if not all(v in STATES for v in states.values()):
        return None
    try:
        size = float(str(row.get("gold_size_mm") or "").replace(",", "."))
    except ValueError:
        size = None
    states.update(af_malignant="not_documented", af_benign="not_documented")
    res = analyse(Observation(states, size))
    return res.get("acr_category") or res.get("status")


def reference_study(b: dict[str, dict], results: dict | None = None) -> dict:
    """Existing reference categories (development) against the annotator's labels."""
    with open(SPLIT, encoding="utf-8", newline="") as fh:
        dev = {r["id"] for r in csv.DictReader(fh) if r["split"] == "dev"}
    refs = {i: r for i, r in _read(CASES).items() if i in dev}
    nb = filled(b)
    out = {"design": "existing reference category vs one independent annotator (development cases only); "
                     "held-out test references remain single-reviewer",
           "development_cases": len(refs), "annotator_b_filled": nb}
    if not nb:
        return {"status": "not yet collected (single reviewer)", **out}
    out["status"] = "collected"
    out["invalid_cells"] = invalid(b)
    pairs = []
    for i, r in refs.items():
        if i in b:
            pairs.append((i, r.get("radiologist_category", "").strip().upper(), derived_category(b[i])))
    graded = [(i, x, y) for i, x, y in pairs if x in KAPPA_LABELS and y in KAPPA_LABELS]
    out["category"] = {"compared": len(pairs), "graded": len(graded),
                       "agreement": round(sum(x == y for _, x, y in graded) / len(graded), 4) if graded else None,
                       "weighted_kappa": cohen_kappa([x for _, x, _ in graded], [y for _, _, y in graded], KAPPA_LABELS,
                                                     "quadratic"),
                       "disagreements": [{"id": i, "reference": x, "annotator_b": y} for i, x, y in graded if x != y],
                       "not_comparable": [{"id": i, "reference": x, "annotator_b": y} for i, x, y in pairs
                                          if not (x in KAPPA_LABELS and y in KAPPA_LABELS)]}
    if results:
        from radsenvelope.evaluation.metrics import feature_scores
        labels = {i: {k: _state(b[i].get(f"gold_{k}")) for k in FEATURES if _state(b[i].get(f"gold_{k}")) in STATES}
                  for i in b if i in dev}
        for system in ("B1", "B2", "Ours", "OursC"):
            rows = {r["id"]: r.get("features") or {} for r in results["systems"].get(system, {}).get("rows", [])}
            got = [(g, rows[i]) for i, g in labels.items() if i in rows and g]
            if got:
                out.setdefault("extractor_f1_vs_annotator_b", {})[system] = feature_scores(got, FEATURES)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("annotator_a", type=Path, nargs="?")
    ap.add_argument("annotator_b", type=Path, nargs="?")
    ap.add_argument("--sheets", action="store_true", help="reference categories vs annotator B; writes agreement.json")
    ap.add_argument("--results", type=Path, help="comparison results JSON for extractor F1 against adjudicated gold")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.sheets:
        results = json.loads((a.results or DEV_RESULTS).read_text(encoding="utf-8"))
        if results.get("split") not in (None, "dev"):
            ap.error("the study uses development results only")
        res = reference_study(_read(SHEET_B), results)
        (a.out or AGREEMENT).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(res, indent=1))
        return
    if not (a.annotator_a and a.annotator_b):
        ap.error("give two annotator files, or --sheets")
    results = json.loads(a.results.read_text(encoding="utf-8")) if a.results else None
    if results and results.get("split") not in (None, "dev"):
        ap.error("extractor scoring against adjudicated labels uses development results only")
    res = report(_read(a.annotator_a), _read(a.annotator_b), results)
    if a.out:
        a.out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
