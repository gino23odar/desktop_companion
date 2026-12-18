from email.message import Message
import io
import json
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from companion.desktop.pairing import PairingError, parse_invite, redeem

ORIGIN = 'https://buddy.example.org'
CODE = 'a' * 32
INVITE = f'SVINKA1 {ORIGIN} {CODE}'
TOKEN = 'sv1_' + 'a' * 32 + '_' + 'b' * 64


class SetupTests(unittest.TestCase):
    def test_parse(self):
        self.assertNotIn(CODE, repr(parse_invite(INVITE)))
        self.assertEqual(parse_invite('  ' + INVITE + '\n').url, ORIGIN)
        for url in ['http://127.0.0.1:8000', 'http://[::1]:8000']:
            self.assertEqual(parse_invite(INVITE.replace(ORIGIN, url)).url, url)

    def test_reject_bad_codes_and_unsafe_origins(self):
        for url in ['http://example.org', 'https://evil@site.com', ORIGIN+'/path',
                    ORIGIN+'?query', ORIGIN+'#key', 'https://bad%2fsite.org']:
            with self.assertRaises(PairingError):
                parse_invite(INVITE.replace(ORIGIN, url))
        for value in ['', TOKEN, INVITE[:-1], INVITE+' data', INVITE.replace('SVINKA1', 'SVINKA2')]:
            with self.assertRaises(PairingError):
                parse_invite(value)

    def test_request_and_response(self):
        opener = Mock()
        response = io.BytesIO(json.dumps({'device_token': TOKEN}).encode())
        response.status = 200
        response.headers = Message()
        response.headers['Content-Type'] = 'application/json'
        opener.open.return_value = response
        self.assertEqual(redeem(parse_invite(INVITE), opener), TOKEN)
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, ORIGIN + '/api/v1/pairing/redeem')
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(request.get_header('Authorization'), 'Pairing ' + CODE)
        self.assertTrue(response.closed)

    def test_errors_hide_setup_secrets(self):
        for exc in [OSError(CODE), HTTPError(ORIGIN, 401, CODE, {}, None),
                    HTTPError(ORIGIN, 307, CODE, {}, None)]:
            opener = Mock()
            opener.open.side_effect = exc
            with self.assertRaises(PairingError) as result:
                redeem(parse_invite(INVITE), opener)
            self.assertNotIn(CODE, str(result.exception))
