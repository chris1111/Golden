"""Golden's own changes to HAO's source: the user's EFI and graphics, the name Golden, a guard that
never erases a disk holding another macOS, and a USB stick whose EFI partition is mounted with a second way."""
import plistlib
import secrets
import shutil
import uuid
from pathlib import Path

import golden_haswell

NVRAM = '7C436110-AB2A-4BBB-A880-FE41995C9F82'
ASSEMBLY = 'pipeline/assemblies/generic-26B131.json'
COMMON = 'pipeline/inputs/common'
JUNK = shutil.ignore_patterns('.DS_Store', '._*')
APFS = Path('/usr/standalone/i386/apfs.efi')     # Apple's APFS driver, from the Mac that builds

GUARD = '''

GOLDEN_VOLUMES = {'Golden', 'Golden - Data', 'Preboot', 'Recovery', 'VM', 'Update'}
# what a system puts by itself on a volume that has no file of the user
GOLDEN_JUNK = {'.DS_Store', '.Spotlight-V100', '.fseventsd', '.TemporaryItems', '.DocumentRevisions-V100', '.VolumeIcon.icns',
               '.metadata_never_index', '.com.apple.timemachine.donotpresent', '.apdisk', 'System Volume Information',
               '$RECYCLE.BIN', 'Desktop DB', 'Desktop DF'}


def golden_empty(plist, device):
    """Golden: True when the volume of DEVICE has no file, False when it has, None when it cannot be read. A volume
    that is not mounted is mounted read-only, then unmounted."""
    import os
    import subprocess
    mounted_here = False
    try:
        point = plist('diskutil', 'info', '-plist', device).get('MountPoint')
        if not point:
            subprocess.run(['diskutil', 'mount', 'readOnly', device], capture_output=True, timeout=120)
            point = plist('diskutil', 'info', '-plist', device).get('MountPoint')
            mounted_here = bool(point)
        if not point:
            return None
        for name in os.listdir(point):
            if name == '.Trashes':          # files put in the Trash are still files
                errors = []
                if any(f != '.DS_Store' and not f.startswith('._')
                       for _, _, files in os.walk(os.path.join(point, name), onerror=errors.append) for f in files):
                    return False
                if errors:
                    return None
            elif name not in GOLDEN_JUNK and not name.startswith('._'):
                return False
        return True
    except Exception:
        return None
    finally:
        if mounted_here:
            subprocess.run(['diskutil', 'unmount', device], capture_output=True, timeout=120)


def golden_in_use(plist, apfs, listing, name):
    """Golden: what says disk NAME may not be erased, or None. A disk with no file, whatever its name and format, may
    be; so may Golden's own. A volume that cannot be read is never taken as empty."""
    unreadable = 'a volume Golden cannot read'
    stores = set()
    for container in apfs.get('Containers', []):
        here = [s['DeviceIdentifier'] for s in container.get('PhysicalStores', [])
                if s['DeviceIdentifier'].startswith(name + 's') or s['DeviceIdentifier'] == name]
        if not here:
            continue
        stores.update(here)
        volumes = container.get('Volumes', [])
        names = {v.get('Name') for v in volumes}
        if 'Golden' in names and names <= GOLDEN_VOLUMES:
            continue
        for volume in sorted(volumes, key=lambda v: v.get('Name') in GOLDEN_VOLUMES):    # name the other one
            if {'Preboot', 'Recovery', 'VM', 'Update'} & set(volume.get('Roles') or []):
                continue
            empty = golden_empty(plist, volume['DeviceIdentifier'])
            if not empty:
                return volume.get('Name') or unreadable
    entry = next((d for d in listing.get('AllDisksAndPartitions', []) if d.get('DeviceIdentifier') == name), {})
    parts = entry.get('Partitions', [])
    for part in parts:
        device, kind = part.get('DeviceIdentifier'), part.get('Content')
        if kind in ('EFI', 'Microsoft Reserved', 'Apple_Boot'):
            continue
        if kind in ('Apple_APFS', 'Apple_APFS_ISC', 'Apple_APFS_Recovery'):
            if device not in stores and kind == 'Apple_APFS':
                return unreadable
            continue
        empty = golden_empty(plist, device)
        if not empty:
            return part.get('VolumeName') or unreadable
    if not parts and name not in stores:        # no partition: a new disk, or one volume on the whole disk
        info = plist('diskutil', 'info', '-plist', name)
        if info.get('FilesystemType') or info.get('VolumeName'):
            if not golden_empty(plist, name):
                return info.get('VolumeName') or unreadable
        elif (info.get('Content') or '') not in ('', 'GUID_partition_scheme', 'FDisk_partition_scheme',
                                                 'Apple_partition_scheme'):
            return unreadable
    return None


def other_system(plist, apfs, listing, name, stick=False):
    """Golden: the volume that says disk NAME is in use, or None. To install: see golden_in_use. As a USB STICK: any
    disk without a macOS."""
    if not stick:
        return golden_in_use(plist, apfs, listing, name)
    for container in apfs.get('Containers', []):
        if any(s['DeviceIdentifier'].startswith(name + 's') for s in container.get('PhysicalStores', [])):
            for volume in container.get('Volumes', []):
                if {'System', 'Data'} & set(volume.get('Roles') or []):
                    return volume.get('Name') or 'a volume without a name'
    return None
'''

MOUNT = '''                golden_mount(host, admin, part['DeviceIdentifier'], name)
'''

MOUNT_HELP = '''def golden_mount(host, admin, device, name):
    """Golden: mount DEVICE, a partition the erase just made. A new EFI partition is not always ready at once: try
    again, then format it again (it is still empty), then mount it without diskutil."""
    import time
    again = lambda *argv: host.run(admin + list(argv), check=False, timeout=300).returncode == 0
    for wait in (0, 2, 4, 8):
        time.sleep(wait)
        if again('diskutil', 'mount', device):
            return
    if name == 'EFI':
        again('diskutil', 'unmount', 'force', device)
        again('newfs_msdos', '-F', '32', '-v', 'EFI', '/dev/r' + device)
        time.sleep(3)
        if again('diskutil', 'mount', device):
            return
        point = '/private/var/tmp/golden-efi-' + device
        os.makedirs(point, exist_ok=True)
        if again('mount_msdos', '-u', str(os.getuid()), '-g', str(os.getgid()), '/dev/' + device, point):
            return
    raise StickError('%s (%s) does not mount' % (device, name))


'''

# file: ((text in HAO's source, text in Golden's), ...); each text is there exactly once
EDITS = {
    # A piece built by this Xcode has a table of strings relative to the table. For such a pair of relocations (a named
    # symbol taken away from a place in a section) the field is that place's address, as Apple's linker reads it.
    'patches/golden-gate-userspace/src/codeid_carrier.py': (
        ("                    else:                                # the field is the difference itself\n"
         "                        result = address_of(obj_index, sub_original + field) - sub_address\n",
         "                    else:\n"
         "                        inside = lambda at: obj.section_at(at) == symbolnum2 - 1\n"
         "                        if extern:                       # the field is the target's address\n"
         "                            place = field\n"
         "                        else:                            # the field is the difference itself\n"
         "                            place = sub_original + field\n"
         "                        if not inside(place):\n"
         "                            raise Unsupported(f'{obj.name}: difference to {place:#x}, outside its section')\n"
         "                        result = address_of(obj_index, place) - sub_address\n"),),
    'pipeline/targets/generic.json': (
        (' "generic": true,\n', ' "generic": true,\n "gpu": "Intel HD 620 Graphics",\n'),),
    'pipeline/sets/generic.txt': (
        ('hao-runtime\n', 'hao-runtime\ngolden-graphics\n'),
        ('opencore-generic\n', 'golden-opencore\n')),
    'pipeline/order.txt': (
        ('golden-gate-dyld-internal          #', 'golden-graphics                    # Kaby Lake graphics programs '
         'beside Tahoe\'s kernel drivers\ngolden-gate-dyld-internal          #'),
        ('hao-opencore                       #', 'golden-opencore                    # this computer\'s OpenCore EFI, '
         'right before hao-opencore\nhao-opencore                       #')),
    ASSEMBLY: (('"name": "macOS",', '"name": "Golden",\n  "disk_need_gb": 40,'),),
    'patches/hao-opencore/src/config_reasons.py': (
        ("        config = plistlib.load(f)\n    if args.command == 'list':",
         "        config = plistlib.load(f)\n    if '#Golden' in config:\n"
         "        print('config-reasons: this is the EFI of a computer Golden is made for: its own settings are kept')\n"
         "        return 0\n    if args.command == 'list':"),),
    'patches/hao-opencore/apply.sh': (
        ("            'auxKCAtBoot=false'):", "            'auxKCAtBoot=false', '-v', 'keepsyms=1', 'debug=0x100'):"),),
    'tools/hao/src/disks.py': (
        ("POLICIES = ('external', 'internal')\n", "POLICIES = ('external', 'internal')\n" + GUARD),
        # an internal disk or an external one (USB, Thunderbolt): the checks below are what protect the Mac disks
        ("    if policy == 'internal':\n        if not internal:\n            return 'not internal'\n        if removable:\n"
         "            return 'removable'\n        if info.get('BusProtocol') == 'USB':\n            return 'USB'\n",
         "    if policy == 'internal':\n        pass    # Golden: internal and external disks\n"),
        ("    size = info.get('TotalSize') or info.get('Size') or 0\n    if size < minimum_bytes:",
         "    try:\n        other = other_system(lambda *argv: _plist(host, *argv), _plist(host, 'diskutil', 'apfs', 'list', '-plist'),\n"
         "                             _plist(host, 'diskutil', 'list', '-plist', name), name, stick=policy == 'external')\n"
         "    except LP.PatchError:\n        return 'diskutil cannot say what is on it'\n"
         "    if other:\n"
         "        return 'holds \"%s\": Golden never erases a disk with files on it' % other\n"
         "    size = info.get('TotalSize') or info.get('Size') or 0\n    if size < minimum_bytes:")),
    'pipeline/stages/golden-image.py': (
        ("class DiskTarget(Target):", GUARD.strip('\n') + "\n\n\nclass DiskTarget(Target):"),
        ("            if not internal:\n                return 'not internal'\n            if removable:\n"
         "                return 'removable'\n            if info.get('BusProtocol') == 'USB':\n                return 'USB'\n",
         "            pass    # Golden: internal and external disks\n"),
        ("            return 'holds the running system'\n        size = ",
         "            return 'holds the running system'\n"
         "        other = other_system(plist, plist('diskutil','apfs','list','-plist'),\n"
         "                             plist('diskutil','list','-plist',self.name), self.name)\n"
         "        if other:\n"
         "            return 'holds \"%s\": Golden never erases a disk with files on it' % other\n"
         "        size = ")),
    'tools/hao/src/stick.py': (
        ('SCAN_POLICY = 0x00000801            # FILE_SYSTEM_LOCK | FS_NTFS (Basic Data partitions), no DEVICE_LOCK', "SCAN_POLICY = 0                     # Golden: the stick's menu shows every disk, as the computer's own EFI does"),
        ("BOOT_NAME, KIT_NAME = 'HAOBOOT', 'HAO'", "BOOT_NAME, KIT_NAME = 'GOLDENBOOT', 'GoldenUSB'"),
        ("RECOVERY_LABEL = 'hao Installer'", "RECOVERY_LABEL = 'Golden Installer'"),
        ("args='--kit \"$D/kit\" %(assembly)s", "args='--kit \"$D/kit\" --profile generic %(assembly)s"),
        ("                host.run(admin + ['diskutil', 'mount', part['DeviceIdentifier']])\n", MOUNT),
        ("def mounted_parts(host, disk,", MOUNT_HELP + "def mounted_parts(host, disk,"),
        # Spotlight indexes the stick while it is written: its files come and go, and are not the installer's
        ("    for here, dirs, files in os.walk(top):\n        for name in dirs + files:\n",
         "    for here, dirs, files in os.walk(top):\n"
         "        if Path(here) == top:\n"
         "            dirs[:] = [d for d in dirs if not (d.startswith('.') and _skipped_top(d))]\n"
         "            files = [f for f in files if not (f.startswith('.') and _skipped_top(f))]\n"
         "        for name in dirs + files:\n"),
        ("    (Path(parts[KIT_NAME][1]) / BUILD_DIR).mkdir(exist_ok=True)\n",
         "    (Path(parts[KIT_NAME][1]) / '.metadata_never_index').touch()      # Golden: no Spotlight on the stick\n"
         "    (Path(parts[KIT_NAME][1]) / BUILD_DIR).mkdir(exist_ok=True)\n")),
    'tools/hao/src/installer.py': (
        ('macOS asks for your password (once, for that step only)', 'Golden uses the password given at the start'),
        ("['diskutil', 'list', '-plist', 'internal', 'physical']", "['diskutil', 'list', '-plist', 'physical']"),
        ("On the Intel Mac: hold Option while it starts, choose EFI Boot, then in the '\n"
         "           'Recovery open Terminal and run /Volumes/HAO/install'",
         "On the computer: open its boot menu, choose the USB stick, then in the '\n"
         "           'Recovery open Terminal and run /Volumes/GoldenUSB/install'")),
}


class Stop(Exception):
    pass


def edit(top):
    for name, changes in EDITS.items():
        path = top / name
        text = path.read_text()
        for old, new in changes:
            if new in text:
                continue
            if text.count(old) != 1:
                raise Stop('%s is not the source Golden expects' % name)
            text = text.replace(old, new)
        path.write_text(text)


def copy_new(source, target):
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, symlinks=True, ignore=JUNK)
    for path in [target, *target.rglob('*')]:
        if not path.is_symlink():
            program = path.is_dir() or path.stat().st_mode & 0o100
            path.chmod(0o755 if program else 0o644)


def add_row(top, lock, name, folder, about):
    """An input row for the folder STORE/inputs/FOLDER: its SHA-256 and place."""
    row = top / COMMON / name
    row.write_text('# %s\n%s store/inputs/%s\n' % (about, '0' * 64, folder))
    value = lock['row_hash'](str(top / COMMON), name, str(top / 'store/inputs' / folder))
    row.write_text('# %s\n%s store/inputs/%s\n' % (about, value, folder))


def identity(config, kept):
    """A computer whose EFI has no serial number gets random values, made once and kept for this build folder."""
    generic = config['PlatformInfo']['Generic']
    if generic.get('SystemSerialNumber'):
        return
    if kept.is_file():
        generic.update(plistlib.loads(kept.read_bytes()))
        return
    letters = '0123456789ABCDEFGHJKLMNPQRSTUVWXYZ'
    pick = lambda count, of=letters: ''.join(secrets.choice(of) for _ in range(count))
    made = dict(SystemSerialNumber=pick(3) + pick(1, 'CDFGHJKLMNPQRSTVWXYZ') + pick(1, '123456789CDFGHJKLMNPQRTVWXY')
                + pick(7), MLB=pick(17), SystemUUID=str(uuid.uuid4()).upper(), ROM=secrets.token_bytes(6))
    kept.write_bytes(plistlib.dumps(made))
    generic.update(made)


def add_apfs(config, drivers, driver=APFS):
    """Put Apple's APFS driver in the EFI. OpenCore otherwise loads it from each APFS container, and the container the
    installation makes holds none: the Golden disk did not appear in the picker."""
    if not driver.is_file():
        raise Stop('%s is missing: build Golden on a Mac with an Intel macOS' % driver)
    shutil.copyfile(driver, drivers / 'apfs.efi')
    listed = config['UEFI']['Drivers']
    apfs = next((entry for entry in listed if isinstance(entry, dict) and entry.get('Path') == 'apfs.efi'), None)
    if apfs is None:
        apfs = dict(Arguments='', Comment='APFS', Enabled=True, LoadEarly=False, Path='apfs.efi')
        listed.append(apfs)
    for other in listed:                        # an OpenCore that has more keys per driver wants them on every one
        if isinstance(other, dict) and other is not apfs:
            for key, value in other.items():    # also for an apfs.efi entry that was already in the EFI without them
                apfs.setdefault(key, value)


def apply(top, lock, recipes, efi, graphics, build):
    """Put Golden's recipes, EFI (folder with EFI/OC) and GRAPHICS driver in the checkout TOP."""
    golden_haswell.restore(top, EDITS)
    edit(top)
    for recipe in sorted(p for p in recipes.iterdir() if (p / 'patch.json').is_file()
                         and p.name != golden_haswell.OTHER_RECIPE):
        copy_new(recipe, top / 'patches' / recipe.name)
        for script in (top / 'patches' / recipe.name).rglob('*.sh'):
            script.chmod(0o755)
    (top / 'tools/golden').mkdir(exist_ok=True)
    for tool in ('golden_disks.py', 'golden_logs.py'):
        shutil.copyfile(recipes.parent / 'installer' / tool, top / 'tools/golden' / tool)
    store = top / 'store/inputs'
    if golden_haswell.HD4600:
        golden_haswell.adapt(top)
        golden_haswell.selectors(recipes / 'golden-haswell/src/metalold_selectors.m', store / 'golden-selectors')
        golden_haswell.adapter(recipes / 'golden-haswell/src/framebuffer', store / 'golden-selectors')
    else:
        copy_new(graphics / 'System', store / 'golden-graphics-kbl/System')
    copy_new(efi / 'EFI', store / 'golden-efi/EFI')
    path = store / 'golden-efi/EFI/OC/config.plist'
    config = plistlib.loads(path.read_bytes())
    identity(config, build / 'identity.plist')
    config['#Golden'] = golden_haswell.LABEL
    add_apfs(config, path.parent / 'Drivers')
    path.write_bytes(plistlib.dumps(config, sort_keys=False))
    path.chmod(0o644)
    if not golden_haswell.HD4600:
        add_row(top, lock, 'golden_graphics', 'golden-graphics-kbl', 'Kaby Lake graphics programs taken from this Mac\'s Tahoe')
    else:
        add_row(top, lock, 'golden_selectors', 'golden-selectors', 'Metal functions and framebuffer reads the HD 4600 driver lacks')
    add_row(top, lock, 'golden_efi', 'golden-efi', 'OpenCore EFI of this computer')
