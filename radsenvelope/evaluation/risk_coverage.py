r"""
Risk-coverage: how often each system is wrong on the cases it commits to, as it declines more cases.

    .\.venv\Scripts\python.exe -m radsenvelope.evaluation.risk_coverage

Read from the stored comparison results (no model call): the development set (real cases) and the
robustness set (rule-generated reports, a robustness measure, never accuracy). The held-out test
results are not read: a new metric on the test split would be a second scoring of it.

Only graded cases count (the reference is a numeric LR-1..LR-5 category). A case is committed when
the system returns a numeric category and its abstention signal does not fire; coverage is the share
of graded cases committed to, risk the share of committed cases whose category differs from the
reference. A deferral or a not-assignable answer is an abstention.

Abstention signals, in order of strictness, for systems with a Certainty Envelope:
  assigned        commit to every numeric category
  no_alert        also decline when the decision-critical alert fires (the envelope spans management classes)
  single_category also decline when the envelope holds more than one category
Systems without an envelope (B1, B3) have no signal beyond answering, so they are a single point.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {"development": ROOT / "data" / "real" / "results.comparison.dev.json",
           "robustness": ROOT / "data" / "benchmark" / "results_comparison.json"}
OUT = ROOT / "data" / "real" / "risk_coverage.json"
SYSTEMS = ("OursC", "Ours", "B2", "B3", "B1")
ENVELOPE_SYSTEMS = ("OursC", "Ours", "B2")
NUMERIC = ("LR-1", "LR-2", "LR-3", "LR-4", "LR-5")
LEVELS = {
    "assigned": lambda r: True,
    "no_alert": lambda r: not r.get("critical"),
    "single_category": lambda r: len(r.get("envelope") or []) == 1,
}


def point(rows: list[dict], keep) -> dict:
    graded = [r for r in rows if r.get("gold") in NUMERIC]
    covered = [r for r in graded if r.get("pred") in NUMERIC and keep(r)]
    errors = [r for r in covered if r["pred"] != r["gold"]]
    return {"graded": len(graded), "covered": len(covered), "errors": len(errors),
            "coverage": round(len(covered) / len(graded), 4) if graded else None,
            "risk": round(len(errors) / len(covered), 4) if covered else None,
            "error_ids": [r["id"] for r in errors]}


def system_curve(rows: list[dict], system: str) -> dict:
    levels = LEVELS if system in ENVELOPE_SYSTEMS else {"assigned": LEVELS["assigned"]}
    pts = {name: point(rows, keep) for name, keep in levels.items()}
    out = {"points": pts}
    if system in ENVELOPE_SYSTEMS:
        base = pts["assigned"]
        flagged_errors = [i for i in base["error_ids"] if i not in pts["no_alert"]["error_ids"]]
        alerts = [r for r in rows if r.get("gold") in NUMERIC and r.get("pred") in NUMERIC and r.get("critical")]
        out["alert"] = {"errors_inside_alert": len(flagged_errors), "errors": base["errors"], "alerts": len(alerts),
                        "correct_but_alerted": sum(r["pred"] == r["gold"] for r in alerts)}
    return out


def compute() -> dict:
    out = {"note": "Development and robustness sets only; the held-out test results are not read."}
    for name, path in SOURCES.items():
        res = json.loads(path.read_text(encoding="utf-8"))
        out[name] = {s: system_curve(res["systems"][s]["rows"], s) for s in SYSTEMS if s in res["systems"]}
    return out


def main() -> None:
    res = compute()
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    for name in SOURCES:
        print(name)
        for s, c in res[name].items():
            print("  ", s, {k: f"{v['covered']}/{v['graded']} cov, risk {v['risk']}" for k, v in c["points"].items()},
                  c.get("alert", ""))
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
