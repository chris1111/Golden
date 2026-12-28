# Changelog

## 0.1.0

First version.

- **Graphics:** `Golden_Graphics.tool` prepares the Intel Kaby Lake driver (HD 615, HD 620, HD 630) for macOS 27 from
  your own Tahoe. It takes the Metal and OpenGL programs out of the shared cache and fixes the crash dyld had when it
  loaded them.
- **Check:** `Golden_Check.tool` compares the driver with macOS 27. In 27.2 (26B123), nothing it asks for is missing.
- **EFI:** OpenCore 1.0.9 for the HP EliteBook 840 G4, with what macOS 27 needs and without serial numbers.
- **APFS driver:** the EFI gets Apple's `apfs.efi` from the building Mac. The container made by the installation holds no
  driver of its own, and OpenCore did not list the Golden disk.
- **Theme:** Golden's own OpenCore theme.
- **Laptop desktop:** VoodooInput 1.1.7 vi-prod with `vi-prod=2`. With the standard VoodooInput, macOS 27 never showed
  its screen on the EliteBook.
- **Sound:** `IOAudioHDA.kext` is turned on.

- **Installer:** `Golden_Build.tool` builds everything and `Golden_USB.tool` makes the USB stick. The installer has
  its own window in the Recovery, and refuses a disk that holds a macOS or Mac files.

Tried on the HP EliteBook 840 G4: macOS 27.2.1 reaches the desktop with Metal 3 graphics and sound.
