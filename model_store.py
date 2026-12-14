"""Civitai 版本解析和共享模型库导入。不执行权重或页面中的代码。"""
import hashlib
import html
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urljoin

import requests
from safetensors import safe_open
from engines import ROOT, read
from config import MODELS

CARDS = ROOT/'资产库/模型卡'
KINDS = {'loras':'LoRA', 'diffusion_models':'独立扩散模型', 'checkpoints':'整合底模',
         'vae':'VAE', 'text_encoders':'文本编码器', 'controlnet':'ControlNet', 'embeddings':'嵌入向量'}
FOLDERS = {'LORA':'loras', 'LOCON':'loras', 'DORA':'loras', 'VAE':'vae',
           'CONTROLNET':'controlnet','TEXTUALINVERSION':'embeddings'}
SITE = 'https://civitai.com'
BLOCK = 2**20


def valid_name(name):
    if (not name or not name.lower().endswith('.safetensors') or name.startswith('.')
        or re.search(r'[\x00-\x1f<>:"/\\|?*]',name) or os.path.isreserved(name)):
        raise ValueError('请使用合法的单个 .safetensors 文件名。')
    return name


def parse_link(text):
    text=text.strip()
    if re.fullmatch('[0-9]+',text):return int(text),0,0
    p=urlsplit(text)
    if p.scheme!='https' or p.netloc.lower() not in ('civitai.com','www.civitai.com'):
        raise ValueError('请粘贴 Civitai 的 HTTPS 模型页、版本链接或模型编号。')
    q=parse_qs(p.query)
    f=int(q.get('fileId',[0])[0]); v=int(q.get('modelVersionId',[0])[0])
    m=re.fullmatch(r'/(?:api/v1/)?models/([0-9]+)(?:/[^/]*)?/?',p.path)
    if m:return int(m[1]),v,f
    m=re.fullmatch(r'/api/(?:download/models|v1/model-versions)/([0-9]+)/?',p.path)
    if m:return 0,int(m[1]),f
    raise ValueError('未识别模型或版本编号，请复制 C 站模型详情页的地址。')


def fetch(url, download=False):
    for _ in range(6):
        p=urlsplit(url); h=p.hostname or ''
        if (p.scheme!='https' or p.username or p.password or p.port not in (None,443)
            or not (h=='civitai.com' or h.endswith('.civitai.com') or
                    (download and h.endswith('.r2.cloudflarestorage.com')))):
            raise ValueError('下载跳转到未支持的站点，请用浏览器下载后本地导入。')
        r=requests.get(url,timeout=(10,60),stream=True,allow_redirects=False,
                       headers={'Accept-Encoding':'identity','User-Agent':'Manying-Local/1.0'})
        if r.status_code==200:return r
        r.close()
        if r.is_redirect:
            url=urljoin(url,r.headers['Location']);continue
        if r.status_code in (401,403):raise ValueError('C 站限制访问，请登录浏览器自行下载，之后选本地文件。')
        if r.status_code==404:raise ValueError('C 站没有找到匹配版本，可手动填卡或换一个链接。')
        if r.status_code==429:raise ValueError('C 站请求过于频繁，请稍后再试。')
        raise ValueError(f'C 站返回 HTTP {r.status_code}，请复核链接或改用本地文件。')
    raise ValueError('下载跳转次数过多，请改用本地文件。')


def api(endpoint):
    with fetch(SITE+'/api/v1/'+endpoint) as response:
        buf=bytearray()
        for block in response.iter_content(BLOCK):
            buf.extend(block)
            if len(buf)>64*BLOCK:raise ValueError('版本资料过大，请用具体版本链接。')
        return json.loads(buf)


def plain(text):
    text=re.sub(r'<(?:/p|br|/li|/h[1-6])\b[^>]*>','\n',text or '',flags=re.I)
    return html.unescape(re.sub(r'<[^>]+>','',text)).strip()[:12000]


def choices(model, version=0, file_id=0, digest=''):
    typ=model['type'].upper()
    if typ not in {*FOLDERS,'CHECKPOINT','DIFFUSIONMODEL'}:
        raise ValueError('暂不支持此 C 站资源类型。')
    items=[]
    for v in model['modelVersions']:
        vid=int(v['id'])
        if version and vid!=version:continue
        for f in v.get('files',[]):
            if file_id and int(f['id'])!=file_id:continue
            sha=(f.get('hashes',{}).get('SHA256') or '').lower()
            if digest and digest!=sha:continue
            if (f['type'] not in ('Model','VAE','Pruned Model') or not f['name'].lower().endswith('.safetensors')
                or not re.fullmatch('[0-9a-f]{64}',sha) or any(f.get(k)=='Danger' for k in ('pickleScanResult','virusScanResult'))):continue
            size=round(float(f['sizeKB'])*1024)
            if size<=0:continue
            base=v.get('baseModel',''); folder=FOLDERS.get(typ,'')
            if f['type']=='VAE':folder='vae'
            elif typ=='DIFFUSIONMODEL' or (typ=='CHECKPOINT' and base=='MOSS Image'):folder='diffusion_models'
            strength=(v.get('settings') or {}).get('strength')
            items.append(dict(name=model['name'],version=v['name'],model_id=int(model['id']),version_id=vid,
                file_id=int(f['id']),filename=valid_name(f['name']),size=size,sha256=sha,model_type=typ,folder=folder,
                source=f"{SITE}/models/{int(model['id'])}?modelVersionId={vid}",base=base,
                author=(model.get('creator') or {}).get('username',''),triggers=', '.join(v.get('trainedWords') or []),
                strength='' if strength is None else str(strength),notes='',tags=', '.join(model.get('tags') or []),
                description='\n\n'.join(filter(None,[plain(v.get('description')),plain(model.get('description'))])),
                permissions={k:model[k] for k in ('allowNoCredit','allowCommercialUse','allowDerivatives','allowDifferentLicense') if k in model}))
    if not items:raise ValueError('该版本没有匹配且带 SHA-256 的 SafeTensor 权重。请检查版本和文件类型。')
    return items


def lookup(text='',digest=''):
    if digest:
        if not re.fullmatch('[0-9a-f]{64}',digest):raise ValueError('文件校验值无效。')
        v=api('model-versions/by-hash/'+digest)
        mid,vid,fid=int(v['modelId']),int(v['id']),0
    else:
        mid,vid,fid=parse_link(text)
        if not mid:mid=int(api('model-versions/'+str(vid))['modelId'])
    return choices(api('models/'+str(mid)),vid,fid,digest)


def inspect(path):
    # safe_open 校验头部和张量偏移，不分配模型显存。
    try:
        with safe_open(str(path),framework='numpy') as file:
            keys=[k.lower() for k in file.keys()]; meta=file.metadata() or {}
    except Exception as e:raise ValueError('SafeTensor 结构无效，请检查下载完整性。') from e
    if not keys:raise ValueError('文件不包含张量。')
    folder=''
    if any(re.search(r'(?:^|[._])(?:lora[._](?:a|b|up|down)|hada_w1_a|lokr_w1|dora_scale)(?:\.|$)',k) for k in keys):
        folder='loras'
    elif any(k.startswith(('control_model.','controlnet_blocks.','controlnet_cond_embedding.','zero_convs.')) for k in keys):
        folder='controlnet'
    elif any(k.startswith(('model.diffusion_model.','diffusion_model.','double_blocks.','transformer_blocks.',
                           'down_blocks.','input_blocks.','video_embedder.','joint_blocks.','img_in.')) for k in keys):
        bundled=any(k.startswith(('first_stage_model.','vae.','cond_stage_model.','conditioner.embedders.','text_encoders.')) for k in keys)
        folder='checkpoints' if bundled else 'diffusion_models'
    elif any(k.startswith('decoder.') for k in keys) and any(k.startswith('encoder.') for k in keys):folder='vae'
    elif any(k.startswith(('text_model.','model.embed_tokens.','model.language_model.embed_tokens.','lm_head.','encoder.block.')) for k in keys):folder='text_encoders'
    return folder,meta


def hash_file(path, progress):
    size=path.stat().st_size; sha=hashlib.sha256()
    with path.open('rb') as src:
        while data:=src.read(4*BLOCK):
            sha.update(data);progress('校验',src.tell(),size)
    return sha.hexdigest()


def local(path,progress):
    valid_name(path.name);folder,meta=inspect(path)
    sha=hash_file(path,progress)
    item=dict(name=meta.get('modelspec.title') or meta.get('name') or path.stem,
              version=meta.get('version',''),author=meta.get('modelspec.author') or meta.get('author',''),
              base=meta.get('ss_base_model_version') or meta.get('base_model',''),
              triggers=meta.get('modelspec.trigger_phrase',''),strength='',notes='',tags='',description='',source='')
    card=CARDS/(sha+'.json')
    if card.is_file():item.update(read(card))
    item.update(local=str(path),filename=path.name,sha256=sha,size=path.stat().st_size,folder=folder or item.get('folder',''))
    return item


def folder_path(folder):
    if folder not in KINDS:raise ValueError('无法判断模型类型，请选择目标目录。')
    path=MODELS/folder
    if path.resolve().parent!=MODELS.resolve() or not path.is_dir():raise ValueError('共享模型目录未就绪。')
    return path


def install(item,progress):
    item=item.copy();name=valid_name(item['filename']);size=item['size'];sha=item['sha256']
    if not re.fullmatch('[a-f0-9]{64}',sha) or size<=0:raise ValueError('缺少文件校验信息。')
    if not item['name'].strip():raise ValueError('请填写名称。')
    if item.get('strength'):
        try:weight=float(item['strength'])
        except ValueError:weight=math.nan
        if not math.isfinite(weight):raise ValueError('建议强度请输入数字或留空，范围可写进备注。')
    folder=item.get('folder')
    if folder:folder_path(folder)
    src=Path(item['local']) if item.get('local') else None
    card=CARDS/(sha+'.json');staged=None
    try:
        # 只查已登记路径及同名文件，不遍历计算整个模型盘的哈希。
        candidates=[]
        if card.is_file():
            saved=read(card);candidates.append(folder_path(saved['folder'])/valid_name(saved['filename']))
        candidates.extend(MODELS/k/name for k in KINDS if (not folder or folder==k))
        reuse=False
        for candidate in candidates:
            if not candidate.is_file():continue
            if candidate.is_symlink() or candidate.resolve().parent!=folder_path(candidate.parent.name).resolve():
                raise ValueError('目标为外部链接，请检查共享目录。')
            if candidate.stat().st_size!=size or hash_file(candidate,progress)!=sha:
                if candidate.name.casefold()==name.casefold() and (not folder or folder==candidate.parent.name):
                    raise ValueError('已有同名不同内容的文件，已保留原件。请改名后再导入。')
                continue
            target=candidate;folder=target.parent.name;reuse=True;break
        if not reuse:
            if src and not folder and not inspect(src)[0]:raise ValueError('此文件未识别出模型类型，请手动选择目录。')
            if shutil.disk_usage(MODELS).free<size:raise ValueError('共享模型目录所在磁盘剩余空间不足。')
            if src is None:
                if not item.get('version_id') or not item.get('file_id'):
                    raise ValueError('已登记的文件缺失，请重新选择本地文件。')
                url=f"{SITE}/api/download/models/{int(item['version_id'])}?fileId={int(item['file_id'])}"
            with tempfile.NamedTemporaryFile(dir=MODELS,prefix='.import-',suffix='.part',delete=False) as tmp:
                staged=Path(tmp.name);digest=hashlib.sha256()
                with (src.open('rb') if src else fetch(url,download=True)) as incoming:
                    data=iter(lambda:incoming.read(BLOCK),b'') if src else incoming.iter_content(BLOCK)
                    for chunk in data:
                        if tmp.tell()+len(chunk)>size:raise ValueError('文件超过声明大小，已中止。')
                        tmp.write(chunk);digest.update(chunk);progress('复制' if src else '下载',tmp.tell(),size)
                if tmp.tell()!=size or digest.hexdigest()!=sha:raise ValueError('大小或 SHA-256 不符，未安装。')
            actual,_=inspect(staged)
            if actual and folder and actual!=folder:
                if item.get('model_type')=='CHECKPOINT' and actual in ('checkpoints','diffusion_models'):
                    folder=actual
                else:raise ValueError('文件内容与所选目录不符，应放入 '+actual+'。')
            folder=actual or folder
            target=folder_path(folder)/name
            progress('准备入库',size,size)
            # Windows rename 在重名时失败，避免并行导入覆盖原件。
            staged.rename(target);staged=None
        else:
            actual,_=inspect(target)
            if actual and actual!=folder:raise ValueError('已存在文件的位置与内容不匹配，请检查 '+str(target))
        item.pop('local',None);item.update(folder=folder,filename=target.name)
        CARDS.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=CARDS,delete=False) as out:
            staged=Path(out.name);json.dump(item,out,ensure_ascii=False,indent=2)
        staged.replace(card);staged=None
        return target,reuse,card
    finally:
        if staged is not None:staged.unlink(missing_ok=True)
