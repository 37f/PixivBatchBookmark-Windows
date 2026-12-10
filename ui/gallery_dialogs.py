"""Redesigned cinema-grade dialogs: HD Artwork Preview, Author Profile, and Editorial Novel Reader."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget,
)

from pixiv.gallery import PixivAuthorProfile, PixivNovel, PixivNovelDetail, format_pixiv_novel_text
from pixiv.tag_search import PixivArtwork, PixivWallpaperCandidate
from ui.components import FlowLayout, RoundedImageWidget, SegmentedControl, make_glass_card


class _ZoomScrollArea(QScrollArea):
    """Cinema stage supporting Ctrl+Wheel zoom, horizontal drag-swipe, and wheel page flipping."""

    zoom_delta = Signal(float)
    swipe_page = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_origin_x: float | None = None
        self._drag_origin_y: float | None = None
        self._last_wheel_flip_ms: float = 0.0
        self.swipe_enabled: bool = False
        self.can_drag_swipe: bool = True

    def set_swipe_mode(self, multi_page: bool, zoomed: bool):
        self.swipe_enabled = multi_page
        self.can_drag_swipe = multi_page and not zoomed
        if self.can_drag_swipe:
            self.viewport().setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        else:
            self.viewport().unsetCursor()

    def mousePressEvent(self, event):
        if self.can_drag_swipe and event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            self._drag_origin_x = pos.x()
            self._drag_origin_y = pos.y()
            self.viewport().setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_origin_x is not None and event.button() == Qt.MouseButton.LeftButton:
            dx = event.position().x() - self._drag_origin_x
            dy = event.position().y() - (self._drag_origin_y or 0.0)
            self._drag_origin_x = None
            self._drag_origin_y = None
            if self.can_drag_swipe:
                self.viewport().setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            if abs(dx) >= 54 and abs(dx) > abs(dy) * 1.25:
                # Drag left -> next page (+1); drag right -> previous page (-1)
                self.swipe_page.emit(1 if dx < 0 else -1)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = 1.15 if event.angleDelta().y() > 0 else (1.0 / 1.15)
            self.zoom_delta.emit(delta)
            event.accept()
            return
        if self.swipe_enabled and self.can_drag_swipe:
            ad = event.angleDelta()
            pd = event.pixelDelta()
            primary = ad.x() if abs(ad.x()) > abs(ad.y()) else ad.y()
            if primary == 0:
                primary = pd.x() if abs(pd.x()) > abs(pd.y()) else pd.y()
            if abs(primary) >= 24:
                now = time.monotonic() * 1000.0
                if now - self._last_wheel_flip_ms >= 220.0:
                    self._last_wheel_flip_ms = now
                    # Scroll down / swipe left -> next (+1); scroll up / swipe right -> prev (-1)
                    self.swipe_page.emit(1 if primary < 0 else -1)
                event.accept()
                return
        super().wheelEvent(event)


class ArtworkPreviewDialog(QDialog):
    """Cinema-grade multi-page HD original artwork viewer with zoom, wallpaper apply, bookmark, and batch queue."""

    wallpaper_applied = Signal()
    open_author_requested = Signal(str, str)
    stage_batch_requested = Signal(str)
    bookmark_changed = Signal(str, bool, str)

    def __init__(self, artwork: PixivArtwork, gallery, media_cache, library, is_bookmarked: bool, parent=None):
        super().__init__(parent)
        self.artwork = artwork
        self.gallery = gallery
        self.media_cache = media_cache
        self.library = library
        self.is_bookmarked = is_bookmarked
        self.bookmark_id = artwork.bookmark_id
        self.pages: list[dict] = []
        self.current_page = 0
        self.zoom_factor = 1.0
        self._current_pixmap: QPixmap | None = None
        self._current_raw: bytes | None = None
        self._resolved_artist_id = artwork.artist_id
        self._resolved_artist = artwork.artist

        self.setWindowTitle(f'作品预览 · {artwork.title or artwork.id}')
        self.resize(1160, 800)
        self._build_ui()
        self._bind_shortcuts()
        self._load_initial()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # Left cinema stage
        stage_col = QVBoxLayout()
        stage_col.setSpacing(10)

        stage_top = QFrame()
        stage_top.setObjectName('topCapsule')
        st_lay = QHBoxLayout(stage_top)
        st_lay.setContentsMargins(14, 6, 14, 6)
        self.page_badge = QLabel('1 / 1')
        self.page_badge.setObjectName('versionPill')
        self.status_badge = QLabel('正在加载原图…')
        self.status_badge.setObjectName('muted')
        st_lay.addWidget(self.page_badge)
        st_lay.addWidget(self.status_badge)
        st_lay.addStretch()
        self.zoom_out_btn = QPushButton('−')
        self.zoom_out_btn.setObjectName('pillBtn')
        self.zoom_out_btn.setFixedWidth(34)
        self.zoom_out_btn.clicked.connect(lambda: self._set_zoom(self.zoom_factor / 1.25))
        self.zoom_fit_btn = QPushButton('100%')
        self.zoom_fit_btn.setObjectName('pillBtn')
        self.zoom_fit_btn.clicked.connect(lambda: self._set_zoom(1.0))
        self.zoom_in_btn = QPushButton('+')
        self.zoom_in_btn.setObjectName('pillBtn')
        self.zoom_in_btn.setFixedWidth(34)
        self.zoom_in_btn.clicked.connect(lambda: self._set_zoom(self.zoom_factor * 1.25))
        for b in (self.zoom_out_btn, self.zoom_fit_btn, self.zoom_in_btn):
            st_lay.addWidget(b)
        stage_col.addWidget(stage_top)

        self.scroll = _ZoomScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setStyleSheet('QScrollArea { background: #0b0b0f; border-radius: 16px; border: 1px solid rgba(255,255,255,28); }')
        self.scroll.zoom_delta.connect(lambda factor: self._set_zoom(self.zoom_factor * factor))
        self.scroll.swipe_page.connect(self._go_page)
        self.image_label = QLabel('正在加载原图…')
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet('color: #b8b4ae; background: transparent;')
        self.scroll.setWidget(self.image_label)
        stage_col.addWidget(self.scroll, 1)

        # Horizontal multi-page thumbnail filmstrip (auto-shown when artwork has >1 images)
        self.filmstrip_scroll = QScrollArea()
        self.filmstrip_scroll.setWidgetResizable(True)
        self.filmstrip_scroll.setFixedHeight(86)
        self.filmstrip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.filmstrip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.filmstrip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.filmstrip_scroll.viewport().setAutoFillBackground(False)
        self.filmstrip_host = QWidget()
        self.filmstrip_host.setObjectName('scrollPage')
        self.filmstrip_lay = QHBoxLayout(self.filmstrip_host)
        self.filmstrip_lay.setContentsMargins(2, 4, 2, 4)
        self.filmstrip_lay.setSpacing(8)
        self.filmstrip_scroll.setWidget(self.filmstrip_host)
        self.filmstrip_scroll.setVisible(False)
        self._filmstrip_items: list[tuple[QFrame, RoundedImageWidget]] = []
        stage_col.addWidget(self.filmstrip_scroll)

        pager_bar = QHBoxLayout()
        self.prev_btn = QPushButton('← 上一页')
        self.prev_btn.setObjectName('pillBtn')
        self.prev_btn.clicked.connect(lambda: self._go_page(-1))
        self.next_btn = QPushButton('下一页 →')
        self.next_btn.setObjectName('pillBtn')
        self.next_btn.clicked.connect(lambda: self._go_page(1))
        hint = QLabel('多图可左右拖拽 / 滚轮滑动 / ← → 切页 · Ctrl + 滚轮缩放 · Esc 关闭')
        hint.setObjectName('subtle')
        pager_bar.addWidget(self.prev_btn)
        pager_bar.addWidget(self.next_btn)
        pager_bar.addStretch()
        pager_bar.addWidget(hint)
        stage_col.addLayout(pager_bar)
        root.addLayout(stage_col, 3)

        # Right inspector glass card
        side, side_lay = make_glass_card(margins=(16, 16, 16, 16), spacing=10)
        side.setFixedWidth(320)

        self.title_label = QLabel(self.artwork.title or f'作品 {self.artwork.id}')
        self.title_label.setObjectName('sectionTitle')
        self.title_label.setWordWrap(True)
        side_lay.addWidget(self.title_label)

        self.author_btn = QPushButton(f'画师 · {self.artwork.artist or "Pixiv"}  ›')
        self.author_btn.setObjectName('softAccent')
        self.author_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.author_btn.clicked.connect(self._open_author)
        side_lay.addWidget(self.author_btn)

        self.meta_label = QLabel(f'PID {self.artwork.id}  ·  {self.artwork.width} × {self.artwork.height}')
        self.meta_label.setObjectName('muted')
        side_lay.addWidget(self.meta_label)

        self.apply_btn = QPushButton('设为应用壁纸')
        self.apply_btn.setObjectName('primary')
        self.apply_btn.setMinimumHeight(38)
        self.apply_btn.clicked.connect(self._apply_wallpaper)
        side_lay.addWidget(self.apply_btn)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.bookmark_btn = QPushButton('取消收藏' if self.is_bookmarked else '收藏作品')
        self.bookmark_btn.clicked.connect(self._toggle_bookmark)
        self.stage_btn = QPushButton('加入批量队列')
        self.stage_btn.clicked.connect(self._stage_to_batch)
        action_row.addWidget(self.bookmark_btn, 1)
        action_row.addWidget(self.stage_btn, 1)
        side_lay.addLayout(action_row)

        div = QFrame()
        div.setObjectName('dividerLine')
        side_lay.addWidget(div)

        self.caption_view = QTextBrowser()
        self.caption_view.setOpenExternalLinks(False)
        self.caption_view.setPlaceholderText('作品简介加载中…')
        side_lay.addWidget(self.caption_view, 1)

        self.tags_host = QWidget()
        self.tags_flow = FlowLayout(self.tags_host, spacing=6)
        side_lay.addWidget(self.tags_host)

        close_btn = QPushButton('关闭预览')
        close_btn.setObjectName('ghost')
        close_btn.clicked.connect(self.accept)
        side_lay.addWidget(close_btn)
        root.addWidget(side, 0)

        self._update_tags(list(self.artwork.tags))
        self._update_pager_buttons()

    def _bind_shortcuts(self):
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=lambda: self._go_page(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=lambda: self._go_page(1))
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.accept)

    def _load_initial(self):
        cached = self.media_cache.cached_pixmap(self.artwork.thumb_url)
        if cached is not None:
            self._current_pixmap = cached
            self._render_pixmap()

        def _pages_done(pages, err):
            if not self.isVisible():
                return
            if err or not pages:
                self.status_badge.setText(str(err or '原图页读取失败'))
                return
            self.pages = pages
            self.current_page = 0
            self._rebuild_filmstrip()
            self._update_pager_buttons()
            self._load_page(0)

        def _detail_done(info, err):
            if not self.isVisible() or err or not info:
                return
            if info.get('artist_id'):
                self._resolved_artist_id = info['artist_id']
            if info.get('artist'):
                self._resolved_artist = info['artist']
                self.author_btn.setText(f'画师 · {self._resolved_artist}  ›')
            if info.get('bookmark_id'):
                self.bookmark_id = info['bookmark_id']
            if info.get('width') and info.get('height'):
                self.meta_label.setText(f'PID {self.artwork.id}  ·  {info["width"]} × {info["height"]}')
            self.caption_view.setPlainText(info.get('caption') or '（无作品简介）')
            if info.get('tags'):
                self._update_tags(info['tags'])

        self.gallery.fetch_pages(self.artwork.id, _pages_done)
        self.gallery.fetch_detail(self.artwork.id, _detail_done)

    def _update_tags(self, tags: list[str]):
        while self.tags_flow.count():
            item = self.tags_flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for t in tags[:10]:
            lbl = QLabel(f'#{t}')
            lbl.setObjectName('statMuted')
            self.tags_flow.addWidget(lbl)

    def _rebuild_filmstrip(self):
        while self.filmstrip_lay.count():
            item = self.filmstrip_lay.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().setParent(None)
                item.widget().deleteLater()
        self._filmstrip_items.clear()
        multi = len(self.pages) > 1
        self.filmstrip_scroll.setVisible(multi)
        if not multi:
            return
        for idx, page in enumerate(self.pages):
            frame = QFrame()
            frame.setFixedSize(72, 72)
            fl = QVBoxLayout(frame)
            fl.setContentsMargins(3, 3, 3, 3)
            thumb = RoundedImageWidget(radius=8, placeholder_text=f'P{idx + 1}', clickable=True)
            thumb.set_badge(f'{idx + 1}')
            thumb.clicked.connect(lambda i=idx: self._jump_page(i))
            fl.addWidget(thumb)
            self.filmstrip_lay.addWidget(frame)
            self._filmstrip_items.append((frame, thumb))
            preview_url = page.get('preview') or ''
            if preview_url:
                cached = self.media_cache.cached_pixmap(preview_url)
                if cached is not None:
                    thumb.set_pixmap(cached)
                else:
                    def _set_t(pix, target=thumb):
                        try:
                            if pix is not None and self.isVisible():
                                target.set_pixmap(pix)
                        except RuntimeError:
                            pass
                    self.media_cache.load_pixmap(preview_url, _set_t)
        self.filmstrip_lay.addStretch()
        self._highlight_filmstrip()

    def _highlight_filmstrip(self):
        for idx, (frame, _) in enumerate(self._filmstrip_items):
            if idx == self.current_page:
                frame.setStyleSheet('QFrame { border: 2px solid #d4a67c; border-radius: 10px; background: rgba(212,166,124,42); }')
                self.filmstrip_scroll.ensureWidgetVisible(frame, 24, 0)
            else:
                frame.setStyleSheet('QFrame { border: 1px solid rgba(255,255,255,28); border-radius: 10px; background: transparent; }')

    def _update_pager_buttons(self):
        total = max(1, len(self.pages))
        self.page_badge.setText(f'{self.current_page + 1} / {total}')
        self.prev_btn.setEnabled(self.current_page > 0)
        self.next_btn.setEnabled(self.current_page + 1 < len(self.pages))
        self.scroll.set_swipe_mode(len(self.pages) > 1, self.zoom_factor > 1.02)
        self._highlight_filmstrip()

    def _jump_page(self, target: int):
        if 0 <= target < len(self.pages) and target != self.current_page:
            self.current_page = target
            self.zoom_factor = 1.0
            self.zoom_fit_btn.setText('100%')
            self._update_pager_buttons()
            self._load_page(target)

    def _go_page(self, delta: int):
        target = self.current_page + delta
        if 0 <= target < len(self.pages):
            self._jump_page(target)

    def _load_page(self, idx: int):
        page = self.pages[idx]
        self._current_raw = None
        self.status_badge.setText(f'加载第 {idx + 1} / {len(self.pages)} 张原图中…' if len(self.pages) > 1 else '加载原图中…')

        # Preload adjacent pages for instant swiping
        for adj in (idx + 1, idx - 1):
            if 0 <= adj < len(self.pages):
                adj_orig = self.pages[adj].get('original') or ''
                if adj_orig:
                    self.media_cache.load_original(adj_orig, lambda *_: None)

        def _orig_done(raw, err):
            if not self.isVisible() or self.current_page != idx:
                return
            if raw:
                pix = QPixmap()
                if pix.loadFromData(raw):
                    self._current_raw = raw
                    self._current_pixmap = pix
                    self.status_badge.setText(f'原图已就绪 · {pix.width()}×{pix.height()}')
                    self._render_pixmap()
                    return
            self.media_cache.load_pixmap(page['preview'], lambda p: self._apply_fallback_pixmap(idx, p, err))

        self.media_cache.load_original(page['original'], _orig_done)

    def _apply_fallback_pixmap(self, idx: int, pix: QPixmap | None, err: str | None):
        if not self.isVisible() or self.current_page != idx:
            return
        if pix is not None:
            self._current_pixmap = pix
            self.status_badge.setText('预览图（原图不可用）')
            self._render_pixmap()
        else:
            self.status_badge.setText(str(err or '图片加载失败'))

    def _set_zoom(self, value: float):
        self.zoom_factor = max(0.5, min(4.0, value))
        self.zoom_fit_btn.setText(f'{int(self.zoom_factor * 100)}%')
        self.scroll.set_swipe_mode(len(self.pages) > 1, self.zoom_factor > 1.02)
        self._render_pixmap()

    def _render_pixmap(self):
        if self._current_pixmap is None or self._current_pixmap.isNull():
            return
        vp = self.scroll.viewport().size()
        target_w = max(220, int((vp.width() - 24) * self.zoom_factor))
        target_h = max(220, int((vp.height() - 24) * self.zoom_factor))
        scaled = self._current_pixmap.scaled(
            target_w, target_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setPixmap(scaled)

    def showEvent(self, event):
        super().showEvent(event)
        self._render_pixmap()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render_pixmap()

    def _apply_wallpaper(self):
        if not self.pages:
            QMessageBox.information(self, '请稍候', '作品原图页尚未加载完成。')
            return
        page = self.pages[self.current_page]
        page_index = page['index']
        self.apply_btn.setEnabled(False)
        self.apply_btn.setText('正在保存壁纸…')

        def _save_raw(raw: bytes | None, err: str | None):
            self.apply_btn.setEnabled(True)
            self.apply_btn.setText('设为应用壁纸')
            if err or not raw:
                QMessageBox.warning(self, '设置壁纸失败', str(err or '原图下载失败'))
                return
            try:
                self.library.save(
                    raw_bytes=raw,
                    key=f'p-{self.artwork.id}-{page_index}',
                    title=self.artwork.title or f'Pixiv {self.artwork.id}',
                    artwork_id=self.artwork.id,
                    artist=self._resolved_artist,
                    artist_id=self._resolved_artist_id,
                )
                self.wallpaper_applied.emit()
                QMessageBox.information(self, '壁纸已更新', f'已将「{self.artwork.title or self.artwork.id}」设为应用壁纸。')
            except Exception as exc:
                QMessageBox.warning(self, '保存壁纸失败', str(exc))

        if self._current_raw:
            _save_raw(self._current_raw, None)
        else:
            self.media_cache.load_original(page['original'], _save_raw)

    def _toggle_bookmark(self):
        self.bookmark_btn.setEnabled(False)
        if self.is_bookmarked:
            def _done(ok, err):
                self.bookmark_btn.setEnabled(True)
                if err or not ok:
                    QMessageBox.warning(self, '取消收藏失败', str(err or '操作失败'))
                    return
                self.is_bookmarked = False
                self.bookmark_id = None
                self.bookmark_btn.setText('收藏作品')
                self.bookmark_changed.emit(self.artwork.id, False, '')

            self.gallery.unbookmark_illust(self.artwork.id, self.bookmark_id, _done)
        else:
            def _done(bm_id, err):
                self.bookmark_btn.setEnabled(True)
                if err:
                    QMessageBox.warning(self, '收藏失败', str(err))
                    return
                self.is_bookmarked = True
                self.bookmark_id = bm_id
                self.bookmark_btn.setText('取消收藏')
                self.bookmark_changed.emit(self.artwork.id, True, bm_id or '')

            self.gallery.bookmark_illust(self.artwork.id, False, _done)

    def _stage_to_batch(self):
        self.stage_batch_requested.emit(self.artwork.id)
        self.accept()

    def _open_author(self):
        if not self._resolved_artist_id:
            QMessageBox.information(self, '提示', '暂未获取到该作品的画师 ID。')
            return
        self.open_author_requested.emit(self._resolved_artist_id, self._resolved_artist)
        self.accept()


class NovelReaderDialog(QDialog):
    """Editorial long-form Pixiv Novel Reader with comfortable reading measure, typography controls & bookmarking."""

    open_author_requested = Signal(str, str)
    bookmark_changed = Signal(str, bool, str)

    def __init__(self, novel_id: str, gallery, is_bookmarked: bool, parent=None):
        super().__init__(parent)
        self.novel_id = novel_id
        self.gallery = gallery
        self.is_bookmarked = is_bookmarked
        self.bookmark_id: str | None = None
        self.detail: PixivNovelDetail | None = None
        self.font_pt = 12

        self.setWindowTitle(f'小说阅读 · {novel_id}')
        self.resize(860, 760)
        self._build_ui()
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.accept)
        self._load()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        top = QFrame()
        top.setObjectName('topCapsule')
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 8, 14, 8)
        self.title_label = QLabel('正在加载小说…')
        self.title_label.setObjectName('sectionTitle')
        self.title_label.setWordWrap(True)
        tl.addWidget(self.title_label, 1)

        self.smaller_btn = QPushButton('A-')
        self.smaller_btn.setObjectName('pillBtn')
        self.smaller_btn.setFixedWidth(40)
        self.smaller_btn.clicked.connect(lambda: self._change_font(-1))
        self.larger_btn = QPushButton('A+')
        self.larger_btn.setObjectName('pillBtn')
        self.larger_btn.setFixedWidth(40)
        self.larger_btn.clicked.connect(lambda: self._change_font(1))
        self.bookmark_btn = QPushButton('取消收藏' if self.is_bookmarked else '收藏小说')
        self.bookmark_btn.setObjectName('primary' if not self.is_bookmarked else 'softAccent')
        self.bookmark_btn.clicked.connect(self._toggle_bookmark)
        tl.addWidget(self.smaller_btn)
        tl.addWidget(self.larger_btn)
        tl.addWidget(self.bookmark_btn)
        root.addWidget(top)

        meta_row = QHBoxLayout()
        self.author_btn = QPushButton('作者')
        self.author_btn.setObjectName('softAccent')
        self.author_btn.setEnabled(False)
        self.author_btn.clicked.connect(self._open_author)
        self.meta_label = QLabel('')
        self.meta_label.setObjectName('muted')
        meta_row.addWidget(self.author_btn)
        meta_row.addWidget(self.meta_label, 1)
        root.addLayout(meta_row)

        self.reader = QTextBrowser()
        self.reader.setOpenExternalLinks(False)
        self.reader.setStyleSheet('QTextBrowser { padding: 22px 28px; line-height: 1.75; }')
        self._apply_reader_font()
        root.addWidget(self.reader, 1)

        bottom = QHBoxLayout()
        self.tags_label = QLabel('')
        self.tags_label.setObjectName('muted')
        self.tags_label.setWordWrap(True)
        bottom.addWidget(self.tags_label, 1)
        close_btn = QPushButton('关闭阅读器')
        close_btn.setObjectName('pillBtn')
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        root.addLayout(bottom)

    def _apply_reader_font(self):
        font = self.reader.font()
        font.setPointSize(self.font_pt)
        self.reader.setFont(font)

    def _change_font(self, delta: int):
        self.font_pt = max(9, min(22, self.font_pt + delta))
        self._apply_reader_font()

    def _load(self):
        def _done(detail: PixivNovelDetail | None, err: str | None):
            if not self.isVisible():
                return
            if err or detail is None:
                self.title_label.setText('读取失败')
                self.reader.setPlainText(str(err or '无法读取小说正文'))
                return
            self.detail = detail
            self.setWindowTitle(f'小说阅读 · {detail.title or detail.id}')
            self.title_label.setText(detail.title or f'小说 {detail.id}')
            self.author_btn.setText(f'作者 · {detail.artist or "Pixiv"}  ›')
            self.author_btn.setEnabled(bool(detail.artist_id))
            self.meta_label.setText(f'{detail.text_count} 字')
            if detail.bookmark_id:
                self.bookmark_id = detail.bookmark_id
            if detail.bookmarked and not self.is_bookmarked:
                self.is_bookmarked = True
                self.bookmark_btn.setText('取消收藏')
                self.bookmark_changed.emit(self.novel_id, True, detail.bookmark_id or '')
            self.tags_label.setText('  '.join(f'#{t}' for t in detail.tags[:12]))
            intro = f'【简介】\n{detail.description}\n\n' + '─' * 32 + '\n\n' if detail.description else ''
            body = format_pixiv_novel_text(detail.content) or '（该小说暂无正文内容）'
            self.reader.setPlainText(intro + body)

        self.gallery.fetch_novel_detail(self.novel_id, _done)

    def _toggle_bookmark(self):
        self.bookmark_btn.setEnabled(False)
        if self.is_bookmarked:
            def _done(ok, err):
                self.bookmark_btn.setEnabled(True)
                if err or not ok:
                    QMessageBox.warning(self, '取消收藏失败', str(err or '操作失败'))
                    return
                self.is_bookmarked = False
                self.bookmark_id = None
                self.bookmark_btn.setText('收藏小说')
                self.bookmark_changed.emit(self.novel_id, False, '')

            self.gallery.unbookmark_novel(self.novel_id, self.bookmark_id, _done)
        else:
            def _done(bm_id, err):
                self.bookmark_btn.setEnabled(True)
                if err:
                    QMessageBox.warning(self, '收藏失败', str(err))
                    return
                self.is_bookmarked = True
                self.bookmark_id = bm_id
                self.bookmark_btn.setText('取消收藏')
                self.bookmark_changed.emit(self.novel_id, True, bm_id or '')

            self.gallery.bookmark_novel(self.novel_id, False, _done)

    def _open_author(self):
        if self.detail and self.detail.artist_id:
            self.open_author_requested.emit(self.detail.artist_id, self.detail.artist)
            self.accept()


class AuthorProfileDialog(QDialog):
    """Author profile with circular avatar, bio card, segmented tabs, and cover artwork grid."""

    open_artwork_requested = Signal(object)
    open_novel_requested = Signal(str)
    artwork_bookmark_toggled = Signal(object)
    novel_bookmark_toggled = Signal(object)

    def __init__(self, author_id: str, initial_name: str, gallery, media_cache, bookmark_state_fn, parent=None):
        super().__init__(parent)
        self.author_id = author_id
        self.initial_name = initial_name
        self.gallery = gallery
        self.media_cache = media_cache
        self.bookmark_state_fn = bookmark_state_fn
        self.profile: PixivAuthorProfile | None = None
        self.active_tab = 0
        self.illust_items: list[PixivWallpaperCandidate] = []
        self.illust_offset = 0
        self.novel_items: list[PixivNovel] = []
        self.novel_offset = 0
        self._loading = False

        self.setWindowTitle(f'作者主页 · {initial_name or author_id}')
        self.resize(1040, 780)
        self._build_ui()
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.accept)
        self._load_profile()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        header, h_inner = make_glass_card(margins=(16, 14, 16, 14), spacing=0)
        h_row = QHBoxLayout()
        h_row.setSpacing(14)
        self.avatar = RoundedImageWidget(placeholder_text='画师', circle=True)
        self.avatar.setFixedSize(68, 68)
        h_row.addWidget(self.avatar)

        info = QVBoxLayout()
        info.setSpacing(3)
        self.name_label = QLabel(self.initial_name or f'作者 {self.author_id}')
        self.name_label.setObjectName('pageTitle')
        self.stats_label = QLabel(f'ID {self.author_id} · 正在加载主页…')
        self.stats_label.setObjectName('accentLabel')
        self.bio_label = QLabel('')
        self.bio_label.setObjectName('muted')
        self.bio_label.setWordWrap(True)
        info.addWidget(self.name_label)
        info.addWidget(self.stats_label)
        info.addWidget(self.bio_label)
        h_row.addLayout(info, 1)
        h_inner.addLayout(h_row)
        root.addWidget(header)

        bar = QHBoxLayout()
        self.tab_seg = SegmentedControl(['插画壁纸', '小说'], initial=0)
        self.tab_seg.changed.connect(self._switch_tab)
        bar.addWidget(self.tab_seg)
        bar.addStretch()
        self.load_more_btn = QPushButton('加载更多')
        self.load_more_btn.setObjectName('softAccent')
        self.load_more_btn.setVisible(False)
        self.load_more_btn.clicked.connect(self._load_more_current)
        bar.addWidget(self.load_more_btn)
        close_btn = QPushButton('关闭')
        close_btn.setObjectName('pillBtn')
        close_btn.clicked.connect(self.accept)
        bar.addWidget(close_btn)
        root.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        self.content_host = QWidget()
        self.content_host.setObjectName('scrollPage')
        self.content_host.setAutoFillBackground(False)
        self.content_layout = QVBoxLayout(self.content_host)
        self.content_layout.setContentsMargins(2, 2, 2, 12)
        self.content_layout.setSpacing(10)
        self.scroll.setWidget(self.content_host)
        root.addWidget(self.scroll, 1)

    def _load_profile(self):
        def _done(profile: PixivAuthorProfile | None, err: str | None):
            if not self.isVisible():
                return
            if err or profile is None:
                self.stats_label.setText(str(err or '加载作者主页失败'))
                return
            self.profile = profile
            name = profile.name or self.initial_name or f'作者 {self.author_id}'
            self.setWindowTitle(f'作者主页 · {name}')
            self.name_label.setText(name)
            self.stats_label.setText(f'ID {profile.user_id}  ·  插画 {len(profile.illust_ids)}  ·  小说 {len(profile.novel_ids)}')
            self.bio_label.setText(profile.comment[:240] if profile.comment else '')
            self.tab_seg.set_label(0, f'插画壁纸（{len(profile.illust_ids)}）')
            self.tab_seg.set_label(1, f'小说（{len(profile.novel_ids)}）')
            if profile.avatar_url:
                self.media_cache.load_pixmap(profile.avatar_url, lambda p: self.avatar.set_pixmap(p) if self.isVisible() else None)
            if profile.illust_ids:
                self._load_more_illusts()
            elif profile.novel_ids:
                self.tab_seg.set_index(1, emit=True)
            else:
                self._render_current_tab()

        self.gallery.fetch_author_profile(self.author_id, _done)

    def _switch_tab(self, index: int):
        self.active_tab = index
        if index == 1 and not self.novel_items and self.profile and self.profile.novel_ids:
            self._load_more_novels()
        else:
            self._render_current_tab()

    def _load_more_current(self):
        if self.active_tab == 0:
            self._load_more_illusts()
        else:
            self._load_more_novels()

    def _load_more_illusts(self):
        if self._loading or not self.profile or self.illust_offset >= len(self.profile.illust_ids):
            return
        self._loading = True
        self.load_more_btn.setEnabled(False)
        slice_ids = list(self.profile.illust_ids[self.illust_offset:self.illust_offset + 24])

        def _done(items, err):
            self._loading = False
            self.load_more_btn.setEnabled(True)
            if not self.isVisible():
                return
            if err:
                QMessageBox.warning(self, '读取插画失败', str(err))
                return
            seen = {c.artwork.id for c in self.illust_items}
            for item in (items or []):
                if item.artwork.id not in seen:
                    seen.add(item.artwork.id)
                    self.illust_items.append(item)
            self.illust_offset += len(slice_ids)
            self._render_current_tab()

        self.gallery.fetch_author_illusts(self.author_id, slice_ids, _done)

    def _load_more_novels(self):
        if self._loading or not self.profile or self.novel_offset >= len(self.profile.novel_ids):
            return
        self._loading = True
        self.load_more_btn.setEnabled(False)
        slice_ids = list(self.profile.novel_ids[self.novel_offset:self.novel_offset + 24])

        def _done(items, err):
            self._loading = False
            self.load_more_btn.setEnabled(True)
            if not self.isVisible():
                return
            if err:
                QMessageBox.warning(self, '读取小说失败', str(err))
                return
            seen = {n.id for n in self.novel_items}
            for n in (items or []):
                if n.id not in seen:
                    seen.add(n.id)
                    self.novel_items.append(n)
            self.novel_offset += len(slice_ids)
            self._render_current_tab()

        self.gallery.fetch_author_novels(self.author_id, slice_ids, _done)

    def refresh_bookmark_badges(self):
        if self.isVisible():
            self._render_current_tab()

    def _render_current_tab(self):
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().setParent(None)
                item.widget().deleteLater()

        if self.active_tab == 0:
            has_more = self.profile is not None and self.illust_offset < len(self.profile.illust_ids)
            self.load_more_btn.setVisible(has_more)
            self.load_more_btn.setText(f'加载更多插画（已加载 {len(self.illust_items)}）')
            if not self.illust_items:
                self.content_layout.addWidget(QLabel('该作者暂无可展示的公开静态插画作品。'))
                self.content_layout.addStretch()
                return
            grid_host = QWidget()
            grid = QGridLayout(grid_host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(12)
            cols = 4
            for idx, cand in enumerate(self.illust_items):
                grid.addWidget(self._build_artwork_card(cand), idx // cols, idx % cols)
            for c in range(cols):
                grid.setColumnStretch(c, 1)
            if 0 < len(self.illust_items) < cols:
                for c in range(len(self.illust_items), cols):
                    spacer = QWidget()
                    spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
                    grid.addWidget(spacer, 0, c)
            self.content_layout.addWidget(grid_host)
            self.content_layout.addStretch()
        else:
            has_more = self.profile is not None and self.novel_offset < len(self.profile.novel_ids)
            self.load_more_btn.setVisible(has_more)
            self.load_more_btn.setText(f'加载更多小说（已加载 {len(self.novel_items)}）')
            if not self.novel_items:
                self.content_layout.addWidget(QLabel('该作者暂无公开小说作品。'))
                self.content_layout.addStretch()
                return
            for novel in self.novel_items:
                self.content_layout.addWidget(self._build_novel_card(novel))
            self.content_layout.addStretch()

    def _build_artwork_card(self, cand: PixivWallpaperCandidate) -> QFrame:
        work = cand.artwork
        is_bm = self.bookmark_state_fn('artwork', work.id, cand.bookmarked is True)
        card = QFrame()
        card.setObjectName('subCard')
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 8, 8, 10)
        lay.setSpacing(7)

        img = RoundedImageWidget(radius=10, placeholder_text='加载中…', clickable=True)
        img.setFixedHeight(200)
        if (cand.page_count or 1) > 1:
            img.set_badge(f'{cand.page_count}P')
        img.clicked.connect(lambda w=work: self.open_artwork_requested.emit(w))
        lay.addWidget(img)

        cached = self.media_cache.cached_pixmap(work.thumb_url)
        if cached is not None:
            img.set_pixmap(cached)
        else:
            def _apply(pix, target=img):
                try:
                    if pix is not None and target.isVisible():
                        target.set_pixmap(pix)
                except RuntimeError:
                    pass
            self.media_cache.load_pixmap(work.thumb_url, _apply)

        row = QHBoxLayout()
        row.setSpacing(6)
        title = QLabel(work.title or f'作品 {work.id}')
        title.setStyleSheet('font-weight: 600; font-size: 12px;')
        row.addWidget(title, 1)
        bm_btn = QPushButton('♥' if is_bm else '♡')
        bm_btn.setObjectName('softAccent' if is_bm else 'ghost')
        bm_btn.setFixedWidth(34)
        bm_btn.setToolTip('取消收藏' if is_bm else '收藏作品')
        bm_btn.clicked.connect(lambda _=False, w=work: self.artwork_bookmark_toggled.emit(w))
        row.addWidget(bm_btn)
        lay.addLayout(row)
        return card

    def _build_novel_card(self, novel: PixivNovel) -> QFrame:
        is_bm = self.bookmark_state_fn('novel', novel.id, novel.bookmarked)
        card = QFrame()
        card.setObjectName('subCard')
        lay = QHBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)

        col = QVBoxLayout()
        col.setSpacing(4)
        t = QLabel(novel.title or f'小说 {novel.id}')
        t.setObjectName('sectionTitle')
        t.setWordWrap(True)
        meta = QLabel(f'{novel.artist or "Pixiv"}  ·  {novel.text_count} 字' + (f'  ·  {"  ".join("#" + x for x in novel.tags[:4])}' if novel.tags else ''))
        meta.setObjectName('muted')
        desc = QLabel(novel.description[:150] if novel.description else '（无简介）')
        desc.setObjectName('muted')
        desc.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(meta)
        col.addWidget(desc)
        lay.addLayout(col, 1)

        btns = QVBoxLayout()
        btns.setSpacing(6)
        read_btn = QPushButton('阅读')
        read_btn.setObjectName('primary')
        read_btn.clicked.connect(lambda _=False, nid=novel.id: self.open_novel_requested.emit(nid))
        bm_btn = QPushButton('取消收藏' if is_bm else '收藏小说')
        bm_btn.setObjectName('softAccent' if is_bm else '')
        bm_btn.clicked.connect(lambda _=False, n=novel: self.novel_bookmark_toggled.emit(n))
        btns.addWidget(read_btn)
        btns.addWidget(bm_btn)
        lay.addLayout(btns)
        return card
