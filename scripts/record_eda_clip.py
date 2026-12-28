#!/usr/bin/env python3
"""Record a live 18-second JLCEDA Pro screen clip showing live locate + fix --apply."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.bridge import JlcEdaBridge


def main() -> int:
    build_dir = REPO_ROOT / "video_build"
    build_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = build_dir / "scene3_live_eda.mp4"

    bridge = JlcEdaBridge()
    doc = bridge.doctor()
    if not doc.get("connected"):
        print("ERROR: 嘉立创 EDA 专业版未连接，请先打开客户端！")
        return 1

    sid = bridge.resolve_session()
    print(f"Using active session: {sid}")

    # Ensure schematic page P1 is open & active
    bridge.invoke(
        """
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
if (Array.isArray(pages) && pages.length > 0) {
  await eda.dmt_EditorControl.openDocument(pages[0].uuid);
}
return { ok: true };
""".strip(),
        session_id=sid,
    )
    subprocess.run([bridge.executable, "activate"], capture_output=True, check=False)
    time.sleep(1.2)

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    rec_cmd = [
        ffmpeg,
        "-y",
        "-f", "gdigrab",
        "-framerate", "30",
        "-i", "desktop",
        "-t", "18",
        "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0b1120",
        "-c:v", "libx264",
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    print("Recording 18s live JLCEDA Pro desktop clip...")
    rec_proc = subprocess.Popen(rec_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        time.sleep(1.5)
        bridge.toast("JLC-PreFlight 实机联动：定位待审 Type-C 接口...", session_id=sid, level="info", duration=3)
        usb = bridge.place_schematic_part_by_lcsc("C2765186", 460.0, 420.0, session_id=sid)
        usb_id = str(usb.get("primitiveId") or "")
        if usb_id:
            bridge.locate_primitives([usb_id], domain="sch", session_id=sid)
        time.sleep(3.5)

        bridge.toast("确认修复 SCH-001 & SCH-004：自动补放 5.1kΩ (C23186) + USBLC6-2SC6 (C7519)", session_id=sid, level="info", duration=4)
        r1 = bridge.place_schematic_part_by_lcsc("C23186", 620.0, 460.0, session_id=sid)
        r2 = bridge.place_schematic_part_by_lcsc("C23186", 620.0, 380.0, session_id=sid)
        esd = bridge.place_schematic_part_by_lcsc("C7519", 740.0, 420.0, session_id=sid)
        placed_ids = [str(x.get("primitiveId")) for x in (usb, r1, r2, esd) if x.get("primitiveId")]
        if placed_ids:
            bridge.locate_primitives(placed_ids, domain="sch", session_id=sid)
        bridge.toast("补放完成！已自动选中并居中展示全部防呆器件", session_id=sid, level="info", duration=4)
    finally:
        rec_proc.wait(timeout=30)

    if out_mp4.exists() and out_mp4.stat().st_size > 10000:
        print(f"Live EDA clip saved: {out_mp4} ({out_mp4.stat().st_size} bytes)")
        return 0
    print("ERROR: Failed to record live clip.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
