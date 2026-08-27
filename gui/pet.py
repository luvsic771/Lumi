"""Lumi 猫咪 AI 桌宠（Phase 5）。

实现要点：
- 无边框 + 置顶 + 工具窗（不进任务栏）+ 透明背景的 120x120 小窗；
- 纯 QPainter 程序化绘制猫咪（圆脸/耳朵/眼睛/胡须/腮红/铃铛），零外部资源；
- 动画：QTimer 帧循环驱动尾巴摆动与呼吸浮动；QPropertyAnimation 驱动眨眼；
- 交互：拖拽移动；单击/双击随机切换表情（正常/眨眼/打盹zZ/惊讶）；
  右键菜单「显示主窗口 / 退出」。
"""
from __future__ import annotations

import math
import random
from typing import Callable

from PySide6.QtCore import Property, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

# ---- 猫咪配色（与暗色主题协调，亮色猫在深色桌面更醒目） ----
_COLOR_BODY = QColor("#A9B2C7")       # 猫身：浅蓝灰
_COLOR_OUTLINE = QColor("#4A5468")    # 描边
_COLOR_INNER_EAR = QColor("#F2A0B0")  # 内耳粉
_COLOR_BLUSH = QColor(245, 160, 175, 120)  # 腮红（半透明）
_COLOR_NOSE = QColor("#F0839A")       # 鼻子
_COLOR_EYE = QColor("#2B2F3A")        # 眼睛
_COLOR_COLLAR = QColor("#4A6CF7")     # 铃铛项圈（主题主色）
_COLOR_BELL = QColor("#F5C542")       # 铃铛
_COLOR_WHISKER = QColor("#6E7A92")    # 胡须

# 表情轮换顺序（blink 为瞬态，动画结束后回到 normal）
EXPRESSIONS = ("normal", "blink", "sleepy", "surprised")

# 帧循环间隔（毫秒）≈ 30fps
FRAME_MS = 33


class LumiPet(QWidget):
    """桌面猫咪桌宠窗口。"""

    def __init__(
        self,
        show_main: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._show_main = show_main
        self.expression = "normal"      # 当前表情（EXPRESSIONS 之一）
        self._eye_open = 1.0            # 眼睛开合度 0~1（可动画属性）
        self._phase = 0.0               # 动画相位（尾巴/呼吸）
        self._drag_offset: QPoint | None = None
        self._press_global: QPoint | None = None
        self._setup_window()
        self._setup_animations()
        self._position_bottom_right()

    # ---- 窗口基础 ----
    def _setup_window(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # 不进任务栏，悬浮桌面
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # 不抢焦点
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(120, 120)
        self.setWindowTitle("Lumi 桌宠")

    def _position_bottom_right(self) -> None:
        """初始位置：主屏右下角。"""
        screen = QApplication.primaryScreen()
        geom = screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 720)
        self.move(geom.right() - self.width() - 24, geom.bottom() - self.height() - 48)

    # ---- 动画 ----
    def _setup_animations(self) -> None:
        # 眨眼动画：eye_open 1 -> 0.05 -> 1
        from PySide6.QtCore import QPropertyAnimation

        anim = QPropertyAnimation(self, b"eye_open", self)
        anim.setDuration(220)
        anim.finished.connect(self._on_blink_finished)
        self._blink_anim = anim

        # 帧循环
        self._frame_timer = QTimer(self)
        self._frame_timer.setInterval(FRAME_MS)
        self._frame_timer.timeout.connect(self._on_frame)
        self._frame_timer.start()

        # 随机自动眨眼
        self._blink_timer = QTimer(self)
        self._blink_timer.setSingleShot(True)
        self._blink_timer.timeout.connect(self._on_auto_blink)
        self._schedule_blink()

    def _schedule_blink(self) -> None:
        self._blink_timer.start(random.randint(2400, 5200))

    def _on_auto_blink(self) -> None:
        """自动眨眼（打盹/惊讶时跳过，保持表情）。"""
        if self.expression in ("sleepy", "surprised"):
            self._schedule_blink()
            return
        self._start_blink(one_shot=False)

    def _start_blink(self, one_shot: bool = False) -> None:
        """播放一次眨眼动画；one_shot=True 时不重新调度自动眨眼。"""
        anim = self._blink_anim
        anim.stop()
        anim.setKeyValueAt(0.0, 1.0)
        anim.setKeyValueAt(0.5, 0.05)
        anim.setKeyValueAt(1.0, 1.0)
        anim.start()
        if not one_shot:
            self._schedule_blink()

    def _on_blink_finished(self) -> None:
        if self.expression == "blink":
            self.expression = "normal"

    def _on_frame(self) -> None:
        """帧循环：推进动画相位并重绘。"""
        self._phase += 0.13
        self.update()

    # ---- 可动画属性：眼睛开合度 ----
    def get_eye_open(self) -> float:
        return self._eye_open

    def set_eye_open(self, value: float) -> None:
        self._eye_open = max(0.0, min(1.0, value))
        self.update()

    eye_open = Property(float, get_eye_open, set_eye_open)

    # ---- 表情切换 ----
    def _next_expression(self) -> None:
        """按顺序轮换表情：normal -> blink -> sleepy -> surprised -> normal。"""
        order = EXPRESSIONS
        idx = order.index(self.expression) if self.expression in order else 0
        self.expression = order[(idx + 1) % len(order)]
        if self.expression == "blink":
            self._start_blink(one_shot=True)
        self.update()

    # ---- 绘制 ----
    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 呼吸浮动：整体轻微上下
        breath = math.sin(self._phase * 0.7) * 1.4
        painter.translate(0.0, breath)
        self._draw_cat(painter)
        painter.end()

    def _draw_cat(self, p: QPainter) -> None:
        tail_sway = math.sin(self._phase * 1.15) * 4.0
        self._draw_tail(p, tail_sway)
        self._draw_body(p)
        self._draw_ears(p)
        self._draw_face(p)
        self._draw_collar(p)

    def _draw_tail(self, p: QPainter, sway: float) -> None:
        """尾巴：从身体右侧甩出的曲线，随相位摆动。"""
        pen = QPen(_COLOR_BODY, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(QPointF(82, 96))
        path.quadTo(QPointF(98, 88 + sway * 0.3), QPointF(104 + sway, 74))
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_COLOR_OUTLINE)
        p.drawEllipse(QPointF(104 + sway, 74), 4.2, 4.2)  # 尾尖

    def _draw_body(self, p: QPainter) -> None:
        """身体：圆润椭圆 + 两只前爪。"""
        p.setPen(QPen(_COLOR_OUTLINE, 2.2))
        p.setBrush(_COLOR_BODY)
        p.drawEllipse(QRect(36, 78, 48, 38))       # 身体
        # 前爪
        p.drawEllipse(QRect(44, 104, 16, 14))
        p.drawEllipse(QRect(62, 104, 16, 14))
        # 爪缝线
        p.setPen(QPen(_COLOR_OUTLINE, 1.4))
        for x in (50, 55, 68, 73):
            p.drawLine(x, 106, x, 112)

    def _draw_ears(self, p: QPainter) -> None:
        """耳朵：外耳三角 + 内耳粉三角。"""
        p.setPen(QPen(_COLOR_OUTLINE, 2.2))
        p.setBrush(_COLOR_BODY)
        left = QPainterPath()
        left.moveTo(36, 40)
        left.lineTo(45, 12)
        left.lineTo(58, 32)
        left.closeSubpath()
        p.drawPath(left)
        right = QPainterPath()
        right.moveTo(84, 40)
        right.lineTo(75, 12)
        right.lineTo(62, 32)
        right.closeSubpath()
        p.drawPath(right)
        # 内耳
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_COLOR_INNER_EAR)
        p.drawEllipse(QRect(42, 26, 9, 8))
        p.drawEllipse(QRect(69, 26, 9, 8))

    def _draw_face(self, p: QPainter) -> None:
        """脸部：圆脸 + 眼睛/腮红/鼻子/嘴/胡须。"""
        p.setPen(QPen(_COLOR_OUTLINE, 2.2))
        p.setBrush(_COLOR_BODY)
        p.drawEllipse(QRect(30, 28, 60, 54))       # 大圆脸

        # 眼睛
        self._draw_eyes(p)
        # 腮红
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_COLOR_BLUSH)
        p.drawEllipse(QRect(36, 56, 14, 9))
        p.drawEllipse(QRect(70, 56, 14, 9))
        # 鼻子
        p.setBrush(_COLOR_NOSE)
        nose = QPainterPath()
        nose.moveTo(57, 55)
        nose.lineTo(63, 55)
        nose.lineTo(60, 60)
        nose.closeSubpath()
        p.drawPath(nose)
        # 嘴（小 w 形）
        p.setPen(QPen(_COLOR_OUTLINE, 1.6))
        mouth = QPainterPath()
        mouth.moveTo(53, 62)
        mouth.quadTo(56, 67, 60, 63)
        mouth.quadTo(64, 67, 67, 62)
        p.drawPath(mouth)
        # 胡须
        p.setPen(QPen(_COLOR_WHISKER, 1.3))
        for dy in (-6, 0, 6):
            p.drawLine(40, 52 + dy, 22, 48 + dy)
            p.drawLine(80, 52 + dy, 98, 48 + dy)

    def _draw_eyes(self, p: QPainter) -> None:
        """按表情绘制眼睛：正常/眨眼/打盹/惊讶。"""
        if self.expression == "sleepy":
            p.setPen(QPen(_COLOR_OUTLINE, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for cx in (47, 73):
                p.drawArc(cx - 5, 46, 10, 12, 30 * 16, 120 * 16)  # 下弯闭眼
            self._draw_zzz(p)
        elif self.expression == "surprised":
            p.setPen(QPen(_COLOR_OUTLINE, 1.8))
            p.setBrush(QColor("#FFFFFF"))
            for cx in (47, 73):
                p.drawEllipse(QRect(cx - 7, 42, 14, 16))
            p.setBrush(_COLOR_EYE)
            for cx in (47, 73):
                p.drawEllipse(QRect(cx - 3, 46, 6, 8))
        else:
            # 正常 / 眨眼：按 eye_open 控制高度
            ry = max(0.7, 4.6 * self._eye_open)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_COLOR_EYE)
            for cx in (47, 73):
                p.drawEllipse(QPointF(cx, 50), 4.4, ry)
            if self._eye_open > 0.35:  # 眼睛睁开时的高光
                p.setBrush(QColor("#FFFFFF"))
                for cx in (47, 73):
                    p.drawEllipse(QPointF(cx - 1.5, 48), 1.4, 1.4)

    def _draw_zzz(self, p: QPainter) -> None:
        """打盹气泡：z / Z 轻轻浮动。"""
        font = QFont("Segoe UI", 10)
        font.setBold(True)
        p.setFont(font)
        a1 = int(120 + 100 * math.sin(self._phase * 1.6))
        a2 = int(120 + 100 * math.sin(self._phase * 1.6 + 1.2))
        c1 = QColor(180, 190, 215, max(60, a1))
        c2 = QColor(180, 190, 215, max(60, a2))
        p.setPen(c1)
        p.drawText(QRect(78, 18, 30, 20), Qt.AlignmentFlag.AlignCenter, "z")
        p.setPen(c2)
        p.drawText(QRect(86, 4, 30, 20), Qt.AlignmentFlag.AlignCenter, "Z")

    def _draw_collar(self, p: QPainter) -> None:
        """项圈 + 铃铛（AI 主题蓝项圈）。"""
        p.setPen(QPen(_COLOR_COLLAR, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(45, 70, 75, 70)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_COLOR_BELL)
        p.drawEllipse(QPointF(60, 73), 4.5, 4.5)
        p.setPen(QPen(QColor("#8A6A10"), 1.2))
        p.drawLine(57, 75, 63, 75)

    # ---- 拖拽与点击 ----
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = (
                self._press_global - self.frameGeometry().topLeft()
            )
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            moved = (
                event.globalPosition().toPoint() - self._press_global
            ).manhattanLength() if self._press_global is not None else 999
            if moved <= 4:  # 未拖动 = 单击 -> 切换表情
                self._next_expression()
            self._drag_offset = None
            self._press_global = None
        super().mouseReleaseEvent(event)

    # ---- 右键菜单 ----
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = QMenu(self)
        show_action = menu.addAction("显示主窗口")
        if self._show_main is not None:
            show_action.triggered.connect(self._show_main)
        else:
            show_action.setEnabled(False)
        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(QApplication.instance().quit)
        menu.exec(event.globalPos())

    # ---- 生命周期 ----
    def closeEvent(self, event) -> None:  # noqa: ANN001
        self._frame_timer.stop()
        self._blink_timer.stop()
        self._blink_anim.stop()
        super().closeEvent(event)
