import importlib.machinery
import importlib.util
import http.client
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch, call, Mock

ROOT=pathlib.Path(__file__).resolve().parents[1]

def load(name,file):
    loader=importlib.machinery.SourceFileLoader(name,str(ROOT/"payload"/file))
    spec=importlib.util.spec_from_loader(name,loader)
    module=importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module

bridge=load("bridge_direct","amigabridge")
web=load("web_live","amigabridge-web")
ftp=load("ftp_direct","amigabridge-ftpctl")

class DirectTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=pathlib.Path(tmp.name)
        self.marker=self.root/"direct"
        self.image=self.root/"amiga.img"
        self.image.write_bytes(b"test")
        self.mount=self.root/"usb"
        self.mount.mkdir()
        self.mounted=False
        patches=patch.multiple(bridge,DIRECT=self.marker,IMAGE=self.image,DIRTY=self.root/"dirty",
                               DIRECT_ROOT=self.root,DIRECT_MOUNT=self.mount,IDLE_STATUS=self.root/"idle.json",G=self.root/"gadget",
                               LUN=self.root/"gadget"/"lun")
        patches.start()
        self.addCleanup(patches.stop)
        self.ismount=patch.object(pathlib.Path,"is_mount",lambda path:self.mounted if path==self.mount else False)
        self.ismount.start()
        self.addCleanup(self.ismount.stop)

    def test_interlock_blocks_attach_and_publish(self):
        for mounted,marker in ((False,True),(True,False),(True,True)):
            self.mounted=mounted
            if marker:self.marker.touch()
            else:self.marker.unlink(missing_ok=True)
            with self.assertRaisesRegex(RuntimeError,"Direct FTP"):
                bridge.attach()
            with self.assertRaisesRegex(RuntimeError,"Direct FTP"):
                bridge.publish()

    def test_direct_start_detaches_then_mounts_then_starts_ftp(self):
        events=[]
        def run(*args,**kw):
            events.append(args)
            if args[0]=="mount":
                self.assertTrue(self.marker.exists())
                self.mounted=True
            return subprocess.CompletedProcess(args,0,"","")
        with patch.object(bridge,"ftp_enabled",return_value=True),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"prepare_direct_mountpoint"),patch.object(bridge.pwd,"getpwnam",return_value=Mock(pw_uid=999)),patch.object(bridge.grp,"getgrnam",return_value=Mock(gr_gid=1000)),patch.object(bridge,"detach",side_effect=lambda:events.append(("detach",))),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"check_direct_disk",side_effect=lambda dev:events.append(("check",dev))),patch.object(bridge,"run",side_effect=run):
            bridge.direct_start(auto_return=False)
        self.assertTrue(self.marker.exists())
        self.assertTrue(self.mounted)
        self.assertEqual(events[0],("systemctl","stop",bridge.FTP))
        self.assertLess(events.index(("detach",)),events.index(("check","/dev/loop7")))
        self.assertLess(events.index(("check","/dev/loop7")),next(i for i,e in enumerate(events) if e[0]=="mount"))
        self.assertEqual(events[-1],("systemctl","start",bridge.FTP))

    def test_manual_browse_mount_and_guard(self):
        events=[]
        def execute(*args,**kw):
            events.append(args)
            if args[0]=="mount":
                self.assertFalse(json.loads(self.marker.read_text())["ready"])
                self.mounted=True
            return subprocess.CompletedProcess(args,0,"/dev/loop7\n","")
        with patch.object(bridge,"ensure_direct_smb_share"),patch.object(bridge,"prepare_direct_mountpoint"),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"check_direct_disk"),patch.object(bridge.pwd,"getpwnam",return_value=Mock(pw_uid=1000)),patch.object(bridge.grp,"getgrnam",return_value=Mock(gr_gid=1000)),patch.object(bridge,"pause_writers",side_effect=lambda paused:events.append(("pause",))),patch.object(bridge,"restore_writers",side_effect=lambda paused:events.append(("restore",))),patch.object(bridge,"detach",side_effect=lambda:events.append(("detach",))),patch.object(bridge,"run",side_effect=execute),patch.object(bridge,"start_direct_watcher") as watcher:
            bridge.direct_browse_start()
            watcher.assert_not_called()
        record=json.loads(self.marker.read_text())
        self.assertEqual((record["access"],record["auto_return"],record["ready"]),("browse",False,True))
        self.assertLess(events.index(("detach",)),next(i for i,e in enumerate(events) if e[0]=="mount"))
        self.assertEqual(events[-1],("restore",))
        with patch.object(bridge,"direct_device",return_value="/dev/loop7"),patch.object(bridge,"run",side_effect=execute):
            self.assertTrue(bridge.direct_content_ready(smb_only=True))
            self.assertTrue(bridge.direct_content_ready())
            for record in ({"access":"browse","auto_return":False,"ready":False},{"auto_return":True},{}):
                self.marker.write_text(json.dumps(record))
                self.assertFalse(bridge.direct_content_ready())
                self.assertFalse(bridge.direct_content_ready(smb_only=True))
            self.marker.write_text(json.dumps({"auto_return":False}))
            self.assertTrue(bridge.direct_content_ready())
            self.assertFalse(bridge.direct_content_ready(smb_only=True))

    def test_browse_end_stops_smb_before_unmount(self):
        self.marker.write_text(json.dumps({"access":"browse","auto_return":False,"ready":True}))
        self.mounted=True
        events=[]
        def execute(*args,**kw):
            events.append(args)
            if args[0]=="umount": self.mounted=False
            return subprocess.CompletedProcess(args,0,"/dev/loop7\n","")
        with patch.object(bridge.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"active\n","")),patch.object(bridge,"direct_device",side_effect=["/dev/loop7",None]),patch.object(bridge,"run",side_effect=execute),patch.object(bridge,"check_direct_disk"),patch.object(bridge,"attach",side_effect=lambda:events.append(("attach",))),patch.object(bridge,"ftp_enabled",return_value=False):
            bridge.direct_end()
        self.assertLess(events.index(("systemctl","stop",bridge.SMB_UNIT)),events.index(("umount",self.mount)))
        self.assertEqual(events[-2:],[("attach",),("systemctl","start","--no-block",bridge.SMB_UNIT)])
        self.assertFalse(self.marker.exists())

    def test_samba_config_install_preserves_original_and_refuses_collision(self):
        config=self.root/"smb.conf"
        original="[global]\n[incoming]\npath = /srv/amigabridge/incoming\n"
        config.write_text(original)
        def execute(*args,**kw):
            if args[0]=="testparm":
                return subprocess.CompletedProcess(args,0,"[incoming]\n" if args[-1]==config else "[incoming]\n[usb]\n","")
            return subprocess.CompletedProcess(args,0)
        with patch.object(bridge,"SMB_CONF",config),patch.object(bridge,"run",side_effect=execute):
            bridge.ensure_direct_smb_share()
            installed=config.read_text()
            self.assertTrue(installed.startswith(original))
            self.assertIn("root preexec close = yes",installed)
            bridge.ensure_direct_smb_share()
            self.assertEqual(config.read_text(),installed)
            config.write_text(original+"[usb]\npath = /tmp\n")
            with self.assertRaisesRegex(RuntimeError,"unmanaged"):
                bridge.ensure_direct_smb_share()

    def test_direct_end_unmounts_and_checks_before_attach(self):
        self.marker.touch()
        self.mounted=True
        events=[]
        def run(*args,**kw):
            events.append(args)
            if args[0]=="findmnt": return subprocess.CompletedProcess(args,0,"/dev/loop7\n","")
            if args[0]=="umount": self.mounted=False
            return subprocess.CompletedProcess(args,0,"","")
        def verify(dev):
            self.assertFalse(self.mounted)
            self.assertTrue(self.marker.exists())
            events.append(("check",dev))
        def attach():
            self.assertFalse(self.marker.exists())
            self.assertFalse(self.mounted)
            events.append(("attach",))
        with patch.object(bridge.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"active\n","")),patch.object(bridge,"direct_device",side_effect=["/dev/loop7",None]),patch.object(bridge,"run",side_effect=run),patch.object(bridge,"check_direct_disk",side_effect=verify),patch.object(bridge,"attach",side_effect=attach),patch.object(bridge,"ftp_enabled",return_value=True):
            bridge.direct_end()
        self.assertLess(events.index(("umount",self.mount)),events.index(("check","/dev/loop7")))
        self.assertLess(events.index(("losetup","-d","/dev/loop7")),events.index(("attach",)))
        self.assertEqual(events[-1],("systemctl","start","--no-block",bridge.FTP))

    def test_failed_fat_check_leaves_interlock(self):
        self.marker.touch()
        with patch.object(bridge.subprocess,"run",return_value=subprocess.CompletedProcess([],3,"inactive\n","")),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"check_direct_disk",side_effect=RuntimeError("FAT failure")),patch.object(bridge,"run") as run,patch.object(bridge,"attach") as attach:
            with self.assertRaisesRegex(RuntimeError,"FAT failure"):
                bridge.direct_end()
            attach.assert_not_called()
            run.assert_called_with("losetup","-d","/dev/loop7")
        self.assertTrue(self.marker.exists())

    def test_direct_repair_backs_up_before_writes_and_verifies_again(self):
        self.marker.touch()
        events=[]
        def execute(*args,**kwargs):
            events.append(args)
            if args[0]=="cp":
                pathlib.Path(args[-1]).write_bytes(self.image.read_bytes())
            return subprocess.CompletedProcess(args,0,"","")
        def repair(args,**kw):
            if args[0]=="fsck.vfat":
                backups=list(self.root.glob("fat32-recovery-*/amiga.img"))
                self.assertEqual(len(backups),1)
                self.assertEqual(backups[0].read_bytes(),b"test")
                self.assertTrue(self.marker.exists())
                events.append(tuple(args))
                return subprocess.CompletedProcess(args,1)
            return subprocess.CompletedProcess(args,0,"inactive\n","")
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run",side_effect=execute),patch.object(bridge.subprocess,"run",side_effect=repair),patch.object(bridge,"direct_end",side_effect=lambda:events.append(("verify_and_end",))):
            bridge.direct_repair()
        self.assertLess(events.index(("fsck.vfat","-a","-V","/dev/loop7")),events.index(("losetup","-d","/dev/loop7")))
        self.assertLess(events.index(("losetup","-d","/dev/loop7")),events.index(("verify_and_end",)))

    def test_explicit_skip_backup_still_verifies_and_requires_offline(self):
        self.marker.touch()
        def execute(args,**kw):
            if args[0]=="fsck.vfat": return subprocess.CompletedProcess(args,1)
            return subprocess.CompletedProcess(args,0,"inactive\n","")
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run") as run,patch.object(bridge.subprocess,"run",side_effect=execute),patch.object(bridge,"attach") as attach,patch.object(bridge.shutil,"disk_usage",side_effect=AssertionError("Skip must not check backup space")):
            with self.assertRaisesRegex(RuntimeError,"FAT32 check failed"):
                bridge.direct_repair(skip_backup=True)
            attach.assert_not_called()
            self.assertFalse(any(c.args[0]=="cp" for c in run.call_args_list))
        self.assertTrue(self.marker.exists())
        self.assertFalse(list(self.root.glob("fat32-recovery-*")))
        self.mounted=True
        with patch.object(bridge,"loop") as loop:
            with self.assertRaisesRegex(RuntimeError,"still in use"):
                bridge.direct_repair(skip_backup=True)
            loop.assert_not_called()

    def test_skip_backup_rejected_for_unrelated_command(self):
        with patch.object(bridge.sys,"argv",["amigabridge","connect","--skip-backup"]),patch.object(bridge,"attach") as attach:
            with self.assertRaises(SystemExit) as exc: bridge.main()
            self.assertEqual(exc.exception.code,2)
            attach.assert_not_called()

    def test_direct_repair_refuses_busy_image(self):
        self.marker.touch()
        self.mounted=True
        with patch.object(bridge,"loop") as loop,patch.object(bridge,"run") as run:
            with self.assertRaisesRegex(RuntimeError,"still in use"):
                bridge.direct_repair()
            loop.assert_not_called()
            run.assert_not_called()

    def test_direct_repair_failed_backup_never_touches_disk(self):
        self.marker.touch()
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"inactive\n","")),patch.object(bridge,"run",side_effect=subprocess.CalledProcessError(1,"cp")),patch.object(bridge,"loop") as loop,patch.object(bridge,"direct_end") as end:
            with self.assertRaisesRegex(RuntimeError,"Backup not completed"):
                bridge.direct_repair()
            loop.assert_not_called()
            end.assert_not_called()
        self.assertTrue(self.marker.exists())

    def test_direct_repair_failed_verification_preserves_backup_and_marker(self):
        self.marker.touch()
        def execute(*args,**kwargs):
            if args[0]=="cp": pathlib.Path(args[-1]).write_bytes(self.image.read_bytes())
            return subprocess.CompletedProcess(args,0,"","")
        def repair(args,**kwargs):
            if args[0]=="fsck.vfat": return subprocess.CompletedProcess(args,1)
            return subprocess.CompletedProcess(args,0,"inactive\n","")
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run",side_effect=execute),patch.object(bridge.subprocess,"run",side_effect=repair),patch.object(bridge,"attach") as attach:
            with self.assertRaisesRegex(RuntimeError,"FAT32 check failed"):
                bridge.direct_repair()
            attach.assert_not_called()
        self.assertTrue(self.marker.exists())
        self.assertEqual(next(self.root.glob("fat32-recovery-*/amiga.img")).read_bytes(),b"test")

    def test_direct_repair_fatal_status_does_not_attempt_return(self):
        self.marker.touch()
        def execute(*args,**kwargs):
            if args[0]=="cp": pathlib.Path(args[-1]).write_bytes(self.image.read_bytes())
            return subprocess.CompletedProcess(args,0,"","")
        def repair(args,**kwargs):
            if args[0]=="fsck.vfat": return subprocess.CompletedProcess(args,2)
            return subprocess.CompletedProcess(args,0,"inactive\n","")
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run",side_effect=execute) as run,patch.object(bridge.subprocess,"run",side_effect=repair),patch.object(bridge,"direct_end") as end:
            with self.assertRaisesRegex(RuntimeError,"repair failed"):
                bridge.direct_repair()
            end.assert_not_called()
            run.assert_called_with("losetup","-d","/dev/loop7")
        self.assertTrue(self.marker.exists())
        self.assertEqual(next(self.root.glob("fat32-recovery-*/amiga.img")).read_bytes(),b"test")


    def test_queued_repair_backs_up_before_writes_and_retries_sync(self):
        bridge.DIRTY.touch()
        events=[]
        def execute(*args,**kwargs):
            events.append(args)
            if args[0]=="cp":
                pathlib.Path(args[-1]).write_bytes(self.image.read_bytes())
            return subprocess.CompletedProcess(args,0,"","")
        def fsck(args,**kwargs):
            self.assertEqual(args,["fsck.vfat","-a","-V","/dev/loop7"])
            self.assertTrue(bridge.DIRTY.exists())
            self.assertEqual(next(self.root.glob("fat32-recovery-*/amiga.img")).read_bytes(),b"test")
            events.append(tuple(args))
            return subprocess.CompletedProcess(args,1)
        def publish():
            self.assertTrue(bridge.DIRTY.exists())
            events.append(("publish",))
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"PROGRESS",self.root/"progress.json"),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run",side_effect=execute),patch.object(bridge.subprocess,"run",side_effect=fsck),patch.object(bridge,"publish",side_effect=publish):
            bridge.repair()
        self.assertLess(events.index(("fsck.vfat","-a","-V","/dev/loop7")),events.index(("losetup","-d","/dev/loop7")))
        self.assertLess(events.index(("losetup","-d","/dev/loop7")),events.index(("publish",)))

    def test_queued_repair_refuses_direct_busy_and_missing_marker(self):
        with patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"repair_offline_image") as repair:
            with self.assertRaisesRegex(RuntimeError,"not available"):
                bridge.repair()
            bridge.DIRTY.touch()
            self.marker.touch()
            with self.assertRaisesRegex(RuntimeError,"Direct FTP"):
                bridge.repair()
            self.marker.unlink()
            with patch.object(bridge,"gadget_owns_image",return_value=True):
                with self.assertRaisesRegex(RuntimeError,"still in use"):
                    bridge.repair()
            with patch.object(bridge,"direct_device",return_value="/dev/loop7"):
                with self.assertRaisesRegex(RuntimeError,"still in use"):
                    bridge.repair()
            repair.assert_not_called()

    def test_queued_repair_failure_preserves_interlock_and_does_not_publish(self):
        bridge.DIRTY.touch()
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"PROGRESS",self.root/"progress.json"),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run") as run,patch.object(bridge.subprocess,"run",return_value=subprocess.CompletedProcess([],2)),patch.object(bridge,"publish") as publish:
            with self.assertRaisesRegex(RuntimeError,"FAT32 repair failed"):
                bridge.repair(skip_backup=True)
            run.assert_called_with("losetup","-d","/dev/loop7")
            self.assertFalse(any(c.args[0]=="cp" for c in run.call_args_list))
            publish.assert_not_called()
        self.assertTrue(bridge.DIRTY.exists())
        self.assertEqual(json.loads((self.root/"progress.json").read_text())["phase"],"failed")

    def test_queued_repair_backup_failure_never_repairs(self):
        bridge.DIRTY.touch()
        with patch.object(bridge,"DATA",self.root),patch.object(bridge,"PROGRESS",self.root/"progress.json"),patch.object(bridge,"direct_device",return_value=None),patch.object(bridge,"run",side_effect=subprocess.CalledProcessError(1,"cp")),patch.object(bridge,"loop") as loop,patch.object(bridge,"publish") as publish:
            with self.assertRaisesRegex(RuntimeError,"Backup not completed"):
                bridge.repair()
            loop.assert_not_called()
            publish.assert_not_called()
        self.assertTrue(bridge.DIRTY.exists())

    def test_publish_checks_before_and_after_copying_and_retains_queue(self):
        stage=self.root/"incoming"
        stage.mkdir()
        (stage/"game.adf").write_bytes(b"disk")
        mount=self.root/"publish-mount"
        for checks in ([1],[0,1]):
            with self.subTest(checks=checks),patch.object(bridge,"STAGE",stage),patch.object(bridge,"MOUNT",mount),patch.object(bridge,"PROGRESS",self.root/"progress.json"),patch.object(bridge,"pause_writers"),patch.object(bridge,"restore_writers"),patch.object(bridge,"preflight",return_value=(1,4)),patch.object(bridge,"detach"),patch.object(bridge,"loop",return_value="/dev/loop7"),patch.object(bridge,"run") as run,patch.object(bridge.subprocess,"run",side_effect=[subprocess.CompletedProcess([],n) for n in checks]),patch.object(bridge,"copy_one",return_value=True) as copy,patch.object(bridge,"archive") as archive,patch.object(bridge,"attach") as attach:
                with self.assertRaisesRegex(RuntimeError,"FAT32 check failed.*sudo amigabridge repair"):
                    bridge.publish()
                attach.assert_not_called()
                archive.assert_not_called()
                self.assertEqual(copy.call_count,0 if len(checks)==1 else 1)
                run.assert_called_with("losetup","-d","/dev/loop7")
                self.assertTrue(bridge.DIRTY.exists())
                self.assertEqual((stage/"game.adf").read_bytes(),b"disk")

    def test_recovery_panel_explains_safe_repair(self):
        html=web.direct_panel("recovery")
        self.assertIn("sudo amigabridge direct-repair",html)
        self.assertIn("backup",html)
        queue={"count":0,"bytes":0,"open":0,"rows":[],"truncated":False}
        html=web.transfer_panel(queue,{"phase":"failed","message":"FAT32 check failed. USB stays disconnected; preserve the image and repair only after backup."})
        self.assertIn("sudo amigabridge repair",html)
        self.assertIn("Do not remove the recovery marker",html)
        for phase in ("backing-up","repairing"):
            self.assertIn(phase,web.ACTIVE_PHASES)
            self.assertIn("Synchronization in progress",web.transfer_panel(queue,{"phase":phase,"message":"Working"}))

    def test_boot_recovers_before_publishing(self):
        self.marker.touch()
        with patch.object(bridge,"direct_end") as end,patch.object(bridge,"publish") as publish:
            bridge.boot_sync()
            end.assert_called_once_with(reconnect=False,restart_ftp=False)
            publish.assert_called_once()

    def test_direct_ftp_jail_not_writable(self):
        import ipaddress
        settings=ftp.config(ipaddress.IPv4Interface("192.168.1.23/24"),pathlib.Path("/srv/amigabridge-direct"))
        self.assertIn("local_root=/srv/amigabridge-direct",settings)
        self.assertIn("chroot_local_user=YES",settings)
        self.assertIn("allow_writeable_chroot=NO",settings)

class LiveTests(unittest.TestCase):
    def test_browse_lists_safe_folders_and_enforces_usb_guard(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            stage=root/"incoming"; stage.mkdir()
            usb=root/"usb"; usb.mkdir()
            (stage/"Games").mkdir()
            (stage/"Games"/"Disk.adf").write_bytes(b"abc")
            (stage/"Example.txt").write_bytes(b"1234")
            (stage/"outside").symlink_to(root,target_is_directory=True)
            (usb/"Save.adf").write_bytes(b"abc")
            guard=root/"lock"
            with patch.multiple(web,STAGE=stage,DIRECT_MOUNT=usb,CONTROLLER_LOCK=guard):
                self.assertEqual([x["name"] for x in web.browse_directory("incoming","")["entries"]],["Games","Example.txt"])
                self.assertEqual(web.browse_directory("incoming","Games")["entries"],[{"name":"Disk.adf","directory":False,"bytes":3}])
                for path in ("..","/etc","Games/../","Games//","Games/./"):
                    with self.assertRaises(web.UploadError): web.browse_directory("incoming",path)
                with self.assertRaises(OSError): web.browse_directory("incoming","outside")
                with guard.open("a") as g:
                    fcntl.flock(g,fcntl.LOCK_EX)
                    with self.assertRaises(web.UploadError): web.browse_directory("incoming","")
                with patch.object(web.subprocess,"run",return_value=Mock(returncode=1)):
                    with self.assertRaises(web.UploadError): web.browse_directory("usb","")
                with patch.object(web.subprocess,"run",return_value=Mock(returncode=0)):
                    self.assertEqual(web.browse_directory("usb","")["entries"][0]["name"],"Save.adf")

    def test_telemetry_byte_and_file_progress(self):
        with tempfile.TemporaryDirectory() as root:
            path=pathlib.Path(root)/"progress.json"
            with patch.object(bridge,"PROGRESS",path):
                tracker=bridge.PublishProgress()
                tracker.phase("copying","Copying",total_files=2,total_bytes=150)
                tracker.begin_file("A.adf",100)
                tracker.advance(50)
                tracker.finish_file(True)
                tracker.begin_file("B.adf",50)
                tracker.finish_file(False)
                tracker.phase("complete","Done",current_file="")
                result=json.loads(path.read_text())
                self.assertEqual(result["bytes_processed"],150)
                self.assertEqual(result["done_files"],2)
                self.assertEqual(result["copied_files"],1)
                self.assertEqual(result["skipped_files"],1)

    def test_queue_observes_writable_handles_and_escapes_names(self):
        with tempfile.TemporaryDirectory() as root:
            root=pathlib.Path(root)
            queue=root/"incoming";queue.mkdir()
            file=queue/"<test>.adf";file.write_bytes(b"12345")
            (queue/"done.adf").write_bytes(b"123")
            (queue/"link").symlink_to(file)
            proc=root/"proc";proc.mkdir()
            pid=proc/"123";pid.mkdir()
            (pid/"comm").write_text("vsftpd\n")
            (pid/"fd").mkdir(); (pid/"fdinfo").mkdir()
            (pid/"fd"/"4").symlink_to(file)
            (pid/"fdinfo"/"4").write_text("flags:\t0100001\n")
            snap=web.queue_snapshot(queue,proc)
            self.assertEqual(snap["count"],2)
            self.assertEqual(snap["bytes"],8)
            self.assertEqual(snap["open"],1)
            page=web.transfer_panel(snap,{})
            self.assertIn("&lt;test&gt;.adf",page)
            self.assertNotIn("<test>.adf",page)
            self.assertIn("Open for writing (FTP)",page)

    def test_bounded_scan(self):
        with tempfile.TemporaryDirectory() as root:
            path=pathlib.Path(root)
            for i in range(10): (path/f"{i}.adf").touch()
            snap=web.queue_snapshot(path,path/"missing",max_scan=5,max_rows=2)
            self.assertTrue(snap["truncated"])
            self.assertLessEqual(snap["count"],5)
            self.assertLessEqual(len(snap["rows"]),2)

    def test_wifi_ip_reports_only_assigned_private_wifi_addresses(self):
        def addr(ip,scope="global",family="inet"):
            return {"family":family,"scope":scope,"local":ip}
        info=[{"ifname":"eth0","addr_info":[addr("10.0.0.9")]},
              {"ifname":"wlan0","addr_info":[addr("192.168.1.23"),addr("10.0.0.5"),
                addr("192.168.1.23"),addr("8.8.8.8"),addr("169.254.1.5","link"),
                addr("2001:db8::1",family="inet6"),addr("<script>")]}]
        with patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0,json.dumps(info),"")) as run:
            self.assertEqual(web.wifi_ip(),"10.0.0.5, 192.168.1.23")
            self.assertEqual(run.call_args.args[0],["ip","-j","-4","addr","show","dev","wlan0"])
            self.assertEqual(run.call_args.kwargs["timeout"],2)

    def test_wifi_ip_missing_or_unavailable(self):
        with patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0,'[]',"")):
            self.assertEqual(web.wifi_ip(),"Not assigned")
        for value in ("not json", "null"):
            with patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0,value,"")):
                self.assertEqual(web.wifi_ip(),"Unavailable")
        with patch.object(web.subprocess,"run",side_effect=subprocess.TimeoutExpired("ip",2)):
            self.assertEqual(web.wifi_ip(),"Unavailable")

    def test_status_rows_escape_data_and_keep_connection_label(self):
        page=web.status_rows("USB: connected (writable)\nImage: <script>\nMode: Direct FTP")
        self.assertIn('class="connected"',page)
        self.assertIn("&lt;script&gt;",page)
        self.assertNotIn("<script>",page)

    def test_poll_endpoint_and_direct_actions_require_confirmation(self):
        snapshot={"html":"<p>Ready</p>","busy":False,"usb":"USB: disconnected","activity":"Idle","mode":"queue","ftp_configured":True,"lan_ip":"192.168.1.23","ftp_active":True}
        server=web.ThreadingHTTPServer(("127.0.0.1",0),web.Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def request(method,path,body=None,host="127.0.0.1:8080"):
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            conn.request(method,path,body,{"Host":host,"Content-Type":"application/x-www-form-urlencoded"})
            response=conn.getresponse();data=response.read()
            result=(response.status,dict(response.getheaders()),data)
            conn.close()
            return result
        with patch.object(web,"live_snapshot",return_value=snapshot),patch.object(web,"update_panel",return_value=""),patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0)):
            code,headers,body=request("GET","/")
            self.assertEqual(code,200)
            self.assertIn(b"Direct FTP (auto return)",body)
            self.assertIn(b"DANGER: Force sync &amp; reconnect",body)
            self.assertIn(b'Wi-Fi IP',body)
            self.assertIn(b'id="lan-ip">192.168.1.23',body)
            self.assertIn(b'class="window"',body)
            self.assertIn(b'aria-label="Desktop drawers"',body)
            self.assertIn(b'id="usb-status" class="status-grid"',body)
            self.assertIn(b'FTP</b><br><span id="ftp-state">Active',body)
            self.assertIn(b"/?view=transfers",body)
            self.assertIn("script-src 'nonce-",headers["Content-Security-Policy"])
            code,headers,body=request("GET","/?view=transfers")
            self.assertEqual(code,200)
            self.assertEqual(json.loads(body),snapshot)
            self.assertEqual(headers["Cache-Control"],"no-store")
            snapshot["lan_ip"]="192.168.1.24"
            self.assertEqual(json.loads(request("GET","/?view=transfers")[2])["lan_ip"],"192.168.1.24")
            self.assertEqual(request("GET","/?view=transfers",host="evil.invalid")[0],404)
            self.assertEqual(request("POST","/",f"token={web.TOKEN}&action=direct-start")[0],403)
            self.assertEqual(request("POST","/","token=bad&action=direct-end&confirmed=yes")[0],403)



    def test_repair_availability_only_for_offline_queued_image(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            gadget=root/"gadget"
            lun=gadget/"functions/mass_storage.usb0/lun.0"
            lun.mkdir(parents=True)
            (root/"amiga.img").write_bytes(b"image")
            with patch.multiple(web,DATA=root,GADGET=gadget,PUBLISH_MOUNT=root/"publish",DIRECT_MOUNT=root/"direct"):
                self.assertEqual(web.repair_availability("queue"),{"required":False,"available":False})
                (root/"publish-incomplete").touch()
                self.assertEqual(web.repair_availability("queue"),{"required":True,"available":True})
                for mode in ("direct","recovery"):
                    self.assertEqual(web.repair_availability(mode),{"required":False,"available":False})
                (gadget/"UDC").write_text("active")
                self.assertFalse(web.repair_availability("queue")["available"])
                (gadget/"UDC").write_text("")
                (lun/"file").write_text("/var/lib/amigabridge/amiga.img")
                self.assertFalse(web.repair_availability("queue")["available"])
                (lun/"file").write_text("")
                with patch.object(pathlib.Path,"is_mount",return_value=True):
                    self.assertFalse(web.repair_availability("queue")["available"])

    def test_repair_http_requires_explicit_confirmation_and_offline_state(self):
        server=web.ThreadingHTTPServer(("127.0.0.1",0),web.Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def request(action,confirmation="",token=web.TOKEN,host="127.0.0.1:8080"):
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            try:
                conn.request("POST","/",f"token={token}&action={action}{confirmation}",
                             {"Host":host,"Content-Type":"application/x-www-form-urlencoded"})
                response=conn.getresponse();response.read()
                return response.status
            finally:
                conn.close()
        ready={"required":True,"available":True}
        confirmed="&repair_confirmed=yes"
        both=confirmed+"&skip_backup_confirmed=yes"
        with patch.object(web,"repair_availability",return_value=ready) as availability,patch.object(web,"progress_state",return_value={}) as progress,patch.object(web,"recent","Idle"),patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"Recovery complete","")) as run:
            self.assertEqual(request("repair",confirmed,token="bad"),403)
            self.assertEqual(request("repair",confirmed,host="evil.invalid"),403)
            self.assertEqual(request("repair","&confirmed=yes"),403)
            self.assertEqual(request("repair-skip-backup",confirmed),403)
            self.assertEqual(request("repair-skip-backup","&skip_backup_confirmed=yes"),403)
            availability.return_value={"required":True,"available":False}
            self.assertEqual(request("repair",confirmed),409)
            self.assertEqual(request("repair-skip-backup",both),409)
            availability.return_value=ready
            progress.return_value={"phase":"repairing"}
            self.assertEqual(request("repair",confirmed),409)
            progress.return_value={}
            with web.lock:
                self.assertEqual(request("repair",confirmed),409)
            run.assert_not_called()
            # Even if the risk checkbox is checked, the normal button must
            # never add --skip-backup. Only the distinct danger action does.
            self.assertEqual(request("repair",both),303)
            self.assertTrue(web.lock.acquire(timeout=3))
            web.lock.release()
            run.assert_called_once_with([web.CMD,"repair"],capture_output=True,text=True,timeout=None)
            self.assertIn("FAT32 repair (backup first). Completed.",web.recent)
            run.reset_mock()
            self.assertEqual(request("repair-skip-backup",both),303)
            self.assertTrue(web.lock.acquire(timeout=3))
            web.lock.release()
            run.assert_called_once_with([web.CMD,"repair","--skip-backup"],capture_output=True,text=True,timeout=None)
            self.assertIn("FAT32 repair (no new backup). Completed.",web.recent)

    def test_force_publish_only_bypasses_confirmation_and_reuses_normal_controller(self):
        server=web.ThreadingHTTPServer(("127.0.0.1",0),web.Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def request(action,token=web.TOKEN,host="127.0.0.1:8080"):
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            try:
                conn.request("POST","/",f"token={token}&action={action}",
                             {"Host":host,"Content-Type":"application/x-www-form-urlencoded"})
                response=conn.getresponse();response.read()
                return response.status
            finally:
                conn.close()
        with patch.object(web,"direct_status",return_value="queue") as mode, patch.object(web,"recent","Idle"), patch.object(web.subprocess,"run",return_value=subprocess.CompletedProcess([],0,"Sync complete","")) as run:
            self.assertEqual(request("force-publish",token="bad"),403)
            self.assertEqual(request("force-publish",host="evil.invalid"),403)
            for action in ("publish","connect","disconnect","shutdown","direct-start","direct-end"):
                self.assertEqual(request(action),403)
            for state in ("direct","recovery"):
                mode.return_value=state
                self.assertEqual(request("force-publish"),409)
            mode.return_value="queue"
            with web.lock:
                self.assertEqual(request("force-publish"),409)
            run.assert_not_called()
            self.assertEqual(request("force-publish"),303)
            self.assertTrue(web.lock.acquire(timeout=3))
            web.lock.release()
            run.assert_called_once_with([web.CMD,"publish"],capture_output=True,text=True,timeout=3600)
            self.assertIn("Forced sync (no safe-eject confirmation). Completed.",web.recent)
            run.reset_mock()
            run.return_value=subprocess.CompletedProcess([],1,"","FAT32 check failed")
            self.assertEqual(request("force-publish"),303)
            self.assertTrue(web.lock.acquire(timeout=3))
            web.lock.release()
            run.assert_called_once_with([web.CMD,"publish"],capture_output=True,text=True,timeout=3600)
            self.assertIn("Operation failed.",web.recent)
            self.assertIn("FAT32 check failed",web.recent)


class IdleReturnTests(unittest.TestCase):
    def snap(self,packets=0,clients=0,data=False):
        return {"counter":(packets,packets*80),"clients":clients,"data_active":data}

    def test_waits_two_minutes_before_first_connection(self):
        monitor=bridge.DirectIdle(0)
        self.assertEqual(monitor.observe(self.snap(),0),("waiting",120))
        self.assertEqual(monitor.observe(self.snap(),119),("waiting",1))
        self.assertEqual(monitor.observe(self.snap(),120),("ready",0))

    def test_sixty_seconds_from_last_incoming_packet(self):
        monitor=bridge.DirectIdle(0)
        monitor.observe(self.snap(1,1,True),0)
        self.assertEqual(monitor.observe(self.snap(5),10),("countdown",60))
        self.assertEqual(monitor.observe(self.snap(5),69),("countdown",1))
        self.assertEqual(monitor.observe(self.snap(5),70),("ready",0))
        self.assertEqual(monitor.observe(self.snap(6),71),("countdown",60))

    def test_never_returns_while_client_or_file_active(self):
        monitor=bridge.DirectIdle(0)
        monitor.observe(self.snap(1,1),0)
        self.assertEqual(monitor.observe(self.snap(1,1),600)[0],"client")
        self.assertEqual(monitor.observe(self.snap(1,1,True),605),("active",60))
        self.assertEqual(monitor.observe(self.snap(1),606),("countdown",59))

    def test_no_return_if_connection_races_handoff(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(bridge,"CONTROLLER_LOCK",pathlib.Path(root)/"lock"),patch.object(bridge,"matching_session",return_value=True),patch.object(pathlib.Path,"is_mount",return_value=True),patch.object(bridge,"ftp_guard") as guard,patch.object(bridge.time,"sleep"),patch.object(bridge,"observe_ftp",return_value=self.snap(5,1)),patch.object(bridge,"direct_end") as end:
                self.assertFalse(bridge.idle_handoff("a"*16,self.snap(5)))
                end.assert_not_called()
                self.assertEqual(guard.call_args_list,[call(True),call(False)])

    def test_successful_handoff_checks_final_state(self):
        with tempfile.TemporaryDirectory() as root:
            root=pathlib.Path(root)
            with patch.object(bridge,"CONTROLLER_LOCK",root/"lock"),patch.object(bridge,"IDLE_STATUS",root/"idle.json"),patch.object(bridge,"matching_session",return_value=True),patch.object(pathlib.Path,"is_mount",return_value=True),patch.object(bridge,"ftp_guard") as guard,patch.object(bridge.time,"sleep"),patch.object(bridge,"observe_ftp",return_value=self.snap(10)),patch.object(bridge,"direct_end") as end:
                self.assertTrue(bridge.idle_handoff("a"*16,self.snap(10)))
                end.assert_called_once()
                self.assertEqual(guard.call_args_list,[call(True),call(False)])
                self.assertEqual(json.loads((root/"idle.json").read_text())["phase"],"returned")

    def test_no_handoff_if_traffic_counter_changes(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(bridge,"CONTROLLER_LOCK",pathlib.Path(root)/"lock"),patch.object(bridge,"matching_session",return_value=True),patch.object(pathlib.Path,"is_mount",return_value=True),patch.object(bridge,"ftp_guard"),patch.object(bridge.time,"sleep"),patch.object(bridge,"observe_ftp",return_value=self.snap(11)),patch.object(bridge,"direct_end") as end:
                self.assertFalse(bridge.idle_handoff("a"*16,self.snap(10)))
                end.assert_not_called()

    def test_missing_counter_suspends_monitor(self):
        with patch.object(bridge,"run",return_value=subprocess.CompletedProcess([],0,'{"nftables":[]}',"")):
            with self.assertRaisesRegex(RuntimeError,"traffic counter"):
                bridge.ftp_counter()

    def test_ftp_counter_json_and_idle_timeout(self):
        import ipaddress
        data={"nftables":[{"rule":{"expr":[{"counter":{"packets":42,"bytes":4096}},{"accept":None}]}}]}
        with patch.object(bridge,"run",return_value=subprocess.CompletedProcess([],0,json.dumps(data),"")):
            self.assertEqual(bridge.ftp_counter(),(42,4096))
        addr=ipaddress.IPv4Interface("192.168.1.23/24")
        self.assertIn("idle_session_timeout=60",ftp.config(addr,ftp.DIRECT_ROOT,True))
        self.assertIn("idle_session_timeout=300",ftp.config(addr))

    def test_socket_table_ignores_listen_and_time_wait(self):
        with tempfile.TemporaryDirectory() as root:
            path=pathlib.Path(root)/"tcp"
            path.write_text("header\n 0: 00000000:0015 00000000:0000 0A rest\n 1: 00000000:0015 00000000:0000 06 rest\n 2: 00000000:0015 00000000:0000 01 rest\n 3: 00000000:C350 00000000:0000 01 rest\n")
            self.assertEqual(bridge.ftp_sockets(path),(1,1))


class BrowserUploadTests(unittest.TestCase):
    def setUp(self):
        import io
        self.io=io
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=pathlib.Path(tmp.name)
        self.stage=self.root/"incoming"
        self.stage.mkdir()
        self.guard=self.root/"controller.lock"
        patches=patch.multiple(web,STAGE=self.stage,CONTROLLER_LOCK=self.guard,UPLOAD_RESERVE=0)
        patches.start()
        self.addCleanup(patches.stop)
        self.server=web.ThreadingHTTPServer(("127.0.0.1",0),web.Handler)
        t=threading.Thread(target=self.server.serve_forever,daemon=True);t.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self,name="demo.adf",data=b"ADF data",**kwargs):
        import urllib.parse
        headers={"Host":"127.0.0.1:8080","Content-Type":"application/octet-stream",
                 "X-AmigaBridge-Token":web.TOKEN,"X-Upload-Name":urllib.parse.quote(name,safe="")}
        headers.update(kwargs)
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
        try:
            conn.request("POST","/upload",data,headers)
            response=conn.getresponse()
            return response.status,json.loads(response.read())
        finally:
            conn.close()

    def test_completed_file_atomically_queued_and_empty_file(self):
        code,body=self.request("Ami démo.adf",b"data"*100000)
        self.assertEqual(code,201)
        self.assertTrue(body["queued"])
        self.assertEqual((self.stage/"Ami démo.adf").read_bytes(),b"data"*100000)
        self.assertEqual(self.request("empty.info",b"")[0],201)
        self.assertEqual((self.stage/"empty.info").stat().st_size,0)
        self.assertEqual(list((self.root/".web-uploads").iterdir()),[])

    def test_unauthorized_invalid_and_duplicate_names(self):
        self.assertEqual(self.request(**{"X-AmigaBridge-Token":"wrong"})[0],403)
        self.assertEqual(self.request(Host="evil.invalid")[0],403)
        self.assertEqual(self.request(**{"Content-Type":"text/plain"})[0],400)
        for name in ("../escape","a/b","a\\b","CON.txt","bad.", "a\x00b","", "x"*256):
            with self.subTest(name=name):
                self.assertEqual(self.request(name)[0],400)
        self.assertEqual(list(self.stage.iterdir()),[])
        (self.stage/"DEMO.ADF").write_bytes(b"existing")
        self.assertEqual(self.request()[0],409)
        self.assertEqual((self.stage/"DEMO.ADF").read_bytes(),b"existing")

    def test_controller_lock_and_no_overwrite_symlink(self):
        self.guard.touch()
        with self.guard.open("a") as f:
            web.fcntl.flock(f,web.fcntl.LOCK_EX|web.fcntl.LOCK_NB)
            self.assertEqual(self.request()[0],409)
        target=self.root/"saved.adf"
        target.write_bytes(b"Amiga save")
        (self.stage/"demo.adf").symlink_to(target)
        self.assertEqual(self.request()[0],409)
        self.assertEqual(target.read_bytes(),b"Amiga save")

    def test_interrupted_upload_never_enters_queue_and_stale_partial_cleaned(self):
        with self.assertRaisesRegex(web.UploadError,"interrupted"):
            web.receive_upload(self.io.BytesIO(b"short"),"demo.adf",10)
        self.assertEqual(list(self.stage.iterdir()),[])
        private=self.root/".web-uploads"
        self.assertEqual(list(private.iterdir()),[])
        (private/"upload-crash.part").write_bytes(b"unfinished")
        self.assertEqual(self.request()[0],201)
        self.assertEqual(list(private.iterdir()),[])
        self.assertEqual((self.stage/"demo.adf").read_bytes(),b"ADF data")


    def test_client_cancellation_discards_partial_and_releases_locks(self):
        import socket, time
        self.assertEqual(self.request("already.adf",b"completed")[0],201)
        private=self.root/".web-uploads"
        with socket.create_connection(("127.0.0.1",self.server.server_port),timeout=5) as conn:
            headers=("POST /upload HTTP/1.1\r\nHost: 127.0.0.1:8080\r\n"
                     "Content-Type: application/octet-stream\r\n"
                     f"X-AmigaBridge-Token: {web.TOKEN}\r\nX-Upload-Name: cancelled.adf\r\n"
                     f"Content-Length: {web.UPLOAD_CHUNK*8}\r\nConnection: close\r\n\r\n")
            conn.sendall(headers.encode()+b"p"*(web.UPLOAD_CHUNK*2))
            deadline=time.monotonic()+3
            while time.monotonic()<deadline and not any(p.stat().st_size>0 for p in private.glob("upload-*.part")):
                time.sleep(.02)
            self.assertTrue(any(p.stat().st_size>0 for p in private.glob("upload-*.part")))
            self.assertFalse((self.stage/"cancelled.adf").exists())
            conn.shutdown(socket.SHUT_RDWR)
        # Cancellation closes the HTTP stream; the handler must release its
        # management lock without publishing the partial file.
        self.assertTrue(web.lock.acquire(timeout=4))
        web.lock.release()
        self.assertEqual(list(private.iterdir()),[])
        self.assertEqual([p.name for p in self.stage.iterdir()],["already.adf"])
        self.assertEqual((self.stage/"already.adf").read_bytes(),b"completed")
        # A subsequent HTTP upload also proves the shared controller lock
        # was released.
        self.assertEqual(self.request("next.adf",b"next")[0],201)
        self.assertEqual((self.stage/"next.adf").read_bytes(),b"next")

    def test_disk_reserve_and_file_size(self):
        with patch.object(web.os,"fstatvfs",return_value=Mock(f_bavail=1,f_frsize=1)):
            self.assertEqual(self.request()[0],507)
        self.assertEqual(self.request(**{"Content-Length":str(2**32)})[0],413)
        self.assertEqual(list(self.stage.iterdir()),[])

    def test_untrusted_private_directory_is_rejected(self):
        outside=self.root/"other"
        outside.mkdir()
        (self.root/".web-uploads").symlink_to(outside,target_is_directory=True)
        self.assertEqual(self.request()[0],503)
        self.assertEqual(list(self.stage.iterdir()),[])
        self.assertEqual(list(outside.iterdir()),[])

if __name__=="__main__":
    unittest.main()
