"""生成 Lumi 应用图标 .ico（构建期工具，不随程序分发）。

复用 gui/icons.py 的程序化绘制逻辑（蓝紫渐变圆角方块 + 白色 L），
用 Qt 渲染多尺寸 PNG，再手工组装为多分辨率 ICO（16~256px）——
零第三方依赖（ICO 采用 Vista+ PNG 压缩条目，直接嵌入 PNG 数据）。

用法::

    .\\.venv\\Scripts\\python.exe scripts/make_icon.py [输出路径]

默认输出 build/icon.ico，供 PyInstaller exe 图标与安装包使用。
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QSize
from PySide6.QtGui import QGuiApplication, QIcon

# 项目根目录：scripts/make_icon.py -> Lumi/
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ICO 尺寸集合（16/24/32/48/64/128/256，Windows 按场景取用）
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _render_png_bytes(size: int) -> bytes:
    """按指定尺寸渲染图标 PNG 字节（复用 gui/icons.create_app_icon 视觉）。"""
    sys.path.insert(0, str(PROJECT_ROOT))
    from gui.icons import create_app_icon

    icon: QIcon = create_app_icon(size)
    pixmap = icon.pixmap(QSize(size, size))
    if pixmap.isNull() or pixmap.size().width() != size:
        raise RuntimeError(f"图标渲染失败: size={size}")

    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    if not pixmap.toImage().save(buf, "PNG"):
        raise RuntimeError(f"PNG 编码失败: size={size}")
    return bytes(ba.data())


def _assemble_ico(png_by_size: dict[int, bytes]) -> bytes:
    """手工组装 ICO 文件（ICONDIR + ICONDIRENTRY[] + PNG 数据块）。"""
    sizes = sorted(png_by_size)
    header = struct.pack("<HHH", 0, 1, len(sizes))  # reserved=0, type=1(icon)
    entries = b""
    blobs = b""
    offset = 6 + 16 * len(sizes)  # 目录头 + 全部条目后的数据起始
    for size in sizes:
        dim = 0 if size >= 256 else size  # 256 由 0 表示（Windows 约定）
        data = png_by_size[size]
        entries += struct.pack(
            "<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset
        )
        blobs += data
        offset += len(data)
    return header + entries + blobs


def main() -> int:
    """入口：解析输出路径并生成 ICO。"""
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else PROJECT_ROOT / "build" / "icon.ico"
    out.parent.mkdir(parents=True, exist_ok=True)

    # 无头环境（CI/脚本）下强制 offscreen，避免弹出窗口
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QGuiApplication.instance() or QGuiApplication([])

    pngs = {s: _render_png_bytes(s) for s in ICON_SIZES}
    out.write_bytes(_assemble_ico(pngs))
    print(
        f"[make_icon] 多尺寸 ICO（{len(pngs)} 档: "
        f"{'/'.join(str(s) for s in ICON_SIZES)}px）-> {out} "
        f"({out.stat().st_size} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
