---
name: personal-assistant-memory
description: "Use Hermes personal_assistant memory for private people, relationships, preferences, aliases, and cross-session user facts before generic memory or web search."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [Memory, Personal Assistant, Relationships, Private Graph]
---

# Personal Assistant Memory

Use this skill when the user asks about private facts, people connected to the user, relationships, preferences, aliases, or cross-session personal context.

## Tool Priority

For private/person questions, use this order:

1. `personal_assistant` search or list
2. `session_search` only when the user refers to prior conversation wording or past task progress
3. web search only for public/current external facts, or after private memory is clearly irrelevant or empty

Do not web search first for questions like "段勇是谁", "我女朋友喜欢什么", "What is Emma working on?", or "小王和我什么关系?" These are private-graph questions.

Use generic `memory` for operational facts such as repo quirks, tooling preferences, project workflows, and environment notes. Use `personal_assistant` for the user, people around the user, and their relationships/preferences.

## Read Workflow

Before answering a private/person question:

1. Search `personal_assistant` with the user's wording.
2. If the query names a person or alias, include that exact name in the query.
3. If the query asks about relationships, use relationship wording such as "我和 Emma 的关系" or "段勇是谁".
4. If the query asks "her", "him", "她", or "他", rely on the current session focus only when the previous turn established a clear person.
5. If no memory is found, say you do not have it in private memory instead of inventing or web-searching a private person.

Typical tool calls:

```json
{"action": "search", "query": "段勇是谁", "scope": "all", "locale": "zh"}
```

```json
{"action": "search", "query": "Emma 在做什么", "scope": "all", "locale": "zh"}
```

## New Person Workflow

When the user introduces a new person:

1. If both name and relationship are known, create or reuse the person profile.
2. If the relationship is unknown, ask one concise clarification question before saving.
3. Record useful aliases when the user uses nicknames, English names, Chinese names, or relationship labels.
4. Store the person's facts under that person, not under Owner.

Use `person_add` for deliberate person onboarding:

```json
{
  "action": "person_add",
  "name": "段勇",
  "relation": "leader",
  "aliases": ["段总"],
  "note": "段勇是用户的 leader，工作在搜狐。",
  "locale": "zh"
}
```

CLI fallback for explicit maintenance:

```bash
hermes personal_assistant person add --name "段勇" --relation "leader" --alias "段总" --note "段勇是用户的 leader，工作在搜狐。"
hermes personal_assistant person list
hermes personal_assistant person show --name "段勇"
```

If a new person is mentioned without a relationship, ask:

```text
这个人和你是什么关系？我需要先知道关系，才能把这条记忆放到正确的人物档案里。
```

## Write Rules

Save only durable facts that the user states, confirms, or corrects.

Good `personal_assistant` memories:

- "我女朋友喜欢日料。"
- "段勇是我的 leader，工作在搜狐。"
- "Emma 在做后端开发。"
- "我和小王是同事。"

Do not save:

- assistant reasoning, thinking, plans, or guesses
- temporary task progress or completed-work logs
- raw tool output unless the user confirms it is a durable personal fact
- private-person facts under Owner when the fact is clearly about another person

When saving another person's fact, include `person_name` and `relation` when known:

```json
{
  "action": "add",
  "content_zh": "段勇工作在搜狐，是用户的 leader。",
  "category": "work",
  "person_name": "段勇",
  "relation": "leader",
  "locale": "zh"
}
```

## Safety Rules

- If the private memory is ambiguous, ask which person the user means.
- If a relationship conflicts with an existing profile, do not overwrite silently.
- If the user asks for a normal task such as "帮我写个脚本" or "Can you help me?", do not save or inject personal memories unless the request also contains a clear memory intent.
- Keep answers grounded in retrieved memory. If you searched and found nothing, say that clearly.

## Examples

User: "段勇是谁?"

Action: search `personal_assistant` for "段勇是谁" before any web search. Answer from private memory if present.

User: "我女朋友喜欢日料。"

Action: save this under the girlfriend's person stream with `person_name` and `relation`, not under Owner.

User: "我刚认识了小陈。"

Action: ask how 小陈 is related to the user before saving.

User: "请帮我写个脚本。"

Action: treat as a normal task. Do not write personal memory and do not force private-memory injection.

## Persona System

The personal_assistant provider has three built-in personas that change memory focus and response style:

| Persona | Focus | Best For |
|---------|-------|----------|
| `life_manager` | schedule, habits, tasks, health | Planning, reminders, daily organization |
| `intern` | projects, tools, workflows, conventions | Work, code, technical questions |
| `ai_companion` | emotions, relationships, preferences, life | Casual chat, emotional support, personal topics |

**CLI commands** (available in Hermes interactive session):

```
/persona status              # Show current persona and memory focus
/persona list                # List available personas
/persona get intern          # Show persona details
/persona set intern          # Set default persona (next session)
/persona set intern --next   # Set for next session only
/persona set intern --session # Set for current session
/persona set intern --now    # (not supported in MVP)
/persona style ai_companion --tone 温柔 --user-address 阿策
/persona preview intern      # Preview prompt and baseline memories
```

Persona changes are cache-aware: `--now` is rejected to avoid breaking the prompt cache. Settings apply from the next session by default.

When a persona is active, memory injection prioritizes categories matching the persona's focus. For example, under `intern`, a question about "how to run tests" will retrieve project and tool memories before personal ones.
