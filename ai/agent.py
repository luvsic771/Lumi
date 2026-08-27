"""Agent 核心：规划 -> 选工具 -> 执行 -> 反馈 循环。

实现为轻量 ReAct 风格循环（纯标准库，零第三方依赖）：
1. 系统提示注入工具定义；
2. LLM 输出结构化 JSON：{"thought": ..., "tool": ..., "args": {...}}
   或直接 {"answer": ...} 结束；
3. 执行工具并把结果摘要反馈给 LLM；
4. 循环直至 LLM 给出最终答案或达到最大轮次。

状态/步骤模型与 LangGraph 的 State/Node 思想一致，
后续可无缝迁移到 langgraph 实现（tools 接口不变）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ai.llm_client import LLMClient, LLMError, LLMNotConfiguredError
from tools.base import ToolRegistry

MAX_ITERATIONS = 8

AGENT_SYSTEM_TEMPLATE = """你是 Lumi 桌面助手的智能 Agent，运行在用户的 Windows 电脑上。
你可以调用工具完成任务。可用工具：

{tools}

每次回复必须输出 JSON（不要任何多余文字）：
- 需要调用工具时：{{"thought": "简短思考", "tool": "工具名", "args": {{...参数...}}}}
- 完成时：{{"answer": "给用户的最终回复"}}
"""


@dataclass
class AgentStep:
    """一次工具调用记录。"""

    tool: str
    args: dict[str, Any]
    result: str


@dataclass
class AgentResult:
    """Agent 执行结果。"""

    answer: str
    steps: list[AgentStep] = field(default_factory=list)
    ok: bool = True


class Agent:
    """ReAct 循环 Agent。"""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        max_iterations: int = MAX_ITERATIONS,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.max_iterations = max_iterations

    def run(self, user_input: str) -> AgentResult:
        """执行一次 Agent 任务。"""
        if not self.llm.is_configured():
            return AgentResult(
                answer="Agent 需要 API Key（config.yaml -> ai.api_key）才能工作，"
                       "本地意图解析（自然语言建任务）仍然可用。",
                ok=False,
            )

        tools_text = self._format_tools()
        messages: list[dict[str, str]] = [
            {"role": "system", "content": AGENT_SYSTEM_TEMPLATE.format(tools=tools_text)},
            {"role": "user", "content": user_input},
        ]
        steps: list[AgentStep] = []

        for _ in range(self.max_iterations):
            try:
                data = self.llm.chat_json(messages, temperature=0.2)
            except (LLMError, json.JSONDecodeError) as exc:
                return AgentResult(
                    answer=f"⚠️ Agent 执行中断：{exc}",
                    steps=steps,
                    ok=False,
                )

            if "answer" in data and data["answer"]:
                return AgentResult(answer=str(data["answer"]).strip(), steps=steps)

            tool_name = data.get("tool")
            args = data.get("args") or {}
            if not tool_name:
                return AgentResult(
                    answer="Agent 输出格式错误（缺少 tool 或 answer）",
                    steps=steps,
                    ok=False,
                )

            tool = self.registry.get(str(tool_name))
            if tool is None:
                step = AgentStep(str(tool_name), args, f"⚠️ 工具不存在: {tool_name}")
            else:
                try:
                    result = tool.run(**args)
                    step = AgentStep(str(tool_name), args, result.summary())
                except TypeError as exc:
                    step = AgentStep(str(tool_name), args, f"⚠️ 工具参数错误: {exc}")
                except Exception as exc:  # noqa: BLE001  # 工具异常反馈给 LLM 重试
                    step = AgentStep(str(tool_name), args, f"⚠️ 工具执行异常: {exc}")
            steps.append(step)

            messages.append({"role": "user", "content": (
                f"工具 {step.tool} 执行结果：{step.result}\n"
                "请继续（输出 JSON）。"
            )})

        return AgentResult(
            answer="已达到最大执行轮次，任务未完成",
            steps=steps,
            ok=False,
        )

    def _format_tools(self) -> str:
        """把工具定义格式化为 LLM 可读文本。"""
        lines = []
        for definition in self.registry.definitions():
            lines.append(f"- {definition['name']}: {definition['description']}")
            props = definition["parameters"]["properties"]
            if props:
                arg_text = "、".join(f"{k}({v.get('type', '?')})" for k, v in props.items())
                lines.append(f"  参数: {arg_text}")
        return "\n".join(lines)
