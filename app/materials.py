"""本地素材卡。旧图按原文件名引用，新图按内容存放，改名和收起均不移动图片。"""
from pathlib import Path
import hashlib
import io
import re
import tempfile
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from PIL import Image, ImageTk, ImageOps
from actors import LIB, STILLS, assets
from engines import read, save
from daily import photo

STORE = LIB / '素材库'
KINDS = ('人物', '场景', '道具')
PAPER = '#f3f1eb'
INK = '#162732'
TEAL = '#086e69'


def legacy_id(stem):
    return 'base-' + hashlib.sha256(stem.encode('utf8')).hexdigest()


def image_path(card):
    if card.get('kind')=='人物' and card.get('views',{}).get('正面'):
        return image_path(dict(id='view',image=card['views']['正面']))
    if card['id'].startswith('base-'):
        return assets(STILLS, 'png').get(card['legacy'])
    digest = card.get('image', '')
    if not digest:
        return None
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('图片标识无效。')
    path = STORE / '图片' / (digest + '.png')
    if not path.is_file() or path.is_symlink() or path.resolve().parent != STORE.resolve() / '图片':
        return None
    return path


def catalogue():
    result = {}
    for stem in assets(STILLS, 'png'):
        key = legacy_id(stem)
        result[key] = dict(id=key, legacy=stem, kind='人物', name=stem, tags='', detail='', archived=False)
    for path in (STORE / '卡片').glob('*.json'):
        if path.is_symlink() or not path.is_file():continue
        try:
            card = read(path)
            if not isinstance(card, dict) or card.get('id') != path.stem or card.get('kind') not in KINDS:continue
            if not all(isinstance(card.get(k), str) for k in ('name','tags','detail')):continue
            if type(card.setdefault('archived',False)) is not bool:continue
            if not re.fullmatch(r'(?:[a-f0-9]{64})?',card.get('image','')):continue
            angles=card.get('views',{})
            if not isinstance(angles,dict) or not all(k in VIEWS and isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) for k,v in angles.items()):continue
            if path.stem.startswith('base-'):
                if path.stem != legacy_id(card['legacy']):continue
            elif not re.fullmatch('[0-9a-f]{32}',path.stem):continue
            result[card['id']] = card
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return sorted(result.values(), key=lambda c:(KINDS.index(c['kind']), c['name'].casefold()))


VIEWS=('正面','侧面','背面')


def store_image(image):
    folder=STORE/'图片';folder.mkdir(parents=True,exist_ok=True)
    if folder.resolve()!=STORE.resolve()/'图片':raise ValueError('请检查素材库图片目录。')
    with tempfile.NamedTemporaryFile(dir=folder,suffix='.tmp',delete=False) as file:
        tmp=Path(file.name)
    try:
        image.save(tmp,'PNG')
        if tmp.stat().st_size>32*1024**2:raise ValueError('转成 PNG 后过大，请先缩小图片。')
        with tmp.open('rb') as fp:digest=hashlib.file_digest(fp,'sha256').hexdigest()
        dest=folder/(digest+'.png')
        if not dest.exists():tmp.rename(dest)
        elif dest.is_symlink() or not dest.is_file():raise ValueError('素材库中存在异常路径。')
    finally:tmp.unlink(missing_ok=True)
    return digest


def view_paths(card):
    result={}
    if card['kind']=='人物':
        for label,digest in card.get('views',{}).items():
            path=image_path(dict(id='view',image=digest))
            if not path:raise ValueError(label+'图缺失，请在素材库重新选择。')
            result[label]=path
    return result


def split_sheet(path):
    im=photo(path,'library')
    if im.width<3:raise ValueError('请选择从左到右排列的三视图。')
    # 只在白底上恰有两条内部分隔带时移动切线，复杂背景仍可按等宽切后手动框选。
    import numpy as np
    blank=np.asarray(im).min(axis=(0,2))>=240
    cuts=[round(i*im.width/3) for i in range(4)]
    edges=np.flatnonzero(np.diff(np.r_[False,blank,False])).reshape(-1,2)
    gaps=[int((a+b)//2) for a,b in edges if a and b<im.width]
    if len(gaps)==2 and im.width/6<gaps[0]<im.width/2<gaps[1]<5*im.width/6:
        cuts[1:3]=gaps
    return {v:im.crop((cuts[i],0,cuts[i+1],im.height)) for i,v in enumerate(VIEWS)}


def save_card(card, source=None, views=None):
    card = card.copy()
    card.setdefault('archived',False)
    folder=STORE/'卡片'
    if folder.resolve()!=STORE.resolve()/'卡片':raise ValueError('请检查素材库卡片目录。')
    if card['kind'] not in KINDS or not card['name'].strip():raise ValueError('请填写素材名称。')
    for key in ('name', 'detail', 'tags'):card[key]=card[key].strip()
    if card['kind']=='人物' and not re.fullmatch(r'[\w·-]{1,24}',card['name'].split('·')[0]):
        raise ValueError('人物名用汉字、字母或数字，最多 24 字。可用「青禾·雨衣」区分造型。')
    if not card.get('id'):card['id']=uuid.uuid4().hex
    key=card['id']
    if key.startswith('base-'):
        if key!=legacy_id(card['legacy']) or source:raise ValueError('原基准图不可替换，请另建素材。')
    elif not re.fullmatch('[a-f0-9]{32}',key):raise ValueError('素材标识无效。')
    if views is not None and card['kind']=='人物':
        saved={}
        for label,entry in views.items():
            if label not in VIEWS:raise ValueError('未知人物视图。')
            saved[label]=store_image(entry) if isinstance(entry,Image.Image) else entry
        card['views']=saved
        view_paths(card)
    if card['kind']!='人物':card.pop('views',None)
    if not source and not card.get('views',{}).get('正面') and not card.get('image') and not card.get('legacy'):
        if card['kind']=='人物':raise ValueError('请先选人物图。')
        if not card['detail']:raise ValueError('无图素材请填写描述。')
    if source:card['image']=store_image(photo(source,'library'))
    file=STORE/'卡片'/(key+'.json')
    if file.with_suffix('.json.tmp').is_symlink():raise ValueError('请检查卡片临时文件。')
    save(file,card)
    return card


def shot_image(card,frame=''):
    from direction import view_for
    views=view_paths(card)
    angle=view_for(re.sub('背对着?镜头|背影','背面',frame),views)
    source=views.get(angle) or image_path(card)
    if not source:
        if card.get('legacy') or card.get('image') or card['kind']=='人物':
            raise ValueError('素材图缺失，请先编辑素材，或只用描述。')
        return None
    # 首图决定输出比例，竖版人物用完整主体加虚化衬底。
    data=io.BytesIO()
    photo(source,'compose').save(data,'PNG')
    return data.getvalue()


def save_shot_images(job,shots,pending):
    folder=job/'分镜参考'
    for key in {shot.get('asset') for shot in shots} & pending.keys():
        if folder.resolve()!=job.resolve()/'分镜参考':raise ValueError('请检查作品的分镜参考目录。')
        folder.mkdir(exist_ok=True)
        path=folder/(key.removeprefix('素材:')+'.png')
        if path.is_symlink():raise ValueError('分镜参考图路径异常。')
        if path.exists():
            if path.read_bytes()!=pending[key]:raise ValueError('作品内同名参考图已被改动，请先检查。')
            continue
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
            tmp=Path(f.name)
        try:
            tmp.write_bytes(pending[key]);tmp.rename(path)
        finally:tmp.unlink(missing_ok=True)


def thumb(path, size):
    bg=Image.new('RGB',size,'#e2ebe8')
    if path:
        try:
            with Image.open(path, formats=['PNG','JPEG','WEBP']) as im:
                if im.width*im.height>32_000_000:raise ValueError('图片尺寸过大。')
                im.draft('RGB',size);im.thumbnail(size, Image.Resampling.LANCZOS)
                pic=ImageOps.exif_transpose(im).convert('RGBA')
                bg.paste(pic,((size[0]-pic.width)//2,(size[1]-pic.height)//2),pic)
        except (ValueError,OSError,Image.DecompressionBombError):pass
    return ImageTk.PhotoImage(bg)


class MaterialLibrary:
    def __init__(self, parent, kind=None, apply=None, text_only=None):
        self.timer=None
        self.parent=parent;self.apply=apply;self.kind=kind
        self.win=w=tk.Toplevel(parent);w.title('素材库    ·    漫影助手');w.transient(parent);w.grab_set()
        w.geometry(f'{min(930,w.winfo_screenwidth()-32)}x{min(650,w.winfo_screenheight()-92)}');w.minsize(760,500)
        w.configure(bg=PAPER);w.protocol('WM_DELETE_WINDOW',self.close);w.bind('<Escape>',lambda _:self.close())
        bar=tk.Frame(w,bg=INK,padx=18,pady=12);bar.pack(fill='x')
        tk.Label(bar,text='素材库' if not kind else '选择'+kind,bg=INK,fg='white',font=('Microsoft YaHei UI',16,'bold')).pack(side='left')
        self.tab=tk.StringVar(w,value=kind or '全部');self.search=tk.StringVar(w)
        self.hidden=tk.BooleanVar(w,value=False)
        if not kind:
            for text in ('全部',*KINDS):
                tk.Radiobutton(bar,text=text,indicatoron=False,variable=self.tab,value=text,command=self.refresh,
                               bd=0,padx=10,pady=5,bg=INK,fg='white',selectcolor=TEAL,activebackground=TEAL,activeforeground='white').pack(side='left',padx=3)
        tk.Button(bar,text='＋ 新建素材',bg=TEAL,fg='white',relief='flat',padx=14,pady=5,command=lambda:self.edit(True)).pack(side='right')
        body=tk.Frame(w,bg=PAPER,padx=16,pady=14);body.pack(expand=True,fill='both')
        body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=1);body.rowconfigure(1,weight=1)
        tools=tk.Frame(body,bg=PAPER);tools.grid(row=0,columnspan=2,sticky='ew',pady=(0,12))
        tk.Label(tools,text='搜索',bg=PAPER,fg=INK).pack(side='left',padx=(0,8))
        ttk.Entry(tools,textvariable=self.search,width=28).pack(side='left',fill='x',expand=True)
        self.total=tk.Label(tools,bg=PAPER,fg=TEAL);self.total.pack(side='left',padx=10)
        if not apply:tk.Checkbutton(tools,text='查看已归档',variable=self.hidden,command=self.refresh,bg=PAPER).pack(side='right')
        table=tk.Frame(body,bg='white');table.grid(row=1,column=0,sticky='nsew',padx=(0,12))
        ttk.Style(w).configure('Materials.Treeview',rowheight=62,fieldbackground='white',borderwidth=0)
        self.list=tree=ttk.Treeview(table,show='tree',style='Materials.Treeview',selectmode='browse',height=5)
        tree.column('#0',width=325,minwidth=175);scroll=ttk.Scrollbar(table,command=tree.yview)
        scroll.pack(side='right',fill='y');tree.configure(yscrollcommand=scroll.set);tree.pack(fill='both',expand=True)
        tree.bind('<<TreeviewSelect>>',self.show);tree.bind('<Double-Button-1>',lambda e:self.use() if apply else self.edit())
        tree.bind('<Return>',lambda e:self.use() if apply else self.edit())
        pane=tk.Frame(body,bg='white',padx=14,pady=12);pane.grid(row=1,column=1,sticky='nsew');pane.columnconfigure(0,weight=1);pane.rowconfigure(3,weight=1)
        self.title=tk.Label(pane,anchor='w',bg='white',fg=INK,font=('Microsoft YaHei UI',13,'bold'),width=24);self.title.grid(row=0,sticky='ew')
        self.pic=tk.Label(pane,bg='#e2ebe8',fg=TEAL);self.pic.grid(row=1,sticky='ew',pady=8)
        self.tags=tk.Label(pane,anchor='w',bg='white',fg=TEAL,width=25);self.tags.grid(row=2,sticky='ew')
        self.details=ScrolledText(pane,height=3,width=28,wrap='char',relief='flat',bg='white',fg=INK,pady=6,state='disabled');self.details.grid(row=3,sticky='nsew')
        actions=tk.Frame(pane,bg='white');actions.grid(row=4,sticky='ew',pady=(6,0))
        self.buttons=[]
        def button(text,command):
            b=ttk.Button(actions,text=text,width=8,command=command);b.pack(side='left',padx=(0,4));self.buttons.append(b);return b
        button('编辑',self.edit)
        if not apply:self.archive=button('归档',self.toggle)
        if text_only:button('只用描述',lambda:self.use(text_only))
        else:button('复制描述',self.copy)
        if apply:button('使用'+(kind or '素材'),self.use)
        else:button('写剧情',self.write)
        self.status=tk.StringVar(w);tk.Label(w,textvariable=self.status,bg=PAPER,fg='#42625c',anchor='w',padx=16,pady=7).pack(side='bottom',fill='x')
        self.hint='使用素材会替换本镜参考图。只用描述会保留原图，把文字追加到首帧构图。' if text_only else ('双击即可使用，选中后也可编辑。' if self.apply else '搜索名称、标签或描述。归档保留文件和旧作品。')
        self.search.trace_add('write',self.refresh);self.refresh()

    def close(self):
        if self.timer:self.win.after_cancel(self.timer)
        self.win.destroy()
        if isinstance(self.parent,tk.Toplevel) and self.parent.winfo_exists():self.parent.grab_set()

    def refresh(self,*_,select=None):
        if self.timer:self.win.after_cancel(self.timer);self.timer=None
        key=select or self.list.focus();self.cards={};self.images=[]
        self.list.delete(*self.list.get_children());words=self.search.get().casefold().split()
        for c in catalogue():
            if self.tab.get() not in ('全部',c['kind']) or self.hidden.get()!=c['archived']:continue
            text=' '.join(c[k] for k in ('name','detail','tags')).casefold()
            if not all(word in text for word in words):continue
            key_id=c['id'];self.cards[key_id]=c
            self.list.insert('', 'end',iid=key_id,text='  '+c['kind']+'    '+c['name'])
        self.total.config(text=f'{len(self.cards)} 项')
        if self.cards:
            key=key if key in self.cards else next(iter(self.cards))
            self.list.selection_set(key);self.list.focus(key);self.list.see(key)
        self.show();self.status.set(self.hint)
        self.load_images(iter(self.cards),self.cards)

    def load_images(self,keys,current):
        if current is not self.cards:return
        for key in keys:
            try:path=image_path(current[key])
            except ValueError:continue
            if not path:continue
            icon=thumb(path,(76,50));self.images.append(icon);self.list.item(key,image=icon)
            self.timer=self.win.after(5,self.load_images,keys,current);break

    def selected(self):
        ids=self.list.selection()
        return self.cards.get(ids[0]) if ids else None

    def show(self,*_):
        c=self.selected()
        for b in self.buttons:b.config(state='normal' if c else 'disabled')
        if not self.apply:self.archive.config(text='恢复' if self.hidden.get() else '归档')
        self.title.config(text=c['name'] if c else '暂无匹配素材')
        self.tags.config(text=(c['kind']+'  '+' '.join(c.get('views',{}))+'    '+c['tags']) if c else '')
        path=image_path(c) if c else None
        image=thumb(path,(318,173)) if path else None
        label='图片缺失' if c and (c.get('image') or c.get('legacy')) else '文字素材'
        self.pic.config(image=image or '',text='' if image else (label if c else '点击右上角新建素材'));self.pic.image=image
        self.details.config(state='normal');self.details.delete('1.0','end')
        if c:self.details.insert('1.0',c['detail'] or '点编辑补充外观、布景或道具描述。')
        self.details.config(state='disabled')

    def edit(self,new=False):
        src=None if new else self.selected()
        if not new and not src:return
        card=src.copy() if src else dict(name='',kind=self.kind or ('人物' if self.tab.get()=='全部' else self.tab.get()),tags='',detail='',archived=False)
        dlg=tk.Toplevel(self.win);dlg.title('新建素材' if new else '编辑素材');dlg.transient(self.win);dlg.grab_set()
        f=ttk.Frame(dlg,padding=16);f.pack(fill='both',expand=True);f.columnconfigure(1,weight=1);f.rowconfigure(4,weight=1)
        kind=ttk.Combobox(f,state='disabled' if self.kind else 'readonly',values=KINDS,width=16);kind.set(card['kind']);kind.grid(row=0,column=1,sticky='w')
        ttk.Label(f,text='分类').grid(row=0,column=0,sticky='w',padx=(0,12))
        values={}
        for i,(field,label) in enumerate((('name','名称'),('tags','标签')),1):
            ttk.Label(f,text=label).grid(row=i,column=0,sticky='w')
            entry=ttk.Entry(f,width=44);entry.insert(0,card[field]);entry.grid(row=i,column=1,sticky='ew',pady=5);values[field]=entry
        ttk.Label(f,text='描述').grid(row=4,column=0,sticky='nw')
        notes=ScrolledText(f,width=42,height=5,wrap='char',padx=6,pady=6);notes.insert('1.0',card['detail']);notes.grid(row=4,column=1,sticky='nsew')
        ttk.Label(f,text='人物填外观，场景填布景和光影。场景、道具可只存文字。').grid(row=5,columnspan=2,sticky='w',pady=8)
        source=None
        preview=tk.Label(f,bg='#e2ebe8');preview.grid(row=6,column=1,sticky='ew')
        existing=image_path(dict(src,views={})) if src else None
        def display(path):
            preview.image=thumb(path,(254,130)) if path else None
            preview.config(image=preview.image or '',text='' if path else '未选图片')
        display(existing)
        def choose():
            nonlocal source
            p=filedialog.askopenfilename(parent=dlg,title='选择素材图片',filetypes=[('图片','*.png *.jpg *.jpeg *.webp')])
            if not p:return
            source=Path(p);display(source)
            if not values['name'].get().strip():values['name'].insert(0,source.stem)
        if card.get('legacy'):ttk.Label(f,text='原基准图').grid(row=6,column=0)
        else:ttk.Button(f,text='选图',command=choose).grid(row=6,column=0)
        views=dict(card.get('views',{}))
        def update_views():
            summary.config(text='、'.join(v for v in VIEWS if v in views) or '可用正面图代替主图')
            if kind.get()=='人物':row.grid()
            else:row.grid_remove()
        def view_editor():
            sub=tk.Toplevel(dlg);sub.title('人物三视图');sub.transient(dlg);sub.grab_set()
            body=ttk.Frame(sub,padding=14);body.pack()
            ttk.Label(body,text='横排正、侧、背优先沿白色间隙切分，否则等分。点「框选」可裁去杂物，空位可直接从主图框选。').grid(row=0,columnspan=3,pady=8)
            draft=views.copy();panels={}
            def redraw():
                for v,panel in panels.items():
                    item=draft.get(v)
                    if isinstance(item,Image.Image):
                        im=item.copy();im.thumbnail((180,240),Image.Resampling.LANCZOS);pic=ImageTk.PhotoImage(im)
                    else:pic=thumb(image_path(dict(id='view',image=item)),(180,240)) if item else None
                    panel.config(image=pic or '',text='' if pic else '未添加');panel.image=pic
            def pick(v=None):
                file=filedialog.askopenfilename(parent=sub,title='选择'+(v or '横排三视图'),filetypes=[('图片','*.png *.jpg *.jpeg *.webp')])
                if not file:return
                try:
                    if v:draft[v]=photo(file,'library')
                    else:draft.update(split_sheet(file))
                    redraw()
                except Exception as err:messagebox.showerror('检查视图',str(err),parent=sub)
            def crop(v):
                item=draft.get(v)
                try:
                    if isinstance(item,Image.Image):original=item
                    else:
                        path=image_path(dict(id='view',image=item)) if item else source or existing
                        if not path:raise ValueError('请先选主图，或先添加这个角度的图片。')
                        original=photo(path,'library')
                except Exception as err:messagebox.showerror('检查图片',str(err),parent=sub);return
                tool=tk.Toplevel(sub);tool.title('框选'+v+'人物');tool.transient(sub);tool.grab_set()
                small=original.copy();small.thumbnail((min(880,tool.winfo_screenwidth()-90),min(530,tool.winfo_screenheight()-205)),Image.Resampling.LANCZOS)
                ttk.Label(tool,text='拖出矩形保留人物。只更新此视图，保留原图。').pack(pady=8)
                canvas=tk.Canvas(tool,width=small.width,height=small.height,bd=0,highlightthickness=0,cursor='crosshair');canvas.pack()
                canvas.pic=ImageTk.PhotoImage(small);canvas.create_image(0,0,image=canvas.pic,anchor='nw')
                rect=canvas.create_rectangle(0,0,0,0,outline='#33ffc7',width=2)
                origin=[0,0]
                def begin(e):
                    origin[:]=[e.x,e.y];canvas.coords(rect,e.x,e.y,e.x,e.y);confirm.config(state='disabled')
                def drag(e):
                    x,y=origin
                    canvas.coords(rect,x,y,max(0,min(e.x,small.width)),max(0,min(e.y,small.height)))
                    confirm.config(state='normal')
                def close_crop():tool.destroy();sub.grab_set()
                def accept():
                    x,y,a,b=canvas.coords(rect);sx=original.width/small.width;sy=original.height/small.height
                    box=(round(min(x,a)*sx),round(min(y,b)*sy),round(max(x,a)*sx),round(max(y,b)*sy))
                    if box[2]<=box[0] or box[3]<=box[1]:return
                    draft[v]=original.crop(box);redraw();close_crop()
                canvas.bind('<ButtonPress-1>',begin);canvas.bind('<B1-Motion>',drag);tool.protocol('WM_DELETE_WINDOW',close_crop)
                confirm=ttk.Button(tool,text='保留框内人物',command=accept,state='disabled');confirm.pack(side='right',pady=8,padx=6)
                ttk.Button(tool,text='取消',command=close_crop).pack(side='right')
            def clear(v):draft.pop(v,None);redraw()
            for i,v in enumerate(VIEWS):
                cell=tk.Frame(body,bg='#e2ebe8',width=188,height=248);cell.grid(row=1,column=i,padx=4);cell.grid_propagate(False)
                panels[v]=tk.Label(cell,bg='#e2ebe8');panels[v].place(relx=.5,rely=.5,anchor='center')
                actions=ttk.Frame(body);actions.grid(row=2,column=i,pady=8)
                ttk.Button(actions,text='选'+v,width=7,command=lambda k=v:pick(k)).pack(side='left')
                ttk.Button(actions,text='框选',width=5,command=lambda k=v:crop(k)).pack(side='left',padx=2)
                ttk.Button(actions,text='移除',width=5,command=lambda k=v:clear(k)).pack(side='left',padx=3)
            def done(keep=False):
                if keep:views.clear();views.update(draft);update_views()
                sub.destroy();dlg.grab_set()
            ttk.Button(body,text='导入横排三视图',command=pick).grid(row=3,column=0,pady=8)
            ttk.Button(body,text='取消',command=done).grid(row=3,column=1)
            ttk.Button(body,text='应用到素材',command=lambda:done(True)).grid(row=3,column=2)
            sub.protocol('WM_DELETE_WINDOW',done);redraw()
        row=ttk.Frame(f);row.grid(row=7,columnspan=2,sticky='ew',pady=(8,0))
        ttk.Button(row,text='人物三视图',command=view_editor).pack(side='left');summary=ttk.Label(row);summary.pack(side='left',padx=8)
        kind.bind('<<ComboboxSelected>>',lambda e:update_views());update_views()
        def close():dlg.destroy();self.win.grab_set()
        def submit():
            try:
                c=save_card(dict(card,kind=kind.get(),detail=notes.get('1.0','end-1c'),**{k:e.get() for k,e in values.items()}),source,views)
            except Exception as exc:messagebox.showerror('素材未保存',str(exc),parent=dlg);return
            close();self.search.set('');self.hidden.set(c['archived'])
            if self.tab.get()!='全部':self.tab.set(c['kind'])
            self.refresh(select=c['id']);self.status.set('已保存，'+c['name'])
        buttons=ttk.Frame(f);buttons.grid(row=8,columnspan=2,sticky='e',pady=(14,0))
        ttk.Button(buttons,text='取消',command=close).pack(side='left',padx=6)
        ttk.Button(buttons,text='保存素材',command=submit).pack(side='left')
        dlg.protocol('WM_DELETE_WINDOW',close);values['name'].focus_set()

    def toggle(self):
        c=self.selected()
        if not c:return
        try:save_card(dict(c,archived=not c['archived']))
        except (OSError,ValueError) as e:messagebox.showerror('状态未更新',str(e),parent=self.win);return
        self.refresh()

    def copy(self):
        c=self.selected()
        if c:
            self.win.clipboard_clear();self.win.clipboard_append(c['detail'] or c['name']);self.status.set('已复制，可粘贴到分镜。')

    def use(self,action=None):
        c=self.selected()
        if not c:return
        try:
            if (action or self.apply)(c) is False:return
        except Exception as exc:messagebox.showerror('无法选用',str(exc),parent=self.win);return
        self.close()

    def write(self):
        c=self.selected()
        if c and getattr(self,'start_writer',None):self.close();self.start_writer(c)
