"""从小说选一场戏，核对出场角色后另存剧情草稿。"""
from pathlib import Path
import sqlite3
import re
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from tkinter.scrolledtext import ScrolledText

import materials
import novel_source as source
from home import label,button,INK,PAPER,TEAL,MUTED,FONT
from drafts import Draft
from story_writer import Writer,parse

DEFAULT=Path.home()/'ai-novel-writer'
ERRORS=(OSError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error)


def character(card):
    views=materials.view_paths(card)
    image=views.get('正面') or materials.image_path(card)
    if not image:raise ValueError('人物图已移动，请在素材库重新选图。')
    return str(image),{k:str(v) for k,v in views.items()}


def role_name(name,slot):
    value=re.sub(r'[^\w·-]','',name)[:24]
    if not value or re.fullmatch('图[片]?[12]',value):return f'图{slot+1}'
    return value


class NovelPicker:
    def __init__(self,desk,jobs):
        self.desk,self.jobs=desk,jobs
        self.chapter=None
        self.records=[]
        self.paths={}
        self.win=w=tk.Toplevel(desk.root)
        w.title('从小说工作台导入');w.transient(desk.root);w.grab_set()
        w.configure(bg=PAPER,padx=20,pady=14)
        w.geometry(f'{min(990,w.winfo_screenwidth()-40)}x{min(710,w.winfo_screenheight()-90)}')
        w.minsize(820,560)
        bar=tk.Frame(w,bg=PAPER);bar.pack(fill='x')
        label(bar,'选一场戏',24,INK,True).pack(side='left',padx=(0,18))
        self.book=ttk.Combobox(bar,state='readonly',width=21)
        self.book.pack(side='left');self.book.bind('<<ComboboxSelected>>',self.refresh)
        button(bar,'选小说目录',self.browse).pack(side='left')
        button(bar,'刷新章节',self.refresh).pack(side='left')
        label(bar,'只读导入，保留原稿',14,MUTED).pack(side='right')
        foot=tk.Frame(w,bg=PAPER);foot.pack(side='bottom',fill='x',pady=(12,0))
        self.go=button(foot,'交给导演编排',self.create,True);self.go.pack(side='right')
        self.resume=button(foot,'打开已有分镜',self.open_job);self.resume.pack(side='right',padx=6)
        self.status=label(foot,'',15,TEAL,wraplength=390);self.status.pack(side='left')
        main=tk.Frame(w,bg=PAPER);main.pack(fill='both',expand=True,pady=(10,0))
        left=tk.Frame(main,bg=PAPER);left.pack(side='left',fill='y',padx=(0,16))
        label(left,'1    搜章号或标题',17,INK,True).pack(anchor='w')
        self.query=tk.StringVar(w)
        ttk.Entry(left,textvariable=self.query,width=22).pack(fill='x',pady=6)
        self.query.trace_add('write',self.filter)
        self.list=tk.Listbox(left,width=24,height=4,exportselection=False,relief='flat',bd=0,
                             selectbackground=TEAL,activestyle='none',font=(FONT,-15))
        scroll=ttk.Scrollbar(left,command=self.list.yview);scroll.pack(side='right',fill='y')
        self.list.config(yscrollcommand=scroll.set);self.list.pack(side='left',fill='both',expand=True)
        self.list.bind('<<ListboxSelect>>',self.select)
        right=tk.Frame(main,bg=PAPER);right.pack(fill='both',expand=True)
        self.note=label(right,'',16,INK,True,width=1);self.note.pack(fill='x')
        caption=tk.Frame(right,bg=PAPER);caption.pack(fill='x')
        self.plain=button(caption,'只导入文字',self.text_only);self.plain.pack(side='right')
        label(caption,'2    拖选要拍的段落，没选就用整章。',16,INK,True).pack(side='left')
        self.body=ScrolledText(right,height=4,width=30,bg='white',font=(FONT,-16),wrap='char',
                               relief='flat',padx=12,pady=9,spacing2=4,exportselection=False)
        self.body.pack(fill='both',expand=True)
        self.body.bind('<ButtonRelease-1>',self.length)
        self.body.bind('<KeyRelease>',self.length)
        self.size=label(right,'',14,TEAL);self.size.pack(anchor='w',pady=4)
        cast=tk.Frame(right,bg=PAPER);cast.pack(fill='x')
        label(cast,'3    先选名字，再选人物图',16,INK,True).pack(side='left')
        button(cast,'＋ 添加人物',self.add_actor).pack(side='right')
        button(cast,'下一页',lambda:self.page(2)).pack(side='right')
        self.counter=label(cast,'',14,TEAL);self.counter.pack(side='right')
        button(cast,'上一页',lambda:self.page(-2)).pack(side='right')
        self.names=[];self.faces=[];self.details=[];self.cards=[];self.rows=[];self.first=0
        self.cast_box=tk.Frame(right,bg=PAPER);self.cast_box.pack(fill='x')
        self.add_actor();self.add_actor()
        self.roots=[];self.index={}
        self.discover(getattr(desk,'novel_folder',DEFAULT))

    def page(self,step):
        self.first=max(0,min(self.first+step,2*((len(self.rows)-1)//2)))
        for row in self.rows:row.pack_forget()
        for row in self.rows[self.first:self.first+2]:row.pack(fill='x',pady=(6,0))
        self.counter.config(text=f'{self.first//2+1}/{(len(self.rows)+1)//2}')

    def add_actor(self):
        i=len(self.rows);self.cards.append(None);w=self.win
        row=tk.Frame(self.cast_box,bg='white',padx=8,pady=5);self.rows.append(row)
        row.columnconfigure(1,weight=1)
        face=tk.Label(row,bg='#e2ebe8');face.grid(row=0,column=0,rowspan=2,padx=(0,10));self.faces.append(face)
        name=tk.StringVar(w);self.names.append(name)
        field=ttk.Combobox(row,textvariable=name,width=16,exportselection=False)
        field.grid(row=0,column=1,sticky='ew')
        name.trace_add('write',lambda *_,k=i:self.change(k))
        self.details.append((field,label(row,'',14,MUTED,width=1)))
        self.details[i][1].grid(row=1,column=1,columnspan=3,sticky='ew')
        button(row,'选人物图',lambda k=i:self.pick(k)).grid(row=0,column=2)
        button(row,'清空',lambda k=i:self.names[k].set('')).grid(row=0,column=3)
        name.set('');self.first=i//2*2;self.page(0);self.length()

    def browse(self):
        path=filedialog.askdirectory(parent=self.win,title='选择这本书的目录，或存放多本书的文件夹')
        if path:self.discover(Path(path))

    def discover(self,path):
        try:self.roots=source.books(path)
        except OSError as exc:
            self.roots=[];messagebox.showerror('目录未打开',str(exc),parent=self.win)
        self.book.config(values=[p.name for p in self.roots]);self.book.set('')
        if self.roots:
            self.desk.novel_folder=path
            last=getattr(self.desk,'novel_book',None)
            first=self.roots.index(last) if last in self.roots else next((i for i,p in enumerate(self.roots) if any((p/'正文卷').glob('第*章*'))),0)
            self.book.current(first)
        self.refresh()

    def refresh(self,*_):
        self.index={};self.records=[];self.library={}
        try:
            if self.roots:
                root=self.roots[self.book.current()]
                self.desk.novel_book=root
                self.index=source.chapters(root)
                self.records=source.history(self.jobs,source.book_id(root))
                self.library={c['id']:c for c in materials.catalogue() if c['kind']=='人物' and not c['archived']}
        except ERRORS as exc:messagebox.showerror('目录未打开',str(exc),parent=self.win)
        self.query.set('')

    def filter(self,*_):
        selected=self.number()
        self.list.delete(0,'end');self.paths={}
        work={n for n,_,job,_ in self.records if job}
        for n,path in self.index.items():
            if self.query.get().strip() in path.stem:
                self.paths[n]=path
                self.list.insert('end',('已分镜  ' if n in work else '')+path.stem)
        if self.paths:
            pos=list(self.paths).index(selected) if selected in self.paths else 0
            self.list.selection_set(pos);self.list.see(pos)
        self.select()

    def number(self):
        selection=self.list.curselection()
        if selection:return list(self.paths)[selection[0]]

    def select(self,*_):
        self.chapter=None;self.job=None
        self.go.config(state='disabled');self.resume.config(state='disabled')
        self.plain.config(state='disabled')
        self.note.config(text='请选择含「正文卷」和「项目文件」的目录。' if not self.roots else '没有匹配的章节')
        self.body.config(state='normal');self.body.delete('1.0','end');self.body.config(state='disabled')
        self.status.config(text='');self.size.config(text='')
        for name,(field,_) in zip(self.names,self.details):
            name.set('');field.config(values=[])
        self.first=0;self.page(0)
        n=self.number()
        if not n:return
        try:
            self.chapter=chapter=source.load_chapter(self.paths[n],n)
        except ERRORS as exc:
            self.note.config(text='章节暂时无法打开');self.status.config(text=str(exc));return
        self.note.config(text=f'第{n}章    {chapter.notice}')
        self.body.config(state='normal');self.body.insert('1.0',chapter.text);self.body.config(state='disabled')
        self.length()
        old=next(((job,src) for num,_,job,src in self.records if num==n and job),None)
        status='只会新建剧情草稿，点「开始编排」才会启动本地导演。'
        if old:
            self.job,src=old;self.resume.config(state='normal')
            status=('原文或前文记录有更新。' if src.get('digest')!=chapter.source['digest'] else '这一章做过分镜。')+'重新编排会保留旧作品。'
        self.status.config(text=status);self.go.config(state='normal');self.plain.config(state='normal')

    def segment(self):
        return self.body.get('sel.first','sel.last').strip() if self.body.tag_ranges('sel') else self.chapter.text

    def length(self,*_):
        if not self.chapter:return
        text=self.segment()
        hint='文中提到的人物排在前面，请核对同名角色。' if self.chapter.people else '没有人物档案，可以手填名字，也可以只导入文字。'
        self.size.config(text=('已选片段' if self.body.tag_ranges('sel') else '整章')+f'  {len(text)} 字    ·    '+hint)
        choices=self.chapter.candidates(text)
        for field,_ in self.details:field.config(values=choices)

    def change(self,i):
        name=self.names[i].get().strip()
        card=None
        if self.chapter and name:
            key=source.previous_card(self.records,self.chapter.source,name)
            card=self.library.get(key)
        try:self.show(i,card)
        except ERRORS:self.show(i,None)

    def show(self,i,card):
        path=character(card)[0] if card else None
        face=self.faces[i];face.image=materials.thumb(path,(76,58));face.config(image=face.image)
        self.cards[i]=card
        name=self.names[i].get().strip()
        profile=self.chapter.people.get(name,{}) if self.chapter else {}
        info=[card['name'] if card else ('待选图' if name else f'第 {i+1} 人')]
        if profile.get('别名'):info.append('又称'+'、'.join(profile['别名']))
        for k in ('章前','本章登记'):
            values=profile.get(k,{})
            parts=[str(v)+'岁' if key=='年龄' else '已知'+'、'.join(v) if key=='已知' else str(v) for key,v in values.items()]
            if parts:info.append(k+' '+'，'.join(parts))
        self.details[i][1].config(text='    ·    '.join(info).replace('\n',' '))

    def pick(self,i):
        if not self.names[i].get().strip():
            self.status.config(text='请先选或填写小说中的姓名，素材卡可以用任意名字。')
            self.details[i][0].focus_set();return
        def use(card):
            self.library[card['id']]=card
            self.show(i,card)
            self.status.config(text='已选人物图。核对好出镜人物，就可以交给导演。')
        materials.MaterialLibrary(self.win,'人物',use)

    def open_job(self):
        self.win.destroy();self.desk.load_job(self.job)

    def text_only(self):
        text=self.segment()
        if not text:return self.status.config(text='选区里只有空白，请重新选择。')
        if self.desk.import_text(text,self.paths[self.number()].stem):self.win.destroy()

    def snapshot(self):
        text=self.segment()
        if not text:raise ValueError('请选择有正文的段落。')
        src=self.chapter.source
        n=src['number']
        if source.load_chapter(self.paths[n],n).source!=src:
            raise ValueError('原文或人物记录有更新，请刷新章节后再选。')
        roles=[]
        data=dict(title=f"{src['title']} · 第{n}章",look='小说国漫',paths=['',''],names=['',''],
                  descs=['',''],views=[{},{}],materials={},scene='',script='',clean_ref=True,
                  direct=False,pace=False,motion=False,director=dict(story=text,brief='',count=0),
                  novel=dict(src,roles=roles))
        for field,card in zip(self.names,self.cards):
            name=field.get().strip()
            i=len(roles)
            if not name:continue
            if not card:raise ValueError(f'请给「{name}」选一张人物图。')
            if any(source.base(k)==name and k!=name for k in self.chapter.people):
                raise ValueError(f'「{name}」有带标记的档案，请选完整姓名。')
            tag=role_name(name,i)
            path,views=character(card)
            desc=' '.join(card['detail'].splitlines())
            if i<2:
                data['names'][i]=tag
                data['paths'][i],data['views'][i]=path,views
                data['descs'][i]=desc
            else:data.setdefault('extras',[]).append(dict(name=tag,path=path,views=views,desc=desc))
            person=self.chapter.people.get(name,dict(档案=name))
            roles.append(dict(person,name=tag,card=card['id'],slot=i))
        if not roles:raise ValueError('先选第一位出镜人物，或输入人物名。')
        parse(dict(data,script='@图1 站定。'))
        return data

    def create(self):
        from director import Director
        try:
            data=self.snapshot()
            draft=Draft(self.jobs,'剧情');draft.write(data)
            writer=Writer(self.desk,draft=draft)
        except ERRORS as exc:
            self.status.config(text=str(exc));return
        self.win.destroy()
        Director(writer)
