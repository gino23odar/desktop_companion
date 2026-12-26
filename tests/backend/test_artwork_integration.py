"""Live API -> companion v2 -> real serial client -> simulated ESP32."""
import base64
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
import httpx
import uvicorn
from backend.app import create_app
from backend.config import Settings
from companion.artwork import inspect_pack, encode_pack
from companion.remote import ArtworkRemote, RemoteSettings
from companion.serial_client import SerialClient
from companion.sync import ArtworkSynchronizer
from companion.sync_cache import ArtworkCache
from test_sync_integration import SimulatedPort

class ArtworkPort(SimulatedPort):
    def __init__(self):
        super().__init__();self.raw=None;self.stage=bytearray();self.commits=0;self.boops=0
    def write(self,data):
        req=json.loads(data);cmd=req['type']
        if cmd=='hello': reply={'type':'hello','device':'svinka','protocol':1,'firmware':'0.6.0','artwork':1}
        elif cmd == 'boop':
            self.boops += 1
            reply = {'type':'ack','command':cmd}
        elif cmd.startswith('art_'):
            reply={'type':'ack','command':cmd}
            if cmd=='art_status':
                info=inspect_pack(self.raw) if self.raw else {'size':0,'crc32':0}
                reply.update(size=info['size'],crc32=info['crc32'],available=True,present=self.raw is not None)
            elif cmd=='art_begin': self.stage=bytearray();self.expected=req['size'];self.crc=req['crc32']
            elif cmd=='art_chunk':
                assert req['offset']==len(self.stage);self.stage.extend(bytes.fromhex(req['data']))
            elif cmd=='art_commit':
                candidate=bytes(self.stage);meta=inspect_pack(candidate)
                assert meta['size']==self.expected and meta['crc32']==self.crc
                self.raw=candidate;self.commits+=1
            elif cmd=='art_clear':self.raw=None
            else:raise AssertionError(cmd)
        else:return super().write(data)
        reply['request_id']=req['request_id'];self.pending.extend(json.dumps(reply).encode()+b'\n');return len(data)

class ArtworkIntegration(unittest.TestCase):
    def test_live_artwork_publish_and_restore_primitive(self):
        raw=Path('examples/artwork/sleepy_stars.svp').read_bytes()
        with tempfile.TemporaryDirectory() as t, socket.socket() as sock:
            root=Path(t);sock.bind(('127.0.0.1',0));url=f'http://127.0.0.1:{sock.getsockname()[1]}'
            app=create_app(Settings(root/'db.sqlite3','a'*43,'d'*43))
            server=uvicorn.Server(uvicorn.Config(app,log_level='error',lifespan='on',ws='none'))
            worker=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);worker.start()
            try:
                deadline=time.monotonic()+10
                while not server.started and worker.is_alive() and time.monotonic()<deadline:time.sleep(.02)
                self.assertTrue(server.started)
                port=ArtworkPort();settings=RemoteSettings(url,'d'*43,root/'cache.json');now=[0]
                def connector(**kwargs):
                    client=SerialClient(port,kwargs['on_event']);client.handshake();return client
                cache=ArtworkCache(settings.cache_path,url);sync=ArtworkSynchronizer(ArtworkRemote(settings),cache,connector=connector,clock=lambda:now[0])
                try:
                    with httpx.Client(base_url=url,headers={'Authorization':'Bearer '+'a'*43},trust_env=False) as api:
                        sync.step();self.assertIsNone(port.raw)
                        self.assertEqual(api.post('/api/v1/artworks',json={'id':'sleepy_stars','pack':base64.b64encode(raw).decode()}).status_code,201)
                        self.assertEqual(api.put('/api/v2/active/artwork',json={'artwork_id':'sleepy_stars'}).status_code,200)
                        now[0]=5;sync.step();self.assertEqual(port.raw,raw);self.assertEqual(port.commits,1)
                        now[0]=20;sync.step();self.assertEqual(port.commits,1)
                        self.assertEqual(cache.load()['artwork']['id'],'sleepy_stars')
                        api.put('/api/v1/active',json={'mood_id':'idle'}).raise_for_status()
                        now[0]=25;sync.step();self.assertIsNone(port.raw)
                        # Verify optional reactions against the live API and the real USB codec.
                        api.post('/api/v1/remote-boops').raise_for_status()
                        sync.step()
                        self.assertEqual(port.boops, 0)
                        sync.receive_boops = True
                        sync.step()
                        now[0] += 4
                        sync.step()
                        self.assertEqual(port.boops, 1)
                        self.assertEqual(api.get('/api/v1/boops').json(), [])
                        photo = bytes([0xEF]) * 4800
                        pack = base64.b64encode(encode_pack([photo])).decode()
                        api.post('/api/v1/memories', json={'id':'trip', 'pack':pack}).raise_for_status()
                        self.assertEqual(sync.remote.memories(), ['trip'])
                        self.assertEqual(sync.remote.memory('trip'), photo)
                finally:sync.close()
            finally:server.should_exit=True;worker.join(10);self.assertFalse(worker.is_alive())
