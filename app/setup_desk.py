"""首次启动和路径检查。只读已知文件，不枚举权重目录，不加载模型。"""
import importlib.util
import os
import queue
import shutil
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import config

FIELDS = dict(comfy_data='ComfyUI 上级目录', models='共享模型目录',
              strata_profile='导演配置 JSON', voice_base='配音套件目录',
              mystudio_projects='章节项目目录', motion_lora='动作修复 LoRA')
FILES = {'strata_profile': '*.json', 'motion_lora': '*.safetensors'}


def check_python():
    modules = dict(PIL='Pillow', psutil='psutil', numpy='numpy', av='av', yaml='PyYAML',
                   requests='requests', safetensors='safetensors')
    missing = [pkg for mod, pkg in modules.items() if not importlib.util.find_spec(mod)]
    errors = []
    if sys.version_info < (3, 13):
        errors.append('请用 Windows Python 3.13 或更新版本启动。')
    if missing:
        errors.append('缺少 ' + '、'.join(missing) + '。请在启动漫影的环境中执行 python -m pip install -r requirements.txt')
    if errors:
        messagebox.showerror('漫影启动检查', '\n'.join(errors) + '\n当前环境 ' + sys.executable)
        raise SystemExit(1)


def model_folders(settings):
    import yaml
    comfy = settings['comfy_data'] / 'ComfyUI'
    folders = {key: [comfy / 'models' / key] for key in ('diffusion_models', 'text_encoders', 'loras', 'vae')}
    aliases = {'clip': 'text_encoders', 'unet': 'diffusion_models'}
    for alias, key in aliases.items():
        folders[key].append(comfy / 'models' / alias)
    # 顺序和相对路径规则与 ComfyUI 的 load_extra_path_config 一致。
    def include(mapping, base):
        for item in mapping.values():
            if item is None:
                continue
            root = base / os.path.expandvars(os.path.expanduser(item.get('base_path', '')))
            for name, entries in item.items():
                key = aliases.get(name, name)
                if key in folders:
                    folders[key].extend(root / line for line in entries.splitlines() if line)
    warnings = []
    for file in [comfy / 'extra_model_paths.yaml', *config.additional_maps(settings)]:
        if file.is_file():
            try:
                include(yaml.safe_load(file.read_text('utf-8-sig')), file.parent)
            except (yaml.YAMLError, OSError, ValueError, TypeError, AttributeError):
                warnings.append(f'检查映射文件 {file}')
    include(config.model_map(settings), config.ROOT)
    return folders, warnings


def inspect_setup(settings):
    from edit import FF, PROBE
    from engines import TERM, read, VIDEO_NODES
    from render import picture, video
    result = {}
    def check(label, items):
        result[label] = [str(file) for file in items if not file.is_file()]
    comfy = settings['comfy_data'] / 'ComfyUI'
    check('绘图引擎', [comfy / 'main.py'])
    result['合成工具'] = [f'请安装 {name} 并加入 PATH' for name in (FF, PROBE) if not shutil.which(name)]
    folders, warnings = model_folders(settings)
    if warnings:
        result['目录映射'] = warnings
    def weights(title, graph):
        keys = dict(unet_name='diffusion_models', clip_name='text_encoders', vae_name='vae',
                    adapter_name='loras', lora_name='loras')
        missing = []
        for node in graph.values():
            for key, name in node['inputs'].items():
                if key in keys and not any((p / name).is_file() for p in folders[keys[key]]):
                    missing.append(keys[key] + '/' + name)
        result[title] = missing
    def workflow(label, build):
        try:
            graph = build()
            if not graph:
                raise ValueError('工作流为空')
            weights(label, graph)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            result[label] = [f'请检查工作流模板，{exc}']
    shot = dict(frame='', action='', line='')
    workflow('首帧与参考图', lambda: picture({}, shot, 1, ''))
    check('视频节点', [comfy / 'custom_nodes' / name / '__init__.py'
                        for name in VIDEO_NODES])
    workflow('普通动态镜头', lambda: video(shot, 1, 'ref.png'))
    workflow('对白与四步', lambda: video(dict(shot, voice='对白'), 1, 'ref.png'))
    check('自动拆镜与导演', [TERM / 'python/python.exe', TERM / 'strata.py', settings['strata_profile']])
    if not result['自动拆镜与导演']:
        try:
            profile = read(settings['strata_profile'])
            if not isinstance(profile, dict) or not isinstance(profile.get('args'), list):
                raise ValueError
        except (ValueError, OSError):
            result['自动拆镜与导演'].append('请选择包含 args 列表的 Strata 配置。')
    workflow('独立首帧 MOSS', lambda: read(config.ROOT / 'app/workflows/moss-turbo.api.json'))
    workflow('视频跟随', lambda: read(config.ROOT / 'app/workflows/follow.api.json'))
    check('动作修复', [settings['motion_lora']])
    from actors import voice_files
    check('角色外配', voice_files(settings['voice_base']))
    for label, key in [('章节导入', 'mystudio_projects'), ('模型入库', 'models')]:
        result[label] = [] if settings[key].is_dir() else [f'请选择{FIELDS[key]}，当前为 {settings[key]}']
    return result


def inspect_async(widget, settings, receive):
    # 关闭窗口时取消 Tcl 定时器，避免下次打开窗口时调用失效的命令。
    results = queue.Queue()
    def scan():
        try:
            results.put(inspect_setup(settings))
        except Exception as exc:
            results.put({'检查未完成': [str(exc)]})
    def cancel(event):
        if event.widget is widget:
            widget.after_cancel(timer)
    def poll():
        nonlocal timer
        if results.empty():
            timer = widget.after(100, poll)
        else:
            widget.unbind('<Destroy>', binding)
            receive(results.get())
    binding = widget.bind('<Destroy>', cancel, add='+')
    timer = widget.after(100, poll)
    threading.Thread(target=scan, daemon=True).start()


class Setup:
    def __init__(self, parent, on_save, first=False):
        self.parent = parent
        self.on_save = on_save
        self.raw, self.data, self.error = config.load_local()
        self.fields = {}
        self.scanning = False
        win = self.win = tk.Toplevel(parent)
        win.title('漫影    环境设置')
        win.transient(parent)
        win.grab_set()
        win.geometry(f'{min(860, win.winfo_screenwidth()-42)}x{min(690, win.winfo_screenheight()-90)}')
        body = ttk.Frame(win, padding=15)
        body.pack(fill='both', expand=True)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text='配置本地引擎', font=('Microsoft YaHei UI', 15, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w')
        intro = '写剧情和整理素材可以先跳过。留空使用默认路径，点击检查查看缺项，保存后重开漫影生效。'
        if self.error:
            intro = '配置读取失败，原文件已保留。请修复 manying.local.json 后重开。\n' + self.error
        ttk.Label(body, text=intro, wraplength=740, foreground='#9a4121' if self.error else '#365b57').grid(
            row=1, column=0, columnspan=3, sticky='w', pady=(4, 10))
        for row, (key, name) in enumerate(FIELDS.items(), 2):
            override = os.environ.get(config.ENV[key])
            ttk.Label(body, text=name).grid(row=row, column=0, sticky='w')
            entry = ttk.Entry(body, width=30)
            entry.insert(0, override or self.data.get(key, ''))
            entry.grid(row=row, column=1, sticky='ew', padx=8, pady=3)
            self.fields[key] = entry
            button = ttk.Button(body, text='环境变量' if override else '选择', command=lambda k=key: self.pick(k))
            button.grid(row=row, column=2)
            if override:
                entry.config(state='readonly')
                button.config(state='disabled')
        row += 1
        bar = ttk.Frame(body)
        bar.grid(row=row, column=0, columnspan=3, sticky='ew', pady=8)
        self.check = ttk.Button(bar, text='检查当前路径', command=self.scan)
        self.check.pack(side='left')
        ttk.Label(bar, text='只检查文件和目录，未加载模型。').pack(side='left', padx=10)
        self.report = ScrolledText(body, height=6, width=40, bd=0, wrap='char', padx=10, pady=7, state='disabled')
        self.report.grid(row=row+1, column=0, columnspan=3, sticky='nsew')
        body.rowconfigure(row+1, weight=1)
        footer = ttk.Frame(body)
        footer.grid(row=row+2, column=0, columnspan=3, sticky='ew', pady=(10, 0))
        self.save_button = ttk.Button(footer, text='保存到本机', command=self.save)
        self.save_button.pack(side='right')
        if self.error:
            self.save_button.config(state='disabled')
        ttk.Button(footer, text='暂不设置' if first or self.raw is None else '关闭', command=win.destroy).pack(side='right', padx=8)
        self.scan()

    def pick(self, key):
        if key in FILES:
            value = filedialog.askopenfilename(parent=self.win, filetypes=[(FIELDS[key], FILES[key])])
        else:
            value = filedialog.askdirectory(parent=self.win, title=FIELDS[key])
        if value:
            path = Path(value)
            if key == 'comfy_data' and path.name.lower() == 'comfyui' and (path/'main.py').is_file():
                path = path.parent
            entry = self.fields[key]
            entry.delete(0, 'end')
            entry.insert(0, str(path))
            self.scan()

    def values(self):
        data = self.data.copy()
        for key, entry in self.fields.items():
            if not os.environ.get(config.ENV[key]):
                data[key] = entry.get().strip().strip('"')
        return data

    def display(self, text):
        self.report.config(state='normal')
        self.report.delete('1.0', 'end')
        self.report.insert('1.0', text)
        self.report.config(state='disabled')

    def scan(self):
        if self.scanning:
            return
        self.scanning = True
        settings = config.paths(self.values())
        self.display('正在核对本机文件…')
        self.check.config(state='disabled')
        def done(results):
            self.scanning = False
            self.check.config(state='normal')
            if settings != config.paths(self.values()):
                self.scan()
                return
            lines = ['缺少模型时，请按下方子目录放入共享模型目录。各项按需安装。']
            for label, missing in results.items():
                lines.append(('待补充    ' if missing else '已找到    ') + label)
                lines.extend('    ' + item for item in missing)
            self.display('\n'.join(lines))
        inspect_async(self.win, settings, done)

    def save(self):
        if self.error:
            return
        data = self.values()
        settings = config.paths(data)
        try:
            for key, label in FIELDS.items():
                if not data.get(key) or data[key] == self.data.get(key) or os.environ.get(config.ENV[key]):
                    continue
                path = settings[key]
                if key in FILES:
                    if not path.is_file() or path.suffix.lower() != FILES[key][1:]:
                        raise ValueError(f'{label} 请选择存在的 {FILES[key]} 文件，暂不用可留空。')
                elif not path.is_dir():
                    raise ValueError(f'{label} 不存在，暂不用可留空。')
                elif key == 'comfy_data' and not (path / 'ComfyUI/main.py').is_file():
                    raise ValueError('请选择包含 ComfyUI/main.py 的上级目录。')
            config.write_local(data, self.raw)
        except (OSError, ValueError) as exc:
            messagebox.showerror('未保存配置', str(exc), parent=self.win)
            return
        self.win.destroy()
        self.on_save(settings != config.ACTIVE)
