"""python3 check_efi.py CONFIG_PLIST: every file it names exists, and it holds no serial number."""
import plistlib
import sys
from pathlib import Path

config = Path(sys.argv[1])
oc, c, bad = config.parent, plistlib.loads(config.read_bytes()), []
named = [('ACPI', a['Path']) for a in c['ACPI']['Add']] + [('Drivers', d['Path']) for d in c['UEFI']['Drivers']]
named += [('Tools', t['Path']) for t in c['Misc']['Tools']]
for k in c['Kernel']['Add']:
    named += [('Kexts', k['BundlePath'] + '/' + k[part]) for part in ('PlistPath', 'ExecutablePath') if k[part]]
named.append(('Resources/Image', c['Misc']['Boot']['PickerVariant'].replace('\\', '/') + '/Background.icns'))
bad += ['missing: %s/%s' % n for n in named if not (oc / n[0] / n[1]).is_file()]
bad += ['not empty: %s' % k for k in ('SystemSerialNumber', 'MLB', 'SystemUUID', 'ROM')
        if c['PlatformInfo']['Generic'].get(k)]
print('\n'.join(bad) or '%s: %d files, no serial number' % (config, len(named)))
sys.exit(bool(bad))
