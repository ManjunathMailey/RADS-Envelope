"""
Certainty Envelope.

Given an observation whose inputs may be unresolved (a feature present, absent, uncertain or
not documented; a categorical variable hedged between named values or not documented; a
measurement known only within a tolerance, or missing), compute:

  * the official point category, by the rule file's own unresolved policy (LI-RADS: the ACR
    tie-break, an uncertain feature is treated as absent),
  * the envelope: the exact set of outcomes reachable over every completion of the unresolved
    inputs, including a deferral where a completion falls outside the table (Lung-RADS),
  * for each reachable outcome, a minimal witness (the fewest assumptions that reach it),
  * the management classes the envelope spans and whether it is decision-critical,
  * decisive questions ranked by expected reduction in management classes,
  * single-feature counterfactuals ("what flips it").

One interpreter serves every rule file. The domain is small (a few booleans, a few categorical
values, a handful of size points per measurement), so the envelope is computed by exact
enumeration, not approximation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

from .ruleset import DEFAULT_RULESET, FEATURE_LABELS, RuleSet, get_ruleset, round_measurement

PRESENT, ABSENT, UNCERTAIN, NOT_DOCUMENTED = "present", "absent", "uncertain", "not_documented"
STATES = (PRESENT, ABSENT, UNCERTAIN, NOT_DOCUMENTED)

# LI-RADS questions (also declared per variable in the rule file).
QUESTIONS = {
    "aphe": "Is there nonrim arterial phase hyperenhancement?",
    "washout": "Is the washout real and nonperipheral?",
    "capsule": "Is there an enhancing capsule?",
    "growth": "Is there threshold growth compared with prior imaging?",
    "af_malignant": "Are ancillary features favouring malignancy present?",
    "af_benign": "Are ancillary features favouring benignity present?",
}


@dataclass
class Observation:
    features: dict                      # variable -> state / value (every input except the primary size)
    size_mm: float | None
    size_tolerance_mm: float = 2.0
    high_risk: bool = True
    defer_reasons: list = field(default_factory=list)
    label: str = "Observation 1"
    rules: str | None = None            # rule file name; None means LI-RADS


def _rs(obs: Observation, ruleset: RuleSet | None) -> RuleSet:
    return ruleset or get_ruleset(obs.rules or DEFAULT_RULESET)


def resolved(feature: str, state: str) -> bool | None:
    """LI-RADS: True/False for a settled feature, None for one the envelope must enumerate.
    Ancillary features are optional in LI-RADS: not documented means not used."""
    if feature.startswith("af_") and state == NOT_DOCUMENTED:
        return False
    return {PRESENT: True, ABSENT: False}.get(state)


def _feature(spec: dict, state) -> bool | None:
    if state == NOT_DOCUMENTED and spec.get("not_documented") == "absent":
        return False
    return {PRESENT: True, ABSENT: False}.get(state)


def _categorical(spec: dict, state) -> tuple[str, list]:
    """('resolved' | 'hedged' | 'missing', candidate values)."""
    values = list(spec["values"])
    if isinstance(state, (list, tuple, set)):
        cands = [v for v in values if v in state]
        if len(cands) == 1:
            return "resolved", cands
        return ("hedged", cands) if cands else ("missing", values)
    if state in values:
        return "resolved", [state]
    return "missing", values


def _measurement(obs: Observation, rs: RuleSet, name: str):
    return obs.size_mm if name == rs.primary_measurement else obs.features.get(name)


def size_points(size: float, tolerance: float, cutoffs: list[float], step: float = 0.01,
                decimals: int | None = None) -> list[float]:
    """Representative sizes covering every bucket that the interval [size-tol, size+tol] touches.
    With declared rounding, cut-offs are compared with the rounded ends of the interval."""
    lo, hi = max(size - tolerance, 0.1), size + tolerance
    lo_c, hi_c = (round_measurement(lo, decimals), round_measurement(hi, decimals)) if decimals is not None else (lo, hi)
    pts = {size, lo, hi}
    for c in cutoffs:
        if lo_c < c <= hi_c:
            pts.update({c - step, c})
    return sorted(pts)


def _range_points(hi: float, cutoffs: list[float], step: float) -> list[float]:
    """Representative values for a missing measurement in (0, hi]."""
    lo = 0.1
    pts = {lo, hi}
    for c in cutoffs:
        if lo < c <= hi:
            pts.update({c - step, c})
    return sorted(p for p in pts if p <= hi)


def _measure_points(obs: Observation, rs: RuleSet, name: str, values: dict, fixed: dict, tolerances: dict,
                    exact: bool) -> list:
    spec = rs.variables[name]
    key = "size" if name == rs.primary_measurement else name
    if key in fixed:
        return [fixed[key]]
    if not rs.applies(name, values):
        return [None]
    v = _measurement(obs, rs, name)
    cuts, step, dec = rs.cutoffs_for(name), rs.step_for(name), spec.get("round_decimals")
    limit_name = spec.get("not_greater_than")
    limit = values.get(limit_name) if limit_name else None
    if v is None:
        hi = limit if limit is not None else (cuts[-1] + 1 if cuts else 1.0)
        return _range_points(hi, cuts, step)
    if exact:
        pts = [v]
    else:
        tol = tolerances.get(name, obs.size_tolerance_mm if name == rs.primary_measurement else rs.tolerance_for(name))
        pts = size_points(v, tol, cuts, step, dec)
    if limit is not None:
        kept = [p for p in pts if p <= limit]
        pts = kept or [min(v, limit)]
    return pts


def _space(obs: Observation, rs: RuleSet, fixed: dict | None = None, tolerances: dict | None = None,
           exact: bool = False, point_features: bool = False, hedged: dict | None = None):
    """Yield (values, size) for every completion. values holds every variable except the primary size.
    Order: categorical values, then feature completions, then sizes, then other measurements."""
    fixed, tolerances, hedged = fixed or {}, tolerances or {}, hedged or {}
    variables = rs.variables
    base = {}
    open_feats = []
    for name, spec in variables.items():
        if spec["kind"] == "feature":
            v = fixed[name] if name in fixed else _feature(spec, obs.features.get(name, NOT_DOCUMENTED))
            if v is None:
                if point_features:
                    v = False
                else:
                    open_feats.append(name)
            base[name] = v
        elif spec["kind"] == "evidence_list":
            base[name] = list(obs.features.get(name) or [])
    cats = [n for n, s in variables.items() if s["kind"] == "categorical"]
    extra = [n for n, s in variables.items() if s["kind"] == "measurement" and n != rs.primary_measurement]

    def cat_choices(i, values):
        if i == len(cats):
            yield dict(values)
            return
        name = cats[i]
        if not rs.applies(name, values):
            choices = [None]
        elif name in fixed:
            choices = [fixed[name]]
        elif name in hedged:
            choices = [hedged[name]]
        else:
            choices = _categorical(variables[name], obs.features.get(name, NOT_DOCUMENTED))[1]
        for c in choices:
            values[name] = c
            yield from cat_choices(i + 1, values)
        values.pop(name, None)

    def measures(j, values, size):
        if j == len(extra):
            yield dict(values)
            return
        name = extra[j]
        scope = {**values, rs.primary_measurement: size}
        for p in _measure_points(obs, rs, name, scope, fixed, tolerances, exact):
            values[name] = p
            yield from measures(j + 1, values, size)
        values.pop(name, None)

    for cat_values in cat_choices(0, {}):
        for combo in product((False, True), repeat=len(open_feats)):
            f = dict(base)
            f.update(cat_values)
            f.update(zip(open_feats, combo))
            for s in _measure_points(obs, rs, rs.primary_measurement, f, fixed, tolerances, exact):
                for values in measures(0, f, s):
                    yield values, s


def completions(obs: Observation, fixed: dict | None = None, tolerance: float | None = None,
                ruleset: RuleSet | None = None):
    """Yield (values, size, assumptions) for every completion of the unresolved inputs; the
    assumptions are the features assumed present."""
    rs = _rs(obs, ruleset)
    tolerances = {} if tolerance is None else {rs.primary_measurement: tolerance}
    for values, s in _space(obs, rs, fixed, tolerances):
        assumed = [k for k in rs.feature_names
                   if values.get(k) and _feature(rs.variables[k], obs.features.get(k, NOT_DOCUMENTED)) is None
                   and k not in (fixed or {})]
        yield values, s, assumed


def _outcome(rs: RuleSet, values: dict, size):
    return rs.evaluate({**values, rs.primary_measurement: size})


def envelope(obs: Observation, fixed: dict | None = None, tolerance: float | None = None,
             ruleset: RuleSet | None = None, tolerances: dict | None = None) -> set[str]:
    rs = _rs(obs, ruleset)
    tols = dict(tolerances or {})
    if tolerance is not None:
        tols[rs.primary_measurement] = tolerance
    return {_outcome(rs, v, s).category for v, s in _space(obs, rs, fixed, tols)}


def _hedged_combos(obs: Observation, rs: RuleSet) -> list[dict]:
    names, choices = [], []
    for name, spec in rs.variables.items():
        if spec["kind"] == "categorical":
            status, cands = _categorical(spec, obs.features.get(name, NOT_DOCUMENTED))
            if status == "hedged":
                names.append(name)
                choices.append(cands)
    return [dict(zip(names, c)) for c in product(*choices)] or [{}]


def _missing(obs: Observation, rs: RuleSet, values: dict) -> list[str]:
    out = []
    for name, spec in rs.variables.items():
        if not rs.applies(name, values):
            continue
        if spec["kind"] == "categorical" and _categorical(spec, obs.features.get(name, NOT_DOCUMENTED))[0] == "missing":
            out.append(name)
        elif spec["kind"] == "measurement" and _measurement(obs, rs, name) is None:
            out.append(name)
    return out


def _depends(obs: Observation, rs: RuleSet) -> list[str]:
    """required_when_outcome_depends: the missing variables whose value changes the outcome in some
    completion. Every completion of the other unresolved inputs (uncertain features, hedged
    categorical values) is examined, holding every documented measurement at its documented value:
    the size tolerance widens the envelope but does not make a variable required. A missing
    measurement ranges over its declared constraint (solid component <= total diameter)."""
    prim = rs.primary_measurement
    groups: dict[tuple, tuple[set, list]] = {}
    for values, s in _space(obs, rs, exact=True):
        scope = {**values, prim: s}
        missing = _missing(obs, rs, scope)
        key = tuple(sorted((k, v) for k, v in scope.items()
                           if k not in missing and rs.variables.get(k, {}).get("kind") != "evidence_list"))
        cats, names = groups.setdefault(key, (set(), []))
        cats.add(_outcome(rs, values, s).category)
        names.extend(m for m in missing if m not in names)
    out = []
    for cats, names in groups.values():
        if len(cats) > 1:
            out.extend(m for m in names if m not in out)
    return out


def _point(obs: Observation, rs: RuleSet):
    """Point outcome by the declared unresolved policy: features by their tie-break, a hedged
    categorical value by the most suspicious candidate (a deferral is never outranked).
    Returns (outcome, values, size, depends); depends lists the missing variables the outcome
    depends on (not assignable when non-empty)."""
    depends = _depends(obs, rs) if rs.raw["missing_variable_policy"] == "required_when_outcome_depends" else []
    best = None
    for combo in _hedged_combos(obs, rs):
        for values, s in _space(obs, rs, exact=True, point_features=True, hedged=combo):
            out = _outcome(rs, values, s)
            if best is None or rs.rank(out.category) > rs.rank(best[0].category):
                best = (out, values, s)
    return (*best, depends)


def witnesses(obs: Observation, ruleset: RuleSet | None = None, point_values: dict | None = None,
              point_size=None) -> dict:
    """For each reachable outcome, the completion needing the fewest departures from the point
    assumption (features assumed present, a categorical value other than the point's, a measurement
    moved across a cut-off)."""
    rs = _rs(obs, ruleset)
    best: dict[str, tuple] = {}
    psize = obs.size_mm if point_size is None else point_size
    base_bucket = rs.bucket(psize)
    pv = point_values or {}
    open_feats = [k for k in rs.feature_names if _feature(rs.variables[k], obs.features.get(k, NOT_DOCUMENTED)) is None]
    cats = [n for n, s in rs.variables.items() if s["kind"] == "categorical"]
    extra = [n for n, s in rs.variables.items() if s["kind"] == "measurement" and n != rs.primary_measurement]
    for values, s in _space(obs, rs):
        c = _outcome(rs, values, s).category
        assumed = [k for k in open_feats if values.get(k)]
        moved_cats = [k for k in cats if values.get(k) is not None and values.get(k) != pv.get(k)]
        size_moved = rs.bucket(s) != base_bucket
        moved_meas = [k for k in extra if values.get(k) is not None and pv.get(k) is not None
                      and rs.bucket_for(k, values[k]) != rs.bucket_for(k, pv[k])]
        # a hedged input ("possible washout", "solid or part-solid") is a cheaper assumption than an undocumented one
        cost = sum(0.9 if obs.features.get(k) == UNCERTAIN else 1.0 for k in assumed) + (1.0 if size_moved else 0.0)
        cost += sum(0.9 if _categorical(rs.variables[k], obs.features.get(k))[0] == "hedged" else 1.0 for k in moved_cats)
        cost += float(len(moved_meas))
        if c not in best or cost < best[c][0]:
            best[c] = (cost, assumed, s if size_moved else None, [(k, values[k]) for k in moved_cats],
                       [(k, values[k]) for k in moved_meas])
    out = {}
    for c, (cost, assumed, s, mc, mm) in best.items():
        parts = [f"{rs.variables[k].get('short', k)} present" for k in assumed]
        parts += [f"{rs.variables[k].get('label', k).lower()} {str(v).replace('_', ' ')}" for k, v in mc]
        if s is not None:
            parts.append(f"measured {rs.bucket(s)} mm")
        parts += [f"{rs.variables[k].get('label', k).lower()} {rs.bucket_for(k, v)} mm" for k, v in mm]
        out[c] = {"assumptions": len(parts), "if": parts or ["as documented"]}
    return out


def _post_checks(obs: Observation, rs: RuleSet, point: str, env: set) -> tuple[str | None, list]:
    """Checks that run once the point and the envelope are known (Lung-RADS category 4X)."""
    notes = []
    for chk in rs.raw.get("post_checks", []):
        found = list(obs.features.get(chk["variable"]) or [])
        if not found:
            continue
        hit = set(chk["defer_if_any_in"])
        listed = ", ".join(found)
        if point in hit or env & hit:
            return chk["reason"].format(features=listed), notes
        notes.append(chk["note"].format(features=listed))
    return None, notes


def analyse(obs: Observation, ruleset: RuleSet | None = None) -> dict:
    rs = _rs(obs, ruleset)
    meta = {"rules": rs.label, "size_tolerance_mm": obs.size_tolerance_mm, "label": obs.label}
    extras = bool(rs.raw.get("result_extras"))
    if obs.defer_reasons:
        return {"status": "defer", "reasons": list(obs.defer_reasons), **meta}
    if rs.raw["missing_variable_policy"] == "required_always":
        for name, message in rs.raw.get("required_variables", {}).items():
            if _measurement(obs, rs, name) is None:
                return {"status": "not_assignable", "reasons": [message], **meta}
    gate = rs.raw.get("population_gate")
    if gate and gate.get("requires") == "high_risk" and not obs.high_risk:
        return {"status": "not_applicable", "reasons": [gate["reason"]], **meta}

    point_out, point_values, point_size, depends = _point(obs, rs)
    if depends:
        reasons = [f"{rs.variables[n].get('label', n)} is not documented, and the category depends on it."
                   for n in depends]
        return {"status": "not_assignable", "reasons": reasons, "missing": depends, **meta}
    if point_out.deferred:
        return {"status": "defer", "reasons": [point_out.reason], **meta}
    point = point_out.category
    size = obs.size_mm if obs.size_mm is not None else point_size

    mg = lambda cats: {rs.management(c) for c in cats}  # noqa: E731
    env = envelope(obs, ruleset=rs)
    late_defer, notes = _post_checks(obs, rs, point, env)
    if late_defer:
        return {"status": "defer", "reasons": [late_defer], **meta}
    management = mg(env)

    questions = []
    for k, spec in rs.variables.items():
        if spec["kind"] == "feature":
            if _feature(spec, obs.features.get(k, NOT_DOCUMENTED)) is not None:
                continue
            yes, no = envelope(obs, {k: True}, ruleset=rs), envelope(obs, {k: False}, ruleset=rs)
            gain = len(management) - (len(mg(yes)) + len(mg(no))) / 2
            questions.append({"feature": k, "question": spec.get("question", QUESTIONS.get(k, k)),
                              "if_yes": sorted(yes, key=rs.rank), "if_no": sorted(no, key=rs.rank),
                              "gain": round(gain, 2)})
        elif spec["kind"] == "categorical":
            status, cands = _categorical(spec, obs.features.get(k, NOT_DOCUMENTED))
            if status == "resolved" or not rs.applies(k, point_values):
                continue
            branches = {v: envelope(obs, {k: v}, ruleset=rs) for v in cands}
            gain = len(management) - sum(len(mg(e)) for e in branches.values()) / len(branches)
            questions.append({"feature": k, "question": spec.get("question", k),
                              "if_values": {v: sorted(e, key=rs.rank) for v, e in branches.items()},
                              "gain": round(gain, 2)})
    for k, spec in rs.variables.items():
        if spec["kind"] != "measurement" or _measurement(obs, rs, k) is None or not rs.applies(k, point_values):
            continue
        exact = envelope(obs, ruleset=rs, tolerances={k: 0.0})
        if len(mg(exact)) < len(management):
            questions.append({"feature": "size" if k == rs.primary_measurement else k,
                              "question": spec.get("remeasure_question", f"Re-measure: {spec.get('label', k)}."),
                              "if_exact": sorted(exact, key=rs.rank), "gain": float(len(management) - len(mg(exact)))})
    questions = sorted((q for q in questions if q["gain"] > 0), key=lambda q: -q["gain"])

    flips = []
    for k in rs.feature_names:
        spec = rs.variables[k]
        cur = _feature(spec, obs.features.get(k, NOT_DOCUMENTED))
        if cur is None:
            continue
        alt = dict(point_values)
        alt[k] = not cur
        c = rs.categorize(alt, size)
        if c != point:
            flips.append({"feature": k, "label": spec.get("label", FEATURE_LABELS.get(k, k)),
                          "to": ABSENT if cur else PRESENT, "category": c})

    unresolved = [k for k in rs.feature_names if _feature(rs.variables[k], obs.features.get(k, NOT_DOCUMENTED)) is None]
    unresolved += [k for k, s in rs.variables.items() if s["kind"] == "categorical" and rs.applies(k, point_values)
                   and _categorical(s, obs.features.get(k, NOT_DOCUMENTED))[0] != "resolved"]
    unresolved += [k for k, s in rs.variables.items() if s["kind"] == "measurement" and rs.applies(k, point_values)
                   and _measurement(obs, rs, k) is None]
    tie_break = [k for k in rs.feature_names if k in unresolved
                 and (rs.variables[k].get("role") == "major" or rs.variables[k].get("tie_break"))]
    prim = rs.primary_measurement
    near_cutoff = len({rs.bucket(s) for s in size_points(size, obs.size_tolerance_mm, rs.cutoffs, rs.step_for(prim),
                                                         rs.variables[prim].get("round_decimals"))}) > 1
    result = {
        "status": "assigned",
        "acr_category": point,
        "meaning": rs.meaning(point),
        "trace": rs.trace(point_values, size),
        "envelope": sorted(env, key=rs.rank),
        "witnesses": witnesses(obs, rs, point_values, size),
        "management": [{"category": c, "action": rs.management(c)} for c in sorted(env, key=rs.rank)],
        "decision_critical": len(management) > 1,
        "unresolved_features": unresolved,
        "tie_break_features": tie_break,
        "near_size_cutoff": near_cutoff,
        "decisive_questions": questions[:3],
        "what_flips_it": flips,
        **meta,
    }
    if extras:
        result["system"] = rs.system
        result["values"] = {k: v for k, v in point_values.items() if rs.variables.get(k, {}).get("kind") != "evidence_list"}
        result["values"][prim] = size
        defer_reasons = sorted({_outcome(rs, v, s).reason for v, s in _space(obs, rs) if _outcome(rs, v, s).deferred})
        if defer_reasons:
            result["envelope_deferrals"] = defer_reasons
        if notes:
            result["noted"] = notes
    return result
