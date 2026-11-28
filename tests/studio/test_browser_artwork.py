"""Browser artwork workflow; requires Playwright Chromium."""
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright, expect
from backend.app import create_app
from backend.config import Settings

class ArtworkBrowserTests(unittest.TestCase):
    def test_import_save_publish_and_return_to_primitive(self):
        with tempfile.TemporaryDirectory() as t, socket.socket() as sock:
            sock.bind(('127.0.0.1',0));url=f'http://127.0.0.1:{sock.getsockname()[1]}'
            server=uvicorn.Server(uvicorn.Config(create_app(Settings(Path(t)/'db.sqlite3','a'*43,'d'*43)),log_level='error',lifespan='on',ws='none'))
            worker=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);worker.start()
            try:
                deadline=time.monotonic()+10
                while not server.started and worker.is_alive() and time.monotonic()<deadline:time.sleep(.02)
                self.assertTrue(server.started)
                with sync_playwright() as p:
                    opts={'headless':True}
                    if os.getenv('STUDIO_CHROMIUM_PATH'):opts['executable_path']=os.environ['STUDIO_CHROMIUM_PATH']
                    browser=p.chromium.launch(**opts)
                    try:
                        page=browser.new_page(viewport={'width':390,'height':844},reduced_motion='reduce');page.set_default_timeout(5000)
                        errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
                        page.goto(url+'/studio/artwork.html');page.locator('#art-token').fill('d'*43);page.get_by_role('button',name='Connect',exact=True).click();expect(page.locator('#art-status')).to_contain_text('Administrative token required')
                        page.locator('#art-token').fill('a'*43);page.get_by_role('button',name='Connect',exact=True).click();expect(page.locator('#art-workspace')).to_be_visible()
                        page.locator('#art-image').set_input_files('examples/artwork/frame_1.png');expect(page.locator('#art-frames')).to_contain_text('Frame 1');page.locator('#art-new').click()
                        page.locator('#art-import').set_input_files('examples/artwork/sleepy_stars.svp');expect(page.locator('#art-frames')).to_contain_text('Frame 3')
                        page.locator('#art-id').fill('sleepy_stars');expect(page.locator('#art-publish')).to_be_disabled();page.locator('#art-save').click();expect(page.locator('#art-status')).to_contain_text('Saved sleepy_stars');expect(page.locator('#art-revision')).to_have_text('Revision 1')
                        page.locator('#art-publish').click();expect(page.locator('#art-active')).to_have_text('sleepy_stars');expect(page.locator('#art-revision')).to_have_text('Revision 2');expect(page.locator('#art-delete')).to_be_disabled()
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'));self.assertEqual(page.evaluate('localStorage.length + sessionStorage.length'),0)
                        page.goto(url+'/studio/');page.locator('#token').fill('a'*43);page.get_by_role('button',name='Connect',exact=True).click();expect(page.locator('#published-id')).to_have_text('sleepy_stars (artwork)');page.locator('#publish').click();expect(page.locator('#published-id')).to_have_text('idle');expect(page.locator('#revision')).to_have_text('Rev 3')
                        self.assertEqual(errors,[])
                    finally:browser.close()
            finally:server.should_exit=True;worker.join(10);self.assertFalse(worker.is_alive())
