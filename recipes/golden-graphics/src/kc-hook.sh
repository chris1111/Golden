#!/bin/sh
# golden-graphics (kc-hook): the Kaby Lake Metal, OpenGL and video programs beside Tahoe's Kaby Lake kernel drivers.
#   kc-hook.sh SYSTEM_MOUNT
set -eu
SYS=$1; H=$(cd "$(dirname "$0")" && pwd); FROM=$H/inputs/golden_graphics/System/Library/Extensions
TO=$SYS/System/Library/Extensions
for kext in AppleIntelKBLGraphics.kext AppleIntelKBLGraphicsFramebuffer.kext; do
    [ -d "$TO/$kext" ] || { echo "golden-graphics: $kext is not in this System" >&2; exit 1; }
done
[ -f "$FROM/AppleIntelKBLGraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelKBLGraphicsMTLDriver" ] ||
    { echo "golden-graphics: the Metal driver is missing from the kit" >&2; exit 1; }
for bundle in "$FROM"/*.bundle; do
    name=$(basename "$bundle")
    if [ -e "$TO/$name" ]; then
        chflags -R noschg,nouchg,norestricted "$TO/$name"
        rm -rf "$TO/$name"
    fi
    ditto --norsrc --noextattr --noacl "$bundle" "$TO/$name"
    chown -R root:wheel "$TO/$name"
    chmod -R u+rwX,go+rX,go-w "$TO/$name"
    echo "golden-graphics: $name"
done
