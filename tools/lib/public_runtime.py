"""Resolve public-install paths without reading provider credentials."""
import os
import shutil
import sys
from pathlib import Path
ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'pyproject.toml').exists())
DEFAULTS = {'REEL_NODE': 'node', 'REEL_NODE_MODULES': None, 'REEL_FFMPEG': 'ffmpeg', 'REEL_FFPROBE': 'ffprobe', 'REEL_BROWSE': 'browse', 'REEL_STATE_DIR': '~/.local/share/reelstudio-controller', 'REEL_ASR_PYTHON': None, 'REEL_PUBLISHER_PYTHON': None, 'REEL_CHROMIUM': 'chromium', 'REEL_CHROMIUM_DIR': None, 'REEL_ROUTER_CLIENT': '~/.config/reelstudio/router-client.json', 'REEL_ROUTER_INVENTORY': '~/.config/reelstudio/router-inventory.json', 'REEL_ROUTER_CATALOG': '~/.config/reelstudio/freeapi.db', 'COMFYUI_DIR': '~/ComfyUI'}
def runtime_path(name):
    value = os.environ.get(name)
    if not value:
        if name == 'REEL_NODE_MODULES': value = str(ROOT / 'node_modules')
        elif name in ('REEL_ASR_PYTHON', 'REEL_PUBLISHER_PYTHON'): value = sys.executable
        elif name == 'REEL_CHROMIUM_DIR': value = str(Path(runtime_path('REEL_CHROMIUM')).parent)
        else: value = DEFAULTS[name]
    value = os.path.expanduser(value)
    if name in ('REEL_NODE','REEL_FFMPEG','REEL_FFPROBE','REEL_BROWSE','REEL_CHROMIUM'):
        value = shutil.which(value) or value
    return value
