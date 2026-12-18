"""Live Chromium tests for Memory."""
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


class MemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        sock = socket.socket()
        cls.addClassCleanup(sock.close)
        sock.bind(('127.0.0.1', 0))
        cls.url = f'http://127.0.0.1:{sock.getsockname()[1]}/studio/memories.html'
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

    def test_share_publish_boop_unshare_and_disconnect(self):
        self.loc('#token').fill('a'*43)
        self.loc('#login button').click()
        expect(self.loc('#empty')).to_be_visible()
        image = self.page.screenshot()
        self.loc('#photo').set_input_files({'name': 'trip.png', 'mimeType': 'image/png', 'buffer': image})
        expect(self.loc('#share')).to_be_enabled()
        self.loc('#caption').fill('Our trip')
        self.loc('#name').fill('trip')
        with self.page.expect_request('**/api/v1/memories') as request:
            self.loc('#share').click()
        self.assertEqual(set(request.value.post_data_json), {'id','pack'})
        self.assertEqual(len(request.value.post_data_json['pack']), 6416)
        expect(self.loc('#album')).to_be_visible()
        expect(self.loc('#items')).to_have_value('trip')
        self.loc('#publish').click()
        expect(self.loc('#status')).to_contain_text('Published trip')
        self.loc('#boop').click()
        expect(self.loc('#status')).to_contain_text('15 seconds')
        self.loc('#unshare').click()
        expect(self.loc('#empty')).to_be_visible()
        self.assertFalse(self.page.evaluate('document.body.scrollWidth > innerWidth'))
        self.loc('#logout').click()
        expect(self.loc('#workspace')).to_be_hidden()
        expect(self.loc('#photo')).to_have_value('')
