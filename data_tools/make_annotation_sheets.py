r"""
Blind annotation sheet for the reference-reproducibility study (docs/ANNOTATION_GUIDE.md).

    .\.venv\Scripts\python.exe data_tools\make_annotation_sheets.py

Writes data/real/annotator_b_sheet.csv: the DEVELOPMENT reports in a fixed shuffled order (seed
2026), with the report text and empty answer columns only. No reference category, split, source or
system output appears, so the annotator is not cued. Held-out test reports are excluded: the test
split was scored and its results are published (data/real/test_runs.log, EVALUATION.md section 3),
so a labeller could no longer be blind to them. A sheet that already contains answers is never
overwritten.

The reference labels being tested are the existing ones (radiologist_category in
data/real/radiopaedia_cases.csv); there is no second sheet for them.
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data" / "real" / "radiopaedia_cases.csv"
SPLIT = ROOT / "data" / "real" / "split.csv"
SHEETS = {"b": ROOT / "data" / "real" / "annotator_b_sheet.csv"}
ANSWERS = ("aphe", "washout", "capsule", "growth", "size_mm", "notes")
COLUMNS = ("row", "id", "report") + ANSWERS
SEED = 2026


def has_answers(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return any((r.get(k) or "").strip() for r in csv.DictReader(fh) for k in ANSWERS)


def development_ids() -> set[str]:
    with SPLIT.open(encoding="utf-8", newline="") as fh:
        return {r["id"] for r in csv.DictReader(fh) if r["split"] == "dev"}


def rows() -> list[dict]:
    dev = development_ids()
    with CASES.open(encoding="utf-8-sig", newline="") as fh:
        cases = [{"id": r["id"], "report": " ".join(r["findings_text"].split())} for r in csv.DictReader(fh)
                 if (r.get("findings_text") or "").strip() and r["id"] in dev]
    random.Random(SEED).shuffle(cases)
    return [{"row": i, **c, **{k: "" for k in ANSWERS}} for i, c in enumerate(cases, 1)]


def main() -> None:
    sheet = rows()
    for path in SHEETS.values():
        if has_answers(path):
            print(f"{path.name}: already contains answers, left untouched")
            continue
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(sheet)
        print(f"{path.name}: {len(sheet)} development reports, answer columns empty")


if __name__ == "__main__":
    sys.exit(main())
