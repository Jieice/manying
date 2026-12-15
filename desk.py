import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
import config
from setup_desk import Setup, check_python, inspect_async
if __name__=='__main__':check_python()

import os
from copy import deepcopy
import queue
from task_status import TaskStatus
from drafts import Autosave, Draft
from direction import script_input, set_talker
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText
from PIL import Image, ImageTk
from engines import ROOT, STOP, read, save, check_plan
from actors import voice_files,LIB,STILLS,SPEECH,assets,TYPES,SYSTEM,QUIET
from engines import PRESETS,clip_range,source_range
from studio import JOBS, project, source_text, work, store_plan
from daily import Daily, NAMES
from render import fingerprint_file,actor_files
from resample import MODES, NATIVE_HD, FULL_HD, SIZES, produce
from config import PROJECTS

PAPER='#f3f1eb'; INK='#162732'; MUTED='#506374'; TEAL='#086e69'
PANEL='#e6ebe8'; BORDER='#d2dbd7'; SOFT_TEAL='#c9dfd8'; DISABLED='#dfe5e2'
class Desk:
    def __init__(self,root,classic=False):
        self.classic=classic
        self.root=root
        icon=ROOT/'lantern.ico'
        if icon.is_file():
            root.iconbitmap(str(icon))
        root.title('漫影创作台')
        root.geometry(f'{min(1040,root.winfo_screenwidth()-40)}x{min(760,root.winfo_screenheight()-90)}');root.minsize(900,620);root.configure(bg=PAPER)
        root.option_add('*Font',('Microsoft YaHei UI',10))
        self.job=None
        self.busy=False
        self.events=queue.Queue()
        self.count=tk.IntVar(value=2)
        self.buttons=[]
        self.stage_cards=[]
        self.stage_titles=[]
        self.stage_notes=[]
        top=tk.Frame(root,bg=INK,padx=20,pady=9);top.pack(fill='x')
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
        self.setup_button=tk.Button(top,text='环境设置',command=self.settings,bg=INK,fg='white',relief='flat',padx=8,pady=5,cursor='hand2')
        self.setup_button.pack(side='right')
        tk.Button(top,text='简易模式',command=lambda:self.home.show(),bg=INK,fg='white',relief='flat',padx=9,pady=5,cursor='hand2').pack(side='right')
        link=tk.Button(top,text='视频跟随',command=follow,bg=TEAL,fg='white',relief='flat',padx=14,pady=5,cursor='hand2')
        link.pack(side='right',padx=(0,12));self.buttons.append(link)
        tk.Button(top,text='模型库',command=library,bg=TEAL,fg='white',relief='flat',padx=14,pady=5,cursor='hand2').pack(side='right',padx=16)
        assets_btn=tk.Button(top,text='素材库',command=materials,bg=TEAL,fg='white',relief='flat',padx=14,pady=5,cursor='hand2')
        assets_btn.pack(side='right');self.buttons.append(assets_btn)
        main=tk.Frame(root,bg=PAPER);main.pack(fill='both',expand=True,padx=20,pady=(9,8))
        def row(pady=0):
            f=tk.Frame(main,bg=PAPER);f.pack(fill='x',pady=pady);return f
        def btn(f,title,cmd,primary=False,lock=True):
            b=tk.Button(f,text=title,command=cmd,bg=TEAL if primary else 'white',fg='white' if primary else INK,relief='flat',bd=0,padx=10,pady=5,cursor='hand2',activebackground='#cce4dd')
            b.pack(side='left',padx=(0,8))
            if lock:self.buttons.append(b)
            return b
        def write():
            from story_writer import Writer
            Writer(self)

        self.write=write
        overview=tk.Frame(main,bg=PAPER);overview.pack(fill='x',pady=(0,7))
        overview_left=tk.Frame(overview,bg=PAPER);overview_left.pack(side='left',fill='x',expand=True)
        self.project_label=tk.Label(overview_left,text='新作品',bg=PAPER,fg=INK,font=('Microsoft YaHei UI',15,'bold'),anchor='w')
        self.project_label.pack(anchor='w')
        self.project_hint=tk.Label(overview_left,text='从一个故事或一张人物图开始，软件会按步骤带你完成。',bg=PAPER,fg=MUTED,anchor='w')
        self.project_hint.pack(anchor='w',pady=(3,0))
        self.next_button=tk.Button(overview,text='开始写剧情',command=self.next_step,bg=TEAL,fg='white',relief='flat',bd=0,padx=18,pady=9,cursor='hand2',activebackground='#0b7c76')
        self.next_button.pack(side='right',padx=(16,0))
        self.buttons.append(self.next_button)

        stage_bar=tk.Frame(main,bg=PAPER);stage_bar.pack(fill='x',pady=(0,8))
        for index,(title,note) in enumerate((('1  准备素材','人物、场景、道具'),('2  写故事','剧情、对白、镜头'),('3  静帧预演','可选，检查构图和声音'),('4  出成片','动态镜头与合成'))):
            card=tk.Frame(stage_bar,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=12,pady=6)
            card.pack(side='left',fill='x',expand=True,padx=(0 if index==0 else 6,0))
            title_label=tk.Label(card,text=title,bg=PANEL,fg=INK,font=('Microsoft YaHei UI',10,'bold'),anchor='w')
            title_label.pack(anchor='w')
            note_label=tk.Label(card,text=note,bg=PANEL,fg=MUTED,font=('Microsoft YaHei UI',9),anchor='w')
            note_label.pack(anchor='w',pady=(3,0))
            action=(materials,lambda:self.edit() if self.job and (self.job/'分镜.json').is_file() else self.next_step(),
                    lambda:self.start('preview'),lambda:self.start('movie'))[index]
            for widget in (card,title_label,note_label):
                widget.config(cursor='hand2')
                widget.bind('<Button-1>',lambda e,run=action:run() if not self.busy else None)
            self.stage_cards.append(card);self.stage_titles.append(title_label);self.stage_notes.append(note_label)

        f=row()
        tk.Label(f,text='开始创作',bg=PAPER,fg=TEAL,font=('Microsoft YaHei UI',10,'bold')).pack(side='left',padx=(0,12))
        btn(f,'写剧情',write,True);btn(f,'新建',self.clear);btn(f,'导入漫影章节',self.chapter);btn(f,'导入 TXT / MD',self.load);btn(f,'继续已有作品',self.resume)
        btn(f,'使用说明',self.help,lock=False)
        self.title=tk.Label(main,text='输入故事    可以粘贴小说片段，也可以直接用 @人物 写日常剧情。',anchor='w',bg=PAPER,fg=INK,font=('Microsoft YaHei UI',11,'bold'))
        self.title.pack(fill='x',pady=(6,4))
        workspace=tk.Frame(main,bg=PAPER)
        self.text=ScrolledText(workspace,wrap='word',height=4,width=40,bd=0,padx=12,pady=10,undo=True,bg='white',fg=INK,spacing2=4)
        self.text.pack(fill='both',expand=True)
        self.input_hint=tk.Label(main,text='',anchor='w',bg=PAPER,fg=MUTED)
        self.input_hint.pack(fill='x',pady=(5,0))
        f=row((10,8))
        tk.Label(f,text='基础设置',bg=PAPER,fg=TEAL,font=('Microsoft YaHei UI',10,'bold')).pack(side='left',padx=(0,12))
        tk.Label(f,text='镜头数  ',bg=PAPER,fg=INK).pack(side='left')
        self.spin=ttk.Spinbox(f,from_=1,to=24,width=4,textvariable=self.count,state='readonly');self.spin.pack(side='left')
        self.look=ttk.Combobox(f,state='readonly',width=10,values=PRESETS);self.look.set('小说国漫');self.look.pack(side='left',padx=(10,0));self.look.bind('<<ComboboxSelected>>',self.estimate)
        self.default_voice=ttk.Combobox(f,state='readonly',width=15,values=[SYSTEM]+list(assets(SPEECH,'wav')))
        self.novel_voice='行舟·平静' if all(p.is_file() for p in (*voice_files(config.VOICE_BASE),SPEECH/'行舟·平静.wav',SPEECH/'行舟·平静.txt')) else SYSTEM
        self.default_voice.set(self.novel_voice);self.default_voice.pack(side='left',padx=(6,0))
        self.label=tk.Label(f,bg=PAPER,fg=MUTED,anchor='w');self.label.pack(side='left',padx=12)
        self.count.trace_add('write',self.estimate);self.estimate()
        f=row((2,7))
        btn(f,'拆成分镜',lambda:self.start('plan'));btn(f,'编辑分镜',self.edit)
        btn(f,'首帧配音预演',lambda:self.start('preview'))
        btn(f,'生成动态成片',lambda:self.start('movie'),True)
        btn(f,'仅重新合成',lambda:self.start('mix'))
        self.stop=btn(f,'停止',self.cancel,lock=False);self.stop.config(state='disabled')
        self.status=tk.StringVar(root,value='可以先预演静帧和声音，也可以直接生成动态成片。')
        self.tracker=None
        tk.Label(main,textvariable=self.status,width=1,anchor='w',fg=TEAL,bg=PAPER).pack(fill='x',pady=(0,4))
        self.progress=ttk.Progressbar(main,mode='determinate');self.progress.pack(fill='x')
        f=row((8,0));btn(f,'打开作品目录',lambda:self.open(''),lock=False);btn(f,'分镜看片页',lambda:self.open('看片.html'),lock=False)
        btn(f,'播放预演',lambda:self.open('预演.mp4'),lock=False);btn(f,'播放成片',lambda:self.open('成片.mp4'),lock=False)
        btn(f,'导出剪映草稿',lambda:self.start('draft'))
        more=tk.Frame(workspace,bg=PAPER)
        self.log=ScrolledText(workspace,height=4,bg='#e4e9e8',fg=INK,relief='flat',bd=0,padx=10,pady=6,state='disabled',wrap='word')
        def switch(panel):
            for item in (self.text,more,self.log):item.pack_forget()
            panel.pack(fill='both',expand=True)
            expand.config(text='收起更多工具 ▴' if panel is more else '更多工具与样片 ▾')
            details.config(text='返回原文' if panel is self.log else '任务日志')
            self.input_hint.config(text='点击“返回原文”继续编辑。' if panel is self.log else
                                   '高级采样另存到作品目录，普通成片和预演保持不变。' if panel is more else
                                   '预演只看静帧和声音。生成动态成片会自动补齐前面的步骤，可直接点击。')
            self.title.config(text='任务日志' if panel is self.log else '更多工具与样片' if panel is more else self.story_title)
            if panel is self.log:self.log.see('end')
        self.show_input=lambda:switch(self.text)
        self.show_log=lambda:switch(self.log)
        details=btn(f,'任务日志',lambda:switch(self.text if self.log.frame.winfo_manager() else self.log),lock=False)
        expand=btn(f,'更多工具与样片 ▾',lambda:switch(self.text if more.winfo_manager() else more),lock=False)
        def extra_row(pady=0):
            f=tk.Frame(more,bg=PAPER);f.pack(fill='x',pady=pady);return f
        f=extra_row();btn(f,'小说工作台',self.novel_books);btn(f,'日常创作',lambda:Daily(self));btn(f,'工作流文件',lambda:self.open('漫影画布'),lock=False)
        if LIB.is_dir():btn(f,'素材目录',lambda:os.startfile(str(LIB)),lock=False)
        if (ROOT/'验收/试音/配音对照.wav').is_file():btn(f,'配音对照',lambda:os.startfile(str(ROOT/'验收/试音/配音对照.wav')),lock=False)
        samples=[(label,JOBS/name) for label,name in [('查看示例','归航'),('日常样片','落叶'),('国漫样片','听雨三镜版'),('对白样片','你的新帽子')] if (JOBS/name/'原文.txt').is_file()]
        if samples:
            f=extra_row(2)
            for label,path in samples:btn(f,label,lambda p=path:self.load_job(p))
            if (JOBS/'落叶/快剪版.mp4').is_file():btn(f,'播放快剪',lambda:os.startfile(str(JOBS/'落叶/快剪版.mp4')),lock=False)
            if (JOBS/'听雨三镜版/高分采样'/FULL_HD/'768与1080同步对照.mp4').is_file():btn(f,'听雨对照',self.compare_rain,lock=False)
        f=extra_row(2)
        btn(f,'原生四步',lambda:self.start(MODES[0]));btn(f,'播放四步',lambda:self.play_high(MODES[0]),lock=False)
        btn(f,'原片二采',lambda:self.start(MODES[1]));btn(f,'播放二采',lambda:self.play_high(MODES[1]),lock=False)
        tk.Label(f,text='960 × 544',bg=PAPER,fg=TEAL).pack(side='left')
        f=extra_row(2)
        btn(f,NATIVE_HD,lambda:self.start(NATIVE_HD),True);btn(f,'播放768p',lambda:self.play_high(NATIVE_HD),lock=False)
        btn(f,FULL_HD,lambda:self.start(FULL_HD),True);btn(f,'播放1080p',lambda:self.play_high(FULL_HD),lock=False)
        btn(f,'试一镜',lambda:self.trial(False));btn(f,'播放试镜',lambda:self.trial(True),lock=False)
        self.story_title=self.title.cget('text')
        self.show_input()
        self.draft_status=tk.StringVar(root)
        self.autosave=Autosave(root,Draft(JOBS,'小说'),self.novel_snapshot,self.draft_status)
        self.count.trace_add('write',self.autosave.schedule)
        for field in (self.look,self.default_voice):field.bind('<<ComboboxSelected>>',self.autosave.schedule,add='+')
        self.text.bind('<<Modified>>',self.on_input)
        self.refresh_workflow()
        workspace.pack(fill='both',expand=True,before=self.input_hint)
        root.update_idletasks()
        root.minsize(max(900,root.winfo_reqwidth()),max(620,root.winfo_reqheight()-workspace.winfo_reqheight()+more.winfo_reqheight()))
        self.models=library
        if classic:
            from home import Home
        else:
            from workbench import Workbench as Home
            root.geometry(f'{min(1240,root.winfo_screenwidth()-40)}x{min(820,root.winfo_screenheight()-90)}')
        self.home=Home(self,top,main,JOBS,materials,follow)
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.poll_timer=root.after(150,self.poll)
        def cleanup(event):
            if event.widget is root:
                self.home.cancel_scan()
                root.after_cancel(self.poll_timer)
        root.bind('<Destroy>',cleanup,add='+')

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
                if (len(_)==1 or self.default_voice.get() in ('无台词','无外配','多种音色')):self.default_voice.set(SYSTEM if self.look.get()=='经典二维' else self.novel_voice)
            self.label.config(text=hint)

    def say(self,text):
        if not self.busy:self.status.set(str(text).splitlines()[0][:52] if text else '')
        self.log.config(state='normal');self.log.insert('end',str(text)+'\n');self.log.see('end');self.log.config(state='disabled')

    def begin_setup(self):
        raw,_,error=config.load_local()
        first=raw is None and not error
        if first:
            try:config.write_local(dict.fromkeys(config.ENV,''),None)
            except (OSError,ValueError) as exc:self.say(f'未写入初始配置，{exc}')
        if error:self.settings()
        elif first:
            from home import button, label
            win=tk.Toplevel(self.root);win.title('欢迎使用漫影');win.transient(self.root);win.grab_set()
            win.configure(bg=PAPER,padx=26,pady=24)
            label(win,'从一张人物图开始',24,INK,True).pack(anchor='w')
            label(win,'点「暂不设置」就能写故事、选人物、试排镜头。\n需要自动拆镜或做视频时，再到右上角「设置」检查本机引擎。',16,wraplength=500).pack(pady=18)
            def configure():
                win.destroy();self.settings(first=True)
            button(win,'暂不设置',win.destroy,True).pack(side='right')
            button(win,'现在设置',configure).pack(side='right',padx=10)
        self.update_setup(False)

    def settings(self,first=False):
        return Setup(self.root,self.update_setup,first)

    def update_setup(self,restart):
        self.restart=restart
        if restart:
            if self.home.visible() and self.home.page!='busy':self.home.settings_button.config(text='设置（重开生效）')
            self.setup_button.config(text='环境设置 · 重开生效')
            self.say('已保存设置。重开漫影后使用新路径，当前任务不受影响。')
            return
        def report(result):
            if self.restart:return
            missing=sum(bool(x) for x in result.values())
            self.setup_button.config(text='环境设置'+(f' · {missing} 项待补' if missing else ' · 已检查'))
        inspect_async(self.root,config.ACTIVE,report)

    def help(self):
        doc=ROOT/'使用说明.txt'
        if doc.is_file():return os.startfile(str(doc))
        win=tk.Toplevel(self.root);win.title('漫影使用说明')
        body=ScrolledText(win,wrap='char',padx=16,pady=10)
        body.pack(fill='both',expand=True)
        body.insert('1.0',(ROOT/'docs/guide.md').read_text('utf-8-sig'));body.config(state='disabled')

    def novel_snapshot(self):
        if self.job:return None
        text=self.text.get('1.0','end-1c')
        if not text.strip() and not self.autosave.draft.path:return None
        return dict(script=text,look=self.look.get(),count=self.count.get(),speaker=self.default_voice.get())

    def on_input(self,event):
        if not self.text.edit_modified():return
        self.text.edit_modified(False)
        if not self.busy and not self.job:
            if self.text.get('1.0','end-1c').strip() or self.autosave.draft.path:self.draft_status.set('正在保存…')
            self.autosave.schedule();self.refresh_workflow()

    def workflow(self):
        if not self.job:
            text=self.text.get('1.0','end-1c').strip()
            if not text:return 0,'新作品','先选人物和场景，或直接写一段故事。','开始写剧情',self.write
            if script_input(text):return 1,'新剧情','已识别 @人物，下一步选图并核对角色。','绑定角色图片',self.write
        file=self.job/'分镜.json' if self.job else None
        name=self.job.name if self.job else '新故事'
        if not file or not file.is_file():
            return 1,name,'原文已就绪，可自动拆镜，也可以点写剧情手动编排。','生成分镜',lambda:self.start('plan')
        plan=read(file);name=plan.get('title') or name
        from home import project_stage
        stage=project_stage(self.job,plan)
        if stage==4:
            return 4,name,'成片已输出，可播放或继续编辑分镜。','播放成片',lambda:self.open('成片.mp4')
        if stage==3:
            return 3,name,'预演已完成，确认构图和台词后就可以出片。','生成动态成片',lambda:self.start('movie')
        return 2,name,'可先预演静帧和声音，也可直接生成动态成片。','首帧配音预演',lambda:self.start('preview')

    def next_step(self):
        if self.busy:return
        if self.next_button['text']=='播放成片':
            self.refresh_workflow()
            if self.next_button['text']!='播放成片':return
        self.next_action()

    def refresh_workflow(self):
        current,name,hint,action,self.next_action=self.workflow()
        self.project_label.config(text=name[:32])
        self.project_hint.config(text=hint)
        self.next_button.config(text=action)
        for index,(card,title_label,note_label) in enumerate(zip(self.stage_cards,self.stage_titles,self.stage_notes)):
            if index<current:
                bg=SOFT_TEAL;fg=INK;muted='#3c665e'
            elif index==current and current<4:
                bg=TEAL;fg='white';muted='#d9efea'
            else:
                bg=DISABLED;fg=INK;muted=MUTED
            card.config(bg=bg);title_label.config(bg=bg,fg=fg);note_label.config(bg=bg,fg=muted)
        if self.job and not self.busy and hasattr(self,'home') and self.home.visible() and self.home.page!='busy':
            self.home.project()

    def clear(self,*,created=False):
        if created:
            if self.autosave.flush():self.autosave.finish()
        elif not self.home.replace_ok():return False
        self.autosave.draft=Draft(JOBS,'小说');self.draft_status.set('')
        if self.job:self.default_voice.set(SYSTEM if self.look.get()=='经典二维' else self.novel_voice)
        self.look.config(state='readonly');self.default_voice.config(state='readonly');self.job=None;self.spin.config(state='readonly');self.count.set(2)
        self.story_title='输入故事    可以粘贴小说片段，也可以直接用 @人物 写日常剧情。'
        self.show_input();self.status.set('请写剧情或导入原文。');self.progress.config(value=0)
        self.text.config(state='normal');self.text.delete('1.0','end');self.text.edit_reset()
        self.refresh_workflow()
        return True

    def load(self,path=None):
        if not path:
            path=filedialog.askopenfilename(title='选取小说短段',filetypes=[('小说','*.txt *.md')])
        if path:
            try:
                text=source_text(Path(path))
                self.import_text(text,Path(path).name)
            except Exception as e:messagebox.showerror('读取失败',str(e))

    def import_text(self,text,title):
        if not self.clear():return False
        self.text.insert('1.0',text);self.story_title=f'{title}    /    {len(text)} 字，可删减后生成';self.show_input()
        self.refresh_workflow()
        if self.home.visible():self.home.novel()
        return True

    def novel_books(self):
        from novel_picker import NovelPicker
        if not self.busy:return NovelPicker(self,JOBS)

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

    def load_job(self,job,*,created=False):
        if job.resolve().parent!=JOBS.resolve() or not (job/'原文.txt').is_file():
            messagebox.showerror('作品目录无效','请从作品目录选择已有项目。');return
        try:
            original=(job/'原文.txt').read_text('utf-8-sig')
            plan=check_plan(read(job/'分镜.json')) if (job/'分镜.json').is_file() else None
        except (ValueError,OSError,TypeError,KeyError,AttributeError) as exc:
            messagebox.showerror('作品未打开',f'读取作品失败，请检查原文和分镜。\n{exc}',parent=self.root);return
        if not self.clear(created=created):return
        self.job=job;self.text.insert('1.0',original);self.text.config(state='disabled')
        name=job.name
        if plan:
            name=plan.get('title') or name
            self.look.set(plan.get('look','经典二维'));self.look.config(state='disabled')
            self.count.set(len(plan['shots']));self.spin.config(state='disabled')
        self.story_title=f'{name}    /    {job.name}    /    续做模式，原文只读';self.show_input();self.status.set('已载入作品，原文只读。')
        self.say(f'当前作品：{job.name}。如需替换原文，请新建作品。')
        if (job/'剧情草稿.json').is_file() and plan and plan.get('story_input'):
            shots=plan['shots']
            if any(not s.get('role_names') for s in shots):
                self.say('旧分镜可能把角色名画进画面或读出动作。点「写剧情」再「另存为新作品」应用新规则，原作品保留。')
            elif len(shots)>1 and not any(s.get('chain') for s in shots) and not any(s.get('cut') for s in shots):
                self.say('这份旧分镜各镜独立生成。点「写剧情」再「另存为新作品」启用自动接拍，原作品保留。')
        self.refresh_workflow()

    def open(self,file):
        path=self.job/file if self.job else JOBS
        if file=='看片.html' and self.job and not self.busy and (self.job/'分镜.json').is_file():
            from gallery import gallery
            from studio import single_job
            try:
                with single_job():gallery(self.job)
            except (RuntimeError, OSError, ValueError, KeyError) as exc:
                self.say(f'看片页未刷新，{exc}');return
        if (file and not self.job) or not path.exists():
            self.say('还没有这个文件，请完成相应制作步骤。')
            if self.home.visible():messagebox.showinfo('文件未找到','请检查作品文件夹，或重新制作所需的视频。')
            return
        try:os.startfile(str(path))
        except OSError as exc:messagebox.showerror('打开失败',str(exc),parent=self.root)

    def edit(self,initial=0):
        if not self.home.prepare():return
        if not self.job or not (self.job/'分镜.json').exists():
            self.say('先点击“拆成分镜”，或继续已有作品。');return
        dlg=tk.Toplevel(self.root);dlg.title('编辑镜头');dlg.geometry(f'{min(1040,dlg.winfo_screenwidth()-40)}x{min(710,dlg.winfo_screenheight()-85)}');dlg.transient(self.root);dlg.grab_set()
        file=self.job/'分镜.json';previous=self.job/'上次分镜.json'
        baseline=read(file);plan=deepcopy(baseline);shots=plan['shots'];idx=0
        side=tk.Frame(dlg,bg=PANEL,padx=10,pady=12);side.pack(side='left',fill='y')
        tk.Label(side,text='镜头列表',bg=PANEL,fg=TEAL,font=('Microsoft YaHei UI',12,'bold')).pack(anchor='w')
        rail=ttk.Frame(side);rail.pack(fill='both',expand=True,pady=8)
        shots_box=tk.Listbox(rail,width=23,exportselection=False,activestyle='none',bd=0,highlightthickness=0,
                             selectbackground=TEAL,selectforeground='white',fg=INK)
        scroll=ttk.Scrollbar(rail,command=shots_box.yview);scroll.pack(side='right',fill='y')
        shots_box.configure(yscrollcommand=scroll.set);shots_box.pack(fill='both',expand=True)
        def row_text(i):
            shot=shots[i]
            link='接拍' if shot.get('chain') else '切镜' if shot.get('cut') else '开场' if i==0 else '独立'
            return f'{i+1:02}   {link}   {clip_range(shot)[1]/24:.1f} 秒'+('   重做' if i in requested else '')
        def select_row(i):
            shots_box.selection_clear(0,'end');shots_box.selection_set(i);shots_box.activate(i);shots_box.see(i)
        panel=ttk.Frame(dlg);panel.pack(fill='both',expand=True)
        head=ttk.Frame(panel);head.pack(fill='x',padx=16,pady=8)
        pos=ttk.Label(head);pos.pack(side='left')
        voice=ttk.Combobox(head,state='readonly',values=TYPES,width=8);voice.pack(side='right')
        ttk.Label(head,text='声音模式    ').pack(side='right')
        speaker=ttk.Combobox(head,state='readonly',values=[SYSTEM]+list(assets(SPEECH,'wav')),width=17);speaker.pack(side='right',padx=(0,16))
        ttk.Label(head,text='音色  ').pack(side='right')
        def states(event=None):
            if event is not None and voice.get()==QUIET:original.set(False)
            timing_btn.config(state='normal' if voice.get()=='对白' else 'disabled')
            fit_btn.config(state='normal' if voice.get()=='对白' else 'disabled')
            guide_btn.config(state='normal' if voice.get()=='对白' else 'disabled')
            if voice.get()!='对白':fit.set(False);guide.set(False)
            original_btn.config(state='normal' if voice.get()==QUIET else 'disabled')
            speaker.config(state='disabled' if voice.get() in (QUIET,'对白') else 'readonly')
        voice.bind('<<ComboboxSelected>>',states)
        original=tk.BooleanVar(dlg)
        original_btn=ttk.Checkbutton(head,text='无台词保留原声',variable=original)
        original_btn.pack(side='left',padx=10)
        strip=ttk.Frame(panel);strip.pack(fill='x',padx=16)
        thumb=ttk.Label(strip);thumb.pack(side='left')
        references=ttk.Label(strip,wraplength=430,foreground=TEAL,justify='left');references.pack(side='left',padx=16)
        edits={}
        for k,text,rows in [('frame','首帧构图',3),('action','动态与镜头',3),('line','旁白或台词',1)]:
            label=ttk.Label(panel,text=text);label.pack(anchor='w',padx=16)
            if k=='frame':frame_label=label
            edits[k]=tk.Text(panel,height=rows,wrap='word',bd=1,relief='solid',padx=8,pady=4);edits[k].pack(fill='x',padx=16,pady=(3,8))
        settings=ttk.Frame(panel);settings.pack(fill='x',padx=16,pady=4)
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
        timing=ttk.Frame(panel);timing.pack(fill='x',padx=16,pady=6)
        def frame_entry(label):
            ttk.Label(timing,text=label).pack(side='left');v=tk.StringVar(value='0')
            ttk.Entry(timing,textvariable=v,width=5).pack(side='left',padx=6);return v
        start=frame_entry('入点帧');duration=frame_entry('保留帧数')
        ttk.Label(timing,text='每秒 24 帧，保留 0 表示到结尾。').pack(side='left')
        fit=tk.BooleanVar(dlg)
        fit_btn=ttk.Checkbutton(timing,text='对白整段变速',variable=fit)
        fit_btn.pack(side='left',padx=6)
        guide=tk.BooleanVar(dlg)
        guide_btn=ttk.Checkbutton(timing,text='预演人声引导（试验）',variable=guide)
        guide_btn.pack(side='left',padx=4)
        effects=ttk.Frame(panel);effects.pack(fill='x',padx=16,pady=2)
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
            isolate=tk.BooleanVar(window)
            ttk.Checkbutton(body,text='只保留此范围内的视频原声',variable=isolate).grid(row=3,column=0,columnspan=4,sticky='w',pady=6)
            def fill(*_):
                key=fingerprint_file(sources[src.get()])
                pair=s.get('caption_timing',{}).get(key,('',''))
                isolate.set(key in s.get('isolate_audio',[]))
                for e,x in zip(fields,pair):e.delete(0,'end');e.insert(0,str(x))
            def close_timing():window.destroy();dlg.grab_set()
            def apply_timing():
                key=fingerprint_file(sources[src.get()]);values=[e.get().strip() for e in fields]
                if any(values) or isolate.get():
                    try:
                        a,b=map(int,values)
                        if not 0<=a<b<=158:raise ValueError
                    except ValueError:
                        messagebox.showerror('字幕范围','请填 0 到 158 的整数，结束帧大于开始帧。',parent=window);return
                    s.setdefault('caption_timing',{})[key]=[a,b]
                else:
                    s.get('caption_timing',{}).pop(key,None)
                    if not s.get('caption_timing'):s.pop('caption_timing',None)
                selected=set(s.get('isolate_audio',[]))
                if isolate.get():selected.add(key)
                else:selected.discard(key)
                if selected:s['isolate_audio']=sorted(selected)
                else:s.pop('isolate_audio',None)
                close_timing()
            src.bind('<<ComboboxSelected>>',fill);fill();window.protocol('WM_DELETE_WINDOW',close_timing)
            ttk.Button(body,text='应用，返回后请保存全部修改',command=apply_timing).grid(row=4,column=0,columnspan=4,pady=(12,0))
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
        for i in range(len(shots)):shots_box.insert('end',row_text(i))
        def collect():
            try:first,length=int(start.get()),int(duration.get())
            except ValueError:
                messagebox.showerror('剪辑范围','入点和时长请输入整数帧。',parent=dlg);return False
            s=shots[idx];s.update({k:v.get('1.0','end').strip() for k,v in edits.items()});s.update(voice=voice.get(),ref=int(ref.get()))
            if s['voice']==QUIET and original.get()!=(float(s.get('ambience',.09))>0):
                s['ambience']=.65 if original.get() else 0
            s.update(in_frame=first,frames=length,speaker=speaker.get())
            if fit.get():s['fit_dialogue']=True
            else:s.pop('fit_dialogue',None)
            if guide.get():s['guide_speech']=True
            else:s.pop('guide_speech',None)
            if not (s.get('asset','').startswith('素材:') and asset.current()==len(asset['values'])-1):
                s['asset']='' if asset.get()=='跟随镜号' else asset.get()
                for field in ('asset_name','asset_kind','asset_detail'):s.pop(field,None)
            sync_model()
            if turbo.get():s['image_model']='moss10'
            else:s.pop('image_model',None)
            if motion.get():s['motion_repair']=True
            else:s.pop('motion_repair',None)
            if s.get('cast_a'):set_talker(s,('B' if talk.current()==1 else 'A') if s['voice']=='对白' else '')
            try:clip_range(s)
            except ValueError as exc:
                messagebox.showerror('剪辑范围',str(exc),parent=dlg);return False
            if flag.get():requested.add(idx)
            else:requested.discard(idx)
            shots_box.delete(idx);shots_box.insert(idx,row_text(idx))
            return True
        def show(i):
            nonlocal idx
            idx=i;s=shots[i];pos.config(text=f'第 {i+1} 镜，共 {len(shots)} 镜')
            select_row(i)
            frame_label.config(text='结束构图' if s.get('chain') else '首帧构图')
            if s.get('chain'):
                first,length=source_range(shots[i-1])
                source=f'从第 {i:02} 镜原片第 {first+length-1} 帧接拍（从 0 计），左图为结束构图。'
            else:source='切镜，重新构图。' if s.get('cut') else '从本镜首帧开始。'
            refs=[]
            if (self.job/'指定首帧'/f'{i+1:02}.png').is_file():refs.append('指定图片')
            elif s.get('still_mode')=='compose':
                for actor,(letter,label,key) in zip(actor_files(s),[('A','甲','profile'),('B','乙','profile_B')]):
                    angle=s.get('view_'+letter)
                    if not angle and not (self.job/'日常参考'/f'{actor}.png').is_file():continue
                    if s.get('role_names'):label=s['role_names']['AB'.index(letter)]
                    refs.append(label+' '+(angle or '原图')+('，补侧面' if s.get(key) else ''))
                refs.extend(plan.get('material_images',[]))
            references.config(text=source+('\n参考    '+'    '.join(refs) if refs else ''))
            file=self.job/'首帧'/f'{i+1:02}.png'
            if file.is_file():
                with Image.open(file) as im:
                    im.thumbnail((230,126));thumb.image=ImageTk.PhotoImage(im);thumb.config(image=thumb.image,text='')
            else:thumb.config(image='',text='预演后可查看构图')
            for k,v in edits.items():
                v.configure(state='normal');v.delete('1.0','end');v.insert('1.0',s.get(k,''))
            if s.get('still_mode') in ('direct','reuse'):edits['frame'].configure(state='disabled')
            fit.set(s.get('fit_dialogue',False))
            guide.set(s.get('guide_speech',False))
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
        def jump(event):
            selected=shots_box.curselection()
            if selected and selected[0]!=idx:
                if collect():show(selected[0])
                else:select_row(idx)
        shots_box.bind('<<ListboxSelect>>',jump)
        def turn(delta):
            if collect():show((idx+delta)%len(shots))
        def restore():
            if not messagebox.askyesno('恢复上次分镜','将放弃窗口中未保存的修改。当前已保存分镜会备份为上次分镜，原始素材和视频保留。是否继续？',parent=dlg):return
            try:
                old=check_plan(read(previous))
                store_plan(self.job,baseline,old)
            except (OSError,ValueError,RuntimeError) as exc:
                messagebox.showerror('无法恢复',str(exc),parent=dlg);return
            dlg.destroy();self.load_job(self.job);self.say('已恢复上次分镜，制作前请核对参考图和接拍关系。')
        if previous.is_file():ttk.Button(side,text='恢复上次分镜',command=restore).pack(fill='x')
        def commit():
            if not collect():return
            try:
                check_plan(plan)
                updated=deepcopy(plan)
                for i in requested:updated['shots'][i]['seed']=int(shots[i].get('seed',21208+i))+1
                store_plan(self.job,baseline,updated,pending)
            except (ValueError,OSError,RuntimeError) as e:messagebox.showerror('分镜待修正',str(e),parent=dlg);return
            dlg.destroy();self.estimate();self.refresh_workflow();self.say('分镜已保存。点击生成动态成片将只重做受影响的素材。')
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
                STILLS.mkdir(parents=True,exist_ok=True)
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
        nav=ttk.Frame(panel);nav.pack(side='bottom',fill='x',padx=16,pady=8,before=head)
        ttk.Button(nav,text='上一镜',command=lambda:turn(-1)).pack(side='left');ttk.Button(nav,text='下一镜',command=lambda:turn(1)).pack(side='left')
        ttk.Button(nav,text='把当前首帧存为基准图',command=add_still).pack(side='left',padx=10)
        ttk.Button(nav,text='播放未剪原片',command=raw_clip).pack(side='left')
        ttk.Button(nav,text='保存全部修改',command=commit).pack(side='right');show(min(initial,len(shots)-1))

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
        if self.busy or not self.home.prepare():return
        def missing(message):
            self.say(message)
            if not self.classic:messagebox.showinfo('还需要一步',message,parent=self.root)
        n=self.count.get()
        draft_root=None
        if mode=='draft':
            if not self.job or not (self.job/'视频/01.mp4').is_file():
                return missing('先生成普通版动态成片，再导出剪映草稿。')
            import jianying
            try:draft_root=jianying.draft_root()
            except (OSError,ValueError) as exc:messagebox.showerror('导出剪映草稿',str(exc));return
            if not messagebox.askokcancel('导出剪映草稿',
                    f'将普通版分镜、字幕和声音分轨保存到新草稿。\n{draft_root}\n\n'
                    '本机有分离模型时，首次用 CPU 拆分对白与环境声可能需要十几分钟，之后可复用。没有模型时保留分角色原声。继续吗？'):return
        if mode in MODES:
            stem=f'{only or 1:02}'
            if not self.job or not (self.job/'分镜.json').is_file() or not (self.job/'首帧'/f'{stem}.png').is_file():
                return missing('请先完成图片预演。')
            if mode==MODES[1] and not (self.job/'视频/01.mp4').is_file():
                return missing('原片二采需要普通版动态镜头，请先生成动态成片。')
            desc=('从首帧重新生成，动作和环境声可能变化。' if mode!=MODES[1] else
                  '用普通版未剪镜头重新采样，保留原声，动作可能微调。')
            width,height=SIZES[mode]
            if mode==FULL_HD:
                if not (self.job/'高分采样'/NATIVE_HD/'视频'/f'{stem}.mp4').is_file():
                    return missing('请先生成原生768p。1080p二采需要未剪镜头。')
                width,height=1920,1080
                desc='从原生768p逐镜回编，重采末两步，使用原生768p音轨。细节、动作、嘴形可能变化。\n124 帧实测约 18 到 19 分钟一镜，建议先试一镜。对白 158 帧的高分流程尚未实测。'
            if mode==MODES[0]:desc+='\n本机曾仅剩约 24 MB 可用内存，请先关闭其他大内存任务。'
            if mode==NATIVE_HD:desc+='\n四步原生采样。已测试 124 帧非对白镜头，首镜约 9 分钟。'
            scope=f'只试第 {only} 镜，保留完整动作和原声，不叠字幕和外配' if only else f'共 {n} 镜'
            if not messagebox.askokcancel(mode,f'{desc}\n{scope}，{width}×{height}，另存到高分采样文件夹。\n将大量占用显存和内存，是否继续？'):return
        if mode=='mix' and not self.job:
            self.say('请先继续一个已有动态素材的作品。');return
        if mode in ('preview','movie'):
            what=('分镜、首帧与静帧配音预演。\n原生对白在预演中用临时配音，成片使用视频原声' if mode=='preview' else
                  '普通版动态成片（640×352，原生对白 4 步，其他镜头 2 步）。\n'
                  '如需高清，请先完成预演，再到「更多工具与样片」选择「原生768p」，可继续做「1080p二采」')
            if self.home.visible():
                what=('图片预演。人物不会动，台词用临时配音' if mode=='preview' else
                      '动态成片。人物会动，对白使用视频原声。普通画质为 640×352')
            if not messagebox.askokcancel('确认本机制作',f'本次共 {n} 镜，制作{what}。\n已有内容会复用。请先确认没有其他任务占用显卡。\n制作时会大量使用显存与内存，是否继续？'):return
        if mode=='plan' and self.job and (self.job/'分镜.json').is_file():
            self.say('本作品已有分镜，请编辑分镜。若要重新拆镜，请复制原文后新建作品。');return
        if not self.job:
            text=self.text.get('1.0','end')
            if script_input(text):
                self.say('检测到 @角色。点「写剧情」绑定图片，文字会带入新窗口。');return
            try:self.load_job(project(text),created=True);self.count.set(n)
            except Exception as exc:messagebox.showerror('检查原文',str(exc));return
        look=self.look.get();self.look.config(state='disabled')
        speaker=self.default_voice.get();self.default_voice.config(state='disabled')
        self.tracker=TaskStatus();self.status.set(self.tracker.text())
        self.busy=True;STOP.clear();self.progress.configure(mode='indeterminate',value=0,maximum=100);self.progress.start(15);self.stop.config(state='normal');self.spin.config(state='disabled')
        for b in self.buttons:b.config(state='disabled')
        if self.home.visible():self.home.working()
        def notify(msg):self.events.put(msg)
        notify.live=self.events.put
        def task():
            try:
                if mode in MODES:produce(self.job,mode,notify,only=only)
                elif mode=='draft':work(self.job,mode,n,notify,look,speaker,draft_root=draft_root)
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
                if isinstance(msg,str) and msg.startswith('剪映草稿已完成，'):
                    self.tracker.result='剪映草稿已保存，'+Path(msg.partition('，')[2]).name
                if self.tracker.steps:
                    current,total=self.tracker.steps
                    self.progress.stop();self.progress.config(mode='determinate',maximum=total,value=current)
                elif str(self.progress['mode'])!='indeterminate':
                    self.progress.config(mode='indeterminate',maximum=100,value=0);self.progress.start(15)
                self.home.update_progress()
                continue
            self.status.set(self.tracker.text(done=True))
            self.busy=False;self.stop.config(state='disabled');self.progress.stop()
            self.progress.config(mode='determinate',maximum=100,value=100 if self.tracker.result=='完成' else 0)
            for b in self.buttons:b.config(state='normal')
            if not (self.job/'分镜.json').exists():self.spin.config(state='readonly');self.look.config(state='readonly');self.estimate()
            else:
                try:
                    plan=check_plan(read(self.job/'分镜.json'))
                    self.count.set(len(plan['shots']))
                    self.story_title=f"{plan.get('title') or self.job.name}    /    {self.job.name}    /    续做模式，原文只读"
                    if self.text.frame.winfo_manager():self.title.config(text=self.story_title)
                except (OSError,ValueError,KeyError,TypeError,AttributeError):
                    self.clear();self.say('分镜文件无法读取，请检查作品目录。');self.show_log()
                    if self.home.visible():
                        self.home.landing()
                        messagebox.showerror('分镜未打开','分镜文件无法读取，原文仍在作品目录里。',parent=self.root)
                    continue
            self.refresh_workflow()
            self.home.finish()
            if self.tracker.result.startswith('制作暂停'):self.show_log()
        if self.busy:
            current=self.tracker.text()
            if current!=self.status.get():self.status.set(current)
        self.poll_timer=self.root.after(150,self.poll)

    def cancel(self):
        STOP.set();self.tracker.label='等待安全停止';self.say('将在当前安全停止点退出，请等待本次引擎释放。')

    def close(self):
        if self.busy:
            if messagebox.askyesno('任务运行中','要停止本次制作吗？释放显存后可关闭。'):self.cancel()
        elif self.home.replace_ok():self.root.destroy()


if __name__=='__main__':
    root=tk.Tk();app=Desk(root,classic='--classic' in sys.argv);app.begin_setup();root.mainloop()
