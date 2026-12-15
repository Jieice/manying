"""普通档时间线导出为独立本地剪映草稿，不改写客户端索引。"""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import wave

import numpy as np
import config
import edit
from engines import HIDE, checkpoint, read, save, stop_owned
from render import fingerprint_file
from vocal_stem import MODEL


def draft_root():
    data=Path(os.environ['LOCALAPPDATA'])/'JianyingPro/User Data'
    settings=data/'Config/globalSetting'
    root=data/'Projects/com.lveditor.draft'
    if settings.is_file():
        for line in settings.read_text('utf-8-sig').splitlines():
            if line.startswith('currentCustomDraftPath='):
                value=line.partition('=')[2].strip()
                if value:root=Path(value)
    if not root.is_absolute() or not root.is_dir():raise ValueError('请在剪映设置里确认本地草稿目录。')
    return root.resolve()


def writer():
    if importlib.util.find_spec('pyJianYingDraft'):return [sys.executable]
    launcher=shutil.which('py.exe',path=os.environ.get('PATH',''))
    if launcher:
        cmd=[launcher,'-3.10','-I']
        if not subprocess.run(cmd+['-c','import pyJianYingDraft'],creationflags=HIDE,
                              capture_output=True,timeout=15).returncode:return cmd
    raise ValueError('导出剪映草稿需要 pyJianYingDraft 0.3.1，请按使用指南安装。')


def wav(path,parts):
    with wave.open(str(path),'wb') as stream:
        stream.setparams((2,2,edit.RATE,0,'NONE','PCM'))
        for part in parts:stream.writeframes((np.clip(part,-.95,.95)*32767).astype('<i2').tobytes())


def separate(job,folder,stems,note):
    parts=[s['原声'] for s in stems if '原声' in s]
    if not parts:return
    src=folder/'对白原声.wav'
    wav(src,parts)
    cache=job/'运行记录/人声分离'/fingerprint_file(src)
    voice=cache/'vocals.wav'
    base=config.VOICE_BASE/'target/artifacts/cache'
    exe=base/'song-separation-env/Scripts/python.exe'
    models=base/'song-cover-separation'
    if not voice.is_file():
        if not all(p.is_file() for p in (exe,models/MODEL,(models/MODEL).with_suffix('.yaml'),models/'download_checks.json')):
            note('本机没有人声分离套件，按角色导出含环境声的原声。')
            return
        note('正在用 CPU 分离人声与环境声，首次处理可能需要几分钟。')
        cache.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp, (cache/'分离.log').open('ab') as log:
            cmd=[exe,'-I','-X','utf8',Path(__file__).with_name('vocal_stem.py'),src,tmp,models]
            p=subprocess.Popen(cmd,cwd=tmp,creationflags=HIDE,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
            try:
                while p.poll() is None:
                    checkpoint();time.sleep(.25)
                if p.returncode or not (Path(tmp)/'vocals.wav').exists():
                    raise ValueError(f'人声分离未完成，请检查 {cache}/分离.log')
                (Path(tmp)/'vocals.wav').rename(voice)
            finally:stop_owned(p)
    else:note('已复用分离的人声。')
    count=sum(map(len,parts))
    vocals=edit.samples(voice,folder,count/edit.RATE+1)
    if abs(len(vocals)-count)>edit.RATE//24:raise ValueError('人声与原声长度偏差超过一帧。')
    vocals=np.pad(vocals,((0,max(0,count-len(vocals))),(0,0)))
    start=0
    for s in stems:
        if '原声' not in s:continue
        raw=s.pop('原声')
        s['人声']=vocals[start:start+len(raw)]
        s['环境声']=raw-s['人声']
        start+=len(raw)


class Draft:
    def __init__(self,folder):
        self.folder=folder
        self.stems=[]

    def video(self,args,filters,edits,total):
        self.edits=edits
        inputs=''.join(f'[v{i+1}]' for i in range(len(edits)))
        # 保留一帧素材余量，避免剪映按毫秒取整误判末段越界，时间线只用实际帧数。
        filters.append(f'{inputs}concat=n={len(edits)}:v=1:a=0,tpad=stop_mode=clone:stop=1[out]')
        save(self.folder/'画面.txt',';\n'.join(filters))
        edit.run(args+['-filter_complex_script','画面.txt','-map','[out]','-an','-c:v','libx264','-crf','15',
                       '-pix_fmt','yuv420p','-r','24','画面.mp4'],self.folder)
        edit.run([edit.FF,'-v','error','-i','画面.mp4','-frames:v','1','封面.jpg'],self.folder)

    def tracks(self,plan):
        items=[]
        for i,(row,shot,stems) in enumerate(zip(self.edits,plan['shots'],self.stems,strict=True),1):
            start=row['start_frame'];end=start+row['frames']
            item=dict(start=round(start*1e6/24),end=round(end*1e6/24),audio={})
            if row['caption_in'] is not None:
                item.update(line=shot['line'],caption=[round(row[k]*1e6) for k in ('caption_in','caption_out')])
            for kind,data in stems.items():
                if not np.any(data):continue
                name=kind
                if kind in ('原声','人声'):
                    role=shot.get('talker')
                    label=(shot.get('role_names') or ['左侧角色','右侧角色'])['AB'.index(role)] if role else '对白'
                    name=f'{kind} · {label}'
                elif kind=='外配':name=shot.get('voice','旁白')+' · '+shot.get('speaker','外配')
                file=f'{i:02}-{kind}.wav'
                wav(self.folder/file,[data,np.zeros(((end-start)*2000-len(data)+96,2),dtype=np.float32)])
                item['audio'][name]=file
            items.append(item)
        save(self.folder/'tracks.json',dict(shots=items))


def export(job,root,note):
    cmd=writer()
    plan=read(job/'分镜.json')
    title=re.sub(r'[^\w·-]','',plan.get('title') or job.name)[:32]
    name=f'漫影·{title}·{time.strftime("%m%d-%H%M%S")}-{uuid.uuid4().hex[:4]}'
    target=root/name
    # 先在独立目录完成回读，再在同一磁盘改名发布，保留所有旧工程。
    with tempfile.TemporaryDirectory(dir=root,prefix='.manying-') as tmp:
        folder=Path(tmp).resolve()
        draft=Draft(folder)
        edit.assemble(job,note=note,draft=draft)
        separate(job,folder,draft.stems,note)
        draft.tracks(plan)
        checkpoint()
        note('正在写入可编辑的分镜、声音和字幕。')
        edit.run(cmd+['-X','utf8',Path(__file__).with_name('draft_writer.py'),folder,target],folder)
        checkpoint()
        (folder/name).rename(target)
    save(job/'剪映草稿.txt',str(target))
    note('剪映草稿已完成，'+str(target))
    return target
