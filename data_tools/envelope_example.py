r"""
The envelope worked example for the paper: one real development report carried through point
category, envelope, witnesses, management classes, the decision-critical alert and the top decisive
question. Recomputed by the engine from the stored Ours-consensus inputs of that case (no model call);
nothing in the figure is typed by hand.

    .\.venv\Scripts\python.exe data_tools\envelope_example.py      # writes data/real/envelope_example.json
    .\.venv-data\Scripts\python.exe data_tools\make_figures.py      # draws docs/figures/fig_envelope_example.png
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from radsenvelope.engine.ruleset import get_ruleset  # noqa: E402
from radsenvelope.pipeline import run_observation  # noqa: E402

CASE = "EPMC018"                 # development split; Ours-consensus result is decision-critical
OUT = ROOT / "data" / "real" / "envelope_example.json"


def main() -> None:
    split = {r["id"]: r["split"] for r in csv.DictReader(open(ROOT / "data" / "real" / "split.csv", encoding="utf-8"))}
    assert split[CASE] == "dev", "the worked example must be a development case"
    dev = json.loads((ROOT / "data" / "real" / "results.comparison.dev.json").read_text(encoding="utf-8"))
    oc = next(r for r in dev["systems"]["OursC"]["rows"] if r["id"] == CASE)
    llm = next(r for r in dev["systems"]["B3"]["rows"] if r["id"] == CASE)["features"]
    lex = next(r for r in dev["systems"]["B2"]["rows"] if r["id"] == CASE)["features"]
    text = next(r["findings_text"] for r in csv.DictReader(open(ROOT / "data" / "real" / "radiopaedia_cases.csv",
                                                                    encoding="utf-8-sig")) if r["id"] == CASE)
    res = run_observation(CASE, oc["features"], oc["size_mm"], oc["size_tolerance_mm"], True, oc["defer_reasons"] or [])
    rs = get_ruleset()
    q = res["decisive_questions"][0]
    out = {"case": CASE, "split": "development", "reference": oc["gold"], "report": text,
           "size_mm": oc["size_mm"], "tolerance_mm": oc["size_tolerance_mm"],
           "features": oc["features"], "readers": {"llm": llm, "lexicon": lex}, "disagreements": oc.get("disagreements"),
           "point": res["acr_category"], "trace": res["trace"], "tie_break": res["tie_break_features"],
           "envelope": res["envelope"], "witnesses": {c: w["if"] for c, w in res["witnesses"].items()},
           "management": {c: rs.management(c) for c in res["envelope"]}, "decision_critical": res["decision_critical"],
           "question": {"text": q["question"], "if_yes": q.get("if_yes"), "if_no": q.get("if_no"), "if_exact": q.get("if_exact")}}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("point", "envelope", "witnesses", "decision_critical", "question")}, indent=1))


if __name__ == "__main__":
    main()
