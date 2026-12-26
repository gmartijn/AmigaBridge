#!/usr/bin/env python3
"""Exercise the actual dashboard with synthetic data and capture screenshots.

Development-only: serve loopback, never access a Pi, disable every POST.
Requires Playwright and a headless Chromium/Chrome installation.
"""
import importlib.machinery,importlib.util,threading,subprocess,shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
import re,json,urllib.parse
base=Path(__file__).resolve().parents[1]
out=base/'dist'/'dashboard-preview'
out.mkdir(parents=True,exist_ok=True)
loader=importlib.machinery.SourceFileLoader('bridgeweb',str(base/'payload/amigabridge-web'))
web=importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name,loader)); loader.exec_module(web)
queue={'count':3,'bytes':62334532,'open':1,'truncated':False,'rows':[
 {'name':'Games/Space_Adventure.lha','size':5199872,'writer':'FTP'},
 {'name':'Games/Retro_collection.zip','size':56623104,'writer':''},
 {'name':'Workbench/Utilities.adf','size':511556,'writer':''}]}
state={'phase':'complete','message':'Last synchronization completed successfully','total_files':12,'done_files':12,'total_bytes':102400000,'bytes_processed':102400000,'copied_files':10,'skipped_files':2,'archived_files':12}
def demo(mode='queue',busy=False,ip='192.168.1.123',state=state):
  return {'html':web.direct_panel(mode,{'phase':'countdown','remaining':43,'message':'No FTP traffic or open sessions; USB returns after 60 seconds of inactivity'})+web.transfer_panel(queue,state),'busy':busy,'usb':'USB: '+('connected (writable)' if mode=='queue' else 'disconnected')+'\nImage: '+('ready' if mode=='queue' else 'mounted for Direct FTP')+'\nMode: '+('USB / queued transfers' if mode=='queue' else 'Direct FTP')+'\nVirtual capacity: 24 GiB\nQueued files: 3\nSD free: 36.2 GiB','activity':'Sync complete: 3 queued files processed.\nUSB connected (writable).','mode':mode,'ftp_configured':True,'lan_ip':ip,'ftp_active':True}
snap=demo()
web.live_snapshot=lambda:snap
def browse_demo(source,path):
  entries=([{"name":"Games","directory":True,"bytes":0},{"name":"Queued.adf","directory":False,"bytes":901120}] if not path else [{"name":"Space.adf","directory":False,"bytes":901120}]) if source=="incoming" else [{"name":"Disk.adf","directory":False,"bytes":901120}]
  return {"source":source,"path":path,"entries":entries,"truncated":False}
web.browse_directory=browse_demo
record={"state":"updated","installed_sha":"7bb0efd66a775baf6f0cd2147506b82f9c30d800","checked_at":"2026-12-21T19:11:00+00:00","message":"Update installed; storage and files were left untouched."}
service_state="inactive"
outage=False
web.update_units=lambda:{web.UPDATE_SERVICE:{"ActiveState":service_state,"Job":"0"},web.UPDATE_TIMER:{"UnitFileState":"enabled"}}
web.updater_lock_held=lambda:False
real_snapshot=web.update_snapshot
web.update_snapshot=lambda busy=None:real_snapshot(snap["busy"] if busy is None else busy)
real_read=Path.read_text
def read_text(self,*a,**kw):
  if str(self)=='/var/lib/amigabridge/update-status.json':
    return json.dumps(record)
  return real_read(self,*a,**kw)
class PreviewHandler(web.Handler):
    def valid_host(self): return True
    def do_GET(self):
      if outage and self.path=="/?view=updates": self.send_error(503,"Simulated dashboard restart");return
      super().do_GET()
    def do_POST(self): self.send_error(403,'Preview only; all mutations disabled')
with patch.object(Path,'read_text',read_text):
  server=web.ThreadingHTTPServer(('127.0.0.1',0),PreviewHandler)
  thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  url=f'http://127.0.0.1:{server.server_port}/'
  try:
    with sync_playwright() as p:
      chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable') or shutil.which('chromium')
      browser=p.chromium.launch(**({'executable_path':chrome} if chrome else {}),args=['--no-sandbox'])
      page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
      errors=[]
      page.on('pageerror', lambda e:errors.append(str(e)))
      page.goto(url)
      expect(page.locator("#browse-rows")).to_contain_text("Queued.adf")
      expect(page.locator("#browse-usb")).to_be_disabled()
      page.locator("#browse-rows button").click()
      expect(page.locator("#browse-rows")).to_contain_text("Space.adf")
      expect(page.locator("#browse-location")).to_have_text("Incoming SMB /Games")
      page.locator("#browse-up").click()
      expect(page.locator("#browse-rows")).to_contain_text("Queued.adf")
      page.screenshot(path=str(out/'AmigaBridge_Workbench.png'),full_page=True)
      assert page.locator('#lan-ip').inner_text()=='192.168.1.123'
      assert page.locator('#usb-status').inner_text().find('connected (writable)')>=0
      assert page.locator('[name=confirmed]').count()==1
      # The ordinary form still requires safe eject. The separate red button
      # submits exactly one action without the checkbox, using the same token.
      force_posts=[]
      def simulate_force(route):
        if route.request.method!="POST":
          route.continue_()
          return
        fields=urllib.parse.parse_qs(route.request.post_data or "")
        assert fields.get("action")==["force-publish"]
        assert fields.get("token")==[web.TOKEN]
        assert "confirmed" not in fields
        force_posts.append(fields)
        route.fulfill(status=303,headers={"Location":url},body="")
      page.route(url,simulate_force)
      assert not page.locator('[name=confirmed]').is_checked()
      page.locator('button[value=publish]').click()
      assert not force_posts
      page.locator('#force-publish').click()
      expect(page.locator('#force-publish')).to_be_visible(timeout=12000)
      assert len(force_posts)==1
      page.unroute(url,simulate_force)
      page.locator('[name=confirmed]').check()
      # Simulate the AJAX POST in the browser; the preview server still
      # refuses all mutating requests and never controls a real Pi.
      posted=[]
      navigation=[]
      page.on("framenavigated",lambda frame:navigation.append(frame.url))
      def simulate_update(route):
        global service_state,record
        if route.request.method!="POST":
          route.continue_()
          return
        fields=urllib.parse.parse_qs(route.request.post_data or "")
        assert fields.get("action")==["update"]
        assert fields.get("token")==[web.TOKEN]
        posted.append(fields)
        service_state="activating"
        record={**record,"state":"checking","message":"Checking GitHub for updates"}
        route.fulfill(status=202,content_type="application/json",body='{"accepted":true}')
      page.route(url,simulate_update)
      page.locator("#update-check").click()
      expect(page.locator("#update-phase")).to_have_text("Checking GitHub",timeout=12000)
      assert len(posted)==1
      assert page.locator("[name=confirmed]").is_checked()
      assert page.locator("#update-check").is_disabled()
      assert page.locator("#update-progress").is_visible()
      record={**record,"state":"restarting","message":"Restarting the management dashboard"}
      expect(page.locator("#update-phase")).to_have_text("Restarting dashboard",timeout=12000)
      outage=True
      expect(page.locator("#update-refresh")).to_contain_text("reconnecting automatically",timeout=12000)
      web.TOKEN="rotated-preview-csrf-token"
      record={**record,"state":"updated","installed_sha":"b"*40,"message":"Update complete"}
      service_state="inactive"
      outage=False
      expect(page.locator("#update-installed")).to_have_text("b"*40,timeout=12000)
      expect(page.locator("#update-phase")).to_have_text("Update installed")
      expect(page.locator("#update-check")).to_be_enabled(timeout=12000)
      assert page.locator("[name=confirmed]").is_checked()
      for field in page.locator('input[name="token"]').all():
        expect(field).to_have_value(web.TOKEN)
      assert not navigation,navigation
      page.unroute(url,simulate_update)
      # Browser-side multi-file drag and drop and file chooser. Only the route
      # is simulated; separate HTTP unit tests exercise the real queue writer.
      uploads=[]
      pending_uploads=[]
      def simulate_upload(route):
        assert route.request.method=="POST"
        headers=route.request.headers
        assert headers["x-amigabridge-token"]==web.TOKEN
        assert headers["content-type"]=="application/octet-stream"
        name=urllib.parse.unquote(headers["x-upload-name"])
        uploads.append(name)
        if name=="duplicate.adf":
          route.fulfill(status=409,content_type="application/json",body='{"error":"Already queued"}')
        elif name=="cancel-me.adf":
          # Leave the request pending so the actual browser XHR must abort it.
          pending_uploads.append(route)
        else:
          route.fulfill(status=201,content_type="application/json",body='{"queued":true}')
      page.route(url+"upload",simulate_upload)
      drag=page.evaluate_handle("""() => {
        const data = new DataTransfer();
        data.items.add(new File(['disk'], 'Space Game.adf'));
        data.items.add(new File(['archive'], 'Tools.lha'));
        return data;
      }""")
      page.locator("#drop-zone").dispatch_event("drop",{"dataTransfer":drag})
      expect(page.locator("#upload-status")).to_contain_text("2 of 2 files queued",timeout=12000)
      assert uploads==["Space Game.adf","Tools.lha"],uploads
      assert page.locator("#upload-results li.success").count()==2
      expect(page.locator("#upload-progress")).to_be_hidden()
      page.locator("#upload-files").set_input_files({"name":"duplicate.adf","mimeType":"application/octet-stream","buffer":b"test"})
      expect(page.locator("#upload-status")).to_contain_text("0 of 1 files queued",timeout=12000)
      expect(page.locator("#upload-results li.failure")).to_contain_text("Already queued")
      assert page.locator("[name=confirmed]").is_checked()
      assert not navigation,navigation
      expect(page.locator("#upload-cancel")).to_be_disabled()
      uploads.clear()
      with page.expect_request(lambda request: request.url==url+"upload" and request.headers.get("x-upload-name")=="cancel-me.adf",timeout=12000):
        page.locator("#upload-files").set_input_files([
          {"name":"queued-first.adf","mimeType":"application/octet-stream","buffer":b"done"},
          {"name":"cancel-me.adf","mimeType":"application/octet-stream","buffer":b"cancel"},
          {"name":"never-start.adf","mimeType":"application/octet-stream","buffer":b"do not send"}])
      expect(page.locator("#upload-cancel")).to_be_enabled()
      page.locator("#upload-cancel").click()
      expect(page.locator("#upload-status")).to_contain_text("Upload cancelled. 1 of 3 files confirmed queued; 1 not started.",timeout=12000)
      expect(page.locator("#upload-progress")).to_be_hidden()
      expect(page.locator("#upload-cancel")).to_be_disabled()
      expect(page.locator("#upload-choose")).to_be_enabled()
      expect(page.locator("#upload-results li.success")).to_contain_text("queued-first.adf")
      expect(page.locator("#upload-results li.waiting")).to_contain_text("Cancelled in browser")
      # No more requests should start even after the normal inter-file delay.
      page.wait_for_timeout(750)
      assert uploads==["queued-first.adf","cancel-me.adf"],uploads
      assert pending_uploads
      # Cancel during the delay after the first successful upload, rather
      # than during an active request. No second request should start.
      uploads.clear()
      page.evaluate("""() => {
        const observer = new MutationObserver(() => {
          if(document.querySelector('#upload-results li.success')) {
            observer.disconnect();
            document.querySelector('#upload-cancel').click();
          }
        });
        observer.observe(document.querySelector('#upload-results'), {subtree:true,childList:true,attributes:true});
      }""")
      page.locator("#upload-files").set_input_files([
          {"name":"before-delay.adf","mimeType":"application/octet-stream","buffer":b"done"},
          {"name":"skip-delay.adf","mimeType":"application/octet-stream","buffer":b"skip"}])
      expect(page.locator("#upload-status")).to_contain_text("Upload cancelled. 1 of 2 files confirmed queued; 1 not started.",timeout=12000)
      page.wait_for_timeout(750)
      assert uploads==["before-delay.adf"],uploads
      # A new upload after cancellation must work normally.
      page.locator("#upload-files").set_input_files({"name":"retry.adf","mimeType":"application/octet-stream","buffer":b"retry"})
      expect(page.locator("#upload-status")).to_contain_text("1 of 1 files queued",timeout=12000)
      assert uploads==["before-delay.adf","retry.adf"]
      assert page.locator("[name=confirmed]").is_checked()
      assert not navigation,navigation
      page.unroute(url+"upload",simulate_upload)
      snap=demo('direct',False,'192.168.1.144',{})
      expect(page.locator("#lan-ip")).to_have_text("192.168.1.144",timeout=12000)
      assert page.locator('[name=confirmed]').is_checked()
      assert page.locator('button[value=direct-end]').is_visible()
      assert not page.locator('button[value=direct-start]').is_visible()
      assert not page.locator('#force-publish').is_visible()
      assert not page.locator('#repair-form').is_visible()
      assert '43s' in page.locator('#transfer-content').inner_text()
      page.locator('a[href="#transfers"]').click()
      expect(page).to_have_url(re.compile(r'#transfers$'))
      page.set_viewport_size({'width':390,'height':844})
      page.keyboard.press('Control+Home')
      page.screenshot(path=str(out/'AmigaBridge_Workbench_mobile.png'),full_page=True)
      assert all((box := window.bounding_box()) is not None and box['x'] >= 0 and box['x'] + box['width'] <= 391 for window in page.locator('.window').all())
      snap=demo('queue',True,'192.168.1.145',{})
      expect(page.locator("#lan-ip")).to_have_text("192.168.1.145",timeout=12000)
      assert page.locator('button[value=publish]').is_disabled()
      assert page.locator('#force-publish').is_disabled()
      assert page.locator('button[value=update]').is_disabled()
      # Simulate the queued recovery marker appearing in a live status update.
      # Never run actual storage mutations in the preview server.
      failed={"phase":"failed","message":"FAT32 check failed. USB stays disconnected"}
      def recovery_demo(busy,phase):
        result=demo('queue',busy,'192.168.1.146',phase)
        result["usb"]=result["usb"].replace("connected (writable)","disconnected").replace("Image: ready","Image: incomplete; publish required")
        return {**result,"repair":{"required":True,"available":True}}
      snap=recovery_demo(False,failed)
      expect(page.locator("#repair-form")).to_be_visible(timeout=12000)
      expect(page.locator("#repair-backup")).to_be_enabled()
      expect(page.locator("#repair-no-backup")).to_be_disabled()
      page.locator("#usb").screenshot(path=str(out/'AmigaBridge_FAT32_recovery.png'))
      repairs=[]
      def simulate_repair(route):
        global snap
        if route.request.method!="POST":
          route.continue_()
          return
        fields=urllib.parse.parse_qs(route.request.post_data or "")
        assert fields.get("token")==[web.TOKEN]
        assert fields.get("repair_confirmed")==["yes"]
        action=fields.get("action")
        assert action in (["repair"],["repair-skip-backup"])
        if action==["repair-skip-backup"]:
          assert fields.get("skip_backup_confirmed")==["yes"]
        repairs.append(action[0])
        snap=recovery_demo(True,{"phase":"backing-up" if action==["repair"] else "repairing","message":"Working offline"})
        route.fulfill(status=303,headers={"Location":url},body="")
      page.route(url,simulate_repair)
      page.locator("#repair-backup").click()
      assert not repairs
      page.locator("#repair-confirmed").check()
      # With the risk acknowledgement set, the backup-first button still
      # submits the backup-first action.
      page.locator("#skip-backup-confirmed").check()
      expect(page.locator("#repair-no-backup")).to_be_enabled()
      page.locator("#repair-backup").click()
      expect(page.locator("#repair-backup")).to_be_disabled(timeout=12000)
      expect(page.locator("#transfer-content")).to_contain_text("Backing up image")
      assert repairs==["repair"]
      snap=recovery_demo(False,failed)
      expect(page.locator("#repair-backup")).to_be_enabled(timeout=12000)
      expect(page.locator("#repair-no-backup")).to_be_disabled()
      page.locator("#repair-confirmed").check()
      page.locator("#skip-backup-confirmed").check()
      page.locator("#repair-no-backup").click()
      expect(page.locator("#repair-backup")).to_be_disabled(timeout=12000)
      expect(page.locator("#transfer-content")).to_contain_text("Repairing FAT32")
      assert repairs==["repair","repair-skip-backup"]
      snap=demo('queue',False,'192.168.1.147',state)
      expect(page.locator("#repair-form")).to_be_hidden(timeout=12000)
      page.unroute(url,simulate_repair)
      snap={**demo("direct",False,"192.168.1.147",{}),"browse_usb":True,"smb_usb":True}
      expect(page.locator("#browse-usb")).to_be_enabled(timeout=12000)
      expect(page.locator("#browse-smb-usb")).to_be_visible()
      page.locator("#browse-usb").click()
      expect(page.locator("#browse-rows")).to_contain_text("Disk.adf")
      snap=demo("queue",False,"192.168.1.147",{})
      expect(page.locator("#browse-usb")).to_be_disabled(timeout=12000)
      expect(page.locator("#browse-rows")).to_be_empty()
      expect(page.locator("#browse-smb-usb")).to_be_hidden()
      assert not errors,errors
      print('Browser checks passed: original render, current IP, IP refresh, status polling, retained confirmation, mode switches, auto return countdown, anchors, mobile overflow, busy controls, in-place update submission, independent phase refresh, restart recovery, CSRF token renewal, multi-file drop, file selection, upload failure, active and inter-file upload cancellation, upload retry, one-click forced sync, normal checkbox validation, backup-first and explicitly acknowledged no-backup repair, no JS errors.')
      browser.close()
  finally:
    server.shutdown();server.server_close()
