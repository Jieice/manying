"""写作台格式契约和隐藏窗口改编回归，测试素材完全隔离。"""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import test_desk
import desk
import director
import drafts
import materials
import novel_picker
import novel_source as source


def book(root):
    root=root/'练习册'
    for folder in ('正文卷','项目文件','.novel'):(root/folder).mkdir(parents=True)
    with closing(sqlite3.connect(root/'.novel/story.db')) as db:
        db.executescript('''PRAGMA user_version=1;
            CREATE TABLE versions(id INTEGER PRIMARY KEY,n INTEGER,body TEXT,facts TEXT);
            CREATE VIEW current AS SELECT * FROM versions WHERE id IN
                (SELECT max(id) FROM versions GROUP BY n);''')
    return root


def record(root,n,text,**facts):
    with closing(sqlite3.connect(root/'.novel/story.db')) as db, db:
        db.execute('INSERT INTO versions(n,body,facts) VALUES(?,?,?)',(n,text,json.dumps(facts)))
    path=root/'正文卷'/f'第{n}章.md'
    path.write_text(text,'utf-8')
    return path


class NovelSourceTest(unittest.TestCase):
    def setUp(self):
        self.root=book(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def test_revision_and_lines(self):
        record(self.root,1,'旧稿',人物={'小南':{'身份':'早期设定'}})
        record(self.root,1,'新稿',人物={'小南':{'年龄':19,'所在地':'车站','秘密':'隐藏'}},别名={'南南':'小南'})
        record(self.root,2,'她在码头。',故事线='支线',人物={'小南':{'年龄':27}},认知={'小南/停运':'已知'})
        p=record(self.root,3,'南南登车。',人物={'小南':{'所在地':'车厢'}})
        branch=record(self.root,4,'她看海。',故事线='支线')
        record(self.root,5,'后来',人物={'小南':{'年龄':33}})
        before={x:x.stat().st_mtime_ns for x in self.root.rglob('*')}
        scene=source.load_chapter(p,3)
        self.assertEqual(scene.people['小南'],dict(档案='小南',别名=['南南'],章前=dict(年龄=19,所在地='车站'),本章登记=dict(所在地='车厢')))
        self.assertEqual(source.load_chapter(branch,4).people['小南']['章前'],dict(年龄=27,已知=['停运']))
        self.assertEqual(before,{x:x.stat().st_mtime_ns for x in self.root.rglob('*')})
        record(self.root,1,'改前文',人物={'小南':{'年龄':18}})
        self.assertNotEqual(scene.source,source.load_chapter(p,3).source)
        p.write_text('库外修改','utf-8')
        with self.assertRaisesRegex(ValueError,'版本不同'):source.load_chapter(p,3)

    def test_old_book_and_conflicts(self):
        root=self.root
        (root/'.novel').rename(root/'留存')
        for i in (1,10,2):(root/'正文卷'/f'第{i}章.txt').write_text('旧书','utf-8')
        self.assertEqual(list(source.chapters(root)),[1,2,10])
        self.assertFalse(source.load_chapter(source.chapters(root)[2],2).people)
        self.assertFalse((root/'.novel').exists())
        (root/'正文卷/第2章重复.md').write_text('重复','utf-8')
        with self.assertRaisesRegex(ValueError,'重名'):source.chapters(root)

    def test_identity_and_time(self):
        a,b='李明（船长）','李明（医生）'
        earlier=[dict(人物={a:dict(年龄=26),b:dict(年龄=30)},别名={'阿明':a,'李医生':b}),
                 dict(别名={'阿明':b,'小明':'李明'},叙事='回忆',人物={a:dict(年龄=8)})]
        people=source.cast(earlier,{})
        self.assertEqual(people[b]['别名'],['李医生'])
        self.assertEqual(people[a]['章前']['年龄'],26)
        for mode in ('回忆','穿越'):
            self.assertEqual(source.cast(earlier,dict(叙事=mode))[a]['章前'],{})
        self.assertEqual(source.cast(earlier+[dict(叙事='穿越')],{})[b]['章前'],{})


class NovelJourney(unittest.TestCase):
    classic=False
    setUp=test_desk.DeskTest.setUp
    hit=test_desk.DeskTest.hit
    wait_for=test_desk.DeskTest.wait_for

    def test_text_only_preserves_previous_draft(self):
        root=book(self.base)
        (root/'.novel').rename(root/'备份')
        (root/'正文卷/第1章.md').write_text('第一段。'+chr(10)+'第二段。','utf8')
        self.enterContext(patch.object(novel_picker,'DEFAULT',root))
        self.app.home.editor.insert('1.0','原来的小说。')
        picker=self.app.novel_books();self.root.update()
        picker.body.tag_add('sel','2.0','2.end')
        self.hit('只导入文字',picker.win)
        self.assertEqual(self.app.home.source(),'第二段。')
        self.assertEqual(drafts.entries(desk.JOBS)[0][-1],'原来的小说。')
        self.assertFalse((root/'.novel').exists())

    def test_two_people_share_name(self):
        root=book(self.base)
        a,b='李明（医生）','李明（船长）'
        record(root,1,'李明向船长挥手。',人物={a:dict(年龄=32),b:dict(年龄=45)})
        self.enterContext(patch.object(novel_picker,'DEFAULT',root))
        self.enterContext(patch.object(materials,'STORE',self.base/'素材库'))
        picker=self.app.novel_books();self.root.update()
        for i,color in enumerate(('red','blue')):
            pic=Image.new('RGB',(200,300),color)
            card=materials.save_card(dict(name='造型'+str(i),detail='',tags='',kind='人物'),views={'正面':pic})
            picker.names[i].set('李明' if not i else b);picker.show(i,card)
        with self.assertRaisesRegex(ValueError,'完整姓名'):picker.snapshot()
        first=picker.cards[0];picker.names[0].set(a);picker.show(0,first)
        data=picker.snapshot()
        self.assertEqual(data['names'],['李明医生','李明船长'])
        info,_=director.prepare(data,picker.segment(),'',0)
        self.assertEqual([x['人物资料']['本章登记']['年龄'] for x in info['角色']],[32,45])
        self.assertNotEqual(data['paths'][0],data['paths'][1])
        picker.win.destroy()

    def test_import_direct_and_reopen(self):
        root=book(self.base)
        selected='阿澄说：“走吧。”'
        record(root,1,'开头。\n'+selected,人物={'阿澄':{'身份':'站务员','秘密':'禁用信息'}})
        record(root,2,'阿澄挥手。')
        self.enterContext(patch.object(materials,'STORE',self.base/'素材库'))
        self.enterContext(patch.object(materials,'STILLS',self.base/'空'))
        self.enterContext(patch.object(novel_picker,'DEFAULT',root.parent))
        face=Image.new('RGB',(400,500),'blue')
        card=materials.save_card(dict(name='蓝鲸·雨衣',detail='蓝色雨衣',tags='',kind='人物'),views={'正面':face,'背面':face})
        pickers=[]
        picker=novel_picker.NovelPicker
        def show(*args):
            pickers.append(picker(*args));return pickers[-1]
        self.enterContext(patch.object(novel_picker,'NovelPicker',side_effect=show))
        menu=next(w for w in test_desk.widgets(self.app.home.frame) if isinstance(w,desk.tk.Menu)
                  and w.entrycget(0,'label')=='从小说工作台导入')
        menu.invoke(0)
        p=pickers[-1]
        p.body.tag_add('sel','2.0','2.end');p.details[0][0].current(0)
        self.hit('选人物图',p.win);self.hit('使用人物',p.win)
        self.assertEqual(p.segment(),selected)
        self.hit('交给导演编排',p.win)
        self.assertFalse(p.win.winfo_exists(),p.status['text'] if p.win.winfo_exists() else '')
        self.assertEqual(drafts.entries(desk.JOBS)[0][-1],selected)
        received=[]
        def offline(data,info,quotes,count,note):
            received.append(info)
            raw=dict(scene='车站',shots=[dict(camera='中景平视',frame='@图1 面向镜头',action='@图1 抬手',why='告别',line=1,speaker=1),
                                        dict(camera='远景平视',frame='@图1 背对镜头',action='@图1 转身离开',why='离开')])
            return director.compile_script(json.dumps(raw),data,quotes,count)
        self.enterContext(patch.object(director,'infer',side_effect=offline))
        self.hit('开始编排')
        self.wait_for(lambda:any(str(w['state'])=='normal' for w in test_desk.widgets(self.root) if isinstance(w,desk.tk.Button) and w['text']=='采用并创建分镜'))
        self.assertEqual(received[0]['故事'],selected)
        self.assertNotIn('禁用信息',str(received))
        self.assertNotIn('蓝鲸',str(received))
        self.hit('采用并创建分镜')
        job=self.app.job
        old=(job/'分镜.json').read_bytes()
        plan=desk.read(job/'分镜.json')
        self.assertTrue(plan['shots'][1]['chain'])
        self.assertEqual(plan['shots'][0]['line'],'走吧。')
        self.assertNotIn('站务员',str(plan))
        self.assertTrue((job/'日常参考/A背面.png').is_file())
        record(root,1,'改稿',人物={'阿澄':{'身份':'站务员'}})
        p=self.app.novel_books();self.root.update()
        self.assertIn('更新',p.status['text'])
        p.query.set('第2章');p.names[0].set('阿澄')
        self.assertEqual(p.cards[0]['id'],card['id'])
        record(root,2,'再次修改')
        self.hit('交给导演编排',p.win)
        self.assertIn('刷新',p.status['text'])
        p.query.set('第1章');self.hit('打开已有分镜',p.win)
        self.assertEqual(job,self.app.job)
        self.assertEqual(old,(job/'分镜.json').read_bytes())

    def test_long_chapter(self):
        import contextlib
        import render
        import edit
        import story_writer
        root=book(self.base)
        story=''.join(f'阿澄对小雨说：“第{i}句。”' for i in range(1,26))+'阿舟对小雨说：“我来了。”'
        record(root,1,story)
        self.enterContext(patch.object(novel_picker,'DEFAULT',root))
        self.enterContext(patch.object(materials,'STORE',self.base/'素材库'))
        self.enterContext(patch.object(materials,'STILLS',self.base/'空'))
        p=self.app.novel_books();self.root.update()
        self.hit('＋ 添加人物',p.win)
        for i,(name,color) in enumerate(zip(('阿澄','小雨','阿舟'),('red','blue','green'))):
            face=Image.new('RGB',(240,360),color)
            card=materials.save_card(dict(name=name,detail='',tags='',kind='人物'),views={'正面':face,'背面':face})
            p.names[i].set(name);p.show(i,card)
        self.hit('交给导演编排',p.win)
        seen=[]
        def reply(url,body):
            info=json.loads(body['messages'][1]['content']);seen.append(info)
            who=1
            shots=[dict(camera='中景平视',frame=f'@图{who} 面向镜头',action=f'@图{who} 抬手',why='示意',line=i+1,speaker=who,
                        motion_en='The camera holds. | The character on the left raises a hand. | The hand stays up.') for i in range(len(info['台词']))]
            return dict(choices=[dict(message=dict(content=json.dumps(dict(scene='月台',shots=shots))))])
        self.enterContext(patch.object(director,'session',return_value=contextlib.nullcontext(('local','test'))))
        self.enterContext(patch.object(director,'request_shots',side_effect=reply))
        self.hit('预览分场');self.hit('开始编排')
        self.wait_for(lambda:any(str(w['state'])=='normal' for w in test_desk.widgets(self.root) if isinstance(w,desk.tk.Button) and w['text']=='采用并创建分镜'))
        self.hit('采用并创建分镜')
        job=self.app.job;plan=desk.read(job/'分镜.json');shots=plan['shots']
        self.assertEqual(len(shots),26)
        self.assertEqual(shots[24]['ref'],24);self.assertTrue(shots[24]['chain'])
        self.assertIn('上镜结束',seen[1]);self.assertTrue(shots[25]['cut'])
        self.assertEqual(shots[-1]['role_names'],['阿舟','小雨'])
        self.assertEqual(shots[-1]['talker'],'A')
        self.assertIn('上镜结束',seen[2]);self.assertNotIn('第25句',seen[2]['上镜结束'])
        self.assertEqual(shots[-1]['line'],'我来了。')
        self.assertTrue(all(s.get('motion_en') for s in shots))
        w=story_writer.Writer(self.app);self.root.update()
        self.assertEqual(story_writer.parse(w.data())[0],plan);w.close()
        work=self.base/'fake';(work/'input').mkdir(parents=True)
        def submit(instance,g,output,record,note):
            primary=work/'input'/g['4']['inputs']['image']
            other=work/'input'/g['10']['inputs']['image']
            if record.name.startswith('26'):
                self.assertEqual(primary.read_bytes(),(job/'日常参考/C2正面.png').read_bytes())
                self.assertEqual(other.read_bytes(),(job/'日常参考/B正面.png').read_bytes())
            return primary
        with patch.object(render,'engine',return_value=contextlib.nullcontext(('local',work,None))),patch.object(render,'submit',side_effect=submit):
            render.render(job,'首帧',lambda _:None)
        for shot in shots:shot['frames']=12
        desk.save(job/'分镜.json',plan)
        (job/'视频').mkdir()
        clip=test_desk.make_clip(self.base/'短片.mp4',640,352,12)
        for n in range(1,27):(job/'视频'/f'{n:02}.mp4').write_bytes(clip.read_bytes())
        edit.assemble(job,note=lambda _:None)
        timeline=desk.read(job/'成片时间线.json')
        self.assertEqual(timeline[-1]['start_frame'],300)
        self.assertIn('我来了。',(job/'字幕.srt').read_text('utf8'))
        self.assertTrue((job/'成片.mp4').is_file())

    def test_daily_cast(self):
        import story_writer
        self.enterContext(patch.object(materials,'STORE',self.base/'素材库'))
        self.enterContext(patch.object(materials,'STILLS',self.base/'空'))
        face=Image.new('RGB',(320,360),'blue')
        materials.save_card(dict(name='阿舟',detail='',tags='',kind='人物'),views={'正面':face})
        w=story_writer.Writer(self.app)
        for i,name in enumerate(['阿澄','小雨']):
            path=self.base/(name+'.png');face.save(path);w.choose(i,path)
        self.hit('＋ 添加人物',w.win);self.hit('添加人物',w.win);self.hit('使用人物',w.win);self.hit('完成',w.win)
        w.text.insert('1.0','@阿澄 向 @小雨 挥手。\n@小雨 点头。\n@阿舟 走向 @小雨 。\n@小雨 说：“走吧。”')
        w.refresh();self.hit('创建分镜',w.win)
        shots=desk.read(self.app.job/'分镜.json')['shots']
        self.assertEqual([s['actors'] for s in shots],[[0,1],[0,1],[2,1],[2,1]])
        self.assertTrue(shots[1]['chain']);self.assertTrue(shots[2]['cut']);self.assertEqual(shots[3]['ref'],3)
        self.assertEqual(shots[3]['talker'],'B')

    def test_long_line_and_manual_cut(self):
        from scenes import batches
        from direction import spans
        data=dict(names=['小南','小北'],extras=[dict(name='阿舟')])
        words='她站在车站门口，手里紧紧攥着那张车票，列车马上就要开了，几分钟后你就能见到她。'
        story='【出镜：小南、小北】\n小南说：“'+words+'”\n【出镜：阿舟】\n阿舟点头。'
        parts=list(batches(data,story,1))
        self.assertEqual([x[0] for x in parts],[[0,1],[0,1],[2]])
        self.assertEqual([x[2] for x in parts],[True,False,True])
        self.assertEqual(''.join(s[a+1:b-1] for _,s,_ in parts for a,b in spans(s)),words)

    def test_resume_after_director_failure(self):
        import contextlib
        import story_writer
        w=story_writer.Writer(self.app)
        face=self.base/'阿澄.png';Image.new('RGB',(240,320),'blue').save(face);w.choose(0,face)
        w.director=dict(story='阿澄说：“你好。”阿澄说：“再见。”',brief='',count=1)
        attempts=[]
        def reply(url,body):
            attempts.append(json.loads(body['messages'][1]['content'])['故事'])
            if len(attempts)==2:raise RuntimeError('模拟中断')
            raw=dict(scene='站台',shots=[dict(camera='中景',action='@图1 挥手',frame='@图1 面向镜头',speaker=1,line=1,why='道别',
                                           motion_en='The camera holds. | The character waves. | The arm drops.')])
            return dict(choices=[dict(message=dict(content=json.dumps(raw)))])
        self.enterContext(patch.object(director,'session',side_effect=lambda _:contextlib.nullcontext(('local','test'))))
        self.enterContext(patch.object(director,'request_shots',side_effect=reply))
        d=director.Director(w);self.hit('开始编排',d.win);self.wait_for(lambda:not d.busy)
        self.assertIn('模拟中断',d.status.get());self.hit('返回',d.win);w.close()
        draft=drafts.Draft.open(drafts.entries(desk.JOBS)[0][1])
        self.assertEqual(len(draft.data['director_draft']['completed']),1)
        w=story_writer.Writer(self.app,draft=draft);d=director.Director(w)
        self.hit('开始编排',d.win);self.wait_for(lambda:not d.busy)
        self.assertEqual(len(attempts),3);self.assertEqual(attempts[1],attempts[2])
        self.hit('采用并创建分镜',d.win)
        shots=desk.read(self.app.job/'分镜.json')['shots']
        self.assertEqual([s['line'] for s in shots],['你好。','再见。'])
        self.assertEqual([s.get('motion_en') for s in shots],['The camera holds. | The character waves. | The arm drops.']*2)
        self.assertTrue(shots[1]['chain'])
