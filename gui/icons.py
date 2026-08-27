"""程序化生成应用图标（不依赖外部资源文件，便于打包分发）。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap


def create_app_icon(size: int = 64) -> QIcon:
    """生成 Lumi 图标：蓝紫渐变圆角方块 + 白色 L 字样。

    :param size: 图标像素尺寸
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # 蓝紫渐变底色
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#6C5CE7"))  # 紫
    gradient.setColorAt(1.0, QColor("#4A6CF7"))  # 蓝
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    margin = size * 0.06
    painter.drawRoundedRect(
        QRectF(margin, margin, size - 2 * margin, size - 2 * margin),
        size * 0.22,
        size * 0.22,
    )

    # 白色 L 字样
    painter.setPen(QColor("#FFFFFF"))
    font = painter.font()
    font.setPointSizeF(size * 0.34)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "L")
    painter.end()

    return QIcon(pixmap)
