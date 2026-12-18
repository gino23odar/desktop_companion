import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.backup import export_database, restore_database, verify
from backend.config import Settings
from backend.database import Database, Conflict
from backend.interactions import Interactions, ScheduleRequest, DeliveryRequest, timestamp, MAX_SCHEDULES
from backend.models import default_mood
from companion.artwork import encode_pack

A = {'Authorization': 'Bearer ' + 'a'*43}
D = {'Authorization': 'Bearer ' + 'd'*43}


class InteractionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'db.sqlite3'
        self.db = Database(self.path)
        self.db.initialize()
        self.clock = ['2027-01-01T00:00:00.000+00:00']
        self.service = Interactions(self.db, clock=lambda: self.clock[0])
        self.db.create(default_mood().model_copy(update={'id': 'love', 'message': 'Te quiero'}))
        self.db.create_artwork({'id': 'picture', 'pack': base64.b64encode(encode_pack([bytes(4800)], 500)).decode()})

    def schedule(self, target='love', kind='mood', when='2027-01-01T01:00:00+00:00'):
        return self.service.schedule(ScheduleRequest(kind=kind, target_id=target, publish_at=when))

    def test_due_order_and_idempotence(self):
        first = self.schedule(); second = self.schedule('picture', 'artwork', '2027-01-01T02:00:00+00:00')
        self.assertEqual(self.service.run_due(), 0)
        self.clock[0] = '2027-01-01T03:00:00.000+00:00'
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(lambda _: self.service.run_due(), range(2))), 2)
        self.assertEqual(self.service.run_due(), 0)
        state = self.db.active_v2(); self.assertEqual(state['revision'], 3)
        self.assertEqual(state['mood']['message'], 'Te quiero'); self.assertEqual(state['artwork']['id'], 'picture')
        rows = {row['id']: row for row in self.service.list_schedules()}
        self.assertEqual(rows[first['id']]['revision'], 2); self.assertEqual(rows[second['id']]['revision'], 3)

    def test_cancel_prevents_publication_and_unblocks_delete(self):
        row = self.schedule()
        with self.assertRaises(Conflict): self.db.delete('love')
        self.service.cancel(row['id']); self.db.delete('love')
        self.clock[0] = '2027-01-01T03:00:00.000+00:00'
        self.assertEqual(self.service.run_due(), 0)
        self.assertEqual(self.service.list_schedules()[0]['status'], 'cancelled')
        with self.assertRaises(Conflict): self.service.cancel(row['id'])

    def test_artwork_schedule_protects_target(self):
        row = self.schedule('picture','artwork')
        with self.assertRaises(Conflict): self.db.delete_artwork('picture')
        self.service.cancel(row['id']); self.db.delete_artwork('picture')

    def test_current_catalog_definition_and_restart(self):
        self.schedule()
        self.db.replace('love', default_mood().model_copy(update={'id':'love','message':'Updated'}))
        other = Database(self.path); other.initialize()
        self.clock[0] = '2027-01-01T03:00:00.000+00:00'
        self.assertEqual(Interactions(other, lambda:self.clock[0]).run_due(),1)
        self.assertEqual(other.active().mood.message,'Updated')

    def test_duplicate_publication_keeps_revision(self):
        self.schedule('idle')
        self.clock[0] = '2027-01-01T03:00:00.000+00:00'
        self.assertEqual(self.service.run_due(),1); self.assertEqual(self.db.active().revision,1)

    def test_queue_is_bounded(self):
        for _ in range(MAX_SCHEDULES): self.schedule()
        with self.assertRaises(Conflict): self.schedule()

    def test_delivery_current_only(self):
        state=self.db.active_v2()
        receipt=DeliveryRequest(revision=state['revision'],published_at=state['published_at'],status='verified')
        self.assertIsNone(self.service.delivery()['status'])
        self.service.record_delivery(receipt)
        self.assertEqual(self.service.delivery()['status'],'verified')
        self.db.activate('love'); self.assertIsNone(self.service.delivery()['status'])
        with self.assertRaises(Conflict): self.service.record_delivery(receipt)

    def test_delivery_fallback_requires_artwork(self):
        from fastapi import HTTPException
        state=self.db.active_v2()
        with self.assertRaises(HTTPException): self.service.record_delivery(DeliveryRequest(revision=state['revision'],published_at=state['published_at'],status='primitive_fallback'))
        state=self.db.activate_artwork('picture')
        self.service.record_delivery(DeliveryRequest(revision=state['revision'],published_at=state['published_at'],status='primitive_fallback'))
        self.assertEqual(self.service.delivery()['status'],'primitive_fallback')

    def test_boops_deduplicated_bounded_and_clearable(self):
        self.service.boop('0'*32); self.service.boop('0'*32)
        self.assertEqual(len(self.service.list_boops()),1)
        for i in range(1,103): self.service.boop(f'{i:032x}')
        self.assertEqual(len(self.service.list_boops()),100)
        self.service.clear_boops(); self.assertEqual(self.service.list_boops(),[])

    def test_backup_restores_interaction_state(self):
        self.schedule(); self.service.boop('1'*32)
        state=self.db.active_v2(); self.service.record_delivery(DeliveryRequest(revision=state['revision'],published_at=state['published_at'],status='verified'))
        stream=io.BytesIO(); export_database(self.path,stream); other=self.path.with_name('restored.db')
        restore_database(other,io.BytesIO(stream.getvalue())); restored=Interactions(Database(other))
        self.assertEqual(restored.list_schedules(),self.service.list_schedules()); self.assertEqual(restored.list_boops(),self.service.list_boops()); self.assertEqual(restored.delivery(),self.service.delivery())

    def test_schema2_migration_preserves_catalog_and_active(self):
        self.db.activate_artwork('picture'); state=self.db.active_v2()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            for table in ('scheduled_publications','boop_events','delivery_receipt','touch_challenge','previous_publication'): conn.execute(f'DROP TABLE {table}')
            conn.execute('PRAGMA user_version = 2')
        self.assertTrue(verify(self.path))
        self.db.initialize(); self.assertEqual(self.db.active_v2(),state); self.assertEqual(self.service.list_schedules(),[])
        with self.db.connection() as conn: self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],4)

    def test_timezone_conversion(self):
        self.assertEqual(timestamp('2027-01-01T01:00:00-05:00'),'2027-01-01T06:00:00.000+00:00')
        with self.assertRaises(ValueError): timestamp('2027-01-01T01:00:00')


class InteractionApiTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.client=TestClient(create_app(Settings(Path(tmp.name)/'db.sqlite3','a'*43,'d'*43)))
        self.client.__enter__(); self.addCleanup(self.client.__exit__,None,None,None)

    def test_roles_and_unknown_payloads(self):
        for method,path in [('GET','schedules'),('GET','delivery'),('GET','boops'),('DELETE','boops'),('POST','schedules')]:
            self.assertEqual(self.client.request(method,'/api/v1/'+path,headers=D,json={} if method=='POST' else None).status_code,403)
        for path in ('delivery','boops'):
            self.assertEqual(self.client.post('/api/v1/'+path,headers=A,json={}).status_code,403)
            self.assertEqual(self.client.post('/api/v1/'+path,json={}).status_code,401)
        self.assertEqual(self.client.post('/api/v1/boops',headers=D,json={'event_id':'1'*32,'source':'computer'}).status_code,422)
        self.assertEqual(self.client.post('/api/v1/boops',headers=D,json={'event_id':'1'*32}).status_code,204)
        self.assertEqual(len(self.client.get('/api/v1/boops',headers=A).json()),1)

    def test_schedule_validation(self):
        base={'kind':'mood','target_id':'idle','publish_at':(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()}
        for update in [{'publish_at':'2020-01-01T00:00:00Z'}, {'publish_at':'2027-01-01T00:00:00'}, {'kind':'other'}, {'target_id':'bad!'}]:
            self.assertEqual(self.client.post('/api/v1/schedules',headers=A,json={**base,**update}).status_code,422)
        self.assertEqual(self.client.post('/api/v1/schedules',headers=A,json={**base,'target_id':'missing'}).status_code,404)
        self.assertEqual(self.client.post('/api/v1/schedules',headers=A,json=base).status_code,201)

    def test_background_scheduler(self):
        mood=default_mood().model_copy(update={'id':'love'}).model_dump()
        self.assertEqual(self.client.post('/api/v1/moods',headers=A,json=mood).status_code,201)
        when=(datetime.now(timezone.utc)+timedelta(seconds=1.1)).isoformat()
        self.assertEqual(self.client.post('/api/v1/schedules',headers=A,json={'kind':'mood','target_id':'love','publish_at':when}).status_code,201)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            state=self.client.get('/api/v2/active',headers=D).json()
            if state['mood']['id']=='love': break
            time.sleep(.1)
        self.assertEqual(state['mood']['id'],'love')
        self.assertEqual(self.client.get('/api/v1/schedules',headers=A).json()[0]['status'],'published')
        self.assertEqual(self.client.post('/api/v1/delivery',headers=D,json={'revision':state['revision'],'published_at':state['published_at'],'status':'verified'}).status_code,204)
        self.assertEqual(self.client.get('/api/v1/delivery',headers=A).json()['status'],'verified')

    def test_surprise_page_uses_studio_security_headers(self):
        for path in ('surprises.html','surprises.mjs','surprises.css'):
            r=self.client.get('/studio/'+path)
            self.assertEqual(r.status_code,200); self.assertIn('default-src',r.headers['content-security-policy'])
