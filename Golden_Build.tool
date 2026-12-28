#!/bin/bash
# Golden_Build.tool: builds Golden.app and opens it. The app makes the installer, then the USB stick.
cd "$(dirname "$0")/build" || exit 1
for p in python3.14 /Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14 python3.13 python3.12; do
  if command -v "$p" >/dev/null 2>&1; then
    exec "$p" -B ./golden_launch.py
  fi
done
echo "Python 3.12 or later was not found (python.org)."
exit 1
