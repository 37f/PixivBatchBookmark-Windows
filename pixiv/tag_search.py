"""Pixiv wallpaper tag autocomplete, ranking, multi-tag AND search, and portrait HD scoring."""

from __future__ import annotations

import re
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable
from urllib.parse import quote, urlparse


class PixivTagSource(str, Enum):
    AUTOCOMPLETE = 'AUTOCOMPLETE'
    ILLUSTRATION_SEARCH = 'ILLUSTRATION_SEARCH'


class PixivTagMatch(str, Enum):
    EXACT = 's_tag_full'
    FUZZY = 's_tag'


class PixivSearchFailureKind(str, Enum):
    INVALID_INPUT = 'INVALID_INPUT'
    NETWORK = 'NETWORK'
    LOGIN_REQUIRED = 'LOGIN_REQUIRED'
    ACCESS_DENIED = 'ACCESS_DENIED'
    RATE_LIMITED = 'RATE_LIMITED'
    UPSTREAM = 'UPSTREAM'
    INVALID_RESPONSE = 'INVALID_RESPONSE'


class PixivWallpaperSearchEnd(str, Enum):
    FULL = 'FULL'
    EXHAUSTED = 'EXHAUSTED'
    PAGE_LIMIT = 'PAGE_LIMIT'
    FAILED = 'FAILED'


@dataclass(frozen=True)
class PixivSearchFailure:
    kind: PixivSearchFailureKind
    retry_after_seconds: int | None = None


class PixivSearchError(Exception):
    def __init__(self, failure: PixivSearchFailure, endpoint_unavailable: bool = False):
        super().__init__(failure.kind.value)
        self.failure = failure
        self.endpoint_unavailable = endpoint_unavailable


@dataclass(frozen=True)
class PixivTagSuggestion:
    original_tag: str
    display_name: str | None
    source: PixivTagSource


@dataclass(frozen=True)
class PixivArtwork:
    id: str
    title: str
    artist: str
    width: int
    height: int
    thumb_url: str
    tags: tuple[str, ...] = ()
    artist_id: str = ''
    bookmarked: bool = False
    bookmark_id: str | None = None

    @property
    def aspect_ratio(self) -> float:
        if self.width > 0 and self.height > 0:
            return max(0.58, min(1.75, self.width / float(self.height)))
        return 0.8


@dataclass(frozen=True)
class PixivWallpaperCandidate:
    artwork: PixivArtwork
    page_count: int | None
    bookmarked: bool | None

    @property
    def artwork_url(self) -> str:
        return f'https://www.pixiv.net/artworks/{self.artwork.id}'


@dataclass(frozen=True)
class PixivWallpaperSearchResult:
    items: list[PixivWallpaperCandidate]
    end: PixivWallpaperSearchEnd
    failure: PixivSearchFailure | None = None


@dataclass(frozen=True)
class _MatchCandidate:
    suggestion: PixivTagSuggestion
    matching_names: list[str]


_ARTWORK_ID_RE = re.compile(r'^[1-9][0-9]{0,11}$')
_LOGIN_MSG_RE = re.compile(r'log\s*in|sign\s*in|ログイン|登录|登入', re.IGNORECASE)
_IMAGE_PATH_RE = re.compile(
    r'^/(?:c/[A-Za-z0-9_-]+/)?(?:img-master|img-original|custom-thumb)/img/(?:[0-9]+/){6}[0-9]+_p[0-9]+[A-Za-z0-9_-]*\.(?:jpe?g|png|webp|gif)$',
    re.IGNORECASE,
)
_EXTRA_MEDIA_PATH_RE = re.compile(
    r'^/(?:c/[A-Za-z0-9_-]+/)?(?:user-profile|novel-cover-master|novel-cover-original|background)/img/[A-Za-z0-9/_-]+\.(?:jpe?g|png|webp|gif)$',
    re.IGNORECASE,
)
_SEED_WORD_RE = re.compile(r'[\w]+', re.UNICODE)
_TRANSLATION_KEYS = ('zh', 'zh-cn', 'zh-CN', 'zh-Hans', 'zh_tw', 'en', 'ko')

MAX_SUGGESTIONS = 20
MAX_TEXT = 128
MAX_TAGS = 10
MAX_WORKS = 20
MAX_PAGES = 4
MAX_CACHE_ENTRIES = 64
CACHE_MS = 90_000


def is_pixiv_image_url(value: str) -> bool:
    if not value or not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return (
        parsed.scheme == 'https'
        and parsed.netloc == 'i.pximg.net'
        and not parsed.query
        and not parsed.fragment
        and bool(_IMAGE_PATH_RE.match(parsed.path or ''))
    )


def is_pixiv_media_url(value: str) -> bool:
    if is_pixiv_image_url(value):
        return True
    if not value or not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return (
        parsed.scheme == 'https'
        and parsed.netloc == 'i.pximg.net'
        and not parsed.query
        and not parsed.fragment
        and bool(_EXTRA_MEDIA_PATH_RE.match(parsed.path or ''))
    )


def normalize_tag_text(value: str) -> str:
    return unicodedata.normalize('NFKC', value).lower()


def encode_pixiv_segment(value: str) -> str:
    return quote(value, safe='')


def autocomplete_path(word: str) -> str:
    return f'/rpc/cps.php?keyword={encode_pixiv_segment(word)}&lang=zh'


def illustrations_path(word: str, match: PixivTagMatch, page: int) -> str:
    encoded = encode_pixiv_segment(word)
    return (
        f'/ajax/search/illustrations/{encoded}?word={encoded}'
        f'&order=date_d&mode=safe&p={page}&s_mode={match.value}&type=illust&lang=zh'
    )


def safe_static_artwork(work: dict) -> bool:
    if not isinstance(work, dict):
        return False
    return (
        work.get('illustType', -1) == 0
        and not bool(work.get('isMasked', False))
        and (work.get('xRestrict', 0) or 0) == 0
    )


def parse_work_tags(work: dict) -> list[str]:
    raw = work.get('tags')
    if not isinstance(raw, list):
        return []
    return [t for t in raw if isinstance(t, str) and t.strip()]


def parse_autocomplete_suggestions(data: dict) -> list[_MatchCandidate]:
    def _unavailable():
        return PixivSearchError(PixivSearchFailure(PixivSearchFailureKind.INVALID_RESPONSE), endpoint_unavailable=True)

    if not isinstance(data, dict):
        raise _unavailable()
    candidates = data.get('candidates')
    if not isinstance(candidates, list):
        raise _unavailable()
    parsed: list[_MatchCandidate] = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        original = item.get('tag_name')
        if not isinstance(original, str) or not original.strip():
            continue
        translated = item.get('tag_translation')
        display = translated if isinstance(translated, str) and translated.strip() and translated != original else None
        parsed.append(
            _MatchCandidate(
                suggestion=PixivTagSuggestion(original, display, PixivTagSource.AUTOCOMPLETE),
                matching_names=[display] if display else [],
            )
        )
    if candidates and not parsed:
        raise _unavailable()
    return parsed


def parse_illustration_page(data: dict) -> tuple[list[dict], int | None, dict | None]:
    if not isinstance(data, dict) or not isinstance(data.get('error'), bool):
        raise PixivSearchError(PixivSearchFailure(PixivSearchFailureKind.INVALID_RESPONSE))
    if data['error']:
        msg = str(data.get('message', ''))
        kind = PixivSearchFailureKind.LOGIN_REQUIRED if _LOGIN_MSG_RE.search(msg) else PixivSearchFailureKind.UPSTREAM
        raise PixivSearchError(PixivSearchFailure(kind))
    body = data.get('body')
    if not isinstance(body, dict):
        raise PixivSearchError(PixivSearchFailure(PixivSearchFailureKind.INVALID_RESPONSE))
    block = body.get('illust') or body.get('illustManga')
    if not isinstance(block, dict):
        raise PixivSearchError(PixivSearchFailure(PixivSearchFailureKind.INVALID_RESPONSE))
    rows = block.get('data')
    if not isinstance(rows, list):
        raise PixivSearchError(PixivSearchFailure(PixivSearchFailureKind.INVALID_RESPONSE))
    translations = body.get('tagTranslation') or block.get('tagTranslation')
    raw_total = block.get('total')
    total = int(raw_total) if isinstance(raw_total, (int, float)) and raw_total >= 0 else None
    return rows, total, translations if isinstance(translations, dict) else None


def extract_fallback_suggestions(rows: list[dict], translations: dict | None) -> list[_MatchCandidate]:
    out: list[_MatchCandidate] = []
    for work in rows:
        if not safe_static_artwork(work):
            continue
        for tag in parse_work_tags(work):
            names = translations.get(tag) if isinstance(translations, dict) else None
            translated: list[str] = []
            if isinstance(names, dict):
                for key in _TRANSLATION_KEYS:
                    val = names.get(key)
                    if isinstance(val, str) and val.strip() and val != tag and val not in translated:
                        translated.append(val)
            elif isinstance(names, str) and names.strip() and names != tag:
                translated.append(names)
            romaji = names.get('romaji') if isinstance(names, dict) else None
            matching = list(translated)
            if isinstance(romaji, str) and romaji.strip():
                matching.append(romaji)
            out.append(
                _MatchCandidate(
                    suggestion=PixivTagSuggestion(
                        original_tag=tag,
                        display_name=translated[0] if translated else None,
                        source=PixivTagSource.ILLUSTRATION_SEARCH,
                    ),
                    matching_names=matching,
                )
            )
    return out


def parse_candidate(work: dict, valid_thumb: Callable[[str], bool] = is_pixiv_image_url) -> PixivWallpaperCandidate | None:
    if not safe_static_artwork(work):
        return None
    wid = str(work.get('id', ''))
    thumb = str(work.get('url', ''))
    if not _ARTWORK_ID_RE.match(wid) or not valid_thumb(thumb):
        return None
    bm_obj = work.get('bookmarkData')
    bm_id = str(bm_obj.get('id', '')) if isinstance(bm_obj, dict) else ''
    if isinstance(bm_obj, dict):
        bookmarked: bool | None = True
    elif isinstance(work.get('isBookmarked'), bool):
        bookmarked = work['isBookmarked']
    else:
        bookmarked = None
    page_count_raw = work.get('pageCount', 0)
    page_count = int(page_count_raw) if isinstance(page_count_raw, int) and page_count_raw > 0 else None
    return PixivWallpaperCandidate(
        artwork=PixivArtwork(
            id=wid,
            title=str(work.get('title', '')),
            artist=str(work.get('userName', '')),
            width=max(0, int(work.get('width', 0) or 0)),
            height=max(0, int(work.get('height', 0) or 0)),
            thumb_url=thumb,
            tags=tuple(parse_work_tags(work)),
            artist_id=str(work.get('userId', '')),
            bookmarked=(bookmarked is True),
            bookmark_id=bm_id or None,
        ),
        page_count=page_count,
        bookmarked=bookmarked,
    )


def parse_preview_pages(raw_pages: list, valid_url: Callable[[str], bool] = is_pixiv_image_url) -> list[dict]:
    pages = []
    if not isinstance(raw_pages, list):
        return pages
    for index, entry in enumerate(raw_pages):
        urls = entry.get('urls') if isinstance(entry, dict) else None
        if not isinstance(urls, dict):
            continue
        original = str(urls.get('original', ''))
        if not valid_url(original):
            continue
        preview = next((str(urls.get(k, '')) for k in ('regular', 'small', 'original') if valid_url(str(urls.get(k, '')))), '')
        if not preview:
            continue
        pages.append({'index': index, 'preview': preview, 'original': original})
    return pages


def rank_suggestions(query: str, candidates: list[_MatchCandidate]) -> list[PixivTagSuggestion]:
    needle = normalize_tag_text(query)

    def _rank(cand: _MatchCandidate) -> int:
        original = normalize_tag_text(cand.suggestion.original_tag)
        names = [normalize_tag_text(n) for n in cand.matching_names]
        if original == needle:
            return 0
        if original.startswith(needle):
            return 1
        if any(n.startswith(needle) for n in names):
            return 2
        if needle in original:
            return 3
        if any(needle in n for n in names):
            return 4
        return 999

    scored = [(c.suggestion, _rank(c)) for c in candidates]
    scored = [pair for pair in scored if pair[1] < 999]
    scored.sort(key=lambda pair: (pair[1], pair[0].display_name is None))
    seen: set[str] = set()
    result: list[PixivTagSuggestion] = []
    for sug, _ in scored:
        if sug.original_tag not in seen:
            seen.add(sug.original_tag)
            result.append(sug)
            if len(result) >= MAX_SUGGESTIONS:
                break
    return result


def plan_selected_tag_query(tags: list[str]) -> tuple[str, PixivTagMatch]:
    simple = [
        t for t in tags
        if not any(ch.isspace() for ch in normalize_tag_text(t))
        and not normalize_tag_text(t).startswith('-')
        and '"' not in normalize_tag_text(t)
        and normalize_tag_text(t) not in ('or', '(', ')')
    ]
    if simple:
        return ' '.join(simple), PixivTagMatch.EXACT
    seeds = []
    for tag in tags:
        for m in _SEED_WORD_RE.finditer(tag):
            w = m.group(0)
            if normalize_tag_text(w) != 'or':
                seeds.append(w)
    best = max(seeds, key=len) if seeds else tags[0]
    return best, PixivTagMatch.FUZZY


def wallpaper_score(item: PixivWallpaperCandidate) -> int:
    w, h = item.artwork.width, item.artwork.height
    if w <= 0 or h <= 0:
        return -1
    ratio = w / float(h)
    portrait = 60 if h > w else 0
    portrait_ratio = max(0, int(30 - abs(ratio - 0.50) * 90))
    resolution = min(60, int((w * h) // 70_000))
    return portrait + portrait_ratio + resolution


def format_failure_message(failure: PixivSearchFailure) -> str:
    kind = failure.kind
    if kind == PixivSearchFailureKind.INVALID_INPUT:
        return '关键词过长或已选标签超过上限（最多 10 个）。'
    if kind == PixivSearchFailureKind.NETWORK:
        return '网络连接失败，请检查网络或代理后重试。'
    if kind == PixivSearchFailureKind.LOGIN_REQUIRED:
        return '当前 Pixiv 会话未登录或已过期，请重新登录。'
    if kind == PixivSearchFailureKind.ACCESS_DENIED:
        return 'Pixiv 拒绝访问，请检查账号状态或网络节点。'
    if kind == PixivSearchFailureKind.RATE_LIMITED:
        if failure.retry_after_seconds and failure.retry_after_seconds > 0:
            return f'请求过于频繁，约 {failure.retry_after_seconds} 秒后再试。'
        return 'Pixiv 请求过于频繁，请稍后重试。'
    if kind == PixivSearchFailureKind.UPSTREAM:
        return 'Pixiv 搜索服务暂时不可用，请稍后重试。'
    return 'Pixiv 返回内容异常，请稍后重试。'


class PixivTagSearchEngine:
    """Synchronous testable search engine with 90-second LRU cache and portrait HD ranking."""

    def __init__(
        self,
        autocomplete_fn: Callable[[str], dict],
        illustrations_fn: Callable[[str, PixivTagMatch, int], dict],
        valid_thumbnail: Callable[[str], bool] = is_pixiv_image_url,
        now_ms: Callable[[], int] | None = None,
    ):
        self._autocomplete = autocomplete_fn
        self._illustrations = illustrations_fn
        self._valid_thumbnail = valid_thumbnail
        self._now_ms = now_ms or (lambda: int(time.monotonic() * 1000))
        self._cache: OrderedDict[str, tuple[list[PixivTagSuggestion], int]] = OrderedDict()

    def clear(self):
        self._cache.clear()

    def suggest(self, query: str, limit: int = 10) -> tuple[list[PixivTagSuggestion], PixivSearchFailure | None]:
        word = query.strip()
        if not word:
            return [], None
        if len(word) > MAX_TEXT or not (1 <= limit <= MAX_SUGGESTIONS):
            return [], PixivSearchFailure(PixivSearchFailureKind.INVALID_INPUT)

        now = self._now_ms()
        cached = self._cache.get(word)
        if cached is not None:
            items, expires = cached
            if now < expires:
                self._cache.move_to_end(word)
                return items[:limit], None
            del self._cache[word]

        try:
            direct = None
            try:
                direct = parse_autocomplete_suggestions(self._autocomplete(word))
            except PixivSearchError as err:
                if not err.endpoint_unavailable:
                    raise
            if direct is None:
                rows, _, translations = parse_illustration_page(self._illustrations(word, PixivTagMatch.FUZZY, 1))
                candidates = extract_fallback_suggestions(rows, translations)
            else:
                candidates = direct
            ranked = rank_suggestions(word, candidates)
            self._cache[word] = (ranked, self._now_ms() + CACHE_MS)
            if len(self._cache) > MAX_CACHE_ENTRIES:
                self._cache.popitem(last=False)
            return ranked[:limit], None
        except PixivSearchError as err:
            return [], err.failure
        except OSError:
            return [], PixivSearchFailure(PixivSearchFailureKind.NETWORK)

    def search_wallpapers(
        self,
        selected_tags: list[str] | None = None,
        raw_query: str = '',
    ) -> PixivWallpaperSearchResult:
        tags = list(dict.fromkeys(t for t in (selected_tags or []) if t and t.strip()))
        raw = raw_query.strip()
        if len(tags) > MAX_TAGS or any(len(t) > MAX_TEXT for t in tags) or (not tags and (not raw or len(raw) > MAX_TEXT)):
            return PixivWallpaperSearchResult([], PixivWallpaperSearchEnd.FAILED,
                                              PixivSearchFailure(PixivSearchFailureKind.INVALID_INPUT))

        plan_word, plan_match = (raw, PixivTagMatch.FUZZY) if not tags else plan_selected_tag_query(tags)
        matches: dict[str, PixivWallpaperCandidate] = {}
        received = 0

        def _finish(end: PixivWallpaperSearchEnd, failure: PixivSearchFailure | None = None):
            ordered = sorted(matches.values(), key=wallpaper_score, reverse=True)[:MAX_WORKS]
            return PixivWallpaperSearchResult(ordered, end, failure)

        try:
            for page in range(1, MAX_PAGES + 1):
                rows, total, _ = parse_illustration_page(self._illustrations(plan_word, plan_match, page))
                for work in rows:
                    cand = parse_candidate(work, self._valid_thumbnail)
                    if cand is None:
                        continue
                    if all(t in cand.artwork.tags for t in tags):
                        matches.setdefault(cand.artwork.id, cand)
                received += len(rows)
                if len(matches) >= MAX_WORKS:
                    return _finish(PixivWallpaperSearchEnd.FULL)
                if len(rows) == 0 or (total is not None and received >= total):
                    return _finish(PixivWallpaperSearchEnd.EXHAUSTED)
            return _finish(PixivWallpaperSearchEnd.PAGE_LIMIT)
        except PixivSearchError as err:
            return _finish(PixivWallpaperSearchEnd.FAILED, err.failure)
        except OSError:
            return _finish(PixivWallpaperSearchEnd.FAILED, PixivSearchFailure(PixivSearchFailureKind.NETWORK))
