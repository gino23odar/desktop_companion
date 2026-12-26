import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from companion.desktop.settings import SettingsStore, SettingsError, Settings
from companion.desktop.instance import InstanceLock
from companion.desktop import startup
from companion.desktop.worker import Worker, InterruptibleClient, StopRequested, Status

TOKEN='a'*43
OTHER='b'*43
URL='http://127.0.0.1:8000'

class Vault:
    def __init__(self): self.data={}
    def get(self,key): return self.data.get(key)
    def put(self,key,token): self.data[key]=token
    def delete(self,key): self.data.pop(key,None)

class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name); self.vault=Vault(); self.store=SettingsStore(self.path,self.vault)
    def save(self,token=TOKEN,url=URL,mode='auto',selector=''):
        return self.store.save(url,mode,selector,token)[0]
    def test_first_save_and_no_plaintext(self):
        self.assertIsNone(self.store.load()); s=self.save()
        self.assertEqual(self.store.load(),s)
        self.assertNotIn(TOKEN,self.store.path.read_text())
        self.assertEqual(self.store.remote(s).token,TOKEN)
        self.assertNotIn(TOKEN,repr(self.store.remote(s)))
    def test_same_origin_keep_credential(self):
        s=self.save(); t=self.save('',URL+'/', 'port','COM5')
        self.assertEqual(s.credential_id,t.credential_id)
        self.assertEqual(t.options(),{'explicit':'COM5','usb_serial':None})
    def test_origin_change_requires_new_token(self):
        s=self.save()
        with self.assertRaises(SettingsError): self.save('', 'https://example.org')
        self.assertEqual(self.store.load(),s)
    def test_rotation_isolates_cache_and_removes_old(self):
        s=self.save(); path=self.store.remote(s).cache_path; path.write_text('old')
        t=self.save(OTHER)
        self.assertNotIn(s.credential_id,self.vault.data); self.assertFalse(path.exists())
        self.assertNotEqual(self.store.remote(t).cache_path,path)
    def test_reject_invalid_inputs(self):
        for token,url,mode,sel in [('short',URL,'auto',''),(TOKEN,'http://example.org','auto',''),(TOKEN,URL,'bad',''),(TOKEN,URL,'port',''),(TOKEN,URL,'auto','COM5')]:
            with self.subTest(url=url,mode=mode):
                with self.assertRaises(SettingsError): self.save(token,url,mode,sel)
        self.assertFalse(self.store.path.exists()); self.assertFalse(self.vault.data)
    def test_write_failure_rolls_back_new_credential(self):
        s=self.save()
        with patch.object(self.store,'_write',side_effect=OSError):
            with self.assertRaises(SettingsError): self.save(OTHER)
        self.assertEqual(self.store.load(),s); self.assertEqual(self.vault.data,{s.credential_id:TOKEN})
    def test_missing_credential(self):
        s=self.save(); self.vault.data.clear()
        with self.assertRaises(SettingsError): self.store.remote(s)
    def test_forget(self):
        s=self.save(); path=self.store.remote(s).cache_path; path.write_text('x')
        self.store.forget(); self.assertFalse(path.exists()); self.assertFalse(self.vault.data); self.assertIsNone(self.store.load())
    def test_corrupt_config(self):
        self.store.path.write_text('{')
        with self.assertRaises(SettingsError): self.store.load()
    def test_remote_boops_are_opt_in_on_upgrade_and_new_connection(self):
        saved = self.save()
        old = dict(saved.json(), schema=2)
        del old['receive_boops']
        self.assertFalse(Settings.parse(old).receive_boops)
        self.assertNotIn('receive_boops', saved.options())
        self.store.save(URL, 'auto', '', '', receive_boops=True)
        self.assertTrue(self.store.load().options()['receive_boops'])
        self.save(token=OTHER, url='https://new.example.org')
        self.assertFalse(self.store.load().receive_boops)

    def test_strict_schema(self):
        s=self.save(); obj=s.json(); obj['token']=TOKEN
        with self.assertRaises(SettingsError): Settings.parse(obj)
    def test_schema1_migrates_with_sharing_disabled(self):
        saved=self.save(); old={'schema':1,'url':saved.url,'mode':saved.mode,'selector':saved.selector,'credential_id':saved.credential_id}
        self.store.path.write_text(json.dumps(old)); restored=self.store.load()
        self.assertFalse(restored.share_delivery); self.assertFalse(restored.share_boops)
        self.assertEqual(restored.json()['schema'],3)
    def test_sharing_preferences_are_explicit(self):
        saved,_=self.store.save(URL,'auto','',TOKEN,share_delivery=True,share_boops=True)
        self.assertTrue(self.store.load().share_delivery);self.assertTrue(self.store.load().share_boops)
        self.assertTrue(saved.options()['share_delivery']);self.assertTrue(saved.options()['share_boops'])
        saved,_=self.store.save(URL,'auto','','',share_delivery=False,share_boops=False)
        self.assertFalse(saved.share_delivery); self.assertFalse(saved.share_boops)
        self.assertNotIn('share_boops',saved.options())
    def test_serial_selection(self):
        s=self.save(mode='serial',selector='CP210X-123')
        self.assertEqual(s.options(),{'explicit':None,'usb_serial':'CP210X-123'})

class InstanceTests(unittest.TestCase):
    def test_lock_and_reacquire(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=InstanceLock(tmp),InstanceLock(tmp)
            try:
                self.assertTrue(a.acquire()); self.assertFalse(b.acquire()); a.close(); self.assertTrue(b.acquire())
            finally: a.close(); b.close()

class StartupTests(unittest.TestCase):
    def test_source_cannot_enable(self):
        with patch.object(startup,'supported',return_value=False):
            with self.assertRaises(RuntimeError): startup.set_enabled(True)
    def test_linux_enable_disable(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(startup,'supported',return_value=True), patch.object(startup.sys,'platform','linux'), patch.object(startup,'command',return_value=['/a path/SvinkaCompanion','--autostart']), patch.dict('os.environ',{'XDG_CONFIG_HOME':tmp}):
            self.assertFalse(startup.enabled()); startup.set_enabled(True); self.assertTrue(startup.enabled())
            self.assertIn('Exec="/a path/SvinkaCompanion" "--autostart"',startup.xdg_file().read_text())
            startup.set_enabled(False); self.assertFalse(startup.enabled())
    def test_reject_invalid_desktop_path(self):
        for x in ('/bad\npath','/bad%path'):
            with self.assertRaises(ValueError): startup.desktop_quote(x)

class Client:
    identity={'artwork':1}
    def __init__(self): self.calls=[]
    def request(self,*a,**kw): self.calls.append(a); return 'reply'
    def poll(self,*a,**kw): self.calls.append(('poll',))
    def close(self): self.calls.append(('close',))

class WorkerTests(unittest.TestCase):
    def test_cancel_between_commands(self):
        e=threading.Event(); c=Client(); w=InterruptibleClient(c,e)
        self.assertEqual(w.request('art_begin'),'reply'); e.set()
        with self.assertRaises(StopRequested): w.request('art_chunk')
        w.close(); self.assertEqual(c.calls,[('art_begin',),('close',)])
    def test_worker_reports_and_stops(self):
        from companion.remote import RemoteSettings
        with tempfile.TemporaryDirectory() as tmp:
            entered=threading.Event(); closed=threading.Event()
            class Remote:
                state='Connected'
                def __init__(self,s): pass
            class Sync:
                desired={'revision':12,'artwork':None}; dirty=False
                def __init__(self,*a,**k): self.client=Client()
                def step(self): entered.set()
                def close(self): closed.set()
            w=Worker(RemoteSettings(URL,TOKEN,Path(tmp)/'cache'),{},remote_factory=Remote,sync_factory=Sync)
            w.start()
            try:
                self.assertTrue(entered.wait(2))
                end=time.monotonic()+2
                while w.status.phase!='Running' and time.monotonic()<end: time.sleep(.01)
                self.assertEqual(w.status.delivery,'Verified at last readback'); self.assertEqual(w.status.revision,12)
            finally: w.request_stop(); w.thread.join(3)
            self.assertFalse(w.alive()); self.assertTrue(closed.is_set()); self.assertEqual(w.status,Status('Paused'))
    def test_worker_error_safe(self):
        from companion.remote import RemoteSettings
        with tempfile.TemporaryDirectory() as tmp:
            def broken(*a): raise RuntimeError(TOKEN)
            w=Worker(RemoteSettings(URL,TOKEN,Path(tmp)/'cache'),{},remote_factory=broken)
            with self.assertLogs('companion.desktop.worker',level='ERROR') as log:
                w.start(); w.thread.join(3)
            self.assertNotIn(TOKEN,str(log.output)); self.assertIn('Error',w.status.phase)

if __name__=='__main__': unittest.main()
