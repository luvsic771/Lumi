"""Prompt 模板管理：系统身份 / 意图解析 / 计划生成 / 记忆注入。

所有模板返回消息列表（[{role, content}, ...]），直接供 LLMClient 使用。
长期记忆文本块由 ai.memory.MemoryStore.build_memory_block() 生成，
通过 build_chat_messages(memory_block=...) 注入系统提示（有界，控制 Token）。
"""
from __future__ import annotations

# 助手系统身份
SYSTEM_PROMPT = (
    "你是 Lumi，一款运行在 Windows 上的 AI 桌面助手。"
    "你亲切、简洁、专业，使用中文回答。"
    "你具备任务管理能力：用户可以说类似\"晚上8点提醒我学习SpringBoot\"，"
    "你会自动创建任务并设置提醒。回答要简短实用。"
)

# 意图解析系统提示：强制 JSON 输出
INTENT_SYSTEM_PROMPT = (
    "你是一个任务意图解析器。将用户输入解析为结构化 JSON，只输出 JSON，不要任何解释。"
    '格式：{"action": "create_task"|"plan"|"chat", "task": "任务标题或null", '
    '"content": "补充内容或null", "category": "分类(默认学习)或null", '
    '"priority": 1|2|3 或 null, "due_at": "YYYY-MM-DD HH:MM"或null, '
    '"remind_at": "YYYY-MM-DD HH:MM"或null, "plan": ["步骤1", "步骤2"]或null}\n'
    "规则：\n"
    "1. 用户要求创建任务/提醒/待办时 action=create_task，task 为任务内容；\n"
    "2. 用户要求制定计划/安排日程时 action=plan，plan 为拆解后的步骤列表；\n"
    "3. 其余对话 action=chat；\n"
    "4. 时间信息（如\"晚上8点\"\"明天上午10点\"）转为绝对时间 remind_at；\n"
    "5. 无法确定的时间字段填 null。"
)

# 计划生成模板
PLAN_TEMPLATE = (
    "请为以下目标制定一份可执行的计划，用中文回答，"
    "包含目标拆解、每日任务安排与建议时长。\n目标：{goal}"
)


def build_intent_messages(text: str) -> list[dict[str, str]]:
    """构建意图解析消息。"""
    return [
        {"role": "system", "content": INTENT_SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]


def build_chat_messages(
    history: list[dict[str, str]],
    text: str,
    memory_block: str | None = None,
) -> list[dict[str, str]]:
    """构建对话消息（历史 + 新输入 + 可选长期记忆注入）。

    :param history: 历史消息（已由上层裁剪或由 ChatContext 生成）
    :param text: 用户新输入
    :param memory_block: 长期记忆文本块（非空时追加到系统提示，见 ai.memory）
    """
    system = SYSTEM_PROMPT
    if memory_block:
        system = f"{system}\n\n{memory_block.strip()}"
    messages = [{"role": "system", "content": system}]
    messages.extend(history)
    messages.append({"role": "user", "content": text})
    return messages


def build_plan_messages(goal: str) -> list[dict[str, str]]:
    """构建计划生成消息。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": PLAN_TEMPLATE.format(goal=goal)},
    ]
