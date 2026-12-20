r"""
The pre-fix lexicon on both metamorphic suites: evidence on whether the structured transformations were
shaped by the lexicon fix. Loads radsenvelope/extraction/lexicon.py exactly as tagged at eval-freeze-4
(before protocol change 6), substitutes it for the current lexicon in memory only, and runs the original
and the structured suite on the lexicon arm. No file in the package is changed; no model is called.

    .\.venv\Scripts\python.exe data_tools\prefix_lexicon_check.py
writes data/metamorphic/phase5/prefix_lexicon.json
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TAG = "eval-freeze-4"
OUT = ROOT / "data" / "metamorphic" / "phase5" / "prefix_lexicon.json"


def main() -> None:
    src = subprocess.run(["git", "show", f"{TAG}:radsenvelope/extraction/lexicon.py"], cwd=ROOT,
                         capture_output=True, text=True, check=True, encoding="utf-8").stdout
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "lexicon_prefix.py"
        path.write_text(src, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("radsenvelope.extraction.lexicon_prefix", path)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
    import radsenvelope.extraction.lexicon as current
    import radsenvelope.pipeline as pipe
    current.extract = old.extract
    pipe.lexicon.extract = old.extract
    from radsenvelope.evaluation import metamorphic_run as mr
    out = {"lexicon_source": f"{TAG}:radsenvelope/extraction/lexicon.py", "suites": {}}
    for suite in ("original", "structured"):
        r = mr.run_pipeline_arm(mr.load_cases(), "lexicon", 2.0, 2026, suite)
        bad = sorted(f"{v['case_id']} ({v['transform']})" for v in r["verdicts"] if not v["ok"])
        out["suites"][suite] = {"generated_cases": r["generated_cases"], "violations": bad}
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
