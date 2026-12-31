# Changelog

## 0.2.4

- **Intel HD 4600:** fix for missing or blank icons. macOS 27's shader libraries are repaired for the HD 4600
  compiler during the build, and HAO's framebuffer adapter (by lythka) is built and loaded by the Metal driver.
- **Intel HD 4600:** the build checks for the Metal toolchain and downloads it when it is missing.
- **Intel HD 4600:** works on the HP ProBook 650 G1; no longer marked "in testing".
- **Fix:** Finder `.DS_Store` files no longer stop the installer or the rehearsal.

## 0.2.3

- **Fix:** the Intel HD 620 graphics driver is made from the Tahoe that Golden downloads (26.7.3), not from the Mac
  that runs the build: the same files for everyone.
- **Password:** asked once, at the start of the build and of the USB stick.
- **Your EFI:** the Realtek and MediaTek Wi-Fi kexts are also turned off for the installation. Security settings are
  not touched.
- **Fix:** the APFS driver added to your EFI has every key your other drivers have (`HideVerbose`), so ocvalidate
  passes.
- **Release:** the notes list the commits, and only the latest release is kept.

## 0.2.2

- **Fix:** the `recipes` folder was missing from the release, so the build stopped at "Golden".

## 0.2.1

- **Golden.app:** new app icon.

## 0.2.0

- **Golden.app:** drop your own OpenCore EFI, choose PC or Laptop and the graphics, build, then make the USB stick. In 27
  languages.
- **Your EFI:** Golden works on a copy: it adds what macOS 27 needs, sets `ScanPolicy` 0 and turns off the sound,
  Bluetooth and Wi-Fi kexts for the installation.
- **Graphics:** Intel HD 620 (Kaby Lake), and Intel HD 4600 (Haswell), still in testing.
- **Disks:** a disk with no file is offered, whatever its name and format.
- **No EFI folder** of a particular computer is shipped any more.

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
