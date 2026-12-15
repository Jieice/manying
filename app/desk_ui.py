"""漫影桌面共用控件。图标来源与许可见 docs/lucide.md。"""
from functools import lru_cache
from pathlib import Path
import tkinter as tk

from PIL import Image, ImageTk

INK = '#1b2429'
SUB = '#58666e'
GREEN = '#087563'
WASH = '#e4f5ef'
SOFT = '#f6f8f9'
LINE = '#e1e6e8'
WHITE = '#ffffff'
FONT = 'Microsoft YaHei UI'
ICONS = 'clapperboard undo-2 redo-2 film image book-open at-sign chevron-down chevron-left chevron-right arrow-left play pause volume-2 volume-x plus check folder-open pencil-line list-video link-2 video settings-2 ellipsis pen-line expand file-text monitor-play'.split()


@lru_cache(maxsize=1)
def sheet():
    with Image.open(Path(__file__).with_name('ui-icons.png')) as src:
        return src.convert('RGBA').getchannel('A')


def glyph(parent, name, color=INK, size=18):
    x = ICONS.index(name)*48
    mask = sheet().crop((x, 0, x+48, 48)).resize((size, size), Image.Resampling.LANCZOS)
    icon = Image.new('RGBA', mask.size, color)
    icon.putalpha(mask)
    return ImageTk.PhotoImage(icon, master=parent)


def icon(widget, name, color=INK, size=18):
    widget.image = glyph(widget, name, color, size)
    widget.configure(image=widget.image, compound='left')


def tooltip(widget, caption):
    timer = tip = None

    def hide(event=None):
        nonlocal timer, tip
        if timer:
            widget.after_cancel(timer)
            timer = None
        if tip:
            tip.destroy()
            tip = None

    def show():
        nonlocal tip, timer
        timer = None
        if not widget.winfo_viewable():
            return
        tip = tk.Toplevel(widget)
        tip.overrideredirect(True)
        tk.Label(tip, text=caption, bg=INK, fg=WHITE, font=(FONT, -13), padx=8, pady=4).pack()
        tip.geometry(f'+{widget.winfo_rootx()}+{widget.winfo_rooty()+widget.winfo_height()+3}')

    def enter(event):
        nonlocal timer
        hide()
        timer = widget.after(480, show)
    widget.bind('<Enter>', enter, add='+')
    for event in ('<Leave>', '<ButtonPress>', '<Destroy>', '<Unmap>'):
        widget.bind(event, hide, add='+')


def tool(parent, name, text, command, *, primary=False, hint='', color=None):
    fg = color or (WHITE if primary else INK)
    bg = GREEN if primary else parent['bg']
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, font=(FONT,-14),
                  activeforeground=fg, activebackground='#055c50' if primary else WASH,
                  relief='flat', overrelief='flat', bd=0, highlightthickness=0, cursor='hand2',
                  padx=12 if primary else 8, pady=8, disabledforeground='#a4b0b0')
    if name:
        icon(b, name, fg)
    if name and not text:
        b.configure(width=34, height=32)
    if hint:
        tooltip(b, hint)
    return b


def menu(parent, text, items, name='chevron-down', hint=''):
    def popup():
        try:
            options.tk_popup(b.winfo_rootx(), b.winfo_rooty()+b.winfo_height())
        finally:
            options.grab_release()
    b = tool(parent, name, text, popup, hint=hint)
    options = tk.Menu(b, tearoff=False, font=(FONT,-15))
    for item in items:
        if item is None:
            options.add_separator()
        else:
            options.add_command(label=item[0], command=item[1])
    return b


def band(parent, **kw):
    f = tk.Frame(parent, bg=parent['bg'], **kw)
    f.pack(fill='x')
    return f

