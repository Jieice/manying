from html import escape
from engines import read,save,clip_range


def gallery(job,status=''):
    plan=read(job/'分镜.json') if (job/'分镜.json').exists() else {'shots':[]}
    title=escape(str(plan.get('title',job.name)))
    cards=[]
    def links(items):
        available=[f'<a href="{path}">{label}</a>' for path,label in items if (job/path).is_file()]
        return '<p>'+'　'.join(available)+'</p>' if available else ''
    for idx,s in enumerate(plan['shots'],1):
        num=f'{idx:02}'
        img=f'首帧/{num}.png'
        clip=f'视频/{num}.mp4'
        media='<div class="blank">等待首帧</div>'
        if (job/img).exists():
            media=f'<a href="{img}"><img src="{img}"></a>'
        if (job/clip).exists():
            media=f'<video controls preload="none" poster="{img}" src="{clip}"></video>'
        first,duration=clip_range(s)
        speech=s.get('voice','旁白');actor='' if speech in ('对白','无台词') else '　'+s.get('speaker','系统慧慧')
        versions=links([(f'高分采样/原生768p/视频/{num}.mp4','768p 原片'),(f'高分采样/1080p二采/试镜/{num}.mp4','1080p 试镜')])
        cards.append(f'''<article>{media}<div class="pad"><small>完整素材 {num}　{escape(speech+actor)}　剪取 {first/24:.2f} 至 {(first+duration)/24:.2f} 秒</small>{versions}
        <h2>{escape(s['line'] or '环境与动作')}</h2><details><summary>构图与动作</summary><p>{escape(s['frame'])}</p><p>{escape(s['action'])}</p></details></div></article>''')
    main=''
    if (job/'成片.mp4').is_file():
        main='<video controls preload="metadata" src="成片.mp4"></video><p><a href="成片.mp4">成片</a>　<a href="字幕.srt">中文字幕</a>　<a href="分镜.json">分镜表</a></p>'
    if (job/'快剪版.mp4').is_file():
        main+='<p><a href="快剪版.mp4">另看 5 秒快剪</a></p>'
    if (job/'预演.mp4').is_file():
        main+='<p><a href="预演.mp4">查看首帧配音预演</a></p>'
    main+=links([(f'高分采样/{mode}/成片.mp4',mode) for mode in ('原生四步','原片二采','原生768p','1080p二采')])
    main+=links([('高分采样/1080p二采/768与1080同步对照.mp4','本次样片对照'),('高分采样/1080p二采/同帧原尺寸局部.png','同帧局部'),('参考图对照.png','参考图与人物一致性')])
    save(job/'看片.html','''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{background:#10171e;color:#f6f0df;max-width:1050px;margin:5vw auto;padding:0 22px 52px;font:16px/1.6 'Microsoft YaHei',sans-serif}h1{font: bold 40px SimSun;margin:16px 0}small,a,summary{color:#ffc27e}a{text-underline-offset:5px}p{color:#b1c2cd}article{background:#1a2630;border:1px solid #2d3944;border-radius:14px;overflow:hidden}h2{font-size:18px;margin:9px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(380px,100%),1fr));gap:20px;margin-top:28px}.pad{padding:18px}video,img,.blank{display:block;width:100%;aspect-ratio:20/11;object-fit:contain;background:#080c11}.blank{display:grid;place-items:center;color:#9aafbd}summary{cursor:pointer;font-size:14px}button{cursor:pointer;float:right;background:#23333f;color:#f9e1c0;padding:8px 16px;border:0;border-radius:5px}</style>'''+f'''<title>{title}</title><button onclick="location.reload()">刷新进度</button><small>{escape(plan.get('look','经典二维'))}　/　{len(cards)} 镜　/　离线制作</small><h1>{title}</h1><p>{escape(status)}</p>{main}<div class="grid">{''.join(cards)}</div></html>''')
