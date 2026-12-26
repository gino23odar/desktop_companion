from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from deploy import candidate
from deploy.check_site import check, DirectOnly


SHA = 'a' * 40


def run(name='desktop', **fields):
    return dict({'id': 123, 'head_sha': SHA, 'head_branch': 'main', 'event': 'push',
                 'conclusion': 'success', 'status': 'completed',
                 'path': f'.github/workflows/{name}-ci.yml'}, **fields)


class CandidateTests(unittest.TestCase):
    def test_ignore_other_builds_and_require_success(self):
        for record in [run(head_sha='b'*40), run(head_branch='old'), run(event='pull_request'),
                       run('backend'), run(status='in_progress'), run(conclusion='failure')]:
            with self.assertRaises(ValueError):
                candidate.select_run([record], SHA, 'desktop')
        with self.assertRaises(ValueError):
            candidate.select_run([run(), run(id=124, conclusion='cancelled')], SHA, 'desktop')

    def test_assembly_with_disposable_packages(self):
        def fake(command, *args):
            if command == 'api':
                workflow = args[0].split('/')[-2].split('-ci')[0]
                return json.dumps({'workflow_runs': [run(workflow)]})
            self.assertEqual(args[:2], ('download', '123'))
            out = Path(args[args.index('--dir')+1])
            if args[-1].endswith('Windows'):
                (out / candidate.WINDOWS).write_bytes(b'windows')
                (out / (candidate.WINDOWS + '.sha256')).write_text(
                    sha256(b'windows').hexdigest().upper() + '  ' + candidate.WINDOWS + '\n')
            else:
                (out / candidate.LINUX).write_bytes(b'linux')

        with tempfile.TemporaryDirectory() as tmp, patch.object(candidate, 'gh', fake):
            folder = Path(tmp) / 'build'
            candidate.assemble(SHA, 'owner/repo', folder)
            self.assertEqual(len(json.loads((folder / 'build.json').read_text())['runs']), 7)
            self.assertIn(sha256(b'linux').hexdigest(), (folder / 'SHA256SUMS.txt').read_text())
            with self.assertRaises(ValueError):
                candidate.assemble(SHA, 'owner/repo', folder)
            (folder / candidate.WINDOWS).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                candidate.manifest(folder, SHA, {})

    def test_external_probe_fails_closed(self):
        class Server:
            public = False

            def open(self, url, timeout):
                payload = b'{"status":"ok"}' if url.endswith('/health') else b'Svinka Studio'
                stream = io.BytesIO(payload)
                stream.status = 200 if url.endswith(('/health', '/studio/')) else (
                    404 if '/api/' not in url else 200 if self.public else 401)
                stream.headers = {'Content-Security-Policy': "default-src 'none'", 'Cache-Control': 'no-store'}
                return stream

        server = Server()
        self.assertIn('passed', check('svinka.example.org', server))
        server.public = True
        with self.assertRaises(ValueError):
            check('svinka.example.org', server)
        for invalid in ('https://host.org', 'key@host.org', 'host.org:8000', 'localhost', 'host.org/api'):
            with self.assertRaises(ValueError):
                check(invalid, server)
        self.assertIsNone(DirectOnly().redirect_request())
