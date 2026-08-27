<#
.SYNOPSIS
    Lumi PyInstaller 打包脚本（Phase 5 发布，release/v0.5.0）。

.DESCRIPTION
    幂等执行：清理 build/ dist/ -> 生成图标 build/icon.ico -> PyInstaller 打包。
    默认产出 onedir 目录版 dist/Lumi/Lumi.exe（主发布形态）；
    -OneFile 追加产出单文件版 dist/Lumi.exe。

    说明：
    - 构建配置见 lumi.spec / lumi_onefile.spec（已提交仓库，可复现构建）；
    - 运行时数据（config.yaml / SQLite）写入 %APPDATA%/Lumi（core/paths.py），
      与 onedir/onefile 形态无关，均不会落入临时目录；
    - 图标由 scripts/make_icon.py 程序化绘制（复用 gui/icons.py 视觉）。

.EXAMPLE
    .\scripts\build.ps1             # 仅 onedir 目录版
    .\scripts\build.ps1 -OneFile    # onedir + onefile 两种形态
#>
param(
    [switch]$OneFile
)

# 注意：勿用 'Stop' —— Windows PowerShell 5.1 会把原生命令的 stderr 输出
# （如 Qt 的 QFontDatabase 警告）当作终止错误，导致图标步骤/打包中途失败。
# 失败检测依赖下方显式的 $LASTEXITCODE 检查。
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) {
    throw "未找到虚拟环境 Python: $Py（请先运行 .\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller pillow）"
}

Write-Host '==> [1/3] 幂等清理 build/ dist/'
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $Root 'build'), (Join-Path $Root 'dist')
New-Item -ItemType Directory -Force -Path (Join-Path $Root 'build') | Out-Null

Write-Host '==> [2/3] 生成应用图标 build/icon.ico（复用 gui/icons.py 绘制）'
& $Py (Join-Path $Root 'scripts\make_icon.py') (Join-Path $Root 'build\icon.ico')
if ($LASTEXITCODE -ne 0) { throw '图标生成失败' }

Write-Host '==> [3/3] PyInstaller 打包（onedir 目录版 -> dist\Lumi\）'
& $Py -m PyInstaller --clean --noconfirm (Join-Path $Root 'lumi.spec')
if ($LASTEXITCODE -ne 0) { throw 'onedir 打包失败' }

if ($OneFile) {
    Write-Host '==> [附加] PyInstaller 打包（onefile 单文件版 -> dist\Lumi.exe）'
    & $Py -m PyInstaller --clean --noconfirm (Join-Path $Root 'lumi_onefile.spec')
    if ($LASTEXITCODE -ne 0) { throw 'onefile 打包失败' }
}

Write-Host ''
Write-Host '打包完成，产物清单：'
Get-ChildItem (Join-Path $Root 'dist') | Select-Object Name, @{N='Size(MB)';E={[math]::Round($_.Length/1MB,1)}}, LastWriteTime | Format-Table -AutoSize
