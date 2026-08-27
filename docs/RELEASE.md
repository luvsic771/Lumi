# Lumi 发布说明（v0.5.0）

> 本文档面向最终用户与发布维护者。维护者请同时阅读 `docs/PROJECT_STATUS.md` 与 `docs/ARCHITECTURE.md`。

## 1. 版本信息

| 项 | 值 |
|---|---|
| 版本 | v0.5.0（Phase 5：PyInstaller 打包发布） |
| 形态 | 目录版 `dist/Lumi/`（onedir，主发布形态）；单文件版 `dist/Lumi.exe`（可选） |
| 运行环境 | Windows 10/11 x64，无需预装 Python |
| 技术栈 | Python 3.12 + PySide6 6.11 + SQLAlchemy 2.0 + SQLite（WAL） |

## 2. 安装与运行

### 目录版（推荐）

1. 拷贝 `dist/Lumi/` 整个目录到目标机器（如 `C:\Program Files\Lumi\` 或任意用户目录）；
2. 双击 `Lumi\Lumi.exe` 启动；可在资源管理器右键 `Lumi.exe` → 发送到 → 桌面快捷方式。

### 单文件版

拷贝 `dist/Lumi.exe` 到任意目录双击运行。首次启动需自解压到临时目录，启动稍慢；
运行时数据仍写入用户目录（见下文），不受临时目录清理影响。

> 说明：目录版启动更快、杀软误报率更低，推荐作为默认分发形态。

## 3. 数据与配置位置

程序**不修改安装目录**，所有用户数据写入：

```
%APPDATA%\Lumi\
├── config\
│   └── config.yaml        # 用户配置（首次运行自动生成）
└── database\
    └── assistant.db       # SQLite 数据库（便签/任务/专注/记忆）
```

- **首次运行**：自动从打包内置的 `config.example.yaml` 生成 `config.yaml`，
  并自动建表，无需任何手动步骤；
- **备份/迁移**：拷贝 `%APPDATA%\Lumi` 整个目录即可；
- **卸载残留**：删除安装目录 + `%APPDATA%\Lumi` 即完全清除。

## 4. 配置说明（config.yaml）

| 配置项 | 默认 | 说明 |
|---|---|---|
| `app.theme` | `dark` | 主题：`dark` / `light` |
| `app.always_on_top` | `false` | 启动时窗口置顶（标题栏 ▲ 可随时切换） |
| `app.tray_enabled` | `true` | 系统托盘常驻（关闭窗口 = 隐藏到托盘） |
| `app.show_pet` | `true` | 启动时显示猫咪 AI 桌宠 |
| `reminder.scan_interval_seconds` | `15` | 提醒扫描间隔（秒） |
| `reminder.sound_enabled` | `true` | 提醒提示音 |
| `ai.api_key` | 空 | DeepSeek API Key；未配置时聊天/Agent 给出配置提示，本地功能不受影响 |

## 5. 升级说明

- **v0.4.0 及更早（源码/开发版）**：直接运行新版 exe 即可，首次启动会用旧 `%APPDATA%\Lumi`
  数据（如有）；若旧数据在项目 `database/` 目录，可手动拷贝到 `%APPDATA%\Lumi\database\`；
- **后续小版本**：覆盖安装目录（目录版）或替换 `Lumi.exe`（单文件版），
  用户数据位于 `%APPDATA%\Lumi`，天然保留；
- **降级风险**：数据库不保证向后兼容，回退旧版前请先备份 `%APPDATA%\Lumi\database\`。

## 6. 注意事项

1. **托盘常驻**：关闭主窗口 = 隐藏到托盘（任务栏右侧 Lumi 图标），
   从托盘右键菜单「退出」才真正退出程序；
2. **提醒调度**：托盘隐藏状态下提醒、便签、任务照常工作；
3. **安全提示**：`config.yaml` 中含 API Key 明文，请勿分享该文件；
   Agent 文件工具仅在 `~/LumiFiles` 沙箱内操作；
4. **首次启动慢**（单文件版）：解压依赖到临时目录所致，属正常现象；
5. **杀软误报**：PyInstaller 打包程序偶被误报，添加信任即可。

## 7. 发布维护（Main/Release Session）

### 重新打包

```powershell
.\scripts\build.ps1            # 仅 onedir 目录版
.\scripts\build.ps1 -OneFile   # onedir + 单文件版
```

- 构建配置：`lumi.spec` / `lumi_onefile.spec`（已提交仓库，可复现）；
- 图标：`scripts/make_icon.py` 程序化生成（复用 `gui/icons.py`，零外部资源）；
- 产物：`dist/Lumi/`（onedir）与 `dist/Lumi.exe`（onefile）；`build/`、`dist/` 不入库。

### 发版前检查清单

- [ ] `pytest tests/` 全绿（桌宠 WIP 测试除外，见 PROJECT_STATUS）
- [ ] 打包版冒烟：首启自动生成 config/db、主窗口、托盘、关闭进托盘、托盘退出
- [ ] `core/version.py` 与 `scripts/version_info.txt` 版本号一致
- [ ] 无 Python 环境的目标机实测（由 Main 协调跨机验证）

## 8. 常见问题（FAQ）

| 问题 | 处理 |
|---|---|
| 双击无反应 | 任务栏托盘查看是否已驻留；查看事件查看器崩溃日志；确认 VC++ 运行库 |
| 提示缺少 DLL | 完整拷贝 `dist/Lumi/` 目录（含 `_internal/`），勿只拷 exe |
| 提醒不弹窗 | 检查 `reminder.sound_enabled` 与系统通知权限 |
| 想彻底卸载 | 删除安装目录 + `%APPDATA%\Lumi` |
