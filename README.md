# Lumi — AI 桌面助手

基于 Python + PySide6 + LLM + Agent + MCP 的个人 AI 桌面助手（Windows）。

## 开发路线

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0 | 工程初始化 | ✅ |
| Phase 1 | MVP：现代 UI、便签、Todo、SQLite、提醒、番茄钟、设置 | ✅ |
| Phase 2 | AI 能力：DeepSeek 聊天、自然语言建任务 | 待开发 |
| Phase 3 | Agent：LangGraph + 工具调用 | 待开发 |
| Phase 4 | MCP 扩展：文件 / GitHub / 知识库 | 待开发 |
| Phase 5 | 桌宠、动画、PyInstaller 打包 | 待开发 |

## MVP 功能（Phase 1）

- **现代 UI**：无边框圆角透明窗口、暗色主题（深蓝/紫）、窗口拖拽与置顶、系统托盘常驻
- **桌面便签**：独立悬浮小窗，创建/编辑/删除/置顶/换色，防抖自动保存，重启恢复
- **Todo 任务**：标题/内容/分类/优先级/截止时间/提醒时间，状态流转，筛选与搜索
- **时间提醒**：中文时间解析（下午3点 / 晚上8点 / 30分钟后 / 明天上午10点…），到期弹窗提醒，防重复
- **番茄钟**：环形进度计时，开始/暂停/重置/完成，关联任务，今日统计（Focus 表）
- **设置**：启动置顶、提醒声音，写回 config.yaml

## 快速开始

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# 2. 运行
python -m app.main

# 3. 运行测试（100 个用例）
pytest
```

## 配置

`config/config.yaml`（首次运行自动从 `config.example.yaml` 生成）：

```yaml
app:
  name: Lumi
  theme: dark            # dark / light
  always_on_top: false   # 启动置顶
reminder:
  scan_interval_seconds: 15  # 提醒扫描间隔
  sound_enabled: true
```

## 目录结构

```
app/      程序装配（main.py, app_context.py）
gui/      UI（main_window, sticky_note, note_panel, task_view, pomodoro, settings…）
core/     业务逻辑（config, database, models, note_manager, task_manager,
          reminder, scheduler, time_parser, focus_manager）
ai/       [Phase 2] LLM / Agent / Memory / Prompt
tools/    [Phase 3] Agent 工具
mcp/      [Phase 4] MCP Server
database/ SQLite 运行时文件（.gitignore）
config/   YAML 配置
tests/    pytest 测试（100 例）
docs/     架构文档
```

## 发布（Phase 5）

- 打包：`.\scripts\build.ps1`（onedir 目录版，`-OneFile` 追加单文件版）
- 产物：`dist/Lumi/`（或 `dist/Lumi.exe`）；构建配置 `lumi.spec` / `lumi_onefile.spec`
- 用户数据：`%APPDATA%\Lumi\`（config.yaml + SQLite，首次运行自动生成）
- 详见 `docs/RELEASE.md`

## 架构要点

- SQLAlchemy 2.x + SQLite（WAL 模式，每线程独立会话）
- 分层：GUI → Core → 数据层，GUI 不直接写 SQL
- 提醒调度：QTimer 周期扫描到期任务，`reminded` 标记防重复
- 时间解析为纯函数（`core/time_parser.py`），Phase 2 叠加 LLM 解析兜底

详见 `docs/ARCHITECTURE.md`。
