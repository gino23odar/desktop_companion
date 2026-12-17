"""Tk settings/status window, with native Windows tray (Linux window fallback)."""
import logging
from logging.handlers import RotatingFileHandler
import queue
import sys
import tkinter as tk
from tkinter import ttk, messagebox

from .instance import InstanceLock
from .settings import NativeVault, SettingsError, SettingsStore, data_dir
from . import startup
from .worker import Worker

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
        self.auto = tk.BooleanVar()
        self.share_delivery = tk.BooleanVar(value=False)
        self.share_boops = tk.BooleanVar(value=False)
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
                self.notice.set('Saved configuration loaded.')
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
        self.root.minsize(460, 570)
        outer = ttk.Frame(self.root, padding=18)
        outer.pack(fill='both', expand=True)
        ttk.Label(outer, text='Svinka Companion', font=('TkDefaultFont', 18, 'bold')).pack(anchor='w')
        ttk.Label(outer, text='USB desk buddy · device connection', foreground='#666666').pack(anchor='w', pady=(0,12))
        state = ttk.LabelFrame(outer, text='Connection', padding=10)
        state.pack(fill='x')
        ttk.Label(state, textvariable=self.status, justify='left').pack(anchor='w')
        actions = ttk.Frame(outer)
        actions.pack(fill='x', pady=10)
        self.start_button = ttk.Button(actions, text='Start / Resume', command=self.start_sync)
        self.start_button.pack(side='left')
        self.pause_button = ttk.Button(actions, text='Pause', command=self.pause)
        self.pause_button.pack(side='left', padx=5)
        ttk.Button(actions, text='Exit', command=self.quit).pack(side='right')
        settings = ttk.LabelFrame(outer, text='Settings (pause before editing)', padding=10)
        settings.pack(fill='x')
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
        self.save_button=ttk.Button(settings,text='Save settings',command=self.save)
        self.save_button.grid(row=8,column=0,sticky='w',pady=7)
        self.forget_button=ttk.Button(settings,text='Forget connection',command=self.forget)
        self.forget_button.grid(row=8,column=1,sticky='e',pady=7)
        self.startup_check=ttk.Checkbutton(outer,text='Start automatically at login',variable=self.auto,command=self.change_startup)
        self.startup_check.pack(anchor='w',pady=8)
        if not startup.supported(): self.startup_check.state(['disabled'])
        ttk.Label(outer,textvariable=self.notice,wraplength=420,justify='left').pack(anchor='w',fill='x',pady=(4,0))
        ttk.Label(outer,text=f'Logs: {self.directory / "companion.log"}',wraplength=420,foreground='#666666').pack(anchor='w',pady=(8,0))

    def origin_changed(self, *_):
        origin = self.url.get().strip().rstrip('/')
        if origin != self.sharing_origin:
            self.share_delivery.set(False)
            self.share_boops.set(False)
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
        if self.running() or self.quitting: return
        try:
            self.settings, warning = self.ensure_store().save(self.url.get(), self.mode.get(), self.selector.get(), self.token.get(),
                share_delivery=self.share_delivery.get(), share_boops=self.share_boops.get())
            self.token.set('')
            self.url.set(self.settings.url)
            self.notice.set(warning or 'Settings saved. Select Start / Resume to connect.')
        except SettingsError as exc:
            self.notice.set(str(exc))
        finally:
            self.token.set('')

    def forget(self):
        if self.running() or self.quitting: return
        if not messagebox.askyesno('Forget connection','Remove the saved device token and its local publication cache? This does not erase the device or server.',parent=self.root): return
        try:
            self.ensure_store().forget()
            self.settings = None
            self.share_delivery.set(False)
            self.share_boops.set(False)
            self.token.set('')
            self.notice.set('Local connection forgotten. Artwork on Svinka remains installed.')
        except SettingsError as exc: self.notice.set(str(exc))

    def start_sync(self):
        if self.running() or self.quitting: return
        try:
            store = self.ensure_store()
            self.settings = store.load()
            if self.settings is None: raise SettingsError('Save a server origin and device token first.')
            if (self.url.get().strip().rstrip('/') != self.settings.url or self.mode.get() != self.settings.mode or self.selector.get().strip() != self.settings.selector or self.token.get()
                    or self.share_delivery.get() != self.settings.share_delivery or self.share_boops.get() != self.settings.share_boops):
                raise SettingsError('Save your edited settings before starting.')
            self.worker = Worker(store.remote(self.settings), self.settings.options())
            self.worker.start()
            self.notice.set('Synchronization started.')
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
            from PIL import Image, ImageDraw
            image=Image.new('RGBA',(64,64),(0,0,0,0))
            d=ImageDraw.Draw(image)
            d.polygon([(8,20),(10,3),(25,16)],fill='#ea8ca8')
            d.polygon([(39,16),(54,3),(56,20)],fill='#ea8ca8')
            d.ellipse((3,12,61,62),fill='#ffc1d5')
            for x in (20,44): d.ellipse((x-3,29,x+3,35),fill='#503040')
            d.ellipse((19,39,45,53),fill='#ea8ca8')
            for x in (27,37): d.ellipse((x-2,44,x+2,48),fill='#503040')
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
        if self.tray is not None and getattr(self,'tray_ready',False) and not self.quitting:
            self.root.withdraw()
        else: self.quit()

    def quit(self):
        self.quitting=True
        self.root.deiconify()
        self.pause()
        self.notice.set('Exiting after the current I/O request...')

    def refresh(self):
        while True:
            try: action=self.events.get_nowait()
            except queue.Empty: break
            if action=='open': self.root.deiconify(); self.root.lift()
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
        editable=not active and not self.quitting
        for widget in (self.url_entry,self.token_entry,self.save_button,self.forget_button,self.start_button,self.delivery_check,self.boops_check): widget.configure(state='normal' if editable else 'disabled')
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
