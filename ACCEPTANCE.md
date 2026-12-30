# 目标验收表（Acceptance Checklist）

本表严格对照赛事立项简述拆解，作为开发追踪与最终评审的逐项核验依据。

## 一、核心工程能力

| 编号 | 验收项 | 验收标准 | 当前状态 |
| --- | --- | --- | --- |
| A1 | `.eprj3` V3 日志文档解析 | 正确解析 `DOCHEAD` 多段流、双 JSON `||` 格式、`ticket` 最终一致性合并及 `||""` 删除记录，提取原理图与 PCB 关键器件/LCSC 编号 | ✅ 已完成（已在真实 `.eprj3` 工程验证） |
| A2 | 原理图防呆审查引擎 | 覆盖 Type-C CC 下拉、I2C 上拉、去耦电容、电源防反接/ESD、MCU 最小系统等高频防呆规则，输出带位号与风险等级的报告 | ✅ 已完成（`SCH-001 ~ SCH-007` 全部落地并通过测试） |
| A3 | PCB / 嘉立创 DFM & SMT 降本审查 | 覆盖电源线宽与过孔载流、丝印/焊盘冲突、嘉立创标准叠层线宽核验、BOM 基础库/扩展库占比与降本建议 | ✅ 已完成（`SYNC-001/PCB-001~004/SMT-001~002` + `--live-bom` 在线精准核算） |
| A4 | EDA CLI 实时联动定位 | 通过 `lceda-pro` CLI 在打开的编辑器窗口中高亮并缩放定位指定异常器件/网络 | ✅ 已完成（实机验证选中与居中缩放） |
| A5 | 确认式辅助修复与复检闭环 | 用户确认后，通过 CLI 或 `.eprj3` 双向同步执行受控修复（如补放防呆阻容/替换基础库料），并自动复检确认告警消除 | ✅ 已完成（`fix` 预览 + `--apply` 实机补放 `C7519` 已验证） |
| A6 | 跨平台标准 Agent Skill & MCP / Web UI | 提供标准 `skill/SKILL.md`、9 工具零依赖原生 MCP Server 及本地一键 Web 工作台，与官方 `easyeda-cli-skill` 协同运行 | ✅ 已完成（`skill/SKILL.md` + `jlc-preflight mcp` + `jlc-preflight ui`） |

## 二、3 个可复现测试工程

| 编号 | 测试工程 | 预设“埋雷”缺陷与预期验证结果 | 当前状态 |
| --- | --- | --- | --- |
| T1 | ESP32 + Type-C 开发板（埋雷版） | 缺失 Type-C CC 5.1kΩ 下拉、USB ESD、去耦电容、`U2` 未同步 PCB；验证检出 + 高亮定位 + 辅助补全 | ✅ 已完成（`examples/case1-esp32-typec`） |
| T2 | 高电流 DC-DC 电源模块 | 功率走线 `< 5 mil`、电感 `L1` 缺立创编号、扩展库降本提示；验证载流与 BOM 告警 | ✅ 已完成（`examples/case2-dcdc-power`） |
| T3 | 4 层高速接口板 | 4 层叠层参数未配置、未布线、缺 ESD（且验证已接 2 颗 5.1kΩ 时 `SCH-001` 不误报） | ✅ 已完成（`examples/case3-4layer-highspeed`） |

## 三、多模型兼容性实测矩阵

> 规则：使用同一作品版本与同一组测试样例（T1–T3）验证，仅统计实测通过的厂商。

| 厂商 | 测试模型版本 | T1 | T2 | T3 | 运行记录链接 |
| --- | --- | --- | --- | --- | --- |
| Google | `gemini-3-flash-preview` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| DeepSeek | `deepseek-chat` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| 智谱 AI | `glm-4-plus` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| 月之暗面 | `kimi-k3` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| 字节跳动豆包 | `doubao-seed-2-2-turbo-261215` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| 阿里云通义千问 | `qwen-plus` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| 百度千帆 | `ernie-5.5-flash-preview` | ✅ | ✅ | ✅ | [eval_matrix.md](./eval_out/eval_matrix.md) |
| OpenAI | `gpt-4.1-mini` | ⬜ 账号余额不足 | ⬜ | ⬜ | — |
| Anthropic | `claude-sonnet-4-5` | ⬜ 待配置 Key | ⬜ | ⬜ | — |

## 四、开源与交付规范

- [x] 新建独立 GitHub 公开仓库并从启动阶段保留真实连续 Commit（25 条渐进式提交）
- [x] README 包含必填话题 `#嘉立创EDA AI生态热身赛`
- [x] 完整安装步骤、运行命令与 3 个可复现测试案例预期输出文档（见 [README.md](./README.md)）
- [x] 录制并发布项目演示视频（含使用场景、实操录屏、异常处理、现有限制与复现方法）
