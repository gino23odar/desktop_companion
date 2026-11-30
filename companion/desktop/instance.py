"""OS-backed single instance lock; stale lock files do not prevent launch."""
import os
from pathlib import Path
import sys

class InstanceLock:
    def __init__(self, directory):
        self.path = Path(directory) / 'desktop.lock'
        self.handle = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        f = self.path.open('a+b')
        try:
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                f.write(b'0'); f.flush()
            f.seek(0)
            if sys.platform == 'win32':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self.handle = f
        return True

    def close(self):
        if self.handle is not None:
            self.handle.close()
            self.handle = None
