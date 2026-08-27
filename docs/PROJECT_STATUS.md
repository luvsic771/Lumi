# Lumi 项目状态（Main Session 维护的单一事实源）

> 所有子 Session 开工前必须阅读本文件。
> 最后更新：Phase 1 MVP 完成（2026 本会话）

## 当前阶段

**Phase 2 AI 能力 —— 开发完成，待 API Key 实测**（填入 config.yaml 的 ai.api_key 后重启即可）

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0 | 工程初始化 | ✅ 完成 |
| Phase 1 | MVP（便签/任务/提醒/番茄钟/设置） | ✅ 完成（tag v0.1.0） |
| Phase 2 | AI：DeepSeek 聊天 + 自然语言建任务 | ✅ 开发完成（tag v0.2.0，待实测） |
| Phase 3 | Agent：LangGraph + 工具调用 | 未开始 |
| Phase 4 | MCP：文件/GitHub/知识库 | 未开始 |
| Phase 5 | 桌宠/动画/PyInstaller 打包 | 未开始 |

## 版本与分支

- 当前 tag：`v0.2.0`（Phase 2 AI 能力）
- main 分支：commit 见 `git log --oneline`
- 进行中分支：无

## 测试基线

- `pytest tests/`：**123 passed**
- 运行：`.\.venv\Scripts\python.exe -m pytest tests/`
- 注意：测试必须隔离写盘路径（monkeypatch `core.config.DEFAULT_CONFIG_PATH`），
  禁止污染真实 `config/config.yaml`

## 功能清单

| 功能 | 模块 | 说明 |
|---|---|---|
| AI 聊天 | gui/chat_view.py + ai/llm_client.py | 气泡消息/工作线程/未配置友好提示 |
| 意图解析 | ai/intent_parser.py | 本地 time_parser 兜底优先 + LLM JSON 增强 |
| Prompt | ai/prompt.py | 系统身份/意图解析/计划模板 |
| LLM 传输 | ai/llm_client.py | 标准库 urllib 零依赖，超时/重试/JSON 容错 |
| 现代 UI | gui/main_window.py + dark.qss | 无边框/圆角/透明/阴影/拖拽/置顶/托盘 |
| 便签 | core/note_manager.py + gui/sticky_note.py | 独立悬浮窗/软删除/防抖保存 |
| 任务 | core/task_manager.py + gui/task_view.py | CRUD/状态流转/筛选/搜索 |
| 提醒 | core/time_parser.py + reminder.py + scheduler.py | 中文时间解析/到期弹窗/防重复 |
| 番茄钟 | core/focus_manager.py + gui/pomodoro.py | 环形进度/会话记录/今日统计 |
| 设置 | gui/settings_view.py + core/config.py | 置顶/声音/写回 yaml |
| 数据层 | core/database.py + models.py | SQLAlchemy 2.x + WAL，四表 |

## 已知事项

1. **测试模式**：PySide6 + pytest 的 function-scope fixture 分离会触发 Qt 原生崩溃
   （0xC0000409），测试统一用 module-scope QApplication + 函数内构造
   （见 tests/test_main_window.py 注释）。
2. **时间解析**：core/time_parser.py 为纯函数，Phase 2 的 LLM 解析以其为本地兜底。
3. **AI 配置**：config.yaml 的 ai 节已就绪，`ai.api_key` 待用户填入后实测；
   无 Key 时自动降级：本地意图解析（建任务/提醒）仍可用，聊天提示配置。
4. **LLM 传输层**：标准库 urllib 实现（零第三方依赖）；网络恢复后如需 httpx
   可取消 requirements.txt 注释。
5. **多会话协作**：见 docs/MULTI_SESSION.md（Session 职责/初始化 Prompt/同步机制）。

## Phase 2 完成情况

- ✅ ai/llm_client.py（urllib 传输，超时/重试/JSON 容错，8 测试）
- ✅ ai/prompt.py（系统身份/意图解析/计划模板）
- ✅ ai/intent_parser.py（本地兜底优先 + LLM 增强，8 测试）
- ✅ gui/chat_view.py（气泡消息/工作线程/自动建任务联动，7 测试）
- ✅ 主窗口 5 页集成（AI 聊天/便签/任务/番茄钟/设置）
- ⏳ 待实测：填入 api_key 后验证真实对话与 LLM 意图解析

## Phase 3 任务队列（按依赖排序）

1. `[Agent Session]` tools/base.py：统一工具接口（name/description/schema/run）+ 注册表
2. `[Agent Session]` tools/task_tool.py / file_tool.py / calendar_tool.py
3. `[Agent Session]` ai/agent.py：LangGraph StateGraph（规划→选工具→执行→反馈）
4. `[AI Session]` ai/memory.py：Memory 表读写（会话/事实记忆）
5. `[Agent Session]` 验收示例："安排我未来30天Java学习计划" → 拆解/建任务/设提醒
6. `[Debug Session]` 按需回归

## 完成汇报模板（子 Session 使用）

```
完成内容：...
commit：...
测试：pytest 结果
验收点：...
遗留问题：...
```
