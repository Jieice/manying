"""用 @角色 写镜头。保留原文，直接生成助手已有的分镜格式。"""
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from PIL import ImageTk, Image
from actors import STILLS, assets, QUIET
from engines import PRESETS, check_plan, clip_range, save, read
from studio import project, JOBS
from daily import photo
from drafts import Autosave, Draft
from direction import motion_key, motion_notes, motion_source, valid_motion
from direction import bind_roles, role_labels, speech_action, display_action, ANGLE, FACING, CAMERA, SPEECH, dialogue, direction, frame_direction, view_for, TURN, CUTS, split_cut, pair_direction

MODES=('按场景重画首帧','同框图直接开拍')
LIVING_ROOM='真实摄影的客厅，前景是圆形编织地毯，左后方布沙发，右后方落地窗和白纱帘。低角度暖阳从右后方透进来，地毯上投影朝左前方延伸，背景柔和虚化。'
SCENES={'窗边客厅':LIVING_ROOM,
        '古镇雨巷':'雨后古镇的青石小巷，黄昏时分，暖色灯笼从右后方照亮人物，地面有浅浅的积水反光。',
        '秋日公园':'秋日公园的木长椅旁，金黄银杏树在远处虚化，午后暖阳透过枝叶，柔和逆光。',
        '驿站雨夜':'雨夜古驿站的木檐下，右后方一盏昏黄灯笼，冷青色细雨和屋瓦在背景中虚化。'}
SCENE=re.compile(r'^(?:场景|环境|全局|画面)\s*[:：]\s*(.+)$')
NAME=re.compile(r'[\w·-]{1,24}')
SAMPLE='@小橘看向@麻雀，笑着开口。@麻雀歪头，头上的叶子跟着轻轻晃动。@小橘说：“你也有新帽子啦。”'


def parse(data):
    if data.get('extras') or re.search(r'(?m)^【出镜：[^】]+】$',data['script']):
        from scenes import parse_scenes
        return parse_scenes(data)
    names=data['names']; paths=data['paths']; direct=data['direct']
    if not names[0] or any(n and not NAME.fullmatch(n) for n in names):
        raise ValueError('请填写角色名，用汉字、字母或数字，最多 24 字。')
    if names[1] and names[0]==names[1]:raise ValueError('请给两位角色取不同的名字。')
    if not paths[0]:raise ValueError('先选第一张角色图，或点「试写示例」。')
    if not names[1] and data['descs'][1]:raise ValueError('请给第二位角色起一个名字。')
    if paths[1] and not names[1]:raise ValueError('请给第二张图起一个名字。')
    if direct and paths[1]:raise ValueError('两张独立图片请用「按场景重画首帧」。同框直拍只用第一张图。')
    tags={}
    for i,n in enumerate(names):
        if not n:continue
        for key in (n,'图'+str(i+1),'图片'+str(i+1)):
            if key in tags and tags[key]!=i:raise ValueError('角色名和图片编号冲突，请换一个名字。')
            tags[key]=i
    refs=re.compile(r'[@＠]('+ '|'.join(map(re.escape,sorted(tags,key=len,reverse=True)))+r')(?![0-9])')
    additions=data.get('materials',{})
    scene=data['scene'].strip()
    shots=[];entries=[];body=[]
    for no,line in enumerate(data['script'].splitlines(),1):
        line=line.strip()
        if not line:continue
        match=SCENE.fullmatch(line)
        if match:scene='，'.join(filter(None,[scene,match[1]]));continue
        body.append((no,line))
    if not body:raise ValueError('写一行 @角色 和动作。用引号包住台词。')
    has_scene=bool(scene or '场景' in additions)
    setting=bind_roles('，'.join(filter(None,[additions.get('场景',{}).get('text',''),scene])),refs,tags,names)
    scene='，'.join(filter(None,[v['text'] for v in additions.values()]+[scene]))
    if direct and scene:raise ValueError('同框直拍保留原图场景。要调整场景，请换成「按场景重画首帧」。')
    labels=role_labels(names)
    scene=bind_roles(scene,refs,tags,names)
    cast=[(bind_roles(desc.strip(),refs,tags,names) or label) if label else '' for desc,label in zip(data['descs'],labels)]
    angles=['','']
    motions=data.get('director',{}).get('motions',{})
    for no,line in body:
        try:
            for before,spoken,after in dialogue(line,refs):
                def cue(key):
                    matches=re.findall('【'+key+'[:：]([^】]+)】',before)
                    if len(matches)>1:raise ValueError('每镜只能指定一个'+key+'。')
                    return bind_roles(matches[0],refs,tags,names) if matches else ''
                lens,still=cue('摄影'),cue('构图')
                motion=cue('动态')
                before=re.sub('【(?:摄影|构图|动态)[:：][^】]+】','',before)
                before,cut=split_cut(before)
                linked=bool(shots) and not cut
                if not linked:angles=['','']
                before,after,who,obj,camera=direction(before,after,refs,tags,names)
                talker='';line_type=QUIET
                if spoken is not None:
                    if not 1<=len(spoken)<=32:raise ValueError('每句台词需要 1 至 32 字，长句请拆开。')
                    talker='AB'[who];line_type='对白'
                    before=re.sub(SPEECH+r'?\s*[:：]?\s*$','',before)
                    if not before.strip():
                        before=labels[who]
                        after=re.sub(r'^\s*[,，。]?\s*'+re.escape(labels[who])+r'\s*'+SPEECH,'',after)
                else:spoken=''
                act=before.strip(' ，、,：:；;')
                if spoken:act=speech_action(act,labels,who,obj)
                if after.strip(' 。！？，；;'):
                    act=act.rstrip('，。')+'。'+after.strip(' ，。')+'。'
                if not spoken and (not act or act in labels):raise ValueError('请补上动作或带引号的台词。')
                if not spoken and re.search(SPEECH+r'\s*[:：]',act):raise ValueError('请给台词加上单引号或双引号。')
                mode='direct' if direct and not shots else 'compose'
                turn=bool(TURN.search(act))
                if cast[1]:
                    angles,turns,camera=pair_direction(act,camera,angles,linked)
                else:
                    turns={0} if turn else set()
                    angle=next((v for v in ANGLE if v in camera),'')
                    if linked and turn and not angle:
                        angle='背面' if re.search('转身离开|转过身去',act) else '正面'
                    angles[0]=angle or angles[0]
                    if angles[0] and angles[0] not in camera:camera='，'.join(filter(None,[camera,angles[0]]))
                if still:
                    if cast[1]:angles,_,_=pair_direction(still,'',angles,False)
                    else:
                        angle=next((v for v,p in FACING if re.search(p,still)),'')
                        if angle:
                            angles[0]=angle
                            camera='，'.join([x for x in camera.split('，') if x and x not in ANGLE]+[angle])
                if lens:camera='，'.join(filter(None,[lens,camera]))
                frame=scene.rstrip('。')+'。' if scene else ''
                if not linked:
                    if not has_scene and not direct:
                        if data.get('clean_ref',True):frame+='完整的生活场景，前后景层次清楚，柔和侧光，人物与环境有自然的接触阴影。'
                        else:frame+='保留参考图的环境和色调。'
                    if not any(k in camera for k in ('近景','特写','全景','远景','中景')):frame+='中景，主体占画面主要位置，留出动作空间。'
                frame+=frame_direction(camera)
                if cast[1]:
                    frame+=f' 左边是{cast[0]}，右边是{cast[1]}，保持左右位置。'
                    for label,angle in zip(labels,angles):
                        if angle:frame+=f'{label}呈{angle}。'
                elif not linked:frame+=f' 画面主体是{cast[0]}。'
                if mode=='direct':frame='使用指定同框图，按预览裁切。'
                elif still:frame+=('动作结束时，' if linked else '开场时，')+still
                elif linked:
                    frame+='描绘动作完成的瞬间。'+act
                    if turn and not cast[1] and angles[0]=='正面':frame+='人物已转向观察者，能看清正脸和表情，完整保留正面参考的五官、发型、头饰、衣服花纹与配色。'
                    if '第一人称' in camera and '递' in act:frame+='一只手从画面下缘伸入，向对方举着所递物品，手和物品都清晰可见。'
                    if turn and not cast[1] and '递' in shots[-1]['action']:frame+='前景中观察者伸出的手与手持物品留在原位，仍然入画。'
                elif turn and '背面' in camera:frame+=' 定格在转头之前，头部尚未转动。'
                elif '第一人称' in camera and re.search(r'我(?:向|给|把|将|朝).*递',act):
                    frame+=' 观察者的手从下缘入画，握着将要递出的物品，尚未递到对方手中。动作意图：'+act
                else:frame+=' 描绘以下动作即将开始的瞬间，画面不出现台词。'+act
                if camera:act=('结束时，' if linked and not lens else '镜头，')+camera+'。'+act
                shot=dict(frame=frame,action=act,voice=line_type,line=spoken,cast_a=cast[0],cast_b=cast[1],talker=talker,
                          still_mode=mode,ref=0,motion_repair=data['motion'],ambience=.65,sound='Quiet natural ambience, gentle movement sounds.')
                shot['role_names']=names[:]
                if linked:
                    shot.update(chain=True,ref=len(shots))
                elif cut and shots:shot['cut']=True
                if setting:shot['scene_description']=setting
                elif not direct:shot['scene_description']='保持开场背景和光源，镜头中途不变换地点。'
                if data.get('pace') and line_type==QUIET and not linked:shot['frames']=sample_length(act,turn)
                if line_type==QUIET:shot['ambience']=0
                if camera:shot['camera']=camera
                if spoken:
                    motion=motion or motions.get(motion_source(shot),'')
                if motion and spoken:
                    if not valid_motion(motion):raise ValueError('动态描述只接受英文动作。')
                    shot['motion_en']=motion
                    shot['motion_key']=motion_key(shot)
                if mode=='compose':
                    if not direct and data.get('clean_ref',True):shot['clean_ref']=True
                    for i,views in enumerate(data.get('views',[])[:2]):
                        if not paths[i] or (cast[1] and not paths[1]):continue
                        angle=view_for(angles[i],views)
                        if angle:shot['view_'+'AB'[i]]=angle
                        if linked and i in turns and '侧面' in views and angle!='侧面':
                            shot['profile' if i==0 else 'profile_B']=True
                shots.append(shot);entries.append((no,names['AB'.index(talker)] if talker else '',act,spoken))
        except ValueError as e:raise ValueError(f'第 {no} 行，{e}') from e
    style='保持参考图中的角色造型与配色，人物和背景使用一致的光源和画风。'
    if data['look']=='日常可爱' and not direct:
        style='只有人物保持手绘二维线条和色块。环境和道具是真实摄影材质。人物暗部受环境光着色，轮廓受主光照亮，人物和道具落在同一平面，接触处阴影最深，投影方向一致。'
    plan=check_plan(dict(story_input=True,title=data['title'] or '我的短片',style=style,look=data['look'],shots=shots))
    plan['material_images']=[kind for kind in ('场景','道具') if additions.get(kind,{}).get('path')]
    if not has_scene and not direct:plan['auto_scene']=True
    return plan,entries,scene


def sample_length(action,turn):
    # 转头的表情可能在最后一秒才出现，保留完整动作。
    if turn:return 124
    if re.search(r'(?:背对着?镜头|站着|站立|静坐|静止)[。！. ]*$',action):return 56
    if re.search(r'(?:点头|摇头|眨眼|微笑)[。！. ]*$',action):return 72
    return 100


def scene_warning(plan,scene):
    if plan['shots'][0].get('still_mode')=='direct':return ''
    if (scene and not plan.get('auto_scene')) or '场景' in plan.get('material_images',[]):return ''
    redraw=[shot for shot in plan['shots'] if shot.get('still_mode')=='compose']
    if not redraw:return ''
    if any(s.get('ref') for s in redraw):return '首镜若是白底，后续也可能是白底。建议点「选地点」或指定场景图。'
    if any(shot.get('clean_ref') for shot in redraw):
        reason='人物参考图背景会被忽略'
    else:
        reason='重画首帧缺少固定的场景参考'
    if len(redraw)>1:
        return f'未填写场景与光影，{reason}，{len(redraw)} 张首帧会各自补背景，地点和光线可能不一致。'
    return f'未填写场景与光影，{reason}，首帧背景会由模型补全。'


def create(data):
    plan,entries,scene=parse(data)
    imgs=[photo(path,'direct' if data['direct'] else 'compose') if path else None for path in data['paths']]
    additions=data.get('materials',{})
    pictures={k:photo(additions[k]['path'],'compose') for k in plan['material_images']}
    angles={}
    for letter,items in zip('AB',data.get('views',[])):
        for v in ANGLE:
            if v in items:angles[letter+v]=photo(items[v],'compose')
    job=project(data['script'],compiled=True);refs=job/'日常参考';refs.mkdir()
    extras=[]
    for i,actor in enumerate(data.get('extras',[]),2):
        photo(actor['path'],'compose').save(refs/f'C{i}.png')
        for v in actor['views']:
            if v not in ANGLE:raise ValueError('无效的人物视图。')
            photo(actor['views'][v],'compose').save(refs/f'C{i}{v}.png')
        extras.append(dict(actor,path=True,views=list(actor['views'])))
    for name,pic in angles.items():pic.save(refs/(name+'.png'))
    for key,im in pictures.items():im.save(refs/(key+'.png'))
    for letter,image in zip('AB',imgs):
        if image:image.save(refs/(letter+'.png'))
    if data['direct']:
        imgs[0].save(job/'指定首帧'/'01.png')
    views=[]
    for letter,angles in zip('AB',data.get('views',[])):
        views.append([v for v in ('正面','侧面','背面') if v in angles])
    snapshot={k:dict(v,path=bool(v.get('path'))) for k,v in additions.items()}
    save(job/'剧情草稿.json',dict(data,paths=[bool(x) for x in imgs],materials=snapshot,views=views,extras=extras))
    save(job/'分镜.json',plan)
    return job


class Writer:
    def __init__(self,desk,initial_card=None,*,draft=None):
        self.desk=desk;self.win=w=tk.Toplevel(desk.root);w.title('写剧情    ·    漫影助手');w.transient(desk.root);w.grab_set()
        w.geometry(f'{min(1060,w.winfo_screenwidth()-40)}x{min(720,w.winfo_screenheight()-90)}');w.minsize(900,620)
        compact=not desk.classic
        paper='#ffffff' if compact else '#f4f7f6'
        w.configure(bg=paper);self.paths=['',''];self.thumbs=[];self.names=[];self.descs=[];self.picks=[];self.pending=None
        self.library=assets(STILLS,'png');self.job=desk.job;self.materials={};self.chips={};self.views=[{},{}]
        header=tk.Frame(w,bg=paper if compact else '#142f38',padx=18,pady=12);header.pack(fill='x')
        ink='#142f38' if compact else 'white'
        tk.Label(header,text='写剧情',font=('Microsoft YaHei UI',-21,'bold'),fg=ink,bg=header['bg']).pack(side='left')
        tk.Label(header,text='片名',fg=ink,bg=header['bg']).pack(side='left',padx=(24,0))
        self.title=tk.StringVar(w);ttk.Entry(header,textvariable=self.title,width=13).pack(side='left',padx=8)
        self.look=ttk.Combobox(header,state='readonly',values=PRESETS,width=10);self.look.current(0);self.look.pack(side='left')
        if not compact:ttk.Button(header,text='试写示例',command=self.sample).pack(side='right')
        self.mode=ttk.Combobox(header,state='readonly',values=MODES,width=16);self.mode.current(0);self.mode.pack(side='right',padx=8)
        self.mode.bind('<<ComboboxSelected>>',self.review_mode)
        menu=ttk.Menubutton(header,text='镜头安排');menu.pack(side='right')
        options=tk.Menu(menu,tearoff=False);menu.config(menu=options)
        for lens in CAMERA+CUTS:options.add_command(label=lens,command=lambda x=lens:self.insert_cue(x))
        options.add_separator()
        for i in range(2):options.add_command(label='指定说话人 '+str(i+1),command=lambda k=i:self.insert_cue('说话人：'+self.names[k].get()))
        foot=tk.Frame(w,bg=paper,padx=16,pady=10);foot.pack(side='bottom',fill='x')
        self.director={}
        self.novel=None
        self.extras=[]
        self.direct_btn=tk.Button(foot,text='导演编排',command=self.direct,bg='#d9ebe7',fg='#08615d',relief='flat',padx=15,pady=7)
        self.direct_btn.pack(side='right',padx=8)
        self.go=tk.Button(foot,text='创建分镜',command=self.commit,bg='#086e69',fg='white',relief='flat',padx=17,pady=7);self.go.pack(side='right')
        self.draft_status=tk.StringVar(w)
        tk.Label(foot,textvariable=self.draft_status,bg=paper,fg='#51686c',wraplength=110).pack(side='right',padx=6)
        self.tip=tk.StringVar(w);tk.Label(foot,textvariable=self.tip,bg=paper,fg='#086e69',wraplength=450,justify='left').pack(side='left')
        side=tk.Frame(w,bg='#e2ebe8',padx=15,pady=14);side.pack(side='right',fill='y',padx=(0,16),pady=(14,0))
        tk.Label(side,text='分镜预览',bg='#e2ebe8',fg='#163e3a',font=('Microsoft YaHei UI',12,'bold')).pack(anchor='w')
        self.preview=ScrolledText(side,state='disabled',wrap='char',width=32,height=10,font=('Microsoft YaHei UI',-15),bg='#e2ebe8',relief='flat',spacing2=4,spacing3=4,fg='#203740');self.preview.pack(fill='both',expand=True,pady=6)
        self.preview.tag_configure('head',foreground='#086e69',font=('Microsoft YaHei UI',-17,'bold'))
        self.preview.tag_configure('prompt',foreground='#506374')
        self.detail=tk.BooleanVar(w)
        tk.Checkbutton(side,text='显示完整构图和动作',variable=self.detail,command=self.refresh,bg='#e2ebe8',fg='#315654').pack(anchor='w')
        left=tk.Frame(w,bg=paper,padx=16,pady=10);left.pack(fill='both',expand=True);left.columnconfigure(0,weight=1);left.rowconfigure(7,weight=1)
        def label(row,t):tk.Label(left,text=t,bg=paper,fg='#142f38',anchor='w',font=('Microsoft YaHei UI',-16,'bold')).grid(row=row,column=0,sticky='ew',pady=(7,4))
        label(0,'出镜人物' if compact else '1    选人物图，填名字和外貌。')
        specifics=[]
        self.cast_button=ttk.Button(left,text='＋ 添加人物',command=self.more_people)
        self.cast_button.grid(row=0,column=0,sticky='e')
        for i in range(2):
            f=tk.Frame(left,bg='white',padx=6,pady=5);f.grid(row=i+1,column=0,sticky='ew',pady=3);f.columnconfigure(2,weight=1)
            thumb=tk.Label(f,text='＋ 人物图' if not i else '＋ 第二人',bg='#edf1f0',fg='#41685e',width=9,cursor='hand2');thumb.grid(row=0,column=0,rowspan=2,sticky='ns',padx=(0,7));self.thumbs.append(thumb)
            thumb.bind('<Button-1>',lambda e,k=i:self.browse(k))
            n=tk.StringVar(w,value='图1' if not i else '');self.names.append(n)
            desc=tk.StringVar(w);self.descs.append(desc)
            for col,caption,var in ((1,'名字',n),(2,'外貌（选填）',desc)):
                field=tk.Frame(f,bg='white');field.grid(row=0,column=col,sticky='ew',padx=3)
                tk.Label(field,text=caption,bg='white',fg='#51686c').pack(side='left')
                ttk.Entry(field,textvariable=var,width=9).pack(side='left',fill='x',expand=True)
            ttk.Button(f,text='选图',width=7,command=lambda k=i:self.browse(k)).grid(row=1,column=1,sticky='ew',padx=3,pady=(4,0))
            pick=ttk.Combobox(f,values=['清除图片']+list(self.library),state='readonly',width=15);pick.set('从基准图库选择');pick.grid(row=1,column=2,sticky='ew',padx=3,pady=(4,0));self.picks.append(pick)
            pick.bind('<<ComboboxSelected>>',lambda e,k=i:self.choose(k,self.library.get(self.picks[k].get())))
            ttk.Button(f,text='人物库',width=7,command=lambda k=i:self.library_pick('人物',k)).grid(row=1,column=3,pady=(4,0))
            if compact:
                for child in f.grid_slaves(row=1):
                    if isinstance(child,ttk.Button):
                        child.grid(row=0,column=3 if child['text']=='选图' else 4,padx=4,pady=0)
                specifics.extend([field,pick])
                f.columnconfigure(1,weight=1)
                field.grid_configure(row=1,column=1)
                pick.grid_configure(row=1,column=2,columnspan=3)
                field.grid_remove();pick.grid_remove()
        self.scene=tk.StringVar(w);label(3,'场景' if compact else '2    故事发生在哪里？可以留空，或点「选地点」。')
        place=tk.Frame(left,bg=paper);place.grid(row=4,column=0,sticky='ew',pady=3);place.columnconfigure(0,weight=1)
        ttk.Entry(place,textvariable=self.scene,width=14).grid(row=0,column=0,sticky='ew',padx=(0,4))
        for col,kind in enumerate(('场景','道具'),1):
            ttk.Button(place,text=kind+'库',width=7,command=lambda k=kind:self.library_pick(k)).grid(row=0,column=col,padx=2)
            chip=tk.Button(place,bg='#daf2e9',fg='#006957',relief='flat',command=lambda k=kind:self.remove_material(k))
            self.chips[kind]=chip
        label(5,'剧情' if compact else '3    点名字，写动作，再点「加台词」。每行一个镜头。')
        tools=tk.Frame(left,bg=paper);tools.grid(row=6,column=0,sticky='ew',pady=4)
        def shortcut(text,command):
            b=tk.Button(tools,text=text,command=command,relief='flat',bd=0,padx=10,pady=5,bg='#d8ede8',fg='#07695f',cursor='hand2',font=('Microsoft YaHei UI',-15,'bold'))
            b.pack(side='left',padx=(0,6));return b
        self.roles=[shortcut('',lambda i=i:self.insert(i)) for i in range(2)]
        self.line_button=shortcut('加台词',self.add_line)
        shortcut('下一镜',self.next_shot)
        self.text=ScrolledText(left,undo=True,height=5,width=34,wrap='char',relief='flat',padx=12,pady=10,spacing2=5,spacing3=5,font=('Microsoft YaHei UI',-18));self.text.grid(row=7,column=0,sticky='nsew',pady=4)
        self.text.tag_configure('mention',foreground='#006957',background='#daf2e9')
        self.text.bind('<<Modified>>',self.changed)
        self.choices=tk.Frame(self.text,bg='#162732',padx=3,pady=3)
        self.text.bind('<Escape>',lambda _:self.choices.place_forget())
        self.text.bind('<Button-1>',lambda _:self.choices.place_forget())
        self.motion=tk.BooleanVar(w,value=False)
        self.clean=tk.BooleanVar(w,value=True)
        extra=ttk.Menubutton(tools,text='更多设置');extra.pack(side='right')
        self.options=tk.Menu(extra,tearoff=False);extra.config(menu=self.options)
        self.options.add_checkbutton(label='忽略人物图背景',variable=self.clean,command=self.refresh)
        self.options.add_checkbutton(label='动作修复 LoRA',variable=self.motion,command=self.refresh)
        self.place_menu=ttk.Menubutton(place,text='选地点',width=7)
        self.place_menu.grid(row=0,column=3,padx=2)
        places=tk.Menu(self.place_menu,tearoff=False);self.place_menu.config(menu=places)
        def place_scene(value):
            if value==LIVING_ROOM:self.look.set('日常可爱')
            self.scene.set(value)
        for label,value in SCENES.items():places.add_command(label=label,command=lambda v=value:place_scene(v))
        self.pace=tk.BooleanVar(w,value=False)
        self.options.add_checkbutton(label='样片节奏',variable=self.pace,command=self.refresh)
        if compact:
            self.text.configure(bg='#f6f8f9',fg='#1b2429')
            self.details_shown=tk.BooleanVar(w)
            def toggle_details():
                for widget in specifics:
                    if self.details_shown.get():widget.grid()
                    else:widget.grid_remove()
            self.options.add_separator()
            self.options.add_checkbutton(label='外貌和基准图库',variable=self.details_shown,command=toggle_details)
            self.options.add_command(label='试写示例',command=self.sample)
            for child in side.winfo_children():
                child.configure(bg='#f6f8f9')
            side.configure(bg='#f6f8f9')
        self.look.bind('<<ComboboxSelected>>',self.refresh)
        for field in self.names+self.descs+[self.scene,self.title]:field.trace_add('write',self.schedule)
        self.title.set('我的短片')
        self.director_draft=None
        if draft:
            self.job=None
            try:self.restore(draft.data)
            except Exception:
                if self.pending:w.after_cancel(self.pending)
                w.destroy();raise
        elif initial_card:
            try:self.apply_material(initial_card)
            except Exception as e:messagebox.showerror('检查素材',str(e),parent=w)
            if not self.job:
                source=desk.text.get('1.0','end-1c').strip()
                if source:self.text.insert('1.0',source)
        elif self.job and (self.job/'剧情草稿.json').is_file():
            try:self.restore()
            except Exception as e:messagebox.showerror('读取草稿失败',str(e),parent=w)
        elif not self.job:
            source=desk.text.get('1.0','end-1c').strip()
            if source:self.text.insert('1.0',source)
        self.refresh();self.text.focus_set();self.initial=self.snapshot()
        self.autosave=Autosave(w,draft or Draft(JOBS,'剧情'),self.changed_snapshot,self.draft_status)
        self.restored=self.autosave.draft.revision
        if draft:self.draft_status.set('已恢复草稿')
        if initial_card:self.initial=None;self.autosave.schedule()
        self.win.protocol('WM_DELETE_WINDOW',self.close)

    def snapshot(self):
        data=self.data()
        data['script']=self.text.get('1.0','end-1c')
        data['director_draft']=self.director_draft
        return data

    def changed_snapshot(self):
        data=self.snapshot()
        if data==self.initial and self.autosave.draft.revision==self.restored:
            self.draft_status.set('已恢复草稿' if self.restored else '')
            return None
        return data

    def direct(self):
        from director import Director
        try:parse(dict(self.data(),script='@图1 站定。'))
        except ValueError as exc:self.tip.set(str(exc));return
        Director(self)

    def close(self):
        if getattr(self,'directing',False):return
        if not self.autosave.flush() and not messagebox.askyesno('草稿保存失败','请检查磁盘空间和写入权限。仍要放弃未保存的修改吗？',parent=self.win,default='no'):return
        if self.pending:self.win.after_cancel(self.pending)
        self.win.destroy()
        home=self.desk.home
        if home.visible() and home.page=='drafts':home.drafts()

    def data(self):
        data=dict(director=self.director.copy(),title=self.title.get().strip(),look=self.look.get(),direct=self.mode.current()==1,paths=self.paths[:],
                    names=[v.get().strip() for v in self.names],descs=[v.get().strip() for v in self.descs],scene=self.scene.get().strip(),
                    script=self.text.get('1.0','end-1c').strip(),views=[v.copy() for v in self.views],clean_ref=self.clean.get(),pace=self.pace.get(),motion=self.motion.get(),materials=self.materials.copy())

        if self.extras:data['extras']=self.extras.copy()
        if self.novel:
            names=data['names']+[a['name'] for a in self.extras]
            roles=[dict(role) for role in self.novel['roles'] if role['slot']<len(names) and names[role['slot']]==role['name']]
            data['novel']=dict(self.novel,roles=roles)
        return data

    def restore(self,data=None):
        local=data is not None
        if not local:data=read(self.job/'剧情草稿.json')
        self.director=data.get('director',{});self.director_draft=data.get('director_draft')
        self.title.set(data['title']);self.look.set(data['look']);self.mode.current(int(data['direct']))
        missing=[]
        def image_path(value,name):
            if not value:return ''
            path=Path(value) if local else self.job/'日常参考'/(name+'.png')
            if local and not path.is_file():
                missing.append(path.name);return ''
            return str(path)
        for i in range(2):
            path=image_path(data['paths'][i],'AB'[i])
            if path:self.choose(i,path)
            self.names[i].set(data['names'][i]);self.descs[i].set(data['descs'][i])
        for i,views in enumerate(data.get('views',[])[:2]):
            for v in ('正面','侧面','背面'):
                if v in views:
                    path=image_path(views[v] if local else True,'AB'[i]+v)
                    if path:self.views[i][v]=path
            if self.views[i]:self.picks[i].set(' / '.join(self.views[i]))
        for kind in ('场景','道具'):
            item=data.get('materials',{}).get(kind)
            if item:self.bind_material(kind,dict(item,path=image_path(item.get('path'),kind)))
        self.novel=data.get('novel')
        for i,a in enumerate(data.get('extras',[]),2):
            views={v:image_path(a['views'][v] if local else True,f'C{i}{v}') for v in ANGLE if v in a['views']}
            self.extras.append(dict(a,path=image_path(a['path'],f'C{i}'),views={v:p for v,p in views.items() if p}))
        script=data['script']
        # 早期试拍稿把英文动作写在摄影标签之前，只在打开编辑器时迁移。
        if '【动态：' in script:
            try:
                notes=motion_notes(parse(data)[0])
            except ValueError:pass
            else:
                self.director=dict(self.director,motions=notes)
                script=re.sub(r'(?m)^((?:【切镜】)?【说话人：[^】]+】)【动态：[^】]+】(?=【摄影：)',r'\1',script)
        self.scene.set(data['scene']);self.text.insert('1.0',script);self.motion.set(data['motion'])
        self.clean.set(data.get('clean_ref',True))
        self.pace.set(data.get('pace',False))
        if not local:self.go.config(text='另存为新作品')
        if missing:messagebox.showinfo('部分图片已移动','文字已恢复，请重新选取缺少的图片。\n'+'、'.join(missing),parent=self.win)

    def more_people(self):
        from materials import MaterialLibrary,image_path,view_paths
        if not all(self.paths) or not all(n.get().strip() for n in self.names):
            messagebox.showinfo('添加人物','请先给前两位人物填好名字和图片，再添加其他人。',parent=self.win);return
        w=tk.Toplevel(self.win);w.transient(self.win);w.grab_set();w.title('其他出镜人物')
        def close():w.destroy();self.win.grab_set()
        w.protocol('WM_DELETE_WINDOW',close)
        ttk.Label(w,text='从人物库添加角色。写剧情时输入 @ 选择人物，每镜最多两位。').pack(padx=18,pady=12)
        box=tk.Listbox(w,height=6,exportselection=False);box.pack(fill='x',padx=18)
        def refresh():
            box.delete(0,'end')
            for a in self.extras:box.insert('end',a['name']+'    '+(a['desc'] or Path(a['path']).name))
            self.refresh()
        def use(card,i):
            views=view_paths(card);path=views.get('正面') or image_path(card)
            if not path:raise ValueError('请先补齐人物图。')
            name=self.extras[i]['name'] if i is not None else card['name'].split('·')[0]
            if i is None and name in [n.get().strip() for n in self.names]+[a['name'] for a in self.extras]:
                raise ValueError('已有同名角色，请换一个名字。')
            actor=dict(name=name,path=str(path),desc=' '.join(card['detail'].splitlines()),views={k:str(v) for k,v in views.items()})
            if i is None:self.extras.append(actor)
            else:
                self.extras[i]=actor
                if self.novel:
                    for role in self.novel['roles']:
                        if role['slot']==i+2:role['card']=card['id']
            refresh()
        def pick(replace=False):
            if replace and not box.curselection():return
            i=box.curselection()[0] if replace else None
            MaterialLibrary(w,'人物',lambda card:use(card,i))
        def remove():
            if not box.curselection():return
            i=box.curselection()[0];self.extras.pop(i)
            if self.novel:
                self.novel['roles']=[dict(r,slot=r['slot']-int(r['slot']>i+2)) for r in self.novel['roles'] if r['slot']!=i+2]
            refresh()
        refresh()
        bar=ttk.Frame(w);bar.pack(fill='x',padx=18,pady=12)
        for title,run in [('添加人物',pick),('更换造型',lambda:pick(True)),('移除',remove),('完成',close)]:
            ttk.Button(bar,text=title,command=run).pack(side='left',padx=4)

    def library_pick(self,kind,index=0):
        from materials import MaterialLibrary
        MaterialLibrary(self.win,kind,lambda card:self.apply_material(card,index))

    def apply_material(self,card,index=0):
        from materials import image_path,view_paths
        views=view_paths(card)
        path=views.get('正面') or image_path(card);kind=card['kind'];name=card['name']
        if not path and (kind=='人物' or card.get('image') or card.get('legacy')):
            raise ValueError('素材图缺失，请先编辑素材。')
        detail=' '.join(card['detail'].splitlines())
        if kind=='人物':
            binding=self.novel_role(index)
            role=binding['name'] if binding else name.split('·')[0]
            if not NAME.fullmatch(role):raise ValueError('请先编辑人物名，可用「名字·造型」。')
            if not self.choose(index,path):return False
            if binding:binding['card']=card['id']
            self.names[index].set(role);self.descs[index].set(detail)
            self.views[index]={k:str(v) for k,v in views.items()}
            if views:self.mode.current(0);self.review_mode()
            self.picks[index].set(name+(' · '+str(len(views))+'视图' if views else ''))
        else:
            self.mode.current(0);self.review_mode()
            self.bind_material(kind,dict(name=name,text=kind+'，'+name+('，'+detail if detail else ''),path=str(path or '')))
        self.refresh();return True

    def bind_material(self,kind,item):
        self.materials[kind]=item
        chip=self.chips[kind];chip.config(text=kind+'  '+item['name'][:13]+'  ×')
        if kind=='场景':chip.grid(row=1,column=0,sticky='w',pady=3)
        else:chip.grid(row=1,column=1,columnspan=2,sticky='e',pady=3)

    def remove_material(self,kind):
        self.materials.pop(kind,None);self.chips[kind].grid_remove();self.refresh()

    def novel_role(self,i):
        if self.novel:
            return next((r for r in self.novel['roles'] if r['slot']==i and r['name']==self.names[i].get().strip()),None)

    def choose(self,i,path):
        try:
            pic=ImageTk.PhotoImage(photo(path,'compose' if self.mode.current()==0 else 'direct').resize((95,54),Image.Resampling.LANCZOS)) if path else None
        except Exception as e:messagebox.showerror('检查图片',str(e),parent=self.win);return
        role=self.novel_role(i)
        if role:role.pop('card',None)
        self.views[i]={}
        self.paths[i]=str(path) if path else '';self.thumbs[i].configure(image=pic or '',width=95 if pic else 9);self.thumbs[i].image=pic
        self.picks[i].set(Path(path).name if path else '从基准图库选择')
        if path and self.names[i].get() in ('','图1','图2'):
            stem=Path(path).stem.split('·')[0];self.names[i].set(stem if NAME.fullmatch(stem) and not stem.isdigit() else '图'+str(i+1))
        if i and path and self.mode.current()==1:self.mode.current(0);self.review_mode()
        self.refresh();return True

    def review_mode(self,*_):
        for i,path in enumerate(self.paths):
            if path:
                pic=ImageTk.PhotoImage(photo(path,'direct' if self.mode.current()==1 else 'compose').resize((95,54),Image.Resampling.LANCZOS))
                self.thumbs[i].configure(image=pic);self.thumbs[i].image=pic
        self.refresh()

    def browse(self,i):
        path=filedialog.askopenfilename(parent=self.win,title='选角色图',filetypes=[('图片','*.png *.jpg *.jpeg *.webp')])
        if path:self.choose(i,path)

    def insert_cue(self,cue):
        self.text.insert('insert linestart','【'+cue+'】');self.text.focus_set();self.refresh()

    def insert(self,i):
        name=self.names[i].get().strip() if i<2 else self.extras[i-2]['name']
        if not name:self.tip.set('给这位角色填一个名字再插入。');return
        if self.text.get('insert-1c','insert') in ('@','＠'):self.text.delete('insert-1c','insert')
        self.choices.place_forget();self.text.insert('insert','@'+name+' ');self.text.focus_set();self.text.see('insert')

    def add_line(self):
        box=self.text
        selected=box.tag_ranges('sel')
        start,end=selected or ('insert','insert')
        text=box.get(start,end)
        if '\n' in text:
            self.tip.set('请一次选中一行里的台词。');return
        before=box.get(f'{start} linestart',start).rstrip()
        prefix='' if before.endswith(('：',':')) else '：' if re.search(SPEECH+r'$',before) else '说：'
        box.edit_separator()
        box.mark_set('insert',start)
        if selected:box.delete(*selected)
        box.insert('insert',prefix+'“'+text+'”')
        if not text:box.mark_set('insert','insert-1c')
        box.edit_separator();box.focus_set();box.see('insert')

    def next_shot(self):
        box=self.text
        box.mark_set('insert','insert lineend')
        box.insert('insert','\n');box.focus_set();box.see('insert')

    def menu(self):
        self.choices.place_forget()
        if self.text.get('insert-1c','insert') not in ('@','＠'):return
        for widget in self.choices.winfo_children():widget.destroy()
        for i,n in enumerate([field.get().strip() for field in self.names]+[a['name'] for a in self.extras]):
            if n:tk.Button(self.choices,text='@'+n[:12],command=lambda k=i:self.insert(k),bg='white',fg='#086e69',relief='flat',padx=8).pack(side='left',padx=1)
        if not self.choices.winfo_children():return
        x,y,_,h=self.text.bbox('insert') or (0,0,0,20)
        self.choices.update_idletasks()
        x=min(x,self.text.winfo_width()-self.choices.winfo_reqwidth()-3)
        top=y+h if y+h+self.choices.winfo_reqheight()<self.text.winfo_height() else y-self.choices.winfo_reqheight()
        self.choices.place(x=max(0,x),y=max(0,top));self.choices.lift()

    def changed(self,*_):
        if self.text.edit_modified():
            self.text.edit_modified(False);self.schedule();self.menu()

    def schedule(self,*_):
        if hasattr(self,'autosave'):
            self.draft_status.set('正在保存…');self.autosave.schedule()
        if self.pending:self.win.after_cancel(self.pending)
        self.pending=self.win.after(140,self.refresh)

    def refresh(self,*_):
        if self.pending:self.win.after_cancel(self.pending);self.pending=None
        if hasattr(self,'autosave'):self.autosave.schedule()
        p=self.preview;p.config(state='normal');p.delete('1.0','end');self.text.tag_remove('mention','1.0','end')
        data=self.data();self.go.config(state='disabled')
        self.cast_button.config(text=f'其他人物（{len(self.extras)}）' if self.extras else '＋ 添加人物')
        for i,name in enumerate(data['names']):
            chip=self.roles[i]
            if not name:chip.pack_forget();continue
            chip.config(text='@'+name[:7]+('…' if len(name)>7 else ''))
            if not chip.winfo_manager():
                after=self.roles[1] if not i and self.roles[1].winfo_manager() else self.line_button
                chip.pack(side='left',padx=(0,6),before=after)
        self.options.entryconfigure(0,state='disabled' if data['direct'] else 'normal')
        self.place_menu.config(state='disabled' if data['direct'] else 'normal')
        try:
            for name in data['names']+[a['name'] for a in self.extras]+['图1','图2','图片1','图片2']:
                if not name:continue
                for m in re.finditer(r'[@＠]'+re.escape(name),self.text.get('1.0','end-1c')):
                    self.text.tag_add('mention',f'1.0+{m.start()}c',f'1.0+{m.end()}c')
            plan,entries,scene=parse(data)
            secs=sum(clip_range(s)[1] for s in plan['shots'])/24
            if scene:p.insert('end',scene+'\n\n')
            for i,(_,person,_,line) in enumerate(entries,1):
                shot=plan['shots'][i-1]
                info='原图开场' if data['direct'] else '开场构图'
                if shot.get('chain'):info='接上一镜末帧'
                elif i>1:info='切镜 · 新开场'
                elif shot['still_mode']=='compose' and '场景' in plan['material_images']:info+=' · 使用场景图'
                for letter in 'AB':
                    if shot.get('view_'+letter):info+=' '+data['names']['AB'.index(letter)]+shot['view_'+letter]
                    if shot.get('profile' if letter=='A' else 'profile_B'):info+='（补侧面）'
                info+=f' · {clip_range(shot)[1]/24:.2f} 秒'
                p.insert('end',f'{i:02}    '+(person+' 说' if person else '无台词，静音')+'\n','head')
                if line:p.insert('end','“'+line+'”\n')
                if self.detail.get() and shot['still_mode']=='compose':
                    p.insert('end',('结束构图：' if shot.get('chain') else '首帧构图：')+shot['frame']+'\n','prompt')
                action=shot['action'] if self.detail.get() else display_action(shot)
                p.insert('end',action+'\n','prompt')
                p.insert('end',info+'\n\n','prompt')
            hint='创建分镜后还可以改，不会立刻做视频。'
            warning=scene_warning(plan,scene)
            if any(s.get('chain') for s in plan['shots']):
                hint='下一镜会接着拍。要换场，点「镜头安排」选切镜。'
            if warning:hint+=' 注意：'+warning
            self.tip.set(f'{len(entries)} 镜，约 {secs:.1f} 秒。'+hint);self.go.config(state='normal')
        except ValueError as e:
            self.tip.set(str(e))
            if self.novel and not data['script']:
                self.tip.set('小说已保存在草稿里。点「导演编排」查看原文和安排镜头。')
            name=data['names'][0] or '图1'
            p.insert('end','可以这样写\n','head')
            p.insert('end',f'@{name} 看向窗外，说：“雨停了。”\n@{name} 收起伞，朝门口走去。\n\n')
            p.insert('end','只有大致想法？\n','head')
            p.insert('end','选好人物图，点「导演编排」，让本地模型帮你安排机位和表演。')
        p.config(state='disabled')

    def sample(self):
        if not (JOBS/'你的新帽子/日常参考/A.png').is_file():
            if not self.text.get('1.0','end-1c').strip():
                self.text.insert('1.0','@图1 轻轻点头，望向窗外。')
                self.refresh()
            self.tip.set('点第一行的「选图」，选一张人物图就能试写。')
            return
        if (any(self.paths) or self.materials or self.text.get('1.0','end-1c').strip()) and not messagebox.askyesno('试写示例','用示例替换当前输入？已保存的作品不变。',parent=self.win):return
        self.novel=None
        self.extras=[]
        for kind in list(self.materials):self.remove_material(kind)
        self.director={};self.director_draft=None;self.mode.current(1);self.look.set('日常可爱');self.title.set('你的新帽子');self.scene.set('');self.choose(1,None);self.choose(0,JOBS/'你的新帽子/日常参考/A.png')
        for e,t in zip(self.names+self.descs,['小橘','麻雀','橘色蘑菇头的小橘','头顶黄叶的灰麻雀']):e.set(t)
        self.motion.set(True);self.text.delete('1.0','end');self.text.insert('1.0',SAMPLE);self.refresh()

    def commit(self):
        try:job=create(self.data())
        except Exception as e:messagebox.showerror('检查剧情',str(e),parent=self.win);return
        if self.pending:self.win.after_cancel(self.pending)
        if self.autosave.flush():self.autosave.finish()
        self.win.destroy();self.desk.load_job(job,created=not self.desk.job and not self.restored and not self.novel)
        self.desk.say('剧情已保存。可直接生成动态成片，或先预演检查构图。')
