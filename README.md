# JLC-PreFlight：原理图 + PCB 双阶段防翻车审板助手

[![CI](https://github.com/haniiisu/jlc-preflight/actions/workflows/ci.yml/badge.svg)](https://github.com/haniiisu/jlc-preflight/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Dependencies](https://img.shields.io/badge/Dependencies-Zero%20External-brightgreen)
![Models Verified](https://img.shields.io/badge/Global%20Models%20PASS-7%20Vendors-orange)

> **参赛话题**：`#嘉立创EDA AI生态热身赛`
> **参赛赛道**：AI Agent 赛道（跨平台 Agent Skill + 轻量 `.eprj3` 网表拓扑引擎 + 实机 CLI 闭环）

**JLC-PreFlight** 是一款面向嘉立创 EDA 专业版（`lceda-pro` CLI + `.eprj3` 工程格式）的打板前终审（Pre-Flight Review）与辅助修复 AI Agent。将硬件工程师在嘉立创打板/SMT 贴片中高频踩坑的真实经验沉淀为确定性规则与物理公式引擎，协同多家全球主流大模型，打通 **「解析 → 网表拓扑与叠层审查 → 多模型深度建议 → 交互式 HTML 看板 → EDA 高亮定位与确认式修复复检」** 完整工程闭环。

## 系统架构

```mermaid
flowchart LR
    A[".eprj3 文件夹工程<br/>(.esch2 / .epcb2)"] --> B["V3 多段流解析 &<br/>引脚级网表拓扑引擎"]
    L["嘉立创 EDA 专业版<br/>lceda-pro CLI 实时桥接"] <--> B
    B --> C["双阶段确定性审查引擎<br/>14 条规则 + 嘉立创叠层阻抗 + IPC-2221 载流"]
    L <-->|"getByLcscIds 实时查库"| C
    C --> D["多模型 AI 深度审板<br/>Google / DeepSeek / Qwen / Zhipu / Kimi / Doubao / 百度千帆"]
    C --> E["交互式 HTML 终审仪表盘<br/>0-100 评分 / SMT 成本 / 一键定位"]
    D --> E
    C --> F["确认式修复闭环<br/>fix --apply 补放基础库器件<br/>optimize-bom --apply-eprj3 降本复检"]
    F --> L
```

## 效果预览

### 1. 零命令上手：一键启动本地可视化审板工作台（`jlc-preflight ui` 或双击 `启动工作台.bat`）
![JLC-PreFlight 本地可视化审板工作台](./docs/web-workbench.png)

### 2. 真实 4 层 ESP32-C3 工程终审看板（SVG 评分环 + 明暗主题切换 + 导出 PDF + 叠层阻抗）
![真实 4 层 ESP32-C3 终审仪表盘](./docs/dashboard-real-esp32c3.png)

### 3. 多模型 AI 深度审板 + 打板就绪度评分看板
![AI 深度审板与打板评分看板](./docs/dashboard-ai-review.png)

## 核心能力

1. **原理图防呆审查（Stage 1，支持网表引脚级拓扑校验）**
   - 落地 `SCH-001 ~ SCH-007`：Type-C CC1/CC2 独立 5.1kΩ 下拉（网表级）、I2C SDA/SCL 上拉至电源轨（网表级）、IC 供电轨 100nF 去耦（网表级）、对外接口 ESD/TVS、未连线检测、AMS1117 脉冲负载预警、外部电源防反接。
2. **PCB、嘉立创叠层阻抗 & SMT 降本审查（Stage 2）**
   - 落地 `SYNC-001`、`PCB-001 ~ PCB-004`、`SMT-001 ~ SMT-002`，支持 `--live-bom` 实时调用官方 `getByLcscIds` 核算基础库/扩展库换料费；
   - 内置**嘉立创官方免费 4/6 层叠层阻抗与 IPC-2221 载流计算器**（`calc-stackup`），自动识别 USB 90Ω / 以太网 100Ω / CAN 120Ω / RF 50Ω 线宽线距。
3. **EDA 联动定位、确认式修复复检与交互式 HTML 终审看板（Stage 3）**
   - `locate`：在嘉立创 EDA 中一键高亮并居中缩放定位问题器件；
   - `fix`：dry-run 预览 + `--apply` 从立创官方库自动补放防呆器件（`SCH-001/002/003/004`）并定位；
   - `optimize-bom`：dry-run 预览 + `--apply-eprj3` 按 V3 `ticket+1` 追加写入基础库平替料号并自动 `Before -> After` 复检清零；
   - `--format html`：一键输出零依赖**交互式打板终审仪表盘**（示例见 [eval_out/demo_dashboard.html](./eval_out/demo_dashboard.html)）；
   - `ai-review --vendor deepseek|google|qwen|zhipu|kimi|doubao|qianfan`：主程序直接内置 7 家实测通过的全球主流大模型深度电路改版建议。

## 安装与快速开始

### 方式一：零门槛可视化工作台（推荐硬件工程师直接使用）
Windows 用户克隆/下载仓库后直接双击根目录的 **`启动工作台.bat`**，或在终端执行：
```powershell
jlc-preflight ui
```
浏览器将自动打开 `http://127.0.0.1:8765`，自动发现本机 `.eprj3` 工程，点选按钮即可完成双阶段审板、一键 EDA 高亮定位、确认式补放器件、SMT 降本、叠层阻抗计算、投板签核与 ECO 改版 Diff。

### 方式二：命令行 & Agent Skill / MCP 使用
```powershell
# 1. 克隆仓库并安装命令行入口（零第三方依赖）
git clone https://github.com/haniiisu/jlc-preflight.git
cd jlc-preflight
pip install -e .

# 2. 运行全部 26 项单元测试与回归测试
python -m unittest discover -s tests -v

# 3. 检查本地嘉立创 EDA CLI 桥接状态
jlc-preflight doctor
jlc-preflight sessions

# 4. 生成交互式 HTML 终审看板（支持 --live-bom / --live-netlist）
jlc-preflight review examples/case1-esp32-typec --format html --out report.html

# 5. 运行嘉立创官方叠层阻抗 & IPC-2221 载流计算
jlc-preflight calc-stackup --stackup JLC04161H-3313 --current-a 2.5

# 6. 运行多模型 AI 深度审板（需先复制 .env.example 为 .env 并填入对应 Key）
jlc-preflight ai-review examples/case1-esp32-typec --vendor deepseek --format html --out ai_report.html

# 7. 作为原生 MCP Server 启动（可直接挂载至 Google Antigravity / Claude Code / Cursor / Trae）
jlc-preflight mcp

# 8. 工程改版 ECO 差异与风险回归核验
jlc-preflight diff <old_eprj3_dir> <new_eprj3_dir>

# 9. 生成嘉立创投板 / SMT 签核单（含极性器件 3D 方向核对表）
jlc-preflight signoff examples/real-esp32c3-iot
```

### 作为原生 MCP Server 挂载（零第三方依赖）

在支持 MCP 的客户端配置中加入以下条目，即可将 `preflight_review`、`preflight_inspect`、`preflight_calc_stackup`、`preflight_locate`、`preflight_fix`、`preflight_optimize_bom`、`preflight_validate`、`preflight_diff`、`preflight_signoff` 共 9 个工具原生暴露给 AI Agent：

```json
{
  "mcpServers": {
    "jlc-preflight": {
      "command": "jlc-preflight",
      "args": ["mcp"]
    }
  }
}
```

> 若未执行 `pip install -e .`，也可通过 `$env:PYTHONPATH = "src"; python -m jlc_preflight.cli ...` 直接运行。
> **Windows PowerShell 提示**：直接调用原生 `lceda-pro` 时须加管道（如 `lceda-pro doctor | Out-String`）；通过 `jlc-preflight` 调用已自动处理输出捕获。

## 3 个可复现测试案例（T1–T3）

一键验证全部 3 个测试案例的本地确定性基线：

```powershell
python scripts/eval_models.py --offline-baseline
```

- **T1 (`examples/case1-esp32-typec`)**：ESP32 + Type-C 开发板埋雷版
  - 运行命令：`jlc-preflight review examples/case1-esp32-typec` 与 `jlc-preflight fix examples/case1-esp32-typec`
  - 预期结果：检出 `SCH-001`、`SCH-003`、`SCH-004`、`SCH-006`、`SYNC-001`、`SMT-002`；`fix` 默认 dry-run 生成 `C23186` × 2 + `C7519` × 1 修复计划。
- **T2 (`examples/case2-dcdc-power`)**：高电流 DC-DC 电源模块埋雷版
  - 运行命令：`jlc-preflight review examples/case2-dcdc-power`
  - 预期结果：检出 `PCB-001`（`3.5 mil` 超细功率走线）、`SMT-001`（`L1` 缺立创编号）、`SCH-003`、`SMT-002`，且不误报 `SCH-001`。
- **T3 (`examples/case3-4layer-highspeed`)**：4 层高速接口板埋雷版
  - 运行命令：`jlc-preflight review examples/case3-4layer-highspeed`
  - 预期结果：检出 `PCB-001`、`PCB-003`（4 层叠层未配置）、`SCH-004`，已配两颗 5.1kΩ 电阻故 `SCH-001` 通过不误报。
- **完整真机演示工程 (`examples/real-esp32c3-iot`)**：包含完整内嵌符号/封装/11 条真实网络的 4 层 ESP32-C3 + Type-C 工程，可直接在嘉立创 EDA 专业版中打开（`jlc-preflight validate examples/real-esp32c3-iot --lenient` 全通过），交互式终审看板见 [eval_out/real_esp32c3_dashboard.html](./eval_out/real_esp32c3_dashboard.html)。

## 多模型兼容性实测结果（7 家全球厂商全通过）

使用同一版本与同一组 `T1–T3` 测试样例实测验证，完整日志与指标归档于 [eval_out/eval_matrix.md](./eval_out/eval_matrix.md) 与 [eval_out/eval_results.json](./eval_out/eval_results.json)：

| 厂商 | 实测模型版本 | T1 | T2 | T3 | 总体结论 |
| --- | --- | --- | --- | --- | --- |
| **Google** | `gemini-3-flash-preview` | ✅ | ✅ | ✅ | **PASS** |
| **DeepSeek** | `deepseek-chat` | ✅ | ✅ | ✅ | **PASS** |
| **阿里云通义千问** | `qwen-plus` | ✅ | ✅ | ✅ | **PASS** |
| **智谱 AI** | `glm-4-plus` | ✅ | ✅ | ✅ | **PASS** |
| **月之暗面** | `kimi-k3` | ✅ | ✅ | ✅ | **PASS** |
| **字节跳动豆包** | `doubao-seed-2-2-turbo-261215` | ✅ | ✅ | ✅ | **PASS** |
| **百度千帆** | `ernie-5.5-flash-preview` | ✅ | ✅ | ✅ | **PASS** |

复现命令：`python scripts/eval_models.py --config scripts/models.example.json --out-dir eval_out`

## 目标验收表

逐项验收状态详见 [ACCEPTANCE.md](./ACCEPTANCE.md)。
