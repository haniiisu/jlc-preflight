"""Multi-vendor AI Agent deep review engine (zero third-party dependencies)."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any

from .reviewer import ReviewReport

VENDOR_PRESETS: dict[str, dict[str, str]] = {
    "google": {
        "vendor": "Google",
        "model": "gemini-3-flash-preview",
        "protocol": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "api_key_env": "GEMINI_API_KEY",
    },
    "deepseek": {
        "vendor": "DeepSeek",
        "model": "deepseek-chat",
        "protocol": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
    },
    "qwen": {
        "vendor": "阿里云通义千问",
        "model": "qwen-plus",
        "protocol": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key_env": "DASHSCOPE_API_KEY",
    },
    "zhipu": {
        "vendor": "智谱 AI",
        "model": "glm-4-plus",
        "protocol": "openai",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "api_key_env": "ZHIPU_API_KEY",
    },
    "kimi": {
        "vendor": "月之暗面",
        "model": "kimi-k3",
        "protocol": "openai",
        "base_url": "https://api.moonshot.cn/v1",
        "api_key_env": "MOONSHOT_API_KEY",
    },
    "doubao": {
        "vendor": "字节跳动豆包",
        "model": "doubao-seed-2-2-turbo-261215",
        "protocol": "openai_responses",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "api_key_env": "ARK_API_KEY",
    },
    "qianfan": {
        "vendor": "百度千帆",
        "model": "ernie-5.5-flash-preview",
        "protocol": "openai",
        "base_url": "https://qianfan.baidubce.com/v2",
        "api_key_env": "QIANFAN_API_KEY",
    },
    "hunyuan": {
        "vendor": "腾讯混元",
        "model": "hunyuan-turbos-latest",
        "protocol": "openai",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "api_key_env": "HUNYUAN_API_KEY",
    },
}

AGENT_SYSTEM_PROMPT = (
    "你是 JLC-PreFlight 资深硬件审板与嘉立创工艺 AI Agent。"
    "你会收到一份由确定性 `.eprj3` 网表拓扑引擎、嘉立创叠层阻抗计算器与 BOM 核算器生成的 JSON 预检报告。"
    "请严禁编造不存在的位号或参数，基于输入数据输出：\n"
    "1. 一句话投板风险结论（可投板 / 需整改 / 禁止投板）；\n"
    "2. 按 P0 -> P1 -> P2 排序的电路级根因分析与分步改版动作（引用确切规则号、位号与推荐立创基础库料号）；\n"
    "3. 针对该板子的嘉立创 Layout / 叠层阻抗 / SMT 降本专项建议。"
)


def load_dotenv(dotenv_path: Path | None = None) -> None:
    """Load local `.env` without overwriting already-exported env vars."""
    candidates = [dotenv_path] if dotenv_path else [Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"]
    for p in candidates:
        if p and p.exists():
            for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and k not in os.environ:
                    os.environ[k] = v
            return


def run_ai_review(
    report: ReviewReport,
    *,
    vendor_key: str = "deepseek",
    model_override: str | None = None,
    timeout_s: float = 90.0,
) -> dict[str, Any]:
    """Run deep semantic hardware review on a deterministic ReviewReport via selected vendor."""
    load_dotenv()
    vk = vendor_key.strip().lower()
    if vk not in VENDOR_PRESETS:
        raise ValueError(f"不支持的厂商 '{vendor_key}'，可选：{', '.join(VENDOR_PRESETS)}")

    cfg = VENDOR_PRESETS[vk]
    api_key = os.environ.get(cfg["api_key_env"], "").strip()
    if not api_key:
        raise RuntimeError(
            f"未配置 {cfg['vendor']} 的环境变量 `{cfg['api_key_env']}`，请在 `.env` 或系统环境变量中设置。"
        )

    model = model_override or cfg["model"]
    user_prompt = (
        f"请对以下嘉立创 EDA 工程 `{report.project_name}` 的确定性预检 JSON 做深度审板与改版指导：\n\n"
        + json.dumps(report.to_dict(), ensure_ascii=False)
    )

    if cfg["protocol"] == "openai_responses":
        url = cfg["base_url"].rstrip("/") + "/responses"
        payload = {"model": model, "instructions": AGENT_SYSTEM_PROMPT, "input": user_prompt}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = body.get("output_text") or ""
        if not text:
            parts = []
            for item in body.get("output") or []:
                for c in item.get("content") or []:
                    if isinstance(c, dict) and isinstance(c.get("text"), str):
                        parts.append(c["text"])
            text = "\n".join(parts)
    else:
        url = cfg["base_url"].rstrip("/") + "/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = str(body["choices"][0]["message"]["content"])

    return {
        "vendor": cfg["vendor"],
        "model": model,
        "analysis": text.strip(),
    }
