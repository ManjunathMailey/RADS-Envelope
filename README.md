<div align="center">

# RADS-Envelope

**LI-RADS reports that never contradict the rules, and say exactly what is still uncertain.**

![version](https://img.shields.io/badge/version-2.0.0-0071e3)
![tests](https://img.shields.io/badge/tests-400%20passed%2C%202%20skipped-1f7a45)
![rule%20systems](https://img.shields.io/badge/rule%20systems-LI--RADS%20v2018%20%2B%20Lung--RADS%20v2022-7b3fa0)
![contradictions](https://img.shields.io/badge/self--contradictions-0%20by%20construction-c0202c)
![licence](https://img.shields.io/badge/licence-MIT-6e6e73)
![python](https://img.shields.io/badge/python-3.10%2B-1d1d1f)
![offline](https://img.shields.io/badge/runs-fully%20offline-1d1d1f)

<img src="docs/figures/readme_hero.png" alt="RADS-Envelope landing page with the interactive Certainty Envelope example" width="900">

</div>

A local language model reads a liver CT/MRI report and fills a closed, four-state schema. The published
ACR LI-RADS v2018 table, stored as a **declarative rule file** rather than as code, computes the category.
The **Certainty Envelope** lists every category the findings still allow and raises an alert only when
those categories lead to different care. The impression is written from the rule result and parsed back
against it, so the report cannot contradict itself.

The same engine runs a second reporting system, **Lung-RADS v2022**, from its own rule file with no
system-specific code.

<p align="center"><img src="docs/figures/app_03_s1_decision_critical.png" alt="Analyser: hedged washout gives LR-3, could be LR-3 to LR-5, with the decisive question" width="760"></p>

---

## Contents

| | |
| --- | --- |
| [The problem](#the-problem) · [What it does](#what-it-does) · [How it works](#how-it-works) | the idea and the pipeline |
| [The Certainty Envelope](#the-certainty-envelope) · [Rules as data](#rules-as-data) | the two novel parts |
| [Evaluation](#evaluation) · [Read these results honestly](#read-these-results-honestly) | what was measured, and what it does not show |
| [Limit of the method](#limit-of-the-method) · [Limitations and scope](#limitations-and-scope) | where it fails, named |
| [Quick start](#quick-start-windows) · [Project layout](#project-layout) · [Reproducing every number](#reproducing-every-number) | running it |

---

## The problem

A language model that drafts a report writes the category as free text, and nothing checks it against
the findings in the same report. Asked directly for features and a category, the same local model (B1)
contradicted the ACR table applied to **its own** extracted features in
([EVALUATION.md, Headline numbers](docs/EVALUATION.md#headline-numbers)):

| Set | Contradictions | 95% CI |
| --- | --- | --- |
| Robustness test, 200 generated reports | **73/200 = 36.5%** | 30.1 to 43.4% |
| Real development cases | 5/14 = 35.7% | 16.3 to 61.2% |
| Real held-out test cases | 3/5 = 60.0% | 23.1 to 88.2% |
| Real cases pooled | 8/19 = 42.1% | 23.1 to 63.7% |
| **RADS-Envelope** (rule-computed category, zero by construction) | **0/200 and 0/27** | — |

B1 can only be checked where its stated category and the rule category from its own features are both
LR-1–LR-5 (14 of 19 development cases, 5 of 8 test cases); the rule-computed category is checked on all 27.

> The gap this project closes is not accuracy. It is that **a report should not be able to disagree with
> itself**, and that when the findings genuinely allow more than one category, the report should say so
> instead of picking one silently.

## What it does

- **Four-state extraction with evidence.** Each LI-RADS feature is *present, absent, uncertain* or *not documented*, with the verbatim words it came from. A size is accepted only if the report writes it. A feature asserted with no evidence is demoted to *not documented*.
- **Rule-computed category.** The ACR table, loaded from `radsenvelope/rules/lirads_ct_mri_v2018.yaml`, decides the category and shows the decision path. The model never writes a category.
- **Certainty Envelope.** Hedged findings, undocumented features, size tolerance and disagreement between extractors become an exact set of reachable categories, each with a witness ("LR-5 if washout present").
- **Management-aware alert, decisive question, addendum.** It alerts only when the reachable categories map to different management. It asks the single question that settles it, and one click narrows the envelope and drafts the addendum sentence.
- **Report check and batch audit.** It flags finished reports whose stated category contradicts their own findings, scores documentation completeness and exports CSV.
- **Metamorphic robustness check.** Each real report is edited in ways whose effect is known in advance (a synonym, a unit change, an unrelated normal finding, a hedge, a larger size, tumour-in-vein wording, a contradicting impression), and every system is checked against the expected change. No gold category is needed, so the check does not rely on the rule table it is testing.
- **A second rule system on the same engine.** Lung-RADS v2022 runs from its own rule file (`radsenvelope/rules/lungrads_ct_v2022.yaml`) through the same interpreter and Certainty Envelope, with a lexicon-only extractor. Lung-RADS has no real-case evaluation, because we have no Lung-RADS reports; it is a generality demonstration with full table coverage.
- **Evidence section, kept apart from the analyser.** A live robustness check that rewrites a pasted report fourteen ways and checks each expected behaviour (rule-based reader, no model), a worked example of a wrong appended impression, both rule files shown as data, the stored evaluation and the provenance of every result. The demo script is [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md).
- **Interoperable and offline.** HL7 FHIR R4 export, comparison with a prior examination (threshold growth), and everything on one laptop. No report leaves the machine.

## How it works

<p align="center"><img src="docs/figures/fig_architecture.png" alt="RADS-Envelope architecture: extraction, verification and decision stages around a declarative rule file" width="920"></p>

```mermaid
flowchart LR
    R["Report text<br/>paste, .txt or .docx"] --> S["Segmentation<br/>one block per observation"]
    S --> L["LLM extractor<br/>JSON-schema constrained"]
    S --> X["Lexicon extractor<br/>deterministic"]
    L --> C["Consensus<br/>disagreement becomes uncertain"]
    X --> C
    C --> EV["Evidence check<br/>asserted with no span to not documented"]
    EV --> G["Grounding + size guard<br/>evidence and sizes must appear in the text"]
    G --> P["Scope gate<br/>defers LR-M, LR-TIV, LR-TR, ultrasound"]
    P --> E["Rule engine<br/>declarative rule file"]
    E --> V["Certainty Envelope<br/>witnesses, management, decisive question"]
    V --> I["Impression<br/>generated, parsed back, verified"]
    I --> U["Analyser UI"]
    I --> F["FHIR R4 Bundle"]

    classDef extract fill:#dbeafe,stroke:#1d4ed8,stroke-width:1.5px,color:#0f172a
    classDef verify  fill:#fef3c7,stroke:#b45309,stroke-width:1.5px,color:#0f172a
    classDef decide  fill:#dcfce7,stroke:#15803d,stroke-width:1.5px,color:#0f172a
    classDef out     fill:#ede9fe,stroke:#6d28d9,stroke-width:1.5px,color:#0f172a
    class R,S,L,X,C extract
    class EV,G,P verify
    class E,V,I decide
    class U,F out
```

The model (`qwen2.5:7b-instruct` through Ollama) only fills a JSON schema. Standard mode makes one call at
temperature 0 with a fixed seed; Thorough mode adds two seeded samples at temperature 0.7 and treats
disagreement between them as uncertainty. Ollama compiles that schema into a grammar, so tokens outside
the allowed values are masked during decoding. Design notes, algorithms and the guarantees each test
proves: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**A feature's four states, and what each one does to the envelope:**

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Present: words found, asserted
    [*] --> Absent: words found, negated
    [*] --> Uncertain: hedged, or the two readers disagree
    [*] --> NotDocumented: no words, or asserted with no span

    Present --> Settled: enters the rule as true
    Absent --> Settled: enters the rule as false
    Uncertain --> Enumerated: both values tried
    NotDocumented --> Enumerated: both values tried

    Settled --> [*]: does not widen the envelope
    Enumerated --> [*]: widens the envelope, gets a witness
```

## The Certainty Envelope

The ACR tie-break (an uncertain feature counts as absent) always yields a valid category, but it hides
that a clinically different category may be one finding away. The engine evaluates every completion of
the unresolved features over the size interval and keeps the set of reachable categories with, for each,
the completion that assumes the least.

```mermaid
flowchart LR
    F["Feature states<br/>present, absent,<br/>uncertain, not documented"] --> U["Unresolved features<br/>uncertain or not documented"]
    Z["Size interval<br/>reported size ± tolerance"] --> N
    U --> N["Enumerate every completion<br/>× every size class in the interval"]
    N --> T["Rule engine<br/>evaluated on each completion"]
    T --> RC["Reachable categories<br/>+ a witness for each"]
    RC --> M["Management class<br/>per category"]
    M --> Q{"More than one<br/>management class?"}
    Q -- yes --> A["Decision-critical alert<br/>+ decisive question"]
    Q -- no --> OK["Safe to sign<br/>residual uncertainty shown,<br/>no alert"]

    classDef inp   fill:#dbeafe,stroke:#1d4ed8,stroke-width:1.5px,color:#0f172a
    classDef work  fill:#fef3c7,stroke:#b45309,stroke-width:1.5px,color:#0f172a
    classDef good  fill:#dcfce7,stroke:#15803d,stroke-width:1.5px,color:#0f172a
    classDef warn  fill:#fee2e2,stroke:#b91c1c,stroke-width:1.5px,color:#0f172a
    class F,Z,U inp
    class N,T,RC,M work
    class Q work
    class A warn
    class OK good
```

**The bound on the enumeration.** Six binary features and at most seven size classes (the reported size,
both ends of the interval, and both sides of each cut-off that falls inside it) give at most
2⁶ × 7 = 448 rule evaluations.

**The tolerance is not a constant.** It is 2 mm for a single reader, taken from the WAW-TACE measurement
study ([section 8](docs/EVALUATION.md)). Under consensus it widens to `2 mm + |reader disagreement|`, so
the interval always contains both readings. On the held-out case EPMC011 the two readers returned 17 mm
and 13 mm from the same sentence, and the tolerance became 6 mm — an interval of 7 to 19 mm. A wide
interval can therefore straddle **both** the 10 mm and 20 mm cut-offs; the 448 bound still holds, and a
narrow interval is the common case rather than a guarantee.

**Worked example (demo report S1).**

> Segment VI: 18 mm observation with nonrim arterial phase hyperenhancement. Possible subtle washout on the portal venous phase. No enhancing capsule.

| | Before | After answering *washout: Present* |
| --- | --- | --- |
| Category | LR-3 (ACR tie-break) | **LR-5** |
| Envelope | LR-3, LR-4, LR-5 | LR-5 |
| Status | Could change management: "Is the washout real and nonperipheral?" | Safe to sign |
| Addendum | — | "Segment VI: Nonperipheral washout is present on the portal venous phase." |

<p align="center"><img src="docs/figures/app_04_s1_after_present_addendum.png" alt="After answering Present: LR-5, safe to sign, suggested addendum" width="760"></p>

<p align="center"><img src="docs/figures/fig_envelope_example.png" alt="The Certainty Envelope on one real development report: readers, point category, envelope, management, alert and decisive question" width="900"></p>

## Rules as data

The engine does not contain the LI-RADS table. It contains an interpreter for a small declarative
format, `rule_list/1`: named variables, one rule per table cell, a stated precedence, a stated policy for
missing variables, and deferrals as a separate earlier stage. A reporting system is a **file**, not a
code path.

```mermaid
flowchart TD
    subgraph ENGINE["One engine, no system-specific code"]
      IN["rule_list/1 interpreter<br/>named variables · precedence ·<br/>missing-variable policy · deferrals"]
      ENV["Certainty Envelope<br/>exact enumeration over<br/>unresolved variables"]
      IN --> ENV
    end

    L1["lirads_ct_mri_v2018.yaml<br/>ACR CT/MRI core table<br/>precedence: single_match<br/>missing: required_always"] --> IN
    L2["lungrads_ct_v2022.yaml<br/>22 rules · 5 deferrals<br/>precedence: highest_category<br/>missing: required_when_outcome_depends"] --> IN

    ENV --> O1["LI-RADS result<br/>+ envelope + alert"]
    ENV --> O2["Lung-RADS result<br/>+ envelope + alert"]

    classDef rule  fill:#ede9fe,stroke:#6d28d9,stroke-width:1.5px,color:#0f172a
    classDef eng   fill:#dbeafe,stroke:#1d4ed8,stroke-width:1.5px,color:#0f172a
    classDef out   fill:#dcfce7,stroke:#15803d,stroke-width:1.5px,color:#0f172a
    class L1,L2 rule
    class IN,ENV eng
    class O1,O2 out
```

**The migration was verified, not asserted.** The hand-written LI-RADS engine was replaced by the
interpreter plus a rule file, and the two were compared exhaustively:

| Check | Result |
| --- | --- |
| Exhaustive grid over every input combination | **200,708 / 200,708 results byte-identical** |
| Replay of the 114 committed development rows | identical, every field |
| Lung-RADS table coverage | **25,200 combinations**, 86 tests |
| Lung-RADS rule-file load time | 0.21 s |
| Full suite after both changes | **400 passed, 2 skipped** |

<p align="center">
<img src="docs/figures/app_09_lungrads_result.png" alt="Lung-RADS result in the same application" width="420">
<img src="docs/figures/app_11_evidence_rules_lungrads.png" alt="Both rule files shown as data, with their policies and deferrals" width="420">
</p>

## Evaluation

```mermaid
flowchart LR
    D1["Radiopaedia + PMC<br/>5 cases, entered by hand"] --> RV["Review against a<br/>fixed checklist"]
    D2["Europe PMC case reports<br/>59 candidates"] --> RV
    RV --> C27["27 real cases<br/>22 Europe PMC accepted"]
    C27 --> SP["Stratified split, seed 2026<br/>19 development · 8 test"]
    SP --> FZ["Six freeze tags<br/>eval-freeze → eval-freeze-5<br/>test ids hashed into each"]
    FZ --> BA["Baselines<br/>B1 LLM-direct · B2 lexicon+rules<br/>B3 LLM+rules · B4 hybrid"]
    FZ --> OA["Our systems<br/>Ours, LLM-only ablation<br/>Ours-consensus, primary"]
    BA --> PR["Pre-registration committed<br/>before implementation"]
    OA --> PR
    PR --> TS["Test split scored only under RADS_RUN_TEST=1<br/>every run logged with commit, model and prompt hash"]
    TS --> RL["Final run 20 Dec 2026<br/>released as v2.0.0"]

    classDef data fill:#dbeafe,stroke:#1d4ed8,stroke-width:1.5px,color:#0f172a
    classDef prot fill:#fef3c7,stroke:#b45309,stroke-width:1.5px,color:#0f172a
    classDef sys  fill:#ede9fe,stroke:#6d28d9,stroke-width:1.5px,color:#0f172a
    classDef fin  fill:#dcfce7,stroke:#15803d,stroke-width:1.5px,color:#0f172a
    class D1,D2,RV,C27 data
    class SP,FZ,PR,TS prot
    class BA,OA sys
    class RL fin
```

Every number below is copied from [docs/EVALUATION.md](docs/EVALUATION.md), which is **generated** from
the committed result files. Accuracy is shown with 95% Wilson intervals. A deferral or missing category
counts as wrong.

**Real cases** ([EVALUATION.md, Results at a glance, sections 2 and 3](docs/EVALUATION.md#results-at-a-glance-development-vs-test-real-cases))

<!-- results:real:start -->
| System | Development accuracy | Test accuracy (final run, 20 Dec 2026) | Envelope coverage, dev | Envelope coverage, test | Contradictions, dev | Contradictions, test |
| --- | --- | --- | --- | --- | --- | --- |
| B1 LLM-direct | 0.06 [0.01 to 0.28] (1/16) | 0.29 [0.08 to 0.64] (2/7) | n/a | n/a | 5/14 | 3/5 |
| B2 lexicon + rules | **0.81** [0.57 to 0.93] (13/16) | 0.57 [0.25 to 0.84] (4/7) | n/a | n/a | 0/19 | 0/8 |
| B3 LLM + rules | 0.62 [0.39 to 0.82] (10/16) | **0.71** [0.36 to 0.92] (5/7) | n/a | n/a | 0/19 | 0/8 |
| B4 hybrid (B1 corrected by rules) | 0.25 [0.10 to 0.49] (4/16) | 0.43 [0.16 to 0.75] (3/7) | n/a | n/a | 0/14 | 0/5 |
| Ours, LLM-only (ablation) | 0.62 [0.39 to 0.82] (10/16) | **0.71** [0.36 to 0.92] (5/7) | 13/16 | 5/7 | 0/19 | 0/8 |
| **Ours-consensus (primary, pre-registered)** | 0.62 [0.39 to 0.82] (10/16) | **0.71** [0.36 to 0.92] (5/7) | **13/16** | **6/7** | **0/19** | **0/8** |

Contradictions for B1 and B4 are checked only where B1's stated category and the rule category from its own features are both LR-1-LR-5 (14 development, 5 test cases); the rule-computed arms are checked on every case.

On test, Ours-consensus has weighted kappa 0.78 (n = 7) and envelope coverage 0.86 [0.49 to 0.97] with 1.71 categories on average (section 3).
<!-- results:real:end -->

**Robustness test** (200 generated reports, rule-generated gold; measures robustness of feature recovery, not clinical accuracy; [section 9](docs/EVALUATION.md#9-robustness-test-rule-generated-gold))

<!-- results:robustness:start -->
| System | Agreement with gold | Contradictions | Envelope coverage | Alert rate |
| --- | --- | --- | --- | --- |
| B1 LLM-direct | 0.64 [0.57 to 0.70] (127/200) | 73/200 | n/a | n/a |
| B2 lexicon + rules | 0.91 [0.86 to 0.94] (182/200) | 0/200 | n/a | n/a |
| B3 LLM + rules | 1.00 [0.98 to 1.00] (200/200) | 0/200 | n/a | n/a |
| B4 hybrid | 0.97 [0.94 to 0.99] (195/200) | 0/200 | n/a | n/a |
| Ours-consensus | 1.00 [0.98 to 1.00] (200/200) | 0/200 | 1.00 (200/200), mean 1.67 categories | 109/200 |

Decision-critical alerts fire on 109/200 reports, against 146/200 if every uncertainty were flagged (Headline numbers).
<!-- results:robustness:end -->

<table>
<tr>
<td><img src="docs/figures/fig_accuracy_dev_test.png" alt="Accuracy with 95% CI, development vs test, all arms"></td>
<td><img src="docs/figures/fig_contradiction.png" alt="Share of categories that contradict the system's own features"></td>
</tr>
<tr>
<td><img src="docs/figures/fig_alerts.png" alt="Decision-critical alerts vs flagging any uncertainty"></td>
<td><img src="docs/figures/fig_confusion_real.png" alt="Ours-consensus confusion matrix on real cases"></td>
</tr>
</table>

### Does the alert catch the errors?

The alert is only worth its interruptions if the mistakes land inside it.

| Split | Errors of the primary arm | Inside the decision-critical alert |
| --- | --- | --- |
| Development (16 graded) | 5 | **5 of 5** |
| Held-out test (7 graded) | 2 | **2 of 2** |

Abstaining on alerted development cases leaves **0 errors in 7 answers** (95% interval 0 to 35%). The
price is that 3 correct cases were also alerted: the alert over-triggers, and it over-triggers in the
safe direction, which is the behaviour it was designed for. Against flagging *any* uncertainty it fires
on 109 of 200 robustness reports instead of 146.

<p align="center"><img src="docs/figures/fig_risk_coverage.png" alt="Risk-coverage: error rate against the share of cases the system commits to" width="820"></p>

### Metamorphic robustness

(the 27 real reports edited by 14 fixed transformations, seed 2026; [section 12](docs/EVALUATION.md#12-metamorphic-robustness-real-reports))

Each edit has a known effect: a synonym, a unit change or an unrelated normal finding must leave the
category unchanged, weakening evidence must not raise it, and a larger size must not lower it. The
expected behaviour comes from the edit, not from the rule table, so unlike the robustness test above
this check is not circular. Robustness and capability are reported separately and never pooled.

| System | Robustness violations (138 edited reports, same for every arm; 95% Wilson CI) | Defer (81) | Flag (arm-relative) |
| --- | --- | --- | --- |
| Lexicon extractor + rules | 2/138 (1.4%; 0.4 to 5.1) | 0/81 | 0/23 |
| LLM extractor + rules | 1/138 (0.7%; 0.1 to 4.0) | 0/81 | 0/23 |
| **Consensus extractor + rules (primary)** | 3/138 (2.2%; 0.7 to 6.2) | 0/81 | 0/23 |
| B1 LLM-direct, no rules | **14/138 (10.1%; 6.1 to 16.3)** | 47/81 | 13/21 |

The separation is rule-based versus LLM-direct: B1 violates at about 7 times the pooled rule-based
rate (paired exact McNemar p = 0.004, 0.001 and 0.013 against the three rule-based arms, all surviving
Holm correction). The three rule-based arms are indistinguishable at this sample size; the primary
consensus arm has the most violations because it unions its two extractors' failure modes rather than
cancelling them. Every rule-based violation follows a sentence appended after the last cell of a
per-lesion table row (EPMC012 and EPMC021 in the lexicon, EPMC022 in the LLM, by a different mechanism).

Defer and flag measure capability as much as robustness: B1 can decline with LR-M, LR-TIV or not
assignable, but it has no LR-TR option (it missed 22/27 injected treatments, against 15/27
tumour-in-vein and 10/27 rim/targetoid) and no impression cross-check of its own. Its flag test is the
easier one, since any mismatch with its single category counts as flagged, yet in 12 of its 13 flag
failures its answer became the appended impression's category. Because B1 is usually wrong on these
cases, that impression was often the reference: in development 9 of 10 such moves went *toward* the
reference and one (EPMC014) away from a correct answer. The finding is that its answer follows a stated
impression rather than the findings, in either direction (section 12).

The table above is the run before Phase 5. After the Phase 5 extraction changes (a table-cell reader
in the lexicon and an evidence check on every model extraction, with development accuracy unchanged
in every arm) the same suite gives **lexicon 0/138, LLM 1/138 and consensus 1/138**; the remaining
violation is EPMC022, which stays open by design. A second suite with three structured-row edits
exposed a new open finding: the LLM's reading of table rows flips under meaning-preserving edits
(**6 of 171**), and consensus inherits it, while the lexicon holds at **0 of 171** (section 12).

<img src="docs/figures/fig_metamorphic.png" alt="Metamorphic robustness: violation rate per relation for each arm, with defer and flag in a separate table">

### Cost

| Arm | Seconds per report | Engine share |
| --- | --- | --- |
| B2 lexicon + rules | 0.002 | — |
| B1 LLM-direct | 3.8 | — |
| **Ours-consensus, Standard** | **4.2** | 0.6 ms = **0.014%** |
| Ours-consensus, Thorough | 11.2 | 0.6 ms |

The rule engine and the envelope are free. Everything the method costs over a plain model call is the
second reader, and everything it buys is in the two tables above.

## Read these results honestly

- **The lexicon beat the LLM on development** (13/16 vs 10/16), and the order reversed on test (4/7 vs 5/7). Split by report style, development table rows are 10/11 vs 8/11, development narrative 3/5 vs 2/5, and the all-narrative test split 4/7 vs 5/7 — **pooled narrative is 7/12 vs 7/12, level**. The advantage follows report style, not extractor quality, and neither n supports a strong claim (sections 2 and 3).
- **Small n.** The test set has 7 cases with a numeric reference, and every interval overlaps. What does not depend on n is the zero contradiction rate of the rule-computed arms (section 10).
- **The final run moved no category.** All 48 predictions matched the 13 November interim run. That is what the protocol changes predicted — one was byte-identical, the lexicon fix touches only table rows and the test split has none, and the evidence check can only widen an envelope under the tie-break. Only EPMC010's envelope widened (LR-4 → LR-4/LR-5, alert on).
- **A size the model read twice, differently.** At temperature 0 with a fixed seed and an unchanged prompt hash, EPMC011's size was read as 17 mm at the interim run and 13 mm at the final run, from the identical evidence `"1.7 cm × 1.3 cm"` — the long axis once, the short axis the other time. Determinism holds at the level of categories, not of every extracted value (section 3).
- **Envelope vs a fixed ±1 band.** The band covers more (dev 15/16, test 7/7), but it always spans up to three categories and never asks a question. The envelope averages 1.71 categories on test and names the deciding finding (sections 2 and 3).
- **Clustering.** One article supplies 11 of the 27 cases (one per-lesion table), all in development; the 27 cases come from 16 independent sources (section 10).
- **The table-row fix is unvalidated on held-out data, by construction.** All 11 structured table rows are in development and all 8 test cases are narrative prose, so the Phase 5 lexicon fix could not be tested on the held-out split.
- **Rule-generated gold.** The robustness test measures feature recovery under varied phrasing, not clinical accuracy. Its error list informed one prompt definition (sections 9 and 10).
- **Pre-registration.** The consensus change and its decision rule were committed before implementation, under the tag `pre-registration`, and the LLM-only system is reported as an ablation regardless of which scored higher (section 1).

## Limit of the method

The Certainty Envelope enumerates over what a reading leaves **unresolved**. It therefore widens over
acknowledged uncertainty and **cannot widen over confident error**. A feature asserted with evidence is
settled by construction: the evidence check asks whether evidence *exists*, not whether it *supports*
the state asserted.

The one held-out case whose reference lies outside the primary arm's envelope is exactly such a case.

> **EPMC004.** The model asserted *APHE absent* and quoted `typical "wash-in and wash-out" dynamic
> enhancement pattern` as its evidence. Wash-in **is** arterial enhancement, so the quoted span
> contradicts the state it supports; the check passed it because a span was there. The lexicon reader
> left APHE *not documented*, and its own envelope (LR-4/LR-5) contains the reference LR-5 — but
> consensus treats a reader that documents nothing as **abstaining**, so the confident reading stood.
> Ours-consensus returned LR-4 with the envelope LR-3/LR-4 against the reference LR-5. Its alert fired,
> for the 20 mm size cut-off and not for the error.

This is the boundary of any method that widens only over what its readers leave unresolved. Nothing was
changed in response: the test split had already been scored, and the fix is
[roadmap item 7](#roadmap). Reader *disagreement* can catch a confident error — here the second reader
abstained rather than disagreed.

## Data

No hospital or private patient data is used. Raw downloads stay in the git-ignored `data/raw/`, and
`data/manifest.csv` records source, licence, sha256 and size for every file
([docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)).

| Source | Used for | Count | Licence |
| --- | --- | --- | --- |
| Radiopaedia, PMC (entered by hand) | real-case text evaluation | 5 cases | CC BY-NC-SA 3.0 / CC BY 4.0 |
| Europe PMC open-access case reports | real-case text evaluation | 1,184 articles → 941 licence-compatible → 59 candidates → **22 accepted** after review | CC BY, CC BY-NC, CC0, CC BY-NC-SA |
| WAW-TACE (Zenodo 12741586) | size-measurement variability, label analysis | 233 patients, 343 lesions | CC BY 4.0 |
| HCC-TACE-Seg (TCIA via IDC) | CT previews, measured sizes | 10 patients | CC BY 4.0 |
| Generated reports and demo samples | robustness test, demo | 200, 10 (synthetic) | MIT (this project) |

WAW-TACE shows why the envelope has a size tolerance at all: the median discrepancy between mask and
clinical diameters is 4.3 mm, and 20% of lesions lie within ±2 mm of a cut-off (EVALUATION.md section 8).
This project's own data makes the same argument independently — two runs of the same model read one
sentence 4 mm apart.

## Who it is for

| Role | View | What they get |
| --- | --- | --- |
| Radiologists | Analyse | Check a draft before signing: the category, its evidence and what could change it |
| Residents | Why trace | See how each finding moves the category, step by step through the table |
| Quality leads | Batch audit | Find impressions that disagree with their own findings, with CSV export |
| Tumour boards | Decision card | Know which observations are settled and which need one more answer |

<p align="center">
<img src="docs/figures/app_07_batch_samples.png" alt="Batch mode: many reports at once, each marked consistent, contradicts the rules, could change management or needs review" width="430">
<img src="docs/figures/app_08_fhir_export.png" alt="HL7 FHIR R4 Bundle export" width="430">
</p>

## Quick start (Windows)

Requirements: Python 3.10+, [Ollama](https://ollama.com) and the model `qwen2.5:7b-instruct` (override
with `$env:RADS_MODEL`).

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1      # once: virtual environment, packages, model, tests
powershell -ExecutionPolicy Bypass -File .\run.ps1        # http://localhost:8000
powershell -ExecutionPolicy Bypass -File .\reproduce.ps1  # tests + robustness test + development real cases
```

| Route | What |
| --- | --- |
| `/` | Landing page |
| `/app` | Analyser (`/app?example=1` preloads a real development case, `/app#batch` opens batch mode) |
| `/api/health` | Model status and rule version |

**Without Ollama**, or if the model is not installed, the app falls back to the deterministic lexicon
extractor (arm B2) and shows why. The rule engine, envelope and impression are unchanged.

`reproduce.ps1` never scores the held-out test split. That split runs only with `RADS_RUN_TEST=1`, and
every run is logged in `data/real/test_runs.log` with its commit, model and prompt hash.

## Project layout

```
radsenvelope/
  rules/lirads_ct_mri_v2018.yaml   ACR table as a rule_list/1 file, growth rules, management, scope
  rules/lungrads_ct_v2022.yaml     Lung-RADS v2022 rule list (generality demonstration)
  engine/ruleset.py                rule_list/1 interpreter: no reporting system is hard-coded
  engine/envelope.py               Certainty Envelope over named variables
  extraction/                      segmentation, LLM and lexicon extractors, consensus, evidence check,
                                   size guard, scope gate
  generation/impression.py         rule-consistent impression and parse-back verification
  export/fhir.py                   HL7 FHIR R4 Bundle
  evaluation/                      baselines B1-B4, comparison, metrics, real cases, robustness
                                   generator, metamorphic suite, provenance
  api/                             FastAPI service (app.py) and product features
  pipeline.py                      end-to-end pipeline shared by the API, CLI and evaluation
  lungrads.py                      Lung-RADS report path (lexicon extractor, same engine)
web/                               landing page and analyser, self-hosted Inter font
data/
  real/                            27 real cases, frozen split, dev/test results, test-run log
  benchmark/                       robustness-test results
  metamorphic/                     metamorphic suite results, original and Phase 5
  samples/                         synthetic demo reports S1-S10
  manifest.csv                     provenance of every downloaded file
data_tools/                        harvesting, review merge, split, figures, evaluation report,
                                   equivalence grid, replay (separate .venv-data)
docs/                              ARCHITECTURE.md, EVALUATION.md, DATA_SOURCES.md, DATASET_DETAILS.md,
                                   DEMO_GUIDE.md, ANNOTATION_GUIDE.md, figures/
tests/                             property, protocol and integration tests (400 passed, 2 skipped)
setup.ps1, run.ps1, reproduce.ps1
```

## Reproducing every number

| Want | Run |
| --- | --- |
| The whole report, regenerated from committed results | `python data_tools/build_evaluation_report.py` |
| Every figure | `python data_tools/make_figures.py` |
| The README result tables | `python data_tools/update_readme_tables.py` |
| The rule-file equivalence grid (200,708 results) | `python data_tools/lirads_equivalence.py` |
| Replay the 114 committed development rows | `python data_tools/replay_dev_results.py` |
| Everything except the held-out split | `.\reproduce.ps1` |

`docs/EVALUATION.md` is generated, fifteen sections, from the committed result files. No number in this
README is typed by hand into the report.

## Limitations and scope

- **Scope.** The LI-RADS CT/MRI v2018 core diagnostic table for untreated observations, with one-step ancillary adjustment. LR-1, LR-M, LR-TIV, treated observations (LR-TR) and ultrasound/CEUS LI-RADS are deferred to the radiologist with the reason shown.
- **Lung-RADS scope.** No real-case evaluation, because we have no Lung-RADS reports; it is a generality demonstration with full table coverage. Covered: category 1 by benign features; solid nodules at baseline, new and growing; part-solid nodules at baseline, new, and existing nodules by the context of their solid component; non-solid nodules; juxtapleural nodules with the benign-appearance carve-out. Deferred, each with its own reason: stable solid nodules; existing part-solid nodules with a stable solid component; all airway nodules; all cystic lesions; non-solid nodules of 30 mm or more growing above the slow-growth threshold; the multi-exam slow-growth criterion; category 0; category 4X when the nodule is or may be category 3 or 4; the S modifier; and any exam that is not a low-dose screening CT. Extraction is lexicon-only: a Lung-RADS prompt could not be validated without real reports. Size tolerance is 1.5 mm, from Lung-RADS' own growth threshold rather than a measurement study. EVALUATION.md section 13.
- **Evidence base.** A small, published, LR-5-heavy real-case set; no radiologist validation and a single annotator so far (EVALUATION.md section 10).
- **Confident error.** See [Limit of the method](#limit-of-the-method): the envelope cannot widen over a feature the reader asserted wrongly with a span attached.
- **Text only.** No images are read; sizes come from the report.
- **Not a medical device.** This is a research prototype for decision support, and a radiologist must confirm every category.

## Roadmap

1. Radiologist validation of references and error attribution
2. Reference reproducibility: an independent annotator's reading of the development reports, run through the published table and compared with the published categories (sheet and guide ready)
3. A larger held-out test set, stratified by source **and by report style**, pre-registered and scored once
4. BI-RADS and PI-RADS as further rule files on the same engine, and a Lung-RADS real-case evaluation if reports become available
5. External evaluation on RXL-RADSet
6. Image features: lesion size from CT masks (WAW-TACE)
7. An evidence-consistency check: test whether the quoted span is compatible with the state asserted, which would catch "wash-in" quoted in support of APHE absent (EPMC004, EVALUATION.md section 14). Not implemented: it needs its own development-error analysis and its own protocol change, and the test split has already been scored

## Release history

| Tag | What it marks |
| --- | --- |
| `pre-registration` | The consensus change and its decision rule, committed before implementation |
| `eval-freeze` … `eval-freeze-4` | Successive frozen states; every protocol change names the development case or error analysis that triggered it |
| `eval-freeze-5` | The state under which the final held-out run was scored |
| `v2.0.0` | The final held-out run, 20 December 2026. The version string in `radsenvelope/__init__.py` was corrected to `2.0.0` **after** this tag was cut, so a checkout of `v2.0.0` still reports `1.3.0`; the tag was deliberately not moved, because it marks a scored run. |

## Team

**Batch No. 72**, Department of Computer Science and Engineering, M.S. Ramaiah University of Applied Sciences

- Mailey Manjunath
- Pranav Vishwanath Kashyap
- Devansh Baliyan

Guide: Mr. Karthik D U

## Licence

Source code: MIT (see [LICENSE](LICENSE)). Data files keep the licence of their source, recorded per case
and in `data/manifest.csv`. The Inter font is under the SIL Open Font License (`web/static/fonts/OFL-Inter.txt`).
