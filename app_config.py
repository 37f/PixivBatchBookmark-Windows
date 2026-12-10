"""Resource paths and per-user settings; login secrets belong to Chromium."""

import json
import os
import sys
from pathlib import Path

APP_NAME = 'PixivBatchBookmark'
VERSION = '2.1'
WALLPAPERS = ('background.png', 'background_pink.jpg')
THEME_MODES = ('light', 'dark', 'mist')
ROTATION_INTERVALS = (0, 15, 60, 360, 1440)


def resource_path(name: str) -> Path:
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    return root / 'resources' / name


def user_data_dir() -> Path:
    root = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    path = root / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_effects() -> dict:
    return {'brightness': 100, 'blur': 0, 'shade': 0}


def load_settings() -> dict:
    defaults = {
        'proxy': '',
        'interval_ms': 1200,
        'wallpaper': WALLPAPERS[0],
        'theme_mode': 'light',
        'dynamic_tint': True,
        'effects': default_effects(),
        'rotation_minutes': 0,
        'grid_columns': 4,
    }
    try:
        value = json.loads((user_data_dir() / 'settings.json').read_text(encoding='utf-8'))
        if isinstance(value, dict):
            defaults['proxy'] = value.get('proxy', '') if isinstance(value.get('proxy'), str) else ''
            interval = value.get('interval_ms', 1200)
            if type(interval) is int:
                defaults['interval_ms'] = max(1000, min(10000, interval))
            if value.get('wallpaper') in WALLPAPERS:
                defaults['wallpaper'] = value['wallpaper']
            if value.get('theme_mode') in THEME_MODES:
                defaults['theme_mode'] = value['theme_mode']
            if isinstance(value.get('dynamic_tint'), bool):
                defaults['dynamic_tint'] = value['dynamic_tint']
            effects = value.get('effects')
            if isinstance(effects, dict):
                b = effects.get('brightness', 100)
                bl = effects.get('blur', 0)
                sh = effects.get('shade', 0)
                defaults['effects'] = {
                    'brightness': max(35, min(140, int(b))) if isinstance(b, (int, float)) else 100,
                    'blur': max(0, min(100, int(bl))) if isinstance(bl, (int, float)) else 0,
                    'shade': max(0, min(85, int(sh))) if isinstance(sh, (int, float)) else 0,
                }
            rot = value.get('rotation_minutes', 0)
            if type(rot) is int and rot in ROTATION_INTERVALS:
                defaults['rotation_minutes'] = rot
            cols = value.get('grid_columns', 4)
            if type(cols) is int:
                defaults['grid_columns'] = max(3, min(5, cols))
    except (OSError, ValueError):
        pass
    return defaults


def save_settings(settings: dict):
    path = user_data_dir() / 'settings.json'
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)
