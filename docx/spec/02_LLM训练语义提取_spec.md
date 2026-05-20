# LLM 训练语义提取 - 功能规范 (Item 2)

## 概述
允许 train scan 命令使用 LLM 进行语义记忆提取，作为现有正则提取器的补充。

## 功能
- `--use-llm` CLI 标志启用 LLM 增强提取
- LLM 提取结果标记为 `needs_review` 状态
- 最多处理 20 条证据记录以限制 API 调用
- LLM 不可用时静默回退到正则提取

## 实现
- `train_actions.py:action_train_scan()` 接收 `use_llm` 参数
- `_next_candidate_id_for_run()` 生成候选 ID
- 错误通过 logging.warning 记录（不静默吞异常）

## 测试
- `test_personal_assistant_coverage_boost2.py::TestTrainActions`
- 验证 run ID 生成、owner ID、候选 ID 序列
