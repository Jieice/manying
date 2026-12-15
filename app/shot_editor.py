"""文稿式分镜编辑。界面中的 @名字 不进入模型提示。"""
from copy import deepcopy
import re
import tkinter as tk
from tkinter import ttk, messagebox

from PIL import ImageTk
from actors import QUIET
from desk_ui import INK, GREEN, SUB, WHITE, SOFT, LINE, FONT, band, tool, tooltip
from direction import role_labels, set_talker
from engines import check_plan, clip_range
from home import label, thumbnail
from studio import store_plan


def cast(shot):
    names = shot.get('role_names')
    if (isinstance(names, list) and len(names) == 2 and all(isinstance(n, str) for n in names)
            and names[0] and names[0] != names[1]):
        return names
    return ['左侧角色', '右侧角色'] if shot.get('cast_b') else ['参考图中的角色', '']


def action_parts(shot):
    text = shot['action']
    camera = shot.get('camera')
    if camera:
        for start in ('镜头，', '结束时，'):
            prefix = start + camera + '。'
            if text.startswith(prefix):
                return prefix, text[len(prefix):]
    return '', text


def draft_fields(shot):
    names = cast(shot)
    _, action = action_parts(shot)
    if shot.get('cast_a'):
        refs = {k:'@'+v for k,v in zip(role_labels(names), names) if k}
        action = re.sub('|'.join(refs), lambda m:refs[m[0]], action)
    return action, shot.get('line',''), shot.get('talker','')


def update_fields(shot, fields):
    action, line, talker = fields
    old_action, old_line, old_talker = draft_fields(shot)
    if action != old_action:
        action = action.strip()
        if not action:
            raise ValueError('请填入动作。')
        if shot.get('cast_a'):
            names = cast(shot)
            roles = {v:k for k,v in zip(role_labels(names), names) if v}
            pattern = r'[@＠]('+'|'.join(map(re.escape, sorted(roles,key=len,reverse=True)))+r')(?![0-9])'
            action = re.sub(pattern, lambda m:roles[m[1]], action)
        if re.search('[@＠]',action):
            raise ValueError('有未绑定的 @名字，请使用本镜的出镜人物。')
        prefix, old = action_parts(shot)
        # 只同步自动构图里直接引用的表演，不动独立机位和手写构图。
        for cue in ('描绘动作完成的瞬间。','描绘以下动作即将开始的瞬间，画面不出现台词。','动作意图：'):
            if old and cue+old in shot['frame']:
                shot['frame'] = shot['frame'].replace(cue+old,cue+action,1)
                break
        shot['action'] = prefix+action
    if line != old_line:
        if not 1 <= len(line.strip()) <= 32:
            raise ValueError('请填写 1 至 32 字台词。要改成无台词，请打开镜头详情。')
        shot['line'] = line.strip()
    if talker != old_talker:
        set_talker(shot,talker)


class Row:
    def __init__(self, owner, i, shot):
        self.owner, self.i = owner, i
        self.box = tk.Frame(owner.body, bg=WHITE, highlightthickness=1, highlightbackground=LINE,
                            padx=12, pady=8)
        self.box.pack(fill='x', pady=(1,8), padx=(0,6))
        head = band(self.box)
        self.number = label(head, f'{i+1:02}', 17, GREEN, True)
        self.number.pack(side='left')
        link = '接拍' if shot.get('chain') else '切镜' if shot.get('cut') else '开场' if not i else '独立'
        meta = label(head, f'{link}     {clip_range(shot)[1]/24:.1f} 秒', 13, SUB)
        meta.pack(side='left', padx=12)
        detail = tool(head,'settings-2','',lambda:owner.desk.edit(i),hint='镜头详情，构图、时长和声音')
        detail.config(height=24,pady=2)
        detail.pack(side='right')
        self.content = band(self.box, pady=6)
        self.picture = tk.Canvas(self.content,width=96,height=54,highlightthickness=0,bg=SOFT)
        self.picture.pack(side='left',padx=(0,10))
        self.picture.create_text(48,27,text='待构图',font=(FONT,-13),fill=SUB)
        self.loaded = False
        if shot.get('chain'):
            tooltip(self.picture,'结束构图，拍摄从上一镜末帧开始')
        for w in (self.box,head,self.number,meta,self.picture):
            w.config(cursor='hand2')
            w.bind('<Button-1>',lambda _:owner.select(i))
        self.action = tk.Text(self.content, font=(FONT,-15), fg=INK, width=6, height=2, wrap='char',
                              spacing2=3, relief='flat', highlightthickness=1, highlightbackground=WHITE,
                              highlightcolor=GREEN, padx=4,pady=3)
        self.action.pack(side='left',fill='x',expand=True)
        self.action.tag_configure('role',foreground=GREEN)
        self.names = cast(shot)
        self.who = self.line = None
        self.voice = shot.get('voice','旁白')
        foot = band(self.box)
        if self.voice == '对白' and shot.get('cast_b') and shot.get('talker'):
            self.who = ttk.Combobox(foot,width=8,state='readonly',font=(FONT,-14),values=self.names)
            self.who.pack(side='left',padx=(0,8))
            self.who.bind('<<ComboboxSelected>>',lambda _:self.changed('who'))
            tooltip(self.who,'说话人')
        else:
            name = self.names[0] if shot.get('talker') else self.voice
            label(foot,name[:8],14,GREEN).pack(side='left',padx=(1,10))
        if self.voice != QUIET:
            self.line = tk.Entry(foot,relief='flat',bg=SOFT,font=(FONT,-15),width=8,fg=INK,
                                 highlightthickness=1,highlightcolor=GREEN,highlightbackground=SOFT)
            self.line.pack(side='left',fill='x',expand=True,ipady=4)
            self.value = tk.StringVar(foot)
            self.line.config(textvariable=self.value)
            self.value.trace_add('write',lambda *_:self.changed('line'))
        else:
            b = tool(foot,'plus','加台词',lambda:owner.desk.edit(i),color=SUB)
            b.config(pady=1)
            b.pack(side='left')
        self.load(draft_fields(shot))
        self.action.bind('<<Modified>>',self.modified)
        for w in (self.action,self.who,self.line):
            if not w:continue
            w.bind('<FocusIn>',lambda _:owner.focus(i))
            w.bind('<Button-1>',lambda _:owner.focus(i))
            w.bind('<Control-z>',lambda _:owner.travel(True))
            w.bind('<Control-y>',lambda _:owner.travel(False))
            w.bind('<Control-s>',lambda _:owner.save())
        for parent in (self.box,head,self.content,foot):
            for widget in (parent,*parent.winfo_children()):
                widget.bind('<MouseWheel>', self.wheel)

    def wheel(self,event):
        if event.widget is self.action:
            lo,hi = self.action.yview()
            if (event.delta<0 and hi<1) or (event.delta>0 and lo>0):
                return
        return self.owner.wheel(event)

    def show_image(self):
        if self.loaded:return
        self.loaded = True
        n = f'{self.i+1:02}'
        pic = thumbnail(self.owner.job,(96,54),(f'首帧/{n}.png',f'指定首帧/{n}.png'))
        if pic:
            c = self.picture
            c.delete('all')
            c.pic = ImageTk.PhotoImage(pic, master=c)
            c.create_image(48,27,image=c.pic)
            if self.owner.shots[self.i].get('chain'):
                c.create_rectangle(0,36,56,54,fill=INK,outline='')
                c.create_text(28,45,text='结束构图',font=(FONT,-11),fill=WHITE)

    def load(self, values):
        self.loading = True
        self.fields = values
        action,line,who = values
        self.action.delete('1.0','end')
        self.action.insert('1.0',action)
        self.action.edit_modified(False)
        if self.line:self.value.set(line)
        if self.who:self.who.current('AB'.index(who))
        self.highlight()
        self.loading = False

    def highlight(self):
        self.action.tag_remove('role','1.0','end')
        for name in filter(None,self.names):
            for m in re.finditer('[@＠]'+re.escape(name),self.fields[0]):
                self.action.tag_add('role',f'1.0+{m.start()}c',f'1.0+{m.end()}c')

    def modified(self,event=None):
        if self.action.edit_modified():
            self.action.edit_modified(False)
            self.changed('action')

    def changed(self,key):
        if self.loading:return
        old = self.fields
        self.fields = (self.action.get('1.0','end-1c'),self.value.get() if self.line else old[1],
                       'AB'[self.who.current()] if self.who else old[2])
        if old == self.fields:return
        if key == 'action':self.highlight()
        self.owner.record(self.i,old,key)


class ShotList:
    def __init__(self,desk,parent,baseline):
        self.desk, self.job = desk, desk.job
        self.baseline = baseline
        self.shots = baseline['shots']
        self.rows = []
        self.active = self.group = self.player = None
        self.history, self.future = [], []
        self.dirty = set()
        head = band(parent)
        label(head,'分镜',18,bold=True).pack(side='left')
        self.state = label(head,'',13,SUB)
        self.state.pack(side='left',padx=10)
        self.save_btn = tool(head,'check','保存',self.save,color=GREEN)
        self.save_btn.pack(side='right')
        self.redo = tool(head,'redo-2','',lambda:self.travel(False),hint='重做')
        self.undo = tool(head,'undo-2','',lambda:self.travel(True),hint='撤销')
        for button in (self.redo,self.undo):button.pack(side='right')
        holder = tk.Frame(parent,bg=WHITE)
        holder.pack(fill='both',expand=True,pady=(10,0))
        self.canvas = c = tk.Canvas(holder,bg=WHITE,width=1,height=1,highlightthickness=0)
        self.scroll = ttk.Scrollbar(holder,command=c.yview)
        self.scroll.pack(side='right',fill='y')
        c.pack(fill='both',expand=True)
        self.body = tk.Frame(c,bg=WHITE)
        window = c.create_window(0,0,anchor='nw',window=self.body)
        for i,shot in enumerate(self.shots):
            self.rows.append(Row(self,i,shot))
        self.body.bind('<Configure>',lambda _:c.config(scrollregion=c.bbox('all')))
        c.bind('<Configure>',lambda e:c.itemconfig(window,width=e.width))
        c.bind('<MouseWheel>',self.wheel)
        self.body.bind('<MouseWheel>',self.wheel)
        c.config(yscrollcommand=self.scrolled)
        self.update()

    def wheel(self,event):
        self.canvas.yview_scroll(-3 if event.delta>0 else 3,'units')
        return 'break'

    def scrolled(self,lo,hi):
        self.scroll.set(lo,hi)
        if self.canvas.winfo_height() <= 1 or self.body.winfo_height() <= 1:return
        n = len(self.rows)
        for row in self.rows[max(0,int(float(lo)*n)-1):int(float(hi)*n)+2]:
            row.show_image()

    def select(self,i):
        self.player.jump(i)
        self.canvas.focus_set()

    def focus(self,i):
        if self.active != i:self.player.jump(i)
        else:self.player.pause()

    def mark(self,i):
        if self.active == i:return
        if self.active is not None:
            self.rows[self.active].box.config(highlightbackground=LINE)
        self.active = i
        box = self.rows[i].box
        box.config(highlightbackground=GREEN)
        top = self.canvas.canvasy(0)
        y,h = box.winfo_y(),box.winfo_height()
        if y < top or y+h > top+self.canvas.winfo_height():
            self.canvas.yview_moveto(y/max(1,self.body.winfo_height()))
        self.rows[i].show_image()

    def record(self,i,before,key):
        if key == 'who' or self.group != (i,key):
            self.history.append((i,before))
        self.group = (i,key)
        self.future.clear()
        self.update(i)

    def travel(self,undo):
        source,target = (self.history,self.future) if undo else (self.future,self.history)
        if source:
            i,values = source.pop()
            row = self.rows[i]
            target.append((i,row.fields))
            row.load(values)
            self.group = None
            self.select(i)
            self.update(i)
        return 'break'

    def update(self,i=None):
        if i is not None:
            if self.rows[i].fields == draft_fields(self.shots[i]):self.dirty.discard(i)
            else:self.dirty.add(i)
        self.state.config(text='未保存' if self.dirty else f'{len(self.rows)} 镜')
        for b,enabled in ((self.save_btn,self.dirty),(self.undo,self.history),(self.redo,self.future)):
            b.config(state='normal' if enabled else 'disabled')
        if self.player and bool(self.dirty) != self.player.dirty:self.player.flag(bool(self.dirty))

    def save(self):
        for row in self.rows:row.modified()
        if not self.dirty:return True
        self.player.pause()
        updated = deepcopy(self.baseline)
        for i in sorted(self.dirty):
            try:
                update_fields(updated['shots'][i],self.rows[i].fields)
            except ValueError as exc:
                self.select(i)
                messagebox.showerror('分镜待修正',f'第 {i+1} 镜，{exc}',parent=self.canvas)
                return False
        try:
            check_plan(deepcopy(updated))
            store_plan(self.job,self.baseline,updated)
        except (OSError,ValueError,RuntimeError) as exc:
            messagebox.showerror('分镜未保存',str(exc),parent=self.canvas)
            return False
        self.baseline = updated
        self.shots = updated['shots']
        for i in self.dirty:self.rows[i].load(draft_fields(self.shots[i]))
        self.group = None
        self.dirty.clear()
        self.update()
        self.state.config(text='已保存')
        return True

