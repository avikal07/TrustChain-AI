/* TrustChain AI - single page front end (vanilla JS, no build step) */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 });
const num = (v) => (typeof v === "number" ? nf.format(v) : String(v));
const pct = (v, d = 0) => (v == null ? "-" : (v * 100).toFixed(d) + "%");
const f3 = (v) => (v == null ? "-" : Number(v).toFixed(3));
const short = (h) => (h ? h.slice(0, 10) + "…" + h.slice(-6) : "");
const LABELS = { monthly_income: "Monthly income", existing_emi: "Existing EMI", credit_score: "Credit score", age: "Age",
  employment_years: "Years employed", employment_status: "Employment type", employment_verified: "Employment verified",
  bank_history_months: "Bank history (months)" };
const SRC = { credit_bureau: "Credit bureau", kyc_registry: "KYC registry", bank_statement: "Bank statement",
  employer_letter: "Employer letter", salary_slip: "Salary slip", application_form: "Application form" };
const PALETTE = ["#0b5d6b", "#a3262a", "#a85f00", "#4b5fa8", "#1b7f52", "#7a4b9c"];

let charts = [], network = null, FILTER = { round: "", decision: "", outcome: "" };

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = j.detail || msg; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("show"), 3800);
}
async function busy(msg, fn) {
  const o = document.createElement("div"); o.className = "busy";
  o.innerHTML = `<div><div class="spin"></div><b>${esc(msg)}</b><p class="muted" style="margin-top:6px">This runs locally and takes a few seconds.</p></div>`;
  document.body.appendChild(o);
  try { return await fn(); } catch (e) { toast("Something went wrong: " + e.message); throw e; } finally { o.remove(); }
}
const tag = (d) => `<span class="tag ${esc(d)}">${esc(d)}</span>`;
function killCharts() { charts.forEach((c) => c.destroy()); charts = []; if (network) { network.destroy(); network = null; } }
function chart(id, cfg) {
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = "#5a6a7d";
  const c = new Chart($("#" + id), cfg); charts.push(c); return c;
}
function split(a, r, e) {
  const t = a + r + e || 1;
  return `<div class="split" title="${a} approved, ${r} rejected, ${e} escalated"><i style="width:${a / t * 100}%;background:var(--approve)"></i><i style="width:${r / t * 100}%;background:var(--reject)"></i><i style="width:${e / t * 100}%;background:var(--escalate)"></i></div>`;
}

/* ------------------------------------------------------------ shell + status */
async function refreshStatus() {
  try {
    const s = await api("/api/status");
    const o = $("#chip-ollama");
    o.className = "chip " + (s.ollama.available ? "ok" : "warn");
    o.innerHTML = s.ollama.available
      ? `<i></i>Ollama ready · ${esc(s.ollama.model)}`
      : `<i></i>Ollama not detected. Explanations use built-in templates.`;
    const c = $("#chip-chain");
    c.className = "chip " + (s.chain.valid ? "ok" : "bad");
    c.innerHTML = s.chain.valid ? `<i></i>Audit chain intact · ${s.chain.checked} records` : `<i></i>Audit chain broken at ${esc(s.chain.broken_at)}`;
    window.__status = s;
  } catch (e) { /* server restarting */ }
}
function setNav(r) { $$("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.r === r)); }

/* ------------------------------------------------------------ overview */
async function viewOverview(main) {
  setNav("overview");
  const m = await api("/api/metrics");
  const head = `<div class="head"><div><h1>Decision audit overview</h1>
    <p>Every loan decision is explained, scored for trust and recorded in a tamper-evident log. Outcomes feed back into source trust and confidence.</p></div>
    <div class="actions">
      <button class="btn primary" id="b-demo">Run guided demo</button>
      <button class="btn" id="b-sim">Decide 150 new cases</button>
      <button class="btn" id="b-ff">Reveal outcomes and learn</button>
      <button class="btn danger" id="b-reset">Reset</button></div></div>`;
  let body;
  if (!m.totals.decisions) {
    body = `<div class="empty"><h2>No decisions yet</h2>
      <p>The guided demo creates three rounds of synthetic loan applications. Each round is decided, then its real outcomes are revealed so the system can learn before the next round.</p>
      <button class="btn primary" id="b-demo2">Run guided demo</button></div>`;
  } else {
    const judged = m.per_round.filter((p) => p.brier != null);
    const first = judged[0], last = judged[judged.length - 1];
    const arrow = (a, b, fmt) => b && a !== b ? `${fmt(a)}<small>→</small>${fmt(b)}` : fmt((last || {}).brier);
    body = `<div class="band">
      <div><div class="v num">${m.totals.decisions}</div><div class="l">decisions audited · ${m.totals.with_outcome} with known outcomes</div></div>
      <div><div class="v num ${judged.length > 1 && last.brier < first.brier ? "good" : ""}">${judged.length ? arrow(first.brier, last.brier, f3) : "-"}</div><div class="l">Brier score of confidence (lower is better)</div></div>
      <div><div class="v num ${judged.length > 1 && last.ece < first.ece ? "good" : ""}">${judged.length ? arrow(first.ece, last.ece, f3) : "-"}</div><div class="l">Calibration error (gap between confidence and reality)</div></div>
      <div><div class="v num">${last ? pct(last.auto_accuracy, 1) : "-"}</div><div class="l">accuracy of automatic decisions, latest round</div></div></div>
    <div class="panel"><header><h2>Rounds</h2><p>Round 0 uses prior beliefs. Later rounds use what earlier outcomes taught the system.</p></header>
      <div class="scroll"><table><thead><tr><th>Round</th><th>Knowledge</th><th>Decisions</th><th>Approve / reject / escalate</th><th class="r">Brier</th><th class="r">Calibration error</th><th class="r">Auto accuracy</th><th class="r">Failures</th></tr></thead><tbody>
      ${m.per_round.map((p) => `<tr><td><b>${p.round}</b></td><td class="muted">${p.round === 0 ? "Prior beliefs" : (p.judged || p.decisions ? "Learned from rounds 0–" + (p.round - 1) : "")}</td>
        <td class="num">${p.decisions}</td><td>${split(p.approve, p.reject, p.escalate)}<div class="muted" style="font-size:12px;margin-top:3px">${p.approve} / ${p.reject} / ${p.escalate}</div></td>
        <td class="r num">${p.brier != null ? f3(p.brier) : '<span class="muted">awaiting outcomes</span>'}</td><td class="r num">${p.ece != null ? f3(p.ece) : "-"}</td>
        <td class="r num">${p.auto_accuracy != null ? pct(p.auto_accuracy, 1) : "-"}</td><td class="r num">${p.failures ?? "-"}</td></tr>`).join("")}
      </tbody></table></div></div>
    <div class="panel"><header><h2>Source trust</h2><p>Each source has a Beta distribution. The tick marks its starting trust; the bar is what outcomes have taught the system.</p></header>
      ${m.sources.map((s) => `<div class="row"><div class="name">${esc(s.label)}</div>
        <div class="bar"><i style="width:${s.trust * 100}%;background:${s.trust < s.prior - 0.05 ? "var(--reject)" : "var(--petrol)"}"></i><b style="left:${s.prior * 100}%" title="prior ${s.prior}"></b></div>
        <div class="num" style="text-align:right"><b>${s.trust.toFixed(2)}</b></div></div>`).join("")}
      <p class="muted" style="margin-top:8px;font-size:13px">Verified claims per source: ${m.sources.map((s) => `${esc(s.label)} ${s.n}`).join(" · ")}</p></div>`;
  }
  main.innerHTML = head + body;
  const demo = () => busy("Running three rounds of decisions and learning", async () => {
    await api("/api/demo", { method: "POST", body: { rounds: 3, n: 250 } });
    toast("Demo complete. Open Learning to see calibration and trust change."); await refreshStatus(); route();
  });
  $("#b-demo").onclick = demo; if ($("#b-demo2")) $("#b-demo2").onclick = demo;
  $("#b-sim").onclick = () => busy("Deciding 150 new cases", async () => { await api("/api/simulate", { method: "POST", body: { n: 150 } }); await refreshStatus(); route(); });
  $("#b-ff").onclick = () => busy("Revealing outcomes and updating beliefs", async () => {
    const r = await api("/api/fast-forward", { method: "POST" });
    toast(`${r.revealed} outcomes revealed, ${r.failures} failures attributed.`); await refreshStatus(); route(); });
  $("#b-reset").onclick = () => { if (confirm("Delete all decisions and learned state?")) busy("Resetting", async () => { await api("/api/reset", { method: "POST" }); await refreshStatus(); route(); }); };
}

/* ------------------------------------------------------------ decisions list */
async function viewDecisions(main) {
  setNav("decisions");
  const m = await api("/api/metrics");
  const q = new URLSearchParams(); Object.entries(FILTER).forEach(([k, v]) => v !== "" && q.set(k, v));
  q.set("limit", 200);
  const list = await api("/api/decisions?" + q);
  const rounds = m.per_round.map((p) => p.round);
  main.innerHTML = `<div class="head"><div><h1>Decisions</h1><p>${list.total} decisions match. Open one to see its evidence, reasoning, uncertainty, conflicts, policy checks and outcome.</p></div></div>
    <div class="filters">
      <select id="f-round" aria-label="Round"><option value="">All rounds</option>${rounds.map((r) => `<option value="${r}" ${String(FILTER.round) === String(r) ? "selected" : ""}>Round ${r}</option>`).join("")}</select>
      <div class="seg" id="f-dec">${["", "APPROVE", "REJECT", "ESCALATE"].map((d) => `<button data-v="${d}" class="${FILTER.decision === d ? "on" : ""}">${d || "All decisions"}</button>`).join("")}</div>
      <div class="seg" id="f-out">${[["", "Any status"], ["failed", "Wrong auto-decisions"], ["conflicts", "With conflicts"], ["pending", "Awaiting outcome"]].map(([v, l]) => `<button data-v="${v}" class="${FILTER.outcome === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
    <div class="panel scroll" style="padding:6px 8px">${list.items.length ? `<table><thead><tr><th>Decision</th><th>Applicant</th><th class="r">Amount</th><th>Round</th><th>Verdict</th><th class="r">Confidence</th><th class="r">Conflicts</th><th class="r">Missing</th><th>Outcome</th></tr></thead><tbody>
    ${list.items.map((d) => `<tr class="click" data-id="${esc(d.id)}"><td><b>${esc(d.id)}</b>${d.rerun_of ? ' <span class="tag neutral">re-run</span>' : ""}</td><td>${esc(d.applicant)}</td><td class="r num">${num(d.amount)}</td><td>${d.round}</td><td>${tag(d.decision)}</td>
      <td class="r num">${pct(d.confidence)}</td><td class="r num">${d.n_conflicts ? `<span class="flag">${d.n_conflicts}</span>` : 0}</td><td class="r num">${d.n_missing}</td>
      <td>${d.outcome ? `${esc(d.outcome)} ${d.correct === 1 ? '<span class="tag pass">proposal right</span>' : d.correct === 0 ? `<span class="tag fail">proposal wrong</span>` : '<span class="tag neutral">policy rule</span>'}${d.cause && d.decision !== "ESCALATE" ? ` <span class="muted">${esc(d.cause)}</span>` : ""}` : '<span class="muted">awaiting</span>'}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty" style="border:0"><h2>Nothing matches these filters</h2><p>Clear a filter, or run the guided demo from Overview to create decisions.</p></div>`}</div>`;
  $("#f-round").onchange = (e) => { FILTER.round = e.target.value; route(); };
  $$("#f-dec button").forEach((b) => b.onclick = () => { FILTER.decision = b.dataset.v; route(); });
  $$("#f-out button").forEach((b) => b.onclick = () => { FILTER.outcome = b.dataset.v; route(); });
  $$("tr.click").forEach((r) => r.onclick = () => (location.hash = "#/decisions/" + r.dataset.id));
}

/* ------------------------------------------------------------ decision detail */
function stripCell(id, k, t, s, cls) { return `<a href="#" data-scroll="${id}" class="${cls}"><div class="k">${k}</div><div class="t">${t}</div><div class="s">${s}</div></a>`; }

async function viewDecision(main, id) {
  setNav("decisions");
  const d = await api("/api/decisions/" + id);
  const tr = d.trace, sm = d.summary, ev = tr.evidence;
  const rules = tr.policy_constraints, fails = rules.filter((r) => r.status === "fail").length, unk = rules.filter((r) => r.status === "unknown").length;
  const sev = Math.max(0, ...tr.conflicts.map((c) => c.severity));
  const unc = tr.uncertainty, epi = unc.epistemic;
  const o = d.outcome;
  const suspect = new Set(tr.conflicts.map((c) => c.suspect));
  const strip = [
    stripCell("sec-evidence", "Evidence used", `${tr.evidence_used.length} of ${ev.length}`, `${new Set(ev.map((e) => e.source)).size} sources`, "info"),
    stripCell("sec-reasoning", "Reasoning path", `${tr.reasoning_path.length} steps`, "grounded in evidence IDs", "info"),
    stripCell("sec-conf", "Uncertainty", `${pct(epi)} epistemic`, `${pct(unc.aleatoric)} aleatoric`, epi < 0.15 ? "ok" : epi < 0.35 ? "warn" : "bad"),
    stripCell("sec-conflicts", "Conflicts", tr.conflicts.length ? `${tr.conflicts.length} found` : "none", tr.conflicts.length ? `worst severity ${sev.toFixed(2)}` : `${tr.missing_info.length} missing fields`, sev >= 0.4 ? "bad" : tr.conflicts.length ? "warn" : "ok"),
    stripCell("sec-policy", "Policy", `${rules.filter((r) => r.status === "pass").length} of ${rules.length} pass`, fails ? `${fails} hard failure` : unk ? `${unk} unverifiable` : "all rules satisfied", fails ? "bad" : unk ? "warn" : "ok"),
    stripCell("sec-conf", "Decision", esc(tr.decision), `confidence ${pct(tr.confidence)}`, tr.decision === "APPROVE" ? "ok" : tr.decision === "REJECT" ? "bad" : "warn"),
    stripCell("sec-outcome", "Outcome", o ? esc(o.actual) : "pending", o ? (o.proposal_correct === 1 ? "prediction right" : o.proposal_correct === 0 ? "prediction wrong" : "policy decision") : "not yet known", o ? (o.proposal_correct === 0 ? "bad" : "ok") : "idle")].join("");
  const f = tr.confidence_factors, fk = Object.keys(f);
  const FNAME = { model: "Model certainty", policy_certainty: "Policy certainty", coverage: "Evidence coverage", conflict: "Conflict discount", reliability: "Source reliability" };
  main.innerHTML = `<div class="crumbs"><a href="#/decisions">Decisions</a> / ${esc(id)}${d.rerun_of ? ` · re-run of <a href="#/decisions/${esc(d.rerun_of.id)}">${esc(d.rerun_of.id)}</a>` : ""}</div>
    <div class="verdict"><div><h1>${tag(tr.decision)} <span>${esc(sm.applicant)}</span></h1>
      <p class="muted" style="margin-top:6px">${esc(tr.case_id)} · requested ${num(tr.request.requested_amount)} over ${tr.request.tenure_months} months · round ${tr.round}</p></div>
      <div class="conf num">${pct(tr.confidence)}<small>confidence${tr.calibrated ? " (calibrated)" : ""}</small></div>
      <div class="actions" style="margin-left:auto"><button class="btn" id="b-rerun">Re-run with current knowledge</button><button class="btn" id="b-dl">Download trace JSON</button></div></div>
    ${d.rerun_of ? `<div class="note">Original decision: <b>${esc(d.rerun_of.decision)}</b> at ${pct(d.rerun_of.confidence)}. Now: <b>${esc(tr.decision)}</b> at ${pct(tr.confidence)}. The difference comes from updated source trust, tuned parameters and the calibrator.</div>` : ""}
    ${tr.escalation_reason ? `<div class="note warn"><b>Sent to a human:</b> ${esc(tr.escalation_reason)}</div>` : ""}
    <div class="strip" style="margin-top:16px">${strip}</div>

    <div class="panel" id="sec-conf"><header><h2>How the confidence was built</h2><p>Raw confidence is the product of four factors, then mapped through a calibrator learned from past outcomes.</p></header>
      <div class="factors">${fk.map((k, i) => `${i ? '<div class="op">×</div>' : ""}<div class="factor"><div class="n num">${f[k].toFixed(2)}</div><div class="l">${FNAME[k] || k}</div></div>`).join("")}
        <div class="op">=</div><div class="factor"><div class="n num">${tr.raw_confidence.toFixed(2)}</div><div class="l">Raw confidence</div></div>
        ${tr.calibrated ? `<div class="op">→</div><div class="factor" style="border-color:var(--petrol)"><div class="n num">${tr.confidence.toFixed(2)}</div><div class="l">Calibrated from ${tr.knowledge_snapshot.calibrator_samples} outcomes</div></div>` : ""}</div>
      <div class="unc"><i style="width:${epi * 100}%;background:var(--escalate)"></i><i style="width:${unc.aleatoric * 100}%;background:#8ea3b8"></i></div>
      <div class="legend"><span><i style="background:var(--escalate)"></i>Epistemic ${pct(epi)}: missing or conflicting evidence, can be reduced</span><span><i style="background:#8ea3b8"></i>Aleatoric ${pct(unc.aleatoric)}: inherent randomness in repayment</span></div></div>

    <div class="panel" id="sec-evidence"><header><h2>Evidence and provenance</h2><p>Every claim keeps its source, reliability at decision time and a content hash.</p></header>
      <div class="scroll"><table><thead><tr><th>ID</th><th>Claim</th><th>Value</th><th>Source</th><th>Reliability</th><th>Used</th><th>Hash</th></tr></thead><tbody>
      ${ev.map((e) => `<tr><td><b>${esc(e.id)}</b></td><td>${esc(LABELS[e.field] || e.field)}</td><td class="num ${suspect.has(e.id) ? "flag" : ""}">${esc(typeof e.value === "boolean" ? (e.value ? "Yes" : "No") : num(e.value))}${suspect.has(e.id) ? " ⚑" : ""}</td>
        <td>${esc(SRC[e.source] || e.source)} <span class="tag neutral">${esc(e.source_type.replace("_", " "))}</span></td>
        <td style="min-width:110px"><div class="bar"><i style="width:${e.reliability * 100}%"></i></div></td><td>${e.used ? "Yes" : "No"}</td><td class="hash">${esc(e.hash.slice(0, 12))}</td></tr>`).join("")}</tbody></table></div>
      <p class="muted" style="font-size:12.5px;margin-top:8px">⚑ marks the evidence judged most likely wrong in a conflict (lower-trust side).</p></div>

    <div class="panel" id="sec-graph"><header><h2>Evidence graph</h2><p>Sources feed evidence, evidence supports claims, claims are checked by policy rules, rules constrain the decision. Red dashed lines are contradictions.</p></header>
      <div id="graph"></div>
      <div class="legend" style="margin-top:10px"><span><i style="background:#dcecef;border:1px solid #0b5d6b"></i>Source</span><span><i style="background:#fff;border:1px solid #5a6a7d"></i>Evidence</span><span><i style="background:#eef2f6;border:1px solid #5a6a7d"></i>Resolved claim</span><span><i style="background:#e0f1e8"></i>Rule passed</span><span><i style="background:#f7e2e2"></i>Rule failed</span><span><i style="background:#0e1b2b"></i>Decision</span></div></div>

    <div class="grid2"><div class="panel" id="sec-reasoning"><header><h2>Reasoning path</h2></header>
      <ol class="path">${tr.reasoning_path.map((s) => `<li class="${/disagree/.test(s) ? "c" : ""}">${esc(s)}</li>`).join("")}</ol>
      <div id="narr">${d.narrative ? narrHtml(d.narrative) : ""}</div>
      <div style="margin-top:12px"><button class="btn sm" id="b-narr">${window.__status && window.__status.ollama.available ? "Explain in plain language with Ollama" : "Write plain-language summary"}</button></div></div>
    <div class="panel" id="sec-conflicts"><header><h2>Conflicts, gaps and policy</h2></header>
      ${tr.conflicts.length ? tr.conflicts.map((c) => `<div class="note bad" style="margin:0 0 8px"><b>${esc(c.id)} · severity ${c.severity.toFixed(2)}</b><br>${esc(c.detail)}<br><span class="muted">${esc(c.between[0])} vs ${esc(c.between[1])}, suspect ${esc(c.suspect)}</span></div>`).join("") : '<p class="muted">No conflicting evidence.</p>'}
      <dl class="kv" style="margin:12px 0"><dt>Missing information</dt><dd>${tr.missing_info.length ? tr.missing_info.map((m) => esc(LABELS[m] || m)).join(", ") : "None"}</dd>
        <dt>Single self-reported</dt><dd>${tr.uncorroborated.length ? tr.uncorroborated.map((m) => esc(LABELS[m] || m)).join(", ") : "None"}</dd></dl>
      <div class="scroll" id="sec-policy"><table><thead><tr><th>Rule</th><th>Status</th><th>Detail</th></tr></thead><tbody>
      ${rules.map((r) => `<tr><td><b>${esc(r.rule)}</b> ${esc(r.name)}</td><td><span class="tag ${esc(r.status)}">${esc(r.status)}</span></td><td class="muted">${esc(r.detail)}</td></tr>`).join("")}</tbody></table></div></div></div>

    <div class="panel" id="sec-outcome"><header><h2>Outcome and error attribution</h2><p>What actually happened, and why the system was right or wrong.</p></header>${outcomeHtml(d)}</div>

    <div class="panel"><header><h2>Machine-readable trace</h2><p>Hash chain: this record's hash covers its content and the previous record's hash.</p></header>
      <dl class="kv"><dt>Previous hash</dt><dd class="hash">${esc(tr.prev_hash)}</dd><dt>This hash</dt><dd class="hash">${esc(tr.hash)}</dd></dl>
      <details style="margin-top:12px"><summary style="cursor:pointer;font-weight:500">Show full JSON trace</summary><pre class="json">${esc(JSON.stringify(tr, null, 2))}</pre></details></div>`;

  $$("[data-scroll]").forEach((a) => a.onclick = (e) => { e.preventDefault(); const t = document.getElementById(a.dataset.scroll); t && t.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth", block: "start" }); });
  $("#b-rerun").onclick = () => busy("Re-running with current knowledge", async () => { const r = await api(`/api/decisions/${id}/rerun`, { method: "POST" }); location.hash = "#/decisions/" + r.id; });
  $("#b-dl").onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([JSON.stringify(tr, null, 2)], { type: "application/json" })); a.download = id + "-trace.json"; a.click(); };
  $("#b-narr").onclick = () => busy("Writing explanation", async () => { const n = await api(`/api/decisions/${id}/narrative`, { method: "POST" }); $("#narr").innerHTML = narrHtml(n); });
  const cf = $("#b-cf"); if (cf) cf.onclick = () => busy("Re-running the decision without each combination of sources", async () => { const r = await api(`/api/decisions/${id}/counterfactual`, { method: "POST" }); $("#cf-out").innerHTML = cfHtml(r, id); });
  $$("[data-oc]").forEach((b) => b.onclick = () => busy("Recording outcome and learning", async () => { await api(`/api/decisions/${id}/outcome`, { method: "POST", body: { outcome: b.dataset.oc } }); await refreshStatus(); route(); }));
  drawGraph(d.graph);
}
function narrHtml(n) { return `<div class="note"><b>Plain-language summary</b> <span class="tag neutral">${esc(n.source)}</span><br>${esc(n.text)}${n.note ? `<br><span class="muted">Fallback used because ${esc(n.note)}.</span>` : ""}</div>`; }
function cfHtml(r, id) {
  const ent = Object.entries(r.shares).sort((a, b) => b[1] - a[1]);
  if (!ent.length) return `<div class="note">Across ${r.runs} counterfactual runs, removing sources never changed the proposed decision. It does not hinge on any single source.</div>`;
  return `<div class="note"><b>${r.flips} of ${r.runs} counterfactual runs change the decision.</b> Share of the explanation by source:</div>` +
    ent.map(([s, v]) => `<div class="row"><div class="name">${esc(SRC[s] || s)}</div><div class="bar"><i style="width:${v * 100}%;background:var(--reject)"></i></div><div class="num" style="text-align:right"><b>${pct(v)}</b></div></div>`).join("");
}
function outcomeHtml(d) {
  const o = d.outcome, a = d.attribution;
  let h = "";
  if (!o) {
    h = `<p class="muted">The outcome is not known yet. On the Overview page, “Reveal outcomes and learn” fast-forwards time for simulated cases. For this case you can also record what happened:</p>
      <div class="actions" style="margin-top:10px"><button class="btn sm" data-oc="repaid">Loan was repaid</button><button class="btn sm" data-oc="default">Borrower defaulted</button></div>`;
  } else {
    h = `<dl class="kv"><dt>Predicted</dt><dd>${esc(o.predicted)}</dd><dt>Actual</dt><dd>${esc(o.actual)}</dd><dt>Prediction</dt><dd>${o.proposal_correct === 1 ? '<span class="tag pass">correct</span>' : o.proposal_correct === 0 ? '<span class="tag fail">wrong</span>' : '<span class="tag neutral">policy-mandated, not scored</span>'}</dd>
      <dt>Recorded</dt><dd class="muted">${esc(o.at)}</dd></dl>`;
    const vv = o.verified_evidence || {};
    const bad = Object.entries(vv).filter(([, ok]) => !ok).map(([k]) => k);
    if (Object.keys(vv).length) h += `<p class="muted" style="margin-top:10px">Post-decision verification: ${Object.keys(vv).length - bad.length} claims confirmed${bad.length ? `, <b class="flag">${bad.join(", ")} found wrong</b>` : ""}. Source trust was updated.</p>`;
  }
  if (a && a.primary_cause === "caught_by_escalation") h += `<div class="note">${esc(a.note)}</div>`;
  else if (a) {
    const ent = Object.entries((a.counterfactual || {}).shares || {}).sort((x, y) => y[1] - x[1]);
    h += `<div class="note bad"><b>Error attribution: ${esc(a.cause_label)}</b>${Object.entries(a.causes || {}).map(([k, v]) => `<br><span class="muted">${esc(k.replace(/_/g, " "))}:</span> ${esc(v)}`).join("")}
      <br><b>Fix applied:</b> ${esc(a.fix_applied)}</div>`;
    if (ent.length) h += `<p style="margin:12px 0 4px"><b>Counterfactual culprits</b> <span class="muted">(${a.counterfactual.flips} of ${a.counterfactual.runs} runs flip the decision)</span></p>` +
      ent.map(([s, v]) => `<div class="row"><div class="name">${esc(SRC[s] || s)}</div><div class="bar"><i style="width:${v * 100}%;background:var(--reject)"></i></div><div class="num" style="text-align:right"><b>${pct(v)}</b></div></div>`).join("");
  }
  h += `<div style="margin-top:16px"><button class="btn sm" id="b-cf">Run counterfactual audit</button><span class="muted" style="margin-left:10px;font-size:13px">Removes every combination of sources and shows what changes the decision.</span></div><div id="cf-out" style="margin-top:10px"></div>`;
  return h;
}
function drawGraph(g) {
  const lvl = { source: 0, evidence: 1, claim: 2, rule: 3, decision: 4 };
  const nodes = g.nodes.map((n) => {
    const base = { id: n.id, label: n.label, level: lvl[n.kind], font: { face: "IBM Plex Sans", size: 13, color: "#0e1b2b" }, borderWidth: 1.5 };
    if (n.kind === "source") return { ...base, shape: "box", color: { background: "#dcecef", border: "#0b5d6b" }, margin: 8 };
    if (n.kind === "evidence") return { ...base, shape: "box", color: { background: "#fff", border: n.suspect ? "#b3261e" : "#5a6a7d" }, borderWidth: n.suspect ? 3 : 1.5, margin: 7 };
    if (n.kind === "claim") return { ...base, shape: "box", color: { background: "#eef2f6", border: "#5a6a7d" }, margin: 8 };
    if (n.kind === "rule") return { ...base, shape: "box", color: n.status === "fail" ? { background: "#f7e2e2", border: "#a3262a" } : n.status === "unknown" ? { background: "#fbedd6", border: "#a85f00" } : { background: "#e0f1e8", border: "#1b7f52" }, margin: 7 };
    return { ...base, shape: "box", color: { background: "#0e1b2b", border: "#0e1b2b" }, font: { face: "IBM Plex Sans", size: 14, color: "#fff" }, margin: 10 };
  });
  const edges = g.edges.map((e) => {
    const x = { from: e.from, to: e.to, arrows: { to: { enabled: e.rel !== "conflicts_with", scaleFactor: 0.6 } }, color: { color: "#9aa9ba" }, width: 1.2, smooth: { type: "cubicBezier", forceDirection: "horizontal", roundness: 0.5 } };
    if (e.rel === "contradicts") { x.color = { color: "#b3261e" }; x.dashes = true; x.width = 2; }
    if (e.rel === "conflicts_with") { x.color = { color: "#b3261e" }; x.dashes = [6, 4]; x.width = 2.5; x.label = "conflict " + e.severity.toFixed(2); x.font = { size: 11, color: "#b3261e", strokeWidth: 3, strokeColor: "#f4f6f9" }; x.smooth = { type: "curvedCW", roundness: 0.35 }; }
    if (e.rel === "supports") x.color = { color: "#6f8aa3" };
    return x;
  });
  network = new vis.Network($("#graph"), { nodes: new vis.DataSet(nodes), edges: new vis.DataSet(edges) }, {
    layout: { hierarchical: { enabled: true, direction: "LR", levelSeparation: 190, nodeSpacing: 62, sortMethod: "directed", shakeTowards: "roots" } },
    physics: false, interaction: { hover: true, dragNodes: true, zoomView: true } });
}

/* ------------------------------------------------------------ learning */
async function viewLearning(main) {
  setNav("learning");
  const m = await api("/api/metrics");
  if (!m.totals.with_outcome) {
    main.innerHTML = `<div class="head"><div><h1>Learning</h1></div></div><div class="empty"><h2>Nothing to learn from yet</h2><p>Outcomes teach the system which sources to trust and how confident it should be. Run the guided demo on the Overview page to see this fill in.</p><a class="btn primary" href="#/overview">Go to Overview</a></div>`;
    return;
  }
  const judged = m.per_round.filter((p) => p.brier != null);
  const att = m.attribution, cd = m.conflict_detection, P = m.params;
  main.innerHTML = `<div class="head"><div><h1>Learning</h1><p>How outcome feedback changed trust, calibration and decisions across rounds.</p></div></div>
    <div class="band">
      <div><div class="v num">${pct(cd.precision, 1)}<small>precision</small></div><div class="l">Conflict detection against planted conflicts, ${cd.tp} found, ${cd.fn} missed, ${cd.fp} false alarms</div></div>
      <div><div class="v num">${pct(cd.recall, 1)}<small>recall</small></div><div class="l">Share of planted conflicts the detector caught</div></div>
      <div><div class="v num">${att.accuracy == null ? "-" : pct(att.accuracy, 0)}</div><div class="l">Attribution accuracy: right culprit in ${att.planted_cases} failures whose planted cause is known</div></div>
      <div><div class="v num">${att.failures}</div><div class="l">wrong automatic decisions analysed</div></div></div>
    <div class="grid2"><div class="panel"><header><h2>Source trust over time</h2><p>Mean of each source's Beta distribution after each round.</p></header><div style="height:300px"><canvas id="c-trust"></canvas></div></div>
      <div class="panel"><header><h2>Calibration</h2><p>Perfect confidence lies on the diagonal.</p></header><div style="height:300px"><canvas id="c-cal"></canvas></div></div></div>
    <div class="grid2"><div class="panel"><header><h2>Brier score and calibration error by round</h2><p>Lower is better. “Raw” is confidence before the learned calibrator.</p></header><div style="height:280px"><canvas id="c-brier"></canvas></div></div>
      <div class="panel"><header><h2>Why decisions failed</h2><p>Primary cause found by counterfactual ablation and verification.</p></header>
        ${Object.keys(att.causes).length ? `<div style="height:280px"><canvas id="c-cause"></canvas></div>` : '<p class="muted">No wrong automatic decisions yet.</p>'}</div></div>
    <div class="panel"><header><h2>What the system changed after failures</h2><p>Targeted fixes applied by error attribution.</p></header>
      <dl class="kv"><dt>Conflict weight</dt><dd>${P.conflict_weight.toFixed(2)} <span class="muted">(starts at 1.00, raised when flagged conflicts were under-penalised)</span></dd>
        <dt>Rule safety buffers</dt><dd>${Object.keys(P.rule_buffer).length ? Object.entries(P.rule_buffer).map(([k, v]) => `${k} +${pct(v, 1)}`).join(", ") : "none"}</dd>
        <dt>Heavier missing fields</dt><dd>${Object.keys(P.missing_bump).length ? Object.entries(P.missing_bump).map(([k, v]) => `${LABELS[k] || k} +${pct(v)}`).join(", ") : "none"}</dd>
        <dt>Calibrator</dt><dd>${m.calibrator.n ? `fitted on ${m.calibrator.n} outcomes` : "not fitted yet"}</dd>
        <dt>Culprit sources</dt><dd>${Object.keys(att.culprits).length ? Object.entries(att.culprits).map(([k, v]) => `${esc(SRC[k] || k)} ×${v}`).join(", ") : "none identified"}</dd></dl></div>`;
  const names = Object.keys(m.trust_history), steps = m.trust_history[names[0]].map((p) => p.label);
  chart("c-trust", { type: "line", data: { labels: steps, datasets: names.map((n, i) => ({ label: SRC[n] || n, data: m.trust_history[n].map((p) => p.mean), borderColor: PALETTE[i % 6], backgroundColor: PALETTE[i % 6], tension: .25, pointRadius: 3, borderWidth: 2 })) },
    options: { maintainAspectRatio: false, scales: { y: { min: 0, max: 1, title: { display: true, text: "Trust" } } }, plugins: { legend: { position: "bottom" } } } });
  const ds = [{ label: "Perfect", data: [{ x: 0, y: 0 }, { x: 1, y: 1 }], borderColor: "#aab6c4", borderDash: [5, 4], pointRadius: 0, borderWidth: 1.5 }];
  const show = judged.length > 1 ? [judged[0], judged[judged.length - 1]] : judged;
  show.forEach((p, i) => ds.push({ label: `Round ${p.round}`, data: (p.curve || []).map((c) => ({ x: c.conf, y: c.acc })), borderColor: i ? "#0b5d6b" : "#a85f00", backgroundColor: i ? "#0b5d6b" : "#a85f00", showLine: true, tension: .2, pointRadius: 4, borderWidth: 2 }));
  chart("c-cal", { type: "scatter", data: { datasets: ds }, options: { maintainAspectRatio: false, scales: { x: { min: 0, max: 1, title: { display: true, text: "Stated confidence" } }, y: { min: 0, max: 1, title: { display: true, text: "Actual accuracy" } } }, plugins: { legend: { position: "bottom" } } } });
  chart("c-brier", { type: "bar", data: { labels: judged.map((p) => "Round " + p.round), datasets: [
    { label: "Brier (raw)", data: judged.map((p) => p.brier_raw), backgroundColor: "#b9c4d1" }, { label: "Brier (reported)", data: judged.map((p) => p.brier), backgroundColor: "#0b5d6b" },
    { label: "Calibration error", data: judged.map((p) => p.ece), backgroundColor: "#a85f00" }] }, options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true } } } });
  if ($("#c-cause")) chart("c-cause", { type: "bar", data: { labels: Object.keys(att.causes), datasets: [{ data: Object.values(att.causes), backgroundColor: "#a3262a" }] }, options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true, ticks: { precision: 0 } } } } });
}

/* ------------------------------------------------------------ audit chain */
async function viewAudit(main) {
  setNav("audit");
  const [v, ch] = await Promise.all([api("/api/audit/verify"), api("/api/audit/chain?limit=60")]);
  main.innerHTML = `<div class="head"><div><h1>Audit chain</h1><p>Each decision trace stores the hash of the one before it. Editing any past record breaks every link after it.</p></div>
    <div class="actions"><button class="btn primary" id="b-ver">Verify chain</button><button class="btn" id="b-tam">Simulate tampering with one record</button></div></div>
    <div class="panel"><div id="ver">${verHtml(v)}</div></div>
    <div class="panel scroll" style="padding:6px 8px">${ch.items.length ? `<table><thead><tr><th>Decision</th><th>Verdict</th><th>Previous hash</th><th>Hash</th></tr></thead><tbody>${ch.items.map((r) => `<tr class="click" data-id="${esc(r.id)}"><td><b>${esc(r.id)}</b></td><td>${tag(r.decision)}</td><td class="hash">${esc(short(r.prev_hash))}</td><td class="hash">${esc(short(r.hash))}</td></tr>`).join("")}</tbody></table>`
      : '<div class="empty" style="border:0"><h2>The chain is empty</h2><p>Decisions are added as they are made. Run the guided demo from Overview.</p></div>'}</div>`;
  $("#b-ver").onclick = async () => { $("#ver").innerHTML = verHtml(await api("/api/audit/verify")); };
  $("#b-tam").onclick = async () => {
    const id = ch.items.length ? ch.items[Math.min(ch.items.length - 1, ch.items.length > 20 ? ch.items.length - 15 : 0)].id : null;
    if (!id) return toast("No decisions to tamper with yet.");
    const r = await api("/api/audit/verify?tamper=" + id);
    $("#ver").innerHTML = `<div class="note bad"><b>Tampering simulated on ${esc(id)}</b> (an in-memory copy was edited: decision forced to APPROVE, confidence raised). The stored data was not touched.</div>` + verHtml(r);
  };
  $$("tr.click").forEach((r) => r.onclick = () => (location.hash = "#/decisions/" + r.dataset.id));
}
function verHtml(v) {
  return v.valid ? `<div class="note"><b>Chain intact.</b> ${v.checked} records verified from the first record to the head.</div><dl class="kv" style="margin-top:10px"><dt>Head hash</dt><dd class="hash">${esc(v.head || "none yet")}</dd></dl>`
    : `<div class="note bad"><b>Chain broken at ${esc(v.broken_at)}.</b> ${esc(v.reason)}. ${v.checked} earlier records are still valid.</div>`;
}

/* ------------------------------------------------------------ new case */
const FIELDS = {
  salary_slip: [["monthly_income", "Monthly salary", "number"]],
  bank_statement: [["monthly_income", "Avg monthly credits", "number"], ["existing_emi", "EMI debits", "number"], ["bank_history_months", "Months of history", "number"]],
  credit_bureau: [["credit_score", "Credit score", "number"], ["existing_emi", "Existing EMI", "number"]],
  employer_letter: [["employment_verified", "Employment verified", "check"], ["employment_years", "Years of service", "number"], ["monthly_income", "Monthly salary", "number"]],
  kyc_registry: [["age", "Age", "number"]],
  application_form: [["age", "Age", "number"], ["employment_status", "Employment type", "select"], ["employment_years", "Years employed", "number"], ["monthly_income", "Monthly income", "number"], ["existing_emi", "Existing EMI", "number"]] };
const EXAMPLE = { salary_slip: { monthly_income: 85000 }, bank_statement: { monthly_income: 52000, existing_emi: 6000, bank_history_months: 6 },
  credit_bureau: { credit_score: 700, existing_emi: 6000 }, kyc_registry: { age: 34 },
  application_form: { age: 34, employment_status: "salaried", employment_years: 4, monthly_income: 85000, existing_emi: 4000 } };

function viewNew(main) {
  setNav("new");
  const ollama = window.__status && window.__status.ollama.available;
  main.innerHTML = `<div class="head"><div><h1>Analyse a new case</h1><p>Enter what each document says. Leave a document empty to model it as missing. The default example has a salary slip that disagrees with the bank statement.</p></div>
    <div class="actions"><button class="btn" id="n-ex">Load example</button><button class="btn" id="n-clear">Clear</button></div></div>
    <div class="panel"><header><h2>Request</h2></header><div class="grid3">
      <label>Applicant<br><input type="text" id="n-name" value="Asha Raman" style="width:100%"></label>
      <label>Requested amount<br><input type="number" id="n-amt" value="900000" style="width:100%"></label>
      <label>Tenure (months)<br><select id="n-ten" style="width:100%">${[12, 24, 36, 48, 60].map((t) => `<option ${t === 36 ? "selected" : ""}>${t}</option>`).join("")}</select></label></div></div>
    <div class="grid2" id="n-src">${Object.entries(FIELDS).map(([s, fl]) => `<div class="src" data-s="${s}"><h3>${esc(SRC[s])}</h3>${fl.map(([k, l, t]) => `<div class="fld"><label for="f-${s}-${k}">${l}</label>${t === "check" ? `<input type="checkbox" id="f-${s}-${k}" data-k="${k}" style="width:auto">` : t === "select" ? `<select id="f-${s}-${k}" data-k="${k}"><option value="">-</option><option>salaried</option><option>self-employed</option></select>` : `<input type="number" step="any" id="f-${s}-${k}" data-k="${k}">`}</div>`).join("")}</div>`).join("")}</div>
    <div class="panel" style="margin-top:18px"><header><h2>Fill a document from pasted text</h2><p>Rules extract the fields. ${ollama ? "Ollama fills gaps the rules miss." : "Start Ollama to let a local model fill gaps the rules miss."}</p></header>
      <div class="filters"><select id="x-src">${Object.keys(FIELDS).map((s) => `<option value="${s}">${esc(SRC[s])}</option>`).join("")}</select><label><input type="checkbox" id="x-llm" ${ollama ? "checked" : "disabled"}> Use Ollama</label><button class="btn sm" id="x-go">Extract and fill</button></div>
      <textarea id="x-text" placeholder="Paste the document text here, for example: Monthly Net Salary: Rs. 85,000"></textarea></div>
    <div class="actions"><button class="btn primary" id="n-go">Decide and audit</button></div>`;
  const fill = (data) => { $$("#n-src .src").forEach((box) => $$("[data-k]", box).forEach((el) => { const v = (data[box.dataset.s] || {})[el.dataset.k]; if (el.type === "checkbox") el.checked = !!v; else el.value = v ?? ""; })); };
  fill(EXAMPLE);
  $("#n-ex").onclick = () => fill(EXAMPLE); $("#n-clear").onclick = () => fill({});
  $("#x-go").onclick = () => busy("Extracting claims", async () => {
    const r = await api("/api/extract", { method: "POST", body: { text: $("#x-text").value, use_llm: $("#x-llm").checked } });
    const s = $("#x-src").value, n = Object.keys(r.claims).length;
    Object.entries(r.claims).forEach(([k, v]) => { const el = document.getElementById(`f-${s}-${k}`); if (el) { if (el.type === "checkbox") el.checked = !!v; else el.value = v; } });
    toast(n ? `Filled ${n} field(s) using ${r.method}.` : "No fields found in that text."); });
  $("#n-go").onclick = () => busy("Deciding, building the graph and writing the audit trail", async () => {
    const sources = {};
    $$("#n-src .src").forEach((box) => { const o = {}; $$("[data-k]", box).forEach((el) => { if (el.type === "checkbox") { if (el.checked) o[el.dataset.k] = true; } else if (el.value !== "") o[el.dataset.k] = el.type === "number" ? Number(el.value) : el.value; }); if (Object.keys(o).length) sources[box.dataset.s] = o; });
    const r = await api("/api/analyze", { method: "POST", body: { applicant: $("#n-name").value, requested_amount: Number($("#n-amt").value), tenure_months: Number($("#n-ten").value), sources } });
    await refreshStatus(); location.hash = "#/decisions/" + r.id; });
}

/* ------------------------------------------------------------ router */
async function route() {
  killCharts();
  const main = $("#main");
  const parts = (location.hash || "#/overview").replace(/^#\//, "").split("/");
  try {
    if (parts[0] === "decisions" && parts[1]) await viewDecision(main, parts[1]);
    else if (parts[0] === "decisions") await viewDecisions(main);
    else if (parts[0] === "learning") await viewLearning(main);
    else if (parts[0] === "audit") await viewAudit(main);
    else if (parts[0] === "new") viewNew(main);
    else await viewOverview(main);
  } catch (e) {
    main.innerHTML = `<div class="empty"><h2>This page could not load</h2><p>${esc(e.message)}. Check that the server is running, then reload.</p><button class="btn primary" onclick="location.reload()">Reload</button></div>`;
  }
  window.scrollTo(0, 0); main.focus({ preventScroll: true });
}
window.addEventListener("hashchange", route);
refreshStatus().then(route);
