#!/bin/sh
# golden-haswell (kc-hook): OCLP's 3802 libLLVM names its helper by a relative path, which the hardened
# MTLCompilerService refuses (no shader compiles). Make the path absolute and sign the library again.
# Then the Metal functions macOS 27 calls and the HD 4600 driver does not have: without them WindowServer stops on
# "setForwardProgressUsage:" again and again. HAO's metalold-selectors (lythka, MIT): a library the driver loads.
#   kc-hook.sh SYSTEM_MOUNT     env OCLP_PYTHON
set -eu
S=$1; H=$(cd "$(dirname "$0")" && pwd)
LLVM=$S/System/Library/PrivateFrameworks/GPUCompiler.framework/Versions/31001/Libraries/libLLVM.dylib
DRIVER=$S/System/Library/Extensions/AppleIntelHD5000GraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelHD5000GraphicsMTLDriver
LIB=/usr/lib/libmetalold-selectors.dylib
[ -f "$DRIVER" ] ||
    { echo "golden-haswell: the HD 5000 Metal driver is not in this System" >&2; exit 1; }
W=$(mktemp -d /private/var/tmp/golden-haswell.XXXXXX)
"${OCLP_PYTHON:?}" -I "$H/llvm_helper_path.py" "$LLVM" "$W/libLLVM.dylib"
codesign -f -s - -i libLLVM "$W/libLLVM.dylib"
chflags noschg,nouchg,norestricted "$LLVM"
rm -f "$LLVM"; install -o root -g wheel -m 755 "$W/libLLVM.dylib" "$LLVM"; chflags restricted "$LLVM"
echo "golden-haswell: libLLVM helper path made absolute"
install -o root -g wheel -m 755 "$H/inputs/golden_selectors/libmetalold-selectors.dylib" "$S$LIB"
chflags restricted "$S$LIB"
if ! grep -q libmetalold-selectors "$DRIVER"; then
    "$OCLP_PYTHON" -I "$H/add_weak_dylib.py" "$DRIVER" "$W/driver" "$LIB"
    codesign -f -s - -i AppleIntelHD5000GraphicsMTLDriver "$W/driver"
    chflags noschg,nouchg,norestricted "$DRIVER"
    rm -f "$DRIVER"; install -o root -g wheel -m 755 "$W/driver" "$DRIVER"; chflags restricted "$DRIVER"
fi
rm -rf "$W"
echo "golden-haswell: the HD 4600 Metal driver loads libmetalold-selectors"
