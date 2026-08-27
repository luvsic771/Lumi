import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"   # 强制覆盖
from PySide6.QtWidgets import QApplication
from core.config import Config, DatabaseConfig
from app.app_context import AppContext

def test_step1(tmp_path):
    app = QApplication.instance() or QApplication([])
    ctx = AppContext.create(Config(database=DatabaseConfig(path=str(tmp_path / "t.db"))))
    assert ctx.engine is not None

def test_step2(tmp_path):
    app = QApplication.instance() or QApplication([])
    ctx = AppContext.create(Config(database=DatabaseConfig(path=str(tmp_path / "t2.db"))))
    from gui.main_window import MainWindow
    w = MainWindow(ctx)
    assert w.windowTitle() == "Lumi"
    w.close()
