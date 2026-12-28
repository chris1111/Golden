#!/bin/bash
# Golden_USB.tool: makes the Golden USB installer. It asks which stick, and erases it only after you type its name.
cd "$(dirname "$0")/build" || exit 1
for p in python3.14 /Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14 python3.13 python3.12; do
  if command -v "$p" >/dev/null 2>&1; then
    exec "$p" -B ./golden_usb.py
  fi
done
echo "Python 3.12 or later was not found (python.org)."
exit 1
