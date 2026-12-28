"""The one step that runs as root: give the drivers in Golden's own disk image to root, then link the kernel there.

  golden_link.py ROOT TOOLS UID GID

ROOT is the mounted disk image, TOOLS the folder with the linkers. Nothing outside ROOT is written."""
import os
import subprocess
import sys
from pathlib import Path

BUILD = '.darwin27-kc-build'


def main(root, tools, uid, gid):
    root, tools = Path(root).resolve(), Path(tools).resolve()
    if not os.path.ismount(root) or not (root / '.golden').is_file() or root.stat().st_dev == os.stat('/').st_dev:
        sys.exit('golden_link: %s is not Golden\'s disk image' % root)
    for folder, folders, files in os.walk(root / 'System'):
        for name in ['.'] + folders + files:
            path = os.path.join(folder, name)
            os.lchown(path, 0, 0)
            if not os.path.islink(path):
                os.chmod(path, os.stat(path).st_mode & 0o755)
    out = root / BUILD
    out.mkdir(exist_ok=True)
    done = 1
    for name, linker in (('Tahoe 26.7.3 linker', tools / 'kmutil'), ('this Mac\'s linker', Path('/usr/bin/kmutil'))):
        for old in out.iterdir():
            old.unlink()
        command = [str(linker), 'create', '-n', 'boot', '-a', 'x86_64', '--allow-missing-kdk', '-R', str(root), '-k',
                   str(root / 'System/Library/Kernels/kernel'), '-V', 'release', '-B',
                   '/%s/BootKernelExtensions.kc' % BUILD]
        print('== %s\n$ %s' % (name, ' '.join(command)), flush=True)
        done = subprocess.run(command, stdout=sys.stdout, stderr=subprocess.STDOUT).returncode
        made = out / 'BootKernelExtensions.kc'
        print('exit %d, collection %s' % (done, made.stat().st_size if made.is_file() else 'not made'), flush=True)
        if done == 0 and made.is_file() and made.stat().st_size > 30 * 10**6:
            break
        done = 1
    for path in [out, *out.iterdir()]:
        os.lchown(path, int(uid), int(gid))
    return done


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
