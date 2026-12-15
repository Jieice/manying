"""生成随作品移动的离线看片页，只引用当前作品已有的媒体。"""
from functools import lru_cache
from html import escape
from pathlib import Path
from string import Template

from engines import read, save, clip_range, source_range


@lru_cache(maxsize=1)
def template():
    return Template(Path(__file__).with_name('screening.html').read_text('utf-8'))


def clock(frame):
    seconds, sub = divmod(frame, 24)
    return f'{seconds//60:02}:{seconds%60:02}.{sub:02}'


def timeline_matches(path, cuts):
    try:
        rows = read(path)
        for row,cut in zip(rows,cuts,strict=True):
            if (row['shot'],row['start_frame'],row['source_frame'],row['frames'])!=cut[:4]:return False
            if path.name!='预演时间线.json' and row.get('source_frames',row['frames'])!=cut[-1]:return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def gallery(job, status=''):
    plan_file = job / '分镜.json'
    plan = read(plan_file) if plan_file.is_file() else {'shots': []}
    cards, rail, cuts = [], [], []
    total = 0

    def links(items):
        return ''.join(f'<a href="{path}">{label}</a>' for path, label in items if (job/path).is_file())

    for idx, shot in enumerate(plan['shots'], 1):
        num = f'{idx:02}'
        image, video = f'首帧/{num}.png', f'视频/{num}.mp4'
        first, frames = clip_range(shot)
        cuts.append((num, total, first, frames, source_range(shot)[1]))
        kind = '接拍' if shot.get('chain') else '切镜' if shot.get('cut') else '开场' if idx == 1 else '独立'
        voice = shot.get('voice', '旁白')
        actor = '' if voice in ('对白', '无台词') else ' · ' + shot.get('speaker', '系统慧慧')
        if voice == '对白' and shot.get('talker') in ('A', 'B'):
            index = 'AB'.index(shot['talker'])
            names = shot.get('role_names') or ('左侧角色', '右侧角色')
            actor = ' · ' + names[index]
        caption = '“' + shot['line'] + '”' if shot.get('line') else shot['action']
        media = '<div class="blank">等待构图</div>'
        if (job/image).is_file():
            alt = '结束构图' if shot.get('chain') else '开场构图'
            media = f'<a href="{image}"><img src="{image}" alt="第 {num} 镜{alt}"></a>'
        sources = links([(video, '未剪原片'), (f'高分采样/原生768p/视频/{num}.mp4', '768p 原片'),
                         (f'高分采样/1080p二采/试镜/{num}.mp4', '1080p 试镜')])
        rail.append(f'<button data-start="{total}" style="flex-grow:{frames}" title="{clock(total)} · 第 {num} 镜">'
                    f'<b>{num}</b><span>{frames/24:.2f} 秒</span></button>')
        cards.append(f'''<article id="shot{num}"><div class="still">{media}<b>{num}　{kind}</b></div>
            <div class="pad"><div class="meta"><button class="jump" data-start="{total}">{clock(total)}</button>
            <span>{escape(voice + actor)}</span></div><h3>{escape(caption)}</h3>
            <details><summary>构图与动作</summary><p>{escape(shot['frame'])}</p><p>{escape(shot['action'])}</p>
            <p>原片保留第 {first} 到 {sum(source_range(shot))-1} 帧（从 0 计）</p></details><nav>{sources}</nav></div></article>''')
        total += frames

    options, available = [], []
    versions = [('成片.mp4', '普通成片')]
    versions.extend((f'高分采样/{mode}/成片.mp4', mode) for mode in ('原生四步', '原片二采', '原生768p', '1080p二采'))
    versions.append(('预演.mp4', '静帧预演'))
    for path, label in versions:
        file = job / path
        if not file.is_file():
            continue
        available.append((path, label))
        sidecar = file.with_name(file.stem + '时间线.json')
        # 合成器先写时间线再替换视频。中途失败时，旧片不能使用这份新时间线。
        if not timeline_matches(sidecar, cuts) or sidecar.stat().st_mtime_ns > file.stat().st_mtime_ns:
            continue
        older = plan_file.is_file() and file.stat().st_mtime_ns < plan_file.stat().st_mtime_ns
        options.append(f'<option value="{path}">{label}{"（旧分镜）" if older else ""}</option>')
    exports = links(available + [('快剪版.mp4', '快剪版'), ('字幕.srt', '中文字幕'), ('分镜.json', '分镜表'),
                                ('高分采样/1080p二采/768与1080同步对照.mp4', '同步对照'),
                                ('高分采样/1080p二采/同帧原尺寸局部.png', '同帧局部'), ('参考图对照.png', '参考图对照')])
    warning = '部分版本缺少匹配的时间线，可从下方文件单独播放。' if len(options) < len(available) else ''
    page = template().substitute(title=escape(str(plan.get('title') or job.name)), look=escape(plan.get('look', '经典二维')),
                                 count=len(cards), total=total, duration=clock(total), status=escape(status),
                                 options=''.join(options), rail=''.join(rail), cards=''.join(cards), exports=exports, warning=warning)
    save(job/'看片.html', page)
