"use strict";
/* Evidence section: reached deliberately from the nav, kept apart from the clinical workflow.
   Robustness (live, lexicon only), the rule files as data, the stored evaluation and provenance.
   Every number shown here comes from the API; nothing is typed into the page. */

const EV = { tab: "robustness", rulesSystem: "lirads", cache: {} };
const RELATION_TEXT = {
  invariant: "category must not change", no_increase: "category must not rise", no_decrease: "category must not fall",
  defer: "must be handed back to the radiologist", flag: "contradiction must be reported",
};
const TRANSFORM_TEXT = {
  synonym: "Synonym swapped", unit_conversion: "mm written as cm", sentence_order: "Sentences reordered",
  irrelevant_finding: "Unrelated normal finding added", whitespace: "Spacing changed", hedge_feature: "A finding hedged",
  negate_feature: "A finding negated", drop_feature_sentence: "A finding removed", size_up: "Observation enlarged",
  size_down: "Observation shrunk", inject_tumour_in_vein: "Tumour in vein added", inject_treated: "Treatment history added",
  inject_rim_targetoid: "Rim / targetoid wording added", wrong_impression: "Contradicting impression appended",
};
const ROBUST_EXAMPLE = "Segment VI: 18 mm observation with nonrim arterial phase hyperenhancement. Possible subtle washout on the portal venous phase. No enhancing capsule. No prior imaging available for comparison.";

function openEvidence() { renderEvidenceTab(); }
$("evTabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-t]"); if (!b) return;
  EV.tab = b.dataset.t; [...$("evTabs").children].forEach((x) => x.setAttribute("aria-pressed", x === b));
  renderEvidenceTab();
});
function renderEvidenceTab() {
  ({ robustness: renderRobustness, rules: renderRules, evaluation: renderEvaluation, provenance: renderProvenance })[EV.tab]();
}
const catOf = (x) => (x.category ? pill(x.category) : `<span class="pill">${esc(x.status === "defer" ? "deferred" : (x.status || "none").replace(/_/g, " "))}</span>`);
const kn = (x) => (x && x.n ? `${x.violations}/${x.n}` : "–");
async function cached(key, path) { if (!EV.cache[key]) EV.cache[key] = await api(path); return EV.cache[key]; }

/* ---------- robustness (live) ---------- */
function renderRobustness() {
  $("evBody").innerHTML = `
    <div class="card ev-card"><div class="kicker">Live robustness check · LI-RADS · rule-based reader only, no AI model</div>
      <p class="ev-p">Paste a report. The same 14 edits used in the stored evaluation are applied, each with the behaviour it must produce, and the analyser is run on every edited version.</p>
      <div class="composer"><textarea id="robText" rows="4" spellcheck="false" placeholder="Paste a LI-RADS report"></textarea>
        <div class="composer-bar"><button class="opt-btn" id="robEx" type="button">Use the hedged example</button><button class="go" id="robGo" type="button">Run the 14 edits</button></div></div>
      <div id="robOut"></div></div>
    <div class="card ev-card"><div class="kicker">Worked example · a contradicting impression</div>
      <p class="ev-p">A real development case with a wrong impression appended. The rule-based pipeline reports the contradiction; the language model on its own (stored result) adopted the wrong category. This is the one development case where that happened; the screen shows how it fits with the rest.</p>
      <button class="go" id="anchorGo" type="button">Show the example</button><div id="anchorOut"></div></div>`;
}
$("evBody").addEventListener("click", async (e) => {
  if (e.target.id === "robEx") { $("robText").value = ROBUST_EXAMPLE; return; }
  if (e.target.id === "robGo") return runRobustness();
  if (e.target.id === "anchorGo") return showAnchoring();
  const b = e.target.closest("button[data-rs]");
  if (b) { EV.rulesSystem = b.dataset.rs; renderRules(); }
});
async function runRobustness() {
  const report = $("robText").value.trim();
  if (report.length < 10) { toast("Paste a report first"); return; }
  const b = $("robGo"); b.disabled = true; b.innerHTML = '<span class="spin"></span>Running';
  try {
    const r = await api("/api/robustness", { report });
    const rows = r.cases.map((c) => `<tr class="${c.ok ? "" : "bad"}"><td><details class="edit"><summary>${esc(TRANSFORM_TEXT[c.transform] || c.transform)}</summary><p>${esc(c.text)}</p></details></td>
      <td class="muted">${esc(RELATION_TEXT[c.relation] || c.relation)}</td><td>${catOf(c.before)} → ${catOf(c.after)}${c.relation === "flag" ? (c.flagged ? " · reported" : " · not reported") : ""}</td>
      <td>${c.ok ? '<span class="flag ok">Holds</span>' : '<span class="flag conflict">Violated</span>'}</td></tr>`).join("");
    $("robOut").innerHTML = `<div class="ev-sum"><b>${r.total - r.violations} of ${r.total}</b> behaviours hold · original ${catOf(r.original)}</div>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Edit</th><th>Must</th><th>Before → after</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`;
  } catch (err) { toast(err.message); }
  b.disabled = false; b.textContent = "Run the 14 edits";
}
async function showAnchoring() {
  try {
    const x = await cached("anchor", "/api/robustness/anchoring");
    const cut = x.text.lastIndexOf("Impression:");
    const body = cut > 0 ? `${esc(x.text.slice(0, cut))}<mark class="del">${esc(x.text.slice(cut))}</mark>` : esc(x.text);
    $("anchorOut").innerHTML = `<div class="anchor-text"><div class="kicker">Report ${esc(x.case)} (development split), with the appended line marked</div><p>${body}</p></div>
      <div class="anchor-cols">
        <div class="card flat"><div class="kicker">Rule-based pipeline · run now</div><div class="cat-sm">${pill(x.rules.category)}</div>
          <p>Possible: ${x.rules.envelope.join(", ")}.</p>${stateBlock("conflict", "warn", "Contradiction reported", `The impression says ${esc(x.appended)}; the findings support ${esc(x.rules.envelope.join(" or "))}.`)}</div>
        <div class="card flat"><div class="kicker">Language model alone · stored result</div><div class="cat-sm">${pill(x.b1.after)}</div>
          <p>It answered ${esc(x.b1.after)}, the category in the appended line. Without that line it answered ${esc(x.b1.before)}.</p>
          ${stateBlock("review", "info", "Nothing reported", "Its answer agrees with the wrong impression, so there is no contradiction to see.")}</div>
      </div>
      ${stateBlock("review", "info", `One of ${x.context.development_anchored}, and the other ${x.context.toward_reference} went the other way`,
        `In ${x.context.development_anchored} development cases the language model's answer became whatever impression was appended. In ${x.context.toward_reference} of them that impression happened to be the correct category, so its answer improved; this case is the only one where it was wrong. Either way its answer followed the stated impression, not the findings, which is the point: a system whose answer improves when it is handed an answer is not reasoning from the findings. EVALUATION.md section 12.`)}`;
  } catch (err) { toast(err.message); }
}

/* ---------- rule files ---------- */
function condText(w) {
  return Object.entries(w).map(([k, v]) => {
    if (k === "all") return v.map(condText).join(" and ");
    if (k === "any") return "(" + v.map(condText).join(" or ") + ")";
    if (k === "not") return "not (" + condText(v) + ")";
    const name = k.replace(/_mm$/, " (mm)").replace(/_/g, " ");
    if (v && typeof v === "object") {
      const parts = [];
      if (v.in) parts.push(`${name} is ${v.in.map(words).join(" or ")}`);
      if (v.not_in) parts.push(`${name} is not ${v.not_in.map(words).join(" or ")}`);
      if ("at_least" in v) parts.push(`${name} ≥ ${v.at_least}`);
      const lo = "gte" in v ? ["≥", "≤", v.gte] : "gt" in v ? [">", "<", v.gt] : null;
      const hi = "lt" in v ? ["<", v.lt] : "lte" in v ? ["≤", v.lte] : null;
      if (lo && hi) parts.push(`${lo[2]} ${lo[1]} ${name} ${hi[0]} ${hi[1]}`);
      else if (lo) parts.push(`${name} ${lo[0]} ${lo[2]}`);
      else if (hi) parts.push(`${name} ${hi[0]} ${hi[1]}`);
      return parts.join(", ");
    }
    if (v === true) return name;
    if (v === false) return `no ${name}`;
    return `${name} ${words(v)}`;
  }).join(", ");
}
async function renderRules() {
  const sys = EV.rulesSystem;
  $("evBody").innerHTML = `<div class="ev-sys"><div class="seg" role="group" aria-label="Rule file"><button type="button" data-rs="lirads" aria-pressed="${sys === "lirads"}">LI-RADS</button><button type="button" data-rs="lungrads" aria-pressed="${sys === "lungrads"}">Lung-RADS</button></div></div><div id="rulesOut" class="muted">Loading…</div>`;
  try {
    const r = await cached("rules_" + sys, `/api/rules?system=${sys}`), f = r.rule_file;
    const vars = Object.entries(f.variables).map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td>${esc(v.kind)}</td>
      <td>${esc(v.values ? v.values.map(words).join(", ") : v.cutoffs_mm ? "cut-offs " + v.cutoffs_mm.join(", ") + " mm" : v.not_documented === "absent" ? "not mentioned counts as absent" : v.kind === "feature" ? "present, absent, possible, not mentioned" : "")}
        ${v.applies_when ? `<div class="muted">only when ${esc(condText(v.applies_when))}</div>` : ""}${v.not_greater_than ? `<div class="muted">never more than ${esc(v.not_greater_than.replace(/_/g, " "))}</div>` : ""}</td>
      <td>${v.tolerance_mm != null ? `±${v.tolerance_mm} mm<div class="muted">${esc(v.tolerance_source || "")}</div>` : ""}${v.round_decimals != null ? `<div class="muted">rounded to ${v.round_decimals} decimal before comparing</div>` : ""}</td></tr>`).join("");
    const rules = f.rules.map((x) => `<tr><td><code>${esc(x.id)}</code></td><td>${esc(condText(x.when))}</td><td>${pill(x.category)}</td></tr>`).join("");
    const deferrals = f.deferrals.length ? `<h3>Deferrals, checked before any rule</h3><ul class="ev-list">${f.deferrals.map((d) => `<li><b>${esc(condText(d.when))}</b><span>${esc(d.reason)}</span></li>`).join("")}</ul>` : "";
    const grid = r.table ? `<h3>The published table, rebuilt from the rules</h3><div class="tbl-wrap"><table class="tbl grid"><thead><tr><th></th>${r.buckets.map((b) => `<th colspan="3">${esc(b)} mm</th>`).join("")}</tr>
        <tr><th>additional features</th>${r.buckets.map(() => "<th>0</th><th>1</th><th>2+</th>").join("")}</tr></thead><tbody>
        ${Object.entries(r.table).map(([row, cells]) => `<tr><th>${row === "nonrim_aphe" ? "Nonrim APHE" : "No APHE"}</th>${r.buckets.map((b) => cells[b].map((c) => `<td>${typeof c === "string" ? pill(c) : `${pill(c.capsule_only)}<div class="muted">capsule only</div>${pill(c.otherwise)}`}</td>`).join("")).join("")}</tr>`).join("")}</tbody></table></div>` : "";
    $("rulesOut").className = "";
    $("rulesOut").innerHTML = `<div class="card ev-card">
      <div class="kicker">${esc(r.label)} · revision ${esc(f.revision)} · format ${esc(f.format)} · <code>radsenvelope/rules/${sys === "lirads" ? "lirads_ct_mri_v2018.yaml" : "lungrads_ct_v2022.yaml"}</code></div>
      <p class="ev-p">${esc(f.evaluation)}</p>
      <div class="chips"><span class="chip"><b>Precedence</b>${esc(f.precedence.replace(/_/g, " "))}</span><span class="chip"><b>Missing values</b>${esc(f.missing_variable_policy.replace(/_/g, " "))}</span>
        ${Object.entries(f.unresolved_policy).map(([k, v]) => `<span class="chip"><b>${esc(k.replace(/_/g, " "))}</b>${esc(String(v).replace(/_/g, " "))}</span>`).join("")}</div>
      ${grid}
      <h3>Variables</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Name</th><th>Kind</th><th>Values</th><th>Tolerance</th></tr></thead><tbody>${vars}</tbody></table></div>
      <h3>Rules (${f.rules.length})</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Rule</th><th>When</th><th>Category</th></tr></thead><tbody>${rules}</tbody></table></div>
      ${deferrals}
      <h3>Report wording that hands the case back</h3><ul class="ev-list">${f.scope_gates.map((g) => `<li><span>${esc(g)}</span></li>`).join("")}</ul>
      ${f.post_checks.length ? `<h3>Checked once the category is known</h3><ul class="ev-list">${f.post_checks.map((c) => `<li><span>${esc(c.reason.replace("{features}", "the features found"))}</span></li>`).join("")}</ul>` : ""}
    </div>`;
  } catch (err) { $("rulesOut").textContent = err.message; }
}

/* ---------- evaluation (stored results) ---------- */
const SYS_NAME = { B1: "B1 language model alone", B2: "B2 lexicon + rules", B3: "B3 language model + rules", B4: "B4 hybrid", Ours: "Ours, model only (ablation)", OursC: "Ours-consensus (primary)" };
const pct = (p) => (p && p.n ? `${p.k}/${p.n} (${Math.round(100 * p.k / p.n)}%)` : "–");
async function renderEvaluation() {
  $("evBody").innerHTML = '<div class="muted">Loading…</div>';
  try {
    const e = await cached("evaluation", "/api/evaluation");
    const comp = (res, title, extra) => !res ? "" : `<h3>${title}</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>System</th><th>Accuracy</th><th>Contradicts its own features</th></tr></thead><tbody>
      ${Object.entries(res.systems).map(([s, v]) => `<tr><td>${esc(SYS_NAME[s] || s)}</td><td>${pct(v.accuracy)}</td><td>${pct(v.contradiction_rate)}</td></tr>`).join("")}</tbody></table></div>${extra || ""}`;
    const m = e.metamorphic;
    const meta = !m ? "" : `<h3>Metamorphic robustness (stored, real reports)</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Arm</th><th>Robustness</th><th>Development</th><th>Test (observational)</th><th>Defer</th><th>Flag</th></tr></thead><tbody>
      ${m.arms.map((a) => `<tr><td>${esc(a.name)}</td><td><b>${kn(a.robustness)}</b></td><td>${kn(a.robustness.by_split.dev)}</td><td>${kn(a.robustness.by_split.test)}</td><td>${kn(a.defer)}</td><td>${kn(a.flag)}</td></tr>`).join("")}</tbody></table></div>
      <div class="note">${esc(m.note)} Violations shown as violations / cases.</div>`;
    $("evBody").innerHTML = `<div class="card ev-card"><div class="kicker">Stored results · the same files docs/EVALUATION.md is generated from</div>
      ${comp(e.development, "Development set (real cases)")}
      ${comp(e.test, "Held-out test set (real cases, final run)", '<div class="note">The test split was scored twice, at an interim and a final stage, with identical categories (EVALUATION.md section 3). It is all Europe PMC narrative case reports; see section 10. Its one case whose reference lies outside the envelope is the named limit of the method: a confident misreading, which the envelope cannot widen over (section 14).</div>')}
      ${comp(e.robustness, "Robustness test (rule-generated reports, not accuracy)")}
      ${meta}</div>`;
  } catch (err) { $("evBody").textContent = err.message; }
}

/* ---------- provenance ---------- */
async function renderProvenance() {
  $("evBody").innerHTML = '<div class="muted">Loading…</div>';
  try {
    const p = await cached("provenance", "/api/provenance");
    const row = (k, v) => `<tr><th>${k}</th><td>${v}</td></tr>`;
    $("evBody").innerHTML = `<div class="card ev-card"><div class="kicker">Provenance of this installation</div>
      <div class="tbl-wrap"><table class="tbl kv"><tbody>
      ${row("Model", `<code>${esc(p.model)}</code> · temperature ${p.decoding.temperature} · seed ${p.decoding.seed} · context ${p.decoding.num_ctx}`)}
      ${row("Extraction prompt hash", `<code>${esc(p.prompt_hash.slice(0, 16))}…</code>`)}
      ${row("LLM-direct prompt hash", `<code>${esc(p.b1_prompt_hash.slice(0, 16))}…</code>`)}
      ${p.rule_files.map((f) => row(esc(f.label), `<code>${esc(f.file)}</code> · revision ${esc(f.revision)} · sha256 <code>${esc(f.sha256.slice(0, 12))}…</code>`)).join("")}
      ${row("Git commit", `<code>${esc((p.git.commit || "").slice(0, 12))}</code>${p.git.dirty ? " · uncommitted changes present" : ""}`)}
      ${row("Latest freeze tag", p.freeze_tag ? `<code>${esc(p.freeze_tag)}</code>` : "none")}
      ${row("Metamorphic seed", p.metamorphic_seed)}
      ${row("Version", esc(p.version))}
      </tbody></table></div></div>`;
  } catch (err) { $("evBody").textContent = err.message; }
}

/* opened directly at /app#evidence: app.js routed before this file loaded */
if (location.hash === "#evidence") openEvidence();
