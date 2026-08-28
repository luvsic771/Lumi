"""Lumi 程序入口。

装配流程：加载配置 -> 初始化数据库上下文 -> 创建 QApplication -> 加载主题
（含字体：思源黑体/Inter + 字号缩放）-> 跨天检测 -> 显示主窗口。
"""
import sys

from PySide6.QtWidgets import QApplication

from app.app_context import AppContext
from core.config import load_config
from core.theme import load_qss
from core.version import APP_VERSION
from gui.main_window import MainWindow


def main() -> int:
    """程序主入口，返回进程退出码。"""
    config = load_config()
    context = AppContext.create(config)
    # V2：启动时检测跨天（归档昨天/初始化今天），不丢数据；关闭期间跨天也在此恢复
    context.day_manager.ensure_today()

    app = QApplication(sys.argv)
    app.setApplicationName(config.app.name)
    app.setApplicationDisplayName(config.app.name)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")  # 统一跨平台风格，保证 QSS 表现一致
    # V2.1：主题 + 字体（思源黑体/Inter + 字号缩放）统一经 core.theme 加载
    app.setStyleSheet(load_qss(
        theme=config.app.theme,
        font_family=config.app.font_family,
        font_scale=config.app.font_scale,
    ))

    window = MainWindow(context)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
