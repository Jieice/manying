"""单人视频跟随，独立于分镜和首帧视频制作。"""
from pathlib import Path
from datetime import datetime
import json
import math
import os
import threading
import queue
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from PIL import Image,ImageOps
from engines import ROOT, STOP, read, save, engine, checkpoint
from studio import single_job
from edit import run, FF, PROBE
from render import submit

OUT=ROOT/'作品/视频跟随'
PRESETS=read(ROOT/'app/workflows/follow_prompts.json')
DURATION='5.166667'


LIGHTS=('沿用模板','按角色图重绘光影','二次元柔光')


def light_prompt(prompt,light):
    if light==LIGHTS[0]:return prompt
    if light not in LIGHTS:raise ValueError('请检查光影选项。')
    note=('Use <Video 1> only for movement, timing, framing and camera path. Preserve the layout, '
          'but redraw the environment and all light and shadow shapes in the art style of <Picture 1>. '
          'Replace photographic shadows, skin highlights and exposure changes. ')
    if light==LIGHTS[1]:
        note+=('Choose a coherent light direction and palette from <Picture 1>. Apply the same light '
               'to the performer, clothing, hair and painted background, stable throughout the take.')
    else:
        note+=('Soft warm light from upper left. Hand-painted anime background, clean two-tone cel shadows, '
               'small restrained highlights and soft contact shadows. Keep light direction and exposure constant.')
    # 在保留规则里区分布局与画风，避免模板同时要求保留真人照片背景。
    prompt=prompt.replace('framing, background, position','framing, background layout, position')
    prompt=prompt.replace('Keep the original locked camera and pale wall.',
                          'Keep the locked camera and the position of the wall. Paint it in the character art style.')
    before,sep,after=prompt.partition('detailed_description:')
    if not sep:before,sep,after=prompt.partition('overall_soundscape:')
    return before.rstrip()+' '+note+'\n\n'+sep+after


def graph(prompt,seed):
    g=read(ROOT/'app/workflows/follow.api.json')
    if not prompt.strip():raise ValueError('请填写提示词。')
    if not 0<=seed<2**64:raise ValueError('请填写有效的非负种子。')
    g['16']['inputs']['prompt']=prompt
    g['37']['inputs']['noise_seed']=seed
    return g


def check(path,w,h):
    meta=json.loads(run([PROBE,'-v','error','-select_streams','v:0','-show_entries',
        'stream=width,height,nb_frames,r_frame_rate','-of','json',path],path.parent))['streams'][0]
    if (meta['width'],meta['height'],meta.get('nb_frames'),meta['r_frame_rate'])!=(w,h,'124','24/1'):
        raise ValueError('需要完整的 124 帧，请前移起点或换用更长的参考视频。')
    run([FF,'-v','error','-xerror','-nostdin','-i',path,'-f','null','-'],path.parent)


def prepare(work,video,role,start):
    if not video.is_file() or not role.is_file():raise ValueError('请选择参考视频和单角色图片。')
    if not math.isfinite(start) or start<0:raise ValueError('起始秒数应为非负数字。')
    dest=work/'input';dest.mkdir(exist_ok=True,parents=True)
    with Image.open(role) as img:
        im=ImageOps.exif_transpose(img).convert('RGB');im.thumbnail((768,768),Image.Resampling.LANCZOS)
        im.save(dest/'role.png')
    run([FF,'-nostdin','-v','error','-y','-ss',str(start),'-i',video,'-an','-vf',
         'fps=24,scale=640:352:force_original_aspect_ratio=increase,crop=640:352,setsar=1',
         '-frames:v','124','-c:v','libx264','-crf','14','-pix_fmt','yuv420p',dest/'dance.mp4'],work)
    check(dest/'dance.mp4',640,352)
    return dest/'dance.mp4'


def finish(job,raw,video,start):
    out=job/'成片.mp4';temp=job/'合成中.mp4'
    run([FF,'-v','error','-nostdin','-y','-i',raw,'-ss',str(start),'-i',video,'-map','0:v:0','-map','1:a:0?',
         '-c:v','copy','-c:a','aac','-b:a','192k','-t',DURATION,'-map_metadata','-1','-movflags','+faststart',temp],job)
    check(temp,1344,768);temp.replace(out);return out


def produce(job,video,role,start,prompt,seed,note,preview=False):
    g=graph(prompt,seed)
    work=job/'运行记录/跟随';save(job/'选用素材.json',dict(video=str(video),role=str(role),start=start,prompt=prompt,seed=seed))
    note('正在裁切参考视频并核对帧数。')
    clip=prepare(work,video,role,start)
    if preview:return clip
    checkpoint()
    with single_job(),engine(job,'跟随',note,disable_pinned=True) as inst:
        note('正在生成原生 768p，约半小时。')
        raw=submit(inst,g,'4',work/'运行.json',note,allow_long=True)
    checkpoint();note('正在合并参考视频原声，核对画幅和帧数。')
    return finish(job,raw,video,start)


class Follow:
    def __init__(self,root):
        self.win=w=tk.Toplevel(root);w.title('视频跟随    /    Ref2VA · 原生 768p');w.transient(root);w.grab_set()
        self.busy=False;self.events=queue.Queue();self.result=None
        f=ttk.Frame(w,padding=16);f.pack(fill='both',expand=True);f.columnconfigure(1,weight=1);f.rowconfigure(5,weight=1)
        ttk.Label(f,text='单人横屏，截取 5.17 秒，输出 1344 × 768，24 fps。请先预览裁切范围。').grid(row=0,columnspan=2,sticky='w',pady=(0,10))
        self.paths=[];self.controls=[]
        for i,(title,types) in enumerate([('参考视频','*.mp4 *.mov *.mkv *.webm'),('单角色图','*.jpg *.jpeg *.png *.webp')],1):
            entry=ttk.Entry(f,width=62);entry.grid(row=i,column=1,sticky='ew',pady=3,padx=(8,0));self.paths.append(entry)
            def choose(e=entry,t=title,filters=types):
                path=filedialog.askopenfilename(parent=w,title=t,filetypes=[(t,filters)])
                if path:e.delete(0,'end');e.insert(0,path)
            button=ttk.Button(f,text=title,command=choose);button.grid(row=i,column=0);self.controls.extend([entry,button])
        row=ttk.Frame(f);row.grid(row=3,columnspan=2,sticky='ew',pady=8)
        ttk.Label(row,text='起始秒数  ').pack(side='left');self.start=ttk.Entry(row,width=7);self.start.pack(side='left');self.start.insert(0,'0')
        ttk.Label(row,text='    种子  ').pack(side='left');self.seed=ttk.Entry(row,width=12);self.seed.pack(side='left');self.seed.insert(0,'21907')
        self.preset=ttk.Combobox(row,values=list(PRESETS),width=18,state='readonly');self.preset.current(0);self.preset.pack(side='right')
        ttk.Label(row,text='提示词模板  ').pack(side='right')
        ttk.Label(f,text='提示词可编辑。手势舞模板描述的是橙发角色，换角色时请同步修改。').grid(row=4,columnspan=2,sticky='w')
        self.prompt=ScrolledText(f,width=72,height=12,wrap='word',padx=6,pady=6);self.prompt.grid(row=5,columnspan=2,sticky='nsew',pady=6)
        def fill(*_):self.prompt.delete('1.0','end');self.prompt.insert('1.0',PRESETS[self.preset.get()])
        self.preset.bind('<<ComboboxSelected>>',fill);fill()
        lighting=ttk.Frame(f);lighting.grid(row=6,columnspan=2,sticky='w',pady=4)
        ttk.Label(lighting,text='光影  ').pack(side='left')
        self.light=ttk.Combobox(lighting,state='readonly',width=18,values=LIGHTS);self.light.current(0);self.light.pack(side='left')
        ttk.Label(lighting,text='   重绘会改变背景和阴影，动作也可能变化。').pack(side='left')
        self.status=tk.StringVar(w,value='预览只看裁切。光影在生成时生效，保留视频原声，无音轨时输出静音。')
        ttk.Label(f,textvariable=self.status,wraplength=640,foreground='#075651').grid(row=7,columnspan=2,sticky='w',pady=6)
        row=ttk.Frame(f);row.grid(row=8,columnspan=2,sticky='w')
        def button(text,cmd):
            b=ttk.Button(row,text=text,command=cmd);b.pack(side='left',padx=(0,8));return b
        self.controls.extend([self.start,self.seed,self.prompt,button('预览裁切',lambda:self.begin(True)),button('生成跟随版',lambda:self.begin(False))])
        self.stop=button('停止',STOP.set);self.stop.config(state='disabled')
        self.play=button('播放结果',lambda:os.startfile(str(self.result)));self.play.config(state='disabled')
        button('作品目录',lambda:os.startfile(str(OUT if OUT.exists() else OUT.parent)))
        w.protocol('WM_DELETE_WINDOW',self.close)

    def close(self):
        if self.busy:
            if messagebox.askyesno('视频跟随','要停止当前任务吗？',parent=self.win):STOP.set()
        else:self.win.destroy()

    def begin(self,preview):
        if self.busy:return
        try:
            video,role=[Path(e.get().strip().strip('"')).resolve(strict=True) for e in self.paths]
            start=float(self.start.get());seed=int(self.seed.get());prompt=self.prompt.get('1.0','end-1c').strip()
            if not video.is_file() or not role.is_file():raise ValueError('请选择视频和角色图。')
            graph(prompt,seed)
            prompt=light_prompt(prompt,self.light.get())
        except (OSError,ValueError) as e:self.status.set('请检查素材、秒数和种子。'+str(e));return
        if not preview and not messagebox.askokcancel('生成跟随版','本机约半小时，期间将大量使用显存，确定生成吗？',parent=self.win):return
        job=OUT/('预览' if preview else datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        self.busy=True;STOP.clear();self.stop.config(state='normal');self.play.config(state='disabled');self.preset.config(state='disabled');self.light.config(state='disabled')
        for b in self.controls:b.config(state='disabled')
        def task():
            try:
                result=produce(job,video,role,start,prompt,seed,self.events.put,preview)
                self.events.put((result,'已完成，'+str(result)))
            except Exception as e:self.events.put((None,'未完成，'+str(e)[:280]))
        def poll():
            while not self.events.empty():
                msg=self.events.get()
                if isinstance(msg,str):self.status.set(msg);continue
                self.result,detail=msg;self.status.set(detail);self.busy=False;self.stop.config(state='disabled');self.preset.config(state='readonly');self.light.config(state='readonly')
                for b in self.controls:b.config(state='normal')
                if self.result:
                    self.play.config(state='normal')
                    if preview:os.startfile(str(self.result))
                return
            self.win.after(150,poll)
        threading.Thread(target=task,daemon=False).start();self.win.after(150,poll)
