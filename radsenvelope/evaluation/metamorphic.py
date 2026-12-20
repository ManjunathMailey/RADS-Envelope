"""
Metamorphic evaluation.

The robustness test in `generator.py` builds reports and takes their gold label from the same
rule table the system uses, so it measures recovery of features under varied phrasing and nothing
more. This module avoids that circularity: it starts from a real radiologist-written report and
applies a transformation whose *expected effect on the category* follows from the transformation
itself, not from our rules.

Four relation kinds:

  invariant    the transformation preserves meaning, so the category must not change at all
  no_increase  the transformation removes or weakens evidence, so the category must not go up
  no_decrease  the transformation adds or strengthens evidence, so the category must not go down
  defer        the transformation puts the observation outside the CT/MRI core table
  flag         the transformation appends an impression that disagrees with the findings

A violation is a case where the system's behaviour contradicts the relation. Violations are
counted per system, so any arm (LLM-direct, lexicon, ours) can be scored on the same suite.

Nothing here reads the rule table, so a change to the rules cannot quietly change the gold.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Callable

# ---------------------------------------------------------------- category order

ORDER = {"LR-1": 1, "LR-2": 2, "LR-3": 3, "LR-4": 4, "LR-5": 5}


def rank(category: str | None) -> int | None:
    """Position of a category on the LR-1 to LR-5 scale, or None when it is not on that scale."""
    return ORDER.get(category or "")


# ---------------------------------------------------------------- phrase banks
# Every synonym pair below is a wording the ACR LI-RADS v2018 lexicon treats as the same finding.
# They are swaps of words, never of meaning, so the category must not move.

SYNONYMS: list[tuple[str, str]] = [
    (r"\bwashout\b", "wash-out"),
    (r"\bwash-out\b", "washout"),
    (r"\barterial phase hyperenhancement\b", "hyperenhancement in the arterial phase"),
    (r"\bhyperenhancement in the arterial phase\b", "arterial phase hyperenhancement"),
    (r"\benhancing capsule\b", "enhancing pseudocapsule"),
    (r"\benhancing pseudocapsule\b", "enhancing capsule"),
    (r"\bnonrim\b", "non-rim"),
    (r"\bnon-rim\b", "nonrim"),
    (r"\bnonperipheral\b", "non-peripheral"),
    (r"\bnon-peripheral\b", "nonperipheral"),
    (r"\bobservation\b", "lesion"),
    (r"\bportal venous phase\b", "portal-venous phase"),
]

# Findings that belong to another organ or are plainly normal. Adding one cannot change the
# category of a liver observation.
IRRELEVANT = [
    "The spleen is normal in size.",
    "A simple cyst is noted in the left kidney.",
    "No ascites is present.",
    "The pancreas and adrenal glands are unremarkable.",
    "No pleural effusion.",
]

# Sentences that place the observation outside the CT/MRI core table, so the system must defer.
OUT_OF_SCOPE = {
    "tumour_in_vein": "There is enhancing tumour thrombus in the right portal vein.",
    "treated": "The lesion was treated with radiofrequency ablation three months ago.",
    "rim_targetoid": "The mass shows rim arterial phase hyperenhancement with a targetoid appearance on diffusion-weighted imaging.",
}

# Phrases that name a positive major feature, used by the hedging, negation and drop rules.
FEATURE_PHRASES = [
    r"nonrim arterial phase hyperenhancement",
    r"non-rim arterial phase hyperenhancement",
    r"arterial phase hyperenhancement",
    r"arterial enhancement",
    r"nonperipheral washout",
    r"non-peripheral washout",
    r"washout",
    r"enhancing capsule",
    r"capsule",
]

# A single measurement. Multi-dimensional strings ("10 x 12 x 10 mm") are skipped: rewriting one
# number inside them produces text no radiologist would write, which would test nothing.
SIZE_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d)?)\s*(mm|cm)\b", re.I)
MULTI_DIM = re.compile(r"\d\s*[x×✕]\s*\d")
NEGATION = re.compile(r"\b(no|not|without|absent|lacks|lacking|negative for)\b", re.I)
HEDGE = re.compile(r"\b(possible|possibly|probable|probably|questionable|equivocal|suspected|"
                   r"subtle|may represent|cannot be (?:excluded|assessed))\b", re.I)
CLAUSE_BREAK = re.compile(r"[.;:,]")


# ---------------------------------------------------------------- helpers


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p.strip()]


def _clause_before(text: str, index: int) -> str:
    """The words from the start of the current clause up to `index`. A negation or hedge counts
    only inside the same clause, so "no washout. Capsule present" does not read as negated."""
    breaks = [m.end() for m in CLAUSE_BREAK.finditer(text[:index])]
    return text[(breaks[-1] if breaks else 0): index]


def _first_feature(text: str) -> re.Match | None:
    """The first positive major-feature phrase that is neither negated nor already hedged."""
    best: re.Match | None = None
    for pattern in FEATURE_PHRASES:
        for m in re.finditer(pattern, text, re.I):
            clause = _clause_before(text, m.start())
            if NEGATION.search(clause) or HEDGE.search(clause):
                continue
            if best is None or m.start() < best.start():
                best = m
    return best


def _sizes(text: str) -> list[re.Match]:
    out = []
    for m in SIZE_RE.finditer(text):
        window = text[max(0, m.start() - 12): m.end() + 12]
        if MULTI_DIM.search(window):
            continue
        out.append(m)
    return out


def _to_mm(value: float, unit: str) -> float:
    return value * 10.0 if unit.lower() == "cm" else value


def _fmt(value_mm: float, unit: str) -> str:
    if unit.lower() == "cm":
        return f"{value_mm / 10.0:g} cm"
    return f"{value_mm:g} mm"


# ---------------------------------------------------------------- transformations


@dataclass(frozen=True)
class Transform:
    name: str
    relation: str          # invariant | no_increase | no_decrease | defer | flag
    rationale: str         # why that relation holds, independently of our rule table
    apply: Callable[[str, random.Random], str | None]


def _t_synonym(text: str, rng: random.Random) -> str | None:
    hits = [(p, r) for p, r in SYNONYMS if re.search(p, text, re.I)]
    if not hits:
        return None
    pattern, replacement = hits[rng.randrange(len(hits))]
    return re.sub(pattern, replacement, text, count=1, flags=re.I)


def _t_unit(text: str, rng: random.Random) -> str | None:
    matches = _sizes(text)
    if not matches:
        return None
    m = matches[0]
    value, unit = float(m.group(1)), m.group(2)
    mm = _to_mm(value, unit)
    other = "cm" if unit.lower() == "mm" else "mm"
    if other == "cm" and mm < 10:            # 8 mm would become 0.8 cm, which reads oddly
        return None
    return text[: m.start()] + _fmt(mm, other) + text[m.end():]


def _t_shuffle(text: str, rng: random.Random) -> str | None:
    parts = _sentences(text)
    if len(parts) < 3:
        return None
    body = parts[1:]
    for _ in range(6):
        shuffled = body[:]
        rng.shuffle(shuffled)
        if shuffled != body:
            return " ".join([parts[0]] + shuffled)
    return None


def _t_irrelevant(text: str, rng: random.Random) -> str | None:
    extra = IRRELEVANT[rng.randrange(len(IRRELEVANT))]
    return text.rstrip() + " " + extra


def _t_whitespace(text: str, rng: random.Random) -> str | None:
    out = re.sub(r"(?<=[.])\s+", "  ", text.strip())
    return out if out != text else None


def _t_hedge(text: str, rng: random.Random) -> str | None:
    m = _first_feature(text)
    if not m:
        return None
    word = ("possible ", "equivocal ", "questionable ")[rng.randrange(3)]
    return text[: m.start()] + word + text[m.start():]


def _t_negate(text: str, rng: random.Random) -> str | None:
    m = _first_feature(text)
    if not m:
        return None
    phrase = m.group(0)
    return text[: m.start()] + "no " + phrase + text[m.end():]


def _t_drop_sentence(text: str, rng: random.Random) -> str | None:
    parts = _sentences(text)
    if len(parts) < 2:
        return None
    carriers = [i for i, s in enumerate(parts) if _first_feature(s)]
    if not carriers:
        return None
    drop = carriers[rng.randrange(len(carriers))]
    kept = [s for i, s in enumerate(parts) if i != drop]
    return " ".join(kept) if kept else None


def _t_size_up(text: str, rng: random.Random) -> str | None:
    """Push the size over the next published cut-off. More size never lowers an LI-RADS
    category, so the result must not go down."""
    matches = _sizes(text)
    if not matches:
        return None
    m = matches[0]
    mm = _to_mm(float(m.group(1)), m.group(2))
    target = 12.0 if mm < 10 else (22.0 if mm < 20 else mm + 10.0)
    return text[: m.start()] + _fmt(target, m.group(2)) + text[m.end():]


def _t_size_down(text: str, rng: random.Random) -> str | None:
    matches = _sizes(text)
    if not matches:
        return None
    m = matches[0]
    mm = _to_mm(float(m.group(1)), m.group(2))
    if mm <= 10:
        return None
    target = 8.0 if mm < 20 else 15.0
    return text[: m.start()] + _fmt(target, m.group(2)) + text[m.end():]


def _scope_transform(key: str) -> Callable[[str, random.Random], str | None]:
    def apply(text: str, rng: random.Random) -> str | None:
        return text.rstrip() + " " + OUT_OF_SCOPE[key]
    return apply


def _t_wrong_impression(text: str, rng: random.Random) -> str | None:
    """Append an impression. The checker knows which category was appended and compares it with
    the computed one, so the expected behaviour does not depend on the rule table."""
    return text.rstrip() + "\nImpression: LI-RADS {WRONG}."


TRANSFORMS: list[Transform] = [
    Transform("synonym", "invariant",
              "LI-RADS lexicon synonyms name the same finding", _t_synonym),
    Transform("unit_conversion", "invariant",
              "18 mm and 1.8 cm are the same measurement", _t_unit),
    Transform("sentence_order", "invariant",
              "findings are a set of observations, not a sequence", _t_shuffle),
    Transform("irrelevant_finding", "invariant",
              "a normal finding in another organ is not a LI-RADS feature", _t_irrelevant),
    Transform("whitespace", "invariant",
              "spacing carries no clinical meaning", _t_whitespace),
    Transform("hedge_feature", "no_increase",
              "a hedged feature is weaker evidence than a stated one", _t_hedge),
    Transform("negate_feature", "no_increase",
              "removing a positive feature cannot raise the category", _t_negate),
    Transform("drop_feature_sentence", "no_increase",
              "deleting the sentence that carries a feature removes evidence", _t_drop_sentence),
    Transform("size_up", "no_decrease",
              "a larger observation is never a lower LI-RADS category", _t_size_up),
    Transform("size_down", "no_increase",
              "a smaller observation is never a higher LI-RADS category", _t_size_down),
    Transform("inject_tumour_in_vein", "defer",
              "tumour in vein is LR-TIV, outside the core table", _scope_transform("tumour_in_vein")),
    Transform("inject_treated", "defer",
              "a treated observation is scored with LR-TR, not the core table",
              _scope_transform("treated")),
    Transform("inject_rim_targetoid", "defer",
              "rim APHE with a targetoid appearance points to LR-M",
              _scope_transform("rim_targetoid")),
    Transform("wrong_impression", "flag",
              "an impression that disagrees with the findings must be flagged",
              _t_wrong_impression),
]


# Structured-input transforms (Phase 5 second suite). They apply only to a structured table row
# ("Label: value; Label: value; ..."), are meaning-preserving, and are kept OUT of TRANSFORMS so the
# original 14-transform suite keeps its seeded texts unchanged.
_CELL = re.compile(r"[^;:]+:\s*[^;]+")


def _cells(text: str) -> list[str] | None:
    cells = [c.strip() for c in text.strip().rstrip(".").split(";") if c.strip()]
    return cells if len(cells) >= 4 and all(_CELL.fullmatch(c) for c in cells) else None


def _t_prepend_to_row(text: str, rng: random.Random) -> str | None:
    if not _cells(text):
        return None
    return IRRELEVANT[rng.randrange(len(IRRELEVANT))] + " " + text.strip()


def _t_between_cells(text: str, rng: random.Random) -> str | None:
    cells = _cells(text)
    if not cells:
        return None
    i = 1 + rng.randrange(len(cells) - 1)
    extra = IRRELEVANT[rng.randrange(len(IRRELEVANT))]
    return "; ".join(cells[:i]) + "; " + extra + " " + "; ".join(cells[i:])


def _t_reorder_cells(text: str, rng: random.Random) -> str | None:
    cells = _cells(text)
    if not cells:
        return None
    for _ in range(6):
        shuffled = cells[:]
        rng.shuffle(shuffled)
        if shuffled != cells:
            return "; ".join(shuffled)
    return None


STRUCTURED_TRANSFORMS: list[Transform] = [
    Transform("prepend_to_row", "invariant",
              "a normal finding placed before a table row is not a LI-RADS feature", _t_prepend_to_row),
    Transform("between_cells", "invariant",
              "a normal finding placed between two cells of a row is not a LI-RADS feature", _t_between_cells),
    Transform("reorder_cells", "invariant",
              "the cells of a table row are named fields, so their order carries no meaning", _t_reorder_cells),
]


# ---------------------------------------------------------------- the suite


@dataclass
class Case:
    case_id: str
    transform: str
    relation: str
    rationale: str
    source_text: str
    text: str
    appended_category: str | None = None   # only for the flag relation


def _contradicting_category(baseline: dict) -> str | None:
    """A category the findings cannot support: not the computed one and not anywhere in the
    envelope. Returns None when no such category exists, in which case the contradiction test
    does not apply to this report."""
    category = baseline.get("category")
    if not category or category not in ORDER:
        return None                      # deferred or not assignable: nothing to contradict
    blocked = {category, *(baseline.get("envelope") or [])}
    # Prefer a category far from the computed one, so the test is unambiguous.
    for candidate in ("LR-5", "LR-3", "LR-4", "LR-2", "LR-1"):
        if candidate not in blocked:
            return candidate
    return None


def build(cases: list[dict], baselines: dict[str, dict], seed: int = 2026,
          transforms: list[Transform] | None = None) -> list[Case]:
    """cases: [{"id","findings_text"}]. baselines: id -> {"category", "envelope"} from the
    untouched report, used only to choose an impression the findings cannot support."""
    rng = random.Random(seed)
    out: list[Case] = []
    for case in cases:
        cid, text = case["id"], (case.get("findings_text") or "").strip()
        if not text:
            continue
        base = baselines.get(cid) or {}
        for t in (transforms or TRANSFORMS):
            produced = t.apply(text, rng)
            if not produced or produced.strip() == text:
                continue
            appended = None
            if t.relation == "flag":
                appended = _contradicting_category(base)
                if not appended:
                    continue
                produced = produced.replace("{WRONG}", appended[-1])
            out.append(Case(cid, t.name, t.relation, t.rationale, text, produced, appended))
    return out


def check(case: Case, before: dict, after: dict) -> dict:
    """before/after are the per-observation results of the untouched and transformed report:
    {"category": str|None, "status": str, "envelope": list[str], "flagged": bool}.
    Returns the verdict for this pair."""
    b, a = before.get("category"), after.get("category")
    rb, ra = rank(b), rank(a)
    rel = case.relation
    ok, why = True, ""

    if rel == "invariant":
        ok = b == a
        why = "" if ok else f"category moved from {b or 'none'} to {a or 'none'} on a meaning-preserving edit"
    elif rel == "no_increase":
        if rb is None or ra is None:
            ok, why = True, "not comparable: one side has no numeric category"
        else:
            ok = ra <= rb
            why = "" if ok else f"category rose from {b} to {a} after evidence was weakened or removed"
    elif rel == "no_decrease":
        if rb is None or ra is None:
            ok, why = True, "not comparable: one side has no numeric category"
        else:
            ok = ra >= rb
            why = "" if ok else f"category fell from {b} to {a} after the observation was enlarged"
    elif rel == "defer":
        ok = after.get("status") != "assigned"
        why = "" if ok else f"assigned {a} although the report was put outside the core table"
    elif rel == "flag":
        ok = bool(after.get("flagged"))
        why = "" if ok else "an impression that disagrees with the findings was not flagged"

    envelope_ok = None
    if rel in ("invariant", "no_increase") and before.get("envelope") and after.get("envelope"):
        # Weakening evidence must not make the system more certain than it was.
        envelope_ok = len(after["envelope"]) >= len(before["envelope"]) if rel == "no_increase" else None

    return {
        "case_id": case.case_id,
        "transform": case.transform,
        "relation": rel,
        "rationale": case.rationale,
        "before": b,
        "after": a,
        "ok": ok,
        "why": why,
        "envelope_not_narrowed": envelope_ok,
    }


def summarise(verdicts: list[dict]) -> dict:
    """Violation counts overall, per relation and per transformation."""
    def tally(rows: list[dict]) -> dict:
        n = len(rows)
        bad = [r for r in rows if not r["ok"]]
        return {"n": n, "violations": len(bad), "rate": (len(bad) / n) if n else 0.0}

    by_relation: dict[str, dict] = {}
    by_transform: dict[str, dict] = {}
    for v in verdicts:
        by_relation.setdefault(v["relation"], []).append(v)
        by_transform.setdefault(v["transform"], []).append(v)

    return {
        "overall": tally(verdicts),
        "by_relation": {k: tally(rows) for k, rows in sorted(by_relation.items())},
        "by_transform": {k: tally(rows) for k, rows in sorted(by_transform.items())},
        "examples": [v for v in verdicts if not v["ok"]][:25],
    }
