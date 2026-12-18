"""Scheduled surprises, verified delivery and opt-in interaction events."""
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from typing import Literal
import uuid

from fastapi import Depends, HTTPException, Response
from pydantic import Field, field_validator

from .database import Conflict, NotFound, utc_now
from .models import StrictModel
from . import personal

LOG = logging.getLogger(__name__)
MAX_SCHEDULES = 64
MAX_HISTORY = 100
MAX_BOOPS = 100


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat(timespec='milliseconds')
    except (ValueError, OverflowError):
        raise ValueError('Expected ISO-8601 date and time with timezone') from None


class ScheduleRequest(personal.Appearance):
    repeat: Literal['once', 'daily', 'weekly', 'yearly'] = 'once'
    publish_at: str = Field(min_length=19, max_length=40)

    @field_validator('publish_at')
    @classmethod
    def normalize_time(cls, value):
        return timestamp(value)


class DeliveryRequest(StrictModel):
    revision: int = Field(ge=1, le=2**63-1)
    published_at: str = Field(min_length=19, max_length=40)
    status: Literal['verified', 'primitive_fallback']

    @field_validator('published_at')
    @classmethod
    def validate_time(cls, value):
        timestamp(value)
        # Preserve the original string from the existing publication contract.
        return value


class BoopRequest(StrictModel):
    event_id: str = Field(pattern=r'^[0-9a-f]{32}$')


def migrate_interactions(conn):
    conn.execute('''CREATE TABLE scheduled_publications (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('mood','artwork')),
        target_id TEXT NOT NULL, publish_at TEXT NOT NULL, created_at TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending','published','cancelled')),
        completed_at TEXT, revision INTEGER
    )''')
    conn.execute('CREATE INDEX scheduled_due ON scheduled_publications(status,publish_at,id)')
    conn.execute('''CREATE TABLE delivery_receipt (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision INTEGER NOT NULL,
        published_at TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('verified','primitive_fallback')),
        verified_at TEXT NOT NULL
    )''')
    conn.execute('''CREATE TABLE boop_events (
        event_id TEXT PRIMARY KEY, received_at TEXT NOT NULL
    )''')
    conn.execute('PRAGMA user_version = 3')


class Interactions:
    def __init__(self, db, clock=utc_now):
        self.db, self.clock = db, clock

    def list_schedules(self):
        with self.db.connection() as conn:
            return [dict(row) for row in conn.execute('''SELECT * FROM scheduled_publications
                ORDER BY status <> 'pending', publish_at, id''')]

    def schedule(self, request):
        now = self.clock()
        if not now < request.publish_at <= timestamp((datetime.fromisoformat(now) + timedelta(days=366)).isoformat()):
            raise HTTPException(422, 'Choose a future time within 366 days')
        with self.db.connection(write=True) as conn:
            if request.kind == 'mood':
                self.db._get(conn, request.target_id)
            else:
                self.db._artwork(conn, request.target_id)
            if conn.execute("SELECT count(*) FROM scheduled_publications WHERE status='pending'").fetchone()[0] >= MAX_SCHEDULES:
                raise Conflict('Schedule queue is full')
            ident = uuid.uuid4().hex
            conn.execute("""INSERT INTO scheduled_publications
                (id,kind,target_id,publish_at,created_at,status,repeat,duration,note)
                VALUES (?,?,?,?,?,'pending',?,?,?)""",
                (ident, request.kind, request.target_id, request.publish_at, now,
                 request.repeat, request.duration, request.note))
            return dict(conn.execute('SELECT * FROM scheduled_publications WHERE id=?', (ident,)).fetchone())

    @staticmethod
    def _trim_history(conn):
        conn.execute('''DELETE FROM scheduled_publications WHERE status <> 'pending' AND id NOT IN
                     (SELECT id FROM scheduled_publications WHERE status <> 'pending'
                      ORDER BY completed_at DESC, id DESC LIMIT ?)''', (MAX_HISTORY,))

    def cancel(self, ident):
        with self.db.connection(write=True) as conn:
            row = conn.execute('SELECT status FROM scheduled_publications WHERE id=?', (ident,)).fetchone()
            if row is None:
                raise NotFound('Schedule not found')
            if row['status'] != 'pending':
                raise Conflict('Only pending surprises can be cancelled')
            conn.execute("UPDATE scheduled_publications SET status='cancelled',completed_at=? WHERE id=?", (self.clock(), ident))
            self._trim_history(conn)

    def run_due(self):
        # Each batch is atomic. A restart completes pending work once, in due order.
        now = self.clock()
        with self.db.connection() as conn:
            due = conn.execute("""SELECT 1 FROM scheduled_publications
                WHERE status='pending' AND publish_at<=? UNION ALL
                SELECT 1 FROM previous_publication WHERE expires_at<=? LIMIT 1""", (now, now))
            if due.fetchone() is None:
                return 0
        with self.db.connection(write=True) as conn:
            if conn.execute('SELECT 1 FROM previous_publication WHERE expires_at<=?', (now,)).fetchone():
                personal.restore(conn, now)
            rows = conn.execute("SELECT * FROM scheduled_publications WHERE status='pending' AND publish_at<=?", (now,)).fetchall()
            batch = []
            for row in rows:
                at, following = personal.occurrences(row['publish_at'], row['repeat'], now)
                batch.append((at, row['created_at'], row['id'], following, row))
            for at, _, ident, following, row in sorted(batch):
                design = personal.Appearance(**{k: row[k] for k in ('kind','target_id','duration','note')})
                applied = personal.publish(self.db, conn, design, now, at)
                revision = self.db._read_active(conn).revision if applied else None
                if following:
                    conn.execute('UPDATE scheduled_publications SET publish_at=?,revision=? WHERE id=?',
                                 (following, revision, ident))
                else:
                    conn.execute("UPDATE scheduled_publications SET status=?,completed_at=?,revision=? WHERE id=?",
                                 ('published' if applied else 'cancelled', now, revision, ident))
            self._trim_history(conn)
            return len(rows)

    def record_delivery(self, request):
        with self.db.connection(write=True) as conn:
            active = self.db._active_v2(conn)
            if request.revision != active['revision'] or request.published_at != active['published_at']:
                raise Conflict('Publication changed; verify the current revision')
            if request.status == 'primitive_fallback' and active['artwork'] is None:
                raise HTTPException(422, 'Fallback is valid only for artwork')
            conn.execute('INSERT OR REPLACE INTO delivery_receipt VALUES (1,?,?,?,?)',
                         (request.revision, request.published_at, request.status, self.clock()))

    def delivery(self):
        with self.db.connection() as conn:
            # Single query guarantees the receipt is for the current snapshot.
            row = conn.execute('''SELECT a.revision, a.published_at, r.status, r.verified_at
                FROM active_state a LEFT JOIN delivery_receipt r
                ON a.revision=r.revision AND a.published_at=r.published_at WHERE a.singleton=1''').fetchone()
            return dict(row)

    def boop(self, event_id):
        with self.db.connection(write=True) as conn:
            # Ignore repeated event IDs, retain only the latest 100 events.
            now = self.clock()
            inserted = conn.execute('INSERT OR IGNORE INTO boop_events VALUES (?,?)', (event_id, now))
            if inserted.rowcount:
                personal.touch(self.db, conn, now)
            conn.execute('DELETE FROM boop_events WHERE event_id NOT IN (SELECT event_id FROM boop_events ORDER BY received_at DESC,event_id DESC LIMIT ?)', (MAX_BOOPS,))

    def list_boops(self):
        with self.db.connection() as conn:
            return [dict(r) for r in conn.execute('SELECT * FROM boop_events ORDER BY received_at DESC,event_id DESC')]

    def clear_boops(self):
        with self.db.connection(write=True) as conn:
            conn.execute('DELETE FROM boop_events')
            conn.execute('UPDATE touch_challenge SET taps=0,started_at=NULL')


async def scheduler(interactions, stop):
    """A single lifespan task; transaction rules also protect against concurrent writers."""
    while not stop.is_set():
        try:
            await asyncio.to_thread(interactions.run_due)
        except Exception:
            # Do not log private mood data or SQL parameters.
            LOG.error('Scheduled publication failed; will retry')
        try:
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            pass


def install_interaction_routes(app, interactions, admin, reader):
    personal.install(app, interactions, admin)

    def device(role=Depends(reader)):
        if role != 'device':
            raise HTTPException(403, 'Device credential required')

    @app.get('/api/v1/schedules', dependencies=[Depends(admin)])
    def schedules():
        return interactions.list_schedules()

    @app.post('/api/v1/schedules', status_code=201, dependencies=[Depends(admin)])
    def schedule(request: ScheduleRequest):
        return interactions.schedule(request)

    @app.delete('/api/v1/schedules/{schedule_id}', status_code=204, dependencies=[Depends(admin)])
    def cancel(schedule_id: str):
        interactions.cancel(schedule_id)
        return Response(status_code=204)

    @app.get('/api/v1/delivery', dependencies=[Depends(admin)])
    def delivery():
        return interactions.delivery()

    @app.post('/api/v1/delivery', status_code=204, dependencies=[Depends(device)])
    def receipt(request: DeliveryRequest):
        interactions.record_delivery(request)
        return Response(status_code=204)

    @app.post('/api/v1/boops', status_code=204, dependencies=[Depends(device)])
    def boop(request: BoopRequest):
        interactions.boop(request.event_id)
        return Response(status_code=204)

    @app.get('/api/v1/boops', dependencies=[Depends(admin)])
    def boops():
        return interactions.list_boops()

    @app.delete('/api/v1/boops', status_code=204, dependencies=[Depends(admin)])
    def clear_boops():
        interactions.clear_boops()
        return Response(status_code=204)
