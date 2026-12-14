import os
import queue
from task_status import TaskStatus
from direction import script_input
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText
from pathlib import Path
from PIL import Image, ImageTk
from engines import ROOT, STOP, read, save, check_plan
from actors import LIB,STILLS,SPEECH,assets,TYPES,SYSTEM,QUIET
from engines import PRESETS,clip_range
from studio import JOBS, project, source_text, work
from daily import Daily, NAMES
from render import fingerprint_file
from resample import MODES, NATIVE_HD, FULL_HD, SIZES, produce
from config import PROJECTS

PAPER='#f3f1eb'; INK='#162732'; MUTED='#506374'; TEAL='#086e69'
PANEL='#e6ebe8'; BORDER='#d2dbd7'; SOFT_TEAL='#c9dfd8'; DISABLED='#dfe5e2'
class Desk:
    def __init__(self,root):
        self.root=root
        icon=ROOT/'lantern.ico'
        if icon.is_file():
            root.iconbitmap(str(icon))
        root.title('漫影助手  ·  本地漫剧')
        root.geometry('1040x760');root.minsize(900,620);root.configure(bg=PAPER)
        root.option_add('*Font',('Microsoft YaHei UI',10))
        self.job=None
        self.busy=False
        self.events=queue.Queue()
        self.count=tk.IntVar(value=2)
        self.buttons=[]
        self.stage_cards=[]
        self.stage_titles=[]
        self.stage_notes=[]
        top=tk.Frame(root,bg=INK,padx=26,pady=17);top.pack(fill='x')
        tk.Label(top,text='本地漫剧',bg=INK,fg='white',font=('Microsoft YaHei UI',19,'bold')).pack(side='left')
        tk.Label(top,text='    小说改编与短片创作',bg=INK,fg='#c2d2d8').pack(side='left',pady=(7,0))
        def library():
            from model_library import ModelLibrary
            ModelLibrary(root)
        def materials():
            from materials import MaterialLibrary
            from story_writer import Writer
            lib=MaterialLibrary(root)
            lib.start_writer=lambda card:Writer(self,initial_card=card)
        def follow():
            from follow_video import Follow
            Follow(root)
        link=tk.Button(top,text='视频跟随',command=follow,bg=TEAL,fg='white',relief='flat',padx=14,pady=5,cursor='hand2')
        link.pack(side='right',padx=(0,12));self.buttons.append(link)
        tk.Button(top,text='模型库',command=library,bg=TEAL,fg='white',relief='flat',padx=14,pady=5,cursor='hand2').pack(side='right',padx=16)
        assets_btn=tk.Button(top,text='素材库',command=materials,bg=TEAL,fg='white',relief='flat',padx=14,pady=5,cursor='hand2')
        assets_btn.pack(side='right');self.buttons.append(assets_btn)
        main=tk.Frame(root,bg=PAPER);main.pack(fill='both',expand=True,padx=26,pady=(14,12))
        def row(pady=0):
            f=tk.Frame(main,bg=PAPER);f.pack(fill='x',pady=pady);return f
        def btn(f,title,cmd,primary=False,lock=True):
            b=tk.Button(f,text=title,command=cmd,bg=TEAL if primary else 'white',fg='white' if primary else INK,relief='flat',bd=0,padx=12,pady=7,cursor='hand2',activebackground='#cce4dd')
            b.pack(side='left',padx=(0,8))
            if lock:self.buttons.append(b)
            return b
        def write():
            from story_writer import Writer
            Writer(self)

        overview=tk.Frame(main,bg=PAPER);overview.pack(fill='x',pady=(0,11))
        overview_left=tk.Frame(overview,bg=PAPER);overview_left.pack(side='left',fill='x',expand=True)
        self.project_label=tk.Label(overview_left,text='新作品',bg=PAPER,fg=INK,font=('Microsoft YaHei UI',15,'bold'),anchor='w')
        self.project_label.pack(anchor='w')
        self.project_hint=tk.Label(overview_left,text='从一个故事或一张人物图开始，软件会按步骤带你完成。',bg=PAPER,fg=MUTED,anchor='w')
        self.project_hint.pack(anchor='w',pady=(3,0))
        self.next_button=tk.Button(overview,text='开始写剧情',command=write,bg=TEAL,fg='white',relief='flat',bd=0,padx=18,pady=9,cursor='hand2',activebackground='#0b7c76')
        self.next_button.pack(side='right',padx=(16,0))
        self.buttons.append(self.next_button)

        stage_bar=tk.Frame(main,bg=PAPER);stage_bar.pack(fill='x',pady=(0,14))
        for index,(title,note) in enumerate((('1  准备素材','人物、场景、道具'),('2  写故事','剧情、对白、镜头'),('3  先预演','首帧、配音、构图'),('4  出成片','动态镜头与合成'))):
            card=tk.Frame(stage_bar,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=12,pady=9)
            card.pack(side='left',fill='x',expand=True,padx=(0 if index==0 else 6,0))
            title_label=tk.Label(card,text=title,bg=PANEL,fg=INK,font=('Microsoft YaHei UI',10,'bold'),anchor='w')
            title_label.pack(anchor='w')
            note_label=tk.Label(card,text=note,bg=PANEL,fg=MUTED,font=('Microsoft YaHei UI',9),anchor='w')
            note_label.pack(anchor='w',pady=(3,0))
            self.stage_cards.append(card);self.stage_titles.append(title_label);self.stage_notes.append(note_label)

        f=row()
        tk.Label(f,text='开始创作',bg=PAPER,fg=TEAL,font=('Microsoft YaHei UI',10,'bold')).pack(side='left',padx=(0,12))
        btn(f,'写剧情',write,True);btn(f,'新建',self.clear);btn(f,'导入漫影章节',self.chapter);btn(f,'导入 TXT / MD',self.load);btn(f,'继续已有作品',self.resume)
        btn(f,'使用说明',lambda:os.startfile(str(ROOT/'使用说明.txt')),lock=False)
        self.title=tk.Label(main,text='输入故事    可以粘贴小说片段，也可以直接用 @人物 写日常剧情。',anchor='w',bg=PAPER,fg=INK,font=('Microsoft YaHei UI',11,'bold'))
        self.title.pack(fill='x',pady=(12,6))
        self.text=ScrolledText(main,wrap='word',height=7,bd=0,padx=12,pady=10,undo=True,bg='white',fg=INK,spacing2=4)
        self.text.pack(fill='both',expand=True)
        self.input_hint=tk.Label(main,text='建议先准备人物和场景素材，再写“谁在什么地方做什么，说什么话”。也可以直接点击“写剧情”。',anchor='w',bg=PAPER,fg=MUTED)
        self.input_hint.pack(fill='x',pady=(5,0))
        f=row((10,8))
        tk.Label(f,text='基础设置',bg=PAPER,fg=TEAL,font=('Microsoft YaHei UI',10,'bold')).pack(side='left',padx=(0,12))
        tk.Label(f,text='镜头数  ',bg=PAPER,fg=INK).pack(side='left')
        self.spin=ttk.Spinbox(f,from_=1,to=24,width=4,textvariable=self.count,state='readonly');self.spin.pack(side='left')
        self.look=ttk.Combobox(f,state='readonly',width=10,values=PRESETS);self.look.set('小说国漫');self.look.pack(side='left',padx=(10,0));self.look.bind('<<ComboboxSelected>>',self.estimate)
        self.default_voice=ttk.Combobox(f,state='readonly',width=15,values=[SYSTEM]+list(assets(SPEECH,'wav')))
        self.default_voice.set('行舟·平静');self.default_voice.pack(side='left',padx=(6,0))
        self.label=tk.Label(f,bg=PAPER,fg=MUTED,anchor='w');self.label.pack(side='left',padx=12)
        self.count.trace_add('write',self.estimate);self.estimate()
        f=row((2,8))
        btn(f,'拆成分镜',lambda:self.start('plan'));btn(f,'编辑分镜',self.edit)
        btn(f,'首帧配音预演',lambda:self.start('preview'))
        btn(f,'仅重新合成',lambda:self.start('mix'))
        self.stop=btn(f,'停止',self.cancel,lock=False);self.stop.config(state='disabled')
        f=row((0,8))
        btn(f,'生成动态成片',lambda:self.start('movie'),True)
        tk.Label(f,text='640×352  普通 2 步，对白 4 步',bg=PAPER,fg=MUTED).pack(side='left',padx=(0,18))
        btn(f,'原生四步',lambda:self.start(MODES[0]))
        tk.Label(f,text='960×544  预演后可直接生成',bg=PAPER,fg=MUTED).pack(side='left')
        self.status=tk.StringVar(root,value='先写剧情或导入内容，下一步会显示在上方。')
        self.tracker=None
        tk.Label(main,textvariable=self.status,width=1,anchor='w',fg=TEAL,bg=PAPER).pack(fill='x',pady=(0,8))
        self.progress=ttk.Progressbar(main,mode='indeterminate');self.progress.pack(fill='x')
        self.log=ScrolledText(main,height=4,bg='#e4e9e8',fg=INK,relief='flat',bd=0,padx=10,pady=6,state='disabled',wrap='word')
        self.log.pack(fill='x',pady=(5,8))
        f=row();btn(f,'打开作品目录',lambda:self.open(''),lock=False);btn(f,'分镜看片页',lambda:self.open('看片.html'),lock=False)
        btn(f,'播放预演',lambda:self.open('预演.mp4'),lock=False);btn(f,'播放成片',lambda:self.open('成片.mp4'),lock=False)
        btn(f,'播放四步',lambda:self.play_high(MODES[0]),lock=False)
        more=tk.Frame(main,bg=PAPER)
        def toggle():
            if more.winfo_manager():
                more.pack_forget();expand.config(text='更多工具与样片 ▾')
            else:
                more.pack(fill='x');expand.config(text='收起更多工具 ▴')
                root.update_idletasks()
                if root.state()=='normal' and root.winfo_reqheight()>root.winfo_height():
                    root.geometry(f'{root.winfo_width()}x{min(root.winfo_reqheight(),root.winfo_screenheight()-80)}')
        expand=btn(f,'更多工具与样片 ▾',toggle,lock=False)
        def extra_row(pady=0):
            f=tk.Frame(more,bg=PAPER);f.pack(fill='x',pady=pady);return f
        f=extra_row((8,0));btn(f,'日常创作',lambda:Daily(self));btn(f,'查看示例',lambda:self.load_job(JOBS/'归航'))
        btn(f,'工作流文件',lambda:self.open('漫影画布'),lock=False)
        f=extra_row((8,0));btn(f,'日常样片',lambda:self.load_job(JOBS/'落叶'));btn(f,'播放快剪',lambda:os.startfile(str(JOBS/'落叶/快剪版.mp4')),lock=False);btn(f,'国漫样片',lambda:self.load_job(JOBS/'听雨三镜版'))
        btn(f,'对白样片',lambda:self.load_job(JOBS/'你的新帽子'))
        btn(f,'素材目录',lambda:os.startfile(str(LIB)),lock=False);btn(f,'配音对照',lambda:os.startfile(str(ROOT/'验收/试音/配音对照.wav')),lock=False)
        f=extra_row((8,0))
        tk.Label(f,text='960 × 544   ',bg=PAPER,fg=TEAL,font=('Microsoft YaHei UI',10,'bold')).pack(side='left')
        btn(f,'原片二采',lambda:self.start(MODES[1]))
        btn(f,'播放二采',lambda:self.play_high(MODES[1]),lock=False)
        tk.Frame(f,bg='#c6cfcd',width=1).pack(side='left',fill='y',padx=(4,12),pady=4)
        btn(f,NATIVE_HD,lambda:self.start(NATIVE_HD),True)
        btn(f,'播放768p',lambda:self.play_high(NATIVE_HD),lock=False)
        f=extra_row((6,0))
        btn(f,FULL_HD,lambda:self.start(FULL_HD),True)
        btn(f,'播放1080p',lambda:self.play_high(FULL_HD),lock=False)
        btn(f,'试一镜',lambda:self.trial(False));btn(f,'播放试镜',lambda:self.trial(True),lock=False)
        btn(f,'听雨对照',self.compare_rain,lock=False)
        tk.Label(f,text='从原生768p二采，保留原声。',bg=PAPER,fg=MUTED).pack(side='left')
        self.say('写剧情可用 @ 选角色，用“选地点”统一环境。原生四步、二采和样片已收进“更多工具与样片”。')
        self.refresh_workflow()
        root.update_idletasks()
        root.minsize(max(800,root.winfo_reqwidth()),max(550,root.winfo_reqheight()))
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.poll_timer=root.after(150,self.poll)
        root.bind('<Destroy>',lambda e:root.after_cancel(self.poll_timer) if e.widget is root else None,add='+')

    def estimate(self,*_):
        n=self.count.get()
        if self.job and (self.job/'分镜.json').is_file():
            plan=read(self.job/'分镜.json');dur=sum(clip_range(x)[1] for x in plan['shots'])/24
            tones={x.get('speaker',SYSTEM) for x in plan['shots'] if x.get('voice') not in ('对白',QUIET)}
            self.default_voice.set(('多种音色' if len(tones)>1 else next(iter(tones))) if tones else '无外配')
            self.default_voice.config(state='disabled')
            self.label.config(text=f'剪辑后 {dur:.2f} 秒    /    可逐镜修改音色和时长')
        else:
            hint={'经典二维':'系统旁白','小说国漫':'内心独白、反应与空镜','日常可爱':'动作和表情，无台词'}[self.look.get()]
            if self.look.get()=='日常可爱':self.default_voice.set('无台词');self.default_voice.config(state='disabled')
            else:
                self.default_voice.config(state='readonly')
                if (len(_)==1 or self.default_voice.get() in ('无台词','无外配','多种音色')):self.default_voice.set(SYSTEM if self.look.get()=='经典二维' else '行舟·平静')
            self.label.config(text=f'{hint}    /    约 7 到 9 分钟一镜')

    def say(self,text):
        self.log.config(state='normal');self.log.insert('end',str(text)+'\n');self.log.see('end');self.log.config(state='disabled')

    def next_step(self):
        if self.busy:return
        if not self.job:
            from story_writer import Writer
            Writer(self)
        elif not (self.job/'分镜.json').is_file():
            self.start('plan')
        elif not (self.job/'预演.mp4').is_file() or not (self.job/'首帧/01.png').is_file():
            self.start('preview')
        elif not (self.job/'成片.mp4').is_file():
            self.start('movie')
        else:
            self.open('成片.mp4')

    def refresh_workflow(self):
        if not hasattr(self,'stage_cards') or not hasattr(self,'next_button'):
            return
        plan=bool(self.job and (self.job/'分镜.json').is_file())
        preview=bool(plan and self.job and (self.job/'首帧/01.png').is_file() and (self.job/'预演.mp4').is_file())
        movie=bool(preview and self.job and (self.job/'成片.mp4').is_file())
        if not self.job:
            current=0;name='新作品';hint='从一个故事或一张人物图开始，软件会按步骤带你完成。';action='开始写剧情'
        elif not plan:
            current=1;name=self.job.name;hint='原文已经载入，下一步是生成可编辑的镜头表。';action='生成分镜'
        elif not preview:
            current=2;name=self.job.name;hint='分镜已经准备好，先预演可以检查首帧、对白和构图。';action='首帧配音预演'
        elif not movie:
            current=3;name=self.job.name;hint='预演已经完成，确认构图后再生成动态成片。';action='生成动态成片'
        else:
            current=4;name=self.job.name;hint='成片已经输出，可以播放、重新合成或继续修改分镜。';action='播放成片'
        self.project_label.config(text=name)
        self.project_hint.config(text=hint)
        self.next_button.config(text=action,command=self.next_step)
        for index,(card,title_label,note_label) in enumerate(zip(self.stage_cards,self.stage_titles,self.stage_notes)):
            if index<current:
                bg=SOFT_TEAL;fg=INK;muted='#3c665e'
            elif index==current and current<4:
                bg=TEAL;fg='white';muted='#d9efea'
            else:
                bg=DISABLED;fg=INK;muted=MUTED
            card.config(bg=bg);title_label.config(bg=bg,fg=fg);note_label.config(bg=bg,fg=muted)
        if not self.busy:
            self.status.set({0:'先准备素材或写剧情，顶部会显示下一步。',1:'可以生成分镜，也可以先点“写剧情”绑定人物和场景。',2:'先做首帧配音预演，确认静帧和台词后再生成动态镜头。',3:'预演通过后再生成动态成片，已有镜头会按缓存复用。',4:'成片已完成，修改分镜后只会重做受影响的内容。'}[current])

    def clear(self):
        if self.job:self.default_voice.set(SYSTEM if self.look.get()=='经典二维' else '行舟·平静')
        self.look.config(state='readonly');self.default_voice.config(state='readonly');self.job=None;self.spin.config(state='readonly');self.count.set(2)
        self.title.config(text='输入故事    可以粘贴小说片段，也可以直接用 @人物 写日常剧情。')
        self.text.config(state='normal');self.text.delete('1.0','end');self.text.edit_reset()
        self.refresh_workflow()

    def load(self,path=None):
        if not path:
            path=filedialog.askopenfilename(title='选取小说短段',filetypes=[('小说','*.txt *.md')])
        if path:
            try:
                text=source_text(Path(path))
                self.clear();self.text.insert('1.0',text);self.title.config(text=f'{Path(path).name}    /    {len(text)} 字，可删减后生成')
                self.refresh_workflow()
            except Exception as e:messagebox.showerror('读取失败',str(e))

    def chapter(self):
        if not PROJECTS.is_dir():return self.load()
        sources=[d for d in PROJECTS.iterdir() if d.is_dir() and (d/'store/studio-workflow/manifest.json').is_file()]
        if not sources:return self.load()
        dlg=tk.Toplevel(self.root);dlg.title('从漫影只读导入');dlg.geometry('610x480');dlg.transient(self.root);dlg.grab_set()
        select=ttk.Combobox(dlg,state='readonly',values=[d.name for d in sources]);select.current(0);select.pack(fill='x',padx=16,pady=12)
        query=tk.StringVar();ttk.Label(dlg,text='输入章号或标题筛选，双击导入。').pack(anchor='w',padx=16)
        ttk.Entry(dlg,textvariable=query).pack(fill='x',padx=16,pady=6)
        box=tk.Listbox(dlg,relief='flat',selectmode='single',activestyle='none');box.pack(fill='both',expand=True,padx=16)
        items=[];index=[]
        def search(*_):
            items.clear();box.delete(0,'end');q=query.get().strip()
            for c in index:
                row=f"{c['index']:04}    {c['title']}"
                if q in row:
                    items.append(c['id']);box.insert('end',row)
            if items:box.selection_set(0)
        def refresh(*_):
            index[:]=read(sources[select.current()]/'store/studio-workflow/manifest.json')['chapterIndex'];search()
        def choose(*_):
            if not box.curselection():return
            base=sources[select.current()]/'novel/chapters'
            chapter=(base/(items[box.curselection()[0]]+'.md')).resolve()
            if not chapter.is_relative_to(base.resolve()):return
            dlg.destroy();self.load(chapter)
        query.trace_add('write',search);select.bind('<<ComboboxSelected>>',refresh);box.bind('<Double-Button-1>',choose)
        ttk.Button(dlg,text='导入所选章节',command=choose).pack(pady=12);refresh()

    def resume(self):
        path=filedialog.askdirectory(title='选择作品文件夹',initialdir=JOBS)
        if path:self.load_job(Path(path))

    def load_job(self,job):
        if job.resolve().parent!=JOBS.resolve() or not (job/'原文.txt').is_file():
            messagebox.showerror('作品目录无效','请从作品目录选择已有项目。');return
        self.clear();self.job=job;self.text.insert('1.0',(job/'原文.txt').read_text('utf-8-sig'));self.text.config(state='disabled')
        name=job.name
        if (job/'分镜.json').is_file():
            plan=read(job/'分镜.json');name=plan.get('title') or name
            self.look.set(plan.get('look','经典二维'));self.look.config(state='disabled')
            self.count.set(len(plan['shots']));self.spin.config(state='disabled')
        self.title.config(text=f'{name}    /    {job.name}    /    续做模式，原文只读')
        self.say(f'当前作品：{job.name}。如需替换原文，请新建作品。')
        if (job/'剧情草稿.json').is_file() and (job/'分镜.json').is_file() and plan.get('story_input'):
            shots=plan['shots']
            if any(not s.get('role_names') for s in shots):
                self.say('旧分镜可能把角色名画进画面或读出动作。点「写剧情」再「另存为新作品」应用新规则，原作品保留。')
            elif len(shots)>1 and not any(s.get('chain') for s in shots) and not any(s.get('cut') for s in shots):
                self.say('这份旧分镜各镜独立生成。点「写剧情」再「另存为新作品」启用自动接拍，原作品保留。')
        self.refresh_workflow()

    def open(self,file):
        path=self.job/file if self.job else JOBS
        if (file and not self.job) or not path.exists():
            self.say('还没有这个文件，请完成相应制作步骤。');return
        os.startfile(str(path))

    def edit(self):
        if not self.job or not (self.job/'分镜.json').exists():
            self.say('先点击“拆成分镜”，或继续已有作品。');return
        dlg=tk.Toplevel(self.root);dlg.title('编辑镜头');dlg.geometry('770x710');dlg.transient(self.root);dlg.grab_set()
        plan=read(self.job/'分镜.json');shots=plan['shots'];idx=0
        head=ttk.Frame(dlg);head.pack(fill='x',padx=16,pady=12)
        pos=ttk.Label(head);pos.pack(side='left')
        voice=ttk.Combobox(head,state='readonly',values=TYPES,width=8);voice.pack(side='right')
        ttk.Label(head,text='声音模式    ').pack(side='right')
        speaker=ttk.Combobox(head,state='readonly',values=[SYSTEM]+list(assets(SPEECH,'wav')),width=17);speaker.pack(side='right',padx=(0,16))
        ttk.Label(head,text='音色  ').pack(side='right')
        def states(event=None):
            if event is not None and voice.get()==QUIET:original.set(False)
            timing_btn.config(state='normal' if voice.get()=='对白' else 'disabled')
            original_btn.config(state='normal' if voice.get()==QUIET else 'disabled')
            speaker.config(state='disabled' if voice.get() in (QUIET,'对白') else 'readonly')
        voice.bind('<<ComboboxSelected>>',states)
        original=tk.BooleanVar(dlg)
        original_btn=ttk.Checkbutton(head,text='无台词保留原声',variable=original)
        original_btn.pack(side='left',padx=10)
        thumb=ttk.Label(dlg);thumb.pack()
        edits={}
        for k,text,rows in [('frame','首帧构图',3),('action','动态与镜头',3),('line','旁白或台词',1)]:
            label=ttk.Label(dlg,text=text);label.pack(anchor='w',padx=16)
            if k=='frame':frame_label=label
            edits[k]=tk.Text(dlg,height=rows,wrap='word',bd=1,relief='solid',padx=8,pady=4);edits[k].pack(fill='x',padx=16,pady=(3,8))
        settings=ttk.Frame(dlg);settings.pack(fill='x',padx=16,pady=4)
        ref=ttk.Combobox(settings,state='readonly',width=4);ttk.Label(settings,text='参考镜号，0 为独立构图  ').pack(side='left');ref.pack(side='left')
        flag=tk.BooleanVar();ttk.Checkbutton(settings,text='下次重新生成本镜视频',variable=flag).pack(side='right')
        asset=ttk.Combobox(settings,state='readonly',values=['跟随镜号']+list(assets(STILLS,'png')),width=18)
        ttk.Label(settings,text='  基准图  ').pack(side='left');asset.pack(side='left')
        pending={}
        def update_assets():
            s=shots[idx];choices=['跟随镜号']+list(assets(STILLS,'png'))
            key=s.get('asset') or '跟随镜号'
            if key.startswith('素材:'):
                key='素材：'+str(s.get('asset_name') or '作品参考图')
                while key in choices:key+='（本镜）'
                choices.append(key)
            asset.config(values=choices);asset.set(key)
        def append_text(card):
            if card['kind']=='人物' and not card['detail'].strip():raise ValueError('这张人物卡还没有外观描述，请补充描述或直接使用图片。')
            text='，'.join(filter(None,[card['kind'],card['name'] if card['kind']!='人物' else '',' '.join(card['detail'].splitlines())]))
            box=edits['frame'];old=box.get('1.0','end-1c')
            if text not in old.splitlines():box.insert('end',('\n' if old else '')+text)
            box.see('end')
        def apply_card(card):
            import hashlib
            from materials import shot_image
            data=shot_image(card,edits['frame'].get('1.0','end-1c'))
            if data is None:return append_text(card)
            key='素材:'+hashlib.sha256(data).hexdigest()
            pending[key]=data
            shots[idx].update(asset=key,asset_name=card['name'],asset_kind=card['kind'],asset_detail=' '.join(card['detail'].splitlines()))
            update_assets();sync_model()
        def pick_card():
            from materials import MaterialLibrary
            MaterialLibrary(dlg,apply=apply_card,text_only=append_text)
        picker=ttk.Button(settings,text='选素材',width=7,command=pick_card);picker.pack(side='left',padx=5)
        timing=ttk.Frame(dlg);timing.pack(fill='x',padx=16,pady=6)
        def frame_entry(label):
            ttk.Label(timing,text=label).pack(side='left');v=tk.StringVar(value='0')
            ttk.Entry(timing,textvariable=v,width=5).pack(side='left',padx=6);return v
        start=frame_entry('入点帧');duration=frame_entry('保留帧数')
        ttk.Label(timing,text='每秒 24 帧，保留 0 代表用到结尾。对白用视频原声。').pack(side='left')
        effects=ttk.Frame(dlg);effects.pack(fill='x',padx=16,pady=2)
        motion=tk.BooleanVar(dlg);ttk.Checkbutton(effects,text='动作连贯修复 LoRA',variable=motion).pack(side='left')
        talk=ttk.Combobox(effects,values=NAMES[:2],width=8,state='disabled');talk.pack(side='right')
        cast=ttk.Label(effects);cast.pack(side='right',padx=6)
        def subtitle():
            paths=[('普通版',self.job),('原生四步',self.job/'高分采样'/MODES[0]),(NATIVE_HD,self.job/'高分采样'/NATIVE_HD)]
            sources={label:p/'视频'/f'{idx+1:02}.mp4' for label,p in paths if (p/'视频'/f'{idx+1:02}.mp4').is_file()}
            if not sources:
                messagebox.showinfo('对白字幕','先生成动态镜头，再按未剪原片校准字幕。',parent=dlg);return
            s=shots[idx];window=tk.Toplevel(dlg);window.title('按原声校准对白字幕');window.transient(dlg);window.grab_set()
            body=ttk.Frame(window,padding=16);body.pack()
            ttk.Label(body,text='原片从第 0 帧开始，每秒 24 帧，结束帧不含在内。\n两栏留空可恢复默认，二采沿用对应原声的时间。').grid(row=0,column=0,columnspan=4,sticky='w',pady=6)
            src=ttk.Combobox(body,values=list(sources),state='readonly',width=12);src.current(0);src.grid(row=1,column=0,columnspan=2,sticky='w')
            ttk.Button(body,text='播放未剪原片',command=lambda:os.startfile(str(sources[src.get()]))).grid(row=1,column=2,columnspan=2,pady=6)
            fields=[]
            for k,t in enumerate(('开始帧','结束帧')):
                ttk.Label(body,text=t).grid(row=2,column=k*2);entry=ttk.Entry(body,width=8);entry.grid(row=2,column=2*k+1);fields.append(entry)
            def fill(*_):
                pair=s.get('caption_timing',{}).get(fingerprint_file(sources[src.get()]),('',''))
                for e,x in zip(fields,pair):e.delete(0,'end');e.insert(0,str(x))
            def close_timing():window.destroy();dlg.grab_set()
            def apply_timing():
                key=fingerprint_file(sources[src.get()]);values=[e.get().strip() for e in fields]
                if any(values):
                    try:
                        a,b=map(int,values)
                        if not 0<=a<b<=158:raise ValueError
                    except ValueError:
                        messagebox.showerror('字幕范围','请填 0 到 158 的整数，结束帧大于开始帧。',parent=window);return
                    s.setdefault('caption_timing',{})[key]=[a,b]
                else:
                    s.get('caption_timing',{}).pop(key,None)
                    if not s.get('caption_timing'):s.pop('caption_timing',None)
                close_timing()
            src.bind('<<ComboboxSelected>>',fill);fill();window.protocol('WM_DELETE_WINDOW',close_timing)
            ttk.Button(body,text='应用，返回后请保存全部修改',command=apply_timing).grid(row=3,column=0,columnspan=4,pady=(12,0))
        timing_btn=ttk.Button(effects,text='对白字幕',command=subtitle);timing_btn.pack(side='left',padx=8)
        turbo=tk.BooleanVar(dlg)
        model_btn=ttk.Checkbutton(effects,text='MOSS Turbo 10 步',variable=turbo)
        model_btn.pack(side='left',padx=4)
        def sync_model(*_):
            independent=(not shots[idx].get('still_mode') and ref.get()=='0' and asset.get()=='跟随镜号'
                         and not (self.job/'指定首帧'/f'{idx+1:02}.png').is_file())
            model_btn.config(state='normal' if independent else 'disabled')
            if not independent:turbo.set(False)
        ref.bind('<<ComboboxSelected>>',sync_model)
        asset.bind('<<ComboboxSelected>>',sync_model)
        requested=set()
        def collect():
            try:first,length=int(start.get()),int(duration.get())
            except ValueError:
                messagebox.showerror('剪辑范围','入点和时长请输入整数帧。',parent=dlg);return False
            s=shots[idx];s.update({k:v.get('1.0','end').strip() for k,v in edits.items()});s.update(voice=voice.get(),ref=int(ref.get()))
            if s['voice']==QUIET and original.get()!=(float(s.get('ambience',.09))>0):
                s['ambience']=.65 if original.get() else 0
            s.update(in_frame=first,frames=length,speaker=speaker.get())
            if not (s.get('asset','').startswith('素材:') and asset.current()==len(asset['values'])-1):
                s['asset']='' if asset.get()=='跟随镜号' else asset.get()
                for field in ('asset_name','asset_kind','asset_detail'):s.pop(field,None)
            sync_model()
            if turbo.get():s['image_model']='moss10'
            else:s.pop('image_model',None)
            if motion.get():s['motion_repair']=True
            else:s.pop('motion_repair',None)
            if s.get('cast_a'):s['talker']=('B' if talk.current()==1 else 'A') if s['voice']=='对白' else ''
            try:clip_range(s)
            except ValueError as exc:
                messagebox.showerror('剪辑范围',str(exc),parent=dlg);return False
            if flag.get():requested.add(idx)
            else:requested.discard(idx)
            return True
        def show(i):
            nonlocal idx
            idx=i;s=shots[i];pos.config(text=f'第 {i+1} 镜，共 {len(shots)} 镜')
            frame_label.config(text='结束构图，起点取上一镜剪出的最后一帧' if s.get('chain') else '首帧构图')
            file=self.job/'首帧'/f'{i+1:02}.png'
            if file.is_file():
                with Image.open(file) as im:
                    im.thumbnail((260,144));thumb.image=ImageTk.PhotoImage(im);thumb.config(image=thumb.image,text='')
            else:thumb.config(image='',text='生成预演后可查看首帧')
            for k,v in edits.items():
                v.configure(state='normal');v.delete('1.0','end');v.insert('1.0',s.get(k,''))
            if s.get('still_mode') in ('direct','reuse'):edits['frame'].configure(state='disabled')
            original.set(float(s.get('ambience',.09))>0)
            voice.set(s.get('voice','旁白'));ref.config(values=list(range(i+1)));ref.set(s.get('ref',0));flag.set(i in requested)
            speaker.set(s.get('speaker','小橘·开心' if plan.get('look')=='日常可爱' else '行舟·平静' if plan.get('look')=='小说国漫' else SYSTEM));update_assets();states()
            start.set(s.get('in_frame',0));duration.set(s.get('frames',0));motion.set(s.get('motion_repair',False))
            turbo.set(s.get('image_model')=='moss10');sync_model()
            fixed=bool(s.get('still_mode'));ref.configure(state='disabled' if fixed else 'readonly');asset.configure(state='disabled' if fixed else 'readonly')
            picker.config(state='disabled' if fixed or (self.job/'指定首帧'/f'{i+1:02}.png').is_file() else 'normal')
            a,b=s.get('role_names') or (s.get('cast_a',''),s.get('cast_b',''))
            talk.config(values=[a[:8]+'说话',b[:8]+'说话'] if b else NAMES[:2])
            talk.current(1 if s.get('talker')=='B' else 0);talk.configure(state='readonly' if b else 'disabled')
            cast.configure(text=('甲 '+a[:10]+('，乙 '+b[:10] if b else '')) if fixed else '')
        def turn(delta):
            if collect():show((idx+delta)%len(shots))
        def commit():
            if not collect():return
            try:
                check_plan(plan)
                if pending:
                    from materials import save_shot_images
                    save_shot_images(self.job,shots,pending)
            except (ValueError,OSError) as e:messagebox.showerror('分镜待修正',str(e),parent=dlg);return
            for i in requested:shots[i]['seed']=int(shots[i].get('seed',21208+i))+1
            file=self.job/'分镜.json';save(self.job/'上次分镜.json',read(file));save(file,plan)
            dlg.destroy();self.estimate();self.say('分镜已保存。点击生成动态成片将只重做受影响的素材。')
        def add_still():
            source=self.job/'首帧'/f'{idx+1:02}.png'
            if not source.is_file():messagebox.showinfo('保存基准图','请先生成预演，再选择通过的首帧。',parent=dlg);return
            name=simpledialog.askstring('保存基准图','名称，例如小橘·雨衣。会保存当前已生成的首帧。',parent=dlg)
            if not name:return
            name=name.strip()
            if not name or any(c in name for c in '/\\:*?"<>|') or name.endswith('.') or len(name)>65:
                messagebox.showerror('名称无效','请使用简短的文件名。',parent=dlg);return
            path=STILLS/(name+'.png')
            try:
                data=source.read_bytes()
                with path.open('xb') as out:out.write(data)
            except FileExistsError:messagebox.showinfo('同名基准图已存在','请换个名字，旧版会保留。',parent=dlg);return
            except OSError as exc:messagebox.showerror('无法保存',str(exc),parent=dlg);return
            chosen=asset.get();update_assets();asset.set(chosen)
            messagebox.showinfo('已入库','其他镜头和新作品都能选择这张基准图。',parent=dlg)
        def raw_clip():
            source=self.job/'视频'/f'{idx+1:02}.mp4'
            if source.is_file():os.startfile(str(source))
            else:messagebox.showinfo('逐镜看片','请先生成动态成片，原片会保留剪掉的动作。',parent=dlg)
        nav=ttk.Frame(dlg);nav.pack(fill='x',padx=16,pady=12)
        ttk.Button(nav,text='上一镜',command=lambda:turn(-1)).pack(side='left');ttk.Button(nav,text='下一镜',command=lambda:turn(1)).pack(side='left')
        ttk.Button(nav,text='把当前首帧存为基准图',command=add_still).pack(side='left',padx=10)
        ttk.Button(nav,text='播放未剪原片',command=raw_clip).pack(side='left')
        ttk.Button(nav,text='保存全部修改',command=commit).pack(side='right');show(0)

    def compare_rain(self):
        path=JOBS/'听雨三镜版/高分采样'/FULL_HD/'768与1080同步对照.mp4'
        if not path.is_file():self.say('听雨样片的同步对照文件已移走。');return
        os.startfile(str(path))

    def play_high(self,mode):
        if not self.job:
            self.say('请先载入作品。');return
        result=self.job/'高分采样'/mode/'成片.mp4'
        if not result.is_file():
            self.say(f'还没有{mode}成片。');return
        if (self.job/'分镜.json').stat().st_mtime_ns>result.stat().st_mtime_ns:
            self.say('分镜已有修改，当前播放的是上次完成的版本。')
        os.startfile(str(result))

    def trial(self,play):
        if not self.job or not (self.job/'分镜.json').is_file():
            self.say('请先载入完成原生768p的作品。');return
        n=len(read(self.job/'分镜.json')['shots'])
        i=1 if n==1 else simpledialog.askinteger('播放试镜' if play else '试一镜',f'选择镜号，1 到 {n}。',parent=self.root,minvalue=1,maxvalue=n,initialvalue=1)
        if i is None:return
        if play:
            trial=f'高分采样/{FULL_HD}/试镜/{i:02}.mp4'
            path=self.job/trial
            if path.is_file() and any(p.is_file() and p.stat().st_mtime_ns>path.stat().st_mtime_ns for p in
                    (self.job/'分镜.json',self.job/'高分采样'/NATIVE_HD/'视频'/path.name,path.parents[1]/'视频'/path.name)):
                self.say('分镜或素材有更新，正在播放上次保存的试镜。')
            self.open(trial)
        else:self.start(FULL_HD,only=i)

    def start(self,mode,*,only=None):
        if self.busy:return
        n=self.count.get()
        if mode in MODES:
            stem=f'{only or 1:02}'
            if not self.job or not (self.job/'分镜.json').is_file() or not (self.job/'首帧'/f'{stem}.png').is_file():
                self.say('请先完成首帧配音预演。');return
            if mode==MODES[1] and not (self.job/'视频/01.mp4').is_file():
                self.say('原片二采需要普通版动态镜头，请先生成动态成片。');return
            desc=('从首帧重新生成，动作和环境声可能变化。' if mode!=MODES[1] else
                  '用普通版未剪镜头重新采样，保留原声，动作可能微调。')
            width,height=SIZES[mode]
            if mode==FULL_HD:
                if not (self.job/'高分采样'/NATIVE_HD/'视频'/f'{stem}.mp4').is_file():
                    self.say('请先生成原生768p。1080p二采需要未剪镜头。');return
                width,height=1920,1080
                desc='从原生768p逐镜回编，重采末两步，使用原生768p音轨。细节、动作、嘴形可能变化。\n124 帧实测约 18 到 19 分钟一镜，建议先试一镜。对白 158 帧的高分流程尚未实测。'
            if mode==MODES[0]:desc+='\n本机曾仅剩约 24 MB 可用内存，请先关闭其他大内存任务。'
            if mode==NATIVE_HD:desc+='\n四步原生采样。已测试 124 帧非对白镜头，首镜约 9 分钟。'
            scope=f'只试第 {only} 镜，保留完整动作和原声，不叠字幕和外配' if only else f'共 {n} 镜'
            if not messagebox.askokcancel(mode,f'{desc}\n{scope}，{width}×{height}，另存到高分采样文件夹。\n将大量占用显存和内存，是否继续？'):return
        if mode=='mix' and not self.job:
            self.say('请先继续一个已有动态素材的作品。');return
        if mode in ('preview','movie'):
            what='分镜、首帧与静帧配音预演' if mode=='preview' else '分镜、首帧、动态镜头与成片'
            if not messagebox.askokcancel('确认本机制作',f'本次共 {n} 镜，制作{what}。\n已有内容会复用。请先确认没有其他任务占用显卡。\n制作时会大量使用显存与内存，是否继续？'):return
        if mode=='plan' and self.job and (self.job/'分镜.json').is_file():
            self.say('本作品已有分镜，请编辑分镜。若要重新拆镜，请复制原文后新建作品。');return
        if not self.job:
            text=self.text.get('1.0','end')
            if script_input(text):
                self.say('检测到 @角色。点「写剧情」绑定图片，文字会带入新窗口。');return
            try:self.load_job(project(text));self.count.set(n)
            except Exception as exc:messagebox.showerror('检查原文',str(exc));return
        look=self.look.get();self.look.config(state='disabled')
        speaker=self.default_voice.get();self.default_voice.config(state='disabled')
        self.tracker=TaskStatus();self.status.set(self.tracker.text())
        self.busy=True;STOP.clear();self.progress.configure(mode='indeterminate',value=0,maximum=100);self.progress.start(15);self.stop.config(state='normal');self.spin.config(state='disabled')
        for b in self.buttons:b.config(state='disabled')
        def notify(msg):self.events.put(msg)
        notify.live=self.events.put
        def task():
            try:
                if mode in MODES:produce(self.job,mode,notify,only=only)
                else:work(self.job,mode,n,notify,look,speaker)
            except InterruptedError as exc:self.events.put(str(exc))
            except Exception as exc:
                save(self.job/'报错.txt',traceback.format_exc());self.events.put('制作暂停，'+str(exc).rstrip('。')+'。已保存报错.txt')
            finally:self.events.put(None)
        threading.Thread(target=task,daemon=False).start()

    def poll(self):
        while not self.events.empty():
            msg=self.events.get()
            if msg is not None:
                if not isinstance(msg,tuple):self.say(msg)
                self.tracker.feed(msg)
                if self.tracker.steps:
                    current,total=self.tracker.steps
                    self.progress.stop();self.progress.config(mode='determinate',maximum=total,value=current)
                elif str(self.progress['mode'])!='indeterminate':
                    self.progress.config(mode='indeterminate',maximum=100,value=0);self.progress.start(15)
                continue
            self.status.set(self.tracker.text(done=True))
            self.busy=False;self.stop.config(state='disabled');self.progress.stop()
            self.progress.config(mode='determinate',maximum=100,value=100 if self.tracker.result=='完成' else 0)
            for b in self.buttons:b.config(state='normal')
            if not (self.job/'分镜.json').exists():self.spin.config(state='readonly');self.look.config(state='readonly');self.estimate()
            else:
                try:self.count.set(len(read(self.job/'分镜.json')['shots']))
                except ValueError:pass
        if self.busy:
            current=self.tracker.text()
            if current!=self.status.get():self.status.set(current)
        self.poll_timer=self.root.after(150,self.poll)

    def cancel(self):
        STOP.set();self.tracker.label='等待安全停止';self.say('将在当前安全停止点退出，请等待本次引擎释放。')

    def close(self):
        if self.busy:
            if messagebox.askyesno('任务运行中','要停止本次制作吗？释放显存后可关闭。'):self.cancel()
        else:self.root.destroy()


if __name__=='__main__':
    root=tk.Tk();Desk(root);root.mainloop()
