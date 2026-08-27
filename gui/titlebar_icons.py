"""程序化生成的圆润填充式标题栏图标（无外部资源，便于打包）。

风格：Windows 11 / 圆润填充（rounded filled），与 Lumi 蓝紫暗色主题协调。
提供 置顶(图钉) / 最小化(横线) / 关闭(X)，均以圆角填充形状绘制。
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap

# 默认图标颜色（正常态与关闭态）
_ICON_NORMAL = "#9AA1B5"   # 次级灰
_ICON_ACCENT = "#8B9CF8"   # 选中/置顶态蓝紫
_ICON_CLOSE = "#FFFFFF"    # 关闭（红色悬停底上仍清晰）


def _pixmap(size: int, draw) -> QPixmap:
    """创建透明底、抗锯齿的图标画布。draw(painter, size) 负责绘制。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw(painter, size)
    painter.end()
    return pm


def _rounded_bar(painter: QPainter, cx, cy, length, thickness, radius_ratio=0.5, color=QColor(_ICON_NORMAL)) -> None:
    """画一根圆润填充的横条/竖条（中心 cx,cy，长度 length，粗细 thickness）。"""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    half_len = length / 2
    half_th = thickness / 2
    rect = QRectF(cx - half_len, cy - half_th, length, thickness)
    painter.drawRoundedRect(rect, thickness * radius_ratio, thickness * radius_ratio)


def pin_icon(color: str = _ICON_NORMAL, size: int = 22) -> QIcon:
    """置顶图钉：上方圆头 + 向下收尖的钉身（圆润填充）。"""
    c = QColor(color)

    def draw(p: QPainter, s: int) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        # 圆头（钉帽）
        head_r = 0.155 * s
        head_cx, head_cy = 0.5 * s, 0.29 * s
        p.drawEllipse(QRectF(head_cx - head_r, head_cy - head_r, head_r * 2, head_r * 2))
        # 钉身（自上而下收尖的三角）
        body = QPainterPath()
        body.moveTo(0.5 * s - 0.065 * s, 0.40 * s)
        body.lineTo(0.5 * s + 0.065 * s, 0.40 * s)
        body.lineTo(0.5 * s, 0.86 * s)
        p.drawPath(body)
        # 钉帽下方的横杠（握持部，增强可读性）
        _rounded_bar(p, 0.5 * s, 0.435 * s, 0.20 * s, 0.055 * s, color=c)

    return QIcon(_pixmap(size, draw))


def minimize_icon(color: str = _ICON_NORMAL, size: int = 22) -> QIcon:
    """最小化：一条居中的圆润横线。"""
    c = QColor(color)

    def draw(p: QPainter, s: int) -> None:
        _rounded_bar(p, 0.5 * s, 0.5 * s, 0.42 * s, 0.06 * s, color=c)

    return QIcon(_pixmap(size, draw))


def close_icon(color: str = _ICON_CLOSE, size: int = 22) -> QIcon:
    """关闭：两条交叉的圆润斜杠组成 X（填充式）。"""
    c = QColor(color)

    def draw(p: QPainter, s: int) -> None:
        p.save()
        p.translate(0.5 * s, 0.5 * s)
        p.rotate(45)
        _rounded_bar(p, 0.0, 0.0, 0.40 * s, 0.065 * s, color=c)
        p.rotate(90)
        _rounded_bar(p, 0.0, 0.0, 0.40 * s, 0.065 * s, color=c)
        p.restore()

    return QIcon(_pixmap(size, draw))


def back_icon(color: str = _ICON_NORMAL, size: int = 22) -> QIcon:
    """返回：一条左向圆润箭头（填充式），用于便签"保存并返回"。"""
    c = QColor(color)

    def draw(p: QPainter, s: int) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        # 横向杆
        _rounded_bar(p, 0.54 * s, 0.5 * s, 0.34 * s, 0.075 * s, color=c)
        # 箭头三角（朝左）
        tri = QPainterPath()
        tri.moveTo(0.20 * s, 0.5 * s)
        tri.lineTo(0.44 * s, 0.32 * s)
        tri.lineTo(0.44 * s, 0.68 * s)
        p.drawPath(tri)

    return QIcon(_pixmap(size, draw))
