"""Create fresh deployment credentials without printing them or overwriting files."""
import argparse
import os
from pathlib import Path
import re
import secrets


def initialize(host, path):
    if len(host) > 253 or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+', host) or host.rsplit('.', 1)[-1].isdigit() or host.endswith(('.example', '.invalid', '.localhost', '.test')) or host == 'example.com' or host.endswith('.example.com'):
        raise ValueError('Provide your real lowercase public DNS hostname (not a URL).')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as f:
        f.write(f'BUDDY_PUBLIC_HOST={host}\nBUDDY_ADMIN_TOKEN={secrets.token_urlsafe(32)}\nBUDDY_DEVICE_TOKEN={secrets.token_urlsafe(32)}\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('hostname')
    args = parser.parse_args()
    try:
        initialize(args.hostname, Path(__file__).resolve().parent / '.env')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Could not create deployment environment: {exc}\n')
    print('Created deploy/.env. Store credentials securely; never commit this file.')
