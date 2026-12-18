"""Real Chromium editor, GIF decoder, server and companion codec."""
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
from companion.artwork import inspect_pack


def color_gif(frames=2):
    # Tiny alternating red/blue images with 300 ms delay and a two-entry global palette.
    header = bytes.fromhex('47494638396101000100800000ff00000000ff')
    descriptor = bytes.fromhex('21f904001e0000002c0000000001000100000202')
    body = b''.join(descriptor + bytes([0x4c if i % 2 else 0x44, 1, 0]) for i in range(frames))
    return {'name': 'colors.gif', 'mimeType': 'image/gif', 'buffer': header + body + b';'}


class DesignerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        sock = socket.socket()
        cls.addClassCleanup(sock.close)
        sock.bind(('127.0.0.1', 0))
        cls.url = f'http://127.0.0.1:{sock.getsockname()[1]}/studio/artwork.html'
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
        self.page = self.browser.new_page(reduced_motion='reduce', viewport={'width': 1366, 'height': 900})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on('pageerror', lambda err: self.errors.append(str(err)))
        self.page.on('console', lambda msg: self.errors.append(msg.text) if 'Content Security Policy' in msg.text else None)
        self.page.on('dialog', lambda dialog: dialog.accept())
        self.page.set_default_timeout(5000)
        self.page.goto(self.url)
        self.loc = self.page.locator
        expect(self.loc('#art-frames button')).to_have_count(5)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def export(self):
        with self.page.expect_download() as result:
            self.loc('#art-export').click()
        data = result.value.path().read_bytes()
        inspect_pack(data)
        return data

    def test_edit_stamp_and_history(self):
        self.loc('#art-new').click()
        self.loc('#art-canvas').click(position={'x': 12, 'y': 14})
        self.loc('#duplicate').click()
        self.loc('[data-tool=fill]').click()
        self.loc('#art-canvas').click()
        self.loc('#left').click()
        data = self.export()
        self.assertEqual(data[4:6], bytes([2, 0]))
        self.assertEqual(data[8:4808].count(233), 4800)
        self.assertEqual(data[4808:9608].count(233), 1)
        self.loc('#undo').click()
        self.assertEqual(self.export()[8:4808].count(233), 1)
        self.loc('#redo').click()
        self.assertEqual(self.export(), data)
        self.loc('#art-new').click()
        self.loc('#duplicate').click()
        self.loc('#all-frames').check()
        self.loc('#caption').fill('Sweet dreams')
        self.loc('#stamp').click()
        data = self.export()
        frame = data[8:4808]
        self.assertEqual(frame, data[4808:9608])
        self.assertTrue(any(frame))
        self.assertFalse(any(frame[-160:]))
        for row in range(60):
            self.assertEqual(frame[row*80+78:row*80+80], b'\0\0')
        self.loc('#caption').fill('W' * 48)
        self.loc('#stamp').click()
        expect(self.loc('#art-status')).to_contain_text('too wide')
        self.assertEqual(self.export(), data)

    def test_gif_import_and_rejection_preserve_draft(self):
        self.loc('#art-gif').set_input_files(color_gif())
        expect(self.loc('#art-status')).to_contain_text('GIF imported')
        expect(self.loc('#art-duration')).to_have_value('300')
        data = self.export()
        self.assertEqual(data[4:6], bytes([2, 0]))
        self.assertEqual(data[8+40], 224)
        self.assertEqual(data[4808+40], 3)
        self.loc('#art-gif').set_input_files(color_gif(12))
        expect(self.loc('#art-frames button')).to_have_count(8)
        expect(self.loc('#art-duration')).to_have_value('450')
        expect(self.loc('#duplicate')).to_be_disabled()
        first = self.export()
        self.loc('#art-gif').set_input_files(color_gif(121))
        expect(self.loc('#art-status')).to_contain_text('Shorten or resize')
        self.assertEqual(first, self.export())

    def test_sample_collection_and_publication_guards(self):
        expect(self.loc('#art-save')).to_be_disabled()
        self.loc('#art-preview-boop').click()
        expect(self.loc('#playing')).to_have_text('Boop')
        self.loc('#art-token').fill('a'*43)
        self.loc('#art-login button').click()
        expect(self.loc('#art-logout')).to_be_visible()
        self.loc('#art-id').fill('nap')
        self.loc('#group').fill('night')
        self.loc('#art-save').click()
        expect(self.loc('#art-status')).to_contain_text('Saved night__nap')
        self.loc('#filter').select_option('night')
        expect(self.loc('#art-list button')).to_have_text('night__nap')
        self.loc('#art-frames button').last.click()
        expect(self.loc('#left')).to_be_disabled()
        self.loc('#duplicate').click()
        expect(self.loc('#art-publish')).to_be_disabled()
        expect(self.loc('#art-save')).to_be_disabled()
        self.loc('#undo').click()
        expect(self.loc('#art-publish')).to_be_enabled()
        self.loc('#art-publish').click()
        expect(self.loc('#art-active')).to_have_text('night__nap')
        self.loc('#art-new').click()
        self.loc('#art-list button').click()
        expect(self.loc('#group')).to_have_value('night')
        expect(self.loc('#art-id')).to_have_value('nap')
        expect(self.loc('#art-delete')).to_be_disabled()
        for width in (320, 390, 768, 1024, 1440):
            self.page.set_viewport_size({'width': width, 'height': 850})
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        self.loc('#art-logout').click()
        expect(self.loc('#art-list button')).to_have_count(0)
        self.assertEqual(self.page.evaluate('localStorage.length + sessionStorage.length'), 0)
