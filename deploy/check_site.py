"""Check an installed Svinka host from another network. No tokens or writes."""
import argparse
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, build_opener


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check(host, opener=None):
    if len(host) > 253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host):
        raise ValueError('Enter the DNS hostname only, e.g. svinka.example.org')
    opener = opener or build_opener(DirectOnly)
    for path, expected in [('/health', 200), ('/studio/', 200), ('/api/v2/active', 401),
                           ('/api/v1/moods', 401), ('/docs', 404), ('/openapi.json', 404)]:
        try:
            response = opener.open('https://' + host + path, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            if response.status != expected:
                raise ValueError(f'{path} returned HTTP {response.status}, expected {expected}')
            if path == '/health' and json.loads(response.read(4096)) != {'status': 'ok'}:
                raise ValueError('Unexpected health response')
            if path == '/studio/' and (b'Svinka Studio' not in response.read(65536)
                                       or not response.headers.get('Content-Security-Policy')):
                raise ValueError('Missing Studio or security policy')
            if path.startswith('/api/') and 'no-store' not in response.headers.get('Cache-Control', ''):
                raise ValueError('Missing API cache protection')
    return 'HTTPS, health, Studio, anonymous access and disabled API documentation checks passed.'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host')
    try:
        print(check(parser.parse_args().host))
    except (ValueError, URLError, OSError) as exc:
        parser.exit(1, f'Check failed: {exc}\n')
