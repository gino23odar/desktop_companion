"""Parse a Studio invite locally. Only contact the origin after confirmation."""
from dataclasses import dataclass, field
from http.client import HTTPException
import json
import re
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from companion.remote import NoRedirect, validate_url


class PairingError(Exception):
    pass


@dataclass(frozen=True)
class Invite:
    url: str
    code: str = field(repr=False)


def parse_invite(text):
    fields = text.strip().split()
    if (len(fields) != 3 or fields[0] != 'SVINKA1' or len(fields[1]) > 512
            or not fields[1].isascii() or '%' in fields[1]
            or not re.fullmatch(r'[a-zA-Z0-9.:/\[\]-]+', fields[1])
            or not re.fullmatch(r'[A-Za-z0-9_-]{32}', fields[2])):
        raise PairingError('Paste the full setup code from Svinka Studio.')
    try:
        return Invite(validate_url(fields[1]), fields[2])
    except ValueError:
        raise PairingError('Use an HTTPS server or a local test server.') from None


def redeem(invite, opener=None):
    request = Request(invite.url + '/api/v1/pairing/redeem', method='POST', headers={
        'Authorization': 'Pairing ' + invite.code, 'Accept': 'application/json',
        'Cache-Control': 'no-store',
    })
    try:
        transport = opener or build_opener(ProxyHandler({}), NoRedirect())
        with transport.open(request, timeout=6) as response:
            if response.status != 200 or response.headers.get_content_type() != 'application/json':
                raise ValueError()
            body = response.read(1025)
            if len(body) > 1024:
                raise ValueError()
            token = json.loads(body)['device_token']
            if not isinstance(token, str) or not re.fullmatch(r'sv1_[0-9a-f]{32}_[0-9a-f]{64}', token):
                raise ValueError()
            return token
    except HTTPError as exc:
        exc.close()
        if exc.code in (401, 403):
            raise PairingError('Code invalid, used or expired. Ask for a new one.') from None
        if exc.code == 429:
            raise PairingError('Too many attempts. Wait a moment and retry.') from None
        raise PairingError('Pairing unavailable. Check the server version and address.') from None
    except (ValueError, TypeError, KeyError, RecursionError, OSError, HTTPException):
        raise PairingError('Could not pair. Check your connection and request a fresh code.') from None
