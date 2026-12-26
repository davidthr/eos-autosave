import os
from pathlib import Path
import tempfile
import unittest

from backup import scan


class Local:
    def path(self, name):
        return Path(name.replace("\\", "/"))

    def listdir(self, name):
        return os.listdir(self.path(name))

    def stat(self, name, **kwargs):
        return self.path(name).stat(**kwargs)

    def open_file(self, name, mode, share_access):
        return self.path(name).open(mode)


class BackupTest(unittest.TestCase):
    def test_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            dest = Path(tmp) / "backup"
            show = root / "Salur" / "Æfing.esf3d"
            show.parent.mkdir(parents=True)
            show.write_bytes(b"one")
            state = {}
            def poll():
                nonlocal state
                state = scan(Local(), str(root), dest, state)
            poll()
            self.assertTrue(dest.exists())
            poll()
            poll()
            show.write_bytes(b"second")
            poll()
            self.assertEqual(len(list(dest.rglob(".sha256sum"))), 2)
            poll()
            show.unlink()
            poll()
            self.assertEqual(sorted(p.read_bytes() for p in dest.rglob("*.esf3d") if p.is_file()), [b"one", b"second"])


if __name__ == "__main__":
    unittest.main()
