"""Single-worker production entry point; no change to development API."""
import asyncio
import ipaddress
import os
import re
import time
from dataclasses import dataclass
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from .app import create_app

MAX_BODY = 64 * 1024
BODY_TIMEOUT = 12


def valid_host(value):
    if value == 'localhost':  # Compose TLS smoke test only.
        return value
    if not isinstance(value, str) or len(value) > 253 or not re.fullmatch(
        r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+', value
    ) or value.rsplit('.', 1)[-1].isdigit():
        raise ValueError('BUDDY_PUBLIC_HOST must be a lowercase DNS hostname, without scheme or port')
    return value


@dataclass
class Bucket:
    tokens: float
    last: float


class RateLimiter:
    """Bounded in-memory token buckets, for exactly one ASGI worker."""
    def __init__(self, *, clock=time.monotonic, per_rate=2, per_burst=60,
                 global_rate=15, global_burst=150, max_clients=2048):
        self.clock = clock
        self.per_rate, self.per_burst = per_rate, per_burst
        self.global_rate, self.global_burst = global_rate, global_burst
        self.max_clients = max_clients
        self.global_bucket = Bucket(global_burst, clock())
        self.clients = {}
        self.last_cleanup = clock()

    @staticmethod
    def refill(bucket, now, rate, burst):
        bucket.tokens = min(burst, bucket.tokens + max(0, now - bucket.last) * rate)
        bucket.last = now

    def allow(self, client):
        now = self.clock()
        try:
            address = ipaddress.ip_address(client)
            # Group IPv6 privacy addresses by /64, normalize IPv4-mapped addresses.
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            key = str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else str(address)
        except ValueError:
            key = 'unknown'
        if now - self.last_cleanup >= 60:
            self.clients = {k: b for k, b in self.clients.items() if now - b.last < 300}
            self.last_cleanup = now
        self.refill(self.global_bucket, now, self.global_rate, self.global_burst)
        if self.global_bucket.tokens < 1:
            return False
        bucket = self.clients.get(key)
        if bucket is None:
            if len(self.clients) >= self.max_clients:
                return False
            bucket = self.clients[key] = Bucket(self.per_burst, now)
        self.refill(bucket, now, self.per_rate, self.per_burst)
        if bucket.tokens < 1:
            return False
        self.global_bucket.tokens -= 1
        bucket.tokens -= 1
        return True


class ProductionGuard:
    def __init__(self, app, limiter=None):
        self.app = app
        self.limiter = limiter if limiter is not None else RateLimiter()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def protected_send(message):
            if message['type'] == 'http.response.start':
                headers = [(k, v) for k, v in message.get('headers', []) if k.lower() not in
                           (b'cache-control', b'x-content-type-options', b'referrer-policy', b'x-frame-options')]
                headers.extend([(b'cache-control', b'no-store'), (b'x-content-type-options', b'nosniff'),
                                (b'referrer-policy', b'no-referrer'), (b'x-frame-options', b'DENY')])
                message = dict(message, headers=headers)
            await send(message)

        async def reject(status, detail, headers=None):
            await JSONResponse({'detail': detail}, status_code=status, headers=headers)(scope, receive, protected_send)

        client = (scope.get('client') or ('unknown', 0))[0]
        # Local container readiness probes do not consume public rate limits.
        if not (scope['path'] == '/health' and client in ('127.0.0.1', '::1')):
            if not self.limiter.allow(client):
                return await reject(429, 'Too many requests', {'Retry-After': '5'})

        lengths = [v for k, v in scope.get('headers', []) if k.lower() == b'content-length']
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 12:
                return await reject(400, 'Invalid Content-Length')
            if int(lengths[0]) > MAX_BODY:
                return await reject(413, 'Request too large')

        # Read once, before framework parsing, with an absolute time and size bound.
        body = bytearray()
        deadline = time.monotonic() + BODY_TIMEOUT
        while True:
            try:
                msg = await asyncio.wait_for(receive(), max(0, deadline - time.monotonic()))
            except asyncio.TimeoutError:
                return await reject(408, 'Request body timeout')
            if msg['type'] == 'http.disconnect':
                return
            chunk = msg.get('body', b'')
            if len(body) + len(chunk) > MAX_BODY:
                return await reject(413, 'Request too large')
            body.extend(chunk)
            if not msg.get('more_body', False):
                break
        if lengths and len(body) != int(lengths[0]):
            return await reject(400, 'Invalid request body length')
        consumed = False

        async def replay():
            nonlocal consumed
            if not consumed:
                consumed = True
                return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
            return await receive()

        return await self.app(scope, replay, protected_send)


def create_production_app():
    host = valid_host(os.environ.get('BUDDY_PUBLIC_HOST', ''))
    app = create_app(production=True)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _exc):
        # Avoid reflecting arbitrary user inputs in public validation errors.
        return JSONResponse({'detail': 'Invalid request'}, status_code=422)

    guarded = ProductionGuard(app)
    return TrustedHostMiddleware(guarded, allowed_hosts=[host, '127.0.0.1', 'localhost'], www_redirect=False)
