"""The installer window: compile it, and put it in a copy of Tahoe's Recovery in the place of "Reinstall macOS"."""
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import golden_recovery

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'installer'
NAME = 'Install macOS Golden Gate'
VOLUME = 'macOS Base System'


class Stop(Exception):
    pass


def run(log, *args, **more):
    done = subprocess.run([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          errors='replace', **more)
    log.write('$ %s\n%s' % (' '.join(map(str, args)), done.stdout))
    log.flush()
    if done.returncode:
        raise Stop('%s failed, see window.txt' % Path(str(args[0])).name)
    return done.stdout


def key(image):
    """What the finished Recovery is made from: the same key, nothing to make again."""
    files = sorted(p for p in SOURCE.rglob('*') if p.is_file() and p.name != '.DS_Store')
    h = hashlib.sha256(('%s %d' % (image.name, image.stat().st_size)).encode())
    for path in files + [HERE / 'golden_app.py', HERE / 'golden_recovery.py']:
        h.update(path.name.encode() + b'\0' + path.read_bytes())
    return h.hexdigest()


def compile_app(folder, log):
    app = folder / (NAME + '.app')
    contents = app / 'Contents'
    (contents / 'MacOS').mkdir(parents=True)
    (contents / 'Resources').mkdir()
    for picture in ('GoldenGate.png', 'GoldenGate.icns', 'disk.png'):
        shutil.copyfile(SOURCE / 'art' / picture, contents / 'Resources' / picture)
    (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(
        CFBundleIdentifier='com.golden.installer', CFBundleName='macOS Golden Gate', CFBundleDisplayName=NAME,
        CFBundleExecutable='GoldenInstaller', CFBundleIconFile='GoldenGate', CFBundlePackageType='APPL',
        CFBundleInfoDictionaryVersion='6.0', CFBundleShortVersionString='1.0', CFBundleVersion='1',
        LSMinimumSystemVersion='11.0', NSPrincipalClass='NSApplication', NSHighResolutionCapable=True,
        NSRequiresAquaSystemAppearance=False)))
    run(log, 'xcrun', 'clang', '-arch', 'x86_64', '-mmacosx-version-min=11.0', '-O2', '-fno-objc-arc',
        '-Wno-deprecated-declarations', '-framework', 'AppKit', '-framework', 'IOKit', SOURCE / 'GoldenInstaller.m',
        '-o', contents / 'MacOS/GoldenInstaller')
    run(log, 'codesign', '-f', '-s', '-', app)
    return app


def pictures(app, folder, log):
    """Start the finished program on this Mac and let it draw its screens: a window that cannot open is found here."""
    folder.mkdir()
    try:
        run(log, app / 'Contents/MacOS/GoldenInstaller', '--pictures', folder, timeout=60)
    except subprocess.TimeoutExpired:
        raise Stop('the installer window did not open on this Mac') from None
    if len({hashlib.sha256(p.read_bytes()).digest() for p in folder.glob('installer-*.png')}) != 6:     # six different ones
        log.write('the pictures of the screens are not six different ones\n')


def check(image, log):
    """Open the Recovery IMAGE as the computer will find it: the window is in it, whole, and the menu opens it."""
    with tempfile.TemporaryDirectory(prefix='golden-check-') as folder:
        run(log, 'hdiutil', 'attach', '-readonly', '-nobrowse', '-noverify', '-mountroot', folder, image)
        volume = Path(folder) / VOLUME
        try:
            app = volume / (NAME + '.app')
            resources = volume / golden_recovery.RESOURCES
            program = app / 'Contents/MacOS/GoldenInstaller'
            if not program.is_file() or not os.access(program, os.X_OK):
                raise Stop('the installer window is not in this Recovery')
            run(log, 'codesign', '--verify', app)
            choices = plistlib.loads((resources / 'Utilities.plist').read_bytes())['Buttons']
            if [b.get('Path') for b in choices if b.get('IsInstallAssistant')] != [
                    '/%s.app/Contents/MacOS/GoldenInstaller' % NAME]:
                raise Stop('the menu of this Recovery does not open the installer window')
            for language, (title, _) in (('en', golden_recovery.ENGLISH), ('fr', golden_recovery.FRENCH)):
                words = plistlib.loads((resources / (language + '.lproj/Localizable.strings')).read_bytes())
                if words.get('REINSTALL_MACOS') != title:
                    raise Stop('the menu of this Recovery does not say "%s"' % title)
        finally:
            detach(Path(folder))


def detach(mounts):
    for mounted in sorted(p for p in mounts.iterdir() if p.is_dir()):
        for _ in range(4):
            if subprocess.run(['hdiutil', 'detach', str(mounted)], capture_output=True).returncode == 0 or \
                    not mounted.is_mount():
                break
        else:
            subprocess.run(['hdiutil', 'detach', '-force', str(mounted)], capture_output=True)


def make(image, out, log, say):
    """OUT/BaseSystem.dmg from Apple's IMAGE, with the window in it."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='golden-window-', dir=out) as folder:
        folder = Path(folder)
        app = compile_app(folder, log)
        pictures(app, out / 'pictures', log)
        copy, mounts = folder / 'recovery.dmg', folder / 'mount'
        mounts.mkdir()
        run(log, 'hdiutil', 'convert', image, '-format', 'UDRW', '-o', copy)
        run(log, 'hdiutil', 'attach', '-nobrowse', '-noverify', '-owners', 'on', '-mountroot', mounts, copy)
        volume = mounts / VOLUME
        try:
            if not (volume / 'System/Installation/CDIS').is_dir():
                raise Stop('the Recovery image has no %s volume' % VOLUME)
            say('      Your password, to put the installer in the Recovery image (nothing else is changed):')
            code = subprocess.run(['sudo', '-p', '      Password: ', sys.executable, '-I', '-B',
                                   str(HERE / 'golden_recovery.py'), str(volume), str(app)], stdout=log,
                                  stderr=subprocess.STDOUT).returncode
            if code:
                raise Stop('the installer was not put in the Recovery image, see window.txt')
        finally:
            detach(mounts)
        made = out / 'made.dmg'
        run(log, 'hdiutil', 'convert', copy, '-format', 'UDRO', '-o', made)
        check(made, log)
        made.rename(out / 'BaseSystem.dmg')
    (out / 'recovery.json').write_text(json.dumps(dict(key=key(image)), indent=1) + '\n')


def ready(image, out):
    try:
        return (out / 'BaseSystem.dmg').is_file() and json.loads((out / 'recovery.json').read_text())['key'] == key(image)
    except (OSError, ValueError, KeyError):
        return False
