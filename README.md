# Lumi — AI 桌面助手

基于 Python + PySide6 + LLM + Agent + MCP 的个人 AI 桌面助手（Windows）。

## 开发路线

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0 | 工程初始化 | ✅ |
| Phase 1 | MVP：现代 UI、便签、Todo、SQLite、提醒、番茄钟 | 进行中 |
| Phase 2 | AI 能力：DeepSeek 聊天、自然语言建任务 | 待开发 |
| Phase 3 | Agent：LangGraph + 工具调用 | 待开发 |
| Phase 4 | MCP 扩展：文件 / GitHub / 知识库 | 待开发 |
| Phase 5 | 桌宠、动画、PyInstaller 打包 | 待开发 |

## 快速开始

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# 2. 运行
python -m app.main

# 3. 运行测试
pytest
```

## 目录结构

详见 `docs/ARCHITECTURE.md`。
