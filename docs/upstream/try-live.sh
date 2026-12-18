#!/usr/bin/env bash
# Run the patched ComfyUI frontend from source against a live ComfyUI.
#
# ComfyUI installations only contain the *built* frontend, so the source patch
# cannot be applied in place. This script clones the frontend at the version
# the patch targets, applies the patch, installs the JavaScript dependencies
# and starts Vite's dev server, which proxies API calls to ComfyUI.
#
# Usage (ComfyUI must be running on its normal port):
#   ./try-live.sh
#
# Then open the URL the dev server prints (http://localhost:5173 by default).

set -euo pipefail

FRONTEND_DIR="${1:-"$HOME/ComfyUI_frontend"}"
COMFY_URL="${COMFY_URL:-http://127.0.0.1:8188}"
VERSION="v1.62.3"
PATCH="$(cd "$(dirname "$0")" && pwd)/vue-nodes-mirrored-output-rows.patch"

command -v git >/dev/null || { echo "git is required" >&2; exit 1; }
command -v node >/dev/null || { echo "Node.js is required (frontend declares >=26.8.2)" >&2; exit 1; }
command -v pnpm >/dev/null || corepack enable pnpm
command -v pnpm >/dev/null || { echo "pnpm is required: npm install -g pnpm" >&2; exit 1; }

if [ ! -d "$FRONTEND_DIR" ]; then
  echo "Cloning ComfyUI_frontend $VERSION into $FRONTEND_DIR ..."
  git clone --depth 1 --branch "$VERSION" https://github.com/Comfy-Org/ComfyUI_frontend.git "$FRONTEND_DIR"
fi

cd "$FRONTEND_DIR"

if git apply --check "$PATCH" 2>/dev/null; then
  echo "Applying the Nodes 2.0 patch ..."
  git apply "$PATCH"
else
  echo "Patch already applied (or the checkout differs from the patch)."
fi

echo "Installing JavaScript dependencies (first run only) ..."
pnpm install --frozen-lockfile

echo ""
echo "Dev server proxies to $COMFY_URL - keep ComfyUI running."
DEV_SERVER_COMFYUI_URL="$COMFY_URL" pnpm dev
