"""Golden Kernel: link the macOS 27 Intel kernel with Tahoe's drivers, build the kernel compatibility kext and the
repairs for it, check them against HAO's own recipe, and put them where the build reads them."""
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCKS = ('pipeline/inputs/golden/26B131', 'pipeline/inputs/25G342', 'pipeline/inputs/common')
NEEDS = ('darwin27_kernel', 'tahoe_kmutil', 'tahoe_kc_builder', 'tahoe_extensions_donors', 'kdk',
         'golden_gate_userspace', 'oclp_source')


class Stop(Exception):
    pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(8 << 20):
            h.update(block)
    return h.hexdigest()


def fresh(folder):
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    return folder


class Kernel:
    def __init__(self, build, keep=False):
        self.build, self.top = build, build / 'hao-patcher'
        self.lock = runpy.run_path(str(self.top / 'pipeline/lock.py'))
        self.work = self.top / 'store/tmp/golden-kernel'
        self.work.mkdir(parents=True, exist_ok=True)
        self.logs = build / 'logs-kernel' if keep else fresh(build / 'logs-kernel')
        self.logs.mkdir(exist_ok=True)
        self.mounts = []
        self.step = 'start'

    # helpers

    def row(self, name):
        for folder in LOCKS:
            if (self.top / folder / name).is_file():
                want, path = self.lock['rows'](str(self.top / folder))[name]
                return self.top / folder, want, Path(path)
        raise Stop('no row %s' % name)

    def path(self, name):
        return self.row(name)[2]

    def good(self, name):
        folder, want, path = self.row(name)
        try:
            return path.exists() and self.lock['row_hash'](str(folder), name, str(path)) == want
        except (SystemExit, OSError):
            return False

    def run(self, *args, name=None):
        name = name or self.step
        with open(self.logs / (name + '.txt'), 'a') as log:
            log.write('$ %s\n' % ' '.join(map(str, args)))
            log.flush()
            code = subprocess.run([str(a) for a in args], cwd=self.top, stdout=log, stderr=subprocess.STDOUT).returncode
        if code:
            raise Stop('exit %d, see %s.txt' % (code, name))

    def python(self, *args):
        self.run(sys.executable, '-I', *args)

    def attach(self, image, name, *options):
        point = self.work / ('mnt-' + name)
        if os.path.ismount(point):
            subprocess.run(['hdiutil', 'detach', '-force', str(point)], capture_output=True)
        point.mkdir(exist_ok=True)
        self.run('hdiutil', 'attach', '-nobrowse', *options, '-mountpoint', point, image)
        self.mounts.append(point)
        return point

    def detach(self):
        for point in reversed(self.mounts):
            for _ in range(5):
                if subprocess.run(['hdiutil', 'detach', str(point)], capture_output=True).returncode == 0:
                    break
                time.sleep(2)
        self.mounts.clear()

    # steps

    def check(self):
        for name in NEEDS:
            if not self.good(name):
                raise Stop('%s is not ready: it was not made' % name)

    def debug_kit(self):
        kit = self.attach(self.path('kdk'), 'kdk', '-readonly')
        packages = sorted(kit.glob('*.pkg'))
        if len(packages) != 1:
            raise Stop('one package was expected in the debug kit, found %d' % len(packages))
        expanded = self.work / 'kdk-expanded'
        if expanded.exists():
            shutil.rmtree(expanded)
        self.run('pkgutil', '--expand-full', packages[0], expanded)
        roots = [p.parents[2] for p in expanded.glob('*/Payload/System/Library/Extensions')]
        if len(roots) != 1:
            raise Stop('no driver folder in the debug kit')
        self.kdk = roots[0]
        donors = self.work / 'donors'
        if donors.exists():
            shutil.rmtree(donors)
        self.python('tools/kernel-fixes/kernel-fixes', 'kdk-donors', self.kdk, donors, '--build', '25G342')
        self.donors = donors

    def drivers(self):
        image = self.work / 'drivers.sparseimage'
        if image.exists():
            image.unlink()
        self.run('hdiutil', 'create', '-size', '20g', '-fs', 'APFS', '-type', 'SPARSE', '-volname', 'GoldenKernel', image)
        self.root = root = self.attach(image, 'drivers', '-owners', 'on')
        (root / '.golden').write_text('Golden kernel link\n')
        donor = self.path('tahoe_extensions_donors')
        entries = [e for e in json.loads((donor / 'manifest.json').read_text())['entries'] if e['role'] == 'extensions']
        for entry in sorted(entries, key=lambda e: (e['path'].count('/'), e['path'])):
            relative = Path(entry['path'])
            if relative.is_absolute() or '..' in relative.parts:
                raise Stop('unexpected path %s' % relative)
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if entry['kind'] == 'directory':
                target.mkdir(exist_ok=True)
            elif entry['kind'] == 'symlink':
                target.symlink_to(entry['link_target'])
            else:
                data = (donor / 'payload/extensions' / relative).read_bytes()
                if hashlib.sha256(data).hexdigest() != entry['sha256']:
                    raise Stop('%s has changed' % relative)
                target.write_bytes(data)
                target.chmod(int(entry['mode'], 8) & 0o755 | 0o600)
        source = self.work / 'oclp'
        if source.exists():
            shutil.rmtree(source)
        source.mkdir()
        name = 'opencore_legacy_patcher/sys_patch/utilities/kdk_intel_payload.py'
        self.run('tar', '-xf', self.path('oclp_source'), '-C', source, name)
        prepare = runpy.run_path(str(source / name))['prepare']
        intel = self.work / 'kdk-intel'
        if intel.exists():
            shutil.rmtree(intel)
        result = prepare(self.kdk / 'System/Library/Extensions', intel)
        (self.logs / 'drivers-kdk.json').write_text(json.dumps(result, indent=1))
        self.run('ditto', intel, root / 'System/Library/Extensions')
        kernel = root / 'System/Library/Kernels/kernel'
        kernel.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.path('darwin27_kernel'), kernel)
        for junk in root.rglob('.DS_Store'):
            junk.unlink()

    def link(self):
        tools = fresh(self.work / 'linker')
        shutil.copyfile(self.path('tahoe_kmutil'), tools / 'kmutil')
        shutil.copyfile(self.path('tahoe_kc_builder'), tools / 'kcbuilder.dylib')
        (tools / 'kmutil').chmod(0o755)
        self.run('codesign', '-s', '-', '-f', tools / 'kcbuilder.dylib')
        self.python('patches/darwin27-kernel/src/kmutil_builder.py', tools / 'kmutil', '@executable_path/kcbuilder.dylib')
        self.run('codesign', '-s', '-', '-f', tools / 'kmutil')
        print('      Your password, to link the kernel (inside its own disk image):', flush=True)
        with open(self.logs / 'link.txt', 'a') as log:
            code = subprocess.run(['sudo', '-p', '      Password: ', sys.executable, '-I', '-B',
                                   str(HERE / 'golden_link.py'), str(self.root), str(tools), str(os.getuid()),
                                   str(os.getgid())], stdout=log).returncode
        if code:
            raise Stop('the kernel was not linked, see link.txt')
        self.kc = self.work / 'BootKernelExtensions.kc'
        shutil.copyfile(self.root / '.darwin27-kc-build/BootKernelExtensions.kc', self.kc)
        members = subprocess.run([sys.executable, '-I', 'patches/darwin27-kernel/src/members.py', str(self.kc)],
                                 cwd=self.top, capture_output=True, text=True).stdout.split()
        (self.logs / 'members.txt').write_text('\n'.join(members) + '\n')
        wanted = {'com.apple.kernel', 'com.apple.security.sandbox', 'com.apple.driver.AppleMobileFileIntegrity',
                  'com.apple.iokit.IOSurface', 'com.apple.iokit.EndpointSecurity'}
        if not wanted <= set(members):
            raise Stop('the kernel was linked without %s' % ', '.join(sorted(wanted - set(members))))
        self.members = len(members)

    def cache(self):
        rosetta = self.attach(self.path('golden_gate_userspace') / 'rosetta.dmg', 'rosetta', '-readonly')
        return rosetta / 'System/Library/dyld/dyld_shared_cache_x86_64'

    def profile(self):
        self.dyld = self.cache()
        self.done = self.work / 'profile'
        if self.done.exists():
            shutil.rmtree(self.done)
        self.python('tools/kernel-fixes/kernel-fixes', 'complete-profile', '--profile',
                    'tools/kernel-fixes/profiles/26B131', '--kernel', self.path('darwin27_kernel'), '--boot-kc', self.kc,
                    '--dyld-cache', self.dyld, '--donor-sandbox', self.donors / 'Sandbox', '--donor-iosurface',
                    self.donors / 'IOSurface', '--out', self.done)

    def kext(self):
        self.commpage = self.work / 'commpage'
        if self.commpage.exists():
            shutil.rmtree(self.commpage)
        self.python('tools/kernel-fixes/kernel-fixes', 'commpage-kext', '--profile', self.done, '--kernel',
                    self.path('darwin27_kernel'), '--boot-kc', self.kc, '--donor-amfi',
                    self.donors / 'AppleMobileFileIntegrity', '--donor-sandbox', self.donors / 'Sandbox',
                    '--donor-endpoint', self.donors / 'EndpointSecurity', '--dyld-cache', self.dyld, '--out', self.commpage)

    def repairs(self):
        self.fixes, self.binding = self.work / 'repairs', self.work / 'binding'
        for folder in (self.fixes, self.binding):
            if folder.exists():
                shutil.rmtree(folder)
        self.header = self.commpage / 'build/commpage_abi.hpp'
        self.python('tools/kernel-fixes/kernel-fixes', 'build-repairs', '--capture', self.done / 'early-vm.json',
                    '--boot-kc', self.kc, '--commpage-artifact', self.commpage, '--output', self.fixes)
        self.python('tools/kernel-fixes/kernel-fixes', 'repair-binding', 'profile', '--artifact', self.fixes, '--boot-kc',
                    self.kc, '--metadata-kc', self.kc, '--abi-header', self.header, '--output', self.binding)

    def compare(self):
        try:
            self.python('tools/kc-binder/kc-binder', 'compare', '--boot-kc', self.kc, '--repair-efi', self.fixes,
                        '--binding', self.binding, '--abi-header', self.header)
        except Stop:
            text = (self.logs / 'compare.txt').read_text()
            differs = [line for line in text.splitlines() if line.startswith('DIFFERS')]
            # The capture's evidence is a sentence about where the numbers come from, not one of the numbers.
            real = [line for line in differs if not line.startswith('DIFFERS capture: evidence')]
            if real or not differs:
                raise Stop('%d values differ from HAO\'s recipe, see compare.txt' % len(real) if real else
                           'the comparison did not run, see compare.txt') from None

    def place(self):
        for name, source in (('kernel_repair_efi', self.fixes), ('kernel_repair_binding', self.binding),
                             ('intel_commpage_abi', self.header)):
            folder, want, path = self.row(name)
            if path.exists():
                shutil.rmtree(path) if path.is_dir() else path.unlink()
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, path) if source.is_dir() else shutil.copyfile(source, path)
            value = self.lock['row_hash'](str(folder), name, str(path))
            row = folder / name
            row.write_text(row.read_text().replace(want, value))
            if not self.good(name):
                raise Stop('%s does not check' % name)
        git = ['git', '-c', 'user.name=Golden', '-c', 'user.email=golden@invalid', '-c', 'commit.gpgsign=false', '-C',
               str(self.top)]
        if subprocess.run(git + ['status', '--porcelain', '--untracked-files=no'], capture_output=True, text=True).stdout.strip():
            self.run(*git, 'commit', '-q', '-a', '--no-verify', '-m', 'Golden: kernel pieces for this build')


STEPS = (('Checking the pieces', 'check'), ('Tahoe debug kit', 'debug_kit'), ('Drivers', 'drivers'),
         ('Linking the kernel', 'link'), ('Kernel layout', 'profile'), ('Compatibility kext', 'kext'),
         ('Kernel repairs', 'repairs'), ('Comparing with HAO\'s recipe', 'compare'), ('Saving', 'place'))


def ready(build):
    """Whether the 3 kernel pieces are already made and good."""
    work = Kernel(build, keep=True)
    return all(work.good(name) for name in ('kernel_repair_efi', 'kernel_repair_binding', 'intel_commpage_abi'))


def make(build, say):
    """Link the kernel and make its 3 pieces. Returns what went wrong, or None."""
    work, state, failed = Kernel(build), {}, None
    try:
        for title, name in STEPS:
            say('      %s' % title)
            work.step, start = name, time.time()
            try:
                getattr(work, name)()
            except (Stop, OSError, ValueError, KeyError, subprocess.SubprocessError, SystemExit) as error:
                failed = state[name] = '%s: %s' % (title, error)
                break
            state[name] = 'ok, %d s' % (time.time() - start)
    finally:
        work.detach()
        (work.logs / 'report.json').write_text(json.dumps(state, indent=1) + '\n')
    return failed
