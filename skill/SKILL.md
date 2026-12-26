---
name: jlc-preflight
description: 嘉立创 EDA 专业版打板前「原理图防呆 + PCB/SMT 降本」双阶段 AI 审板与辅助修复助手。
---

# JLC-PreFlight Agent Skill

当用户要求对嘉立创 EDA 专业版工程（`.eprj3` 目录或当前已打开的编辑器会话）执行打板前终审、原理图防呆检查、PCB/DFM 审查或 SMT 降本优化时，按以下标准流程执行。

## 前置检查

1. 确认本地已安装嘉立创 EDA 专业版桌面客户端（v4.1.70+）。
2. 在 Windows PowerShell 中调用 `lceda-pro` 时，**务必通过管道捕获输出**（如 `lceda-pro doctor | Out-String`），避免空输出。
3. 所有命令行操作先检查返回 JSON 的顶层 `ok` 字段。

## 标准工作流（双阶段审板闭环）

### Stage 1：工程静态解析（零幻觉基线）
- 运行 `python -m jlc_preflight.cli inspect <eprj3_dir>`，提取：
  - 工程元数据与文档清单（`SCH_PAGE` / `PCB` / `DEVICE` / `FOOTPRINT`）
  - 器件清单、位号、封装与 LCSC 编号（`Cxxxx`）
  - 网络连接关系与走线/过孔几何特征

### Stage 2：双阶段审查
1. **原理图防呆审查**：对照 `rules/schematic_rules.yaml` 核验接口保护、上拉/下拉、去耦电容与供电防呆。
2. **PCB 与嘉立创 DFM/SMT 审查**：对照 `rules/pcb_dfm_rules.yaml` 核验载流线宽/过孔、丝印冲突、嘉立创标准叠层阻抗及基础库 BOM 降本机会。

### Stage 3：EDA 联动定位与确认式修复
1. 输出结构化终审报告（按 `CRITICAL` / `WARNING` / `OPTIMIZE` 分级，附精确位号与整改建议）。
2. 如用户希望查看某个问题，通过 `lceda-pro invoke` 在编辑器中高亮并缩放至目标图元。
3. **修复必须经用户明确确认**；修改 `.eprj3` 源文件后，务必先运行 `lceda-pro format validate` 校验格式，再复检确认告警消除。
