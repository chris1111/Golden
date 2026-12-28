#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src="$here"
sdk=${1:-"$here/MacKernelSDK"}
[[ -d "$sdk/Headers" ]] || sdk="$src/MacKernelSDK"
for dir in "$src/VoodooInput" "$src/VoodooInput.xcodeproj" "$sdk/Headers"; do
  [[ -d "$dir" ]] || { echo "Missing $dir"; exit 1; }
done
work=$(mktemp -d "$HOME/vi-prod.XXXXXXXX")
echo "Build directory $work"
cd "$work"
cp -R "$src/VoodooInput" "$src/VoodooInput.xcodeproj" .
mkdir -p MacKernelSDK/Library/x86_64
cp -R "$sdk/Headers" MacKernelSDK/
python3 "$here/test.py"
for file in VoodooInput/VoodooInputSimulator/VoodooInput{Actuator,Simulator}Device.cpp; do
  grep -F 'VoodooInputGetProductId()' "$file"
done
apple=$(xcrun --show-sdk-path)
ln -s "$apple/usr/lib/libkmod.a" MacKernelSDK/Library/x86_64/libkmod.a
base=$PWD
 xcodebuild -project "VoodooInput.xcodeproj" -scheme "VoodooInput" -derivedDataPath "$base/derived-VoodooInput" -configuration Release ARCHS=x86_64 MODULE_CACHE_DIR="$base/modulecache" CODE_SIGNING_ALLOWED=NO "SYMROOT=$base/products" "OBJROOT=$base/objs" "KERNEL_FRAMEWORK_HEADERS=$(xcrun --show-sdk-path)/System/Library/Frameworks/Kernel.framework/Headers" "HEADER_SEARCH_PATHS=$base/MacKernelSDK/Headers $base/VoodooInput $base" MACOSX_DEPLOYMENT_TARGET=10.15 >"build.log" 2>&1 || { tail -30 build.log; exit 1; }
kext="$work/products/Release/VoodooInput.kext"
bin="$kext/Contents/MacOS/VoodooInput"
plutil -lint "$kext/Contents/Info.plist"
lipo "$bin" -verify_arch x86_64
strings "$bin" > strings.txt
grep -Fx 'vi-prod' strings.txt
if grep -i ggvi strings.txt; then echo 'Diagnostic markers found'; exit 1; fi
dwarfdump --uuid "$bin"
shasum -a 256 "$bin"
echo "Built $kext"
echo "EFI unchanged."
