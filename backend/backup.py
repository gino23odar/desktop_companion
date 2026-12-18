"""SQLite backup/export and offline restore. Binary database on stdout/stdin only."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from .database import Database, SCHEMA_VERSION
from .models import Mood, ActiveMood
from companion.artwork import validate_artwork

MAX_BACKUP = 64 * 1024 * 1024


def open_readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)


def verify(path):
    """Validate integrity, supported schema, catalog and active snapshot (no mutation)."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_BACKUP:
        raise ValueError('Missing or oversized database')
    with closing(open_readonly(path)) as conn:
        if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('SQLite integrity check failed')
        version = conn.execute('PRAGMA user_version').fetchone()[0]
        if version not in (2, 3, SCHEMA_VERSION):
            raise ValueError('Unsupported backup schema; migrate with the existing application first')
        conn.row_factory = sqlite3.Row
        for row in conn.execute('SELECT id, definition FROM moods'):
            if Mood.model_validate_json(row['definition']).id != row['id']:
                raise ValueError('Invalid mood catalog')
        for row in conn.execute('SELECT id, pack FROM artworks'):
            validate_artwork(dict(row))
        active = Database._read_active(conn)
        if conn.execute('SELECT 1 FROM moods WHERE id=?', (active.mood.id,)).fetchone() is None:
            raise ValueError('Active fallback mood missing')
        state = Database(path)._active_v2(conn)
        if state['artwork'] is not None:
            validate_artwork(state['artwork'])
        if version >= 3:
            from .interactions import ScheduleRequest, DeliveryRequest, BoopRequest, timestamp
            for row in conn.execute('SELECT * FROM scheduled_publications'):
                options = {k: row[k] for k in ('duration', 'repeat', 'note')} if version >= 4 else {}
                ScheduleRequest(kind=row['kind'], target_id=row['target_id'], publish_at=row['publish_at'], **options)
                timestamp(row['created_at'])
                if row['status'] == 'pending':
                    table = 'moods' if row['kind'] == 'mood' else 'artworks'
                    if not conn.execute(f'SELECT 1 FROM {table} WHERE id=?', (row['target_id'],)).fetchone():
                        raise ValueError('Pending schedule target missing')
            for row in conn.execute('SELECT * FROM delivery_receipt'):
                DeliveryRequest(revision=row['revision'], published_at=row['published_at'], status=row['status'])
                timestamp(row['verified_at'])
            for row in conn.execute('SELECT * FROM boop_events'):
                BoopRequest(event_id=row['event_id'])
                timestamp(row['received_at'])
        if version >= 4:
            from .personal import Challenge
            db = Database(path)
            for row in conn.execute('SELECT * FROM previous_publication'):
                timestamp(row['expires_at'])
                db._get(conn, Mood.model_validate_json(row['definition']).id)
                if row['artwork_id']:
                    db._artwork(conn, row['artwork_id'])
            for row in conn.execute('SELECT * FROM touch_challenge'):
                for choice in Challenge.model_validate_json(row['rule']).choices:
                    choice.check(db, conn)
    return True


def export_database(source, output):
    """Online SQLite backup API gives a consistent snapshot while app is running."""
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory) / 'snapshot.sqlite3'
        with closing(open_readonly(source)) as src, closing(sqlite3.connect(snapshot)) as dest:
            src.backup(dest, pages=128, sleep=.05)
            dest.execute('PRAGMA journal_mode=DELETE')
        verify(snapshot)
        with snapshot.open('rb') as f:
            shutil.copyfileobj(f, output, length=65536)


def restore_database(destination, source):
    """OFFLINE ONLY: caller must stop all processes that use the destination DB."""
    destination = Path(destination)
    if any(Path(str(destination) + suffix).exists() for suffix in ('-wal', '-shm', '-journal')):
        raise ValueError('Database sidecar exists; stop server and investigate before restoring')
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(prefix='.restore-', suffix='.sqlite3', dir=destination.parent)
    candidate = Path(filename)
    try:
        with os.fdopen(fd, 'wb') as f:
            total = 0
            while True:
                chunk = source.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_BACKUP:
                    raise ValueError('Backup exceeds size limit')
                f.write(chunk)
            f.flush()
            os.fsync(f.fileno())
        verify(candidate)
        os.replace(candidate, destination)
        if os.name == 'posix':
            dfd = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
    finally:
        candidate.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path(os.environ.get('BUDDY_DB_PATH', 'data/desk_buddy.sqlite3')))
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('export')
    sub.add_parser('verify')
    restore = sub.add_parser('restore')
    restore.add_argument('--confirm-offline', action='store_true', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'export':
            export_database(args.db, sys.stdout.buffer)
        elif args.command == 'verify':
            verify(args.db)
            print('Backup verified', file=sys.stderr)
        else:
            restore_database(args.db, sys.stdin.buffer)
            print('Database restored', file=sys.stderr)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        # Avoid emitting catalog data in validation exceptions.
        print(f'Backup operation failed ({type(exc).__name__}); inspect database and schema before retrying.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
