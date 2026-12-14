"""漫影助手的本地模型库和 C 站导入窗口。"""
from pathlib import Path
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText
import model_store as store

FIELDS={'name':'名称','version':'版本','base':'适配底模','strength':'建议强度','triggers':'触发词','author':'作者','tags':'标签','notes':'用法备注'}
AUTO='按文件内容识别'
FOLDERS={AUTO:'',**{f'{label}  /  {folder}':folder for folder,label in store.KINDS.items()}}


def size(n):
    return f'{n/2**30:.2f} GiB' if n>=2**30 else f'{n/2**20:.1f} MiB'


class ModelLibrary:
    def __init__(self,root):
        self.win=w=tk.Toplevel(root); w.title('模型库    /    Civitai 与本地权重')
        w.transient(root);w.grab_set();w.protocol('WM_DELETE_WINDOW',self.close)
        self.busy=False;self.events=queue.Queue();self.stop=threading.Event()
        self.items=[];self.widgets=[];self.active=None;self.cards=[]
        body=ttk.Frame(w,padding=(16,12));body.pack(fill='both',expand=True)
        body.columnconfigure(1,weight=1);body.rowconfigure(12,weight=1)
        def line(i):
            f=ttk.Frame(body);f.grid(row=i,column=0,columnspan=2,sticky='ew',pady=4);return f
        def button(frame,title,command):
            b=ttk.Button(frame,text=title,command=command);b.pack(side='left',padx=(0,6));self.widgets.append(b);return b
        def label(i,title):ttk.Label(body,text=title).grid(row=i,column=0,padx=(0,12),sticky='w')
        f=line(0);ttk.Label(f,text='已入库  ').pack(side='left')
        self.saved=ttk.Combobox(f,width=43,state='readonly'); self.saved.pack(side='left',fill='x',expand=True,padx=(0,8))
        self.saved.bind('<<ComboboxSelected>>',self.load_card)
        button(f,'打开目录',self.open_dir); button(f,'复制触发词',self.copy_words)
        ttk.Separator(body).grid(row=1,column=0,columnspan=2,sticky='ew',pady=6)
        f=line(2);ttk.Label(f,text='C 站链接或编号  ').pack(side='left')
        self.link=ttk.Entry(f,width=32);self.link.pack(side='left',fill='x',expand=True,padx=(0,6))
        self.link.bind('<Return>',lambda e:self.query())
        button(f,'查版本',self.query);button(f,'选本地文件',self.choose);button(f,'按哈希查 C 站',self.by_hash)
        label(3,'版本 / 文件');self.versions=ttk.Combobox(body,state='readonly',width=76)
        self.versions.grid(row=3,column=1,sticky='ew',pady=4);self.versions.bind('<<ComboboxSelected>>',self.select)
        label(4,'放入目录');self.folder=ttk.Combobox(body,state='readonly',values=list(FOLDERS));self.folder.current(0)
        self.folder.grid(row=4,column=1,sticky='ew',pady=3)
        self.fields={}
        for i,(key,title) in enumerate(FIELDS.items()):
            row=5+i-(i>=3)
            if key=='strength':
                ttk.Label(base,text='    建议强度  ').pack(side='left');entry=ttk.Entry(base,width=12);entry.pack(side='left')
            else:
                label(row,title)
                if key=='base':
                    base=ttk.Frame(body);base.grid(row=row,column=1,sticky='ew',pady=3)
                    entry=ttk.Entry(base);entry.pack(side='left',expand=True,fill='x')
                else:
                    entry=ttk.Entry(body);entry.grid(row=row,column=1,sticky='ew',pady=3)
            self.fields[key]=entry;self.widgets.append(entry)
        self.description=ScrolledText(body,height=6,width=78,wrap='word',padx=8,pady=6,relief='flat',bg='#ebf1f4',state='disabled')
        self.description.grid(row=12,column=0,columnspan=2,sticky='nsew',pady=5)
        self.status=tk.StringVar(w,value='本地识别默认离线。按哈希查询只发送 SHA-256。原文件会保留。')
        ttk.Label(body,textvariable=self.status,wraplength=680,foreground='#075651').grid(row=13,column=0,columnspan=2,sticky='w',pady=4)
        f=line(14);self.action=button(f,'确认导入',self.commit)
        self.cancel=ttk.Button(f,text='取消任务',command=self.stop.set,state='disabled');self.cancel.pack(side='left')
        self.bar=ttk.Progressbar(f,maximum=100);self.bar.pack(side='left',padx=(12,0),fill='x',expand=True)
        self.refresh();w.update_idletasks();w.minsize(700,520)
        w.geometry(f'{max(740,w.winfo_reqwidth())}x{min(w.winfo_screenheight()-90,max(580,w.winfo_reqheight()))}')
        self.link.focus_set()

    def refresh(self):
        self.cards=[]
        for path in store.CARDS.glob('*.json'):
            try:
                item=store.read(path)
                if path.stem==item['sha256'] and item['folder'] in store.KINDS:
                    store.valid_name(item['filename']);self.cards.append(item)
            except (OSError,ValueError,KeyError,TypeError):continue
        self.saved.config(values=[f"{i.get('base','')}   /   {i['name']}   /   {i.get('version','')}   /   {i['filename']}" for i in self.cards])

    def load_card(self,*_):
        if self.saved.current()>=0:self.display([self.cards[self.saved.current()]])

    def open_dir(self):
        folder=FOLDERS[self.folder.get()]
        try:
            path=store.folder_path(folder) if folder else store.MODELS
            if not path.is_dir():raise ValueError('目录不存在')
            os.startfile(str(path))
        except (ValueError,OSError):
            self.status.set(f'请在环境设置中检查共享模型目录和子目录 {store.MODELS/folder}。')

    def copy_words(self):
        text=self.fields['triggers'].get().strip()
        if not text:self.status.set('当前模型未填写触发词。');return
        self.win.clipboard_clear();self.win.clipboard_append(text);self.status.set('已复制触发词。')

    def close(self):
        if self.busy:
            self.stop.set();self.status.set('正在取消，等当前读写结束后即可关闭。');return
        self.win.destroy()

    def progress(self,stage,n,total):
        if self.stop.is_set():raise InterruptedError('已取消，原文件保留。')
        point=(stage,int(n*100/total))
        if self.last!=point:
            self.last=point;self.events.put(('progress',point))

    def lock(self,busy):
        self.busy=busy
        for obj in self.widgets+[self.link]:obj.config(state='disabled' if busy else 'normal')
        for obj in [self.versions,self.saved,self.folder]:obj.config(state='disabled' if busy else 'readonly')
        self.cancel.config(state='normal' if busy else 'disabled')

    def task(self,status,func,done):
        if self.busy:return
        self.lock(True);self.last=None;self.stop.clear();self.bar.config(value=0);self.status.set(status)
        def worker():
            try:self.events.put(('done',func()))
            except store.requests.RequestException:self.events.put(('error','网络请求失败，请稍后重试或用本地文件。'))
            except Exception as e:self.events.put(('error',str(e)[:300]))
        def poll():
            while not self.events.empty():
                kind,value=self.events.get()
                if kind=='progress':
                    stage,pct=value;self.bar.config(value=pct);self.status.set(f'{stage}中，{pct}%');continue
                self.lock(False)
                if kind=='error':self.status.set(value)
                elif self.stop.is_set() and done!=self.installed:self.status.set('已取消。')
                else:done(value)
                return
            self.win.after(100,poll)
        threading.Thread(target=worker,daemon=False).start();self.win.after(100,poll)

    def query(self):
        if self.busy:return
        url=self.link.get().strip()
        if not url:self.status.set('请粘贴 C 站模型地址或编号。');return
        self.reset()
        self.task('正在查版本和文件…',lambda:store.lookup(url),self.display)

    def choose(self):
        file=filedialog.askopenfilename(parent=self.win,title='选择已下载的安全张量文件',filetypes=[('SafeTensor','*.safetensors')])
        if file:self.pick(Path(file))

    def pick(self,path):
        self.reset();self.link.delete(0,'end')
        self.task('正在检查张量和校验文件…',lambda:[store.local(path,self.progress)],self.display)

    def by_hash(self):
        if not self.active or not (self.active.get('local') or self.saved.current()>=0):
            self.status.set('请先选本地文件或已入库模型，再用其 SHA-256 查询。');return
        local=self.edited()
        def match():
            items=store.lookup(digest=local['sha256'])
            for item in items:
                if item['size']!=local['size']:raise ValueError('C 站文件大小不符，已保留原资料。')
                if local.get('local'):item['local']=local['local']
                item.update(filename=local['filename'],folder=local['folder'] or item['folder'])
                for k in FIELDS:
                    if local[k] and (k!='name' or local[k]!=Path(local['filename']).stem):item[k]=local[k]
            return items
        self.task('正在按 SHA-256 查询 C 站…',match,lambda items:self.display(items,from_hash=True))

    def reset(self):
        self.active=None;self.items=[];self.versions.set('');self.versions.config(values=[]);self.saved.set('')
        for entry in self.fields.values():entry.delete(0,'end')
        self.folder.set(AUTO);self.describe('');self.action.config(text='确认导入')

    def describe(self,text):
        self.description.config(state='normal');self.description.delete('1.0','end')
        self.description.insert('1.0',text);self.description.config(state='disabled')

    def display(self,items,*,from_hash=False):
        self.from_hash=from_hash
        self.items=items
        self.versions.config(values=[f"{i['base']}  /  {i['version']}  /  {size(i['size'])}  /  {i['filename']}" for i in items])
        self.versions.current(0);self.select()

    def select(self,*_):
        i=self.versions.current()
        if i<0:return
        self.active=item=self.items[i].copy()
        self.link.delete(0,'end');self.link.insert(0,item.get('source',''))
        index=next((j for j,c in enumerate(self.cards) if c['sha256']==item['sha256']),None)
        if index is not None:
            self.saved.current(index)
            saved=self.cards[index]
            for key in FIELDS:
                if not self.from_hash and saved.get(key):item[key]=saved[key]
            if not item.get('local'):item.update(folder=saved['folder'],filename=saved['filename'])
        else:self.saved.set('')
        for key,entry in self.fields.items():
            entry.delete(0,'end');entry.insert(0,str(item.get(key) or '').replace('\n',' '))
        self.folder.set(next((k for k,v in FOLDERS.items() if v==item['folder']),AUTO))
        warning=''
        if item.get('model_id')==3079814:warning='此加速 LoRA 用于未加速的 MOSS Base。本机 MOSS Turbo 已合并，避免重复叠加。\n'
        self.describe(warning+f"{item['filename']}  {size(item['size'])}\n"+(item.get('source') or item.get('local',''))+'\n'+item.get('description',''))
        self.action.config(text='校验并保存' if index is not None else ('复制并导入' if item.get('local') else '下载并导入'))
        self.status.set(f"共 {len(self.items)} 个可选文件。请核对版本和底模，强度可留空。" if index is None else '已入库，保存时会重新校验权重。')

    def edited(self):
        return dict(self.active,folder=FOLDERS[self.folder.get()],**{k:v.get().strip() for k,v in self.fields.items()})

    def commit(self):
        if not self.active:self.status.set('请先查版本或选择本地文件。');return
        item=self.edited()
        if self.link.get().strip()!=item.get('source',''):
            self.status.set('链接已修改，请先查版本。');return
        if self.saved.current()>=0 and not item.get('local'):
            target=store.MODELS/item['folder']/item['filename']
            if not target.is_file():
                self.status.set('已登记的文件缺失或目录改变，请选本地文件重新导入。');return
        self.task('正在核对已有文件…',lambda:store.install(item,self.progress),self.installed)

    def installed(self,result):
        path,reused,card=result
        self.refresh();self.display([store.read(card)]);self.bar.config(value=100)
        self.status.set(('复用已有文件。' if reused else '导入成功。')+str(path)+'。模型卡已保存，在 ComfyUI 刷新模型列表即可。')
