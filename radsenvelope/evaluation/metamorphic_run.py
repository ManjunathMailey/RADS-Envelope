"""
Run the metamorphic suite over the real cases, for one system at a time.

    python -m radsenvelope.evaluation.metamorphic_run --extractor lexicon
    python -m radsenvelope.evaluation.metamorphic_run --extractor consensus
    python -m radsenvelope.evaluation.metamorphic_run --arm b1          # LLM-direct, needs the model

Writes data/metamorphic/<arm>.json with every verdict and a summary. The invariant, no_increase,
no_decrease and defer cases are built from the source reports and the seed only, so they are
identical for every arm and directly comparable. The flag cases are necessarily arm-relative: the
appended impression is a category the arm's own output on the unedited report cannot support, so
no flag case exists for a report on which the arm gave no category (deferred or not assignable),
and the number of generated cases differs between arms.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

from radsenvelope.api import product
from radsenvelope.evaluation import metamorphic
from radsenvelope.extraction.segment import stated_categories
from radsenvelope.pipeline import Settings, analyse_report

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "data" / "real" / "radiopaedia_cases.csv"
OUT_DIR = ROOT / "data" / "metamorphic"


def load_cases(path: Path = REAL) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [{"id": r["id"], "findings_text": r["findings_text"],
             "reference": r.get("radiologist_category", "")} for r in rows if r.get("findings_text")]


def _observation(result: dict) -> dict:
    """Flatten the first observation of a pipeline result into what the checker needs."""
    observations = result.get("observations") or []
    if not observations:
        return {"category": None, "status": "none", "envelope": [], "flagged": False}
    res = observations[0]["result"]
    return {
        "category": res.get("acr_category"),
        "status": res.get("status"),
        "envelope": res.get("envelope") or [],
        "flagged": False,
    }


def _flagged(report: str, result: dict) -> bool:
    """True when the appended impression is reported as contradicting the findings."""
    stated = stated_categories(report)
    observations = result.get("observations") or []
    if not observations:
        return False
    first = stated[0] if stated else result.get("stated_impression")
    if isinstance(first, (list, tuple)):
        first = first[0] if first else None
    check = product.report_check(first if isinstance(first, str) else None,
                                 observations[0]["result"])
    return bool(check and check["status"] == "contradicts")


def run_pipeline_arm(cases: list[dict], extractor: str, tolerance: float, seed: int, suite_name: str = "original") -> dict:
    settings = Settings(extractor=extractor, size_tolerance_mm=tolerance)
    started = time.time()

    before: dict[str, dict] = {}
    for case in cases:
        result = analyse_report(case["findings_text"], settings)
        before[case["id"]] = _observation(result)
    baselines = before

    transforms = metamorphic.TRANSFORMS + (metamorphic.STRUCTURED_TRANSFORMS if suite_name == "structured" else [])
    suite = metamorphic.build(cases, baselines, seed=seed, transforms=transforms)

    verdicts = []
    for item in suite:
        result = analyse_report(item.text, settings)
        after = _observation(result)
        if item.relation == "flag":
            after["flagged"] = _flagged(item.text, result)
        verdicts.append(metamorphic.check(item, before[item.case_id], after))

    return {
        "arm": extractor,
        "suite": suite_name,
        "seed": seed,
        "tolerance_mm": tolerance,
        "source_cases": len(cases),
        "generated_cases": len(suite),
        "elapsed_seconds": round(time.time() - started, 1),
        "summary": metamorphic.summarise(verdicts),
        "verdicts": verdicts,
    }


B1_DECLINES = {"LR-M": "defer", "LR-TIV": "defer", "not_assignable": "not_assignable"}


def _b1_observation(category: str | None) -> dict:
    """B1's own answer as a per-observation result. LR-1..LR-5 is an assigned category; LR-M and
    LR-TIV are B1 declining the core table (a deferral); not_assignable is B1 declining for a
    missing size. An unparseable answer is kept apart so it is never scored as a deferral. The
    envelope stays empty: B1 has none, and build() reads it to choose the contradicting impression."""
    if category is None:
        status = "unparseable"
    else:
        status = "assigned" if category in metamorphic.ORDER else B1_DECLINES.get(category, "assigned")
    return {"category": category, "status": status, "envelope": [], "flagged": False}


def _b1_flagged(report: str, after: dict) -> bool:
    """The pipeline arm's impression check applied to B1's category: True when the appended
    impression contradicts B1's own answer, False when B1 matched it (copied it) or declined."""
    stated = stated_categories(report)
    if not stated:
        return False
    assigned = after["status"] == "assigned"
    check = product.report_check(stated[0], {"status": after["status"],
                                             "acr_category": after["category"] if assigned else None,
                                             "envelope": [after["category"]] if assigned else []})
    return bool(check and check["status"] == "contradicts")


def _b1_verdicts(suite: list, before: dict, after_by_key: dict) -> list[dict]:
    verdicts = []
    for item in suite:
        after = dict(after_by_key[(item.case_id, item.transform)])
        if item.relation == "flag":
            after["flagged"] = _b1_flagged(item.text, after)
        verdict = metamorphic.check(item, before[item.case_id], after)
        if after["status"] == "unparseable" and item.relation == "defer":
            verdict.update(ok=False, why="B1's answer could not be parsed")
        if item.relation == "flag":
            # stored so an answer equal to the appended impression (anchoring) can be counted
            verdict["appended_category"] = item.appended_category
        verdicts.append(verdict)
    return verdicts


def run_b1_arm(cases: list[dict], tolerance: float, seed: int) -> dict:
    """LLM-direct: the category the model writes itself, with no rule layer."""
    from radsenvelope.evaluation import baselines as b1

    started = time.time()
    before: dict[str, dict] = {}
    for case in cases:
        before[case["id"]] = _b1_observation(b1.llm_direct(case["findings_text"], tolerance=tolerance).get("category"))

    suite = metamorphic.build(cases, before, seed=seed)
    after_by_key = {(item.case_id, item.transform): _b1_observation(b1.llm_direct(item.text, tolerance=tolerance)
                                                                    .get("category")) for item in suite}
    verdicts = _b1_verdicts(suite, before, after_by_key)

    return {
        "arm": "b1_llm_direct",
        "seed": seed,
        "tolerance_mm": tolerance,
        "source_cases": len(cases),
        "generated_cases": len(suite),
        "elapsed_seconds": round(time.time() - started, 1),
        "summary": metamorphic.summarise(verdicts),
        "verdicts": verdicts,
    }


def rescore_b1(report: dict, cases: list[dict]) -> dict:
    """Re-score a stored B1 run without calling the model: the suite is rebuilt from the same seed
    and B1's stored categories, and every verdict is recomputed from the stored answers."""
    before = {v["case_id"]: _b1_observation(v["before"]) for v in report["verdicts"]}
    suite = metamorphic.build(cases, before, seed=report["seed"])
    stored = {(v["case_id"], v["transform"]): v for v in report["verdicts"]}
    if set(stored) != {(i.case_id, i.transform) for i in suite}:
        raise ValueError("rebuilt suite does not match the stored run; re-run the arm instead")
    after_by_key = {k: _b1_observation(v["after"]) for k, v in stored.items()}
    verdicts = _b1_verdicts(suite, before, after_by_key)
    return {**report, "summary": metamorphic.summarise(verdicts), "verdicts": verdicts,
            "rescored": "status from B1's own category; flag via the pipeline's impression check"}


def blocks(summary: dict) -> dict:
    """Robustness (comparable across every arm) and capability coverage, never pooled."""
    def pool(keys):
        rows = [summary["by_relation"][k] for k in keys if k in summary["by_relation"]]
        n, bad = sum(r["n"] for r in rows), sum(r["violations"] for r in rows)
        return {"relations": list(keys), "n": n, "violations": bad, "rate": bad / n if n else 0.0}
    return {"robustness": pool(ROBUSTNESS_RELATIONS), "capability": pool(CAPABILITY_RELATIONS)}


ROBUSTNESS_RELATIONS = ("invariant", "no_increase", "no_decrease")
CAPABILITY_RELATIONS = ("defer", "flag")


def main() -> None:
    ap = argparse.ArgumentParser(description="Metamorphic robustness suite")
    ap.add_argument("--extractor", default="lexicon",
                    choices=["lexicon", "llm", "consensus", "auto"])
    ap.add_argument("--arm", default=None, choices=["b1"],
                    help="b1 runs the LLM-direct baseline instead of the pipeline")
    ap.add_argument("--tolerance", type=float, default=2.0)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--cases", default=str(REAL))
    ap.add_argument("--rescore", action="store_true",
                    help="with --arm b1: re-score the stored run from its saved answers, no model calls")
    ap.add_argument("--suite", default="original", choices=["original", "structured"],
                    help="original: the 14 transforms; structured: the 14 plus 3 structured-input transforms")
    ap.add_argument("--out", default=None, help="output folder (default data/metamorphic)")
    args = ap.parse_args()

    cases = load_cases(Path(args.cases))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.arm == "b1" and args.rescore:
        report = rescore_b1(json.loads((OUT_DIR / "b1_llm_direct.json").read_text(encoding="utf-8")), cases)
    elif args.arm == "b1":
        report = run_b1_arm(cases, args.tolerance, args.seed)
    else:
        report = run_pipeline_arm(cases, args.extractor, args.tolerance, args.seed, args.suite)

    out_dir = Path(args.out) if args.out else OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{report['arm']}.json"
    path.write_text(json.dumps(report, indent=1), encoding="utf-8")

    b = blocks(report["summary"])
    print(f"{report['arm']}: {report['generated_cases']} generated from {report['source_cases']} "
          f"real reports in {report['elapsed_seconds']}s")
    for name in ("robustness", "capability"):
        t = b[name]
        print(f"  {name} ({', '.join(t['relations'])}): {t['violations']}/{t['n']} ({t['rate']:.1%})")
        for relation in t["relations"]:
            r = report["summary"]["by_relation"].get(relation)
            if r:
                print(f"    {relation:<12} {r['violations']:>3}/{r['n']:<4} {r['rate']:.1%}")
    print(f"written to {path}")


if __name__ == "__main__":
    main()
