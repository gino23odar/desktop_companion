"""Ephemeral remote reactions and explicitly shared, single-frame artwork."""
import threading
import time
from fastapi import Depends, HTTPException, Response
from pydantic import Field

from companion.artwork import decode_pack, FRAME_BYTES
from .database import NotFound
from .models import StrictModel


class Memory(StrictModel):
    id: str = Field(pattern=r'^[a-z0-9_-]{1,24}$')
    pack: str = Field(max_length=6416)


class RemoteBoop:
    """One slot per server, consumed at most once. No queued actions on restart."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.pending = False
        self.sent_at = float('-inf')

    def send(self):
        with self.lock:
            now = self.clock()
            if now - self.sent_at < 5:
                raise HTTPException(429, 'Wait five seconds before sending another boop')
            self.sent_at = now
            self.pending = True

    def claim(self):
        with self.lock:
            valid = self.pending and self.clock() - self.sent_at < 15
            self.pending = False
            return valid


def initialize_gallery(db):
    # Additive extension. Older databases and backups start with no shared items.
    with db.connection(write=True) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS shared_memories (id TEXT PRIMARY KEY NOT NULL)')
        conn.execute('''CREATE TRIGGER IF NOT EXISTS forget_shared_memory AFTER DELETE ON artworks
                        BEGIN DELETE FROM shared_memories WHERE id = OLD.id; END''')


def install(app, db, admin, reader):
    boop = RemoteBoop()

    @app.post('/api/v1/remote-boops', dependencies=[Depends(admin)], status_code=202)
    def send():
        boop.send()
        return {'expires_in': 15}

    @app.post('/api/v1/remote-boops/claim')
    def claim(role=Depends(reader)):
        if role != 'device':
            raise HTTPException(403, 'Device credential required')
        return {'boop': boop.claim()}

    @app.post('/api/v1/memories', dependencies=[Depends(admin)], status_code=201)
    def share(memory: Memory):
        try:
            if len(decode_pack(memory.pack)) != FRAME_BYTES + 12:
                raise ValueError
        except ValueError:
            raise HTTPException(422, 'Expected one SVP1 frame') from None
        with db.connection(write=True) as conn:
            db.insert_artwork(conn, memory.model_dump())
            conn.execute('INSERT INTO shared_memories VALUES (?)', (memory.id,))
        return {'id': memory.id}

    @app.get('/api/v1/memories', dependencies=[Depends(reader)])
    def gallery():
        with db.connection() as conn:
            return [row[0] for row in conn.execute(
                'SELECT id FROM shared_memories ORDER BY rowid DESC LIMIT 128')]

    @app.get('/api/v1/memories/{ident}', dependencies=[Depends(reader)])
    def read(ident: str):
        with db.connection() as conn:
            row = conn.execute('''SELECT id, pack FROM artworks JOIN shared_memories USING (id)
                                  WHERE id=?''', (ident,)).fetchone()
            if not row:
                raise NotFound('Memory not shared')
            return dict(row)

    @app.delete('/api/v1/memories/{ident}', dependencies=[Depends(admin)], status_code=204)
    def unshare(ident: str):
        with db.connection(write=True) as conn:
            conn.execute('DELETE FROM shared_memories WHERE id=?', (ident,))
        return Response(status_code=204)
