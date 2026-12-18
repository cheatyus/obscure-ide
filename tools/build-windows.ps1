param([string]$Python = "python")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    # Use a local, disposable environment. No system-wide changes.
    $venv = Join-Path $root ".build-venv"
    if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
        & $Python -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw "Nao foi possivel criar o ambiente de build." }
    }
    $buildPython = Join-Path $venv "Scripts\python.exe"
    & $buildPython -m pip install --no-cache-dir --only-binary=:all: pyinstaller==6.22.3
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar PyInstaller no ambiente local." }
    $options = @('--noconfirm', '--onedir', '--windowed', '--name', 'Obscure',
        '--add-data', 'code-oss\LICENSE.txt:code-oss',
        '--add-data', 'code-oss\extensions\theme-defaults\themes\dark_plus.json:code-oss/extensions/theme-defaults/themes',
        '--add-data', 'code-oss\extensions\theme-defaults\themes\dark_vs.json:code-oss/extensions/theme-defaults/themes',
        'app\editor.py')
    & $buildPython -m PyInstaller @options
    if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar Obscure.exe." }
    Write-Output "Build pronta: dist\Obscure\Obscure.exe"
} finally {
    Pop-Location
}
