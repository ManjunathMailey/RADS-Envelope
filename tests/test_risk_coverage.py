"""Risk-coverage from stored results: definitions, and that the held-out test file is never read."""
from radsenvelope.evaluation import risk_coverage as rc


def _row(i, gold, pred, env=None, critical=False):
    return {"id": i, "gold": gold, "pred": pred, "envelope": env, "critical": critical}


def test_point_counts_only_graded_cases_and_abstentions_reduce_coverage():
    rows = [_row("a", "LR-5", "LR-5", ["LR-5"]), _row("b", "LR-3", "LR-4", ["LR-4", "LR-5"], True),
            _row("c", "LR-5", "not_assignable"), _row("d", "LR-M", "defer")]
    p = rc.point(rows, rc.LEVELS["assigned"])
    assert (p["graded"], p["covered"], p["errors"], p["error_ids"]) == (3, 2, 1, ["b"])
    q = rc.point(rows, rc.LEVELS["no_alert"])
    assert (q["covered"], q["errors"], q["risk"]) == (1, 0, 0.0)


def test_systems_without_an_envelope_are_a_single_point():
    rows = [_row("a", "LR-5", "LR-4")]
    assert list(rc.system_curve(rows, "B1")["points"]) == ["assigned"]
    assert set(rc.system_curve(rows, "OursC")["points"]) == {"assigned", "no_alert", "single_category"}


def test_only_development_and_robustness_are_read():
    assert set(rc.SOURCES) == {"development", "robustness"}
    assert not any("test" in p.name for p in rc.SOURCES.values())


def test_stored_development_result():
    dev = rc.compute()["development"]["OursC"]
    assert dev["points"]["assigned"]["errors"] == dev["alert"]["errors_inside_alert"]   # every error was alerted
