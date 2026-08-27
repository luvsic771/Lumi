"""Lumi AI 层：LLM 客户端、意图解析、Prompt 管理、上下文管理、长期记忆。

- llm_client：OpenAI 兼容客户端（DeepSeek，标准库 urllib 零依赖）
- prompt：系统身份 / 意图解析 / 计划生成 / 记忆注入模板
- intent_parser：自然语言 -> 结构化意图（本地兜底 + LLM 增强）
- context：Token 估算、滑动窗口裁剪、ChatContext（有界对话上下文）
- memory：MemoryStore（会话/事实/偏好记忆读写 + 有界记忆块注入）
- agent：轻量 ReAct 循环（Agent Session 维护）
"""
