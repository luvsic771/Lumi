# -*- mode: python ; coding: utf-8 -*-
"""Lumi PyInstaller 构建配置 —— onedir 目录版（主发布形态）。

构建：.venv\\Scripts\\python.exe -m PyInstaller --clean --noconfirm lumi.spec
产物：dist/Lumi/Lumi.exe（含 _internal/ 依赖目录）

说明：
- 入口 app/main.py；console=False 即 --noconsole（无控制台窗口）；
- datas 打包只读资源：gui/theme/*.qss（QSS 主题）、config/config.example.yaml
  （首启自动生成用户 config.yaml 的模板）；
- hiddenimports 防御性覆盖：core.models（SQLAlchemy 模型注册）、sqlite 方言；
- 版本资源 scripts/version_info.txt 与 core/version.py 的 APP_VERSION 保持一致。
"""
VERSION = "0.5.0"

a = Analysis(
    ["app/main.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("gui/theme", "gui/theme"),              # QSS 主题（只读资源）
        ("config/config.example.yaml", "config"),  # config.yaml 生成模板
    ],
    hiddenimports=[
        "core.models",                # 确保模型类注册进 Base.metadata（建表幂等）
        "sqlalchemy.dialects.sqlite",  # SQLite 方言显式覆盖
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Lumi",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,               # --noconsole：隐藏控制台窗口
    icon="build/icon.ico",       # 程序化绘制的应用图标
    version="scripts/version_info.txt",  # Windows 文件版本信息
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Lumi",
)
