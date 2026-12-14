"""参考图直接建分镜，无需把动作交给小说拆镜模型改写。"""
from pathlib import Path
import shutil
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image,ImageOps,ImageTk
from actors import STILLS,assets,QUIET
from engines import check_plan,save
from direction import split_cut
from studio import project,JOBS

MODES={'同框图直接开拍':'direct','参考重构，可用两张图':'compose','原位微调，人物一致性 LoRA':'consistent','换机位，续镜 LoRA':'scene'}
NAMES=('甲说话','乙说话','无台词')
SAMPLE=JOBS/'落叶/首帧/02.png'


def photo(path,mode):
    p=Path(path)
    if not p.is_file() or p.suffix.lower() not in ('.png','.jpg','.jpeg','.webp') or p.stat().st_size>32*1024**2:
        raise ValueError('请选择不超过 32 MB 的 PNG、JPEG 或 WebP 图片。')
    with Image.open(p,formats=['PNG','JPEG','WEBP']) as im:
        if im.width*im.height>32_000_000 or getattr(im,'is_animated',False):raise ValueError('请用不超过 3200 万像素的静态图片。')
        im.draft('RGB',(1920,1088))
        img=ImageOps.exif_transpose(im)
        if 'A' in img.getbands() or 'transparency' in img.info:
            rgba=img.convert('RGBA');img=Image.new('RGB',img.size,'white');img.paste(rgba,mask=rgba.getchannel('A'))
        else:img=img.convert('RGB')
        if mode=='library':
            img.info.clear();return img
        if mode=='compose':
            canvas=ImageOps.fit(img,(960,544),method=Image.Resampling.LANCZOS)
            from PIL import ImageFilter
            canvas=canvas.filter(ImageFilter.GaussianBlur(36))
            fit=ImageOps.contain(img,(960,544),method=Image.Resampling.LANCZOS)
            canvas.paste(fit,((960-fit.width)//2,(544-fit.height)//2));img=canvas
        else:img=ImageOps.fit(img,(960,544),method=Image.Resampling.LANCZOS)
        img.info.clear();return img


def create(title,mode,paths,a,b,frame,rows,motion):
    if mode not in MODES.values() or not paths[0]:raise ValueError('请先选择主图。')
    if not a or len(a)>80 or len(b)>80:raise ValueError('请给甲填写简短外观，甲乙各不超过 80 字。')
    if paths[1] and (mode!='compose' or not b):raise ValueError('分开的第二张图需要选参考重构，并填写乙的外观。')
    if mode!='direct' and not frame:raise ValueError('请填写起始构图或对参考图的修改要求。')
    if mode=='direct':frame='使用指定同框图，按预览裁切。'
    shots=[];summary=[title or '日常短片',f'甲  {a}']
    if b:summary.append(f'乙  {b}')
    for i,(action,speaker,line) in enumerate(rows,1):
        if not action and not line:continue
        action,cut=split_cut(action)
        action=action.strip()
        if not action:raise ValueError(f'第 {i} 行请写清动作。')
        if speaker not in ('A','B','') or (speaker=='B' and not b):raise ValueError('请先填写互动对象乙。')
        if not speaker and line:raise ValueError(f'第 {i} 行已有台词，请选择说话人。')
        if speaker and not line:raise ValueError(f'第 {i} 行需要台词，也可以选无台词。')
        shot=dict(frame=frame,action=action,voice='对白' if speaker else QUIET,line=line,cast_a=a,cast_b=b,talker=speaker,
            motion_repair=motion,ambience=.65,sound='Quiet natural ambience, gentle movement sounds.',ref=0)
        if not shots:shot['still_mode']=mode
        elif cut:
            shot.update(still_mode='compose',frame='重新取景，描绘动作即将开始的瞬间。'+action)
        else:
            shot.update(still_mode='compose',chain=True,ref=len(shots),frame='描绘动作完成的瞬间。'+action)
        shots.append(shot);summary.append(f'镜头 {len(shots)}  {action}'+(f'\n{a if speaker=="A" else b}说  {line}' if line else ''))
    if not shots:raise ValueError('请至少填写一条动作。')
    plan=check_plan(dict(story_input=len(shots)>1,title=title or '日常短片',style='保持两位角色在参考图中的造型与配色。' if b else '保持参考角色的造型与配色。',look='日常可爱',shots=shots))
    images=[photo(p,mode) if p else None for p in paths]
    job=project('\n'.join(summary));refs=job/'日常参考';refs.mkdir()
    for name,img in zip('AB',images):
        if img:img.save(refs/(name+'.png'))
    if mode=='direct':
        shutil.copyfile(refs/'A.png',job/'指定首帧'/'01.png')
    save(job/'分镜.json',plan);return job


class Daily:
    def __init__(self,desk):
        self.desk=desk;d=self.win=tk.Toplevel(desk.root);d.title('日常创作 · 参考图拍短片');d.transient(desk.root);d.grab_set()
        body=ttk.Frame(d,padding=(18,12));body.pack(fill='both',expand=True);body.columnconfigure(1,weight=1)
        def label(row,text):ttk.Label(body,text=text).grid(row=row,column=0,sticky='w',padx=(0,10),pady=5)
        def entry(row,text):
            label(row,text);e=ttk.Entry(body);e.grid(row=row,column=1,columnspan=3,sticky='ew');return e
        self.title=entry(0,'片名');label(1,'开场方式')
        self.mode=ttk.Combobox(body,values=list(MODES),state='readonly',width=31);self.mode.current(0);self.mode.grid(row=1,column=1,sticky='w')
        self.motion=tk.BooleanVar(d,value=False)
        ttk.Checkbutton(body,text='动作连贯修复 LoRA',variable=self.motion).grid(row=1,column=2,sticky='w')
        if SAMPLE.is_file():ttk.Button(body,text='填入小橘示例',command=self.sample).grid(row=1,column=3)
        self.library=assets(STILLS,'png');self.picks=[];self.thumbs=[];self.paths=['','']
        for i,name in enumerate(['主图或甲','乙的单独图']):
            label(i+2,name);pick=ttk.Combobox(body,state='readonly',values=['未选择']+list(self.library),width=31);pick.current(0);pick.grid(row=i+2,column=1,sticky='w')
            pick.bind('<<ComboboxSelected>>',lambda _,k=i:self.choose(k,self.library.get(self.picks[k].get(),'')))
            ttk.Button(body,text='选本地图片',command=lambda k=i:self.browse(k)).grid(row=i+2,column=2,sticky='w')
            thumb=ttk.Label(body);thumb.grid(row=i+2,column=3,pady=2);self.thumbs.append(thumb);self.picks.append(pick)
        self.a=entry(4,'甲，左侧');self.b=entry(5,'乙，右侧');self.frame=entry(6,'起始构图')
        self.tip=ttk.Label(body,foreground='#086e69');self.tip.grid(row=7,column=0,columnspan=4,sticky='w',pady=6)
        self.mode.bind('<<ComboboxSelected>>',self.refresh)
        ttk.Label(body,text='每行一镜，默认接上镜末帧。另起镜头请在动作前加【切镜】。对话一镜一句。').grid(row=8,column=0,columnspan=4,sticky='w',pady=6)
        lines=ttk.Frame(body);lines.grid(row=9,column=0,columnspan=4,sticky='ew');lines.columnconfigure(0,weight=1)
        for col,text in enumerate(('动作与互动','说话人','台词')):ttk.Label(lines,text=text).grid(row=0,column=col,sticky='w')
        self.rows=[]
        for i in range(4):
            x=ttk.Entry(lines,width=44);w=ttk.Combobox(lines,state='readonly',values=NAMES,width=8);w.current(2);y=ttk.Entry(lines,width=24)
            for j,e in enumerate((x,w,y)):e.grid(row=i+1,column=j,padx=(0,5),pady=3,sticky='ew')
            self.rows.append((x,w,y))
        ttk.Label(body,text='原生对白由视频模型发声。外配请在编辑分镜里选画外对白，外配不驱动口型。').grid(row=10,column=0,columnspan=4,sticky='w',pady=8)
        ttk.Button(body,text='创建分镜，回工作台预演',command=self.commit).grid(row=11,column=1,columnspan=3,sticky='e',pady=4)
        self.refresh();d.update_idletasks();d.minsize(d.winfo_reqwidth(),d.winfo_reqheight())

    def browse(self,k):
        p=filedialog.askopenfilename(parent=self.win,title='选择角色或同框参考',filetypes=[('参考图','*.png *.jpg *.jpeg *.webp')])
        if p:
            if k==1:self.mode.current(1);self.refresh()
            self.choose(k,Path(p))

    def choose(self,k,path):
        if k==1 and path and self.mode.current()!=1:self.mode.current(1);self.refresh()
        try:
            preview=ImageTk.PhotoImage(photo(path,MODES[self.mode.get()]).resize((128,72),Image.Resampling.LANCZOS)) if path else None
        except Exception as exc:
            self.picks[k].set(Path(self.paths[k]).name if self.paths[k] else '未选择');messagebox.showerror('图片读取失败',str(exc),parent=self.win);return
        self.paths[k]=path;self.picks[k].set(Path(path).name if path else '未选择')
        self.thumbs[k].configure(image=preview or '');self.thumbs[k].image=preview

    def refresh(self,*_):
        mode=MODES[self.mode.get()];self.frame.configure(state='disabled' if mode=='direct' else 'normal')
        if mode!='compose':self.choose(1,'')
        if self.paths[0]:self.choose(0,self.paths[0])
        self.tip.configure(text={'direct':'预览即开场。竖图会居中裁切。选乙的单独图会切换到参考重构。','compose':'单图重构或两图同框，写清环境和两人的起始姿势。先预演检查人物。','consistent':'只改表情或局部衣物，保持位置。请用单张同框图。','scene':'先写新机位和景别，再写起始画面。请用一张参考图。'}[mode])

    def sample(self):
        self.mode.current(0);self.refresh();self.choose(0,SAMPLE)
        for e,t in ((self.title,'你的新帽子'),(self.a,'橘色蘑菇头的小橘'),(self.b,'头顶黄叶的灰麻雀'),(self.rows[0][0],'小橘看向麻雀，笑着开口。麻雀歪头，头上的叶子跟着轻轻晃动。'),(self.rows[0][2],'你也有新帽子啦。')):
            e.delete(0,'end');e.insert(0,t)
        self.rows[0][1].current(0)

    def commit(self):
        rows=[(x.get().strip(),('A','B','')[w.current()],y.get().strip()) for x,w,y in self.rows]
        try:job=create(self.title.get().strip(),MODES[self.mode.get()],self.paths,self.a.get().strip(),self.b.get().strip(),self.frame.get().strip(),rows,self.motion.get())
        except Exception as exc:messagebox.showerror('日常分镜',str(exc),parent=self.win);return
        self.win.destroy();self.desk.load_job(job);self.desk.say('日常分镜已就绪。先看首帧配音预演，原生对白在生成动态视频后可听。')
