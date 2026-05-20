# 人设交互体验改进 - 功能规范 (Item 6)

## 概述
当前用户与私人助理记忆系统的人设交互不清晰，用户无法快速方便地切换人设和自定义人设，也没有相应指导。

## 现状问题
1. **切换不直观**：需要知道确切的 persona_key 才能切换
2. **自定义门槛高**：创建自定义人设需要多条命令
3. **无使用指导**：Hermes 没有完整的人设使用指南
4. **缺少快捷操作**：没有一键切换、快速预览等便捷功能

## 改进方案

### 1. 新增 `memory_persona_guide` MCP 工具
返回完整的人设使用指南，包括：
- 内置人设介绍和推荐场景
- 切换人设的多种方式
- 自定义人设的完整步骤
- 常用快捷操作
- 故障排查

### 2. 增强 `memory_persona_list` 返回信息
- 标注当前激活的人设
- 标注是否为内置人设
- 显示人设的简短描述
- 显示推荐使用场景

### 3. 增强 `memory_persona_status` 返回信息
- 显示下一步建议操作
- 显示当前人设的快捷切换提示

## 实现文件
- `plugins/memory/personal_assistant/mcp_server.py` — 新增 guide handler 和 tool
- `plugins/memory/personal_assistant/provider.py` — 可能小幅增强
- `tests/plugins/memory/test_mcp_server_full.py` — 新增测试

## 验收标准
1. memory_persona_guide 提供完整清晰的人设使用指南
2. persona_list 明确标注当前激活人设
3. Hermes 可以基于 guide 工具回答人设相关问题
4. 所有新增测试通过
