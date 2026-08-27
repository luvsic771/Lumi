"""GitHub 工具：仓库信息 / 提交列表 / 提交总结。

实现要点：
- 标准库 urllib 直连 GitHub REST API（零第三方依赖）；
- GITHUB_TOKEN 环境变量可选鉴权（存在时带 Authorization: Bearer 头）；
- fetch 函数可注入（默认 urllib），便于单元测试 mock 网络；
- 网络失败 / HTTP 错误 / 解析失败统一返回 ToolResult.failure（友好提示）。
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any, Callable

from tools.base import BaseTool, ToolResult

GITHUB_API_BASE = "https://api.github.com"
USER_AGENT = "lumi-mcp/0.4.0"
DEFAULT_TIMEOUT = 10.0
MAX_COMMITS = 30  # GitHub API per_page 上限

# fetch 签名：返回 (HTTP 状态码, 响应文本)；抛异常表示网络层失败
FetchFn = Callable[[str, dict[str, str], float], tuple[int, str]]


def default_fetch(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    """默认 fetch：urllib 直连，返回 (HTTP 状态码, 响应文本)。"""
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


class GitHubClient:
    """轻量 GitHub API 客户端：可选 token 鉴权 + 可注入 fetch。"""

    def __init__(
        self,
        fetch: FetchFn | None = None,
        token: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self._fetch = fetch or default_fetch
        # 显式 token 优先，否则回落环境变量（匿名调用时为空）
        self._token = token if token is not None else (os.environ.get("GITHUB_TOKEN") or "")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[bool, Any, str]:
        """GET 请求并解析 JSON。返回 (ok, data, error_msg)。"""
        url = GITHUB_API_BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        try:
            status, text = self._fetch(url, self._headers(), self.timeout)
        except Exception as exc:  # noqa: BLE001 - 网络层异常统一转失败结果
            return False, None, f"网络请求失败: {exc}"
        if status >= 400:
            return False, None, f"GitHub API 错误 (HTTP {status})"
        try:
            return True, json.loads(text), ""
        except json.JSONDecodeError as exc:
            return False, None, f"响应解析失败: {exc}"


def _require_owner_repo(kwargs: dict[str, Any]) -> tuple[str, str] | None:
    """校验 owner/repo 参数，缺失返回 None。"""
    owner = str(kwargs.get("owner") or "").strip()
    repo = str(kwargs.get("repo") or "").strip()
    if not owner or not repo:
        return None
    return owner, repo


class GitHubRepoInfoTool(BaseTool):
    """查看仓库信息：描述 / 星数 / 语言 / 最近更新。"""

    name = "github_repo_info"
    description = "查看 GitHub 仓库信息：描述、星数、语言、最近更新时间"
    parameters = {
        "owner": {"type": "string", "description": "仓库所有者", "required": True},
        "repo": {"type": "string", "description": "仓库名", "required": True},
    }

    def __init__(self, client: GitHubClient) -> None:
        self.client = client

    def run(self, **kwargs: Any) -> ToolResult:
        owner_repo = _require_owner_repo(kwargs)
        if owner_repo is None:
            return ToolResult.failure("参数缺失：owner 与 repo 必填")
        owner, repo = owner_repo
        ok, data, err = self.client.get_json(f"/repos/{owner}/{repo}")
        if not ok:
            return ToolResult.failure(err)
        return ToolResult.success(
            f"仓库 {owner}/{repo}：{data.get('description') or '（无描述）'}",
            full_name=data.get("full_name"),
            stars=data.get("stargazers_count", 0),
            language=data.get("language"),
            default_branch=data.get("default_branch"),
            updated_at=data.get("updated_at"),
            html_url=data.get("html_url"),
        )


class GitHubListCommitsTool(BaseTool):
    """列出仓库最近提交：sha / 日期 / 首行消息。"""

    name = "github_list_commits"
    description = "列出 GitHub 仓库最近提交（sha、日期、消息首行）"
    parameters = {
        "owner": {"type": "string", "description": "仓库所有者", "required": True},
        "repo": {"type": "string", "description": "仓库名", "required": True},
        "count": {"type": "integer", "description": f"提交条数，1-{MAX_COMMITS}，默认 10"},
    }

    def __init__(self, client: GitHubClient) -> None:
        self.client = client

    def run(self, **kwargs: Any) -> ToolResult:
        owner_repo = _require_owner_repo(kwargs)
        if owner_repo is None:
            return ToolResult.failure("参数缺失：owner 与 repo 必填")
        owner, repo = owner_repo
        count = min(max(int(kwargs.get("count") or 10), 1), MAX_COMMITS)
        ok, data, err = self.client.get_json(
            f"/repos/{owner}/{repo}/commits", {"per_page": count}
        )
        if not ok:
            return ToolResult.failure(err)
        commits = [_commit_summary(item) for item in data][:count]
        return ToolResult.success(
            f"仓库 {owner}/{repo} 最近 {len(commits)} 条提交", commits=commits
        )


class GitHubSummarizeCommitsTool(BaseTool):
    """总结提交：结构化逐行列出 + 计数。"""

    name = "github_summarize_commits"
    description = "总结 GitHub 仓库最近提交（逐行列出日期/短 sha/消息并计数）"
    parameters = {
        "owner": {"type": "string", "description": "仓库所有者", "required": True},
        "repo": {"type": "string", "description": "仓库名", "required": True},
        "count": {"type": "integer", "description": f"提交条数，1-{MAX_COMMITS}，默认 10"},
    }

    def __init__(self, client: GitHubClient) -> None:
        self.client = client

    def run(self, **kwargs: Any) -> ToolResult:
        owner_repo = _require_owner_repo(kwargs)
        if owner_repo is None:
            return ToolResult.failure("参数缺失：owner 与 repo 必填")
        owner, repo = owner_repo
        count = min(max(int(kwargs.get("count") or 10), 1), MAX_COMMITS)
        ok, data, err = self.client.get_json(
            f"/repos/{owner}/{repo}/commits", {"per_page": count}
        )
        if not ok:
            return ToolResult.failure(err)
        commits = [_commit_summary(item) for item in data][:count]
        if not commits:
            return ToolResult.success(f"仓库 {owner}/{repo} 暂无提交", total=0)
        lines = [f"- {c['date']} {c['sha'][:7]} {c['message']}" for c in commits]
        text = "\n".join(lines) + f"\n共 {len(commits)} 条提交"
        return ToolResult.success(text, total=len(commits))


def _commit_summary(item: dict[str, Any]) -> dict[str, str]:
    """从 GitHub commit 条目提取 {sha, date, message(首行)}。"""
    commit = item.get("commit") or {}
    message = (commit.get("message") or "").strip().splitlines()
    return {
        "sha": str(item.get("sha", "")),
        "date": str((commit.get("author") or {}).get("date", ""))[:10],
        "message": message[0] if message else "",
    }


def build_github_tools(
    fetch: FetchFn | None = None,
    token: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[BaseTool]:
    """构建全部 GitHub 工具（共享一个客户端）。"""
    client = GitHubClient(fetch=fetch, token=token, timeout=timeout)
    return [
        GitHubRepoInfoTool(client),
        GitHubListCommitsTool(client),
        GitHubSummarizeCommitsTool(client),
    ]
