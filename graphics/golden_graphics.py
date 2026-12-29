"""Golden Graphics: gets the Intel Kaby Lake graphics driver of a Tahoe ready for macOS 27.
Golden Build gives it the Tahoe it downloads (--root), so the driver is the same for everyone.

macOS 27 has no Intel graphics driver, and Tahoe keeps the main program of the Kaby Lake Metal driver only inside
its shared cache. This tool copies Tahoe's Kaby Lake graphics bundles, takes the programs that live only in the cache
out of it, marks every file x86_64 (macOS 27's Metal compiler refuses the x86_64h mark), signs them and loads each one
as a check. Everything goes to a new folder; the running system is never changed and no password is needed.
"""
import argparse
import datetime
import hashlib
import json
import os
import platform
import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXTENSIONS = 'System/Library/Extensions'
BUNDLES = ('AppleIntelKBLGraphics*.bundle', 'AppleIntelGraphicsShared.bundle')
METAL = 'AppleIntelKBLGraphicsMTLDriver.bundle'
KEXTS = ('AppleIntelKBLGraphics.kext', 'AppleIntelKBLGraphicsFramebuffer.kext')
CACHES = ('System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld', 'System/Library/dyld')
ARCH = 'x86_64h'
X86_64, ALL, HASWELL = 0x01000007, 3, 8

LOADER = r'''
#include <dlfcn.h>
#include <stdio.h>
#include <objc/runtime.h>
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    if (!dlopen(argv[1], RTLD_NOW | RTLD_LOCAL)) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    if (argc > 2 && !objc_getClass(argv[2])) { fprintf(stderr, "class %s is missing\n", argv[2]); return 1; }
    return 0;
}
'''


class Stop(Exception):
    pass


def say(text=''):
    print(text, flush=True)


def run(*args):
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if done.returncode:
        raise Stop('%s failed:\n%s' % (Path(str(args[0])).name, (done.stderr or done.stdout).strip()[-1500:]))
    return done.stdout


def slices(path):
    """[(offset of the Mach-O header, cpu, subtype, offset of the fat entry or None)]; empty when PATH is no program."""
    with open(path, 'rb') as f:
        head = f.read(4096)
        if len(head) < 12:
            return []
        magic, = struct.unpack('>I', head[:4])
        if magic == 0xCFFAEDFE:
            cpu, sub = struct.unpack_from('<II', head, 4)
            return [(0, cpu, sub & 0xFFFFFF, None)]
        if magic not in (0xCAFEBABE, 0xCAFEBABF):
            return []
        count, = struct.unpack_from('>I', head, 4)
        size = 20 if magic == 0xCAFEBABE else 32
        if count > 20:      # a Java class file, not a program
            return []
        found = []
        for i in range(count):
            at = 8 + i * size
            cpu, sub = struct.unpack_from('>II', head, at)
            offset, = struct.unpack_from('>I' if size == 20 else '>Q', head, at + 8)
            found.append((offset, cpu, sub & 0xFFFFFF, at))
        return found


def relabel(path):
    """Marks PATH's x86_64h code x86_64. True when the file changed."""
    parts = slices(path)
    if any(cpu == X86_64 and sub == ALL for _, cpu, sub, _ in parts):
        return False
    haswell = [p for p in parts if p[1] == X86_64 and p[2] == HASWELL]
    if not haswell:
        raise Stop('%s has no Intel code' % path)
    os.chmod(path, 0o755)
    with open(path, 'r+b') as f:
        for offset, _, _, entry in haswell:
            f.seek(offset + 8)
            f.write(bytes([ALL]))
            if entry is not None:
                f.seek(entry + 7)
                f.write(bytes([ALL]))
    return True


def sign(path, folder):
    """Signs PATH ad hoc on a copy in FOLDER: inside its bundle, codesign judges the bundle's old Apple seal instead."""
    folder.mkdir()
    copy = folder / path.name
    shutil.copyfile(path, copy)
    copy.chmod(0o755)
    run('/usr/bin/codesign', '-f', '-s', '-', '-i', path.name, copy)
    run('/usr/bin/codesign', '-v', '--strict', copy)
    os.replace(copy, path)
    folder.rmdir()


def load(loader, path, principal):
    """None when LOADER loads PATH, else why not."""
    done = subprocess.run([str(loader), str(path)] + ([principal] if principal else []), capture_output=True, text=True)
    if done.returncode == 0:
        return None
    return done.stderr.strip() or 'it stopped with signal %d' % -done.returncode


def reason(text):
    """A dlopen message without the file's own path."""
    return text.split('): ', 1)[-1]


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def info(folder):
    try:
        with open(folder / 'Contents/Info.plist', 'rb') as f:
            return plistlib.load(f)
    except (OSError, plistlib.InvalidFileException):
        return {}


def system(root):
    with open(root / 'System/Library/CoreServices/SystemVersion.plist', 'rb') as f:
        v = plistlib.load(f)
    return v['ProductVersion'], v['ProductBuildVersion']


def programs(folder):
    return [p for p in sorted(folder.rglob('*')) if p.is_file() and not p.is_symlink() and slices(p)]


def prepare(root, out, cutter):
    version, build = system(root)
    if not version.startswith('26.'):
        raise Stop('Start this on macOS Tahoe (26). This system is macOS %s.' % version)
    if platform.machine() != 'x86_64':
        raise Stop('Start this on an Intel computer.')
    say('macOS Tahoe %s (%s)' % (version, build))
    source = root / EXTENSIONS
    found = sorted({b for pattern in BUNDLES for b in source.glob(pattern) if b.is_dir()})
    if source / METAL not in found:
        raise Stop('%s is not in this Tahoe.' % METAL)
    cache = next((root / c for c in CACHES if (root / c / ('dyld_shared_cache_' + ARCH)).is_file()), None)
    if cache is None:
        raise Stop('The shared cache of Tahoe (%s) was not found.' % ARCH)

    target = out / EXTENSIONS
    target.mkdir(parents=True)
    say('\n1. Copying %d graphics bundles' % len(found))
    for bundle in found:
        # cp without -p: ditto also copies Apple's "restricted" flag, which System Integrity Protection refuses
        run('/bin/cp', '-RX', bundle, target / bundle.name)
        run('/bin/chmod', '-R', 'u+w', target / bundle.name)

    say('2. Taking the missing programs out of the shared cache')
    origin, reports = {}, out / 'reports'
    reports.mkdir()
    for bundle in found:
        for path in cutter.paths(cache, '/%s/%s/' % (EXTENSIONS, bundle.name)):
            place = out / path.lstrip('/')
            if place.exists():
                continue
            say('   %s' % place.name)
            place.parent.mkdir(parents=True, exist_ok=True)
            record = cutter.cut(cache, path, place)
            (reports / (place.name + '.json')).write_text(json.dumps(record, indent=1))
            origin[str(place)] = 'cache'
        name = info(target / bundle.name).get('CFBundleExecutable')
        if name and not (target / bundle.name / 'Contents/MacOS' / name).is_file():
            raise Stop('The program of %s is neither on the disk nor in the cache.' % bundle.name)

    say('3. Marking and signing')
    loader = out / 'loader'
    (out / 'loader.m').write_text(LOADER)
    run('/usr/bin/xcrun', 'clang', '-arch', 'x86_64', '-lobjc', '-o', loader, out / 'loader.m')
    files = []
    for bundle in found:
        for p in programs(target / bundle.name):
            changed = relabel(p)
            if changed or str(p) in origin:
                sign(p, out / 'signing')
            files.append((bundle, p, changed))

    say('4. Loading each file')
    failed, listed = [], []
    for bundle, p, changed in files:
        meta = info(target / bundle.name)
        principal = meta.get('NSPrincipalClass') if p.name == meta.get('CFBundleExecutable') else None
        why = load(loader, p, principal)
        apple = None
        if why and str(p) not in origin:    # some files load only inside Apple's own programs
            apple = load(loader, source / p.relative_to(target), principal)
        same = bool(apple) and reason(apple) == reason(why)
        good = why is None or same
        say('   %-7s %s%s' % ('OK' if good else 'FAILED', p.name, "  (as Apple's own copy)" if same else ''))
        if not good:
            failed.append('%s: %s' % (p.name, why))
        listed.append(dict(path=str(p.relative_to(out)), source=origin.get(str(p), 'disk'), relabelled=changed,
                           loads=why is None, as_apple=same, sha256=sha(p)))
    for extra in (loader, out / 'loader.m'):
        extra.unlink()
    manifest = dict(format=1, made=datetime.datetime.now().isoformat(timespec='seconds'), tahoe=version,
                    build=build, kexts={k: info(source / k).get('CFBundleVersion') for k in KEXTS},
                    files=listed, problems=failed)
    (out / 'golden-graphics.json').write_text(json.dumps(manifest, indent=1) + '\n')
    return failed


class Cutter:
    """golden_cut.py, over the shared cache reader and cutter of HAO by lythka (hao/, MIT license)."""

    def __init__(self):
        sys.path.insert(0, str(HERE))
        import golden_cut
        self.golden_cut = golden_cut

    def paths(self, folder, prefix):
        return self.golden_cut.paths(folder, ARCH, prefix)

    def cut(self, folder, path, out):
        try:
            return self.golden_cut.cut(folder, ARCH, path, out)
        except (self.golden_cut.cache_dylib.ExtractError, LookupError, ValueError, OSError, struct.error) as error:
            raise Stop('%s cannot be taken out of the cache:\n%s' % (Path(path).name, str(error)[:3000]))


def main():
    parser = argparse.ArgumentParser(description='Prepares the Intel Kaby Lake graphics driver for Golden.')
    parser.add_argument('--root', type=Path, default=Path('/'), help='the Tahoe system to read (default: this one)')
    parser.add_argument('--out', type=Path, default=Path.home() / 'Desktop/Golden-Graphics-KBL')
    args = parser.parse_args()
    out = args.out
    say('Golden Graphics - Intel Kaby Lake (HD 615, 620, 630)\n')
    number = 2
    while out.exists():
        out = args.out.with_name('%s-%d' % (args.out.name, number))
        number += 1
    try:
        out.mkdir(parents=True)
        failed = prepare(args.root, out, Cutter())
    except (Stop, OSError, ValueError, LookupError) as error:
        text = 'STOPPED: %s' % error
        say('\n' + text)
        (out / 'error.txt').write_text(text + '\n')
        say('\nThe message is in %s' % (out / 'error.txt'))
        return 1
    say()
    if failed:
        say('NOT READY: %d file(s) did not load.' % len(failed))
        for line in failed:
            say('  ' + line)
    else:
        say('READY: every file loads as it should.')
    say('Folder: %s' % out)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
