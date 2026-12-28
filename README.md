<div align="center">

![Golden](images/boot-theme.png)

# Golden

**macOS 27 on Intel computers, starting with the HP EliteBook 840 G4 and its Intel HD Graphics 620.**

</div>

Golden is an independent project built on **[HAO by lythka](https://github.com/lythka/hao)**, which makes macOS 27 start
on Intel processors. Golden adds what an Intel **Kaby Lake** PC needs: its graphics driver, its OpenCore EFI and a look
of its own.

> **In development.** On 2026-12-27 macOS 27.2.1 reached the desktop on the EliteBook 840 G4, with graphics acceleration.

<div align="center">

![Intel HD Graphics 620 with Metal 3 on macOS 27](images/desktop-graphics.png)

</div>

## Status

| Part | State |
|---|---|
| Kaby Lake graphics driver taken out of Tahoe | **Done**: the Metal and OpenGL drivers load on Tahoe 26.7.5 |
| Names the driver asks macOS 27 for | **All there**: 840 of 840 in macOS 27.2 (26B123) |
| OpenCore EFI for the EliteBook 840 G4 | **Starts macOS 27.2.1** on the EliteBook |
| OpenCore theme | Made; not confirmed on the EliteBook |
| Drawing on macOS 27 with the HD 620 | **Works**: Metal 3, 1920 x 1080 |
| macOS 27 kernel linked with Tahoe's drivers | **Done** on macOS 26.7.5: 202 drivers, every value equal to HAO's recipe |
| Golden installer | **Used to install** macOS 27 on the EliteBook |
| Built-in audio (`IOAudioHDA.kext`) | **Works** |
| Broadcom Wi-Fi (`WiFiAirPortBrcm.kext`) | Not tested on macOS 27; turned off |

## Two tools

| | |
|---|---|
| `Golden_Build.tool` | Downloads macOS from Apple, builds every piece and puts the installer together. Then it rehearses the installation in a file. No disk is erased |
| `Golden_USB.tool` | Puts the installer on a USB stick of 64 GB or more |

You need macOS Tahoe 26.7.5 on an Intel computer, Xcode with its Metal toolchain, Python 3.14 from python.org and 200 GB
free. Everything is made inside the `Golden` folder: a new copy of
`Golden` starts from nothing. A tool that stops goes on where it was.

On the EliteBook: press **F9**, choose the stick, then **Golden Installer**. In the Recovery, open **Install macOS Golden
Gate**, choose the disk and click **Erase and Install**. The same installer runs from Terminal with
`/Volumes/GoldenUSB/install`.

Golden installs on a **whole disk**, and erases it.

> **Before you install:** have a disk for Golden alone. A new or blank disk needs no preparation, the installer formats it
> itself (GUID, APFS). A disk that holds a macOS or Mac files is refused and shown greyed out: save what you need, then
> erase the whole disk with Disk Utility (View > Show All Devices > APFS, GUID Partition Map).

## The installer

<div align="center">

| | |
|---|---|
| ![Choose the disk](images/installer-disk.png) | ![Confirm](images/installer-confirm.png) |
| ![Installing](images/installer-progress.png) | ![Installer Log](images/installer-log.png) |

</div>

**Show Log** opens the installer log while it works. The logs of every installation are also kept on the stick, in one file:
`logs/Golden-Install-Logs.zip`.

## What is here

| Folder | |
|---|---|
| [`build`](build) | What the two tools run, with HAO's source and runtime (`build/source`) |
| [`installer`](installer) | The installer window. `Golden_Build.tool` compiles it and puts it in a copy of Tahoe's Recovery |
| [`recipes`](recipes) | Golden's own steps in HAO's build: the EFI and the graphics driver |
| [`graphics`](graphics) | `Golden_Graphics.tool` prepares the Kaby Lake driver from your own Tahoe. `Golden_Check.tool` compares it with macOS 27 |
| [`efi`](efi) | The OpenCore EFI of each computer, without serial numbers |
| [`theme`](theme) | Draws the Golden theme for OpenCore |
| [`tests`](tests) | Tests of the graphics tools |

## Graphics

macOS 27 has no Intel graphics driver. The tool takes the Kaby Lake one from **your own macOS Tahoe**, in a new folder on
your Desktop. It only reads the system: no password, nothing installed. See [graphics](graphics/README.md).

It covers the HD 615, HD 620 and HD 630 family of drivers. It draws on the HD 620 of the EliteBook (Metal 3); the HD 615 and HD 630 are not tested.

## Safety

HAO checks that every setting of its own OpenCore EFI has a recorded reason. Golden uses the EliteBook's EFI instead, so
that check is skipped for it. The first builds start in verbose mode.

macOS 27 on Intel needs System Integrity Protection lowered and Apple's signature checks relaxed. Use a separate disk,
keep a backup, and do not use it for sensitive work.

## Apple files

This repository has no macOS file and no Apple graphics driver. Do not publish the `Golden-Graphics-KBL` folder the
tool makes: it holds Apple's files, for your own use.

## Credits

- chris1111 This Project
- - **[HAO](https://github.com/lythka/hao)** by lythka: macOS 27 on Intel, its build, installer and runtime, and the shared
  cache cutter used here
- **[VoodooInput](https://github.com/acidanthera/VoodooInput)** by Kishor Prins and contributors, and the author of the
  vi-prod build, which made the desktop appear on a laptop
- **[Golden Gate — HAO](https://github.com/StefanAlMare/GoldenGate-HAO)** by StefanAlMare: research on HAO
- **[OpenCore](https://github.com/acidanthera/OpenCorePkg)** by Acidanthera, and the authors of the kexts in [NOTICE](NOTICE.md)
- Claude (Anthropic)

License: [MIT](LICENSE) for Golden's own files. The programs in `efi`, `graphics/hao` and
`build/source` keep their own licenses.
