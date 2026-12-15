"""漫影创作台。首页写稿，作品页并排改分镜和看片。"""
from bisect import bisect_right
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText

from desk_ui import INK, SUB, GREEN, WASH, SOFT, LINE, WHITE, FONT, band, menu, tool, icon
from desk_player import Player
from direction import script_input
from engines import read, PRESETS
from home import Home, label
from resample import NATIVE_HD, FULL_HD, MODES
from shot_editor import ShotList


class Track:
    def __init__(self, parent, editor):
        self.editor = editor
        self.player = editor.player
        self.scale = 1
        bar = band(parent)
        label(bar,'时间线',15,bold=True).pack(side='left')
        self.current = label(bar,'',13,GREEN)
        self.current.pack(side='left',padx=12)
        for delta,name in ((1,'chevron-right'),(-1,'chevron-left')):
            tool(bar,name,'',lambda d=delta:self.step(d),hint='下一镜' if delta>0 else '上一镜').pack(side='right')
        self.c = tk.Canvas(parent,width=1,height=52,bg=WHITE,highlightthickness=0,cursor='hand2')
        self.c.pack(fill='x')
        self.c.bind('<Configure>',self.draw)
        self.c.bind('<Button-1>',self.pick)
        self.c.bind('<MouseWheel>',lambda e:self.c.xview_scroll(-1 if e.delta>0 else 1,'units'))
        self.c.bind('<B1-Motion>',self.drag)
        self.draw()

    def pick(self,e):
        pos = self.c.canvasx(e.x)/self.scale
        self.editor.select(max(0,bisect_right(self.player.starts,pos)-1))

    def drag(self,e):
        self.player.scrub(self.c.canvasx(e.x)/self.scale)

    def step(self,d):
        self.editor.select(max(0,min(len(self.editor.rows)-1,self.editor.active+d)))

    def draw(self,event=None):
        c,p = self.c,self.player
        c.delete('all')
        self.scale = max(c.winfo_width()/p.total,60/min(cut[3] for cut in p.cuts))
        self.width = self.scale*p.total
        c.config(scrollregion=(0,0,self.width,52))
        self.tiles = []
        for i,(n,start,_,count,_) in enumerate(p.cuts):
            x = start*self.scale
            width = count*self.scale
            self.tiles.append(c.create_rectangle(x+2,3,x+width-2,50,fill=SOFT,outline=LINE))
            caption = n + (f'     {count/24:.1f} 秒' if width>=125 else '')
            c.create_text(x+12,26,text=caption,anchor='w',font=(FONT,-14,'bold'),fill=INK)
        self.needle = c.create_line(0,0,0,52,fill=GREEN,width=3)
        self.index = None
        self.mark(self.editor.active)

    def mark(self,i):
        c = self.c
        if self.index != i:
            if self.index is not None:c.itemconfig(self.tiles[self.index],fill=SOFT,outline=LINE)
            self.index = i
            self.current.config(text=f'第 {i+1} 镜，共 {len(self.tiles)} 镜')
            c.itemconfig(self.tiles[i],fill=WASH,outline=GREEN)
        x = self.player.pos*self.scale
        if x<c.canvasx(0) or x>=c.canvasx(c.winfo_width()):
            c.xview_moveto(max(0,x-c.winfo_width()*.25)/self.width)
        c.coords(self.needle,x+1,0,x+1,52)


class Workbench(Home):
    board = track = None

    def prepare(self):
        if self.board:
            if not self.board.save():return False
            try:
                if read(self.board.job/'分镜.json') != self.board.baseline:
                    raise ValueError('其他窗口已修改分镜，请重新打开作品。')
            except (OSError,ValueError) as exc:
                messagebox.showerror('请重新打开作品',str(exc),parent=self.frame)
                return False
            self.board.player.close()
        elif self.editor:
            self.sync_editor()
        return True

    def replace_ok(self):
        if self.board:
            self.board.player.pause()
            for row in self.board.rows:row.modified()
            if self.board.dirty:
                answer = messagebox.askyesnocancel('保存分镜','保存刚才的分镜修改吗？\n选择「否」会放弃未保存的修改。',
                                                  parent=self.frame,default='yes')
                if answer is None or (answer and not self.board.save()):return False
            self.board.player.close()
            self.board = None
        if self.editor:self.sync_editor()
        return super().replace_ok()

    def layout(self,page):
        self.cancel_scan()
        if self.board:self.board.player.close()
        self.board = self.track = self.editor = None
        self.page = page
        for child in self.frame.winfo_children():child.destroy()
        self.frame.config(bg=WHITE)
        d = self.desk
        top = band(self.frame,padx=20,pady=9)
        if page not in ('home','busy'):
            tool(top,'arrow-left','',self.landing,hint='回到首页').pack(side='left',padx=(0,8))
        brand = label(top,' 漫影',20,INK,True)
        icon(brand,'clapperboard',GREEN,24)
        brand.pack(side='left',padx=(0,14))
        if page!='busy':
            menu(top,'',[('视频跟随',self.follow),('模型库',d.models),('使用说明',d.help),
                         ('任务记录',self.details)],name='ellipsis',hint='更多工具').pack(side='right')
            self.settings_button = tool(top,'settings-2','重开生效' if getattr(d,'restart',False) else '',d.settings,hint='设置')
            self.settings_button.pack(side='right')
            if page!='drafts':tool(top,'file-text','草稿箱',self.drafts).pack(side='right',padx=5)
            tool(top,'image','素材库',self.materials).pack(side='right',padx=5)
        self.title = label(top,'',15,SUB)
        self.title.pack(side='left',padx=6)
        tk.Frame(self.frame,bg=LINE,height=1).pack(fill='x')
        area = tk.Frame(self.frame,bg=WHITE,padx=24,pady=14)
        area.pack(fill='both',expand=True)
        return area

    def landing(self):
        if self.desk.job:
            if not self.desk.clear():return
        elif self.editor and not self.replace_ok():return
        self.novel()

    def library(self):
        if self.replace_ok():super().library()

    def story(self,sample=False):
        from story_writer import Writer
        if not self.prepare():return
        if self.page=='drafts':self.landing()
        w = Writer(self.desk)
        if sample:w.sample()
        return w

    def novel(self):
        d = self.desk
        area = self.layout('home')
        self.title.config(text='创作台')
        top = band(area,pady=6)
        label(top,'故事',21,bold=True).pack(side='left')
        label(top,'',13,SUB,textvariable=d.draft_status).pack(side='left',padx=14)
        menu(top,'导入小说',[('从小说工作台导入',d.novel_books),('打开 TXT 或 Markdown',d.load),
                           ('旧版漫影章节',d.chapter)],name='book-open').pack(side='right')
        tool(top,'plus','另写一篇',lambda:d.clear() and self.novel()).pack(side='right',padx=8)
        paper = tk.Frame(area,bg=WHITE,highlightthickness=1,highlightbackground=LINE)
        paper.pack(fill='both',expand=True)
        foot = band(paper,padx=10,pady=8)
        foot.pack(side='bottom')
        tk.Frame(paper,bg=LINE,height=1).pack(fill='x',side='bottom')
        box = self.editor = ScrolledText(paper,wrap='char',undo=True,font=(FONT,-18),fg=INK,relief='flat',
                                         height=3,width=30,padx=16,pady=14,spacing2=6,spacing3=6)
        box.pack(fill='both',expand=True)
        box.insert('1.0',self.source())
        box.edit_reset()
        placeholder = label(box,'写下故事，或粘贴一段小说…',18,'#78888e')
        placeholder.bind('<Button-1>',lambda _:box.focus_set())
        def submit():
            sync()
            if linked():self.story()
            else:d.start('plan')
        def linked():
            text = self.source()
            return script_input(text) or any('@' in s or '＠' in s for s in text.splitlines())
        go = tool(foot,'list-video','整理分镜',submit,primary=True)
        go.pack(side='right')
        tool(foot,'at-sign','添加人物',self.story,color=GREEN).pack(side='left')
        self.options = tk.Frame(foot,bg=WHITE)
        self.options.pack(side='left',padx=10)
        label(self.options,'镜头数',14,SUB).pack(side='left')
        ttk.Spinbox(self.options,from_=1,to=24,textvariable=d.count,width=3,state='readonly',
                    font=(FONT,-14)).pack(side='left',padx=8)
        def look(value):
            d.look.set(value)
            d.estimate(None)
            d.autosave.schedule()
            style.config(text=value)
        style = menu(self.options,d.look.get(),[(v,lambda name=v:look(name)) for v in PRESETS])
        style.pack(side='left')
        self.notice = label(foot,'',13,SUB)
        self.notice.pack(side='right',padx=12)
        def sync(*_):
            if self.editor is not box or d.job:return
            raw = box.get('1.0','end-1c')
            if raw != self.source():
                d.text.delete('1.0','end')
                d.text.insert('1.0',raw)
            text = raw.strip()
            if raw:placeholder.place_forget()
            else:placeholder.place(x=16,y=14)
            attached = linked()
            if attached:self.options.pack_forget()
            elif not self.options.winfo_manager():self.options.pack(side='left',padx=10)
            self.notice.config(text='请分成每段不超过 18000 字' if len(text)>18000 else f'{len(text)} 字' if text else '')
            go.config(text='选择人物图' if attached else '整理分镜',
                      state='normal' if 0<len(text)<=18000 else 'disabled')
            box.edit_modified(False)
        self.sync_editor = sync
        box.bind('<<Modified>>',lambda _:sync() if box.edit_modified() else None)
        sync()
        box.focus_set()
        recent = band(area,pady=10)
        label(recent,'最近作品',18,bold=True).pack(side='left')
        tool(recent,'chevron-right','全部作品',self.library,color=GREEN).pack(side='right')
        rail = tk.Frame(area,bg=WHITE,height=218)
        rail.pack(fill='x')
        rail.grid_propagate(False)
        self.scan(rail,False)

    def project(self):
        d = self.desk
        job = d.job
        if not (job/'分镜.json').is_file():
            super().project()
            return
        if self.board and self.board.job==job:
            for row in self.board.rows:row.modified()
            if self.board.dirty:return
        previous = self.board.active if self.board and self.board.job==job else 0
        plan = read(job/'分镜.json')
        area = self.layout('project')
        title = plan.get('title') or job.name
        self.title.config(text=title[:18]+('…' if len(title)>18 else ''))
        header = band(area,pady=2)
        if (job/'剧情草稿.json').is_file():
            tool(header,'pencil-line','修改剧情',self.story,hint='修改原稿，另存为新作品').pack(side='left')
        else:
            tool(header,'file-text','原文',lambda:d.open('原文.txt')).pack(side='left')
        tool(header,'folder-open','',lambda:d.open(''),hint='打开作品目录').pack(side='left',padx=5)
        tool(header,'video','生成动态成片',lambda:d.start('movie'),primary=True).pack(side='right')
        menu(header,'高清',[('原生768p',lambda:d.start(NATIVE_HD)),
                            ('试拍当前镜头 1080p',lambda:d.start(FULL_HD,only=self.board.active+1)),
                            ('播放试镜',lambda:d.trial(True)),('1080p二采',lambda:d.start(FULL_HD)),
                            None, *[(mode,lambda m=mode:d.start(m)) for mode in MODES[:2]]]).pack(side='right',padx=6)
        tool(header,'monitor-play','图片预演',lambda:d.start('preview'),hint='静态画面和临时配音').pack(side='right')
        menu(header,'导出',[('剪映草稿',lambda:d.start('draft')),('仅重新合成',lambda:d.start('mix')),
                          ('工作流文件',lambda:d.open('漫影画布'))]).pack(side='right',padx=6)
        lower = tk.Frame(area,bg=WHITE)
        lower.pack(side='bottom',fill='x')
        split = tk.Frame(area,bg=WHITE)
        split.pack(fill='both',expand=True,pady=(14,0))
        split.columnconfigure(0,weight=47,uniform='pane')
        split.columnconfigure(1,weight=53,uniform='pane')
        split.rowconfigure(0,weight=1)
        left = tk.Frame(split,bg=WHITE)
        left.grid(row=0,column=0,sticky='nsew',padx=(0,10))
        right = tk.Frame(split,bg=WHITE)
        right.grid(row=0,column=1,sticky='nsew',padx=(10,0))
        board = self.board = ShotList(d,left,plan)
        def mark(i):
            board.mark(i)
            if self.track:self.track.mark(i)
        def external():
            board.player.pause()
            d.open('看片.html')
        board.player = Player(right,job,board.shots,mark,external)
        self.track = Track(lower,board)
        if previous:board.select(min(previous,len(board.rows)-1))

    def details(self):
        dlg = tk.Toplevel(self.frame)
        dlg.title('任务记录')
        dlg.transient(self.desk.root)
        body = ScrolledText(dlg,wrap='char',font=(FONT,-15),padx=14,pady=10)
        body.pack(fill='both',expand=True)
        def refresh():
            body.config(state='normal')
            body.delete('1.0','end')
            body.insert('1.0',self.desk.log.get('1.0','end-1c'))
            body.config(state='disabled')
            body.see('end')
            if self.desk.busy:dlg.after(800,refresh)
        refresh()

