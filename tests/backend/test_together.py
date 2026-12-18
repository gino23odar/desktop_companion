import base64
from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.backup import export_database, restore_database
from backend.config import Settings
from backend.together import RemoteBoop
from companion.artwork import encode_pack

ADMIN = {'Authorization': 'Bearer ' + 'a' * 43}
DEVICE = {'Authorization': 'Bearer ' + 'd' * 43}
MEMORIES = '/api/v1/memories'
BOOPS = '/api/v1/remote-boops'
CLAIM = BOOPS + '/claim'
PHOTO = {'id': 'trip', 'pack': base64.b64encode(encode_pack([bytes(4800)])).decode()}


class TogetherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'db.sqlite3'
        self.client = self.start(self.path)

    def start(self, path):
        settings = Settings(path, 'a'*43, 'd'*43)
        return self.enterContext(TestClient(create_app(settings)))

    def test_role_separation_no_echo_or_replay(self):
        c = self.client
        self.assertEqual(c.post(BOOPS).status_code, 401)
        self.assertEqual(c.post(BOOPS, headers=DEVICE).status_code, 403)
        self.assertEqual(c.post(BOOPS, headers=ADMIN).status_code, 202)
        self.assertEqual(c.post(BOOPS, headers=ADMIN).status_code, 429)
        self.assertEqual(c.post(CLAIM, headers=ADMIN).status_code, 403)
        self.assertEqual(c.post(CLAIM, headers=DEVICE).json(), {'boop': True})
        self.assertEqual(c.post(CLAIM, headers=DEVICE).json(), {'boop': False})
        self.assertEqual(c.get('/api/v1/boops', headers=ADMIN).json(), [])

    def test_atomic_claim_and_expiry(self):
        now = 0
        slot = RemoteBoop(lambda: now)
        slot.send()
        with ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(sum(pool.map(lambda _: slot.claim(), range(10))), 1)
        now = 10
        slot.send()
        now = 25
        self.assertFalse(slot.claim())

    def test_album_access_requires_explicit_share_even_after_id_reuse(self):
        c = self.client
        self.assertEqual(c.get(MEMORIES).status_code, 401)
        self.assertEqual(c.post(MEMORIES, json=PHOTO, headers=DEVICE).status_code, 403)
        self.assertEqual(c.post(MEMORIES, json=PHOTO, headers=ADMIN).status_code, 201)
        self.assertEqual(c.post(MEMORIES, json=PHOTO, headers=ADMIN).status_code, 409)
        self.assertEqual(c.get(MEMORIES, headers=DEVICE).json(), ['trip'])
        self.assertEqual(c.get(MEMORIES+'/trip', headers=DEVICE).json(), PHOTO)
        self.assertEqual(c.delete(MEMORIES+'/trip', headers=DEVICE).status_code, 403)
        self.assertEqual(c.delete('/api/v1/artworks/trip', headers=ADMIN).status_code, 204)
        self.assertEqual(c.post('/api/v1/artworks', headers=ADMIN, json=PHOTO).status_code, 201)
        self.assertEqual(c.get(MEMORIES+'/trip', headers=DEVICE).status_code, 404)
        self.assertEqual(c.get(MEMORIES, headers=DEVICE).json(), [])

    def test_album_backup_and_independent_publication(self):
        c = self.client
        c.post(MEMORIES, json=PHOTO, headers=ADMIN)
        self.assertIsNone(c.get('/api/v2/active', headers=DEVICE).json()['artwork'])
        self.assertEqual(c.put('/api/v2/active/artwork', headers=ADMIN,
                               json={'artwork_id': 'trip'}).status_code, 200)
        data = io.BytesIO()
        export_database(self.path, data)
        restored = self.path.with_name('copy.sqlite3')
        restore_database(restored, io.BytesIO(data.getvalue()))
        clone = self.start(restored)
        self.assertEqual(clone.get(MEMORIES, headers=DEVICE).json(), ['trip'])
        self.assertEqual(clone.delete(MEMORIES+'/trip', headers=ADMIN).status_code, 204)
        self.assertEqual(clone.get(MEMORIES+'/trip', headers=DEVICE).status_code, 404)
        self.assertEqual(clone.get('/api/v2/active', headers=DEVICE).json()['artwork'], PHOTO)

    def test_invalid_photo_leaves_catalog_unchanged(self):
        for bad in ('invalid', PHOTO['pack'][:-4] + 'AAAA', 'x'*6417):
            self.assertEqual(self.client.post(MEMORIES, headers=ADMIN,
                                              json={**PHOTO, 'pack': bad}).status_code, 422)
        self.assertEqual(self.client.get('/api/v1/artworks', headers=ADMIN).json(), [])
