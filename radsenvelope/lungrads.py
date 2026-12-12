"""
Lung-RADS report path: lexicon extraction -> text scope gates -> the shared rule engine and
Certainty Envelope -> exam summary and a rule-generated impression.

A generality demonstration of the engine on a second reporting system. Lung-RADS has no real-case
evaluation in this project (no Lung-RADS reports are available); its rule file has full table test
coverage. No language model is used on this path.
"""
from __future__ import annotations

import re
import time

from radsenvelope.engine.envelope import Observation, analyse
from radsenvelope.engine.exam import summarise
from radsenvelope.engine.ruleset import LUNGRADS_RULESET, get_ruleset
from radsenvelope.extraction import lungrads_lexicon as lex
from radsenvelope.extraction.scope import defer_reasons

TOLERANCE_MM = get_ruleset(LUNGRADS_RULESET).tolerance_for("size_mm")   # from the rule file


def ruleset():
    return get_ruleset(LUNGRADS_RULESET)


def impression(observations: list[dict]) -> str:
    """One line per nodule, generated from the engine result only."""
    rs = ruleset()
    lines = []
    for o in observations:
        r = o["result"]
        if r["status"] == "assigned":
            cat = r["acr_category"]
            line = f"{o['label']}: Lung-RADS {cat} ({rs.meaning(cat)}). {rs.management(cat)}."
            if len(r["envelope"]) > 1:
                line += f" Reachable within the documented uncertainty: {', '.join(r['envelope'])}."
            for note in r.get("noted", []):
                line += f" {note}"
        else:
            line = f"{o['label']}: not categorised ({r['status'].replace('_', ' ')}): {'; '.join(r['reasons'])}"
        lines.append(line)
    return "\n".join(lines)


def analyse_report(report: str, size_tolerance_mm: float = TOLERANCE_MM) -> dict:
    t0 = time.time()
    rs = ruleset()
    gates = defer_reasons(lex._NEGATION.sub(" ", report or ""), rs)
    observations = []
    for label, text in lex.split_nodules(report):
        ex = lex.extract(text)
        obs = Observation(dict(ex["values"]), ex["size_mm"], size_tolerance_mm, True, list(gates), label,
                          rules=LUNGRADS_RULESET)
        observations.append({"label": label, "text": text, "size_mm": ex["size_mm"], "values": ex["values"],
                             "evidence": ex["evidence"], "defer_reasons": list(gates), "result": analyse(obs, rs)})
    results = [o["result"] for o in observations]
    return {"system": rs.system, "rules": rs.label, "report": report, "observations": observations,
            "exam": summarise(results, rs), "impression": impression(observations),
            "extractor": {"used": "lexicon (Lung-RADS is lexicon-only)"},
            "elapsed_seconds": round(time.time() - t0, 3)}


def normalise_whitespace(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text or "").strip()
