"""Golden EFI: makes efi/INSTALLER from the user's own EFI. The user's folder is only read; what Golden changes is done
on the copy and listed in efi/INSTALLER/changes.txt.

  golden_efi.py SOURCE Laptop|PC hd620|hd4600      SOURCE: an EFI folder, a folder holding one, or a .zip of it
"""
import json
import plistlib
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PARTS = REPO / 'parts/OC'                           # Golden's kexts and theme
OUT = REPO / 'efi/INSTALLER'
NVRAM = '7C436110-AB2A-4BBB-A880-FE41995C9F82'
COMPUTERS = ('Laptop', 'PC')
GRAPHICS = {'hd620': 'Intel HD 620 (Kaby Lake)', 'hd4600': 'Intel HD 4600 (Haswell)'}
BOOT_ARGS = ('-crypt_force_avx', 'amfi_get_out_of_my_way=1', 'amfi_force_policy=8', 'auxKCAtBoot=false',
             'ipc_control_port_options=0')
JUNK = shutil.ignore_patterns('.DS_Store', '._*', '__MACOSX')
NOT_FOR_INSTALL = (                                 # sound, Bluetooth and Wi-Fi: off while Golden is installed
    'AppleALC', 'IOAudioHDA', 'VoodooHDA', 'CodecCommander',
    'BlueToolFixup', 'BrcmPatchRAM', 'BrcmPatchRAM2', 'BrcmPatchRAM3', 'BrcmNonPatchRAM', 'BrcmNonPatchRAM2',
    'BrcmFirmwareData', 'BrcmFirmwareRepo', 'BrcmBluetoothInjector', 'BrcmSmartPatch', 'IntelBluetoothFirmware',
    'IntelBluetoothInjector', 'IntelBTPatcher', 'Ath3kBT', 'Ath3kBTInjector',
    'itlwm', 'AirportBrcmFixup', 'IO80211FamilyLegacy', 'IOSkywalkFamily', 'WiFiAirPortBrcm', 'AirPortAtheros40',
    'SimpleBCM', 'macOS-RTL-WIFI', 'RtWlanU', 'RtWlanU1827', 'MTKWiFiProbe', 'MTUSBLegacy', 'RT2870USBWirelessDriver')
INPUT_KEXTS = ('VoodooPS2Controller.kext', 'VoodooI2C.kext', 'VoodooRMI.kext', 'VoodooSMBus.kext')


class Stop(Exception):
    pass


def find_efi(folder):
    """The one EFI folder (holding OC/config.plist) in FOLDER, or FOLDER itself."""
    found = [p.parent.parent for p in folder.rglob('config.plist')
             if p.parent.name.upper() == 'OC' and '__MACOSX' not in p.parts]
    if not found:
        raise Stop('there is no OpenCore EFI here (no OC/config.plist)')
    found.sort(key=lambda p: len(p.parts))
    if len(found) > 1 and len(found[0].parts) == len(found[1].parts):
        raise Stop('there is more than one EFI here: give the folder of one only')
    return found[0]


def entry(name, comment):
    program = name[:-len('.kext')]
    return dict(Arch='x86_64', BundlePath=name, Comment=comment, Enabled=True, ExecutablePath='Contents/MacOS/' + program,
                MaxKernel='', MinKernel='', PlistPath='Contents/Info.plist')


def add_kext(config, kexts, name, changes):
    """AMFIPass or CryptexFixup, right after Lilu. The user's own copy is kept."""
    listed = config['Kernel']['Add']
    mine = next((e for e in listed if e['BundlePath'] == name), None)
    if mine:
        if not mine.get('Enabled'):
            mine['Enabled'] = True
            changes.append('%s: enabled' % name)
        if not (kexts / name).is_dir():
            shutil.copytree(PARTS / 'Kexts' / name, kexts / name, ignore=JUNK)
            changes.append('%s: was listed but missing, added' % name)
        return
    if not (kexts / name).is_dir():
        shutil.copytree(PARTS / 'Kexts' / name, kexts / name, ignore=JUNK)
    lilu = next(i for i, e in enumerate(listed) if e['BundlePath'] == 'Lilu.kext')
    listed.insert(lilu + 1, entry(name, name[:-5]))
    changes.append('%s: added after Lilu' % name)


def add_input(config, kexts, changes):
    """The laptop's keyboard and trackpad: Golden's VoodooInput (vi-prod) in the place of any other. Returns whether
    it was done."""
    listed = config['Kernel']['Add']
    first = next((i for i, e in enumerate(listed) if e['BundlePath'] in INPUT_KEXTS and e.get('Enabled')), None)
    if first is None:
        changes.append('no Voodoo keyboard/trackpad kext in this EFI: VoodooInput and vi-prod are not added')
        return False
    for e in listed:
        if e['BundlePath'].endswith('/PlugIns/VoodooInput.kext') and e.get('Enabled'):
            e['Enabled'] = False
            changes.append('%s: disabled' % e['BundlePath'])
    if (kexts / 'VoodooInput.kext').exists():
        shutil.rmtree(kexts / 'VoodooInput.kext')
    shutil.copytree(PARTS / 'Kexts/VoodooInput.kext', kexts / 'VoodooInput.kext', ignore=JUNK)
    listed[:] = [e for e in listed if e['BundlePath'] != 'VoodooInput.kext']
    first = next(i for i, e in enumerate(listed) if e['BundlePath'] in INPUT_KEXTS)
    listed.insert(first, entry('VoodooInput.kext', 'VoodooInput vi-prod'))
    changes.append('VoodooInput.kext (vi-prod): added before the keyboard/trackpad kexts')
    return True


def not_for_install(path):
    """Whether the kext at PATH (or the kext holding that PlugIn) is off during the installation."""
    name = path.split('/')[0].lower()[:-len('.kext')]
    return name.startswith('airportitlwm') or name in (n.lower() for n in NOT_FOR_INSTALL)


def disable_for_install(config, changes):
    """Sound, Bluetooth and Wi-Fi kexts are turned off in Golden's copy: the installation runs without them."""
    off = []
    for e in config['Kernel']['Add']:
        if not_for_install(e['BundlePath']) and e.get('Enabled'):
            e['Enabled'] = False
            off.append(e['BundlePath'])
            changes.append('%s: disabled for the installation' % e['BundlePath'])
    if any(path.lower() == 'ioskywalkfamily.kext' for path in off):    # Apple's own must load again
        for e in config['Kernel'].get('Block', []):
            if e.get('Identifier') == 'com.apple.iokit.IOSkywalkFamily' and e.get('Enabled'):
                e['Enabled'] = False
                changes.append('Kernel Block %s: disabled for the installation' % e['Identifier'])


def boot_arguments(config, laptop_input, changes):
    add = config['NVRAM']['Add'].setdefault(NVRAM, {})
    old = str(add.get('boot-args', '')).split()
    wanted = list(BOOT_ARGS) + (['vi-prod=2'] if laptop_input else [])
    keys = {w.split('=')[0] for w in wanted}
    drop = {'-igfxvesa'} | (set() if laptop_input else {'vi-prod'})
    kept = [a for a in old if a.split('=')[0] not in keys | drop]
    new = kept + wanted
    for a in old:
        if a not in new:
            changes.append('boot-args: removed %s' % a)
    added = [a for a in wanted if a not in old]
    if added:
        changes.append('boot-args: added %s' % ' '.join(added))
    add['boot-args'] = ' '.join(new)
    csr = bytes.fromhex('03080000')
    if add.get('csr-active-config') != csr:
        add['csr-active-config'] = csr
        changes.append('csr-active-config: 03080000')
    delete = config['NVRAM'].setdefault('Delete', {}).setdefault(NVRAM, [])
    for name in ('boot-args', 'csr-active-config'):
        if name not in delete:
            delete.append(name)


def theme(config, oc, changes):
    drivers = config['UEFI']['Drivers']
    if not any(isinstance(d, dict) and d.get('Path') == 'OpenCanopy.efi' and d.get('Enabled') for d in drivers):
        changes.append('no OpenCanopy in this EFI: its boot menu is left as it is')
        return
    for part in ('Font', 'Label'):
        if not (oc / 'Resources' / part).is_dir() and (PARTS / 'Resources' / part).is_dir():
            shutil.copytree(PARTS / 'Resources' / part, oc / 'Resources' / part, ignore=JUNK)
    target = oc / 'Resources/Image/chris1111/Golden'
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(PARTS / 'Resources/Image/chris1111/Golden', target, ignore=JUNK)
    boot = config['Misc']['Boot']
    if boot.get('PickerVariant') != 'chris1111\\Golden' or boot.get('PickerMode') != 'External':
        boot['PickerVariant'], boot['PickerMode'] = 'chris1111\\Golden', 'External'
        changes.append('boot menu: Golden theme')


def change(oc, computer):
    """Golden's changes to the EFI whose OC folder is OC. Returns the list of what changed."""
    path = oc / 'config.plist'
    try:
        config = plistlib.loads(path.read_bytes())
        config['Kernel']['Add'], config['NVRAM']['Add'], config['Misc']['Security'], config['UEFI']['Drivers']
    except Exception:
        raise Stop('config.plist cannot be read as an OpenCore configuration') from None
    if not any(e['BundlePath'] == 'Lilu.kext' and e.get('Enabled') for e in config['Kernel']['Add']):
        raise Stop('this EFI has no Lilu.kext: it must already start macOS on this computer')
    changes, kexts = [], oc / 'Kexts'
    for name in ('CryptexFixup.kext', 'AMFIPass.kext'):
        add_kext(config, kexts, name, changes)
    laptop_input = computer == 'Laptop' and add_input(config, kexts, changes)
    disable_for_install(config, changes)
    boot_arguments(config, laptop_input, changes)
    if config['Misc']['Security'].get('ScanPolicy') != 0:
        config['Misc']['Security']['ScanPolicy'] = 0
        changes.append('ScanPolicy: 0')
    theme(config, oc, changes)
    path.write_bytes(plistlib.dumps(config, sort_keys=False))
    return changes


def prepare(source, computer, graphics, out=OUT):
    source = Path(source).expanduser().resolve()
    if computer not in COMPUTERS or graphics not in GRAPHICS:
        raise Stop('choose PC or Laptop, and one of the graphics of the list')
    if not source.exists():
        raise Stop('%s is not there' % source)
    if source == out.resolve() or out.resolve() in source.parents:
        raise Stop('give your own EFI, not the copy Golden made of it')
    with tempfile.TemporaryDirectory(prefix='golden-efi-') as folder:
        if source.is_file():
            if source.suffix.lower() != '.zip':
                raise Stop('give an EFI folder or a .zip of it')
            with zipfile.ZipFile(source) as archive:
                archive.extractall(folder)
            source = Path(folder)
        efi = find_efi(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.parent / (out.name + '.part')
        if part.exists():
            shutil.rmtree(part)
        shutil.copytree(efi, part / 'EFI', ignore=JUNK)
    oc = next(p for p in (part / 'EFI').iterdir() if p.name.upper() == 'OC')
    if oc.name != 'OC':
        oc = oc.rename(part / 'EFI/OC')
    changes = change(oc, computer)
    (part / 'golden.json').write_text(json.dumps(dict(computer=computer, graphics=graphics), indent=1) + '\n')
    (part / 'changes.txt').write_text(''.join(c + '\n' for c in changes))
    if out.exists():
        shutil.rmtree(out)
    part.rename(out)
    return changes


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    try:
        print('Your EFI is only read. Golden\'s copy: efi/INSTALLER')
        for line in prepare(*sys.argv[1:]):
            print('  ' + line)
    except (Stop, OSError, zipfile.BadZipFile) as error:
        print('FAILED: %s' % error)
        sys.exit(1)
