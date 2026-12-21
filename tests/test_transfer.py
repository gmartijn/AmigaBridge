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


class BootOrderingTests(unittest.TestCase):
    def completed(self, state):
        import subprocess
        return subprocess.CompletedProcess([], 0 if state=="active" else 3, state+"\n", "")

    def test_normal_boot_does_not_stop_or_restart_pending_writers(self):
        from unittest.mock import patch
        paused=[]
        with patch.object(bridge.subprocess, "run", side_effect=[self.completed("inactive"),self.completed("inactive")]), patch.object(bridge, "run") as run:
            bridge.pause_writers(paused)
            bridge.restore_writers(paused)
            run.assert_not_called()
        self.assertEqual(paused,[])

    def test_manual_publish_restores_writers_without_blocking(self):
        from unittest.mock import patch, call
        paused=[]
        with patch.object(bridge.subprocess,"run",side_effect=[self.completed("active"),self.completed("active")]), patch.object(bridge,"run") as run:
            bridge.pause_writers(paused)
            bridge.restore_writers(paused)
            self.assertEqual(run.call_args_list,[
                call("systemctl","stop","smbd.service"),
                call("systemctl","stop","amigabridge-ftp.service"),
                call("systemctl","start","--no-block","smbd.service"),
                call("systemctl","start","--no-block","amigabridge-ftp.service"),
            ])

    def test_intentionally_stopping_writer_is_not_restarted(self):
        from unittest.mock import patch, call
        paused=[]
        with patch.object(bridge.subprocess,"run",side_effect=[self.completed("deactivating"),self.completed("inactive")]), patch.object(bridge,"run") as run:
            bridge.pause_writers(paused)
            bridge.restore_writers(paused)
            run.assert_called_once_with("systemctl","stop","smbd.service")
        self.assertEqual(paused,[])

    def test_writer_restored_if_preflight_fails(self):
        from unittest.mock import patch, call
        with patch.object(bridge.subprocess,"run",side_effect=[self.completed("active"),self.completed("active")]), patch.object(bridge,"run") as run, patch.object(bridge,"preflight",side_effect=RuntimeError("Bad queue")), patch.object(bridge,"detach") as detach:
            with self.assertRaisesRegex(RuntimeError,"Bad queue"):
                bridge.publish()
            detach.assert_not_called()
            self.assertEqual(run.call_args_list[-2:],[
                call("systemctl","start","--no-block","smbd.service"),
                call("systemctl","start","--no-block","amigabridge-ftp.service"),
            ])

    def test_systemd_order(self):
        usb=(ROOT/"payload/amigabridge-usb.service").read_text()
        ftp=(ROOT/"payload/amigabridge-ftp.service").read_text()
        updater=(ROOT/"payload/amigabridge-update.service").read_text()
        self.assertIn("Before=smbd.service amigabridge-ftp.service",usb)
        self.assertNotIn("smbd.service", next(line for line in usb.splitlines() if line.startswith("After=")))
        self.assertIn("amigabridge-usb.service",next(line for line in ftp.splitlines() if line.startswith("After=")))
        self.assertIn("amigabridge-usb.service",next(line for line in updater.splitlines() if line.startswith("After=")))


if __name__ == "__main__":
    unittest.main()
