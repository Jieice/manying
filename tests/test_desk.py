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

from PIL import Image

import desk
import config
import edit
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
        init = tk.Toplevel.__init__
        def hidden(win, *a, **kw):
            init(win, *a, **kw)
            win.withdraw()
        self.enterContext(patch.object(tk.Toplevel, '__init__', hidden))
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.app = desk.Desk(self.root)
        self.root.update()

    def hit(self, label):
        button = next(w for w in widgets(self.root) if isinstance(w, (tk.Button, ttk.Button)) and w['text'] == label)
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
        app.next_button.invoke()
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
