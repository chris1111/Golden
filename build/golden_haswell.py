"""The graphics of the computer being built, as chosen in the app (efi/INSTALLER/golden.json), and what the Intel
HD 4600 needs.

HAO's source files that Golden edits are put back as HAO has them, then edited for the chosen graphics. For the HD 4600,
OCLP's Haswell files are added as HAO's hardware overlay: HAO's MacBookPro9,2 list with the Ivy Bridge entries replaced,
built by HAO's own tool from PatcherSupportPkg 2.0.5."""
import json
import runpy
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

CHOICE = Path(__file__).resolve().parent.parent / 'efi/INSTALLER/golden.json'
NAMES = {'hd620': 'Intel HD 620 Graphics', 'hd4600': 'Intel HD Graphics 4600'}


def choice():
    try:
        return json.loads(CHOICE.read_text())
    except (OSError, ValueError):
        return {}


GRAPHICS = choice().get('graphics', 'hd620')
HD4600 = GRAPHICS == 'hd4600'
LABEL = '%s, %s' % (choice().get('computer', 'Laptop'), NAMES.get(GRAPHICS, GRAPHICS))
SOURCE = Path(__file__).resolve().parent / 'source' / 'hao-patcher.tar.gz'
PACK = 'packs/metal-3802.json'        # HAO's fixes for the HD 4000, chosen by OCLP's Metal patch set
RECIPE, OTHER_RECIPE = ('golden-haswell', 'golden-graphics') if HD4600 else ('golden-graphics', 'golden-haswell')
NAME = 'oclp-hardware-haswell'
DRIVER = 'AppleIntelHD5000GraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelHD5000GraphicsMTLDriver'
EXTENSIONS = '/System/Library/Extensions'
# OCLP 3.0.0-rc.5, intel_haswell.py
HASWELL = (('AppleIntelFramebufferAzul.kext', '12.5-23.4'), ('AppleIntelHD5000Graphics.kext', '12.5-23.4'),
           ('AppleIntelHD5000GraphicsGLDriver.bundle', '12.5'), ('AppleIntelHD5000GraphicsMTLDriver.bundle', '12.5'),
           ('AppleIntelHD5000GraphicsVADriver.bundle', '12.5'), ('AppleIntelHSWVA.bundle', '12.5'),
           ('AppleIntelGraphicsShared.bundle', '12.5'))
ORDER = ['Metal 3802 Common', 'Metal 3802 .metallibs Tahoe', 'Monterey GVA', 'Monterey OpenCL', 'Tahoe Graphics',
         'Intel Haswell']


def selectors(source, folder):
    """Build the library of the Metal functions the HD 4600's driver lacks, on this Mac: the stick's Recovery,
    where the recipe runs, has no compiler."""
    folder.mkdir(parents=True, exist_ok=True)
    library = folder / 'libmetalold-selectors.dylib'
    for command in (['xcrun', 'clang', '-arch', 'x86_64', '-mmacosx-version-min=13.0', '-fobjc-arc', '-dynamiclib',
                     '-install_name', '/usr/lib/libmetalold-selectors.dylib', '-framework', 'Foundation',
                     '-o', str(library), str(source)],
                    ['codesign', '-f', '-s', '-', '-i', 'libmetalold-selectors', str(library)]):
        done = subprocess.run(command, capture_output=True)
        if done.returncode:
            raise OSError('%s: %s' % (command[0], done.stderr.decode(errors='replace').strip()))
    library.chmod(0o755)


def adapter(source, folder):
    """Build HAO's framebuffer adapter (golden-gate-metal-framebuffer, lythka, MIT) on this Mac: the HD 4600's driver
    does not read the color attachments macOS 27's symbols and icons are drawn with."""
    folder.mkdir(parents=True, exist_ok=True)
    library, glue = folder / 'libmetal-framebuffer.dylib', folder.parent / 'golden-framebuffer.o'
    common = ['-arch', 'x86_64', '-mmacosx-version-min=13.0', '-fobjc-arc', '-Wno-deprecated-declarations']
    for command in (['xcrun', 'clang', *common, '-DFB_SYSTEM=1', '-c', str(source / 'encoder.m'), '-o', str(glue)],
                    ['xcrun', 'clang++', '-std=c++17', *common, '-dynamiclib', '-framework', 'Foundation',
                     '-framework', 'Metal', '-install_name', '/usr/lib/libmetal-framebuffer.dylib', str(glue),
                     str(source / 'frontend.mm'), str(source / 'lower.cpp'), '-o', str(library)],
                    ['codesign', '-f', '-s', '-', '-i', 'libmetal-framebuffer', str(library)]):
        done = subprocess.run(command, capture_output=True)
        if done.returncode:
            raise OSError('%s: %s' % (command[1] if command[0] == 'xcrun' else command[0],
                                      done.stderr.decode(errors='replace').strip()))
    glue.unlink()
    library.chmod(0o755)


def metallibs(shop, log):
    """macOS 27's shader libraries repaired for the HD 4600's compiler, made by HAO's own tool from the downloaded
    macOS 27. Returns the folder name in store/inputs."""
    name = 'golden-metallibs'
    top, out, work = shop.top, shop.top / 'store/inputs' / name, shop.build / 'metallibs'
    if (out / 'build.json').is_file():          # written last by HAO's tool: the folder is whole
        return name
    for folder in (out, work):
        if folder.exists():
            shutil.rmtree(folder)
    work.mkdir(parents=True)
    image, point = shop.row('golden_gate_userspace')[2] / 'filesystem.dmg', work / 'system'
    point.mkdir()
    done = subprocess.run(['hdiutil', 'attach', '-readonly', '-nobrowse', '-mountpoint', str(point), str(image)],
                          capture_output=True)
    if done.returncode:
        raise OSError('hdiutil attach: %s' % done.stderr.decode(errors='replace').strip())
    try:
        done = subprocess.run([sys.executable, '-I', '-B', str(top / 'cache/metallib/make'), str(point), str(out),
                               '--work', str(work / 'work'), '--paths',
                               str(top / 'cache/metallib/profiles/metallib-repairs-golden-gate.txt')],
                              cwd=top, stdout=log, stderr=subprocess.STDOUT)
    finally:
        subprocess.run(['hdiutil', 'detach', str(point)], stdout=log, stderr=log)
    if done.returncode or not (out / 'build.json').is_file():
        raise OSError('the HD 4600 shader libraries were not made: see Golden-Build/logs/metallibs.txt')
    shutil.rmtree(work)
    return name


def restore(top, names):
    """Put the files NAMES of HAO's source back as they are in its archive, and drop the other computer's recipe."""
    with tarfile.open(SOURCE) as archive:
        for name in [*names, PACK, 'tools/oclp-hardware/profiles/generic.json']:
            (top / name).write_bytes(archive.extractfile('hao-patcher/' + name).read())
    shutil.rmtree(top / 'patches' / OTHER_RECIPE, ignore_errors=True)


def change(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise OSError('%s is not the source Golden expects' % path.name)
    path.write_text(text.replace(old, new))


def adapt(top):
    """After Golden's edits: the HD 4600's graphics in place of the HD 620's."""
    change(top / 'pipeline/targets/generic.json', 'Intel HD 620 Graphics', 'Intel HD Graphics 4600')
    change(top / 'pipeline/sets/generic.txt', 'golden-graphics\n', 'golden-haswell\n')
    change(top / 'pipeline/order.txt', 'golden-graphics                    #', 'golden-haswell                     #')
    change(top / 'pipeline/assemblies/generic-26B131.json', '"recovery": "tahoe_recovery_donors"',
           '"recovery": "tahoe_recovery_donors",\n    "hardware": "oclp_hardware"')
    # Those recipes are for the HD 4000 only (HAO refuses them for another GPU): taken by name, never by detection
    pack = json.loads((top / PACK).read_text())
    pack['opt_in'] = True
    (top / PACK).write_text(json.dumps(pack, indent=2) + '\n')
    profile(top)


def entry(patch, operation, folder, name, version):
    return {'patch': patch, 'operation': operation, 'destination': '%s/%s' % (folder, name),
            'source_version': version, 'support_package_relative_path': '%s%s/%s' % (version, folder, name)}


def profile(top):
    """Write the Haswell list as the hardware profile of HAO's "generic" target."""
    folder = top / 'tools/oclp-hardware/profiles'
    data = json.loads((folder / 'mbp92.json').read_text())
    model = json.loads((folder / 'generic.json').read_text())['model']      # HAO finds the profile by this
    patches = {name: data['patches'][name] for name in ORDER if name in data['patches']}
    entries = [e for e in data['entries'] if e['patch'] in patches]
    gva = '/System/Library/PrivateFrameworks'
    frameworks = ('AppleGVA.framework', 'AppleGVACore.framework')
    patches['Monterey GVA'] = {'Merge System Volume': {gva: {n: '12.5' for n in frameworks}}}
    entries += [entry('Monterey GVA', 'Merge System Volume', gva, n, '12.5') for n in frameworks]
    patches['Intel Haswell'] = {'Overwrite System Volume': {EXTENSIONS: dict(HASWELL)}}
    entries += [entry('Intel Haswell', 'Overwrite System Volume', EXTENSIONS, n, v) for n, v in HASWELL]
    data.update(name='golden-haswell', model=model, patchset_order=ORDER,
                patches={name: patches[name] for name in ORDER},
                entries=sorted(entries, key=lambda e: ORDER.index(e['patch'])))
    (folder / 'generic.json').write_text(json.dumps(data, indent=2) + '\n')


def pin(top, lock):
    """Point the input row oclp_hardware at the Haswell overlay."""
    folder = top / 'pipeline/inputs/25G342'
    path = 'store/artifacts/' + NAME
    head = '# OCLP hardware overlay for the Intel HD 4600, made by Golden.\n# hash: without build.json\n'
    (folder / 'oclp_hardware').write_text(head + '%s %s\n' % ('0' * 64, path))
    value = lock['row_hash'](str(folder), 'oclp_hardware', str(top / path))
    (folder / 'oclp_hardware').write_text(head + '%s %s\n' % (value, path))


def build(shop, log):
    """Make the overlay with HAO's tool, from the PatcherSupportPkg image among the downloads."""
    top = shop.top
    out, work = top / 'store/artifacts' / NAME, shop.build / 'haswell'
    if (out / 'build.json').is_file():          # written last by HAO's tool: the overlay is whole
        pin(top, shop.lock)
        return
    for folder in (out, work):
        if folder.exists():
            shutil.rmtree(folder)
    work.mkdir(parents=True)
    with tarfile.open(shop.row('oclp_source')[2]) as archive:
        archive.extract(archive.getmember('payloads/Tools/RSRRepair'), work)
    image, point = shop.row('psp_2.0.5')[2], work / 'psp'
    point.mkdir()
    # The image is encrypted with the passphrase OCLP itself mounts it with (its public source)
    done = subprocess.run(['hdiutil', 'attach', '-stdinpass', '-readonly', '-nobrowse', '-mountpoint', str(point),
                           str(image)], input=b'password', capture_output=True)
    if done.returncode:
        raise OSError('hdiutil attach: %s' % done.stderr.decode(errors='replace').strip())
    try:
        tool = runpy.run_path(str(top / 'tools/oclp-hardware/make'))
        tool['build'](point, image, work / 'payloads/Tools/RSRRepair', out,
                      profile_path=top / 'tools/oclp-hardware/profiles/generic.json')
    finally:
        subprocess.run(['hdiutil', 'detach', str(point)], stdout=log, stderr=log)
    pin(top, shop.lock)
    shutil.rmtree(work)
