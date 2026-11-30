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
