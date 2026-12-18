"""Authenticated publication and opt-in device reporting transport. No redirects or implicit proxies."""
import json
from http.client import HTTPException
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (HTTPRedirectHandler, ProxyHandler, Request, build_opener)

from .sync_models import validate_publication

MAX_HTTP_BYTES = 8192


class RemoteError(Exception):
    """Remote state unavailable; retain the last known valid publication."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_url(value):
    if not value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError("Set BUDDY_API_URL to an HTTPS origin or loopback HTTP origin")
    try:
        u = urlsplit(value)
        port = u.port
    except ValueError:
        raise ValueError("Invalid API origin") from None
    if (u.scheme not in ("http", "https") or not u.hostname or u.username is not None
            or u.password is not None or u.path not in ("", "/") or u.query or u.fragment
            or port == 0 or "\\" in value or "?" in value or "#" in value):
        raise ValueError("API URL must be an origin without credentials, path, query or fragment")
    if u.scheme == "http" and u.hostname not in ("127.0.0.1", "::1"):
        raise ValueError("Plain HTTP is allowed only on numeric loopback addresses; use HTTPS otherwise")
    return value.rstrip("/")


@dataclass(frozen=True)
class RemoteSettings:
    url: str
    token: str = field(repr=False)
    cache_path: Path

    @classmethod
    def from_env(cls):
        url = validate_url(os.environ.get("BUDDY_API_URL", ""))
        token = os.environ.get("BUDDY_DEVICE_TOKEN", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
            raise ValueError("Set BUDDY_DEVICE_TOKEN to a valid device credential")
        path = Path(os.environ.get("BUDDY_SYNC_CACHE", "data/sync-cache.json"))
        return cls(url, token, path)


class RemoteClient:
    endpoint = "/api/v1/active"
    max_bytes = MAX_HTTP_BYTES
    validator = staticmethod(validate_publication)

    def __init__(self, settings, *, timeout=3.0, opener=None):
        self.url = validate_url(settings.url)
        self.token = settings.token
        self.timeout = timeout
        self.opener = opener if opener is not None else build_opener(ProxyHandler({}), NoRedirect())

    def fetch(self):
        request = Request(self.url + self.endpoint, headers={
            "Authorization": "Bearer " + self.token,
            "Accept": "application/json", "Cache-Control": "no-cache",
        }, method="GET")
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                if response.status != 200 or response.headers.get_content_type() != "application/json":
                    raise RemoteError("Unexpected API response")
                raw = response.read(self.max_bytes + 1)
            if len(raw) > self.max_bytes:
                raise RemoteError("API response exceeds size limit")
            return self.validator(json.loads(raw))
        except HTTPError as exc:
            exc.close()
            raise RemoteError(f"API HTTP {exc.code}") from None
        except (URLError, OSError, HTTPException, ValueError, RecursionError):
            # Do not log request URLs, body or credentials from exceptions.
            raise RemoteError("API connection or validation failed") from None


from .artwork import validate_v2

class ArtworkRemote(RemoteClient):
    endpoint = "/api/v2/active"
    max_bytes = 64 * 1024
    validator = staticmethod(validate_v2)

    def report(self, path, payload):
        if path not in ('/api/v1/delivery', '/api/v1/boops'):
            raise ValueError('Unsupported reporting endpoint')
        request = Request(self.url + path, data=json.dumps(payload, separators=(',', ':')).encode('utf-8'), headers={
            'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json',
            'Cache-Control': 'no-cache',
        }, method='POST')
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                if response.status != 204:
                    raise RemoteError('Unexpected reporting response')
        except HTTPError as exc:
            exc.close()
            raise RemoteError(f'API HTTP {exc.code}') from None
        except (URLError, OSError, HTTPException, ValueError):
            raise RemoteError('Device reporting unavailable') from None

    def _optional(self, path, method='GET'):
        request = Request(self.url + '/api/v1/' + path, method=method, headers={
            'Authorization': 'Bearer ' + self.token, 'Accept': 'application/json',
            'Cache-Control': 'no-cache',
        })
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                if response.status != 200 or response.headers.get_content_type() != 'application/json':
                    raise RemoteError('Unexpected response')
                raw = response.read(8193)
            if len(raw) > 8192:
                raise RemoteError('Response too large')
            return json.loads(raw)
        except HTTPError as exc:
            exc.close()
            raise RemoteError(f'API HTTP {exc.code}') from None
        except (URLError, OSError, HTTPException, ValueError, RecursionError):
            raise RemoteError('Optional service unavailable') from None

    def claim_boop(self):
        result = self._optional('remote-boops/claim', 'POST')
        if type(result) is not dict or set(result) != {'boop'} or type(result['boop']) is not bool:
            raise RemoteError('Invalid boop response')
        return result['boop']

    def memories(self):
        ids = self._optional('memories')
        if type(ids) is not list or len(ids) > 128 or any(
                type(x) is not str or not re.fullmatch(r'[a-z0-9_-]{1,24}', x) for x in ids):
            raise RemoteError('Invalid gallery')
        return ids

    def memory(self, ident):
        from .artwork import decode_pack, validate_artwork, FRAME_BYTES
        if not re.fullmatch(r'[a-z0-9_-]{1,24}', ident):
            raise RemoteError('Invalid memory ID')
        try:
            item = validate_artwork(self._optional('memories/' + ident))
            raw = decode_pack(item['pack'])
            if item['id'] != ident or len(raw) != FRAME_BYTES + 12:
                raise ValueError
            return raw[8:-4]
        except ValueError:
            raise RemoteError('Invalid shared memory') from None
