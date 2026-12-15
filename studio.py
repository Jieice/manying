import argparse
from copy import deepcopy
import contextlib
import msvcrt
import re
import time
from pathlib import Path
import sys

if __name__ == '__main__' or str(Path(__file__).resolve().parent / 'app') not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
from engines import checkpoint, ROOT, COMFY, read, save, check_plan, storyboard
from render import render,video,cut_image
from gallery import gallery
from edit import assemble

JOBS=ROOT/'作品'


def source_text(path):
    if not path.is_file() or path.suffix.lower() not in {'.md','.txt'}:
        raise ValueError('请选择漫影章节 .md 或小说 .txt')
    if path.stat().st_size>1024*1024:
        raise ValueError('请改选漫影单章文件，或先摘出要改编的片段。')
    raw=path.read_bytes()
    try:
        text=raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text=raw.decode('gb18030')
    if path.suffix.lower()=='.md':
        text=re.sub(r'\A# [^\n]*\r?\n\s*?(?:^> [^\n]*\n)+','',text,flags=re.M)
    return text.strip()


def project(text,*,compiled=False):
    if not text.strip() or (not compiled and len(text.strip())>18000):
        raise ValueError('请放入 1 到 18000 字，长篇请分章节制作。')
    job=JOBS/time.strftime('%Y%m%d-%H%M%S')
    job.mkdir(parents=True,exist_ok=False)
    save(job/'原文.txt',text.strip())
    for folder in ['指定首帧','指定旁白','指定音效']:
        (job/folder).mkdir()
    return job


@contextlib.contextmanager
def single_job():
    with (ROOT/'.运行锁').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as err:
            raise RuntimeError('另一个本地漫剧任务正在运行，请等它结束再继续。') from err
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)


def store_plan(job, baseline, updated, pending=None):
    file = job/'分镜.json'
    with single_job():
        if read(file) != baseline:
            raise ValueError('其他窗口已修改分镜。请保留你的改动，重新打开作品后再编辑。')
        if pending:
            from materials import save_shot_images
            save_shot_images(job, updated['shots'], pending)
        if updated != baseline:
            save(job/'上次分镜.json', baseline)
            save(file, updated)


def canvas(job):
    plan=check_plan(read(job/'分镜.json'))
    presets=COMFY/'user/default/workflows'
    out=job/'漫影画布'
    for num,shot in enumerate(plan['shots'],1):
        steps=4 if shot.get('voice')=='对白' else 2
        template=next(presets.glob(f'pi-H3 1.5 - {steps}步*已跑通.json'),None)
        if not template:
            continue
        wf=read(template)
        nodes={x['id']:x for x in wf['nodes']}
        g=video(shot,num,f'{num:02}.png')
        nodes[16]['widgets_values'][0]=g['16']['inputs']['prompt']
        nodes[9]['widgets_values'][0]=f'{num:02}.png'
        nodes[9]['title']=f'请手动上传本作品的首帧 {num:02}.png'
        nodes[37]['widgets_values'][0]=g['37']['inputs']['noise_seed']
        nodes[4]['widgets_values'][0]=f'video/MYStudio/shot_{num:02}'
        nodes[101]['widgets_values']=[f'第 {num:02} 镜，{steps} 步。运行前请在 LoadImage 上传本作品的 首帧/{num:02}.png。\n\n台词或旁白：{shot["line"]}\n\n镜头设计：{shot["frame"]}']
        if shot.get('chain'):
            # 旧模板只公开起始图，连拍还要手动上传结束图。
            last=deepcopy(nodes[9]);wf['last_node_id']+=1;wf['last_link_id']+=1
            edge=wf['last_link_id'];last['id']=wf['last_node_id'];last['pos'][1]+=360
            last['title']=f'结束图，上传 首帧/{num:02}.png'
            last['outputs'][0]['links']=[edge];wf['nodes'].append(last)
            inputs=nodes[16]['inputs']
            slot=next((k for k,item in enumerate(inputs) if item['name']=='last_frame'),len(inputs))
            if slot==len(inputs):inputs.append(dict(name='last_frame',type='IMAGE',shape=7))
            inputs[slot]['link']=edge
            wf['links'].append([edge,last['id'],0,16,slot,'IMAGE'])
            name=f'接拍_{num:02}.png'
            nodes[9]['widgets_values'][0]=name
            nodes[9]['title']=f'起始图，上传 漫影画布/{name}'
            nodes[101]['widgets_values'][0]=f'第 {num} 镜连拍。完成动态成片后上传 {name} 和 首帧/{num:02}.png。'+shot['action']
        if shot.get('motion_repair'):
            nodes[101]['widgets_values'][0]+='\n该模板未挂动作 LoRA。实际生成的完整参数请看运行记录中的 api.json。'
        if shot.get('guide_speech'):
            nodes[101]['widgets_values'][0]+='\n本镜已选预演人声引导。此画布未接入声音，请用运行记录中的 api.json 和 input 文件夹里的对应音频。'
        save(out/f'{num:02}.json',wf)


def export_cuts(job,plan):
    for num,shot in enumerate(plan['shots'],1):
        if shot.get('chain'):
            out=job/'漫影画布';out.mkdir(exist_ok=True)
            (out/f'接拍_{num:02}.png').write_bytes(cut_image(job/'视频',plan['shots'][num-2],num))


def work(job,mode,n=2,notify=print,look='经典二维',speaker=None,*,draft_root=None):
    if not job.is_dir() or not job.resolve().is_relative_to(JOBS.resolve()) or job.resolve()==JOBS.resolve():
        raise ValueError('请选择本地漫剧作品目录，漫影原工程只作输入。')
    def note(msg):
        with (job/'进度.log').open('a',encoding='utf-8') as log:
            log.write(time.strftime('%F %T ')+msg+'\n')
        notify(msg)
        if (job/'分镜.json').is_file():
            gallery(job,msg)
    if hasattr(notify,'live'):note.live=notify.live
    with single_job():
        if not (job/'分镜.json').is_file():
            if mode in ('mix','draft'):
                raise ValueError('请先生成动态视频。')
            storyboard(job,(job/'原文.txt').read_text('utf-8-sig'),n,note,look,speaker)
        plan=check_plan(read(job/'分镜.json'))
        note(f'已读取分镜，共 {len(plan["shots"])} 镜')
        if mode!='draft':canvas(job)
        if mode in ('preview','movie'):
            render(job,'首帧',note,lambda:gallery(job,'首帧制作中'))
            assemble(job,True,note)
        if mode=='movie':
            render(job,'视频',note,lambda:gallery(job,'动态镜头生成中'))
        checkpoint()
        if mode in ('mix','draft'):
            render(job,'首帧',note,verify_only=True)
            render(job,'视频',note,verify_only=True)
        if mode=='draft':
            import jianying
            return jianying.export(job,draft_root or jianying.draft_root(),note)
        if mode in ('movie','mix'):
            assemble(job,False,note)
            export_cuts(job,plan)
        note({'plan':'分镜已就绪，可在制作前编辑。','preview':'静帧预演已完成，请检查构图和台词。','movie':'动态成片已完成。','mix':'已使用现有视频重新合成。'}[mode])


if __name__=='__main__':
    cli=argparse.ArgumentParser(description='漫影本地漫剧')
    src=cli.add_mutually_exclusive_group(required=True)
    src.add_argument('--input',type=Path)
    src.add_argument('--job',type=Path)
    cli.add_argument('--look',choices=['经典二维','小说国漫','日常可爱'],default='经典二维')
    cli.add_argument('--shots',type=int,choices=range(1,25),default=2)
    cli.add_argument('--mode',choices=['plan','preview','movie','mix'],default='plan')
    args=cli.parse_args()
    job=project(source_text(args.input)) if args.input else args.job.resolve()
    print(job,flush=True)
    work(job,args.mode,args.shots,lambda x:print(x,flush=True),args.look)
