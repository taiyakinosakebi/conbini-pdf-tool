$ErrorActionPreference = "Stop"

$pyinstaller = ".\.venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $pyinstaller)) {
    $pyinstaller = "pyinstaller"
}

& $pyinstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name "ConbiniPdfTool" `
    --paths "." `
    --exclude-module "PySide6.QtWebEngineCore" `
    --exclude-module "PySide6.QtWebEngineWidgets" `
    --exclude-module "PySide6.QtWebEngineQuick" `
    --exclude-module "PySide6.Qt3DCore" `
    --exclude-module "PySide6.Qt3DRender" `
    --exclude-module "PySide6.QtMultimedia" `
    --exclude-module "PySide6.QtMultimediaWidgets" `
    --exclude-module "PySide6.QtQml" `
    --exclude-module "PySide6.QtQuick" `
    --exclude-module "PySide6.QtSql" `
    --exclude-module "PySide6.QtCharts" `
    --exclude-module "PySide6.QtDataVisualization" `
    --exclude-module "PySide6.QtNetwork" `
    --exclude-module "PySide6.QtOpenGL" `
    --exclude-module "PySide6.QtPdf" `
    --exclude-module "PySide6.QtPdfWidgets" `
    --exclude-module "onnxruntime" `
    --exclude-module "networkx" `
    --exclude-module "numpy" `
    --exclude-module "pymupdf4llm" `
    --exclude-module "pymupdf_layout" `
    --exclude-module "pytest" `
    src\main.py

# 配布パッケージにライセンス文書とREADMEを同梱（AGPL-3.0 / LGPL-3.0 準拠）
$distDir = "dist\ConbiniPdfTool"
Copy-Item -Path "LICENSE", "THIRD_PARTY_LICENSES.md", "README.md" -Destination $distDir -Force
if (Test-Path "licenses") {
    Copy-Item -Path "licenses" -Destination (Join-Path $distDir "licenses") -Recurse -Force
}

Write-Host "Build complete: $distDir\ConbiniPdfTool.exe"
