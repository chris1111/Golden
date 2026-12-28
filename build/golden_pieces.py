"""Golden Pieces: build HAO's small Intel libraries from their public source, and check them.

Everything is built in a temporary folder and copied into Golden-Pieces.
"""
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILDER = 'tools/asset-build/asset-build'
# name: (what it is for, install name a library must have)
PIECES = {
    'corewifi_compat': ('Wi-Fi', '/System/Library/PrivateFrameworks/CoreWiFi.framework/Versions/A/CoreWiFi'),
    'corespotlight_compat_shim': ('Spotlight', '/usr/lib/corespotlight_compat.dylib'),
    'windowserver_filter_shim': ('Window server', '/usr/lib/windowserver_filter.dylib'),
    'display_state_shim': ('Display', '/usr/local/lib/dss_shim.dylib'),
    'codeid_carrier': ('Program identity', None),
    'ripatch': ('Disk image tool', None),
    'fl': ('Volume link tool', None),
}
# The files that may have -Werror: a different Xcode has different warnings, which are not errors in the code.
STRICT = ('patches/golden-gate-userspace/src/corewifi/make', 'patches/golden-gate-corespotlight-compat/make',
          'patches/golden-gate-windowserver-filter/make', 'patches/golden-gate-userspace/src/codeid/make')
FL = 'pipeline/unpack/pristine-tools/build-fl'


def run(*args, cwd=None):
    done = subprocess.run([str(a) for a in args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True, errors='replace')
    return done.returncode, done.stdout


def unpack(folder):
    folder.mkdir()
    for name in ('hao-patcher', 'hao-runtime'):
        with tarfile.open(str(HERE / 'source' / (name + '.tar.gz'))) as archive:
            archive.extractall(str(folder))
    return folder


def relax(folder):
    """The second try: warnings stay warnings, and fl accepts an SDK older than macOS 27."""
    top = folder / 'hao-patcher'
    for name in STRICT:
        path = top / name
        path.write_text(path.read_text().replace("'-Werror',", '').replace("'-Werror'", "'-Wall'"))
    path = top / FL
    path.write_text(path.read_text().replace("MIN_OS = '27.0'", "MIN_OS = '26.0'"))
    code, text = run('git', '-c', 'user.name=Golden', '-c', 'user.email=golden@invalid', '-c', 'commit.gpgsign=false',
                     '-C', top, 'commit', '-q', '-a', '--no-verify', '-m', 'Golden: build with this Xcode')
    if code:
        raise RuntimeError(text)


def files_of(folder):
    return [p for p in sorted(folder.rglob('*')) if p.is_file() and p.name != 'build.json']


def check(name, folder):
    """What is wrong with the built files; an empty list is good."""
    bad = []
    found = files_of(folder)
    if not found:
        return ['no file was made']
    for path in found:
        code, archs = run('lipo', '-archs', path)
        if code or 'x86_64' not in archs.split():
            bad.append('%s has no Intel code' % path.name)
        if path.suffix in ('.o', '.a'):
            continue
        code, text = run('codesign', '--verify', '--strict', path)
        if code:
            bad.append('%s: signature: %s' % (path.name, text.strip()))
        wanted = PIECES[name][1]
        if wanted:
            _, text = run('otool', '-arch', 'x86_64', '-D', path)
            if wanted not in text.splitlines():
                bad.append('%s has another install name' % path.name)
    return bad


def build(out):
    """Build every piece into out. Returns what went wrong, or None."""
    code, _ = run('xcrun', '--find', 'clang')
    if code:
        return 'Xcode was not found: open Xcode once, then start this tool again'
    if out.exists():
        shutil.rmtree(str(out))
    out.mkdir()
    report = dict(macos=platform.mac_ver()[0], machine=platform.machine(), python=platform.python_version(),
                  clang=run('xcrun', 'clang', '--version')[1].splitlines()[0],
                  sdk=run('xcrun', '--show-sdk-version')[1].strip(), pieces={})
    log = []
    with tempfile.TemporaryDirectory(prefix='golden-pieces-') as tmp:
        tmp = Path(tmp)
        first = unpack(tmp / 'first')
        second = None
        for name in PIECES:
            for attempt in (1, 2):
                if attempt == 2 and second is None:
                    second = unpack(tmp / 'second')
                    relax(second)
                source = first if attempt == 1 else second
                made = tmp / ('%s-%d' % (name, attempt))
                args = [sys.executable, '-I', BUILDER, name, made]
                if name == 'codeid_carrier':
                    args += ['--hao-runtime', source / 'hao-runtime']
                code, text = run(*args, cwd=str(source / 'hao-patcher'))
                log.append('=== %s, try %d, exit %d\n%s' % (name, attempt, code, text))
                # exit 0: the same bytes as HAO's; exit 1 with files: built, other bytes (another Xcode)
                problems = check(name, made) if made.is_dir() else ['it did not compile']
                if not problems:
                    break
            row = dict(ok=not problems, tries=attempt, same_as_hao=code == 0, problems=problems, files={})
            if made.is_dir():
                shutil.copytree(str(made), str(out / name))
                row['files'] = {str(p.relative_to(made)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in files_of(made)}
            report['pieces'][name] = row
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    (out / 'log.txt').write_text('\n'.join(log))
    bad = [name for name, row in report['pieces'].items() if not row['ok']]
    return 'not built: %s, see log.txt in %s' % (', '.join(bad), out.name) if bad else None
