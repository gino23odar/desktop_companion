"""Optional real Tk integration test, using a fake vault/worker (no real credentials)."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

@unittest.skipUnless(os.environ.get('SVINKA_GUI_TEST')=='1','Opt in with a graphical display or Xvfb')
class GuiTests(unittest.TestCase):
    def test_settings_and_worker_controls(self):
        import tkinter as tk
        from companion.desktop.app import App
        from companion.desktop.worker import Status
        from test_desktop import Vault, TOKEN
        class FakeWorker:
            def __init__(self,settings,options):
                import threading
                self.stop=threading.Event(); self.status=Status('Running','Connected','Connected',4,'Verified at last readback')
                self.active=False; self.settings=settings
            def start(self): self.active=True
            def alive(self): return self.active
            def request_stop(self): self.stop.set(); self.active=False
        with tempfile.TemporaryDirectory() as tmp, patch('companion.desktop.app.NativeVault',return_value=Vault()), patch('companion.desktop.app.Worker',FakeWorker), patch.object(App,'start_tray'):
            root=tk.Tk(); root.withdraw()
            try:
                app=App(root,Path(tmp)); app.token.set(TOKEN); app.save()
                self.assertEqual(app.token.get(),''); self.assertTrue((Path(tmp)/'settings.json').exists())
                app.start_sync(); self.assertTrue(app.running()); self.assertEqual(app.worker.settings.token,TOKEN)
                app.pause(); self.assertFalse(app.running()); app.quit(); app.refresh()
            finally:
                try: root.destroy()
                except tk.TclError: pass

    def test_pairing_starts_sync_without_sharing(self):
        import tkinter as tk
        import time
        from companion.desktop.app import App
        from test_desktop import Vault
        vault = Vault()
        token = 'sv1_' + 'a' * 32 + '_' + 'b' * 64
        with tempfile.TemporaryDirectory() as tmp, patch('companion.desktop.app.NativeVault', return_value=vault), \
                patch.object(App, 'start_tray'), patch.object(App, 'start_sync') as start, \
                patch('companion.desktop.app.messagebox.askyesno') as confirm, \
                patch('companion.desktop.app.redeem', return_value=token) as redeem:
            root = tk.Tk()
            root.withdraw()
            try:
                app = App(root, Path(tmp))
                app.invite.set('SVINKA1 https://buddy.example.org ' + 'a'*32)
                confirm.return_value = False
                app.pair()
                redeem.assert_not_called()
                confirm.return_value = True
                app.pair()
                deadline = time.monotonic() + 3
                while app.pairing and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.01)
                self.assertEqual(app.invite.get(), '')
                start.assert_called_once()
                self.assertEqual(app.tabs.select(), str(app.home))
                self.assertEqual(app.settings.url, 'https://buddy.example.org')
                self.assertFalse(app.settings.share_boops or app.settings.share_delivery or app.settings.receive_boops)
                self.assertEqual(app.store.remote(app.settings).token, token)
                self.assertNotIn(token, app.store.path.read_text())
            finally:
                root.destroy()

    def test_view_shared_memory_without_usb(self):
        import time
        import tkinter as tk
        from companion.desktop.gallery import Gallery
        with patch('companion.desktop.gallery.ArtworkRemote') as remote:
            remote.return_value.memories.return_value = ['trip']
            remote.return_value.memory.return_value = bytes(range(256)) * 18 + bytes(192)
            root = tk.Tk()
            root.withdraw()
            try:
                album = Gallery(root)
                album.open(None)
                deadline = time.monotonic() + 3
                while not album.image and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.01)
                self.assertEqual(album.picker.get(), 'trip')
                self.assertEqual((album.image.width(), album.image.height()), (320, 240))
                album.close()
                self.assertIsNone(album.image)
                self.assertIsNone(album.remote)
            finally:
                root.destroy()
