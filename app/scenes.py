"""长剧情按出镜组合拆分。只有换组合或明确切镜时才中断接拍。"""
import re
from direction import spans
from engines import check_plan


HEADER=re.compile(r'^【出镜：([^】]+)】$',re.M)


def names(data):
    return data['names']+[a['name'] for a in data.get('extras',[])]


def subset(data,ids):
    from story_writer import NAME
    actors=names(data)
    if not 1<=len(ids)<=2 or len(set(ids))!=len(ids):raise ValueError('每组请选择一到两位不同的出镜人物。')
    if data.get('extras'):
        if data['direct']:raise ValueError('多人轮换请用按场景重画首帧。')
        if any(not NAME.fullmatch(a) for a in actors) or len(set(actors))!=len(actors):
            raise ValueError('请为每位出镜人物填写不同的名字。')
        if not all(data['paths']) or not all(a['path'] for a in data['extras']):raise ValueError('请为每位人物补齐参考图。')
    if actors[1] and not data['paths'][1] and ids!=[0,1]:raise ValueError('同框图需要按原位置一同出镜，单独拍摄请分别选图。')
    part=dict(data,extras=[])
    for key,field,empty in [('names','name',''),('paths','path',''),('descs','desc',''),('views','views',{})]:
        source=data[key]+[a[field] for a in data.get('extras',[])]
        part[key]=[source[i] for i in ids]+([empty] if len(ids)==1 else [])
    if data.get('novel'):
        roles=[dict(r,slot=ids.index(r['slot'])) for r in data['novel']['roles'] if r['slot'] in ids]
        part['novel']=dict(data['novel'],roles=roles)
    return part


def groups(text,actors):
    headers=list(HEADER.finditer(text))
    if not headers or text[:headers[0].start()].strip():
        yield None,text[:headers[0].start()] if headers else text
    for i,m in enumerate(headers):
        tags=[n.strip() for n in re.split('[、，,]',m[1])]
        if any(not n or n not in actors for n in tags):raise ValueError(f'请核对出镜名单，{m[1]}。')
        stop=headers[i+1].start() if i+1<len(headers) else len(text)
        yield [actors.index(n) for n in tags],text[m.end():stop].strip()


def written_groups(script,actors):
    tags={name:i for i,name in enumerate(actors) if name}
    tags.update({'图1':0,'图2':1,'图片1':0,'图片2':1})
    pattern=re.compile('[@＠]('+'|'.join(map(re.escape,sorted(tags,key=len,reverse=True)))+')')
    lines=[];seen=set();previous=[];scene=''
    for line in script.splitlines():
        if not line.strip():continue
        if line.startswith(('场景：','场景:')):
            if lines:yield previous,chr(10).join(lines)
            scene=line;lines=[];seen=set();continue
        raw=line
        for left,right in reversed(list(spans(line))):raw=raw[:left]+raw[right:]
        found={tags[m[1]] for m in pattern.finditer(raw)}
        if len(found)>2:raise ValueError('一镜最多两位，请把第三人的动作写到下一行。')
        if len(seen|found)>2:
            yield previous,chr(10).join(lines)
            lines=[];seen=set()
        seen.update(found)
        if not lines and scene:lines.append(scene)
        lines.append(line)
        choice=sorted(seen) or [0,1]
        if len(previous)==len(choice)==2 and (choice[0]==previous[1] or choice[1]==previous[0]):choice.reverse()
        previous=choice
    if lines:yield previous,chr(10).join(lines)
    elif not previous:raise ValueError('写一行 @角色 和动作。用引号包住台词。')


def parse_scenes(data):
    from story_writer import parse
    actors=names(data);combined=[];entries=[];scene=''
    sections=groups(data['script'],actors) if HEADER.search(data['script']) else written_groups(data['script'],actors)
    for listed,script in sections:
        ids=listed or ([0,1] if actors[1] else [0])
        if data['direct']:raise ValueError('多场请切换到按场景重画首帧。')
        if not script.strip():raise ValueError('每个出镜名单下至少写一个镜头。')
        part=subset(data,ids)
        plan,rows,scene=parse(dict(part,script=script))
        offset=len(combined)
        for i,shot in enumerate(plan['shots']):
            shot['actors']=ids
            if i==0 and offset:shot['cut']=True
            if shot.get('ref'):shot['ref']+=offset
            combined.append(shot)
        entries.extend(rows)
    return check_plan(dict(plan,shots=combined)),entries,scene


def split_dialogue(text):
    result=[];pos=0
    for left,right in spans(text):
        result.append(text[pos:left]);pos=right
        words=text[left+1:right-1].strip()
        if not words:raise ValueError('台词不能为空。')
        if len(words)<=32 and len(words.splitlines())==1:
            result.append(text[left:right]);continue
        for line in words.splitlines():
            line=line.strip()
            while line:
                n=len(line)
                if n>32:
                    stops=list(re.finditer('[。！？；，、…,.!?;]',line[:32]))
                    n=stops[-1].end() if stops else 32
                result.append('“'+line[:n]+'”');line=line[n:].lstrip()
    return ''.join(result)+text[pos:]


def beats(text):
    # 引号内的人名可能只是称呼，不作为出镜依据。
    pos=0;start=0
    for left,right in spans(text):
        for end in re.finditer(r'[。！？；\n]+',text[pos:left]):
            stop=pos+end.end()
            if text[start:stop].strip():
                yield text[start:stop],0
                start=stop
        yield text[start:right],1
        start=pos=right
    for end in re.finditer(r'[。！？；\n]+|\Z',text[pos:]):
        stop=pos+end.end()
        if text[start:stop].strip():
            yield text[start:stop],0
            start=stop


def batches(data,story,limit=24):
    actors=names(data)
    default=[0,1] if actors[1] else [0]
    tags={n:{i} for i,n in enumerate(actors) if n}
    for role in data.get('novel',{}).get('roles',[]):
        for tag in [role['档案'],*role.get('别名',[])]:tags.setdefault(tag,set()).add(role['slot'])
    pattern=re.compile('|'.join(map(re.escape,sorted(tags,key=len,reverse=True))))
    previous=None
    def pair():
        if manual:return manual
        if len(actors)<=2 or not seen:return previous or default
        choice=sorted(seen)
        # 换人时让留在画面里的角色继续站在原来一侧。
        if previous and len(previous)==len(choice)==2 and (choice[0]==previous[1] or choice[1]==previous[0]):
            choice.reverse()
        return choice
    for manual,text in groups(story,actors):
        if not text.strip():raise ValueError('出镜名单后请写一段剧情。')
        lines=[];seen=set();size=quotes=0;first=True
        for beat,q in beats(split_dialogue(text)):
            found=set()
            if len(actors)>2 and not manual:
                action=beat[:next(spans(beat))[0]] if q else beat
                for match in pattern.finditer(action):
                    options=tags[match[0]]
                    if len(options)==1:found.update(options)
                if len(found)>2:raise ValueError('同一句出现三人以上，请拆成两句或在段前单独写一行【出镜：甲、乙】。')
            if len(beat)>18000:raise ValueError('单句超过 18000 字，请加标点分句。')
            if lines and (len(seen|found)>2 or quotes+q>limit or len(lines)>=24 or size+len(beat)>18000):
                ids=pair()
                yield ids,''.join(lines).strip(),bool(manual and first)
                previous=ids;lines=[];seen=set();size=quotes=0;first=False
            lines.append(beat);seen.update(found);size+=len(beat);quotes+=q
        if lines:
            ids=pair()
            yield ids,''.join(lines).strip(),bool(manual and first)
            previous=ids
