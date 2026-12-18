import os
from datetime import datetime, timedelta
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
import uvicorn
import httpx
from playwright.sync_api import sync_playwright, expect
from backend.app import create_app
from backend.config import Settings


class SurprisesBrowserTests(unittest.TestCase):
    def test_schedule_cancel_and_shared_inbox(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); url=f'http://127.0.0.1:{sock.getsockname()[1]}'
            app=create_app(Settings(Path(tmp)/'db.sqlite3','a'*43,'d'*43))
            server=uvicorn.Server(uvicorn.Config(app,log_level='error',lifespan='on',ws='none'))
            worker=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);worker.start()
            try:
                deadline=time.monotonic()+10
                while not server.started and worker.is_alive() and time.monotonic()<deadline: time.sleep(.02)
                self.assertTrue(server.started)
                with sync_playwright() as p:
                    options={'headless':True}
                    if os.getenv('STUDIO_CHROMIUM_PATH'):options['executable_path']=os.environ['STUDIO_CHROMIUM_PATH']
                    browser=p.chromium.launch(**options)
                    try:
                        page=browser.new_page(viewport={'width':1280,'height':900})
                        errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
                        page.goto(url+'/studio/surprises.html');page.locator('#token').fill('d'*43);page.get_by_role('button',name='Connect',exact=True).click()
                        expect(page.locator('#status')).to_contain_text('Administrative token required');expect(page.locator('#workspace')).to_be_hidden()
                        page.locator('#token').fill('a'*43);page.get_by_role('button',name='Connect',exact=True).click()
                        expect(page.locator('#workspace')).to_be_visible();expect(page.locator('#token')).to_have_value('')
                        expect(page.locator('#delivery')).to_contain_text('no delivery receipt')
                        page.locator('#publish-at').fill((datetime.now()+timedelta(minutes=10)).strftime('%Y-%m-%dT%H:%M'))
                        page.locator('#schedule').click();expect(page.locator('#schedules')).to_contain_text('pending')
                        page.get_by_role('button',name='Cancel',exact=True).click();expect(page.locator('#schedules')).to_contain_text('cancelled')
                        page.locator('#duration').select_option('60')
                        page.locator('#note').fill('Miss you')
                        page.locator('#send-now').click()
                        expect(page.locator('#expires')).to_contain_text('Returns')
                        page.locator('#finish').click()
                        expect(page.locator('#finish')).to_be_hidden()
                        page.locator('#rewards input').first.check()
                        page.locator('#save-game').click()
                        expect(page.locator('#game-help')).to_contain_text('Active')
                        page.locator('#disable-game').click()
                        expect(page.locator('#game-help')).to_have_text('Off')
                        d={'Authorization':'Bearer '+'d'*43}
                        with httpx.Client(base_url=url,headers=d,trust_env=False) as device:
                            state=device.get('/api/v2/active').json();self.assertEqual(device.post('/api/v1/delivery',json={'revision':state['revision'],'published_at':state['published_at'],'status':'verified'}).status_code,204)
                            self.assertEqual(device.post('/api/v1/boops',json={'event_id':'1'*32}).status_code,204)
                        page.locator('#refresh').click();expect(page.locator('#delivery')).to_contain_text('verified');expect(page.locator('#boop-notice')).to_have_text('Svinka sent you a boop!')
                        page.on('dialog',lambda dialog:dialog.accept());page.locator('#clear').click();expect(page.locator('#boops')).to_contain_text('No shared boops yet')
                        page.set_viewport_size({'width':375,'height':800});self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                        page.locator('#logout').click();expect(page.locator('#workspace')).to_be_hidden();expect(page.locator('#boops')).to_be_empty()
                        self.assertEqual(errors,[])
                    finally:browser.close()
            finally:server.should_exit=True;worker.join(10)
