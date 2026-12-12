r"""
Blind annotation sheets for the inter-annotator agreement study (docs/ANNOTATION_GUIDE.md).

    .\.venv\Scripts\python.exe data_tools\make_annotation_sheets.py

Writes data/real/annotator_a_sheet.csv and data/real/annotator_b_sheet.csv: the same real reports in
the same fixed shuffled order (seed 2026), with the report text and empty answer columns only. No
reference category, no split, no source and no system output appear in either sheet, so neither
annotator is cued. A sheet that already contains any answer is never overwritten.
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data" / "real" / "radiopaedia_cases.csv"
SHEETS = {"a": ROOT / "data" / "real" / "annotator_a_sheet.csv", "b": ROOT / "data" / "real" / "annotator_b_sheet.csv"}
ANSWERS = ("aphe", "washout", "capsule", "growth", "size_mm", "notes")
COLUMNS = ("row", "id", "report") + ANSWERS
SEED = 2026


def has_answers(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return any((r.get(k) or "").strip() for r in csv.DictReader(fh) for k in ANSWERS)


def rows() -> list[dict]:
    with CASES.open(encoding="utf-8-sig", newline="") as fh:
        cases = [{"id": r["id"], "report": " ".join(r["findings_text"].split())} for r in csv.DictReader(fh)
                 if (r.get("findings_text") or "").strip()]
    random.Random(SEED).shuffle(cases)
    return [{"row": i, **c, **{k: "" for k in ANSWERS}} for i, c in enumerate(cases, 1)]


def main() -> None:
    sheet = rows()
    for who, path in SHEETS.items():
        if has_answers(path):
            print(f"{path.name}: already contains answers, left untouched")
            continue
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(sheet)
        print(f"{path.name}: {len(sheet)} reports, answer columns empty")


if __name__ == "__main__":
    sys.exit(main())
