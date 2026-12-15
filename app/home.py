"""简易创作台。只负责导航，作品、进度、制作任务都由 Desk 管理。"""
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText
from tkinter.font import Font

from PIL import Image, ImageDraw, ImageOps, ImageTk
from engines import read, clip_range
from direction import script_input, display_action
from drafts import Draft, entries


INK='#142f38'
PAPER='#f4f7f6'
MUTED='#51686c'
TEAL='#07695f'
MINT='#d8ede8'
FONT='Microsoft YaHei UI'


def label(parent,text,size=15,color=INK,bold=False,**kw):
    return tk.Label(parent,text=text,fg=color,bg=parent['bg'],bd=0,anchor='w',justify='left',
                    font=(FONT,-size,'bold' if bold else 'normal'),**kw)


def button(parent,text,command,primary=False,**kw):
    bg=TEAL if primary else parent['bg']
    return tk.Button(parent,text=text,command=command,font=(FONT,-16,'bold' if primary else 'normal'),
                     bg=bg,fg='white' if primary or bg==INK else TEAL,bd=0,relief='flat',padx=14,pady=9,
                     activebackground='#094e49' if primary else MINT,activeforeground='white' if primary else INK,
                     cursor='hand2',**kw)


def emblem(kind,bg):
    # 先在大画布绘制，让小尺寸图标的斜边在 Windows 上保持清晰。
    im=Image.new('RGB',(360,300),bg)
    d=ImageDraw.Draw(im)
    d.ellipse((37,14,318,290),fill='#bce7dc' if kind=='story' else '#f9d6a6')
    if kind=='story':
        d.rounded_rectangle((38,100,306,245),18,INK)
        d.polygon([(147,137),(147,218),(220,177)],fill='#ffd488')
        strip=Image.new('RGBA',(268,54),INK)
        for x in range(18,268,65):
            ImageDraw.Draw(strip).polygon([(x,54),(x+30,54),(x+62,0),(x+32,0)],fill='white')
        strip=strip.rotate(12,expand=True,resample=Image.Resampling.BICUBIC)
        im.paste(strip,(28,0),strip)
        d.ellipse((51,109,70,128),fill='#62cbb4')
    else:
        d.rounded_rectangle((38,72,324,250),16,INK)
        for i in (1,-1):
            def page(points):return [(181+i*x,y) for x,y in points]
            d.polygon(page([(3,74),(42,50),(130,50),(130,215),(42,215),(3,235)]),fill='#fffdf5')
            for y in (102,131,160):d.line(page([(30,y+8),(54,y),(106,y)]),fill='#bc9566',width=6)
        d.polygon([(255,50),(286,50),(286,122),(270,106),(255,122)],fill='#dd643a')
    return im.resize((120,100),Image.Resampling.LANCZOS)


def two_lines(text,font,width):
    lines=['']
    for char in text:
        if font.measure(lines[-1]+char)>width:
            if len(lines)==2:
                while lines[-1] and font.measure(lines[-1]+'…')>width:lines[-1]=lines[-1][:-1]
                lines[-1]+='…';break
            lines.append('')
        lines[-1]+=char
    return '\n'.join(lines)


def projects(root):
    rows=[]
    if not root.is_dir():return rows
    for job in root.iterdir():
        try:
            if job.is_symlink() or job.is_junction() or not job.is_dir():continue
            original=job/'原文.txt'
            if not original.is_file() or original.is_symlink():continue
            files=[original,job/'分镜.json',job/'预演.mp4',job/'成片.mp4']
            if any(p.is_symlink() for p in files):continue
            dates=[p.stat().st_mtime_ns if p.is_file() and p.stat().st_size else 0 for p in files]
            title=job.name
            state='原文'
            if dates[1]:
                try:
                    plan=read(files[1])
                    if isinstance(plan.get('title'),str):title=plan['title'] or title
                    state=('原文','已分镜','已预演','已出片')[project_stage(job,plan)-1]
                except (ValueError,OSError,TypeError,KeyError,AttributeError):state='分镜待检查'
            rows.append((max(dates),job,title,state))
        except OSError:continue
    return sorted(rows,key=lambda row:row[0],reverse=True)


def project_stage(job,plan):
    file=job/'分镜.json'
    if not plan:return 1
    if not all((job/'首帧'/f'{i:02}.png').is_file() for i in range(1,len(plan['shots'])+1)):return 2
    for stage,name in ((4,'成片.mp4'),(3,'预演.mp4')):
        path=job/name
        if path.is_file() and path.stat().st_size and path.stat().st_mtime_ns>=file.stat().st_mtime_ns:return stage
    return 2


def thumbnail(job,size,files):
    for file in files:
        path=job/file
        try:
            if path.parent.is_symlink() or path.parent.is_junction() or path.is_symlink():continue
            with Image.open(path) as im:
                if im.width*im.height>32_000_000:continue
                return ImageOps.fit(im.convert('RGB'),size,Image.Resampling.LANCZOS)
        except (ValueError,OSError,Image.DecompressionBombError):continue


def poster(job,size):
    picture=thumbnail(job,size,('首帧/01.png','指定首帧/01.png','日常参考/A.png'))
    if picture:return picture
    img=Image.new('RGB',size,MINT)
    img.paste(emblem('book',MINT),((size[0]-120)//2,(size[1]-100)//2))
    return img


class Home:
    def __init__(self,desk,top,main,jobs,materials,follow):
        self.desk=desk
        self.top,self.main=top,main
        self.jobs=jobs
        self.advanced_min=desk.root.minsize()
        self.materials,self.follow=materials,follow
        self.frame=tk.Frame(desk.root,bg=PAPER)
        self.page=''
        self.sheet_job=None
        self.sheet=0
        self.timer=None
        self.editor=None
        self.show()

    def visible(self):return bool(self.frame.winfo_manager())

    def cancel_scan(self):
        if self.timer:
            self.frame.after_cancel(self.timer)
            self.timer=None

    def advanced(self):
        self.cancel_scan()
        if self.page=='busy':self.bar.stop()
        self.frame.pack_forget()
        self.desk.root.minsize(*self.advanced_min)
        self.top.pack(fill='x')
        self.main.pack(fill='both',expand=True,padx=20,pady=(9,8))

    def show(self):
        self.desk.root.minsize(900,630)
        self.top.pack_forget()
        self.main.pack_forget()
        self.frame.pack(fill='both',expand=True)
        if self.desk.busy:self.working()
        elif self.desk.job:self.project()
        elif self.source():self.novel()
        else:self.landing()

    def source(self):return self.desk.text.get('1.0','end-1c')

    def layout(self,page):
        self.cancel_scan()
        self.editor=None
        self.page=page
        for child in self.frame.winfo_children():child.destroy()
        strip=tk.Frame(self.frame,bg=INK,padx=24,pady=10)
        strip.pack(fill='x')
        label(strip,'漫影',24,'white',True).pack(side='left',padx=(0,24))
        if page!='busy':
            if page!='home':button(strip,'回到首页',self.landing).pack(side='left')
            button(strip,'专业模式',self.advanced).pack(side='right')
            self.settings_button=button(strip,'设置',self.desk.settings)
            self.settings_button.pack(side='right')
            if getattr(self.desk,'restart',False):self.settings_button.config(text='设置（重开生效）')
            button(strip,'素材库',self.materials).pack(side='right')
            if page!='drafts':button(strip,'草稿箱',self.drafts).pack(side='right')
        area=tk.Frame(self.frame,bg=PAPER,padx=34,pady=22)
        area.pack(fill='both',expand=True)
        return area

    def landing(self):
        if self.page=='novel' and not self.replace_ok():return
        area=self.layout('home')
        title=tk.Frame(area,bg=PAPER)
        title.pack(fill='x')
        label(title,'今天想做什么？',29,bold=True).pack(side='left')
        button(title,'跟着视频做动作',self.follow).pack(side='right')
        row=tk.Frame(area,bg=PAPER)
        row.pack(fill='x',pady=(14,22))
        row.columnconfigure((0,1),weight=1,uniform='entry')
        for i,(title,hint,bg,cmd) in enumerate((('写个小故事','选一张人物图，写动作和台词。','#dff4ee',self.story),
                                               ('把小说做成视频','粘贴文字，也可以从文件里选。','#fff0db',self.novel))):
            card=tk.Frame(row,bg=bg,padx=20,pady=20,cursor='hand2')
            card.grid(row=0,column=i,sticky='ew',padx=(10,0) if i else (0,10))
            art=ImageTk.PhotoImage(emblem('book' if i else 'story',bg))
            pic=label(card,'',image=art)
            pic.image=art
            pic.pack(side='right')
            b=button(card,title,cmd)
            b.config(font=(FONT,-23,'bold'),bg=bg,fg=INK,padx=0,pady=3)
            b.pack(anchor='w',pady=(10,3))
            tip=label(card,hint,15,MUTED,wraplength=238)
            tip.pack(anchor='w')
            for widget in (card,pic,tip):widget.bind('<Button-1>',lambda e,fn=cmd:fn())
        bar=tk.Frame(area,bg=PAPER)
        bar.pack(fill='x')
        label(bar,'最近的作品',21,bold=True).pack(side='left')
        button(bar,'全部作品',self.library).pack(side='right')
        if not self.desk.job and self.source().strip():
            button(bar,'继续写刚才的小说',self.novel,True).pack(side='right',padx=12)
        rail=tk.Frame(area,bg=PAPER)
        rail.pack(fill='both',expand=True,pady=(8,0))
        self.scan(rail,False)

    def scan(self,rail,all_jobs):
        loading=label(rail,'正在找作品…',16,MUTED)
        loading.pack(anchor='w')
        results=queue.Queue()
        jobs=self.jobs
        def load():
            try:
                rows=projects(jobs)
                pics=[] if all_jobs else [poster(row[1],(576,296)) for row in rows[:3]]
                results.put((rows,pics))
            except Exception as exc:results.put(exc)
        def finish():
            self.timer=None
            try:result=results.get_nowait()
            except queue.Empty:
                self.timer=self.frame.after(60,finish)
                return
            if isinstance(result,Exception):
                loading.config(text='暂时没能读取作品，请检查作品目录。')
                button(rail,'选择作品文件夹',self.resume).pack(anchor='w')
                return
            rows,pics=result
            loading.destroy()
            if all_jobs:self.list_jobs(rail,rows)
            elif not rows:
                label(rail,'完成第一部短片后，点这里的封面就能接着做。',17,MUTED).pack(anchor='w',pady=8)
                button(rail,'跟着示例试一次',lambda:self.story(True),True).pack(anchor='w',pady=8)
            else:
                rail.columnconfigure((0,1,2),weight=1,uniform='films')
                for i,(row,pic) in enumerate(zip(rows,pics)):
                    stamp,job,name,state=row
                    card=tk.Frame(rail,bg='white',cursor='hand2')
                    card.grid(row=0,column=i,sticky='ew',padx=(0 if not i else 7,0 if i==2 else 7))
                    image=ImageTk.PhotoImage(pic.resize((288,148),Image.Resampling.LANCZOS))
                    b=button(card,name,lambda p=job:self.open_job(p),image=image)
                    b.image=image
                    b.config(width=1,height=148,padx=0,pady=0)
                    b.pack(fill='x')
                    def fit(event,source=pic,widget=b):
                        if event.width<2:return
                        widget.image=ImageTk.PhotoImage(ImageOps.fit(source,(event.width,148),Image.Resampling.LANCZOS))
                        widget.configure(image=widget.image)
                    b.bind('<Configure>',fit)
                    title=label(card,name[:15]+('…' if len(name)>15 else ''),16,bold=True)
                    title.pack(padx=12,pady=(9,3),anchor='w')
                    date=time.strftime('%m 月 %d 日   %H:%M',time.localtime(stamp/1e9))
                    info=label(card,state+'     '+date,14,MUTED)
                    info.pack(padx=12,pady=(0,10),anchor='w')
                    for x in (card,title,info):x.bind('<Button-1>',lambda e,p=job:self.open_job(p))
        threading.Thread(target=load,daemon=True).start()
        self.timer=self.frame.after(30,finish)

    def library(self):
        area=self.layout('library')
        label(area,'全部作品',26,bold=True).pack(anchor='w',pady=(0,12))
        button(area,'选择作品文件夹',self.resume).pack(side='bottom',anchor='w')
        rail=tk.Frame(area,bg=PAPER)
        rail.pack(fill='both',expand=True)
        self.scan(rail,True)

    def list_jobs(self,rail,rows):
        label(rail,'输入作品名查找，选中后点「打开作品」。',16,MUTED).pack(anchor='w')
        query=tk.StringVar(rail)
        entry=tk.Entry(rail,textvariable=query,font=(FONT,-17),relief='solid',bd=1)
        entry.pack(fill='x',ipady=5,pady=10)
        box=tk.Listbox(rail,exportselection=False,activestyle='none',relief='flat',font=(FONT,-17),fg=INK,
                       selectbackground=TEAL,selectforeground='white',height=5)
        items=[]
        def refresh(*_):
            items.clear()
            box.delete(0,'end')
            for stamp,job,title,state in rows:
                if query.get().strip().casefold() not in (title+' '+job.name).casefold():continue
                items.append(job)
                date=time.strftime('%Y/%m/%d  %H:%M',time.localtime(stamp/1e9))
                box.insert('end',f'   {date}      {state}      {title[:35]}')
            if items:box.selection_set(0)
            go.config(state='normal' if items else 'disabled',text='打开作品' if items else '没有找到作品')
        def choose(*_):
            if box.curselection():self.open_job(items[box.curselection()[0]])
        go=button(rail,'打开作品',choose,True)
        go.pack(side='bottom',anchor='e',pady=8)
        scroll=ttk.Scrollbar(rail,command=box.yview)
        scroll.pack(side='right',fill='y')
        box.config(yscrollcommand=scroll.set)
        box.pack(fill='both',expand=True)
        box.bind('<Double-Button-1>',choose)
        box.bind('<Return>',choose)
        entry.bind('<Return>',choose)
        query.trace_add('write',refresh)
        refresh()
        entry.focus_set()

    def drafts(self,archived=False):
        if not self.replace_ok():return
        area=self.layout('drafts')
        heading=tk.Frame(area,bg=PAPER);heading.pack(fill='x')
        label(heading,'已归档' if archived else '草稿箱',27,bold=True).pack(side='left')
        button(heading,'返回草稿箱' if archived else '已归档',lambda:self.drafts(not archived)).pack(side='right')
        try:items=entries(self.jobs,archived)
        except (OSError,ValueError) as exc:
            label(area,f'无法读取草稿箱。{exc}',16,MUTED,wraplength=740).pack(anchor='w');return
        if not items:
            if archived:
                label(area,'暂时没有归档的草稿。',16,MUTED).pack(anchor='w',pady=20);return
            label(area,'还没有草稿。写故事或小说时，漫影会自动把进度存在这台电脑上。',16,MUTED).pack(anchor='w',pady=20)
            button(area,'写个小故事',self.story,True).pack(anchor='w');return
        hint='选中草稿就能恢复，已有作品会保留。' if archived else '选一份草稿，点「继续写」。创建作品后，草稿会自动归档。'
        label(area,hint,16,MUTED).pack(anchor='w',pady=12)
        buttons=tk.Frame(area,bg=PAPER);buttons.pack(side='bottom',fill='x',pady=(12,0))
        box=tk.Listbox(area,exportselection=False,activestyle='none',relief='flat',font=(FONT,-17),fg=INK,
                       selectbackground=TEAL,selectforeground='white',height=5)
        scroll=ttk.Scrollbar(area,command=box.yview);scroll.pack(side='right',fill='y')
        box.config(yscrollcommand=scroll.set);box.pack(fill='both',expand=True)
        for stamp,_,kind,title,preview in items:
            date=time.strftime('%m/%d  %H:%M',time.localtime(stamp/1e9))
            box.insert('end',f'   {date}     {kind}     {title[:14]}     {preview[:24]}')
        box.selection_set(0)
        def choose(*_,archive=False):
            if not box.curselection():return
            path=items[box.curselection()[0]][1]
            try:
                item=Draft.open(path)
                d=self.desk
                if archive:
                    if not messagebox.askyesno('归档草稿','从列表中收起这份草稿？本机文件仍在草稿箱的「已归档」目录。',parent=self.frame):return
                    item.archive()
                    if d.autosave.draft.path==path:
                        d.autosave.draft=Draft(self.jobs,'小说')
                        d.autosave.cancel()
                        d.text.delete('1.0','end');d.clear()
                    self.drafts();return
                if archived:item.restore()
                if item.kind=='剧情':
                    from story_writer import Writer
                    Writer(d,draft=item);return
                data=item.data
                if not d.clear():return
                d.autosave.draft=item
                d.look.set(data['look']);d.count.set(data['count']);d.default_voice.set(data['speaker'])
                d.text.insert('1.0',data['script']);d.text.edit_reset();d.refresh_workflow()
                self.novel()
            except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
                messagebox.showerror('无法读取草稿',f'请检查草稿文件。\n{exc}',parent=self.frame)
        button(buttons,'恢复并继续写' if archived else '继续写',choose,True).pack(side='right')
        if not archived:button(buttons,'归档',lambda:choose(archive=True)).pack(side='left')
        box.bind('<Return>',choose);box.bind('<Double-Button-1>',choose);box.focus_set()

    def prepare(self):
        return True

    def replace_ok(self):
        if self.desk.job:return True
        if self.visible() and self.page=='novel' and self.editor and self.editor.edit_modified():self.sync_editor()
        if self.desk.autosave.flush():return True
        return messagebox.askyesno('草稿保存失败','请检查磁盘空间和写入权限。继续可能丢失刚才输入的文字，仍要继续吗？',parent=self.desk.root,default='no')

    def resume(self):
        self.desk.resume()

    def open_job(self,job):
        self.desk.load_job(job)

    def story(self,sample=False):
        from story_writer import Writer
        if not self.desk.clear():return
        self.landing()
        writer=Writer(self.desk)
        if sample:writer.sample()

    def novel(self):
        d=self.desk
        if d.job:
            d.look.set('小说国漫');d.clear()
        area=self.layout('novel')
        label(area,'把小说做成视频',27,bold=True).pack(anchor='w')
        label(area,'先试一小段喜欢的情节。可以直接打字，也可以从下面选一种导入方式。',16,MUTED).pack(anchor='w',pady=6)
        tools=tk.Frame(area,bg=PAPER)
        tools.pack(fill='x',pady=6)
        label(tools,'',15,TEAL,textvariable=d.draft_status).pack(side='right')
        def new_novel():
            if d.clear():self.novel()
        button(tools,'另写一篇',new_novel).pack(side='right')
        def paste():
            try:text=self.frame.clipboard_get()
            except tk.TclError:
                self.notice.config(text='请先复制小说里的文字，再点粘贴。');return
            self.editor.insert('insert',text)
            self.editor.focus_set()
        button(tools,'从小说工作台导入',d.novel_books,True).pack(side='left',padx=(0,6))
        button(tools,'粘贴文字',paste).pack(side='left')
        for title,fn in [('打开小说文件',d.load),('旧版漫影章节',d.chapter)]:
            button(tools,title,fn).pack(side='left',padx=6)
        foot=tk.Frame(area,bg=PAPER)
        foot.pack(fill='x',side='bottom',pady=(16,0))
        def submit():
            sync()
            text=self.source().strip()
            if script_input(text):d.write()
            elif text:d.start('plan')
        go=button(foot,'帮我安排镜头',submit,True)
        go.pack(side='right')
        self.notice=label(foot,'',15,MUTED,wraplength=560)
        self.notice.pack(side='left')
        box=self.editor=ScrolledText(area,font=(FONT,-18),fg=INK,bg='white',relief='flat',wrap='char',
                                     height=5,width=40,undo=True,padx=18,pady=14,spacing2=7,spacing3=6)
        box.pack(fill='both',expand=True)
        box.insert('1.0',self.source())
        box.edit_reset()
        def sync(*_):
            if not box.winfo_exists() or self.page!='novel' or d.job:return
            source=box.get('1.0','end-1c')
            if source!=self.source():
                d.text.delete('1.0','end');d.text.insert('1.0',source)
            text=source.strip()
            linked=script_input(text)
            if len(text)>18000:hint='这段文字太长，请分成每段不超过 18000 字。'
            elif linked:hint='选好人物图片后，就能核对谁说哪句台词。'
            else:hint=f'{len(text)} 字，先做 {d.count.get()} 个镜头。下一步只安排镜头，还能修改。'
            self.notice.config(text=hint)
            go.config(text='选人物图片' if linked else '帮我安排镜头',state='normal' if 0<len(text)<=18000 else 'disabled')
            box.edit_modified(False)
        self.sync_editor=sync
        box.bind('<<Modified>>',lambda _:sync() if box.edit_modified() else None)
        sync()
        box.focus_set()

    def project(self):
        d=self.desk
        if not (d.job/'分镜.json').is_file():
            area=self.layout('project')
            label(area,'小说已保存',26,bold=True).pack(anchor='w')
            label(area,self.source()[:280],17,MUTED,wraplength=730).pack(anchor='w',pady=20)
            button(area,'帮我安排镜头',lambda:d.start('plan'),True).pack(anchor='w')
            return
        stage,name,_,_,_=d.workflow()
        shots=read(d.job/'分镜.json')['shots']
        area=self.layout('project')
        header=tk.Frame(area,bg=PAPER)
        header.pack(fill='x')
        button(header,'编辑分镜',d.edit).pack(side='right')
        if (d.job/'剧情草稿.json').exists():button(header,'修改剧情',d.write).pack(side='right')
        label(header,name[:26],25,bold=True).pack(side='left')
        seconds=sum(clip_range(s)[1] for s in shots)/24
        label(area,f'{len(shots)} 个镜头，约 {seconds:.1f} 秒。已保存到这台电脑。',16,MUTED).pack(anchor='w',pady=(0,10))
        panel=tk.Frame(area,bg='white',padx=14,pady=12)
        panel.pack(fill='x')
        picture=ImageTk.PhotoImage(poster(d.job,(240,135)))
        pic=label(panel,'',image=picture)
        pic.image=picture
        pic.pack(side='left',padx=(0,22))
        group=tk.Frame(panel,bg='white')
        group.pack(side='left',fill='both',expand=True)
        if stage==4:
            title='视频做好了'
            hint='先看一遍。想改字幕或声音，可以把它送到剪映。'
            primary=('播放成片',d.next_step)
            second=('导出剪映草稿',lambda:d.start('draft'))
        elif stage==3:
            title='预演做好了'
            hint='预演是图片和临时配音。点「生成动态成片」让人物动起来。'
            primary=('生成动态成片',lambda:d.start('movie'))
            second=('播放预演',lambda:d.open('预演.mp4'))
        else:
            title='镜头安排好了'
            hint='可以直接做视频。想先检查构图和台词，点「只看图片预演」。'
            primary=('生成动态成片',lambda:d.start('movie'))
            second=('只看图片预演',lambda:d.start('preview'))
        label(group,title,22,bold=True).pack(anchor='w',pady=(5,6))
        label(group,hint,16,MUTED,wraplength=485).pack(anchor='w')
        actions=tk.Frame(group,bg='white')
        actions.pack(side='bottom',fill='x',pady=(10,3))
        button(actions,*primary,True).pack(side='left')
        button(actions,*second).pack(side='left',padx=8)
        bar=tk.Frame(area,bg=PAPER)
        bar.pack(fill='x',pady=(12,4))
        label(bar,'分镜',20,bold=True).pack(side='left')
        label(bar,'点画面修改这一镜',15,MUTED).pack(side='left',padx=14)
        if stage>=3:button(bar,'逐镜查看',lambda:d.open('看片.html')).pack(side='right')
        button(bar,'打开作品目录',lambda:d.open('')).pack(side='right')
        rail=tk.Frame(area,bg=PAPER)
        rail.pack(fill='both',expand=True)
        rail.columnconfigure((0,1,2),weight=1,uniform='cards')
        pages=(len(shots)+2)//3
        if self.sheet_job!=d.job:self.sheet=0;self.sheet_job=d.job
        self.sheet=min(self.sheet,pages-1)
        def turn(offset):
            self.sheet+=offset
            for child in rail.winfo_children():child.destroy()
            if pages>1:
                back.config(state='normal' if self.sheet else 'disabled')
                forward.config(state='normal' if self.sheet+1<pages else 'disabled')
                pos.config(text=f'{self.sheet+1} / {pages}')
            self.shot_cards(rail,shots)
        if pages>1:
            back=button(bar,'上一页',lambda:turn(-1));back.pack(side='left')
            pos=label(bar,'',15,MUTED);pos.pack(side='left')
            forward=button(bar,'下一页',lambda:turn(1));forward.pack(side='left')
        turn(0)

    def shot_cards(self,rail,shots):
        d=self.desk
        job=d.job
        start=self.sheet*3
        font=Font(root=rail,family=FONT,size=-15)
        for i in range(start,min(start+3,len(shots))):
            s=shots[i]
            col=i-start
            card=tk.Frame(rail,bg='white',cursor='hand2')
            card.grid(row=0,column=col,sticky='nsew',padx=(0 if not col else 6,0 if col==2 else 6))
            kind='接拍' if s.get('chain') else '切镜' if s.get('cut') else '开场' if not i else '独立'
            head=tk.Frame(card,bg='white',padx=10,pady=6);head.pack(fill='x')
            edit=button(head,f'第 {i+1} 镜',lambda index=i:d.edit(index))
            edit.configure(font=(FONT,-16,'bold'),padx=0,pady=0);edit.pack(side='left')
            label(head,f'{kind}    {clip_range(s)[1]/24:.1f} 秒',14,MUTED).pack(side='right')
            image=tk.Canvas(card,bg=MINT,height=106,bd=0,width=1,highlightthickness=0)
            image.pack(fill='x')
            files=[f'首帧/{i+1:02}.png',f'指定首帧/{i+1:02}.png']
            picture=thumbnail(job,(480,270),files)
            def draw(event,canvas=image,pic=picture,chain=s.get('chain')):
                width=event.width
                canvas.delete('all')
                if not pic:
                    canvas.create_text(width/2,53,text='预演后显示画面',font=(FONT,-15),fill=TEAL)
                    return
                canvas.image=ImageTk.PhotoImage(ImageOps.contain(pic,(max(1,width),106),Image.Resampling.LANCZOS))
                canvas.create_image(width/2,53,image=canvas.image)
                if chain:
                    canvas.create_rectangle(0,81,72,106,fill=INK,outline='')
                    canvas.create_text(36,93,text='结束构图',font=(FONT,-13),fill='white')
            image.bind('<Configure>',draw)
            who=s.get('talker')
            actor=s.get('voice','旁白')
            if who:
                names=s.get('role_names')
                index='AB'.index(who)
                if not isinstance(names,list) or len(names)!=2 or not all(isinstance(x,str) for x in names):
                    names=['左侧角色','右侧角色']
                actor=(names[index] or '角色')+'说'
            text=actor+'  “'+s['line']+'”' if s.get('line') else display_action(s)
            text=' '.join(text.split())
            caption=label(card,two_lines(text,font,232),15,height=2)
            caption.pack(anchor='w',padx=10,pady=6)
            for part in (card,head,image,caption,*head.winfo_children()):
                if part!=edit:part.bind('<Button-1>',lambda e,index=i:d.edit(index))

    def working(self):
        area=self.layout('busy')
        panel=tk.Frame(area,bg='white',padx=35,pady=30)
        panel.pack(fill='x',pady=36)
        label(panel,'正在制作，请保持漫影打开',24,bold=True).pack(anchor='w')
        label(panel,'',16,MUTED,textvariable=self.desk.status,wraplength=710).pack(anchor='w',pady=22)
        self.bar=ttk.Progressbar(panel,mode='indeterminate')
        self.bar.pack(fill='x')
        self.bar.start(20)
        button(panel,'停止制作',self.desk.cancel).pack(anchor='e',pady=(18,0))
        button(area,'查看详细进度',self.details).pack(anchor='w')
        self.update_progress()

    def update_progress(self):
        if self.page!='busy' or not self.visible():return
        if self.desk.tracker.steps:
            current,total=self.desk.tracker.steps
            self.bar.stop();self.bar.config(mode='determinate',maximum=total,value=current)
        elif str(self.bar['mode'])!='indeterminate':
            self.bar.config(mode='indeterminate',maximum=100,value=0);self.bar.start(20)

    def details(self):
        self.advanced()
        self.desk.show_log()

    def finish(self):
        if self.page!='busy' or not self.visible():return
        self.bar.stop()
        d=self.desk
        self.show()
        result=d.tracker.result
        if result.startswith('制作暂停'):
            why=d.log.get('1.0','end').strip().splitlines()[-1]
            if messagebox.askyesno('制作暂停',why+'\n\n已做好的素材会保留。查看详细进度吗？',parent=self.frame):self.details()
        elif result.startswith('已停止'):messagebox.showinfo('已经停止','已有素材已保留，可以稍后继续。',parent=self.frame)
        elif result.startswith('剪映草稿已保存'):
            messagebox.showinfo('草稿已保存','打开剪映，在本地草稿里找这个名字。\n\n'+result.partition('，')[2],parent=self.frame)
