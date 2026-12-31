#!/bin/sh
# golden-haswell (kc-hook): OCLP's 3802 libLLVM names its helper by a relative path, which the hardened
# MTLCompilerService refuses (no shader compiles). Make the path absolute and sign the library again.
# Then the Metal functions macOS 27 calls and the HD 4600 driver does not have: without them WindowServer stops on
# "setForwardProgressUsage:" again and again. HAO's metalold-selectors (lythka, MIT): a library the driver loads.
# The driver does not read color attachments either (black or missing icons): HAO's golden-gate-metal-framebuffer,
# a second library it loads.
#   kc-hook.sh SYSTEM_MOUNT     env OCLP_PYTHON
set -eu
S=$1; H=$(cd "$(dirname "$0")" && pwd)
LLVM=$S/System/Library/PrivateFrameworks/GPUCompiler.framework/Versions/31001/Libraries/libLLVM.dylib
DRIVER=$S/System/Library/Extensions/AppleIntelHD5000GraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelHD5000GraphicsMTLDriver
[ -f "$DRIVER" ] ||
    { echo "golden-haswell: the HD 5000 Metal driver is not in this System" >&2; exit 1; }
W=$(mktemp -d /private/var/tmp/golden-haswell.XXXXXX)
"${OCLP_PYTHON:?}" -I "$H/llvm_helper_path.py" "$LLVM" "$W/libLLVM.dylib"
codesign -f -s - -i libLLVM "$W/libLLVM.dylib"
chflags noschg,nouchg,norestricted "$LLVM"
rm -f "$LLVM"; install -o root -g wheel -m 755 "$W/libLLVM.dylib" "$LLVM"; chflags restricted "$LLVM"
echo "golden-haswell: libLLVM helper path made absolute"
# macOS 27's own shader libraries, repaired for this compiler (HAO's cache/metallib): with OCLP's 26.0 copies the
# icons come out transparent. After golden-gate-userspace; nothing is written if a library is not the expected one.
"$OCLP_PYTHON" -I "$H/install_libraries.py" "$S" "$H/inputs/golden_metallibs"
for NAME in libmetalold-selectors libmetal-framebuffer; do
    LIB=/usr/lib/$NAME.dylib
    install -o root -g wheel -m 755 "$H/inputs/golden_selectors/$NAME.dylib" "$S$LIB"
    chflags restricted "$S$LIB"
    if ! grep -q "$NAME" "$DRIVER"; then
        "$OCLP_PYTHON" -I "$H/add_weak_dylib.py" "$DRIVER" "$W/driver" "$LIB"
        codesign -f -s - -i AppleIntelHD5000GraphicsMTLDriver "$W/driver"
        chflags noschg,nouchg,norestricted "$DRIVER"
        rm -f "$DRIVER"; install -o root -g wheel -m 755 "$W/driver" "$DRIVER"; chflags restricted "$DRIVER"
    fi
    echo "golden-haswell: the HD 4600 Metal driver loads $NAME"
done
rm -rf "$W"
