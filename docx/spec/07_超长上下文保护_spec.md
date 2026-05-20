# 超长上下文保护 - 功能规范 (Item 7)

## 概述
防止 system prompt block 内存预算溢出导致上下文崩溃。

## 实现
- 8000 字符硬限制（`MAX_PROMPT_BLOCK_CHARS`）
- 超出限制时截断并添加 `[memory budget reached - truncated]` 标记
- 与现有限制（baseline_limit、MAX_PER_CATEGORY）协同工作

## 测试
- 隐式通过 system_prompt_block 测试验证
