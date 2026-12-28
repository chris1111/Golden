"""Fetch every file in downloads.json, resume what was cut, check each SHA-256."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPARE = 5 * 10**9


def sha256(path):
    h = hashlib.sha256()
    with open(str(path), 'rb') as f:
        for block in iter(lambda: f.read(8 << 20), b''):
            h.update(block)
    return h.hexdigest()


def size_of(url):
    """The size the server gives, or None when the address does not answer."""
    done = subprocess.run(['curl', '-sfIL', '--retry', '3', '-m', '60', url], stdout=subprocess.PIPE,
                          universal_newlines=True)
    sizes = [line.split(':', 1)[1].strip() for line in done.stdout.splitlines()
             if line.lower().startswith('content-length:')]
    return int(sizes[-1]) if done.returncode == 0 and sizes else None


def gb(n):
    return '%.1f GB' % (n / 1e9) if n >= 10**8 else '%.1f MB' % (n / 1e6)


def fetch(out, item, size):
    """Download into NAME.part, check it, then give it its name. Returns what went wrong, or None."""
    final, part = out / item['file'], out / (item['file'] + '.part')
    for _ in range(2):
        if part.exists() and part.stat().st_size > size:
            part.unlink()
        if not part.exists() or part.stat().st_size < size:
            code = subprocess.run(['curl', '-fL', '-#', '--retry', '10', '--retry-delay', '5', '-C', '-',
                                   '-o', str(part), item['url']]).returncode
            if code:
                return 'the download stopped (curl %d). Start the tool again: it resumes.' % code
        if size > 10**9:
            print('    checking...', flush=True)
        if sha256(part) == item['sha256']:
            part.rename(final)
            return None
        part.unlink()
    return 'the file does not match its checksum'


class Checked:
    """The files already checked, by size and time, so that a second run does not read 40 GB again."""

    def __init__(self, path):
        self.path = path
        self.known = json.loads(path.read_text()) if path.is_file() else {}

    def mark(self, file):
        stat = file.stat()
        return [stat.st_size, stat.st_mtime_ns]

    def good(self, file, want):
        if self.known.get(file.name) == [want, *self.mark(file)]:
            return True
        if sha256(file) != want:
            return False
        self.known[file.name] = [want, *self.mark(file)]
        self.path.write_text(json.dumps(self.known, indent=1))
        return True


def download(out, checked, say):
    """Every file in OUT, good. Returns what went wrong, or None."""
    items = json.loads((HERE / 'downloads.json').read_text())
    out.mkdir(exist_ok=True)
    missing = []
    for item in items:
        file = out / item['file']
        if not file.exists():
            missing.append(item)
        elif not checked.good(file, item['sha256']):
            return '%s is damaged: throw it away and start again' % file.name
    sizes = {}
    for item in missing:
        sizes[item['row']] = size_of(item['url'])
        if sizes[item['row']] is None:
            return '%s is not available: %s' % (item['title'], item['url'])
    todo = sum(sizes.values())
    if todo + SPARE > shutil.disk_usage(str(out)).free:
        return 'not enough free space: %s to download' % gb(todo)
    for number, item in enumerate(missing, 1):
        size = sizes[item['row']]
        say('      %d of %d: %s (%s)' % (number, len(missing), item['title'], gb(size)))
        problem = fetch(out, item, size)
        if problem:
            return '%s: %s' % (item['title'], problem)
        checked.good(out / item['file'], item['sha256'])
    return None
