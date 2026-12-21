# RADS-Envelope: Demo Guide

Everything you need to run the live demonstration, in order, with the exact text to paste. Anyone on
the team can follow this without knowing the code. Allow about six minutes for the eight main steps.

## Before you start

Do all of this **before** the session begins, not while the panel is watching.

1. Open PowerShell in the project folder and run `powershell -ExecutionPolicy Bypass -File .\run.ps1`.
   Leave that window open and minimised. Closing it kills the demo.
2. Wait until the browser opens on its own. The first analysis after startup is slower, so run one
   report now to warm it up and then clear the box.
3. Check the top right of the screen says the model is ready. If it says the deterministic reader is
   in use, the model is not running, so read the fallback section at the end of this guide.
4. Open this guide on a phone or a second screen. Do not read it off the laptop you are presenting from.
5. Zoom the browser to about 125 percent so the panel can read it from a distance.

## The screens

| Screen | How to reach it | What it does |
| --- | --- | --- |
| Landing page | the address on its own, `localhost:8000` | A one-page explanation of the product. Start here for ten seconds, then click **Try it**. |
| Analyse | `localhost:8000/app` | One report at a time. This is where the eight main steps happen. |
| Batch | the **Batch** tab at the top of the Analyse screen | Many reports at once, with a CSV export. |
| Evidence | the **Evidence** tab at the top | How the claims are checked: a live robustness test, the rule files, the stored evaluation and provenance. Only if asked, see Extras. |

## The buttons you will touch

- **LI-RADS / Lung-RADS** above the headline chooses the rule system. It starts on **LI-RADS**; leave it
  there for steps 1 to 7.
- **Analyse** runs the report that is in the box.
- **Try an example** loads one of the built-in demo reports.
- **Options** opens three settings: Standard or Thorough reading, the size tolerance slider, and the
  high-risk patient switch. You will leave these alone except in one optional step.
- **Add prior study** opens a second box for an older report, used in step five.
- **Why** opens the decision path, showing exactly which rule produced the category.
- **Copy**, **Download** and **Export FHIR** sit under the generated impression.

## One sentence to open with

Say this before you paste anything: "Everything you are about to see runs on this laptop. The report
never leaves the machine, and there is no internet connection involved."

## The demo, step by step

Each step says what to paste, what you will see, and the one line to say. Paste into the big box on
the **Analyse** screen and press **Analyse**. Clear the box between steps.

### Step 1. A real published case, clear answer

**Where it came from:** Radiopaedia, case RP002, a patient with chronic hepatitis B. A real report
written by a radiologist, not by us.

**Paste this:**

```
This lesion was not present on an MRI performed ~9 months earlier. T2 fat sat: mild hyperintensity of the lesion. Precontrast phase: mild hypointensity of a peripheral ovoid lesion in the right hepatic lobe. Arterial phase: intense enhancement of the 2.6 cm lesion (late arterial phase). Portal venous phase: decreased enhancement of the lesion on the portal venous phase with a faint capsule remaining; the lesion now appears to be isointense to background liver.
```

**What you will see:** **LR-5**, a single category, a green "safe to sign" state, no question asked,
and a full documentation score. The reference category for this case is also LR-5.

**Say:** "A real published case. The findings are complete, so there is only one category the rules
can reach. Nothing to discuss."

### Step 2. A second real case, from a journal article

**Where it came from:** a published case report, PMC001, a 44 year old man with alcoholic cirrhosis.

**Paste this:**

```
A 44-year-old male with alcoholic liver cirrhosis was found to have a hepatic lesion in segment 8, which gradually increased in size from 15 mm to 43 mm over 47 months. On contrast-enhanced abdominal CT, the round-shaped hepatic mass showed arterial enhancement and delayed washout. MRI revealed a heterogeneous mass with T2 hypointensity and T1 hyperintensity. A nodule-in-nodule appearance was observed. The lesion demonstrated heterogeneous arterial enhancement and washout on the portal venous phase, and hypointensity on hepatobiliary phase imaging.
```

**What you will see:** **LR-5** again.

**Say:** "Different source, different hospital, different writing style. Same behaviour."

### Step 3. The hedged case. This is the important one, slow down here.

**Paste this:**

```
Segment VI: 18 mm observation with nonrim arterial phase hyperenhancement. Possible subtle washout on the portal venous phase. No enhancing capsule. No prior imaging available for comparison.
```

**What you will see:**

- Category **LR-3**.
- The envelope strip shows **LR-3, LR-4 and LR-5** all lit, so three categories are still possible.
- An orange warning that this could change management.
- A question: **"Is the washout real and nonperipheral?"** with two buttons, Present and Absent. Two smaller
  questions follow it: threshold growth, and a re-measure prompt because 18 mm is close to the 20 mm cut-off.
- In the report text above, the words "Possible subtle washout" are highlighted as the reason.

**Say:** "The doctor wrote the word possible. The official rule says treat an unsure finding as absent,
which gives LR-3, repeat the scan in a few months. But if that washout is real this is LR-5, start
treatment. The system does not hide that. It shows both, and it asks the single question that would
settle it."

**Now click Present.** The envelope collapses to **LR-5** alone, the warning turns green, and a
suggested addendum sentence appears for the radiologist to paste into the report.

**Say:** "One click. The category updates, and the system drafts the sentence that should be added to
the report so the record stays consistent."

### Step 4. Catching a report that disagrees with itself

**Paste this, including the impression line at the end:**

```
Segment VII: 2.5 cm observation with arterial phase hyperenhancement, non-peripheral washout and an enhancing capsule. Stable compared with the prior study.
Impression: LI-RADS 3.
```

**What you will see:** the computed category is **LR-5**, and a report check panel marks the report
**contradicts**, because the impression at the bottom says LR-3 while the findings above it add up to LR-5.

**Say:** "This is the audit mode. It takes a report that is already written and checks the stated
category against the findings in the same report. In our measurements the language model alone
produced this kind of contradiction in about four reports out of ten."

### Step 5. Using an older scan to detect growth

**Click Add prior study first.** Two boxes appear.

**In the main report box paste:**

```
Segment VI: 21 mm observation with nonrim arterial phase hyperenhancement. No washout. No enhancing capsule.
```

**In the prior report box paste:**

```
Segment VI: 10 mm observation with nonrim arterial phase hyperenhancement.
```

**Set the dates:** prior exam 13 July 2026, current exam 13 November 2026. Leave the modality as MRI.

**What you will see:** the system works out that the lesion grew from 10 mm to 21 mm in four months,
which clears the growth rule, and the category becomes **LR-5**.

**Say:** "Nobody wrote the word growth anywhere in this report. The system compared the two studies
itself and applied the rule."

### Step 6. A case the system refuses to score

**Paste this:**

```
Segment IV: 32 mm mass with rim arterial phase hyperenhancement and peripheral washout. Targetoid restricted diffusion.
```

**What you will see:** no category at all. A message that this observation is outside the scope of the
CT and MRI rule table and is handed back to the radiologist, with the reason shown.

**Say:** "Rim enhancement and a targetoid appearance point to a different pathway, which has its own
algorithm we have not implemented. The system knows what it does not cover, and refusing is the safe
answer. A system that guesses outside its own scope is worse than one that says so."

### Step 7. A report that is missing something essential

**Paste this:**

```
Segment VI: small observation with arterial phase hyperenhancement and washout. No capsule.
```

**What you will see:** "Category cannot be assigned", because no size is written in the report, and
size decides which row of the rule table applies. The missing item is named: "Observation size is not documented."

**Say:** "We never invent a number. If the size is not written in the report, the system says so instead
of guessing."

### Step 8. The same engine, a second rule system: Lung-RADS

**Click New report, then click Lung-RADS** above the headline. The headline changes to Lung-RADS, the
examples change to chest CT reports, and a grey note says Lung-RADS has not been evaluated on real reports.

**Paste this:**

```
Low-dose screening CT. New part-solid nodule in the left lower lobe, 6 x 4 mm, with a 2 mm solid component.
```

**What you will see:** **Lung-RADS 3**, with 3 and 4A both lit, an orange "could change management"
warning, and the recommendation to repeat low-dose CT in 6 months. The findings list shows the nodule
type, new, a 5 mm mean diameter and the 2 mm solid component.

**Say:** "Nothing in the program was written for lungs. The same engine is reading a second rule file,
Lung-RADS, and the same uncertainty logic applies: within the measurement tolerance this nodule could
reach 4A, so it says so. Lung-RADS here is a demonstration of the engine with every cell of the table
tested; we have no real lung screening reports, so it has not been evaluated on real cases."

**If there is time, paste this too:**

```
Low-dose screening CT, baseline examination. Spiculated solid nodule in the left upper lobe measuring 13 x 11 mm.
```

**What you will see:** no category. It is handed back to the radiologist because spiculation on a
category 3 or 4 nodule is a judgement call in Lung-RADS (category 4X), not a table lookup.

**Click LI-RADS** again before taking questions, so the screen is back where it started.

**Then stop and take questions.** Eight steps is enough.

## Extras, only if there is time or if asked

Do not attempt all of these. Pick whichever the question invites.

### Uploading a file instead of pasting

Prepare this before the session: open Notepad, paste any one of the reports above, and save it as
`demo_report.txt` on the Desktop. In the demo, drag that file onto the report box, or use the file button
next to it. The text loads and you press Analyse as usual. Word documents ending in `.docx` work the same way.

**Say:** "A radiologist would not retype a report. It takes the file."

### Changing a finding and recomputing

After any LI-RADS analysis, the findings are listed with a dropdown each, showing present, absent, unsure
or not mentioned, and under each one the exact words from the report that justify it. Change one dropdown
and the result updates immediately.

A good one to try is step three: set the washout back to unsure and watch the envelope open from one
category back to three.

**Say:** "Every finding shows the words it came from, so a reviewer can check each step instead of trusting
the output. And if they disagree, they change it and the category recomputes."

### Batch mode, checking many reports at once

Make sure **LI-RADS** is selected on the Analyse screen first: with Lung-RADS selected, **Load examples** loads
the chest CT examples into the LI-RADS batch. Click the **Batch** tab at the top, then **Load examples**. Nine reports load (the tenth example has a prior study, so it is left out of batch mode). Press **Check reports**.

**What you will see:** a summary row across the top with the number of observations, how many contradict
the rules, how many could change management, how many need review, and the documentation score. Below it,
one row per report, each marked consistent, contradicts the rules, could change management or needs review.
There is an **Export CSV** button.

**Say:** "This is the view a quality lead would use. One pass over a department's reports, and it tells you
which ones disagree with their own findings."

**Careful:** demonstrate batch mode on the built-in examples, not on the real case file. On real cases many
rows come back as needing review because published reports often omit the size, and that distracts from the
point. Batch mode is LI-RADS only.

### Evidence: rewording does not change the answer

Click the **Evidence** tab. The **Robustness** view is open. Click **Use the hedged example**, then **Run the
14 edits**.

**What you will see:** "14 of 14 behaviours hold". Each row is one edit (a synonym, mm written as cm, the
sentences reordered, an unrelated normal finding, a finding removed, tumour in vein added, a wrong impression
appended, and so on), the behaviour it must produce, and the category before and after. Click an edit's name
to see the edited report.

**Say:** "We do not ask anyone to trust that the system is stable. It rewrites the report fourteen ways
whose effect is known in advance and checks each one. This runs on the rule-based reader, so it is instant."

### Evidence: the wrong impression

On the same screen, under **Worked example**, click **Show the example**.

**What you will see:** a real published case (EPMC014) with a wrong line appended at the end, "Impression:
LI-RADS 3". On the left, the rule-based pipeline computes LR-5 and reports the contradiction in red. On the
right, the stored result of the language model on its own: it answered LR-3, the wrong impression, although
without that line it had answered LR-5. Underneath, a grey box says this is one of ten cases, and that in the
other nine the appended impression happened to be correct, so the model's answer improved.

**Say:** "In ten cases the language model's answer simply became whatever impression was added to the report.
Nine times that impression happened to be right, so it looked better. This is the one time it was wrong. A
system whose answer improves when you hand it the answer is not reading the findings. Ours computes the
category from the findings, so the wrong line is caught, not copied."

**Do not say** the model is fooled by wrong impressions in general. It happened once in ten; the point is that
it follows whatever it is told, right or wrong.

### Evidence: the rule table is a file, not code

Click **Rule files**. LI-RADS shows the published diagnostic table rebuilt from the rule file, every variable
with its tolerance and where it came from, and all 19 rules. Click **Lung-RADS** to show the second file:
22 rules and 5 deferrals, each with its reason.

**Say:** "The rules are a versioned file. Changing a system means changing this file, which is tested cell by
cell, not rewriting the program."

**Evaluation** and **Provenance** show the stored results and exactly which model, prompt, rule file and
commit produced them. Open them only if asked.

### Showing the impression and the hospital export

Under every LI-RADS result there is a generated impression with **Copy**, **Download** and **Export FHIR**.

**Say:** "The impression is written from the rule result, not by the model, and then read back and checked
that it states the same category. The FHIR button exports the result in the standard format hospital systems
exchange, so this can feed into a real record system."

### The offline proof

If anyone asks about privacy or about sending data to a server, turn the laptop Wi-Fi off in front of them and
run step one again. It works exactly the same.

**Say:** "The model runs on this machine. There is nothing to send anywhere, which is the point for a hospital."

This is the strongest thirty seconds available to you. Use it if the chance comes.

## If something goes wrong

Stay calm and keep talking. Every one of these has an answer.

| Problem | What to do | What to say |
| --- | --- | --- |
| The page will not load | The PowerShell window was closed. Reopen it and run `run.ps1` again. Takes about ten seconds. | "One moment, bringing the server back up." |
| The screen says the deterministic reader is in use | The model is not running. Everything still works, but **skip step 1**, because that case comes out as LR-3 without the model. Use step 2 instead. Step 8 (Lung-RADS) and the Evidence screens never use the model, so they are unaffected. | "The local model is not loaded, so it is running the deterministic reader. The rules and the envelope are unchanged." |
| An analysis is slow | Normal. About five to seven seconds per report in Standard mode and about eleven in Thorough, longer on the first one after startup. Batch mode takes thirty to forty seconds for the nine examples. Lung-RADS is instant. | "It is reading the report now." |
| The laptop or the projector fails completely | Play the recorded demonstration video. | "I have a recording of the same session, let me play that." |
| A result differs from what this guide says | Do not argue with the screen. Read out what it actually shows and move on. | "That is what it computed, and the Why panel shows the path it took." |

## Five things never to do

1. **Never start the server while the panel is watching.** Have it running before you begin.
2. **Never type a report by hand during the demo.** Paste it. A typo changes the answer and wastes a minute.
3. **Never quote a number without saying how many cases it came from.** Say "five of seven", not "seventy-one percent".
4. **Never invent an answer under pressure.** "I do not have that figure in front of me, it is in our evaluation
   document" is a complete and acceptable answer.
5. **Never claim the system decides anything medical.** It computes a category from the published rule table, and
   a radiologist confirms every one. Say that whenever the question turns clinical.

## The one line to finish on

"The rules decide the category, so the report cannot contradict itself. What is left uncertain, we show instead
of hiding."
