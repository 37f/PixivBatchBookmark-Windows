"""Pixiv Art Gallery v2.0 API facade over BrowserSession (bookmarks, search, authors, novels)."""

from __future__ import annotations

import html
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

from pixiv.bookmark import ApiError, Request
from pixiv.tag_search import (
    CACHE_MS,
    MAX_CACHE_ENTRIES,
    MAX_PAGES,
    MAX_SUGGESTIONS,
    MAX_TAGS,
    MAX_TEXT,
    MAX_WORKS,
    PixivArtwork,
    PixivSearchError,
    PixivSearchFailure,
    PixivSearchFailureKind,
    PixivTagMatch,
    PixivTagSuggestion,
    PixivWallpaperCandidate,
    PixivWallpaperSearchEnd,
    PixivWallpaperSearchResult,
    autocomplete_path,
    encode_pixiv_segment,
    extract_fallback_suggestions,
    illustrations_path,
    is_pixiv_image_url,
    is_pixiv_media_url,
    parse_autocomplete_suggestions,
    parse_candidate,
    parse_illustration_page,
    parse_preview_pages,
    plan_selected_tag_query,
    rank_suggestions,
    wallpaper_score,
)

ID_RE = re.compile(r'^[1-9][0-9]{0,11}$')
BOOKMARK_URL_PATH_RE = re.compile(
    r'^/(?:[a-z]{2}(?:-[a-z]{2})?/)?users/([1-9]\d{0,11})/bookmarks/artworks(?:/([^/]+))?/?$',
    re.IGNORECASE,
)
HTML_TAG_RE = re.compile(r'<[^>]+>')
PAGE_SIZE = 24


@dataclass(frozen=True)
class BookmarkQuery:
    rest: str = 'show'
    tag: str = ''
    user_id: str = ''

    @property
    def scope_label(self) -> str:
        base = '私密收藏' if self.rest == 'hide' else '公开收藏'
        return f'{base} · {self.tag[:16]}' if self.tag.strip() else base

    @classmethod
    def parse(cls, raw_input: str, default_rest: str = 'show') -> BookmarkQuery:
        trimmed = (raw_input or '').strip()
        if not trimmed.lower().startswith(('http://', 'https://')):
            return cls(rest='hide' if default_rest == 'hide' else 'show', tag=trimmed)
        uri = urlparse(trimmed)
        match = BOOKMARK_URL_PATH_RE.match(uri.path or '')
        if (
            uri.scheme != 'https'
            or uri.hostname not in ('www.pixiv.net', 'pixiv.net')
            or uri.username is not None
            or uri.password is not None
            or uri.port is not None
            or match is None
        ):
            raise ValueError('请粘贴 Pixiv 插画收藏页的 HTTPS 链接。')
        uid = match.group(1)
        params = parse_qs(uri.query)
        rest = 'hide' if (params.get('rest', [''])[0] == 'hide') else 'show'
        raw_tag = match.group(2) or params.get('tag', [''])[0]
        return cls(rest=rest, tag=unquote(raw_tag), user_id=uid)


@dataclass(frozen=True)
class PixivAuthorSummary:
    user_id: str
    name: str
    avatar_url: str
    comment: str
    sample_thumbs: tuple[str, ...] = ()


@dataclass(frozen=True)
class PixivAuthorProfile:
    user_id: str
    name: str
    avatar_url: str
    background_url: str
    comment: str
    following: int
    illust_ids: tuple[str, ...]
    novel_ids: tuple[str, ...]


@dataclass(frozen=True)
class PixivNovel:
    id: str
    title: str
    artist: str
    artist_id: str
    description: str
    cover_url: str
    text_count: int
    tags: tuple[str, ...] = ()
    bookmarked: bool = False
    bookmark_id: str | None = None


@dataclass(frozen=True)
class PixivNovelDetail:
    id: str
    title: str
    artist: str
    artist_id: str
    description: str
    content: str
    cover_url: str
    text_count: int
    tags: tuple[str, ...]
    bookmarked: bool
    bookmark_id: str | None


def strip_html(raw: str) -> str:
    if not raw or not isinstance(raw, str):
        return ''
    text = raw.replace('<br />', '\n').replace('<br/>', '\n').replace('<br>', '\n')
    text = HTML_TAG_RE.sub('', text)
    return html.unescape(text).strip()


def format_pixiv_novel_text(raw: str) -> str:
    if not raw or not raw.strip():
        return ''
    text = re.sub(r'\[\[rb:([^>\]]+)>([^\]]+)\]\]', r'\1（\2）', raw)
    text = re.sub(r'\[\[jumpuri:([^>\]]+)>([^\]]+)\]\]', r'\1（\2）', text)
    text = re.sub(r'\[chapter:([^\]]+)\]', r'\n\n【\1】\n', text)
    text = text.replace('[newpage]', '\n\n──────────\n\n')
    text = re.sub(r'\[jump:[0-9]+\]', '', text)
    text = re.sub(r'\[(?:uploadedimage|pixivimage):[^\]]+\]', '\n[插图]\n', text)
    return text.strip()


def _parse_novel_summary(work: dict, fallback_user_id: str = '', force_bookmarked: bool = False) -> PixivNovel | None:
    if not isinstance(work, dict):
        return None
    nid = str(work.get('id', ''))
    if not ID_RE.match(nid) or bool(work.get('isMasked')) or (work.get('xRestrict', 0) or 0) != 0:
        return None
    bm_obj = work.get('bookmarkData')
    bm_id = str(bm_obj.get('id', '')) if isinstance(bm_obj, dict) else ''
    cover = str(work.get('url', ''))
    cover = cover if is_pixiv_media_url(cover) else ''
    raw_tags = work.get('tags')
    tags = tuple(t for t in raw_tags if isinstance(t, str) and t.strip()) if isinstance(raw_tags, list) else ()
    return PixivNovel(
        id=nid,
        title=str(work.get('title', ''))[:250],
        artist=str(work.get('userName', ''))[:120],
        artist_id=(str(work.get('userId', '')) or fallback_user_id)[:32],
        description=strip_html(str(work.get('description', '')))[:260],
        cover_url=cover,
        text_count=int(work.get('textCount', work.get('characterCount', 0)) or 0),
        tags=tags,
        bookmarked=force_bookmarked or isinstance(bm_obj, dict) or bool(work.get('isBookmarked', False)),
        bookmark_id=bm_id or None,
    )


def _extract_sorted_ids(mapping: object) -> tuple[str, ...]:
    if not isinstance(mapping, dict):
        return ()
    ids = [str(k) for k in mapping.keys() if ID_RE.match(str(k))]
    ids.sort(key=lambda s: int(s), reverse=True)
    return tuple(ids)


def _failure_from_error(err: ApiError) -> PixivSearchFailure:
    if err.status == 401:
        return PixivSearchFailure(PixivSearchFailureKind.LOGIN_REQUIRED)
    if err.status == 403:
        return PixivSearchFailure(PixivSearchFailureKind.ACCESS_DENIED)
    if err.status == 429:
        return PixivSearchFailure(PixivSearchFailureKind.RATE_LIMITED)
    if err.status >= 500:
        return PixivSearchFailure(PixivSearchFailureKind.UPSTREAM)
    if err.status == 0:
        return PixivSearchFailure(PixivSearchFailureKind.NETWORK)
    return PixivSearchFailure(PixivSearchFailureKind.UPSTREAM)


class PixivGalleryService:
    """Asynchronous Pixiv gallery APIs using the shared Chromium BrowserSession."""

    def __init__(self, session):
        self.session = session
        self._suggest_cache: OrderedDict[str, tuple[list[PixivTagSuggestion], int]] = OrderedDict()

    def clear_caches(self):
        self._suggest_cache.clear()

    def _require_login(self, callback) -> str | None:
        if not self.session.logged_in or not self.session.user_id:
            callback(None, '请先在登录窗口完成 Pixiv 登录并检查登录状态。')
            return None
        return self.session.user_id

    # ------------------------------------------------------------------
    # Personal Bookmarks (Illustrations & Novels)
    # ------------------------------------------------------------------

    def fetch_bookmarks(self, query: BookmarkQuery, offset: int, callback):
        uid = self._require_login(callback)
        if not uid:
            return
        if query.user_id and query.user_id != uid:
            callback(None, '请粘贴当前登录账号自己的 Pixiv 收藏页链接。')
            return
        params = urlencode({
            'rest': 'hide' if query.rest == 'hide' else 'show',
            'tag': query.tag,
            'offset': max(0, int(offset)),
            'limit': PAGE_SIZE,
            'lang': 'zh',
        })
        path = f'/ajax/user/{uid}/illusts/bookmarks?{params}'

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '收藏读取失败'))
                return
            body = resp.get('body') or {}
            works = body.get('works') or []
            items: list[PixivArtwork] = []
            for w in works:
                if not isinstance(w, dict):
                    continue
                wid = str(w.get('id', ''))
                if not ID_RE.match(wid) or w.get('illustType', -1) not in (0, 1) or w.get('isMasked'):
                    continue
                thumb = str(w.get('url', ''))
                if not is_pixiv_image_url(thumb):
                    continue
                bm_obj = w.get('bookmarkData')
                bm_id = str(bm_obj.get('id', '')) if isinstance(bm_obj, dict) else ''
                tags = tuple(t for t in (w.get('tags') or []) if isinstance(t, str) and t.strip())
                items.append(
                    PixivArtwork(
                        id=wid,
                        title=str(w.get('title', ''))[:250],
                        artist=str(w.get('userName', ''))[:250],
                        width=max(0, int(w.get('width', 0) or 0)),
                        height=max(0, int(w.get('height', 0) or 0)),
                        thumb_url=thumb,
                        tags=tags,
                        artist_id=str(w.get('userId', ''))[:32],
                        bookmarked=True,
                        bookmark_id=bm_id or None,
                    )
                )
            next_offset = offset + len(works)
            total = body.get('total', -1)
            has_more = len(works) > 0 and (next_offset < total if isinstance(total, int) and total >= 0 else len(works) >= PAGE_SIZE)
            callback({'items': items, 'next_offset': next_offset, 'has_more': has_more}, None)

        self.session.request(Request('GET', path), _done)

    def fetch_novel_bookmarks(self, query: BookmarkQuery, offset: int, callback):
        uid = self._require_login(callback)
        if not uid:
            return
        params = urlencode({
            'rest': 'hide' if query.rest == 'hide' else 'show',
            'tag': query.tag,
            'offset': max(0, int(offset)),
            'limit': PAGE_SIZE,
            'lang': 'zh',
        })
        path = f'/ajax/user/{uid}/novels/bookmarks?{params}'

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '小说收藏读取失败'))
                return
            body = resp.get('body') or {}
            works = body.get('works') or []
            items = [n for n in (_parse_novel_summary(w, force_bookmarked=True) for w in works) if n is not None]
            next_offset = offset + len(works)
            total = body.get('total', -1)
            has_more = len(works) > 0 and (next_offset < total if isinstance(total, int) and total >= 0 else len(works) >= PAGE_SIZE)
            callback({'items': items, 'next_offset': next_offset, 'has_more': has_more}, None)

        self.session.request(Request('GET', path), _done)

    # ------------------------------------------------------------------
    # Artwork Pages & Detail
    # ------------------------------------------------------------------

    def fetch_pages(self, illust_id: str, callback):
        if not ID_RE.match(illust_id):
            callback(None, '作品 ID 无效。')
            return

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '无法读取作品原图页'))
                return
            pages = parse_preview_pages(resp.get('body') or [])
            if not pages:
                callback(None, '这幅作品没有可用的静态图片。')
                return
            callback(pages, None)

        self.session.request(Request('GET', f'/ajax/illust/{illust_id}/pages?lang=zh'), _done)

    def fetch_detail(self, illust_id: str, callback):
        if not ID_RE.match(illust_id):
            callback(None, '作品 ID 无效。')
            return

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '无法读取作品详情'))
                return
            data = resp.get('body') or {}
            raw_tags = (data.get('tags') or {}).get('tags') or []
            tags = [str(t.get('tag', ''))[:90] for t in raw_tags[:30] if isinstance(t, dict) and t.get('tag')]
            bm = data.get('bookmarkData')
            callback({
                'caption': strip_html(str(data.get('description', '')))[:1000],
                'tags': tags,
                'width': int(data.get('width', 0) or 0),
                'height': int(data.get('height', 0) or 0),
                'artist_id': str(data.get('userId', ''))[:32],
                'artist': str(data.get('userName', ''))[:250],
                'bookmarked': isinstance(bm, dict),
                'bookmark_id': str(bm.get('id', '')) if isinstance(bm, dict) else None,
            }, None)

        self.session.request(Request('GET', f'/ajax/illust/{illust_id}?lang=zh'), _done)

    # ------------------------------------------------------------------
    # Tag Autocomplete & Multi-Tag Wallpaper Search
    # ------------------------------------------------------------------

    def suggest_tags(self, query: str, limit: int, callback):
        word = (query or '').strip()
        if not word:
            callback([], None)
            return
        if len(word) > MAX_TEXT or not (1 <= limit <= MAX_SUGGESTIONS):
            callback([], PixivSearchFailure(PixivSearchFailureKind.INVALID_INPUT))
            return
        now = int(time.monotonic() * 1000)
        cached = self._suggest_cache.get(word)
        if cached is not None:
            items, expires = cached
            if now < expires:
                self._suggest_cache.move_to_end(word)
                callback(items[:limit], None)
                return
            del self._suggest_cache[word]

        def _fallback():
            path = illustrations_path(word, PixivTagMatch.FUZZY, 1)

            def _fb_done(resp, err):
                if err:
                    callback([], _failure_from_error(err))
                    return
                try:
                    rows, _, translations = parse_illustration_page(resp)
                    ranked = rank_suggestions(word, extract_fallback_suggestions(rows, translations))
                    self._cache_suggestions(word, ranked)
                    callback(ranked[:limit], None)
                except PixivSearchError as search_err:
                    callback([], search_err.failure)

            self.session.request(Request('GET', path), _fb_done)

        def _auto_done(resp, err):
            if err:
                if err.status in (404, 405, 410, 501):
                    _fallback()
                else:
                    callback([], _failure_from_error(err))
                return
            try:
                candidates = parse_autocomplete_suggestions(resp)
                ranked = rank_suggestions(word, candidates)
                self._cache_suggestions(word, ranked)
                callback(ranked[:limit], None)
            except PixivSearchError as search_err:
                if search_err.endpoint_unavailable:
                    _fallback()
                else:
                    callback([], search_err.failure)

        self.session.request(Request('GET', autocomplete_path(word), response_type='raw_json'), _auto_done)

    def _cache_suggestions(self, word: str, ranked: list[PixivTagSuggestion]):
        self._suggest_cache[word] = (ranked, int(time.monotonic() * 1000) + CACHE_MS)
        if len(self._suggest_cache) > MAX_CACHE_ENTRIES:
            self._suggest_cache.popitem(last=False)

    def search_wallpapers(self, selected_tags: list[str], raw_query: str, callback):
        tags = list(dict.fromkeys(t for t in (selected_tags or []) if t and t.strip()))
        raw = (raw_query or '').strip()
        if len(tags) > MAX_TAGS or any(len(t) > MAX_TEXT for t in tags) or (not tags and (not raw or len(raw) > MAX_TEXT)):
            callback(PixivWallpaperSearchResult([], PixivWallpaperSearchEnd.FAILED,
                                                PixivSearchFailure(PixivSearchFailureKind.INVALID_INPUT)))
            return
        plan_word, plan_match = (raw, PixivTagMatch.FUZZY) if not tags else plan_selected_tag_query(tags)
        matches: dict[str, PixivWallpaperCandidate] = {}
        state = {'received': 0}

        def _finish(end: PixivWallpaperSearchEnd, failure: PixivSearchFailure | None = None):
            ordered = sorted(matches.values(), key=wallpaper_score, reverse=True)[:MAX_WORKS]
            callback(PixivWallpaperSearchResult(ordered, end, failure))

        def _fetch_page(page: int):
            path = illustrations_path(plan_word, plan_match, page)

            def _page_done(resp, err):
                if err:
                    _finish(PixivWallpaperSearchEnd.FAILED, _failure_from_error(err))
                    return
                try:
                    rows, total, _ = parse_illustration_page(resp)
                except PixivSearchError as search_err:
                    _finish(PixivWallpaperSearchEnd.FAILED, search_err.failure)
                    return
                for work in rows:
                    cand = parse_candidate(work)
                    if cand is None:
                        continue
                    if all(t in cand.artwork.tags for t in tags):
                        matches.setdefault(cand.artwork.id, cand)
                state['received'] += len(rows)
                if len(matches) >= MAX_WORKS:
                    _finish(PixivWallpaperSearchEnd.FULL)
                elif len(rows) == 0 or (total is not None and state['received'] >= total):
                    _finish(PixivWallpaperSearchEnd.EXHAUSTED)
                elif page >= MAX_PAGES:
                    _finish(PixivWallpaperSearchEnd.PAGE_LIMIT)
                else:
                    _fetch_page(page + 1)

            self.session.request(Request('GET', path), _page_done)

        _fetch_page(1)

    # ------------------------------------------------------------------
    # Author Fuzzy Search & Profile
    # ------------------------------------------------------------------

    def search_authors(self, keyword: str, page: int, callback):
        trimmed = (keyword or '').strip()
        if not trimmed or len(trimmed) > MAX_TEXT:
            callback(None, '请输入有效的作者名称。')
            return
        encoded = encode_pixiv_segment(trimmed)
        p = max(1, int(page))
        path = f'/ajax/search/users/{encoded}?nick={encoded}&s_mode=s_usr&p={p}&lang=zh'

        def _fallback():
            fb_path = illustrations_path(trimmed, PixivTagMatch.FUZZY, 1)

            def _fb_done(resp, err):
                if err or not resp or resp.get('error'):
                    callback({'items': [], 'has_more': False}, None)
                    return
                body = resp.get('body') or {}
                block = body.get('illust') or body.get('illustManga') or {}
                rows = block.get('data') or []
                seen: set[str] = set()
                needle = trimmed.lower()
                items: list[PixivAuthorSummary] = []
                for w in rows:
                    if not isinstance(w, dict):
                        continue
                    uid = str(w.get('userId', ''))
                    name = str(w.get('userName', ''))
                    if not ID_RE.match(uid) or uid in seen:
                        continue
                    seen.add(uid)
                    avatar = str(w.get('profileImageUrl', ''))
                    avatar = avatar if is_pixiv_media_url(avatar) else ''
                    thumb = str(w.get('url', ''))
                    samples = (thumb,) if is_pixiv_media_url(thumb) else ()
                    if needle in name.lower() or len(items) < 12:
                        items.append(PixivAuthorSummary(uid, name[:120], avatar, '', samples))
                callback({'items': items, 'has_more': False}, None)

            self.session.request(Request('GET', fb_path), _fb_done)

        def _done(resp, err):
            if err:
                if err.status in (401, 403, 429):
                    callback(None, str(err))
                elif p == 1:
                    _fallback()
                else:
                    callback({'items': [], 'has_more': False}, None)
                return
            body = (resp or {}).get('body') or {}
            users_field = body.get('users')
            if isinstance(users_field, list):
                users_arr = users_field
            elif isinstance(users_field, dict) and isinstance(users_field.get('data'), list):
                users_arr = users_field['data']
            elif isinstance(body.get('user'), list):
                users_arr = body['user']
            else:
                users_arr = []
            items: list[PixivAuthorSummary] = []
            for u in users_arr:
                if not isinstance(u, dict):
                    continue
                uid = str(u.get('userId') or u.get('id') or '')
                if not ID_RE.match(uid):
                    continue
                avatar = next(
                    (str(u.get(k, '')) for k in ('imageBig', 'image', 'profileImg') if is_pixiv_media_url(str(u.get(k, '')))),
                    '',
                )
                samples = []
                for s in (u.get('illusts') or [])[:3]:
                    if isinstance(s, dict) and is_pixiv_media_url(str(s.get('url', ''))):
                        samples.append(str(s['url']))
                items.append(
                    PixivAuthorSummary(
                        user_id=uid,
                        name=str(u.get('userName') or u.get('name') or '')[:120],
                        avatar_url=avatar,
                        comment=strip_html(str(u.get('comment', '')))[:220],
                        sample_thumbs=tuple(samples),
                    )
                )
            if not items and p == 1:
                _fallback()
                return
            total = body.get('total', -1)
            has_more = len(users_arr) >= 10 and (total < 0 or p * len(users_arr) < total)
            callback({'items': items, 'has_more': has_more}, None)

        self.session.request(Request('GET', path), _done)

    def fetch_author_profile(self, user_id: str, callback):
        if not ID_RE.match(user_id):
            callback(None, '作者 ID 无效。')
            return

        def _user_done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '无法加载作者主页'))
                return
            body = resp.get('body') or {}

            def _all_done(all_resp, all_err):
                if all_err or not all_resp or all_resp.get('error'):
                    callback(None, str(all_err or (all_resp or {}).get('message') or '无法读取作者作品列表'))
                    return
                all_body = all_resp.get('body') or {}
                avatar = next(
                    (str(body.get(k, '')) for k in ('imageBig', 'image') if is_pixiv_media_url(str(body.get(k, '')))),
                    '',
                )
                bg_obj = body.get('background')
                bg = str(bg_obj.get('url', '')) if isinstance(bg_obj, dict) else ''
                bg = bg if is_pixiv_media_url(bg) else ''
                profile = PixivAuthorProfile(
                    user_id=user_id,
                    name=str(body.get('name', ''))[:120],
                    avatar_url=avatar,
                    background_url=bg,
                    comment=strip_html(str(body.get('comment', '')))[:600],
                    following=int(body.get('following', 0) or 0),
                    illust_ids=_extract_sorted_ids(all_body.get('illusts')),
                    novel_ids=_extract_sorted_ids(all_body.get('novels')),
                )
                callback(profile, None)

            self.session.request(Request('GET', f'/ajax/user/{user_id}/profile/all?lang=zh'), _all_done)

        self.session.request(Request('GET', f'/ajax/user/{user_id}?full=1&lang=zh'), _user_done)

    def fetch_author_illusts(self, user_id: str, ids: list[str], callback):
        valid = [i for i in ids[:24] if ID_RE.match(i)]
        if not ID_RE.match(user_id) or not valid:
            callback([], None)
            return
        query = urlencode([('ids[]', i) for i in valid] + [('work_category', 'illust'), ('is_first_page', '1'), ('lang', 'zh')])

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '读取作者插画失败'))
                return
            works = ((resp.get('body') or {}).get('works')) or {}
            items: list[PixivWallpaperCandidate] = []
            for wid in valid:
                w = works.get(wid)
                if not isinstance(w, dict):
                    continue
                if w.get('illustType', -1) not in (0, 1) or w.get('isMasked') or (w.get('xRestrict', 0) or 0) != 0:
                    continue
                thumb = str(w.get('url', ''))
                if not is_pixiv_image_url(thumb):
                    continue
                bm = w.get('bookmarkData')
                bm_id = str(bm.get('id', '')) if isinstance(bm, dict) else ''
                tags = tuple(t for t in (w.get('tags') or []) if isinstance(t, str) and t.strip())
                artwork = PixivArtwork(
                    id=wid,
                    title=str(w.get('title', ''))[:250],
                    artist=str(w.get('userName', ''))[:250],
                    width=max(0, int(w.get('width', 0) or 0)),
                    height=max(0, int(w.get('height', 0) or 0)),
                    thumb_url=thumb,
                    tags=tags,
                    artist_id=str(w.get('userId', '')) or user_id,
                    bookmarked=isinstance(bm, dict),
                    bookmark_id=bm_id or None,
                )
                pc = int(w.get('pageCount', 1) or 1)
                items.append(PixivWallpaperCandidate(artwork, pc if pc > 0 else None, isinstance(bm, dict)))
            callback(items, None)

        self.session.request(Request('GET', f'/ajax/user/{user_id}/profile/illusts?{query}'), _done)

    def fetch_author_novels(self, user_id: str, ids: list[str], callback):
        valid = [i for i in ids[:24] if ID_RE.match(i)]
        if not ID_RE.match(user_id) or not valid:
            callback([], None)
            return
        query = urlencode([('ids[]', i) for i in valid] + [('lang', 'zh')])

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '读取作者小说失败'))
                return
            works = ((resp.get('body') or {}).get('works')) or {}
            items = [
                n for n in (_parse_novel_summary(works.get(nid), fallback_user_id=user_id) for nid in valid)
                if n is not None
            ]
            callback(items, None)

        self.session.request(Request('GET', f'/ajax/user/{user_id}/profile/novels?{query}'), _done)

    # ------------------------------------------------------------------
    # Novels Search & Reader Detail
    # ------------------------------------------------------------------

    def search_novels(self, keyword: str, page: int, callback):
        trimmed = (keyword or '').strip()
        if not trimmed or len(trimmed) > MAX_TEXT:
            callback(None, '请输入有效的小说搜索关键词。')
            return
        encoded = encode_pixiv_segment(trimmed)
        p = max(1, int(page))
        path = f'/ajax/search/novels/{encoded}?word={encoded}&order=date_d&mode=safe&p={p}&s_mode=s_tag&lang=zh'

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '小说搜索失败'))
                return
            block = ((resp.get('body') or {}).get('novel')) or {}
            data = block.get('data') or []
            items = [n for n in (_parse_novel_summary(w) for w in data) if n is not None]
            total = block.get('total', -1)
            has_more = len(data) > 0 and (p * len(data) < total if isinstance(total, int) and total >= 0 else len(data) >= 20)
            callback({'items': items, 'has_more': has_more}, None)

        self.session.request(Request('GET', path), _done)

    def fetch_novel_detail(self, novel_id: str, callback):
        if not ID_RE.match(novel_id):
            callback(None, '小说 ID 无效。')
            return

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '无法读取小说正文'))
                return
            body = resp.get('body') or {}
            raw_tags = (body.get('tags') or {}).get('tags') or []
            tags = tuple(str(t.get('tag', ''))[:80] for t in raw_tags[:30] if isinstance(t, dict) and t.get('tag'))
            bm = body.get('bookmarkData')
            cover = str(body.get('coverUrl', ''))
            cover = cover if is_pixiv_media_url(cover) else ''
            content = str(body.get('content', ''))
            callback(
                PixivNovelDetail(
                    id=novel_id,
                    title=str(body.get('title', ''))[:250],
                    artist=str(body.get('userName', ''))[:120],
                    artist_id=str(body.get('userId', ''))[:32],
                    description=strip_html(str(body.get('description', '')))[:1200],
                    content=content,
                    cover_url=cover,
                    text_count=int(body.get('characterCount', len(content)) or len(content)),
                    tags=tags,
                    bookmarked=isinstance(bm, dict),
                    bookmark_id=str(bm.get('id', '')) if isinstance(bm, dict) else None,
                ),
                None,
            )

        self.session.request(Request('GET', f'/ajax/novel/{novel_id}?lang=zh'), _done)

    # ------------------------------------------------------------------
    # Direct Bookmark & Unbookmark (Illustrations & Novels)
    # ------------------------------------------------------------------

    def bookmark_illust(self, illust_id: str, private: bool, callback):
        if not self._require_login(callback):
            return
        if not ID_RE.match(illust_id):
            callback(None, '作品 ID 无效。')
            return
        payload = {'illust_id': illust_id, 'restrict': 1 if private else 0, 'comment': '', 'tags': []}

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '收藏作品失败'))
                return
            body = resp.get('body')
            bm_id = str(body.get('last_bookmark_id', '')) if isinstance(body, dict) else ''
            callback(bm_id or None, None)

        self.session.request(Request('POST', '/ajax/illusts/bookmarks/add', payload), _done)

    def unbookmark_illust(self, illust_id: str, bookmark_id: str | None, callback):
        if not self._require_login(callback):
            return
        if not ID_RE.match(illust_id):
            callback(None, '作品 ID 无效。')
            return

        def _delete(resolved_id: str):
            def _done(resp, err):
                if err or (resp and resp.get('error')):
                    callback(False, str(err or (resp or {}).get('message') or '取消收藏失败'))
                    return
                callback(True, None)

            self.session.request(Request('POST', '/ajax/illusts/bookmarks/delete', {'bookmark_id': resolved_id}, 'form'), _done)

        if bookmark_id:
            _delete(bookmark_id)
            return

        def _detail_done(info, err):
            if err or not info:
                callback(False, str(err or '无法读取收藏记录'))
                return
            if not info.get('bookmark_id'):
                callback(True, None)
                return
            _delete(info['bookmark_id'])

        self.fetch_detail(illust_id, _detail_done)

    def bookmark_novel(self, novel_id: str, private: bool, callback):
        if not self._require_login(callback):
            return
        if not ID_RE.match(novel_id):
            callback(None, '小说 ID 无效。')
            return
        payload = {'novel_id': novel_id, 'restrict': 1 if private else 0, 'comment': '', 'tags': []}

        def _done(resp, err):
            if err or not resp or resp.get('error'):
                callback(None, str(err or (resp or {}).get('message') or '收藏小说失败'))
                return
            body = resp.get('body')
            bm_id = str(body.get('last_bookmark_id', '')) if isinstance(body, dict) else (str(body) if isinstance(body, str) else '')
            callback(bm_id or None, None)

        self.session.request(Request('POST', '/ajax/novels/bookmarks/add', payload), _done)

    def unbookmark_novel(self, novel_id: str, bookmark_id: str | None, callback):
        if not self._require_login(callback):
            return
        if not ID_RE.match(novel_id):
            callback(None, '小说 ID 无效。')
            return

        def _delete(resolved_id: str):
            def _done(resp, err):
                if err or (resp and resp.get('error')):
                    callback(False, str(err or (resp or {}).get('message') or '取消小说收藏失败'))
                    return
                callback(True, None)

            self.session.request(Request('POST', '/ajax/novels/bookmarks/delete', {'del': '1', 'book_id': resolved_id}, 'form'), _done)

        if bookmark_id:
            _delete(bookmark_id)
            return

        def _detail_done(detail, err):
            if err or not detail:
                callback(False, str(err or '无法读取小说收藏状态'))
                return
            if not detail.bookmark_id:
                callback(True, None)
                return
            _delete(detail.bookmark_id)

        self.fetch_novel_detail(novel_id, _detail_done)
