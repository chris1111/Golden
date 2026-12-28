# Golden Graphics

Prepares the Intel **Kaby Lake** graphics driver (HD 615, HD 620, HD 630) of macOS Tahoe for **Golden**, macOS 27 on
Intel computers.

macOS 27 has no Intel graphics driver, and Tahoe keeps the main program of the Kaby Lake Metal driver only inside its
shared cache. `Golden_Graphics.tool`:

1. copies Tahoe's Kaby Lake graphics bundles;
2. takes the programs that live only in the shared cache out of it;
3. marks each file `x86_64` (macOS 27's Metal compiler refuses `x86_64h`) and signs it ad hoc;
4. loads each file as a check.

The result is a new folder on the Desktop, `Golden-Graphics-KBL`. The running system is only read, no password is
needed, and nothing is installed.

## Use

On an Intel computer with macOS Tahoe 26 and Xcode (or its Command Line Tools), double-click `Golden_Graphics.tool`.
Any Intel computer with Tahoe will do; it does not need a Kaby Lake graphics chip.

## Check against macOS 27

`Golden_Check.tool` compares every name the prepared driver asks for with what macOS 27 has. It needs
`Golden-Graphics-KBL` on the Desktop and a Stambha stick made with the offline installer, plugged in. The stick is only
read. The work files (up to about three times the size of macOS 27's library image) are removed at the end, and the
result is saved as `macos27-check.txt` in `Golden-Graphics-KBL`.

## Status

- The driver is prepared and loads on a real Tahoe 26.7.5 (25G450). On 2026-12-27 it drew the desktop of macOS 27.2.1 on the HD 620 of the EliteBook 840 G4 (Metal 3).
- Loading without error is not proof that the driver draws on macOS 27.

## Apple files

This project contains no Apple file. The driver it prepares comes from your own macOS: keep it for yourself and do not
publish it.

## Credits

The shared cache reader and cutter in `hao/` are from [HAO by lythka](https://github.com/lythka/hao), MIT license
(`hao/LICENSE`), unchanged. `golden_cut.py` adds what a driver needs to be loaded with `dlopen`.
