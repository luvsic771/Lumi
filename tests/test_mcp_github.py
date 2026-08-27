"""GitHub 工具单元测试：注入 fetch mock，不依赖真实网络。"""
import json

import pytest

from mcp.github_server import (
    GitHubClient,
    build_github_tools,
)
from tools.base import ToolRegistry


def _repo_json() -> dict:
    return {
        "full_name": "octocat/Hello-World",
        "description": "My first repository on GitHub!",
        "stargazers_count": 1234,
        "language": "Python",
        "default_branch": "main",
        "updated_at": "2025-01-01T00:00:00Z",
        "html_url": "https://github.com/octocat/Hello-World",
    }


def _commit_json(i: int) -> dict:
    return {
        "sha": f"c{i}" * 40,
        "commit": {
            "author": {"date": f"2025-01-0{i + 1}T10:00:00Z"},
            "message": f"feat: 提交消息{i}\n\n详细说明",
        },
    }


@pytest.fixture()
def fake_fetch():
    """可编程 fetch：记录调用，按路径路由返回 canned 数据。"""
    state = {"calls": [], "responses": []}

    def fetch(url, headers, timeout):
        state["calls"].append({"url": url, "headers": headers, "timeout": timeout})
        if state["responses"]:
            return state["responses"].pop(0)
        if url.endswith("/repos/octocat/Hello-World"):
            return 200, json.dumps(_repo_json())
        if "/commits" in url:
            return 200, json.dumps([_commit_json(i) for i in range(3)])
        return 404, json.dumps({"message": "Not Found"})

    return fetch, state


def _tools(fetch, token=None) -> list:
    return build_github_tools(fetch=fetch, token=token)


# ---------- 仓库信息 ----------
def test_repo_info_success(fake_fetch):
    fetch, _ = fake_fetch
    tool = _tools(fetch)[0]
    assert tool.name == "github_repo_info"
    result = tool.run(owner="octocat", repo="Hello-World")
    assert result.ok
    assert result.data["full_name"] == "octocat/Hello-World"
    assert result.data["stars"] == 1234
    assert result.data["language"] == "Python"
    assert result.data["default_branch"] == "main"


def test_repo_info_not_found(fake_fetch):
    fetch, _ = fake_fetch
    tool = _tools(fetch)[0]
    result = tool.run(owner="no_such_owner", repo="no_such_repo")
    assert not result.ok
    assert "HTTP 404" in result.message


def test_repo_info_network_failure(fake_fetch):
    fetch, _ = fake_fetch

    def offline(url, headers, timeout):
        raise OSError("网络不可达")

    result = _tools(offline)[0].run(owner="octocat", repo="Hello-World")
    assert not result.ok
    assert "网络请求失败" in result.message


def test_repo_info_missing_params(fake_fetch):
    fetch, _ = fake_fetch
    result = _tools(fetch)[0].run(owner="octocat")
    assert not result.ok
    assert "owner 与 repo 必填" in result.message


# ---------- 提交列表 ----------
def test_list_commits_success(fake_fetch):
    fetch, state = fake_fetch
    tool = _tools(fetch)[1]
    assert tool.name == "github_list_commits"
    result = tool.run(owner="octocat", repo="Hello-World", count=3)
    assert result.ok
    commits = result.data["commits"]
    assert len(commits) == 3
    assert commits[0]["sha"].startswith("c0")
    assert commits[0]["date"] == "2025-01-01"
    assert commits[0]["message"] == "feat: 提交消息0"
    # 只取第一行消息
    assert "\n" not in commits[0]["message"]


def test_list_commits_count_clamped(fake_fetch):
    fetch, state = fake_fetch
    tool = _tools(fetch)[1]
    tool.run(owner="octocat", repo="Hello-World", count=999)
    last_url = state["calls"][-1]["url"]
    assert "per_page=30" in last_url  # 超过 GitHub 上限被钳制


# ---------- 提交总结 ----------
def test_summarize_commits_success(fake_fetch):
    fetch, _ = fake_fetch
    tool = _tools(fetch)[2]
    assert tool.name == "github_summarize_commits"
    result = tool.run(owner="octocat", repo="Hello-World", count=3)
    assert result.ok
    assert result.data["total"] == 3
    text = result.message
    assert "共 3 条提交" in text
    assert "- 2025-01-01 c0c0c0c" in text  # 日期 + 7 位短 sha 行
    assert "feat: 提交消息0" in text


def test_summarize_commits_empty(fake_fetch):
    fetch, state = fake_fetch
    state["responses"].append((200, json.dumps([])))
    tool = _tools(fetch)[2]
    result = tool.run(owner="octocat", repo="Hello-World")
    assert result.ok
    assert result.data["total"] == 0


# ---------- 鉴权头 ----------
def test_token_sends_authorization_header(fake_fetch):
    fetch, state = fake_fetch
    tool = _tools(fetch, token="secret123")[0]
    tool.run(owner="octocat", repo="Hello-World")
    headers = state["calls"][-1]["headers"]
    assert headers["Authorization"] == "Bearer secret123"


def test_no_token_no_authorization_header(fake_fetch, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fetch, state = fake_fetch
    tool = _tools(fetch, token="")[0]
    tool.run(owner="octocat", repo="Hello-World")
    headers = state["calls"][-1]["headers"]
    assert "Authorization" not in headers


def test_token_from_environment(fake_fetch, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    fetch, state = fake_fetch
    tool = build_github_tools(fetch=fetch)[0]
    tool.run(owner="octocat", repo="Hello-World")
    assert state["calls"][-1]["headers"]["Authorization"] == "Bearer env-token"


# ---------- 注册表 ----------
def test_build_github_tools_registry(fake_fetch):
    fetch, _ = fake_fetch
    registry = ToolRegistry()
    registry.register_all(_tools(fetch))
    assert {t.name for t in registry.list()} == {
        "github_repo_info",
        "github_list_commits",
        "github_summarize_commits",
    }


def test_github_client_default_fetch_exists():
    """默认 fetch 为 urllib 实现（不注入也能跑）。"""
    assert callable(GitHubClient().get_json)
