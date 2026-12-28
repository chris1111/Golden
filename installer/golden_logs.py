"""Every log of an installation in one file on the stick, to send: logs/Golden-Install-Logs.zip.

  golden_logs.py STICK
"""
import sys
import zipfile
from pathlib import Path

NAME = 'Golden-Install-Logs.zip'
BIG = 20 * 10**6


def collect(stick):
    """The last two installations: the window's and the engine's logs, and the log of each command."""
    logs = [p for p in (stick / 'logs').iterdir() if p.is_file() and p.name != NAME and not p.name.startswith('.')]
    newest = lambda paths: sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)
    chosen = [p for kind in ('golden-installer-*', 'install-*', 'manifest-check-*') for p in newest(
        q for q in logs if q.match(kind))[:4 if kind == 'install-*' else 2]]
    for work in newest(stick.glob('hao-install-*'))[:1]:
        chosen += [p for p in sorted((work / 'local/work').glob('**/*')) if p.is_file() and not p.is_symlink()
                   and p.suffix in ('.log', '.json', '.txt') and 'mnt' not in p.relative_to(work).parts]
    out, new = stick / 'logs' / NAME, stick / 'logs' / (NAME + '.new')
    with zipfile.ZipFile(new, 'w', zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
        for path in chosen:
            if path.stat().st_size <= BIG:
                archive.write(path, path.relative_to(stick))
    new.replace(out)
    return len(chosen)


if __name__ == '__main__':
    print(collect(Path(sys.argv[1])))
