"""
Lung-RADS lexicon extractor (deterministic, no language model).

Lung-RADS extraction is lexicon-only by design. The claim of Phase 3 is that the ENGINE takes a
second reporting system; extraction is the replaceable part. A Lung-RADS prompt could not be
validated (this project has no real Lung-RADS reports), while this reader gives text-to-category for
the demonstration, is fully testable without a model, and matches what is reported for the LI-RADS
lexicon arm.

Reads, per nodule: nodule type, exam context, solid-component context, mean diameter (average of
the long and short axes, as Lung-RADS defines it), solid-component mean diameter, benign features,
benign juxtapleural morphology and category 4X features. A value the report hedges between
("solid or part-solid", "new or growing") is returned as a list of candidates; a value it does not
give is "not_documented".
"""
from __future__ import annotations

import re

from radsenvelope.engine.envelope import ABSENT, NOT_DOCUMENTED, PRESENT, UNCERTAIN

_NUM = r"\d+(?:[.,]\d+)?"
_DIMS = rf"(?P<dims>{_NUM}(?:\s*(?:x|×|by)\s*{_NUM})*)"
_UNIT = r"(?P<unit>mm|cm|millimet(?:er|re)s?|centimet(?:er|re)s?)\b"
_SIZE = re.compile(rf"(?<![\d.,]){_DIMS}\s*-?\s*{_UNIT}", re.I)
_SOLID_PART = r"solid\s+(?:component|portion|part|element)"
_SOLID_SIZE = [
    re.compile(rf"{_SOLID_PART}\b[^.;\n]{{0,40}}?(?<![\d.,]){_DIMS}\s*-?\s*{_UNIT}", re.I),
    re.compile(rf"(?<![\d.,]){_DIMS}\s*-?\s*{_UNIT}\s+{_SOLID_PART}", re.I),
]
_SENT = re.compile(r"(?<=[.;\n])\s+")
_NODULE_SPLIT = re.compile(r"(?im)^\s*(?:nodule\s*#?\s*\d+|\d+[.)])\s*[:.)-]\s*")

# Negated findings, removed before the positive patterns are applied ("no lymphadenopathy").
_NEGATION = re.compile(
    r"\b(?:no|without|negative\s+for|absence\s+of)\s+(?:evidence\s+of\s+|definite\s+|suspicious\s+)?"
    r"(?:\w+[\s,]+){0,2}?(?:spiculat\w*|lymphadenopath\w*|(?:enlarged\s+)?(?:mediastinal\s+|hilar\s+)?lymph\s+nodes?|"
    r"metasta\w*|calcifi\w*|fat\b|fatty|pneumonia|consolidation|infectio\w*|inflammat\w*)", re.I)

TYPE_PATTERNS = (
    ("part_solid", r"\bpart[\s-]?solid\b|\bsemi[\s-]?solid\b|\bmixed[\s-]+(?:density|attenuation)\b"),
    ("ground_glass", r"\bground[\s-]?glass\b|\bggn\b|\bggo\b|\bnon[\s-]?solid\b"),
    ("juxtapleural", r"\bjuxta[\s-]?pleural\b|\bperi[\s-]?fissural\b|\bpleural[\s-]based\b"),
    ("airway", r"\bendobronchial\b|\bairway\s+nodule\b|\bintraluminal\b|\bsegmental\s+bronch\w*\s+nodule\b"),
    ("cyst", r"\bcyst(?:ic)?\b"),
    ("solid", r"(?<![\w-])(?<!part[\s-])(?<!semi[\s-])(?<!non[\s-])solid\b"),
)
CONTEXT_PATTERNS = (
    ("baseline", r"\bbaseline\b|\binitial\s+(?:screening|exam\w*|ct)\b|\bfirst\s+screening\b|\bno\s+prior\s+(?:ct|exam\w*|stud\w*|imaging)\b"),
    ("new", r"\bnew(?:ly)?\b|\bnot\s+(?:present|seen|visible)\s+on\s+(?:the\s+)?prior\b|\binterval\s+(?:development|appearance)\b"),
    ("growing", r"\bgrow(?:n|s|ing|th)?\b|\benlarg\w*\b|\bincrease[sd]?\s+in\s+size\b|\binterval\s+increase\b|\blarger\s+than\s+(?:on\s+)?prior\b"),
    ("stable", r"\bstable\b|\bunchanged\b|\bno\s+(?:significant\s+|interval\s+)?(?:change|growth|enlargement)\b"),
)
_NO_GROWTH = re.compile(r"\bno\s+(?:significant\s+|interval\s+)?(?:change|growth|enlargement)\b", re.I)
_SC_CONTEXT = (
    ("new", rf"\bnew(?:ly)?\s+(?:developed\s+)?{_SOLID_PART}|{_SOLID_PART}\s+(?:is\s+|has\s+)?(?:new|newly\s+\w+)\b"),
    ("growing", rf"\b(?:growing|enlarging|increas\w+)\s+{_SOLID_PART}|{_SOLID_PART}\s+(?:has\s+|is\s+)?(?:grow\w*|enlarg\w*|increas\w*)"),
    ("stable", rf"\b(?:stable|unchanged)\s+{_SOLID_PART}|{_SOLID_PART}\s+(?:is\s+|has\s+|remains\s+)?(?:stable|unchanged|not\s+changed)"),
)
_BENIGN = re.compile(r"\b(?:complete|central|popcorn|concentric|laminated|diffuse|benign)\s+(?:pattern\s+of\s+)?calcifi\w*"
                     r"|\bcalcified\s+(?:granuloma|nodule)\b|\bfully\s+calcified\b|\b(?:macroscopic\s+)?fat(?:[\s-]containing|\s+content|\s+attenuation)\b"
                     r"|\bhamartoma\b", re.I)
_BENIGN_ABSENT = re.compile(r"\bnon[\s-]?calcified\b|\bno\s+(?:\w+\s+){0,2}(?:calcifi\w*|fat\b)|\bwithout\s+(?:\w+\s+){0,2}(?:calcifi\w*|fat\b)", re.I)
_HEDGE = re.compile(r"\b(?:possibl[ey]|probabl[ey]|likely|may\s+(?:be|represent)|questionable|suspected|cannot\s+exclude|equivocal|\?)", re.I)
_SMOOTH = re.compile(r"\bsmooth(?:ly)?(?:[\s-]+margin\w*|[\s-]+contour\w*|[\s-]+marginated)?\b|\bwell[\s-]circumscribed\b|\bwell[\s-]defined\b", re.I)
_SHAPE = re.compile(r"\b(?:oval|ovoid|lentiform|lentiform|triangular|elliptical)\b", re.I)
_IRREGULAR = re.compile(r"\b(?:spiculat\w*|irregular\w*|lobulat\w*)\b", re.I)
SUSPICIOUS = (
    ("spiculation", r"\bspiculat\w*"),
    ("lymphadenopathy", r"\blymphadenopath\w*|\benlarged\s+(?:mediastinal\s+|hilar\s+)?lymph\s+nodes?\b"),
    ("metastatic disease", r"\bmetasta\w*"),
    ("ground-glass nodule doubling within a year", r"\bdoubl\w*\b[^.;]{0,40}\b(?:within|in\s+(?:less\s+than\s+)?)\s*(?:a|one|1|12\s+months?)\s*(?:year|yr)?"),
)


def _mm(dims: str, unit: str) -> float:
    """Mean diameter: the average of the long and short axes (the first two dimensions), one decimal."""
    vals = [float(d.replace(",", ".")) for d in re.findall(_NUM, dims)]
    factor = 10.0 if unit.lower().startswith("c") else 1.0
    mean = vals[0] if len(vals) == 1 else (vals[0] + vals[1]) / 2
    return round(mean * factor, 2)


def split_nodules(text: str) -> list[tuple[str, str]]:
    """[(label, text)]: one entry per numbered nodule ("Nodule 1:", "1.") or the whole report."""
    parts = [p.strip() for p in _NODULE_SPLIT.split(text or "") if p.strip()]
    if len(parts) <= 1:
        return [("Nodule 1", (text or "").strip())]
    return [(f"Nodule {i}", p) for i, p in enumerate(parts, 1)]


def _matches(patterns, text: str) -> list[str]:
    return [name for name, pat in patterns if re.search(pat, text, re.I)]


def _evidence(pattern: str, text: str) -> str:
    m = re.search(pattern, text, re.I)
    if not m:
        return ""
    for sent in _SENT.split(text):
        if m.group(0).lower() in sent.lower():
            return sent.strip()
    return m.group(0)


def extract(text: str) -> dict:
    """Variables for one nodule. Returns {"values": {...}, "evidence": {...}}."""
    raw = text or ""
    clean = _NEGATION.sub(" ", raw)
    without_solid_part = re.sub(_SOLID_PART + r"[^.;\n]{0,40}", " ", clean, flags=re.I)

    types = _matches(TYPE_PATTERNS, without_solid_part)
    if "part_solid" not in types and re.search(_SOLID_PART, clean, re.I) and "ground_glass" in types:
        types = ["part_solid"]                          # ground glass with a solid component is part-solid
    if "juxtapleural" in types and "solid" in types:
        types.remove("solid")                           # a juxtapleural nodule is a solid nodule
    if "part_solid" in types and "solid" in types and not re.search(r"\bsolid\s+or\b|\bor\s+solid\b", without_solid_part, re.I):
        types.remove("solid")
    nodule_type = types[0] if len(types) == 1 else (types if types else NOT_DOCUMENTED)

    sc_hits = _matches(_SC_CONTEXT, clean)
    no_sc = re.sub(r"|".join(p for _, p in _SC_CONTEXT), " ", clean, flags=re.I)
    ctx_text = _NO_GROWTH.sub(" stable ", no_sc)
    ctx = _matches(CONTEXT_PATTERNS, ctx_text)
    if "new" in ctx and "baseline" in ctx:
        ctx.remove("baseline")                          # "new since baseline" describes a new nodule
    context = ctx[0] if len(ctx) == 1 else (ctx if ctx else NOT_DOCUMENTED)
    sc_context = sc_hits[0] if len(sc_hits) == 1 else (sc_hits if sc_hits else NOT_DOCUMENTED)

    solid_mm, solid_span = None, None
    for pat in _SOLID_SIZE:
        m = pat.search(clean)
        if m:
            solid_mm, solid_span = _mm(m.group("dims"), m.group("unit")), (m.start("dims"), m.end("dims"))
            break
    size_mm, size_ev = None, ""
    for m in _SIZE.finditer(clean):
        if solid_span and m.start("dims") == solid_span[0]:
            continue
        size_mm, size_ev = _mm(m.group("dims"), m.group("unit")), m.group(0)
        break

    if _BENIGN.search(clean):
        benign = UNCERTAIN if _HEDGE.search(_evidence(_BENIGN.pattern, clean)) else PRESENT
    elif _BENIGN_ABSENT.search(raw):
        benign = ABSENT
    else:
        benign = NOT_DOCUMENTED

    if _IRREGULAR.search(clean):
        morph = ABSENT
    elif _SMOOTH.search(clean) and _SHAPE.search(clean):
        morph = PRESENT
    else:
        morph = NOT_DOCUMENTED

    suspicious = _matches(SUSPICIOUS, clean)
    values = {"nodule_type": nodule_type, "context": context, "solid_component_context": sc_context,
              "benign_features": benign, "juxtapleural_morphology": morph, "suspicious_features": suspicious,
              "solid_component_mm": solid_mm}
    evidence = {"nodule_type": _evidence("|".join(p for _, p in TYPE_PATTERNS), without_solid_part),
                "context": _evidence("|".join(p for _, p in CONTEXT_PATTERNS), ctx_text),
                "size_mm": size_ev}
    return {"values": values, "size_mm": size_mm, "evidence": evidence}
