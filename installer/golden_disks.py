"""The disks of this computer for the installer window, as JSON: [{disk, name, size, holds, refused}]. The rules are the
engine's own (disks.refusal), so the window never offers a disk the engine would refuse. Every physical disk is
listed: one that may not be erased is shown with the reason.

  golden_disks.py STICK
"""
import json
import plistlib
import re
import sys
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOP / 'tools/hao/src'))
import disks  # noqa: E402
import macos  # noqa: E402

ASSEMBLY = TOP / 'pipeline/assemblies/generic-26B131.json'


def names(host, disk):
    """The volumes on DISK as the user knows them."""
    apfs = plistlib.loads(host.run(['diskutil', 'apfs', 'list', '-plist']).stdout)
    out = [volume.get('Name') for container in apfs['Containers']
           if any(s['DeviceIdentifier'].startswith(disk + 's') for s in container.get('PhysicalStores', []))
           for volume in container.get('Volumes', []) if not {'Preboot', 'Recovery', 'VM', 'Data', 'Update'} & set(volume.get('Roles', []))]
    listing = plistlib.loads(host.run(['diskutil', 'list', '-plist', disk]).stdout)
    for part in (listing.get('AllDisksAndPartitions') or [{}])[0].get('Partitions', []):
        if part.get('Content') != 'EFI' and part.get('VolumeName'):
            out.append(part['VolumeName'])
    return [name for name in out if name]


def holds(volumes, why):
    """The line under a disk that may be erased says it is empty, whatever its volume is called."""
    if not why and 'Golden' not in volumes:
        return 'Empty (%s)' % volumes[0] if volumes else 'Empty'
    return ', '.join(volumes[:2]) or 'Empty'


def reason(why):
    held = re.match(r'holds "(.*)": Golden', why)
    if held:
        return 'Holds “%s”' % held.group(1)
    return 'Too small' if why.startswith('too small') else why[:1].upper() + why[1:]


def stick_disk(host, stick):
    """diskN of the installer's USB stick, or None."""
    lines = host.run(['df', '-P', str(stick)]).stdout.decode(errors='replace').splitlines()[1:]
    found = re.match(r'/dev/(disk[0-9]+)', lines[0]) if lines else None
    return found.group(1) if found else None


def rows(host, stick):
    minimum = json.loads(ASSEMBLY.read_text())['size_bytes']
    listing = plistlib.loads(host.run(['diskutil', 'list', '-plist', 'physical']).stdout)
    out, own = [], stick_disk(host, stick)
    for disk in listing.get('WholeDisks', []):
        why = disks.refusal(host, disk, 'internal', minimum, sources=[stick])
        if why and why.startswith('virtual'):
            continue
        if disk == own:
            why = 'the installer’s USB stick'
        info, _ = disks.describe(host, disk)
        name = (info.get('MediaName') or info.get('IORegistryEntryName') or disk).strip()
        out.append(dict(disk='/dev/' + disk, name=name, size=info.get('TotalSize') or info.get('Size') or 0,
                        holds=holds(names(host, disk), why), refused=reason(why) if why else None))
    return out


if __name__ == '__main__':
    print(json.dumps(rows(macos.SystemHost(), sys.argv[1])))
