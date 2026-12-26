import base64
import tempfile
import unittest
from pathlib import Path
from companion.artwork import (encode_pack, decode_pack, inspect_pack, validate_v2,
                               apply_artwork, FRAME_BYTES, MAX_PACK_BYTES)
from companion.protocol import encode_request, RequestTimeout, ProtocolError
from companion.sync import ArtworkSynchronizer
from companion.sync_cache import ArtworkCache, MoodCache
from companion.remote import ArtworkRemote, RemoteSettings
from companion.sync_models import normalize_mood

MOOD = normalize_mood(dict(id='idle', background='#FFD1DE', eyes='open', mouth='none', blush=False, accessory='none', message='Hello'))
RAW = encode_pack([bytes([0xE0])*FRAME_BYTES, bytes([0x1C])*FRAME_BYTES], 500, True)
PUB = dict(revision=2, mood=MOOD, published_at='2026-11-28T00:00:00Z', artwork=dict(id='sample', pack=base64.b64encode(RAW).decode()))


class FakeDevice:
    identity = {'artwork': 1}
    def __init__(self):
        self.raw = None
        self.mood = MOOD
        self.calls = []
        self.staging = bytearray()
        self.fail_commit = False
        self.fail_chunk = False
        self.available = True
        self.present = False
    def request(self, command, **kwargs):
        self.calls.append(command)
        if command == 'get_mood': return {'mood': self.mood}
        if command == 'set_mood': self.mood = kwargs['mood']
        if command == 'art_status':
            info = inspect_pack(self.raw) if self.raw else {'size':0,'crc32':0}
            return {**info, 'available':self.available, 'present':self.present}
        if command == 'art_begin': self.staging = bytearray()
        if command == 'art_chunk':
            assert kwargs['offset'] == len(self.staging)
            encode_request(dict(type=command,request_id=0xffffffff,**kwargs))
            if self.fail_chunk:
                self.fail_chunk = False
                raise RequestTimeout('chunk lost')
            self.staging.extend(bytes.fromhex(kwargs['data']))
        if command == 'art_commit':
            self.raw = bytes(self.staging)
            self.present = True
            if self.fail_commit:
                self.fail_commit = False
                raise RequestTimeout('ack lost')
        if command == 'art_clear': self.raw = None; self.present = False
        return {'type':'ack','command':command}
    def poll(self, **kwargs): pass
    def close(self): pass


class ArtworkTests(unittest.TestCase):
    def test_pack_roundtrip(self):
        self.assertEqual(decode_pack(PUB['artwork']['pack']), RAW)
        self.assertEqual(inspect_pack(RAW), {'size':9612,'crc32':inspect_pack(RAW)['crc32'],'frames':2,'boop':True,'duration_ms':500})
    def test_maximum_pack(self):
        raw=encode_pack([bytes(FRAME_BYTES)]*8, 250)
        self.assertEqual(len(raw), MAX_PACK_BYTES)
        self.assertEqual(len(base64.b64encode(raw)),51216)
    def test_invalid_pack(self):
        for raw in [RAW[:-1], b'bad!'+RAW[4:], RAW[:-1]+bytes([RAW[-1]^1]), b'']:
            with self.subTest(length=len(raw)), self.assertRaises(ValueError): inspect_pack(raw)
        for duration, boop, frames in [(249,False,[bytes(FRAME_BYTES)]),(500,True,[bytes(FRAME_BYTES)]),(500,False,[b'x']),(True,False,[bytes(FRAME_BYTES)])]:
            with self.assertRaises(ValueError): encode_pack(frames,duration,boop)
    def test_invalid_base64_and_v2(self):
        for value in ['!', PUB['artwork']['pack']+'\n', 'A'*51217]:
            with self.assertRaises(ValueError): decode_pack(value)
        for value in [{**PUB,'artwork':{'id':'BAD','pack':PUB['artwork']['pack']}},{**PUB,'extra':1}]:
            with self.assertRaises(ValueError): validate_v2(value)
    def test_chunk_limit_and_duplicate(self):
        d=FakeDevice();self.assertTrue(apply_artwork(d, RAW));self.assertEqual(d.raw, RAW)
        self.assertFalse(apply_artwork(d,RAW));self.assertEqual(d.calls.count('art_commit'),1)
    def test_lost_commit_ack(self):
        d=FakeDevice();d.fail_commit=True
        with self.assertRaises(RequestTimeout): apply_artwork(d,RAW)
        self.assertFalse(apply_artwork(d,RAW));self.assertEqual(d.calls.count('art_commit'),1)
    def test_lost_chunk_retains_old_art(self):
        d=FakeDevice();old=encode_pack([bytes(FRAME_BYTES)]);apply_artwork(d,old);d.fail_chunk=True
        with self.assertRaises(RequestTimeout): apply_artwork(d,RAW)
        self.assertEqual(d.raw,old);self.assertTrue(apply_artwork(d,RAW));self.assertEqual(d.raw,RAW)
    def test_clear_and_corrupt_file(self):
        d=FakeDevice();apply_artwork(d,RAW);self.assertTrue(apply_artwork(d,None));self.assertFalse(apply_artwork(d,None))
        d.present=True;self.assertTrue(apply_artwork(d,None))
    def test_storage_unavailable(self):
        d=FakeDevice();d.available=False;self.assertFalse(apply_artwork(d,None))
        with self.assertRaises(ProtocolError): apply_artwork(d,RAW)
    def test_cache_migration_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'cache.json';url='http://127.0.0.1:8000'
            MoodCache(path,url).save({k:v for k,v in PUB.items() if k!='artwork'})
            cache=ArtworkCache(path,url);self.assertIsNone(cache.load()['artwork'])
            cache.save(PUB);self.assertEqual(cache.load(),PUB)
            self.assertIsNone(ArtworkCache(path,'http://127.0.0.1:8001').load())
    def test_sync_reconciles_artwork_and_primitive(self):
        d=FakeDevice();state=[PUB];now=[0]
        class Remote:
            def fetch(self):return state[0]
        with tempfile.TemporaryDirectory() as t:
            cache=ArtworkCache(Path(t)/'cache.json','http://127.0.0.1:8000')
            s=ArtworkSynchronizer(Remote(),cache,connector=lambda **kw:d,clock=lambda:now[0])
            s.step();self.assertEqual(d.raw,RAW);self.assertEqual(cache.load(),PUB)
            now[0]=16;s.step();self.assertEqual(d.calls.count('art_commit'),1)
            state[0]={**PUB,'revision':3,'artwork':None};now[0]=22;s.step();self.assertIsNone(d.raw)
    def test_legacy_firmware_fallback(self):
        d=FakeDevice();d.identity={};s=ArtworkSynchronizer(None,NoneCache());s.client=d;s.desired=PUB;s._reconcile()
        self.assertNotIn('art_status',d.calls)

class NoneCache:
    def load(self):return None

class ReportingTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import Mock
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.cache=ArtworkCache(Path(self.t.name)/'cache.json','http://127.0.0.1:8000')
        self.now=0
        self.remote=Mock();self.remote.fetch.return_value=PUB
        self.device=FakeDevice()

    def sync(self, **options):
        return ArtworkSynchronizer(self.remote,self.cache,connector=lambda **kw:self.device,clock=lambda:self.now,**options)

    def test_claim_boop_once_with_consent_without_reporting_touch(self):
        self.remote.claim_boop.side_effect = [True, False]
        sync = self.sync(receive_boops=True, share_boops=True)
        sync.step()
        sync.step()
        self.remote.claim_boop.assert_called_once()
        self.now = 4
        sync.step()
        self.assertEqual(self.device.calls.count('boop'), 1)
        self.remote.report.assert_not_called()

    def test_unavailable_boop_api_does_not_disconnect(self):
        from companion.remote import RemoteError
        self.remote.claim_boop.side_effect = RemoteError('API HTTP 404')
        sync = self.sync(receive_boops=True)
        sync.step()
        self.assertIs(sync.client, self.device)
        self.assertNotIn('boop', self.device.calls)

    def test_sharing_disabled_by_default(self):
        self.sync().step()
        self.remote.claim_boop.assert_not_called()
        sync=self.sync();sync.step();sync.event({'type':'event','event':'boop','source':'touch'});sync.step()
        self.remote.report.assert_not_called()

    def test_verified_artwork_receipt_deduplication(self):
        sync=self.sync(share_delivery=True);sync.step()
        self.assertEqual(self.device.raw,RAW)
        self.remote.report.assert_called_once_with('/api/v1/delivery',{'revision':2,'published_at':PUB['published_at'],'status':'verified'})
        self.now=16;sync.step();self.remote.report.assert_called_once()

    def test_no_receipt_for_failed_usb_readback(self):
        self.device.fail_chunk=True;sync=self.sync(share_delivery=True);sync.step()
        self.remote.report.assert_not_called()
        self.now=3;sync.step();self.remote.report.assert_called_once()

    def test_legacy_fallback_report(self):
        self.device.identity={};sync=self.sync(share_delivery=True);sync.step()
        self.assertEqual(self.remote.report.call_args.args[1]['status'],'primitive_fallback')

    def test_boop_only_physical_and_throttled(self):
        sync=self.sync(share_boops=True);sync.step()
        sync.event({'type':'event','event':'boop','source':'remote'})
        self.remote.report.assert_not_called()
        for _ in range(3):sync.event({'type':'event','event':'boop','source':'touch'})
        sync.step();self.remote.report.assert_called_once()
        path,payload=self.remote.report.call_args.args
        self.assertEqual(path,'/api/v1/boops');self.assertEqual(set(payload),{'event_id'});self.assertRegex(payload['event_id'],r'^[0-9a-f]{32}$')
        self.now=2;sync.event({'type':'event','event':'boop','source':'touch'});sync.step();self.assertEqual(self.remote.report.call_count,2)

    def test_outage_does_not_queue_touch_or_confirm_cached_state(self):
        from companion.remote import RemoteError
        self.cache.save(PUB);self.remote.fetch.side_effect=RemoteError('offline')
        sync=self.sync(share_delivery=True,share_boops=True);sync.step();sync.event({'type':'event','event':'boop','source':'touch'});sync.step();self.remote.report.assert_not_called()
        self.remote.fetch.side_effect=None;self.now=16;sync.step()
        self.remote.report.assert_called_once();self.assertEqual(self.remote.report.call_args.args[0],'/api/v1/delivery')

    def test_optional_endpoint_failure_preserves_delivery(self):
        from companion.remote import RemoteError
        self.remote.report.side_effect=RemoteError('API HTTP 404');sync=self.sync(share_delivery=True);sync.step()
        self.assertEqual(self.device.raw,RAW);self.assertFalse(sync.dirty)
        self.now=16;self.remote.report.side_effect=None;sync.step();self.assertEqual(self.remote.report.call_count,2)

class ReportingTransportTests(unittest.TestCase):
    def test_post_authorized_and_redirect_not_followed(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading
        import json
        from companion.remote import RemoteError
        seen=[];redirect=[False]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path,self.headers.get('Authorization'),json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                if redirect[0]:
                    self.send_response(307);self.send_header('Location','/unintended')
                else:self.send_response(204)
                self.end_headers()
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url=f'http://127.0.0.1:{server.server_port}'; token='d'*43
            remote=ArtworkRemote(RemoteSettings(url,token,Path('unused.json')))
            payload={'event_id':'1'*32};remote.report('/api/v1/boops',payload)
            self.assertEqual(seen,[('/api/v1/boops','Bearer '+token,payload)])
            redirect[0]=True
            with self.assertRaises(RemoteError):remote.report('/api/v1/boops',payload)
            self.assertEqual(len(seen),2);self.assertTrue(all(p[0]=='/api/v1/boops' for p in seen))
            with self.assertRaises(ValueError):remote.report('/unintended',payload)
            self.assertEqual(len(seen),2)
        finally:server.shutdown();server.server_close();thread.join(2)
