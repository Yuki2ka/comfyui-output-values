# Run the patched ComfyUI frontend from source against a live ComfyUI.
#
# ComfyUI installations only contain the *built* frontend, so the source patch
# cannot be applied in place. This script clones the frontend at the version
# the patch targets, applies the patch, installs the JavaScript dependencies
# and starts Vite's dev server, which proxies API calls to ComfyUI.
#
# Usage (ComfyUI must be running on its normal port):
#   powershell -ExecutionPolicy Bypass -File try-live.ps1
#
# Then open the URL the dev server prints (http://localhost:5173 by default).

param(
  [string]$FrontendDir = "$env:USERPROFILE\ComfyUI_frontend",
  [string]$ComfyUrl = "http://127.0.0.1:8188",
  [string]$Version = "v1.62.3"
)

$ErrorActionPreference = 'Stop'
$Patch = Join-Path $PSScriptRoot 'vue-nodes-mirrored-output-rows.patch'

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  throw 'git is required (https://git-scm.com/downloads)'
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  throw 'Node.js is required (https://nodejs.org); the frontend declares >=26.8.2'
}
if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
  corepack enable pnpm
}
if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
  throw 'pnpm is required: run "npm install -g pnpm" (or enable corepack)'
}

if (-not (Test-Path $FrontendDir)) {
  Write-Host "Cloning ComfyUI_frontend $Version into $FrontendDir ..."
  git clone --depth 1 --branch $Version https://github.com/Comfy-Org/ComfyUI_frontend.git $FrontendDir
}

Push-Location $FrontendDir
try {
  git apply --check $Patch 2>$null
  if ($LASTEXITCODE -eq 0) {
    Write-Host 'Applying the Nodes 2.0 patch ...'
    git apply $Patch
  } else {
    Write-Host 'Patch already applied (or the checkout differs from the patch).'
  }

  Write-Host 'Installing JavaScript dependencies (first run only) ...'
  pnpm install --frozen-lockfile

  Write-Host ''
  Write-Host "Dev server proxies to $ComfyUrl - keep ComfyUI running."
  $env:DEV_SERVER_COMFYUI_URL = $ComfyUrl
  pnpm dev
}
finally {
  Pop-Location
}
