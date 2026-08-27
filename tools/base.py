"""Agent 工具基类与注册表。

工具统一接口：name / description / parameters(JSON Schema) / run(**kwargs)。
Agent 与 MCP 共用同一抽象，便于统一发现与调用。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolResult:
    """工具执行结果。"""

    ok: bool
    message: str
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def success(cls, message: str, **data) -> "ToolResult":
        return cls(ok=True, message=message, data=data)

    @classmethod
    def failure(cls, message: str) -> "ToolResult":
        return cls(ok=False, message=message)

    def summary(self) -> str:
        """供 LLM 阅读的结果摘要。"""
        return f"{'✅' if self.ok else '⚠️'} {self.message}"


class BaseTool(ABC):
    """工具抽象基类。"""

    name: str = ""
    description: str = ""
    # JSON Schema 风格的参数定义：{"title": {"type": "string", "description": "..."}}
    parameters: dict[str, dict[str, Any]] = {}

    @abstractmethod
    def run(self, **kwargs: Any) -> ToolResult:
        """执行工具。"""

    def to_definition(self) -> dict[str, Any]:
        """转换为 LLM 可读的工具定义。"""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": self.parameters,
                "required": [k for k, v in self.parameters.items() if v.get("required")],
            },
        }

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<{self.__class__.__name__} name={self.name!r}>"


class ToolRegistry:
    """工具注册表：按名称注册与查询。"""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"工具已注册: {tool.name}")
        self._tools[tool.name] = tool

    def register_all(self, tools: list[BaseTool]) -> None:
        for tool in tools:
            self.register(tool)

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def list(self) -> list[BaseTool]:
        return list(self._tools.values())

    def definitions(self) -> list[dict[str, Any]]:
        """所有工具定义（供 LLM 函数调用）。"""
        return [tool.to_definition() for tool in self._tools.values()]

    def __contains__(self, name: str) -> bool:
        return name in self._tools
