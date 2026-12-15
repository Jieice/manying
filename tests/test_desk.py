"""Windows 桌面离线回归。使用临时作品、合成图片和隐藏窗口，不启动推理。"""
import os
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import messagebox, ttk
from unittest.mock import patch

import numpy as np
from PIL import Image

import desk
import drafts
import config
import edit
import jianying
import render
import resample
import story_writer
import studio


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


def make_clip(target, width, height, frames):
    edit.run([edit.FF, '-v', 'error', '-f', 'lavfi', '-i', f'color=s={width}x{height}:r=24',
              '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', str(frames/24),
              '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', target], target.parent)
    return target


class DeskTest(unittest.TestCase):
    classic = True

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix='漫影 回归 '))
        self.base = Path(tmp)
        self.enterContext(patch.dict(os.environ))
        for key in config.ENV.values():
            os.environ.pop(key, None)
        for module in (desk, studio, story_writer):
            self.enterContext(patch.object(module, 'JOBS', self.base / '作品'))
        self.enterContext(patch.object(studio, 'ROOT', self.base))
        self.enterContext(patch.object(studio, 'COMFY', self.base / 'empty'))
        self.enterContext(patch.object(config, 'ROOT', self.base))
        self.enterContext(patch.object(config, 'LOCAL', self.base / 'manying.local.json'))
        self.enterContext(patch.object(config, 'ACTIVE', config.paths({})))
        self.enterContext(patch.object(render, 'engine', side_effect=AssertionError('不应启动推理')))
        self.errors = []
        self.enterContext(patch.object(messagebox, 'showerror', side_effect=lambda *a, **k: self.errors.append(a)))
        self.enterContext(patch.object(messagebox, 'askokcancel', return_value=True))
        self.enterContext(patch.object(messagebox, 'showinfo'))
        init = tk.Toplevel.__init__
        def hidden(win, *a, **kw):
            init(win, *a, **kw)
            win.withdraw()
        self.enterContext(patch.object(tk.Toplevel, '__init__', hidden))
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.app = desk.Desk(self.root,classic=self.classic)
        self.root.update()

    def hit(self, label, parent=None):
        button = next(w for w in widgets(parent or self.root) if isinstance(w, (tk.Button, ttk.Button)) and w['text'] == label)
        self.assertNotEqual(str(button['state']), 'disabled')
        button.invoke()
        self.root.update()
        self.assertFalse(self.errors)

    def wait_for(self, done):
        end = time.monotonic() + 30
        while not done():
            self.root.update()
            self.assertFalse(self.errors)
            self.assertLess(time.monotonic(), end)
            time.sleep(.02)

    def test_simple_start(self):
        app=self.app
        self.assertTrue(app.home.visible())
        self.hit('把小说做成视频')
        self.assertEqual(app.home.page,'novel')
        app.home.editor.insert('1.0','雨越下越大。')
        self.root.update()
        self.hit('回到首页')
        self.hit('继续写刚才的小说')
        self.assertEqual(app.home.editor.get('1.0','end-1c'),'雨越下越大。')
        with patch.object(app,'start') as start:
            self.hit('帮我安排镜头')
            start.assert_called_once_with('plan')
        self.hit('专业模式')
        self.assertFalse(app.home.visible())
        self.assertEqual(app.text.get('1.0','end-1c'),'雨越下越大。')
        self.hit('简易模式')
        self.assertEqual(app.home.page,'novel')
        app.home.editor.insert('end','尚未保存')
        with patch.object(drafts.Draft,'write',side_effect=OSError('磁盘已满')), patch.object(messagebox,'askyesno',return_value=False) as confirm:
            app.close()
            self.hit('另写一篇',app.home.frame)
            self.assertEqual(confirm.call_count,2)
            self.assertEqual(app.home.source(),'雨越下越大。尚未保存')

    def test_novel_drafts(self):
        home=self.app.home
        self.hit('把小说做成视频',home.frame)
        home.editor.insert('1.0','第一篇，下雨。')
        self.wait_for(lambda:self.app.draft_status.get()=='草稿已保存')
        self.hit('另写一篇',home.frame)
        home.editor.insert('1.0','第二篇，天晴。')
        self.hit('回到首页',home.frame)
        self.assertEqual(len(drafts.entries(desk.JOBS)),2)
        self.hit('草稿箱',home.frame)
        self.hit('继续写',home.frame)
        self.assertEqual(home.editor.get('1.0','end-1c'),'第二篇，天晴。')
        other=drafts.Draft.open(self.app.autosave.draft.path)
        home.editor.insert('end','出门。')
        self.hit('草稿箱',home.frame)
        other.write(dict(other.data,script='第二篇的另一版'))
        self.assertEqual(len(drafts.entries(desk.JOBS)),3)
        self.assertNotEqual(other.path,self.app.autosave.draft.path)
        with patch.object(messagebox,'askyesno',return_value=True):self.hit('归档',home.frame)
        self.assertEqual(len(drafts.entries(desk.JOBS)),2)
        self.assertTrue(other.path.is_file())
        self.hit('已归档',home.frame)
        self.hit('恢复并继续写',home.frame)
        self.assertIn('出门。',home.editor.get('1.0','end-1c'))
        self.assertEqual(len(drafts.entries(desk.JOBS)),3)

    def test_story_drafts(self):
        home=self.app.home
        writer=story_writer.Writer
        writers=[]
        def open_writer(*args,**kwargs):
            w=writer(*args,**kwargs);writers.append(w);return w
        self.enterContext(patch.object(story_writer,'Writer',side_effect=open_writer))
        self.hit('写个小故事',home.frame)
        w=writers[-1]
        path=self.base/'阿澄.png'
        Image.new('RGB',(960,544),'blue').save(path)
        w.choose(0,path);w.views[0]={'背面':str(path)}
        w.scene.set('车站');w.title.set('下雨天')
        w.bind_material('道具',dict(name='雨伞',text='红伞',path=str(path)))
        w.text.insert('1.0','@阿澄 说：“走吧。”\n')
        self.wait_for(lambda:w.draft_status.get()=='草稿已保存')
        self.hit('导演编排',w.win)
        director=next(x for x in widgets(w.win) if isinstance(x,tk.Toplevel))
        boxes=[x for x in widgets(director) if isinstance(x,tk.Text) and x['state']=='normal']
        boxes[-1].insert('end','缓慢推近')
        self.hit('返回',director)
        w.text.insert('end','@阿澄 转身。')
        w.close();self.root.update()
        self.hit('草稿箱',home.frame);self.hit('继续写',home.frame)
        w=writers[-1]
        self.assertEqual(w.director_draft['brief'],'缓慢推近')
        self.assertEqual(w.data()['script'],'@阿澄 说：“走吧。”\n@阿澄 转身。')
        self.assertEqual(w.views[0]['背面'],str(path))
        self.assertEqual(w.materials['道具']['name'],'雨伞')
        self.assertEqual(w.scene.get(),'车站')
        path.rename(self.base/'移动图片.png')
        w.close();self.hit('继续写',home.frame)
        self.assertFalse(writers[-1].paths[0])
        writers[-1].close()
        (self.base/'移动图片.png').rename(path)
        self.hit('继续写',home.frame)
        w=writers[-1]
        self.assertEqual(w.paths[0],str(path))
        self.hit('创建分镜',w.win)
        self.assertEqual(drafts.entries(desk.JOBS),[])
        original=self.app.job/'剧情草稿.json'
        before=original.read_bytes()
        self.hit('修改剧情',home.frame)
        w=writers[-1];w.text.insert('end','\n@阿澄 微笑。');w.close()
        self.assertEqual(original.read_bytes(),before)
        self.assertEqual(len(drafts.entries(desk.JOBS)),1)
        path.rename(self.base/'已移走.png')
        self.hit('草稿箱',home.frame);self.hit('继续写',home.frame)
        self.assertTrue(writers[-1].paths[0])
        self.assertIn('微笑',writers[-1].data()['script'])
        writers[-1].close()

    def test_story_shortcuts(self):
        home=self.app.home
        self.wait_for(lambda: home.timer is None)
        self.hit('跟着示例试一次',home.frame)
        window=next(w for w in widgets(self.root) if isinstance(w,tk.Toplevel))
        box=next(w for w in widgets(window) if isinstance(w,tk.Text) and w['state']=='normal')
        self.assertIn('@图1',box.get('1.0','end'))
        box.delete('1.0','end')
        path=self.base/'阿澄.png'
        Image.new('RGB',(960,544),'blue').save(path)
        with patch.object(story_writer.filedialog,'askopenfilename',return_value=str(path)):
            self.hit('选图',window)
        self.hit('@阿澄',window)
        box.insert('insert','转头说')
        self.hit('加台词',window)
        box.insert('insert','雨停了。')
        self.hit('下一镜',window)
        self.hit('@阿澄',window)
        box.insert('insert','走吧。')
        box.tag_add('sel','insert-3c','insert')
        self.hit('加台词',window)
        self.assertEqual(box.get('1.0','end-1c'),'@阿澄 转头说：“雨停了。”\n@阿澄 说：“走吧。”')
        self.wait_for(lambda: any(isinstance(w,tk.Button) and w['text']=='创建分镜' and w['state']=='normal' for w in widgets(window)))
        self.hit('创建分镜',window)
        shots=desk.read(self.app.job/'分镜.json')['shots']
        self.assertEqual([s['line'] for s in shots],['雨停了。','走吧。'])
        self.assertTrue(shots[1]['chain'])
        self.hit('回到首页',home.frame)
        self.hit('全部作品',home.frame)
        self.wait_for(lambda:home.timer is None)
        query=next(w for w in widgets(home.frame) if isinstance(w,tk.Entry))
        query.insert(0,'查无此片')
        self.assertTrue(any(isinstance(w,tk.Button) and w['text']=='没有找到作品' for w in widgets(home.frame)))
        query.delete(0,'end');query.insert(0,'我的短片')
        self.hit('打开作品',home.frame)
        self.assertEqual(home.page,'project')

    def test_novel_stop_and_recover(self):
        home=self.app.home
        self.hit('把小说做成视频',home.frame)
        novel=self.base/'短篇.txt'
        novel.write_text('站台上只剩下最后一班车。','utf8')
        with patch.object(desk.filedialog,'askopenfilename',return_value=str(novel)):
            self.hit('打开小说文件',home.frame)
        def pending(job,mode,count,note,*args):
            note.live(('采样 2/4 步',(2,4)))
            if desk.STOP.wait(5):raise InterruptedError('已停止')
        self.addCleanup(desk.STOP.clear)
        with patch.object(desk,'work',side_effect=pending):
            self.hit('帮我安排镜头',home.frame)
            self.wait_for(lambda:str(home.bar['mode'])=='determinate')
            self.assertEqual((home.bar['value'],home.bar['maximum']),(2,4))
            self.hit('停止制作',home.frame)
            self.wait_for(lambda:not self.app.busy)
        self.assertEqual(home.page,'project')
        job=self.app.job
        self.assertEqual((job/'原文.txt').read_text('utf8'),novel.read_text('utf8'))
        with patch.object(desk,'work',side_effect=lambda *_:desk.save(job/'分镜.json','{')), patch.object(messagebox,'showerror') as error:
            self.hit('帮我安排镜头',home.frame)
            self.wait_for(lambda:not self.app.busy)
            error.assert_called_once()
        self.assertEqual(home.page,'home')
        self.assertTrue((job/'原文.txt').exists())

    def test_first_run(self):
        os.environ['MANYING_PROJECTS'] = str(self.base / '只读覆盖')
        self.app.begin_setup()
        self.hit('暂不设置')
        self.assertEqual(set(config.load_local()[1].values()), {''})
        self.app.begin_setup()
        self.assertFalse(any(isinstance(w, tk.Toplevel) for w in widgets(self.root)))
        win = self.app.settings()
        self.assertTrue(win.fields['mystudio_projects'].instate(['readonly']))
        models = self.base / '模型 文件'
        models.mkdir()
        win.fields['models'].insert(0, str(models))
        self.wait_for(lambda: not win.scanning)
        report = win.report.get('1.0', 'end')
        for item in ('main.py', 'moss-turbo.api.json', '角色外配'):
            self.assertIn(item, report)
        self.hit('保存到本机')
        self.assertIn('重开生效', self.app.setup_button['text'])
        raw, data, error = config.load_local()
        self.assertFalse(error)
        self.assertNotIn('只读覆盖', raw.decode())
        self.assertNotEqual(config.ACTIVE['models'], models)
        self.assertEqual(config.paths(data)['models'], models)
        config.LOCAL.write_bytes(b'{')
        with self.assertRaises(ValueError):
            config.write_local({}, raw)
        bad = self.app.settings()
        self.assertTrue(bad.save_button.instate(['disabled']))
        bad.save()
        self.assertEqual(config.LOCAL.read_bytes(), b'{')
        bad.win.destroy()

    def test_shot_cards(self):
        home=self.app.home
        job=studio.project('分页')
        shots=[dict(frame='海边',action=f'动作{i}',voice='无台词',line='') for i in range(1,6)]
        desk.save(job/'分镜.json',dict(title='试镜',shots=shots))
        (job/'首帧').mkdir()
        Image.new('RGB',(640,352),'green').save(job/'首帧/04.png')
        self.app.load_job(job)
        self.hit('下一页',home.frame)
        self.hit('第 4 镜',home.frame)
        win=next(w for w in widgets(self.root) if isinstance(w,tk.Toplevel))
        self.assertTrue(any(isinstance(w,ttk.Label) and w['text']=='第 4 镜，共 5 镜' for w in widgets(win)))
        box=next(w for w in widgets(win) if isinstance(w,tk.Text) and w.get('1.0','end-1c')=='动作4')
        box.insert('end','转身')
        self.hit('保存全部修改',win)
        actual=desk.read(job/'分镜.json')['shots']
        self.assertEqual(actual[3]['action'],'动作4转身')
        self.assertEqual(actual[:3]+actual[4:],shots[:3]+shots[4:])
        self.assertEqual(home.sheet,1)
        self.hit('上一页',home.frame)
        self.assertEqual(home.sheet,0)

    def test_chain_and_restore(self):
        job = studio.project('两镜测试')
        file = job / '分镜.json'
        first = dict(frame='站在门口', action='低头', voice='无台词', line='', in_frame=5, frames=48)
        second = dict(first, action='转身', still_mode='compose', chain=True, ref=1, view_A='背面', profile=True)
        desk.save(file, dict(story_input=True, title='接拍', shots=[first, second]))
        self.app.load_job(job)
        self.hit('编辑分镜')
        rail = next(w for w in widgets(self.root) if isinstance(w, tk.Listbox))
        rail.selection_clear(0, 'end')
        rail.selection_set(1)
        rail.winfo_id()  # 隐藏窗口要先创建原生句柄，Tk 才会投递合成选择事件。
        rail.event_generate('<<ListboxSelect>>')
        self.root.update()
        labels = ' '.join(w['text'] for w in widgets(rail.winfo_toplevel()) if isinstance(w, ttk.Label))
        for text in ('第 52 帧', '甲 背面', '补侧面'):
            self.assertIn(text, labels)
        redo = next(w for w in widgets(self.root) if isinstance(w, ttk.Checkbutton) and '重新生成' in w['text'])
        redo.invoke()
        self.hit('保存全部修改')
        self.assertEqual(desk.read(file)['shots'][1]['seed'], 21210)
        self.hit('编辑分镜')
        with patch.object(messagebox, 'askyesno', return_value=True):
            self.hit('恢复上次分镜')
        self.assertEqual(desk.read(file)['shots'], [first, second])
        self.assertIn('seed', desk.read(job / '上次分镜.json')['shots'][1])

    def test_screening(self):
        job = studio.project('三镜看片')
        shot = dict(frame='海边', line='', action='回头', voice='无台词', in_frame=2, frames=36)
        plan = dict(title='</title><script>bad()</script>', shots=[shot, dict(shot, frames=48)])
        desk.save(job/'分镜.json', plan)
        self.app.load_job(job)
        html = job/'看片.html'
        def screen():
            with patch.object(os, 'startfile') as opened:
                self.hit('分镜看片页')
                opened.assert_called_once_with(str(html))
            return html.read_text('utf-8')
        page = screen()
        self.assertNotIn('<script>bad()', page)
        self.assertIn('data-start="36"', page)
        self.assertIn('00:01.12', page)
        self.assertNotIn('<option ', page)
        cuts = [dict(shot='01', start_frame=0, source_frame=2, frames=36),
                dict(shot='02', start_frame=36, source_frame=2, frames=48)]
        for name in ('预演', '成片'):
            desk.save(job/(name+'时间线.json'), cuts)
            (job/(name+'.mp4')).write_bytes(b'video')
        self.assertEqual(screen().count('<option '), 2)
        cuts[1]['source_frame'] = 3
        desk.save(job/'成片时间线.json', cuts)
        (job/'成片.mp4').touch()
        page = screen()
        self.assertEqual(page.count('<option '), 1)
        self.assertIn('href="成片.mp4"', page)
        self.assertIn('缺少匹配的时间线', page)
        desk.save(job/'预演时间线.json', 'broken')
        self.assertNotIn('<option ', screen())

    def test_first_full_hd_chain(self):
        if not all(shutil.which(tool) for tool in (edit.FF, edit.PROBE)):
            self.skipTest('连拍合成需要 FFmpeg 与 ffprobe')
        self.enterContext(patch.object(resample, 'JOBS', studio.JOBS))
        job = studio.project('两镜接拍')
        first = dict(frame='雨巷', action='回头', voice='无台词', line='', in_frame=3, frames=24)
        second = dict(first, action='招手', still_mode='compose', chain=True, ref=1)
        desk.save(job/'分镜.json', dict(story_input=True, shots=[first, second]))
        for i, color in enumerate(('red', 'blue'), 1):
            Image.new('RGB', (960, 544), color).save(job/'指定首帧'/f'{i:02}.png')
        render.render(job, '首帧', lambda msg: None)
        self.app.load_job(job)
        self.hit('更多工具与样片 ▾')
        work = self.base/'engine'
        (work/'input').mkdir(parents=True)
        calls = []

        def submit(instance, graph, output, record, note):
            # 只替代模型推理，实际执行剪点提取、素材校验和音画合成。
            cfg = graph['16']['inputs']
            width, height = cfg['width'], cfg['height']
            stem = record.name[:2]
            calls.append((width, stem))
            if stem == '02':
                start = work/'input'/graph['9']['inputs']['image']
                self.assertEqual(cfg['last_frame'], ['80', 0])
                self.assertEqual(graph['80']['inputs']['image'], '02.png')
                with Image.open(start) as image:
                    self.assertEqual(image.size, (width, height))
            self.assertEqual(graph['8']['inputs']['steps'], 4)
            return make_clip(work/f'{width}_{stem}.mp4', width, height, cfg['length'])

        with patch.object(resample, 'engine') as engine, patch.object(resample, 'submit', submit):
            engine.return_value.__enter__.return_value = ('', work, None)
            def make(mode):
                self.hit(mode)
                self.wait_for(lambda: not self.app.busy)
                self.assertEqual(self.app.tracker.result, '完成', self.app.log.get('1.0', 'end'))
                self.assertTrue((job/'高分采样'/mode/'成片.mp4').is_file())
            make(resample.NATIVE_HD)
            with self.assertRaisesRegex(ValueError, '按顺序试拍'):
                resample.produce(job, resample.FULL_HD, lambda msg: None, only=2)
            # 前镜已经可用时，后镜的过期输入也必须在启动二采前被拦下。
            native = job/'高分采样'/resample.NATIVE_HD/'视频/02.json'
            original = native.read_bytes()
            desk.save(native, {})
            with self.assertRaisesRegex(ValueError, '第 02 镜原生768p'):
                resample.produce(job, resample.FULL_HD, lambda msg: None)
            native.write_bytes(original)
            self.assertEqual(engine.call_count, 1)
            make(resample.FULL_HD)
            dest = job/'高分采样'/resample.FULL_HD
            with patch.object(desk.simpledialog, 'askinteger', return_value=2):
                self.hit('试一镜')
                self.wait_for(lambda: not self.app.busy)
                self.assertTrue((dest/'试镜/02.mp4').is_file())
            # 模拟中断后仅第一镜可复用，续做不得重复提交第一镜。
            (dest/'视频/02.json').unlink()
            (work/'1920_02.mp4').unlink()
            make(resample.FULL_HD)
            desk.save(dest/'视频/01.json', {})
            with self.assertRaisesRegex(ValueError, '按顺序试拍'):
                resample.produce(job, resample.FULL_HD, lambda msg: None, only=2)
            self.assertEqual(engine.call_count, 3)
        self.assertEqual(calls, [(1344, '01'), (1344, '02'), (1920, '01'), (1920, '02'), (1920, '02')])

    def test_dialogue_roles(self):
        data = dict(names=['阿澄', '小橘'], paths=['A', 'B'], descs=['', ''], direct=False,
                    title='雨巷', look='经典二维', scene='', motion=False)
        for line, talker in [
            ('@小橘 把伞递给 @阿澄 说：“拿好。”', 'B'),
            ('@阿澄 指着 @小橘 说：“看你。”', 'A'),
            ('@阿澄 把信交给 @小橘，轻声问：“行吗？”', 'A'),
            ('@小橘 递给 @阿澄 一把雨伞，说：“拿好。”', 'B'),
            ('@阿澄 点头，@小橘 回答：“好。”', 'B'),
            ('@小橘 把伞递给 @阿澄，@阿澄 回答：“谢谢。”', 'A'),
            ('【说话人：阿澄】@小橘 把伞递给 @阿澄。“谢谢。”', 'A'),
            ('“知道了。”@小橘 说。', 'B'),
        ]:
            with self.subTest(line=line):
                shot = story_writer.parse(dict(data, script=line))[0]['shots'][0]
                self.assertEqual(shot['talker'], talker)
        for join in ['然后', '接着，', '随后', '紧接着', '，然后，']:
            with self.subTest(join=join):
                script = f'@小橘 说：“然后呢？”{join} @阿澄 回头说：‘走吧。’'
                first, second = story_writer.parse(dict(data, script=script))[0]['shots']
                self.assertEqual(first['action'], '右侧角色自然地开口。')
                self.assertEqual(first['line'], '然后呢？')
                self.assertEqual((second['talker'], second['ref']), ('A', 1))
        script = '@小橘 对 @阿澄 轻声说：“等等。”说完转过身，然后 @阿澄 回答：“好。”'
        first, second = story_writer.parse(dict(data, script=script))[0]['shots']
        self.assertEqual(first['action'], '右侧角色面向左侧角色，右侧角色轻声开口。说完转过身。')
        self.assertEqual(second['line'], '好。')
        script = '@阿澄 背对镜头，@小橘 拍了拍 @阿澄 的肩膀，轻声说：“走吧。”然后 @阿澄 回头，轻声说：‘好。’'
        plan = story_writer.parse(dict(data, script=script))[0]
        for i, (label, side) in enumerate([('右侧角色', 'right'), ('左侧角色', 'left')], 1):
            shot = plan['shots'][i-1]
            self.assertIn(label+'轻声开口。', shot['action'])
            cfg = render.video(shot, i, 'start.png')['16']['inputs']
            self.assertIn('Only the subject on the '+side, cfg['prompt'])
            self.assertEqual(cfg['prompt'].count(shot['line']), 1)
            self.assertNotIn('然后', cfg['prompt'])
            self.assertEqual('last_frame' in cfg, i == 2)

    def test_switch_speaker(self):
        job = studio.project('切换说话人')
        data = dict(names=['阿澄', '小橘'], paths=['A', 'B'], descs=['', ''], direct=False,
                    title='雨巷', look='经典二维', scene='', motion=False,
                    script='@小橘 拍了拍 @阿澄 的肩膀，轻声说：“走吧。”然后 @阿澄 说：“好。”')
        plan = story_writer.parse(data)[0]
        desk.save(job/'分镜.json', plan)
        self.app.load_job(job)
        self.hit('编辑分镜')
        def selector():
            return next(w for w in widgets(self.root) if isinstance(w, ttk.Combobox)
                        and '阿澄说话' in w['values'])
        self.assertEqual(selector().get(), '小橘说话')
        selector().current(0)
        self.hit('下一镜')
        selector().current(1)
        self.hit('保存全部修改')
        saved = desk.read(job/'分镜.json')
        first, second = saved['shots']
        self.assertEqual([first['talker'], second['talker']], ['A', 'B'])
        self.assertIn('右侧角色 拍了拍 左侧角色 的肩膀', first['action'])
        for key in ('action', 'frame'):
            self.assertIn('左侧角色轻声开口。', first[key])
            self.assertIn('右侧角色自然地开口。', second[key])
        self.assertNotIn('右侧角色轻声开口', render.video(first, 1, 'ref.png')['16']['inputs']['prompt'])
        self.hit('编辑分镜')
        self.assertEqual(selector().get(), '阿澄说话')
        self.hit('下一镜')
        self.assertEqual(selector().get(), '小橘说话')
        self.hit('保存全部修改')
        self.assertEqual(desk.read(job/'分镜.json'), saved)

    def test_caption_window(self):
        job = self.base
        shot = dict(voice='对白', role_names=['甲', '乙'])
        pcm = np.full((158, edit.RATE//24, 2), .01, dtype=np.float32)
        pcm[:, ::2] *= -1
        pcm[12:29] *= 20
        pcm[50:66] *= 20
        with patch.object(edit, 'samples', return_value=pcm.reshape(-1, 2)):
            def times(s, frames=158, first=0):
                return edit.sound(job, s, '01', False, frames, first)[1:]
            self.assertEqual(times(shot), (9/24, 70/24))
            self.assertEqual(times(shot, 60, 12), (0, 58/24))
            self.assertEqual(times(shot, 24, 70), (None, None))
            self.assertEqual(times(shot, 62, 96), (None, None))
            with patch.object(render, 'fingerprint_file', return_value='manual'):
                manual = dict(shot, caption_timing={'manual': [18, 55]})
                self.assertEqual(times(manual), (18/24, 55/24))
                self.assertEqual(times(manual, 24, 60), (None, None))
            default = (.32, 158/24-.32)
            self.assertEqual(times(dict(voice='对白')), default)
            pcm[120:135] *= 20
            self.assertEqual(times(shot), default)
            pcm.fill(.01)
            self.assertEqual(times(shot), default)

    def test_dialogue_movie(self):
        if not all(shutil.which(tool) for tool in (edit.FF, edit.PROBE)):
            self.skipTest('对白合成需要 FFmpeg 与 ffprobe')
        home=self.app.home
        self.hit('写个小故事',home.frame)
        window = next(w for w in widgets(self.root) if isinstance(w, tk.Toplevel))
        box = next(w for w in widgets(window) if isinstance(w, tk.Text) and w['state']=='normal')
        box.insert('1.0', '@图1 背对镜头，@图2 拍了拍 @图1 的肩膀，轻声说：“走吧。”然后 @图1 转身，轻声说：‘好。’')
        for number, color in enumerate(('red', 'blue'), 1):
            path = self.base/f'{number}.png'
            Image.new('RGB', (960, 544), color).save(path)
            with patch.object(story_writer.filedialog, 'askopenfilename', return_value=str(path)):
                [w for w in widgets(window) if isinstance(w, ttk.Button) and w['text']=='选图'][number-1].invoke()
        self.hit('创建分镜',window)
        job = self.app.job
        self.hit('编辑分镜',home.frame)
        self.hit('下一镜')
        self.hit('保存全部修改')
        with patch.object(desk.filedialog, 'askdirectory', return_value=str(job)):
            self.hit('继续已有作品')
        work = self.base/'engine'
        (work/'input').mkdir(parents=True)
        calls = []
        lines = ['走吧。', '好。']
        tones = [440, 880]
        # 预演使用独立的占位音，测试机无需安装中文系统音色。
        for num in ('01', '02'):
            edit.run([edit.FF, '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=1',
                      job/f'指定旁白/{num}.wav'], job)

        def submit(instance, graph, output, record, note):
            index = int(record.name[:2])-1
            def image(slot):
                return work/'input'/graph[slot[0]]['inputs']['image']
            if '16' not in graph:
                calls.append(('首帧', index))
                cfg = graph['5']['inputs']
                for key, letter in enumerate('AB', 1):
                    self.assertEqual(image(cfg[f'images.image_{key}']).read_bytes(), (job/f'日常参考/{letter}.png').read_bytes())
                if index:
                    self.assertEqual(image(cfg['images.image_3']).read_bytes(), (job/'首帧/01.png').read_bytes())
                return image(cfg[f'images.image_{index+1}'])
            calls.append(('视频', index))
            cfg = graph['16']['inputs']
            self.assertEqual((cfg['length'], graph['8']['inputs']['steps']), (158, 4))
            self.assertIn('Only the subject on the '+('left' if index else 'right'), cfg['prompt'])
            self.assertEqual(cfg['prompt'].count(lines[index]), 1)
            self.assertNotIn(lines[1-index], cfg['prompt'])
            if index:
                cut = render.cut_image(job/'视频', desk.read(job/'分镜.json')['shots'][0], 2)
                self.assertEqual(image(cfg['first_frame']).read_bytes(), cut)
                self.assertEqual(image(cfg['last_frame']).read_bytes(), (job/'首帧/02.png').read_bytes())
            path = work/f'{index}.mp4'
            edit.run([edit.FF, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=640x352:r=24',
                      '-f', 'lavfi', '-i', f'sine=frequency={tones[index]}:sample_rate=48000',
                      '-t', str(158/24), '-preset', 'ultrafast', '-c:v', 'libx264', '-c:a', 'aac', path], work)
            return path

        with patch.object(render, 'engine') as engine, patch.object(render, 'submit', side_effect=submit):
            engine.return_value.__enter__.return_value = ('', work, None)
            self.hit('生成动态成片',home.frame)
            self.assertEqual(home.page,'busy')
            self.wait_for(lambda: not self.app.busy)
        self.assertEqual(self.app.tracker.result, '完成', self.app.log.get('1.0', 'end'))
        self.assertEqual(home.page,'project')
        with patch.object(os,'startfile') as player:
            self.hit('播放成片',home.frame)
            player.assert_called_once_with(str(job/'成片.mp4'))
        self.hit('回到首页',home.frame)
        self.wait_for(lambda:home.timer is None)
        self.hit('我的短片',home.frame)
        self.assertEqual(self.app.job,job)
        self.assertEqual(home.page,'project')
        self.assertEqual(calls, [('首帧', 0), ('首帧', 1), ('视频', 0), ('视频', 1)])
        timeline = desk.read(job/'成片时间线.json')
        self.assertEqual([(r['start_frame'], r['frames']) for r in timeline], [(0, 158), (158, 158)])
        # 输入图正确也不能保证模型输出首帧没有重绘，直接检查编码后的接缝。
        pixels = edit.run([edit.FF, '-v', 'error', '-i', job/'成片.mp4', '-an', '-vf',
                           'trim=start_frame=157:end_frame=166,setpts=PTS-STARTPTS,crop=640:256:0:0',
                           '-pix_fmt', 'gray', '-f', 'rawvideo', '-'], job)
        frames = np.frombuffer(pixels, np.uint8).reshape(9, -1).astype(float)
        change = np.abs(np.diff(frames, axis=0)).mean(axis=1)
        self.assertLess(change[0], 1, change)
        self.assertGreater(np.abs(frames[-1]-frames[0]).mean(), 2)
        subtitles = (job/'字幕.srt').read_text('utf-8')
        audio = edit.samples(job/'成片.mp4', job)[:, 0]
        for i, row in enumerate(timeline):
            self.assertEqual(subtitles.count(lines[i]), 1)
            start = row['start_frame']*2000 + edit.RATE
            self.assertEqual(np.argmax(abs(np.fft.rfft(audio[start:start+edit.RATE]))), tones[i])
        self.assertEqual([r['speaker'] for r in timeline], ['视频原声', '视频原声'])
        self.assertEqual([r['talker'] for r in timeline], ['B', 'A'])
        preview = desk.read(job/'预演时间线.json')
        self.assertEqual([r['speaker'] for r in preview], ['指定旁白', '指定旁白'])
        page = (job/'看片.html').read_text('utf-8')
        self.assertLess(page.index('对白 · 图2'), page.index('对白 · 图1'))
        try:jianying.writer()
        except ValueError:return  # 剪映导出是可选依赖。
        root=self.base/'剪映草稿'
        root.mkdir()
        with patch.object(jianying,'draft_root',return_value=root), patch.object(config,'VOICE_BASE',self.base):
            self.hit('导出剪映草稿',home.frame)
            self.wait_for(lambda: not self.app.busy)
        self.assertTrue(self.app.tracker.result.startswith('剪映草稿已保存'), self.app.log.get('1.0','end'))
        folder=Path((job/'剪映草稿.txt').read_text('utf8'))
        self.assertEqual(folder.parent,root)
        doc=desk.read(folder/'draft_content.json')
        self.assertEqual(doc['duration'],round(316*1e6/24))
        self.assertEqual({t['name']:len(t['segments']) for t in doc['tracks']},
                         {'分镜':2,'原声 · 图1':1,'原声 · 图2':1,'对白与旁白字幕':2})
        for group in ('videos','audios'):
            for material in doc['materials'][group]:
                path=Path(material['path'])
                self.assertTrue(path.is_file() and path.parent==folder/'Resources')

    def test_draft_paths_and_cuts(self):
        with patch.dict(os.environ,LOCALAPPDATA=str(self.base)):
            cfg=self.base/'JianyingPro/User Data/Config/globalSetting'
            desk.save(cfg,f'currentCustomDraftPath={self.base}/不存在')
            with self.assertRaises(ValueError):jianying.draft_root()
            desk.save(cfg,f'currentCustomDraftPath={self.base}')
            self.assertEqual(jianying.draft_root(),self.base.resolve())
        self.assertTrue(edit.connects(dict(chain=True,in_frame=0)))
        self.assertFalse(edit.connects(dict(chain=True,in_frame=1)))
        self.assertFalse(edit.connects(dict(cut=True)))

    def test_workflow(self):
        app = self.app
        app.text.insert('1.0', '雨停了。')
        self.root.update()
        self.assertEqual(app.next_button['text'], '生成分镜')
        with patch.object(app, 'start') as start:
            app.next_button.invoke()
            start.assert_called_once_with('plan')
        self.hit('更多工具与样片 ▾')
        self.hit('收起更多工具 ▴')
        self.assertEqual(app.text.get('1.0', 'end-1c'), '雨停了。')
        self.hit('新建')
        app.text.insert('1.0', '@图1 轻轻点头。')
        self.root.update()
        writer = story_writer.Writer
        writers = []
        with patch.object(story_writer, 'Writer', side_effect=lambda d: writers.append(writer(d))):
            self.hit('绑定角色图片')
        w = writers[0]
        self.assertEqual(w.data()['script'], '@图1 轻轻点头。')
        path = self.base / '主角.png'
        Image.new('RGB', (960, 544), '#296960').save(path)
        w.mode.current(1)
        w.choose(0, path)
        w.refresh()
        self.hit('创建分镜')
        self.assertEqual(app.next_button['text'], '首帧配音预演')
        if not all(shutil.which(tool) for tool in (edit.FF, edit.PROBE)):
            self.skipTest('静帧预演需要 FFmpeg 与 ffprobe')
        self.hit('只看图片预演',app.home.frame)
        self.wait_for(lambda: not app.busy)
        self.assertIn('完成', app.status.get(), app.log.get('1.0', 'end'))
        self.assertTrue((app.job / '预演.mp4').is_file())
        self.assertEqual(app.next_button['text'], '生成动态成片')
        work = self.base/'engine'
        (work/'input').mkdir(parents=True)

        def submit(instance, graph, output, record, note):
            cfg = graph['16']['inputs']
            self.assertEqual((cfg['width'], cfg['height'], cfg['length']), (640, 352, 124))
            self.assertEqual(graph['8']['inputs']['steps'], 2)
            self.assertNotIn('@图1', cfg['prompt'])
            self.assertIn('轻轻点头', cfg['prompt'])
            start = work/'input'/graph[cfg['first_frame'][0]]['inputs']['image']
            self.assertEqual(start.read_bytes(), (app.job/'首帧/01.png').read_bytes())
            return make_clip(work/'01.mp4', cfg['width'], cfg['height'], cfg['length'])

        with patch.object(render, 'engine') as engine, patch.object(render, 'submit', side_effect=submit) as sent:
            engine.return_value.__enter__.return_value = ('', work, None)
            app.next_button.invoke()
            self.wait_for(lambda: not app.busy)
            self.assertEqual(app.tracker.result, '完成', app.log.get('1.0', 'end'))
            sent.assert_called_once()
        movie = app.job / '成片.mp4'
        self.assertTrue(movie.is_file())
        self.assertNotEqual(movie.read_bytes(), (app.job/'预演.mp4').read_bytes())
        self.assertEqual(app.next_button['text'], '播放成片')
        self.hit('编辑分镜')
        self.hit('下一镜')
        redo = next(w for w in widgets(self.root) if isinstance(w, ttk.Checkbutton) and '重新生成' in w['text'])
        redo.invoke()
        self.hit('保存全部修改')
        self.assertEqual(app.next_button['text'], '首帧配音预演')
        self.assertTrue(movie.exists())


if __name__ == '__main__':
    unittest.main()
