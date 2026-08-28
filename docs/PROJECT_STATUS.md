# Lumi 项目状态（Main Session 维护的单一事实源）

> 所有子 Session 开工前必须阅读本文件。
> 最后更新：Phase 1 MVP 完成（2026 本会话）

## 当前阶段

**Lumi V2 —— ✅ 已完成（今日工作台/任务归档/规划目标/历史/番茄钟自定义/Agent 数据接口，344 测试，tag v0.6.0）**

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0 | 工程初始化 | ✅ 完成 |
| Phase 1 | MVP（便签/任务/提醒/番茄钟/设置） | ✅ 完成（tag v0.1.0） |
| Phase 2 | AI：DeepSeek 聊天 + 自然语言建任务 | ✅ 完成（tag v0.2.0） |
| Phase 3 | Agent：ReAct 循环 + 任务/日历/文件工具 | ✅ 完成（tag v0.3.0） |
| Phase 4 | MCP：JSON-RPC stdio + GitHub/知识库/文件（15 工具） | ✅ 完成（tag v0.4.0） |
| Phase 5 | 桌宠/动画/PyInstaller 打包 | ✅ 完成（tag v0.5.0） |
| **V2** | 今日/任务/规划/便签/番茄钟/AI助手 导航 + 每日归档 + 历史 + 目标 + 番茄钟自定义 + Agent 数据接口 | ✅ 完成（tag v0.6.0） |

## 版本与分支

- 当前 tag：`v0.6.0`（Lumi V2）
- main 分支：commit 见 `git log --oneline`
- 进行中分支：无

## 测试基线

- `pytest tests/`：**344 passed**
- 运行：`.\.venv\Scripts\python.exe -m pytest tests/`
- 注意：测试必须隔离写盘路径（monkeypatch `core.config.DEFAULT_CONFIG_PATH`），
  禁止污染真实 `config/config.yaml`

## 功能清单

| 功能 | 模块 | 说明 |
|---|---|---|
| Agent 循环 | ai/agent.py | ReAct 风格（规划→选工具→执行→反馈），无第三方依赖 |
| 工具框架 | tools/base.py | BaseTool/ToolRegistry，统一 name/description/schema/run |
| 任务工具 | tools/task_tool.py | 创建/列出/完成/删除任务 |
| 日历工具 | tools/calendar_tool.py | 查询日程/设置提醒 |
| 文件工具 | tools/file_tool.py | 列表/读取/写入/按扩展名整理（沙箱限制） |
| Agent 模式 | gui/chat_view.py | 聊天页勾选「Agent」调用工具完成任务 |
| AI 聊天 | gui/chat_view.py + ai/llm_client.py | 气泡消息/工作线程/未配置友好提示 |
| 意图解析 | ai/intent_parser.py | 本地 time_parser 兜底优先 + LLM JSON 增强 |
| LLM 传输 | ai/llm_client.py | 标准库 urllib 零依赖，超时/重试/JSON 容错 |
| 现代 UI | gui/main_window.py + dark.qss | 无边框/圆角/透明/阴影/拖拽/置顶/托盘 |
| 便签/任务/提醒/番茄钟/设置 | core/* + gui/* | Phase 1 MVP 全部功能 |

## 已知事项

1. **测试模式**：PySide6 + pytest 的 function-scope fixture 分离会触发 Qt 原生崩溃
   （0xC0000409），测试统一用 module-scope QApplication + 函数内构造。
2. **时间解析**：core/time_parser.py 为纯函数，LLM 解析以其为本地兜底。
3. **AI 配置**：config.yaml 的 ai 节已就绪，`ai.api_key` 待用户填入后实测；
   无 Key 时自动降级：本地意图建任务可用，聊天/Agent 提示配置。
4. **LLM 传输层**：标准库 urllib 实现（零第三方依赖）。
5. **Agent 框架**：因网络暂不可达无法安装 langgraph，采用自研轻量 ReAct 循环
   （ai/agent.py），工具接口与 LangGraph 兼容；网络恢复后可选迁移。
6. **文件工具沙箱**：限定在 `~/LumiFiles` 目录内，防越权。
7. **多会话协作**：见 docs/MULTI_SESSION.md。

## Phase 3 完成情况

- ✅ tools/base.py（BaseTool/ToolRegistry/definitions，供 LLM 使用）
- ✅ tools/task_tool.py（4 工具）、tools/calendar_tool.py（2 工具）、tools/file_tool.py（4 工具）
- ✅ ai/agent.py（ReAct 循环：未知工具反馈/最大轮次/LLM错误/未配置降级）
- ✅ 聊天页 Agent 模式（勾选「🤖 Agent」走工具调用）
- ✅ 主窗口注册 10 个工具，E2E 验证降级链路
- ⏳ 待实测：填入 api_key 后验证"安排30天Java学习计划"完整拆解链路

## Phase 4 完成情况

**已全部完成（并行会话实现并提交）**：
- ✅ mcp/protocol.py（JSON-RPC 2.0 协议层）+ mcp/server.py（McpServer，stdio 服务器）
- ✅ mcp/github_server.py：3 工具（repo_info/list_commits/summarize_commits），urllib 直连 + GITHUB_TOKEN 可选鉴权 + 可注入 fetch（mock 测试）
- ✅ mcp/knowledge_server.py：2 工具（search_notes 搜便签 / query_memory 查记忆，复用 NoteManager/MemoryStore）
- ✅ mcp/file_server.py：文件工具壳层（复用 tools/file_tool.py，沙箱 ~/LumiFiles）
- ✅ build_default_registry 注册 15 工具：任务4 + 日历2 + 文件4 + GitHub3 + 知识库2
- ✅ AI 记忆 ai/memory.py + 上下文 ai/context.py
- ✅ 测试：test_mcp_protocol/test_mcp_stdio/test_mcp_github/test_mcp_knowledge/test_memory/test_context
- ✅ 全量 pytest **232 passed**，tag v0.4.0

## Phase 5 任务队列

1. `[Release Session]` scripts/build.ps1：PyInstaller 打包（--noconsole，图标，资源）
2. `[Release Session]` 打包产物裁剪/多版本验证/发布文档
3. `[UI Session]`（可选）猫咪 AI 桌宠 + 动画过渡
4. `[Debug Session]` 打包版回归（托盘/便签/提醒在 exe 可用）

## 已知提醒（多会话并行）

- **Phase 1-4 全部由多会话协作完成**，每个会话在独立分支开发，Main 验收后合并/提交。
- 工作树可能有未提交片段：提交时务必与并行会话协调，避免互相覆盖（先 `git status` 核查）。
- 测试隔离要求不变（monkeypatch `DEFAULT_CONFIG_PATH`）。

## 完成汇报模板（子 Session 使用）

```
完成内容：...
commit：...
测试：pytest 结果
验收点：...
遗留问题：...
```
