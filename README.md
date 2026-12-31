<div align="center">

# Golden

**[Download the release](https://github.com/chris1111/Golden/releases)** · **[🔍Web page](https://chris1111.github.io/Golden/)** (27 languages)

**macOS 27 Golden Gate on your Intel computer, from your own OpenCore EFI.**

![The Golden app](images/golden-app.png)


</div>

Golden is an independent project built on **[HAO by lythka](https://github.com/lythka/hao)**, which makes macOS 27 start
on Intel processors. Golden adds an app, the Intel graphics drivers, its own installer window and a look of its own.

> **In development.**

## The app

1. Drop your own EFI (it must already start macOS on that computer). It is only read.
- It must be a functional EFI on a Tahoe 26.
2. Choose **PC** or **Laptop**, and the graphics.
3. Click **Build**.
4. Click **Make USB stick...**

| Graphics | State |
|---|---|
| Intel HD 620 / UHD 630 (Kaby Lake, Coffee Lake, Comet Lake) | Works on the HP EliteBook 840 G4 and 840 G7, and an ASRock desktop (i7-9700): Metal 3 |
| Intel HD 4600 (Haswell) | Works on the HP ProBook 650 G1: Metal 2 |

## What you need

- An Intel computer with macOS Tahoe 26.7.5
- Xcode with its Metal toolchain (`xcodebuild -downloadComponent MetalToolchain`)
- Python 3.14 from [python.org](https://www.python.org/downloads/macos/)
- 200 GB free
- A USB stick of 64 GB or more (it is erased)

> **Keep only one Golden folder.** Each copy of the folder builds its own files, about 170 GB every time: two folders
> take about 340 GB. Delete the old one before you use a new one.

## Start

1. Download `Golden-<version>.zip` from [Releases](https://github.com/chris1111/Golden/releases) and unzip it in a folder
   whose path has no space.
2. Open `Golden.app`, and leave it inside its folder. It is not notarized by Apple: if macOS blocks it, go to
   **System Settings > Privacy & Security** and click **Open Anyway**.

`Golden_Build.tool` compiles the app again on your own Mac, if you prefer.

## The macOS installer

Start the computer from the stick and choose **Golden Installer**. In the Recovery, open **Install macOS Golden Gate**,
choose the disk and click **Erase and Install**.

<div align="center">

| | |
|---|---|
| ![Choose the disk](images/installer-disk.png) | ![Confirm](images/installer-confirm.png) |
| ![Installing](images/installer-progress.png) | ![Installer Log](images/installer-log.png) |

![Intel HD Graphics 620 with Metal 3 on macOS 27](images/desktop-graphics.png)

</div>

Golden installs on a **whole disk**, and erases it. A disk with files on it is refused. Sound, Bluetooth and
Wi-Fi kexts are turned off for the installation: set them up again in Post-Install.

The logs of every installation are kept on the stick, in `logs/Golden-Install-Logs.zip`.

## Safety

macOS 27 on Intel needs System Integrity Protection lowered and Apple's signature checks relaxed. Use a separate disk,
keep a backup, and do not use it for sensitive work.

## Apple files

This repository has no macOS file and no Apple graphics driver. Do not publish the `Golden-Graphics-KBL` folder the
build makes: it holds Apple's files, for your own use.

## Credits

- chris1111, this project
- **[HAO](https://github.com/lythka/hao)** by lythka: macOS 27 on Intel, its build, installer and runtime
- **[VoodooInput](https://github.com/acidanthera/VoodooInput)** by Kishor Prins and contributors, and the author of the
  vi-prod build
- **[Golden Gate — HAO](https://github.com/StefanAlMare/GoldenGate-HAO)** by StefanAlMare: research on HAO
- **[OpenCore](https://github.com/acidanthera/OpenCorePkg)** by Acidanthera, and the authors in [NOTICE](NOTICE.md)
- **[OpenCore Legacy Patcher](https://github.com/dortania/OpenCore-Legacy-Patcher)** by Dortania: the Intel HD 4600 graphics files
  and support packages; AMFIPass by Dhinak G
- Claude (Anthropic)

License: [MIT](LICENSE) for Golden's own files. The programs in `parts`, `graphics/hao` and `build/source` keep their own
licenses.
