"""Short-lived publications, recurring dates and optional tap challenges."""
from datetime import datetime, timedelta, timezone
import secrets
from typing import Literal

from fastapi import Depends, Response
from pydantic import Field, model_validator

from .database import Conflict, canonical
from .models import Mood, StrictModel


def migrate(conn):
    conn.execute("ALTER TABLE scheduled_publications ADD COLUMN repeat TEXT NOT NULL DEFAULT 'once'")
    conn.execute("ALTER TABLE scheduled_publications ADD COLUMN duration INTEGER")
    conn.execute("ALTER TABLE scheduled_publications ADD COLUMN note TEXT")
    conn.execute("""CREATE TABLE previous_publication (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), definition TEXT NOT NULL,
        artwork_id TEXT, expires_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE touch_challenge (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), rule TEXT NOT NULL,
        started_at TEXT, taps INTEGER NOT NULL DEFAULT 0, cooldown_until TEXT
    )""")
    conn.execute('PRAGMA user_version = 4')


class Design(StrictModel):
    kind: Literal['mood', 'artwork']
    target_id: str = Field(pattern=r'^[a-z0-9_-]{1,24}$')

    def check(self, db, conn):
        lookup = db._get if self.kind == 'mood' else db._artwork
        lookup(conn, self.target_id)


class Appearance(Design):
    note: str | None = Field(default=None, pattern=r'^[ -~]{1,24}$')
    duration: int | None = Field(default=None, ge=30, le=86400)

    @model_validator(mode='after')
    def valid_note(self):
        if self.note is not None and (not self.duration or self.kind != 'mood' or not self.note.strip()):
            raise ValueError('A note requires a temporary mood')
        return self


class Temporary(Appearance):
    duration: int = Field(ge=30, le=86400)


class Challenge(StrictModel):
    choices: list[Design] = Field(min_length=1, max_length=8)
    taps: int = Field(ge=1, le=5)
    duration: int = Field(ge=30, le=3600)

    @model_validator(mode='after')
    def distinct_choices(self):
        if len({(c.kind, c.target_id) for c in self.choices}) != len(self.choices):
            raise ValueError('Choose different rewards')
        return self


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec='milliseconds')


def later(now, seconds):
    return iso(datetime.fromisoformat(now) + timedelta(seconds=seconds))


def occurrences(start, repeat, now):
    """Return the latest due occurrence and next time. Times are fixed in UTC."""
    if repeat == 'once':
        return start, None
    first, current = datetime.fromisoformat(start), datetime.fromisoformat(now)
    if repeat == 'yearly':
        # Feb 29 runs only in leap years. Skip years without a matching day.
        last = first
        for year in range(max(first.year, current.year - 8), current.year + 9):
            try:
                candidate = first.replace(year=year)
            except ValueError:
                continue
            if candidate > current:
                return iso(last), iso(candidate)
            last = candidate
        raise ValueError('Cannot represent the next anniversary')
    step = timedelta(days=1 if repeat == 'daily' else 7)
    last = first + ((current - first) // step) * step
    return iso(last), iso(last + step)


def protect(conn, kind, ident):
    prev = conn.execute('SELECT * FROM previous_publication').fetchone()
    if prev:
        protected = Mood.model_validate_json(prev['definition']).id if kind == 'mood' else prev['artwork_id']
        if protected == ident:
            raise Conflict('This design will return after the temporary publication')
    row = conn.execute('SELECT rule FROM touch_challenge').fetchone()
    if row and any(c.kind == kind and c.target_id == ident
                   for c in Challenge.model_validate_json(row['rule']).choices):
        raise Conflict('Remove this reward from the tap challenge first')


def restore(conn, now):
    prev = conn.execute('SELECT * FROM previous_publication').fetchone()
    if not prev:
        return
    conn.execute('''UPDATE active_state SET revision=revision+1, definition=?, artwork_id=?,
                    published_at=? WHERE singleton=1''', (prev['definition'], prev['artwork_id'], now))
    conn.execute('DELETE FROM previous_publication')


def publish(db, conn, design, now, due):
    """A new temporary design replaces an overlay but keeps its original return snapshot."""
    design.check(db, conn)
    if design.duration:
        end = later(due, design.duration)
        if end <= now:
            return False
        conn.execute('''INSERT INTO previous_publication
            SELECT 1,definition,artwork_id,? FROM active_state WHERE singleton=1
            ON CONFLICT(singleton) DO UPDATE SET expires_at=excluded.expires_at''', (end,))
    else:
        conn.execute('DELETE FROM previous_publication')
    if design.kind == 'artwork':
        db.activate_artwork_in(conn, design.target_id, now)
    elif design.note is None:
        db.activate_in(conn, design.target_id, now)
    else:
        mood = db._get(conn, design.target_id).model_copy(update={'message': design.note})
        conn.execute('''UPDATE active_state SET revision=revision+1, definition=?, artwork_id=NULL,
                        published_at=? WHERE singleton=1''', (canonical(mood), now))
    return True


def touch(db, conn, now):
    row = conn.execute('SELECT * FROM touch_challenge').fetchone()
    if not row or (row['cooldown_until'] and now < row['cooldown_until']):
        return
    rule = Challenge.model_validate_json(row['rule'])
    start, taps = row['started_at'], row['taps']
    if not start or now < start or now >= later(start, 15):
        start, taps = now, 0
    if taps + 1 < rule.taps:
        conn.execute('UPDATE touch_challenge SET started_at=?,taps=?', (start, taps + 1))
        return
    prize = secrets.choice(rule.choices)
    publish(db, conn, Temporary(**prize.model_dump(), duration=rule.duration), now, now)
    conn.execute('UPDATE touch_challenge SET started_at=NULL,taps=0,cooldown_until=?',
                 (later(now, rule.duration),))


def install(app, service, admin):
    db = service.db

    @app.post('/api/v1/temporary', dependencies=[Depends(admin)])
    def temporary(body: Temporary):
        with db.connection(write=True) as conn:
            now = service.clock()
            publish(db, conn, body, now, now)
            return db._active_v2(conn)

    @app.get('/api/v1/personal', dependencies=[Depends(admin)])
    def personal():
        with db.connection() as conn:
            prev = conn.execute('SELECT expires_at FROM previous_publication').fetchone()
            row = conn.execute('SELECT * FROM touch_challenge').fetchone()
            return {'expires_at': prev[0] if prev else None,
                    'challenge': Challenge.model_validate_json(row['rule']) if row else None,
                    'progress': row['taps'] if row and row['started_at'] and
                    later(row['started_at'], 15) > service.clock() else 0}

    @app.delete('/api/v1/temporary', status_code=204, dependencies=[Depends(admin)])
    def finish():
        with db.connection(write=True) as conn:
            restore(conn, service.clock())
        return Response(status_code=204)

    @app.put('/api/v1/challenge', dependencies=[Depends(admin)])
    def configure(body: Challenge):
        with db.connection(write=True) as conn:
            for design in body.choices:
                design.check(db, conn)
            conn.execute('INSERT OR REPLACE INTO touch_challenge (singleton,rule) VALUES (1,?)',
                         (body.model_dump_json(),))
        return body

    @app.delete('/api/v1/challenge', status_code=204, dependencies=[Depends(admin)])
    def disable():
        with db.connection(write=True) as conn:
            conn.execute('DELETE FROM touch_challenge')
        return Response(status_code=204)
