"""Python bridge wrapper around the JLCEDA Pro CLI (`lceda-pro` / `easyeda-pro`)."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any


class BridgeError(RuntimeError):
    """Raised when the JLCEDA Pro CLI returns an error or cannot be reached."""


@dataclass
class SessionInfo:
    session_id: str
    status: str
    origin: str
    title: str
    path: str | None = None
    headless: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SessionInfo":
        return cls(
            session_id=str(data.get("sessionId", "")),
            status=str(data.get("status", "")),
            origin=str(data.get("origin", "")),
            title=str(data.get("title", "")),
            path=data.get("path"),
            headless=bool(data.get("headless", False)),
        )


class JlcEdaBridge:
    """Thin, reliable client for invoking JLCEDA Pro CLI commands and editor APIs."""

    def __init__(self, executable: str | None = None) -> None:
        self.executable = executable or self._find_executable()

    @staticmethod
    def _find_executable() -> str:
        for name in ("lceda-pro", "easyeda-pro"):
            found = shutil.which(name)
            if found:
                return found
        raise BridgeError(
            "未在 PATH 中找到 lceda-pro 或 easyeda-pro，请确认已安装嘉立创 EDA 专业版 v4.1.70+。"
        )

    def _run_json(
        self,
        args: list[str],
        *,
        stdin_text: str | None = None,
        timeout_s: float = 65.0,
    ) -> dict[str, Any]:
        cmd = [self.executable, *args]
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            err = (proc.stderr or "").strip()
            raise BridgeError(
                f"CLI 无输出 (exit={proc.returncode}): {err or 'empty stdout'}"
            )

        # CLI may emit multiple lines; parse the last JSON object line or full payload.
        envelope: dict[str, Any] | None = None
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                envelope = parsed
        except json.JSONDecodeError:
            for line in reversed(raw.splitlines()):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    try:
                        parsed = json.loads(line)
                        if isinstance(parsed, dict):
                            envelope = parsed
                            break
                    except json.JSONDecodeError:
                        continue

        if envelope is None:
            raise BridgeError(f"无法解析 CLI JSON 输出: {raw[:300]}")

        if not envelope.get("ok", False):
            err_obj = envelope.get("error") or envelope
            raise BridgeError(f"CLI 调用失败: {json.dumps(err_obj, ensure_ascii=False)}")

        return envelope

    def doctor(self) -> dict[str, Any]:
        """Probe the local JLCEDA Pro bridge endpoint."""
        return self._run_json(["doctor"]).get("value", {})

    def list_sessions(self) -> list[SessionInfo]:
        """List all editor sessions known to the local bridge."""
        items = self._run_json(["session", "list"]).get("value") or []
        return [SessionInfo.from_dict(item) for item in items]

    def resolve_session(self, session_id: str | None = None) -> str:
        """Return the given session_id or auto-select the first alive session."""
        if session_id:
            return session_id
        sessions = [s for s in self.list_sessions() if s.status == "alive"]
        if not sessions:
            raise BridgeError(
                "当前没有活跃的嘉立创 EDA 会话，请先在桌面客户端打开一个工程。"
            )
        return sessions[0].session_id

    def invoke(
        self,
        code: str,
        *,
        session_id: str | None = None,
        args: dict[str, Any] | None = None,
        ext_uuid: str = "eda",
        timeout_ms: int = 60000,
    ) -> Any:
        """Execute an async JS snippet inside the target editor session."""
        sid = self.resolve_session(session_id)
        cli_args = [
            "invoke",
            "--session",
            sid,
            "--ext-uuid",
            ext_uuid,
            "--timeout",
            str(timeout_ms),
        ]
        if args is not None:
            cli_args.extend(["--args", json.dumps(args, ensure_ascii=False)])

        # Use stdin via `--code-file -` for longer snippets to avoid Windows cmd-line limits.
        stdin_text: str | None = None
        if len(code) > 2000 or "\n" in code:
            cli_args.extend(["--code-file", "-"])
            stdin_text = code
        else:
            cli_args.extend(["--code", code])

        env = self._run_json(
            cli_args,
            stdin_text=stdin_text,
            timeout_s=max(10.0, timeout_ms / 1000.0 + 5.0),
        )
        return env.get("value")

    def toast(
        self,
        message: str,
        *,
        session_id: str | None = None,
        level: str = "info",
        duration: int = 3,
    ) -> Any:
        """Show a non-intrusive toast message inside the running editor."""
        code = (
            "const { message, level, duration } = __CLI__.args;"
            "eda.sys_Message.showToastMessage(message, level, duration);"
            "return { shown: true };"
        )
        return self.invoke(
            code,
            session_id=session_id,
            args={"message": message, "level": level, "duration": duration},
        )

    def get_current_project_info(self, *, session_id: str | None = None) -> dict[str, Any]:
        """Return structured metadata for the currently active project."""
        code = "return await eda.dmt_Project.getCurrentProjectInfo();"
        result = self.invoke(code, session_id=session_id)
        return result if isinstance(result, dict) else {}

    def get_schematic_components(
        self,
        *,
        session_id: str | None = None,
        all_pages: bool = True,
    ) -> list[dict[str, Any]]:
        """Read schematic part components from currently loaded schematic pages."""
        code = """
const { allPages } = __CLI__.args;
const comps = await eda.sch_PrimitiveComponent.getAll('part', allPages);
return (comps || []).map((c) => ({
  primitiveId: c.getState_PrimitiveId ? c.getState_PrimitiveId() : null,
  designator: c.getState_Designator ? c.getState_Designator() : null,
  name: c.getState_Name ? c.getState_Name() : null,
  manufacturerId: c.getState_ManufacturerId ? c.getState_ManufacturerId() : null,
  supplierId: c.getState_SupplierId ? c.getState_SupplierId() : null,
}));
""".strip()
        result = self.invoke(
            code,
            session_id=session_id,
            args={"allPages": all_pages},
        )
        return result if isinstance(result, list) else []

    def get_schematic_netlist(
        self,
        *,
        session_id: str | None = None,
        fmt: str = "JLCEDA",
    ) -> str:
        """Fetch schematic netlist text (default `JLCEDA` JSON string)."""
        code = (
            "const { fmt } = __CLI__.args;"
            "return await eda.sch_Netlist.getNetlist(fmt);"
        )
        result = self.invoke(code, session_id=session_id, args={"fmt": fmt})
        return str(result or "")

    def locate_primitives(
        self,
        primitive_ids: list[str],
        *,
        domain: str = "sch",
        session_id: str | None = None,
        tab_id: str | None = None,
    ) -> dict[str, Any]:
        """Select primitives in schematic or PCB editor and zoom viewport to them."""
        if domain not in ("sch", "pcb"):
            raise ValueError(f"Unsupported domain: {domain!r} (expected 'sch' or 'pcb')")
        if not primitive_ids:
            raise ValueError("primitive_ids must not be empty")

        code = """
const { primitiveIds, domain, tabId } = __CLI__.args;
const ctrl = domain === 'pcb' ? eda.pcb_SelectControl : eda.sch_SelectControl;
await ctrl.clearSelected();
const selected = await ctrl.doSelectPrimitives(primitiveIds);
const bounds = await eda.dmt_EditorControl.zoomToSelectedPrimitives(tabId || undefined);
return { selected, bounds };
""".strip()
        result = self.invoke(
            code,
            session_id=session_id,
            args={"primitiveIds": primitive_ids, "domain": domain, "tabId": tab_id},
        )
        return result if isinstance(result, dict) else {"result": result}

    def place_schematic_part_by_lcsc(
        self,
        lcsc_part: str,
        x: float,
        y: float,
        *,
        rotation: float = 0,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """Search an exact LCSC part and place it on the active schematic sheet."""
        code = """
const { lcscPart, x, y, rotation } = __CLI__.args;
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
if (Array.isArray(pages) && pages.length > 0) {
  await eda.dmt_EditorControl.openDocument(pages[0].uuid);
}
let device = null;
try {
  const byId = await eda.lib_Device.getByLcscIds(lcscPart);
  if (Array.isArray(byId) && byId.length > 0) {
    device = byId[0];
  } else if (byId && typeof byId === 'object') {
    device = byId.uuid ? byId : Object.values(byId).flat().find((v) => v && v.uuid) || null;
  }
} catch (_) {
  device = null;
}
if (!device) {
  const results = await eda.lib_Device.search(lcscPart, undefined, undefined, 2, 10, 1);
  if (Array.isArray(results) && results.length > 0) {
    device = results.find((r) => String(r.supplierId || '').toUpperCase() === lcscPart.toUpperCase()) || results[0];
  }
}
if (!device) {
  throw new Error('未在立创器件库中找到料号: ' + lcscPart);
}
const comp = await eda.sch_PrimitiveComponent.create(
  device,
  x,
  y,
  undefined,
  rotation,
  false,
  true,
  true
);
if (!comp) {
  throw new Error('在当前原理图页放置器件失败，请确认已打开原理图标签页');
}
return {
  primitiveId: comp.getState_PrimitiveId ? comp.getState_PrimitiveId() : null,
  designator: comp.getState_Designator ? comp.getState_Designator() : null,
  x: comp.getState_X ? comp.getState_X() : x,
  y: comp.getState_Y ? comp.getState_Y() : y,
  lcscPart,
};
""".strip()
        result = self.invoke(
            code,
            session_id=session_id,
            args={"lcscPart": lcsc_part, "x": x, "y": y, "rotation": rotation},
        )
        return result if isinstance(result, dict) else {"result": result}

    def lookup_lcsc_parts(
        self,
        lcsc_ids: list[str],
        *,
        session_id: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Query official JLCPCB Part Class (Basic/Extended) for LCSC IDs via live EDA."""
        cleaned = sorted({c.strip().upper() for c in lcsc_ids if c and c.strip()})
        if not cleaned:
            return {}

        code = """
const { lcscIds } = __CLI__.args;
const out = {};
for (const code of lcscIds) {
  try {
    const res = await eda.lib_Device.getByLcscIds(code);
    let item = null;
    if (Array.isArray(res) && res.length > 0) {
      item = res[0];
    } else if (res && typeof res === 'object') {
      item = res.uuid ? res : Object.values(res).flat().find((v) => v && v.uuid) || null;
    }
    if (item) {
      const prop = item.otherProperty || {};
      out[code] = {
        found: true,
        name: item.name || '',
        manufacturer: prop['Manufacturer'] || '',
        mpn: prop['Manufacturer Part'] || '',
        footprint: prop['Supplier Footprint'] || '',
        partClass: prop['JLCPCB Part Class'] || 'Unknown',
      };
    } else {
      out[code] = { found: false, partClass: 'Unknown' };
    }
  } catch (err) {
    out[code] = { found: false, partClass: 'Error', error: String(err) };
  }
}
return out;
""".strip()
        result = self.invoke(
            code,
            session_id=session_id,
            args={"lcscIds": cleaned},
            timeout_ms=60000,
        )
        return result if isinstance(result, dict) else {}

    def validate_eprj3_file(
        self,
        file_path: str,
        *,
        lenient: bool = False,
        max_problems: int = 20,
    ) -> dict[str, Any]:
        """Run official `lceda-pro format validate` on a single `.esch2`/`.epcb2`/`.epan2` file."""
        args = [
            "format",
            "validate",
            "--file",
            str(file_path).replace("\\", "/"),
            "--max-problems",
            str(max_problems),
        ]
        if lenient:
            args.extend(["--lenient", "true"])
        return self._run_json(args).get("value", {})
