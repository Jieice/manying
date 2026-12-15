"""按合成时间线读本地视频。拖动或播放时才打开解码器。"""
import ctypes
import time
import tkinter as tk
import wave
from bisect import bisect_right
from tkinter import ttk

from PIL import ImageTk

from desk_ui import SUB, FONT, band, tool, icon
from engines import clip_range, source_range
from gallery import timeline_matches
from home import label, thumbnail


def timeline(shots):
    cuts = []
    total = 0
    for number, shot in enumerate(shots, 1):
        first, count = clip_range(shot)
        cuts.append((f'{number:02}', total, first, count, source_range(shot)[1]))
        total += count
    return cuts, total


def versions(job, cuts):
    paths = [('普通成片', job/'成片.mp4')]
    for mode in ('原生768p', '1080p二采', '原生四步', '原片二采'):
        paths.append((mode, job/'高分采样'/mode/'成片.mp4'))
    paths.append(('图片预演', job/'预演.mp4'))
    found = {}
    for title, path in paths:
        sidecar = path.with_name(path.stem+'时间线.json')
        try:
            if (path.is_file() and timeline_matches(sidecar, cuts) and
                    sidecar.stat().st_mtime_ns <= path.stat().st_mtime_ns):
                found[title] = path
        except OSError:
            continue
    return found


class Player:
    def __init__(self, parent, job, shots, mark, external):
        self.job, self.mark = job, mark
        self.cuts, self.total = timeline(shots)
        self.starts = [c[1] for c in self.cuts]
        self.sources = versions(job, self.cuts)
        self.container = self.frames = self.timer = self.image = None
        self.pos = 0
        self.decoded = -1
        self.muted = self.audio = self.dirty = False
        self.alias = f'manying{id(self)}'
        head = band(parent)
        label(head,'画面',18,bold=True).pack(side='left')
        if self.sources:
            self.choice = ttk.Combobox(head, values=list(self.sources), state='readonly', width=11)
            self.choice.current(0)
            self.choice.pack(side='right')
            self.choice.bind('<<ComboboxSelected>>', self.change)
        self.status = label(head,'',13,SUB)
        self.status.pack(side='right', padx=8)
        self.screen = tk.Canvas(parent, bg='#192124', highlightthickness=0, width=1, height=1)
        self.screen.pack(fill='both', expand=True, pady=(10,0))
        self.screen.bind('<Configure>', lambda _:self.draw())
        self.screen.bind('<Button-1>', lambda _:self.toggle())
        self.screen.bind('<Destroy>', lambda _:self.close())
        bar = band(parent)
        self.play = tool(bar,'play','',self.toggle,hint='播放或暂停')
        self.play.pack(side='left')
        self.clock = label(bar,'',12,SUB)
        self.clock.pack(side='left')
        self.position = tk.DoubleVar(bar)
        self.scale = ttk.Scale(bar, from_=0, to=self.total-1, variable=self.position, command=self.scrub)
        self.scale.pack(side='left', fill='x', expand=True, padx=8)
        self.sound = tool(bar,'volume-2','',self.mute,hint='切换静音')
        self.sound.pack(side='left')
        tool(bar,'expand','',external,hint='逐帧看片和对比版本').pack(side='left')
        self.change()

    def change(self, event=None):
        self.close()
        self.path = self.sources.get(self.choice.get()) if self.sources else None
        self.screen.config(cursor='hand2' if self.path else '')
        self.play.config(state='normal' if self.path else 'disabled')
        self.sound.config(state='normal' if self.path else 'disabled')
        self.scale.config(state='normal' if self.path else 'disabled')
        self.flag(self.dirty)
        if event is None or not self.seek(self.pos):
            self.seek(self.pos,poster=True)

    def flag(self, dirty):
        self.dirty = dirty
        if not self.path:
            self.status.config(text='分镜构图')
        else:
            try:
                old = dirty or self.path.stat().st_mtime_ns < (self.job/'分镜.json').stat().st_mtime_ns
            except OSError:
                old = True
            self.status.config(text='上次版本' if old else '', fg='#995211')

    def draw(self):
        c = self.screen
        w, h = c.winfo_width(), c.winfo_height()
        if min(w,h)<2:
            return
        c.delete('all')
        if self.image:
            if self.image.size != (w,h):
                from PIL import ImageOps, Image
                pic = ImageOps.contain(self.image, (w,h), Image.Resampling.BILINEAR)
            else:
                pic = self.image
            c.pic = ImageTk.PhotoImage(pic, master=c)
            c.create_image(w//2,h//2,image=c.pic)
        else:
            c.create_text(w//2,h//2,text='点击播放' if self.path else '等待构图',fill='#c9d6da',font=(FONT,-16))

    def command(self, text):
        return ctypes.windll.winmm.mciSendStringW(text, None, 0, None) == 0

    def audio_start(self):
        if self.muted:
            return
        path = self.path.with_name(self.path.stem+'混音.wav')
        try:
            if path.stat().st_mtime_ns > self.path.stat().st_mtime_ns:
                raise ValueError
            with wave.open(str(path),'rb') as stream:
                if round(stream.getnframes()*24/stream.getframerate()) != self.total:
                    raise ValueError
            self.audio = self.command(f'open "{path}" type waveaudio alias {self.alias}')
            if self.audio and self.command(f'play {self.alias} from {round(self.pos*1000/24)}'):
                return
        except (wave.Error, OSError, EOFError, ValueError):
            pass
        if not self.status['text']:
            self.status.config(text='静音播放')

    def pause(self):
        if self.audio:
            self.command('close '+self.alias)
            self.audio = False
        if self.timer:
            self.screen.after_cancel(self.timer)
            self.timer = None
            if self.play.winfo_exists():
                icon(self.play, 'play')

    def close(self):
        self.pause()
        if self.container:
            self.frames = None
            self.container.close()
            self.container = None

    def mute(self):
        playing = self.timer is not None
        self.pause()
        self.muted = not self.muted
        icon(self.sound, 'volume-x' if self.muted else 'volume-2')
        if playing:
            self.toggle()

    def toggle(self):
        if self.timer:
            self.pause()
            return
        if not self.path:
            return
        self.flag(self.dirty)
        if not self.seek(0 if self.pos == self.total-1 else self.pos):
            return
        icon(self.play, 'pause')
        self.audio_start()
        self.origin = time.monotonic()-self.pos/24
        self.timer = self.screen.after(42, self.tick)

    def tick(self):
        frame = int((time.monotonic()-self.origin)*24)
        if frame >= self.total:
            if self.pos != self.total-1:
                self.seek(self.total-1)
            self.pause()
            return
        if frame > self.pos and not self.seek(frame):
            return
        delay = self.origin+(frame+1)/24-time.monotonic()
        self.timer = self.screen.after(max(1,round(delay*1000)), self.tick)

    def decode(self, pos):
        if not self.container:
            import av
            self.container = av.open(str(self.path))
            self.stream = self.container.streams.video[0]
            if self.stream.frames != self.total or self.stream.average_rate != 24:
                raise ValueError('视频时长不匹配')
        stream = self.stream
        if self.frames is None or pos <= self.decoded or pos > self.decoded+24:
            self.container.seek(int(pos/24/stream.time_base), stream=stream)
            self.frames = self.container.decode(stream)
        for frame in self.frames:
            self.decoded = round(frame.pts*stream.time_base*24)
            if self.decoded >= pos:
                w = min(frame.width, max(self.screen.winfo_width(), 480))
                return frame.reformat(width=w, height=round(w*frame.height/frame.width), format='rgb24').to_image()
        raise ValueError('未能定位画面')

    def scrub(self, value):
        self.pause()
        self.seek(round(float(value)))

    def jump(self, index):
        self.pause()
        if not self.seek(self.starts[index]):
            self.seek(self.starts[index],poster=True)

    def seek(self, pos, poster=False):
        pos = min(self.total-1, max(0,pos))
        i = bisect_right(self.starts,pos)-1
        n = self.cuts[i][0]
        if self.path and not poster:
            try:
                self.image = self.decode(pos)
            except (OSError,ValueError,ImportError,IndexError,RuntimeError,TypeError):
                self.close()
                self.status.config(text='请用独立看片页')
                self.position.set(self.pos)
                return False
        else:
            self.image = thumbnail(self.job, (640,360), (f'首帧/{n}.png',f'指定首帧/{n}.png'))
        self.pos = pos
        self.draw()
        self.mark(i)
        self.clock.config(text=f'{pos/24:.1f} / {self.total/24:.1f} 秒')
        self.position.set(pos)
        return True

