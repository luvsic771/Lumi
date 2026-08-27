# -*- mode: python ; coding: utf-8 -*-
"""Lumi PyInstaller 构建配置 —— onefile 单文件版（可选发布形态）。

构建：.venv\\Scripts\\python.exe -m PyInstaller --clean --noconfirm lumi_onefile.spec
产物：dist/Lumi.exe（自解压运行，启动较 onedir 慢，体积大）

注意：onefile 每次启动将依赖解压到系统临时目录（%TEMP%/_MEIxxxxxx），
本应用数据写入 %APPDATA%/Lumi（见 core/paths.py），不受临时目录清理影响。
"""
VERSION = "0.5.0"

a = Analysis(
    ["app/main.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("gui/theme", "gui/theme"),
        ("config/config.example.yaml", "config"),
    ],
    hiddenimports=[
        "core.models",
        "sqlalchemy.dialects.sqlite",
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
    a.binaries,
    a.datas,
    [],
    name="Lumi",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="build/icon.ico",
    version="scripts/version_info.txt",
)
