"""The USB stick's last steps: Spotlight's files that come and go do not stop them, and a copied stick is finished."""
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'build'))
import golden_source  # noqa: E402
import golden_usb  # noqa: E402


class Usb(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        with tarfile.open(REPO / 'build/source/hao-patcher.tar.gz') as archive:
            archive.extractall(self.home, filter='tar')
        golden_source.edit(self.home / 'hao-patcher')
        source = str(self.home / 'hao-patcher/tools/hao/src')
        sys.path.insert(0, source)
        self.addCleanup(sys.path.remove, source)
        import stick
        self.stick = stick
        self.kit, self.volume = self.home / 'kit', self.home / 'GoldenUSB'
        (self.kit / 'hooks').mkdir(parents=True)
        (self.kit / 'kit.json').write_text('{}')
        (self.kit / 'hooks/a').write_text('a')
        index = self.volume / '.Spotlight-V100/Store-V2'
        index.mkdir(parents=True)
        (index / 'gone').write_text('x')
        self.index = index
        real = os.lstat
        self.lstat = lambda path, *a, **k: self.vanish(path) if '.Spotlight' in str(path) else real(path, *a, **k)

    def vanish(self, path):
        raise FileNotFoundError(2, 'No such file or directory', str(path))

    def write(self):
        with mock.patch('os.lstat', self.lstat):
            return self.stick.write_kit(self.volume, self.kit, self.home / 'hao-patcher', None, dict(assembly='x'))

    def test_a_stick_being_indexed_is_written(self):
        self.write()
        self.assertEqual(self.stick.check_manifest(self.volume), [])
        self.assertFalse(golden_usb.unfinished(self.kit, self.stick, self.volume))

    def test_a_copied_stick_is_finished(self):
        self.write()
        (self.volume / 'manifest.json').unlink()        # as the first stick was left
        (self.volume / 'kit/hooks/a').chmod(0o666)
        self.assertTrue(golden_usb.unfinished(self.kit, self.stick, self.volume))
        with mock.patch('os.lstat', self.lstat), mock.patch('subprocess.run', lambda *a, **k: subprocess.CompletedProcess(a, 0)):
            self.assertEqual(golden_usb.finish(self.kit, self.stick, self.volume), 0)
        self.assertEqual(self.stick.check_manifest(self.volume), [])
        self.assertEqual((self.volume / 'kit/hooks/a').stat().st_mode & 0o022, 0)

    def test_a_finished_stick_is_brought_up_to_date(self):
        for name, text in (('same', 's'), ('old', 'o')):
            (self.kit / 'hooks' / name).write_text(text)
        os.symlink('a', self.kit / 'hooks/link')
        self.write()
        (self.volume / 'hao-install-1/local').mkdir(parents=True)
        (self.kit / 'hooks/a').write_text('fixed')
        (self.kit / 'hooks/a').chmod(0o664)
        (self.kit / 'hooks/old').unlink()
        (self.kit / 'hooks/link').unlink()
        os.symlink('same', self.kit / 'hooks/link')
        (self.kit / 'new').mkdir()
        (self.kit / 'new/b').write_text('b')
        (self.kit / 'kit.json').write_text('{"new": 1}')
        top = self.home / 'hao-patcher'
        (top / 'tools/hao/src/disks.py').write_text('# changed\n')
        boot, recovery = self.home / 'GOLDENBOOT', self.home / 'BaseSystem.dmg'
        (boot / 'com.apple.recovery.boot').mkdir(parents=True)
        (boot / 'com.apple.recovery.boot/BaseSystem.dmg').write_text('old')
        recovery.write_text('new window')
        real = subprocess.run
        quiet = lambda command, *a, **k: subprocess.CompletedProcess(command, 0) if command[0] == 'diskutil' else \
            real(command, *a, **k)
        (self.volume / 'kit/hooks/half').write_text('left by a stopped update')
        (self.volume / 'kit/hooks/same').write_text('S')      # damaged, the list does not know
        checked = []
        for _ in 1, 2:      # the second time there is nothing to do
            with mock.patch('os.lstat', self.lstat), mock.patch('subprocess.run', quiet), \
                    mock.patch('golden_usb.whole_disk', lambda place: 'disk4'), mock.patch('golden_usb.remount'), \
                    mock.patch('golden_app.check', lambda image, log: checked.append(image.read_text())):
                self.assertEqual(golden_usb.update(top, self.kit, recovery, self.stick, io.StringIO(), self.volume, boot), 0)
            self.assertEqual(self.stick.check_manifest(self.volume), [])
        self.assertEqual(checked, ['new window'] * 2)
        self.assertEqual((self.volume / 'kit/hooks/same').read_text(), 's')
        self.assertEqual((boot / 'com.apple.recovery.boot/BaseSystem.dmg').read_text(), 'new window')
        self.assertEqual(self.stick.verify_kit(self.kit, self.volume / 'kit'), 4)
        self.assertEqual((self.volume / 'kit/hooks/a').read_text(), 'fixed')
        self.assertEqual((self.volume / 'hao/tools/hao/src/disks.py').read_text(), '# changed\n')
        self.assertEqual(os.readlink(self.volume / 'kit/hooks/link'), 'same')
        self.assertFalse((self.volume / 'kit/hooks/old').exists())
        self.assertFalse((self.volume / 'hao-install-1').exists())
        self.assertEqual((self.volume / 'kit/hooks/a').stat().st_mode & 0o022, 0)

    def test_another_or_incomplete_copy_is_not_finished(self):
        self.assertFalse(golden_usb.unfinished(self.kit, self.stick, self.volume))
        self.write()
        (self.volume / 'manifest.json').unlink()
        (self.volume / 'kit/hooks/a').unlink()
        with self.assertRaises(self.stick.StickError):
            golden_usb.finish(self.kit, self.stick, self.volume)
        (self.kit / 'kit.json').write_text('{"other": 1}')
        self.assertFalse(golden_usb.unfinished(self.kit, self.stick, self.volume))


if __name__ == '__main__':
    unittest.main()
