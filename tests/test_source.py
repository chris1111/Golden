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

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'build'))
import golden_source  # noqa: E402


def disk(volumes=None, parts=(), **changes):
    info = dict(WholeDisk=True, Internal=True, BusProtocol='PCI-Express', TotalSize=256 * 10**9, DeviceIdentifier='disk0')
    info.update(changes)
    apfs = dict(Containers=[] if volumes is None else [dict(
        ContainerReference='disk2', PhysicalStores=[dict(DeviceIdentifier='disk0s2')],
        Volumes=[dict(Name=name, Roles=roles) for name, roles in volumes])])
    listing = dict(AllDisksAndPartitions=[dict(DeviceIdentifier='disk0', Partitions=[
        dict(Content=content, VolumeName=name) for content, name in parts])])

    def plist(*command):
        if command[1] == 'info':
            return dict(DeviceIdentifier='disk9s1') if command[-1] == '/' else info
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

    def test_a_windows_or_empty_disk_is_accepted(self):
        self.assertIsNone(self.refusal(disk(None, [('EFI', 'EFI'), ('Microsoft Basic Data', 'Windows')])))
        self.assertIsNone(self.refusal(disk(None, [], Internal=False, Ejectable=True)))     # an NVMe disk seen as external

    def test_another_macos_is_refused(self):
        self.assertIn('Tahoe', self.refusal(disk([('Tahoe', ['System']), ('Tahoe - Data', ['Data'])])))
        self.assertIn('Ventura', self.refusal(disk([('Golden', ['System']), ('Ventura', ['System'])], BusProtocol='SATA')))
        self.assertIn('Files', self.refusal(disk(None, [('Apple_HFS', 'Files')])))

    def test_golden_can_be_installed_again(self):
        self.assertIsNone(self.refusal(disk([('Golden', ['System']), ('Golden - Data', ['Data']), ('Preboot', ['Preboot']),
                                             ('Recovery', ['Recovery']), ('VM', ['VM'])])))

    def test_usb_and_cards_are_refused_as_system_disk(self):
        self.assertEqual(self.refusal(disk(None, [], Internal=False, BusProtocol='USB')), 'not internal')
        self.assertEqual(self.refusal(disk(None, [], BusProtocol='Secure Digital', Removable=True)), 'removable')

    def test_the_stick(self):
        usb = dict(Internal=False, BusProtocol='USB')
        self.assertIsNone(self.refusal(disk(None, [('Apple_HFS', 'Untitled')], **usb), 'external'))
        self.assertIn('Sonoma', self.refusal(disk([('Sonoma', ['System'])], **usb), 'external'))


if __name__ == '__main__':
    unittest.main()
