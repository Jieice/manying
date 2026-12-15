"""未创建作品的本机草稿。剧情草稿与正式作品的相对路径格式分开。"""
import json
import msvcrt
import uuid
from engines import PRESETS, save


def folder(jobs):
    path=jobs/'草稿箱'
    if path.is_symlink() or path.is_junction():raise ValueError('草稿箱不能是目录链接。')
    return path


def archived_folder(jobs):
    path=folder(jobs)/'已归档'
    if path.is_symlink() or path.is_junction():raise ValueError('归档目录不能是链接。')
    return path


def entries(jobs,archived=False):
    rows=[]
    root=archived_folder(jobs) if archived else folder(jobs)
    for path in root.glob('*.json'):
        try:
            if path.is_symlink() or not path.is_file():continue
            if uuid.UUID(path.stem).hex!=path.stem:continue
            item=Draft.open(path)
            data=item.data
            text=data['script']
            title=data.get('title') or ('小说片段' if item.kind=='小说' else '未命名剧情')
            if not text and data.get('novel'):
                text=(data.get('director_draft') or data.get('director') or {}).get('story','')
            if not isinstance(title,str) or not isinstance(text,str):continue
            rows.append((path.stat().st_mtime_ns,path,item.kind,title,' '.join(text[:80].split())))
        except (OSError,ValueError,KeyError,TypeError,AttributeError):continue
    return sorted(rows,reverse=True)


class Draft:
    def __init__(self,jobs,kind):
        self.jobs=jobs
        self.kind=kind
        self.path=self.data=self.revision=None

    @classmethod
    def open(cls,path):
        archived=path.parent.name=='已归档'
        jobs=path.parents[2] if archived else path.parents[1]
        root=archived_folder(jobs) if archived else folder(jobs)
        if path.is_symlink() or root!=path.parent:raise ValueError('草稿路径无效。')
        obj=json.loads(path.read_text('utf-8'))
        if obj['kind'] not in ('小说','剧情') or not isinstance(obj['data']['script'],str):raise ValueError('草稿格式无效。')
        data=obj['data']
        if obj['kind']=='小说':
            if data['look'] not in PRESETS or type(data['count'])!=int or not 1<=data['count']<=24 or not isinstance(data['speaker'],str):
                raise ValueError('小说草稿设置无效。')
        item=cls(jobs,obj['kind'])
        item.path,item.data,item.revision=path,obj['data'],obj['revision']
        return item

    def unchanged(self):
        if not self.path or not self.path.is_file():return False
        try:return self.open(self.path).revision==self.revision
        except (ValueError,TypeError,KeyError):return False

    def write(self,data):
        if data==self.data:return
        root=folder(self.jobs)
        root.mkdir(parents=True,exist_ok=True)
        with (root/'写入.lock').open('a+b') as lock:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            # 同时开两个窗口时，后保存的一份另存，避免覆盖另一份修改。
            path=self.path if self.unchanged() else root/(uuid.uuid4().hex+'.json')
            revision=uuid.uuid4().hex
            save(path,dict(kind=self.kind,data=data,revision=revision))
            self.path,self.data,self.revision=path,data,revision

    def archive(self):
        if not self.path:return
        root=folder(self.jobs)
        with (root/'写入.lock').open('a+b') as lock:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            if not self.unchanged():return
            archive=archived_folder(self.jobs)
            archive.mkdir(exist_ok=True)
            self.path.rename(archive/self.path.name)
            self.path=self.data=self.revision=None

    def restore(self):
        root=folder(self.jobs)
        with (root/'写入.lock').open('a+b') as lock:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            if not self.unchanged() or self.path.parent!=archived_folder(self.jobs):raise ValueError('请刷新草稿箱。')
            self.path=self.path.rename(root/self.path.name)


class Autosave:
    def __init__(self,widget,draft,snapshot,status):
        self.widget,self.draft,self.snapshot,self.status=widget,draft,snapshot,status
        self.timer=None
        widget.bind('<Destroy>',self.destroyed,add='+')

    def destroyed(self,event):
        if event.widget is self.widget:self.cancel()

    def cancel(self):
        if self.timer:
            self.widget.after_cancel(self.timer)
            self.timer=None

    def schedule(self,*_):
        if self.timer is None:
            self.timer=self.widget.after(500,self.flush)

    def flush(self):
        self.cancel()
        data=self.snapshot()
        if data is None:return True
        try:
            self.draft.write(data)
            self.status.set('草稿已保存')
            return True
        except (OSError,ValueError):
            self.status.set('草稿保存失败，请检查磁盘')
            return False

    def finish(self):
        self.cancel()
        try:self.draft.archive()
        except (OSError,ValueError):return False
        return True
