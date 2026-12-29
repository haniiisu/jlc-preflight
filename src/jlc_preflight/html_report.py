"""Self-contained interactive HTML Pre-Flight Dashboard renderer (zero external deps)."""

from __future__ import annotations

import html
from typing import Any

from .reviewer import ReviewReport


def compute_readiness_score(report: ReviewReport) -> int:
    """Compute a 0-100 Pre-Flight Readiness Score from finding severities."""
    c = report.summary_counts
    score = 100 - c["CRITICAL"] * 22 - c["WARNING"] * 8 - c["OPTIMIZE"] * 3
    return max(0, min(100, score))


def render_html_report(report: ReviewReport, *, ai_summary: str | None = None) -> str:
    """Render a standalone, interactive HTML dashboard with SVG gauge & light/dark toggle."""
    score = compute_readiness_score(report)
    counts = report.summary_counts
    metrics = report.metrics

    if score >= 85:
        score_color, score_label = "#10b981", "基本可投板"
    elif score >= 60:
        score_color, score_label = "#f59e0b", "建议整改后投板"
    else:
        score_color, score_label = "#ef4444", "存在阻塞风险，禁止直接投板"

    # SVG circular ring math (r=42, circumference ≈ 263.89)
    circ = 263.89
    dash_offset = round(circ * (1.0 - score / 100.0), 2)

    bom_source = metrics.get("bom_source", "offline_curated")
    if bom_source == "live_lcsc_api":
        basic_n = int(metrics.get("bom_basic_count", 0))
        ext_n = int(metrics.get("bom_extended_count", 0))
        fee_cny = int(metrics.get("estimated_extended_fee_cny", 0))
        bom_badge = "官方库在线精准核算"
    else:
        basic_n = int(metrics.get("bom_known_basic_count", 0))
        ext_n = int(metrics.get("bom_review_extended_count", 0))
        fee_cny = ext_n * 20
        bom_badge = "本地高频基础库估算"
    total_bom = max(1, basic_n + ext_n)
    basic_pct = int(round(basic_n * 100 / total_bom))

    stackup_info: dict[str, Any] = metrics.get("stackup_impedance") or {}
    stackup_meta = stackup_info.get("stackup") or {}
    hs_rules = stackup_info.get("detected_high_speed_rules") or []
    ref_geo = stackup_info.get("reference_geometries") or {}
    amp_ref = stackup_info.get("ampacity_reference_1oz_dt10c") or {}

    hs_rows_html = ""
    if hs_rules:
        for r in hs_rules:
            sp = f" / 间距 {r['spacing_mil']} mil" if r.get("spacing_mil") else ""
            hs_rows_html += (
                f"<tr><td>{html.escape(str(r['bus']))}</td>"
                f"<td><code>{html.escape(str(r['target_ohm']))}</code></td>"
                f"<td><code>{html.escape(', '.join(r.get('nets', [])))}</code></td>"
                f"<td><strong>{r['width_mil']} mil</strong> ({r['width_mm']} mm){sp}</td></tr>"
            )
    else:
        hs_rows_html = (
            f"<tr><td colspan='4' class='muted'>未检测到显式高速差分网名；参考值（{html.escape(str(stackup_meta.get('code', 'JLC04161H-3313')))}）："
            f"50Ω 单端 <b>{ref_geo.get('single_50ohm_mil', '-')} mil</b> ｜ "
            f"90Ω 差分 <b>{ref_geo.get('diff_90ohm_s6_mil', '-')} mil</b> (S=6mil) ｜ "
            f"100Ω 差分 <b>{ref_geo.get('diff_100ohm_s6_mil', '-')} mil</b></td></tr>"
        )

    finding_cards = []
    for idx, f in enumerate(report.findings, 1):
        sev_cls = f.severity.lower()
        desig_html = (
            f"<span class='chip'>位号: {html.escape(', '.join(f.designators))}</span>"
            if f.designators
            else ""
        )
        locate_html = ""
        if f.primitive_ids:
            cmd = f"jlc-preflight locate --domain {f.domain} {' '.join(f.primitive_ids[:5])}"
            locate_html = (
                f"<div class='cmd-row'><code>{html.escape(cmd)}</code>"
                f"<button class='copy-btn' onclick=\"copyCmd(this, {html.escape(repr(cmd))})\">复制定位命令</button></div>"
            )
        finding_cards.append(
            f"""
            <div class="finding-card sev-{sev_cls}" data-sev="{f.severity}">
              <div class="finding-head">
                <span class="badge badge-{sev_cls}">{f.severity}</span>
                <span class="rule-id">{html.escape(f.rule_id)}</span>
                <span class="finding-title">{idx}. {html.escape(f.title)}</span>
                {desig_html}
              </div>
              <p class="finding-detail"><strong>问题：</strong>{html.escape(f.detail)}</p>
              <p class="finding-sugg"><strong>建议：</strong>{html.escape(f.suggestion)}</p>
              {locate_html}
            </div>
            """
        )

    ai_block = ""
    if ai_summary:
        ai_block = f"""
        <section class="panel">
          <h2>🤖 AI 深度电路审板与改版建议</h2>
          <pre class="ai-box">{html.escape(ai_summary)}</pre>
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>JLC-PreFlight 终审看板 - {html.escape(report.project_name)}</title>
<style>
  :root {{
    --bg:#0b1120; --panel:#111827; --card2:#0f172a; --border:#1f2937;
    --text:#e5e7eb; --heading:#f8fafc; --muted:#94a3b8; --accent:#38bdf8;
    --code-bg:#020617; --pill-bg:#1e293b; --pill-border:#334155;
  }}
  body.light {{
    --bg:#f8fafc; --panel:#ffffff; --card2:#f1f5f9; --border:#e2e8f0;
    --text:#334155; --heading:#0f172a; --muted:#64748b; --accent:#0284c7;
    --code-bg:#f1f5f9; --pill-bg:#e2e8f0; --pill-border:#cbd5e1;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--text); line-height:1.6; transition:background .2s,color .2s; }}
  .wrap {{ max-width:1120px; margin:0 auto; padding:28px 20px 60px; }}
  header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:16px; margin-bottom:24px; border-bottom:1px solid var(--border); padding-bottom:18px; }}
  h1 {{ margin:0; font-size:23px; color:var(--heading); }}
  .sub,.muted {{ color:var(--muted); font-size:13px; margin-top:4px; }}
  .toolbar {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}
  .tag {{ display:inline-block; background:var(--pill-bg); color:var(--accent); border:1px solid var(--pill-border); padding:5px 12px; border-radius:999px; font-size:12px; font-weight:600; }}
  .tbtn {{ background:var(--pill-bg); color:var(--heading); border:1px solid var(--pill-border); padding:6px 12px; border-radius:8px; cursor:pointer; font-size:12px; font-weight:600; }}
  .tbtn:hover {{ border-color:var(--accent); }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:16px; margin-bottom:24px; }}
  .card {{ background:var(--panel); border:1px solid var(--border); border-radius:16px; padding:18px; box-shadow:0 4px 16px rgba(0,0,0,.08); }}
  .card h3 {{ margin:0 0 10px; font-size:12px; color:var(--muted); font-weight:700; text-transform:uppercase; letter-spacing:.05em; }}
  .gauge-row {{ display:flex; align-items:center; gap:16px; }}
  .bar-bg {{ background:var(--border); height:10px; border-radius:999px; overflow:hidden; margin:10px 0; }}
  .bar-fill {{ background:linear-gradient(90deg,#10b981,#38bdf8); height:100%; width:{basic_pct}%; }}
  .panel {{ background:var(--panel); border:1px solid var(--border); border-radius:16px; padding:20px; margin-bottom:20px; }}
  .panel h2 {{ margin:0 0 14px; font-size:17px; color:var(--heading); }}
  .filters {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:14px; }}
  .fbtn {{ background:var(--pill-bg); color:var(--text); border:1px solid var(--pill-border); padding:6px 14px; border-radius:8px; cursor:pointer; font-size:13px; }}
  .fbtn.active {{ background:var(--accent); color:#ffffff; font-weight:700; border-color:var(--accent); }}
  .finding-card {{ border:1px solid var(--border); border-left:4px solid #64748b; border-radius:12px; padding:14px 16px; margin-bottom:12px; background:var(--card2); }}
  .sev-critical {{ border-left-color:#ef4444; }}
  .sev-warning {{ border-left-color:#f59e0b; }}
  .sev-optimize {{ border-left-color:#10b981; }}
  .finding-head {{ display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-bottom:8px; }}
  .badge {{ font-size:11px; font-weight:700; padding:2px 8px; border-radius:6px; }}
  .badge-critical {{ background:rgba(239,68,68,.18); color:#ef4444; }}
  .badge-warning {{ background:rgba(245,158,11,.18); color:#d97706; }}
  .badge-optimize {{ background:rgba(16,185,129,.18); color:#059669; }}
  .rule-id {{ font-family:monospace; color:var(--accent); font-weight:700; font-size:13px; }}
  .finding-title {{ font-weight:700; color:var(--heading); }}
  .chip {{ font-size:12px; background:var(--pill-bg); color:var(--text); padding:2px 8px; border-radius:6px; margin-left:auto; }}
  .finding-detail,.finding-sugg {{ margin:4px 0; font-size:14px; }}
  .cmd-row {{ display:flex; align-items:center; justify-content:space-between; gap:10px; background:var(--code-bg); border:1px solid var(--border); padding:8px 10px; border-radius:8px; margin-top:8px; overflow-x:auto; }}
  .cmd-row code {{ font-size:12px; color:var(--accent); white-space:nowrap; }}
  .copy-btn {{ background:var(--pill-bg); color:var(--heading); border:1px solid var(--pill-border); padding:4px 10px; border-radius:6px; cursor:pointer; font-size:12px; flex-shrink:0; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--border); }}
  th {{ color:var(--muted); font-weight:600; }}
  .ai-box {{ white-space:pre-wrap; font-family:inherit; background:var(--code-bg); border:1px solid var(--border); border-radius:10px; padding:16px; font-size:14px; color:var(--text); margin:0; }}
  @media print {{ .toolbar,.filters,.copy-btn {{ display:none !important; }} body {{ background:#fff; color:#000; }} }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>JLC-PreFlight 打板前终审仪表盘 · {html.escape(report.project_name)}</h1>
      <div class="sub">工程路径：{html.escape(report.project_dir)} ｜ 原理图 {report.schematic_component_count} 器件 ｜ PCB {report.pcb_component_count} 封装 ｜ 网表 {metrics.get('netlist_net_count', 0)} 网络（{html.escape(str(metrics.get('netlist_source', 'none')))}）</div>
    </div>
    <div class="toolbar">
      <button class="tbtn" onclick="toggleTheme()">🌗 切换明暗主题</button>
      <button class="tbtn" onclick="window.print()">🖨️ 打印 / 导出 PDF</button>
      <span class="tag">#嘉立创EDA AI生态热身赛</span>
    </div>
  </header>

  <section class="grid">
    <div class="card">
      <h3>打板就绪度评分</h3>
      <div class="gauge-row">
        <svg width="96" height="96" viewBox="0 0 100 100">
          <circle cx="50" cy="50" r="42" fill="none" stroke="var(--border)" stroke-width="10"/>
          <circle cx="50" cy="50" r="42" fill="none" stroke="{score_color}" stroke-width="10"
                  stroke-dasharray="{circ}" stroke-dashoffset="{dash_offset}" stroke-linecap="round"
                  transform="rotate(-90 50 50)"/>
          <text x="50" y="55" text-anchor="middle" font-size="24" font-weight="800" fill="{score_color}">{score}</text>
        </svg>
        <div>
          <div style="color:{score_color};font-weight:700;font-size:15px;">{score_label}</div>
          <div class="muted">满分 100 分</div>
        </div>
      </div>
    </div>
    <div class="card">
      <h3>缺陷统计</h3>
      <div style="font-size:15px;line-height:2;">
        🔴 CRITICAL：<strong>{counts['CRITICAL']}</strong><br/>
        🟠 WARNING：<strong>{counts['WARNING']}</strong><br/>
        🟢 OPTIMIZE：<strong>{counts['OPTIMIZE']}</strong>
      </div>
    </div>
    <div class="card">
      <h3>嘉立创 SMT 成本拆解（{bom_badge}）</h3>
      <div style="font-size:14px;">基础库 <strong>{basic_n}</strong> 种 ｜ 扩展库 <strong>{ext_n}</strong> 种（{basic_pct}% 基础库）</div>
      <div class="bar-bg"><div class="bar-fill"></div></div>
      <div style="font-size:13px;color:#d97706;">预估扩展库换料费：<strong>¥{fee_cny}</strong></div>
    </div>
    <div class="card">
      <h3>IPC-2221 载流参考（1oz, ΔT=10°C）</h3>
      <div style="font-size:13px;line-height:1.9;">
        10 mil 走线 ≈ <strong>{amp_ref.get('10mil_A', '-')} A</strong><br/>
        20 mil 走线 ≈ <strong>{amp_ref.get('20mil_A', '-')} A</strong><br/>
        2A 最小线宽 ≈ <strong>{amp_ref.get('min_width_for_2A_mil', '-')} mil</strong>
      </div>
    </div>
  </section>

  {ai_block}

  <section class="panel">
    <h2>📐 嘉立创标准叠层阻抗推荐（{html.escape(str(stackup_meta.get('code', 'JLC04161H-3313')))}）</h2>
    <table>
      <thead><tr><th>总线类型</th><th>目标阻抗</th><th>识别到的网络</th><th>推荐外层线宽 / 线距</th></tr></thead>
      <tbody>{hs_rows_html}</tbody>
    </table>
  </section>

  <section class="panel">
    <h2>🔍 双阶段审查明细（共 {len(report.findings)} 项）</h2>
    <div class="filters">
      <button class="fbtn active" onclick="filterSev('ALL', this)">全部 ({len(report.findings)})</button>
      <button class="fbtn" onclick="filterSev('CRITICAL', this)">CRITICAL ({counts['CRITICAL']})</button>
      <button class="fbtn" onclick="filterSev('WARNING', this)">WARNING ({counts['WARNING']})</button>
      <button class="fbtn" onclick="filterSev('OPTIMIZE', this)">OPTIMIZE ({counts['OPTIMIZE']})</button>
    </div>
    <div id="findings">
      {''.join(finding_cards) or '<p style="color:#10b981;">✅ 未发现阻塞性防呆或 DFM 风险项。</p>'}
    </div>
  </section>
</div>
<script>
function toggleTheme() {{ document.body.classList.toggle('light'); }}
function filterSev(sev, btn) {{
  document.querySelectorAll('.fbtn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.finding-card').forEach(c => {{
    c.style.display = (sev === 'ALL' || c.dataset.sev === sev) ? 'block' : 'none';
  }});
}}
function copyCmd(btn, text) {{
  navigator.clipboard.writeText(text).then(() => {{
    const old = btn.textContent;
    btn.textContent = '已复制 ✓';
    setTimeout(() => btn.textContent = old, 1500);
  }});
}}
</script>
</body>
</html>
"""
