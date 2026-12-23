import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import shutil

ROOT = pathlib.Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("webctl", str(ROOT / "payload/amigabridge-webctl"))
spec = importlib.util.spec_from_loader(loader.name, loader)
web = importlib.util.module_from_spec(spec)
loader.exec_module(web)


def interface(name, ip, prefix):
    return {"ifname": name, "addr_info": [
        {"family": "inet", "scope": "global", "local": ip, "prefixlen": prefix}
    ]}


class LanWebTests(unittest.TestCase):
    def test_only_private_wifi_subnet(self):
        nets = web.wlan_networks([interface("eth0", "10.0.0.5", 24),
                                 interface("wlan0", "192.168.3.15", 24)])
        self.assertEqual(list(map(str, nets)), ["192.168.3.0/24"])

    def test_fail_closed(self):
        for info in ([], [interface("eth0", "192.168.1.1", 24)],
                     [interface("wlan0", "203.0.113.1", 24)],
                     [interface("wlan0", "10.0.0.1", 7)]):
            with self.subTest(info=info), self.assertRaises(RuntimeError):
                web.wlan_networks(info)

    def test_config(self):
        cfg = web.nginx_config(web.wlan_networks([interface("wlan0","10.3.4.5",24)]),
                               ["10.3.4.5"])
        for expected in ("listen 10.3.4.5:8443 ssl", "10.3.4.5 1;", "default 0;", "return 421;", "allow 10.3.4.0/24;",
                         "deny all;", "satisfy all;", 'auth_basic "AmigaBridge";',
                         "ssl_protocols TLSv1.2 TLSv1.3;", "proxy_pass http://127.0.0.1:8080;",
                         'proxy_set_header Authorization "";', "location = /"):
            self.assertIn(expected, cfg)
        self.assertLess(cfg.index("allow 10.3.4.0/24;"), cfg.index("deny all;"))
        upload = cfg.split("location = /upload",1)[1].split("location /",1)[0]
        for expected in ("limit_except POST", "client_max_body_size 4294967295;",
                         "proxy_http_version 1.1;", "proxy_request_buffering off;", "proxy_ignore_client_abort off;",
                         "proxy_pass http://127.0.0.1:8080;", "limit_req zone=ab_upload_rate"):
            self.assertIn(expected, upload)
        self.assertIn("client_max_body_size 4k;", cfg)
        self.assertNotIn("satisfy any", upload)
        self.assertNotIn("auth_basic off", upload)
        with self.assertRaises(RuntimeError):
            web.nginx_config([], [])

    def test_ip_allowlist(self):
        info = [interface("eth0", "10.0.0.5", 24),
                interface("wlan0", "192.168.3.15", 24)]
        self.assertEqual(list(map(str, (entry.ip for entry in web.wlan_interfaces(info)))),
                         ["192.168.3.15"])
        for bad in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "2001:db8::1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                web.private_addresses([bad])
        with self.assertRaises(RuntimeError):
            web.nginx_config(web.wlan_networks(info), ["192.168.4.15"])

    def test_password_validation(self):
        web.validate_password("a strong dashboard password")
        for pw in ("short", "x"*129, "x"*12+"\n", "x"*12+"\0"):
            with self.subTest(pw=repr(pw)), self.assertRaises(ValueError):
                web.validate_password(pw)

    @unittest.skipUnless(shutil.which("openssl"), "requires openssl")
    def test_device_certificate(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            def write_local(path, data, mode=0o600, gid=0):
                path.write_bytes(data)
                path.chmod(mode)
            with patch.object(web, "write_secure", write_local):
                web.generate_certificates(root, temp_dir=d)
                original = (root/"web-ca.crt").read_bytes()
                web.generate_certificates(root, temp_dir=d)
                self.assertEqual((root/"web-ca.crt").read_bytes(), original)
            self.assertEqual(sorted(p.name for p in root.iterdir()),
                             ["web-ca.crt","web-server.crt","web-server.key"])
            self.assertEqual((root/"web-server.key").stat().st_mode & 0o777, 0o600)
            for host in web.NAMES:
                subprocess.run(["openssl","verify","-CAfile",str(root/"web-ca.crt"),
                                "-verify_hostname",host,str(root/"web-server.crt")],
                               check=True, stdout=subprocess.DEVNULL)
            wrong = subprocess.run(["openssl","verify","-CAfile",str(root/"web-ca.crt"),
                                    "-verify_hostname","other.local",str(root/"web-server.crt")],
                                   capture_output=True)
            self.assertNotEqual(wrong.returncode, 0)

    @unittest.skipUnless(shutil.which("openssl"), "requires openssl")
    def test_ip_certificate_migration_and_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            def write_local(path, data, mode=0o600, gid=0):
                path.write_bytes(data)
                path.chmod(mode)
            with patch.object(web, "write_secure", write_local):
                web.generate_certificates(root, temp_dir=d)
                old_ca = (root/"web-ca.crt").read_bytes()
                self.assertTrue(web.generate_certificates(root, ["192.168.3.15"], temp_dir=d))
                new_ca = (root/"web-ca.crt").read_bytes()
                self.assertNotEqual(old_ca, new_ca)
                self.assertFalse(web.generate_certificates(root, ["192.168.3.15"], temp_dir=d))
                self.assertEqual(new_ca, (root/"web-ca.crt").read_bytes())
                for flag, name in (("-verify_hostname", "amigabridge.local"),
                                   ("-verify_ip", "192.168.3.15")):
                    subprocess.run(["openssl","verify","-CAfile",str(root/"web-ca.crt"),
                                    flag,name,str(root/"web-server.crt")],
                                   check=True, stdout=subprocess.DEVNULL)
                self.assertTrue(web.generate_certificates(root, ["192.168.3.20"], temp_dir=d))
                self.assertNotEqual(new_ca, (root/"web-ca.crt").read_bytes())
                for ip, succeeds in (("192.168.3.15",False), ("192.168.3.20",True)):
                    result = subprocess.run(["openssl","verify","-CAfile",str(root/"web-ca.crt"),
                                              "-verify_ip",ip,str(root/"web-server.crt")],
                                             capture_output=True)
                    self.assertEqual(result.returncode == 0, succeeds)
                self.assertFalse((root/"web-ca.key").exists())
