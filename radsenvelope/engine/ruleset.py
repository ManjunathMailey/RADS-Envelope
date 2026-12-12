"""
Versioned, machine-readable categorisation rules.

A rule file declares a reporting system as data:

  variables      named inputs: features (present / absent / uncertain / not documented),
                 categorical variables and measurements, each with its own policy
  derived        named values computed from variables (a count, a combined condition)
  scope gates    deferrals checked before any categorisation (text gates in the extractor,
                 variable deferrals here); a deferral is never outranked by a category
  rules          a list of rules, each a condition on named variables and a category
  precedence     how matching rules combine: single_match (exactly one rule fires, checked
                 exhaustively at load time) or highest_category (every rule that fires is
                 collected and the most suspicious category is assigned)
  adjustments    steps applied after the rule category (LI-RADS ancillary features)
  policies       unresolved_policy and missing_variable_policy, stated per system

One interpreter reads every system. `evaluate` returns the outcome for fully resolved
values; `categorize` and `trace` keep the LI-RADS call shape used across the code base.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import cached_property, lru_cache
from itertools import product
from pathlib import Path

import yaml

RULES_DIR = Path(__file__).resolve().parents[1] / "rules"
DEFAULT_RULESET = "lirads_ct_mri_v2018.yaml"
LUNGRADS_RULESET = "lungrads_ct_v2022.yaml"
SYSTEM_FILES = {"lirads": DEFAULT_RULESET, "lungrads": LUNGRADS_RULESET}

# LI-RADS names used across the code base (extraction schema, prompts, UI). The LI-RADS rule
# file declares the same variables; tests check that the two agree.
FEATURES = ("aphe", "washout", "capsule", "growth", "af_malignant", "af_benign")
MAJOR_FEATURES = ("aphe", "washout", "capsule", "growth")
FEATURE_LABELS = {
    "aphe": "Nonrim arterial phase hyperenhancement",
    "washout": "Nonperipheral washout",
    "capsule": "Enhancing capsule",
    "growth": "Threshold growth",
    "af_malignant": "Ancillary features favouring malignancy",
    "af_benign": "Ancillary features favouring benignity",
}
SHORT_LABELS = {
    "aphe": "APHE", "washout": "washout", "capsule": "capsule", "growth": "threshold growth",
    "af_malignant": "AF-malignancy", "af_benign": "AF-benignity",
}

DEFER = "defer"
PRECEDENCES = ("single_match", "highest_category")
MISSING_POLICIES = ("required_always", "required_when_outcome_depends")
KINDS = ("feature", "categorical", "measurement", "evidence_list")
COMPARATORS = {"lt": lambda a, b: a < b, "lte": lambda a, b: a <= b,
               "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b}


class RuleSetError(ValueError):
    """Raised when a rule file is incomplete or inconsistent."""


def rank(category: str) -> int:
    """LI-RADS category rank (LR-1 .. LR-5). For any system use RuleSet.rank."""
    return int(category.split("-")[1])


@dataclass(frozen=True)
class Outcome:
    """The result of evaluating fully resolved values: a category, or a deferral with its reason."""
    category: str                      # a category code, or DEFER
    reason: str = ""                   # deferral reason
    rules: tuple = ()                  # ids of the rules (or the deferral) that fired

    @property
    def deferred(self) -> bool:
        return self.category == DEFER


def round_measurement(value: float, decimals: int | None) -> float:
    """Round half up to the declared number of decimals (Lung-RADS: one decimal before comparing)."""
    if decimals is None or value is None:
        return value
    q = Decimal(1).scaleb(-decimals)
    return float(Decimal(str(value)).quantize(q, rounding=ROUND_HALF_UP))


@dataclass(frozen=True, eq=False)
class RuleSet:
    raw: dict

    # ---------- construction ----------
    @classmethod
    def load(cls, name: str = DEFAULT_RULESET) -> "RuleSet":
        with open(RULES_DIR / name, encoding="utf-8") as fh:
            rs = cls(yaml.safe_load(fh))
        rs.validate()
        return rs

    def validate(self) -> None:
        r = self.raw
        for key in ("system", "version", "format", "precedence", "variables", "rules", "management",
                    "category_meaning", "category_order", "unresolved_policy", "missing_variable_policy"):
            if key not in r:
                raise RuleSetError(f"missing key: {key}")
        if r["format"] != "rule_list/1":
            raise RuleSetError("format must be 'rule_list/1'")
        if r["precedence"] not in PRECEDENCES:
            raise RuleSetError(f"precedence must be one of {PRECEDENCES}")
        if r["missing_variable_policy"] not in MISSING_POLICIES:
            raise RuleSetError(f"missing_variable_policy must be one of {MISSING_POLICIES}")
        for name, spec in r["variables"].items():
            if spec.get("kind") not in KINDS:
                raise RuleSetError(f"variable {name}: kind must be one of {KINDS}")
            if spec["kind"] == "categorical" and not spec.get("values"):
                raise RuleSetError(f"variable {name}: a categorical variable needs values")
            limit = spec.get("not_greater_than")
            if limit is not None and r["variables"].get(limit, {}).get("kind") != "measurement":
                raise RuleSetError(f"variable {name}: not_greater_than must name a measurement")
        if "growth" in r["variables"]:
            if "growth" not in r:
                raise RuleSetError("missing key: growth (a threshold-growth feature needs its definition)")
            self._validate_growth(r["growth"])
        known = set(r["variables"]) | set(r.get("derived", {}))
        ids = [rule.get("id") for rule in r["rules"]] + [d.get("id") for d in r.get("deferrals", [])]
        if len(ids) != len(set(ids)) or not all(ids):
            raise RuleSetError("every rule and deferral needs a unique id")
        for rule in r["rules"] + r.get("deferrals", []):
            for var in self._referenced(rule["when"]):
                if var not in known:
                    raise RuleSetError(f"rule {rule['id']}: unknown variable {var}")
        for rule in r["rules"]:
            if rule.get("category") not in r["category_order"]:
                raise RuleSetError(f"rule {rule['id']}: category {rule.get('category')} not in category_order")
        for d in r.get("deferrals", []):
            if not d.get("reason"):
                raise RuleSetError(f"deferral {d['id']}: a reason is required")
        self._validate_coverage()
        reachable = {rule["category"] for rule in r["rules"]}
        for adj in r.get("adjustments", []):
            lo, hi = self.rank(adj["floor"]), max(self.rank(c) for c in reachable)
            reachable.update(c for c in r["category_order"] if lo <= self.rank(c) <= hi)
        if r.get("deferrals") or r.get("post_checks") or r["precedence"] == "highest_category":
            reachable.add(DEFER)
        for c in reachable:
            if c not in r["management"]:
                raise RuleSetError(f"no management entry for {c}")
            if c not in r["category_meaning"]:
                raise RuleSetError(f"no category_meaning entry for {c}")

    @staticmethod
    def _validate_growth(g) -> None:
        if not isinstance(g, dict):
            raise RuleSetError("growth must be a mapping")
        for key in ("threshold_percent", "threshold_max_days", "stability_min_days"):
            v = g.get(key)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                raise RuleSetError(f"growth.{key} must be a positive number")
        if g["stability_min_days"] <= g["threshold_max_days"]:
            raise RuleSetError("growth.stability_min_days must exceed growth.threshold_max_days")
        mods = g.get("valid_prior_modalities")
        if not mods or not isinstance(mods, list) or not all(isinstance(m, str) and m for m in mods):
            raise RuleSetError("growth.valid_prior_modalities must be a non-empty list of names")
        if g.get("unequivocal_change") != "size_tolerance":
            raise RuleSetError("growth.unequivocal_change must be 'size_tolerance'")

    @classmethod
    def _referenced(cls, cond: dict) -> set:
        out = set()
        for key, val in cond.items():
            if key in ("all", "any"):
                for c in val:
                    out |= cls._referenced(c)
            elif key == "not":
                out |= cls._referenced(val)
            else:
                out.add(key)
        return out

    def domain(self):
        """Every combination of resolved values the rules can see: features true/false, categorical
        values, and one representative per measurement bucket. A variable is set to None where its
        applies_when does not hold."""
        names, choices = [], []
        for name, spec in self.variables.items():
            kind = spec["kind"]
            if kind == "feature":
                names.append(name)
                choices.append((False, True))
            elif kind == "categorical":
                names.append(name)
                choices.append(tuple(spec["values"]))
            elif kind == "measurement":
                cuts = self.cutoffs_for(name)
                reps = [cuts[0] / 2] + [(a + b) / 2 for a, b in zip(cuts, cuts[1:])] + [cuts[-1] + 1] if cuts else [1.0]
                reps += list(cuts)                                    # a value equal to a cut-off
                names.append(name)
                choices.append(tuple(sorted(set(reps))))
        for combo in product(*choices):
            values = dict(zip(names, combo))
            ok = True
            for name, spec in self.variables.items():
                if name in values and not self.applies(name, values):
                    values[name] = None
                limit = spec.get("not_greater_than")
                if limit and values.get(name) is not None and values.get(limit) is not None \
                        and values[name] > values[limit]:
                    ok = False
            if ok:
                yield values

    def _validate_coverage(self) -> None:
        seen, problems = set(), []
        for values in self.domain():
            key = tuple(sorted(values.items(), key=lambda kv: kv[0]))
            if key in seen:
                continue
            seen.add(key)
            if self._deferral(values):
                continue
            fired = self._fired(values)
            if (self.raw["precedence"] == "single_match" and len(fired) != 1) or not fired:
                problems.append((dict(values), [r["id"] for r in fired]))
            if len(problems) > 5:
                break
        if problems:
            v, fired = problems[0]
            what = "no rule and no deferral covers" if not fired else f"single_match violated: {len(fired)} rules fire for"
            raise RuleSetError(f"{what} {v} ({fired})")

    # ---------- metadata ----------
    @property
    def label(self) -> str:
        return f"{self.raw['system']} {self.raw.get('modality', '')} v{self.raw['version']}".replace("  ", " ")

    @property
    def system(self) -> str:
        return self.raw["system"]

    @property
    def variables(self) -> dict:
        return self.raw["variables"]

    @cached_property
    def feature_names(self) -> tuple:
        return tuple(n for n, s in self.variables.items() if s["kind"] == "feature")

    @cached_property
    def primary_measurement(self) -> str:
        return self.raw.get("primary_measurement", "size_mm")

    @property
    def cutoffs(self) -> list[float]:
        """Cut-offs of the primary measurement."""
        return self.cutoffs_for(self.primary_measurement)

    @lru_cache(maxsize=None)  # noqa: B019 - one RuleSet per file, cached by get_ruleset
    def cutoffs_for(self, name: str) -> list[float]:
        spec = self.variables[name]
        if "cutoffs_mm" in spec:
            return [float(c) for c in spec["cutoffs_mm"]]
        found = set()

        def walk(cond):
            for key, val in cond.items():
                if key in ("all", "any"):
                    for c in val:
                        walk(c)
                elif key == "not":
                    walk(val)
                elif key == name and isinstance(val, dict):
                    found.update(float(v) for op, v in val.items() if op in COMPARATORS)
        for rule in self.raw["rules"] + self.raw.get("deferrals", []):
            walk(rule["when"])
        for d in self.raw.get("derived", {}).values():
            for c in d.get("any_of", []) + d.get("all_of", []):
                walk(c)
        return sorted(found)

    def step_for(self, name: str) -> float:
        spec = self.variables[name]
        if "below_cutoff_step_mm" in spec:
            return float(spec["below_cutoff_step_mm"])
        dec = spec.get("round_decimals")
        return 10.0 ** -dec if dec is not None else 0.01

    def tolerance_for(self, name: str) -> float:
        return float(self.variables[name].get("tolerance_mm", 0.0))

    @property
    def bucket_names(self) -> list[str]:
        """Bucket labels of the primary measurement (declared, or built from the cut-offs)."""
        spec = self.variables[self.primary_measurement]
        if spec.get("bucket_names"):
            return list(spec["bucket_names"])
        cuts = self.cutoffs
        reps = [cuts[0] / 2] + [(a + b) / 2 for a, b in zip(cuts, cuts[1:])] + [cuts[-1] + 1]
        return [self.bucket(r) for r in reps]

    @property
    def ancillary(self) -> dict | None:
        """The one-step adjustment in its published form (LI-RADS ancillary features), or None."""
        adj = next((a for a in self.raw.get("adjustments", []) if a.get("kind") == "one_step"), None)
        if adj is None:
            return None
        return {"upgrade_ceiling": adj["ceiling"], "downgrade_floor": adj["floor"], "conflicting": adj["both"]}

    @property
    def categories(self) -> list[str]:
        return [c for c in self.raw["category_order"] if c in self.raw["management"]]

    def rank(self, category: str) -> int:
        """Order of suspicion; a deferral ranks above every category (it is never outranked)."""
        order = self.raw["category_order"]
        return len(order) if category == DEFER else order.index(category)

    def management(self, category: str) -> str:
        return self.raw["management"][category]

    def meaning(self, category: str) -> str:
        return self.raw["category_meaning"][category]

    def defer_keywords(self) -> dict:
        return self.raw.get("defer_keywords", {})

    def defer_patterns(self) -> list:
        return self.raw.get("defer_patterns", [])

    def defer_conditions(self) -> list:
        return self.raw.get("defer_conditions", [])

    @property
    def revision(self) -> str:
        return str(self.raw.get("revision", ""))

    @property
    def growth(self) -> dict:
        return self.raw["growth"]

    # ---------- decision ----------
    def bucket_for(self, name: str, value: float) -> str:
        spec = self.variables[name]
        cuts = self.cutoffs_for(name)
        value = round_measurement(value, spec.get("round_decimals"))
        names = spec.get("bucket_names")
        for i, cut in enumerate(cuts):
            if value < cut:
                if names:
                    return names[i]
                return f"<{cut:g}" if i == 0 else f"{cuts[i - 1]:g}-<{cut:g}"
        return names[-1] if names else f">={cuts[-1]:g}"

    def bucket(self, size_mm: float) -> str:
        return self.bucket_for(self.primary_measurement, size_mm)

    def applies(self, name: str, values: dict) -> bool:
        cond = self.variables[name].get("applies_when")
        return True if not cond else self._holds(cond, values)

    def _value(self, name: str, values: dict):
        if name in self.raw.get("derived", {}):
            return self._derived(name, values)
        v = values.get(name)
        spec = self.variables.get(name, {})
        if spec.get("kind") == "measurement" and v is not None:
            return round_measurement(v, spec.get("round_decimals"))
        return v

    def _derived(self, name: str, values: dict):
        d = self.raw["derived"][name]
        if "count_present" in d:
            return sum(bool(values.get(k)) for k in d["count_present"])
        if "any_of" in d:
            return any(self._holds(c, values) for c in d["any_of"])
        if "all_of" in d:
            return all(self._holds(c, values) for c in d["all_of"])
        raise RuleSetError(f"derived {name}: unknown form")

    def _holds(self, cond: dict, values: dict) -> bool:
        for key, want in cond.items():
            if key == "all":
                if not all(self._holds(c, values) for c in want):
                    return False
            elif key == "any":
                if not any(self._holds(c, values) for c in want):
                    return False
            elif key == "not":
                if self._holds(want, values):
                    return False
            else:
                have = self._value(key, values)
                if isinstance(want, dict):
                    if "in" in want and have not in want["in"]:
                        return False
                    if "not_in" in want and have in want["not_in"]:
                        return False
                    if "at_least" in want and (have is None or have < want["at_least"]):
                        return False
                    for op, fn in COMPARATORS.items():
                        if op in want and (have is None or not fn(have, want[op])):
                            return False
                elif have != want:
                    return False
        return True

    def _deferral(self, values: dict) -> dict | None:
        for d in self.raw.get("deferrals", []):
            if self._holds(d["when"], values):
                return d
        return None

    def _fired(self, values: dict) -> list[dict]:
        return [rule for rule in self.raw["rules"] if self._holds(rule["when"], values)]

    def evaluate(self, values: dict) -> Outcome:
        """Outcome for fully resolved values. Variable deferrals run first and are never outranked;
        then the rules, combined by the declared precedence; then the adjustments."""
        d = self._deferral(values)
        if d:
            return Outcome(DEFER, d["reason"], (d["id"],))
        fired = self._fired(values)
        if not fired:
            return Outcome(DEFER, self.raw.get("no_rule_reason", "No rule of the categorisation table covers this "
                                               "combination."), ())
        if self.raw["precedence"] == "single_match":
            if len(fired) != 1:
                raise RuleSetError(f"single_match violated at run time: {[r['id'] for r in fired]}")
            category = fired[0]["category"]
        else:
            category = max((r["category"] for r in fired), key=self.rank)
        for adj in self.raw.get("adjustments", []):
            category = self._adjust(adj, category, values)[0]
        return Outcome(category, "", tuple(r["id"] for r in fired if r["category"] == category or
                                           self.raw["precedence"] == "single_match"))

    def _adjust(self, adj: dict, category: str, values: dict) -> tuple[str, str]:
        """One-step adjustment (LI-RADS ancillary features)."""
        if adj.get("kind") != "one_step":
            raise RuleSetError(f"unknown adjustment kind: {adj.get('kind')}")
        up, down = bool(values.get(adj["raise_when"])), bool(values.get(adj["lower_when"]))
        order = self.raw["category_order"]
        r = self.rank(category)
        if up and down:
            return category, "Both kinds present: no adjustment"
        if up:
            if r < self.rank(adj["ceiling"]):
                return order[r + 1], f"Favouring malignancy: upgrade by one (ceiling {adj['ceiling']})"
            return category, f"Favouring malignancy: already at or above ceiling {adj['ceiling']}"
        if down:
            if r > self.rank(adj["floor"]):
                return order[r - 1], "Favouring benignity: downgrade by one"
            return category, f"Favouring benignity: already at floor {adj['floor']}"
        return category, "None applied"

    def _values(self, f: dict, size_mm) -> dict:
        return {**f, self.primary_measurement: size_mm}

    def categorize(self, f: dict, size_mm: float) -> str:
        """Category for resolved values (LI-RADS: the six features and the size); DEFER when a
        variable deferral fires."""
        return self.evaluate(self._values(f, size_mm)).category

    def rule_category(self, f: dict, size_mm: float) -> tuple[str, dict]:
        """The category of the matching rule before adjustments, and the rule itself."""
        values = self._values(f, size_mm)
        fired = self._fired(values)
        if self.raw["precedence"] == "single_match":
            return fired[0]["category"], fired[0]
        best = max(fired, key=lambda r: self.rank(r["category"]))
        return best["category"], best

    @property
    def core_table(self) -> dict:
        """The LI-RADS diagnostic table as a grid (APHE row x size bucket x 0 / 1 / 2+ additional
        features), rebuilt from the rule list; the special cell is shown as a mapping."""
        t = self.raw.get("trace", {})
        if t.get("style") != "feature_table":
            raise RuleSetError("core_table is defined only for a feature_table rule file")
        row_var, count_var = t["row"]["variable"], t["count"]["derived"]
        counted = self.raw["derived"][count_var]["count_present"]
        special = t["special"]["variable"]
        cuts = self.cutoffs
        reps = [cuts[0] / 2] + [(a + b) / 2 for a, b in zip(cuts, cuts[1:])] + [cuts[-1] + 1]
        out = {}
        for key, flag in ((t["row"]["table_key_present"], True), (t["row"]["table_key_absent"], False)):
            rows = {}
            for size in reps:
                cells = []
                for n in range(3):
                    present = counted[:n]
                    f = {k: False for k in self.feature_names}
                    f.update({row_var: flag, **{k: True for k in present}})
                    cat, _ = self.rule_category(f, size)
                    if n == 1:
                        alt = {k: False for k in self.feature_names}
                        alt.update({row_var: flag, special: True})
                        other = {k: False for k in self.feature_names}
                        other.update({row_var: flag, next(k for k in counted if k != special): True})
                        a, b = self.rule_category(alt, size)[0], self.rule_category(other, size)[0]
                        if a != b:
                            cat = {t["special"]["key_present"]: a, t["special"]["key_otherwise"]: b}
                    cells.append(cat)
                rows[self.bucket(size)] = cells
            out[key] = rows
        return out

    def trace(self, f: dict, size_mm: float) -> list[dict]:
        """Ordered rule steps that produce the category; rendered as the decision path in the UI."""
        t = self.raw.get("trace", {})
        if t.get("style") == "feature_table":
            return self._feature_table_trace(f, size_mm, t)
        return self._rule_trace(f, size_mm)

    def _feature_table_trace(self, f: dict, size_mm: float, t: dict) -> list[dict]:
        row, cnt = t["row"], t["count"]
        values = self._values(f, size_mm)
        core, rule = self.rule_category(f, size_mm)
        final, note = core, "None applied"
        for adj in self.raw.get("adjustments", []):
            final, note = self._adjust(adj, final, values)
        bucket = self.bucket(size_mm)
        counted = [k for k in self.raw["derived"][cnt["derived"]]["count_present"] if f[k]]
        n = len(counted)
        on = f[row["variable"]]
        return [
            {"step": row["step"], "value": row["present"] if on else row["absent"], "detail": row["detail"]},
            {"step": t["size_step"], "value": f"{size_mm:g} mm -> {bucket} mm",
             "detail": f"Cut-offs at {', '.join(f'{c:g}' for c in self.cutoffs)} mm"},
            {"step": cnt["step"],
             "value": f"{n} ({', '.join(SHORT_LABELS[k] for k in counted)})" if n else "0 (none)",
             "detail": cnt["detail"]},
            {"step": t["table_step"], "value": core,
             "detail": f"{bucket} mm, {row['short_present'] if on else row['short_absent']}, {min(n, 2)}"
                       f"{'+' if n >= 2 else ''} feature(s)"
                       + (f"; special cell: {rule['special']}" if rule.get("special") else "")},
            {"step": t["adjust_step"], "value": final, "detail": note},
        ]

    def _rule_trace(self, values: dict, size_mm=None) -> list[dict]:
        values = self._values(values, size_mm) if size_mm is not None else dict(values)
        steps = []
        for name, spec in self.variables.items():
            if spec["kind"] == "evidence_list" or values.get(name) is None and not self.applies(name, values):
                continue
            v = values.get(name)
            if spec["kind"] == "measurement" and v is not None:
                shown = f"{round_measurement(v, spec.get('round_decimals')):g} mm -> {self.bucket_for(name, v)} mm"
            elif spec["kind"] == "feature":
                shown = "present" if v else "absent"
            else:
                shown = str(v).replace("_", " ")
            steps.append({"step": spec.get("label", name), "value": shown, "detail": spec.get("detail", "")})
        out = self.evaluate(values)
        if out.deferred:
            steps.append({"step": "Deferred", "value": DEFER, "detail": out.reason})
        else:
            rules = [r for r in self.raw["rules"] if r["id"] in out.rules]
            detail = "; ".join(r.get("text", r["id"]) for r in rules)
            if self.raw["precedence"] == "highest_category" and len(self._fired(values)) > 1:
                detail += " (several rules fired; the highest category wins)"
            steps.append({"step": "Rule", "value": out.category, "detail": detail})
        return steps


@lru_cache(maxsize=8)
def get_ruleset(name: str = DEFAULT_RULESET) -> RuleSet:
    return RuleSet.load(name)
