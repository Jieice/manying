"""本机配置只在进程启动时生效。未指定的目录按项目位置推导。"""
import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'manying.local.json'
ENV = dict(comfy_data='MANYING_COMFY_DATA', models='MANYING_MODELS',
           voice_base='MANYING_VOICE_BASE', mystudio_projects='MANYING_PROJECTS',
           motion_lora='MANYING_MOTION_LORA', strata_profile='MANYING_STRATA_PROFILE')
STRATA = Path(os.environ['LOCALAPPDATA']) / 'Strata'


def load_local():
    try:
        raw = LOCAL.read_bytes()
    except FileNotFoundError:
        return None, {}, ''
    except OSError as exc:
        return None, {}, str(exc)
    try:
        data = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('配置最外层应为 JSON 对象')
        for key in ENV:
            if key in data and not isinstance(data[key], str):
                raise ValueError(f'{key} 应填写路径文本')
        return raw, data, ''
    except ValueError as exc:
        return raw, {}, str(exc)


def paths(data):
    def path(key, fallback):
        value = os.environ.get(ENV[key]) or data.get(key, '').strip()
        if not value:
            return fallback
        return ROOT / Path(os.path.expandvars(os.path.expanduser(value)))
    runtime = ROOT / 'runtime'
    models = path('models', runtime / 'models')
    return dict(comfy_data=path('comfy_data', runtime / 'comfyui'), models=models,
                voice_base=path('voice_base', runtime / 'voice'),
                mystudio_projects=path('mystudio_projects', runtime / 'mystudio-projects'),
                motion_lora=path('motion_lora', models / 'loras/Motion_Repair_V2.safetensors'),
                strata_profile=path('strata_profile', STRATA / 'install/strata-qwen4-35b-a3b-custom-qwen4-heretic-v2-q4-k-xl.json'))


def write_local(data, expected):
    """同目录原子写入。拒绝覆盖另一个窗口保存的配置。"""
    import msvcrt
    with LOCAL.with_suffix('.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ValueError('另一个窗口正在保存配置，请稍后重试。') from exc
        return _replace_local(data, expected)


def _replace_local(data, expected):
    if LOCAL.is_symlink():
        raise ValueError('请在原文件中修改链接指向的配置。')
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf8')
    with tempfile.NamedTemporaryFile(dir=LOCAL.parent, suffix='.tmp', delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        staged.write_bytes(payload)
        if expected is None:
            staged.rename(LOCAL)  # Windows 下目标已存在时拒绝覆盖。
        else:
            if LOCAL.read_bytes() != expected:
                raise ValueError('配置在其他窗口有更改，请重新打开设置。')
            staged.replace(LOCAL)
    finally:
        staged.unlink(missing_ok=True)
    return payload


_, _local, CONFIG_ERROR = load_local()
ACTIVE = paths(_local)
COMFY_DATA = ACTIVE['comfy_data']
MODELS = ACTIVE['models']
VOICE_BASE = ACTIVE['voice_base']
PROJECTS = ACTIVE['mystudio_projects']
MOTION_LORA = ACTIVE['motion_lora']
PROFILE = ACTIVE['strata_profile']


def additional_maps(settings):
    return [file for file in (settings['comfy_data'] / 'hot-model-paths.yaml',
                              ROOT / '资产库/模型路径.yaml') if file.is_file()]


def model_map(settings):
    mapping = {'manying': dict(base_path=str(settings['models']), diffusion_models='diffusion_models',
                               text_encoders='text_encoders', loras='loras', vae='vae'),
               'manying_assets': dict(loras=str(ROOT / '资产库/LoRA'))}
    motion = settings['motion_lora']
    if motion.is_file() and motion.parent != settings['models'] / 'loras':
        mapping['manying_motion'] = dict(loras=str(motion.parent))
    return mapping
