#!/bin/bash
# Golden_Check.tool - compares the prepared Kaby Lake driver with macOS 27 on a Stambha stick.
# Run Golden_Graphics.tool first, plug the stick in, then double-click this.
cd "$(dirname "$0")" || exit 1
if ! /usr/bin/xcrun --find clang >/dev/null 2>&1; then
  echo "Xcode or its Command Line Tools are needed: xcode-select --install"
  exit 1
fi
exec /usr/bin/xcrun python3 -I golden_check.py "$@"
