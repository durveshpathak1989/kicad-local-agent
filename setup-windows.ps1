# KiCad Local Agent - Windows installer / first-run setup.
# Run from PowerShell:  powershell -ExecutionPolicy Bypass -File setup-windows.ps1
$ErrorActionPreference = "Continue"
$Log = Join-Path $PSScriptRoot "install.log"
Start-Transcript -Path $Log

Write-Host "KiCad Local Agent setup (Windows)"
Write-Host "================================="

function Have($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

# --- Python (required)
if (-not (Have "python")) {
    if (Have "winget") {
        Write-Host "Installing Python via winget..."
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
    } else {
        Write-Host "ERROR: Install Python from https://www.python.org/downloads/ then re-run."
        Stop-Transcript; exit 1
    }
}
python --version

# --- KiCad (required for ERC/DRC)
$KicadPaths = @("C:\Program Files\KiCad\9.0\bin\kicad-cli.exe",
                "C:\Program Files\KiCad\8.0\bin\kicad-cli.exe",
                "C:\Program Files\KiCad\7.0\bin\kicad-cli.exe")
$Kicad = $KicadPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Kicad -and -not (Have "kicad-cli")) {
    if (Have "winget") {
        Write-Host "Installing KiCad via winget (large download)..."
        winget install --id KiCad.KiCad -e --accept-source-agreements --accept-package-agreements
        $Kicad = $KicadPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
    } else {
        Write-Host "WARNING: KiCad not found - ERC/DRC will be skipped. https://www.kicad.org/download/windows/"
    }
}
if ($Kicad) { Write-Host "KiCad CLI: $Kicad"; & $Kicad --version }

# --- Ollama (optional)
if (-not (Have "ollama")) {
    $reply = Read-Host "Install Ollama for local-AI interpretation? [y/N]"
    if ($reply -match "^[yY]") {
        if (Have "winget") { winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements }
        else { Write-Host "Install from https://ollama.com/download" }
    } else { Write-Host "Skipping Ollama - deterministic interpreter will be used." }
}
if (Have "ollama") {
    $model = if ($env:OLLAMA_MODEL) { $env:OLLAMA_MODEL } else { "qwen2.5-coder:7b" }
    $reply = Read-Host "Download the $model model (~4.7 GB)? [y/N]"
    if ($reply -match "^[yY]") { ollama pull $model }
}

# --- Verify library data + self-test
if (-not (Test-Path (Join-Path $PSScriptRoot "libdata\SOURCES.json"))) {
    Write-Host "ERROR: libdata missing - re-clone the repository."
    Stop-Transcript; exit 1
}
Write-Host "Running generation self-test..."
python (Join-Path $PSScriptRoot "launcher.py") --selftest

Write-Host ""
Write-Host "Setup complete. Start the app with:  start-windows.bat"
Stop-Transcript
