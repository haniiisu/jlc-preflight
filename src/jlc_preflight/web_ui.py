"""Zero-dependency local interactive Web Workbench (`jlc-preflight ui`).

Provides a modern, one-click browser GUI for hardware engineers who prefer
visual workflows over terminal commands: auto-discovers local `.eprj3` projects,
shows live JLCEDA Pro bridge status, runs dual-stage review, live EDA locate/fix,
SMT BOM optimization, stackup impedance calculation, ECO diff, and tape-out signoff.
"""

from __future__ import annotations

import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__
from .bom_optimizer import apply_bom_optimizations_to_eprj3, plan_bom_optimizations
from .bridge import BridgeError, JlcEdaBridge
from .diff_engine import diff_eprj3_dirs
from .fixer import apply_fix_plan, build_fix_plan
from .html_report import compute_readiness_score
from .impedance import JLC_STACKUPS, build_stackup_recommendations, ipc2221_min_width_mil
from .parser import inspect_eprj3_dir
from .reviewer import review_eprj3_dir
from .signoff import build_signoff_pack

REPO_ROOT = Path(__file__).resolve().parents[2]


def discover_projects() -> list[dict[str, str]]:
    """Auto-discover built-in example projects and local LCEDA-Pro `.eprj3` folders."""
    found: list[dict[str, str]] = []
    examples_dir = REPO_ROOT / "examples"
    if examples_dir.exists():
        for d in sorted(examples_dir.iterdir()):
            if d.is_dir() and any(d.rglob("*.esch2")):
                found.append({"label": f"[内置示例] {d.name}", "path": str(d.resolve())})

    local_docs = Path.home() / "Documents" / "LCEDA-Pro" / "projects"
    if local_docs.exists():
        for d in sorted(local_docs.iterdir()):
            if d.is_dir() and any(d.rglob("*.esch2")):
                found.append({"label": f"[本地工程] {d.name}", "path": str(d.resolve())})
                if len(found) >= 24:
                    break
    return found


def handle_api(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Pure request dispatcher (unit-testable without binding a socket)."""
    try:
        if path == "/api/status":
            eda_status: dict[str, Any] = {"connected": False, "bridgeVersion": None}
            try:
                bridge = JlcEdaBridge()
                eda_status = bridge.doctor()
            except Exception as exc:
                eda_status["error"] = str(exc)
            return 200, {
                "ok": True,
                "version": __version__,
                "eda": eda_status,
                "projects": discover_projects(),
                "stackups": list(JLC_STACKUPS.keys()),
            }

        if path == "/api/review":
            proj = str(payload.get("project_dir") or "").strip()
            stackup = str(payload.get("stackup") or "JLC04161H-3313")
            live_bom = None
            if payload.get("live_bom"):
                prelim = inspect_eprj3_dir(proj)
                lcsc_ids = sorted(
                    {
                        c["lcsc_part"].upper()
                        for doc in prelim["documents"]
                        if doc["doc_type"] == "SCH_PAGE"
                        for c in doc["components"]
                        if c.get("add_into_bom") and c.get("lcsc_part")
                    }
                )
                live_bom = JlcEdaBridge().lookup_lcsc_parts(lcsc_ids)
            report = review_eprj3_dir(proj, live_bom_info=live_bom, stackup_code=stackup)
            fix_plan = [a.to_dict() for a in build_fix_plan(report)]
            bom_plan = [r.to_dict() for r in plan_bom_optimizations(proj)]
            return 200, {
                "ok": True,
                "score": compute_readiness_score(report),
                "report": report.to_dict(),
                "fix_plan": fix_plan,
                "bom_plan": bom_plan,
            }

        if path == "/api/locate":
            ids = list(payload.get("primitive_ids") or [])
            domain = str(payload.get("domain") or "sch")
            res = JlcEdaBridge().locate_primitives(ids, domain=domain)
            return 200, {"ok": True, "result": res}

        if path == "/api/fix":
            proj = str(payload.get("project_dir") or "").strip()
            rules = set(payload["rules"]) if payload.get("rules") else None
            report = review_eprj3_dir(proj)
            plan = build_fix_plan(report, only_rules=rules)
            res = apply_fix_plan(JlcEdaBridge(), plan)
            return 200, {"ok": True, "result": res}

        if path == "/api/optimize-bom":
            proj = str(payload.get("project_dir") or "").strip()
            plan = plan_bom_optimizations(proj)
            res = apply_bom_optimizations_to_eprj3(proj, plan)
            return 200, {"ok": True, "result": res}

        if path == "/api/stackup":
            stackup = str(payload.get("stackup") or "JLC04161H-3313")
            current_a = float(payload.get("current_a", 2.0))
            info = build_stackup_recommendations({"USB_DP", "USB_DM", "ETH_TXP", "CAN_H", "RF_ANT"}, stackup_code=stackup)
            info["requested_current_a"] = current_a
            info["min_trace_width_1oz_dt10c_mil"] = ipc2221_min_width_mil(current_a, 1.0, 10.0)
            info["min_trace_width_1oz_dt20c_mil"] = ipc2221_min_width_mil(current_a, 1.0, 20.0)
            return 200, {"ok": True, "data": info}

        if path == "/api/signoff":
            proj = str(payload.get("project_dir") or "").strip()
            pack = build_signoff_pack(proj)
            return 200, {"ok": True, "signoff": pack.to_dict()}

        if path == "/api/diff":
            old_dir = str(payload.get("old_dir") or "").strip()
            new_dir = str(payload.get("new_dir") or "").strip()
            diff = diff_eprj3_dirs(old_dir, new_dir)
            return 200, {"ok": True, "diff": diff.to_dict()}

        return 404, {"ok": False, "error": f"Unknown endpoint: {path}"}
    except (BridgeError, FileNotFoundError, ValueError) as exc:
        return 400, {"ok": False, "error": str(exc)}
    except Exception as exc:
        return 500, {"ok": False, "error": str(exc)}


WORKBENCH_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>JLC-PreFlight 本地可视化审板工作台</title>
<style>
  :root {
    --bg:#070d19; --surface:#0f172a; --surface2:#131f38; --border:#1e293b;
    --text:#e2e8f0; --heading:#f8fafc; --muted:#94a3b8; --accent:#38bdf8;
    --green:#10b981; --amber:#f59e0b; --red:#ef4444;
  }
  body.light {
    --bg:#f1f5f9; --surface:#ffffff; --surface2:#f8fafc; --border:#cbd5e1;
    --text:#334155; --heading:#0f172a; --muted:#64748b; --accent:#0284c7;
  }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--text); }
  .topbar { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; padding:14px 28px; background:var(--surface); border-bottom:1px solid var(--border); position:sticky; top:0; z-index:10; }
  .brand { display:flex; align-items:center; gap:10px; font-weight:800; font-size:18px; color:var(--heading); }
  .brand span { background:linear-gradient(135deg,#38bdf8,#10b981); -webkit-background-clip:text; -webkit-text-fill-color:transparent; }
  .status-pill { display:inline-flex; align-items:center; gap:6px; padding:5px 12px; border-radius:999px; font-size:12px; font-weight:600; background:var(--surface2); border:1px solid var(--border); }
  .dot { width:8px; height:8px; border-radius:50%; background:#f59e0b; }
  .dot.on { background:#10b981; box-shadow:0 0 8px #10b981; }
  .container { max-width:1200px; margin:0 auto; padding:22px 20px 60px; }
  .hero-bar { display:flex; gap:10px; flex-wrap:wrap; align-items:center; background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:14px 16px; margin-bottom:18px; }
  select,input[type=text],input[type=number] { background:var(--surface2); color:var(--heading); border:1px solid var(--border); border-radius:10px; padding:9px 12px; font-size:13px; outline:none; }
  select:focus,input:focus { border-color:var(--accent); }
  .btn { background:linear-gradient(135deg,#0284c7,#2563eb); color:#fff; border:none; border-radius:10px; padding:9px 16px; font-size:13px; font-weight:700; cursor:pointer; }
  .btn:hover { opacity:.92; }
  .btn-sec { background:var(--surface2); color:var(--heading); border:1px solid var(--border); border-radius:10px; padding:8px 14px; font-size:13px; font-weight:600; cursor:pointer; }
  .btn-sec:hover { border-color:var(--accent); }
  .tabs { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:18px; }
  .tab { background:var(--surface); color:var(--muted); border:1px solid var(--border); border-radius:10px; padding:9px 16px; font-size:13px; font-weight:700; cursor:pointer; }
  .tab.active { background:var(--accent); color:#fff; border-color:var(--accent); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:14px; margin-bottom:18px; }
  .card { background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:16px; }
  .card h4 { margin:0 0 8px; font-size:12px; color:var(--muted); text-transform:uppercase; }
  .score-num { font-size:42px; font-weight:900; line-height:1; }
  .panel { background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:18px; margin-bottom:16px; }
  .finding { border:1px solid var(--border); border-left:4px solid var(--muted); border-radius:10px; padding:12px 14px; margin-bottom:10px; background:var(--surface2); }
  .finding.CRITICAL { border-left-color:var(--red); }
  .finding.WARNING { border-left-color:var(--amber); }
  .finding.OPTIMIZE { border-left-color:var(--green); }
  .fhead { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:6px; }
  .badge { font-size:11px; font-weight:700; padding:2px 8px; border-radius:6px; }
  .badge.CRITICAL { background:rgba(239,68,68,.18); color:#ef4444; }
  .badge.WARNING { background:rgba(245,158,11,.18); color:#d97706; }
  .badge.OPTIMIZE { background:rgba(16,185,129,.18); color:#059669; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th,td { text-align:left; padding:9px 10px; border-bottom:1px solid var(--border); }
  th { color:var(--muted); }
  .hidden { display:none; }
  #toast { position:fixed; bottom:24px; right:24px; background:#0f172a; color:#f8fafc; border:1px solid #38bdf8; padding:12px 18px; border-radius:12px; font-size:13px; display:none; z-index:99; box-shadow:0 10px 30px rgba(0,0,0,.35); }
</style>
</head>
<body>
<div class="topbar">
  <div class="brand">⚡ <span>JLC-PreFlight</span> 本地可视化审板工作台</div>
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
    <span class="status-pill"><span id="edaDot" class="dot"></span><span id="edaText">检测嘉立创 EDA 中...</span></span>
    <button class="btn-sec" onclick="document.body.classList.toggle('light')">🌗 明暗切换</button>
    <span class="status-pill" style="color:var(--accent);">#嘉立创EDA AI生态热身赛</span>
  </div>
</div>

<div class="container">
  <div class="hero-bar">
    <select id="projSelect" style="flex:1;min-width:260px;" onchange="document.getElementById('projPath').value=this.value"></select>
    <input id="projPath" type="text" placeholder="或直接粘贴本地 .eprj3 工程路径" style="flex:1.5;min-width:280px;" />
    <select id="stackupSelect" style="width:170px;"></select>
    <label style="font-size:13px;display:flex;align-items:center;gap:5px;cursor:pointer;">
      <input type="checkbox" id="liveBomChk" /> 在线查立创库
    </label>
    <button class="btn" onclick="runReview()">🚀 一键打板终审</button>
  </div>

  <div class="tabs">
    <button class="tab active" onclick="switchTab('review',this)">🔍 双阶段审板</button>
    <button class="tab" onclick="switchTab('fix',this)">🛠️ 一键修复 & SMT降本</button>
    <button class="tab" onclick="switchTab('stackup',this)">📐 叠层阻抗 & 载流</button>
    <button class="tab" onclick="switchTab('signoff',this)">✅ 投板签核单</button>
    <button class="tab" onclick="switchTab('diff',this)">🔀 工程改版 ECO Diff</button>
  </div>

  <div id="tab-review">
    <div class="grid" id="kpiGrid"></div>
    <div class="panel" id="findingsBox"><p style="color:var(--muted);">点击上方「一键打板终审」立即开始扫描当前工程。</p></div>
  </div>

  <div id="tab-fix" class="hidden">
    <div class="panel" id="fixBox"><p style="color:var(--muted);">请先运行一次「一键打板终审」以生成可确认的防呆补放与 SMT 降本清单。</p></div>
  </div>

  <div id="tab-stackup" class="hidden">
    <div class="panel">
      <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:14px;">
        <label>目标电流 (A)：<input id="curInput" type="number" step="0.5" value="2.5" style="width:90px;" /></label>
        <button class="btn" onclick="runStackup()">计算嘉立创标准线宽</button>
      </div>
      <div id="stackupBox"></div>
    </div>
  </div>

  <div id="tab-signoff" class="hidden">
    <div class="panel">
      <button class="btn" onclick="runSignoff()" style="margin-bottom:14px;">生成当前工程嘉立创投板签核单</button>
      <div id="signoffBox"></div>
    </div>
  </div>

  <div id="tab-diff" class="hidden">
    <div class="panel">
      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px;">
        <select id="diffOld" style="flex:1;min-width:240px;"></select>
        <select id="diffNew" style="flex:1;min-width:240px;"></select>
        <button class="btn" onclick="runDiff()">对比两版工程 ECO Diff</button>
      </div>
      <div id="diffBox"></div>
    </div>
  </div>
</div>

<div id="toast"></div>
<script>
let lastReview = null;

function showToast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.style.display = 'block';
  setTimeout(() => t.style.display = 'none', 3200);
}

function switchTab(name, btn) {
  document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  ['review','fix','stackup','signoff','diff'].forEach(id => {
    document.getElementById('tab-' + id).classList.toggle('hidden', id !== name);
  });
  if (name === 'stackup') runStackup();
  if (name === 'signoff') runSignoff();
}

async function api(path, body={}) {
  const r = await fetch(path, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body) });
  return await r.json();
}

async function init() {
  const res = await api('/api/status');
  const dot = document.getElementById('edaDot');
  const txt = document.getElementById('edaText');
  if (res.eda && res.eda.connected) {
    dot.classList.add('on');
    txt.textContent = '已连接 JLCEDA Pro ' + (res.eda.bridgeVersion || '');
  } else {
    txt.textContent = '离线模式（打开嘉立创 EDA 即可实时联动）';
  }
  const sel = document.getElementById('projSelect');
  const dOld = document.getElementById('diffOld');
  const dNew = document.getElementById('diffNew');
  (res.projects || []).forEach((p, idx) => {
    [sel, dOld, dNew].forEach(el => {
      const opt = document.createElement('option');
      opt.value = p.path; opt.textContent = p.label;
      el.appendChild(opt);
    });
    if (idx === 0) document.getElementById('projPath').value = p.path;
  });
  if (dNew.options.length > 1) dNew.selectedIndex = 1;
  const st = document.getElementById('stackupSelect');
  (res.stackups || []).forEach(code => {
    const opt = document.createElement('option');
    opt.value = code; opt.textContent = code;
    st.appendChild(opt);
  });
  runReview();
}

async function runReview() {
  const proj = document.getElementById('projPath').value.trim();
  if (!proj) return showToast('请先选择一个 .eprj3 工程');
  showToast('正在执行双阶段审板...');
  const res = await api('/api/review', {
    project_dir: proj,
    stackup: document.getElementById('stackupSelect').value,
    live_bom: document.getElementById('liveBomChk').checked
  });
  if (!res.ok) return showToast('审查失败：' + res.error);
  lastReview = res;
  const r = res.report, s = r.summary, m = r.metrics;
  const col = res.score >= 85 ? '#10b981' : (res.score >= 60 ? '#f59e0b' : '#ef4444');
  document.getElementById('kpiGrid').innerHTML = `
    <div class="card"><h4>打板就绪度评分</h4><div class="score-num" style="color:${col}">${res.score}<span style="font-size:16px;color:var(--muted)">/100</span></div></div>
    <div class="card"><h4>缺陷汇总</h4><div>🔴 CRITICAL <b>${s.CRITICAL}</b><br/>🟠 WARNING <b>${s.WARNING}</b><br/>🟢 OPTIMIZE <b>${s.OPTIMIZE}</b></div></div>
    <div class="card"><h4>工程规模 & 网表</h4><div>原理图 <b>${r.schematic_component_count}</b> 器件<br/>PCB <b>${r.pcb_component_count}</b> 封装<br/>拓扑网络 <b>${m.netlist_net_count || 0}</b> 条</div></div>
    <div class="card"><h4>SMT 基础库核算</h4><div>来源：<b>${m.bom_source === 'live_lcsc_api' ? '立创官方库在线' : '本地高频库'}</b><br/>预估换料费：<b>¥${m.estimated_extended_fee_cny ?? ((m.bom_review_extended_count||0)*20)}</b></div></div>
  `;
  const cards = (r.findings || []).map((f, i) => `
    <div class="finding ${f.severity}">
      <div class="fhead">
        <span class="badge ${f.severity}">${f.severity}</span>
        <code style="color:var(--accent);font-weight:700;">${f.rule_id}</code>
        <strong>${i+1}. ${f.title}</strong>
        ${f.primitive_ids && f.primitive_ids.length ? `<button class="btn-sec" style="margin-left:auto;padding:4px 10px;font-size:12px;" onclick='locateIds(${JSON.stringify(f.primitive_ids.slice(0,5))},"${f.domain}")'>🎯 EDA 高亮定位</button>` : ''}
      </div>
      <div style="font-size:13px;margin:4px 0;"><b>问题：</b>${f.detail}</div>
      <div style="font-size:13px;color:var(--muted);"><b>建议：</b>${f.suggestion}</div>
    </div>
  `).join('');
  document.getElementById('findingsBox').innerHTML = `<h3 style="margin:0 0 12px;">双阶段审查明细（共 ${r.findings.length} 项）</h3>` + (cards || '<p style="color:var(--green);">✅ 未发现阻塞风险！</p>');
  renderFixTab(res);
  showToast('审板完成！评分 ' + res.score + '/100');
}

function renderFixTab(res) {
  const fp = res.fix_plan || [];
  const bp = res.bom_plan || [];
  document.getElementById('fixBox').innerHTML = `
    <h3 style="margin:0 0 10px;">1. 原理图防呆一键补放（需打开嘉立创 EDA）</h3>
    ${fp.length ? fp.map(a => `<div class="finding WARNING"><b>[${a.rule_id}] ${a.title}</b> — 料号 <code>${a.lcsc_part}</code> × ${a.quantity} <button class="btn-sec" style="margin-left:10px;padding:4px 10px;" onclick='applyFix("${a.rule_id}")'>确认实机补放</button></div>`).join('') : '<p style="color:var(--green);">✅ 当前无待自动补放的原理图防呆项。</p>'}
    <h3 style="margin:20px 0 10px;">2. SMT 扩展库一键平替降本（V3 安全追加 + 自动复检）</h3>
    ${bp.length ? bp.map(b => `<div class="finding OPTIMIZE">位号 <code>${b.designator}</code>：<code>${b.old_lcsc||'缺失'}</code> → 基础库 <code>${b.new_lcsc}</code>（${b.new_label}）</div>`).join('') + `<button class="btn" onclick="applyBomOpt()">确认写入 .esch2 并自动复检</button>` : '<p style="color:var(--green);">✅ 当前 BOM 无可进一步平替的常规阻容/器件。</p>'}
  `;
}

async function locateIds(ids, domain) {
  const res = await api('/api/locate', { primitive_ids: ids, domain });
  showToast(res.ok ? '已在嘉立创 EDA 中高亮居中定位！' : ('定位失败：' + res.error));
}

async function applyFix(ruleId) {
  const res = await api('/api/fix', { project_dir: document.getElementById('projPath').value.trim(), rules: [ruleId] });
  showToast(res.ok ? `已实机补放 ${res.result.applied_count} 颗基础库器件！` : ('补放失败：' + res.error));
}

async function applyBomOpt() {
  const res = await api('/api/optimize-bom', { project_dir: document.getElementById('projPath').value.trim() });
  if (res.ok) { showToast(`已更新 ${res.result.updated_records} 条记录并完成复检！`); runReview(); }
  else showToast('优化失败：' + res.error);
}

async function runStackup() {
  const res = await api('/api/stackup', {
    stackup: document.getElementById('stackupSelect').value,
    current_a: parseFloat(document.getElementById('curInput').value || '2.0')
  });
  if (!res.ok) return;
  const d = res.data, g = d.reference_geometries;
  document.getElementById('stackupBox').innerHTML = `
    <p style="color:var(--muted);margin-top:0;">${d.stackup.code}：${d.stackup.notes}（PP 厚度 ${d.stackup.prepreg_mm}mm, Er=${d.stackup.er}）</p>
    <table>
      <tr><th>目标类型</th><th>推荐外层线宽 (mil)</th><th>说明</th></tr>
      <tr><td>50Ω 单端（RF/时钟）</td><td><b>${g.single_50ohm_mil} mil</b></td><td>外层微带线</td></tr>
      <tr><td>90Ω 差分（USB 2.0）</td><td><b>${g.diff_90ohm_s6_mil} mil</b></td><td>差分间距 S = 6 mil</td></tr>
      <tr><td>100Ω 差分（以太网/MIPI）</td><td><b>${g.diff_100ohm_s6_mil} mil</b></td><td>差分间距 S = 6 mil</td></tr>
      <tr><td>${d.requested_current_a}A 直流载流（1oz, ΔT=10°C）</td><td><b>${d.min_trace_width_1oz_dt10c_mil} mil</b></td><td>ΔT=20°C 时需 ${d.min_trace_width_1oz_dt20c_mil} mil</td></tr>
    </table>
  `;
}

async function runSignoff() {
  const res = await api('/api/signoff', { project_dir: document.getElementById('projPath').value.trim() });
  if (!res.ok) return;
  const p = res.signoff;
  const rows = (p.polarity_items || []).map(x => `<tr><td><input type="checkbox"/></td><td><code>${x.designator}</code></td><td>${x.category}</td><td>${x.mpn_or_value}</td><td><code>${x.lcsc_part||'缺失'}</code></td><td>${x.check_note}</td></tr>`).join('');
  document.getElementById('signoffBox').innerHTML = `
    <p>放行结论：<b>${p.gate_decision}</b>（评分 ${p.readiness_score}/100）｜ BOM 共 ${p.total_bom_parts} 颗器件</p>
    <table><tr><th>核对</th><th>位号</th><th>类别</th><th>型号</th><th>立创编号</th><th>SMT 3D 核对要点</th></tr>${rows || '<tr><td colspan="6">无极性器件</td></tr>'}</table>
  `;
}

async function runDiff() {
  const res = await api('/api/diff', { old_dir: document.getElementById('diffOld').value, new_dir: document.getElementById('diffNew').value });
  if (!res.ok) return showToast('对比失败：' + res.error);
  const d = res.diff;
  document.getElementById('diffBox').innerHTML = `
    <p>评分变化：<b>${d.old_score} → ${d.new_score}</b>（${d.score_delta >= 0 ? '+' : ''}${d.score_delta}）｜ BOM 新增 ${d.bom_added.length} / 删除 ${d.bom_removed.length} / 变更 ${d.bom_changed.length} ｜ 引脚改接 ${d.pin_changes.length} 处</p>
    <p><b>✅ 已消除风险：</b>${(d.resolved_findings || []).join('；') || '无'}</p>
    <p><b>🔴 新引入风险：</b>${(d.new_regressions || []).join('；') || '无'}</p>
  `;
}

init();
</script>
</body>
</html>
"""


class _WorkbenchHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console clean

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            body = WORKBENCH_HTML.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            payload = {}
        status, resp = handle_api(self.path, payload if isinstance(payload, dict) else {})
        body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve_web_ui(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> int:
    """Start the local JLC-PreFlight interactive Web Workbench server."""
    server = ThreadingHTTPServer((host, port), _WorkbenchHandler)
    url = f"http://{host}:{port}"
    print(f"JLC-PreFlight 本地可视化工作台已启动：{url}（按 Ctrl+C 退出）")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n工作台已关闭。")
    finally:
        server.server_close()
    return 0
