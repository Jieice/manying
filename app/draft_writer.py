"""可在装有 pyJianYingDraft 的独立 Python 中执行。"""
import json
from pathlib import Path
import shutil
import sys
import time


def write(folder, target):
    import pyJianYingDraft as j
    manifest=json.loads((folder/'tracks.json').read_bytes())
    df=j.DraftFolder(str(folder))
    project=df.create_draft(target.name,640,352,fps=24)
    draft=folder/target.name
    tracks={}
    def add(kind,name,segment):
        if name not in tracks:
            tracks[name]=project.append_track(j.TrackSpec(kind,name))
        project.add_segment(segment,tracks[name])

    def span(start,end):return j.Timerange(start,end-start)
    film=j.VideoMaterial(str(folder/'画面.mp4'))
    for item in manifest['shots']:
        r=span(item['start'],item['end'])
        add(j.TrackType.video,'分镜',j.VideoSegment(film,r,source_timerange=r,volume=0))
        for title,file in item['audio'].items():
            audio=j.AudioMaterial(str(folder/file))
            add(j.TrackType.audio,title,j.AudioSegment(audio,r,source_timerange=j.Timerange(0,r.duration)))
        if item.get('line'):
            add(j.TrackType.text,'对白与旁白字幕',j.TextSegment(item['line'],span(*item['caption']),
                style=j.TextStyle(size=7,align=1),clip_settings=j.ClipSettings(transform_y=-.78),
                background=j.TextBackground(color='#15222e',alpha=.6,round_radius=.18)))
    project.save()
    df.load_template(target.name)
    content=json.loads((draft/'draft_content.json').read_bytes())
    resources=draft/'Resources'
    resources.mkdir(exist_ok=True)
    size=0
    for group in ('videos','audios'):
        for material in content['materials'][group]:
            path=Path(material['path'])
            if path.parent!=folder or not path.is_file():raise ValueError('剪映素材路径异常')
            if not (resources/path.name).exists():
                shutil.copyfile(path,resources/path.name)
                size+=path.stat().st_size
            material['path']=(target/'Resources'/path.name).as_posix()
    if content['duration']!=manifest['shots'][-1]['end']:raise ValueError('剪映时间线长度不符')
    def save(name,data):
        (draft/name).write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    save('draft_content.json',content)
    shutil.copyfile(folder/'封面.jpg',draft/'draft_cover.jpg')
    shutil.copyfile(folder/'字幕.srt',resources/'字幕.srt')
    meta=json.loads((draft/'draft_meta_info.json').read_bytes())
    ts=time.time_ns()//1000
    meta.update(draft_id=content['id'],draft_name=target.name,draft_fold_path=target.as_posix(),
                draft_root_path=str(target.parent),draft_json_file=(target/'draft_content.json').as_posix(),
                draft_cover=(target/'draft_cover.jpg').as_posix(),tm_draft_create=ts,tm_draft_modified=ts,
                tm_duration=content['duration'],draft_timeline_materials_size=size,tm_draft_removed=0)
    save('draft_meta_info.json',meta)
    df.load_template(target.name)


if __name__=='__main__':
    write(*map(Path,sys.argv[1:]))
