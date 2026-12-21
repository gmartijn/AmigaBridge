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
import re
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
web.subprocess=SimpleNamespace(run=lambda *a,**kw:subprocess.CompletedProcess(a,0),TimeoutExpired=subprocess.TimeoutExpired)
real_read=Path.read_text
def read_text(self,*a,**kw):
  if str(self)=='/var/lib/amigabridge/update-status.json':
    return '{"installed_sha":"7bb0efd66a775baf6f0cd2147506b82f9c30d800","checked_at":"2026-12-21T19:11:00+00:00","message":"Update installed; storage and files were left untouched."}'
  return real_read(self,*a,**kw)
class PreviewHandler(web.Handler):
    def valid_host(self): return True
    def do_POST(self): self.send_error(403,'Preview only; all mutations disabled')
with patch.object(Path,'read_text',read_text):
  server=web.ThreadingHTTPServer(('127.0.0.1',0),PreviewHandler)
  thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  url=f'http://127.0.0.1:{server.server_port}/'
  try:
    with sync_playwright() as p:
      chrome=shutil.which('google-chrome') or shutil.which('google-chrome-stable')
      browser=p.chromium.launch(**({'executable_path':chrome} if chrome else {}),args=['--no-sandbox'])
      page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
      errors=[]
      page.on('pageerror', lambda e:errors.append(str(e)))
      page.goto(url)
      page.screenshot(path=str(out/'AmigaBridge_Workbench.png'),full_page=True)
      assert page.locator('#lan-ip').inner_text()=='192.168.1.123'
      assert page.locator('#usb-status').inner_text().find('connected (writable)')>=0
      assert page.locator('[name=confirmed]').count()==1
      page.locator('[name=confirmed]').check()
      snap=demo('direct',False,'192.168.1.144',{})
      expect(page.locator("#lan-ip")).to_have_text("192.168.1.144",timeout=12000)
      assert page.locator('[name=confirmed]').is_checked()
      assert page.locator('button[value=direct-end]').is_visible()
      assert not page.locator('button[value=direct-start]').is_visible()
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
      assert page.locator('button[value=update]').is_disabled()
      assert not errors,errors
      print('Browser checks passed: original render, current IP, IP refresh, status polling, retained confirmation, mode switches, auto return countdown, anchors, mobile overflow, busy controls, no JS errors.')
      browser.close()
  finally:
    server.shutdown();server.server_close()
