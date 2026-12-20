<div align="center">

# RADS-Envelope

**LI-RADS reports that never contradict the rules, and say exactly what is still uncertain.**

![version](https://img.shields.io/badge/version-2.0.0-0071e3)
![tests](https://img.shields.io/badge/tests-400%20passed%2C%202%20skipped-1f7a45)
![licence](https://img.shields.io/badge/licence-MIT-6e6e73)
![python](https://img.shields.io/badge/python-3.10%2B-1d1d1f)
![offline](https://img.shields.io/badge/runs-fully%20offline-1d1d1f)

<img src="docs/figures/readme_hero.png" alt="RADS-Envelope landing page with the interactive Certainty Envelope example" width="900">

</div>

A local language model reads a liver CT/MRI report and fills a closed, four-state schema. The published
ACR LI-RADS v2018 table, stored as versioned data, computes the category. The **Certainty Envelope**
lists every category the findings still allow and raises an alert only when those categories lead to
different care. The impression is written from the rule result and checked against it, so the report
cannot contradict itself.

<p align="center"><img src="docs/figures/app_03_s1_decision_critical.png" alt="Analyser: hedged washout gives LR-3, could be LR-3 to LR-5, with the decisive question" width="760"></p>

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
| **RADS-Envelope** (rule-computed category, zero by construction) | **0/200 and 0/27** |, |

B1 can only be checked where its stated category and the rule category from its own features are both
LR-1-LR-5 (14 of 19 development cases, 5 of 8 test cases); the rule-computed category is checked on all 27.

## What it does

- **Four-state extraction with evidence.** Each LI-RADS feature is *present, absent, uncertain* or *not documented*, with the verbatim words it came from. A size is accepted only if the report writes it.
- **Rule-computed category.** The ACR table, loaded from `radsenvelope/rules/lirads_ct_mri_v2018.yaml`, decides the category and shows the decision path. The model never writes a category.
- **Certainty Envelope.** Hedged findings, undocumented features, size tolerance and disagreement between extractors become an exact set of reachable categories, each with a witness ("LR-5 if washout present").
- **Management-aware alert, decisive question, addendum.** It alerts only when the reachable categories map to different management. It asks the single question that settles it, and one click narrows the envelope and drafts the addendum sentence.
- **Report check and batch audit.** It flags finished reports whose stated category contradicts their own findings, scores documentation completeness and exports CSV.
- **Metamorphic robustness check.** Each real report is edited in ways whose effect is known in advance (a synonym, a unit change, an unrelated normal finding, a hedge, a larger size, tumour-in-vein wording, a contradicting impression), and every system is checked against the expected change. No gold category is needed, so the check does not rely on the rule table it is testing.
- **A second rule system on the same engine.** Lung-RADS v2022 runs from its own rule file (`radsenvelope/rules/lungrads_ct_v2022.yaml`) through the same interpreter and Certainty Envelope, with a lexicon-only extractor. Lung-RADS has no real-case evaluation, because we have no Lung-RADS reports; it is a generality demonstration with full table coverage.
- **Evidence section, kept apart from the analyser.** A live robustness check that rewrites a pasted report fourteen ways and checks each expected behaviour (rule-based reader, no model), a worked example of a wrong appended impression, both rule files shown as data, the stored evaluation and the provenance of every result. The demo script is `docs/DEMO_GUIDE.md`.
- **Interoperable and offline.** HL7 FHIR R4 export, comparison with a prior examination (threshold growth), and everything on one laptop. No report leaves the machine.

## How it works

<p align="center"><img src="docs/figures/fig_envelope_example.png" alt="The Certainty Envelope on one real development report: readers, point category, envelope, management, alert and decisive question" width="900"></p>

```mermaid
flowchart LR
    R["Report text<br/>(paste, .txt or .docx)"] --> S["Segmentation<br/>one block per observation"]
    S --> L["LLM extractor<br/>JSON-schema constrained"]
    S --> X["Lexicon extractor<br/>deterministic"]
    L --> C["Consensus<br/>disagreement becomes uncertain"]
    X --> C
    C --> G["Grounding + size guard<br/>evidence and sizes must appear in the text"]
    G --> P["Scope gate<br/>defers LR-M, LR-TIV, LR-TR, ultrasound"]
    P --> E["Rule engine<br/>ACR LI-RADS v2018 table (YAML)"]
    E --> V["Certainty Envelope<br/>witnesses, management, decisive question"]
    V --> I["Impression<br/>generated from the result, parsed back and verified"]
    I --> U["Analyser UI"]
    I --> F["FHIR R4 Bundle"]
```

The model (`qwen2.5:7b-instruct` through Ollama) only fills a JSON schema. Standard mode makes one call at
temperature 0 with a fixed seed; Thorough mode adds two seeded samples at temperature 0.7 and treats
disagreement between them as uncertainty. Ollama compiles that schema into a grammar, so tokens outside
the allowed values are masked during decoding. Design notes, algorithms and the guarantees each test proves: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## The Certainty Envelope

The ACR tie-break (an uncertain feature counts as absent) always yields a valid category, but it hides
that a clinically different category may be one finding away. The engine evaluates every completion of
the unresolved features over the size interval: an exact enumeration of at most 2^6 by 7 = 448 rule
evaluations (six binary features; the reported size, both interval ends and both sides of each cut-off
inside the interval). At plus or minus 2 mm the interval holds at most one cut-off, so the bound there is
2^6 by 5 = 320. It keeps the set of reachable categories and, for each, the completion with the fewest
assumptions.

```mermaid
flowchart LR
    F["Feature states<br/>present, absent, uncertain, not documented"] --> U["Unresolved features<br/>uncertain or not documented"]
    Z["Size interval<br/>reported size plus or minus 2 mm"] --> N
    U --> N["Enumerate every completion<br/> by  every size class in the interval"]
    N --> T["Rule engine<br/>on each completion"]
    T --> RC["Reachable categories<br/>+ witness for each"]
    RC --> M["Management class<br/>per category"]
    M --> Q{"More than one<br/>management class?"}
    Q -- yes --> A["Decision-critical alert<br/>+ decisive question"]
    Q -- no --> OK["Safe to sign<br/>residual uncertainty shown, no alert"]
```

**Worked example (demo report S1).**

> Segment VI: 18 mm observation with nonrim arterial phase hyperenhancement. Possible subtle washout on the portal venous phase. No enhancing capsule.

| | Before | After answering *washout: Present* |
| --- | --- | --- |
| Category | LR-3 (ACR tie-break) | LR-5 |
| Envelope | LR-3, LR-4, LR-5 | LR-5 |
| Status | Could change management: "Is the washout real and nonperipheral?" | Safe to sign |
| Addendum |, | "Segment VI: Nonperipheral washout is present on the portal venous phase." |

<p align="center"><img src="docs/figures/app_04_s1_after_present_addendum.png" alt="After answering Present: LR-5, safe to sign, suggested addendum" width="760"></p>

## Evaluation

```mermaid
flowchart LR
    D1["Radiopaedia + PMC<br/>5 cases, entered by hand"] --> RV["Review against a<br/>fixed checklist"]
    D2["Europe PMC case reports<br/>59 candidates"] --> RV
    RV --> C27["27 real cases<br/>(22 Europe PMC accepted)"]
    C27 --> SP["Stratified split, seed 2026<br/>19 development, 8 test"]
    SP --> FZ["Freeze tags<br/>eval-freeze to eval-freeze-4"]
    FZ --> BA["Baselines<br/>B1 LLM-direct<br/>B2 lexicon + rules<br/>B3 LLM + rules<br/>B4 hybrid"]
    FZ --> OA["Our systems<br/>Ours (LLM-only ablation)<br/>Ours-consensus (primary)"]
    BA --> PR["Pre-registration committed<br/>before implementation"]
    OA --> PR
    PR --> TS["Test split scored only under a freeze tag<br/>every run logged with commit and prompt hash"]
```

Every number below is copied from [docs/EVALUATION.md](docs/EVALUATION.md), which is generated from the
committed result files. Accuracy is shown with 95% Wilson intervals. A deferral or missing category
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

**Metamorphic robustness** (the 27 real reports edited by 14 fixed transformations, seed 2026; [section 12](docs/EVALUATION.md#12-metamorphic-robustness-real-reports))

Each edit has a known effect: a synonym, a unit change or an unrelated normal finding must leave the
category unchanged, weakening evidence must not raise it, and a larger size must not lower it. The
expected behaviour comes from the edit, not from the rule table, so unlike the robustness test above
this check is not circular. Robustness and capability are reported separately and never pooled.

| System | Robustness violations (138 edited reports, same for every arm; 95% Wilson CI) | Defer (81) | Flag (arm-relative) |
| --- | --- | --- | --- |
| Lexicon extractor + rules | 2/138 (1.4%; 0.4 to 5.1) | 0/81 | 0/23 |
| LLM extractor + rules | 1/138 (0.7%; 0.1 to 4.0) | 0/81 | 0/23 |
| **Consensus extractor + rules (primary)** | 3/138 (2.2%; 0.7 to 6.2) | 0/81 | 0/23 |
| B1 LLM-direct, no rules | 14/138 (10.1%; 6.1 to 16.3) | 47/81 | 13/21 |

The separation is rule-based versus LLM-direct: B1 violates at about 7 times the pooled rule-based
rate (paired exact McNemar p = 0.001 to 0.013 against each rule-based arm). The three rule-based arms
are indistinguishable at this sample size; the primary consensus arm has the most violations because
it unions its two extractors' failure modes rather than cancelling them. Every rule-based violation
follows a sentence appended after the last cell of a per-lesion table row (EPMC012 and EPMC021 in the
lexicon, EPMC022 in the LLM, by a different mechanism). Defer and flag measure capability as much as
robustness: B1 can decline with LR-M, LR-TIV or not assignable, but it has no LR-TR option (it missed
22/27 injected treatments, against 15/27 tumour-in-vein and 10/27 rim/targetoid) and no impression
cross-check of its own. Its flag test is the easier one, since any mismatch with its single category
counts as flagged, yet in 12 of its 13 flag failures its answer became the appended impression's
category. Because B1 is usually wrong on these cases, that impression was often the reference: in
development 9 of 10 such moves went toward the reference and one (EPMC014) away from a correct
answer. Its answer follows a stated impression rather than the findings, in either direction
(section 12).

The table above is the run before Phase 5. After the Phase 5 extraction changes (a table-cell reader
in the lexicon and an evidence check on every model extraction, with development accuracy unchanged
in every arm) the same suite gives lexicon 0/138, LLM 1/138 and consensus 1/138; the remaining
violation is EPMC022, which stays open by design. A second suite with three structured-row edits
exposed a new open finding: the LLM's reading of table rows flips under meaning-preserving edits
(6 of 33), and consensus inherits it, while the lexicon holds (section 12).

<img src="docs/figures/fig_metamorphic.png" alt="Metamorphic robustness: violation rate per relation for each arm, with defer and flag in a separate table">

**Read these results honestly**

- **The lexicon beat the LLM on development** (13/16 vs 10/16). The order reversed on test (4/7 vs 5/7). With samples this small, neither difference is meaningful (sections 2 and 3).
- **Envelope vs a fixed plus or minus 1 band.** The band covers more (dev 15/16, test 7/7), but it always spans up to three categories and never asks a question. The envelope averages 1.71 categories on test and names the deciding finding (sections 2 and 3).
- **Small n.** The test set has 7 cases with a numeric reference, and every interval overlaps. What doesn't depend on n is the zero contradiction rate of the rule-computed arms (section 10).
- **Clustering.** One article supplies 11 of the 27 cases (one per-lesion table), all in development; the 27 cases come from 16 independent sources (section 10).
- **Rule-generated gold.** The robustness test measures feature recovery under varied phrasing, not clinical accuracy. Its error list informed one prompt definition (sections 9 and 10).
- **Pre-registration.** The consensus change and its decision rule were committed before implementation, under the tag `pre-registration`, and the LLM-only system is reported as an ablation regardless of which scored higher (section 1).

## Data

No hospital or private patient data is used. Raw downloads stay in the git-ignored `data/raw/`, and
`data/manifest.csv` records source, licence, sha256 and size for every file
([docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)).

| Source | Used for | Count | Licence |
| --- | --- | --- | --- |
| Radiopaedia, PMC (entered by hand) | real-case text evaluation | 5 cases | CC BY-NC-SA 3.0 / CC BY 4.0 |
| Europe PMC open-access case reports | real-case text evaluation | 1,184 articles found to 941 licence-compatible to 59 candidates to **22 accepted** after review | CC BY, CC BY-NC, CC0, CC BY-NC-SA |
| WAW-TACE (Zenodo 12741586) | size-measurement variability, label analysis | 233 patients, 343 lesions | CC BY 4.0 |
| HCC-TACE-Seg (TCIA via IDC) | CT previews, measured sizes | 10 patients | CC BY 4.0 |
| Generated reports and demo samples | robustness test, demo | 200, 10 (synthetic) | MIT (this project) |

WAW-TACE shows why the envelope has a size tolerance: the median discrepancy between mask and clinical
diameters is 4.3 mm, and 20% of lesions lie within plus or minus 2 mm of a cut-off (EVALUATION.md section 8).

## Who it is for

| Role | View | What they get |
| --- | --- | --- |
| Radiologists | Analyse | Check a draft before signing: the category, its evidence and what could change it |
| Residents | Why trace | See how each finding moves the category, step by step through the table |
| Quality leads | Batch audit | Find impressions that disagree with their own findings, with CSV export |
| Tumour boards | Decision card | Know which observations are settled and which need one more answer |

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

**Without Ollama**, or if the model isn't installed, the app falls back to the deterministic lexicon
extractor (arm B2) and shows why. The rule engine, envelope and impression are unchanged.

`reproduce.ps1` never scores the held-out test split. That split runs only with `RADS_RUN_TEST=1`, and
every run is logged in `data/real/test_runs.log`.

## Project layout

```
radsenvelope/
  rules/lirads_ct_mri_v2018.yaml   versioned ACR table as a rule list, growth rules, management, scope (revision scope.2)
  rules/lungrads_ct_v2022.yaml     Lung-RADS v2022 rule list (generality demonstration, no real-case evaluation)
  extraction/                      segmentation, LLM and lexicon extractors, consensus, size guard, scope gate
  engine/                          rule set and decision trace, Certainty Envelope, longitudinal growth, exam summary
  generation/impression.py         rule-consistent impression and parse-back verification
  export/fhir.py                   HL7 FHIR R4 Bundle
  evaluation/                      baselines B1-B4, comparison, metrics, real cases, robustness generator, provenance
  api/                             FastAPI service (app.py) and product features (report check, addendum, CSV)
  pipeline.py                      end-to-end pipeline shared by the API, CLI and evaluation
  lungrads.py                      Lung-RADS report path (lexicon extractor, same engine)
web/                               landing page (landing.html) and analyser (index.html), self-hosted Inter font
data/
  real/                            27 real cases, frozen split, dev/test results, test-run log, WAW-TACE analysis
  benchmark/                       robustness-test results
  samples/                         synthetic demo reports S1-S10
  manifest.csv                     provenance of every downloaded file
data_tools/                        harvesting, review merge, split, figures, evaluation report (separate .venv-data)
docs/                              ARCHITECTURE.md, EVALUATION.md, DATA_SOURCES.md, error analyses, figures/
tests/                             property, protocol and integration tests
setup.ps1, run.ps1, reproduce.ps1
```

## Limitations and scope

- **Scope.** The LI-RADS CT/MRI v2018 core diagnostic table for untreated observations, with one-step ancillary adjustment. LR-1, LR-M, LR-TIV, treated observations (LR-TR) and ultrasound/CEUS LI-RADS are deferred to the radiologist with the reason shown.
- **Lung-RADS scope.** Lung-RADS has no real-case evaluation, because we have no Lung-RADS reports; it is a generality demonstration with full table coverage. Covered: category 1 by benign features; solid nodules at baseline, new and growing; part-solid nodules at baseline, new, and existing nodules by the context of their solid component; non-solid nodules; juxtapleural nodules with the benign-appearance carve-out, falling back to the solid rules otherwise. Deferred to the radiologist, each with its own reason: stable solid nodules; existing part-solid nodules with a stable solid component; all airway nodules; all cystic lesions; non-solid nodules of 30 mm or more growing above the slow-growth threshold; the multi-exam slow-growth criterion; category 0; category 4X when the nodule is or may be category 3 or 4; the S modifier; and any exam that is not a low-dose screening CT. Extraction is lexicon-only: a Lung-RADS prompt could not be validated without real reports. Size tolerance is 1.5 mm, from Lung-RADS' own growth threshold rather than a measurement study (LI-RADS uses 2 mm from WAW-TACE). EVALUATION.md section 13.
- **Evidence base.** A small, published, LR-5-heavy real-case set; no radiologist validation and a single annotator so far (EVALUATION.md section 10).
- **Text only.** No images are read; sizes come from the report.
- **Not a medical device.** This is a research prototype for decision support, and a radiologist must confirm every category.

## Roadmap

1. Radiologist validation of references and error attribution
2. Reference reproducibility: an independent annotator's reading of the development reports, run through the published table and compared with the published categories (sheet and guide ready)
3. A larger held-out test set, pre-registered and scored once, with a risk-coverage curve
4. BI-RADS as a new rule file on the same engine, and a Lung-RADS real-case evaluation if reports become available
5. External evaluation on RXL-RADSet
6. Image features: lesion size from CT masks (WAW-TACE)
7. An evidence-consistency check: test whether the quoted span is compatible with the state asserted, which would catch "wash-in" quoted in support of APHE absent (EPMC004, EVALUATION.md section 14). Not implemented: it needs its own development-error analysis and its own protocol change, and the test split has already been scored

## Team

**Batch No. 72**, Department of Computer Science and Engineering, M.S. Ramaiah University of Applied Sciences

- Mailey Manjunath
- Pranav Vishwanath Kashyap
- Devansh Baliyan

Guide: Mr. Karthik D U

## Licence

Source code: MIT (see [LICENSE](LICENSE)). Data files keep the licence of their source, recorded per case
and in `data/manifest.csv`. The Inter font is under the SIL Open Font License (`web/static/fonts/OFL-Inter.txt`).
