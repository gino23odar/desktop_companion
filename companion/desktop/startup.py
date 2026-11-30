"""Explicit per-user login startup. Never enabled by installation alone."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

NAME = 'SvinkaCompanion'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'


def desktop_quote(value):
    # Escape Exec quoting first, then the Desktop Entry string-value layer.
    # Field codes inside quoted arguments are undefined; reject percent paths.
    if any(c in value for c in '\r\n\0%'):
        raise ValueError('Unsupported executable path')
    quoted = '"' + ''.join(chr(92) + c if c in (chr(92), '"', '`', '$') else c for c in value) + '"'
    return quoted.replace(chr(92), chr(92) * 2)



def command():
    if getattr(sys, 'frozen', False):
        return [str(Path(sys.executable).resolve()), '--autostart']
    return [str(Path(sys.executable).resolve()), '-m', 'companion.desktop', '--autostart']


def supported():
    # Source launches depend on the repository cwd, so no persistent entry.
    return getattr(sys, 'frozen', False) and (sys.platform == 'win32' or sys.platform.startswith('linux'))


def xdg_file():
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'autostart' / 'svinka-companion.desktop'


def desktop_entry(args):
    return '[Desktop Entry]\nType=Application\nName=Svinka Companion\nExec=' + ' '.join(desktop_quote(v) for v in args) + '\nTerminal=false\nX-GNOME-Autostart-enabled=true\n'


def enabled():
    if not supported(): return False
    if sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                value, kind = winreg.QueryValueEx(key, NAME)
            return kind == winreg.REG_SZ and value == subprocess.list2cmdline(command())
        except FileNotFoundError:
            return False
    try:
        return xdg_file().read_text(encoding='utf-8') == desktop_entry(command())
    except FileNotFoundError:
        return False


def set_enabled(value):
    if not supported():
        raise RuntimeError('Startup is available from the packaged application only')
    if sys.platform == 'win32':
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if value:
                winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command()))
            else:
                try: winreg.DeleteValue(key, NAME)
                except FileNotFoundError: pass
    else:
        path = xdg_file()
        if not value:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as f:
                temp = f.name
                f.write(desktop_entry(command()))
            os.replace(temp, path)
            temp = None
        finally:
            if temp is not None: Path(temp).unlink(missing_ok=True)
