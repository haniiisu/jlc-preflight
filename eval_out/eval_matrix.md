# JLC-PreFlight 多模型兼容性实测矩阵

- 生成时间（UTC）：`2026-12-28 07:24:29`
- 测试用例：`T1 (case1-esp32-typec)`、`T2 (case2-dcdc-power)`、`T3 (case3-4layer-highspeed)`

| 厂商 | 模型版本 | T1 | T2 | T3 | 总体结论 |
| --- | --- | --- | --- | --- | --- |
| Google | `gemini-3-flash-preview` | ✅ | ✅ | ✅ | **PASS** |
| Anthropic | `claude-sonnet-4-5` | ⏭️ 未配置密钥 | ⏭️ 未配置密钥 | ⏭️ 未配置密钥 | **SKIPPED** |
| OpenAI | `gpt-4.1-mini` | ❌ | ❌ | ❌ | **FAIL** |
| DeepSeek | `deepseek-chat` | ✅ | ✅ | ✅ | **PASS** |
| 阿里云通义千问 | `qwen-plus` | ✅ | ✅ | ✅ | **PASS** |
| 智谱 AI | `glm-4-plus` | ✅ | ✅ | ✅ | **PASS** |
| 月之暗面 | `kimi-k3` | ✅ | ✅ | ✅ | **PASS** |
| 字节跳动豆包 | `doubao-seed-2-2-turbo-261215` | ✅ | ✅ | ✅ | **PASS** |
| 百度千帆 | `ernie-5.5-flash-preview` | ✅ | ✅ | ✅ | **PASS** |
