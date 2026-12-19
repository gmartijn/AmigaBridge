import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("amigabridge", str(ROOT / "payload/amigabridge"))
spec = importlib.util.spec_from_loader(loader.name, loader)
bridge = importlib.util.module_from_spec(spec)
loader.exec_module(bridge)


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        bridge.MOUNT = self.root / "fat"
        bridge.MOUNT.mkdir()
        self.incoming = self.root / "incoming.adf"
        self.incoming.write_bytes(b"new incoming file")
        self.target = bridge.MOUNT / "game.adf"

    def test_new_file(self):
        bridge.copy_one(self.incoming, self.target)
        self.assertEqual(self.target.read_bytes(), self.incoming.read_bytes())

    def test_existing_amiga_save_preserved(self):
        self.target.write_bytes(b"Amiga-side save")
        bridge.copy_one(self.incoming, self.target)
        self.assertEqual(self.target.read_bytes(), b"Amiga-side save")
        conflict = list(bridge.MOUNT.glob("game.pc-*.adf"))
        self.assertEqual(len(conflict), 1)
        self.assertEqual(conflict[0].read_bytes(), self.incoming.read_bytes())

    def test_identical_retry_no_duplicate(self):
        self.target.write_bytes(b"Amiga-side save")
        for _ in range(2):
            bridge.copy_one(self.incoming, self.target)
        self.assertEqual(len(list(bridge.MOUNT.glob("game.pc-*.adf"))), 1)

    def test_identical_existing_file_no_duplicate(self):
        self.target.write_bytes(self.incoming.read_bytes())
        bridge.copy_one(self.incoming, self.target)
        self.assertEqual(len(list(bridge.MOUNT.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
