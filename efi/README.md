# OpenCore EFI

| Computer | Processor | Graphics | Sound | Wi-Fi |
|---|---|---|---|---|
| [HP EliteBook 840 G4](HP-EliteBook-840-G4) | Core i7-7600U | HD Graphics 620 (`8086:5916`) | Conexant CX8200 | BCM4360 (`14e4:43a0`) |

**Tried on 2026-12-27:** macOS 27.2.1 reaches the desktop on the EliteBook 840 G4 with Metal 3 graphics and sound. The EFI alone does not start macOS 27: HAO's installer adds `IntelCommpage.kext`,
`HaoExec.kext` and its kernel patches, which belong to one built system.

## Before you use it

Put your own values in `EFI/OC/config.plist`, under `PlatformInfo` > `Generic`: `SystemSerialNumber`, `MLB`,
`SystemUUID` and `ROM`. They are empty here. The model is `MacBookPro15,4`.

Keep it on the disk or the stick of Golden. It lowers System Integrity Protection (`0x803`) and Apple's signature checks,
so do not put it in place of the EFI that starts your main macOS.

## What macOS 27 needs, by HAO's rules

- `CryptexFixup.kext` and `AMFIPass.kext`
- `csr-active-config` `0x803`
- boot arguments `-crypt_force_avx amfi_get_out_of_my_way=1 amfi_force_policy=8 auxKCAtBoot=false ipc_control_port_options=0`

## The laptop trackpad

With the standard VoodooInput, the screen never appeared: `WindowServer` stopped while it started the simulated Apple
trackpad, and `loginwindow` waited for it. The EFI uses VoodooInput 1.1.7 vi-prod with the boot argument `vi-prod=2`
(see [the source](sources/VoodooInput-vi-prod)).

`WiFiAirPortBrcm.kext` is in the EFI but turned off (`Enabled` = false) until it is tried on macOS 27.
