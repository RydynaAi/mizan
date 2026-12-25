<#
  Mizan one-click launcher for Windows 10/11. Free, no account and no API key.

  1. Installs uv (Python manager) and Ollama (local model runner) if they are missing,
     using their official installers.
  2. Starts Ollama and downloads the model once (qwen3:4b by default, about 2.5 GB).
  3. Installs Mizan's Python packages (first run only, a few minutes).
  4. Opens Mizan in your browser at http://127.0.0.1:7860 with unlimited live analysis.

  Options:  -Lite                least disk space (about 7 GB instead of 12 GB): the small
                                 qwen3:1.7b model, a simple statistical price forecast
                                 instead of Kronos, and no news-sentiment model
            -Model qwen3:1.7b   smaller and faster model
            -Port 7861           another port
  Everything stays on this computer; the server only listens on 127.0.0.1.
#>
param(
    [string]$Model = "",
    [int]$Port = 7860,
    [switch]$Lite
)
if (-not $Model) {
    $Model = if ($env:MIZAN_MODEL) { $env:MIZAN_MODEL } elseif ($Lite) { "qwen3:1.7b" } else { "qwen3:4b" }
}
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $Root

function Say($text) { Write-Host "`n==> $text" -ForegroundColor Green }
function Have($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }
function Add-ToPath($dir) {
    if ((Test-Path $dir) -and -not ($env:Path -split ";" -contains $dir)) { $env:Path = "$dir;$env:Path" }
}

# --- disk space ---------------------------------------------------------------------------
# Rough sizes in GB: Ollama app 4.5 (+2 while its installer is downloaded), model 1.4-2.6,
# Python packages 0.6 (lite) or 2.5 (with PyTorch, Kronos and the sentiment models).
function Free-GB($path) {
    $drive = (Get-Item $path).PSDrive
    [math]::Round((Get-PSDrive $drive.Name).Free / 1GB, 1)
}
$ollamaHere = (Get-Command ollama -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"))
$needOllama = if ($ollamaHere) { 0 } else { 6.5 }
$needModel = if ($Model -match "1\.7b|0\.6b") { 1.5 } else { 2.7 }
$needPython = if ($Lite) { 0.8 } else { 2.8 }
$need = $needOllama + $needModel + $needPython
$free = Free-GB $env:LOCALAPPDATA
if ($free -lt $need) {
    Write-Host "`nNot enough disk space on drive $((Get-Item $env:LOCALAPPDATA).PSDrive.Name): $free GB free, about $need GB needed." -ForegroundColor Red
    if (-not $Lite) { Write-Host "Try the light setup, which needs about $($needOllama + 1.5 + 0.8) GB:  Start-Mizan.bat -Lite" -ForegroundColor Yellow }
    Write-Host "Or free space: empty the Recycle Bin, run Disk Cleanup, and delete the folders %TEMP%\WinGet and %TEMP%\OllamaSetup.exe if they are there." -ForegroundColor Yellow
    exit 1
}

# --- uv ---------------------------------------------------------------------------------
Add-ToPath (Join-Path $env:USERPROFILE ".local\bin")
if (-not (Have "uv")) {
    Say "Installing uv (official installer from astral.sh)"
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    # Use the new uv in this same window, without a restart.
    Add-ToPath (Join-Path $env:USERPROFILE ".local\bin")
    Add-ToPath (Join-Path $env:USERPROFILE ".cargo\bin")
    if (-not (Have "uv")) { throw "uv did not install. Close this window and run Start-Mizan.bat again." }
}

# --- Ollama -----------------------------------------------------------------------------
Add-ToPath (Join-Path $env:LOCALAPPDATA "Programs\Ollama")
function Install-OllamaDirect {
    # Official installer from ollama.com. It is only run if Windows confirms it carries a
    # valid code signature from Ollama, so a damaged or tampered download is refused.
    $setup = Join-Path $env:TEMP "OllamaSetup.exe"
    Say "Downloading Ollama from ollama.com (about 2 GB)"
    Invoke-WebRequest https://ollama.com/download/OllamaSetup.exe -OutFile $setup
    $sig = Get-AuthenticodeSignature $setup
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Ollama") {
        Remove-Item $setup -Force -ErrorAction SilentlyContinue
        throw "The Ollama download is not signed by Ollama ($($sig.Status)); not running it."
    }
    Say "Running the Ollama installer (signed by Ollama)"
    Start-Process $setup -Wait
    Remove-Item $setup -Force -ErrorAction SilentlyContinue
}

if (-not (Have "ollama")) {
    Say "Installing Ollama"
    $viaWinget = $false
    if (Have "winget") {
        # winget refuses the download when its catalogue hash is out of date; never skip that check.
        winget install --exact --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
        $viaWinget = ($LASTEXITCODE -eq 0)
        if (-not $viaWinget) { Write-Host "winget could not install Ollama; using the official download instead." -ForegroundColor Yellow }
    }
    Add-ToPath (Join-Path $env:LOCALAPPDATA "Programs\Ollama")
    if (-not (Have "ollama")) { Install-OllamaDirect }
    Add-ToPath (Join-Path $env:LOCALAPPDATA "Programs\Ollama")
    if (-not (Have "ollama")) { throw "Ollama did not install. Install it from https://ollama.com/download and run this again." }
}

function Ollama-Up {
    try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 2 | Out-Null; return $true }
    catch { return $false }
}
if (-not (Ollama-Up)) {
    Say "Starting Ollama"
    Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 60 -and -not (Ollama-Up); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Ollama-Up)) { throw "Ollama is not answering on port 11434. Open the Ollama app and try again." }
}

$installed = (ollama list) -join "`n"
if ($installed -notmatch [regex]::Escape($Model)) {
    Say "Downloading the model $Model (once; this can take a while)"
    ollama pull $Model
    if ($LASTEXITCODE -ne 0) { throw "Could not download $Model. Check the internet connection and try again." }
}

# --- Mizan ------------------------------------------------------------------------------
Say "Preparing Mizan (the first run downloads its Python packages)"
# Python 3.12 is what Mizan is tested with on Windows; uv downloads it if needed.
if ($Lite) { uv sync --python 3.12 --extra ui } else { uv sync --python 3.12 --extra ui --extra ml }
if ($LASTEXITCODE -ne 0) { throw "Installing Mizan's packages failed." }

$env:MIZAN_LLM__PROVIDER = "ollama"
$env:MIZAN_LLM__MODEL = $Model
$env:MIZAN_LLM__TIMEOUT_S = "1800"        # a laptop CPU can take minutes per step
$env:MIZAN_LLM__OLLAMA_NUM_CTX = "16384"  # room for the full report
$env:MIZAN_FORECAST__DEVICE = "cpu"
if ($Lite) {
    $env:MIZAN_FORECAST__ENGINE = "bootstrap"
    $env:MIZAN_SENTIMENT__ENABLED = "false"
}
$env:GRADIO_ANALYTICS_ENABLED = "False"

Say "Starting Mizan. The browser opens by itself when it is ready (up to a minute the first time)."
uv run --no-sync mizan serve --port $Port
if ($LASTEXITCODE -ne 0) {
    Write-Host "`nMizan stopped with an error (code $LASTEXITCODE). Please send a screenshot of this window." -ForegroundColor Red
    exit $LASTEXITCODE
}
