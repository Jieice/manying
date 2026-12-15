from pathlib import Path
import os,sys,subprocess as sp, time, wave, shutil, json
from engines import ROOT,HIDE,checkpoint,read,save,stop_owned,fingerprint
from config import VOICE_BASE

LIB=ROOT/'资产库'
STILLS=LIB/'基准图'
SPEECH=LIB/'音色'
BASE=VOICE_BASE
VENDOR=BASE/'vendor/GPT-SoVITS'
WEIGHTS=VENDOR/'GPT_SoVITS/pretrained_models'


def voice_files(base):
    vendor=base/'vendor/GPT-SoVITS/GPT_SoVITS'
    models=vendor/'pretrained_models'
    weights=models/'gsv-v2final-pretrained'
    encoders=[]
    for name in ('chinese-roberta-wwm-ext-large','chinese-hubert-base'):
        folder=models/name
        encoders.extend((folder/'config.json', next((folder/f for f in ('model.safetensors','pytorch_model.bin') if (folder/f).is_file()),folder/'pytorch_model.bin')))
    return (base/'characters/yi/.venv-sovits/Scripts/python.exe',vendor/'TTS_infer_pack/TTS.py',
            weights/'s2G2333k.pth',weights/'s1bert25hz-5kh-longer-epoch=12-step=369668.ckpt',*encoders)


EXEC,_,VITS,T2S=voice_files(BASE)[:4]
SYSTEM='系统慧慧'
QUIET='无台词'
TYPES=('旁白','内心独白','画外对白',QUIET,'对白')


def assets(folder,ext):
    return {p.stem:p for p in sorted(folder.glob('*.'+ext)) if p.is_file() and not p.is_symlink() and p.resolve().parent==folder.resolve()}


def install_examples():
    for d in [STILLS,SPEECH]:d.mkdir(exist_ok=True,parents=True)
    for name,id in [('小橘','youthful'),('青禾','vivian')]:
        folder=BASE/f'characters/yi/voice/qwen-{id}-anime-20261203'
        meta=read(folder/'manifest.json')
        for key,label in [('neutral','平静'),('happy','开心'),('angry','生气'),('sad','低落')]:
            item=meta['references']['yi_'+key]
            stem=name+'·'+label
            if not (SPEECH/(stem+'.wav')).exists():
                shutil.copyfile(folder/(key+'.wav'),SPEECH/(stem+'.wav'))
                save(SPEECH/(stem+'.txt'),item['text'])
        save(SPEECH/(name+'来源.json'),dict(model=meta['source_model'],source=str(folder),commercial_rights_verified=False))
    for name,job in [('小橘·秋日长椅','落叶'),('青禾·驿站雨夜','听雨')]:
        path=STILLS/(name+'.png')
        if not path.exists():shutil.copyfile(ROOT/'作品'/job/'首帧/01.png',path)


def own_audio(job,num):
    return next((p for ext in ('wav','mp3','m4a','flac') if (p:=job/'指定旁白'/f'{num}.{ext}').is_file()),None)


def prepare(job,plan,note=print,*,cache_only=False):
    from render import fingerprint_file
    refs=assets(SPEECH,'wav');texts=assets(SPEECH,'txt');todo=[];paths={}
    out=job/'角色配音';log=job/'运行记录/配音'
    for i,s in enumerate(plan['shots'],1):
        num=f'{i:02}';actor=s.get('speaker',SYSTEM)
        if s.get('voice') in (QUIET,'对白') or actor==SYSTEM or own_audio(job,num):continue
        if actor not in refs or actor not in texts:raise ValueError(f'第 {num} 镜缺少音色 {actor} 的 WAV 或同名台词 TXT，请检查资产库。')
        ref=refs[actor];prompt=texts[actor].read_text('utf-8-sig').strip()
        if not prompt or len(prompt)>240:raise ValueError(f'请检查音色 {actor} 的台词文本。')
        with wave.open(str(ref),'rb') as w:
            if not 3<=w.getnframes()/w.getframerate()<=10:raise ValueError(f'请使用 3 至 10 秒的人声参考，{actor}')
        key=fingerprint(['gsv-v2-1',fingerprint_file(ref),prompt,s['line'],s.get('voice_seed',42)])
        dst=out/f'{num}_{key}.wav'; paths[num]=dst
        if dst.is_file() and dst.with_suffix('.json').is_file() and read(dst.with_suffix('.json'))['hash']==fingerprint_file(dst):
            note(f'复用 {num} 镜配音，{actor}');continue
        todo.append(dict(speaker=actor,ref=str(ref),prompt=prompt,text=s['line'].strip(),seed=s.get('voice_seed',42),out=str(dst)))
    if todo:
        if cache_only:raise ValueError('请先完成角色配音预演，再导出剪映草稿。')
        missing=[p.name for p in voice_files(BASE) if not p.is_file()]
        if missing:raise ValueError('角色外配缺少 '+ '、'.join(missing)+'。请检查环境设置，或在编辑分镜中改用系统慧慧。')
        out.mkdir(exist_ok=True);log.mkdir(parents=True,exist_ok=True)
        save(log/'本次.json',todo); note(f'GPT-SoVITS 本地配音，共 {len(todo)} 句')
        env=dict(os.environ,MANYING_VOICE_BASE=str(BASE),PYTHONUTF8='1',PYTHONUNBUFFERED='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1')
        with (log/'配音.log').open('ab') as stream:
            p=sp.Popen([EXEC,'-X','utf8',Path(__file__).resolve(),'--run',log/'本次.json'],env=env,cwd=VENDOR,stdin=sp.DEVNULL,stdout=stream,stderr=sp.STDOUT,creationflags=HIDE)
            try:
                while p.poll() is None:
                    checkpoint();time.sleep(.35)
                if p.returncode:raise RuntimeError(f'配音未成功，未用系统人声替代，详见 {log}/配音.log')
            finally:stop_owned(p)
        for item in todo:
            dst=Path(item['out']);save(dst.with_suffix('.json'),dict(hash=fingerprint_file(dst),speaker=item['speaker'],text=item['text']))
    return paths


def generate(batch):
    sys.path[:0]=[str(VENDOR/'GPT_SoVITS'),str(VENDOR)]
    from GPT_SoVITS.TTS_infer_pack.TTS import TTS,TTS_Config
    import soundfile as sf, numpy as np
    cfg=TTS_Config({'custom':dict(device='cuda:0',is_half=False,version='v2',
        t2s_weights_path=str(T2S),vits_weights_path=str(VITS),
        bert_base_path=str(WEIGHTS/'chinese-roberta-wwm-ext-large'),cnhuhbert_base_path=str(WEIGHTS/'chinese-hubert-base'))})
    cfg.configs_path=str(batch.parent/'本地.yaml'); tts=TTS(cfg)
    for item in read(batch):
        dst=Path(item['out']);start=time.monotonic()
        if dst.resolve().parent!=batch.resolve().parents[2]/'角色配音' or dst.suffix!='.wav':raise ValueError('配音输出目录错误')
        audio=[]
        for rate,pcm in tts.run(dict(text=item['text'],text_lang='zh',ref_audio_path=item['ref'],prompt_text=item['prompt'],prompt_lang='zh',top_k=15,top_p=1.,temperature=1.,text_split_method='cut0',batch_size=1,speed_factor=1.,seed=item['seed'],return_fragment=False,streaming_mode=False,parallel_infer=False,fragment_interval=.3)):
            audio.append(pcm)
        y=np.concatenate(audio)
        if not np.isfinite(y).all() or not np.any(y):raise RuntimeError('语音引擎输出空白，请检查参考音。')
        tmp=dst.with_suffix('.tmp.wav');sf.write(tmp,y,rate,subtype='PCM_16');tmp.replace(dst)
        print('完成',dst.name,round(len(y)/rate,2),'秒，生成耗时',round(time.monotonic()-start,2))


if __name__=='__main__' and sys.argv[1:2]==['--run']:generate(Path(sys.argv[2]))
