"""Local wallpaper library, history persistence, and dominant accent extraction."""

from __future__ import annotations

import colorsys
import io
import json
import random
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app_config import resource_path

KEY_RE = re.compile(r'^(?:autumn|pink|p-[1-9][0-9]{0,11}-[0-9]{1,5}(?:-[a-f0-9]{8})?)$')
PIXIV_KEY_ID_RE = re.compile(r'^p-([1-9][0-9]{0,11})-')
MAX_HISTORY = 16


@dataclass(frozen=True)
class WallpaperEntry:
    key: str
    title: str
    color: str
    applied_at: int = 0
    artwork_id: str = ''
    artist: str = ''
    artist_id: str = ''

    @property
    def resolved_artwork_id(self) -> str:
        if self.artwork_id.strip():
            return self.artwork_id.strip()
        m = PIXIV_KEY_ID_RE.match(self.key)
        return m.group(1) if m else ''

    @property
    def is_built_in(self) -> bool:
        return self.key in (AUTUMN.key, PINK.key)

    def to_dict(self) -> dict:
        data = {
            'key': self.key,
            'title': self.title[:250],
            'color': self.color,
            'at': int(self.applied_at),
        }
        if self.artwork_id:
            data['artworkId'] = self.artwork_id[:20]
        if self.artist:
            data['artist'] = self.artist[:120]
        if self.artist_id:
            data['artistId'] = self.artist_id[:20]
        return data

    @classmethod
    def from_dict(cls, obj: dict) -> WallpaperEntry | None:
        if not isinstance(obj, dict):
            return None
        key = str(obj.get('key', ''))
        if not KEY_RE.match(key):
            return None
        color = str(obj.get('color', PINK.color))
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            color = PINK.color
        return cls(
            key=key,
            title=str(obj.get('title', ''))[:250],
            color=color,
            applied_at=int(obj.get('at', 0) or 0),
            artwork_id=str(obj.get('artworkId', ''))[:20],
            artist=str(obj.get('artist', ''))[:120],
            artist_id=str(obj.get('artistId', ''))[:20],
        )


AUTUMN = WallpaperEntry('autumn', '狐耳秋叶', '#b97750')
PINK = WallpaperEntry('pink', '粉色兔耳', '#c7979d')


def extract_accent_color(image_bytes: bytes) -> str:
    """Extracts a perceptual dominant accent hex color from image bytes using Pillow."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(image_bytes)) as img:
            thumb = img.convert('RGBA').resize((36, 36))
            pixels = list(thumb.get_flattened_data()) if hasattr(thumb, 'get_flattened_data') else list(thumb.getdata())
    except Exception:
        return PINK.color

    histogram = [0.0] * 24
    for r, g, b, a in pixels:
        if a < 160:
            continue
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if s < 0.12 or v < 0.19 or (v > 0.98 and s < 0.22):
            continue
        bucket = min(23, max(0, int((h * 360.0) / 15.0)))
        histogram[bucket] += s * (1.0 - abs(v - 0.65))

    best = max(range(24), key=lambda idx: histogram[idx])
    if histogram[best] <= 0.0:
        return PINK.color
    hue = (best * 15.0 + 7.5) / 360.0
    rr, gg, bb = colorsys.hsv_to_rgb(hue, 0.29, 0.82)
    return f'#{int(rr * 255):02x}{int(gg * 255):02x}{int(bb * 255):02x}'


def _key_family(key: str) -> str:
    if key.count('-') == 3:
        return key.rsplit('-', 1)[0]
    return key


class WallpaperLibrary:
    """Atomic local storage for built-in and saved Pixiv wallpapers (max 16 history entries)."""

    def __init__(self, base_dir: Path, resource_resolver: Callable[[str], Path] = resource_path):
        self.folder = Path(base_dir) / 'wallpaper-library'
        self.folder.mkdir(parents=True, exist_ok=True)
        self.index_path = self.folder / 'library.json'
        self._resolve_resource = resource_resolver
        self._listeners: list[Callable[[], None]] = []

    def observe(self, callback: Callable[[], None]):
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unobserve(self, callback: Callable[[], None]):
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass

    def file_for(self, key: str) -> Path:
        if key == AUTUMN.key:
            return self._resolve_resource('background.png')
        if key == PINK.key:
            return self._resolve_resource('background_pink.jpg')
        return self.folder / f'{key}.wallpaper'

    def exists(self, entry: WallpaperEntry) -> bool:
        return entry.is_built_in or self.file_for(entry.key).is_file()

    def migrate_legacy(self, wallpaper_name: str):
        if self.index_path.is_file():
            return
        entry = PINK if wallpaper_name == 'background_pink.jpg' else AUTUMN
        self._record({'selected': entry.key, 'history': []}, entry)

    def current(self) -> WallpaperEntry:
        state = self._read()
        for item in self._available(state):
            if item.key == state['selected']:
                return item
        return AUTUMN

    def history(self) -> list[WallpaperEntry]:
        return [e for e in self._read()['history'] if self.exists(e)]

    def select(self, key: str) -> WallpaperEntry:
        state = self._read()
        found = next((e for e in self._available(state) if e.key == key), None)
        if found is None:
            raise FileNotFoundError('这张壁纸已不在设备上。')
        selected = self._record(state, found)
        self._notify()
        return selected

    def cycle_built_in(self) -> WallpaperEntry:
        cur = self.current()
        target = PINK.key if cur.key == AUTUMN.key else AUTUMN.key
        return self.select(target)

    def shuffle(self, saved_only: bool = False) -> WallpaperEntry | None:
        state = self._read()
        saved = [e for e in state['history'] if self.exists(e)]
        if saved_only and len(saved) < 2:
            return None
        pool = saved if len(saved) >= 2 else self._available(state)
        candidates = [e for e in pool if e.key != state['selected']]
        if not candidates:
            return None
        picked = self._record(state, random.choice(candidates))
        self._notify()
        return picked

    def save(
        self,
        raw_bytes: bytes,
        key: str,
        title: str,
        color: str = '',
        artwork_id: str = '',
        artist: str = '',
        artist_id: str = '',
    ) -> WallpaperEntry:
        if not KEY_RE.match(key):
            raise ValueError(f'Invalid wallpaper key: {key}')
        if not raw_bytes:
            raise ValueError('壁纸数据为空。')
        resolved_color = color if re.fullmatch(r'#[0-9a-fA-F]{6}', color or '') else extract_accent_color(raw_bytes)
        state = self._read()
        final_key = f'{key}-{uuid.uuid4().hex[:8]}' if self.file_for(key).exists() else key
        entry = WallpaperEntry(
            key=final_key,
            title=(title or f'Pixiv {artwork_id}').strip()[:250],
            color=resolved_color,
            artwork_id=artwork_id.strip()[:20],
            artist=artist.strip()[:120],
            artist_id=artist_id.strip()[:20],
        )
        target = self.file_for(final_key)
        tmp = self.folder / f'.tmp-{uuid.uuid4().hex[:8]}'
        try:
            tmp.write_bytes(raw_bytes)
            tmp.replace(target)
            saved = self._record(state, entry)
        except Exception:
            tmp.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise
        self._notify()
        return saved

    def remove(self, key: str) -> bool:
        state = self._read()
        remaining = [e for e in state['history'] if e.key != key]
        if len(remaining) == len(state['history']):
            return False
        next_selected = state['selected']
        if next_selected == key:
            next_selected = next((e.key for e in remaining if self.exists(e)), AUTUMN.key)
        self._write({'selected': next_selected, 'history': remaining})
        if key not in (AUTUMN.key, PINK.key):
            self.file_for(key).unlink(missing_ok=True)
        self._notify()
        return True

    def clear(self):
        self._write({'selected': AUTUMN.key, 'history': []})
        for path in self.folder.glob('*.wallpaper'):
            stem = path.name[:-len('.wallpaper')]
            if KEY_RE.match(stem):
                path.unlink(missing_ok=True)
        self._notify()

    def _available(self, state: dict) -> list[WallpaperEntry]:
        seen = set()
        out = []
        for entry in list(state['history']) + [AUTUMN, PINK]:
            if entry.key not in seen and self.exists(entry):
                seen.add(entry.key)
                out.append(entry)
        return out

    def _record(self, state: dict, entry: WallpaperEntry) -> WallpaperEntry:
        item = WallpaperEntry(
            key=entry.key,
            title=entry.title,
            color=entry.color,
            applied_at=int(time.time() * 1000),
            artwork_id=entry.artwork_id,
            artist=entry.artist,
            artist_id=entry.artist_id,
        )
        family = _key_family(item.key)
        updated = ([item] + [e for e in state['history'] if _key_family(e.key) != family])[:MAX_HISTORY]
        self._write({'selected': item.key, 'history': updated})
        retained = {e.key for e in updated}
        for old in state['history']:
            if old.key not in retained and not old.is_built_in:
                self.file_for(old.key).unlink(missing_ok=True)
        return item

    def _read(self) -> dict:
        try:
            body = json.loads(self.index_path.read_text(encoding='utf-8'))
            raw_hist = body.get('history') if isinstance(body, dict) else []
            entries = []
            if isinstance(raw_hist, list):
                for item in raw_hist[:MAX_HISTORY]:
                    parsed = WallpaperEntry.from_dict(item)
                    if parsed is not None:
                        entries.append(parsed)
            return {'selected': str(body.get('selected', AUTUMN.key)), 'history': entries}
        except Exception:
            return {'selected': AUTUMN.key, 'history': []}

    def _write(self, state: dict):
        payload = {
            'selected': state['selected'],
            'history': [e.to_dict() for e in state['history']],
        }
        tmp = self.index_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(self.index_path)
