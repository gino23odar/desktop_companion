"""Live Chromium tests for Phone."""
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest

from playwright.sync_api import sync_playwright, expect
import uvicorn

from backend.app import create_app
from backend.config import Settings


class PhoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        sock = socket.socket()
        cls.addClassCleanup(sock.close)
        sock.bind(('127.0.0.1', 0))
        cls.url = f'http://127.0.0.1:{sock.getsockname()[1]}/studio/phone/'
        settings = Settings(Path(cls.temp.name) / 'art.db', 'a'*43, 'd'*43)
        server = uvicorn.Server(uvicorn.Config(create_app(settings), log_level='error', ws='none'))
        worker = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 10)
        cls.addClassCleanup(setattr, server, 'should_exit', True)
        deadline = time.monotonic() + 10
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(.02)
        if not server.started:
            raise RuntimeError('Studio server did not start')
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(headless=True, executable_path=os.getenv('STUDIO_CHROMIUM_PATH'))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(reduced_motion='reduce', viewport={'width': 360, 'height': 900})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on('pageerror', lambda err: self.errors.append(str(err)))
        self.page.on('console', lambda msg: self.errors.append(msg.text) if 'Content Security Policy' in msg.text else None)
        self.page.on('dialog', lambda dialog: dialog.accept())
        self.page.set_default_timeout(5000)
        self.page.goto(self.url)
        self.loc = self.page.locator

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_auth_favorites_delivery_and_installation(self):
        self.loc('#token').fill('d'*43)
        self.loc('#login button').click()
        expect(self.loc('#status')).to_contain_text('Administrative token required')
        self.loc('#token').fill('a'*43)
        self.loc('#login button').click()
        expect(self.loc('#dashboard')).to_be_visible()
        self.assertFalse(self.page.evaluate('document.body.scrollWidth > innerWidth'))
        self.loc('#star').click()
        self.loc('#favorites button').first.click()
        expect(self.loc('#status')).to_contain_text('Published')
        expect(self.loc('#receipt')).to_contain_text('No receipt')
        self.assertNotIn('a'*43, self.page.evaluate('JSON.stringify(localStorage)'))
        self.page.wait_for_function('navigator.serviceWorker.ready.then(r => !!r.active)', timeout=8000)
        urls = self.page.evaluate("""async () => (await (await caches.open('svinka-phone-v1')).keys()).map(r => r.url)""")
        self.assertTrue(urls)
        self.assertFalse(any('/api/' in url for url in urls))
        self.loc('#logout').click()
        expect(self.loc('#current')).to_be_empty()
        self.page.reload()
        expect(self.loc('#login')).to_be_visible()
        self.loc('#token').fill('a'*43)
        self.loc('#login button').click()
        expect(self.loc('#favorites button')).to_have_count(1)
        self.loc('#when').select_option('later')
        self.loc('#time').fill('2001-01-01T00:00')
        self.loc('#submit').click()
        expect(self.loc('#status')).to_contain_text('future')
        self.loc('#time').fill(time.strftime('%Y-%m-%dT%H:%M',time.localtime(time.time()+86400)))
        self.loc('#submit').click()
        expect(self.loc('#status')).to_contain_text('Scheduled')
        if self.loc('#note').is_visible():
            self.loc('#when').select_option('now')
            self.loc('#note').fill('Miss you')
            self.loc('#submit').click()
            expect(self.loc('#status')).to_contain_text('Published')
            expect(self.loc('#note')).to_have_value('')
            expect(self.loc('#message')).to_have_text('Miss you')
        # Allow the post-send receipt and inbox refresh to finish before a new touch.
        expect(self.loc('#submit')).to_be_enabled()
        posted = self.page.request.post(self.url.split('/studio/')[0] + '/api/v1/boops',
                                        headers={'Authorization': 'Bearer ' + 'd'*43},
                                        data={'event_id': 'f'*32})
        self.assertEqual(posted.status, 204)
        self.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(self.loc('#status')).to_contain_text('sent a boop')
        self.loc('#logout').click()
        expect(self.loc('#message')).to_be_empty()
