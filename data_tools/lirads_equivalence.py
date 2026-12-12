r"""
Exhaustive equivalence check of the LI-RADS engine across a rule-file format change.

Runs `analyse()` on every combination of the six feature states (4^6 = 4096) at sizes on both
sides of every cut-off, at several size tolerances, plus the deferred, not-assignable and
not-high-risk paths, and hashes the canonical JSON of every result. The digests were written
with the engine as it stood before the Phase 3 migration to the declarative rule list; the check
proves the migrated engine returns byte-identical results on the whole grid.

    .\.venv\Scripts\python.exe data_tools\lirads_equivalence.py            # check
    .\.venv\Scripts\python.exe data_tools\lirads_equivalence.py --write    # record (pre-migration only)
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from radsenvelope.engine.envelope import STATES, Observation, analyse  # noqa: E402

FEATURES = ("aphe", "washout", "capsule", "growth", "af_malignant", "af_benign")
SIZES = (0.5, 7.9, 8.0, 9.0, 9.99, 10.0, 11.5, 18.0, 19.99, 20.0, 21.5, 35.0)
TOLERANCES = (0.0, 1.0, 2.0, 3.0)
OUT = ROOT / "data" / "engine" / "lirads_equivalence.json"


def _digest(objs) -> tuple[str, int]:
    h, n = hashlib.sha256(), 0
    for o in objs:
        h.update(json.dumps(o, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        h.update(b"\n")
        n += 1
    return h.hexdigest(), n


def _feature_grid():
    return (dict(zip(FEATURES, s)) for s in itertools.product(STATES, repeat=len(FEATURES)))


def slice_results(size: float, tolerance: float):
    for f in _feature_grid():
        yield analyse(Observation(f, size, size_tolerance_mm=tolerance))


def edge_results():
    some = {"aphe": "present", "washout": "uncertain", "capsule": "not_documented"}
    for f in _feature_grid():
        yield analyse(Observation(f, None))                                  # size not documented
    yield analyse(Observation(some, 15.0, defer_reasons=["Rim APHE suggests LR-M (non-HCC malignancy)"]))
    yield analyse(Observation(some, None, defer_reasons=["Tumour in vein (LR-TIV)"]))
    yield analyse(Observation(some, 15.0, high_risk=False))
    yield analyse(Observation(some, 15.0, label="Observation 2"))


def compute() -> dict:
    slices = {f"size={s:g}|tol={t:g}": _digest(slice_results(s, t)) for s in SIZES for t in TOLERANCES}
    slices["edges"] = _digest(edge_results())
    overall = hashlib.sha256("".join(d for d, _ in slices.values()).encode()).hexdigest()
    return {"overall": overall, "results": sum(n for _, n in slices.values()),
            "slices": {k: d for k, (d, _) in slices.items()}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    now = compute()
    if a.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(now, indent=1) + "\n", encoding="utf-8")
        print(f"recorded {now['results']} results, overall {now['overall'][:16]} -> {OUT}")
        return
    ref = json.loads(OUT.read_text(encoding="utf-8"))
    bad = [k for k in ref["slices"] if ref["slices"][k] != now["slices"].get(k)]
    print(f"{now['results']} results compared; overall {'IDENTICAL' if not bad else 'DIFFERENT'}"
          f" ({now['overall'][:16]} vs recorded {ref['overall'][:16]})")
    for k in bad:
        print(f"  differs: {k}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
