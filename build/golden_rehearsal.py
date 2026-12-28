"""The rehearsal, run as root: the installation done on this Mac, into files of Golden-Build, before the real computer.

  golden_rehearsal.py KIT LOCAL full|libraries UID GID

full: HAO's own assembly of the whole system into LOCAL/target.img, an image file. libraries: only the longest step, the
macOS 27 libraries, for a Mac whose signature checks do not let the whole assembly run. No disk is erased, and this
Mac's own system and start-up settings are not changed: everything is written in LOCAL, in images mounted there."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

RECIPE = 'golden-gate-userspace'


def libraries(kit, local):
    hook, = (kit / 'hooks').glob('*-' + RECIPE)
    os.environ['HAO_TARGET_DATA'] = str(kit / 'target-data.json')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(hook))
    import cryptex
    payload, hao = hook / 'inputs/golden_gate_userspace', hook / 'inputs/hao_runtime'
    with cryptex.image_mount(payload / 'os.dmg', local / 'golden-os') as system, \
            cryptex.image_mount(payload / 'rosetta.dmg', local / 'rosetta') as rosetta:
        done = cryptex.build_os_image(local / 'os.dmg', system, rosetta, local, kit / 'assembly-inputs/driverkit',
                                      kit / 'assembly-source/tahoe-donors/make', hook / 'inputs/codeid_carrier', hao)
        print('system libraries:', json.dumps(done, default=str)[:3000], flush=True)
        print('app libraries:', cryptex.build_app_image(payload, local / 'app.dmg', local, hao), flush=True)
    return 0


def full(kit, local):
    return subprocess.run(['sh', str(kit / 'assembly-source/golden-assemble.sh'), str(kit), str(local),
                           '--no-cryptex-cache']).returncode


def images(local):
    """The whole disks of the images that are in LOCAL or mounted in it."""
    text = subprocess.run(['hdiutil', 'info'], capture_output=True, text=True).stdout
    out = []
    for block in text.split('=' * 48):
        if str(local) + '/' in block:
            out += [line.split()[0] for line in block.splitlines()
                    if line.startswith('/dev/disk') and 's' not in line.split()[0][len('/dev/disk'):]]
    return out


def stop_earlier():
    """Stop a rehearsal that still runs, for example after its Terminal window was closed."""
    found = subprocess.run(['pgrep', '-f', 'golden_rehearsal.py'], capture_output=True, text=True).stdout.split()
    mine, pid = set(), os.getpid()
    while pid > 1 and pid not in mine:      # this one, and the sudo and the tool that started it
        mine.add(pid)
        pid = int(subprocess.run(['ps', '-o', 'ppid=', '-p', str(pid)], capture_output=True, text=True).stdout.strip() or 0)
    for number, signs in ((signal.SIGINT, 20), (signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        alive = [int(p) for p in found if int(p) not in mine and running(int(p))]
        for pid in alive:
            os.kill(pid, number)
        for _ in range(signs if alive else 0):
            if not any(running(pid) for pid in alive):
                break
            time.sleep(1)


def clean(local):
    """Put LOCAL away: close its images, remove its files. Returns whether it is gone."""
    if not local.exists():
        return True
    for _ in range(3):
        for disk in images(local):
            subprocess.run(['hdiutil', 'detach', '-force', disk], capture_output=True)
        if not images(local):
            break
        time.sleep(3)
    if images(local) or any(os.path.ismount(folder) for folder, _, _ in os.walk(local)):
        return False
    subprocess.run(['chflags', '-R', 'noschg,nouchg,norestricted', str(local)], capture_output=True)
    shutil.rmtree(local, ignore_errors=True)
    return not local.exists()


def running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def leave(number, frame):
    raise SystemExit(128 + number)


def main(kit, local, mode, uid, gid):
    kit, local = Path(kit).resolve(), Path(local).resolve()
    if not (kit / 'kit.json').is_file() or local.name != 'rehearsal' or local.parent.name != 'Golden-Build':
        sys.exit('golden_rehearsal: wrong folders')
    stop_earlier()
    if not clean(local):
        sys.exit('golden_rehearsal: something is still mounted in %s: restart this Mac' % local)
    for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):      # the Terminal window closed: put everything away first
        signal.signal(number, leave)
    local.mkdir(mode=0o755)
    caches = set(kit.rglob('__pycache__'))
    code = 1
    try:
        code = dict(full=full, libraries=libraries)[mode](kit, local)
    finally:
        # HAO's tools run as root with python -I, which writes __pycache__ in the installer. Only root could erase them,
        # and the next build has to erase the installer: take away the ones this run made.
        for cache in set(kit.rglob('__pycache__')) - caches:
            shutil.rmtree(cache, ignore_errors=True)
        logs = local.parent / 'logs' / 'rehearsal'
        if logs.exists():
            shutil.rmtree(logs)
        logs.mkdir(parents=True)
        for file in (local / 'work').glob('*') if (local / 'work').is_dir() else []:
            if file.suffix in ('.log', '.json') and file.is_file():
                shutil.copyfile(file, logs / file.name)
        for path in [logs, *logs.iterdir()]:
            os.chown(path, int(uid), int(gid))
        if not clean(local):
            print('golden_rehearsal: something is still mounted in %s: it is left there' % local)
    print('RESULT %d' % code, flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
