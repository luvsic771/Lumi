"""Lumi 程序入口。

Phase 1 (M1)：加载配置并显示占位窗口，验证 PySide6 环境可用。
后续里程碑将替换为完整主窗口（gui.main_window）。
"""
import sys

from PySide6.QtWidgets import QApplication, QLabel, QWidget

from core.config import load_config


def create_app(argv: list[str]) -> tuple[QApplication, QWidget]:
    """创建 QApplication 与占位主窗口。"""
    config = load_config()
    app = QApplication(argv)
    app.setApplicationName(config.app.name)
    app.setApplicationDisplayName(config.app.name)

    # TODO(M3): 替换为 gui.main_window.MainWindow
    window = QWidget()
    window.setWindowTitle(config.app.name)
    window.setMinimumSize(400, 300)
    label = QLabel(f"{config.app.name} - 工程初始化完成", window)
    label.move(60, 120)
    window.show()
    return app, window


def main() -> int:
    """程序主入口，返回进程退出码。"""
    app, _window = create_app(sys.argv)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
