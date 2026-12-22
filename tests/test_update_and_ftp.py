import importlib.machinery
import importlib.util
import pathlib
import http.client
import json
import threading
import urllib.parse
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

    def test_install_reports_dashboard_restart_before_restarting(self):
        phases=[]
        sha="f"*40
        def phase(state,message,available):
            phases.append((state,available))
        def restart(was):
            self.assertEqual(phases,[("restarting",sha)])
        with patch.object(update,"restart_web",side_effect=restart):
            update.install(sha,{"payload/app":b"new"},phase=phase)
        self.assertEqual(update.installed(),sha)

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


class LiveUpdateWindowTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name)
        self.record=self.root/"update-status.json"
        patches=patch.multiple(web,DATA=self.root,UPDATE_LOCK=self.root/"update.lock",update_notice="",recent="USB activity unchanged")
        patches.start()
        self.addCleanup(patches.stop)
        self.service={"Id":web.UPDATE_SERVICE,"ActiveState":"inactive","Job":"0"}
        self.timer={"Id":web.UPDATE_TIMER,"UnitFileState":"enabled"}
        self.units=patch.object(web,"update_units",side_effect=lambda:{web.UPDATE_SERVICE:self.service,web.UPDATE_TIMER:self.timer})
        self.units.start()
        self.addCleanup(self.units.stop)
        self.busy=patch.object(web,"progress_state",return_value={})
        self.busy.start()
        self.addCleanup(self.busy.stop)
        self.direct=patch.object(web,"direct_status",return_value="queue")
        self.direct.start()
        self.addCleanup(self.direct.stop)

    def test_update_units_parses_multiple_units(self):
        sample="Id=amigabridge-update.service\nActiveState=activating\nJob=123\n\nId=amigabridge-update.timer\nActiveState=active\nUnitFileState=enabled\n"
        with patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0,sample,"")) as run:
            self.units.stop()
            units=web.update_units()
            self.assertEqual(units[web.UPDATE_SERVICE]["Job"],"123")
            self.assertEqual(units[web.UPDATE_TIMER]["UnitFileState"],"enabled")
            self.assertEqual(run.call_args.kwargs["timeout"],2)

    def test_running_phases_and_result(self):
        self.service["ActiveState"]="activating"
        self.record.write_text(json.dumps({"state":"validating","message":"Validating sample","available_sha":"b"*40}))
        status=web.update_snapshot()
        self.assertTrue(status["running"])
        self.assertTrue(status["busy"])
        self.assertEqual(status["phase"],"validating")
        self.assertEqual(status["available_sha"],"b"*40)
        self.service["ActiveState"]="inactive"
        self.record.write_text(json.dumps({"state":"updated","message":"Done","installed_sha":"b"*40}))
        status=web.update_snapshot()
        self.assertFalse(status["running"])
        self.assertFalse(status["busy"])
        self.assertEqual(status["phase"],"updated")
        self.assertEqual(status["installed_sha"],"b"*40)

    def test_queued_job_and_interrupted_record(self):
        self.service["Job"]="123"
        self.record.write_text(json.dumps({"state":"updated","message":"Previous update"}))
        self.assertEqual(web.update_snapshot()["phase"],"working")
        self.service["Job"]="0"
        self.record.write_text(json.dumps({"state":"checking","message":"Old check"}))
        self.assertEqual(web.update_snapshot()["phase"],"interrupted")
        self.assertFalse(web.update_snapshot()["busy"])

    def test_update_panel_escapes_record_and_handles_unknown(self):
        self.record.write_text(json.dumps({"state":"failed","message":"<script>alert(1)</script>"}))
        page=web.update_panel(False)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;",page)
        self.assertNotIn("<script>alert(1)</script>",page)
        with patch.object(web,"update_units",return_value={}):
            self.assertTrue(web.update_snapshot()["busy"])
            self.assertIsNone(web.update_snapshot()["timer_enabled"])

    def test_status_endpoint_and_async_post_no_scan_or_activity_change(self):
        server=web.ThreadingHTTPServer(("127.0.0.1",0),web.Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def request(method,path,body=None,host="127.0.0.1:8080",accept="application/json"):
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            conn.request(method,path,body,{"Host":host,"Content-Type":"application/x-www-form-urlencoded","Accept":accept})
            res=conn.getresponse();data=res.read();headers=dict(res.getheaders());code=res.status;conn.close()
            return code,headers,data
        with patch.object(web,"live_snapshot",side_effect=AssertionError("Update poll must not scan transfers")),patch.object(web,"worker",side_effect=lambda command:web.lock.release()) as worker:
            self.record.write_text(json.dumps({"state":"current","message":"Current"}))
            code,headers,body=request("GET","/?view=updates")
            self.assertEqual(code,200)
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(json.loads(body)["phase"],"current")
            self.assertEqual(json.loads(body)["token"],web.TOKEN)
            self.assertEqual(request("GET","/?view=updates",host="evil.invalid")[0],404)
            self.assertEqual(request("POST","/","token=bad&action=update")[0],403)
            self.assertEqual(request("POST","/",urllib.parse.urlencode({"token":web.TOKEN,"action":"direct-end"}))[0],403)
            code,headers,body=request("POST","/",urllib.parse.urlencode({"token":web.TOKEN,"action":"update"}))
            self.assertEqual(code,202)
            self.assertEqual(json.loads(body),{"accepted":True})
            self.assertNotIn("Location",headers)
            worker.assert_called_once_with("update")
            self.assertEqual(web.recent,"USB activity unchanged")
            self.record.write_text(json.dumps({"state":"updated","message":"Installed"}))
            self.assertEqual(json.loads(request("GET","/?view=updates")[2])["phase"],"updated")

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
