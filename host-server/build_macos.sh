#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "[1/2] iPadPenHost.app derleniyor (PyInstaller)..."
python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name iPadPenHost \
  --osx-bundle-identifier com.local.ipadpenhost \
  --distpath "../dist" \
  --workpath "build/macos" \
  --specpath "build" \
  --hidden-import zeroconf \
  --hidden-import Quartz \
  --hidden-import backends.macos_tablet \
  --hidden-import backends.windows_ink \
  --hidden-import backends.base \
  main.py

echo "[2/2] Tamamlandi: ../dist/iPadPenHost.app"
