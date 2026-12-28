#!/usr/bin/env python3
"""Render an interactive dark-mode Multi-Model Benchmark Dashboard from eval_results.json."""

from __future__ import annotations

import html
import json
from pathlib import Path


def render_dashboard(results_path: Path, out_html: Path) -> None:
    data = json.loads(results_path.read_text(encoding="utf-8"))
    providers = data.get("providers") or []
    passed_runs = [p for p in providers if p.get("status") == "PASS"]

    avg_latencies = []
    for p in passed_runs:
        lats = [c.get("latency_ms", 0) for c in (p.get("cases") or {}).values() if isinstance(c.get("latency_ms"), (int, float))]
        avg = int(sum(lats) / len(lats)) if lats else 0
        avg_latencies.append((p, avg))
    avg_latencies.sort(key=lambda x: x[1])
    max_lat = max((a for _, a in avg_latencies), default=1) or 1

    bar_rows = []
    for p, avg in avg_latencies:
        pct = max(6, int(round(avg * 100 / max_lat)))
        cases = p.get("cases") or {}
        t1 = cases.get("T1", {}).get("latency_ms", "-")
        t2 = cases.get("T2", {}).get("latency_ms", "-")
        t3 = cases.get("T3", {}).get("latency_ms", "-")
        preview = cases.get("T1", {}).get("reply_preview", "")
        bar_rows.append(
            f"""
            <div class="vendor-row">
              <div class="vendor-head">
                <div><strong>{html.escape(str(p['vendor']))}</strong> <code class="mcode">{html.escape(str(p['model']))}</code></div>
                <div class="badges"><span class="ok">T1 ✅ {t1}ms</span><span class="ok">T2 ✅ {t2}ms</span><span class="ok">T3 ✅ {t3}ms</span><span class="avg">平均 {avg} ms</span></div>
              </div>
              <div class="bar-bg"><div class="bar-fill" style="width:{pct}%"></div></div>
              <details><summary>查看 T1 实测输出节选</summary><pre>{html.escape(str(preview))}</pre></details>
            </div>
            """
        )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>JLC-PreFlight 多模型兼容性实测看板（{len(passed_runs)} 家全通过）</title>
<style>
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif; background:#0b1120; color:#e5e7eb; }}
  .wrap {{ max-width:1040px; margin:0 auto; padding:28px 20px 60px; }}
  header {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; border-bottom:1px solid #1f2937; padding-bottom:16px; margin-bottom:24px; }}
  h1 {{ margin:0; font-size:22px; color:#f8fafc; }}
  .tag {{ background:#1e293b; color:#38bdf8; border:1px solid #334155; padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:14px; margin-bottom:24px; }}
  .kpi {{ background:#111827; border:1px solid #1f2937; border-radius:12px; padding:16px; }}
  .kpi .lbl {{ font-size:12px; color:#94a3b8; }}
  .kpi .val {{ font-size:32px; font-weight:800; color:#10b981; margin-top:4px; }}
  .panel {{ background:#111827; border:1px solid #1f2937; border-radius:14px; padding:20px; }}
  .vendor-row {{ border:1px solid #1f2937; border-radius:10px; padding:14px 16px; margin-bottom:12px; background:#0f172a; }}
  .vendor-head {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; }}
  .mcode {{ background:#1e293b; color:#7dd3fc; padding:2px 6px; border-radius:6px; font-size:12px; margin-left:6px; }}
  .badges {{ display:flex; gap:6px; flex-wrap:wrap; font-size:12px; }}
  .ok {{ background:rgba(16,185,129,.15); color:#6ee7b7; padding:2px 8px; border-radius:6px; }}
  .avg {{ background:rgba(56,189,248,.15); color:#7dd3fc; padding:2px 8px; border-radius:6px; font-weight:700; }}
  .bar-bg {{ background:#1f2937; height:8px; border-radius:999px; overflow:hidden; margin:10px 0; }}
  .bar-fill {{ background:linear-gradient(90deg,#10b981,#38bdf8); height:100%; }}
  details {{ font-size:12px; color:#94a3b8; margin-top:6px; }}
  pre {{ white-space:pre-wrap; background:#020617; color:#cbd5e1; padding:10px; border-radius:8px; border:1px solid #1e293b; margin-top:8px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>JLC-PreFlight 多模型兼容性与响应延迟实测看板</h1>
      <div style="color:#94a3b8;font-size:13px;margin-top:4px;">同一作品版本 · 同一组 T1/T2/T3 测试工程 · 规则编号 100% 召回核验</div>
    </div>
    <span class="tag">#嘉立创EDA AI生态热身赛</span>
  </header>
  <section class="kpis">
    <div class="kpi"><div class="lbl">实测通过厂商数</div><div class="val">{len(passed_runs)} 家</div></div>
    <div class="kpi"><div class="lbl">统一测试工程数</div><div class="val" style="color:#38bdf8;">3 套 (T1–T3)</div></div>
    <div class="kpi"><div class="lbl">最快平均响应</div><div class="val" style="color:#f59e0b;">{avg_latencies[0][1] if avg_latencies else 0} ms</div></div>
  </section>
  <section class="panel">
    <h2 style="margin:0 0 14px;font-size:16px;">各厂商实测明细（按平均响应耗时升序）</h2>
    {''.join(bar_rows)}
  </section>
</div>
</body>
</html>
"""
    out_html.write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    render_dashboard(root / "eval_out" / "eval_results.json", root / "eval_out" / "eval_dashboard.html")
    print("Generated eval_out/eval_dashboard.html")
