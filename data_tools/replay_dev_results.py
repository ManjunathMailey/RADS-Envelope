r"""
Replay the committed DEVELOPMENT comparison through the current engine, with no model call, and
diff every engine-determined field against the committed file.

Each committed row stores the extraction the engine was given (features, size, size tolerance,
deferral reasons). This script feeds those stored inputs back through the current engine and
compares what it returns with what was committed:

  B2     lexicon + rules: re-run end to end (deterministic, no model), whole row compared
  B3     point category, from the stored LLM extraction
  Ours   point category, envelope, decision-critical alert, unresolved flag
  B1     the engine category for B1's own features, and the contradiction flag
  B4     derived from the replayed B1 rows (hybrid correction)
  OursC  rebuilt from the stored B3 and B2 rows by the same consensus step, whole row compared

Summaries are pure functions of the rows, so identical rows give identical summaries. Timings are
ignored. The model's own outputs (B1's category, the LLM extraction) are inputs here, not
recomputed, so model nondeterminism cannot enter the diff. The held-out test file is never read.

    .\.venv\Scripts\python.exe data_tools\replay_dev_results.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from radsenvelope.evaluation.compare import (_extraction, _pipeline_row, _pred, consensus_row, hybrid_row,  # noqa: E402
                                             summarise)
from radsenvelope.evaluation.real_cases import compare_cases, load, read_split, select_split  # noqa: E402
from radsenvelope.pipeline import Settings, run_observation  # noqa: E402

DEV = ROOT / "data" / "real" / "results.comparison.dev.json"
BENCH = ROOT / "data" / "benchmark" / "results_comparison.json"
VOLATILE = {"seconds"}
NUMERIC = lambda c: c is not None and c.startswith("LR-") and c[-1].isdigit()  # noqa: E731


def _checked(row: dict) -> dict:
    """A stored LLM row as the current pipeline would see it: the schema's evidence check applied."""
    return {**row, "features": _extraction(row).states()}


def _engine(row: dict, tolerance: float | None = None) -> dict:
    return run_observation(row["id"], row.get("features") or {}, row.get("size_mm"),
                           row.get("size_tolerance_mm") if tolerance is None else tolerance, True,
                           row.get("defer_reasons") or [])


def dev_cases() -> list[dict]:
    from radsenvelope.evaluation.real_cases import source_of
    cases = compare_cases(select_split(load(), "dev", read_split()))
    for c in cases:
        c["source"] = source_of(c["id"])
    return cases


def bench_cases(committed: dict) -> list[dict]:
    """The robustness set's generated reports, rebuilt from the stored n and seed (as benchmark.compare)."""
    from radsenvelope.evaluation.generator import generate
    return [{"id": c["id"], "text": c["report"], "gold": c["gold_category"], "gold_features": c["gold_features"],
             "gold_size_mm": c["gold_size_mm"]} for c in generate(committed["n"], committed["seed"])]


def replay(committed: dict, case_list: list[dict] | None = None) -> dict:
    sysd = committed["systems"]
    cases = {c["id"]: c for c in (case_list if case_list is not None else dev_cases())}
    out = {}
    out["B2"] = [_pipeline_row(cases[r["id"]], Settings(extractor="lexicon"))[0] for r in sysd["B2"]["rows"]]
    out["B3"] = [{**_checked(r), "pred": _pred(_engine(_checked(r)))} for r in sysd["B3"]["rows"]]
    ours = []
    for r in sysd["Ours"]["rows"]:
        r = _checked(r)
        res = _engine(r)
        ours.append({**r, "pred": _pred(res), "envelope": res.get("envelope"),
                     "critical": bool(res.get("decision_critical")),
                     "any_unresolved": bool(res.get("unresolved_features"))})
    out["Ours"] = ours
    b1 = []
    for r in sysd["B1"]["rows"]:
        if r.get("features") is None:                       # unparseable: no engine call was made
            b1.append(dict(r))
            continue
        cat = run_observation("B1", r["features"], r.get("size_mm"), 2.0, True, []).get("acr_category")
        b1.append({**r, "engine_category": cat,
                   "contradiction": (r["pred"] != cat) if NUMERIC(r["pred"]) and NUMERIC(cat) else None})
    out["B1"] = b1
    out["B4"] = [hybrid_row(r) for r in b1]
    out["OursC"] = [consensus_row(a, b) for a, b in zip(sysd["B3"]["rows"], sysd["B2"]["rows"])]
    return out


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in VOLATILE}
    if isinstance(o, list):
        return [strip(x) for x in o]
    return o


def write(committed: dict, rows: dict, note: str, path: Path, case_list: list[dict]) -> None:
    """Regenerate a results file from the stored inputs with the current code (B1 rows as stored; no model
    call). Summaries are recomputed by the comparison's own summarise()."""
    from radsenvelope.evaluation.provenance import run_meta
    by_id = {c["id"]: c for c in case_list}
    order = [s for s in ("B1", "B2", "B3", "B4", "Ours", "OursC") if s in rows]
    ordered = [by_id[r["id"]] for r in rows["B2"]]
    feats = {s: [r.get("features") or {} for r in rows[s]] for s in order}
    systems = summarise(ordered, tuple(order), rows, feats)
    out = {**committed, "systems": systems,
           "regenerated": {**run_meta(), "method": "recomputed from the stored extractions with the current code; "
                                                   "B1 answers as stored; no model call", "protocol_change": note}}
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", metavar="NOTE", help="regenerate the results file (protocol change note)")
    ap.add_argument("--benchmark", action="store_true", help="the robustness set instead of the development set")
    args = ap.parse_args()
    path = BENCH if args.benchmark else DEV
    committed = json.loads(path.read_text(encoding="utf-8"))
    case_list = bench_cases(committed) if args.benchmark else dev_cases()
    rows = replay(committed, case_list)
    if args.write:
        write(committed, rows, args.write, path, case_list)
        print(f"regenerated {path}")
        return
    total, bad = 0, []
    for system, replayed in rows.items():
        for old, new in zip(committed["systems"][system]["rows"], replayed):
            total += 1
            a, b = strip(old), strip(new)
            for k in sorted(set(a) | set(b)):
                if a.get(k, "<missing>") != b.get(k, "<missing>"):
                    bad.append((system, old["id"], k, a.get(k, "<missing>"), b.get(k, "<missing>")))
    print(f"replayed {total} committed {'robustness' if args.benchmark else 'development'} rows across {len(rows)} arms "
          f"({', '.join(f'{s} {len(r)}' for s, r in rows.items())}): "
          + ("IDENTICAL" if not bad else f"{len(bad)} field differences"))
    for s, cid, k, a, b in bad[:int(__import__("os").environ.get("REPLAY_SHOW", "60"))]:
        print(f"  {s} {cid} {k}: {a!r} -> {b!r}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
