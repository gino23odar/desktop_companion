"""GUI entry point and frozen-build dependency smoke test."""
import argparse
import sys


def main(argv=None):
    parser=argparse.ArgumentParser(description='Svinka Companion Desktop')
    parser.add_argument('--autostart',action='store_true')
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--write-launcher',action='store_true')
    args=parser.parse_args(argv)
    if args.write_launcher:
        if not sys.platform.startswith('linux') or not getattr(sys,'frozen',False): return 1
        import os
        from pathlib import Path
        from .startup import desktop_entry
        path = Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local'/'share')/'applications'/'svinka-companion.desktop'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(desktop_entry([str(Path(sys.executable).resolve())]),encoding='utf-8')
        return 0
    if args.self_test:
        import tkinter
        import serial.tools.list_ports
        from .worker import Worker
        from .settings import NativeVault
        if sys.platform=='win32':
            import pystray
            from PIL import Image
            from keyring.backends.Windows import WinVaultKeyring
        elif sys.platform.startswith('linux'):
            from keyring.backends.SecretService import Keyring
        else: return 1
        return 0
    from .app import run
    return run(at_login=args.autostart)

if __name__=='__main__':
    raise SystemExit(main())
