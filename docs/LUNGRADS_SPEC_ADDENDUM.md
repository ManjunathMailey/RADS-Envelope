# Lung-RADS v2022 spec — addendum: resolved gaps and conflicts

Companion to `docs/LUNGRADS_SPECS.md`. Every item raised in the Phase 3 spec review is settled
here. Where the published table genuinely does not cover a case, the answer is **defer**, never a
guessed category.

Verified against the ACR Lung-RADS v2022 card and a second independent published copy. Where the
two earlier sources disagreed, the card settles it; the disagreement is noted below.

---

## A. Two rules that govern everything else

**A1. Precedence: the highest category wins.** Rules are not first-match. Evaluate every rule
whose conditions hold and assign the most suspicious resulting category. This is how overlapping
RADS criteria are read, and it is the safe direction when criteria conflict. Implement it as an
explicit `precedence: highest_category` field in the rule file, not as an ordering convention
buried in the code, so the next rule system states its own policy.

**A2. Unlisted context: extend only when every listed context agrees.** The table lists criteria
per exam context (baseline, new, growing). When a context is missing for a nodule type:

- if every listed context for that nodule type and size gives the **same** category, extend that
  category to the missing context and record it in the YAML as an explicit interpretation with a
  comment;
- if the listed contexts give **different** categories, the case is underdetermined, so **defer**.

One exception, on safety grounds: never extend a benign category to a *growing* lesion, even when
the listed contexts agree, because growth escalates the category everywhere else in the table.
Item 4 below is that exception.

---

## B. Item-by-item decisions

### 1. Solid, growing, under 6 mm — **category 4A**, not a gap

My two earlier sources disagreed here, and the card resolves it. Category 4A for solid nodules has
**three separate criteria**, not two:

- baseline 8 to under 15 mm
- **growing, under 8 mm** (any size below 8 mm)
- new, 6 to under 8 mm

So a growing solid nodule under 6 mm is 4A. Write the three as three separate rules. The earlier
paraphrase "new/growing 6 to <8 mm" collapsed two of them and was wrong; do not use it.

### 2. Solid, stable, any size — **defer**

Listed contexts give different categories for the same size (baseline under 6 mm is 2, new under
4 mm is 2, growing under 8 mm is 4A), so by rule A2 the case is underdetermined.

There is a separate follow-up mechanism in Lung-RADS: a 4A lesion that is stable at its 3-month CT
becomes category 3, and a category 3 lesion that is stable at its 6-month CT becomes category 2.
Those are transitions on the **prior assessment category and the screening interval**, which the
engine is not given. Defer with the reason: *"a stable nodule is categorised from the prior
assessment category and the screening interval, which this report does not supply."*

### 3. Ground glass, stable, under 30 mm — **category 2**, documented extension

Baseline, new and growing all give category 2 for a non-solid nodule under 30 mm, so rule A2
applies and stable extends to 2. Mark it in the YAML as an interpretation, not as published text.

### 4. Airway nodules — **defer all of them**

Subsegmental and growing is unlisted, and segmental-or-more-proximal and new is unlisted with the
listed contexts disagreeing (baseline is 4A, stable or growing is 4B). Extending a benign category
to a growing airway lesion would violate the safety exception in A2.

Rather than implement half the airway rows, defer every airway nodule for this version, with the
reason: *"airway nodules are categorised by location relative to the segmental bronchi, which this
engine does not extract."* Record it as a scope limitation. This removes items 4 and 8 together.

### 5. Juxtapleural nodules outside the criteria — **fall back to the solid rules**

The juxtapleural row is a carve-out for a specific benign appearance: solid, smooth-margined,
oval, lentiform or triangular, under 10 mm, at baseline or new. A juxtapleural nodule that fails
any of those is simply a solid nodule and takes the solid rules. The fallback can only raise the
category, never lower it, so it is the safe direction.

Implement it as: the juxtapleural rule fires only when every one of its conditions holds;
otherwise the nodule is evaluated as solid. Do not write a separate "juxtapleural, other" row.

### 6. Part-solid nodules — **corrected: two context variables** (supersedes the first answer)

**The first answer here was wrong.** It read "new or growing solid component" in categories 4A and
4B as describing the nodule, so a newly seen 5 mm part-solid nodule with a 2 mm solid component
matched both category 3 ("new, total under 6 mm") and 4A, and rule A1 gave 4A with a 3-month
follow-up. In the published table, "new or growing" in those rows attaches to the **solid
component**: the solid portion is what is assessed as new or growing within an existing part-solid
nodule. A brand-new part-solid nodule under 6 mm total diameter is category 3 (6-month follow-up).

**Root cause: the data model, not precedence.** One `context` variable cannot express a nodule and
its solid component changing independently. Part-solid nodules get a second variable:

| Variable | Values | Applies when |
| --- | --- | --- |
| `context` | baseline, new, growing, stable, not_documented | always (the nodule) |
| `solid_component_context` | new, growing, stable, not_documented | required only for a part-solid nodule that already existed (`context` growing or stable); for a new nodule the solid component is new by definition |

Solid, non-solid (ground-glass) and juxtapleural nodules attach new and growing to the nodule
itself, so `context` alone is enough for them. Airway nodules and cysts are deferred and need
neither.

**Part-solid rules** (total = `size_mm`, solid = `solid_component_mm`), exactly as follows:

```
solid_component_is_new_or_growing =
    (context == new) OR (solid_component_context in {new, growing})
```

| Category | Condition |
| --- | --- |
| 2 | baseline AND total < 6 |
| 3 | (baseline AND total >= 6 AND solid < 6) OR (context == new AND total < 6) |
| 4A | (baseline AND total >= 6 AND solid 6 to < 8) OR (solid_component_is_new_or_growing AND solid < 4 AND NOT (context == new AND total < 6)) |
| 4B | (baseline AND solid >= 8) OR (solid_component_is_new_or_growing AND solid >= 4 AND NOT (context == new AND total < 6)) |
| defer | context growing or stable AND solid_component_context = stable: no row covers it, so by rule A2 it defers with the item 2 reason ("a stable nodule is categorised from the prior assessment category and the screening interval, which this report does not supply") |

**A new part-solid nodule is categorised, not deferred.** Under 6 mm total it is category 3, and
the `NOT (context == new AND total < 6)` guard keeps the solid-component rows from overriding that.
At 6 mm or more it is categorised by its solid component: under 4 mm 4A, 4 mm or more 4B. Two
independent published Lung-RADS implementations categorise this case the same way (radcalculator:
new part-solid, total 8 mm, solid 3 mm, category 4A; radiogyan: new part-solid of 6 mm or more,
classified by the solid component, under 4 mm 4A, 4 mm or more 4B). An earlier draft of this item
deferred the case; that was overruled in review (2026-12-06) on this evidence.

**Scope of `solid_component_context`:** it is required only for a nodule that was already present
(`context` growing or stable). At baseline it does not apply and the baseline rows decide. For a
new nodule the first clause of `solid_component_is_new_or_growing` already makes the
solid-component rows fire.

**Unresolved policy** (consistent with the mixed policy): on a growing or stable part-solid nodule,
if `solid_component_context` is not documented, the answer differs between categories 3, 4A and
4B, so the case is **not assignable**, exactly as a missing `context` is.

**Precedence A1 still stands** for genuine overlaps. This was a modelling error, not a precedence
problem: with the second variable and the guard, the category-3 row for a new nodule under 6 mm and
the solid-component rows can no longer both fire.

**Tests:**

- New part-solid nodule on a subsequent screening exam, total 5 mm, solid component 2 mm: **category 3**.
- Existing part-solid nodule (`context` growing or stable), solid component 2 mm, `solid_component_context` new or growing: **category 4A**; 4 mm or more: **4B**.
- Existing part-solid nodule with `solid_component_context` not documented: **not assignable**.
- New part-solid nodule, total 8 mm, solid component 3 mm: **category 4A**.
- New part-solid nodule, total 8 mm, solid component 5 mm: **category 4B**.
- Existing part-solid nodule whose solid component is stable: **deferred**, with the item 2 reason.

### 7. Ground glass, 30 mm or more, growing faster than the threshold — **defer**

"Slowly growing" is now defined: a non-solid nodule that grows across several examinations but by
no more than 1.5 mm in 12 months. Such a nodule stays category 2.

A non-solid nodule of 30 mm or more that grows by **more than** 1.5 mm in 12 months is not covered
by any row. Defer with the reason: *"growth above the slow-growth threshold in a non-solid nodule
of 30 mm or more is not covered by the categorisation table."*

One related rule worth implementing: a non-solid nodule that **develops a solid component** is
reclassified under the part-solid rules. That is stated and unambiguous.

### 8. Airway location variable — **not needed**, see item 4.

### 9. Cystic lesions — **defer all of them**

The cyst rows need wall thickness, locularity, change in wall thickness or nodularity, and new
opacity, each with its own definition and most of them requiring a prior examination. Defer every
cystic lesion with the reason: *"cystic lesions require wall and locularity assessment across
examinations, which is outside this engine's scope."* Record it as a scope limitation.

### 10. Category 1 — **implement, with one boolean**

Add a variable `benign_features` (present, absent, uncertain, not documented). It is true when the
report describes complete, central, popcorn or concentric calcification, or fat content. When it
is present, the category is 1. This is a single clean rule and worth having, because category 1 is
otherwise unreachable.

### 11. "Slow growth across several examinations" in category 4B — **defer**

It needs more than one prior examination. The engine compares the current exam with at most one
prior. Defer with the reason: *"this criterion requires more than one prior examination."*

### 12. Size tolerance — **1.5 mm**, and say where it came from

Keep 1.5 mm, and document the reason in the YAML and in EVALUATION.md: it is taken from the
system's own growth threshold, which is the smallest change Lung-RADS itself treats as real. It is
**not** derived from a measurement-variability study of our own, unlike the 2 mm used for LI-RADS,
which came from the WAW-TACE analysis. State that difference plainly; a reviewer will ask why the
two systems carry different tolerances.

### 13. Rounding — **round to one decimal place before comparing**

Mean diameter is the average of the long and short axes, reported to one decimal place. Round to
one decimal place first, then compare with the cut-offs. Add a test at a boundary, for example a
nodule whose unrounded mean is 5.96 mm and whose rounded mean is 6.0 mm, which must land in
category 3 and not category 2.

---

## C. What the Lung-RADS implementation covers, after these decisions

**Covered:** category 1 by benign features; solid nodules at baseline, new and growing; part-solid
nodules at baseline, new (category 3 under 6 mm total, otherwise by the solid component), and
existing nodules by the context of their solid component (item 6); non-solid nodules at baseline, new, growing and stable under
30 mm, and at 30 mm or more at baseline, new, and stable or slowly growing; juxtapleural nodules
meeting the benign-appearance criteria, with fallback to the solid rules otherwise.

**Deferred, each with its own reason string and its own test:** stable solid nodules; existing
part-solid nodules with a stable solid component (item 6); all airway
nodules; all cystic lesions; non-solid nodules of 30 mm or more growing above the slow-growth
threshold; the multi-exam slow-growth criterion; category 0; category 4X; the S modifier; and any
exam that is not a low-dose screening CT.

Write these deferrals into README and EVALUATION.md as the stated scope of the Lung-RADS
implementation, in the same place the LI-RADS deferrals are listed. The point of this phase is
that the engine takes a second reporting system, not that it covers all of lung screening.

---

## D. One note on the file name

The spec is saved as `docs/LUNGRADS_SPECS.md`. Keep that name; no rename is needed. Save this
addendum beside it as `docs/LUNGRADS_SPEC_ADDENDUM.md`. Both are inputs to Phase 3 and both should
be cited in the YAML header.
