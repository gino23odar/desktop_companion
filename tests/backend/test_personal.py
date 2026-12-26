import base64
import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.backup import export_database, restore_database
from backend.config import Settings
from backend.database import Database, Conflict
from backend.interactions import Interactions, ScheduleRequest
from backend.models import default_mood
from backend.personal import Temporary, occurrences, publish

ADMIN = {'Authorization': 'Bearer ' + 'a' * 43}
DEVICE = {'Authorization': 'Bearer ' + 'd' * 43}
MOOD = {'kind': 'mood', 'target_id': 'love'}
NOW = '2027-01-01T00:00:00.000+00:00'


class PersonalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'db.sqlite3'
        self.db = Database(self.path)
        self.db.initialize()
        self.db.create(default_mood().model_copy(update={'id': 'love', 'message': 'Hi!'}))
        self.now = NOW
        self.service = Interactions(self.db, lambda: self.now)

    def client(self):
        return self.enterContext(TestClient(create_app(Settings(self.path, 'a'*43, 'd'*43))))

    def send(self, duration=60):
        with self.db.connection(write=True) as conn:
            publish(self.db, conn, Temporary(**MOOD, note='Miss you', duration=duration), self.now, self.now)

    def test_schema3_upgrade_preserves_pending_schedule(self):
        self.service.schedule(ScheduleRequest(**MOOD, publish_at='2027-01-01T10:00:00Z'))
        with self.db.connection(write=True) as conn:
            conn.execute('DROP TABLE previous_publication')
            conn.execute('DROP TABLE touch_challenge')
            for column in ('repeat', 'duration', 'note'):
                conn.execute(f'ALTER TABLE scheduled_publications DROP COLUMN {column}')
            conn.execute('PRAGMA user_version=3')
        self.db.initialize()
        scheduled, = self.service.list_schedules()
        self.assertEqual(scheduled['target_id'], 'love')
        self.assertEqual(scheduled['repeat'], 'once')
        self.assertIsNone(scheduled['duration'])

    def test_restore_exact_snapshot_after_restart_and_nested_note(self):
        pack = Path('examples/artwork/sleepy_stars.svp').read_bytes()
        self.db.create_artwork({'id': 'night', 'pack': base64.b64encode(pack).decode()})
        old = self.db.activate_artwork('night')
        self.send()
        self.send(120)
        self.assertEqual(self.db.active().mood.message, 'Miss you')
        self.assertEqual(self.db.get('love').message, 'Hi!')
        with self.assertRaises(Conflict):
            self.db.delete_artwork('night')
        with self.assertRaises(Conflict):
            self.db.delete('idle')
        self.db.replace('idle', default_mood().model_copy(update={'message': 'newer draft'}))
        self.now = '2027-01-01T00:01:00.000+00:00'
        self.service.run_due()
        self.assertEqual(self.db.active().mood.message, 'Miss you')
        self.now = '2027-01-01T00:02:01.000+00:00'
        other = Database(self.path)
        other.initialize()
        Interactions(other, lambda: self.now).run_due()
        restored = other.active_v2()
        self.assertEqual(restored['artwork'], old['artwork'])
        self.assertEqual(restored['mood'], old['mood'])
        self.assertGreater(restored['revision'], old['revision'])

    def test_manual_publish_wins_and_expired_note_is_skipped(self):
        self.send()
        current = self.db.activate('love')
        self.service.schedule(ScheduleRequest(kind='mood', target_id='idle', duration=30,
                                               publish_at='2027-01-01T01:00:00Z'))
        self.now = '2027-01-02T00:00:00.000+00:00'
        self.service.run_due()
        self.assertEqual(self.db.active(), current)

    def test_repeat_catches_up_once_and_keeps_cancellation_id(self):
        item = self.service.schedule(ScheduleRequest(**MOOD, repeat='daily', publish_at='2027-01-01T10:00:00Z'))
        self.now = '2027-02-08T11:00:00.000+00:00'
        self.assertEqual(self.service.run_due(), 1)
        self.assertEqual(self.service.run_due(), 0)
        self.assertEqual(self.service.list_schedules()[0]['publish_at'], '2027-02-09T10:00:00.000+00:00')
        self.service.cancel(item['id'])
        self.assertEqual(self.service.list_schedules()[0]['status'], 'cancelled')

    def test_leap_day_and_weekly(self):
        self.assertEqual(occurrences('2028-02-29T13:00:00+00:00', 'yearly', '2031-03-01T00:00:00+00:00')[1],
                         '2032-02-29T13:00:00.000+00:00')
        self.assertEqual(occurrences(NOW, 'weekly', NOW)[1], '2027-01-08T00:00:00.000+00:00')

    def test_role_validation_and_restore(self):
        api = self.client()
        for method, path in [('POST','temporary'), ('DELETE','temporary'), ('GET','personal'),
                             ('PUT','challenge'), ('DELETE','challenge')]:
            self.assertEqual(api.request(method, '/api/v1/'+path, headers=DEVICE).status_code, 403)
        for extra in ({'duration': 1}, {'note':'oops'}, {'duration':60,'note':'ñ'}, {'duration':60,'note':'x'*25}):
            self.assertEqual(api.post('/api/v1/temporary', headers=ADMIN, json={**MOOD, **extra}).status_code, 422)
        self.assertEqual(api.post('/api/v1/temporary', headers=ADMIN, json={**MOOD, 'duration':60}).status_code, 200)
        self.assertEqual(api.delete('/api/v1/temporary', headers=ADMIN).status_code, 204)
        self.assertEqual(self.db.active().mood.id, 'idle')

    def test_taps_expire_deduplicate_protect_and_restore_from_backup(self):
        rule = {'choices':[MOOD], 'taps':2, 'duration':60}
        with TestClient(create_app(Settings(self.path, 'a'*43, 'd'*43))) as api:
            self.assertEqual(api.put('/api/v1/challenge', headers=ADMIN, json=rule).status_code, 200)
        with self.assertRaises(Conflict):
            self.db.delete('love')
        self.service.boop('1'*32)
        self.now = '2027-01-01T00:00:16.000+00:00'
        self.service.boop('2'*32)
        self.service.boop('2'*32)
        self.assertEqual(self.db.active().revision, 1)
        self.service.boop('3'*32)
        self.assertEqual(self.db.active().mood.id, 'love')
        data = io.BytesIO()
        export_database(self.path, data)
        copy = self.path.with_name('copy.db')
        restore_database(copy, io.BytesIO(data.getvalue()))
        restored = Database(copy)
        self.now = '2027-01-01T00:02:00.000+00:00'
        Interactions(restored, lambda: self.now).run_due()
        self.assertEqual(restored.active().mood.id, 'idle')
