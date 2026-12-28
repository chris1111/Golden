"""Golden_Build.tool: compile Golden.app in this folder and open it. The first time, what a Golden folder beside this
one has already downloaded and built is copied here as APFS clones: no space taken, and that folder is not changed."""
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FOLDERS = ('Golden-Downloads', 'Golden-Pieces', 'Golden-Graphics-KBL', 'Golden-Build')
NOT_TAKEN = ('rehearsal', 'result', 'logs', 'logs-kernel', '.DS_Store')
ASKPASS = '''#!/bin/sh
exec /usr/bin/osascript -e 'on run argv' \\
    -e 'text returned of (display dialog (item 1 of argv) default answer "" with hidden answer with title "Golden" buttons {item 2 of argv, "OK"} default button "OK" cancel button (item 2 of argv))' \\
    -e 'end run' "${GOLDEN_PROMPT:-Golden needs your Mac password.}" "${GOLDEN_CANCEL:-Cancel}"
'''
SUDO = '''#!/bin/sh
# no Terminal here: sudo asks with a window (askpass), except where it must not ask (-n)
for a in "$@"; do [ "$a" = -n ] && exec /usr/bin/sudo "$@"; done
exec /usr/bin/sudo -A "$@"
'''


def reuse(other):
    for name in FOLDERS:
        source, here, part = other / name, REPO / name, REPO / (name + '.part')
        if here.exists() or not source.is_dir():
            continue
        print('Copying %s from %s (APFS clone)...' % (name, other), flush=True)
        if part.exists():
            shutil.rmtree(part)
        part.mkdir()
        items = [p for p in source.iterdir() if name != 'Golden-Build' or p.name not in NOT_TAKEN]
        done = subprocess.run(['/bin/cp', '-cRp', *map(str, items), str(part)])
        if done.returncode:
            shutil.rmtree(part, ignore_errors=True)
            print('  not copied: the build makes it again')
        else:
            part.rename(here)


def app(release=False):
    """Golden.app in this folder. RELEASE: made for another Mac, so it holds no path of this one and is Intel."""
    target = REPO / 'Golden.app'
    if target.exists():
        shutil.rmtree(target)
    contents = target / 'Contents'
    for folder in ('MacOS', 'Resources/bin'):
        (contents / folder).mkdir(parents=True)
    shutil.copyfile(REPO / 'installer/art/GoldenGate.icns', contents / 'Resources/Golden.icns')
    languages = sorted((HERE / 'languages').glob('*.lproj'))
    for folder in languages:
        shutil.copytree(folder, contents / 'Resources' / folder.name)
    (contents / 'Info.plist').write_bytes(plistlib.dumps(dict(
        CFBundleIdentifier='com.golden.manager', CFBundleDevelopmentRegion='en',
        CFBundleLocalizations=[folder.stem for folder in languages], CFBundleName='Golden', CFBundleExecutable='Golden',
        CFBundleIconFile='Golden', CFBundlePackageType='APPL', CFBundleShortVersionString='1.0', CFBundleVersion='1',
        LSMinimumSystemVersion='11.0', NSPrincipalClass='NSApplication', NSHighResolutionCapable=True)))
    told = {} if release else dict(folder=str(REPO), python=sys.executable)
    (contents / 'Resources/golden.plist').write_bytes(plistlib.dumps(told))
    for name, text in (('Resources/askpass', ASKPASS), ('Resources/bin/sudo', SUDO)):
        (contents / name).write_text(text)
        (contents / name).chmod(0o755)
    arch = ['-arch', 'x86_64'] if release else []
    subprocess.run(['xcrun', 'clang', *arch, '-mmacosx-version-min=11.0', '-O2', '-fno-objc-arc', '-Wall',
                    '-Wno-deprecated-declarations', '-framework', 'AppKit', str(HERE / 'golden_manager.m'),
                    '-o', str(contents / 'MacOS/Golden')], check=True)
    subprocess.run(['codesign', '-f', '-s', '-', str(target)], check=True, capture_output=True)
    return target


def main():
    os.umask(0o022)
    if '--release' in sys.argv[1:]:           # the release on GitHub: compile only
        app(release=True)
        return 0
    if ' ' in str(REPO):
        print('The folder of Golden has a space in its name or path:\n  %s\nRename it, then start again.' % REPO)
        return 1
    if subprocess.run(['/usr/bin/xcrun', '--find', 'clang'], capture_output=True).returncode:
        print('Xcode was not found. Install it, open it once, then start this tool again.')
        return 1
    other = REPO.parent / 'Golden'
    if other != REPO:
        reuse(other)
    print('Building Golden.app...', flush=True)
    target = app()
    subprocess.run(['open', str(target)], check=True)
    print('Golden.app is open.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print('FAILED: %s' % error)
        sys.exit(1)
