"""Shared 16-pixel mascot for Tk, Windows tray, executable and installer."""
PALETTE = {'p': '#ffbed0', 's': '#e96991', 'd': '#542841', 'w': '#fff7ee'}
PIXELS = (
    '................',
    '..ddd......ddd..',
    '.dpppd....dpppd.',
    '.dpssddddddsspd.',
    '.dppppppppppppd.',
    '.dppppppppppppd.',
    'dpppdppppppdpppd',
    'dpppdppppppdpppd',
    'dpssppppppppsspd',
    'dppppssssssppppd',
    'dpppswsssssspppd',
    '.dppssdssdssppd.',
    '.dpppsssssspppd.',
    '..dppppppppppd..',
    '...dddddddddd...',
    '................',
)


def tk_icon(root):
    import tkinter as tk
    image = tk.PhotoImage(master=root, width=16, height=16)
    for y, row in enumerate(PIXELS):
        for x, value in enumerate(row):
            if value in PALETTE:
                image.put(PALETTE[value], (x, y))
    return image.zoom(4, 4)


def windows_icon():
    from PIL import Image
    image = Image.new('RGBA', (16, 16))
    for y, row in enumerate(PIXELS):
        for x, value in enumerate(row):
            if value in PALETTE:
                rgb = tuple(bytes.fromhex(PALETTE[value][1:]))
                image.putpixel((x, y), rgb + (255,))
    return image.resize((256, 256), Image.Resampling.NEAREST)


if __name__ == '__main__':
    from pathlib import Path
    Path('build').mkdir(exist_ok=True)
    windows_icon().save('build/svinka.ico', sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
