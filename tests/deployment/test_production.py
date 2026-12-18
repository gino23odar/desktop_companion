import io
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app import create_app
from backend.config import Settings
from backend.production import RateLimiter, MAX_BODY, create_production_app, valid_host
from backend.backup import export_database, restore_database, verify
from backend.database import Database
from backend.models import default_mood
from companion.artwork import validate_artwork
import base64
from deploy.init_env import initialize
from deploy.rotate_token import rotate

ADMIN = 'a' * 43
DEVICE = 'b' * 43


class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'db.sqlite3'
        self.env = patch.dict(os.environ, {'BUDDY_PUBLIC_HOST': 'svinka.example.org', 'BUDDY_DB_PATH': str(self.db),
                                           'BUDDY_ADMIN_TOKEN': ADMIN, 'BUDDY_DEVICE_TOKEN': DEVICE})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_production_app(), base_url='https://svinka.example.org')
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_health_and_security_headers(self):
        r = self.client.get('/health')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'status': 'ok'})
        self.assertEqual(r.headers['cache-control'], 'no-store')
        self.assertEqual(r.headers['x-content-type-options'], 'nosniff')
        self.assertEqual(r.headers['referrer-policy'], 'no-referrer')
        self.assertEqual(r.headers['x-frame-options'], 'DENY')

    def test_docs_disabled_and_host_validation(self):
        for path in ('/docs', '/redoc', '/openapi.json'):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get('/health', headers={'Host': 'bad.example.org'}).status_code, 400)

    def test_development_docs_unchanged(self):
        with TestClient(create_app(Settings(self.db, ADMIN, DEVICE))) as dev:
            self.assertEqual(dev.get('/openapi.json').status_code, 200)

    def test_roles_unchanged(self):
        self.assertEqual(self.client.get('/api/v2/active').status_code, 401)
        self.assertEqual(self.client.get('/api/v2/active', headers={'Authorization': 'Bearer '+DEVICE}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/artworks', headers={'Authorization': 'Bearer '+DEVICE}).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/artworks', headers={'Authorization': 'Bearer '+ADMIN}).status_code, 200)

    def test_studio_csp_preserved(self):
        r = self.client.get('/studio/artwork.html')
        self.assertEqual(r.status_code, 200)
        self.assertIn("script-src 'self'", r.headers['content-security-policy'])
        self.assertEqual(self.client.get('/studio/artwork-model.mjs').headers['content-type'], 'text/javascript; charset=utf-8')

    def test_body_limit_content_length(self):
        r = self.client.post('/api/v1/moods', content=b'x'*(MAX_BODY+1), headers={'Authorization': 'Bearer '+ADMIN})
        self.assertEqual(r.status_code, 413)

    def test_body_limit_chunked(self):
        r = self.client.post('/api/v1/moods', content=(b'x'*40000 for _ in range(2)), headers={'Authorization': 'Bearer '+ADMIN})
        self.assertEqual(r.status_code, 413)

    def test_validation_not_echoed(self):
        r = self.client.post('/api/v1/moods', json={'id': 'private-invalid-INPUT'}, headers={'Authorization': 'Bearer '+ADMIN})
        self.assertEqual(r.status_code, 422)
        self.assertNotIn('private-invalid-INPUT', r.text)

    def test_max_artwork_fits(self):
        import struct, zlib
        raw = b'SVP1' + bytes([8, 0]) + struct.pack('<H', 750) + bytes(4800*8)
        raw += struct.pack('<I', zlib.crc32(raw))
        payload = {'id': 'max_pack', 'pack': base64.b64encode(raw).decode()}
        r = self.client.post('/api/v1/artworks', json=payload, headers={'Authorization': 'Bearer '+ADMIN})
        self.assertEqual(r.status_code, 201, r.text[:100])
        r = self.client.put('/api/v2/active/artwork', json={'artwork_id':'max_pack'}, headers={'Authorization': 'Bearer '+ADMIN})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get('/api/v2/active', headers={'Authorization':'Bearer '+DEVICE}).json()['artwork'], payload)

    def test_readiness_fails_on_missing_state(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('DELETE FROM active_state')
            conn.commit()
        self.assertEqual(self.client.get('/health').status_code, 503)

    def test_rate_limit(self):
        # Use deterministic limiter injected into a second production app instead of waiting in real time.
        app = create_production_app()
        app.app.limiter = RateLimiter(clock=lambda: 0, per_burst=2)
        with TestClient(app, base_url='https://svinka.example.org') as client:
            for _ in range(2): self.assertEqual(client.get('/health').status_code, 200)
            r = client.get('/health')
            self.assertEqual(r.status_code, 429)
            self.assertEqual(r.headers['retry-after'], '5')


class RateTests(unittest.TestCase):
    def test_refill_and_isolation(self):
        now = [0]
        l = RateLimiter(clock=lambda: now[0], per_burst=2, per_rate=1)
        self.assertTrue(l.allow('1.2.3.4')); self.assertTrue(l.allow('1.2.3.4'))
        self.assertFalse(l.allow('1.2.3.4')); self.assertTrue(l.allow('1.2.3.5'))
        now[0] = 1
        self.assertTrue(l.allow('1.2.3.4'))

    def test_ipv6_group_and_global_bound(self):
        l = RateLimiter(clock=lambda: 0, per_burst=1, global_burst=2)
        self.assertTrue(l.allow('2001:db8::1')); self.assertFalse(l.allow('2001:db8::2'))
        self.assertTrue(l.allow('1.2.3.4')); self.assertFalse(l.allow('1.2.3.5'))

    def test_table_bound_and_cleanup(self):
        now = [0]
        l = RateLimiter(clock=lambda: now[0], max_clients=1)
        self.assertTrue(l.allow('1.2.3.4')); self.assertFalse(l.allow('1.2.3.5'))
        now[0] = 301
        self.assertTrue(l.allow('1.2.3.5')); self.assertEqual(len(l.clients), 1)

    def test_hostname_rejects_injection(self):
        for host in ('https://a.org', 'a.org:80', 'a.org\nfoo', '127.0.0.1', '*.a.org', 'x'):
            with self.subTest(host=host), self.assertRaises(ValueError): valid_host(host)
        self.assertEqual(valid_host('svinka.example.org'), 'svinka.example.org')


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.source = self.path/'source.sqlite3'
        self.target = self.path/'target.sqlite3'
        self.db = Database(self.source)
        self.db.initialize()
        mood = default_mood().model_copy(update={'id':'favorite','message':'Te quiero!'})
        self.db.create(mood)
        self.db.activate('favorite')
        pack = Path('examples/artwork/sleepy_stars.svp').read_bytes()
        self.db.create_artwork(validate_artwork({'id':'sleepy','pack':base64.b64encode(pack).decode()}))
        self.db.activate_artwork('sleepy')

    def test_backup_and_restore_preserve_artwork_and_revision(self):
        stream = io.BytesIO()
        export_database(self.source, stream)
        restore_database(self.target, io.BytesIO(stream.getvalue()))
        self.assertTrue(verify(self.target))
        self.assertEqual(Database(self.target).active_v2(), self.db.active_v2())
        self.assertEqual(Database(self.target).list_moods(), self.db.list_moods())

    def test_invalid_restore_does_not_replace_existing(self):
        Database(self.target).initialize()
        original = self.target.read_bytes()
        with self.assertRaises((ValueError, sqlite3.Error)):
            restore_database(self.target, io.BytesIO(b'not a database'))
        self.assertEqual(self.target.read_bytes(), original)

    def test_missing_source_not_created(self):
        with self.assertRaises(sqlite3.Error): export_database(self.target, io.BytesIO())
        self.assertFalse(self.target.exists())

    def test_sidecar_prevents_restore(self):
        Path(str(self.target)+'-wal').touch()
        with self.assertRaises(ValueError): restore_database(self.target, io.BytesIO(b''))

    def test_credentials_creation_and_rotation(self):
        env = self.path/'.env'
        initialize('svinka.example.org', env)
        original = dict(line.split('=',1) for line in env.read_text().splitlines())
        with self.assertRaises(FileExistsError): initialize('other.example.org', env)
        rotate(env, 'device')
        new = dict(line.split('=',1) for line in env.read_text().splitlines())
        self.assertNotEqual(new['BUDDY_DEVICE_TOKEN'], original['BUDDY_DEVICE_TOKEN'])
        self.assertEqual(new['BUDDY_ADMIN_TOKEN'], original['BUDDY_ADMIN_TOKEN'])
        self.assertEqual(new['BUDDY_PUBLIC_HOST'], original['BUDDY_PUBLIC_HOST'])
        if os.name == 'posix': self.assertEqual(env.stat().st_mode & 0o777, 0o600)

if __name__ == '__main__': unittest.main()
