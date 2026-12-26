"""Per-user, non-secret settings; credentials live in the native OS vault."""
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

from companion.remote import RemoteSettings, validate_url

SERVICE = 'Svinka Companion'
TOKEN = re.compile(r'[A-Za-z0-9_-]{32,256}')
IDENT = re.compile(r'[0-9a-f]{32}')
SELECTOR = re.compile(r'[A-Za-z0-9_./:\\-]{1,128}')

class SettingsError(Exception):
    pass


def data_dir():
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'SvinkaCompanion'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'svinka-companion'


@dataclass(frozen=True)
class Settings:
    url: str
    mode: str
    selector: str
    credential_id: str
    share_delivery: bool = False
    share_boops: bool = False
    receive_boops: bool = False

    @classmethod
    def parse(cls, raw):
        if type(raw) is not dict or type(raw.get('schema')) is not int:
            raise SettingsError('Invalid settings schema')
        base = {'schema','url','mode','selector','credential_id'}
        if raw['schema'] == 1 and set(raw) == base:
            raw = {**raw, 'schema': 2, 'share_delivery': False, 'share_boops': False}
        if raw['schema'] == 2 and set(raw) == base | {'share_delivery','share_boops'}:
            raw = {**raw, 'schema': 3, 'receive_boops': False}
        if raw['schema'] != 3 or set(raw) != base | {'share_delivery','share_boops','receive_boops'}:
            raise SettingsError('Invalid settings schema')
        if type(raw['share_delivery']) is not bool or type(raw['share_boops']) is not bool or type(raw['receive_boops']) is not bool:
            raise SettingsError('Invalid sharing preferences')
        if any(type(raw[k]) is not str for k in ('url','mode','selector','credential_id')):
            raise SettingsError('Invalid settings fields')
        try:
            url = validate_url(raw['url'])
        except ValueError as exc:
            raise SettingsError(str(exc)) from None
        mode, selector = raw['mode'], raw['selector']
        if mode not in ('auto','port','serial') or (mode == 'auto' and selector) or (mode != 'auto' and not SELECTOR.fullmatch(selector)):
            raise SettingsError('Choose automatic discovery or enter a valid port/USB serial')
        if not IDENT.fullmatch(raw['credential_id']):
            raise SettingsError('Invalid credential reference')
        return cls(url, mode, selector, raw['credential_id'], raw['share_delivery'], raw['share_boops'], raw['receive_boops'])

    def json(self):
        return {'schema': 3, **asdict(self)}

    def options(self):
        result = {'explicit': self.selector if self.mode == 'port' else None,
                  'usb_serial': self.selector if self.mode == 'serial' else None}
        if self.share_delivery: result['share_delivery'] = True
        if self.receive_boops: result['receive_boops'] = True
        if self.share_boops: result['share_boops'] = True
        return result


class NativeVault:
    """Explicit native backend selection; no plaintext or third-party fallback."""
    def __init__(self):
        try:
            if sys.platform == 'win32':
                from keyring.backends.Windows import WinVaultKeyring
                self.backend = WinVaultKeyring()
            elif sys.platform.startswith('linux'):
                from keyring.backends.SecretService import Keyring
                self.backend = Keyring()
            else:
                raise RuntimeError('Unsupported platform')
            if self.backend.priority <= 0:
                raise RuntimeError('Vault unavailable')
        except Exception:
            raise SettingsError('Native credential vault unavailable. Unlock Windows Credential Manager or Linux Secret Service.') from None

    def get(self, ident):
        try:
            return self.backend.get_password(SERVICE, ident)
        except Exception:
            raise SettingsError('Could not read the native credential vault') from None

    def put(self, ident, token):
        try:
            self.backend.set_password(SERVICE, ident, token)
        except Exception:
            raise SettingsError('Could not save to the native credential vault') from None

    def delete(self, ident):
        try:
            self.backend.delete_password(SERVICE, ident)
        except Exception:
            raise SettingsError('Could not delete the credential from the native vault') from None


class SettingsStore:
    def __init__(self, directory, vault):
        self.directory, self.vault = Path(directory), vault
        self.path = self.directory / 'settings.json'

    def load(self):
        try:
            with self.path.open('rb') as f:
                data = f.read(4097)
            if len(data) > 4096:
                raise SettingsError('Settings file too large')
            return Settings.parse(json.loads(data))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, RecursionError):
            raise SettingsError('Could not read settings. Repair or remove settings.json while the app is closed.') from None

    def remote(self, settings):
        token = self.vault.get(settings.credential_id)
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise SettingsError('Device credential missing or invalid. Enter a new token in Settings.')
        # Separate caches for each credential generation, even for the same origin.
        return RemoteSettings(settings.url, token, self.directory / ('cache-' + settings.credential_id + '.json'))

    def _write(self, settings):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.directory, mode='w', encoding='utf-8', delete=False) as f:
                name = f.name
                json.dump(settings.json(), f, separators=(',', ':'))
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, self.path)
            name = None
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)

    def save(self, url, mode, selector, token, *, share_delivery=False, share_boops=False, receive_boops=False):
        old = self.load()
        try:
            url = validate_url(url.strip())
        except ValueError as exc:
            raise SettingsError(str(exc)) from None
        replace = bool(token)
        if not replace and (old is None or old.url != url):
            raise SettingsError('A new device token is required for a new server')
        if replace and not TOKEN.fullmatch(token):
            raise SettingsError('Device token must be 32–256 URL-safe ASCII characters')
        ident = uuid.uuid4().hex if replace else old.credential_id
        settings = Settings.parse({'schema':3,'url':url,'mode':mode,'selector':selector.strip(),'credential_id':ident,
                                   'share_delivery':share_delivery,'share_boops':share_boops,
                                   'receive_boops':receive_boops})
        if replace:
            self.vault.put(ident, token)
        else:
            self.remote(settings)
        try:
            self._write(settings)
        except OSError:
            if replace:
                try: self.vault.delete(ident)
                except SettingsError: pass
            raise SettingsError('Could not save settings; previous configuration retained') from None
        warning = None
        if replace and old is not None:
            try:
                self.vault.delete(old.credential_id)
                (self.directory / ('cache-' + old.credential_id + '.json')).unlink(missing_ok=True)
            except (SettingsError, OSError):
                warning = 'New settings saved, but old local credentials/cache could not be removed.'
        return settings, warning

    def forget(self):
        old = self.load()
        if old is None:
            return
        # Delete secret first; if this fails keep its reference for retry.
        if self.vault.get(old.credential_id) is not None:
            self.vault.delete(old.credential_id)
        try:
            (self.directory / ('cache-' + old.credential_id + '.json')).unlink(missing_ok=True)
            self.path.unlink(missing_ok=True)
        except OSError:
            raise SettingsError('Credential removed; could not remove local settings/cache') from None
