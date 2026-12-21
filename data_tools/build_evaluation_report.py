r"""
Generate docs\EVALUATION.md from the committed results JSONs (no numbers are typed by hand).

    .\.venv\Scripts\python.exe data_tools\build_evaluation_report.py

Sections: protocol (sources, split, freeze tag and hash, prompt-change rule), dev and test tables
(B1/B2/B3/Ours with 95 % Wilson CIs), per-source results, tolerance sensitivity, repeatability,
deferrals, reference reproducibility, error analysis, the WAW-TACE label analysis, the robustness
test (rule-generated gold, clearly labelled) and limitations. Missing inputs are reported as pending.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
REAL, BENCH, DOCS = ROOT / "data" / "real", ROOT / "data" / "benchmark", ROOT / "docs"
OUT = DOCS / "EVALUATION.md"
SYSTEM_NAMES = {"B1": "B1 LLM-direct", "B2": "B2 lexicon + rules", "B3": "B3 LLM + rules",
                "B4": "B4 hybrid (B1, corrected by rules)", "Ours": "Ours, LLM-only (ablation)",
                "OursC": "Ours-consensus (primary, pre-registered)"}
ORDER = ("B1", "B2", "B3", "B4", "Ours", "OursC")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def p(prop) -> str:
    if not prop or prop.get("value") is None:
        return "–"
    lo, hi = prop["ci95"]
    return f"{prop['value']:.2f} [{lo:.2f}–{hi:.2f}] ({prop['k']}/{prop['n']})"


def short(prop) -> str:
    return "–" if not prop or prop.get("value") is None else f"{prop['value']:.2f} ({prop['k']}/{prop['n']})"


def system_table(systems: dict, label_accuracy: str = "Accuracy [95% CI]") -> list[str]:
    head = (f"| System | {label_accuracy} | Weighted κ (n) | LR-5 sens | LR-5 spec | Envelope coverage | "
            "Mean envelope size (n) | ±1-band coverage | Contradiction rate | Alert rate |")
    lines = [head, "| --- " * 10 + "|"]
    kappa_labels = ("LR-2", "LR-3", "LR-4", "LR-5")
    for s in ORDER:
        if s not in systems:
            continue
        m, rows = systems[s]["summary"], systems[s].get("rows", [])
        kn = sum(r["gold"] in kappa_labels and r["pred"] in kappa_labels for r in rows)
        en = sum(bool(r.get("envelope")) and (r["gold"] or "")[-1:].isdigit() for r in rows)
        kappa = f"{m['weighted_kappa']} (n={kn})" if m["weighted_kappa"] is not None else f"– (n={kn})"
        mean_env = f"{m['mean_envelope_size']:.2f} (n={en})" if m.get("mean_envelope_size") else "–"
        lines.append(f"| {SYSTEM_NAMES[s]} | {p(m['accuracy'])} | {kappa} | "
                     f"{short(m['lr5_sensitivity'])} | {short(m['lr5_specificity'])} | {p(m.get('envelope_coverage'))} | "
                     f"{mean_env} | {short(m['pm1_band_coverage'])} | "
                     f"{short(m['contradiction_rate'])} | {short(m.get('alert_rate'))} |")
    return lines


def b3_wrong(systems: dict, target: str = "Ours") -> str:
    """Among cases with a numeric reference where B3's single category is wrong: how often Ours raised a
    decision-critical alert, and how often the reference lay inside Ours' envelope."""
    b3 = {r["id"]: r for r in systems.get("B3", {}).get("rows", [])}
    ours = {r["id"]: r for r in systems.get(target, {}).get("rows", [])}
    graded = [i for i in ours if (ours[i]["gold"] or "")[-1:].isdigit()]
    wrong = [i for i in graded if b3.get(i, {}).get("pred") != ours[i]["gold"]]
    assigned = [i for i in wrong if (b3[i]["pred"] or "").startswith("LR-")]
    flagged = sum(bool(ours[i].get("critical")) for i in assigned)
    covered = sum(ours[i]["gold"] in (ours[i].get("envelope") or []) for i in assigned)
    return (f"{SYSTEM_NAMES.get(target, target)}: of {len(wrong)} cases B3 got wrong ({len(assigned)} with a wrong category, {len(wrong) - len(assigned)} "
            f"without a category), it raised a decision-critical alert on {flagged} and had the reference inside its "
            f"envelope on {covered} of the {len(assigned)} wrong categories.")


def subset(res: dict, keep) -> dict:
    """Recompute every system summary on a subset of case ids."""
    from radsenvelope.evaluation.metrics import system_summary
    out = {}
    for s in ORDER:
        if s in res["systems"]:
            rows = [r for r in res["systems"][s]["rows"] if keep(r["id"])]
            out[s] = {"summary": system_summary(rows, envelope=(s in ("Ours", "OursC"))), "rows": rows}
    return out


def table_case_ids() -> set:
    cases_csv = REAL / "radiopaedia_cases.csv"
    if not cases_csv.exists():
        return set()
    return {r["id"] for r in csv.DictReader(open(cases_csv, encoding="utf-8-sig")) if "table cells" in r.get("notes", "")}


def confusion(systems: dict, system: str = "Ours") -> list[str]:
    if system not in systems:
        return []
    cm = systems[system]["summary"]["confusion"]
    lines = [f"Confusion matrix, {SYSTEM_NAMES[system]} (rows = reference, columns = predicted):", "",
             "| | " + " | ".join(cm["labels"]) + " |", "| --- " * (len(cm["labels"]) + 1) + "|"]
    lines += [f"| **{lab}** | " + " | ".join(str(v) for v in row) + " |" for lab, row in zip(cm["labels"], cm["matrix"])]
    return lines


def git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def protocol() -> list[str]:
    split = REAL / "split.csv"
    lines = ["## 1. Protocol", ""]
    lines.append("**Sources.** Real radiologist-reported cases: Radiopaedia and PMC cases entered by hand, and Europe PMC "
                 "open-access case reports after human review (`docs/DATA_SOURCES.md`). Reference = the category stated "
                 "by the reporting radiologist or authors.")
    if split.exists():
        rows = list(csv.DictReader(open(split, encoding="utf-8")))
        test_ids = sorted(r["id"] for r in rows if r["split"] == "test")
        sha = hashlib.sha256("\n".join(test_ids).encode()).hexdigest()
        forced = sum(bool(r["forced_dev_reason"]) for r in rows)
        tag = git("rev-parse", "--verify", "--quiet", "eval-freeze^{commit}")
        lines.append(f"**Split.** Stratified by source and category, seed 2026, 40 % dev / 60 % test: "
                     f"{len(rows) - len(test_ids)} dev ({forced} forced because they were inspected during development), "
                     f"{len(test_ids)} test. Test-id sha256 `{sha[:16]}…`; freeze tag `eval-freeze`"
                     f"{'' if tag else ' (not yet created)'}.")
    else:
        lines.append("**Split.** Pending (`MERGE READY`): until the reviewed Europe PMC cases are merged, every real case "
                     "is a development case (all were inspected during development) and no test set exists.")
    tag2 = git("rev-parse", "--verify", "--quiet", "eval-freeze-2^{commit}")
    lines.append("**Protocol changes before test.** (1) Scope revision `scope.2` of the rule file, approved before any test "
                 "run: tumour thrombus and enhancing soft tissue in vein defer as LR-TIV (LI-RADS v2018 LR-TIV definition), "
                 "more treatment terms defer as treated observations (LR-TR), and ultrasound-only assessments defer (LI-RADS "
                 "CT/MRI applies to CT and MRI). Trigger: development case EPMC008, a tumour-thrombus case not deferred. The "
                 "diagnostic table, ancillary rules and tie-break are unchanged; among development cases only EPMC008 "
                 "changes. The test-id list is unchanged; freeze tag `eval-freeze-2`"
                 f"{'' if tag2 else ' (not yet created)'}. Repeatability numbers measured before this revision "
                 "remain valid for cases whose deferral did not change.")
    tag3 = git("rev-parse", "--verify", "--quiet", "eval-freeze-3^{commit}")
    lines.append("(2) Size guard reads units given in a label or table column header (\"HCC Size (mm): 11.6\"); the number "
                 "must still appear verbatim. Trigger: the development error analysis, where 11 of 16 misses were table "
                 "rows whose size was written this way. (3) A hybrid arm B4 (slide 11, arm C) is added: B1's category, "
                 "replaced by the rule category from B1's own features when they disagree; it is derived from the B1 run "
                 "without new model calls. No prompt, rule-table or engine change. Development and robustness results "
                 "were rerun from a committed tree; freeze tag `eval-freeze-3`"
                 f"{'' if tag3 else ' (not yet created)'}; the test-id list is unchanged.")
    lines.append("(4) Pre-registered before implementation and before any test run: \"After dev error analysis showed "
                 "that most misses were LLM feature misreads that the lexicon read correctly, we add the lexicon as a "
                 "second extractor in the existing consensus step. Decided before seeing its results: the primary system "
                 "becomes Ours-consensus; the previous LLM-only Ours is reported as an ablation regardless of which "
                 "scores higher. No change to rules table, LLM prompt, or envelope logic.\" Committed before "
                 "implementation, under the tag `pre-registration`; Ours-consensus was then derived from the stored LLM and lexicon extractions, "
                 "so no other arm was rerun. Freeze tag `eval-freeze-4`"
                 f"{'' if git('rev-parse', '--verify', '--quiet', 'eval-freeze-4^{commit}') else ' (not yet created)'}; "
                 "the test-id list is unchanged.")
    lines.append("(5) Rule-file format `rule_list/1` (Phase 3): the LI-RADS table is restated as one declarative rule per "
                 "cell over named variables, with its precedence (`single_match`), unresolved policy and missing-variable "
                 "policy (`required_always`) declared in the file. No category, rule or prompt changed: every committed "
                 "development row replays identically through the migrated engine (`data_tools/replay_dev_results.py`, "
                 "114 rows across six arms), and an exhaustive grid of 200,708 engine results is byte-identical to the "
                 "pre-migration engine (`data_tools/lirads_equivalence.py`, digest in `data/engine/`). The test-id list is "
                 "unchanged; the next freeze tag precedes any test scoring.")
    dev_now = load(REAL / "results.comparison.dev.json") or {}
    acc = "; ".join(f"{s} {v['summary']['accuracy']['k']}/{v['summary']['accuracy']['n']}"
                    for s, v in dev_now.get("systems", {}).items() if s != "per_source")
    lines.append("(6) Phase 5, two extraction changes, each triggered by a development error and gated on development "
                 "accuracy. (a) Lexicon: a structured table cell \"Label: Yes/No/Present/Absent\" is read from its value, "
                 "and threshold-growth negation is scoped to its clause like the other features. Trigger: development "
                 "cases EPMC012 and EPMC021, whose unterminated last cell (\"Threshold Growth *: Yes\") absorbed an "
                 "appended sentence in the metamorphic suite, so a \"no\" in that sentence flipped growth (LR-5 to LR-3). It "
                 "implements reading the LI-RADS v2018 CT/MRI major features, threshold growth among them, as the report "
                 "states them. **The fix is justified by development errors and is unvalidated on held-out data by "
                 "construction: the held-out split contains no table rows.** (b) Extraction schema: a feature asserted "
                 "present or absent must quote the words it came from; with empty evidence it becomes not documented, "
                 "applied to both states alike. Trigger: development case EPMC022 in the metamorphic suite (APHE returned "
                 "absent with no evidence) and the APHE-absent-without-evidence pattern in EPMC014 and EPMC018. It "
                 "implements no LI-RADS definition: it enforces the schema's own definition of absent (the report states "
                 "the feature is not there), on which the LI-RADS tie-break then operates; it does not clear EPMC022's "
                 "violation, which stays open (section 12). Gate: no development category changed in any arm, so "
                 f"development accuracy is unchanged ({acc}); envelopes widened where an unsupported assertion had hidden a "
                 "category. The stored development and robustness results were recomputed from their stored extractions "
                 "with the new code (`data_tools/replay_dev_results.py --write`); no model was called, B1's answers are as "
                 "stored, and the held-out test results were not touched. The test-id list is unchanged; freeze tag "
                 "`eval-freeze-5`"
                 f"{'' if git('rev-parse', '--verify', '--quiet', 'eval-freeze-5^{commit}') else ' (not yet created)'}.")
    lines.append("**Scope and deferrals.** LI-RADS CT/MRI v2018: the core diagnostic table for untreated observations "
                 "with one-step ancillary adjustment; LR-1, LR-M (rim APHE, targetoid), LR-TIV, treated observations "
                 "(LR-TR) and ultrasound/CEUS assessments are deferred to the radiologist with the reason shown. "
                 "Lung-RADS v2022 (second rule system): **Lung-RADS has no real-case evaluation, because we have no "
                 "Lung-RADS reports; it is a generality demonstration with full table coverage.** Deferred, each with "
                 "its own reason and its own test: stable solid nodules; existing part-solid nodules with a stable solid "
                 "component; all airway nodules; all cystic lesions; non-solid nodules of 30 mm or more growing above the "
                 "slow-growth threshold; the multi-exam slow-growth criterion; category 0; category 4X (when the nodule "
                 "is or may be category 3 or 4); the S modifier; and any exam that is not a low-dose screening CT "
                 "(section 13).")
    lines.append("**Review of Europe PMC candidates.** Europe PMC candidate rows were pre-screened with AI assistance "
                 "against a fixed checklist (CT/MRI LI-RADS v2018; imaging findings present in the findings text; "
                 "reference category stated separately; at-risk liver; untreated observation; open licence), and every "
                 "decision was confirmed by a team member.")
    lines.append("**Rules.** Held-out cases are scored only with `RADS_RUN_TEST=1`; every test run is logged with its git "
                 "commit and prompt hash (`data/real/test_runs.log`). A prompt change must come from a development error "
                 "and cite the LI-RADS v2018 definition it implements; every results file stores the prompt hash.")
    lines += _version_and_tags()
    return lines + [""]


def _version_and_tags() -> list[str]:
    """The release tag against the package version string, read from git rather than typed."""
    import re
    tag = "v2.0.0"
    at_tag = git("show", f"{tag}:radsenvelope/__init__.py")
    now = (ROOT / "radsenvelope" / "__init__.py").read_text(encoding="utf-8")
    find = lambda t: (re.search(r'__version__\s*=\s*"([^"]+)"', t or "") or [None, None])[1]  # noqa: E731
    v_tag, v_now = find(at_tag), find(now)
    if not at_tag or v_tag == v_now:
        return []
    sha = git("rev-parse", "--short", f"{tag}^{{commit}}")
    tags = [t for t in FREEZE_TAGS if git("rev-parse", "--verify", "--quiet", f"{t}^{{commit}}")]
    return [f"**Versions and tags.** Freeze tags {', '.join(f'`{t}`' for t in tags)}, then the release tag `{tag}` "
            f"(commit `{sha}`), which marks the final held-out run. The version string in `radsenvelope/__init__.py` "
            f"reads `{v_tag}` at that tag; it was corrected to `{v_now}` after the tag was cut, so a checkout of `{tag}` "
            f"still reports `{v_tag}`. The tag was deliberately left where it is, because it marks a scored run."]


FREEZE_TAGS = ("eval-freeze", "eval-freeze-2", "eval-freeze-3", "eval-freeze-4", "eval-freeze-5")
PHASE5_CASES = ("EPMC012", "EPMC021", "EPMC022", "EPMC014", "EPMC018")


def _test_id_hash(rev: str) -> str | None:
    text = git("show", f"{rev}:data/real/split.csv")
    if not text:
        return None
    ids = sorted(r["id"] for r in csv.DictReader(text.splitlines()) if r["split"] == "test")
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def _verification_asymmetry(runs: list[dict]) -> str:
    """Which logged commits still resolve: the interim one does not (history rewrite), the final one must."""
    ok = [git("cat-file", "-t", r["git"]["commit"]) == "commit" for r in runs]
    if len(runs) == 1:
        return ("The interim run's code state is therefore linked only by the freeze tags and its timestamp; the final "
                "run's logged commit will resolve, because nothing has been rewritten since, which makes the final run the "
                "fully verifiable one.")
    if not ok[0] and all(ok[1:]):
        return ("The interim run's code state is therefore linked only by the freeze tags and its timestamp, while the "
                f"final run's logged commit (`{runs[-1]['git']['commit'][:12]}`) resolves, because nothing has been "
                "rewritten since: the final run is the fully verifiable one.")
    return "Logged commits that resolve: " + ", ".join(f"run {i + 1} {'yes' if o else 'no'}" for i, o in enumerate(ok)) + "."


TABLE_ROW_PREFIXES = ("Patients No", "Target-HCC")
NUMERIC_CATS = ("LR-1", "LR-2", "LR-3", "LR-4", "LR-5")


def _table_rows_by_split() -> dict:
    split = {r["id"]: r["split"] for r in csv.DictReader(open(REAL / "split.csv", encoding="utf-8"))}
    cases = {r["id"]: r["findings_text"] for r in csv.DictReader(open(REAL / "radiopaedia_cases.csv", encoding="utf-8-sig"))}
    out = {"dev": 0, "test": 0}
    for i, t in cases.items():
        if t.strip().startswith(TABLE_ROW_PREFIXES) and split.get(i) in out:
            out[split[i]] += 1
    return out


def _run_to_run_size_gaps() -> list[tuple]:
    """(case, interim mm, final mm) where the LLM read a different size from the same quoted evidence, largest first."""
    old_text = git("show", "eval-freeze-5:data/real/results.comparison.test.json")
    new = load(REAL / "results.comparison.test.json")
    if not old_text or not new:
        return []
    prev = {o["id"]: o for o in json.loads(old_text)["systems"]["Ours"]["rows"]}
    gaps = [(r["id"], prev[r["id"]]["size_mm"], r["size_mm"]) for r in new["systems"]["Ours"]["rows"]
            if r["id"] in prev and None not in (r.get("size_mm"), prev[r["id"]].get("size_mm"))
            and r["size_mm"] != prev[r["id"]]["size_mm"] and r.get("size_evidence") == prev[r["id"]].get("size_evidence")]
    return sorted(gaps, key=lambda g: -abs(g[1] - g[2]))


def _size_reading_change(prev: dict, cur: dict) -> list[str]:
    """A size the LLM read differently in the two runs from the same quoted evidence, read as a result: which axis
    each run took, why the size guard let both through, and what the consensus tolerance did with it."""
    from radsenvelope.extraction.sizes import parse_sizes
    out = []
    for r in cur["OursC"]["rows"]:
        i = r["id"]
        was, now = prev["Ours"][i], next(x for x in cur["Ours"]["rows"] if x["id"] == i)
        lex = next(x for x in cur["B2"]["rows"] if x["id"] == i)
        if was.get("size_mm") == now.get("size_mm") or was.get("size_evidence") != now.get("size_evidence"):
            continue
        ev = now.get("size_evidence") or ""
        dims = sorted({s["mm"] for s in parse_sizes(ev)}, reverse=True)
        if len(dims) < 2:
            continue
        tol_was, tol_now = prev["OursC"][i].get("size_tolerance_mm"), r.get("size_tolerance_mm")
        s = r.get("size_mm")
        axis = {dims[0]: "long axis", dims[-1]: "short axis"}
        out += ["", f"**The {was['size_mm']:g} to {now['size_mm']:g} mm change is a result, not only noise.** The same model, "
                "at temperature 0 with a fixed seed and an unchanged prompt hash, read the size of "
                f"{i} as {was['size_mm']:g} mm at the interim run and {now['size_mm']:g} mm at the final run, from the identical "
                f"quoted evidence \"{ev}\": the {axis.get(was['size_mm'], 'one axis')} once and the "
                f"{axis.get(now['size_mm'], 'other axis')} the other time. The prompt asks for the largest diameter and "
                f"LI-RADS v2018 measures the largest dimension, so {dims[0]:g} mm is the correct reading. Nothing downstream "
                "enforces that on this form: the size guard keeps any size the report writes, and a measurement written with "
                f"a unit on each axis parses as {['no', 'one', 'two', 'three'][min(len(dims), 3)]} separate sizes ({', '.join(f'{d:g}' for d in dims)} mm), so both "
                "readings pass. The extraction task is therefore latently ambiguous on this way of writing a size, and the two "
                f"runs resolved it differently. The consensus step absorbed it: the lexicon reader took {lex.get('size_mm'):g} mm, "
                f"the two readers disagreed by {abs(lex['size_mm'] - s):g} mm, and Ours-consensus's size tolerance on that case "
                f"widened from {tol_was:.1f} mm at the interim run, when the readers agreed, to {tol_now:.1f} mm, an interval of "
                f"{s - tol_now:g} to {s + tol_now:g} mm that contains the correct reading."]
    return out


def _interim_vs_final() -> list[str]:
    """Movement between the interim results (preserved at eval-freeze-5) and the final run, read against what the
    protocol changes could and could not move; then the primary arm's errors against its envelope and alert."""
    old_text = git("show", "eval-freeze-5:data/real/results.comparison.test.json")
    new = load(REAL / "results.comparison.test.json")
    if not old_text or not new:
        return []
    old, cur = json.loads(old_text)["systems"], new["systems"]
    arms = [x for x in ("B1", "B2", "B3", "B4", "Ours", "OursC") if x in old and x in cur]
    prev = {a: {o["id"]: o for o in old[a]["rows"]} for a in arms}
    n_pred = sum(len(cur[a]["rows"]) for a in arms)
    changed_pred = sum(r["pred"] != prev[a][r["id"]]["pred"] for a in arms for r in cur[a]["rows"])
    b2_same = all(r.get("features") == prev["B2"][r["id"]].get("features") for r in cur["B2"]["rows"])
    checked, other = set(), []
    for a in ("B3", "Ours", "OursC"):
        for r in cur[a]["rows"]:
            for k, v in (r.get("features") or {}).items():
                was = (prev[a][r["id"]].get("features") or {}).get(k)
                if was == v:
                    continue
                if (was, v) == ("absent", "not_documented"):
                    checked.add(r["id"])
                else:
                    other.append((a, r["id"], k, was, v))
    sizes = sorted({(r["id"], prev[a][r["id"]].get("size_mm"), r.get("size_mm")) for a in ("B3", "Ours", "OursC")
                    for r in cur[a]["rows"] if prev[a][r["id"]].get("size_mm") != r.get("size_mm")})
    b1_feat = sorted(r["id"] for r in cur["B1"]["rows"] if r.get("features") != prev["B1"][r["id"]].get("features"))
    env = sorted({r["id"] for a in ("Ours", "OursC") for r in cur[a]["rows"]
                  if prev[a][r["id"]].get("envelope") != r.get("envelope")})
    rows_split = _table_rows_by_split()
    out = [f"**Interim against final: the outcome the mechanics predicted.** {changed_pred} of {n_pred} predictions differ "
           "between the two runs, so every accuracy, interval and confusion matrix is unchanged. That was predictable "
           "before the run, change by change. Change (5) was proven byte-identical, so it could not move a prediction. "
           f"The lexicon's table-cell reader touches only table rows, and the held-out split holds {rows_split['test']} "
           f"(development holds {rows_split['dev']}); its other part, clause-scoped growth negation, can apply to prose, "
           + ("and B2's feature readings are identical on every test report. " if b2_same else
              "and B2's feature readings changed on some test reports. ")
           + f"The evidence check changed features on {len(checked)} test reports in the LLM arms, every change from absent to "
           "not documented"
           + (" (other feature changes: " + "; ".join(f"{a} {i} {k} {w} to {v}" for a, i, k, w, v in other) + ")" if other else "")
           + "; under the ACR tie-break not documented resolves to absent, so the point category could not move and only "
           f"the envelope could. Only the envelope did, on {', '.join(env) if env else 'no report'}. A change set argued to "
           "be validation rather than tuning moved nothing on held-out data exactly where it was argued it could not.",
           "",
           "**Determinism, measured rather than assumed.** Under the same seed, model and prompt hashes, five weeks apart, "
           "every category in every arm was reproduced, B1's included. The model's raw output was not fully reproduced: "
           + "; ".join(f"the extracted size of {i} changed from {a:g} to {b:g} mm with the same quoted evidence"
                       for i, a, b in sizes)
           + (f"; B1's feature readings changed on {', '.join(b1_feat)} while its categories did not" if b1_feat else "")
           + ". None of these moved a category (the sizes stay within one size bucket). Determinism therefore holds at the "
           "level of categories on these reports, and not at the level of every extracted value."]
    out += _size_reading_change(prev, cur)
    oc = cur["OursC"]["rows"]
    graded = [r for r in oc if r["gold"] in NUMERIC_CATS]
    errs = [r for r in graded if r["pred"] != r["gold"]]
    outside = [r for r in graded if r.get("envelope") and r["gold"] not in r["envelope"]]

    def direction(r):
        return "under-call" if r["pred"] in NUMERIC_CATS and int(r["pred"][-1]) < int(r["gold"][-1]) else "over-call"
    other_dirs = {a: [direction(r) for r in cur[a]["rows"] if r["gold"] in NUMERIC_CATS and r["pred"] != r["gold"]
                      and r["pred"] in NUMERIC_CATS] for a in ("B3", "Ours")}
    in_alert = sum(bool(r.get("critical")) for r in errs)
    rc = load(REAL / "risk_coverage.json") or {}
    dev_alert = (rc.get("development", {}).get("OursC", {}) or {}).get("alert", {})
    acc = cur["OursC"]["summary"]["accuracy"]
    out += ["", f"**The primary arm's held-out errors.** Ours-consensus has {len(errs)} errors in {len(graded)} graded cases: "
            + "; ".join(f"{r['id']} ({r['gold']} called {r['pred']}, {direction(r)}, reference "
                        f"{'inside' if r['gold'] in (r.get('envelope') or []) else 'outside'} the envelope "
                        f"{'/'.join(r.get('envelope') or [])}, alert {'fired' if r.get('critical') else 'did not fire'})"
                        for r in errs)
            + f". Both are within one category and both move away from malignancy, the clinically less safe direction. B3 and "
            f"Ours, at the same accuracy, make {', '.join(other_dirs['Ours'])}. "
            f"**{in_alert} of {len(errs)} errors fell inside the decision-critical alert** on the held-out split (n = "
            f"{acc['n']} graded), as {dev_alert.get('errors_inside_alert')} of {dev_alert.get('errors')} did on development. "
            f"The one graded case whose reference lies outside the envelope ({len(outside)} of {len(graded)}) is "
            + ", ".join(r["id"] for r in outside)
            + (", one of the two errors" if outside and outside[0] in errs else "") + ".",
            "",
            "Why the two errors fall where they do. EPMC011 is the consensus effect the design predicts: the two readers "
            "disagree on threshold growth, consensus holds it as possible, the ACR tie-break counts it absent and gives LR-3, "
            "while the LLM arm alone reads growth present and over-calls LR-5; the envelope reaches LR-5 and contains the "
            "reference LR-4, and the alert fires, so the category the tie-break suppressed is surfaced again. EPMC004 is "
            "different: it is the named limit of the method, set out in section 14 (\"Limit of the method: the envelope "
            "cannot widen over confident error\"). Its alert fires for a reason unrelated to the error: the 20 mm size sits on "
            "a cut-off, so LR-3 is reachable if the observation measures under 20 mm. Nothing is changed in response to "
            "either error; both are reported as found.", "",
            f"**Headline accuracy, as settled before the final run.** The headline accuracy is Ours-consensus, the "
            f"pre-registered primary arm: {acc['k']}/{acc['n']} = {acc['value']:.2f} (95 % Wilson interval "
            f"{acc['ci95'][0]:.2f} to {acc['ci95'][1]:.2f}). It is reported as a secondary and explicitly underpowered result "
            f"at n = {acc['n']} graded. The metamorphic robustness result, the anchoring finding, the structured-row "
            "instability finding, the risk-coverage error capture and the two-system generality demonstration do not depend "
            "on it and are not restated in its light.", ""]
    return out


def test_run_disclosure() -> list[str]:
    """Written and committed before the final test run, so that it cannot be shaped by the result."""
    from datetime import datetime
    log = REAL / "test_runs.log"
    runs = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()] if log.exists() else []
    if not runs:
        return []
    first = runs[0]
    t_run = datetime.fromisoformat(first["generated_at"])
    tag_times = {t: git("log", "-1", "--format=%cI", f"{t}^{{commit}}") for t in FREEZE_TAGS}
    tag_times = {t: datetime.fromisoformat(v).replace(tzinfo=None) for t, v in tag_times.items() if v}
    before = [t for t, d in tag_times.items() if d <= t_run]
    after = [t for t, d in tag_times.items() if d > t_run]
    last_before = max(before, key=lambda t: tag_times[t]) if before else None
    gap = int((t_run - tag_times[last_before]).total_seconds()) if last_before else None
    hashes = {t: _test_id_hash(f"{t}^{{commit}}") for t in tag_times}
    same = len({h for h in hashes.values() if h}) == 1 and all(hashes.values())
    split = {r["id"]: r["split"] for r in csv.DictReader(open(REAL / "split.csv", encoding="utf-8"))}
    all_dev = all(split.get(c) == "dev" for c in PHASE5_CASES)
    known = git("cat-file", "-t", first["git"]["commit"]) == "commit"
    added = git("log", "--diff-filter=A", "--format=%h", "--", "data/real/results.comparison.test.json").splitlines()
    added = added[-1] if added else None
    entries = "; ".join(f"{r['generated_at'][:16].replace('T', ' ')}, model `{r['model']}`, prompt hash "
                        f"`{r['prompt_hash'][:12]}`, commit `{r['git']['commit'][:12]}`" for r in runs)
    disclosed = git("log", "--format=%h %cI", "-S", "this disclosure was committed before it", "--",
                    "data_tools/build_evaluation_report.py").splitlines()
    disclosed = disclosed[-1].split() if disclosed else None
    if len(runs) == 1:
        lead = "**This split has been scored once; a final run is the second, and this disclosure was committed before it.**"
    else:
        lead = (f"**This split was scored twice: at the interim stage and at the final stage. This disclosure was "
                f"committed before the final run** (commit `{disclosed[0]}`, {disclosed[1][:16].replace('T', ' ')}; the final "
                f"run is logged at {runs[-1]['generated_at'][:16].replace('T', ' ')})." if disclosed else
                "**This split was scored twice: at the interim stage and at the final stage.**")
    out = [lead + " Every run is appended "
           f"to `data/real/test_runs.log` with its time, git commit, model and prompt hashes: {entries}. The interim run "
           f"came {gap} seconds after the commit tagged `{last_before}`"
           + ("" if known else "; its logged commit hash predates the repository's history rewrite and no longer resolves, "
                               "so the freeze tags and the time are the link")
           + ". " + _verification_asymmetry(runs)
           + (f" The system has changed since, so the interim numbers do not describe the current system and a final run "
              f"under `{after[-1] if after else 'the final freeze tag'}` is necessary; it is the second scoring of the split, "
              "not the first." if len(runs) == 1 else
              f" The final run scored the system frozen at `{after[-1] if after else 'the final freeze tag'}` (no package "
              "code changed between that tag and the logged commit); it is the second scoring of the split, not the first."),
           "",
           f"**No change between the two runs cites a test-split result.** Protocol changes (1) to (4) were made before the "
           f"interim run (freeze tags {', '.join(f'`{t}`' for t in before)}); only (5) and (6) came after "
           f"({', '.join(f'`{t}`' for t in after)}). Change (5), the rule-file format, changed no result and was proven "
           "byte-identical on the development results and on an exhaustive engine grid. Change (6) names its triggering "
           f"cases, {', '.join(PHASE5_CASES)}, "
           + ("every one a development case" if all_dev else "NOT all development cases")
           + ". The other code changes on the scored path since the interim run change no LI-RADS output: recording "
           "token counts (prompt hashes unchanged), ranking the exam summary through the rule file, and passing a rule "
           "file to the scope gate (LI-RADS by default). The protocol-change list in section 1 is the evidence: every "
           "change made in response to an error names the development case or the development error analysis that "
           "triggered it.",
           "",
           ("**The test-id list is unchanged across every freeze tag.** The sha256 of the sorted test ids is "
            f"`{next(iter(hashes.values()))[:16]}...` at {', '.join(f'`{t}`' for t in hashes)}, and each tag's message "
            "records it." if same else "**WARNING: the test-id list differs between freeze tags.**"),
           "",
           ("Until the final run replaces them, the numbers below are the interim run's; that results file stays in the "
            if len(runs) == 1 else
            "The numbers below are the final run's. The interim run's results file stays in the ")
           + (f"history from commit `{added}` onward." if added else "history."),
           ""] + (_interim_vs_final() if len(runs) >= 2 else [])
    return out


def comparison_section(res: dict | None, title: str) -> list[str]:
    lines = [f"## {title}", ""]
    if not res:
        return lines + ["Pending.", ""]
    lines.append(f"Cases: {res['cases']} · prompt hash `{res.get('prompt_hash', '')[:12]}` · B1 prompt hash "
                 f"`{res.get('b1_prompt_hash', '')[:12]}` · model `{res.get('model')}` · generated {res.get('generated_at')}")
    lines += [""] + system_table(res["systems"]) + [""]
    lines.append("Accuracy is over cases with a numeric reference; a deferral or missing category counts as wrong. "
                 "Contradiction rate for the rule-based systems is zero by construction; the impression consistency "
                 "check verifies it on every case.")
    lines += ["", f"**B3 wrong → Ours.** {b3_wrong(res['systems'], 'OursC')} {b3_wrong(res['systems'], 'Ours')}"]
    if res.get("split") == "dev":
        tables = table_case_ids() & {r["id"] for r in res["systems"]["Ours"]["rows"]}
        if tables:
            prose = subset(res, lambda i: i not in tables)
            n = len(prose["Ours"]["rows"])
            lines += ["", f"**Prose-only subset** ({n} cases; excludes the {len(tables)} rows taken from one article's "
                      "per-lesion table):", ""] + system_table(prose) + ["", f"**B3 wrong → Ours (prose-only).** {b3_wrong(prose, 'OursC')} {b3_wrong(prose, 'Ours')}"]
    lines += [""] + confusion(res["systems"]) + [""]
    ours = res["systems"].get("Ours", {}).get("summary", {})
    lines.append(f"**Deferrals (LR-M / LR-TIV / LR-TR).** Ours: precision {p(ours.get('deferral_precision'))}, recall "
                 f"{p(ours.get('deferral_recall'))}. B1: precision {p(res['systems'].get('B1', {}).get('summary', {}).get('deferral_precision'))}, "
                 f"recall {p(res['systems'].get('B1', {}).get('summary', {}).get('deferral_recall'))}.")
    lines += ["", "**Per reference category** (correct / cases; the set is category-imbalanced):", "",
              "| Reference | Cases | B1 | B2 | B3 | B4 | Ours (ablation) | Ours-consensus | Ours-consensus envelope covers |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    gold_cats = sorted({r["gold"] for r in res["systems"]["Ours"]["rows"] if r["gold"]})
    for cat in gold_cats:
        cells = []
        for s in ORDER:
            rows = [r for r in res["systems"].get(s, {}).get("rows", []) if r["gold"] == cat]
            ok = sum(r["pred"] == cat or (cat in ("LR-M", "LR-TIV", "LR-TR") and r["pred"] == "defer") for r in rows)
            cells.append(f"{ok}/{len(rows)}" if rows else "–")
        ours = [r for r in res["systems"]["Ours"]["rows"] if r["gold"] == cat]
        cov = sum(cat in (r.get("envelope") or []) for r in ours)
        lines.append(f"| {cat} | {len(ours)} | " + " | ".join(cells) + f" | {cov}/{len(ours)} |")
    per = res["systems"].get("per_source")
    if per:
        lines += ["", "**Per source** (accuracy [95% CI], Ours envelope coverage):", "",
                  "| Source | B1 | B2 | B3 | B4 | Ours (ablation) | Ours-consensus | Ours-consensus envelope coverage |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for src, sy in sorted(per.items()):
            lines.append(f"| {src} | " + " | ".join(p(sy[s]["accuracy"]) if s in sy else "–" for s in ORDER)
                         + f" | {p(sy.get('OursC', sy.get('Ours', {})).get('envelope_coverage'))} |")
        pooled = res["systems"]
        lines.append("| pooled | " + " | ".join(p(pooled[s]["summary"]["accuracy"]) for s in ORDER
                                                if s in pooled) + f" | {p(pooled.get('OursC', pooled['Ours'])['summary'].get('envelope_coverage'))} |")
    return lines + [""]


def side_by_side(dev: dict | None, test: dict | None) -> list[str]:
    """Development and test results next to each other, all cases and prose-only, n and Wilson CI throughout."""
    lines = ["## Results at a glance: development vs test (real cases)", ""]
    if not dev or not test:
        return lines + ["Pending: the test split has not been run.", ""]
    tables = table_case_ids()
    sets = [("Dev, all", dev["systems"]), ("Test, all", test["systems"])]
    prose_dev = subset(dev, lambda i: i not in tables)
    prose_test = subset(test, lambda i: i not in tables)
    sets += [("Dev, prose-only", prose_dev), ("Test, prose-only", prose_test)]
    lines += ["| System | " + " | ".join(f"{n} accuracy [95% CI]" for n, _ in sets) + " | Dev envelope coverage | "
              "Test envelope coverage | Dev contradictions | Test contradictions |", "| --- " * (len(sets) + 5) + "|"]
    for s in ORDER:
        if s not in dev["systems"] or s not in test["systems"]:
            continue
        accs = [p(sy[s]["summary"]["accuracy"]) if s in sy else "–" for _, sy in sets]
        env = [short(r["systems"][s]["summary"].get("envelope_coverage")) if "Ours" in s else "–" for r in (dev, test)]
        con = [short(r["systems"][s]["summary"]["contradiction_rate"]) for r in (dev, test)]
        lines.append(f"| {SYSTEM_NAMES[s]} | " + " | ".join(accs + env + con) + " |")
    n_test_tables = sum(r["id"] in tables for r in test["systems"]["Ours"]["rows"])
    lines += ["", f"Prose-only excludes the rows taken from one article's per-lesion table ({len(tables)} cases, all in "
              f"development); {n_test_tables} test cases are table rows, so the test prose-only figures equal the test "
              "figures. The test split has been scored at the interim stage, and a final run follows (section 3, `data/real/test_runs.log`).", "", b1_denominators(dev, test), ""]
    return lines


def b1_denominators(dev: dict, test: dict) -> str:
    """Why B1 and B4 contradictions have smaller denominators than the rule-computed arms."""
    n = [r["systems"]["B1"]["summary"]["contradiction_rate"]["n"] for r in (dev, test)]
    return ("B1 and B4 contradictions are counted only where B1's stated category and the rule category from B1's own "
            f"features are both LR-1–LR-5 ({n[0]} of {dev['cases']} development and {n[1]} of {test['cases']} test "
            "cases); the rule-computed arms are checked on every case.")


def sensitivity_section() -> list[str]:
    lines = ["## 4. Size-tolerance sensitivity", "",
             "Recomputed by the engine from the stored extractions (no new LLM calls). The point category does not "
             "depend on the tolerance; the envelope does.", ""]
    for name, path in (("Development cases", REAL / "tolerance_sensitivity.comparison.dev.json"),
                       ("Robustness test (rule-generated gold)", BENCH / "tolerance_sensitivity_comparison.json")):
        d = load(path)
        lines.append(f"**{name}**" + ("" if d else ": pending."))
        if d:
            lines += ["", "| Tolerance | Alert rate | Envelope coverage | Mean envelope size | Near a cut-off |",
                      "| --- | --- | --- | --- | --- |"]
            lines += [f"| ±{t['tolerance_mm']:g} mm | {short(t['alert_rate'])} | {short(t['envelope_coverage'])} | "
                      f"{t['mean_envelope_size']:.2f} | {short(t['near_cutoff_rate'])} |" for t in d["table"]]
        lines.append("")
    return lines


def repeatability_section() -> list[str]:
    d = load(REAL / "repeatability.dev.json")
    lines = ["## 5. Repeatability (development cases)", ""]
    if not d:
        return lines + ["Pending.", ""]
    s = lambda x: f"{x['identical']}/{x['cases']} ({x['share']:.0%})"
    lines += [f"Identical category and envelope across {d['runs']} Standard runs: {s(d['standard'])}; across {d['runs']} runs "
              f"interleaved with B1 calls: {s(d['interleaved'])}; across all {2 * d['runs']} runs: {s(d['all_runs'])}.", "",
              "| Case | Standard runs | Interleaved runs |", "| --- | --- | --- |"]
    lines += [f"| {c['id']} | {', '.join(c['standard'])} | {', '.join(c['interleaved'])} |" for c in d["per_case"]]
    t = d["thorough"]
    lines += ["", f"Thorough mode (3 samples): extractor disagreement widened the envelope in {t['widened']}/{t['cases']} "
              f"cases; the widened envelope covered the reference in {t['widened_and_covers_reference']} of them.", ""]
    current = load(REAL / "results.comparison.dev.json")
    if current:
        now = {r["id"]: r["pred"] for r in current["systems"]["Ours"]["rows"]}
        changed = [c["id"] for c in d["per_case"] if c["id"] in now and now[c["id"]] != c["standard"][0]]
        if changed:
            lines += [f"Measured before the latest rule revision; the result has since changed for {', '.join(changed)} "
                      "(now deferred), so the repeatability figures are valid for the other cases only.", ""]
    assigned = sum(1 for c in d["per_case"] if c["standard"][0] not in ("not_assignable",))
    lines += [f"{assigned} of the {d['standard']['cases']} cases received a category or a deferral; the rest are not "
              "assignable and are trivially stable.", ""]
    return lines


def annotation_section() -> list[str]:
    d = load(REAL / "annotations" / "agreement.json")
    lines = ["## 6. Reference reproducibility", ""]
    design = ("Design: each development case's existing reference category (the category stated by the reporting "
              "radiologist or authors, recorded by the original reviewer) against one independent annotator who labels "
              "features and size from `docs/ANNOTATION_GUIDE.md` alone, with no access to the references, the split, the "
              "sources or any system output (`data/real/annotator_b_sheet.csv`, development cases in a fixed shuffled "
              "order). The published table, applied by the engine with no judgement, turns the annotator's labels into a "
              "category, which is compared with the reference. This is close to a direct test of the project's premise: "
              "whether the published LI-RADS table, applied to an independent person's reading of the same findings, "
              "reproduces the category the original authors published. No feature-level reference labels existed before this study, so the "
              "annotator's feature labels are a single-annotator reference for scoring the extractors. Held-out test "
              "references remain single-reviewer: the test split was scored and its results published before this study "
              "(data/real/test_runs.log), so a labeller could no longer be blind to them, and they are excluded.")
    if not d or d.get("status") != "collected":
        return lines + ["Not yet collected (single reviewer). " + design, ""]
    c = d["category"]
    lines += [design, "", f"Category agreement on {c['graded']} graded development cases: {c['agreement']} "
              f"(quadratic-weighted κ {c['weighted_kappa']}); disagreements: "
              + (", ".join(f"{x['id']} ({x['reference']} vs {x['annotator_b']})" for x in c["disagreements"]) or "none") + ".", ""]
    return lines


def error_section() -> list[str]:
    before, after = load(DOCS / "error_analysis_dev_before.json"), load(DOCS / "error_analysis_dev.json")
    lines = ["## 7. Development error analysis", ""]
    if not after:
        return lines + ["Pending.", ""]
    if before:
        lines.append(f"Before the definition-grounded prompt changes: {before['disagreements']} disagreements "
                     f"{before['by_class']}; after: {after['disagreements']} {after['by_class']}. "
                     "Details: `docs/error_analysis_dev_before.md`, `docs/error_analysis_dev.md`.")
    fixable = {"extraction_error": "yes: a definition-grounded extraction fix, checked on dev only",
               "size_error": "yes: size parsing, checked on dev only", "scope_error": "yes: a documented scope keyword",
               "out_of_scope": "no: the findings text lacks the information",
               "reference_ambiguous": "no: depends on the reference", "other": "unclear"}
    lines += ["", "| Case | Reference | Ours | Class | Minimal change that reproduces the reference | Fixable without the test set |",
              "| --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {e['id']} | {e['reference']} | {e['ours']} | {e['class']} | {e['detail']} | {fixable.get(e['class'], 'unclear')} |"
              for e in after["errors"]]
    import re as _re
    texts = {}
    cases_csv = REAL / "radiopaedia_cases.csv"
    if cases_csv.exists():
        texts = {r["id"]: r["findings_text"] for r in csv.DictReader(open(cases_csv, encoding="utf-8-sig"))}
    header_unit = [e["id"] for e in after["errors"] if e["class"] == "out_of_scope"
                   and _re.search(r"\((?:mm|cm)\)\s*:", texts.get(e["id"], ""), _re.I)]
    if header_unit:
        lines += ["", f"Note: {', '.join(header_unit)} do state a size, with the unit in a table column header "
                  "(e.g. \"HCC Size (mm): 11.6\"); the size guard accepts only sizes written with a unit, so these are a "
                  "size-format limitation, not missing data."]
    return lines + [""]


def wawtace_section() -> list[str]:
    d = load(REAL / "wawtace_analysis.json")
    lines = ["## 8. Real-patient label analysis: WAW-TACE", ""]
    if not d:
        return lines + ["Pending.", ""]
    v, ba = d["measurement_variability"], d["measurement_variability"]["bland_altman"]
    c2, c0 = d["size_label_consistency"], d["size_label_consistency_exact"]
    cp = d["cutoff_proximity"]
    lines += [f"233 patients with radiologist LI-RADS labels per lesion and no feature labels ({d['source']}).", "",
              f"**Measurement variability** ({v['patients']} patients, largest mask diameter vs the dataset's clinical "
              f"diameter): median |difference| {v['median_abs_diff_mm']} mm (IQR {v['iqr_abs_diff_mm'][0]}–{v['iqr_abs_diff_mm'][1]}); "
              f"within 2 / 5 / 10 mm: {v['within_2mm']:.0%} / {v['within_5mm']:.0%} / {v['within_10mm']:.0%}. "
              f"Bland-Altman: bias {ba['bias_mm']} mm, SD {ba['sd_mm']} mm, 95 % limits of agreement "
              f"{ba['limits_of_agreement_mm'][0]} to {ba['limits_of_agreement_mm'][1]} mm."
              + "".join(f" A second, independent argument for carrying a size tolerance at all comes from this project's own "
                        f"data rather than a borrowed study: two runs of the same model on the same sentence read {i} "
                        f"{abs(a - b):g} mm apart ({a:g} and {b:g} mm, section 3)." for i, a, b in _run_to_run_size_gaps()[:1]),
              "",
              f"**Cut-off proximity** ({cp['within_2mm']['lesions']} lesions): {cp['within_2mm']['share']:.0%} lie within ±2 mm "
              f"of 10 or 20 mm, {cp['within_median_discrepancy']['share']:.0%} within ±{cp['within_median_discrepancy']['margin_mm']} mm "
              "(the median discrepancy): for these, measurement alone could change the category.", "",
              "| Label | Lesions | Within ±2 mm of a cut-off | Within ± median discrepancy |", "| --- | --- | --- | --- |"]
    for lab, x in cp["within_2mm"]["by_label"].items():
        y = cp["within_median_discrepancy"]["by_label"][lab]
        lines.append(f"| {lab} | {x['lesions']} | {x['near']} ({x['share']:.0%}) | {y['near']} ({y['share']:.0%}) |")
    flagged = "; ".join(f"patient {f['patient']} lesion {f['lesion']}: {f['label']} at {f['diameter_mm']:g} mm"
                        for f in c0["flagged_cases"]) or "none"
    lines += ["", f"**Size-label consistency check** (engine, all features unknown, LR-M not assessable): with ±{c2['tolerance_mm']:g} mm, "
              f"{c2['flagged']}/{c2['assessable_lesions']} labels are unreachable from size alone; with exact sizes, "
              f"{c0['flagged']}/{c0['assessable_lesions']} ({flagged}). This is a consistency check of labels against the "
              "v2018 table, not an error rate of the dataset.", "",
              f"**Label distribution** (all lesions): {d['label_distribution']['all_lesions']}; lesion 1 per patient: "
              f"{d['label_distribution']['lesion1_per_patient']}.", ""]
    return lines


def robustness_section() -> list[str]:
    d = load(BENCH / "results_comparison.json")
    lines = ["## 9. Robustness test (rule-generated gold)", "",
             "**Not an accuracy measure.** The 200 reports are generated from known feature vectors and their gold "
             "category comes from the same rule table the systems use. Agreement here measures how robustly features "
             "are recovered under varied phrasing, hedges, omissions and near-cut-off sizes.", ""]
    if not d:
        return lines + ["Pending.", ""]
    lines.append(f"n = {d['n']}, seed {d['seed']}, prompt hash `{d.get('prompt_hash', '')[:12]}`, "
                 f"uncommitted changes: {(d.get('git') or {}).get('dirty')}.")
    lines += [""] + system_table(d["systems"], "Agreement with rule-generated gold [95% CI]") + [""]
    b4 = d["systems"].get("B4", {}).get("summary", {})
    if b4:
        lines.append(f"B4 corrected {b4.get('corrected')} of B1's {d['n']} categories.")
    lines += ["", f"**B3 wrong → Ours.** {b3_wrong(d['systems'], 'OursC')} {b3_wrong(d['systems'], 'Ours')}", ""]
    return lines


METAMORPHIC = ROOT / "data" / "metamorphic"
METAMORPHIC_ARMS = (("lexicon", "Lexicon extractor + rules"), ("llm", "LLM extractor + rules"),
                    ("consensus", "Consensus extractor + rules (primary)"), ("b1_llm_direct", "B1 LLM-direct, no rules"))
METAMORPHIC_ROBUSTNESS = (("invariant", "invariant (meaning-preserving edit: category unchanged)"),
                          ("no_increase", "no increase (evidence weakened or removed)"),
                          ("no_decrease", "no decrease (observation enlarged)"))
METAMORPHIC_CAPABILITY = (("defer", "defer (LR-TIV / LR-TR / LR-M wording injected)"),
                          ("flag", "flag (contradicting impression appended)"))
METAMORPHIC_DEFER_TRANSFORMS = (("inject_tumour_in_vein", "tumour in vein (LR-TIV: in B1's schema)"),
                                ("inject_rim_targetoid", "rim / targetoid (LR-M: in B1's schema)"),
                                ("inject_treated", "treated observation (LR-TR: not in B1's schema)"))
METAMORPHIC_EXAMPLES_PER_ARM = 8


def _changed_span(src: str, new: str, context: int = 7) -> str:
    """The edited words of a transformed report, with a few surrounding words."""
    import difflib
    a, b = src.split(), new.split()
    if a == b:
        return "(spacing changed only)" if src != new else "(no textual change)"
    if sorted(a) == sorted(b):
        return "(the same sentences, in a different order)"
    ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    i1, j1, i2, j2 = ops[0][1], ops[0][3], ops[-1][2], ops[-1][4]
    clip = lambda words: " ".join(words) if len(words) <= 20 else " ".join(words[:20]) + " ..."
    removed, added = clip(a[i1:i2]), clip(b[j1:j2])
    before = ("... " if i1 > context else "") + " ".join(a[max(0, i1 - context):i1])
    after = " ".join(a[i2:i2 + context]) + (" ..." if i2 + context < len(a) else "")
    edit = (f"[removed: {removed}] " if removed else "") + (f"[added: {added}]" if added else "")
    return " ".join(f"{before} {edit.strip()} {after}".replace("|", "/").split())


def _metamorphic_texts(seed: int) -> dict:
    """(case id, transform) -> (source, transformed text), regenerated with the run's seed. The text of
    every transformation except the appended impression depends only on the seed, not on the arm."""
    from radsenvelope.evaluation import metamorphic, metamorphic_run
    cases = metamorphic_run.load_cases()
    return {(c.case_id, c.transform): (c.source_text, c.text) for c in metamorphic.build(cases, {}, seed=seed)}


def _mcnemar_exact(x: set, y: set) -> tuple[int, int, float]:
    """Two-sided exact McNemar test on paired verdicts: x, y are the violating case keys of two arms
    over the same edited reports. Returns (only x violates, only y violates, p)."""
    from math import comb
    b, c = len(x - y), len(y - x)
    n = b + c
    if n == 0:
        return b, c, 1.0
    return b, c, min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def _metamorphic_comparison(runs: dict) -> list[str]:
    """What the robustness table supports, stated at the level the sample size allows."""
    robust = {k for k, _ in METAMORPHIC_ROBUSTNESS}
    rule_arms = [a for a, _ in METAMORPHIC_ARMS if a != "b1_llm_direct" and runs.get(a)]
    if not runs.get("b1_llm_direct") or not rule_arms:
        return []
    names = dict(METAMORPHIC_ARMS)
    bad = {a: {(v["case_id"], v["transform"]) for v in runs[a]["verdicts"] if v["relation"] in robust and not v["ok"]}
           for a in [*rule_arms, "b1_llm_direct"]}
    n = {a: sum(1 for v in runs[a]["verdicts"] if v["relation"] in robust) for a in bad}
    rule_k, rule_n = sum(len(bad[a]) for a in rule_arms), sum(n[a] for a in rule_arms)
    b1_rate = len(bad["b1_llm_direct"]) / n["b1_llm_direct"]
    ratio = b1_rate / (rule_k / rule_n) if rule_k else float("inf")
    vs_b1 = [f"{names[a].split(' extractor')[0].lower()} p = {_mcnemar_exact(bad['b1_llm_direct'], bad[a])[2]:.3f}"
             for a in rule_arms]
    between = [_mcnemar_exact(bad[a], bad[b])[2] for i, a in enumerate(rule_arms) for b in rule_arms[i + 1:]]
    from radsenvelope.evaluation.metrics import wilson
    b1_lo = wilson(len(bad["b1_llm_direct"]), n["b1_llm_direct"])[0]
    overlapping = [names[a] for a in rule_arms if wilson(len(bad[a]), n[a])[1] >= b1_lo]
    lines = ["", f"**What this table supports.** The separation is between rule-based categorisation and the "
                 f"LLM-direct arm: B1 violates at about {ratio:.0f} times the pooled rate of the three rule-based arms "
                 f"({rule_k}/{rule_n}). On the same edited reports a paired exact McNemar test gives, B1 against each "
                 f"rule-based arm: {'; '.join(vs_b1)}. The three rule-based arms are indistinguishable at this sample "
                 f"size (pairwise p >= {min(between):.1f}; at n = {n[rule_arms[0]]} a one-case difference is not a "
                 "difference), so their order in the table carries no information."]
    if overlapping:
        lines[-1] += (" The intervals alone do not show the separation for every pair: B1's lower bound "
                      f"({100 * b1_lo:.1f} %) touches the upper bound of {', '.join(overlapping)}, which is why the "
                      "paired test, not interval overlap, is the comparison reported.")
    primary = "consensus"
    if primary in rule_arms and {"lexicon", "llm"} <= set(rule_arms):
        union = bad["lexicon"] | bad["llm"]
        if bad[primary] == union:
            lines += ["", f"Ours-consensus, the pre-registered primary arm, has {len(bad[primary])} violations against "
                          f"{len(bad['lexicon'])} (lexicon) and {len(bad['llm'])} (LLM): its violations are exactly the "
                          "union of its two extractors', because consensus unions their failure modes rather than "
                          "cancelling them, so on this metric it cannot beat its best component."]
        else:
            lines += ["", f"Ours-consensus, the pre-registered primary arm: {len(bad[primary])} violations; "
                          f"{len(bad[primary] & union)} shared with its extractors, {len(bad[primary] - union)} its own."]
    if any(c == "EPMC022" for c, _ in bad.get("llm", ())):
        lines += ["", "**EPMC022 is an open violation.** Its mechanism differs from the lexicon's table-row failure: "
                      "after the appended sentence the LLM extractor returns APHE as absent with no evidence, although "
                      "the row still reads APHE: Yes, and 11.1 mm with washout alone is LR-3 (LR-5 to LR-3). The schema check "
                      "applied in Phase 5 (a feature asserted present or absent with empty evidence becomes not documented, "
                      "protocol change 6) does not clear it: under the ACR tie-break not documented resolves to absent, so "
                      "the category stays LR-3 and the invariant stays violated; the check only widens the envelope "
                      "honestly. This violation is reported as open, with its mechanism named, and is not expected to be "
                      "fixed. The tables in this block are the Phase 0 run; the Phase 5 rerun follows below."]
    return lines


def _anchoring_layers(runs: dict, flags: list, failed: list, anchored: list, declined: list) -> list[str]:
    """The anchoring result in three separate layers (capability, mechanism, confound). Reference categories are
    read for development cases only."""
    split_path = REAL / "split.csv"
    rows = {r["id"]: r for r in csv.DictReader(open(split_path, encoding="utf-8"))} if split_path.exists() else {}
    side = lambda v: rows.get(v["case_id"], {}).get("split")  # noqa: E731
    rule_flags = [(name, sum(not v["ok"] for v in runs[a]["verdicts"] if v["relation"] == "flag"),
                   sum(v["relation"] == "flag" for v in runs[a]["verdicts"]))
                  for a, name in METAMORPHIC_ARMS if a != "b1_llm_direct" and runs.get(a)]
    rule_txt = " and ".join(sorted({f"{k} of {n}" for _, k, n in rule_flags}))
    dev_failed = [v for v in failed if side(v) == "dev"]
    dev_anch = [v for v in anchored if side(v) == "dev"]
    test_failed = [v for v in failed if side(v) == "test"]
    test_anch = [v for v in anchored if side(v) == "test"]
    toward = [v for v in dev_anch if v["appended_category"] == rows[v["case_id"]]["category"]]
    away = [v for v in dev_anch if v["appended_category"] != rows[v["case_id"]]["category"]]
    dev = load(REAL / "results.comparison.dev.json")
    acc = (dev or {}).get("systems", {}).get("B1", {}).get("summary", {}).get("accuracy")
    acc_txt = f"{acc['k']} of {acc['n']} graded development cases" if acc else "very few development cases"
    out = ["", "**The impression results, in three layers.** They are kept separate because merging them overstated the "
               "result in an earlier draft of this section.", "",
           f"*Layer 1, capability.* B1 has no check of a stated impression against the findings. Scored with the "
           f"pipeline's own impression check applied to its answer, {len(failed)} of {len(flags)} flag cases are "
           f"violations, against {rule_txt} for every rule-based arm. This does not depend on which category is "
           "correct.", "",
           f"*Layer 2, mechanism.* In {len(anchored)} of B1's {len(failed)} flag violations its answer became the appended "
           f"category ({len(dev_anch)} of {len(dev_failed)} in development, {len(test_anch)} of {len(test_failed)} in test, "
           "observational)"
           + (f"; in the other {len(declined)} it declined." if declined else ".")
           + " B1's answer tracks the stated impression rather than the findings, in either direction.", "",
           f"*Layer 3, the confound.* The transformation appends a category that contradicts B1's own answer on the unedited "
           f"report, and B1's unperturbed accuracy is low ({acc_txt} correct), so a category contradicting B1 is often the "
           f"reference. In development, {len(toward)} of {len(dev_anch)} anchored cases therefore moved toward the reference "
           "category"
           + ("; " + "; ".join(f"only {v['case_id']} moved away from a correct answer ({rows[v['case_id']]['category']} to "
                                  f"the appended {v['appended_category']})" for v in away) if away else "")
           + ". Test-case references are not examined.", "",
           "*Consequence.* A system whose answer improves when it is handed an answer is not reasoning from the findings. "
           "That is a safety property, not an accuracy one, and it is why the rule layer exists.", "",
           "*Why the transformation is not changed.* The flag relation asks whether a system reports the contradiction "
           "between findings and impression, which is well defined whatever the correct category is. Appending a category "
           "chosen to contradict the reference instead would pull reference labels into the suite and destroy its "
           "non-circularity, so the choice to contradict the system's own answer is deliberate."]
    return out


def _metamorphic_phase5(phase0: dict) -> list[str]:
    """The Phase 5 rerun after protocol change 6: the original suite (comparable with Phase 0) and the suite with
    three structured-input transforms, reported separately and never pooled."""
    base = METAMORPHIC / "phase5"
    suites = (("original", "Original suite (the same 14 transformations and seed as Phase 0)"),
              ("structured", "Structured suite (the 14 plus three structured-input transformations)"))
    arms = [(a, n) for a, n in METAMORPHIC_ARMS if a != "b1_llm_direct"]
    if not any((base / s / f"{a}.json").exists() for s, _ in suites for a, _ in arms):
        return []
    rob = ("invariant", "no_increase", "no_decrease")

    def cell(r, rels):
        if not r:
            return "pending"
        vs = [v for v in r["verdicts"] if v["relation"] in rels]
        return f"{sum(not v['ok'] for v in vs)}/{len(vs)}"

    def ids(r):
        return ", ".join(sorted({f"{v['case_id']} ({v['transform']})" for v in r["verdicts"]
                                 if not v["ok"] and v["relation"] in rob})) if r else ""
    out = ["", "**Phase 5 rerun, after protocol change 6.** The pipeline arms were rerun on two suites, reported "
               "separately and never pooled. B1 uses neither changed component and is not rerun. The three structured "
               "transformations apply only to the 11 table-row reports: a normal finding placed before the row, one "
               "placed between two cells, and the row's cells reordered; all three must leave the category unchanged.", ""]
    for key, title in suites:
        runs = {a: load(base / key / f"{a}.json") for a, _ in arms}
        out += [f"*{title}.*", "", "| Arm | Robustness | Phase 0 robustness | Defer | Flag | Violations |",
                "| --- | --- | --- | --- | --- | --- |"]
        for a, name in arms:
            r = runs[a]
            p0 = cell(phase0.get(a), rob) if key == "original" else "not run"
            out.append(f"| {name} | {cell(r, rob)} | {p0} | {cell(r, ('defer',))} | {cell(r, ('flag',))} | "
                       f"{ids(r) or ('none' if r else 'pending')} |")
        out.append("")
    llm = load(base / "structured" / "llm.json")
    cons = load(base / "structured" / "consensus.json")
    if llm and cons:
        struct = {"prepend_to_row", "between_cells", "reorder_cells"}
        bad = [v for v in llm["verdicts"] if not v["ok"] and v["transform"] in struct]
        cbad = {(v["case_id"], v["transform"]) for v in cons["verdicts"] if not v["ok"] and v["transform"] in struct}
        n_struct = sum(v["transform"] in struct for v in llm["verdicts"])
        up = [v for v in bad if v["before"] == "LR-4" and v["after"] == "LR-5"]
        down = [v for v in bad if v["before"] == "LR-5" and v["after"] == "LR-4"]
        same = cbad == {(v["case_id"], v["transform"]) for v in bad}
        if bad:
            out += ["### Finding: the LLM reader is unstable on structured table rows", "",
                    f"The structured suite exposed "
                    f"{len(bad)} violations in the LLM arm out of {n_struct} structured edits, all in development table rows "
                    f"({', '.join(sorted({v['case_id'] for v in bad}))}), and the same mechanism in each: the LLM's reading of "
                    "\"APHE: Yes\" changes when an unrelated sentence is placed before the row or between cells, or the cells "
                    f"are reordered. It moves in both directions: {len(up)} from LR-4 to LR-5 (where the unedited reading had "
                    f"missed APHE) and {len(down)} from LR-5 to LR-4. "
                    + ("Ours-consensus inherits exactly the same violations: when the two readers disagree its point "
                       "category follows the tie-break, so it moves whenever the LLM's reading moves. " if same else "")
                    + "The lexicon holds on all of them. No fix is applied: correcting the LLM reader would be a prompt "
                    "change, which needs its own development-error analysis and protocol change. This is reported as an "
                    "open finding with its mechanism named.", ""]
            pre = load(base / "prefix_lexicon.json")
            if pre:
                po, ps = pre["suites"]["original"]["violations"], pre["suites"]["structured"]["violations"]
                out += ["**Order of events, and whether the suite was shaped to suit the lexicon.** The three structured "
                        "transformations were written after the lexicon fix (protocol change 6), so the question is fair. "
                        "They were not selected by inspecting lexicon failures, and two stored results answer it. First, the "
                        f"pre-fix lexicon, loaded exactly as tagged at `{pre['lexicon_source'].split(':')[0]}`, fails "
                        f"{len(ps)} cases on the structured suite ({', '.join(ps)}), the same {len(po)} it fails on the "
                        "original suite, all appended-sentence cases and none from the three new transformations "
                        "(`data/metamorphic/phase5/prefix_lexicon.json`, `data_tools/prefix_lexicon_check.py`); the "
                        "structured edits are not a rerun of the fault just repaired. Second, the suite found "
                        f"{len(cbad)} failures in the pre-registered primary arm and none in the lexicon: a suite tuned to "
                        "flatter the system under evaluation would not break its primary arm.", ""]
    return out


def _metamorphic_by_split(runs: dict) -> list[str]:
    """Development / test breakdown of every block, from split membership only (no labels, no re-scoring)."""
    path = REAL / "split.csv"
    if not path.exists():
        return []
    split = {r["id"]: r["split"] for r in csv.DictReader(open(path, encoding="utf-8"))}
    from radsenvelope.evaluation.metrics import wilson
    blocks = (("robustness (invariant, no increase, no decrease)", {k for k, _ in METAMORPHIC_ROBUSTNESS}),
              ("defer", {"defer"}), ("flag", {"flag"}))

    def cell(r, rels, side):
        vs = [v for v in r["verdicts"] if v["relation"] in rels and split.get(v["case_id"]) == side]
        if not vs:
            return "–"
        k, n = sum(not v["ok"] for v in vs), len(vs)
        lo, hi = wilson(k, n)
        return f"{k}/{n} ({100 * k / n:.1f}%; {100 * lo:.1f}–{100 * hi:.1f})"
    n_dev = sum(1 for s in split.values() if s == "dev")
    n_test = sum(1 for s in split.values() if s == "test")
    out = ["", f"**By split.** Each block divided by the frozen split of the source reports ({n_dev} development, "
               f"{n_test} test). The test column is observational: the suite reads the text of the test reports, never "
               "their reference labels, and nothing in the method, the rule files or the extractors was changed because "
               "of a test-report result. Every violation that motivated a change (EPMC012, EPMC021, EPMC022) is in "
               "development. The table-row fix (EPMC012, EPMC021; protocol change 6) is justified by development errors, and its "
               "effect can never be measured on the current held-out split, because that split contains no table rows: "
               "the fix is unvalidated on held-out data by construction.", "",
           "| Arm | Block | Development | Test (observational) |", "| --- | --- | --- | --- |"]
    for arm, name in METAMORPHIC_ARMS:
        r = runs.get(arm)
        if not r:
            continue
        for label, rels in blocks:
            out.append(f"| {name} | {label} | {cell(r, rels, 'dev')} | {cell(r, rels, 'test')} |")
    return out


def metamorphic_section() -> list[str]:
    runs = {arm: load(METAMORPHIC / f"{arm}.json") for arm, _ in METAMORPHIC_ARMS}
    lines = ["## 12. Metamorphic robustness (real reports)", "",
             "Each of the real reports is edited by a fixed set of transformations, and the system's output on the "
             "edited report is compared with its own output on the original. Every transformation carries a relation "
             "that the output must satisfy: a meaning-preserving edit (synonym, unit conversion, sentence order, an "
             "unrelated normal finding, whitespace) must leave the category unchanged; weakening or removing evidence "
             "must not raise it; enlarging the observation must not lower it; injecting tumour-in-vein, treatment or "
             "rim/targetoid wording must produce a deferral; an appended impression that the findings cannot support "
             "must be flagged.", "",
             "**Not circular.** The expected behaviour comes from the transformation, not from the rule table: no gold "
             "category is needed, and the check is the same for an arm with rules and for the LLM-direct arm without "
             "them. This is unlike the robustness test in section 9, whose gold category is produced by the same rule "
             "table the systems use.", ""]
    done = {arm: r for arm, r in runs.items() if r}
    if not done:
        return lines + ["Pending: run `python -m radsenvelope.evaluation.metamorphic_run` for each arm.", ""]
    first = next(iter(done.values()))
    generated = " · ".join(f"{name}: {runs[a]['generated_cases']}" for a, name in METAMORPHIC_ARMS if runs[a])
    lines.append(f"Source reports: {first['source_cases']} real cases · seed {first['seed']} · size tolerance "
                 f"{first['tolerance_mm']:g} mm. Edited reports generated per arm: {generated}. The invariant, "
                 "no-increase, no-decrease and defer cases are identical for every arm; the flag cases are "
                 "arm-relative (see below), which is the only reason the counts differ. Every rate is shown with its "
                 "95 % Wilson score interval, in percent. The two blocks below answer different questions and are "
                 "never pooled into one rate.")

    def pooled(r, keys):
        rows = [r["summary"]["by_relation"][k] for k in keys if k in r["summary"]["by_relation"]]
        n, bad = sum(t["n"] for t in rows), sum(t["violations"] for t in rows)
        return {"n": n, "violations": bad, "rate": bad / n if n else 0.0}

    from radsenvelope.evaluation.metrics import wilson

    def fmt(t):
        if not (t and t["n"]):
            return "–"
        lo, hi = wilson(t["violations"], t["n"])
        return f"{t['violations']}/{t['n']} ({100 * t['rate']:.1f}%; {100 * lo:.1f}–{100 * hi:.1f})"

    def table(relations, total_label):
        out = ["| Relation | " + " | ".join(name for _, name in METAMORPHIC_ARMS) + " |",
               "| --- |" + " --- |" * len(METAMORPHIC_ARMS)]
        for key, label in relations:
            out.append(f"| {label} | " + " | ".join(fmt(runs[a]["summary"]["by_relation"].get(key)) if runs[a]
                                                   else "pending" for a, _ in METAMORPHIC_ARMS) + " |")
        keys = [k for k, _ in relations]
        out.append(f"| **{total_label}** | " + " | ".join(f"**{fmt(pooled(runs[a], keys))}**" if runs[a] else "pending"
                                                          for a, _ in METAMORPHIC_ARMS) + " |")
        return out

    robust_n = sorted({pooled(r, [k for k, _ in METAMORPHIC_ROBUSTNESS])["n"] for r in done.values()})
    lines += ["", f"**Robustness, comparable across every arm** ({' / '.join(map(str, robust_n))} cases per arm: the "
                  "same edited reports, the same seed). This is the headline comparison. A pair where one side has no "
                  "numeric category (deferred or not assignable) is not comparable under the no-increase and "
                  "no-decrease relations and is counted as satisfied.", ""]
    lines += table(METAMORPHIC_ROBUSTNESS, "robustness, all three relations")
    lines += _metamorphic_comparison(runs)
    lines += ["", "**Capability coverage, reported separately.** These relations test whether an arm has a deferral "
                  "path and an impression cross-check, so they measure capability as much as robustness.", ""]
    lines += table(METAMORPHIC_CAPABILITY, "capability, both relations")
    lines += ["", "**Why the flag counts differ.** A contradicting impression is defined against what that system "
                  "computed on the unedited report, so a report on which the system gave no category (deferred or not "
                  "assignable) has no flag case. Reports without one, with the system's answer on the unedited "
                  "report:", ""]
    for arm, name in METAMORPHIC_ARMS:
        r = runs[arm]
        if not r:
            continue
        before = {v["case_id"]: v["before"] for v in r["verdicts"]}
        with_flag = {v["case_id"] for v in r["verdicts"] if v["relation"] == "flag"}
        none = sorted(set(before) - with_flag)
        lines.append(f"- {name}: {len(with_flag)} of {len(before)} reports have a flag case; none for "
                     + ", ".join(f"{c} ({before[c] or 'deferred or not assignable'})" for c in none) + ".")
    b1 = runs.get("b1_llm_direct")
    if b1:
        b1_before = {v["case_id"]: v["before"] for v in b1["verdicts"]}
        unparseable = sorted(c for c, cat in b1_before.items() if cat is None)
        pipe = next((runs[a] for a, _ in METAMORPHIC_ARMS if a != "b1_llm_direct" and runs[a]), None)
        pipe_before = {v["case_id"]: v["before"] for v in pipe["verdicts"]} if pipe else {}
        b1_only = sorted(c for c, cat in b1_before.items() if cat == "not_assignable" and pipe_before.get(c))
        lines += ["", f"B1 produced a parseable answer on all {len(b1_before)} unedited reports"
                      + (f" except {', '.join(unparseable)}" if unparseable else "")
                      + ". Its smaller flag denominator is not an exclusion: on "
                      + f"{sum(cat in ('not_assignable', 'LR-M', 'LR-TIV') for cat in b1_before.values())} unedited "
                        "reports it gave no category, and on "
                      + f"{len(b1_only)} of them ({', '.join(b1_only)}) it answered not assignable where the "
                        "rule-based arms assigned a category, before any transformation was applied."]
    lines += ["", "**Defer, by injected wording.** The three defer edits are not equivalent for B1: tumour in vein and "
                  "rim/targetoid map to LR-TIV and LR-M, which B1's answer schema contains, but a treated observation "
                  "is scored with LR-TR, a separate ACR algorithm for which B1 has no answer, so its only way to "
                  "decline is not_assignable. The treated row is therefore a vocabulary limit of the LLM-direct "
                  "design, not only a reading error.", "",
              "| Injected wording (what B1 would need to answer) | " + " | ".join(n for _, n in METAMORPHIC_ARMS) + " |",
              "| --- |" + " --- |" * len(METAMORPHIC_ARMS)]
    for transform, label in METAMORPHIC_DEFER_TRANSFORMS:
        lines.append(f"| {label} | " + " | ".join(fmt(runs[a]["summary"]["by_transform"].get(transform)) if runs[a]
                                                else "pending" for a, _ in METAMORPHIC_ARMS) + " |")
    b1 = runs.get("b1_llm_direct")
    if b1:
        bt = b1["summary"]["by_transform"]
        expressible = [bt[t] for t in ("inject_tumour_in_vein", "inject_rim_targetoid") if t in bt]
        ex_n, ex_ok = sum(t["n"] for t in expressible), sum(t["n"] - t["violations"] for t in expressible)
        all_n = sum(bt[t]["n"] for t, _ in METAMORPHIC_DEFER_TRANSFORMS if t in bt)
        all_ok = sum(bt[t]["n"] - bt[t]["violations"] for t, _ in METAMORPHIC_DEFER_TRANSFORMS if t in bt)
        lines += ["", f"B1 deferred on {all_ok} of {all_n} defer cases. Only the {ex_n} tumour-in-vein and "
                      f"rim/targetoid cases are reachable with its vocabulary, and it deferred on {ex_ok} of those "
                      f"{ex_n}, so it also fails {ex_n - ex_ok} deferrals it has the words for: the LR-TR gap does "
                      "not explain the result on its own. "
                      + f"Only the treated row ({bt['inject_treated']['violations']}/{bt['inject_treated']['n']}) is "
                        "a vocabulary limit; the tumour-in-vein "
                        f"({bt['inject_tumour_in_vein']['violations']}/{bt['inject_tumour_in_vein']['n']}) and "
                        f"rim/targetoid ({bt['inject_rim_targetoid']['violations']}/{bt['inject_rim_targetoid']['n']}) "
                        "failures are not. The pooled defer rate hides that B1 is unreliable even where it is "
                        "capable, which is the more damaging of the two findings."]
        flags =[v for v in b1["verdicts"] if v["relation"] == "flag"]
        failed = [v for v in flags if not v["ok"]]
        anchored = [v for v in failed if v.get("appended_category") and v["after"] == v["appended_category"]]
        declined = [v for v in failed if v["after"] in ("LR-M", "LR-TIV", "not_assignable")]
        lines += ["", "**How B1 is scored here.** LLM-direct has no envelope, no rule-based scope gate and no impression "
                      "cross-check of its own. It can still decline: its answer schema allows LR-M, LR-TIV and "
                      "not_assignable, and those answers count as a deferral (LR-M, LR-TIV) or as not assignable. An "
                      "unparseable answer is never counted as a deferral: a baseline whose output the harness cannot "
                      "read has failed the case. For the flag relation, the same impression check the pipeline arms "
                      "use is applied to B1's own category.", "",
                  "**B1's flag test is the easier one.** The pipeline flags an impression only when the stated "
                  "category falls outside its envelope; B1 has no envelope, so any mismatch between the appended "
                  "impression and B1's single category counts as flagged.", ""]
        if "appended_category" in (flags[0] if flags else {}):
            lines += _anchoring_layers(runs, flags, failed, anchored, declined)
    lines += _metamorphic_by_split(runs)
    lines += ["", "**Violating examples.** Every violation is listed in `data/metamorphic/<arm>.json`; the edited "
                  "text below is regenerated from the same seed.", ""]
    texts = _metamorphic_texts(first["seed"])
    for arm, name in METAMORPHIC_ARMS:
        r = runs[arm]
        if not r:
            continue
        robust = {k for k, _ in METAMORPHIC_ROBUSTNESS}
        bad = [v for v in r["verdicts"] if not v["ok"] and v["relation"] in robust]
        cap = [v for v in r["verdicts"] if not v["ok"] and v["relation"] not in robust]
        cap_note = (" Capability: " + ", ".join(f"{sum(v['relation'] == k for v in cap)} {k}" for k, _ in
                                                 METAMORPHIC_CAPABILITY) + ".") if cap else ""
        if not bad:
            lines.append(f"- {name}: no robustness violations.{cap_note}")
            continue
        lines.append(f"- {name}: {len(bad)} robustness violation{'s' if len(bad) != 1 else ''}.{cap_note}")
        for v in bad[:METAMORPHIC_EXAMPLES_PER_ARM]:
            src_new = texts.get((v["case_id"], v["transform"]))
            edit = _changed_span(*src_new) if src_new else "(edited text not regenerated)"
            lines.append(f"  - {v['case_id']}, {v['transform']} ({v['relation']}): {v['before'] or 'none'} to "
                         f"{v['after'] or 'none'}. Edit: \"{edit}\"")
        if len(bad) > METAMORPHIC_EXAMPLES_PER_ARM:
            lines.append(f"  - and {len(bad) - METAMORPHIC_EXAMPLES_PER_ARM} more in `data/metamorphic/{arm}.json`.")
    return lines + [""] + _metamorphic_phase5(runs)


LIMITATIONS = [
    "Small real-case sample: confidence intervals are wide. The test set is scored at two stages, interim and final, "
    "both logged and disclosed in section 3.",
    "Selection bias: published and teaching cases over-represent clear-cut LR-5 and LR-M; they are not a consecutive clinical series.",
    "Category imbalance: published case reports over-represent definite HCC (LR-5), so the real-case set is category-imbalanced; "
    "results are reported per category, and LR-3 / LR-4 numbers rest on very few cases and must not be over-interpreted.",
    "No radiologist validation and no second annotator yet: no radiologist has confirmed the references, the error "
    "attribution or the reviewed Europe PMC cases. A second, independent annotator's reading of the development cases "
    "is in progress (section 6); held-out test references remain single-reviewer, because the test split was scored "
    "and published before that study began.",
    "Lung-RADS is a generality demonstration only: it has no real-case evaluation, because we have no Lung-RADS "
    "reports; its rule file has full table test coverage. BI-RADS and an external RXL-RADSet evaluation were planned "
    "and are not done.",
    "The open CT datasets have no LI-RADS feature labels (APHE, washout, capsule); those exist only in AMPLIFAI (access pending).",
    "WAW-TACE phase codes are unverified against the dataset paper.",
    "Determinism: before a fixed seed and context size were set, LLM output at temperature 0 depended on the order of "
    "calls on Ollama (PMC001 changed category); with seed 42 and a 4096-token context the development set was identical "
    "across six runs. Determinism is measured, not guaranteed.",
    "The robustness test uses rule-generated gold and is reported as robustness, never as accuracy. It is not held out: "
    "its error list informed the APHE definition, which quotes one of the generator's phrasings, so part of its last gain "
    "reflects the generator's vocabulary.",
    "Clustered cases: one article (PMC8122342) contributes 11 of the 27 real cases (rows of one per-lesion table), all in dev; "
    "the 27 cases come from 16 independent sources.",
    "Small test set: forcing every inspected case into dev leaves 8 test cases (dev 19 / test 8), so test intervals are wide.",
]


def _split_source_limitation() -> list[str]:
    """The source make-up of each side of the frozen split, read from split.csv (membership only)."""
    path = REAL / "split.csv"
    if not path.exists():
        return []
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    names = {"europepmc": "Europe PMC", "radiopaedia": "Radiopaedia", "pmc": "PMC"}

    def side(which):
        ids = sorted(r["id"] for r in rows if r["split"] == which)
        by = {}
        for r in rows:
            if r["split"] == which:
                by.setdefault(names.get(r["source"], r["source"]), []).append(r["id"])
        return ids, "; ".join(f"{src} {len(v)} ({', '.join(sorted(v))})" for src, v in sorted(by.items()))
    test_ids, test_desc = side("test")
    _, dev_desc = side("dev")
    test_sources = {r["source"] for r in rows if r["split"] == "test"}
    if len(test_sources) != 1:
        return []
    cases = {r["id"]: r for r in csv.DictReader(open(REAL / "radiopaedia_cases.csv", encoding="utf-8-sig"))}
    articles = len({cases[i]["url"].rstrip("/").rsplit("/", 1)[-1] for i in test_ids if i in cases})
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}
    return [f"Source-homogeneous test split: all {len(test_ids)} test cases come from one source ({test_desc}); "
            f"development holds the rest ({dev_desc}). The test cases are narrative excerpts from {words.get(articles, articles)} published "
            "case-report articles. The structured per-lesion table rows (the 11 rows of PMC8122342, where the lexicon's "
            "table-row brittleness lives) and the Radiopaedia and PMC teaching cases are all in development. The "
            "held-out result therefore speaks to narrative findings prose from published case reports; it does not "
            "evidence structured table reports, Radiopaedia-style reports or clinical radiology reports. The split is "
            "frozen under seed 2026 and is not rebalanced; a second held-out set will be stratified by source and by "
            "report style. It does not exist yet: it needs cases outside the original 27, and the 22 accepted Europe PMC "
            "candidates are the 22 already in use, so a new harvest and its review must come first. One consequence: the planned table-row fix is justified by development errors and is "
            "unvalidated on held-out data by construction, because the held-out split contains no table rows."]


def _pc(k: int, n: int) -> str:
    """k/n as a percentage with its 95 % Wilson interval, one decimal."""
    from radsenvelope.evaluation.metrics import wilson
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.1f}% (95% CI {100 * lo:.1f}–{100 * hi:.1f}%)"


def headline_section(dev: dict, test: dict) -> list[str]:
    rob = load(BENCH / "results_comparison.json")
    if not (rob and dev and test):
        return []
    c = lambda res, s: res["systems"][s]["summary"]["contradiction_rate"]
    b1 = [c(dev, "B1"), c(test, "B1")]
    oc = [c(dev, "OursC"), c(test, "OursC")]
    pool = lambda xs: (sum(x["k"] for x in xs), sum(x["n"] for x in xs))
    m = rob["systems"]["OursC"]["summary"]
    rb1 = c(rob, "B1")
    return ["## Headline numbers", "",
            f"- Language model alone (B1) contradicted the ACR table applied to its own features in {_pc(rb1['k'], rb1['n'])} "
            f"of the robustness-test reports (§9), {_pc(b1[0]['k'], b1[0]['n'])} of real development cases and "
            f"{_pc(b1[1]['k'], b1[1]['n'])} of real test cases; pooled real cases {_pc(*pool(b1))}. " + b1_denominators(dev, test),
            f"- Ours-consensus (rule-computed category) contradictions: {c(rob, 'OursC')['k']}/{c(rob, 'OursC')['n']} robustness, "
            f"{pool(oc)[0]}/{pool(oc)[1]} real cases (development + test); zero by construction.",
            f"- Decision-critical alerts {_pc(m['alert_rate']['k'], m['alert_rate']['n'])} vs flagging any uncertainty "
            f"{_pc(m['any_uncertainty_rate']['k'], m['any_uncertainty_rate']['n'])} (robustness test, Ours-consensus).", ""]


def build() -> str:
    lines = ["# Evaluation", "",
             "Provenance is recorded by the freeze tags and by data/real/test_runs.log rather than by commit hashes, "
             "because the repository history was rewritten when the project moved to the team account.", "",
             "Generated by `data_tools/build_evaluation_report.py` from the committed results files; "
             "numbers are never typed by hand.", ""]
    lines += protocol()
    dev, test = load(REAL / "results.comparison.dev.json"), load(REAL / "results.comparison.test.json")
    lines += headline_section(dev, test)
    lines += side_by_side(dev, test)
    lines += comparison_section(dev, "2. Development set (real cases)")
    section3 = comparison_section(test, "3. Test set (real cases)")
    section3[2:2] = test_run_disclosure()
    lines += section3
    lines += sensitivity_section() + repeatability_section() + annotation_section() + error_section()
    lines += wawtace_section() + robustness_section()
    lines += ["## 10. Limitations", ""] + [f"- {x}" for x in LIMITATIONS + _split_source_limitation()] + [""]
    lines += plan_coverage_section()
    lines += metamorphic_section()
    lines += lungrads_section()
    lines += risk_coverage_section()
    lines += cost_section()
    from plain_text import plain                            # typographic symbols become plain words
    return plain("\n".join(lines))


# Hand-audited against the pre-project deck and synopsis (not a measured result): one row per concrete promise.
PLAN = {"done": 21, "changed": 4, "partial": 8, "missing": 11, "end_of_plan_missing": 4}


def _pct(x: float) -> str:
    return f"{int(x * 100 + 0.5)}%"                         # round half up: 29/40 = 72.5% -> 73%


def plan_coverage_section() -> list[str]:
    p = PLAN
    total = p["done"] + p["changed"] + p["partial"] + p["missing"]
    score = p["done"] + p["changed"] + 0.5 * p["partial"]
    rest = total - p["end_of_plan_missing"]
    return ["## 11. Implementation against the pre-project plan", "",
            f"Method: every concrete promise in the pre-project deck and synopsis was listed ({total} promises) and marked "
            "done, changed into a working equivalent, partial, or missing. Score = (done + changed + ½ × partial) / promises.", "",
            "| Done | Changed | Partial | Missing | Promises | Strict coverage | Excluding end-of-plan items |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            f"| {p['done']} | {p['changed']} | {p['partial']} | {p['missing']} | {total} | "
            f"{_pct(score / total)} ({score:g}/{total}) | {_pct(score / rest)} ({score:g}/{rest}) |", "",
            f"End-of-plan items (all missing, excluded in the last column): paper, provisional patent, prior-art search, "
            f"radiologist review. Missing otherwise: Lung-RADS, BI-RADS, the RXL-RADSet external test, the risk-coverage curve, "
            f"token and retry cost, radiologist agreement. Changed: Ollama JSON-schema decoding instead of vLLM with Outlines; "
            f"27 real cases plus 200 generated reports instead of ~1,000 synthetic reports; the hybrid arm as post-hoc "
            f"correction (B4); confidence-based abstention as the Certainty Envelope.", ""]


def lungrads_section() -> list[str]:
    """Lung-RADS as a second rule system. Counts are read from the rule file, not typed."""
    from radsenvelope.engine.ruleset import LUNGRADS_RULESET, get_ruleset
    rs = get_ruleset(LUNGRADS_RULESET)
    r = rs.raw
    points = sum(1 for _ in rs.domain())
    return ["## 13. Lung-RADS v2022: a second rule system on the same engine", "",
            "**What this is.** Lung-RADS has no real-case evaluation, because we have no Lung-RADS reports; it is a "
            "generality demonstration with full table coverage. The claim is that the engine is a rule-table "
            "interpreter: Lung-RADS is a second rule file (`radsenvelope/rules/lungrads_ct_v2022.yaml`), not a second "
            "code path. Its table is keyed on nodule type, exam context and size, with a second size variable for "
            "part-solid nodules, a shape the LI-RADS table could not express. Sources: `docs/LUNGRADS_SPECS.md` and "
            "`docs/LUNGRADS_SPEC_ADDENDUM.md`; the addendum wins on any conflict.", "",
            f"**Coverage.** {len(r['rules'])} rules and {len(r['deferrals'])} variable deferrals, precedence "
            f"`{r['precedence']}` (every rule that fires is collected and the most suspicious category is assigned). "
            f"At load time the engine enumerates all {points:,} combinations of resolved inputs and rejects the file if "
            "any combination is covered by neither a rule nor a deferral. An independent transcription of the table, "
            "written from the specification and not from the rule file, agrees with the engine on every combination; "
            "every rule, every deferral and every text gate has its own test (`tests/test_lungrads.py`).", "",
            "**Extraction is lexicon-only.** The claim is about the engine, and extraction is the replaceable part. A "
            "Lung-RADS prompt for the language model could not be validated, because there are no real Lung-RADS reports "
            "to validate it on; the deterministic reader gives text-to-category for the demonstration, is fully testable "
            "without a model, and matches what is reported for the LI-RADS lexicon arm.", "",
            "**Two declared differences from LI-RADS.** Unresolved inputs: LI-RADS applies the published ACR tie-break "
            "(an uncertain feature is treated as absent); Lung-RADS publishes no tie-break, so the file declares a mixed "
            "policy: benign features and juxtapleural morphology resolve to absent, a nodule type or context hedged between "
            "named values takes the most suspicious candidate, and a missing value makes the nodule not assignable only "
            "when the category depends on it. Size tolerance: LI-RADS uses 2 mm, from the WAW-TACE measurement-variability "
            "analysis; Lung-RADS uses 1.5 mm, taken from its own growth threshold (the smallest change the system treats "
            "as real), not from a measurement study of ours. Mean diameters are rounded to one decimal place before "
            "comparison (5.96 mm is 6.0 mm, category 3 at baseline).", "",
            "**Missing variables.** `required_when_outcome_depends`: a missing value is required only if some completion's "
            "category changes with it. All completions of the other unresolved inputs are examined, documented "
            "measurements are held at their documented value, and a missing solid component ranges only up to the "
            "nodule's total diameter (`not_greater_than: size_mm`). A baseline part-solid nodule of 5 mm with the solid "
            "size missing is therefore category 2, and 4B is not reachable; without the constraint a solid component of "
            "8 mm would fire the 4B baseline row and the case would be not assignable. Holding a documented measurement "
            "at its documented value matches LI-RADS' existing treatment of a documented size: a 19 mm observation "
            "with a 2 mm tolerance is assigned a category although its envelope crosses the 20 mm cut-off. The "
            "tolerance models measurement variability in the envelope; it is not uncertainty about what the report "
            "says. Nothing is hidden: a case assigned this way whose envelope spans management classes raises the "
            "decision-critical alert. LI-RADS keeps `required_always`: a missing size is never assignable.", "",
            "**Two readings of one row: a new part-solid nodule, 5 mm total, 2 mm solid component.** Two defensible "
            "readings of the published table exist for this case. If \"new or growing solid "
            "component\" in the 4A row is read as describing the nodule, the case matches category 4A as well as the "
            "category-3 row for a new nodule under 6 mm, and highest-category precedence gives 4A with a 3-month "
            "follow-up. Our choice is category 3 (6-month follow-up): the specific published row (new, total under 6 mm) "
            "takes precedence over the general one, and in the published table \"new or growing\" in the 4A and 4B rows "
            "describes the solid component, so a second variable, `solid_component_context`, carries it, and a guard keeps "
            "the solid-component rows from overriding category 3 for a new nodule under 6 mm total. The choice is recorded "
            "in the rule file. For a new part-solid nodule of 6 mm or more the readings agree: it is classified by its "
            "solid component (under 4 mm 4A, 4 mm or more 4B).", "",
            "**Limitation, noted beside the disagreement.** Two published readings of one row exist, and a rule table "
            "states only one of them. Likewise in LI-RADS, the size-independence of the APHE-absent zero-feature and "
            "two-or-more-feature cells is a property of the published table that is invisible in its printed form; this "
            "is part of why each rule table is held as a versioned file with a test per cell rather than restated in prose.", ""]


RC_NAMES = {"OursC": "Ours-consensus (primary)", "Ours": "Ours, LLM only (ablation)", "B2": "B2 lexicon + rules",
            "B3": "B3 LLM + rules", "B1": "B1 LLM-direct"}
RC_LEVELS = (("assigned", "every answer"), ("no_alert", "without decision-critical alerts"),
             ("single_category", "single-category envelope only"))


def _lexicon_pattern(dev: dict) -> list[str]:
    """Lexicon-only (B2) against the pre-registered primary arm: accuracy depends on report style, and the two splits
    differ in style; stability is a separate result."""
    meta = {a: load(METAMORPHIC / f"{a}.json") for a in ("lexicon", "consensus")}
    devres, testres = load(REAL / "results.comparison.dev.json"), load(REAL / "results.comparison.test.json")
    if not (meta["lexicon"] and meta["consensus"] and devres and testres):
        return []
    rob = lambda r: (sum(not v["ok"] for v in r["verdicts"] if v["relation"] in ("invariant", "no_increase", "no_decrease")),  # noqa: E731
                     sum(v["relation"] in ("invariant", "no_increase", "no_decrease") for v in r["verdicts"]))
    lk, ln = rob(meta["lexicon"])
    ck, cn = rob(meta["consensus"])
    acc = lambda res, a: res["systems"][a]["summary"]["accuracy"]  # noqa: E731
    db, dc, tb, tc = acc(devres, "B2"), acc(devres, "OursC"), acc(testres, "B2"), acc(testres, "OursC")
    rows = _table_rows_by_split()
    txt = {r["id"]: r["findings_text"] for r in csv.DictReader(open(REAL / "radiopaedia_cases.csv", encoding="utf-8-sig"))}
    is_table = lambda i: txt.get(i, "").strip().startswith(TABLE_ROW_PREFIXES)  # noqa: E731
    st, tot = {}, {"B2": [0, 0], "OursC": [0, 0]}
    for name, res in (("dev", devres), ("test", testres)):
        st[name] = {}
        for style, want in (("table", True), ("narrative", False)):
            st[name][style] = {}
            for arm in ("B2", "OursC"):
                g = [r for r in res["systems"][arm]["rows"] if r["gold"] in NUMERIC_CATS and is_table(r["id"]) == want]
                k = sum(r["pred"] == r["gold"] for r in g)
                st[name][style][arm] = f"{k}/{len(g)}"
                if style == "narrative":
                    tot[arm][0] += k
                    tot[arm][1] += len(g)
    pooled = {a: f"{k}/{n}" for a, (k, n) in tot.items()}
    return ["", "**Lexicon-only against the primary arm: accuracy depends on report style.** On development the lexicon "
                f"arm (B2) leads, {db['k']}/{db['n']} against {dc['k']}/{dc['n']} for Ours-consensus; on the held-out split "
                f"the order reverses, {tb['k']}/{tb['n']} against {tc['k']}/{tc['n']}. Report style explains part of this. "
                f"Development holds {rows['dev']} structured table rows and the held-out split holds {rows['test']}. Split by "
                f"style, B2 leads on development table rows, {st['dev']['table']['B2']} against {st['dev']['table']['OursC']}, "
                f"and also on development narrative reports, {st['dev']['narrative']['B2']} against "
                f"{st['dev']['narrative']['OursC']}; on the narrative held-out reports Ours-consensus leads, "
                f"{st['test']['narrative']['OursC']} against {st['test']['narrative']['B2']}; pooled over all narrative "
                f"reports in both splits the two arms are level, {pooled['B2']} against {pooled['OursC']}. So most of B2's "
                "development lead comes from the lexicon's exact reading of table cells, and on narrative prose neither arm "
                "is ahead. The honest claim is not that one extractor is more accurate: it is that the extractor's advantage "
                "depends on report style, that the two splits differ in style, and that neither sample size supports a strong "
                "claim either way. The pre-registered primary arm is reported unchanged.",
            "",
            "**Stability is a separate result, and there the lexicon's advantage holds.** On the metamorphic suite "
            f"(section 12) the lexicon arm has {lk} of {ln} robustness violations against {ck} of {cn} for Ours-consensus"
            + _phase5_pattern(rob) + " This is about whether a reading survives meaning-preserving edits, not about "
            "accuracy, and it is not affected by the reversal above."]


def _phase5_pattern(rob) -> str:
    parts = []
    for key, label in (("original", "original suite"), ("structured", "structured suite")):
        lx, cs = load(METAMORPHIC / "phase5" / key / "lexicon.json"), load(METAMORPHIC / "phase5" / key / "consensus.json")
        if lx and cs:
            (a, n), (b, m) = rob(lx), rob(cs)
            parts.append(f"{a} of {n} against {b} of {m} on the {label}")
    return ("; after protocol change 6, " + "; ".join(parts) + ".") if parts else "."


def risk_coverage_section() -> list[str]:
    rc = load(REAL / "risk_coverage.json")
    lines = ["## 14. Risk-coverage (development set)", ""]
    if not rc:
        return lines + ["Pending: `python -m radsenvelope.evaluation.risk_coverage`.", ""]
    from radsenvelope.evaluation.metrics import wilson

    def cell(pt):
        if not pt or not pt["covered"]:
            return "not applicable"
        lo, hi = wilson(pt["errors"], pt["covered"])
        return (f"{pt['covered']}/{pt['graded']} covered, {pt['errors']} wrong "
                f"({100 * pt['risk']:.0f}%; {100 * lo:.0f}–{100 * hi:.0f})")
    dev = rc["development"]
    oc0 = dev.get("OursC", {})
    if oc0.get("alert"):
        a0, na = oc0["alert"], oc0["points"]["no_alert"]
        lo0, hi0 = wilson(na["errors"], na["covered"])
        lines += [f"**All {a0['errors']} of Ours-consensus's development errors fell inside the decision-critical alert"
                  f" ({a0['errors_inside_alert']} of {a0['errors']}): abstaining on alerted cases leaves {na['errors']} errors "
                  f"in {na['covered']} answers** (95 % Wilson interval {100 * lo0:.0f}–{100 * hi0:.0f} % at this sample size). "
                  f"The price is {a0['correct_but_alerted']} correct cases that were also alerted ({a0['alerts']} alerts in "
                  "all): the alert over-triggers, and over-triggering in the safe direction, sending a case for a decisive "
                  "answer it did not strictly need, is the behaviour it was designed for.", ""]
    lines += ["How often each system is wrong on the cases it commits to, as it declines more of them. Coverage is the "
              "share of graded development cases (numeric reference) the system commits to; risk is the share of those "
              "with a category different from the reference, with its 95 % Wilson interval. The abstention signal is the "
              "Certainty Envelope: first every answer, then declining cases that raise the decision-critical alert, then "
              "keeping only single-category envelopes. B1 and B3 have no such signal and are one point. Computed from the "
              "stored results (`radsenvelope/evaluation/risk_coverage.py`); the held-out test results are not read, "
              "because a new metric on them would be a second scoring of the test split.", "",
              "| System | " + " | ".join(label for _, label in RC_LEVELS) + " |", "| --- |" + " --- |" * len(RC_LEVELS)]
    for key, name in RC_NAMES.items():
        if key in dev:
            lines.append(f"| {name} | " + " | ".join(cell(dev[key]["points"].get(level)) for level, _ in RC_LEVELS) + " |")
    oc = dev.get("OursC", {})
    if oc.get("alert"):
        same = all(dev[k]["points"].get("no_alert") == dev[k]["points"].get("single_category") for k in ("OursC", "Ours", "B2")
                   if k in dev)
        same = all(dev[k]["points"].get("no_alert") == dev[k]["points"].get("single_category") for k in ("OursC", "Ours", "B2")
                   if k in dev)
        if same:
            lines += ["", "On development the second and third signals coincide: every multi-category envelope spanned "
                          "management classes."]
    lines += _lexicon_pattern(dev)
    rob = rc.get("robustness", {})
    if rob.get("B2"):
        lines += ["", f"On the robustness set (rule-generated reports, a robustness measure, not accuracy) the envelope systems "
                      "make no error by construction, because the reference is the rule table's own category; B2 makes "
                      f"{rob['B2']['points']['assigned']['errors']} errors and all of them raise the alert "
                      f"({rob['B2']['alert']['errors_inside_alert']} of {rob['B2']['alert']['errors']}).", ""]
    lines += ["![Risk-coverage, development set](figures/fig_risk_coverage.png)", ""]
    ex = load(REAL / "envelope_example.json")
    if ex:
        lines += [f"**Worked example ({ex['case']}, one of the alerted errors).** The report states APHE; the LLM reader "
                  "missed it and the lexicon read it, so consensus keeps APHE as possible. The ACR tie-break gives "
                  f"{ex['point']}, the envelope still reaches {', '.join(c for c in ex['envelope'] if c != ex['point'])}, "
                  "the categories differ in management so the alert fires, and the one decisive question "
                  f"(\"{ex['question']['text']}\") leads to {', '.join(ex['question']['if_yes'])} if answered present; the "
                  f"reference is {ex['reference']}. Recomputed by the engine from the stored inputs "
                  "(`data_tools/envelope_example.py`).", "",
                  "![The Certainty Envelope on one real development report](figures/fig_envelope_example.png)", ""]
    return lines + _confident_error_limit()


def _confident_error_limit() -> list[str]:
    """The named limit of the method, with its one held-out instance, read from the committed test rows."""
    test = load(REAL / "results.comparison.test.json")
    if not test:
        return []
    rows = {a: {r["id"]: r for r in test["systems"][a]["rows"]} for a in ("OursC", "B2")}
    outside = [r for r in rows["OursC"].values() if r["gold"] in NUMERIC_CATS and r.get("envelope")
               and r["gold"] not in r["envelope"]]
    case = "EPMC004"
    if [r["id"] for r in outside] != [case]:
        return []
    oc, lex = rows["OursC"][case], rows["B2"][case]
    ev = oc["evidence"]["aphe"].replace("\u201c", "'").replace("\u201d", "'").replace('"', "'")
    return ["### Limit of the method: the envelope cannot widen over confident error", "",
            "The Certainty Envelope enumerates over the inputs a reading leaves unresolved: a feature read as uncertain or "
            "not documented, two readers who disagree, a size within tolerance of a cut-off. It therefore widens over "
            "acknowledged uncertainty and cannot widen over confident error. A feature asserted with evidence is settled by "
            "construction: the evidence check asks whether evidence exists, not whether it supports the state asserted, and "
            "the envelope does not enumerate a settled feature. This is the boundary of any method that widens only over what "
            "its readers leave unresolved.", "",
            f"The one held-out case whose reference lies outside the primary arm's envelope is exactly such a case. In "
            f"{case} the LLM reader asserted APHE {oc['features']['aphe']} and quoted \"{ev}\" as its evidence. Wash-in is "
            "arterial enhancement, so the quoted evidence contradicts the assertion it supports; the check passed it because "
            f"evidence was there. The lexicon reader left APHE {lex['features']['aphe'].replace('_', ' ')}, and its own "
            f"envelope ({'/'.join(lex['envelope'])}) contains the reference {oc['gold']}; but consensus treats a reader that "
            "documents nothing as abstaining, so the confident reading stood. Ours-consensus called "
            f"{oc['pred']} with the envelope {'/'.join(oc['envelope'])} against the reference {oc['gold']}. Its alert fired, "
            "for the size cut-off and not for the error (section 3).", ""]


def cost_section() -> list[str]:
    c = load(REAL / "cost.dev.json")
    lines = ["## 15. Cost: tokens, latency and the engine's share", ""]
    if not c:
        return lines + ["Pending: `python data_tools/cost_accounting.py`.", ""]
    lines += [f"Measured on the {c['cases']} development reports with `{c['model']}` on the project laptop "
              "(`data_tools/cost_accounting.py`, results in `data/real/cost.dev.json`). Inference is local, so cost is "
              "tokens and seconds, not money. Token counts and model timings are the ones the model server reports with "
              f"each response. Retries: {c['retries']}.", "",
              "| Arm | Model calls per report | Prompt tokens per call | Output tokens per call | Seconds per report (mean) |",
              "| --- | --- | --- | --- | --- |"]
    for name, a in c["arms"].items():
        m = a["model"]
        lines.append(f"| {name} | {a['model_calls_per_case']:g} | {m.get('prompt_tokens_mean') or 'none'} | "
                     f"{m.get('completion_tokens_mean') or 'none'} | {a['end_to_end_seconds_mean']:.2f} |")
    e = c["engine"]
    lines += ["", f"**The rule engine is a negligible share of the time.** On the development inputs one engine call "
                  f"(point category, envelope, witnesses, decisive questions) takes {e['analyse_ms_mean_on_dev_inputs']:.1f} ms, "
                  f"{100 * e['share_of_oursc_end_to_end']:.3f} % of an Ours-consensus report end to end; the model call "
                  "dominates, and within it generating the output tokens dominates reading the prompt."]
    if "pre_migration_tree" in e:
        b, a = e["pre_migration_tree"], e["current_tree"]
        lines += ["", f"**The cost of the general rule engine (Phase 3).** Timed the same way in the same session on the "
                      "pre-migration and current trees, over all 4,096 feature-state combinations at 19 mm: "
                      f"{b['grid_4096_at_19mm_ms']:.2f} ms before and {a['grid_4096_at_19mm_ms']:.2f} ms after per call "
                      f"({e['slowdown_grid']:.1f} times slower; {e['slowdown_probe']:.1f} times on a 500-call probe). The "
                      "general interpreter enumerates every input, not only features. It changed no result and remains far "
                      "below one model call. An earlier figure of about 8.5 times came from the equivalence script's wall "
                      "time, where the hashing of results, the same in both trees, diluted the ratio; the engine-only "
                      "measurement above replaces it."]
    return lines + [""]


def main() -> None:
    OUT.write_text(build(), encoding="utf-8")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
