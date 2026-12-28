"""The step that runs as root: put the installer window in Golden's own copy of the Recovery image.

  golden_recovery.py VOLUME APP

VOLUME is the mounted image. The entry "Reinstall macOS Tahoe" opens APP and says what it does. Nothing outside VOLUME
is written."""
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

RESOURCES = 'System/Installation/CDIS/Recovery Springboard.app/Contents/Resources'
ENGLISH = ('Install macOS Golden Gate', 'Erase a disk and install macOS Golden Gate on it.')
FRENCH = ('Installer macOS Golden Gate', 'Effacer un disque et y installer macOS Golden Gate.')
TITLES = ('REINSTALL_MACOS', 'INSTALL_MACOS_TITLE')
TEXTS = ('REINSTALL_MACOS_DESC', 'INSTALL_MACOS_DESCRIPTION', 'INSTALL_MACOS_INSTALL_MEDIA_DESCRIPTION')


def replace(path, value):
    """Write VALUE as PATH's new content, with the same owner and mode (a new file: Apple's are compressed)."""
    data = plistlib.dumps(value, fmt=plistlib.FMT_BINARY)
    st = path.stat()
    path.unlink()
    path.write_bytes(data)
    os.chown(path, st.st_uid, st.st_gid)
    os.chmod(path, st.st_mode & 0o7777)


def main(volume, app):
    volume, app = Path(volume).resolve(), Path(app)
    if not volume.is_mount() or volume.stat().st_dev == os.stat('/').st_dev or not (volume / RESOURCES).is_dir() or \
            not list(volume.glob('Install macOS *.app')):
        sys.exit('golden_recovery: %s is not a Recovery image' % volume)
    target = volume / app.name
    if target.exists():
        shutil.rmtree(target)
    subprocess.run(['ditto', '--norsrc', '--noextattr', '--noacl', str(app), str(target)], check=True)
    for folder, _, files in os.walk(target):
        for name in ['.'] + files:
            path = os.path.join(folder, name)
            os.chown(path, 0, 0)
            os.chmod(path, 0o755 if name == '.' or os.path.basename(folder) == 'MacOS' else 0o644)
    listing = volume / RESOURCES / 'Utilities.plist'
    choices = plistlib.loads(listing.read_bytes())
    entry, = [b for b in choices['Buttons'] if b.get('IsInstallAssistant')]
    entry.update(BundlePath='/' + app.name, Path='/%s/Contents/MacOS/GoldenInstaller' % app.name)
    entry.pop('Arguments', None)
    replace(listing, choices)
    changed = 0
    for words in sorted((volume / RESOURCES).glob('*.lproj/Localizable.strings')):
        try:
            table = plistlib.loads(words.read_bytes())
        except plistlib.InvalidFileException:
            continue        # not a list of words this file can read: Apple's stay
        title, text = FRENCH if words.parent.name.startswith('fr') else ENGLISH
        table.update({k: title for k in TITLES if k in table})
        table.update({k: text for k in TEXTS if k in table})
        replace(words, table)
        changed += 1
    if not changed:
        sys.exit('golden_recovery: the words of the Recovery window were not found')
    print('%s is in the Recovery (%d languages)' % (app.name, changed))


if __name__ == '__main__':
    main(*sys.argv[1:])
