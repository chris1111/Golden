"""Golden Check: does macOS 27 have everything the prepared Kaby Lake driver asks for?

Uses a Stambha stick with macOS 27 on it. The stick is only read. Work files go to a temporary folder that is removed
at the end.
"""
import argparse
import base64
import json
import plistlib
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import golden_cut  # noqa: E402
import golden_ipsw  # noqa: E402
from golden_graphics import Stop, run, say  # noqa: E402

dsc = golden_cut.dsc
DRIVERS = ('AppleIntelKBLGraphicsMTLDriver', 'AppleIntelKBLGraphicsGLDriver')
CRYPTEX = 'Cryptex1,RosettaOS'    # macOS 27 keeps its Intel libraries apart, for Rosetta
GB = 1000 ** 3


def provided(cache, path):
    """Every name PATH gives in CACHE, its re-exported libraries included; None when PATH is not in the cache."""
    names, seen, stack = set(), set(), [path]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        try:
            image = cache.image(current)
        except LookupError:
            if current == path:
                return None
            continue
        names.update(image.exports())
        stack += [p for cmd, p in image.dylibs if cmd == dsc.LC_REEXPORT_DYLIB]
    return names


def compare(cache, record):
    """(how many names RECORD asks for, missing libraries, {library: missing names})"""
    asked, absent, missing = 0, [], {}
    for library in record['dependencies']:
        path = library['path']
        wanted = record['binds'].get(path, [])
        asked += len(wanted)
        have = provided(cache, path)
        if have is None:
            if not library['weak']:
                absent.append(path)
            continue
        lost = sorted(set(wanted) - have)
        if lost:
            missing[path] = lost
    return asked, absent, missing


def stick():
    found = sorted(Path('/Volumes').glob('*/stela/install/*/payload.json'))
    if not found:
        raise Stop('No Stambha stick with macOS 27 was found. Plug it in and start again.')
    return found[-1].parent


def image(folder, work):
    """macOS 27's Intel library image, decrypted into WORK."""
    manifest, paths = golden_ipsw.pieces(folder)
    say('macOS %s (%s) on the stick' % (manifest['product_version'], manifest['product_build']))
    with zipfile.ZipFile(golden_ipsw.Pieces(paths)) as ipsw:
        identities = plistlib.loads(ipsw.read('BuildManifest.plist'))['BuildIdentities']
        wanted = [identities[i['index']] for i in manifest['identities']]
        names = {i['Manifest'][CRYPTEX]['Info']['Path'] for i in wanted if CRYPTEX in i['Manifest']}
        if len(names) != 1:
            raise Stop('The library image of macOS 27 was not found on the stick (%d).' % len(names))
        name = names.pop()
        size = ipsw.getinfo(name).file_size
        if shutil.disk_usage(work).free < 3 * size + 5 * GB:
            raise Stop('This needs %d GB free on this disk.' % (3 * size // GB + 6))
        say('\n1. Copying %s (%.1f GB)' % (name, size / GB))
        packed = work / 'image.aea'
        with ipsw.open(name) as source, open(packed, 'wb') as target:
            shutil.copyfileobj(source, target, 1 << 22)
    with open(packed, 'rb') as f:
        fields = golden_ipsw.auth_data(f)
    disk = work / 'image.dmg'
    if fields is None:
        packed.rename(disk)
        return manifest, disk
    say('2. Opening it')
    pem = next((k['key_pem'] for k in manifest['aea_keys'] if k['member'] == name), None)
    if pem is None:
        raise Stop('The stick has no key for %s.' % name)
    key = golden_ipsw.archive_key(fields, pem)
    run('/usr/bin/aea', 'decrypt', '-i', packed, '-o', disk, '-key-value',
        'base64:' + base64.b64encode(key).decode())
    packed.unlink()
    return manifest, disk


def check(driver, folder, work):
    records = {}
    for name in DRIVERS:
        path = driver / 'reports' / (name + '.json')
        if not path.is_file():
            raise Stop('%s was not found. Run Golden_Graphics.tool first.' % path)
        records[name] = json.loads(path.read_text())
    manifest, disk = image(folder, work)
    mount = work / 'mount'
    mount.mkdir()
    run('/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-noautofsck', '-mountpoint', mount, disk)
    try:
        usual = mount / 'System/Library/dyld/dyld_shared_cache_x86_64'
        caches = [usual.parent] if usual.is_file() else sorted(
            p.parent for p in mount.rglob('dyld_shared_cache_x86_64'))
        if not caches:
            raise Stop('macOS 27 has no Intel library cache in this image.')
        say('3. Comparing')
        cache, result = dsc.Cache(caches[0], 'x86_64'), {}
        try:
            for name, record in records.items():
                result[name] = compare(cache, record)
        finally:
            cache.close()
    finally:
        run('/usr/bin/hdiutil', 'detach', '-force', mount)
    return manifest, result


def report(manifest, result):
    lines, good = [], True
    title = 'macOS %s (%s)' % (manifest['product_version'], manifest['product_build'])
    for name, (asked, absent, missing) in result.items():
        lost = sum(map(len, missing.values()))
        lines.append('\n%s: asks for %d names, %d missing in %s' % (name, asked, lost, title))
        lines += ['  MISSING LIBRARY  %s' % p for p in absent]
        for path, names in missing.items():
            lines.append('  %s' % path)
            lines += ['      %s' % n for n in names]
        good = good and not absent and not lost
    lines.append('\nRESULT: %s' % ('macOS 27 has everything the driver asks for.' if good else
                                   'some things are missing, see the list above.'))
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='Compares the prepared Kaby Lake driver with macOS 27.')
    parser.add_argument('--driver', type=Path, default=Path.home() / 'Desktop/Golden-Graphics-KBL')
    parser.add_argument('--stick', type=Path, help='the stela/install/BUILD folder (default: looked for in /Volumes)')
    args = parser.parse_args()
    say('Golden Check - Intel Kaby Lake driver against macOS 27\n')
    try:
        with tempfile.TemporaryDirectory(prefix='golden-check-', dir=Path.home()) as work:
            text = report(*check(args.driver, args.stick or stick(), Path(work)))
        (args.driver / 'macos27-check.txt').write_text(text + '\n')
    except (Stop, OSError, ValueError, LookupError, zipfile.BadZipFile) as error:
        say('\nSTOPPED: %s' % (error or type(error).__name__))
        return 1
    say(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
