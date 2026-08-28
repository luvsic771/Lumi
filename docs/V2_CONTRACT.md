# Lumi V2 数据接口契约（Main 锁定，并行开发依据）

> 本文件是 V2 开发的**唯一接口依据**。Development / UI / AI-Agent 三会话必须严格遵循。
> 由 Main Session 制定并维护；任何接口变更需经 Main 批准并更新本文档。
> 目标：让三会话能**并行**开发而不冲突（文件域分离 + 接口先行）。

## 0. 核心模型（已确认）

- **任务按 `date` 归属 + 查询即归档**（不搬移、不删除、不清空重建）。
- 今日任务 = `date == today`；历史 = `date < today`（用日期查询获得）。
- 未完成任务保留在原日期；通过「顺延到今天」创建**新**的今日任务，历史保持真实。
- 未完成任务不丢失。

## 1. 数据结构约定

### 1.1 Task 表新增 3 列（保留全部现有列）
```
date:      String(10)   归属日 "YYYY-MM-DD"，默认今天；今日/归档依据
tags:      String       逗号分隔标签，如 "学习,重要"；空=无标签
goal_id:   Integer(可空) FK goals.id，任务关联的目标
```
现有字段 `title/content/category/priority/status/due_at/remind_at/reminded/created_at/completed_at` 不变。

### 1.2 Goal 表（新增）
```
id            Integer PK
name          String(200)   目标名
description   Text          描述
type          String(10)    'year' | 'month' | 'week'
start_at      DateTime(可空)
deadline      DateTime(可空)
progress      Integer       0-100
status        String(10)    '未开始'|'进行中'|'已完成'|'已暂停'|'已取消'（默认'未开始'）
notes         Text          备注
parent_goal_id Integer(可空) FK goals.id，年→月→周 层级
created_at    DateTime
updated_at    DateTime
```

### 1.3 番茄钟设置（存 config.yaml 新增 `pomodoro` 节）
```yaml
pomodoro:
  focus_min: 25          # 专注时长（分）
  short_break_min: 5     # 短休息（分）
  long_break_min: 15     # 长休息（分）
  long_break_interval: 4 # 每 N 个番茄后长休
```
> 番茄钟任务关联采用低成本：**复用 Focus.task_id**（已存在），仅确保 start 时关联 task_id 并记录专注时长；不做复杂功能。

## 2. 服务接口签名

### 2.1 DayManager（core/day_manager.py，新增）—— 跨天/顺延
```python
class DayManager:
    def __init__(self, session_factory, config) -> None: ...
    def today(self) -> str                     # 当前归属日 "YYYY-MM-DD"
    def ensure_today(self) -> dict | None     # 启动/定时调用；跨天则更新 last_active_date 并返回
                                               # {"old_date": str, "new_date": str}；未跨天返回 None
    def last_active_date(self) -> str | None  # 上次活跃日（来自 config.app.last_active_date）
    def pending_by_date(self, date: str) -> list[Task]   # 某日未完成任务（供顺延）
    def carry_forward(self, task_id: int) -> Task        # 复制该任务为新今日任务（原任务保留），返回新任务
    def carry_all_pending(self, date: str | None = None) -> list[Task]  # 一键顺延日期(默认昨日)未完成到今天
```
> `last_active_date` 存 `config.app.last_active_date`（内部字段，DayManager 读写；设置页不展示）。

### 2.2 TaskManager（core/task_manager.py，扩展）
```python
def list(self, status=None, category=None, keyword=None,
         date=None, tags=None, goal_id=None) -> list[Task]   # 扩展，向后兼容原三参
def list_by_date(self, date: str) -> list[Task]
def list_today(self) -> list[Task]
def list_history_dates(self, limit: int = 30) -> list[str]   # 有任务的日期倒序
def create(self, title, content="", category="默认", priority=2,
           due_at=None, remind_at=None, date=None, tags="", goal_id=None) -> Task  # date 默认今天
def update(self, task_id, **fields) -> Task    # 白名单新增 date/tags/goal_id
def carry_forward(self, task_id: int) -> Task  # 复制为新今日任务，返回新任务（供手动/Agent）
```

### 2.3 GoalManager（core/goal_manager.py，新增）
```python
class GoalManager:
    def create(self, name, description="", type="week", start_at=None,
               deadline=None, parent_goal_id=None) -> Goal
    def get(self, goal_id: int) -> Goal | None
    def list(self, status=None, type=None, parent_goal_id=None) -> list[Goal]
    def update(self, goal_id, **fields) -> Goal   # 白名单：name/description/type/start_at/deadline/progress/status/notes/parent_goal_id
    def set_progress(self, goal_id, progress: int) -> Goal  # 0-100 钳制；100 自动置状态'已完成'
    def set_status(self, goal_id, status: str) -> Goal      # 校验 status 合法值
    def delete(self, goal_id: int) -> None
    def children(self, goal_id: int) -> list[Goal]          # 子目标（月/周）
    def tree(self) -> dict[Goal, list[Goal]]                 # 年→月→周 层级（供规划页）
```

### 2.4 FocusManager（扩展最少）
```python
def today_stats(self) -> dict                       # 已有 {count, minutes}
def records_by_date(self, date: str) -> list[Focus] # 按日查专注记录
# 番茄钟设置：config.pomodoro 由 PomodoroView 读写；FocusManager.start(duration_min, task_id) 已支持任务关联
```

## 3. Agent 工具契约（tools/，复用 BaseTool/ToolRegistry）

### tools/goal_tool.py → build_goal_tools(goal_manager) -> list[BaseTool]
| tool.name | run 参数 | 返回(经 ToolResult.data) |
|---|---|---|
| `create_goal` | name, description?, type, deadline?, parent_goal_id? | `{goal_id,name,progress,status}` |
| `update_goal` | goal_id, **name/description/deadline/progress/status/notes | `{goal_id,progress,status}` |
| `delete_goal` | goal_id | `{goal_id}` |
| `get_goals` | type?, status?, parent_goal_id? | `{goals:[{id,name,type,progress,status}]}` |
| `update_goal_progress` | goal_id, progress | `{goal_id,progress,status}` |

### tools/day_tool.py → build_day_tools(day_manager, task_manager) -> list[BaseTool]
| tool.name | run 参数 | 返回 |
|---|---|---|
| `get_today_tasks` | (无) | `{tasks/date, completed, total}` |
| `get_tasks_by_date` | date | `{date,tasks:[...]}` |
| `get_history` | limit? | `{dates:[...], total}` |
| `carry_forward_task` | task_id | `{new_task_id, title, date}` |

### tools/focus_tool.py → build_focus_tools(focus_manager) -> list[BaseTool]
| tool.name | run 参数 | 返回 |
|---|---|---|
| `get_focus_records` | date?, limit? | `{records:[{id,start,duration_min,finished,task_id}]}` |
| `today_focus_minutes` | (无) | `{minutes, count}` |

> 所有工具 `run(**kwargs) -> ToolResult`（`ToolResult.success(msg,**data)` / `failure(msg)`）。

## 4. 导航契约

```
NAV_PAGES = ("🏠 今日", "📋 任务", "🎯 规划", "📝 便签", "⏱ 番茄钟", "🤖 AI助手", "⚙ 设置")
索引：0=今日  1=任务  2=规划  3=便签  4=番茄钟  5=AI助手  6=设置
```
- 提醒弹窗「打开任务」→ `switch_page(1)`（任务页）。
- 测试断言：从 5 页改为 7 页。
- `chat_view` 页面标题/标识改「🤖 AI助手」（核心逻辑不动，Agent 勾选保留）。

## 5. 页面 → 文件
- 今日：`gui/today_view.py`（新）
- 任务：`gui/task_view.py`（扩展：标签、历史 Tab）
- 规划：`gui/goal_view.py`（新）
- 便签：`gui/note_panel.py`（不动）
- 番茄钟：`gui/pomodoro.py`（扩展：自定义时长/休息）
- AI助手：`gui/chat_view.py`（改名/标识）
- 设置：`gui/settings_view.py`（不动，可加番茄钟设置入口）

## 6. 数据迁移约定
- `core/database.py` 加轻量迁移器：启动时检测缺列，对 `tasks` 执行 `ALTER TABLE ADD COLUMN date/tags/goal_id`，旧任务 `date` 默认=该任务 `created_at` 日期（保留旧数据）；`create_all` 建 `goals` 新表。
- 迁移幂等；不损坏现有 `assistant.db`。

## 7. 协作与验收
- 三会话文件域分离：Development `core/ app/ gui/main_window.py`；UI `gui/*(除 main_window)`；AI/Agent `tools/`。
- 每模块配 pytest（tmp_path 临时库，测试隔离写盘路径 monkeypatch `DEFAULT_CONFIG_PATH`）。
- 完成后向 Main 汇报；Main 跑全量 `pytest` 验收 + 冒烟；最终打 tag v0.6.0。
- 任何接口改动：先更新本文档 → 再改代码 → 通知另两会话。
