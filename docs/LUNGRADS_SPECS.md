# Lung-RADS v2022 — verified specification for Phase 3

Source: ACR Lung-RADS v2022 assessment categories. Cross-checked against two independent
published copies; the numbers below agreed in both. Cite the ACR document in the YAML header.

Applies to: low-dose screening chest CT only. Not diagnostic chest CT.

---

## 1. The table

Variables the engine needs:

| Variable | Values |
| --- | --- |
| `nodule_type` | solid, part_solid, ground_glass, juxtapleural, airway, cyst |
| `context` | baseline, new, growing, stable |
| `size_mm` | mean diameter = average of long and short axis, one decimal place |
| `solid_component_mm` | part-solid nodules only, mean diameter of the solid part |

**Growth** is an increase in mean diameter of more than 1.5 mm. The published table states no
time window for that threshold; do not invent one. A nodule that crosses a higher size threshold
is reclassified by size even when it does not meet the growth definition.

### Category 1 — Negative
No nodules, or only nodules with benign features: complete, central, popcorn or concentric
calcification, or fat content.

### Category 2 — Benign

| Nodule type | Condition |
| --- | --- |
| solid | baseline and under 6 mm; or new and under 4 mm |
| part_solid | baseline and total mean diameter under 6 mm |
| ground_glass | under 30 mm at baseline, new, or growing; or 30 mm and over but unchanged or slowly growing |
| juxtapleural | under 10 mm at baseline or new, with smooth margins and an oval, lentiform or triangular shape |
| airway | subsegmental, at baseline, new, or stable |

### Category 3 — Probably benign

| Nodule type | Condition |
| --- | --- |
| solid | baseline and 6 to under 8 mm; or new and 4 to under 6 mm |
| part_solid | baseline, total 6 mm or more, solid component under 6 mm; or new with total under 6 mm |
| ground_glass | 30 mm or more, at baseline or new |
| cyst | a growing cystic component in a thick-walled cyst |

### Category 4A — Suspicious

| Nodule type | Condition |
| --- | --- |
| solid | baseline and 8 to under 15 mm; or new or growing and 6 to under 8 mm |
| part_solid | baseline, total 6 mm or more, solid component 6 to under 8 mm; or new or growing solid component under 4 mm |
| airway | segmental or more proximal, at baseline |
| cyst | thick-walled, multilocular; or a thin- or thick-walled cyst that becomes multilocular |

### Category 4B — Very suspicious

| Nodule type | Condition |
| --- | --- |
| solid | baseline and 15 mm or more; or new or growing and 8 mm or more |
| part_solid | baseline solid component 8 mm or more; or new or growing solid component 4 mm or more |
| airway | segmental or more proximal, stable or growing |
| cyst | growing wall thickness or nodularity; growing multilocular cyst; increased loculation or new opacity |
| any | a slow-growing solid or part-solid nodule that grows across several exams |

### Management

| Category | Management |
| --- | --- |
| 1 | Repeat screening low-dose CT in 12 months |
| 2 | Repeat screening low-dose CT in 12 months |
| 3 | Repeat low-dose CT in 6 months |
| 4A | Repeat low-dose CT in 3 months; PET/CT may be considered when the solid component is 8 mm or more |
| 4B | Diagnostic chest CT, with PET/CT considered when the solid component is 8 mm or more; tissue sampling and/or referral, depending on clinical assessment, patient preference and malignancy probability |

### Deferred — out of scope for the engine, handed back with the reason

| Case | Why |
| --- | --- |
| Category 0, incomplete | Prior CT not available, lungs not fully evaluable, or findings suggesting infection or inflammation. Needs the prior exam or a 1 to 3 month repeat |
| Category 4X | A category 3 or 4 nodule with extra features suspicious for cancer: spiculation, lymphadenopathy, metastatic disease, or a ground-glass nodule doubling within a year. Judgement, not a table lookup |
| Modifier S | A clinically significant finding unrelated to lung cancer. Follows the ACR Incidental Findings recommendations |
| Not a screening exam | Lung-RADS applies to low-dose screening CT only |

---

## 2. The design problem, and how to solve it

Lung-RADS is **not shaped like LI-RADS**. The LI-RADS table is keyed on one major feature
(APHE present or absent), then a size bucket, then a count of additional features. Lung-RADS is
keyed on nodule type, then exam context, then a size bucket, with a second size variable for
part-solid nodules. A table hard-wired to the LI-RADS shape cannot express it.

There are two ways forward.

**Option A, recommended — a declarative rule list.** Change the rule file format so a system is
an ordered list of rules, each with conditions on named variables and a resulting category.
Re-express LI-RADS in that format and prove it produces byte-identical results. Lung-RADS then
becomes a second rule list, not a second code path.

```yaml
variables:
  nodule_type: {kind: categorical, values: [solid, part_solid, ground_glass, juxtapleural, airway, cyst]}
  context:     {kind: categorical, values: [baseline, new, growing, stable]}
  size_mm:     {kind: measurement, tolerance_mm: 1.5}
  solid_component_mm: {kind: measurement, tolerance_mm: 1.5, applies_when: {nodule_type: part_solid}}

rules:
  - id: solid-baseline-lt6
    when: {nodule_type: solid, context: baseline, size_mm: {lt: 6}}
    category: "2"
  - id: solid-baseline-6to8
    when: {nodule_type: solid, context: baseline, size_mm: {gte: 6, lt: 8}}
    category: "3"
```

Why this is the right call: the claim we want to make in the paper is that the engine is a
general rule-table interpreter, not that we wrote a second if-else branch. Option A earns that
claim. It is also testable: every existing LI-RADS test plus a diff of the development results
proves the migration changed nothing.

**Option B, fallback — dispatch on a table kind.** Keep the LI-RADS table exactly as it is and
add a parallel Lung-RADS table with its own reader. Lower risk, two days quicker, but a reviewer
can fairly say the engine is not general, only duplicated. Take this only if Option A breaks the
LI-RADS diff and cannot be repaired within a day.

### What the Certainty Envelope becomes

The envelope currently enumerates completions of unresolved **features** over a size interval.
Generalise it to unresolved **variables**: any categorical variable the report leaves unsure or
undocumented is enumerated over its values, and any measurement variable is enumerated over its
tolerance interval. For Lung-RADS that means an unsure nodule type, an unsure exam context and
the size tolerance all widen the envelope, exactly as hedged features do for LI-RADS.

The management-aware alert needs no change: it still fires only when the reachable categories map
to different management, and the management map is per system.

### Non-negotiables for this phase

- LI-RADS results must be byte-identical after the migration. Prove it with a diff of the
  committed development results, not by assertion.
- No Lung-RADS evaluation on real cases. We have none. It is a generality demonstration with
  full table test coverage, and README and EVALUATION.md must say exactly that.
- Every cell of the Lung-RADS table gets a test, the way test_engine.py covers LI-RADS.
- If any condition above is ambiguous when writing the YAML, stop and ask rather than guessing.
  A wrong medical rule is worse than a missing one.
