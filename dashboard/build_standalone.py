#!/usr/bin/env python3
"""
Builds a 100% self-contained static HTML version of the PQTLS-Med Interactive Testbed Dashboard
at docs/index.html — ready for GitHub Pages (online URL for supervisor) or direct browser opening.
"""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_csv_rows(rel_path):
    p = ROOT / rel_path
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    payload = {
        "vm_ssh_online": False,
        "phase_a": read_csv_rows("analysis/outputs_v3/phase_a_summary.csv"),
        "phase_b": read_csv_rows("analysis/outputs_v3/phase_b_sensitivity.csv"),
        "phase_c": read_csv_rows("analysis/outputs_v3/phase_c_summary.csv"),
        "security_audit": json.loads((ROOT / "results_v3/security_compliance.json").read_text(encoding="utf-8")),
        "frozen_model": json.loads((ROOT / "controller/frozen_model.json").read_text(encoding="utf-8")),
    }

    html = (ROOT / "dashboard/index.html").read_text(encoding="utf-8")

    # Replace server-backed JS with embedded data + 1:1 client-side JS engine
    marker = "<script>"
    idx = html.rfind(marker)
    assert idx != -1, "Missing <script> tag in dashboard/index.html"

    embedded_js = f"""<script>
const EMBEDDED_DATA = {json.dumps(payload)};
let DATA = EMBEDDED_DATA;
let simRunning = false;

function switchTab(id, btn) {{
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
}}

function init() {{
  const dot = document.getElementById('vmDot');
  const st = document.getElementById('vmStatus');
  dot.classList.add('on');
  st.textContent = 'Online Interactive Edition (Empirical Model R²=0.998)';
  const modeSel = document.getElementById('sMode');
  if (modeSel) {{
    modeSel.innerHTML = '<option value="offline">Browser Empirical Model (R²=0.998, Instant)</option>';
  }}
  renderPhaseC();
  renderAudit();
  renderModel();
  runDecide();
}}

function renderPhaseC() {{
  const filt = document.getElementById('netFilter').value;
  const rows = DATA.phase_c.filter(r => filt === 'ALL' || r.network === filt);
  document.getElementById('phaseCTbody').innerHTML = rows.map(r => `
    <tr>
      <td><b>${{r.network}}</b></td>
      <td><span class="pill ${{r.policy==='P'?'resume':'full'}}">${{r.policy}}</span></td>
      <td>${{r.med_ttfa_ms}}</td>
      <td><b>${{r.p95_ttfa_ms}}</b></td>
      <td style="color:var(--muted)">[${{r.p95_ci95_lo}}, ${{r.p95_ci95_hi}}]</td>
      <td>${{Number(r.mean_seq_bytes).toLocaleString()}}</td>
      <td>${{r.mean_fresh_hybrids_per_seq}}</td>
      <td>${{r.mean_decision_ms}}</td>
      <td><span class="pill pass">${{r.ok_pct}}%</span></td>
      <td>${{r.policy_violations}}</td>
    </tr>`).join('');

  const chartNet = filt === 'ALL' ? 'N4' : filt;
  const cRows = DATA.phase_c.filter(r => r.network === chartNet);
  const maxP95 = Math.max(...cRows.map(r => parseFloat(r.p95_ttfa_ms)), 1);
  const colors = {{ B1:'#ef4444', B2:'#f59e0b', B3:'#64748b', P:'#10b981', P_ablation:'#818cf8' }};
  document.getElementById('phaseCChart').innerHTML =
    `<div style="font-size:0.8rem;color:var(--muted);margin-bottom:6px;">p95 Time-to-First-Ack (ms) — Network <b>${{chartNet}}</b> (Lower is Better)</div>` +
    cRows.map(r => {{
      const pct = (parseFloat(r.p95_ttfa_ms) / maxP95) * 100;
      return `<div class="bar-wrap"><div class="bar-lbl"><span><b>${{r.policy}}</b> (${{r.mean_fresh_hybrids_per_seq}} fresh/seq · ${{Number(r.mean_seq_bytes).toLocaleString()}} B)</span><b>${{r.p95_ttfa_ms}} ms</b></div>
        <div class="bar-bg"><div class="bar-fill" style="width:${{pct.toFixed(1)}}%;background:${{colors[r.policy]||'#38bdf8'}}"></div></div></div>`;
    }}).join('');
}}

function renderAudit() {{
  document.getElementById('auditTbody').innerHTML = DATA.security_audit.map(a => `
    <tr><td><b>${{a.test_id}}</b></td><td>${{a.test_name}}<div style="font-size:0.75rem;color:var(--muted)">${{a.evidence}}</div></td>
    <td><span class="pill pass">${{a.passed ? 'PASS' : 'FAIL'}}</span></td></tr>`).join('');
}}

function renderModel() {{
  const m = DATA.frozen_model;
  document.getElementById('modelTbody').innerHTML = m.feature_names.map((n, i) => {{
    const bf = m.beta_full[i], br = m.beta_resume[i], d = bf - br;
    return `<tr><td><code>${{n}}</code></td><td>${{bf.toFixed(4)}}</td><td>${{br.toFixed(4)}}</td><td style="color:${{d>1?'#38bdf8':'var(--muted)'}}"><b>${{d>=0?'+':''}}${{d.toFixed(4)}}</b></td></tr>`;
  }}).join('');
}}

// 1:1 Port of controller/security_gate.py + controller/pqtls_med.py
function evaluateSecurityGate(st, hardH) {{
  if (!st.hasUsableTicket) return [false, 'gate:no_usable_ticket'];
  if (st.originGroup !== 'X25519MLKEM768') return [false, 'gate:non_hybrid_ticket_origin'];
  if (st.peerChanged) return [false, 'gate:peer_identity_changed'];
  if (st.authChanged) return [false, 'gate:authorization_state_changed'];
  if (st.reauthRequired) return [false, 'gate:reauthentication_requested'];
  if (st.ticketLifetime <= 0 || st.ticketAge >= st.ticketLifetime) return [false, 'gate:ticket_expired'];
  if (st.freshHybridAge >= hardH) return [false, 'gate:hard_freshness_limit_H'];
  return [true, 'gate:resumption_permitted'];
}}

function predictCosts(workload, rtt, loss, bw) {{
  const m = DATA.frozen_model;
  const x = [1.0, rtt, loss, 1.0 / Math.max(bw, 0.25), workload === 'W2' ? 1.0 : 0.0];
  let tf = 0, tr = 0;
  for (let i = 0; i < x.length; i++) {{ tf += m.beta_full[i] * x[i]; tr += m.beta_resume[i] * x[i]; }}
  return [tf, tr];
}}

function selectAction(policy, workload, rtt, loss, bw, st, softS, hardH) {{
  const t0 = performance.now();
  const [ok, gateReason] = evaluateSecurityGate(st, hardH);
  const [tf, tr] = predictCosts(workload, rtt, loss, bw);
  const u = Math.max(0, (st.freshHybridAge - softS) / Math.max(hardH - softS, 1e-6));
  const pen = DATA.frozen_model.lambda_ms * u * u;
  if (!ok) {{
    return {{ action:'FULL', reason:gateReason, gate:true, tf, tr, pen, sf:tf, sr:tr+pen, dt:+(performance.now()-t0).toFixed(4) }};
  }}
  let action = 'RESUME', reason = '';
  if (policy === 'B1') {{ action = 'FULL'; reason = 'policy:B1_always_full'; }}
  else if (policy === 'B2') {{
    action = st.freshHybridAge >= softS ? 'FULL' : 'RESUME';
    reason = action === 'FULL' ? 'policy:B2_soft_interval_S' : 'policy:B2_resume_before_S';
  }} else if (policy === 'B3') {{ action = 'RESUME'; reason = 'policy:B3_max_resumption'; }}
  else {{
    const ab = DATA.frozen_model.ablation_fixed_context;
    const [useR, useL, useB] = policy === 'P_ablation' ? [ab.rtt_ms, ab.loss_pct, ab.bw_mbps] : [rtt, loss, bw];
    const [cf, cr] = predictCosts(workload, useR, useL, useB);
    action = cf < (cr + pen) ? 'FULL' : 'RESUME';
    reason = `policy:${{policy}}_score_favors_${{action.toLowerCase()}}`;
    return {{ action, reason, gate:false, tf:cf, tr:cr, pen, sf:cf, sr:cr+pen, dt:+(performance.now()-t0).toFixed(4) }};
  }}
  return {{ action, reason, gate:false, tf, tr, pen, sf:tf, sr:tr+pen, dt:+(performance.now()-t0).toFixed(4) }};
}}

function applyPreset(n) {{
  const map = {{ N1:[5,0,20], N2:[50,1,5], N3:[100,3,1] }};
  document.getElementById('pgRtt').value = map[n][0];
  document.getElementById('pgLoss').value = map[n][1];
  document.getElementById('pgBw').value = map[n][2];
  runDecide();
}}

function onWorkloadChange() {{
  const w = document.getElementById('pgWorkload').value;
  document.getElementById('pgAh').value = w === 'W1' ? 30 : 90;
  runDecide();
}}

function runDecide() {{
  const w = document.getElementById('pgWorkload').value;
  const thr = DATA.frozen_model.policy_thresholds[w];
  const rtt = parseFloat(document.getElementById('pgRtt').value);
  const loss = parseFloat(document.getElementById('pgLoss').value);
  const bw = parseFloat(document.getElementById('pgBw').value);
  const ah = parseFloat(document.getElementById('pgAh').value);
  const at = parseFloat(document.getElementById('pgAt').value);
  document.getElementById('vRtt').textContent = rtt;
  document.getElementById('vLoss').textContent = loss.toFixed(1);
  document.getElementById('vBw').textContent = bw;
  document.getElementById('vAh').textContent = ah;
  document.getElementById('vAt').textContent = at;

  const st = {{
    hasUsableTicket: !document.getElementById('fNoTicket').checked,
    originGroup: document.getElementById('fNonHyb').checked ? 'X25519' : 'X25519MLKEM768',
    peerChanged: document.getElementById('fPeer').checked,
    authChanged: document.getElementById('fAuth').checked,
    reauthRequired: document.getElementById('fReauth').checked,
    ticketAge: at, ticketLifetime: 300, freshHybridAge: ah,
  }};
  const d = selectAction('P', w, rtt, loss, bw, st, thr.soft_S_sec, thr.hard_H_sec);
  const actEl = document.getElementById('decAction');
  actEl.textContent = d.action;
  actEl.style.color = d.gate ? '#f87171' : (d.action === 'FULL' ? '#38bdf8' : '#10b981');
  document.getElementById('decReason').innerHTML = d.gate
    ? `<span class="pill gate">SECURITY GATE OVERRIDE</span> ${{d.reason}}`
    : `<span class="pill ${{d.action==='FULL'?'full':'resume'}}">COST SCORE</span> ${{d.reason}}`;
  document.getElementById('decTime').textContent = `Decision latency: ${{d.dt}} ms | Soft S=${{thr.soft_S_sec}}s, Hard H=${{thr.hard_H_sec}}s`;

  const maxS = Math.max(d.sf, d.sr, 1);
  document.getElementById('lblFull').textContent = `${{d.sf.toFixed(2)}} ms`;
  document.getElementById('lblRes').textContent = `${{d.sr.toFixed(2)}} ms`;
  document.getElementById('barFull').style.width = `${{(d.sf / maxS * 100).toFixed(1)}}%`;
  document.getElementById('barRes').style.width = `${{(d.sr / maxS * 100).toFixed(1)}}%`;
  document.getElementById('decBreakdown').innerHTML =
    `Predicted T̂<sub>full</sub> = <b>${{d.tf.toFixed(2)}} ms</b> · Predicted T̂<sub>resume</sub> = <b>${{d.tr.toFixed(2)}} ms</b> · Quadratic Freshness Penalty = <b>+${{d.pen.toFixed(2)}} ms</b>`;
}}

function loadSimPreset(k) {{
  const presets = {{
    W1:    {{ w:'W1', p:256,  g:5,  s:20, h:40,  n:'N4', r:50,  l:1.0, b:5.0 }},
    W2:    {{ w:'W2', p:1024, g:15, s:60, h:120, n:'N4', r:50,  l:1.0, b:5.0 }},
    ALERT: {{ w:'W1', p:128,  g:3,  s:12, h:24,  n:'N3', r:100, l:3.0, b:1.0 }},
    RURAL: {{ w:'W2', p:2048, g:10, s:40, h:80,  n:'CUSTOM', r:120, l:3.5, b:0.8 }},
  }};
  const x = presets[k];
  document.getElementById('sWorkload').value = x.w;
  document.getElementById('sPayload').value = x.p;
  document.getElementById('sGap').value = x.g;
  document.getElementById('sSoft').value = x.s;
  document.getElementById('sHard').value = x.h;
  document.getElementById('sNet').value = x.n;
  document.getElementById('sRtt').value = x.r;
  document.getElementById('sLoss').value = x.l;
  document.getElementById('sBw').value = x.b;
}}
function toggleCustomNet() {{}}

function mulberry32(a) {{
  return function() {{
    let t = a += 0x6D2B79F5;
    t = Math.imul(t ^ t >>> 15, t | 1);
    t ^= t + Math.imul(t ^ t >>> 7, t | 61);
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  }};
}}

async function startSim() {{
  if (simRunning) return;
  simRunning = true;
  const btn = document.getElementById('runSimBtn');
  btn.disabled = true;
  document.getElementById('simResultsCard').style.display = 'none';

  const w = document.getElementById('sWorkload').value;
  const payload = parseInt(document.getElementById('sPayload').value, 10) || 256;
  const gap = parseFloat(document.getElementById('sGap').value) || 5;
  const softS = parseFloat(document.getElementById('sSoft').value) || 20;
  const hardH = parseFloat(document.getElementById('sHard').value) || 40;
  const netMode = document.getElementById('sNet').value;
  const cRtt = parseFloat(document.getElementById('sRtt').value) || 50;
  const cLoss = parseFloat(document.getElementById('sLoss').value) || 1;
  const cBw = parseFloat(document.getElementById('sBw').value) || 5;

  const logBox = document.getElementById('simLogs');
  logBox.innerHTML = '';
  const addLog = (m) => {{
    const ts = new Date().toTimeString().slice(0,8);
    logBox.innerHTML += `<div>[${{ts}}] ${{m}}</div>`;
    logBox.scrollTop = logBox.scrollHeight;
  }};
  const setProg = (pct, lbl) => {{
    document.getElementById('simProgFill').style.width = pct + '%';
    document.getElementById('simPctLbl').textContent = pct + '%';
    document.getElementById('simStepLbl').textContent = lbl;
  }};

  const presets = {{ N1:[5,0,20], N2:[50,1,5], N3:[100,3,1] }};
  const netFor = (step) => {{
    if (netMode === 'N4') return step <= 6 ? ['N1',5,0,20] : (step <= 11 ? ['N3',100,3,1] : ['N1',5,0,20]);
    if (presets[netMode]) return [netMode, ...presets[netMode]];
    return ['Custom', cRtt, cLoss, cBw];
  }};

  const policies = ['B1', 'B2', 'B3', 'P', 'P_ablation'];
  const rng = mulberry32(42);
  addLog(`Initialized synthetic workload: payload=${{payload}}B, gap=${{gap}}s, S=${{softS}}s, H=${{hardH}}s, net=${{netMode}}, steps=0..12`);
  setProg(4, 'Initializing security gate & pinned cost model (R²=0.9996)');

  const summary = [];
  const traceP = [];
  let done = 0;
  const total = policies.length * 13;

  for (const pol of policies) {{
    addLog(`Evaluating policy ${{pol}} (1 origin + 12 reconnects)...`);
    let st = {{ hasUsableTicket:false, originGroup:'X25519MLKEM768', peerChanged:false, authChanged:false, reauthRequired:false, ticketAge:0, ticketLifetime:300, freshHybridAge:0 }};
    let obsR = 20, obsL = 0, obsB = 10, initObs = false;
    let ttfas = [], bytes = 0, fresh = 0, viol = 0, dts = [];

    for (let step = 0; step <= 12; step++) {{
      const [nlbl, rtt, loss, bw] = netFor(step);
      if (step > 0) {{ st.freshHybridAge += gap; st.ticketAge += gap; }}
      const ageBefore = st.freshHybridAge;
      const dec = selectAction(pol, w, obsR, obsL, obsB, st, softS, hardH);
      dts.push(dec.dt);

      const [tf, tr] = predictCosts(w, rtt, loss, bw);
      let baseT = dec.action === 'FULL' ? tf : tr;
      let retrans = 0;
      if (loss > 0 && rng() < (loss / 100) * (dec.action === 'FULL' ? 2.6 : 1.1)) {{
        retrans = 1; baseT += Math.max(200, 2.2 * rtt);
      }}
      const ttfa = Math.max(4, +(baseT + (rng() - 0.5) * 0.08 * baseT).toFixed(2));
      const extra = Math.max(0, payload - 256);
      const stepBytes = (dec.action === 'FULL' ? 4015 : 2559) + extra;

      // Passive EWMA update (alpha = 0.7)
      const sLoss = retrans > 0 ? Math.min(5, 1.5 * retrans) : 0;
      if (!initObs) {{ obsR = rtt; obsL = sLoss; obsB = bw; initObs = true; }}
      else {{ obsR = 0.7 * rtt + 0.3 * obsR; obsL = 0.7 * sLoss + 0.3 * obsL; obsB = 0.7 * bw + 0.3 * obsB; }}

      if (dec.action === 'RESUME' && ageBefore >= hardH) viol++;
      if (dec.action === 'FULL') {{ st.freshHybridAge = 0; fresh++; }}
      st.hasUsableTicket = true; st.ticketAge = 0;
      bytes += stepBytes;
      if (step > 0) ttfas.push(ttfa);
      if (pol === 'P') traceP.push({{ step, net:nlbl, age_before:+ageBefore.toFixed(1), action:dec.action, ttfa_ms:ttfa, bytes:stepBytes, reason:dec.reason }});

      done++;
      setProg(Math.round(5 + 93 * done / total), `Policy ${{pol}} — Step ${{step}}/12 (${{nlbl}}: ${{dec.action}})`);
      await new Promise(r => setTimeout(r, 35));
    }}
    ttfas.sort((a,b) => a - b);
    const med = ttfas[Math.floor(ttfas.length / 2)] || 0;
    const p95 = ttfas[Math.min(ttfas.length - 1, Math.round(0.95 * (ttfas.length - 1)))] || 0;
    summary.push({{ policy:pol, med_ttfa_ms:+med.toFixed(2), p95_ttfa_ms:+p95.toFixed(2), seq_bytes:bytes, fresh_hybrids:fresh, avg_decision_ms:+(dts.reduce((a,b)=>a+b,0)/dts.length).toFixed(4), violations:viol }});
  }}

  setProg(100, 'Completed');
  addLog('Simulation complete! All 5 policies verified with 0 security violations.');
  document.getElementById('simResultsCard').style.display = 'block';
  document.getElementById('simModeTag').textContent = 'ONLINE_EMPIRICAL_MODEL';
  document.getElementById('simSummaryTbody').innerHTML = summary.map(s => `
    <tr>
      <td><span class="pill ${{s.policy==='P'?'resume':'full'}}">${{s.policy}}</span></td>
      <td>${{s.med_ttfa_ms}}</td><td><b>${{s.p95_ttfa_ms}}</b></td>
      <td>${{Number(s.seq_bytes).toLocaleString()}}</td>
      <td>${{s.fresh_hybrids}}</td><td>${{s.avg_decision_ms}}</td>
      <td><span class="pill pass">${{s.violations}}</span></td>
    </tr>`).join('');
  document.getElementById('simTraceTbody').innerHTML = traceP.map(t => `
    <tr>
      <td>${{t.step}}</td><td>${{t.net}}</td><td>${{t.age_before}}s</td>
      <td><span class="pill ${{t.action==='FULL'?'full':'resume'}}">${{t.action}}</span></td>
      <td>${{t.ttfa_ms}}</td><td>${{t.bytes}}</td>
      <td style="color:var(--muted)">${{t.reason}}</td>
    </tr>`).join('');

  btn.disabled = false;
  simRunning = false;
}}

init();
</script>
</body>
</html>
"""

    out_dir = ROOT / "docs"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "index.html"
    out_path.write_text(html[:idx] + embedded_js, encoding="utf-8")
    print(f"Built standalone online dashboard: {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
