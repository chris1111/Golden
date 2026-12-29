"""Golden USB: puts the installer made by Golden_Build.tool on a USB stick. The stick is erased, after you type its name.

  golden_usb.py --ready          exit 0 when the installer is built for the EFI and graphics chosen
  golden_usb.py --sticks         the disks as JSON: [{disk, name, size, refused}]
  golden_usb.py --disk diskN     erase diskN, already confirmed in the app, and make the stick
"""
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import golden_app
import golden_build
import golden_haswell
import golden_source
import golden_sudo

STICK = Path('/Volumes/GoldenUSB')
BOOT = Path('/Volumes/GOLDENBOOT')


def unfinished(kit, stick, volume=STICK):
    """Whether VOLUME holds a whole copy of KIT whose last steps were not done (no list of its files yet)."""
    try:
        record = json.loads((volume / 'stick.json').read_text())
    except (OSError, ValueError):
        return False
    return not (volume / stick.MANIFEST).exists() and (volume / 'install').is_file() and \
        record.get('kit_json_sha256') == stick.sha256(kit / 'kit.json')


def eject(volume):
    line = '=' * 64
    for _ in range(3):
        if subprocess.run(['diskutil', 'eject', str(volume)], capture_output=True).returncode == 0:
            print('\n%s\n  READY. The stick is ejected: unplug it.\n%s' % (line, line))
            return 0
        time.sleep(2)
    print('\n%s\n  READY. Eject the stick in the Finder, then unplug it.\n%s' % (line, line))
    return 0


def sources(top, kit, stick):
    """{path on the stick: file on this Mac} of everything Golden_Build makes for the stick."""
    out = {'hao/' + name: top / name for name in stick.hao_files(top) if name.split('/', 1)[0] not in stick.SKIP}
    for here, folders, files in os.walk(kit):
        inside = Path(here).relative_to(kit)
        folders[:] = [f for f in folders if f != '__pycache__' and str(inside / f) not in stick.KIT_LEFT_OUT]
        links = [f for f in folders if (Path(here) / f).is_symlink()]
        for name in files + links:
            if name != '.DS_Store' and not name.startswith('._'):
                out[str(Path('kit') / inside / name)] = Path(here) / name
    return out


def whole_disk(place):
    done = subprocess.run(['diskutil', 'info', '-plist', str(place)], capture_output=True)
    return plistlib.loads(done.stdout).get('ParentWholeDisk') if done.returncode == 0 else None


class Bar:
    """One line that counts to 100 %, so that a long step is seen to go on."""
    def __init__(self, text, total):
        self.text, self.total, self.done, self.shown = text, max(total, 1), 0, -1
        self.start = time.time()
        self.add(0)

    def add(self, size):
        self.done += size
        now = min(100, self.done * 100 // self.total)
        if now != self.shown:
            self.shown = now
            print('\r  %-44s %3d %%' % (self.text, now), end='', flush=True)

    def end(self):
        print('\r  %-44s done (%d s)' % (self.text, time.time() - self.start), flush=True)


def copy(source, target, bar):
    with open(source, 'rb') as a, open(target, 'wb') as b:
        while True:
            data = a.read(8 << 20)
            if not data:
                break
            b.write(data)
            bar.add(len(data))
        b.flush()
        os.fsync(b.fileno())


def remount(place):
    """Unmount and mount PLACE, so that what is read next comes from the stick and not from this Mac's memory."""
    done = subprocess.run(['diskutil', 'info', '-plist', str(place)], capture_output=True)
    if done.returncode or not done.stdout:
        return
    device = plistlib.loads(done.stdout).get('DeviceIdentifier')
    if device and subprocess.run(['diskutil', 'unmount', str(place)], capture_output=True).returncode == 0:
        for _ in range(5):
            if subprocess.run(['diskutil', 'mount', device], capture_output=True).returncode == 0 and place.is_dir():
                return
            time.sleep(2)
        raise OSError('%s did not come back: unplug the stick, plug it again, start again' % place.name)


def prove(wanted, recovery, stick, log, volume=STICK, boot=BOOT):
    """Read the whole stick back, as the computer will before it erases a disk, and open its Recovery. A file that is not
    right is copied once more."""
    for attempt in 1, 2:
        os.sync()
        remount(volume)
        total = json.loads((volume / stick.MANIFEST).read_text())['bytes']
        bar = Bar('Reading the whole stick back', total)
        problems = stick.check_manifest(volume, on_file=lambda name, size: bar.add(size))
        bar.end()
        if not problems:
            break
        for name, what in problems:
            log.write('%s: %s\n' % (name, what))
        if attempt == 2 or any(name not in wanted for name, _ in problems):
            raise stick.StickError('%s: %s (%d files)' % (*problems[0], len(problems)))
        print('  %d files are copied again' % len(problems), flush=True)
        for name, _ in problems:
            (volume / name).unlink(missing_ok=True)
            if wanted[name].is_symlink():
                os.symlink(os.readlink(wanted[name]), volume / name)
            else:
                shutil.copy2(wanted[name], volume / name)
                (volume / name).chmod(wanted[name].stat().st_mode & 0o7755)
    remount(boot)
    target = boot / 'com.apple.recovery.boot/BaseSystem.dmg'
    print('  Opening the Recovery of the stick...', flush=True)
    if stick.sha256(target) != stick.sha256(recovery):
        raise stick.StickError('the Recovery on the stick is not the one made on this Mac')
    try:
        golden_app.check(target, log)
    except golden_app.Stop as error:
        raise stick.StickError(str(error)) from None
    print('  "%s" is in its menu, and opens the installer' % golden_app.NAME, flush=True)


def update_recovery(recovery, record, stick, volume=STICK, boot=BOOT):
    """Put this RECOVERY image on the stick's start partition when it holds another one. Returns whether it did."""
    digest = stick.sha256(recovery)
    if record.get('basesystem_sha256') == digest:
        return False
    if not boot.is_mount():
        subprocess.run(['diskutil', 'mount', boot.name], capture_output=True)
    disk = whole_disk(volume)
    if not disk or whole_disk(boot) != disk:
        raise stick.StickError('the start partition %s of this stick is not there: unplug it, plug it again' % boot.name)
    target = boot / 'com.apple.recovery.boot/BaseSystem.dmg'
    old = target.stat().st_size if target.is_file() else 0
    if shutil.disk_usage(boot).free + old < recovery.stat().st_size + (8 << 20):
        raise stick.StickError('the start partition is too small for the new Recovery')
    target.parent.mkdir(exist_ok=True)
    target.unlink(missing_ok=True)
    bar = Bar('Copying the Recovery with the window', recovery.stat().st_size)
    copy(recovery, target, bar)
    bar.end()
    os.sync()
    if stick.sha256(target) != digest:
        raise stick.StickError('the Recovery on the stick is not the one copied')
    record.update(basesystem_sha256=digest, basesystem_bytes=recovery.stat().st_size)
    return True


def update(top, kit, recovery, stick, log, volume=STICK, boot=BOOT):
    """Bring a finished stick up to date: only the files that changed are copied. HAO's installer reads the whole stick
    against its list before it erases anything; prove() does the same here first."""
    print('This stick is a Golden installer. Bringing it up to date, nothing is erased.\n'
          '  >>> Do not unplug it and do not restart before you read READY. <<<\n', flush=True)
    listed = json.loads((volume / stick.MANIFEST).read_text())
    files, links = listed['files'], listed['links']
    wanted, changed = sources(top, kit, stick), 0
    bar = Bar('Comparing and copying', sum(p.lstat().st_size for p in wanted.values()))
    for name in [n for n in list(files) + list(links) if n.startswith(('kit/', 'hao/')) and n not in wanted]:
        (volume / name).unlink(missing_ok=True)
        files.pop(name, None)
        links.pop(name, None)
        changed += 1
    for name, source in sorted(wanted.items()):
        target = volume / name
        bar.add(source.lstat().st_size)
        if source.is_symlink():
            to = os.readlink(source)
            if links.get(name) == to:
                continue
        else:
            size, mode = source.stat().st_size, '%04o' % (source.stat().st_mode & 0o7755)
            digest = stick.sha256(source)
            old = files.get(name)
            if old and (old['sha256'], old['size'], old['mode']) == (digest, size, mode) and target.is_file():
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        files.pop(name, None)
        links.pop(name, None)
        if source.is_symlink():
            os.symlink(to, target)
            links[name] = to
        else:
            shutil.copy2(source, target)
            target.chmod(int(mode, 8))
            files[name] = dict(sha256=digest, size=size, mode=mode)
        changed += 1
    for old in volume.glob(stick.WORK_PREFIX + '*'):        # what a stopped install left
        shutil.rmtree(old, ignore_errors=True)
    known = {str(p.relative_to(volume)) for part in ('kit', 'hao') for p in (volume / part).rglob('*')
             if p.is_symlink() or p.is_file()}
    for name in known - set(files) - set(links):            # what a stopped update left
        (volume / name).unlink()
        changed += 1
    bar.end()
    path = volume / 'stick.json'
    record = json.loads(path.read_text())
    changed += update_recovery(recovery, record, stick, volume, boot)
    record['kit_json_sha256'] = stick.sha256(kit / 'kit.json')
    path.write_text(json.dumps(record, indent=1, sort_keys=True) + '\n')
    files['stick.json'] = dict(sha256=stick.sha256(path), size=path.stat().st_size,
                               mode='%04o' % (path.stat().st_mode & 0o7777))
    (volume / stick.MANIFEST).write_text(json.dumps(listed, indent=1, sort_keys=True) + '\n')
    print('  %d files changed' % changed, flush=True)
    prove(wanted, recovery, stick, log, volume, boot)
    return eject(volume)


def finish(kit, stick, volume=STICK):
    """The last steps on a stick already copied: check the copy, close it to other users, list its files."""
    print('This stick was copied but not finished. Finishing it, nothing is erased.\n', flush=True)
    print('  Checking the copy...', flush=True)
    print('  %d files are there' % stick.verify_kit(kit, volume / 'kit'), flush=True)
    stick.close_tree(volume)
    print('  Reading every file back, the longest part...', flush=True)
    stick.write_manifest(volume)
    return eject(volume)


def ready(root):
    build = root / 'Golden-Build'
    try:
        state = json.loads((build / 'kit-ready.json').read_text())
    except (OSError, ValueError):
        return False
    return bool(state.get('made_from') == golden_build.made_from(root) and state.get('rehearsed')
                and (build / 'kit/share/kit.json').is_file() and (build / 'recovery/BaseSystem.dmg').is_file())


def sticks(build):
    """Every physical disk, with the reason when it cannot become the stick: the same rules as the engine's."""
    sys.path.insert(0, str(build / 'hao-patcher/tools/hao/src'))
    import disks
    import installer
    import macos
    host = macos.SystemHost()
    listing = plistlib.loads(host.run(['diskutil', 'list', '-plist', 'physical']).stdout)
    out = []
    for disk in listing.get('WholeDisks', []):
        why = disks.refusal(host, disk, 'external', installer.MINIMUM_BYTES, sources=[build])
        if why and why.startswith('virtual'):
            continue
        info, _ = disks.describe(host, disk)
        held = re.match(r'holds "(.*)": Golden', why or '')
        if held:
            why = 'holds “%s” (a macOS)' % held.group(1)
        out.append(dict(disk=disk, name=(info.get('MediaName') or info.get('IORegistryEntryName') or disk).strip(),
                        size=info.get('TotalSize') or info.get('Size') or 0, refused=why))
    return out


def main(arguments=()):
    os.umask(0o022)
    root = golden_build.REPO
    build = root / 'Golden-Build'
    top, kit, recovery = build / 'hao-patcher', build / 'kit/share', build / 'recovery/BaseSystem.dmg'
    chosen = None
    if list(arguments) == ['--ready']:
        return 0 if ready(root) else 1
    if list(arguments) == ['--sticks']:
        print(json.dumps(sticks(build)))
        return 0
    if arguments:
        if len(arguments) != 2 or arguments[0] != '--disk' or not re.fullmatch(r'disk[0-9]+', arguments[1]):
            print(__doc__)
            return 1
        chosen = arguments[1]
        if not ready(root):
            print('NOT READY: build the installer first.')
            return 1
    try:
        golden_sudo.ask()          # the password now, once for the whole stick
    except golden_sudo.Stop as error:
        print(error)
        return 1
    try:
        state = json.loads((build / 'kit-ready.json').read_text())
    except (OSError, ValueError):
        state = {}
    if state.get('made_from') != golden_build.made_from(root) or not state.get('rehearsed') or \
            not (kit / 'kit.json').is_file() or not recovery.is_file():
        print('The installer has to be made again first.\n', flush=True)
        if golden_build.main(alone=False):
            return 1
        print(flush=True)
    if shutil.which('caffeinate'):
        subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())])
    if not golden_haswell.HD4600:          # for the HD 4600 it would put the HD 620's graphics back
        golden_source.edit(top)
    sys.path.insert(0, str(top / 'tools/hao/src'))
    import stick
    whole = (STICK / stick.MANIFEST).is_file() and (STICK / 'stick.json').is_file()
    # a disk chosen in the app is always made again: bringing a stick up to date keeps its old EFI
    if not chosen and (whole or unfinished(kit, stick)):
        try:
            if not whole:
                return finish(kit, stick)
            with open(build / 'logs/stick.txt', 'w', buffering=1) as log:
                code = update(top, kit, recovery, stick, log)
                log.write('READY\n')
            return code
        except (stick.StickError, OSError, ValueError, KeyError, golden_app.Stop) as error:
            print('\n\nNOT READY: %s\nThe stick is not ready to install from. Start this tool again.' % error)
            with open(build / 'logs/stick.txt', 'a') as log:
                log.write('NOT READY: %s\n' % error)
            return 1
    efi = build / 'stick-efi.tar'
    with tarfile.open(efi, 'w') as archive:
        archive.add(top / 'store/inputs/golden-efi', arcname='.')
    print('Golden USB\n', flush=True)
    named = ['/dev/' + chosen, '--confirm', chosen] if chosen else []
    return subprocess.run([sys.executable, '-I', '-B', str(top / 'tools/hao/hao'), 'create-installer', *named, '--kit', str(kit),
                           '--profile', 'generic', '--assembly', 'generic-26B131', '--unproven', '--opencore', str(efi), '--basesystem', str(recovery),
                           '--cache', str(build / 'cache')], cwd=top,
                          env=dict(os.environ, PATH=golden_build.python_path())).returncode


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print('\nStopped.')
        sys.exit(1)
