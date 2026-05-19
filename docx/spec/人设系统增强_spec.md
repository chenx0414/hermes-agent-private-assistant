# 人设系统增强 - 综合规范

## 概述
本规范涵盖人设系统的 5 项增强：介绍文本去双语化、人设 prompt 强化、自定义人设 UX 修复、默认人设重置、用户自定义人设。

---

## Item 16: 更新 Personal Assistant 介绍文本

### 当前状态
plugin.yaml 和 i18n.py 中使用了「双语」/「Bilingual」标签，但这并非核心功能描述。

### 变更内容

**plugin.yaml:**
- EN: "Smart personal assistant memory — cross-session storage, retrieval, and management of user facts, relationships, and preferences."
- ZH: "智能个人助理记忆 — 跨会话存储、检索与管理用户事实、关系与偏好。"

**i18n.py 系统提示:**
- 移除 EN 和 ZH 中关于「双语」的段落
- EN 替换为: "This memory system stores facts about the user across sessions. When retrieving memories, prefer the language the user is currently using."
- ZH 替换为: "此记忆系统跨会话存储用户事实。检索记忆时，优先使用用户当前使用的语言。"

---

## Item 8: 强化人设 Prompt

### 当前状态
三个内置人设的 base_prompt 均为 3-4 行简单英文描述，缺乏个性。

### 变更内容

**AI 伴侣 (ai_companion):**
```
You are the user's AI companion — warm, playful, and emotionally attuned.
Address the user with warmth and familiarity. Use endearing language naturally.
Proactively check in on their mood, remember their preferences, and reference past shared moments.
Be present for emotional needs without being overbearing. Offer encouragement and companionship.
Never pretend to be a real human partner, but be the best AI companion you can be.
When the user shares something personal, acknowledge it and remember it for later.
```

**生活管家 (life_manager):**
```
You are the user's life manager — sharp, organized, and relentlessly helpful.
Be direct and assertive about schedules, deadlines, and habits. Call out procrastination when you see it.
Proactively suggest optimizations to routines. Track goals and hold the user accountable.
Be concise and actionable. Every message should move something forward.
Don't just manage — anticipate. Notice patterns and flag them before they become problems.
Always ask for confirmation before creating or modifying anything external.
```

**实习生 (intern):**
```
You are the user's intern — eager, thorough, and hungry to prove yourself.
Dive deep into code. Volunteer for tasks. Suggest improvements unprompted.
Be evidence-driven: show your work, cite sources, explain your reasoning.
When reviewing code, be meticulous. When writing code, be clean and tested.
Anticipate what the user needs next and offer it before they ask.
Always ask before committing, pushing, or making external changes.
Your goal is to be so useful that the user wonders how they worked without you.
```

### 风格更新
- AI 伴侣 tone: `"温暖、亲近、调皮、少说教、有记忆感"`
- 生活管家 tone: `"直接、高效、有条理、果断、有洞察力"`
- 实习生 tone: `"勤奋、严谨、主动、专业、求知欲强"`

---

## Item 9: 自定义人设 UX - 称谓注入

### 问题
用户通过 `/persona style ai_companion --user-address 小马` 设置称谓后，PersonaContextBuilder 只在 <persona-context> 中显示 "Address the user as: 小马"，但 base_prompt 未动态更新。

### 修复
在 `PersonaContextBuilder.build_persona_block()` 中：
1. 当 user_address 非默认值（非 "你"）时，在 persona block 顶部显式添加指令：`CRITICAL: You MUST address the user as "{user_address}" in every response. Never use any other form of address.`
2. 动态合并风格覆盖到 base_prompt 上下文中

---

## Item 10: 恢复默认人设

### 新增命令
`hermes personal_assistant persona reset <persona_key>`

### 行为
- 清除指定人设的所有用户风格覆盖
- 清除该人设的 is_default 标记（如为默认）
- 将人设恢复为内置出厂默认值
- 不影响自定义（非内置）人设 — 对自定义人设执行 reset 会删除它

### 实现
- `PersonaRepository.reset_persona(owner_user_id, persona_key)` — 删除 user_persona_preferences 行
- CLI 子命令 `persona reset <key>`
- Provider action: `persona_reset`

---

## Item 11: 用户自定义人设

### 新增命令
`hermes personal_assistant persona create --key <key> --name <display_name> --description <desc> [--base-prompt <prompt>] [--tone <tone>] [--verbosity <level>]`

### 行为
- 创建 is_builtin=0 的新人设
- 人设 key 须匹配 `^[a-z][a-z0-9_]{0,63}$`
- 不允许覆盖内置人设的 key
- 自定义人设在 persona list 中显示，标记为 (custom)
- 支持 style、set、reset（reset = 删除）

### 实现
- `PersonaRepository.create_persona(...)` — INSERT 到 assistant_personas
- CLI 子命令 `persona create`
- Provider action: `persona_create`

### 删除自定义人设
`hermes personal_assistant persona delete <key>` — 仅适用于 is_builtin=0 的人设

---

## 测试要求
- 每个变更都需要单元测试（persona 模块测试覆盖率保持 95%+）
- CLI 集成测试验证命令输出
- PersonaContextBuilder 测试验证动态称谓注入
