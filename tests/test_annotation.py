"""Inter-annotator agreement study: blind sheets, overwrite guard, kappa from filled sheets."""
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


def test_sheets_are_blind_and_identical():
    rows = sheets.rows()
    assert len(rows) == 27 and list(rows[0]) == list(sheets.COLUMNS)
    forbidden = {"radiologist_category", "category", "split", "url", "source", "pred", "gold"}
    assert not forbidden & set(sheets.COLUMNS)
    assert all(not r[k] for r in rows for k in sheets.ANSWERS)
    assert [r["id"] for r in rows] == [r["id"] for r in sheets.rows()]          # fixed order (seed)
    with open(ROOT / "data" / "real" / "split.csv", encoding="utf-8") as fh:
        ordered = [r["id"] for r in csv.DictReader(fh)]
    assert [r["id"] for r in rows] != ordered                                    # shuffled, so no split grouping


def test_a_sheet_with_answers_is_never_overwritten(tmp_path, monkeypatch):
    path = tmp_path / "annotator_b_sheet.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sheets.COLUMNS)
        w.writeheader()
        w.writerow({"row": 1, "id": "RP001", "report": "x", "aphe": "present"})
    monkeypatch.setattr(sheets, "SHEETS", {"b": path})
    sheets.main()
    assert "present" in path.read_text(encoding="utf-8")


def _write(path, labels):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sheets.COLUMNS)
        w.writeheader()
        for i, (cid, states, size) in enumerate(labels, 1):
            w.writerow({"row": i, "id": cid, "report": "x", **dict(zip(kappa.FEATURES, states)), "size_mm": size})


def test_agreement_from_filled_sheets(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    base = [("C1", ("present", "absent", "absent", "not_documented"), "18"),
            ("C2", ("present", "present", "absent", "not_documented"), "25"),
            ("C3", ("absent", "absent", "present", "absent"), "9")]
    _write(a, base)
    _write(b, [("C1", ("present", "absent", "absent", "not documented"), "18"),       # synonym spelling
               ("C2", ("present", "possible", "absent", "not_documented"), "26"),      # disagrees on washout
               ("C3", ("absent", "absent", "present", "absent"), "9")])
    res = kappa.report(kappa._read(a), kappa._read(b))
    assert res["status"] == "collected" and res["matched_ids"] == 3 and res["invalid_cells"] == []
    assert res["features"]["aphe"]["agreement"] == 1.0 and res["features"]["aphe"]["kappa"] == 1.0
    assert res["features"]["washout"]["agreement"] == round(2 / 3, 4)
    assert res["size"]["within_1mm"] == 1.0
    assert res["adjudicated_cases"] == 3


def test_invalid_answers_are_reported_not_dropped(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    _write(a, [("C1", ("present", "maybe", "absent", "absent"), "")])
    _write(b, [("C1", ("present", "absent", "absent", "absent"), "")])
    assert kappa.report(kappa._read(a), kappa._read(b))["invalid_cells"] == ["C1:washout='maybe'"]


def test_empty_sheets_report_not_collected():
    res = kappa.report(kappa._read(kappa.SHEET_A), kappa._read(kappa.SHEET_B))
    assert res["status"].startswith("not yet collected") and res["matched_ids"] == 27
