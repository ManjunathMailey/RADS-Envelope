r"""
Cost accounting on the DEVELOPMENT cases: model tokens, latency and retries per arm, and the share of
end-to-end time spent in the rule engine. Local inference only, so cost is tokens and seconds, not money.

    .\.venv\Scripts\python.exe data_tools\cost_accounting.py [--engine-before PATH_TO_PRE_MIGRATION_TREE]

For every development report it runs, as the app and the comparison do:
  B1 LLM-direct (one call per observation), B3/Ours LLM extraction (one call per observation),
  Ours-consensus (the same LLM call plus the lexicon reader), Thorough mode (three calls), and B2 lexicon.
Token counts and model timings are the ones Ollama reports with each response. The engine is timed
separately on the same inputs. The held-out test cases are not run. Writes data/real/cost.dev.json.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from radsenvelope.engine.envelope import Observation, analyse  # noqa: E402
from radsenvelope.engine.ruleset import FEATURES  # noqa: E402
from radsenvelope.evaluation.baselines import llm_direct  # noqa: E402
from radsenvelope.evaluation.real_cases import compare_cases, load, read_split, select_split  # noqa: E402
from radsenvelope.extraction import llm  # noqa: E402
from radsenvelope.extraction.segment import split_sections  # noqa: E402
from radsenvelope.pipeline import Settings, analyse_report  # noqa: E402

OUT = ROOT / "data" / "real" / "cost.dev.json"
ENGINE_TIMER = r'''
import itertools, json, sys, time
sys.path.insert(0, sys.argv[1])
from radsenvelope.engine.envelope import STATES, Observation, analyse
F = ("aphe", "washout", "capsule", "growth", "af_malignant", "af_benign")
grid = list(itertools.product(STATES, repeat=6))
for s in grid[:200]:
    analyse(Observation(dict(zip(F, s)), 19.0))                       # warm-up
t = time.perf_counter()
for s in grid:
    analyse(Observation(dict(zip(F, s)), 19.0))
grid_ms = (time.perf_counter() - t) / len(grid) * 1000
t = time.perf_counter()
for s in grid[:500]:
    analyse(Observation(dict(zip(F, s)), 19.0))
probe_ms = (time.perf_counter() - t) / 500 * 1000
print(json.dumps({"grid_4096_at_19mm_ms": round(grid_ms, 3), "probe_500_at_19mm_ms": round(probe_ms, 3)}))
'''


def summarise(calls: list[dict]) -> dict:
    if not calls:
        return {"calls": 0}
    ns = lambda k: [c[k] / 1e9 for c in calls if c.get(k) is not None]  # noqa: E731
    pt = [c["prompt_eval_count"] for c in calls if c.get("prompt_eval_count") is not None]
    ct = [c["eval_count"] for c in calls if c.get("eval_count") is not None]
    return {"calls": len(calls), "prompt_tokens_mean": round(statistics.mean(pt), 1),
            "completion_tokens_mean": round(statistics.mean(ct), 1),
            "tokens_total": sum(pt) + sum(ct), "model_seconds_mean": round(statistics.mean(ns("total_duration")), 3),
            "generation_seconds_mean": round(statistics.mean(ns("eval_duration")), 3),
            "prompt_seconds_mean": round(statistics.mean(ns("prompt_eval_duration")), 3)}


def timed(fn) -> tuple[object, float, list[dict]]:
    start = len(llm.USAGE)
    t = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - t, list(llm.USAGE[start:])


def engine_ms(tree: Path) -> dict:
    res = subprocess.run([sys.executable, "-c", ENGINE_TIMER, str(tree)], capture_output=True, text=True, timeout=900)
    return json.loads(res.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine-before", type=Path, help="a checkout of the pre-migration engine, timed the same way")
    a = ap.parse_args()
    ok, msg = llm.available()
    if not ok:
        sys.exit(f"model not available: {msg}")
    cases = compare_cases(select_split(load(), "dev", read_split()))
    llm.extract(cases[0]["text"])                                        # warm the model once, not counted
    arms = {k: {"seconds": [], "calls": []} for k in ("B1", "B3/Ours", "OursC", "Thorough (3 readings)", "B2")}
    engine_in_pipeline = []
    for c in cases:
        findings = split_sections(c["text"])[0] or c["text"]
        _, sec, calls = timed(lambda: llm_direct(findings))
        arms["B1"]["seconds"].append(sec)
        arms["B1"]["calls"] += calls
        res, sec, calls = timed(lambda: analyse_report(c["text"], Settings(extractor="llm")))
        arms["B3/Ours"]["seconds"].append(sec)
        arms["B3/Ours"]["calls"] += calls
        _, sec, calls = timed(lambda: analyse_report(c["text"], Settings(extractor="consensus")))
        arms["OursC"]["seconds"].append(sec)
        arms["OursC"]["calls"] += calls
        _, sec, calls = timed(lambda: analyse_report(c["text"], Settings(extractor="consensus", samples=3)))
        arms["Thorough (3 readings)"]["seconds"].append(sec)
        arms["Thorough (3 readings)"]["calls"] += calls
        _, sec, _ = timed(lambda: analyse_report(c["text"], Settings(extractor="lexicon")))
        arms["B2"]["seconds"].append(sec)
        for o in res["observations"]:                                      # the engine alone, on this case's inputs
            obs = Observation({k: o["features"].get(k, "not_documented") for k in FEATURES}, o["size_mm"],
                              o["size_tolerance_mm"], True, o["defer_reasons"], o["label"])
            t = time.perf_counter()
            for _ in range(20):
                analyse(obs)
            engine_in_pipeline.append((time.perf_counter() - t) / 20)
    out = {"cases": len(cases), "split": "dev", "model": llm.MODEL,
           "retries": "none by design: an unparseable model answer is recorded as a failure and never re-asked",
           "arms": {}}
    for k, v in arms.items():
        out["arms"][k] = {"cases": len(v["seconds"]), "end_to_end_seconds_mean": round(statistics.mean(v["seconds"]), 3),
                          "end_to_end_seconds_median": round(statistics.median(v["seconds"]), 3),
                          "model_calls_per_case": round(len(v["calls"]) / len(v["seconds"]), 2), **{
                              "model": summarise(v["calls"])}}
    eng = statistics.mean(engine_in_pipeline)
    ours = out["arms"]["OursC"]["end_to_end_seconds_mean"]
    out["engine"] = {"analyse_ms_mean_on_dev_inputs": round(eng * 1000, 3),
                     "share_of_oursc_end_to_end": round(eng / ours, 6) if ours else None,
                     "current_tree": engine_ms(ROOT)}
    if a.engine_before:
        out["engine"]["pre_migration_tree"] = engine_ms(a.engine_before)
        before, after = out["engine"]["pre_migration_tree"], out["engine"]["current_tree"]
        out["engine"]["slowdown_grid"] = round(after["grid_4096_at_19mm_ms"] / before["grid_4096_at_19mm_ms"], 2)
        out["engine"]["slowdown_probe"] = round(after["probe_500_at_19mm_ms"] / before["probe_500_at_19mm_ms"], 2)
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
