"""本地目录配置。真实配置放在 manying.local.json 或环境变量中，不进入仓库。"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / 'manying.local.json'

try:
    _local = json.loads(LOCAL.read_text(encoding='utf-8-sig')) if LOCAL.is_file() else {}
except (OSError, ValueError):
    _local = {}


def _path(key, env, fallback):
    value = os.environ.get(env) or _local.get(key) or fallback
    return Path(value).expanduser()


COMFY_DATA = _path('comfy_data', 'MANYING_COMFY_DATA', ROOT / 'runtime' / 'comfyui')
MODELS = _path('models', 'MANYING_MODELS', ROOT / 'runtime' / 'models')
VOICE_BASE = _path('voice_base', 'MANYING_VOICE_BASE', ROOT / 'runtime' / 'voice')
PROJECTS = _path('mystudio_projects', 'MANYING_PROJECTS', ROOT / 'runtime' / 'mystudio-projects')
MOTION_LORA = _path('motion_lora', 'MANYING_MOTION_LORA', MODELS / 'loras' / 'Motion_Repair_V2.safetensors')
