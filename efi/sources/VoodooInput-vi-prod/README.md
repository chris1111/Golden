# VoodooInput 1.1.7 · vi-prod RC1

Unofficial Intel x86_64 build for OpenCore testing. Verified December 26, 2026 on one HP ZBook Fury 17 G7 with an ELAN0721 I2C trackpad. The binary is unchanged from RC1.

## What changed

The optional boot argument selects the Apple product ID reported by both virtual HID devices. It leaves the physical ELAN controller, the transport and the Mac SMBIOS unchanged.

| Argument | Simulated product identity | Product ID |
| --- | --- | --- |
| vi-prod=1 | MacBookAir10,1 | 0x0281 (641) |
| vi-prod=2 | MacBook8,1 | 0x0272 (626) |
| Absent, failed read or other parsed integer | Upstream selection | 641 on Darwin 21 or later, otherwise 626 |

## Testing with OpenCore

1. Save a working EFI backup and have a separate boot option available. On this ZBook the default identity previously allowed the OS to boot without a graphical desktop.
2. Use the included VoodooInput.kext in EFI/OC/Kexts or the equivalent custom OpenCore folder. In Kernel → Add, enable exactly one VoodooInput entry. Disable entries for any copies inside VoodooI2C and VoodooPS2Controller. In the tested configuration the standalone entry precedes VoodooI2C. Keep the existing I2C dependencies and HID driver.
3. Add `vi-prod=2` to the Golden Gate boot arguments. Preserve unrelated arguments. This build needs no diagnostic flags. Stock VoodooInput 1.1.7 lacks this option.
4. Reboot. Check the loaded UUID and both ProductID values. Test clicking, dragging, scrolling, gestures and sleep/wake. If the desktop fails to appear, use the alternate boot option to restore the working EFI.

```sh
sysctl -n kern.bootargs | tr ' ' '\n' | grep '^vi-prod='
kmutil showloaded 2>&1 | grep -i VoodooInput
for d in VoodooInputSimulatorDevice VoodooInputActuatorDevice; do
    echo "$d"
    ioreg -rc "$d" -d1 -l -w0 | grep '"ProductID"'
done
```

## Hardware result

Golden Gate 27.2.1 (26B131), Darwin 27.2.0, standard VoodooI2C 2.9.1 and VoodooI2CHID. With vi-prod=2 the desktop loaded and the user reported normal trackpad operation. Both devices reported vendor 1452 and product 626. AppleMultitouchDevice and AppleActuatorDevice each had a user client. No GGVI properties appeared. Actuator attachment alone does not establish physical haptic feedback.

Loaded VoodooInput UUID 8EDA3604-F16E-3540-9EB3-49D181E5D07F. Run `shasum -a 256 -c SHA256.txt` here to verify the executable. Sleep/wake, other laptops and RC1 with other argument choices remain unverified on hardware. The reason graphics depend on this identity in this setup is unknown.

## Source and credit

Based on VoodooInput 1.1.7, commit d897813718c2ef9ad143b6a86240fe52dcb1693e. Credit to Kishor Prins and the VoodooInput contributors. See LICENSE.txt. The December 26, 2026 modification adds the product selector to VoodooInput.cpp. The bundle ID and version are unchanged.

The included source already contains the patch. Run `python3 test.py` with a C++ compiler for 105 mocked selector checks. For a local unsigned Intel build use `bash build.sh /absolute/path/to/MacKernelSDK` on macOS with Xcode, Python 3 and MacKernelSDK headers (reference commit 3f750085caa17ec3a7880f11c11bf4f48cd6a164). The supplied project uses no-op build phases for offline builds. The portable packaging script has been syntax checked. The tested binary came from the Tahoe Xcode build before repackaging.

For upstream review, apply vi-prod.patch once to a clean source checkout with git apply. The patch changes only VoodooInput.cpp.
