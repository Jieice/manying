"""只读小说工作台的已保存章节。只保留改编用的字段。"""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
import sqlite3

from engines import read
from studio import source_text


def linked(path):
    return path.is_symlink() or path.is_junction()


def is_book(root):
    return all(not linked(p) and p.is_dir() for p in (root,root/'正文卷',root/'项目文件'))


def books(root):
    if linked(root) or not root.is_dir():return []
    if is_book(root):return [root]
    return sorted(p for p in root.iterdir() if is_book(p))


def book_id(root):
    return sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()


def chapters(root):
    if not is_book(root):raise ValueError('请选择包含「正文卷」和「项目文件」的小说目录。')
    result={}
    for path in (root/'正文卷').iterdir():
        m=re.match(r'第([1-9]\d*)章',path.stem)
        if not m or path.suffix.lower() not in ('.md','.txt') or linked(path) or not path.is_file():continue
        n=int(m[1])
        if n in result:raise ValueError(f'第{n}章有重名文件，请核对正文卷。')
        result[n]=path
    return dict(sorted(result.items()))


def base(name):
    return re.sub(r'（[^（）]+）$','',name).strip() or name


def aliases(rows,people):
    edges={}
    blocked=set(people) | {base(k) for k in people}
    ambiguous={base(k) for k in people if base(k)!=k}
    for facts in rows:
        for key,value in facts.get('别名',{}).items():
            if key in edges and edges[key]!=value:blocked.add(key)
            edges[key]=value
    result={}
    for key in edges:
        path=set()
        target=key
        while target in edges and target not in path and target not in blocked:
            path.add(target)
            target=edges[target]
        if target in people and target not in edges and target not in ambiguous:
            for name in path:result[name]=target
    return result


def storyline(facts):
    return facts.get('故事线','主线').strip() or '主线'


COMMON=('身份','性格')
LOCAL=('年龄','生死','所在地')


def fields(data,keys):
    return {k:data[k] for k in keys if type(data.get(k)) in (str,int)}


def cast(previous,current):
    # 回忆与穿越不继承当前时间线的位置、年龄和认知。
    line=storyline(current)
    profiles={}
    local={}
    knowledge={}
    for facts in previous:
        same=storyline(facts)==line and facts.get('叙事')!='回忆'
        if same and facts.get('叙事')=='穿越':
            local.clear()
            knowledge.clear()
        for name,change in facts.get('人物',{}).items():
            profiles.setdefault(name,{}).update(fields(change,COMMON))
            if same:local.setdefault(name,{}).update(fields(change,LOCAL))
        if same:knowledge.update(facts.get('认知',{}))
    if current.get('叙事') in ('回忆','穿越'):
        local.clear()
        knowledge.clear()
    updates=current.get('人物',{})
    people=profiles.keys() | updates.keys()
    aka=aliases([*previous,current],people)
    result={name:dict(档案=name,别名=[],章前={**profiles.get(name,{}),**local.get(name,{})},
                      本章登记=fields(updates.get(name,{}),COMMON+LOCAL)) for name in people}
    for key,name in aka.items():result[name]['别名'].append(key)
    for key,value in knowledge.items():
        who,_,topic=key.partition('/')
        name=aka.get(who.strip(),who.strip())
        if name in result and topic and value in ('已知','知道','知情'):
            result[name]['章前'].setdefault('已知',[]).append(topic)
    return result


@dataclass
class Chapter:
    source: dict
    text: str
    people: dict
    notice: str

    def candidates(self,text):
        def rank(name):
            p=self.people[name]
            return (not any(k in text for k in [base(name),*p['别名']]),not p['本章登记'],name)
        return sorted(self.people,key=rank)


def load_chapter(path,n):
    root=path.parent.parent
    if not is_book(root) or linked(path) or not path.name.startswith(f'第{n}章'):
        raise ValueError('章节目录已变化，请重新选择。')
    folder=root/'.novel'
    dbfile=folder/'story.db'
    if linked(folder) or linked(dbfile):raise ValueError('小说记忆库不能是链接。')
    if (folder/'pending.json').exists():raise ValueError('小说正在保存，请稍后刷新。')
    source=dict(book=book_id(root),title=root.name,number=n,line='主线',revision=0)
    def plain():
        text=source_text(path)
        if not text:raise ValueError('这一章还没有正文。')
        source['digest']=sha256(text.encode()).hexdigest()
        return Chapter(source,text,{},'仅有正文，请输入人物名并选图。')
    if not dbfile.is_file():return plain()
    if path.stat().st_size>1024*1024:raise ValueError('章节超过 1 MB，请先摘出要改编的段落。')
    # 使用单个读事务，避免同时改稿时把两个版本的正文和人物拼在一起。
    with closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:
            raise ValueError('当前记忆库版本尚未支持，可以用「打开小说文件」单独读取正文。')
        row=db.execute('SELECT id,body,facts FROM current WHERE n=?',(n,)).fetchone()
        if not row:return plain()
        revision,body,facts=row
        rows=db.execute('SELECT n,id,facts FROM current WHERE n<? ORDER BY n',(n,)).fetchall()
    if body.replace('\r\n','\n').replace('\r','\n')!=path.read_text('utf-8-sig'):
        raise ValueError('正文和记忆库版本不同。请在写作台保存后刷新，或用「打开小说文件」单独读取正文。')
    text=body.strip()
    if not text:raise ValueError('这一章还没有正文。')
    current=json.loads(facts)
    people=cast([json.loads(raw) for _,_,raw in rows],current)
    digest=sha256(body.encode())
    for number,version,raw in [*rows,(n,revision,facts)]:
        digest.update(json.dumps([number,version,raw],ensure_ascii=False).encode())
    source.update(line=storyline(current),mode=current.get('叙事','顺叙'),revision=revision,digest=digest.hexdigest())
    note=f"{source['line']}  ·  {source['mode']}  ·  记录 {revision}"
    if not people:note+='，请手填人物名。'
    return Chapter(source,text,people,note)


def history(jobs,book):
    """从正式作品和未归档草稿找造型，不另建索引。"""
    if not jobs.is_dir():return []
    records=[]
    for job in jobs.iterdir():
        if linked(job) or not job.is_dir():continue
        draft=job.name=='草稿箱'
        paths=job.glob('*.json') if draft else [job/'剧情草稿.json']
        for path in paths:
            try:
                if path.is_symlink() or not path.is_file():continue
                data=read(path)
                src=(data['data'] if draft else data)['novel']
                if src['book']!=book or type(src['number'])!=int:continue
                if not all(isinstance(r.get('档案'),str) for r in src['roles']):continue
                if not draft and not (job/'分镜.json').is_file():continue
                records.append((src['number'],path.stat().st_mtime_ns,None if draft else job,src))
            except (OSError,ValueError,KeyError,TypeError,AttributeError):continue
    return sorted(records,key=lambda row:row[:2],reverse=True)


def previous_card(records,source,name):
    for n,_,_,src in records:
        if n>source['number'] or src.get('line')!=source['line']:continue
        for role in src.get('roles',[]):
            if role['档案']==name:return role.get('card')
