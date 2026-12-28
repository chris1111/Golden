#!/bin/bash
# Golden_Graphics.tool - prepares the Intel Kaby Lake graphics driver for Golden (macOS 27).
# Double-click it on macOS Tahoe. It only reads the system and writes one folder on the Desktop.
cd "$(dirname "$0")" || exit 1
if ! /usr/bin/xcrun --find clang >/dev/null 2>&1; then
  echo "Xcode or its Command Line Tools are needed: xcode-select --install"
  exit 1
fi
exec /usr/bin/xcrun python3 -I golden_graphics.py "$@"
