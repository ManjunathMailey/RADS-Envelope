# Annotation guide: LI-RADS features in 27 report excerpts

Thank you for doing this. It takes about 45 minutes. Your labels let us measure how far two people
agree when they read the same reports, which tells us how much the reference labels in our
evaluation can be trusted. There are no right answers you need to match, and nobody will see your
sheet next to the system's output while you work.

## What you need

- The file you were given: `annotator_a_sheet.csv` or `annotator_b_sheet.csv`. Each person gets
  their own file. Both files contain the same 27 reports in the same order.
- Excel, LibreOffice or Google Sheets. Keep the file as CSV when you save it.
- This guide.

## The three rules that matter most

1. **Work alone.** Do not talk about the reports with the other annotator until both sheets are
   handed in. Agreement only means something if the two readings are independent.
2. **Do not look anything up about the cases.** Do not open the source articles, do not run the
   reports through the app, and do not look at any results file in the project. Read only the text
   in the sheet.
3. **Label what the report says, not what you think the image shows.** If the report does not
   mention a feature, the answer is `not_documented`, even if you suspect it was there.

## What to fill in

Each row is one report excerpt about one liver observation. Fill the five columns on the right.
Leave every other column exactly as it is.

| Column | What to write |
| --- | --- |
| `aphe` | one of `present`, `absent`, `uncertain`, `not_documented` |
| `washout` | one of `present`, `absent`, `uncertain`, `not_documented` |
| `capsule` | one of `present`, `absent`, `uncertain`, `not_documented` |
| `growth` | one of `present`, `absent`, `uncertain`, `not_documented` |
| `size_mm` | the observation's size in millimetres, as a number, or leave it empty if no size is written |
| `notes` | optional: anything you were unsure about, in a few words |

Type the four words exactly as shown, in lower case, with the underscore in `not_documented`.

## The four answers

- **`present`**: the report states the feature is there. "Arterial phase hyperenhancement",
  "washout on the portal venous phase", "enhancing capsule".
- **`absent`**: the report states the feature is not there. "No washout", "without a capsule",
  "no enhancing capsule".
- **`uncertain`**: the report mentions the feature but hedges. Words such as possible, probable,
  questionable, subtle, equivocal, suspicious for, cannot exclude, may represent.
  "Possible subtle washout" is `uncertain`.
- **`not_documented`**: the report does not mention the feature at all.

If one sentence says present and another says absent for the same observation, use `uncertain` and
write a note.

## The four features (LI-RADS CT/MRI v2018 definitions)

**`aphe`: nonrim arterial phase hyperenhancement.** The observation enhances more than the liver in
the arterial phase, and the enhancement is not only a peripheral rim. Words: arterial phase
hyperenhancement, arterial enhancement, hypervascular in the arterial phase, enhances avidly in the
arterial phase.
- If the report describes only **rim** or **peripheral ring** enhancement, write `absent` and note
  "rim". Rim enhancement is a different finding.

**`washout`: nonperipheral washout.** In the portal venous or delayed phase the observation becomes
darker than the liver. Words: washout, de-enhancement, hypoenhancement in the portal venous or delayed
phase, hypodense or hypointense on the delayed phase compared with liver.
- If the report says only **peripheral** washout, write `absent` and note "peripheral".
- Fading to the same brightness as the liver ("fades to background", "isointense to liver",
  "isoenhancing") is **not** washout: write `absent`, unless the report also says the observation
  becomes darker than the liver.

**`capsule`: enhancing capsule.** A smooth rim around the observation that enhances in the portal
venous or delayed phase. Words: capsule, enhancing capsule, pseudocapsule, capsular enhancement.
- A capsule described as thin or faint still counts as `present`. "No capsule" is `absent`.

**`growth`: threshold growth.** A size increase of at least 50 percent in six months or less, compared
with an earlier **CT or MRI**.
- `present`: the report says threshold growth, or gives two CT/MRI sizes and an interval from which it
  follows.
- `absent`: the report says stable or unchanged, or gives a CT/MRI comparison whose growth is below
  that bar (for example 12 mm to 14 mm over a year).
- `uncertain`: the report hedges ("possible interval growth").
- `not_documented`: no comparison with an earlier CT or MRI is described, including "no prior imaging"
  and growth seen only on ultrasound.

## Size

- Write the size of the observation the report is about, in millimetres. Convert centimetres:
  3.4 cm is `34`.
- If several dimensions are given, write the largest. "21 x 18 mm" is `21`.
- If the report gives a size from an earlier study and a current size, write the current one.
- If no size is written, leave the cell empty. Do not estimate one from words such as small or large.

## Some reports are table rows

About a third of the excerpts are rows copied from a published table, for example
`HCC Size (mm): <number>; APHE: <Yes or No>; Enhancing "Capsule": <Yes or No>; Non-Peripheral "Washout" in Portal Phase: <Yes or No>; Threshold Growth *: <Yes, No, or No prior examination>`.
Read them the same way: Yes is `present`, No is `absent`, "No prior examination" for growth is
`not_documented`, and the size is in the `HCC Size (mm)` cell.

## When you are done

1. Check that every one of the four feature cells has one of the four words in every row.
2. Save the file as CSV, keeping the same file name.
3. Send it back to the person who gave it to you. Do not send it to the other annotator.

## What happens next (for the project team)

```
.\.venv\Scripts\python.exe data_tools\annotator_kappa.py --sheets
```

reads `data/real/annotator_a_sheet.csv` and `data/real/annotator_b_sheet.csv`, writes Cohen's kappa
per feature, size agreement and the adjudicated labels (the labels both annotators agree on) to
`data/real/annotations/agreement.json`, and `data_tools/build_evaluation_report.py` puts them in
EVALUATION.md section 6. The extractor is scored against the adjudicated labels on development cases
only; held-out test cases are scored only in the single logged test run.
