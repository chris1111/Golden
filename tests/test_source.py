"""Golden's changes to HAO's source: they apply to it, and the installer never erases a disk with another macOS."""
import plistlib
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'build'))
import golden_source  # noqa: E402


MOUNTS = tempfile.TemporaryDirectory()     # stands for the mounted volumes


def volume(files):
    folder = Path(tempfile.mkdtemp(dir=MOUNTS.name))
    for name in files:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('x')
    return str(folder)


def disk(volumes=None, parts=(), files=(), whole=None, **changes):
    """A disk with APFS VOLUMES (name, roles[, files]) and other PARTS (content, name[, files]). A volume with files of
    None cannot be mounted. WHOLE: what diskutil says of a disk with no partition."""
    info = dict(WholeDisk=True, Internal=True, BusProtocol='PCI-Express', TotalSize=256 * 10**9, DeviceIdentifier='disk0')
    info.update(changes)
    info.update(whole or {})
    mounted, listed, partitions = {}, [], []
    for number, (name, roles, *held) in enumerate(volumes or []):
        device = 'disk2s%d' % (number + 1)
        default = ['System/file'] if {'System', 'Data'} & set(roles) else []
        mounted[device] = held[0] if held else default
        listed.append(dict(Name=name, Roles=roles, DeviceIdentifier=device))
    if volumes is not None:
        partitions.append(dict(Content='Apple_APFS', DeviceIdentifier='disk0s2'))
    for number, (content, name, *held) in enumerate(parts):
        device = 'disk0s%d' % (number + 3)
        mounted[device] = held[0] if held else []
        partitions.append(dict(Content=content, DeviceIdentifier=device, **({'VolumeName': name} if name else {})))
    if whole and 'files' in whole:
        mounted['disk0'] = whole['files']
    apfs = dict(Containers=[] if volumes is None else [dict(
        ContainerReference='disk2', PhysicalStores=[dict(DeviceIdentifier='disk0s2')], Volumes=listed)])
    listing = dict(AllDisksAndPartitions=[dict(DeviceIdentifier='disk0', Partitions=partitions)])
    points = {device: volume(held) for device, held in mounted.items() if held is not None}

    def plist(*command):
        if command[1] == 'info':
            if command[-1] == '/':
                return dict(DeviceIdentifier='disk9s1')
            if command[-1] != 'disk0' or 'disk0' in points:
                return dict(info, MountPoint=points[command[-1]]) if command[-1] in points else dict(info)
            return info
        return apfs if command[1] == 'apfs' else listing
    return plist


class Source(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        with tarfile.open(REPO / 'build/source/hao-patcher.tar.gz') as archive:
            archive.extractall(cls.folder.name, filter='tar')
        cls.top = Path(cls.folder.name) / 'hao-patcher'
        golden_source.edit(cls.top)
        golden_source.edit(cls.top)     # a second run changes nothing
        sys.path.insert(0, str(cls.top / 'tools/hao/src'))
        import disks
        cls.disks = disks
        cls.image = runpy.run_path(str(cls.top / 'pipeline/stages/golden-image.py'))

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def refusal(self, plist, policy='internal'):
        """The answer of the question at the start and of the last check before the erase: the same."""
        host = SimpleNamespace(run=lambda command, **_: SimpleNamespace(stdout=plistlib.dumps(plist(*command)), returncode=0))
        first = self.disks.refusal(host, 'disk0', policy, 80 * 10**9)
        if policy == 'internal':
            target = self.image['DiskTarget']('disk0', 80 * 10**9, '/tmp/x', confirm='disk0', policy=policy)
            self.assertEqual(first, target.refusal(None, plist))
        return first

    def test_the_changed_source_is_valid(self):
        for name in golden_source.EDITS:
            if name.endswith('.py'):
                compile((self.top / name).read_text(), name, 'exec')
        subprocess.run(['sh', '-n', str(self.top / 'patches/hao-opencore/apply.sh')], check=True)

    def test_an_empty_disk_is_accepted_whatever_its_name_and_format(self):
        self.assertIsNone(self.refusal(disk(None, [])))
        self.assertIsNone(self.refusal(disk([('Macintosh HD', [])])))
        self.assertIsNone(self.refusal(disk([('Backup', ['Data'], [])])))
        for kind in ('Apple_HFS', 'Microsoft Basic Data', 'Windows_NTFS'):
            self.assertIsNone(self.refusal(disk(None, [('EFI', 'EFI', ['EFI/BOOT/x']), (kind, 'Anything')])))
        junk = ['.fseventsd/a', '.Spotlight-V100/b', 'System Volume Information/c', '$RECYCLE.BIN/d', '._e']
        self.assertIsNone(self.refusal(disk(None, [('Microsoft Basic Data', 'golden', junk)])))
        self.assertIsNone(self.refusal(disk(None, [], whole=dict(FilesystemType='exfat', files=[]))))
        self.assertIsNone(self.refusal(disk(None, [], Internal=False, Ejectable=True)))     # an NVMe disk seen as external

    def test_a_disk_with_files_is_refused(self):
        self.assertIn('Tahoe', self.refusal(disk([('Tahoe', ['System']), ('Tahoe - Data', ['Data'])])))
        self.assertIn('Ventura', self.refusal(disk([('Golden', ['System']), ('Ventura', ['System'])], BusProtocol='SATA')))
        self.assertIn('Photos', self.refusal(disk([('Photos', [], ['a.jpg'])])))
        for kind in ('Apple_HFS', 'Microsoft Basic Data', 'Windows_NTFS'):
            self.assertIn('Files', self.refusal(disk(None, [(kind, 'Files', ['a.txt'])])))
        self.assertIn('Win', self.refusal(disk(None, [('Windows_NTFS', 'Win', ['Windows/x.dll'])])))
        self.assertIn('Trash', self.refusal(disk(None, [('Apple_HFS', 'Trash', ['.Trashes/501/a.txt'])])))
        self.assertIn('Whole', self.refusal(disk(None, [], whole=dict(FilesystemType='exfat', VolumeName='Whole',
                                                                      files=['a']))))

    def test_what_cannot_be_read_is_refused(self):
        with mock.patch.object(subprocess, 'run', return_value=SimpleNamespace(returncode=1, stdout=b'')):
            self.assertIn('Locked', self.refusal(disk([('Locked', ['Data'], None)])))
            self.assertIn('cannot read', self.refusal(disk(None, [('Linux Filesystem', None, None)])))
            self.assertIn('cannot read', self.refusal(disk(None, [], whole=dict(Content='Linux_LUKS'))))
        lost = disk([('Golden', ['System'])])
        self.assertIn('cannot read', self.refusal(
            lambda *command: dict(Containers=[]) if command[1] == 'apfs' else lost(*command)))

    def test_golden_can_be_installed_again(self):
        self.assertIsNone(self.refusal(disk([('Golden', ['System']), ('Golden - Data', ['Data']), ('Preboot', ['Preboot']),
                                             ('Recovery', ['Recovery']), ('VM', ['VM'])])))

    def test_external_disks_are_accepted_with_the_same_protection(self):
        usb = dict(Internal=False, Ejectable=True, BusProtocol='USB')
        self.assertIsNone(self.refusal(disk(None, [], **usb)))
        self.assertIsNone(self.refusal(disk([('Golden', ['System']), ('Golden - Data', ['Data'])], **usb)))
        self.assertIsNone(self.refusal(disk([('USB DISK', [])], **usb)))
        self.assertIn('Tahoe', self.refusal(disk([('Tahoe', ['System'])], **usb)))
        self.assertIn('Photos', self.refusal(disk([('Photos', [], ['a'])], **usb)))

    def test_the_stick(self):
        usb = dict(Internal=False, BusProtocol='USB')
        self.assertIsNone(self.refusal(disk(None, [('Apple_HFS', 'Untitled', ['a'])], **usb), 'external'))
        self.assertIn('Sonoma', self.refusal(disk([('Sonoma', ['System'])], **usb), 'external'))


if __name__ == '__main__':
    unittest.main()
