param([string]$Python = "python", [switch]$BuildFrontend)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if ($BuildFrontend) {
        Push-Location (Join-Path $root "ui")
        try {
            & npm.cmd ci
            if ($LASTEXITCODE -ne 0) { throw "Falha preparando as dependencias da interface." }
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw "Falha compilando a interface." }
        } finally { Pop-Location }
    }
    if (-not (Test-Path "ui/dist/index.html")) { throw "Gere ui/dist com -BuildFrontend antes de empacotar." }
    $venv = Join-Path $root ".build-venv"
    $buildPython = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path $buildPython)) {
        & $Python -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw "Falha criando o ambiente Python isolado." }
    }
    $wheel = Join-Path $PSScriptRoot "wheels\proxy_tools-0.1.0-py3-none-any.whl"
    $expected = "6f540c696730560c3023215b9eca12aefce26a0084013f7e8840fd92a6622271"
    if (Test-Path -LiteralPath $wheel -PathType Leaf) {
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $wheel).Hash -ne $expected) {
            throw "Wheel proxy_tools nao corresponde ao SHA-256 esperado."
        }
    } else {
        # A source checkout does not include third-party wheels. Build only the
        # pinned, hash-verified PyPI sdist into an isolated temporary directory.
        $wheelBuild = Join-Path $venv ("proxy-wheel-" + [guid]::NewGuid().ToString("N"))
        & $buildPython -m pip wheel --no-cache-dir --no-deps --require-hashes --wheel-dir $wheelBuild -r (Join-Path $PSScriptRoot "proxy-tools-build.txt")
        if ($LASTEXITCODE -ne 0) { throw "Falha preparando proxy_tools a partir da distribuicao-fonte verificada." }
        $wheel = Join-Path $wheelBuild "proxy_tools-0.1.0-py3-none-any.whl"
        if (-not (Test-Path -LiteralPath $wheel -PathType Leaf)) { throw "Wheel de proxy_tools nao encontrado apos a compilacao." }
    }
    & $buildPython -m pip install --no-cache-dir --only-binary=:all: $wheel -r app/requirements.txt pyinstaller==6.22.3
    if ($LASTEXITCODE -ne 0) { throw "Falha instalando dependencias no ambiente isolado." }
    $options = @('--noconfirm','--onedir','--windowed','--name','Obscure',
        '--collect-all','webview','--collect-all','winpty','--copy-metadata','PyJWT','--copy-metadata','cryptography','--exclude-module','PyQt5','--exclude-module','PyQt6',
        '--exclude-module','PySide2','--exclude-module','PySide6','--exclude-module','cefpython3',
        '--add-data','ui\dist:ui/dist','--add-data','code-oss:code-oss','--add-data','notices:notices',
        'app\main.py')
    & $buildPython -m PyInstaller @options
    if ($LASTEXITCODE -ne 0) { throw "Falha criando Obscure.exe." }
    Write-Output "Build pronta: dist\Obscure\Obscure.exe"
} finally { Pop-Location }
