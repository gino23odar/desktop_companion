"""Atomically replace one credential in deploy/.env; restart API separately."""
import argparse
import os
from pathlib import Path
import secrets
import tempfile


def rotate(path, role):
    if role not in ('admin', 'device'):
        raise ValueError('Invalid role')
    path = Path(path)
    values = path.read_text(encoding='ascii').splitlines()
    key = 'BUDDY_' + role.upper() + '_TOKEN='
    if sum(line.startswith(key) for line in values) != 1:
        raise ValueError('Expected exactly one credential entry')
    new = secrets.token_urlsafe(32)
    updated = [key + new if line.startswith(key) else line for line in values]
    fd, name = tempfile.mkstemp(prefix='.env.rotate-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as f:
            f.write('\n'.join(updated) + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['admin', 'device'])
    args = parser.parse_args()
    rotate(Path(__file__).resolve().parent / '.env', args.role)
    print('Credential changed on disk. Recreate the API container to activate it.')
