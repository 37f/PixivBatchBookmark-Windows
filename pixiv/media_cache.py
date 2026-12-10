"""Asynchronous Pixiv image fetcher with tiered LRU caches and automatic proxy support."""

from __future__ import annotations

from collections import OrderedDict
from typing import Callable

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from pixiv.tag_search import is_pixiv_media_url

MAX_THUMB_BYTES = 5 * 1024 * 1024
MAX_ORIGINAL_BYTES = 32 * 1024 * 1024
THUMB_CACHE_MAX_ITEMS = 160
ORIGINAL_CACHE_MAX_ITEMS = 8


class MediaCache(QObject):
    """Fetches verified i.pximg.net images with Pixiv Referer and isolated thumb/original caches."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._manager = QNetworkAccessManager(self)
        self._thumb_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._original_cache: OrderedDict[str, bytes] = OrderedDict()
        self._inflight: dict[tuple[str, bool], list[Callable]] = {}
        self._generation = 0

    def clear(self):
        self._generation += 1
        self._thumb_cache.clear()
        self._original_cache.clear()

    def cached_pixmap(self, url: str) -> QPixmap | None:
        pix = self._thumb_cache.get(url)
        if pix is not None:
            self._thumb_cache.move_to_end(url)
        return pix

    def cached_original_bytes(self, url: str) -> bytes | None:
        raw = self._original_cache.get(url)
        if raw is not None:
            self._original_cache.move_to_end(url)
        return raw

    def load_pixmap(self, url: str, callback: Callable[[QPixmap | None], None]):
        if not is_pixiv_media_url(url):
            callback(None)
            return
        cached = self.cached_pixmap(url)
        if cached is not None:
            callback(cached)
            return
        self._fetch(url, original=False, callback=callback)

    def load_original(self, url: str, callback: Callable[[bytes | None, str | None], None]):
        if not is_pixiv_media_url(url):
            callback(None, '图片地址无效。')
            return
        cached = self.cached_original_bytes(url)
        if cached is not None:
            callback(cached, None)
            return
        self._fetch(url, original=True, callback=callback)

    def _fetch(self, url: str, original: bool, callback: Callable):
        key = (url, original)
        if key in self._inflight:
            self._inflight[key].append(callback)
            return
        self._inflight[key] = [callback]
        generation = self._generation
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b'Referer', b'https://www.pixiv.net/')
        req.setRawHeader(b'Accept', b'image/jpeg,image/png,image/webp,image/gif')
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        reply = self._manager.get(req)
        max_bytes = MAX_ORIGINAL_BYTES if original else MAX_THUMB_BYTES

        def _on_finished():
            callbacks = self._inflight.pop(key, [])
            try:
                if reply.error() != QNetworkReply.NetworkError.NoError:
                    msg = f'图片加载失败（{reply.errorString()}）'
                    for cb in callbacks:
                        cb(None, msg) if original else cb(None)
                    return
                raw = bytes(reply.readAll())
                if not raw or len(raw) > max_bytes:
                    msg = '图片过大或内容为空。'
                    for cb in callbacks:
                        cb(None, msg) if original else cb(None)
                    return
                if original:
                    if generation == self._generation:
                        self._original_cache[url] = raw
                        if len(self._original_cache) > ORIGINAL_CACHE_MAX_ITEMS:
                            self._original_cache.popitem(last=False)
                    for cb in callbacks:
                        cb(raw, None)
                else:
                    pix = QPixmap()
                    if not pix.loadFromData(raw):
                        for cb in callbacks:
                            cb(None)
                        return
                    if generation == self._generation:
                        self._thumb_cache[url] = pix
                        if len(self._thumb_cache) > THUMB_CACHE_MAX_ITEMS:
                            self._thumb_cache.popitem(last=False)
                    for cb in callbacks:
                        cb(pix)
            finally:
                reply.deleteLater()

        reply.finished.connect(_on_finished)
