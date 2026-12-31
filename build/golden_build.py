"""Golden Build: downloads macOS, builds HAO's pieces and Golden's own, links the kernel and puts together everything
the USB installer needs. No disk is erased and nothing is installed. A step already done is not done again."""
import hashlib
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import golden_app
import golden_downloads
import golden_haswell
import golden_kernel
import golden_pieces
import golden_prepare
import golden_source
import golden_sudo

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
KBL = 'Golden-Graphics-KBL'
METAL = 'System/Library/Extensions/AppleIntelKBLGraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelKBLGraphicsMTLDriver'
GB = 10**9
# the files the installer is not made from
APART = ('golden_usb.py', 'golden_launch.py', 'golden_manager.m', 'golden_sudo.py', 'changes.txt')


class Failed(Exception):
    pass


def say(text=''):
    print(text, flush=True)


def need(problem):
    if problem:
        raise Failed(problem)


def python_path():
    """PATH with this Python's folder first: HAO's scripts call python3.14 by name."""
    return '%s:%s' % (Path(sys.executable).parent, os.environ['PATH'])


METAL_TOOLS = ('metal', 'metallib', 'metal-as', 'metal-objdump')


def xcode():
    """What is missing in Xcode, or None. HAO checks this too, but only when the USB stick is made. For the HD 4600,
    Apple's Metal toolchain (a component of its own since Xcode 26) is checked tool by tool and downloaded if missing."""
    def answers(*command):
        try:
            return subprocess.run(command, capture_output=True).returncode == 0
        except OSError:
            return False

    def missing():
        # -n: no answer from xcrun's cache. Xcode itself has a "metal" even without the component, so every tool is asked.
        return [tool for tool in METAL_TOOLS if not answers('/usr/bin/xcrun', '-n', '--find', tool)]
    if not answers('/usr/bin/xcodebuild', '-version'):
        return 'Xcode was not found. Install it, open it once, then start this tool again.'
    if not golden_haswell.HD4600:
        if not answers('/usr/bin/xcrun', '--find', 'metal'):
            return ('Xcode has no Metal toolchain. Get it in Xcode > Settings > Components, or with this command, then '
                    'start this tool again:\n\n  xcodebuild -downloadComponent MetalToolchain')
        return None
    if not missing():
        return None
    say('Xcode has no Metal toolchain: downloading it from Apple (it takes a while)...')
    done = subprocess.run(['/usr/bin/xcodebuild', '-downloadComponent', 'MetalToolchain'], capture_output=True, text=True,
                          errors='replace')
    still = missing()
    if not still:
        say('Metal toolchain installed.\n')
        return None
    return ('The Metal toolchain is not ready (missing: %s).\n%s\nGet it in Xcode > Settings > Components, then start '
            'this tool again.' % (', '.join(still), '\n'.join((done.stdout + done.stderr).strip().splitlines()[-8:])))


def find(root, name, marker):
    """The folder NAME holding MARKER in ROOT or in one of its folders, or None."""
    for base in [root] + sorted(p for p in root.iterdir() if p.is_dir()):
        if (base / name / marker).exists():
            return base / name
    return None


def tahoe_downloaded():
    """(version, build) of the Tahoe Golden downloads."""
    row = next(x for x in json.loads((HERE / 'downloads.json').read_text()) if x['row'] == 'installer')
    return re.search(r'Tahoe ([\d.]+) \((\w+)\)', row['title']).groups()


def own_efi(root):
    """The EFI Golden made from the user's own (golden_efi.py)."""
    return REPO / 'efi/INSTALLER'


def made_from(root):
    """One value for everything of Golden that the installer is made from: another one, and it is made again."""
    h = hashlib.sha256()
    for folder in (HERE, REPO / 'recipes', REPO / 'installer', own_efi(root)):
        for path in sorted(p for p in folder.rglob('*') if p.is_file() and p.name != '.DS_Store' and p.suffix != '.pyc'):
            if path.name not in APART and path.parent.name != 'source':
                h.update(('%s\0' % path.relative_to(folder)).encode() + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def rehearsal_mode():
    """'full' when this Mac lets HAO assemble the whole system (SIP lets system files be written, signature checks
    off), else 'libraries'."""
    def out(*command):
        try:
            return subprocess.run(command, capture_output=True, text=True).stdout
        except OSError:
            return ''
    arguments = out('/usr/sbin/sysctl', '-n', 'kern.bootargs')
    amfi = re.search(r'(^|\s)(amfi_get_out_of_my_way=(1|0x1)|amfi=0x80)(\s|$)', arguments)
    try:
        import ctypes
        value = ctypes.c_uint32(0)
        sip = ctypes.CDLL('/usr/lib/libSystem.B.dylib').csr_get_active_config(ctypes.byref(value)) == 0 and value.value & 2
    except (OSError, AttributeError):
        sip = 0
    return 'full' if amfi and sip else 'libraries'


def clean_payloads(*roots):
    """Remove what the Finder leaves in a folder HAO checks file by file (one with a payload-manifest.json): a
    .DS_Store that is not in its list stops the installation."""
    for root in roots:
        for manifest in root.rglob('payload-manifest.json'):
            listed = json.loads(manifest.read_text()).get('files', {})
            for junk in list(manifest.parent.rglob('.DS_Store')):
                if str(junk.relative_to(manifest.parent)) in listed:
                    continue
                folder, mode = junk.parent, junk.parent.stat().st_mode & 0o7777
                if not mode & 0o200:          # a read-only copy
                    folder.chmod(mode | 0o200)
                junk.unlink()
                if not mode & 0o200:
                    folder.chmod(mode)


class Build:
    def __init__(self, root):
        self.root, self.build = root, root / 'Golden-Build'
        self.logs, self.kit = self.build / 'logs', self.build / 'kit'
        self.logs.mkdir(parents=True, exist_ok=True)
        self.shop = golden_prepare.Workshop(self.build)

    def free(self, size, what):
        free = shutil.disk_usage(str(self.build)).free
        if free < size:
            raise Failed('%s needs %d GB free, there are %d GB' % (what, size // GB, free // GB))

    # steps; each returns 'ready' when it was already done

    def downloads(self):
        self.files = find(self.root, 'Golden-Downloads', 'OpenCore-1.0.5-RELEASE.zip') or self.root / 'Golden-Downloads'
        need(golden_downloads.download(self.files, golden_downloads.Checked(self.build / 'checked.json'), say))

    def pieces(self):
        self.made = find(self.root, 'Golden-Pieces', 'report.json')
        if self.made:
            report = json.loads((self.made / 'report.json').read_text())['pieces']
            if all(report.get(name, {}).get('ok') for name in golden_pieces.PIECES):
                return 'ready'
        self.made = self.root / 'Golden-Pieces'
        need(golden_pieces.build(self.made))

    def graphics(self):
        if golden_haswell.HD4600:          # its files come from OCLP, after HAO's source (step "golden")
            self.driver = None
            return 'ready'
        version, build = tahoe_downloaded()
        self.driver = find(self.root, KBL, 'golden-graphics.json')
        if self.driver and (self.driver / METAL).is_file():
            # only a driver made from the downloaded Tahoe is kept: one made from the Mac's own system is made again
            if json.loads((self.driver / 'golden-graphics.json').read_text()).get('from') == build:
                return 'ready'
        # the files are signed and loaded as a check by this Mac
        need(None if platform.mac_ver()[0].startswith('26.') else 'the HD 620 driver is made on a Mac with macOS Tahoe')
        self.driver = self.root / KBL
        if self.driver.exists():
            self.driver.rename(self.root / (KBL + time.strftime('-old-%Y%m%d-%H%M%S')))
        code = self.run('graphics', sys.executable, '-I', '-B', REPO / 'graphics/golden_graphics.py',
                        '--root', self.tahoe(version, build), '--out', self.driver)
        need('the driver is not ready' if code or not (self.driver / METAL).is_file() else None)
        manifest = self.driver / 'golden-graphics.json'
        manifest.write_text(json.dumps(dict(json.loads(manifest.read_text()), **{'from': build}), indent=1) + '\n')

    def tahoe(self, version, build):
        """The downloaded Tahoe as golden_graphics.py reads a system: its version, extensions and shared cache.
        The same files for everyone, whatever the Mac that runs the build."""
        root = self.build / 'tahoe'
        if root.exists():
            shutil.rmtree(root)          # the links are removed, not what they point to
        library = root / 'System/Library'
        (library / 'CoreServices').mkdir(parents=True)
        (library / 'CoreServices/SystemVersion.plist').write_bytes(
            plistlib.dumps({'ProductVersion': version, 'ProductBuildVersion': build}))
        extensions = self.shop.row('tahoe_extensions_donors')[2] / 'payload/extensions/System/Library/Extensions'
        (library / 'Extensions').symlink_to(extensions)
        (library / 'dyld').symlink_to(self.shop.row('tahoe_os_cache_x86_64h')[2].parent)
        return root

    def source(self):
        shop = self.shop
        shop.open_source()
        for junk in (shop.top / 'store').rglob('.DS_Store'):
            junk.unlink()
        shop.place_downloads(self.files)
        shop.place_pieces(self.made)
        shop.place_runtime()
        shop.commit()

    def apple(self):
        shop, release, did = self.shop, self.shop.release(), False
        self.free(5 * GB, 'this step')
        need(None if shop.oclp() else 'the OpenCore support files were not made, see oclp_source.txt')
        for title, rows, _ in golden_prepare.STEPS:
            if all(shop.good(row) for row in rows):
                continue
            did = True
            say('      %s' % title)
            shop.make(title, rows, release)
            bad = [row for row in rows if not shop.good(row)]
            need('%s: %s' % (title, ', '.join(bad)) if bad else None)
        return None if did else 'ready'

    def kernel(self):
        if golden_kernel.ready(self.build):
            return 'ready'
        need(golden_kernel.make(self.build, say))

    def golden(self):
        golden_source.apply(self.shop.top, self.shop.lock, REPO / 'recipes', own_efi(self.root), self.driver, self.build)
        if golden_haswell.HD4600:
            with open(self.logs / 'haswell.txt', 'w') as log:
                golden_haswell.build(self.shop, log)
            say('      Repairing macOS 27\'s shader libraries for the HD 4600 (it takes a while)...')
            with open(self.logs / 'metallibs.txt', 'w') as log:
                folder = golden_haswell.metallibs(self.shop, log)
            golden_source.add_row(self.shop.top, self.shop.lock, 'golden_metallibs', folder,
                                  'macOS 27 shader libraries repaired for the HD 4600 compiler')
        self.shop.commit('Golden: %s' % golden_haswell.LABEL)
        self.check_libraries()

    def check_libraries(self):
        """The installer links the program identity piece into macOS 27's libraries: do it here first, without writing."""
        work = golden_kernel.Kernel(self.build, keep=True)
        work.step = 'libraries'
        try:
            work.python(HERE / 'golden_libraries.py', self.shop.top / 'patches/golden-gate-userspace/src',
                        work.cache().parent, self.shop.row('codeid_carrier')[2])
        except golden_kernel.Stop as error:
            raise Failed('macOS 27 libraries: %s' % error) from None
        finally:
            work.detach()

    def window(self):
        image, out = self.shop.row('tahoe_basesystem')[2], self.build / 'recovery'
        if golden_app.ready(image, out):
            return 'ready'
        with open(self.logs / 'window.txt', 'w') as log:
            golden_app.make(image, out, log, say)

    def commit(self):
        return subprocess.run(['git', '-C', str(self.shop.top), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                              check=True).stdout.strip()

    def kit_source(self, commit):
        """What the installer is made from in COMMIT: all the source but the commands and the window's own tools."""
        text = subprocess.run(['git', '-C', str(self.shop.top), 'ls-tree', '-r', commit], capture_output=True, text=True).stdout
        return [line for line in text.splitlines() if not line.split('\t')[-1].startswith(('tools/hao/', 'tools/golden/'))]

    def installer(self):
        clean_payloads(self.shop.top / 'store', self.kit)
        done, commit = self.build / 'kit-ready.json', self.commit()
        if done.is_file() and (self.kit / 'share/kit.json').is_file() and \
                self.kit_source(str(json.loads(done.read_text()).get('commit'))) == self.kit_source(commit):
            return 'ready'
        done.unlink(missing_ok=True)
        record = self.build / 'kit-record'
        for folder in (self.kit, record):
            if folder.exists():
                shutil.rmtree(folder)
        self.free(45 * GB, 'the installer')
        code = self.run('installer', sys.executable, '-I', 'pipeline/golden-run',
                        'pipeline/assemblies/generic-26B131.json', '--stage-kit', '--link-on-target',
                        '--no-cryptex-cache', '--work', self.kit, '--record', record)
        need('see installer.txt' if code else None)
        self.check_kit(self.kit / 'share')
        done.write_text(json.dumps(dict(commit=commit, made=time.strftime('%Y-%m-%d %H:%M:%S')), indent=1) + '\n')

    def rehearsal(self):
        """Do the installation here first, in an image file, so that what can fail fails on this Mac."""
        clean_payloads(self.shop.top / 'store', self.kit)
        path = self.build / 'kit-ready.json'
        state = json.loads(path.read_text())
        state['made_from'] = made_from(self.root)
        if not state.get('rehearsed'):
            mode, local = rehearsal_mode(), self.build / 'rehearsal'
            self.free(120 * GB if mode == 'full' else 70 * GB, 'the rehearsal')
            say('      %s, in a file of Golden-Build. No disk is erased, this Mac is not changed.' % (
                'The whole installation' if mode == 'full' else 'The longest step of the installation'))
            say('      It takes a while...')
            with open(self.logs / 'rehearsal.txt', 'w') as log:
                code = subprocess.run(['sudo', '-p', '      Password: ', self.kit / 'share/py-x86_64/bin/python3.12', '-I', '-B',
                                       HERE / 'golden_rehearsal.py', self.kit / 'share', local, mode, str(os.getuid()),
                                       str(os.getgid())], stdout=log, stderr=subprocess.STDOUT).returncode
            need('see rehearsal.txt' if code else None)
            state['rehearsed'] = mode
            path.write_text(json.dumps(state, indent=1) + '\n')
            return None
        path.write_text(json.dumps(state, indent=1) + '\n')
        return 'ready'

    def check_kit(self, share):
        """What the computer needs is in the kit: found now, not after the disk is erased."""
        if golden_haswell.HD4600:
            wanted = ('hooks/*-golden-haswell/kc-hook.sh',
                      'hooks/*-golden-haswell/inputs/golden_selectors/libmetalold-selectors.dylib',
                      'hooks/*-golden-haswell/inputs/golden_selectors/libmetal-framebuffer.dylib',
                      'hooks/*-golden-haswell/inputs/golden_metallibs/System/Library/PrivateFrameworks/RenderBox.framework/'
                      'Versions/A/Resources/default.metallib',
                      'assembly-inputs/hardware/payload/12.5/System/Library/Extensions/' + golden_haswell.DRIVER,
                      'assembly-inputs/hardware/payload/12.5-23.4/System/Library/Extensions/AppleIntelFramebufferAzul.kext')
        else:
            extensions = [p / 'System/Library/Extensions' for p in (share / 'kdk').iterdir()]
            expected = json.loads((self.driver / 'golden-graphics.json').read_text()).get('kexts', {})
            for kext in ('AppleIntelKBLGraphics', 'AppleIntelKBLGraphicsFramebuffer'):
                found = [p / (kext + '.kext/Contents') for p in extensions if (p / (kext + '.kext/Contents/MacOS' ) / kext).is_file()]
                need(None if found else '%s.kext is not in the debug kit' % kext)
                version = plistlib.loads((found[0] / 'Info.plist').read_bytes()).get('CFBundleVersion')
                want = expected.get(kext + '.kext')
                need('%s.kext is version %s, the graphics driver is %s' % (kext, version, want) if want != version else None)
            wanted = ('hooks/*-golden-graphics/kc-hook.sh', 'hooks/*-golden-graphics/inputs/golden_graphics/' + METAL)
        for pattern in wanted + (
                        'post/*-golden-opencore/inputs/golden_efi/EFI/OC/OpenCore.efi',
                        'post/*-golden-opencore/inputs/golden_efi/EFI/OC/Drivers/apfs.efi',
                        'post/*-hao-opencore/inputs/kernel_repair_efi/build.json'):
            need(None if list(share.glob(pattern)) else 'missing in the installer: %s' % pattern)

    def run(self, name, *args):
        """Run a command of the source, its text in logs/NAME.txt, with this Python as python3."""
        tools = self.build / 'bin'
        tools.mkdir(exist_ok=True)
        python = tools / 'python3'
        python.write_text('#!/bin/sh\nexec "%s" "$@"\n' % sys.executable)
        python.chmod(0o755)
        env = dict(os.environ, PATH='%s:%s' % (tools, python_path()), HAO_DISK_FLOOR_GB='1')
        with open(self.logs / (name + '.txt'), 'w') as log:
            return subprocess.run([str(a) for a in args], cwd=self.shop.top if self.shop.top.is_dir() else self.root,
                                  env=env, stdout=log, stderr=subprocess.STDOUT).returncode


STEPS = (('Downloads', 'downloads'), ('HAO\'s small libraries', 'pieces'),
         ('HAO\'s source', 'source'), ('Apple\'s files', 'apple'),
         ('HD 4600 (OCLP)' if golden_haswell.HD4600 else 'HD 620 graphics driver', 'graphics'),   # after Apple's files
         ('macOS 27 kernel', 'kernel'),
         ('Your EFI and graphics', 'golden'), ('Installer window', 'window'), ('Installer', 'installer'),
         ('Rehearsal', 'rehearsal'))


def main(alone=True):
    """All the steps. ALONE: not called by Golden_USB, which goes on with the stick."""
    os.umask(0o022)
    if shutil.which('caffeinate'):
        subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())])
    if ' ' in str(REPO):
        say('The folder of Golden has a space in its name or path:\n  %s\nRename it (for example Golden), then start this '
            'tool again.' % REPO)
        return 1
    if not (own_efi(REPO) / 'golden.json').is_file():
        say('Give your EFI to Golden first: open Golden.app (Golden_Build.tool).')
        return 1
    missing = xcode()
    if missing:
        say(missing)
        return 1
    try:
        golden_sudo.ask()          # the password now, not in the middle of hours of work
    except golden_sudo.Stop as error:
        say(str(error))
        return 1
    # Everything is made in this copy of Golden: a new copy starts from nothing, nothing is taken from another folder.
    root = REPO
    say('Golden Build\n\nFolder: %s\nComputer: %s\n' % (root, golden_haswell.LABEL))
    work, state, failed = Build(root), {}, None
    for number, (title, name) in enumerate(STEPS, 1):
        say('[%d/%d] %s...' % (number, len(STEPS), title))
        start = time.time()
        try:
            answer = getattr(work, name)()
        except (Failed, golden_app.Stop, golden_source.Stop, OSError, ValueError, KeyError, SystemExit, subprocess.SubprocessError) as error:
            failed = state[name] = '%s' % (error or type(error).__name__)
            say('      FAILED: %s' % failed)
            break
        state[name] = answer or 'made'
        minutes = round((time.time() - start) / 60)
        say('      OK' + (' (already there)' if answer else ' (%d min)' % minutes if minutes else ''))
    (work.logs / 'report.json').write_text(json.dumps(state, indent=1) + '\n')
    if failed:
        pack = work.build / 'result'
        if pack.exists():
            shutil.rmtree(pack)
        for folder in ('logs', 'logs-kernel'):
            if (work.build / folder).is_dir():
                shutil.copytree(work.build / folder, pack / folder)
        shutil.make_archive(str(root / 'Golden-Build-Result'), 'zip', str(pack))
        say('\nStopped. Send me this file: %s' % (root / 'Golden-Build-Result.zip'))
        return 1
    if alone:
        say('\nEverything is ready. Next: the USB stick.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say('\nStopped. Start the tool again: it goes on where it was.')
        sys.exit(1)
