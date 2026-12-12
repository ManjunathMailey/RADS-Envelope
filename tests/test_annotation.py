"""Reference-reproducibility study: one blind annotator sheet (development only) against the existing
reference categories."""
import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "data_tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sheets = _load("make_annotation_sheets")
kappa = _load("annotator_kappa")
SPLIT = {r["id"]: r["split"] for r in csv.DictReader(open(ROOT / "data" / "real" / "split.csv", encoding="utf-8"))}


def test_sheet_is_blind_development_only_and_single():
    rows = sheets.rows()
    assert len(rows) == 19 and {SPLIT[r["id"]] for r in rows} == {"dev"}
    forbidden = {"radiologist_category", "category", "split", "url", "source", "pred", "gold"}
    assert not forbidden & set(sheets.COLUMNS)
    assert all(not r[k] for r in rows for k in sheets.ANSWERS)
    assert list(sheets.SHEETS) == ["b"] and not (ROOT / "data" / "real" / "annotator_a_sheet.csv").exists()
    committed = list(csv.DictReader(open(sheets.SHEETS["b"], encoding="utf-8-sig")))
    assert [r["id"] for r in committed] == [r["id"] for r in rows]


def test_a_sheet_with_answers_is_never_overwritten(tmp_path, monkeypatch):
    path = tmp_path / "annotator_b_sheet.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sheets.COLUMNS)
        w.writeheader()
        w.writerow({"row": 1, "id": "RP001", "report": "x", "aphe": "present"})
    monkeypatch.setattr(sheets, "SHEETS", {"b": path})
    sheets.main()
    assert "present" in path.read_text(encoding="utf-8")


def test_derived_category_applies_the_published_table():
    row = {"gold_aphe": "present", "gold_washout": "present", "gold_capsule": "absent", "gold_growth": "not documented",
           "gold_size_mm": "25"}
    assert kappa.derived_category(row) == "LR-5"
    assert kappa.derived_category({**row, "gold_size_mm": ""}) == "not_assignable"
    assert kappa.derived_category({**row, "gold_washout": "maybe"}) is None


def test_reference_study_against_existing_references(tmp_path):
    refs = {r["id"]: r["radiologist_category"] for r in csv.DictReader(open(kappa.CASES, encoding="utf-8-sig"))}
    dev = [i for i, s in SPLIT.items() if s == "dev" and refs[i] in ("LR-3", "LR-5")][:3]
    labels = {"LR-5": ("present", "present", "absent", "not_documented", "25"),
              "LR-3": ("absent", "absent", "absent", "not_documented", "15")}
    b = {i: {"id": i, **{f"gold_{k}": v for k, v in zip((*kappa.FEATURES, "size_mm"), labels[refs[i]])}} for i in dev}
    res = kappa.reference_study(b)
    assert res["status"] == "collected" and res["category"]["graded"] == 3
    assert res["category"]["agreement"] == 1.0 and res["category"]["disagreements"] == []
    assert "single-reviewer" in res["design"]


def test_empty_sheet_reports_not_collected():
    res = kappa.reference_study(kappa._read(kappa.SHEET_B))
    assert res["status"].startswith("not yet collected") and res["development_cases"] == 19
