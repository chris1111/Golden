"""Golden Prepare: put the downloads and the built pieces where HAO's source expects them, then make the pieces that
come out of Apple's files. Every piece has a known SHA-256 and is checked against it."""
import hashlib
import json
import runpy
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / 'source' / 'hao-runtime-26B131-497f12609b76-public.tar.gz'
RUNTIME_SHA = 'd5b3f8dddb30cb289810624240411ae6d6a28448ed3597404fb92edfaacfbdc2'
PIECES = ('corewifi_compat', 'corespotlight_compat_shim', 'windowserver_filter_shim', 'display_state_shim',
          'codeid_carrier', 'ripatch', 'fl')
LOCKS = ('pipeline/inputs/golden/26B131', 'pipeline/inputs/25G342', 'pipeline/inputs/common')
DONORS = ('tahoe_kmutil', 'tahoe_os_cache_x86_64h', 'tahoe_basesystem', 'tahoe_native_donors',
          'tahoe_extensions_donors', 'tahoe_driverkit_donors', 'tahoe_boot_donors', 'tahoe_recovery_donors')
# (title, rows, needs)
STEPS = (
    ('Python packages', ('python_site',), ()),
    ('OpenCore base', ('qemu_reference_efi',), ('oclp_source',)),
    ('macOS 27 disk images', ('golden_gate_userspace',), ()),
    ('macOS 27 Intel kernel', ('darwin27_kernel',), ('golden_gate_userspace',)),
    ('Tahoe Intel files', DONORS, ('golden_gate_userspace', 'ripatch')),
    ('Tahoe kernel linker', ('tahoe_kc_builder',), ('tahoe_os_cache_x86_64h',)),
    ('Runtime', ('hao_runtime',), ('golden_gate_userspace',)),
)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(8 << 20):
            h.update(block)
    return h.hexdigest()


def clone(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if subprocess.run(['cp', '-c', str(src), str(dest)], capture_output=True).returncode:
        shutil.copyfile(src, dest)


class Workshop:
    def __init__(self, build):
        self.build, self.top = build, build / 'hao-patcher'
        self.report = dict(steps={})

    def open_source(self):
        if not (self.top / 'pipeline').is_dir():
            part = self.build / 'part'
            if part.exists():
                shutil.rmtree(part)
            with tarfile.open(HERE / 'source' / 'hao-patcher.tar.gz') as archive:
                archive.extractall(part)
            (part / 'hao-patcher').rename(self.top)
            part.rmdir()
        self.lock = runpy.run_path(str(self.top / 'pipeline/lock.py'))
        (self.top / 'store/tmp').mkdir(parents=True, exist_ok=True)

    def row(self, name):
        """(lock folder, sha256, path) of an input row."""
        for folder in LOCKS:
            if (self.top / folder / name).is_file():
                want, path = self.lock['rows'](str(self.top / folder))[name]
                return self.top / folder, want, Path(path)
        raise SystemExit('no row %s' % name)

    def good(self, name):
        folder, want, path = self.row(name)
        if not path.exists():
            return False
        try:
            return self.lock['row_hash'](str(folder), name, str(path)) == want \
                and not self.lock['check_row'](str(folder), name, str(path))
        except (SystemExit, OSError):
            return False

    def pin(self, name, value):
        """Give a row the SHA-256 of the piece built on this Mac (another Xcode than HAO's, so other bytes)."""
        folder, want, _ = self.row(name)
        if want != value:
            path = folder / name
            path.write_text(path.read_text().replace(want, value))

    def place_downloads(self, downloads):
        for item in json.loads((HERE / 'downloads.json').read_text()):
            _, want, path = self.row(item['row'])
            source = downloads / item['file']
            if not path.exists() or path.stat().st_size != source.stat().st_size:
                clone(source, path)
            if want != item['sha256']:
                raise SystemExit('%s: another version is expected' % item['row'])

    def place_pieces(self, pieces):
        report = json.loads((pieces / 'report.json').read_text())['pieces']
        for name in PIECES:
            for relative, want in report[name]['files'].items():
                if sha256(pieces / name / relative) != want:
                    raise SystemExit('Golden-Pieces: %s has changed since it was built' % name)
            folder, _, path = self.row(name)
            if path.exists():
                shutil.rmtree(path) if path.is_dir() else path.unlink()
            files = sorted(report[name]['files'])
            if path.suffix == '.dylib' or name in ('ripatch', 'fl'):
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(pieces / name / files[0], path)
                path.chmod(0o755)
            else:
                path.mkdir(parents=True)
                for item in (pieces / name).iterdir():
                    shutil.copyfile(item, path / item.name)
                    (path / item.name).chmod(0o644)
            self.pin(name, self.lock['row_hash'](str(folder), name, str(path)))

    def place_runtime(self):
        if sha256(RUNTIME) != RUNTIME_SHA:
            raise SystemExit('the runtime archive is damaged')
        cached = self.build / 'cache/sha256' / RUNTIME_SHA
        if not cached.exists():
            cached.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(RUNTIME, cached)
        payload = self.row('hao_runtime')[2]
        if not (payload / 'payload-manifest.json').is_file():
            place = runpy.run_path(str(self.top / 'pipeline/place'))
            place['unpack_archive'](RUNTIME, payload, dict(strip=1, into='parent'))
        # A .DS_Store that the Finder left in there makes HAO's check of the runtime fail (one file not in its manifest).
        for junk in payload.rglob('.DS_Store'):
            junk.unlink()

    def oclp(self):
        if self.good('oclp_source'):
            return True
        out = self.build / 'oclp'
        if out.exists():
            shutil.rmtree(out)
        code = self.run('oclp_source', 'tools/asset-build/asset-build', 'oclp_source', out)
        if code == 0:
            path = self.row('oclp_source')[2]
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(out / 'oclp-source.tar'), str(path))
        return self.good('oclp_source')

    def commit(self, text='Golden: pieces built with this Xcode'):
        git = ['git', '-c', 'user.name=Golden', '-c', 'user.email=golden@invalid', '-c', 'commit.gpgsign=false', '-C',
               str(self.top)]
        subprocess.run(git + ['add', '-A', 'patches', 'pipeline/inputs', 'tools'], check=True)
        if subprocess.run(git + ['status', '--porcelain', '--untracked-files=no'], capture_output=True,
                          text=True).stdout.strip():
            subprocess.run(git + ['commit', '-q', '-a', '--no-verify', '-m', text],
                           check=True)

    def release(self):
        path = self.build / 'golden.json'
        path.write_text(json.dumps(dict(
            assembly='generic-26B131',
            downloads=[x for x in json.loads((HERE / 'downloads.json').read_text()) if not x['row'].startswith('psp_')],
            assets=[dict(row='hao_runtime', sha256=RUNTIME_SHA, size=RUNTIME.stat().st_size,
                         completed_on_mac=[dict(producer='tools/hao-runtime-on-mac')])],
            made_on_mac=[dict(row=row) for _, rows, _ in STEPS for row in rows if row != 'hao_runtime']), indent=1))
        return path

    def run(self, name, *args):
        with open(self.build / 'logs' / (name + '.txt'), 'w') as log:
            return subprocess.run([sys.executable, '-I', *map(str, args)], cwd=self.top, stdout=log,
                                  stderr=subprocess.STDOUT).returncode

    def make(self, title, rows, release):
        work = self.top / 'store/tmp' / rows[0]
        only = [x for row in rows for x in ('--only', row)]
        code = self.run(rows[0], 'pipeline/make-on-mac', release, '--work', work, '--cache', self.build / 'cache', *only)
        details = work / 'make-on-mac.log'
        if details.is_file():
            shutil.copyfile(details, self.build / 'logs' / (rows[0] + '-details.txt'))
        return code
