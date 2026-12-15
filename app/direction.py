"""只解析台词外的镜头和角色指令，保留台词原文。"""
import re

PAIRS={'“':'”"＂','"':'"”＂','＂':'＂”"','‘':"’'＇","'":"'’＇",'＇':"＇’'",'「':'」','『':'』'}
ANGLE=('背面','侧面','正面')
FACING=(('背面','背对着?镜头|背面|背影|从背后拍'),('侧面','侧面|侧拍|侧脸|侧身对着镜头'),('正面','正面|正对着?镜头|面向镜头'))
TURN=re.compile('回头|转头|回过头|转过头|转过身|转身|回身')
CUTS=('切镜','转场','闪回')
CAMERA=('第一人称','第三人称','背面','侧面','正面','过肩','俯拍','仰拍','远景','全景','中景','近景','特写','固定镜头','缓慢推进','拉远','跟拍','横移')
SPEECH=r'(?:开口说|说道|说着|说|问道|询问|问|回答道|回答|答道|答|回应|喊道|喊|叫道|道)'
OBJECT_CUE=re.compile(r'(?:对着?|向|跟|朝着?|看着|望着|盯着|拉住|靠近|走到|问|告诉|喊住|提醒|[递交送还]给了?|指着|拍了拍|牵着)\s*$')
TONE=r'(?:笑着|轻声|低声|小声|大声)'


def script_input(text):
    line=text.lstrip().split('\n',1)[0]
    return line.startswith(('@','＠')) or (line.startswith('【') and ('@' in line or '＠' in line))


def spans(text):
    stack=[]
    for i,ch in enumerate(text):
        if ch in "'’＇" and i and i+1<len(text) and re.match('[A-Za-z0-9]',text[i-1]) and re.match('[A-Za-z]',text[i+1]):continue
        if stack and ch in PAIRS[stack[-1]]:
            stack.pop()
            if not stack:yield start,i+1
        elif ch in PAIRS:
            if not stack:start=i
            stack.append(ch)
        elif ch in '”’」』':raise ValueError('台词的引号没有配对。')
    if stack:raise ValueError('台词的引号没有配对。')


def dialogue(text,refs):
    quotes=list(spans(text))
    if not quotes:
        yield text,None,''
        return
    offset=0
    for n,(left,right) in enumerate(quotes):
        end=len(text)
        if n+1<len(quotes):
            cue=re.search(r'【[^】]+】|'+refs.pattern,text[right:quotes[n+1][0]])
            if not cue:raise ValueError('下一句台词前再写一次 @说话人。')
            end=right+cue.start()
        after=text[right:end].strip('，、, ；;')
        # 只去掉两句之间独立的连接词，保留引号内的原话和句后的表演。
        if n+1<len(quotes):
            after=re.sub(r'(^|[，,。；;！？])\s*(?:然后|随后|紧?接着)$','',after).strip()
        yield text[offset:left],text[left+1:right-1].strip(),after
        offset=end


def valid_motion(text):
    if not isinstance(text,str) or text.count('|')>2:return False
    if text.count('|')==2 and not all(re.search('[a-zA-Z]',part) for part in text.split('|')):return False
    text=text.replace('|',' ')
    return (re.fullmatch(r"[a-zA-Z0-9 ,.;!?()'\-]+",text) is not None
            and re.search(r'[a-zA-Z]',text) is not None
            and not re.search(r"\b(says?|saying|said|speaks?|speaking|dialogue|narrat\w*|voiceover)\b|(?<![A-Za-z])'|(?<!s)'(?![A-Za-z])",text,re.I))


def motion_key(shot):
    from engines import fingerprint
    return fingerprint([shot.get(key,'') for key in ('action','camera','talker','voice','line')])


def motion_source(shot):
    from engines import fingerprint
    return fingerprint([motion_key(shot),shot['frame'],shot['role_names']])


def motion_notes(plan):
    return {motion_source(s):s['motion_en'] for s in plan['shots'] if s.get('motion_en')}


def role_labels(names):
    return ('左侧角色','右侧角色') if names[1] else ('参考图中的角色','')


def display_action(shot):
    # 仅在界面显示角色名，传给模型的描述仍按参考图位置指认人物。
    action=shot['action']
    names=shot.get('role_names')
    if not isinstance(names,list) or len(names)!=2 or not all(isinstance(v,str) for v in names):return action
    roles={label:name for label,name in zip(role_labels(names),names) if name and label}
    if not roles:return action
    return re.sub('|'.join(roles),lambda m:roles[m[0]],action)


def speech_action(act,labels,who,obj):
    speaker=labels[who]
    tone=re.search(TONE+'$',act)
    if tone:act=act[:tone.start()].rstrip(' ，,')
    if act==speaker:return speaker+(tone[0] if tone else '自然地')+'开口。'
    if obj:
        # 将「对某人说」拆成朝向和开口两个动作，换说话人时只改后者。
        act=re.sub(speaker+r'\s*(?:对着?|朝着?|向|跟)\s*'+labels[1-who]+'$',speaker+'面向'+labels[1-who],act)
    if act.endswith(speaker) and act[:-len(speaker)].rstrip().endswith(('。','！','？','，',',')):
        act=act[:-len(speaker)].rstrip(' ，,')
    elif not (tone or obj):return act
    sep='' if not act or act.endswith(('。','！','？')) else '，'
    return act+sep+speaker+(tone[0] if tone else '')+'开口。'


def set_talker(shot,talker):
    old=shot.get('talker')
    if old and talker and old!=talker and shot.get('role_names') and shot.get('cast_b'):
        labels=role_labels(shot['role_names'])
        # 只改独立的说话提示，保留动作主客体、朝向以及原台词。
        cue=re.compile(r'(^|[，。！？])'+labels['AB'.index(old)]+r'(?=(?:自然地|'+TONE+r')?开口。)')
        for key in ('action','frame'):
            shot[key]=cue.sub(lambda m:m[1]+labels['AB'.index(talker)],shot[key])
    shot['talker']=talker


def bind_roles(text,refs,tags,names):
    # 素材别名只负责查找图片。只吃掉紧跟在 @ 引用后的复述，避免替换普通名词。
    labels=role_labels(names);out=[];pos=0
    for match in refs.finditer(text):
        index=tags[match[1]];name=names[index]
        out.extend((text[pos:match.start()],labels[index]));pos=match.end()
        repeat=re.match(r'\s*'+re.escape(name),text[pos:])
        if repeat:pos+=repeat.end()
    out.append(text[pos:])
    result=''.join(out)
    if re.search('[@＠]',result):raise ValueError('有未绑定的 @名字，请从角色列表选择。')
    return result


def direction(before,after,refs,tags,names):
    meta=[];explicit=[]
    def remove(m):
        label=m[1].strip()
        if re.match('说话人[:：]',label):
            name=label[4:].strip().lstrip('@＠')
            if name not in tags:raise ValueError('说话人未绑定，请选择角色名。')
            explicit.append(tags[name])
        else:meta.append(re.sub(r'^(镜头|视角)[:：]','',label))
        return ''
    before,after=[re.sub(r'【([^】]+)】',remove,x) for x in (before,after)]
    if len(explicit)>1:raise ValueError('一镜只能指定一位说话人。')
    if re.search('[@＠]',refs.sub('',before+' '+after)):raise ValueError('有未绑定的 @名字，请从角色列表选择。')
    matches=list(refs.finditer(before));obj=False
    if explicit:who=explicit[0]
    elif matches:
        last=matches[-1]
        obj=len(matches)>1 and bool(OBJECT_CUE.search(before[:last.start()]))
        who=tags[matches[-2 if obj else -1][1]]
    else:
        suffix=refs.search(after)
        if not suffix or not re.search(SPEECH,after[suffix.end():]):raise ValueError('请在动作或台词前加 @角色。')
        who=tags[suffix[1]]
    def plain(text):return bind_roles(text,refs,tags,names)
    raw='，'.join([plain(x) for x in meta+[before,after]]);camera=[]
    for word,pattern in (('第一人称',r'第一人称|主观视角|主观镜头|\bPOV\b'),('第三人称','第三人称|客观镜头'),*FACING):
        if re.search(pattern,raw,re.I):camera.append(word)
    camera.extend(w for w in CAMERA[5:] if w in raw)
    if '第一人称' in camera and '第三人称' in camera:raise ValueError('一镜请只选一种人称。')
    for note in meta:
        if note and not any(x in note for x in camera):camera.append(plain(note))
    return plain(before),plain(after),who,obj,'，'.join(camera)


def split_cut(text):
    cut=False
    def strip(match):
        nonlocal cut
        parts=[x.strip() for x in re.split('[，,、]',match[1])]
        if not any(x in CUTS for x in parts):return match[0]
        cut=True
        rest='，'.join(x for x in parts if x not in CUTS)
        return '【'+rest+'】' if rest else ''
    clean=re.sub(r'【([^】]+)】',strip,text)
    return clean,cut


def pair_direction(act,camera,previous,linked):
    # 动作主体和说话人分开判断，避免「甲转身看向乙」把乙也转过来。
    labels=role_labels(['A','B'])
    facing=list(previous);turns=set();specified=set();leaving=set()
    subjects=[];first=None
    for clause in re.split('[，,。；;！？]',act):
        found=list(re.finditer('|'.join(labels),clause))
        if found:
            subjects=[labels.index(found[0][0])]
            if first is None:first=subjects[0]
            if len(found)>1 and clause[found[0].end():found[1].start()].strip() in ('和','与','跟','、'):
                subjects=[0,1]
        if re.search('两人|两个人|二人|双方',clause):subjects=[0,1]
        if TURN.search(clause):
            turns.update(subjects)
            if linked:specified.difference_update(subjects)
        if re.search('转身离开|转过身去',clause):leaving.update(subjects)
        angle=next((v for v,p in FACING if re.search(p,clause)),'')
        if angle:
            for i in subjects:facing[i]=angle;specified.add(i)
    cue=next((v for v in ANGLE if v in camera),'')
    if cue and not specified and first is not None and not any(re.search(p,act) for _,p in FACING):
        facing[first]=cue;specified.add(first)
    if linked:
        for i in turns-specified:facing[i]='背面' if i in leaving else '正面'
    lens='，'.join(part for part in camera.split('，') if part not in ANGLE)
    return facing,turns,lens


def frame_direction(camera):
    if not camera:return ''
    pov='第一人称' in camera
    text=camera+'。'
    if pov:text+='从观察者眼睛的位置看出去，观察者本人不入画，动作提到手时仅让手从画面下缘伸入。'
    if '第三人称' in camera:text+='镜头位于人物之外，不出现观察者的手。'
    if '背面' in camera:text+='人物背对镜头，开场只见背影。'
    return text


def view_for(camera,views):
    return next((v for v in ANGLE if v in camera and v in views),'正面' if '正面' in views else '')
