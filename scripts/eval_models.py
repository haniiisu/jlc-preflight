#!/usr/bin/env python3
"""Multi-model compatibility evaluation harness for JLC-PreFlight.

Runs the exact same 3 reproducible test cases (`examples/case1..3`) across
multiple LLM providers (OpenAI-compatible & Anthropic APIs) with zero
third-party Python dependencies, generating verifiable logs and a Markdown
compatibility matrix for competition submission.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.reviewer import review_eprj3_dir

CASES: list[dict[str, Any]] = [
    {
        "id": "T1",
        "name": "case1-esp32-typec",
        "path": REPO_ROOT / "examples" / "case1-esp32-typec",
        "required_rules": ["SCH-001", "SCH-003", "SCH-004", "SCH-006", "SYNC-001"],
        "forbidden_rules": [],
    },
    {
        "id": "T2",
        "name": "case2-dcdc-power",
        "path": REPO_ROOT / "examples" / "case2-dcdc-power",
        "required_rules": ["SCH-003", "PCB-001", "SMT-001", "SMT-002"],
        "forbidden_rules": ["SCH-001"],
    },
    {
        "id": "T3",
        "name": "case3-4layer-highspeed",
        "path": REPO_ROOT / "examples" / "case3-4layer-highspeed",
        "required_rules": ["PCB-001", "PCB-003", "SCH-004"],
        "forbidden_rules": ["SCH-001"],
    },
]

SYSTEM_PROMPT = (
    "你是 JLC-PreFlight 嘉立创 EDA 审板 Agent。请根据输入的工程预检 JSON 摘要，"
    "按优先级输出简洁的中文终审结论与整改步骤，必须明确引用检出的全部规则编号（如 SCH-001、PCB-003）。"
)


def _load_dotenv(dotenv_path: Path) -> None:
    """Load simple KEY=VALUE lines from a local `.env` file without overwriting existing env vars."""
    if not dotenv_path.exists():
        return
    for raw in dotenv_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def _call_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    user_prompt: str,
    timeout_s: float = 60.0,
) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return str(body["choices"][0]["message"]["content"])


def _call_openai_responses(
    base_url: str,
    api_key: str,
    model: str,
    user_prompt: str,
    timeout_s: float = 60.0,
) -> str:
    url = base_url.rstrip("/") + "/responses"
    payload = {
        "model": model,
        "instructions": SYSTEM_PROMPT,
        "input": user_prompt,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if isinstance(body.get("output_text"), str) and body["output_text"].strip():
        return body["output_text"]
    parts: list[str] = []
    for item in body.get("output") or []:
        if not isinstance(item, dict):
            continue
        for c in item.get("content") or []:
            if isinstance(c, dict) and isinstance(c.get("text"), str):
                parts.append(c["text"])
    return "\n".join(parts)


def _call_anthropic(
    base_url: str,
    api_key: str,
    model: str,
    user_prompt: str,
    timeout_s: float = 60.0,
) -> str:
    url = base_url.rstrip("/") + "/v1/messages"
    payload = {
        "model": model,
        "max_tokens": 1024,
        "temperature": 0.1,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    blocks = body.get("content") or []
    return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")


def run_baseline() -> dict[str, Any]:
    """Run deterministic local rule-engine verification on all 3 cases."""
    results: dict[str, Any] = {}
    for case in CASES:
        report = review_eprj3_dir(case["path"])
        found = sorted({f.rule_id for f in report.findings})
        missing = [r for r in case["required_rules"] if r not in found]
        unexpected = [r for r in case["forbidden_rules"] if r in found]
        results[case["id"]] = {
            "name": case["name"],
            "passed": not missing and not unexpected,
            "found_rules": found,
            "missing_rules": missing,
            "unexpected_rules": unexpected,
            "report_dict": report.to_dict(),
        }
    return results


def evaluate_provider(
    provider: dict[str, Any],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    vendor = provider["vendor"]
    model = provider["model"]
    protocol = provider.get("protocol", "openai")
    base_url = provider["base_url"]
    env_key = provider["api_key_env"]
    api_key = os.environ.get(env_key, "").strip()

    if not api_key:
        return {
            "vendor": vendor,
            "model": model,
            "status": "SKIPPED",
            "reason": f"Missing env var {env_key}",
            "cases": {},
        }

    case_results: dict[str, Any] = {}
    all_ok = True
    for case in CASES:
        cid = case["id"]
        prompt = (
            f"请对工程 `{case['name']}` 的以下预检 JSON 进行终审总结与整改优先级排序：\n\n"
            + json.dumps(baseline[cid]["report_dict"], ensure_ascii=False)
        )
        t0 = time.perf_counter()
        last_err: Exception | None = None
        reply = ""
        for attempt in range(3):
            try:
                if protocol == "anthropic":
                    reply = _call_anthropic(base_url, api_key, model, prompt)
                elif protocol == "openai_responses":
                    reply = _call_openai_responses(base_url, api_key, model, prompt)
                else:
                    reply = _call_openai_compat(base_url, api_key, model, prompt)
                last_err = None
                break
            except (urllib.error.URLError, Exception) as exc:
                last_err = exc
                if attempt < 2:
                    time.sleep(2.0 * (attempt + 1))

        if last_err is not None:
            all_ok = False
            case_results[cid] = {
                "passed": False,
                "error": str(last_err),
            }
            continue

        latency_ms = int((time.perf_counter() - t0) * 1000)
        missing_in_reply = [
            r for r in case["required_rules"] if r not in reply
        ]
        passed = len(missing_in_reply) == 0 and len(reply.strip()) > 40
        if not passed:
            all_ok = False
        case_results[cid] = {
            "passed": passed,
            "latency_ms": latency_ms,
            "missing_rules_in_reply": missing_in_reply,
            "reply_preview": reply[:300],
        }

    return {
        "vendor": vendor,
        "model": model,
        "status": "PASS" if all_ok else "FAIL",
        "cases": case_results,
    }


def render_matrix_md(provider_runs: list[dict[str, Any]]) -> str:
    lines = [
        "# JLC-PreFlight 多模型兼容性实测矩阵",
        "",
        f"- 生成时间（UTC）：`{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}`",
        "- 测试用例：`T1 (case1-esp32-typec)`、`T2 (case2-dcdc-power)`、`T3 (case3-4layer-highspeed)`",
        "",
        "| 厂商 | 模型版本 | T1 | T2 | T3 | 总体结论 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for run in provider_runs:
        c = run.get("cases", {})
        def _mark(cid: str) -> str:
            if run["status"] == "SKIPPED":
                return "⏭️ 未配置密钥"
            return "✅" if c.get(cid, {}).get("passed") else "❌"
        lines.append(
            f"| {run['vendor']} | `{run['model']}` | {_mark('T1')} | {_mark('T2')} | {_mark('T3')} | **{run['status']}** |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="JLC-PreFlight multi-model evaluator")
    parser.add_argument(
        "--config",
        type=Path,
        default=REPO_ROOT / "scripts" / "models.example.json",
        help="Path to provider config JSON",
    )
    parser.add_argument(
        "--offline-baseline",
        action="store_true",
        help="Only verify the 3 deterministic test cases locally without calling remote LLM APIs",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "eval_out",
        help="Directory to save eval_results.json and eval_matrix.md",
    )
    args = parser.parse_args()
    _load_dotenv(REPO_ROOT / ".env")

    baseline = run_baseline()
    baseline_ok = all(item["passed"] for item in baseline.values())
    print("Baseline 3-case check:")
    for cid, item in baseline.items():
        status = "PASS" if item["passed"] else "FAIL"
        print(f"  {cid} ({item['name']}): {status} | rules={item['found_rules']}")

    if args.offline_baseline:
        return 0 if baseline_ok else 1

    providers = json.loads(args.config.read_text(encoding="utf-8"))
    runs = [evaluate_provider(p, baseline) for p in providers]

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "eval_results.json").write_text(
        json.dumps({"baseline": baseline, "providers": runs}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md = render_matrix_md(runs)
    (args.out_dir / "eval_matrix.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    return 0 if baseline_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
