# JLC-PreFlight：原理图 + PCB 双阶段防翻车审板助手

> **参赛话题**：`#嘉立创EDA AI生态热身赛`
> **参赛赛道**：AI Agent 赛道（Agent Skill + 轻量 `.eprj3` 解析与校验工具链）

**JLC-PreFlight** 是一款面向嘉立创 EDA 专业版（`lceda-pro` CLI + `.eprj3` 工程格式）的打板前终审（Pre-Flight Review）与辅助修复 AI Agent。将硬件工程师在嘉立创打板/SMT 贴片中高频踩坑的真实经验沉淀为结构化规则库，结合静态解析与编辑器 CLI 实时操控，实现 **「解析 → 双阶段审查 → EDA 高亮定位 → 确认式修复 → 自动复检」** 的工程闭环。

## 核心能力

1. **原理图防呆审查（Stage 1）**
   - 自动识别常见接口（Type-C/USB、I2C、SPI、UART、电源口、MCU 最小系统）缺失的防呆/保护电路（如 CC 5.1kΩ 下拉、I2C 上拉、去耦电容、ESD/TVS、防反接等）。
2. **PCB 与嘉立创 DFM / SMT 降本审查（Stage 2）**
   - 核验电源线宽/过孔载流、丝印压焊盘风险、嘉立创标准叠层（如 `JLC04161H-7628`）高速线宽匹配度，以及 BOM 基础库/扩展库占比与平替降本建议。
3. **EDA 联动定位与辅助修复闭环**
   - 通过 `lceda-pro` CLI 在编辑器中高亮并缩放定位异常器件/网络；在用户确认后执行受控修复并自动复检。

## 环境要求

- **嘉立创 EDA 专业版桌面客户端**：v4.1.70 及以上（已实测 `JLCEDA Pro 4.1.126`）
- **Python**：3.10+
- **Agent 宿主**：支持 Google Antigravity、Claude Code、Codex、Trae 或任意 OpenAI 兼容多模型 API 工作流

## 快速开始（开发中）

```bash
# 1. 检查本地嘉立创 EDA CLI 环境（Windows PowerShell 需通过管道捕获输出）
lceda-pro doctor | Out-String

# 2. 运行单元测试
python -m unittest discover -s tests -v

# 3. 解析本地 .eprj3 工程目录
python -m jlc_preflight.cli inspect <path-to-eprj3-folder>
```

## 目录结构

```text
jlc-preflight/
├── README.md                 # 项目说明与复现指南
├── ACCEPTANCE.md             # 立项目标验收表（逐项核验）
├── skill/
│   └── SKILL.md              # 跨平台标准 Agent Skill 定义
├── src/jlc_preflight/        # .eprj3 解析器、规则引擎与 CLI 封装
├── rules/                    # 原理图防呆 & 嘉立创 DFM/SMT 规则库
├── examples/                 # 3 个可复现埋雷测试工程（待补充）
└── tests/                    # 单元测试与多模型评测脚本
```

## 项目进度与验收

详见 [ACCEPTANCE.md](./ACCEPTANCE.md)。
