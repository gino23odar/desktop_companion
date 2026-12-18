"""One outstanding setup invitation per single-worker Svinka installation."""
import hashlib
import hmac
import re
import secrets
import threading
import time

from fastapi import Depends, HTTPException, Request, Response

LIFETIME = 300
CREDENTIAL = re.compile(rb'sv1_([0-9a-f]{32})_([0-9a-f]{64})')


def _credential(key: str, nonce: bytes) -> bytes:
    tag = hmac.digest(key.encode('ascii'), b'svinka/paired-device/v1/' + nonce, 'sha256')
    return b'sv1_' + nonce + b'_' + tag.hex().encode('ascii')


def is_paired(value: bytes, device_key: str) -> bool:
    match = CREDENTIAL.fullmatch(value)
    return bool(match and secrets.compare_digest(value, _credential(device_key, match[1])))


class Invitations:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.digest = None
        self.deadline = 0

    def issue(self):
        code = secrets.token_urlsafe(24)
        with self.lock:
            self.digest = hashlib.sha256(code.encode('ascii')).digest()
            self.deadline = self.clock() + LIFETIME
        return code

    def cancel(self):
        with self.lock:
            self.digest = None

    def consume(self, code: str):
        if not re.fullmatch(r'[A-Za-z0-9_-]{32}', code):
            return False
        digest = hashlib.sha256(code.encode('ascii')).digest()
        with self.lock:
            if self.digest is None or self.clock() >= self.deadline:
                self.digest = None
                return False
            if not secrets.compare_digest(self.digest, digest):
                return False
            self.digest = None
            return True


def install_pairing_routes(app, admin, settings):
    invitations = Invitations()

    @app.post('/api/v1/pairing', status_code=201, dependencies=[Depends(admin)])
    def create_invitation():
        return {'code': invitations.issue(), 'expires_in': LIFETIME}

    @app.delete('/api/v1/pairing', status_code=204, dependencies=[Depends(admin)])
    def cancel_invitation():
        invitations.cancel()
        return Response(status_code=204)

    @app.post('/api/v1/pairing/redeem')
    def redeem(request: Request):
        scheme, _, code = request.headers.get('authorization', '').partition(' ')
        if scheme.lower() != 'pairing' or not invitations.consume(code):
            raise HTTPException(401, 'Invalid or expired invitation')
        nonce = secrets.token_hex(16).encode('ascii')
        return {'device_token': _credential(settings.device_token, nonce).decode('ascii')}
