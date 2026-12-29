#!/bin/sh
# golden-opencore (post, right before hao-opencore): this computer's own OpenCore EFI.
set -eu
FROM=$P/inputs/golden_efi/EFI
[ -f "$FROM/OC/config.plist" ] && [ -f "$FROM/OC/OpenCore.efi" ] ||
    { echo "golden-opencore: no OpenCore in the kit" >&2; exit 1; }
rm -rf "$ESP/EFI" "$ESP/System"
ditto --norsrc --noextattr --noacl "$FROM" "$ESP/EFI"
plutil -lint "$ESP/EFI/OC/config.plist"
