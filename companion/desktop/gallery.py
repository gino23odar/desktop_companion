"""On-demand read-only gallery. Network work stays off the Tk and USB threads."""
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk

from companion.remote import ArtworkRemote, RemoteError


def ppm(frame):
    pixels = bytearray(b'P6\n80 60\n255\n')
    for p in frame:
        pixels.extend(((p >> 5) * 255 // 7, ((p >> 2) & 7) * 255 // 7, (p & 3) * 85))
    return bytes(pixels)


class Gallery:
    def __init__(self, root):
        self.root = root
        self.window = None

    def close(self):
        if self.window:
            self.window.destroy()
            self.window = self.remote = self.image = None

    def open(self, settings):
        self.close()
        self.remote = ArtworkRemote(settings)
        self.window = tk.Toplevel(self.root)
        self.window.title('Shared memories')
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        body = ttk.Frame(self.window, padding=16)
        body.pack()
        self.picker = ttk.Combobox(body, state='disabled', width=32)
        self.picker.pack(fill='x')
        self.picker.bind('<<ComboboxSelected>>', lambda _: self.load(self.picker.get()))
        self.label = ttk.Label(body, anchor='center')
        self.label.pack(pady=12)
        self.refresh = ttk.Button(body, text='Refresh', command=self.load)
        self.refresh.pack()
        self.load()

    def load(self, ident=None):
        window, remote, results = self.window, self.remote, Queue()
        self.refresh.configure(state='disabled')
        self.picker.configure(state='disabled')
        self.label.configure(text='Loading…', image='')
        self.image = None

        def work():
            try:
                ids = None if ident else remote.memories()
                selected = ident or (ids[0] if ids else None)
                data = ppm(remote.memory(selected)) if selected else None
                results.put((ids, data))
            except RemoteError:
                results.put(None)

        def finish():
            if self.window is not window:
                return
            try:
                result = results.get_nowait()
            except Empty:
                window.after(80, finish)
                return
            self.refresh.configure(state='normal')
            if result is None:
                self.label.configure(text='Memory unavailable. Refresh to retry.')
                return
            ids, data = result
            if ids is not None:
                self.picker.configure(values=ids)
                self.picker.set(ids[0] if ids else '')
            if data:
                self.picker.configure(state='readonly')
                self.image = tk.PhotoImage(master=window, data=data, format='PPM').zoom(4)
                self.label.configure(image=self.image, text='')
            else:
                self.label.configure(text='No shared memories yet.')

        Thread(target=work, name='svinka-gallery', daemon=True).start()
        window.after(80, finish)
