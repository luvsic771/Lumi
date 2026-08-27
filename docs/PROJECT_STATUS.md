# Lumi 项目状态（Main Session 维护的单一事实源）

> 所有子 Session 开工前必须阅读本文件。
> 最后更新：Phase 1 MVP 完成（2026 本会话）

## 当前阶段

**Phase 2 AI 能力 —— 待开始**（用户已确认暂停，等待启动指令）

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0 | 工程初始化 | ✅ 完成 |
| Phase 1 | MVP（便签/任务/提醒/番茄钟/设置） | ✅ 完成（tag v0.1.0） |
| Phase 2 | AI：DeepSeek 聊天 + 自然语言建任务 | ⏸ 暂停 |
| Phase 3 | Agent：LangGraph + 工具调用 | 未开始 |
| Phase 4 | MCP：文件/GitHub/知识库 | 未开始 |
| Phase 5 | 桌宠/动画/PyInstaller 打包 | 未开始 |

## 版本与分支

- 当前 tag：`v0.1.0`（Lumi MVP）
- main 分支：10 个 commit（`git log --oneline` 可查）
- 进行中分支：无

## 测试基线

- `pytest tests/`：**100 passed**
- 运行：`.\.venv\Scripts\python.exe -m pytest tests/`
- 注意：测试必须隔离写盘路径（monkeypatch `core.config.DEFAULT_CONFIG_PATH`），
  禁止污染真实 `config/config.yaml`

## 功能清单（MVP）

| 功能 | 模块 | 说明 |
|---|---|---|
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
3. **AI 配置**：config.yaml 的 ai 节已就绪（provider/base_url/model/api_key 待填）。
4. **多会话协作**：见 docs/MULTI_SESSION.md（Session 职责/初始化 Prompt/同步机制）。

## Phase 2 任务队列（按依赖排序）

1. `[AI Session]` ai/llm_client.py：httpx + DeepSeek（OpenAI 兼容），
   config.ai 驱动，Provider 抽象，超时/重试/取消；无 Key 用 mock 单测
2. `[AI Session]` ai/prompt.py：Prompt 模板（系统/任务解析/计划生成）
3. `[UI Session]` gui/chat_view.py：聊天窗口（消息气泡列表 + 输入框 + 工作线程调用）
4. `[AI Session]` ai/intent_parser.py：自然语言→结构化任务，
   输出 {task, remind_at, category, priority}，LLM 解析 + time_parser 兜底
5. `[Development Session]` 聊天页集成到主窗口 + "建任务"联动 TaskManager
6. `[Debug Session]` 按需回归

## 完成汇报模板（子 Session 使用）

```
完成内容：...
commit：...
测试：pytest 结果
验收点：...
遗留问题：...
```
