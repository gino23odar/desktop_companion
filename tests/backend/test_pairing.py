from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Settings
from backend.pairing import Invitations, LIFETIME

ADMIN = 'a' * 43
DEVICE = 'd' * 43
PATH = '/api/v1/pairing'


def bearer(token):
    return {'Authorization': 'Bearer ' + token}


class PairingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'db.sqlite3'
        self.client = self.enterContext(TestClient(create_app(Settings(self.path, ADMIN, DEVICE))))

    def issue(self):
        response = self.client.post(PATH, headers=bearer(ADMIN))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json()['expires_in'], LIFETIME)
        return response.json()['code']

    def exchange(self, code):
        return self.client.post(PATH + '/redeem', headers={'Authorization': 'Pairing ' + code})

    def test_only_admin_can_issue_and_cancel(self):
        for method in ('POST', 'DELETE'):
            for headers, status in (({}, 401), (bearer(DEVICE), 403)):
                self.assertEqual(self.client.request(method, PATH, headers=headers).status_code, status)

    def test_single_use_and_device_only(self):
        code = self.issue()
        self.assertEqual(self.client.get('/api/v2/active', headers=bearer(code)).status_code, 401)
        self.assertEqual(self.exchange('x' * 32).status_code, 401)
        response = self.exchange(code)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        token = response.json()['device_token']
        self.assertNotIn(token, (ADMIN, DEVICE, code))
        self.assertEqual(self.exchange(code).status_code, 401)
        self.assertEqual(self.client.get('/api/v2/active', headers=bearer(token)).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/moods', headers=bearer(token)).status_code, 403)
        self.assertEqual(self.client.post(PATH, headers=bearer(token)).status_code, 403)
        bad = token[:-1] + ('0' if token[-1] != '0' else '1')
        self.assertEqual(self.client.get('/api/v2/active', headers=bearer(bad)).status_code, 401)

    def test_replacement_and_cancel(self):
        old = self.issue()
        fresh = self.issue()
        self.assertEqual(self.exchange(old).status_code, 401)
        self.assertEqual(self.client.delete(PATH, headers=bearer(ADMIN)).status_code, 204)
        self.assertEqual(self.exchange(fresh).status_code, 401)

    def test_restart_and_device_rotation(self):
        token = self.exchange(self.issue()).json()['device_token']
        stale = self.issue()
        for key, expected in ((DEVICE, 200), ('b' * 43, 401)):
            with TestClient(create_app(Settings(self.path, ADMIN, key))) as client:
                response = client.post(PATH + '/redeem', headers={'Authorization': 'Pairing ' + stale})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(client.get('/api/v2/active', headers=bearer(token)).status_code, expected)

    def test_expiry_and_competing_claims(self):
        now = [100]
        invites = Invitations(lambda: now[0])
        old = invites.issue()
        now[0] += LIFETIME
        self.assertFalse(invites.consume(old))
        code = invites.issue()
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(invites.consume, [code] * 32)), 1)
