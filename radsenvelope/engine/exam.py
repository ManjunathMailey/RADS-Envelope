"""Exam-level summary over several observations in one report."""
from __future__ import annotations

from .ruleset import RuleSet, get_ruleset


def summarise(results: list[dict], ruleset: RuleSet | None = None) -> dict:
    """Ranks categories by the rule file's own order (RuleSet.rank), so it serves any system;
    without a ruleset it uses LI-RADS."""
    rs = ruleset or get_ruleset()
    assigned = [r for r in results if r["status"] == "assigned"]
    highest = max((r["acr_category"] for r in assigned), key=rs.rank, default=None)
    highest_possible = max((c for r in assigned for c in r["envelope"]), key=rs.rank, default=None)
    return {
        "observations": len(results),
        "assigned": len(assigned),
        "highest_category": highest,
        "highest_possible": highest_possible,
        "decision_critical": [r["label"] for r in assigned if r["decision_critical"]],
        "needs_review": [r["label"] for r in results if r["status"] != "assigned"],
    }
