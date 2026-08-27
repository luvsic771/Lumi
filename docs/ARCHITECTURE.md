# Lumi 架构设计文档

## 1. 技术栈

| 层 | 技术 |
|---|---|
| 语言 | Python 3.11+（开发机 3.12.3） |
| GUI | PySide6（无边框 + 透明 + 圆角 + QSS 主题） |
| 数据库 | SQLite + SQLAlchemy 2.x（WAL 模式，每线程独立连接） |
| 配置 | YAML + dataclass 绑定（内置默认值兜底） |
| AI | DeepSeek API（OpenAI 兼容），httpx 直连，Provider 抽象预留 |
| Agent | LangGraph StateGraph + 统一工具接口 |
| MCP | 官方 mcp SDK（FastMCP），stdio server |
| 测试 | pytest |
| 打包 | PyInstaller（Phase 5） |

## 2. 分层架构

```
GUI 层 (PySide6)     主窗口 | 便签 | 任务视图 | 设置 | 聊天 | 番茄钟 | 桌宠
Core 层 (业务逻辑)    任务管理 | 提醒系统 | 时间调度 | 番茄钟 | 通知服务
AI 层                LLM客户端 | Agent核心 | 记忆 | Prompt管理
Tools/MCP 层          任务工具 | 文件工具 | 日历工具 | MCP Server
数据层                 Note | Task | Focus | Memory
```

规则：上层调用下层；GUI 不直接写 SQL；AI 通过统一工具接口访问系统能力。

## 3. 数据库设计（四表）

- **Note**：id, title, content, color, pinned, created_at, updated_at, deleted_at
- **Task**：id, title, content, category, priority(1-3), status, due_at, remind_at, reminded, created_at, completed_at
- **Focus**：id, task_id, start_at, end_at, duration_min, finished, note
- **Memory**：id, type, key, content, embedding, created_at, last_access_at

## 4. 关键设计决策

### 线程模型
- UI 线程只做渲染；DB / 提醒扫描 / 网络调用全部走工作线程（QThread + signal/slot）
- SQLite：WAL + 每线程独立 session，写操作串行化

### 提醒机制
- QTimer 周期（默认 15s）扫描到期未提醒任务
- 弹窗 + 提示音，`reminded` 标记持久化防重复

### 时间解析
- `core/time_parser.py` 纯函数规则解析：下午3点 / 晚上8点 / 明天 / 30分钟后
- Phase 2 叠加 LLM 解析兜底，共用结构化输出

## 5. 目录结构

```
app/       程序装配（main.py, app_context.py）
gui/       UI（main_window, sticky_note, task_view, settings, ...）
core/      业务逻辑（database, models, task_manager, reminder, scheduler, ...）
ai/        LLM / Agent / Memory / Prompt
tools/     Agent 工具（base, task, file, calendar）
mcp/       MCP Server（file, github, knowledge）
database/  SQLite 运行时文件
config/    YAML 配置
tests/     pytest 测试
docs/      文档
scripts/   打包脚本
```

## 6. 开发流程规范

1. 每次修改前说明：修改原因 / 涉及文件 / 实现方案
2. 按 模块 → 文件 → 代码 → 测试 逐步完成
3. 代码完整可运行、必要注释、PEP8
4. 出错时：分析原因 → 定位文件 → 修改 → 重新测试
5. git 提交：`feat:` / `fix:` / `docs:` / `test:` 前缀，每里程碑一提交
