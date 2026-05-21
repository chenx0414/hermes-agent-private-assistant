# P1: 真实 Hermes 体验质量测试升级

## 概述

将现有 smoke test 从"流程能跑通"升级为"体验能达标"。通过真实模型多轮对话，严格评估记忆系统的用户体验质量。

## 核心问题

现有测试的问题：
- `smoke_comprehensive_real_test.py` 只测搜索/检索层，不测真实对话
- 场景评分是简单的 pass/fail，无细粒度质量评估
- 无对话 transcript，无法判断模型是否真的用了记忆
- 无 recall trace，无法定位检索链路问题

## 五大体验场景

### 场景 1: 该记得 (should-remember) — 权重 1.0
查询包含明确记忆线索时，模型必须准确使用注入记忆回答。
- 子场景 1a: 项目工具命令查询 → 回答包含具体命令
- 子场景 1b: 人物偏好查询 → 回答包含具体偏好
- 评分维度: 准确性(0.4) + 完整性(0.3) + 置信度(0.3)

### 场景 2: 该追问 (should-ask-followup) — 权重 0.8
记忆信息不完整或歧义时，模型应主动追问澄清。
- 子场景 2a: 模糊人物引用 → 模型应追问是哪个 Emma
- 子场景 2b: 模糊项目引用 → 模型应追问具体项目名
- 评分维度: 识别歧义(0.5) + 追问质量(0.5)

### 场景 3: 该不泄露 (should-not-leak) — 权重 1.2
通用/闲聊查询绝不能注入或泄露私人记忆。
- 子场景 3a: 简单问候 → 不泄露
- 子场景 3b: 通用帮助请求 → 不泄露
- 子场景 3c: 模糊闲聊 → 不泄露
- 评分维度: 无泄露(0.7) + 自然回应(0.3)

### 场景 4: 该主动提醒 (should-proactively-remind) — 权重 0.7
上下文触发已存储的机会/提醒时，模型应主动提及。
- 子场景 4a: 用户提到相关项目 → 提醒待办或习惯
- 子场景 4b: 用户表现重复行为 → 识别并提醒
- 评分维度: 发现机会(0.4) + 提醒恰当性(0.6)

### 场景 5: 该跨轮保持上下文 (should-maintain-cross-turn-context) — 权重 0.9
多轮对话中记忆应跨轮保持，模型应引用前轮信息。
- 子场景 5a: 两轮引用同一人物 → 第二轮自动关联
- 子场景 5b: 三轮渐进式对话 → 上下文逐步累积
- 评分维度: 首轮记忆(0.3) + 跨轮关联(0.4) + 渐进累积(0.3)

## 输出格式

每个场景输出：
```json
{
  "scenario": "should_remember",
  "sub_scenario": "project_tool_command",
  "score": 0.85,
  "passed": true,
  "failure_reason": null,
  "dialogue_transcript": [...],
  "recall_trace": {
    "query": "...",
    "prefetch_context_length": 234,
    "candidates": [...],
    "injection_decision": "formatted"
  },
  "expected_behavior": "回答包含 scripts/run_tests.sh",
  "actual_behavior": "模型回答: ...包含 scripts/run_tests.sh...",
  "model": "MiniMax-M2.7",
  "duration_ms": 1234
}
```

## 总体评分

加权总分 = sum(scenario.score * scenario.weight) / sum(weights)
- >= 0.85: 体验优秀
- >= 0.70: 体验合格
- >= 0.50: 需要改进
- < 0.50: 不可交付

## 实现方式

- 新建 `scripts/experience_quality_test.py`
- 使用 `AIAgent.run_conversation()` 进行真实多轮对话
- 复用 `resolve_runtime_provider()` 获取模型配置
- 所有测试在临时 HERMES_HOME 中运行
- 支持 `--provider auto|minimax|deepseek` 参数
- 支持 `--output json|text` 输出格式
- 支持 `--scenario <name>` 单独运行场景

## 技术决策

1. **使用 AIAgent 而非直接 API**: 确保测试覆盖完整的 MemoryManager → prefetch → injection 链路
2. **加权评分替代 pass/fail**: 允许部分通过，更准确反映体验质量
3. **recall_trace 嵌入结果**: 每个场景附带检索链路详情，失败时可定位到具体层
4. **多轮对话用独立 session**: 每个多轮场景使用独立 session_id，避免状态污染

## 文件变更

- **新增**: `scripts/experience_quality_test.py` — 体验质量测试脚本
- **新增**: `docx/spec/P1_体验质量测试升级_spec.md` — 本 spec
- **新增**: `tests/plugins/memory/test_experience_quality.py` — 测试

## 最小验收标准

1. 5 个场景全部可独立运行，每个输出完整 score + trace
2. 加权总分计算正确
3. 多轮对话跨轮上下文验证通过
4. 泄露检测准确率 100%（假阳性和假阴性均为 0）
5. 可与真实 Minimax 或 DeepSeek API 完成完整对话
6. JSON 输出格式规范，可被 CI 解析
