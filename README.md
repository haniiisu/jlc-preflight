# JLC-PreFlight：原理图 + PCB 双阶段防翻车审板助手

> **参赛话题**：`#嘉立创EDA AI生态热身赛`
> **参赛赛道**：AI Agent 赛道（Agent Skill + 轻量 `.eprj3` 解析与校验工具链）

**JLC-PreFlight** 是一款面向嘉立创 EDA 专业版（`lceda-pro` CLI + `.eprj3` 工程格式）的打板前终审（Pre-Flight Review）与辅助修复 AI Agent。将硬件工程师在嘉立创打板/SMT 贴片中高频踩坑的真实经验沉淀为结构化规则库，结合静态解析与编辑器 CLI 实时操控，实现 **「解析 → 双阶段审查 → EDA 高亮定位 → 确认式修复 → 自动复检」** 的工程闭环。

## 核心能力

1. **原理图防呆审查（Stage 1，支持网表引脚级拓扑校验）**
   - 落地 `SCH-001 ~ SCH-007`：Type-C CC1/CC2 独立 5.1kΩ 下拉（网表级）、I2C SDA/SCL 上拉至电源轨（网表级）、IC 供电轨 100nF 去耦（网表级）、对外接口 ESD/TVS、未连线检测、AMS1117 脉冲负载预警、外部电源防反接。
2. **PCB、嘉立创叠层阻抗 & SMT 降本审查（Stage 2）**
   - 落地 `SYNC-001`、`PCB-001 ~ PCB-004`、`SMT-001 ~ SMT-002`，支持 `--live-bom` 实时调用官方 `getByLcscIds` 核算基础库/扩展库换料费；
   - 内置**嘉立创官方免费 4/6 层叠层阻抗与 IPC-2221 载流计算器**（`calc-stackup`），自动识别 USB 90Ω / 以太网 100Ω / RF 50Ω 线宽线距。
3. **EDA 联动定位、确认式修复复检与交互式 HTML 终审看板（Stage 3）**
   - `locate`：在嘉立创 EDA 中一键高亮并居中缩放定位问题器件；
   - `fix`：dry-run 预览 + `--apply` 从立创官方库自动补放防呆器件并定位；
   - `optimize-bom`：dry-run 预览 + `--apply-eprj3` 按 V3 `ticket+1` 追加写入基础库平替料号并自动 `Before -> After` 复检清零；
   - `--format html`：一键输出零依赖**交互式打板终审仪表盘**（0–100 就绪度评分、SMT 成本拆解、严重等级筛选、一键复制定位命令）；
   - `ai-review --vendor deepseek|google|qwen|zhipu|kimi|doubao`：主程序直接内置 6 家全球主流大模型深度电路改版建议，支持嵌入 HTML 仪表盘。

## 环境要求

- **嘉立创 EDA 专业版桌面客户端**：v4.1.70 及以上（已实测 `JLCEDA Pro 4.1.126`）
- **Python**：3.10+（零第三方依赖，纯标准库即可运行全部解析、审查与多模型评测脚本）
- **Agent 宿主**：支持 Google Antigravity、Claude Code、Codex、Trae 或任意 OpenAI/Anthropic 兼容 API

## 安装与快速开始

```powershell
# 1. 克隆仓库并进入目录
git clone https://github.com/haniiisu/jlc-preflight.git
cd jlc-preflight

# 2. 设置模块搜索路径并运行全部单元测试
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v

# 3. 检查本地嘉立创 EDA CLI 桥接状态
python -m jlc_preflight.cli doctor
python -m jlc_preflight.cli sessions
```

> **Windows PowerShell 提示**：直接调用原生 `lceda-pro` 时须加管道（如 `lceda-pro doctor | Out-String`）；通过 `python -m jlc_preflight.cli` 调用已自动处理输出捕获。

## 3 个可复现测试案例（T1–T3）

一键验证全部 3 个测试案例的本地基线：

```powershell
python scripts/eval_models.py --offline-baseline
```

### 案例 T1：`examples/case1-esp32-typec`（ESP32 + Type-C 开发板埋雷版）
- **运行命令**：
  ```powershell
  $env:PYTHONPATH = "src"
  python -m jlc_preflight.cli review examples/case1-esp32-typec
  python -m jlc_preflight.cli fix examples/case1-esp32-typec --rules SCH-001 SCH-004
  ```
- **预期结果**：
  - 检出 `SCH-001`（Type-C 仅有 1 颗 5.1kΩ 电阻）、`SYNC-001`（`U2` 未同步到 PCB）、`SCH-003`、`SCH-004`（缺 USB ESD）、`SCH-006`、`SMT-002`；
  - `fix` dry-run 生成 2 项基础库补放计划：`C23186` × 2、`C7519` × 1（追加 `--apply` 可在打开的 EDA 原理图中实机补放）。

### 案例 T2：`examples/case2-dcdc-power`（高电流 DC-DC 电源模块埋雷版）
- **运行命令**：
  ```powershell
  $env:PYTHONPATH = "src"
  python -m jlc_preflight.cli review examples/case2-dcdc-power
  ```
- **预期结果**：
  - 检出 `PCB-001`（存在 `3.5 mil < 5 mil` 超细走线）、`SMT-001`（电感 `L1` 缺失立创 `Cxxxx` 编号）、`SCH-003`（`U1` 缺少 100nF 去耦电容）、`SMT-002`；
  - 不会误报 `SCH-001`。

### 案例 T3：`examples/case3-4layer-highspeed`（4 层高速接口板埋雷版）
- **运行命令**：
  ```powershell
  $env:PYTHONPATH = "src"
  python -m jlc_preflight.cli review examples/case3-4layer-highspeed
  ```
- **预期结果**：
  - 检出 `PCB-001`（已放置封装但未布线）、`PCB-003`（4 层板物理叠层参数未配置完整）、`SCH-004`（USB/RJ45 缺 ESD 保护）；
  - 因已配置 `R1` + `R2` 两颗 5.1kΩ 电阻，`SCH-001` **通过不误报**。

## 多模型兼容性一键评测

配置对应厂商 API 环境变量（参考 `scripts/models.example.json`）后，执行：

```powershell
python scripts/eval_models.py --config scripts/models.example.json --out-dir eval_out
```

脚本会用同一版本与同一组 `T1–T3` 测试样例逐一验证各厂商模型，并生成可核验的 `eval_out/eval_results.json` 与 `eval_out/eval_matrix.md`。

## 项目进度与目标验收表

详见 [ACCEPTANCE.md](./ACCEPTANCE.md)。
