"""默认桌面入口的离线回归，不使用本机作品或启动模型。"""
from copy import deepcopy
import shutil
from tkinter import messagebox
import unittest
from unittest.mock import patch

from PIL import Image
import test_desk
import desk
import drafts
import edit
import render
import story_writer
from desk_player import versions
from shot_editor import draft_fields, update_fields


class WorkbenchJourney(unittest.TestCase):
    classic = False
    setUp = test_desk.DeskTest.setUp
    hit = test_desk.DeskTest.hit
    wait_for = test_desk.DeskTest.wait_for

    def write(self, story):
        h = self.app.home
        h.editor.insert('1.0',story)
        self.root.update()
        writer = story_writer.Writer
        writers = []
        def build(*args):
            w = writer(*args)
            writers.append(w)
            return w
        with patch.object(story_writer,'Writer',side_effect=build):
            self.hit('选择人物图',h.frame)
        w = writers[0]
        image = self.base/'阿澄.png'
        Image.new('RGB',(960,544),'#296960').save(image)
        with patch.object(story_writer.filedialog,'askopenfilename',return_value=str(image)):
            self.hit('选图',w.win)
        return w

    def test_home(self):
        h = self.app.home
        h.editor.insert('1.0','雨停了。')
        self.root.update()
        with patch.object(self.app,'start') as start:
            self.hit('整理分镜',h.frame)
            start.assert_called_once_with('plan')
        self.hit('草稿箱',h.frame)
        self.hit('继续写',h.frame)
        self.assertEqual(h.editor.get('1.0','end-1c'),'雨停了。')
        self.hit('另写一篇',h.frame)
        self.assertEqual(h.source(),'')
        self.assertEqual(len(drafts.entries(desk.JOBS)),1)

    def test_save_conflict_and_undo(self):
        w = self.write('@阿澄 轻轻拍了拍 @阿青 的肩膀，轻声说：“走吗？”\n@阿青 笑着点头。')
        w.names[1].set('阿青')
        w.refresh()
        self.hit('创建分镜',w.win)
        h = self.app.home
        board = h.board
        old = deepcopy(board.baseline)
        row = board.rows[0]
        row.action.insert('end','@阿青 回头。')
        row.value.set('等一等。')
        self.root.update()
        row.who.current(1)
        row.who.event_generate('<<ComboboxSelected>>')
        self.root.update()
        board.undo.invoke()
        self.assertEqual(row.who.current(),0)
        board.redo.invoke()
        self.hit('保存',h.frame)
        current = desk.read(self.app.job/'分镜.json')
        self.assertEqual(desk.read(self.app.job/'上次分镜.json'),old)
        self.assertEqual(current['shots'][1],old['shots'][1])
        shot = current['shots'][0]
        self.assertEqual((shot['line'],shot['talker']),('等一等。','B'))
        for text in (shot['action'],shot['frame']):
            self.assertIn('左侧角色 轻轻拍了拍 右侧角色',text)
            self.assertIn('右侧角色轻声开口。',text)
            self.assertIn('右侧角色 回头。',text)
            self.assertNotIn('阿青',text)
        row.value.set('好。')
        with patch.object(messagebox,'askyesnocancel',return_value=None):
            h.landing()
        self.assertIs(board,h.board)
        desk.save(self.app.job/'分镜.json',old)
        self.assertFalse(board.save())
        self.assertIn('其他窗口',self.errors.pop()[1])
        self.assertEqual(old,desk.read(self.app.job/'分镜.json'))
        with patch.object(messagebox,'askyesnocancel',return_value=False):
            h.landing()
        self.assertEqual(h.page,'home')

    def test_invalid_reference(self):
        shot = dict(action='镜头，固定中景。右侧角色 看向左侧角色。',camera='固定中景',
                    frame='独立构图',cast_a='左侧角色',cast_b='右侧角色',role_names=['阿澄','阿澄哥'])
        action,line,who = draft_fields(shot)
        update_fields(shot,(action+'@阿澄哥 微笑。',line,who))
        self.assertEqual(shot['frame'],'独立构图')
        self.assertEqual(shot['action'],'镜头，固定中景。右侧角色 看向左侧角色。右侧角色 微笑。')
        with self.assertRaisesRegex(ValueError,'未绑定'):
            update_fields(shot,('@陌生人 走过。','',''))

    def test_daily_scene(self):
        import director
        w = self.write('@阿澄 坐在地毯上，看着绿色玩具。')
        w.place_menu.nametowidget(str(w.place_menu['menu'])).invoke('窗边客厅')
        info,_ = director.prepare(w.data(),w.data()['script'],'',1)
        self.assertIn('地毯',info['实景合拍'])
        w.refresh()
        self.hit('创建分镜',w.win)
        plan = self.app.home.board.baseline
        shot = plan['shots'][0]
        self.assertEqual(shot['look'],'日常可爱')
        img = render.picture(plan,shot,1,'actor.png')['5']['inputs']['prompt']
        mov = render.video(shot,1,'frame.png')['16']['inputs']['prompt']
        for prompt in (img,mov):
            self.assertNotIn('阿澄',prompt)
            self.assertIn('右后方',prompt)
        self.assertIn('真实摄影材质',img)
        self.assertIn('live-action',mov)
        self.assertFalse(drafts.entries(desk.JOBS))

    def test_preview_and_movie(self):
        if not all(shutil.which(tool) for tool in (edit.FF, edit.PROBE)):
            self.skipTest('需要 FFmpeg 与 ffprobe')
        w = self.write('@图1 轻轻点头。')
        w.mode.current(1)
        w.refresh()
        self.hit('创建分镜',w.win)
        h = self.app.home
        self.hit('图片预演',h.frame)
        self.wait_for(lambda:not self.app.busy)
        p = h.board.player
        self.assertEqual(p.path,self.app.job/'预演.mp4')
        p.sound.invoke()
        p.play.invoke()
        self.wait_for(lambda:p.pos>2)
        self.assertIsNotNone(p.timer)
        p.scrub(75)
        self.assertEqual((p.timer,p.pos,p.decoded),(None,75,75))
        work = self.base/'worker'
        (work/'input').mkdir(parents=True)
        def submit(instance,graph,output,record,note):
            self.assertIn('轻轻点头',graph['16']['inputs']['prompt'])
            return test_desk.make_clip(work/'clip.mp4',640,352,124)
        with patch.object(render,'engine') as engine,patch.object(render,'submit',side_effect=submit):
            engine.return_value.__enter__.return_value = ('',work,None)
            self.hit('生成动态成片',h.frame)
            self.assertIsNone(p.container)
            self.wait_for(lambda:not self.app.busy)
        p = h.board.player
        self.assertEqual(len(p.sources),2)
        p.jump(0)
        p.choice.set('图片预演')
        p.choice.event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertEqual(p.path,self.app.job/'预演.mp4')
        p.sound.invoke()
        p.play.invoke()
        self.wait_for(lambda:p.pos>0)
        job = self.app.job
        h.landing()
        self.assertIsNone(p.timer)
        self.assertIsNone(p.container)
        desk.save(job/'成片时间线.json',[])
        self.assertNotIn('普通成片',versions(job,p.cuts))
        self.assertFalse(self.errors)

