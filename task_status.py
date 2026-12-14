"""按本次提交的日志偏移跟踪进度，采样步数仅代表当前镜头。"""
import re
import time


def phase(line):
    match=re.search(r'\d+%\|[^|]*\|\s*(\d+)/(\d+)\s*\[',line)
    if match:
        current,total=map(int,match.groups())
        if not total:return None
        if not current and 'Model Initializing' in line:return '正在初始化模型，等待首步',None
        if current==total:return f'采样完成 {total}/{total}，等待输出',None
        return f'采样 {current}/{total} 步',(current,total)
    if 'got prompt' in line:return '已接收任务，准备模型',None
    if 'Prompt executed in' in line:return '正在保存输出',None
    if 'Requested to load' in line:
        model=line.split('Requested to load')[-1].strip()
        if 'AudioVAE' in model:return '正在处理音频',None
        if 'VAE' in model:return '正在处理画面编解码',None
        if 'TEModel' in model or 'CLIP' in model:return '加载文本编码器，处理提示词',None
        return '加载生成模型',None
    if 'Model storage policy:' in line:
        if 'text_encoders' in line:return '读取文本编码器',None
        if 'diffusion_models' in line:return '读取生成模型',None
    return None


def startup_phase(line):
    for marker,label in (('Starting server','连接本地服务'),('To see the GUI go to','连接本地服务'),
                         ('Import times for custom nodes','初始化工作流节点'),('ComfyUI version:','加载工作流节点'),
                         ('Using pytorch attention','初始化显卡与计算模块'),('Device: cuda','初始化显卡与计算模块'),
                         ('Found comfy_kitchen backend','检测计算后端'),('Setting user directory','读取本地引擎组件'),
                         ('Adding extra search path','读取模型目录'),('setup plugin alembic','初始化本地数据库组件')):
        if marker in line:return label,None
    return None


class EngineLog:
    def __init__(self,work):
        self.path=work/'startup.log';self.offset=0;self.previous=None;self.tail=b''
        try:self.offset=self.path.stat().st_size
        except OSError:pass

    def update(self,parse=phase):
        try:
            with self.path.open('rb') as f:
                if f.seek(0,2)<self.offset:self.offset=0;self.tail=b''
                f.seek(self.offset);block=f.read(65536);self.offset=f.tell()
        except OSError:return None
        if not block:return None
        data=self.tail+block
        self.tail=re.split(rb'[\r\n]',data)[-1][-2048:]
        for line in reversed(data.decode('utf8','replace').splitlines()):
            value=parse(line)
            if value:
                if value==self.previous:return None
                self.previous=value;return value
        return None


def clock(elapsed):
    minutes,seconds=divmod(int(elapsed),60)
    return f'{minutes:02}:{seconds:02}'


class TaskStatus:
    def __init__(self):
        self.start=self.since=time.monotonic();self.shot='';self.label='准备制作';self.steps=None
        self.result='完成'

    def feed(self,msg):
        if isinstance(msg,tuple):
            self.label,self.steps=msg
            return
        self.steps=None
        new=re.match(r'(视频|首帧) (\d+) / (\d+)',msg)
        high=re.search(r'第 (\d+) 镜，共 (\d+) 镜',msg)
        if new or high:
            self.since=time.monotonic()
            if new:self.shot=f'{new[1]} {new[2]}/{new[3]}'
            else:self.shot=f'高分视频 {high[1]}/{high[2]}'
            current,total=(new[2],new[3]) if new else (high[1],high[2])
            self.shot+=f'  后续 {max(0,int(total)-int(current))} 镜'
            self.label='准备参考图'
        elif '引擎已就绪' in msg:self.label='拆解原文，等待分镜' if '拆镜' in msg else '引擎已就绪，准备推理'
        elif '正在启动' in msg:self.label='启动'+msg.split('，')[0]+'引擎'
        else:
            self.label=msg.split('\n')[0][:30]
            if any(x in msg for x in ('已复用','已读取','已退出','制作预演','制作成片','已输出','合成','已完成','已停止','制作暂停')):self.shot=''
        if '制作暂停' in msg:self.result='制作暂停，请查看任务日志'
        elif '已停止' in msg:self.result='已停止，保留已完成素材'

    def text(self,done=False):
        now=time.monotonic();total='总用时 '+clock(now-self.start)
        if done:return self.result+'    '+total
        line=[self.label,total]
        if self.shot:line=[self.shot,self.label,'本镜 '+clock(now-self.since),total]
        return '    '.join(line)
