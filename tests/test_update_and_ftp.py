import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name, file):
    loader = importlib.machinery.SourceFileLoader(name, str(ROOT / "payload" / file))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


update = load("update", "amigabridge-update")
ftp = load("ftp", "amigabridge-ftpctl")
web = load("web", "amigabridge-web")


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = pathlib.Path(self.temp.name)
        state = root / "state"
        state.mkdir()
        self.dest = root / "app"
        self.dest.write_bytes(b"old")
        self.addCleanup(patch.stopall)
        patch.multiple(update, UPDATES=state, CACHE=state / "repo", INSTALLED=state / "sha",
                       ROLLBACK=state / "rollback", PENDING=state / "pending.json",
                       FILES={"payload/app": (self.dest, 0o755)}).start()
        patch.object(update, "active", return_value=True).start()

    def test_install(self):
        sha = "a" * 40
        with patch.object(update, "restart_web") as restart:
            update.install(sha, {"payload/app": b"new"})
        self.assertEqual(self.dest.read_bytes(), b"new")
        self.assertEqual(self.dest.stat().st_mode & 0o777, 0o755)
        self.assertEqual(update.installed(), sha)
        self.assertFalse(update.PENDING.exists())
        restart.assert_called_once()

    def test_rollback_on_failure(self):
        old = "a" * 40
        update.atomic(update.INSTALLED, (old + "\n").encode())
        with patch.object(update, "restart_web", side_effect=[RuntimeError("boom"), None]):
            with self.assertRaises(RuntimeError):
                update.install("b" * 40, {"payload/app": b"new"})
        self.assertEqual(self.dest.read_bytes(), b"old")
        self.assertEqual(update.installed(), old)
        self.assertFalse(update.PENDING.exists())

    def test_recover_after_interruption(self):
        update.snapshot()
        update.atomic(self.dest, b"partial")
        with patch.object(update, "restart_web"):
            update.recover()
        self.assertEqual(self.dest.read_bytes(), b"old")
        self.assertFalse(update.PENDING.exists())

    def test_candidate_rejects_symlink(self):
        with patch.object(update, "git", return_value=subprocess.CompletedProcess([], 0, b"120000 blob "+b"a"*40+b"\tpayload/app\n")):
            with self.assertRaises(RuntimeError):
                update.candidate("b" * 40)

    def test_non_fast_forward(self):
        update.atomic(update.INSTALLED, b"a" * 40)
        update.CACHE.mkdir()
        with patch.object(update, "git", side_effect=[
            subprocess.CompletedProcess([],0,b""),
            subprocess.CompletedProcess([],0,b"b"*40+b"\n"),
            subprocess.CompletedProcess([],1,b"")
        ]):
            with self.assertRaisesRegex(RuntimeError, "non-fast-forward"):
                update.fetch()

    def test_validate_remote_payload(self):
        sha = "b" * 40
        good = b"100644 blob "+b"a"*40+b"\tpayload/app\n"
        with patch.object(update, "git", side_effect=[
            subprocess.CompletedProcess([],0,good),
            subprocess.CompletedProcess([],0,b"print('hello')\n")
        ]):
            self.assertEqual(update.candidate(sha)["payload/app"], b"print('hello')\n")
        with patch.object(update, "git", side_effect=[
            subprocess.CompletedProcess([],0,good),
            subprocess.CompletedProcess([],0,b"def broken(")
        ]):
            with self.assertRaises(SyntaxError):
                update.candidate(sha)


class FTPTests(unittest.TestCase):
    def info(self, addr, prefix=24, iface="wlan0"):
        return [{"ifname":iface, "addr_info":[{"family":"inet","scope":"global","local":addr,"prefixlen":prefix}]}]

    def test_private_wifi_only(self):
        self.assertEqual(str(ftp.wifi_address(self.info("192.168.1.23")).network), "192.168.1.0/24")
        for info in (self.info("8.8.8.8"), self.info("192.168.1.23", iface="eth0"), self.info("192.168.1.23", prefix=8)):
            with self.assertRaises(RuntimeError):
                ftp.wifi_address(info)

    def test_config_and_firewall(self):
        entry = ftp.wifi_address(self.info("192.168.1.23"))
        config = ftp.config(entry)
        for setting in ("anonymous_enable=NO","chroot_local_user=YES",
                        "max_clients=8","max_per_ip=6",
                        "ssl_enable=NO","listen_address=192.168.1.23",
                        "userlist_deny=NO","local_root=/srv/amigabridge",
                        "pasv_promiscuous=NO","port_promiscuous=NO"):
            self.assertIn(setting, config)
        rules = ftp.rules(entry, True)
        self.assertIn("delete table inet amigabridge_ftp",rules)
        self.assertIn('iifname "wlan0" ip saddr 192.168.1.0/24 ip daddr 192.168.1.23 counter accept',rules)
        self.assertIn("tcp dport { 21, 50000-50009 } drop",rules)

    def test_brand(self):
        self.assertIn("A1200", web.branding())

    def test_update_actions_fixed(self):
        self.assertEqual(web.UPDATE_ACTIONS["update"], ["systemctl","start","--no-block","amigabridge-update.service"])


if __name__ == "__main__":
    unittest.main()
