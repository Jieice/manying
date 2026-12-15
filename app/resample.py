"""pi-H3 1.5 原生四步和视频重采样。"""
import contextlib
import shutil
from engines import check_plan,checkpoint,engine,fingerprint,read,save
from studio import JOBS,single_job
from edit import assemble,FF,run
from gallery import gallery
from render import video,node,fingerprint_file,render,submit,cache_key,cut_image,bind_cut,bind_speech

SIZE=(960,544)
NATIVE_HD='原生768p'
FULL_HD='1080p二采'
SIZES={'原生四步':SIZE,'原片二采':SIZE,NATIVE_HD:(1344,768),FULL_HD:(1920,1088)}
MODES=tuple(SIZES)


def generate(shot,num,reference,source=None,tail=1,*,size=SIZE):
    g=video(shot,num,reference)
    g['16']['inputs'].update(width=size[0],height=size[1])
    g['50']['inputs']['adapter_name']='pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors'
    g['8']['inputs']['steps']=g['53']['inputs']['steps']=4
    # 与普通版短镜头一致，使用全注意力。
    g['53']['inputs']['min_tokens']=262144
    if source is None:return g
    if shot.get('motion_repair'):g['55']['inputs']['strength_model']=.25
    if tail not in (1,2):raise ValueError('仅测试四步时间表的最后一步或两步。')
    # 用普通插值对齐 VAE 输入画布。重采样从 pi-H3 四步时间表的中途开始，保留源声轨。
    g['60']=node('LoadVideo',file=source)
    g['61']=node('GetVideoComponents',video=['60',0])
    g['62']=node('ImageScale',image=['61',0],width=size[0],height=size[1],upscale_method='lanczos',crop='disabled')
    g['63']=node('VAEEncode',pixels=['62',0],vae=['7',0])
    g['64']=node('VAEEncodeAudio',audio=['61',1],vae=['13',0])
    g['65']=node('LTXVConcatAVLatent',video_latent=['63',0],audio_latent=['64',0])
    g['66']=node('SplitSigmas',sigmas=['8',0],step=4-tail)
    g['26']['inputs'].update(latent_image=['65',0],sigmas=['66',1])
    g['36']['inputs']['audio']=['61',1]
    del g['2']
    return g


def matches(path,key):
    cache=path.with_suffix('.json')
    return path.is_file() and cache.is_file() and read(cache)==dict(key=key,file=fingerprint_file(path))


def native_source(job,i,shot):
    base=job/'高分采样'/NATIVE_HD/'视频'/f'{i:02}.mp4'
    expected=shot_graph(job,NATIVE_HD,i,shot)[1]
    if not matches(base,expected):
        raise ValueError(f'第 {i:02} 镜原生768p素材缺失或已改动，请先重新生成原生768p。')
    return base


def shot_graph(job,mode,i,shot,*,input_dir=None):
    stem=f'{i:02}'
    ref=job/'首帧'/f'{stem}.png'
    base=job/'视频'/f'{stem}.mp4' if mode==MODES[1] else None
    if mode==FULL_HD:base=native_source(job,i,shot)
    graph=generate(shot,i,f'{stem}.png',f'{stem}.mp4' if base else None,2,size=SIZES[mode])
    guide=bind_speech(graph,job,shot,i)
    if guide is not None and input_dir is not None:
        (input_dir/graph['81']['inputs']['audio']).write_bytes(guide)
    if shot.get('chain'):
        previous=check_plan(read(job/'分镜.json'))['shots'][i-2]
        folder=job/'高分采样'/mode/'视频'
        bind_cut(graph,cut_image(folder,previous,i),input_dir)
        graph['80']['inputs']['image']=ref.name
    if mode==FULL_HD:
        # 使首帧和整段视频在 VAE 前取相同视野。H3 内部画布按 32 像素对齐。
        graph['62']['inputs']['crop']='center'
        graph['67']=node('ImageScale',image=['9',0],width=1920,height=1088,upscale_method='lanczos',crop='center')
        graph['16']['inputs']['first_frame']=['67',0]
    key=cache_key([graph,fingerprint_file(ref),fingerprint_file(base) if base else None],graph)
    return graph,key,ref,base


def validate(path,frames,size=SIZE):
    import av
    with av.open(str(path)) as container:
        stream=container.streams.video[0]
        if not container.streams.audio or (stream.width,stream.height)!=size or stream.average_rate!=24:
            raise ValueError('高分素材画幅、帧率或声音异常。')
        if sum(1 for _ in container.decode(video=0))!=frames:
            raise ValueError('高分素材解码帧数与分镜不符。')


def preview_shot(dest,original,n,frames,note):
    out=dest/'试镜';out.mkdir(exist_ok=True)
    stem=f'{n:02}'
    target=out/(stem+'.mp4');tmp=out/(stem+'.partial.mp4')
    run([FF,'-nostdin','-v','error','-y','-i',dest/'视频'/target.name,'-i',original/'视频'/target.name,
         '-map','0:v:0','-map','1:a:0','-vf','crop=1920:1080:0:4,setsar=1','-c:v','libx264',
         '-crf','17','-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',tmp],out)
    validate(tmp,frames,(1920,1080));tmp.replace(target)
    note(f'第 {stem} 镜试片已保存，点播放试镜查看完整动作和原声。整片会复用该镜头。')
    return target


def produce(job,mode,note=print,*,only=None):
    if mode not in MODES or job.resolve().parent!=JOBS.resolve():raise ValueError('请从作品库选择作品和采样方式。')
    with single_job():
        plan=check_plan(read(job/'分镜.json'))
        if only is not None and (mode!=FULL_HD or type(only)!=int or not 1<=only<=len(plan['shots'])):
            raise ValueError('请选择有效的 1080p 试镜编号。')
        shots=list(enumerate(plan['shots'],1))
        if only is not None:shots=[shots[only-1]]
        render(job,'首帧',note,verify_only=True,only=only)
        if mode==MODES[1]:render(job,'视频',note,verify_only=True)
        if mode==FULL_HD:
            # 整片预检只读 768p 输入，单镜试拍还需核对不会在本次生成的 1080p 前镜。
            if only is not None:
                first=only
                while plan['shots'][first-1].get('chain'):first-=1
                for i in range(first,only):
                    path=job/'高分采样'/mode/'视频'/f'{i:02}.mp4'
                    key=shot_graph(job,mode,i,plan['shots'][i-1])[1]
                    if not matches(path,key):
                        raise ValueError(f'第 {only:02} 镜需要接拍，请从第 {i:02} 镜按顺序试拍 1080p，或直接生成整片。')
            for i,shot in shots:native_source(job,i,shot)
        size=SIZES[mode]
        dest=job/'高分采样'/mode
        folder=dest/'视频';folder.mkdir(parents=True,exist_ok=True)
        with contextlib.ExitStack() as stack:
            instance=None
            for i,shot in shots:
                checkpoint();stem=f'{i:02}'
                g,key,ref,base=shot_graph(job,mode,i,shot)
                target=folder/f'{stem}.mp4';cache=target.with_suffix('.json')
                if matches(target,key):
                    note(f'{mode}，第 {stem} 镜已复用');continue
                note(f'{mode}，第 {stem} 镜，共 {len(plan["shots"])} 镜，{size[0]}×{size[1]}')
                # 高分视频独立进程禁用锁页，给 32 GB 内存的系统留出余量。
                if not instance:instance=stack.enter_context(engine(dest,'视频',note,disable_pinned=mode in (NATIVE_HD,FULL_HD)))
                work=instance[1]
                if shot.get('chain') or shot.get('guide_speech'):
                    g,new_key,ref,base=shot_graph(job,mode,i,shot,input_dir=work/'input')
                    if new_key!=key:raise ValueError('前镜或参考图已改变，请重新生成。')
                shutil.copyfile(ref,work/'input'/ref.name)
                if base:shutil.copyfile(base,work/'input'/base.name)
                result=submit(instance,g,'4',work/f'{stem}_{key}.json',note)
                validate(result,g['16']['inputs']['length'],size)
                tmp=target.with_suffix('.partial.mp4');shutil.copyfile(result,tmp);tmp.replace(target)
                save(cache,dict(key=key,file=fingerprint_file(target)))
        checkpoint()
        if only is not None:
            result=preview_shot(dest,job/'高分采样'/NATIVE_HD,only,g['16']['inputs']['length'],note)
            gallery(job,f'第 {only:02} 镜 1080p 试镜已完成，使用未剪原声。')
            return result
        assemble(job,note=note,output=dest,keep_audio=mode==MODES[1],
                 output_size=(1920,1080) if mode==FULL_HD else size,
                 source_hd=job/'高分采样'/NATIVE_HD if mode==FULL_HD else None)
        gallery(job,f'{mode}已完成。')
        note(f'{mode}已完成，另存于 高分采样/{mode}/成片.mp4')
        return dest/'成片.mp4'
