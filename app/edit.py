import json
import os
import re
import wave
import tempfile
import subprocess as sp
from pathlib import Path
from engines import ROOT, HIDE, read,save, check_plan, checkpoint, clip_range, source_range
from actors import prepare,QUIET,own_audio,SYSTEM

PS=Path(os.environ['WINDIR'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
BIN=Path.home()/'scoop/apps/ffmpeg/current/bin'
FF,PROBE=[str(BIN/(x+'.exe')) if (BIN/(x+'.exe')).exists() else x for x in ('ffmpeg','ffprobe')]


def run(cmd,job):
    p=sp.run(cmd,cwd=job,creationflags=HIDE,stdout=sp.PIPE,stderr=sp.PIPE,timeout=300,stdin=sp.DEVNULL)
    if p.returncode:
        raise RuntimeError(p.stderr.decode('utf8',errors='replace')[-1300:])
    return p.stdout


def synthesis(job,num,line):
    own=own_audio(job,num)
    if own:return own
    folder=job/'旁白'
    folder.mkdir(exist_ok=True)
    txt,wav=folder/(num+'.txt'),folder/(num+'.wav')
    if not wav.is_file() or not txt.is_file() or txt.read_text('utf-8')!=line:
        temp=folder/(num+'.new.wav')
        save(folder/'朗读.txt',line)
        run([PS,'-NonInteractive','-NoProfile','-WindowStyle','Hidden','-File',ROOT/'app/voice.ps1',folder/'朗读.txt',temp],job)
        temp.replace(wav)
        save(txt,line)
    return wav


def timestamp(t,ass=False):
    rate=100 if ass else 1000
    whole,frac=divmod(round(t*rate),rate)
    hour,sec=divmod(whole,3600)
    start=f'{hour}:{sec//60:02}:{sec%60:02}'
    return f'{start}.{frac:02}' if ass else f'{hour:02}:{sec//60:02}:{sec%60:02},{frac:03}'


HEADER='''[Script Info]
ScriptType: v4.00+
PlayResX: 640
PlayResY: 352
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,22,&H00E9F6FF,&H00FFFFFF,&H00160F0C,&H88000000,0,0,0,0,100,100,0.6,0,1,1.3,0.6,2,22,22,19,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''


RATE=48000


def samples(path,job,seconds=30):
    # 桌面启动也会导入本模块，等到处理音频再加载 NumPy。
    import numpy as np
    data=run([FF,'-nostdin','-v','error','-i',path,'-vn','-f','f32le','-ar',str(RATE),'-ac','2','-t',str(seconds),'pipe:1'],job)
    return np.frombuffer(data,dtype='<f4').reshape(-1,2)


def dialogue_window(audio):
    import numpy as np
    # 以整段原声估计范围，避免改变入点后把同一段环境声当成对白。
    block=RATE//24
    count=len(audio)//block
    if count<12:return None
    levels=audio[:count*block].reshape(count,block,2).std(axis=1).max(axis=1)
    floor,peak=np.percentile(levels,[20,95])
    # 实拍两镜声级差约 26 dB，含突出音效的历史样片约 19 dB。只处理反差明确的一组声音。
    floor=max(floor,.004)
    if peak<10*floor:return None
    active=np.flatnonzero(levels>np.sqrt(floor*peak))
    if len(active)<12 or np.any(np.diff(active)>24):return None
    return max(0,int(active[0])-3),min(count,int(active[-1])+1+4)


def tempo(voice,speed):
    import numpy as np
    data=sp.run([FF,'-v','error','-f','f32le','-ar',str(RATE),'-ac','2','-i','pipe:0','-af',f'atempo={speed}','-f','f32le','pipe:1'],input=voice.tobytes(),stdout=sp.PIPE,stderr=sp.PIPE,check=True,creationflags=HIDE,timeout=45)
    return np.frombuffer(data.stdout,dtype='<f4').reshape(-1,2)


def sound(job,shot,num,preview,frames,first=0,take=None,*,audio_root=None,stems=None):
    import numpy as np
    size=frames*(RATE//24)
    pcm=np.zeros((size,2),dtype=np.float32)
    native=shot.get('voice')=='对白' and not preview
    pair=None
    span=source_range(shot)[1] if native and shot.get('fit_dialogue') else frames
    level=1.0 if native else min(1.0,float(shot.get('ambience',0.09)))
    if not preview and level>0:
        pos=first*(RATE//24)
        src=(audio_root or job)/'视频'/f'{num}.mp4'
        audio=samples(src,job)
        if native and shot.get('caption_timing'):
            from render import fingerprint_file
            key=fingerprint_file(src)
            pair=shot['caption_timing'].get(key)
            if pair and key in shot.get('isolate_audio',[]):
                # 先在未剪原声上选段，再跟随画面变速，避免第二句漏入分轨。
                a,b=[min(len(audio),f*(RATE//24)) for f in pair]
                audio=audio.copy()
                audio[:a]=0
                audio[b:]=0
                fade_len=min(RATE//24,(b-a)//2)
                if fade_len:
                    ramp=np.linspace(0,1,fade_len)[:,None]
                    audio[a:a+fade_len]*=ramp
                    audio[b-fade_len:b]*=ramp[::-1]
        bed=audio[pos:pos+span*(RATE//24)]
        if not len(bed):
            raise ValueError(f'镜头 {num} 没有可用原声')
        if span!=frames:bed=tempo(bed,span/frames)[:size]
        pcm[:len(bed)]=bed*level
        fade=np.linspace(0,1,int(0.13*RATE))[:,None]
        pcm[:len(fade)]*=fade
        pcm[-len(fade):]*=fade[::-1]
    if stems is not None:stems['原声' if native else '环境声']=pcm.copy()
    if native:
        # 时间点跟随原声文件，而不是成片画幅。二采保留原声，因此可以共用校时。
        if not pair and shot.get('role_names'):
            pair=dialogue_window(audio)
        if pair:
            start=max(pair[0]-first,0);end=min(pair[1]-first,span)
            if start>=end:return pcm,None,None
            return pcm,start*frames/span/24,end*frames/span/24
        pad=min(.32,size/RATE/5)
        return pcm,pad,size/RATE-pad
    if shot.get('voice')==QUIET:return pcm,0,0
    path=take or synthesis(job,num,shot['line'].strip())
    voice=samples(path,job)
    audible=np.flatnonzero(np.max(np.abs(voice),axis=1)>0.004)
    if not len(audible):
        raise ValueError(f'镜头 {num} 旁白是空白录音')
    voice=voice[max(0,audible[0]-1200):audible[-1]+3600]
    speed=len(voice)/(size-2*int(.17*RATE))
    if speed>1.35:
        raise ValueError(f'第 {num} 镜旁白长 {len(voice)/RATE:.1f} 秒，请拆句或缩短台词，已保留已生成素材。')
    if speed>1:voice=tempo(voice,speed)
    if len(voice)>size:
        raise ValueError(f'镜头 {num} 配音过长')
    offset=min(round(RATE*float(shot.get('voice_at',.5))),size-len(voice)) if 'voice_at' in shot else min(RATE//2,(size-len(voice))//2)
    if offset<0:raise ValueError('配音起点不能为负数。')
    gain=min(0.1/max(1e-6,float(np.sqrt(np.mean(voice**2)))),0.88/np.max(np.abs(voice)))
    pcm[offset:offset+len(voice)]+=voice*gain
    if stems is not None:stems['外配']=pcm-stems['环境声']
    end=min(size/RATE-0.08,(offset+len(voice))/RATE+0.16)
    return pcm,offset/RATE,end


def connects(shot):
    return shot.get('chain') and not shot.get('in_frame')


def picture_filters(shots,geometry,preview,folder,size,args,scratch):
    from join_frames import bridge
    filters=[]
    index=len(shots)
    for i,shot in enumerate(shots):
        first,frames=clip_range(shot)
        if preview:first=0
        span=frames if preview else source_range(shot)[1]
        graph=f'[{i}:v]{geometry}setsar=1,fps=24,trim=start_frame={first}:end_frame={first+span},setpts=PTS-STARTPTS,format=yuv420p'
        if not preview and connects(shot):
            checkpoint()
            path=scratch/f'{i}.yuv'
            bridge(folder/f'{i:02}.mp4',folder/f'{i+1:02}.mp4',sum(source_range(shots[i-1]))-1,size,geometry,path)
            color=json.loads(run([PROBE,'-v','error','-select_streams','v:0','-of','json','-show_entries','stream=color_space,color_range',folder/f'{i:02}.mp4'],folder))['streams'][0]
            for key,flag in [('color_space','-colorspace'),('color_range','-color_range')]:
                if key in color:args.extend([flag,color[key]])
            args+=['-f','rawvideo','-pixel_format','yuv420p','-video_size',f'{size[0]}x{size[1]}','-framerate','24','-i',path]
            filters.append(graph+f'[raw{i}]')
            graph=f"[raw{i}][{index}:v]blend=all_expr=B:enable='lt(t,0.25)'"
            index+=1
        if span!=frames:
            # 先做原片接拍，再缩放时间戳。用细时基避免取整丢掉首帧。
            graph+=f',settb=1/24000,setpts=PTS*{frames}/{span},fps=24:round=near,trim=end_frame={frames}'
        filters.append(graph+f'[v{i+1}]')
    return filters,index


def assemble(job,preview=False,note=print,*,output=None,keep_audio=False,output_size=(960,544),source_hd=None,draft=None):
    import numpy as np
    dest=draft.folder if draft else output or job
    videos=(output or job)/'视频'
    if output and preview:raise ValueError('高分版只用于动态成片。')
    # 高分镜头按原始尺寸剪辑，禁止降采样或将低分素材直接拉伸交付。
    geometry='' if output else 'scale=640:352:force_original_aspect_ratio=increase:flags=lanczos,crop=640:352,'
    if source_hd:
        if not output or output_size!=(1920,1080):raise ValueError('1080p 二采需要独立输出。')
        geometry='crop=1920:1080:0:4,'
    plan=check_plan(read(job/'分镜.json'))
    args=[FF,'-hide_banner','-v','error','-y','-nostdin']
    tracks=[]
    total=0
    captions=[]
    edits=[]
    ass=HEADER
    name='预演' if preview else '成片'
    note(f'制作{name}，匹配声音、镜头与字幕')
    takes=prepare(job,plan,note,cache_only=bool(draft))
    for idx,shot in enumerate(plan['shots'],1):
        checkpoint()
        num=f'{idx:02}'
        line=re.sub(r'\s+',' ',shot['line']).strip()
        first,frames=clip_range(shot)
        dur=frames/24
        if preview:
            args+=['-loop','1','-framerate','24','-t',str(dur),'-i',job/'首帧'/f'{num}.png']
        else:
            path=videos/f'{num}.mp4'
            if not path.is_file():
                raise ValueError(f'第 {num} 镜未生成视频，请先生成动态成片。')
            args+=['-i',path]
        stems={} if draft else None
        pcm,offset,end=sound(job,shot,num,preview,frames,first,takes.get(num),audio_root=source_hd or (job if keep_audio else videos.parent),stems=stems)
        effects=job/'指定音效'/f'{num}.wav'
        if effects.is_file():
            fx=samples(effects,job)[:len(pcm)]
            pcm[:len(fx)]+=fx
            if draft:stems['音效']=fx
        if draft:draft.stems.append(stems)
        tracks.append(pcm)
        start=total/24
        if offset is None:line=''
        tin,tout=start+(offset or 0),start+(end or 0)
        if line:
            captions.append(f'{len(captions)+1}\n{timestamp(tin)} --> {timestamp(tout)}\n{line}\n\n')
            literal=line.translate(str.maketrans({'{':'｛','}':'｝','\\':'＼'}))
            if len(literal)>22:
                mid=len(literal)//2
                literal=literal[:mid]+r'\N'+literal[mid:]
            ass+=f'Dialogue: 0,{timestamp(tin,True)},{timestamp(tout,True)},Default,,0,0,0,,{{\\fad(90,90)}}{literal}\n'
        row=dict(shot=num,source_frame=first,start_frame=total,frames=frames,caption_in=tin if line else None,caption_out=tout if line else None,speaker=shot.get('speaker'),voice=shot.get('voice','旁白'))
        if row['voice']=='对白':
            if not preview and shot.get('fit_dialogue'):row['source_frames']=source_range(shot)[1]
            row['talker']=shot.get('talker','')
            row['speaker']=('指定旁白' if own_audio(job,num) else SYSTEM) if preview else '视频原声'
        edits.append(row)
        total+=frames
    subs='预演字幕' if preview else '字幕'
    save(dest/(subs+'.srt'),''.join(captions))
    save(dest/(subs+'.ass'),ass)
    save(dest/(name+'时间线.json'),edits)
    # 每帧恰好对应 2000 个采样点，避免逐段拼接压缩音轨引入时间戳偏差。
    song=next((job/('配乐.'+ext) for ext in ('wav','mp3','m4a','flac') if (job/('配乐.'+ext)).is_file()),None)
    if song:
        track_music=samples(song,job,total/24)
        if not len(track_music):raise ValueError('指定配乐为空。')
        gain=min(.80/max(1e-6,float(np.max(np.abs(track_music)))),.075/max(1e-6,float(np.sqrt(np.mean(track_music**2)))))
        pos=0
        for i,(pcm,shot) in enumerate(zip(tracks,plan['shots'])):
            portion=track_music[pos:pos+len(pcm)]
            music=portion*gain*(1 if shot.get('voice')==QUIET else .38)
            pcm[:len(portion)]+=music
            if draft:draft.stems[i]['配乐']=music
            pos+=len(pcm)
    track=dest/(name+'混音.wav')
    with wave.open(str(track),'wb') as out:
        out.setparams((2,2,RATE,0,'NONE','not compressed'))
        for pcm in tracks:
            out.writeframes((np.clip(pcm,-0.95,0.95)*32767).astype('<i2').tobytes())
    with tempfile.TemporaryDirectory(dir=dest) as scratch:
        filters,index=picture_filters(plan['shots'],geometry,preview,videos,output_size if output else (640,352),args,Path(scratch))
        if draft:
            draft.video(args,filters,edits,total)
            return
        encode(args,track,filters,edits,subs,captions,total,index,dest,name,job,output,output_size)
    note(f'{name}已输出，共 {total/24:.2f} 秒，{total} 帧')


def encode(args,track,filters,edits,subs,captions,total,index,dest,name,job,output,output_size):
    args+=['-i',track]
    inputs=''.join(f'[v{i}]' for i in range(1,len(edits)+1))
    subfilter=f',ass={subs}.ass' if captions else ''
    filters.extend([f'{inputs}concat=n={len(edits)}:v=1:a=0[vis]',
                    f'[vis]fade=in:0:5,fade=out:{total-12}:12{subfilter}[out]',
                    f'[{index}:a]afade=t=out:st={total/24-0.3}:d=0.3[mix]'])
    save(dest/'剪辑.txt',';\n'.join(filters))
    tmp=dest/(name+'.partial.mp4')
    run(args+['-filter_complex_script','剪辑.txt','-map','[out]','-map','[mix]','-c:v','libx264','-crf','17','-r','24','-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-b:a','192k','-movflags','+faststart','-t',str(total/24),tmp],dest)
    streams=json.loads(run([PROBE,'-v','error','-of','json','-show_entries','stream=codec_type,width,height,nb_frames,duration',tmp],job))['streams']
    if len(streams)!=2 or int(streams[0]['nb_frames'])!=total or abs(float(streams[1]['duration'])-total/24)>1/24:
        raise ValueError(f'导出音画长度校验失败，{streams}')
    if output and (streams[0]['width'],streams[0]['height'])!=output_size:raise ValueError(f'高分版尺寸校验失败，预期 {output_size}')
    tmp.replace(dest/(name+'.mp4'))
