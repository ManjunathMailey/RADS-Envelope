r"""
Slide figures from the committed result files (no number is typed by hand).

    .\.venv-data\Scripts\python.exe data_tools\make_figures.py

Writes 300 dpi PNGs with a white background and no titles into docs\figures\:
  fig_accuracy_dev_test.png   accuracy with 95 % Wilson CIs, all arms, development vs test (real cases)
  fig_contradiction.png       share of cases whose category contradicts the system's own features
  fig_alerts.png              decision-critical alerts vs flagging any uncertainty (robustness test)
  fig_confusion_real.png      Ours-consensus confusion matrix on development + test real cases
  fig_metamorphic.png         metamorphic violation rate per relation, one group per arm (real reports)
  fig_risk_coverage.png       error rate against the share of cases committed to (risk-coverage)
  fig_envelope_example.png    the Certainty Envelope on one real development report
  fig_architecture.png        the pipeline stages around the declarative rule file (drawn, no result data)
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures"
INK, MUTED, LINE, ACCENT, LIGHT = "#1d1d1f", "#6e6e73", "#e3e3e8", "#0071e3", "#a1a1a6"
NAMES = {"B1": "B1\nLLM-direct", "B2": "B2\nlexicon+rules", "B3": "B3\nLLM+rules", "B4": "B4\nhybrid",
         "Ours": "Ours\nLLM-only", "OursC": "Ours-\nconsensus"}
ORDER = ("B1", "B2", "B3", "B4", "Ours", "OursC")
FONT = ["Inter", "Segoe UI", "DejaVu Sans"]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(LINE)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.label.set_color(MUTED)
    ax.grid(axis="y", color=LINE, linewidth=0.6)
    ax.set_axisbelow(True)


def save(fig, name):
    fig.savefig(OUT / name, dpi=300, facecolor="white", bbox_inches="tight")
    plt.close(fig)
    print("->", OUT / name)


def accuracy(dev, test):
    fig, ax = plt.subplots(figsize=(9, 4.2))
    width, xs = 0.38, range(len(ORDER))
    for j, (res, label, colour) in enumerate(((dev, "Development (n=16)", LIGHT), (test, "Test (n=7)", INK))):
        vals, lo, hi = [], [], []
        for s in ORDER:
            a = res["systems"][s]["summary"]["accuracy"]
            vals.append(a["value"])
            lo.append(a["value"] - a["ci95"][0])
            hi.append(a["ci95"][1] - a["value"])
        pos = [x + (j - 0.5) * width for x in xs]
        bars = ax.bar(pos, vals, width, color=colour, label=label, zorder=2)
        ax.errorbar(pos, vals, yerr=[lo, hi], fmt="none", ecolor=MUTED, elinewidth=1, capsize=3, zorder=3)
        for b, s in zip(bars, ORDER):
            a = res["systems"][s]["summary"]["accuracy"]
            ax.text(b.get_x() + b.get_width() / 2, 0.02, f"{a['k']}/{a['n']}", ha="center", va="bottom", fontsize=7,
                    color="white" if colour == INK else INK)
    ax.set_xticks(list(xs), [NAMES[s] for s in ORDER])
    for t, s in zip(ax.get_xticklabels(), ORDER):
        if s == "OursC":
            t.set_color(ACCENT)
            t.set_fontweight("bold")
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Accuracy (95% Wilson CI)")
    ax.legend(frameon=False, fontsize=9, labelcolor=MUTED, loc="upper left")
    style(ax)
    save(fig, "fig_accuracy_dev_test.png")


def contradiction(rob, dev):
    groups = [("Robustness test\n(rule-generated gold)", rob), ("Real development cases", dev)]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    for i, (label, res) in enumerate(groups):
        b1 = res["systems"]["B1"]["summary"]["contradiction_rate"]
        rule = res["systems"]["OursC"]["summary"]["contradiction_rate"]
        for j, (val, txt, colour) in enumerate(((b1, "LLM-direct (B1)", INK), (rule, "Rule-computed (B2, B3, Ours)", ACCENT))):
            x = i + (j - 0.5) * 0.36
            ax.bar(x, val["value"], 0.34, color=colour, label=txt if i == 0 else None, zorder=2)
            ax.text(x, val["value"] + 0.02, f"{val['k']}/{val['n']}\n{val['value']:.1%}", ha="center", va="bottom",
                    fontsize=8, color=INK)
    ax.set_xticks([0, 1], [g for g, _ in groups])
    ax.set_ylim(0, 0.62)
    ax.set_ylabel("Category contradicts own features")
    ax.legend(frameon=False, fontsize=9, labelcolor=MUTED, loc="upper right")
    style(ax)
    save(fig, "fig_contradiction.png")


def alerts(rob):
    m = rob["systems"]["OursC"]["summary"]
    vals = [("Decision-critical alerts\n(management changes)", m["alert_rate"], ACCENT),
            ("Flag any uncertainty", m["any_uncertainty_rate"], LIGHT)]
    fig, ax = plt.subplots(figsize=(6, 3.2))
    for i, (label, p, colour) in enumerate(vals):
        ax.barh(i, p["value"], 0.55, color=colour, zorder=2)
        ax.text(p["value"] + 0.01, i, f"{p['k']}/{p['n']}  ({p['value']:.0%})", va="center", fontsize=9, color=INK)
    ax.set_yticks([0, 1], [v[0] for v in vals])
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("Share of 200 robustness-test reports")
    style(ax)
    ax.grid(axis="x", color=LINE, linewidth=0.6)
    ax.grid(axis="y", visible=False)
    save(fig, "fig_alerts.png")


def confusion(dev, test):
    gold_labels = ["LR-2", "LR-3", "LR-4", "LR-5", "LR-M / TIV"]
    pred_labels = ["LR-2", "LR-3", "LR-4", "LR-5", "deferred", "not assignable"]
    gold_map = lambda g: g if g in ("LR-2", "LR-3", "LR-4", "LR-5") else "LR-M / TIV"
    pred_map = lambda p: p if p in ("LR-2", "LR-3", "LR-4", "LR-5") else ("deferred" if p == "defer" else "not assignable")
    rows = dev["systems"]["OursC"]["rows"] + test["systems"]["OursC"]["rows"]
    full = [[0] * len(pred_labels) for _ in gold_labels]
    for r in rows:
        full[gold_labels.index(gold_map(r["gold"]))][pred_labels.index(pred_map(r["pred"]))] += 1
    keep_r = [i for i in range(len(gold_labels)) if any(full[i])]
    keep_c = [j for j in range(len(pred_labels)) if any(full[i][j] for i in range(len(gold_labels)))]
    m = [[full[i][j] for j in keep_c] for i in keep_r]
    row_names, names = [gold_labels[i] for i in keep_r], [pred_labels[j] for j in keep_c]
    fig, ax = plt.subplots(figsize=(5.6, 3.9))
    vmax = max(max(row) for row in m) or 1
    ax.imshow(m, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("n", ["#ffffff", ACCENT]), vmin=0, vmax=vmax)
    for i, row in enumerate(m):
        for j, v in enumerate(row):
            ax.text(j, i, str(v), ha="center", va="center", fontsize=10, color="white" if v > vmax * 0.55 else INK)
    ax.set_xticks(range(len(names)), names, rotation=0, fontsize=8, color=MUTED)
    ax.set_yticks(range(len(row_names)), row_names, fontsize=8, color=MUTED)
    ax.set_xlabel(f"Ours-consensus (n = {len(rows)} real cases, development + test)", color=MUTED, fontsize=8)
    ax.set_ylabel("Radiologist reference", color=MUTED, fontsize=8)
    for s in ax.spines.values():
        s.set_color(LINE)
    save(fig, "fig_confusion_real.png")


METAMORPHIC_ARMS = (("lexicon", "Lexicon\n+ rules"), ("llm", "LLM\n+ rules"),
                    ("consensus", "Consensus\n+ rules"), ("b1_llm_direct", "B1\nLLM-direct"))
METAMORPHIC_ROBUSTNESS = (("invariant", "Invariant"), ("no_increase", "No increase"), ("no_decrease", "No decrease"))
# capability columns: defer split by injected wording (by_transform), then flag (by_relation)
METAMORPHIC_CAPABILITY_COLUMNS = (("by_transform", "inject_tumour_in_vein", "Defer\nTIV"),
                                  ("by_transform", "inject_rim_targetoid", "Defer\nLR-M"),
                                  ("by_transform", "inject_treated", "Defer\nLR-TR*"),
                                  ("by_relation", "flag", "Flag"))
GREYS = (INK, MUTED, LIGHT)


def metamorphic():
    """Left: robustness, the comparison every arm shares (same edited reports, same seed).
    Right: capability coverage (defer, flag) as a separate table, never as bars beside the others."""
    runs = [(name, json.loads(p.read_text(encoding="utf-8")))
            for arm, name in METAMORPHIC_ARMS if (p := ROOT / "data" / "metamorphic" / f"{arm}.json").exists()]
    if not runs:
        print("metamorphic: no results yet, skipped")
        return
    fig, (ax, tab) = plt.subplots(1, 2, figsize=(11, 3.9), gridspec_kw={"width_ratios": [2.3, 1]})
    width = 0.8 / len(METAMORPHIC_ROBUSTNESS)
    top = 0.0
    for j, ((key, label), colour) in enumerate(zip(METAMORPHIC_ROBUSTNESS, GREYS)):
        for i, (_, run) in enumerate(runs):
            t = run["summary"]["by_relation"].get(key, {"n": 0, "violations": 0, "rate": 0.0})
            x = i + (j - (len(METAMORPHIC_ROBUSTNESS) - 1) / 2) * width
            ax.bar(x, t["rate"], width * 0.92, color=colour, label=label if i == 0 else None, zorder=2)
            ax.text(x, t["rate"] + 0.004, f"{t['violations']}/{t['n']}", ha="center", va="bottom", fontsize=6.5,
                    color=MUTED)
            top = max(top, t["rate"])
    labels = []
    for name, run in runs:
        rows = [run["summary"]["by_relation"][k] for k, _ in METAMORPHIC_ROBUSTNESS]
        n, bad = sum(r["n"] for r in rows), sum(r["violations"] for r in rows)
        labels.append(f"{name}\n{bad}/{n} ({bad / n:.1%})")
    ax.set_xticks(range(len(runs)), labels)
    ax.set_ylim(0, max(0.1, top * 1.3))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_ylabel("Violation rate, robustness relations")
    ax.legend(frameon=False, fontsize=8, labelcolor=MUTED, ncol=len(METAMORPHIC_ROBUSTNESS), loc="upper left")
    style(ax)

    tab.axis("off")
    cells = [[name.replace("\n", " ")] + [f"{run['summary'][group][k]['violations']}/{run['summary'][group][k]['n']}"
                                          for group, k, _ in METAMORPHIC_CAPABILITY_COLUMNS]
             for name, run in runs]
    t = tab.table(cellText=cells, colLabels=["Arm"] + [lab for _, _, lab in METAMORPHIC_CAPABILITY_COLUMNS],
                  loc="center", cellLoc="center", colLoc="center", colWidths=[0.44, 0.14, 0.14, 0.14, 0.14])
    t.auto_set_font_size(False)
    t.set_fontsize(8)
    t.scale(1, 2.0)
    for (r, c), cell in t.get_celld().items():
        cell.set_edgecolor(LINE)
        cell.get_text().set_color(MUTED if r == 0 else INK)
    tab.set_title("Capability coverage (violations / cases)\nseparate from robustness, not pooled",
                  fontsize=8.5, color=MUTED, pad=4)
    tab.text(0.5, 0.02, "*LR-TR is not in B1's answer vocabulary;\nit can decline only as not assignable",
             transform=tab.transAxes, ha="center", va="bottom", fontsize=6.5, color=MUTED)
    fig.suptitle("Original suite (seed 2026), run before the Phase 5 extraction changes\n"
                 "the post-Phase 5 runs are in EVALUATION.md section 12", fontsize=9, color=INK, y=1.08)
    save(fig, "fig_metamorphic.png")

RC_SYSTEMS = (("OursC", "Ours-consensus (primary)", "o", INK), ("Ours", "Ours, LLM only", "s", MUTED),
              ("B2", "B2 lexicon + rules", "^", LIGHT), ("B3", "B3 LLM + rules", "D", MUTED),
              ("B1", "B1 LLM-direct", "x", ACCENT))


def risk_coverage():
    """Development set: risk (error rate among committed cases) against coverage, as each system declines more."""
    rc = load("data/real/risk_coverage.json")
    if not rc:
        print("risk_coverage: run python -m radsenvelope.evaluation.risk_coverage first")
        return
    dev = rc["development"]
    fig, ax = plt.subplots(figsize=(6.8, 4.2))
    for key, name, marker, colour in RC_SYSTEMS:
        if key not in dev:
            continue
        pts = dev[key]["points"]
        order = [p for p in ("assigned", "no_alert", "single_category") if p in pts]
        xs = [pts[p]["coverage"] for p in order]
        ys = [pts[p]["risk"] for p in order]
        ax.plot(xs, ys, marker=marker, color=colour, label=name, linewidth=1.2, markersize=6, zorder=3)
        for p in order:
            ax.annotate(f"{pts[p]['errors']}/{pts[p]['covered']}", (pts[p]["coverage"], pts[p]["risk"]),
                        textcoords="offset points", xytext=(6, 4), fontsize=6.5, color=MUTED)
    ax.set_xlim(0, 1.05)
    ax.set_ylim(-0.03, 1.0)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_xlabel("Coverage: graded development cases the system commits to")
    ax.set_ylabel("Risk: committed cases with a wrong category")
    ax.legend(frameon=False, fontsize=7.5, labelcolor=MUTED, loc="upper left")
    ax.set_title("Each envelope system: all answers, then without decision-critical alerts\n"
                 f"(development, n = {dev['OursC']['points']['assigned']['graded']} graded; labels are errors / committed)",
                 fontsize=8.5, color=MUTED)
    style(ax)
    save(fig, "fig_risk_coverage.png")

STATE_WORD = {"present": "present", "absent": "absent", "uncertain": "possible", "not_documented": "not mentioned"}
FEATURE_WORD = {"aphe": "APHE (nonrim)", "washout": "Washout", "capsule": "Capsule", "growth": "Threshold growth"}


def envelope_example():
    """One real development report through point category, envelope, witnesses, management, alert and question."""
    import textwrap
    x = load("data/real/envelope_example.json")
    if not x:
        print("envelope_example: run data_tools/envelope_example.py first")
        return
    fig = plt.figure(figsize=(13.5, 4.9))
    W, H, gap, top = 0.152, 0.74, 0.012, 0.86
    lefts = [0.012 + i * (W + gap) for i in range(6)]
    titles = ["1  Report", "2  Readers", "3  Point category", "4  Envelope", "5  Management", "6  Decisive question"]
    axes = []
    for i, (left, title) in enumerate(zip(lefts, titles)):
        ax = fig.add_axes([left, top - H, W, H])
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis("off")
        ax.add_patch(matplotlib.patches.FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0,rounding_size=0.04",
                                                       linewidth=0.8, edgecolor=LINE, facecolor="white"))
        ax.text(0.06, 0.94, title, fontsize=9, fontweight="bold", color=INK, va="top")
        axes.append(ax)
        if i < 5:
            fig.patches.append(matplotlib.patches.FancyArrowPatch((left + W, top - H / 2), (left + W + gap, top - H / 2),
                               transform=fig.transFigure, arrowstyle="-|>", mutation_scale=9, color=MUTED, linewidth=0.8))
    # 1 report: the cells that matter, with the APHE cell marked
    cells = [c.strip() for c in x["report"].split(";")]
    keep = [c for c in cells if c.split(":")[0].strip().lower().startswith(("hcc size", "aphe", "enhancing", "non-peripheral", "threshold"))]
    y = 0.80
    for c in keep:
        bold = c.lower().startswith("aphe")
        for line in textwrap.wrap(c.replace("\u201c", '"').replace("\u201d", '"'), 26):
            axes[0].text(0.06, y, line, fontsize=7.4, color=INK if bold else MUTED, fontweight="bold" if bold else "normal", va="top")
            y -= 0.058
        y -= 0.03
    axes[0].text(0.06, 0.06, f"{x['case']}, development split", fontsize=6.6, color=MUTED)
    # 2 readers
    y = 0.80
    axes[1].text(0.06, y, "LLM        lexicon     →  used", fontsize=6.8, color=MUTED, va="top")
    y -= 0.08
    for k in ("aphe", "washout", "capsule", "growth"):
        a, b, used = x["readers"]["llm"][k], x["readers"]["lexicon"][k], x["features"][k]
        dis = k in (x["disagreements"] or [])
        axes[1].text(0.06, y, FEATURE_WORD[k], fontsize=7.4, color=INK, va="top", fontweight="bold" if dis else "normal")
        y -= 0.052
        axes[1].text(0.06, y, f"{STATE_WORD[a]:<10} {STATE_WORD[b]:<10} → {STATE_WORD[used]}", fontsize=6.9,
                     color=ACCENT if dis else MUTED, va="top", family="monospace")
        y -= 0.072
    axes[1].text(0.06, y, f"Size {x['size_mm']:g} mm ± {x['tolerance_mm']:g}", fontsize=7.4, color=INK, va="top")
    axes[1].text(0.06, 0.06, "The readers disagree on APHE,\nso it is kept as possible.", fontsize=6.8, color=ACCENT)
    # 3 point category
    axes[2].text(0.5, 0.62, x["point"], fontsize=30, fontweight="bold", ha="center", color=INK)
    axes[2].text(0.5, 0.45, "ACR tie-break: a possible\nfeature counts as absent", fontsize=7.4, ha="center", color=MUTED, va="top")
    axes[2].text(0.06, 0.06, " → ".join(s["value"].split(" -> ")[0] for s in x["trace"][:1]) + f", {x['size_mm']:g} mm,\n"
                 + x["trace"][2]["value"].split(" (")[0] + " additional feature(s)", fontsize=6.6, color=MUTED)
    # 4 envelope strip
    cats = ["LR-2", "LR-3", "LR-4", "LR-5"]
    for j, c in enumerate(cats):
        x0 = 0.07 + j * 0.218
        on, point = c in x["envelope"], c == x["point"]
        axes[3].add_patch(matplotlib.patches.FancyBboxPatch((x0, 0.56), 0.2, 0.14, boxstyle="round,pad=0,rounding_size=0.03",
                          facecolor=INK if point else ("white" if on else "#f2f2f4"), edgecolor=INK if on else LINE, linewidth=1.1))
        axes[3].text(x0 + 0.1, 0.63, c[3:], ha="center", va="center", fontsize=10, fontweight="bold",
                     color="white" if point else (INK if on else LIGHT))
    y = 0.44
    for c in x["envelope"]:
        axes[3].text(0.07, y, f"{c}: " + ("as documented" if c == x["point"] else "if " + ", ".join(x["witnesses"][c])),
                     fontsize=7.4, color=INK, va="top")
        y -= 0.1
    axes[3].text(0.06, 0.06, "Every category reachable over\nthe unresolved inputs", fontsize=6.8, color=MUTED)
    # 5 management classes and the alert
    y = 0.80
    for c in x["envelope"]:
        axes[4].text(0.06, y, c, fontsize=8, fontweight="bold", color=INK, va="top")
        y -= 0.058
        for line in textwrap.wrap(x["management"][c], 30):
            axes[4].text(0.06, y, line, fontsize=7, color=MUTED, va="top")
            y -= 0.05
        y -= 0.04
    if x["decision_critical"]:
        axes[4].add_patch(matplotlib.patches.FancyBboxPatch((0.05, 0.05), 0.9, 0.17, boxstyle="round,pad=0,rounding_size=0.03",
                          facecolor="#fff5e5", edgecolor="#9a5b00", linewidth=0.8))
        axes[4].text(0.5, 0.135, "Decision-critical alert:\nthe categories differ in management", fontsize=7.1,
                     ha="center", va="center", color="#9a5b00")
    # 6 decisive question
    q = x["question"]
    for k, line in enumerate(textwrap.wrap(q["text"], 24)):
        axes[5].text(0.06, 0.80 - k * 0.058, line, fontsize=8, fontweight="bold", color=INK, va="top")
    axes[5].text(0.06, 0.52, f"Present  →  {', '.join(q['if_yes'])}", fontsize=8, color=INK, va="top")
    axes[5].text(0.06, 0.43, f"Absent   →  {', '.join(q['if_no'])}", fontsize=8, color=INK, va="top")
    axes[5].text(0.06, 0.30, f"Reference category: {x['reference']}", fontsize=7.4, color=ACCENT, va="top")
    axes[5].text(0.06, 0.06, "One answer removes the\nmanagement ambiguity", fontsize=6.8, color=MUTED)
    fig.text(0.012, 0.955, "The Certainty Envelope on one real development report", fontsize=10.5, color=INK, fontweight="bold")
    fig.text(0.012, 0.915, "Recomputed by the engine from the stored inputs of the primary arm; no value is typed by hand.",
             fontsize=8, color=MUTED)
    save(fig, "fig_envelope_example.png")


STAGES = {"extract": ("#dbeafe", "#1d4ed8"), "verify": ("#fef3c7", "#b45309"),
          "decide": ("#dcfce7", "#15803d"), "out": ("#ede9fe", "#6d28d9")}


def architecture():
    """The pipeline as the code runs it (no result data): each reader's output passes the evidence check and the
    size guard before the readers are combined; grounding and the scope gate follow; the declarative rule file feeds
    the one engine, then the envelope, the impression and the outputs (radsenvelope/pipeline.py)."""
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
    fig, ax = plt.subplots(figsize=(13, 5))
    ax.set_xlim(0, 130)
    ax.set_ylim(0, 50)
    ax.axis("off")

    def box(x, y, w, h, title, sub, stage):
        fill, edge = STAGES[stage]
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.25,rounding_size=1.2", fc=fill, ec=edge, lw=1.3))
        ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=8.4, color=INK, fontweight="bold")
        ax.text(x + w / 2, y + h * 0.29, sub, ha="center", va="center", fontsize=6.5, color=MUTED, linespacing=1.15)
        return (x, y, w, h)

    def at(b, side):
        x, y, w, h = b
        return {"r": (x + w, y + h / 2), "l": (x, y + h / 2), "t": (x + w / 2, y + h), "b": (x + w / 2, y)}[side]

    def arrow(a, b):
        ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, color=MUTED, lw=1.0, shrinkA=1, shrinkB=1))

    r = box(2, 29.5, 10, 9, "Report", "paste, .txt\nor .docx", "extract")
    s = box(15, 29.5, 12, 9, "Segmentation", "one block per\nobservation", "extract")
    llm_ = box(30, 35, 15, 8, "LLM extractor", "JSON-schema constrained,\nlocal model", "extract")
    lex = box(30, 24.5, 15, 8, "Lexicon extractor", "deterministic", "extract")
    g1 = box(48, 35, 17, 8, "Evidence + size guard", "no span: not documented\nsize must be in the text", "verify")
    g2 = box(48, 24.5, 17, 8, "Evidence + size guard", "no span: not documented\nsize must be in the text", "verify")
    c = box(68, 29.5, 14, 9, "Consensus", "readers disagree:\nuncertain", "extract")
    gr = box(85, 29.5, 17, 9, "Grounding check", "quoted words must\nappear in the report", "verify")
    sc = box(105, 29.5, 17, 9, "Scope gate", "defers LR-M, LR-TIV,\nLR-TR, ultrasound", "verify")
    for a, b in ((r, s), (llm_, g1), (lex, g2), (c, gr), (gr, sc)):
        arrow(at(a, "r"), at(b, "l"))
    arrow(at(s, "r"), at(llm_, "l"))
    arrow(at(s, "r"), at(lex, "l"))
    arrow(at(g1, "r"), at(c, "l"))
    arrow(at(g2, "r"), at(c, "l"))

    rf = box(2, 4, 21, 11, "Declarative rule file", "rule_list/1 YAML\nLI-RADS v2018 · Lung-RADS v2022", "out")
    e = box(27, 4, 17, 11, "Rule engine", "one interpreter,\nno system-specific code", "decide")
    v = box(48, 4, 21, 11, "Certainty Envelope", "reachable categories, witnesses,\nmanagement, decisive question", "decide")
    im = box(73, 4, 19, 11, "Impression", "generated from the result,\nparsed back and verified", "decide")
    ui = box(98, 10.5, 24, 6.5, "Analyser UI", "category, envelope, alert", "out")
    fh = box(98, 1.5, 24, 6.5, "HL7 FHIR R4 Bundle", "export", "out")
    for a, b in ((rf, e), (e, v), (v, im)):
        arrow(at(a, "r"), at(b, "l"))
    arrow(at(im, "r"), at(ui, "l"))
    arrow(at(im, "r"), at(fh, "l"))
    # scope gate to rule engine, routed through the gap between the rows
    (x0, y0), (x1, y1), gap = at(sc, "b"), at(e, "t"), 21.5
    ax.plot([x0, x0, x1], [y0 - 0.3, gap, gap], color=MUTED, lw=1.0, solid_joinstyle="round")
    arrow((x1, gap), (x1, y1))

    for i, (stage, label) in enumerate((("extract", "Extraction"), ("verify", "Verification"),
                                        ("decide", "Decision"), ("out", "Rule file and outputs"))):
        fill, edge = STAGES[stage]
        ax.add_patch(Rectangle((2 + i * 22, 46.2), 2.4, 2.2, fc=fill, ec=edge, lw=1.0))
        ax.text(5.2 + i * 22, 47.3, label, fontsize=7.5, color=MUTED, va="center")
    save(fig, "fig_architecture.png")


def main():
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = FONT
    dev, test = load("data/real/results.comparison.dev.json"), load("data/real/results.comparison.test.json")
    rob = load("data/benchmark/results_comparison.json")
    accuracy(dev, test)
    contradiction(rob, dev)
    alerts(rob)
    confusion(dev, test)
    metamorphic()
    risk_coverage()
    envelope_example()
    architecture()


if __name__ == "__main__":
    main()
