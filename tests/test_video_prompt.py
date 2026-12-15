"""从导演稿到视频工作流的离线验证。"""
import json
from contextlib import nullcontext
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import desk
import director
import edit
import render
import story_writer
from desk_player import timeline, versions
from direction import motion_notes
from engines import clip_range, source_range


class DialoguePrompt(unittest.TestCase):
    def setUp(self):
        self.data=dict(title='试拍',look='日常可爱',direct=False,paths=['a.png',''],views=[{},{}],
                       names=['小蓝',''],descs=['',''],scene=story_writer.LIVING_ROOM,motion=False)
        self.motion="The camera stays still. The character's eyes widen and both hands recoil."
        self.raw=dict(shots=[
            dict(camera='中景，固定镜头',frame='@图1 坐在窗边',action='@图1 抬起手',why='靠近'),
            dict(camera='中景，固定镜头',frame='@图1 手已收回',action='@图1 缩手',
                 line=1,speaker=1,why='吃惊',motion_en=self.motion)])
        self.quotes=['“吓我一跳！”']

    def compile(self):
        return director.compile_script(json.dumps(self.raw),self.data,self.quotes,2)

    def prompt(self,shot):
        return render.video(shot,2,'cut.png')['16']['inputs']['prompt']

    def test_dialogue_is_the_only_chinese_in_second_shot(self):
        script,notes,plan=self.compile()
        self.assertNotIn(self.motion,script+director.describe(plan,notes))
        self.assertIn('【摄影：中景，固定镜头】',script)
        first,second=plan['shots']
        self.assertIn('固定镜头',first['frame'])
        self.assertNotIn('<d>',self.prompt(first))
        self.assertEqual(second['ref'],1)
        graph=render.video(second,2,'cut.png')
        self.assertEqual(graph['9']['inputs']['image'],'cut.png')
        self.assertEqual(graph['16']['inputs']['first_frame'],['9',0])
        self.assertEqual(graph['16']['inputs']['last_frame'],['80',0])
        prompt=self.prompt(second)
        self.assertIn(self.motion,prompt)
        self.assertNotIn('小蓝',prompt)
        self.assertEqual(''.join(re.findall('[一-鿿]',prompt)),'吓我一跳')
        self.assertIn('<d>[Chinese] 吓我一跳！</d>',prompt)

    def test_reopen_and_edit(self):
        script,_,plan=self.compile()
        data=dict(self.data,script=script,director=dict(motions=motion_notes(plan)))
        reread=story_writer.parse(data)[0]
        self.assertEqual(plan,reread)
        second=reread['shots'][1]
        self.assertIn(self.motion,self.prompt(dict(second,frames=120)))
        for field,value in [('action','轻轻挥手'),('camera','全景'),('line','别怕！')]:
            self.assertNotIn(self.motion,self.prompt(dict(second,**{field:value})))
        for before,after in [('缩手','伸手'),('手已收回','手举高'),('吓我一跳','看镜头')]:
            changed=story_writer.parse(dict(data,script=script.replace(before,after)))[0]
            self.assertNotIn(self.motion,self.prompt(changed['shots'][1]))

    def test_legacy_camera_and_spoken_camera_word(self):
        self.raw['shots'][1].pop('motion_en')
        self.quotes=['“看镜头！”']
        prompt=self.prompt(self.compile()[2]['shots'][1])
        self.assertIn('缩手',prompt)
        self.assertIn('fixed camera',prompt)
        self.assertEqual(prompt.count('镜头'),1)
        self.assertIn('<d>[Chinese] 看镜头！</d>',prompt)

    def test_do_not_allow_a_second_dialogue_channel(self):
        for bad in ('镜头，缩手。','<d>Hello</d>','The character says hello.',"She whispers 'stop'.",
                    'She starts. | | She stops.', 'A | B | C | D', 'She nods. | She says hello.'):
            self.raw['shots'][1]['motion_en']=bad
            with self.assertRaisesRegex(ValueError,'motion_en'):
                self.compile()

    def test_reaction_begins_with_the_line_and_only_recovery_follows(self):
        shot=self.raw['shots'][1]
        shot.update(action='玩具合嘴，@图1 缩手闭眼，随后睁眼',
                    motion_en='The toy snaps shut. | The character pulls her hand back and shuts her eyes. | She slowly opens her eyes.')
        script,_,plan=self.compile()
        shot=story_writer.parse(dict(self.data,script=script,director=dict(motions=motion_notes(plan))))[0]['shots'][1]
        prompt=self.prompt(shot)
        self.assertNotIn('|',prompt)
        self.assertEqual(prompt.count('<d>'),1)
        self.assertLess(prompt.index('snaps shut'),prompt.index('pulls her hand'))
        self.assertLess(prompt.index('shuts her eyes'),prompt.index('吓我一跳'))
        self.assertIn('same moment',prompt.split('shuts her eyes')[1].split('<d>')[0])
        self.assertLess(prompt.index('</d>'),prompt.index('opens her eyes'))
        self.assertIn('lips stay closed',prompt.split('</d>')[1])
        self.assertNotIn('pulls her hand',self.prompt(dict(shot,line='慢点。')))

    def test_new_direction_rejects_missing_performance_even_on_retry(self):
        self.raw['shots'][1]['motion_en']='The toy snaps shut. | The character recoils.'
        reply=dict(choices=[dict(message=dict(content=json.dumps(self.raw)))])
        with patch.object(director,'request_shots',return_value=reply) as request:
            with self.assertRaisesRegex(ValueError,'开口'):
                director.generate(('local','test'),self.data,{},self.quotes,2,lambda _:None)
        self.assertEqual(request.call_count,2)

    def door(self):
        first,second=self.raw['shots']
        first.update(frame='@图1 站在门口',action='@图1 握住门把',
                     prop=dict(name='木门',start='紧闭',end='紧闭'))
        second.update(frame='@图1 收回右手',action='@图1 推门 | @图1 收手',
                      prop=dict(name='木门',start='紧闭',end='向内打开'),
                      motion_en='The wooden door opens. | The character steps back.')
        return second

    def test_opening_and_landing(self):
        self.door()
        script,_,plan=self.compile()
        first,second=plan['shots']
        self.assertIn('开场时，木门，紧闭',first['frame'])
        self.assertIn('动作结束时，木门，向内打开',second['frame'])
        self.assertNotIn('|',script)
        image=render.picture(plan,second,2,'person.png')['5']['inputs']['prompt']
        self.assertNotIn('保留同一镜头的背景、光影、构图、角色大小、前景中的手',image)
        self.assertIn('木门，向内打开',image)
        prompt=self.prompt(second)
        self.assertNotIn('|',prompt)
        self.assertNotIn('softly',prompt)
        self.assertLess(prompt.index('door opens'),prompt.index('吓我一跳'))
        self.assertLess(prompt.index('吓我一跳'),prompt.index('steps back'))
        self.assertEqual(''.join(re.findall('[一-鿿]',prompt)),'吓我一跳')
        self.assertEqual(plan,story_writer.parse(dict(self.data,script=script,director=dict(motions=motion_notes(plan))))[0])

    def test_conflicting_props_and_intentional_cuts(self):
        second=self.door()
        second['frame']='木门紧闭，@图1 转身'
        with self.assertRaisesRegex(ValueError,'状态矛盾'):self.compile()
        second['frame']='@图1 双眼紧闭，手已离开木门'
        self.compile()
        second['prop']['start']='半开'
        with self.assertRaisesRegex(ValueError,'道具接不上'):self.compile()
        second['cut']=True
        shot=self.compile()[2]['shots'][1]
        self.assertTrue(shot['cut'])
        self.assertIn('开场时，木门，半开',shot['frame'])

    def test_repair_missing_motion_before_filming(self):
        self.door()['motion_en']='The wooden door opens. | The character nods. | The character steps back.'
        incomplete=json.loads(json.dumps(self.raw))
        incomplete['shots'][1].pop('motion_en')
        replies=[dict(choices=[dict(message=dict(content=json.dumps(data)))]) for data in (incomplete,self.raw)]
        with patch.object(director,'request_shots',side_effect=replies) as request:
            _,_,plan=director.generate(('local','test'),self.data,{},self.quotes,2,lambda _:None)
        self.assertEqual(request.call_count,2)
        prompt=self.prompt(plan['shots'][1])
        self.assertLess(prompt.index('door opens'),prompt.index('吓我一跳'))
        self.assertLess(prompt.index('吓我一跳'),prompt.index('steps back'))

    def test_prop_after_resuming_a_batch(self):
        self.door()
        jobs=director.plan_batches(self.data,'小蓝说：“等下。”小蓝说：“吓我一跳！”','',1)
        first,second=self.raw['shots']
        first.update(line=1,speaker=1,motion_en='The character waits. | The character nods. | A hand rises.')
        second['motion_en']='The wooden door opens. | The character nods. | The character steps back.'
        cached=[];seen=[]
        def reply(url,body):
            info=json.loads(body['messages'][1]['content'])
            seen.append(info)
            shot=first if len(seen)==1 else second
            return dict(choices=[dict(message=dict(content=json.dumps(dict(shots=[shot]))))])
        with patch.object(director,'session',side_effect=lambda _:nullcontext(('local','test'))), patch.object(director,'request_shots',side_effect=reply):
            director.infer_all(self.data,jobs,1,lambda _:None,saved=cached.extend)
            _,_,plan=director.infer_all(self.data,jobs,1,lambda _:None,cached=json.loads(json.dumps(cached)))
        self.assertEqual(len(seen),3)
        for info in seen[1:]:self.assertEqual(info['接拍道具'],dict(name='木门',start='紧闭'))
        self.assertIn('动作结束时，木门，向内打开',plan['shots'][1]['frame'])


class FitDialogue(unittest.TestCase):
    def test_audio_guide_uses_the_preview_on_the_source_clock(self):
        import io,wave
        job=Path(self.enterContext(tempfile.TemporaryDirectory()))
        shot=dict(voice='对白',line='等一下。',action='挥手',chain=True,frames=120,fit_dialogue=True,guide_speech=True)
        graph=render.video(shot,2,'cut.png')
        audio=np.zeros((120*2000,2),dtype='float32')
        audio[24000:60000]=.25
        with patch.object(edit,'sound',return_value=(audio,.5,1.25)):
            data=render.bind_speech(graph,job,shot,2)
        with wave.open(io.BytesIO(data)) as f:
            self.assertEqual((f.getframerate(),f.getnframes()),(48000,158*2000))
            pcm=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
            self.assertAlmostEqual(np.flatnonzero(pcm)[0]/(2*48000),.5*158/120,delta=1/24)
        self.assertEqual(graph['16']['inputs']['last_frame'],['80',0])
        self.assertEqual(graph['33']['inputs']['conditioning'],['82',0])
        self.assertEqual(graph['82']['class_type'],'MiniMaxH3AddGuide')
        self.assertEqual(graph['82']['inputs'],dict(positive=['16',0],latent=['16',1],audio_vae=['13',0],audio=['81',0],frame_idx=0))
        self.assertEqual(graph['36']['inputs']['audio'],['2',0])
        before=graph['81']['inputs']['audio']
        audio[32000:50000]=.125
        with patch.object(edit,'sound',return_value=(audio,.5,1.25)):
            render.bind_speech(graph,job,shot,2)
        self.assertNotEqual(before,graph['81']['inputs']['audio'])
        self.assertNotIn('82',render.video(dict(shot,guide_speech=False),2,'cut.png'))

    def test_selected_take_only_affects_its_source_and_stem(self):
        shot=dict(voice='对白',caption_timing={'first':[6,40]},isolate_audio=['first'])
        audio=np.full((158*2000,2),.2,dtype='float32')
        with patch.object(edit,'samples',return_value=audio),patch.object(render,'fingerprint_file',side_effect=['first','other']):
            stems={}
            selected,start,end=edit.sound(Path('.'),shot,'01',False,158,stems=stems)
            unselected=edit.sound(Path('.'),shot,'01',False,158)[0]
        self.assertEqual((start,end),(6/24,40/24))
        self.assertFalse(selected[:6*2000].any())
        self.assertTrue(selected[10*2000:35*2000].all())
        self.assertFalse(selected[40*2000:].any())
        np.testing.assert_array_equal(stems['原声'],selected)
        self.assertTrue(unselected[80*2000].all())

    def test_source_frame_for_next_shot(self):
        shot=dict(voice='对白',frames=120,fit_dialogue=True)
        self.assertEqual(clip_range(shot),(0,120))
        self.assertEqual(source_range(shot),(0,158))
        self.assertEqual(source_range(dict(shot,fit_dialogue=False)),(0,120))
        for option in [dict(frames=117),dict(in_frame=1),dict(voice='无台词')]:
            with self.assertRaises(ValueError):clip_range(dict(shot,**option))

    @unittest.skipUnless(shutil.which(edit.FF) and shutil.which(edit.PROBE),'需要 FFmpeg')
    def test_retime_keeps_late_sound_and_last_frame(self):
        job=Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder=job/'视频'
        folder.mkdir()
        raw=folder/'01.mp4'
        edit.run([edit.FF,'-v','error','-f','lavfi','-i','testsrc2=s=320x176:r=24',
                  '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=0.5',
                  '-af','adelay=5100:all=1,apad','-t',str(158/24),'-preset','ultrafast',
                  '-c:v','libx264','-c:a','aac',raw],job)
        shot=dict(voice='对白',line='别怕。',frame='窗边',action='抬头',frames=120,
                  fit_dialogue=True,caption_timing={render.fingerprint_file(raw):[122,136]})
        plain=dict(shot,fit_dialogue=False)
        desk.save(job/'分镜.json',dict(shots=[shot]))
        edit.assemble(job,note=lambda _:None)
        mix=edit.samples(job/'成片.mp4',job)
        self.assertGreater(mix[4*edit.RATE:][:12000].std(),.01)
        self.assertLess(mix[:3*edit.RATE].std(),.001)
        row=desk.read(job/'成片时间线.json')[0]
        self.assertEqual((row['frames'],row['source_frames']),(120,158))
        self.assertAlmostEqual(row['caption_in'],122*5/158)
        self.assertAlmostEqual(row['caption_out'],136*5/158)
        self.assertIn('普通成片',versions(job,timeline([shot])[0]))
        self.assertNotIn('普通成片',versions(job,timeline([plain])[0]))
        cut=render.cut_image(folder,shot,2)
        self.assertEqual(cut,render.cut_image(folder,dict(plain,frames=158),2))
        self.assertNotEqual(cut,render.cut_image(folder,plain,2))
