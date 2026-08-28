"""Lumi 程序入口。

装配流程：加载配置 -> 初始化数据库上下文 -> 创建 QApplication -> 加载主题 -> 显示主窗口。
"""
import sys

from PySide6.QtWidgets import QApplication

from app.app_context import AppContext
from core.config import load_config
from core.paths import resource_dir
from core.version import APP_VERSION
from gui.main_window import MainWindow

# 主题 QSS 为只读打包资源：开发模式位于项目根，打包后位于解包目录（sys._MEIPASS）。
THEME_DIR = resource_dir() / "gui" / "theme"


def load_theme_stylesheet(theme: str) -> str:
    """加载主题 QSS；未知主题名回退暗色。"""
    name = theme if theme in ("dark", "light") else "dark"
    qss_path = THEME_DIR / f"{name}.qss"
    return qss_path.read_text(encoding="utf-8")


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
    app.setStyleSheet(load_theme_stylesheet(config.app.theme))

    window = MainWindow(context)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
