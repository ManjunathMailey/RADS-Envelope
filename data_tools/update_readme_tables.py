r"""
Regenerate the README results tables from the stored results files, so they cannot go stale.

    .\.venv\Scripts\python.exe data_tools\update_readme_tables.py

Rewrites the blocks between <!-- results:real:start/end --> and <!-- results:robustness:start/end -->
in README.md. The test column's header is read from data/real/test_runs.log: the latest logged run, and
whether it is the interim (first) or a later run. Numbers are never typed by hand.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
REAL = ROOT / "data" / "real"
NAMES = [("B1", "B1 LLM-direct"), ("B2", "B2 lexicon + rules"), ("B3", "B3 LLM + rules"),
         ("B4", "B4 hybrid (B1 corrected by rules)"), ("Ours", "Ours, LLM-only (ablation)"),
         ("OursC", "Ours-consensus (primary, pre-registered)")]
ENVELOPE = ("Ours", "OursC")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def acc(p: dict, bold: bool = False) -> str:
    if not p or not p.get("n"):
        return "n/a"
    lo, hi = p["ci95"]
    v = f"{p['value']:.2f}"
    return f"{'**' + v + '**' if bold else v} [{lo:.2f} to {hi:.2f}] ({p['k']}/{p['n']})"


def kn(p: dict, bold: bool = False) -> str:
    if not p or not p.get("n"):
        return "n/a"
    s = f"{p['k']}/{p['n']}"
    return f"**{s}**" if bold else s


def test_label() -> str:
    runs = [json.loads(line) for line in (REAL / "test_runs.log").read_text(encoding="utf-8").splitlines() if line.strip()]
    last = datetime.fromisoformat(runs[-1]["generated_at"])
    stage = "interim run" if len(runs) == 1 else "final run"
    return f"Test accuracy ({stage}, {last.day} {last.strftime('%b %Y')})"


def real_block() -> str:
    dev, test = load(REAL / "results.comparison.dev.json")["systems"], load(REAL / "results.comparison.test.json")["systems"]
    best_dev = max(dev[s]["summary"]["accuracy"]["value"] for s, _ in NAMES)
    best_test = max(test[s]["summary"]["accuracy"]["value"] for s, _ in NAMES)
    lines = [f"| System | Development accuracy | {test_label()} | Envelope coverage, dev | Envelope coverage, test | "
             "Contradictions, dev | Contradictions, test |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for key, name in NAMES:
        d, t = dev[key]["summary"], test[key]["summary"]
        primary = key == "OursC"
        label = f"**{name}**" if primary else name
        env_d = kn(d.get("envelope_coverage"), primary) if key in ENVELOPE else "n/a"
        env_t = kn(t.get("envelope_coverage"), primary) if key in ENVELOPE else "n/a"
        lines.append(f"| {label} | {acc(d['accuracy'], d['accuracy']['value'] == best_dev)} | "
                     f"{acc(t['accuracy'], t['accuracy']['value'] == best_test)} | {env_d} | {env_t} | "
                     f"{kn(d.get('contradiction_rate'), primary)} | {kn(t.get('contradiction_rate'), primary)} |")
    oc = test["OursC"]["summary"]
    ec = oc.get("envelope_coverage") or {}
    b1d, b1t = dev["B1"]["summary"]["contradiction_rate"]["n"], test["B1"]["summary"]["contradiction_rate"]["n"]
    lines += ["", "Contradictions for B1 and B4 are checked only where B1's stated category and the rule category from its "
                  f"own features are both LR-1-LR-5 ({b1d} development, {b1t} test cases); the rule-computed arms are checked "
                  "on every case."]
    kappa = oc.get("weighted_kappa")
    lines += ["", f"On test, Ours-consensus has weighted kappa {kappa:.2f} (n = {oc['accuracy']['n']}) and "
                  f"envelope coverage {ec.get('value', 0):.2f} [{ec['ci95'][0]:.2f} to {ec['ci95'][1]:.2f}] with "
                  f"{oc.get('mean_envelope_size'):.2f} categories on average (section 3)."]
    return "\n".join(lines)


def robustness_block() -> str:
    rob = load(ROOT / "data" / "benchmark" / "results_comparison.json")["systems"]
    rows = [("B1", "B1 LLM-direct"), ("B2", "B2 lexicon + rules"), ("B3", "B3 LLM + rules"), ("B4", "B4 hybrid"),
            ("OursC", "Ours-consensus")]
    lines = ["| System | Agreement with gold | Contradictions | Envelope coverage | Alert rate |",
             "| --- | --- | --- | --- | --- |"]
    for key, name in rows:
        s = rob[key]["summary"]
        env = (f"{s['envelope_coverage']['value']:.2f} ({kn(s['envelope_coverage'])}), mean "
               f"{s['mean_envelope_size']:.2f} categories" if key == "OursC" else "n/a")
        alert = kn(s.get("alert_rate")) if key == "OursC" else "n/a"
        lines.append(f"| {name} | {acc(s['accuracy'])} | {kn(s.get('contradiction_rate'))} | {env} | {alert} |")
    oc = rob["OursC"]["summary"]
    lines += ["", f"Decision-critical alerts fire on {kn(oc['alert_rate'])} reports, against "
                  f"{kn(oc['any_uncertainty_rate'])} if every uncertainty were flagged (Headline numbers)."]
    return "\n".join(lines)


def replace_block(text: str, name: str, body: str) -> str:
    pat = re.compile(rf"(<!-- results:{name}:start -->\n).*?(\n<!-- results:{name}:end -->)", re.S)
    if not pat.search(text):
        raise SystemExit(f"README has no results:{name} markers")
    return pat.sub(lambda m: m.group(1) + body + m.group(2), text)


def main() -> None:
    text = README.read_text(encoding="utf-8")
    text = replace_block(text, "real", real_block())
    text = replace_block(text, "robustness", robustness_block())
    README.write_text(text, encoding="utf-8")
    print("README results tables regenerated")


if __name__ == "__main__":
    main()
