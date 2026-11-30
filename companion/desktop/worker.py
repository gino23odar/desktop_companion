"""One worker owns the serial connection; GUI never calls USB or HTTP."""
from dataclasses import dataclass
import logging
import threading
from companion.connection import connect
from companion.remote import ArtworkRemote, RemoteError
from companion.sync import ArtworkSynchronizer
from companion.sync_cache import ArtworkCache

LOG = logging.getLogger(__name__)

class StopRequested(Exception):
    pass

@dataclass(frozen=True)
class Status:
    phase: str = 'Paused'
    remote: str = 'Not checked'
    usb: str = 'Disconnected'
    revision: int | None = None
    delivery: str = 'Not verified'

class ObservedRemote(ArtworkRemote):
    def __init__(self, settings):
        super().__init__(settings)
        self.state = 'Connecting'
    def fetch(self):
        try:
            result = super().fetch()
        except RemoteError as exc:
            self.state = 'Authentication failed' if str(exc) in ('API HTTP 401','API HTTP 403') else 'Unavailable (cached state if present)'
            raise
        self.state = 'Connected'
        return result

class InterruptibleClient:
    def __init__(self, client, stop):
        self.client, self.stop = client, stop
    @property
    def identity(self): return self.client.identity
    def check(self):
        if self.stop.is_set(): raise StopRequested()
    def request(self, *args, **kwargs):
        self.check()
        return self.client.request(*args, **kwargs)
    def poll(self, *args, **kwargs):
        self.check()
        return self.client.poll(*args, **kwargs)
    def close(self): self.client.close()

class Worker:
    def __init__(self, remote_settings, options, *, remote_factory=ObservedRemote, sync_factory=ArtworkSynchronizer, connector=connect):
        self.remote_settings, self.options = remote_settings, dict(options)
        self.remote_factory, self.sync_factory, self.connector = remote_factory, sync_factory, connector
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self._status = Status('Starting')
        self.thread = threading.Thread(target=self._run, name='svinka-sync', daemon=False)

    @property
    def status(self):
        with self.lock: return self._status
    def update(self, status):
        with self.lock: self._status = status
    def start(self): self.thread.start()
    def request_stop(self): self.stop.set()
    def alive(self): return self.thread.is_alive()
    def _connect(self, **kwargs):
        if self.stop.is_set(): raise StopRequested()
        return InterruptibleClient(self.connector(**kwargs), self.stop)
    def _run(self):
        sync = None
        failed = False
        try:
            remote = self.remote_factory(self.remote_settings)
            sync = self.sync_factory(remote, ArtworkCache(self.remote_settings.cache_path, self.remote_settings.url), connector=self._connect, **self.options)
            while not self.stop.is_set():
                sync.step()
                desired = sync.desired
                delivery = 'Not verified'
                if sync.client is not None and desired is not None and not sync.dirty:
                    capability = (sync.client.identity or {}).get('artwork')
                    delivery = 'Primitive fallback (legacy firmware)' if desired['artwork'] is not None and (type(capability) is not int or capability != 1) else 'Verified at last readback'
                self.update(Status('Running', remote.state, 'Connected' if sync.client is not None else 'Waiting for Svinka', desired['revision'] if desired else None, delivery))
                self.stop.wait(0.15)
        except StopRequested:
            pass
        except Exception:
            # Do not expose arbitrary exception messages, URLs, or credentials.
            LOG.error('Desktop synchronization stopped unexpectedly')
            failed = True
        finally:
            if sync is not None:
                try: sync.close()
                except Exception: LOG.warning('Could not close synchronization cleanly')
            self.update(Status('Error — restart synchronization' if failed else 'Paused'))
