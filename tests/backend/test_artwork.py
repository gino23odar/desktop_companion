import base64
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import create_app
from backend.config import Settings
from backend.models import default_mood
from backend.database import canonical
from companion.artwork import encode_pack, FRAME_BYTES, validate_v2

A={'Authorization':'Bearer '+'a'*43};D={'Authorization':'Bearer '+'d'*43}
PACK=base64.b64encode(encode_pack([bytes(FRAME_BYTES)]*2,500,True)).decode()
ART={'id':'art_test','pack':PACK}

class ArtworkApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'db.sqlite3';self.settings=Settings(self.path,'a'*43,'d'*43)
        self.client=TestClient(create_app(self.settings));self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
    def post(self,item=ART,headers=A):return self.client.post('/api/v1/artworks',json=item,headers=headers)
    def activate(self,id='art_test',headers=A):return self.client.put('/api/v2/active/artwork',json={'artwork_id':id},headers=headers)
    def active(self):return validate_v2(self.client.get('/api/v2/active',headers=D).json())
    def test_catalog_publish_and_legacy_fallback(self):
        self.assertIsNone(self.active()['artwork']);self.assertEqual(self.post().status_code,201)
        self.assertEqual(self.active()['revision'],1);self.assertEqual(self.client.get('/api/v1/artworks',headers=A).json(),['art_test'])
        self.assertEqual(self.activate().json()['revision'],2);self.assertEqual(self.active()['artwork'],ART)
        old=self.client.get('/api/v1/active',headers=D).json();self.assertNotIn('artwork',old);self.assertEqual(old['mood']['id'],'idle')
        self.assertEqual(self.activate().json()['revision'],2)
        self.assertEqual(self.client.put('/api/v1/active',json={'mood_id':'idle'},headers=A).json()['revision'],3)
        self.assertIsNone(self.active()['artwork'])
    def test_permissions(self):
        self.assertEqual(self.post(headers=D).status_code,403);self.assertEqual(self.activate(headers=D).status_code,403)
        self.assertEqual(self.client.get('/api/v1/artworks',headers=D).status_code,403)
        self.assertEqual(self.client.get('/api/v2/active').status_code,401)
        self.assertEqual(self.client.get('/api/v2/active',headers=D).headers['cache-control'],'no-store')
    def test_immutable_catalog_and_delete_guard(self):
        self.assertEqual(self.post().status_code,201);self.assertEqual(self.post().status_code,409)
        self.assertEqual(self.activate().status_code,200)
        self.assertEqual(self.client.delete('/api/v1/artworks/art_test',headers=A).status_code,409)
        self.client.put('/api/v1/active',json={'mood_id':'idle'},headers=A)
        self.assertEqual(self.client.delete('/api/v1/artworks/art_test',headers=A).status_code,204)
        self.assertEqual(self.activate().status_code,404)
    def test_invalid_and_oversize(self):
        self.assertEqual(self.post({'id':'bad','pack':'AAAA'}).status_code,422)
        self.assertEqual(self.post({'id':'bad','pack':'A'*52000}).status_code,413)
        self.assertEqual(self.post({'id':'bad!','pack':PACK}).status_code,422)
    def test_persistence(self):
        self.post();self.activate()
        with TestClient(create_app(self.settings)) as other:
            self.assertEqual(other.get('/api/v2/active',headers=D).json()['artwork'],ART)
    def test_studio_files(self):
        for path in ('artwork.html','artwork-model.mjs','artwork-page.mjs','artwork.css'):
            r=self.client.get('/studio/'+path);self.assertEqual(r.status_code,200);self.assertIn('default-src',r.headers['content-security-policy'])
    def test_v1_migration_preserves_publication(self):
        legacy=Path(self.temp.name)/'legacy.db';definition=canonical(default_mood())
        with closing(sqlite3.connect(legacy)) as c, c:
            c.execute('CREATE TABLE moods (id TEXT PRIMARY KEY NOT NULL, definition TEXT NOT NULL)')
            c.execute('CREATE TABLE active_state (singleton INTEGER PRIMARY KEY, revision INTEGER NOT NULL, definition TEXT NOT NULL, published_at TEXT NOT NULL)')
            c.execute('INSERT INTO moods VALUES (?,?)',('idle',definition));c.execute('INSERT INTO active_state VALUES (1,17,?,?)',(definition,'2026-11-28T00:00:00Z'));c.execute('PRAGMA user_version=1')
        with TestClient(create_app(Settings(legacy,'a'*43,'d'*43))) as other:
            v=other.get('/api/v2/active',headers=D).json();self.assertEqual(v['revision'],17);self.assertIsNone(v['artwork']);self.assertEqual(v['mood']['id'],'idle')
            self.assertEqual(other.post('/api/v1/artworks',headers=A,json=ART).status_code,201)
        with closing(sqlite3.connect(legacy)) as c, c:self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],2)
