import shutil
import re
from pathlib import Path
import time
import contextlib
import io
import hashlib
from engines import source_range
from PIL import Image, ImageOps
from engines import checkpoint, ROOT, api, engine, fingerprint, read, save, check_plan
from config import MOTION_LORA


def node(kind,**inputs):
    return dict(class_type=kind,inputs=inputs)


LOOKS={
    '日常可爱':('实景摄影背景中自然合成的二维动画，只有角色是粗轮廓平涂色块的二头身小人，脚底有真实接触阴影，环境是有景深的真实照片', 'live-action shot with hand-drawn 2D chibi animation composited into the real setting. Preserve bold outlines and flat colors on the characters'),
    '小说国漫':('高品质写实三维国漫电影质感，细腻的皮肤次表面散射、独立发丝、衣料纤维与体积光，电影景深', 'cinematic realistic 3D Chinese fantasy animation with natural skin shading, fine hair and cloth motion')}


# 只有白名单内的权重可由分镜选择。原始下载和本地键名适配副本分开保存。
LORAS={
    'consistent':(ROOT/'资产库/LoRA/qwen-image-2.1-consistency.safetensors','4f44ada1be2189cc23b3d010f9603543403f48454e2f76842a3d30109b20bd63'),
    'scene':(ROOT/'资产库/LoRA/my_next_scene_step2500.safetensors','4d1ac08d75436276aadf4a78ff400f3844e881cd1e0f04bd7b34280c97c14bb1'),
    'motion':(MOTION_LORA,'edfa0e2858caeba7be9108883f61da8525d3c58af998c94ac7a449d9603d7574')}


def cache_key(parts,graph):
    import hashlib
    for item in (graph or {}).values():
        if item['class_type']!='LoraLoaderModelOnly':continue
        name=item['inputs']['lora_name']
        path,sha=next(pair for pair in LORAS.values() if pair[0].name==name)
        if not path.is_file():raise ValueError(f'找不到 {name}，请恢复权重或关闭此项。')
        with path.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
        if actual!=sha:raise ValueError(f'{name} 与验收版不同，请检查文件。')
        parts.append(actual)
    return fingerprint(parts)


def material_slots(plan,second,shot=None):
    # 单人和双人共用同一条图片序列，附加参考必须接在最后一张角色图之后。
    kinds=[kind for kind in ('场景','道具') if kind in plan.get('material_images',[])]
    if shot and shot.get('chain'):
        kinds.insert(0,'前镜构图')
        if shot.get('profile_B') and second:kinds.insert(1,'右侧面参考')
        if shot.get('profile'):kinds.insert(1,'侧面参考')
    elif shot and shot.get('ref') and '场景' not in kinds:kinds.insert(0,'场景参考')
    for slot,kind in enumerate(kinds,3 if second else 2):
        yield kind,str(20+slot),slot


def material_guide(kind,pair,second):
    if kind=='场景':return '只参考场景布局、光源和环境色，忽略图中的人物'
    if kind=='道具':return '只参考道具的外形、比例与颜色，忽略背景'
    if kind=='场景参考':return '只沿用同一地点的背景布局、色调、光源方向与绘画质感，不复制其中的人物和姿势，按本镜景别重新取景'
    if kind=='前镜构图':
        if not pair:return '仅改变主体动作，保留同一镜头的背景、光影、构图、角色大小、前景中的手及所持物品。画面只有一个主体，人物外观以<image1>为准'
        source='左侧外观以<image1>为准，右侧外观以<image2>为准' if second else '分别沿用<image1>中左右两人的外观'
        return '沿用双人站位、场景光源、未改变的动作和手持道具，按本镜动作更新姿态。'+source+'，两人各出现一次，脸和服饰不要互换'
    if kind in ('侧面参考','右侧面参考'):
        if not pair:return '仅补充同一个角色的侧面发饰、耳朵和服饰细节，脸和衣服以<image1>为准，不增加人物，不画侧面'
        side='左侧' if kind=='侧面参考' else '右侧'
        return f'只补充{side}角色转身时的发型和服饰细节，不增加人物，不改变另一位角色'
    raise ValueError(f'未知参考图类型 {kind}')


def picture(plan,shot,num,reference,second=False):
    # 跨作品组接时保留来源镜头的光影描述，普通镜头沿用全片风格。
    style=shot.get('source_style',plan.get('style','精细国漫线条，电影光影'))
    desc=f'高清横幅构图，精致二维国漫画电影单帧，{style}。{shot["frame"]} 单一完整画幅，纯绘画，画面干净，无文字，无字幕，无边框。'
    look=shot.get('look',plan.get('look'))
    if look in LOOKS:
        desc=f'16:9 横幅电影画面，{LOOKS[look][0]}。{style}。{shot["frame"]} 单一完整画幅，无文字，无字幕，无水印，无边框。'
    # 参考图编辑、双人合成和续镜依赖 Qwen，MOSS 仅接管无参考的独立构图。
    if shot.get('image_model')=='moss10' and not (reference or second or shot.get('still_mode')):
        graph=read(ROOT/'app/workflows/moss-turbo.api.json')
        graph['5']['inputs']['text']=desc
        graph['7']['inputs'].update(width=960,height=544)
        graph['8']['inputs']['noise_seed']=int(shot.get('image_seed',31057+num))
        graph['14']['inputs']['filename_prefix']=f'frame_{num:02}'
        return graph
    graph={
        '1':node('UNETLoader',unet_name='qwen_image_2.1_int8_convrot.safetensors',weight_dtype='default'),
        '2':node('CLIPLoader',clip_name='qwen3vl_8b_int8_convrot.safetensors',type='qwen_image',device='default'),
        '3':node('VAELoader',vae_name='qwen_image_2.1_vae_bf16.safetensors'),
        '5':node('TextEncodeQwenImage21',clip=['2',0],prompt=desc,negative_prompt='',resolution=0),
        '6':node('KSampler',model=['1',0],positive=['5',0],negative=['5',1],latent_image=['5',2] if reference else ['7',0],
                 seed=int(shot.get('image_seed',31057+num)),steps=25,cfg=1.0,sampler_name='euler',scheduler='simple',denoise=1.0),
        '8':node('VAEDecode',samples=['6',0],vae=['3',0]),
        '9':node('SaveImage',images=['8',0],filename_prefix=f'frame_{num:02}')}
    if reference:
        graph['4']=node('LoadImage',image=reference)
        prompt='参考<image1>的画风、色调和同一角色的面部、服装与道具，按下文重新构图，仅画描述中出现的主体。'
        if shot.get('asset','').startswith('素材:') and not shot.get('still_mode'):
            guide={'人物':'保持人物面部、发型与服装','场景':'只参考环境布局和光影，忽略图中人物','道具':'只参考道具造型与配色，忽略背景'}
            kind=shot.get('asset_kind','人物')
            name='' if kind=='人物' else shot.get('asset_name','')
            prompt=f'参考<image1>，{guide.get(kind,guide["人物"])}。{kind}，{name}。{shot.get("asset_detail","")}。按下文重新构图。'
        graph['5']['inputs'].update({'images.image_1':['4',0],'vae':['3',0],
          'prompt':prompt+desc})
    else:
        graph['7']=node('EmptyLatentImage',width=960,height=544,batch_size=1)
    mode=shot.get('still_mode')
    if second:
        composition='画面' if plan.get('story_input') else '照片'
        graph['10']=node('LoadImage',image='other.png')
        graph['5']['inputs'].update({'images.image_2':['10',0],
            'prompt':f'合成一张自然的双人同框{composition}，不要拼图。左侧是<image1>中的{shot["cast_a"]}，右侧是<image2>中的{shot["cast_b"]}，分别保持脸、发型和服装，角色不要互换，统一环境光。'+desc})
    if mode=='compose' and plan.get('story_input'):
        inputs=graph['5']['inputs']
        if shot.get('clean_ref'):
            role=f'合成一张自然的双人同框画面。左侧是<image1>的{shot["cast_a"]}，右侧是<image2>的{shot["cast_b"]}，两人同框，' if second else f'主体是<image1>的{shot["cast_a"]}，'
            if not second and shot.get('cast_b'):role=f'保留<image1>中左侧的{shot["cast_a"]}与右侧的{shot["cast_b"]}，'
            decoration='衣饰上的图案保持为平面装饰，' if shot.get('role_names') else ''
            inputs['prompt']=role+'人物图只取角色外貌、服饰和配色，'+decoration+'忽略人物图里的背景、文字、边框、其他人和无关物件。每位角色只出现一次，不画设定图或拼图。'+desc
        elif not second and shot.get('cast_b') and shot.get('chain'):
            inputs['prompt']=f'保留<image1>中左侧的{shot["cast_a"]}和右侧的{shot["cast_b"]}。保持同框图的画风、环境、服饰与配色。'+desc
        for kind,node_id,slot in material_slots(plan,second,shot):
            graph[node_id]=node('LoadImage',image=f'material_{slot}.png')
            inputs[f'images.image_{slot}']=[node_id,0]
            instruction=material_guide(kind,shot.get('cast_b'),second)
            if kind=='前镜构图' and '|' in (shot.get('motion_en') or ''):
                instruction=('沿用同一场景、光线、人物大小和道具外形。手势、姿态、道具状态只按本镜结束构图绘制，'
                             '不要复刻上一张图中的动作。'+('两人左右顺序与外观不变' if shot.get('cast_b') else '人物外观以<image1>为准'))
            inputs['prompt']+=f' 对<image{slot}>{instruction}。'
    if mode in ('consistent','scene'):
        if not reference or second:raise ValueError('续镜和原位微调需要一张参考图。')
        scene=mode=='scene'
        graph['11']=node('LoraLoaderModelOnly',model=['1',0],lora_name=LORAS[mode][0].name,strength_model=.8 if scene else 1.)
        graph['6']['inputs'].update(model=['11',0],steps=28 if scene else 25)
        graph['5']['inputs']['prompt']=(('Next Scene: Cut to a new camera angle. '+shot['frame']+' Keep the same characters, outfits, setting and art style. No text.') if scene else
            '只按要求局部修改<image1>。未提及的人物、位置、衣服、环境和笔触保持原样。'+shot['frame'])
    return graph


def video(shot,num,reference):
    g=read(ROOT/'app/workflows/pi-h3.json')
    speech=shot.get('voice')=='对白'
    steps=4 if speech else 2
    g['8']['inputs']['steps']=g['53']['inputs']['steps']=steps
    g['50']['inputs']['adapter_name']=f'pi_h3_1_5_{steps}step_dwd_adapter_int8_convrot.safetensors'
    g['37']['inputs']['noise_seed']=int(shot.get('seed',21207+num))
    g['9']['inputs']['image']=reference
    g['4']['inputs']['filename_prefix']=f'shot_{num:02}'
    sound=shot.get('sound','Quiet natural ambience matching the scene.')
    performance=(f'The only visible speaker says softly in clear natural Mandarin: <d>[Chinese] {shot["line"]}</d> '
                 'The lips articulate each syllable in sync, then close naturally.') if speech else 'No dialogue or voices.'
    if shot.get('role_names'):
        # 模型只用画面位置识别说话人，台词只出现在原生对白标签内。
        if not speech:performance='Silent acting only. No spoken words, narration, singing or lip movements.'
        if shot.get('cast_b'):
            if speech:
                side='right' if shot.get('talker')=='B' else 'left'
                performance=performance.replace('The only visible speaker',f'Only the subject on the {side}')
                performance+=' The other character listens silently.'
            performance='Keep the left and right characters distinct. '+performance
    elif shot.get('cast_a'):
        a,b=shot['cast_a'],shot.get('cast_b','')
        cast=f'The subject on the left is {a}. The subject on the right is {b}. They stay distinct and keep their positions.' if b else f'The main subject is {a}.'
        if speech:
            who=('the subject on the right, '+b if shot.get('talker')=='B' else 'the subject on the left, '+a) if b else a
            performance=performance.replace('The only visible speaker',f'Only {who},')
            if b:performance+=' The other character listens silently and reacts without speaking.'
        performance=cast+' '+performance
    camera=shot.get('camera','')
    action=shot['action']
    translated=False
    if speech:
        from direction import motion_key,valid_motion
        motion=shot.get('motion_en')
        translated=valid_motion(motion) and shot.get('motion_key')==motion_key(shot)
        if translated:
            beats=[part.strip() for part in motion.split('|')]
            action=beats[0]
            if len(beats)>1:
                delivery='exclaims' if shot['line'].rstrip().endswith(('!','！')) else 'says'
                if len(beats)==3:
                    action+=' '+beats[1].rstrip('. ')+'.'
                    performance=performance.replace('says softly in clear natural Mandarin',delivery+' at that same moment in clear natural Mandarin',1)
                    performance+=' '+beats[2].rstrip('. ')+'. The speaker’s lips stay closed for the rest of the shot.'
                else:
                    # 旧作品只有一个分隔符，保留已生成镜头的缓存键。
                    performance=performance.replace('says softly in clear natural Mandarin',delivery+' immediately in clear natural Mandarin',1)
                    if beats[1]:performance+=' After the line, '+beats[1]
        elif camera:
            for prefix in ('镜头，','结束时，'):
                if action.startswith(prefix+camera+'。'):
                    action='Camera: '+camera.replace('固定镜头','fixed camera').replace('镜头','camera')+'. '+action[len(prefix+camera+'。'):]
                    break
        if translated or camera:
            performance+=' Speak only the dialogue marked above, once. No narration, no other words or voices.'
    if '第一人称' in camera:
        performance+=' Continuous first-person POV from the unseen observer. Do not show the observer. If a hand is described, it enters from the lower edge, attached to the observer.'
    elif '第三人称' in camera:performance+=' External third-person camera, no observer limbs in the foreground.'
    if shot.get('scene_description'):
        performance+=' Keep the setting and background continuous from the first frame. '
        if not translated:performance+=shot['scene_description']
    if shot.get('motion_repair'):
        g['55']=node('LoraLoaderModelOnly',model=['50',0],lora_name=LORAS['motion'][0].name,strength_model=.9)
        g['42']['inputs']['model']=['55',0]
    prompt=('For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n'
            'integrated_multimodal_description: [Shot 1] Single continuous cinematic 2D animated shot. Preserve the exact first frame art style, identity, clothing, props and lighting. '
            f'{action} {performance} No scene cuts, no text, no subtitles, no music.\n\n'
            f'overall_soundscape: {sound}\n\nnon_diegetic_music: N/A')
    if shot.get('look') in LOOKS:
        prompt=prompt.replace('cinematic 2D animated shot',LOOKS[shot['look']][1])
    length=158 if speech else 124
    if shot.get('chain'):
        g['80']=node('LoadImage',image=f'end_{num:02}.png')
        g['16']['inputs']['last_frame']=['80',0]
        prompt=prompt.replace('fully referenced.',f'fully referenced. At {(length-1)/24:.3f} seconds into the target video, <Picture 2> (from [Shot 1]) is fully referenced.',1)
    g['16']['inputs'].update(prompt=prompt,length=length)
    return g


def bind_speech(graph,job,shot,num):
    """按原片时间轴送入人声条件，输出仍取模型生成的音轨。"""
    if not shot.get('guide_speech'):return None
    import wave
    import numpy as np
    from edit import RATE,sound,tempo
    from engines import clip_range
    first,count=clip_range(shot)
    span=source_range(shot)[1]
    voice,_,_=sound(job,shot,f'{num:02}',True,count,first)
    if count!=span:voice=tempo(voice,count/span)
    # 变速只作用于成片，反向换算后把剪掉的前后段留静音。
    block=RATE//24
    pcm=np.zeros((graph['16']['inputs']['length']*block,2),dtype='<i2')
    size=min(len(voice),span*block)
    pcm[first*block:first*block+size]=np.clip(voice[:size],-.95,.95)*32767
    buffer=io.BytesIO()
    with wave.open(buffer,'wb') as out:
        out.setparams((2,2,RATE,0,'NONE','not compressed'))
        out.writeframes(pcm.tobytes())
    data=buffer.getvalue()
    name='speech_'+hashlib.sha256(data).hexdigest()+'.wav'
    graph['81']=node('LoadAudio',audio=name)
    graph['82']=node('MiniMaxH3AddGuide',positive=['16',0],latent=['16',1],
                     audio_vae=['13',0],audio=['81',0],frame_idx=0)
    graph['33']['inputs']['conditioning']=['82',0]
    # 普通档对白本来用全注意力，不让新增的音频条件触发稀疏切换。
    graph['53']['inputs']['min_tokens']=262144
    return data


def cut_image(folder,previous,num):
    import av
    first,length=source_range(previous)
    clip=folder/f'{num-1:02}.mp4'
    if not clip.is_file():raise ValueError(f'第 {num} 镜需要前一镜视频，请先完成前镜。')
    with av.open(str(clip)) as container:
        for i,frame in enumerate(container.decode(video=0)):
            if i==first+length-1:
                data=io.BytesIO()
                frame.to_image().save(data,format='PNG')
                return data.getvalue()
    raise ValueError(f'第 {num-1} 镜原片短于剪辑范围，无法接拍。')


def bind_cut(graph,data,folder=None):
    key=hashlib.sha256(data).hexdigest()
    name=f'cut_{key}.png'
    graph['9']['inputs']['image']=name
    if folder is not None:(folder/name).write_bytes(data)


def submit(instance,graph,output,record,note,*,allow_long=False):
    url,work,p=instance
    start=time.monotonic()
    save(record.with_suffix('.api.json'),graph)
    from task_status import EngineLog
    monitor=EngineLog(work)
    uid=api(url+'/prompt',{'prompt':graph,'client_id':'local-manga'})['prompt_id']
    save(record,{'prompt_id':uid,'status':'running'})
    while p.poll() is None:
        checkpoint()
        time.sleep(2)
        elapsed=time.monotonic()-start
        # 1080p 重采的单步实测可超过 13 分钟，保留换页及编解码时间。
        limit=3600 if graph.get('16',{}).get('inputs',{}).get('width',0)>=1920 else 1800
        if not allow_long and elapsed>limit:
            raise TimeoutError(f'单镜已超过 {limit//60} 分钟，保留已完成部分。请检查运行记录与显存。')
        update=monitor.update()
        if update and hasattr(note,'live'):note.live(update)
        h=api(url+'/history/'+uid).get(uid)
        if not h:
            continue
        save(record,{'prompt_id':uid,'seconds':round(elapsed,2),'status':h['status'],'outputs':h.get('outputs')})
        if h['status']['status_str']!='success':
            errors=[x[1].get('exception_message','') for x in h['status']['messages'] if x[0]=='execution_error']
            raise RuntimeError(f'镜头执行失败 {str(errors)[:500]}，详见 {record}')
        item=h['outputs'][output]['images'][0]
        file=(work/'output'/item['subfolder']/item['filename']).resolve()
        if not file.is_relative_to((work/'output').resolve()) or not file.is_file():
            raise RuntimeError('没有找到本次任务的输出')
        note(f'{file.name}，生成用时 {elapsed:.0f} 秒')
        return file
    raise RuntimeError(f'本地引擎提前退出，详见 {work}/startup.log')


def actor_files(shot):
    return ['AB'[i] if i<2 else f'C{i}' for i in shot.get('actors',[0,1])]


def render(job,stage,note=print,update=None,verify_only=False,*,only=None):
    plan=check_plan(read(job/'分镜.json'))
    is_image=stage=='首帧'
    selected=None
    if only is not None:
        if not is_image or not verify_only or type(only)!=int or not 1<=only<=len(plan['shots']):
            raise ValueError('只能核对选中镜头的首帧。')
        # 试镜只核对选中镜头和上游参考，其他独立镜头可以尚未制作。
        selected=set();i=only
        while i:
            selected.add(i);s=plan['shots'][i-1]
            if (job/'指定首帧'/f'{i:02}.png').is_file():break
            if s.get('still_mode')=='reuse':i=1
            elif s.get('chain') or (s.get('still_mode')=='compose' and plan.get('story_input') and '场景' not in plan.get('material_images',[])):i=s.get('ref',0)
            elif s.get('still_mode') or s.get('asset'):break
            else:i=s.get('ref',0)
    folder=job/stage
    folder.mkdir(exist_ok=True)
    with contextlib.ExitStack() as stack:
        instance=None
        for num,shot in enumerate(plan['shots'],1):
            if selected is not None and num not in selected:continue
            checkpoint()
            stem=f'{num:02}'
            ext='.png' if is_image else '.mp4'
            target=folder/(stem+ext)
            custom=job/'指定首帧'/(stem+'.png') if is_image else None
            ref=shot.get('ref',0) if is_image else num
            src=job/'首帧'/f'{ref:02}.png' if ref else None
            extra=None;materials={}
            if is_image and shot.get('still_mode') and not custom.is_file():
                refs=job/'日常参考'
                actors=actor_files(shot)
                src=refs/(actors[0]+'.png');ref=True
                if shot['still_mode']=='compose' and len(actors)>1:
                    second=refs/(actors[1]+'.png')
                    if second.is_file():extra=second
                    elif 'actors' in shot:raise ValueError(f'第 {num} 镜缺少第二位出镜人物图。')
                if plan.get('story_input') and shot['still_mode']=='compose':
                    for letter,actor in zip('AB',actors):
                        angle=shot.get('view_'+letter)
                        if not angle:continue
                        if angle not in ('正面','侧面','背面'):raise ValueError('无效的人物视图。')
                        chosen=refs/(actor+angle+'.png')
                        if chosen.is_symlink() or not chosen.is_file():raise ValueError(f'第 {num} 镜缺少 {letter} 的{angle}图。')
                        if letter=='A':src=chosen
                        else:extra=chosen
                    for kind,node_id,_ in material_slots(plan,bool(extra),shot):
                        if kind in ('场景参考','前镜构图'):path=job/'首帧'/f'{shot["ref"]:02}.png'
                        elif kind=='侧面参考':path=refs/(actors[0]+'侧面.png')
                        elif kind=='右侧面参考':path=refs/(actors[1]+'侧面.png')
                        else:path=refs/(kind+'.png')
                        if path.is_symlink() or not path.is_file():raise ValueError(f'第 {num} 镜缺少{kind}图，请检查 {path}。')
                        materials[node_id]=path
                if shot['still_mode']=='direct' and not custom.is_file():raise ValueError(f'第 {num} 镜指定首帧缺失。')
            elif is_image and shot.get('asset') and not custom.is_file():
                from actors import assets,STILLS
                key=shot['asset']
                if key.startswith('素材:'):
                    if not re.fullmatch('素材:[0-9a-f]{64}',key):raise ValueError(f'第 {num} 镜素材标识无效。')
                    src=job/'分镜参考'/(key[3:]+'.png')
                    if src.is_symlink() or src.resolve().parent!=job.resolve()/'分镜参考' or not src.is_file():
                        raise ValueError(f'第 {num} 镜素材图缺失，请在编辑分镜中重新选素材。')
                else:src=assets(STILLS,'png').get(key)
                if not src:raise ValueError(f'第 {num} 镜基准图不存在，请重新选择资产。')
                ref=True
            if is_image and shot.get('still_mode')=='reuse' and not custom.is_file():
                src=job/'首帧/01.png';extra=None;g=None
            elif custom and custom.is_file():
                src=custom;extra=None
                g=None
            else:
                g=picture(plan,shot,num,'ref.png' if ref else '',bool(extra)) if is_image else video(shot,num,'ref.png')
            if src and not src.is_file():
                raise ValueError(f'缺少首帧或参考图 {src.name}，请检查图片并重新预演。')
            cut=None
            guide=None if is_image else bind_speech(g,job,shot,num)
            if not is_image and shot.get('chain'):
                cut=cut_image(folder,plan['shots'][num-2],num)
                bind_cut(g,cut)
            parts=[g,fingerprint_file(src) if src else None]
            if extra:parts.append(fingerprint_file(extra))
            parts.extend(fingerprint_file(path) for path in materials.values())
            key=cache_key(parts,g)
            cache=folder/f'{stem}.json'
            if target.is_file() and cache.is_file() and read(cache)=={'key':key,'file':fingerprint_file(target)}:
                note(f'{stage} {stem} 已复用')
                continue
            if verify_only:
                action='首帧配音预演' if is_image else '生成动态成片'
                raise ValueError(f'第 {stem} 镜的{stage}缺失或已过时，请点{action}。')
            note(f'{stage} {stem} / {len(plan["shots"]):02}')
            if g is None:
                if shot.get('still_mode') in ('direct','reuse') and not custom.is_file():shutil.copyfile(src,target)
                else:
                    with Image.open(src) as im:
                        ImageOps.fit(im.convert('RGB'),(960,544),method=Image.Resampling.LANCZOS).save(target)
            else:
                if not instance:
                    instance=stack.enter_context(engine(job,stage,note))
                if guide is not None:
                    (instance[1]/'input'/g['81']['inputs']['audio']).write_bytes(guide)
                    note(f'视频 {stem} 使用预演人声引导，成片保留生成的原声')
                if src:
                    refname=f'ref_{stem}_{key}.png'
                    shutil.copyfile(src,instance[1]/'input'/refname)
                    if cut is not None:
                        bind_cut(g,cut,instance[1]/'input')
                        g['80']['inputs']['image']=refname
                        note(f'视频 {stem} 从上一镜剪点接拍，使用结束构图')
                    else:g['4' if is_image else '9']['inputs']['image']=refname
                if extra:
                    other=f'other_{stem}_{key}.png'
                    shutil.copyfile(extra,instance[1]/'input'/other)
                    g['10']['inputs']['image']=other
                for node_id,path in materials.items():
                    name=f'material_{node_id}_{stem}_{key}.png'
                    shutil.copyfile(path,instance[1]/'input'/name)
                    g[node_id]['inputs']['image']=name
                output=next(k for k,v in g.items() if v['class_type']=='SaveImage') if is_image else '4'
                result=submit(instance,g,output,instance[1]/f'{stem}_{key}.json',note)
                if result.suffix.lower()!=ext:
                    raise ValueError(f'输出格式异常 {result.name}')
                shutil.copyfile(result,target.with_suffix('.partial'))
                target.with_suffix('.partial').replace(target)
            save(cache,{'key':key,'file':fingerprint_file(target)})
            if update:
                update()


def fingerprint_file(file):
    import hashlib
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()[:16]
