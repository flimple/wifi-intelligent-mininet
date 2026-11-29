"""Images for the user guide: the app's own icons (ui_kit glyphs), the
device drawings and an editor screenshot. Needs a display (Tk) and Pillow.
Usage: python build/docs/assets.py OUT_DIR"""
import ctypes
import os
import sys

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # Windows: real pixels
except Exception:
    pass
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'src', 'top', 'libs'))
import tkinter as tk                                  # noqa: E402
from PIL import Image, ImageDraw, ImageGrab           # noqa: E402
import custom_gui as G                                # noqa: E402

OUT = os.path.abspath(sys.argv[1])
os.makedirs(OUT, exist_ok=True)
ACCENT = G.THEMES['light'].get('accent', '#2563eb')


def glyphs():
    for name in G.ICON_NAMES:
        k, size = 4, 96
        img = Image.new('RGBA', (size * k, size * k), (0, 0, 0, 0))
        G._glyph(ImageDraw.Draw(img), name, size * k, ACCENT, None)
        img.resize((size, size), Image.LANCZOS).save(
            os.path.join(OUT, 'icon_%s.png' % name))


def grab(w):
    w.update()
    x, y = w.winfo_rootx(), w.winfo_rooty()
    return ImageGrab.grab((x, y, x + w.winfo_width(), y + w.winfo_height()))


def devices():
    root = tk.Tk()
    root.geometry('+20+20')
    kinds = ('ap', 'sta', 'car', 'host', 'switch', 'ctrl')
    cv = tk.Canvas(root, width=150 * len(kinds), height=150, bg='#ffffff',
                   highlightthickness=0)
    cv.pack()
    for i, k in enumerate(kinds):
        G.draw_icon(cv, k, 75 + i * 150, 85, ow='#ffffff', s=3.6)
    root.after(400, root.quit)
    root.mainloop()
    img = grab(cv)
    for i, k in enumerate(kinds):
        img.crop((i * 150 + 8, 8, i * 150 + 142, 142)).save(
            os.path.join(OUT, 'device_%s.png' % k))
    root.destroy()


def editor():
    import custom_edit
    ed = custom_edit.Editor(os.path.join(ROOT, 'src', 'top', 'resources',
                                         'office_baseline.json'))
    ed.root.geometry('1500x900+10+10')
    ed.root.after(2500, ed.root.quit)
    ed.root.mainloop()
    grab(ed.root).save(os.path.join(OUT, 'shot_editor.png'))
    ed.root.destroy()


if __name__ == '__main__':
    glyphs()
    devices()
    editor()
    print('assets in', OUT)
