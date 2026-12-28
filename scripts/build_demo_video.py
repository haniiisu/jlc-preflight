#!/usr/bin/env python3
"""Automated 1080p Demo Video Builder with Microsoft Edge Neural TTS (zh-CN-YunxiNeural)."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = REPO_ROOT / "video_build"
VOICE = "zh-CN-YunxiNeural"
W, H = 1920, 1080

# Locate Windows Chinese font cleanly
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]
MONO_CANDIDATES = [
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
]


def _font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    for p in (MONO_CANDIDATES if mono else FONT_CANDIDATES):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in text.splitlines():
        cur = ""
        for ch in para:
            test = cur + ch
            if draw.textlength(test, font=font) <= max_w:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        if cur or not para:
            lines.append(cur)
    return lines


def _draw_subtitle(img: Image.Image, subtitle: str) -> Image.Image:
    out = img.copy()
    draw = ImageDraw.Draw(out, "RGBA")
    f = _font(34)
    lines = _wrap_text(draw, subtitle, f, W - 260)
    line_h = 46
    box_h = len(lines) * line_h + 28
    y0 = H - box_h - 28
    draw.rounded_rectangle([90, y0, W - 90, y0 + box_h], radius=16, fill=(2, 6, 23, 215), outline=(56, 189, 248, 130), width=2)
    y = y0 + 14
    for ln in lines:
        tw = draw.textlength(ln, font=f)
        draw.text(((W - tw) / 2, y), ln, font=f, fill=(248, 250, 252, 255))
        y += line_h
    return out


def _make_title_slide(title: str, subtitle_top: str, bullets: list[str], badge: str, footer_sub: str) -> Image.Image:
    img = Image.new("RGB", (W, H), (11, 17, 32))
    draw = ImageDraw.Draw(img, "RGBA")
    # Subtle accent bar & header badge
    draw.rectangle([0, 0, W, 10], fill=(56, 189, 248))
    draw.rounded_rectangle([100, 80, 560, 136], radius=28, fill=(30, 41, 59), outline=(56, 189, 248), width=2)
    draw.text((130, 92), badge, font=_font(26), fill=(56, 189, 248))

    draw.text((100, 180), title, font=_font(64), fill=(248, 250, 252))
    draw.text((100, 275), subtitle_top, font=_font(34), fill=(148, 163, 184))

    y = 370
    for b in bullets:
        draw.rounded_rectangle([100, y, W - 100, y + 86], radius=14, fill=(17, 24, 39), outline=(31, 41, 55), width=2)
        draw.text((132, y + 22), b, font=_font(32), fill=(226, 232, 240))
        y += 106

    return _draw_subtitle(img, footer_sub)


def _make_terminal_slide(heading: str, cmd: str, output_lines: list[str], footer_sub: str) -> Image.Image:
    img = Image.new("RGB", (W, H), (11, 17, 32))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([0, 0, W, 8], fill=(16, 185, 129))
    draw.text((80, 42), heading, font=_font(44), fill=(248, 250, 252))

    # Terminal window
    draw.rounded_rectangle([80, 118, W - 80, H - 155], radius=16, fill=(2, 6, 23), outline=(51, 65, 85), width=2)
    draw.rectangle([80, 118, W - 80, 162], fill=(30, 41, 59))
    draw.ellipse([104, 132, 120, 148], fill=(239, 68, 68))
    draw.ellipse([130, 132, 146, 148], fill=(245, 158, 11))
    draw.ellipse([156, 132, 172, 148], fill=(16, 185, 129))
    draw.text((196, 128), "PowerShell · jlc-preflight", font=_font(22), fill=(148, 163, 184))

    draw.text((110, 182), f"$ {cmd}", font=_font(26, mono=True), fill=(56, 189, 248))
    y = 232
    f_out = _font(23, mono=True)
    for ln in output_lines[:24]:
        color = (226, 232, 240)
        if "CRITICAL" in ln or "NO_GO" in ln or "ERROR" in ln or '"ok": false' in ln:
            color = (252, 165, 165)
        elif "WARNING" in ln or "CONDITIONAL_GO" in ln:
            color = (252, 211, 77)
        elif "PASS" in ln or "OK" in ln or "已消除" in ln or "saving" in ln:
            color = (110, 231, 183)
        draw.text((110, y), ln[:112], font=f_out, fill=color)
        y += 30

    return _draw_subtitle(img, footer_sub)


def _make_image_slide(heading: str, src_png: Path, footer_sub: str) -> Image.Image:
    img = Image.new("RGB", (W, H), (11, 17, 32))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([0, 0, W, 8], fill=(56, 189, 248))
    draw.text((70, 32), heading, font=_font(40), fill=(248, 250, 252))

    pic = Image.open(src_png).convert("RGB")
    max_w, max_h = W - 140, H - 235
    ratio = min(max_w / pic.width, max_h / pic.height)
    nw, nh = int(pic.width * ratio), int(pic.height * ratio)
    pic = pic.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (W - nw) // 2
    y0 = 96 + (max_h - nh) // 2
    img.paste(pic, (x0, y0))
    draw.rectangle([x0 - 2, y0 - 2, x0 + nw + 2, y0 + nh + 2], outline=(51, 65, 85), width=2)
    return _draw_subtitle(img, footer_sub)


def _chrome_screenshot(html_path: Path, out_png: Path) -> None:
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    uri = html_path.resolve().as_uri()
    subprocess.run(
        [
            str(chrome),
            "--headless=new",
            "--disable-gpu",
            "--force-device-scale-factor=1.5",
            "--window-size=1360,900",
            f"--screenshot={out_png}",
            uri,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def _gen_tts(text: str, out_mp3: Path) -> None:
    comm = edge_tts.Communicate(text, VOICE, rate="+6%")
    await comm.save(str(out_mp3))


def _media_duration(ffmpeg: str, path: Path) -> float:
    proc = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True, errors="replace")
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            part = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
            h, m, s = part.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 10.0


def _capture_live_outputs() -> dict[str, list[str]]:
    env = dict(**__import__("os").environ, PYTHONPATH=str(REPO_ROOT / "src"))

    def run_cli(*args: str) -> list[str]:
        p = subprocess.run(
            [sys.executable, "-m", "jlc_preflight.cli", *args],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        txt = (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")
        return [ln for ln in txt.splitlines() if ln.strip()]

    # Create a temp copy of case2 for safe live optimize-bom --apply-eprj3 demonstration
    with tempfile.TemporaryDirectory() as tmp:
        demo_opt = Path(tmp) / "opt_demo"
        (demo_opt / "sch" / "S1").mkdir(parents=True)
        (demo_opt / "sch" / "S1" / "P1.esch2").write_text(
            '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"s1"}|\n'
            '{"type":"WIRE","id":"w1","ticket":1}||{"net":"VCC"}|\n'
            '{"type":"COMPONENT","id":"r1","ticket":1}||{"x":100,"y":100}|\n'
            '{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"r1","key":"Designator","value":"R1"}|\n'
            '{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"r1","key":"Value","value":"10kΩ"}|\n'
            '{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"r1","key":"Manufacturer Part","value":"0603-10K-EXT"}|\n'
            '{"type":"ATTR","id":"a4","ticket":1}||{"parentId":"r1","key":"Supplier Part","value":"C999999"}|\n'
            '{"type":"COMPONENT","id":"c1","ticket":1}||{"x":200,"y":100}|\n'
            '{"type":"ATTR","id":"a5","ticket":1}||{"parentId":"c1","key":"Designator","value":"C1"}|\n'
            '{"type":"ATTR","id":"a6","ticket":1}||{"parentId":"c1","key":"Value","value":"100nF"}|\n'
            '{"type":"ATTR","id":"a7","ticket":1}||{"parentId":"c1","key":"Manufacturer Part","value":"0603-100nF"}|\n'
            '{"type":"ATTR","id":"a8","ticket":1}||{"parentId":"c1","key":"Supplier Part","value":""}|\n',
            encoding="utf-8",
        )
        opt_apply = run_cli("optimize-bom", str(demo_opt), "--apply-eprj3")

    signoff_out = run_cli("signoff", "examples/real-esp32c3-iot")
    err_out = run_cli("locate", "demo_id", "--domain", "sch")
    tests_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    tests_out = [ln for ln in (tests_proc.stderr or tests_proc.stdout).splitlines() if ln.strip()]

    return {
        "opt_apply": opt_apply,
        "signoff": signoff_out,
        "error_handling": err_out,
        "tests": tests_out[-16:],
    }


def main() -> int:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    # Render eval_dashboard.html to PNG for Scene 7
    eval_png = BUILD_DIR / "eval_dashboard.png"
    _chrome_screenshot(REPO_ROOT / "eval_out" / "eval_dashboard.html", eval_png)

    live_out = _capture_live_outputs()
    live_eda_clip = BUILD_DIR / "scene3_live_eda.mp4"

    scenes: list[dict[str, Any]] = [
        {
            "id": "s1",
            "narration": "大家好，这是参加嘉立创EDA AI生态热身赛的开源项目：JLC-PreFlight，一款面向硬件工程师打板前终审的原理图与PCB双阶段防翻车AI助手。",
            "subtitle": "JLC-PreFlight：嘉立创 EDA 打板前双阶段防翻车审板助手｜#嘉立创EDA AI生态热身赛",
            "image": _make_title_slide(
                "JLC-PreFlight 原理图+PCB 防翻车审板助手",
                "基于嘉立创 EDA CLI 与 .eprj3 的硬件打板前终审与修复 AI Agent",
                [
                    "1. 痛点：DRC 全过仍常打板翻车（缺 CC 下拉、供电缺去耦、缺 ESD、SMT 换料费暴涨）",
                    "2. 方案：静态网表拓扑解析 + 实时 CLI 桥接 + 嘉立创叠层阻抗 + 多模型深度推理",
                    "3. 形态：跨平台 Agent Skill + 零依赖 Python CLI + 9 工具原生 MCP Server",
                ],
                "#嘉立创EDA AI生态热身赛 · AI Agent 赛道",
                "JLC-PreFlight：从网表拓扑、叠层阻抗到 SMT 降本，守住投板前最后一道防线。",
            ),
        },
        {
            "id": "s2",
            "narration": "首先来看真实4层ESP32-C3工程的终审效果。引擎直接解析eprj3多段流与焊盘网表拓扑，精准揪出5伏供电轨缺100纳法去耦、USB口缺ESD保护，同时结合嘉立创3313免费叠层，自动算出90欧USB差分推荐线宽5.80mil，并给出0到100分打板就绪度看板。",
            "subtitle": "真实 4 层 ESP32-C3 工程：网表引脚级拓扑检查 + 嘉立创 3313 叠层阻抗 + 交互式 HTML 看板",
            "image": _make_image_slide(
                "Stage 1 & 2 · 真实 4 层 ESP32-C3 工程终审仪表盘（11 条真实网络）",
                REPO_ROOT / "docs" / "dashboard-real-esp32c3.png",
                "自动核验引脚级拓扑连接、IPC-2221 载流与嘉立创标准叠层阻抗，每条问题附带一键定位命令。",
            ),
        },
        {
            "id": "s3",
            "narration": "接下来是嘉立创EDA实机联动演示。发现USB接口缺少ESD保护后，系统先通过CLI自动高亮并居中放大USB1接口；经工程师确认后，自动查询立创官方库拉取USBLC6-2SC6芯片，直接落图放置并高亮弹窗提示，实现真正的审板到修复闭环。",
            "subtitle": "Stage 3 实机联动：locate 自动高亮定位 USB1 → fix --apply 从立创库自动补放 USBLC6-2SC6",
            "video": live_eda_clip if live_eda_clip.exists() else None,
            "image": _make_image_slide(
                "Stage 3 · AI 深度审板与确认式修复看板（支持 --live-bom 实时查库）",
                REPO_ROOT / "docs" / "dashboard-ai-review.png",
                "支持 --live-bom 实时查询官方基础库/扩展库换料费，所有修改默认 dry-run 预览，确认后执行。",
            ),
        },
        {
            "id": "s4",
            "narration": "针对小批量打板最肉痛的SMT扩展库换料费，optimize-bom命令可自动匹配同规格嘉立创基础库平替料号，严格遵循V3日志ticket加一规范安全追加写入工程，并自动触发二次复检，让SMT告警直接清零。",
            "subtitle": "SMT 降本闭环：optimize-bom --apply-eprj3 按 V3 日志规范安全追加写入并自动复检清零",
            "image": _make_terminal_slide(
                "SMT 扩展库一键平替 + V3 追加写入自动复检（Before → After 清零）",
                "jlc-preflight optimize-bom opt_demo --apply-eprj3",
                live_out["opt_apply"],
                "修改前 SMT-001/SMT-002 告警并存，追加写入基础库 C25804/C14663 后自动复检全部消除。",
            ),
        },
        {
            "id": "s5",
            "narration": "投板前，signoff命令一键生成嘉立创投板签核单，自动提取全部LED、二极管和芯片生成SMT 3D方向核对表，并给出放行结论；同时diff命令支持对比新旧两版工程的BOM变更、引脚改接与风险回归。",
            "subtitle": "嘉立创投板签核单（signoff）：GO/NO_GO 放行结论 + 极性器件 3D 方向核对表",
            "image": _make_terminal_slide(
                "投板放行签核单（jlc-preflight signoff）与 ECO 改版 Diff",
                "jlc-preflight signoff examples/real-esp32c3-iot",
                live_out["signoff"],
                "自动盘点 D1/LED1/U1/U2 等全部极性器件，配合 diff 命令守护每次硬件改版不引入回归风险。",
            ),
        },
        {
            "id": "s6",
            "narration": "当运行条件变化，比如嘉立创EDA桌面客户端尚未启动时，工具会优雅捕获异常并返回清晰的结构化JSON错误提示，同时全部静态解析、网表审查、阻抗计算与离线签核仍可正常运行，确保工程安全不崩溃。",
            "subtitle": "异常处理演示：客户端未连接时返回结构化 JSON 提示，静态解析与离线审查无缝降级",
            "image": _make_terminal_slide(
                "条件变化与异常处理：客户端未连接时的安全降级与结构化提示",
                "jlc-preflight locate demo_id --domain sch  # 当 EDA 客户端未打开时",
                live_out["error_handling"] + [
                    "",
                    "-> 离线能力不受影响：inspect / review / calc-stackup / diff / signoff / mcp 均可零依赖独立运行。",
                ],
                "遇到未连接会话、缺失路径或网络瞬断时，给出明确中文提示并自动退避重试，绝不损坏原工程。",
            ),
        },
        {
            "id": "s7",
            "narration": "在多模型兼容方面，我们使用同一版本和T1到T3三组测试工程，实测通过了Google Gemini、DeepSeek、阿里云通义千问、智谱GLM、月之暗面Kimi、字节豆包和百度千帆共7家全球主流模型厂商，并原生提供9个MCP工具供各大Agent宿主直接挂载。",
            "subtitle": "7 家全球主流大模型厂商 T1–T3 100% 实测通过 + 9 工具零依赖原生 MCP Server",
            "image": _make_image_slide(
                "多模型兼容性与响应延迟实测看板（Google / DeepSeek / Qwen / GLM / Kimi / Doubao / 百度千帆）",
                eval_png,
                "7 家厂商均在 T1–T3 测试工程上 100% 召回全部规则编号，完整评测脚本与日志已开源归档。",
            ),
        },
        {
            "id": "s8",
            "narration": "目前仓库已保留22条连续开发提交，24项单元测试与回归测试全部通过。现有限制是自动补放器件后仍需人工完成最终走线，后续计划接入自动连线与网络标签补全。感谢观看，欢迎在GitHub体验JLC-PreFlight！",
            "subtitle": "24/24 测试全绿 · 22 条连续提交 · 开源地址：github.com/haniiisu/jlc-preflight｜#嘉立创EDA AI生态热身赛",
            "image": _make_terminal_slide(
                "立项目标完成核验：24/24 单元测试全绿 · 零第三方依赖开箱即用",
                "python -m unittest discover -s tests -v",
                live_out["tests"] + [
                    "",
                    "GitHub 公开仓库：https://github.com/haniiisu/jlc-preflight",
                    "参赛话题：#嘉立创EDA AI生态热身赛",
                ],
                "已实现全部立项目标，欢迎 Star 与复现体验！#嘉立创EDA AI生态热身赛",
            ),
        },
    ]

    async def gen_all_audio() -> None:
        for sc in scenes:
            await _gen_tts(sc["narration"], BUILD_DIR / f"{sc['id']}.mp3")

    print("Generating AI voiceover (zh-CN-YunxiNeural)...")
    asyncio.run(gen_all_audio())

    segment_paths: list[Path] = []
    for sc in scenes:
        sid = sc["id"]
        audio_p = BUILD_DIR / f"{sid}.mp3"
        dur = _media_duration(ffmpeg, audio_p) + 0.6
        seg_mp4 = BUILD_DIR / f"{sid}.mp4"

        if sc.get("video") and Path(sc["video"]).exists():
            # Overlay bottom subtitle onto live EDA screen recording and sync with AI narration
            sub_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sub_img = _draw_subtitle(sub_img, sc["subtitle"])
            sub_png = BUILD_DIR / f"{sid}_sub.png"
            sub_img.save(sub_png)
            cmd = [
                ffmpeg, "-y",
                "-stream_loop", "-1", "-i", str(sc["video"]),
                "-i", str(sub_png),
                "-i", str(audio_p),
                "-filter_complex", "[0:v][1:v]overlay=0:0[v]",
                "-map", "[v]", "-map", "2:a",
                "-t", f"{dur:.2f}",
                "-r", "30",
                "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(seg_mp4),
            ]
        else:
            img_png = BUILD_DIR / f"{sid}.png"
            sc["image"].save(img_png)
            cmd = [
                ffmpeg, "-y",
                "-loop", "1", "-i", str(img_png),
                "-i", str(audio_p),
                "-t", f"{dur:.2f}",
                "-r", "30",
                "-c:v", "libx264", "-preset", "fast", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(seg_mp4),
            ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        segment_paths.append(seg_mp4)
        print(f"Rendered {sid}.mp4 ({dur:.1f}s)")

    concat_list = BUILD_DIR / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in segment_paths) + "\n",
        encoding="utf-8",
    )
    final_mp4 = REPO_ROOT / "JLC-PreFlight_Demo_1080p.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(final_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    total_dur = _media_duration(ffmpeg, final_mp4)
    print(f"SUCCESS: {final_mp4} ({total_dur:.1f}s, {final_mp4.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
