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

### Stage 2：双阶段审查（支持 `--live-bom` 在线精准核算 SMT 换料费）
1. 运行 `python -m jlc_preflight.cli review <eprj3_dir> --live-bom`（离线环境去掉 `--live-bom`）：
   - **原理图防呆**：`SCH-001` Type-C CC 下拉、`SCH-002` I2C 上拉、`SCH-003` 去耦电容、`SCH-004` 接口 ESD、`SCH-005` 未连线、`SCH-006` AMS1117 脉冲负载、`SCH-007` 外部电源防反接；
   - **PCB & 嘉立创 SMT 降本**：`SYNC-001` 原理图↔PCB 一致性、`PCB-001` 线宽/布线、`PCB-002` 过孔工艺下限、`PCB-003` 多层板叠层、`PCB-004` 丝印压焊盘、`SMT-001` 缺失立创编号、`SMT-002` 实时查询 `JLCPCB Part Class` 核算 Basic/Extended 与预估换料费。
2. 如需核验 `.eprj3` 源文件格式合法性，运行 `python -m jlc_preflight.cli validate <eprj3_dir>`。

### Stage 3：EDA 联动定位与确认式修复
1. 输出结构化终审报告（按 `CRITICAL` / `WARNING` / `OPTIMIZE` 分级，附精确位号与整改建议）。
2. 如用户希望查看某个问题，通过 `lceda-pro invoke`（`locate`）在编辑器中高亮并缩放至目标图元。
3. **修复必须经用户明确确认**：
   - 原理图防呆补全：先运行 `fix <eprj3_dir>` 预览清单，确认后追加 `--apply` 自动在编辑器补放器件并居中定位；
   - SMT 基础库降本替换：先运行 `optimize-bom <eprj3_dir>` 预览平替方案与省费估算，确认后追加 `--apply-eprj3` 按 V3 日志 `ticket+1` 安全追加写入 `.esch2` 并自动输出 `Before -> After` 复检对比；
   - 修改 `.eprj3` 源文件后，运行 `validate <eprj3_dir>` 校验格式合法性。
