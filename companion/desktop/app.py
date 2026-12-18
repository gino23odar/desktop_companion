"""Tk settings/status window, with native Windows tray (Linux window fallback)."""
import logging
from logging.handlers import RotatingFileHandler
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox

from .instance import InstanceLock
from .icon import tk_icon, windows_icon
from .pairing import PairingError, parse_invite, redeem
from .settings import NativeVault, SettingsError, SettingsStore, data_dir
from . import startup
from .worker import Worker
from .gallery import Gallery

LOG = logging.getLogger(__name__)


def configure_logging(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    handler = RotatingFileHandler(directory / 'companion.log', maxBytes=512_000, backupCount=2, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    return handler


class App:
    def __init__(self, root, directory, *, at_login=False):
        self.root, self.directory = root, directory
        self.worker = None
        self.tray = None
        self.events = queue.SimpleQueue()
        self.quitting = False
        self.store = None
        self.settings = None
        self.notice = tk.StringVar(value='Configure the device connection to begin.')
        self.url = tk.StringVar(value='http://127.0.0.1:8000')
        self.mode = tk.StringVar(value='auto')
        self.selector = tk.StringVar()
        self.token = tk.StringVar()
        self.invite = tk.StringVar()
        self.pairing = False
        self.hint = tk.StringVar()
        self.auto = tk.BooleanVar()
        self.share_delivery = tk.BooleanVar(value=False)
        self.share_boops = tk.BooleanVar(value=False)
        self.receive_boops = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='Paused')
        self.build()
        self.root.protocol('WM_DELETE_WINDOW', self.hide_or_quit)
        try:
            self.store = SettingsStore(directory, NativeVault())
            self.settings = self.store.load()
            if self.settings:
                self.url.set(self.settings.url)
                self.mode.set(self.settings.mode)
                self.selector.set(self.settings.selector)
                self.share_delivery.set(self.settings.share_delivery)
                self.share_boops.set(self.settings.share_boops)
                self.receive_boops.set(self.settings.receive_boops)
                self.notice.set('Saved configuration loaded.')
                self.tabs.select(self.home)
        except SettingsError as exc:
            self.notice.set(str(exc))
        try:
            self.auto.set(startup.enabled())
        except (OSError, ValueError):
            self.notice.set('Could not read login startup status.')
        self.selector_state()
        self.sharing_origin = self.url.get().strip().rstrip('/')
        self.url.trace_add('write', self.origin_changed)
        self.start_tray()
        if self.settings:
            self.start_sync()
        if at_login and self.tray is not None and self.worker is not None:
            # Hide only once tray readiness is reported by its own thread.
            self.hide_at_ready = True
        else:
            self.hide_at_ready = False
        self.refresh()

    def build(self):
        self.root.title('Svinka Companion')
        self.root.minsize(470, 530)
        self.icon = tk_icon(self.root)
        self.root.iconphoto(True, self.icon)
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill='both', expand=True)
        header = ttk.Frame(outer)
        header.pack(fill='x', pady=(0, 12))
        ttk.Label(header, image=self.icon).pack(side='left', padx=(0, 10))
        ttk.Label(header, text='Svinka Companion', font=('TkDefaultFont', 17, 'bold')).pack(side='left')
        ttk.Button(header, text='Exit', command=self.quit).pack(side='right')
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill='both', expand=True)
        self.setup_tab = ttk.Frame(self.tabs, padding=16)
        self.home = ttk.Frame(self.tabs, padding=16)
        settings = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.setup_tab, text=' Pair a PC ')
        self.tabs.add(self.home, text=' Connection ')
        self.tabs.add(settings, text=' Settings ')

        ttk.Label(self.setup_tab, text='Connect your Svinka', font=('TkDefaultFont', 14, 'bold')).pack(anchor='w')
        ttk.Label(self.setup_tab, text='Plug Svinka into a USB data port. Paste the one-time code from Studio, then confirm the server address.', wraplength=390).pack(anchor='w', pady=(10,18))
        ttk.Label(self.setup_tab, text='Setup code').pack(anchor='w')
        self.invite_entry = ttk.Entry(self.setup_tab, textvariable=self.invite, show='*')
        self.invite_entry.pack(fill='x', pady=5)
        self.invite_entry.bind('<Return>', lambda _: self.pair())
        self.pair_button = ttk.Button(self.setup_tab, text='Pair and connect', command=self.pair)
        self.pair_button.pack(anchor='w', pady=(4,12))
        ttk.Label(self.setup_tab, text='Pairing uses automatic USB detection. Delivery receipts and boop sharing start off. You can enable each in Settings.', wraplength=390).pack(anchor='w')
        ttk.Button(self.setup_tab, text='Set up manually', command=lambda: self.tabs.select(settings)).pack(anchor='w', pady=14)

        ttk.Label(self.home, textvariable=self.status, justify='left', wraplength=390,
                  font=('TkDefaultFont', 11)).pack(anchor='w', pady=(0,12))
        ttk.Label(self.home, textvariable=self.hint, wraplength=390, foreground='#8c3056').pack(anchor='w')
        actions = ttk.Frame(self.home)
        actions.pack(fill='x', pady=14)
        self.start_button = ttk.Button(actions, text='Start / Resume', command=self.start_sync)
        self.start_button.pack(side='left')
        self.pause_button = ttk.Button(actions, text='Pause', command=self.pause)
        self.pause_button.pack(side='left', padx=5)
        self.gallery = Gallery(self.root)
        ttk.Button(actions, text='Memories', command=self.open_gallery).pack(side='right')
        ttk.Separator(self.home).pack(fill='x', pady=8)
        ttk.Label(self.home, text='Pause before editing settings or pairing again.', wraplength=390).pack(anchor='w')
        ttk.Label(self.home, text=f'Logs: {self.directory / "companion.log"}', wraplength=390, foreground='#666666').pack(anchor='w', pady=10)
        settings.columnconfigure(1, weight=1)
        ttk.Label(settings, text='Server origin').grid(row=0,column=0,sticky='w',pady=3)
        self.url_entry=ttk.Entry(settings, textvariable=self.url)
        self.url_entry.grid(row=0,column=1,sticky='ew',pady=3)
        ttk.Label(settings, text='Device token').grid(row=1,column=0,sticky='w',pady=3)
        self.token_entry=ttk.Entry(settings, textvariable=self.token, show='*')
        self.token_entry.grid(row=1,column=1,sticky='ew',pady=3)
        ttk.Label(settings, text='Leave token blank to retain saved credential.\nNever enter the administrative token.', wraplength=365).grid(row=2,column=0,columnspan=2,sticky='w',pady=4)
        ttk.Label(settings, text='USB discovery').grid(row=3,column=0,sticky='w',pady=3)
        self.mode_entry=ttk.Combobox(settings,textvariable=self.mode,values=('auto','port','serial'),state='readonly')
        self.mode_entry.grid(row=3,column=1,sticky='ew',pady=3)
        self.mode_entry.bind('<<ComboboxSelected>>', lambda _: self.selector_state())
        ttk.Label(settings, text='Port / USB serial').grid(row=4,column=0,sticky='w',pady=3)
        self.selector_entry=ttk.Entry(settings,textvariable=self.selector)
        self.selector_entry.grid(row=4,column=1,sticky='ew',pady=3)
        self.delivery_check=ttk.Checkbutton(settings,text='Share verified delivery with the sender',variable=self.share_delivery)
        self.delivery_check.grid(row=5,column=0,columnspan=2,sticky='w',pady=3)
        self.boops_check=ttk.Checkbutton(settings,text='Share physical touchscreen boops with the sender',variable=self.share_boops)
        self.boops_check.grid(row=6,column=0,columnspan=2,sticky='w',pady=3)
        ttk.Label(settings,text='Optional. Boops send only a random event ID; the server records its receipt time.',wraplength=365).grid(row=7,column=0,columnspan=2,sticky='w')
        self.receive_check=ttk.Checkbutton(settings,text='Allow short boops sent from Studio',variable=self.receive_boops)
        self.receive_check.grid(row=8,column=0,columnspan=2,sticky='w',pady=3)
        self.save_button=ttk.Button(settings,text='Save settings',command=self.save)
        self.save_button.grid(row=9,column=0,sticky='w',pady=7)
        self.forget_button=ttk.Button(settings,text='Forget connection',command=self.forget)
        self.forget_button.grid(row=9,column=1,sticky='e',pady=7)
        self.startup_check=ttk.Checkbutton(outer,text='Start automatically at login',variable=self.auto,command=self.change_startup)
        self.startup_check.pack(anchor='w',pady=8)
        if not startup.supported(): self.startup_check.state(['disabled'])
        ttk.Label(outer,textvariable=self.notice,wraplength=420,justify='left').pack(anchor='w',fill='x',pady=(4,0))


    def open_gallery(self):
        if self.settings is None:
            self.notice.set('Pair a PC to see shared memories.')
            return
        try:
            self.gallery.open(self.ensure_store().remote(self.settings))
        except SettingsError as exc:
            self.notice.set(str(exc))

    def pair(self):
        if self.running() or self.quitting or self.pairing:
            return
        try:
            invite = parse_invite(self.invite.get())
            self.ensure_store()
        except (PairingError, SettingsError) as exc:
            self.notice.set(str(exc))
            return
        warning = ' This replaces the saved connection and resets sharing.' if self.settings else ''
        if not messagebox.askyesno('Confirm server', f'Pair with {invite.url}?{warning} Only continue if you trust this server.', parent=self.root):
            return
        self.pairing = True
        self.invite.set('')
        self.token.set('')
        self.notice.set('Checking the one-time code…')

        def exchange():
            try:
                result = (invite.url, redeem(invite), None)
            except PairingError as exc:
                result = (None, None, str(exc))
            except Exception:
                result = (None, None, 'Pairing failed. Request a new code and try again.')
            self.events.put(('paired', result))

        threading.Thread(target=exchange, name='svinka-pair', daemon=True).start()

    def finish_pairing(self, url, token, error):
        self.pairing = False
        if self.quitting:
            return
        if error:
            self.notice.set(error)
            return
        try:
            self.gallery.close()
            self.settings, warning = self.ensure_store().save(url, 'auto', '', token)
        except SettingsError as exc:
            self.notice.set(f'{exc} Request a new code to retry.')
            return
        self.url.set(url)
        self.mode.set('auto')
        self.selector_state()
        self.share_boops.set(False)
        self.receive_boops.set(False)
        self.share_delivery.set(False)
        self.tabs.select(self.home)
        self.start_sync()
        if warning:
            self.notice.set(warning)

    def origin_changed(self, *_):
        origin = self.url.get().strip().rstrip('/')
        if origin != self.sharing_origin:
            self.share_delivery.set(False)
            self.share_boops.set(False)
            self.receive_boops.set(False)
            self.sharing_origin = origin

    def selector_state(self):
        if self.mode.get()=='auto':
            self.selector.set('')
            self.selector_entry.configure(state='disabled')
        else:
            self.selector_entry.configure(state='normal')

    def running(self): return self.worker is not None and self.worker.alive()

    def ensure_store(self):
        if self.store is None:
            self.store = SettingsStore(self.directory, NativeVault())
        return self.store

    def save(self):
        if self.running() or self.quitting or self.pairing: return
        try:
            self.gallery.close()
            self.settings, warning = self.ensure_store().save(self.url.get(), self.mode.get(), self.selector.get(), self.token.get(),
                share_delivery=self.share_delivery.get(), share_boops=self.share_boops.get(),
                receive_boops=self.receive_boops.get())
            self.token.set('')
            self.url.set(self.settings.url)
            self.tabs.select(self.home)
            self.notice.set(warning or 'Settings saved. Select Start / Resume to connect.')
        except SettingsError as exc:
            self.notice.set(str(exc))
        finally:
            self.token.set('')

    def forget(self):
        if self.running() or self.quitting or self.pairing: return
        if not messagebox.askyesno('Forget connection','Remove the saved device token and its local publication cache? This does not erase the device or server.',parent=self.root): return
        try:
            self.gallery.close()
            self.ensure_store().forget()
            self.settings = None
            self.share_delivery.set(False)
            self.share_boops.set(False)
            self.receive_boops.set(False)
            self.token.set('')
            self.tabs.select(self.setup_tab)
            self.invite.set('')
            self.notice.set('Local connection forgotten. Artwork on Svinka remains installed.')
        except SettingsError as exc: self.notice.set(str(exc))

    def start_sync(self):
        if self.running() or self.quitting or self.pairing: return
        try:
            store = self.ensure_store()
            self.settings = store.load()
            if self.settings is None: raise SettingsError('Save a server origin and device token first.')
            if (self.url.get().strip().rstrip('/') != self.settings.url or self.mode.get() != self.settings.mode or self.selector.get().strip() != self.settings.selector or self.token.get()
                    or self.share_delivery.get() != self.settings.share_delivery or self.share_boops.get() != self.settings.share_boops
                    or self.receive_boops.get() != self.settings.receive_boops):
                raise SettingsError('Save your edited settings before starting.')
            self.worker = Worker(store.remote(self.settings), self.settings.options())
            self.worker.start()
            self.invite.set('')
            self.notice.set('Synchronization started. Pause to edit settings or pair again.')
        except SettingsError as exc: self.notice.set(str(exc))

    def pause(self):
        if self.running():
            self.worker.request_stop()
            self.notice.set('Pausing after the current I/O request...')

    def change_startup(self):
        try:
            startup.set_enabled(self.auto.get())
            self.auto.set(startup.enabled())
            self.notice.set('Login startup enabled.' if self.auto.get() else 'Login startup disabled.')
        except (OSError, RuntimeError, ValueError):
            try: self.auto.set(startup.enabled())
            except (OSError, ValueError): self.auto.set(False)
            self.notice.set('Could not update login startup.')

    def start_tray(self):
        if sys.platform != 'win32': return
        try:
            import pystray
            image = windows_icon()
            def send(action): return lambda icon,item: self.events.put(action)
            self.tray=pystray.Icon('svinka',image,'Svinka Companion',menu=pystray.Menu(
                pystray.MenuItem('Open',send('open'),default=True),
                pystray.MenuItem('Pause',send('pause')),
                pystray.MenuItem('Resume',send('resume')),
                pystray.MenuItem('Exit',send('exit'))))
            def ready(icon):
                icon.visible=True
                self.events.put('tray_ready')
            self.tray.run_detached(setup=ready)
        except Exception:
            self.tray=None
            self.notice.set('Tray unavailable; closing the window will exit the companion.')
        self.tray_ready=False

    def hide_or_quit(self):
        self.gallery.close()
        if self.tray is not None and getattr(self,'tray_ready',False) and not self.quitting:
            self.root.withdraw()
        else: self.quit()

    def quit(self):
        self.gallery.close()
        self.quitting=True
        self.root.deiconify()
        self.pause()
        self.notice.set('Exiting after the current I/O request...')

    def refresh(self):
        while True:
            try: action=self.events.get_nowait()
            except queue.Empty: break
            if isinstance(action, tuple) and action[0] == 'paired':
                self.finish_pairing(*action[1])
            elif action=='open': self.root.deiconify(); self.root.lift()
            elif action=='pause': self.pause()
            elif action=='resume': self.start_sync()
            elif action=='exit': self.quit()
            elif action=='tray_ready':
                self.tray_ready=True
                if self.hide_at_ready: self.root.withdraw()
        active=self.running()
        if self.worker:
            s=self.worker.status
            phase='Pausing' if active and self.worker.stop.is_set() else s.phase
            self.status.set(f'{phase}\nServer: {s.remote}\nUSB: {s.usb}\nDesired revision: {s.revision if s.revision is not None else "—"}\nDelivery: {s.delivery}')
        else: self.status.set('Paused\nServer: Not checked\nUSB: Disconnected\nDelivery: Not verified')
        if self.pairing:
            self.hint.set('Pairing in progress…')
        elif active and s.remote == 'Authentication failed':
            self.hint.set('Pause and pair again with a new code from Studio.')
        elif active and s.usb == 'Waiting for Svinka':
            self.hint.set('Check the USB data cable and close any open serial monitor.')
        elif active and s.remote.startswith('Unavailable'):
            self.hint.set('Check the internet connection. Svinka will retry automatically.')
        elif not active:
            self.hint.set('Ready to resume.' if self.settings else 'Pair this PC or enter your device token in Settings.')
        else:
            self.hint.set('')
        editable=not active and not self.quitting and not self.pairing
        for widget in (self.pair_button,self.invite_entry,self.url_entry,self.token_entry,self.save_button,self.forget_button,self.start_button,self.delivery_check,self.boops_check,self.receive_check): widget.configure(state='normal' if editable else 'disabled')
        self.mode_entry.configure(state='readonly' if editable else 'disabled')
        self.selector_entry.configure(state='normal' if editable and self.mode.get()!='auto' else 'disabled')
        self.pause_button.configure(state='normal' if active and not self.worker.stop.is_set() else 'disabled')
        if self.quitting and not active:
            if self.tray:
                try: self.tray.stop()
                except Exception: pass
            self.root.destroy()
            return
        self.root.after(250,self.refresh)


def run(at_login=False):
    directory=data_dir()
    root=tk.Tk()
    root.withdraw()
    lock=InstanceLock(directory)
    try:
        if not lock.acquire():
            if not at_login: messagebox.showinfo('Svinka Companion','The companion is already running. Open its tray icon or existing window.',parent=root)
            root.destroy(); return 0
        handler=configure_logging(directory)
        try:
            app = App(root,directory,at_login=at_login)
            root.deiconify()
            try:
                root.mainloop()
            finally:
                if app.running():
                    app.worker.request_stop()
                    app.worker.thread.join()
        finally:
            logging.getLogger().removeHandler(handler); handler.close()
    except (OSError, tk.TclError):
        messagebox.showerror('Svinka Companion','Could not initialize the application or its local data directory.',parent=root)
        return 1
    finally: lock.close()
    return 0
