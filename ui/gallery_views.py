"""Redesigned Pixiv Art Gallery v2.0 desktop views: Home, Collection, Search, and Settings."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from app_config import ROTATION_INTERVALS, default_effects
from pixiv.gallery import BookmarkQuery, PixivAuthorSummary, PixivNovel
from pixiv.tag_search import (
    MAX_TAGS,
    PixivArtwork,
    PixivTagSuggestion,
    PixivWallpaperCandidate,
    PixivWallpaperSearchEnd,
    PixivWallpaperSearchResult,
    format_failure_message,
)
from pixiv.wallpaper_library import AUTUMN, PINK, WallpaperEntry, WallpaperLibrary
from ui.components import FlowLayout, HeroBannerWidget, RoundedImageWidget, SegmentedControl, make_glass_card


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


def _make_transparent_scroll(parent=None) -> tuple[QScrollArea, QWidget]:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setAutoFillBackground(False)
    scroll.viewport().setAutoFillBackground(False)
    page = QWidget()
    page.setObjectName('scrollPage')
    page.setAutoFillBackground(False)
    scroll.setWidget(page)
    return scroll, page


def _make_page_header(title_text: str, subtitle_text: str) -> tuple[QFrame, QHBoxLayout, QLabel]:
    bar = QFrame()
    bar.setObjectName('pageHeader')
    row = QHBoxLayout(bar)
    row.setContentsMargins(18, 13, 16, 13)
    row.setSpacing(12)
    hcol = QVBoxLayout()
    hcol.setSpacing(2)
    title = QLabel(title_text)
    title.setObjectName('pageTitle')
    sub = QLabel(subtitle_text)
    sub.setObjectName('muted')
    hcol.addWidget(title)
    hcol.addWidget(sub)
    row.addLayout(hcol, 1)
    return bar, row, sub


def _pad_grid_columns(grid: QGridLayout, count: int, cols: int):
    for c in range(cols):
        grid.setColumnStretch(c, 1)
    if 0 < count < cols:
        for c in range(count, cols):
            spacer = QWidget()
            spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            grid.addWidget(spacer, 0, c)


def _rotation_label(minutes: int) -> str:
    return {0: '关闭', 15: '15 分钟', 60: '1 小时', 360: '6 小时', 1440: '每天'}.get(minutes, '关闭')


class HomeGalleryView(QWidget):
    """Editorial gallery home: full-bleed Hero wallpaper card, live Effects studio, and History grid."""

    open_immersive = Signal()
    open_collection = Signal()
    open_author = Signal(str, str)
    effects_previewed = Signal(dict)
    effects_saved = Signal(dict)
    bookmark_entry_requested = Signal(object)
    notify = Signal(str)

    def __init__(self, library: WallpaperLibrary, effects: dict, bookmark_state_fn, parent=None):
        super().__init__(parent)
        self.library = library
        self.effects = dict(effects)
        self.bookmark_state_fn = bookmark_state_fn
        self._current_entry: WallpaperEntry | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        scroll, page = _make_transparent_scroll(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 6, 16)
        layout.setSpacing(14)

        # Frosted editorial page header
        hdr_bar, hdr, _ = _make_page_header('艺术馆首页', '私人插画壁纸空间 · 实时调色与本地历史库')
        self.hero_author_btn = QPushButton('')
        self.hero_author_btn.setObjectName('softAccent')
        self.hero_author_btn.setVisible(False)
        self.hero_author_btn.clicked.connect(self._open_current_author)
        hdr.addWidget(self.hero_author_btn)
        layout.addWidget(hdr_bar)

        # Hero + Effects row
        top_row = QHBoxLayout()
        top_row.setSpacing(14)

        hero_card, hero_lay = make_glass_card(margins=(12, 12, 12, 12), spacing=10)
        self.hero_banner = HeroBannerWidget()
        self.hero_banner.clicked.connect(self.open_immersive.emit)
        hero_lay.addWidget(self.hero_banner, 1)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        b_imm = QPushButton('沉浸预览')
        b_imm.setObjectName('primary')
        b_imm.clicked.connect(self.open_immersive.emit)
        b_shuf = QPushButton('随机换一张')
        b_shuf.clicked.connect(self._shuffle)
        b_col = QPushButton('浏览 Pixiv 收藏')
        b_col.setObjectName('softAccent')
        b_col.clicked.connect(self.open_collection.emit)
        b_aut = QPushButton('秋叶')
        b_aut.setObjectName('pillBtn')
        b_aut.clicked.connect(lambda: self._select_builtin(AUTUMN.key))
        b_pink = QPushButton('粉色兔耳')
        b_pink.setObjectName('pillBtn')
        b_pink.clicked.connect(lambda: self._select_builtin(PINK.key))
        for b in (b_imm, b_shuf, b_col, b_aut, b_pink):
            action_row.addWidget(b)
        hero_lay.addLayout(action_row)
        top_row.addWidget(hero_card, 3)

        fx_card, fx_lay = make_glass_card('壁纸调色台', '实时生效', margins=(16, 14, 16, 14), spacing=10)
        self.bright_val = QLabel('100%')
        self.bright_val.setObjectName('accentLabel')
        self.bright_slider = self._make_slider_row(fx_lay, '亮度', self.bright_val, 35, 140)

        self.blur_val = QLabel('0')
        self.blur_val.setObjectName('accentLabel')
        self.blur_slider = self._make_slider_row(fx_lay, '背景模糊', self.blur_val, 0, 100)

        self.shade_val = QLabel('0%')
        self.shade_val.setObjectName('accentLabel')
        self.shade_slider = self._make_slider_row(fx_lay, '暗角遮罩', self.shade_val, 0, 85)

        fx_lay.addStretch()
        fx_btns = QHBoxLayout()
        fx_btns.setSpacing(8)
        reset_b = QPushButton('恢复默认')
        reset_b.clicked.connect(self._reset_effects)
        save_b = QPushButton('保存效果')
        save_b.setObjectName('primary')
        save_b.clicked.connect(self._save_effects)
        fx_btns.addWidget(reset_b, 1)
        fx_btns.addWidget(save_b, 1)
        fx_lay.addLayout(fx_btns)
        top_row.addWidget(fx_card, 2)
        layout.addLayout(top_row)

        # History glass card
        hist_card, hist_lay = make_glass_card(margins=(16, 14, 16, 14), spacing=10)
        h_bar = QHBoxLayout()
        h_title = QLabel('最近壁纸历史')
        h_title.setObjectName('sectionTitle')
        self.hist_count_pill = QLabel('0 / 16')
        self.hist_count_pill.setObjectName('versionPill')
        h_bar.addWidget(h_title)
        h_bar.addWidget(self.hist_count_pill)
        h_bar.addStretch()
        self.clear_hist_btn = QPushButton('清空全部')
        self.clear_hist_btn.setObjectName('danger')
        self.clear_hist_btn.clicked.connect(self._confirm_clear_history)
        h_bar.addWidget(self.clear_hist_btn)
        hist_lay.addLayout(h_bar)

        self.hist_grid_host = QWidget()
        self.hist_grid = QGridLayout(self.hist_grid_host)
        self.hist_grid.setContentsMargins(0, 2, 0, 0)
        self.hist_grid.setSpacing(12)
        hist_lay.addWidget(self.hist_grid_host)
        layout.addWidget(hist_card)
        layout.addStretch()

        self._sync_sliders_from_dict(self.effects)

    def _make_slider_row(self, parent_lay: QVBoxLayout, label: str, val_lbl: QLabel, lo: int, hi: int) -> QSlider:
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addStretch()
        row.addWidget(val_lbl)
        parent_lay.addLayout(row)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.valueChanged.connect(self._on_slider)
        parent_lay.addWidget(slider)
        return slider

    def _sync_sliders_from_dict(self, fx: dict):
        for s in (self.bright_slider, self.blur_slider, self.shade_slider):
            s.blockSignals(True)
        self.bright_slider.setValue(int(fx.get('brightness', 100)))
        self.blur_slider.setValue(int(fx.get('blur', 0)))
        self.shade_slider.setValue(int(fx.get('shade', 0)))
        for s in (self.bright_slider, self.blur_slider, self.shade_slider):
            s.blockSignals(False)
        self._refresh_slider_labels()

    def _refresh_slider_labels(self):
        self.bright_val.setText(f'{self.bright_slider.value()}%')
        self.blur_val.setText(f'{self.blur_slider.value()}')
        self.shade_val.setText(f'{self.shade_slider.value()}%')

    def _current_slider_effects(self) -> dict:
        return {
            'brightness': self.bright_slider.value(),
            'blur': self.blur_slider.value(),
            'shade': self.shade_slider.value(),
        }

    def _on_slider(self):
        self._refresh_slider_labels()
        self.effects = self._current_slider_effects()
        self.effects_previewed.emit(dict(self.effects))

    def _reset_effects(self):
        self.effects = default_effects()
        self._sync_sliders_from_dict(self.effects)
        self.effects_previewed.emit(dict(self.effects))

    def _save_effects(self):
        self.effects = self._current_slider_effects()
        self.effects_saved.emit(dict(self.effects))
        self.notify.emit('壁纸效果已保存')

    def _open_current_author(self):
        if self._current_entry and self._current_entry.artist_id:
            self.open_author.emit(self._current_entry.artist_id, self._current_entry.artist)

    def _select_builtin(self, key: str):
        entry = self.library.select(key)
        self.notify.emit(f'已切换壁纸：{entry.title}')

    def _shuffle(self):
        picked = self.library.shuffle(saved_only=False)
        self.notify.emit(f'已随机切换：{picked.title}' if picked else '没有其他可切换的壁纸')

    def _confirm_clear_history(self):
        hist = self.library.history()
        if not hist:
            return
        if QMessageBox.question(self, '清空壁纸历史', f'确定删除全部 {len(hist)} 条本地壁纸历史并恢复默认壁纸？') == QMessageBox.StandardButton.Yes:
            self.library.clear()
            self.notify.emit('已清空全部本地壁纸历史')

    def refresh(self):
        cur = self.library.current()
        self._current_entry = cur
        pix = QPixmap(str(self.library.file_for(cur.key)))
        when = datetime.fromtimestamp(cur.applied_at / 1000).strftime('%Y-%m-%d %H:%M') if cur.applied_at > 0 else '默认内置'
        artist_part = f'画师 {cur.artist} · ' if cur.artist else ''
        self.hero_banner.set_content(pix if not pix.isNull() else None, cur.title, f'{artist_part}应用时间 {when} · 轻点画面进入沉浸预览', cur.color)
        if cur.artist:
            self.hero_author_btn.setText(f'画师 · {cur.artist}' + ('  ›' if cur.artist_id else ''))
            self.hero_author_btn.setEnabled(bool(cur.artist_id))
            self.hero_author_btn.setVisible(True)
        else:
            self.hero_author_btn.setVisible(False)

        _clear_layout(self.hist_grid)
        hist = self.library.history()
        self.hist_count_pill.setText(f'{len(hist)} / 16')
        self.clear_hist_btn.setEnabled(bool(hist))
        if not hist:
            empty = QLabel('切换或从 Pixiv 收藏/搜索设为壁纸后，最近 16 条记录会保留在这里。')
            empty.setObjectName('muted')
            self.hist_grid.addWidget(empty, 0, 0)
            return

        cols = 4
        for idx, entry in enumerate(hist):
            card = QFrame()
            card.setObjectName('subCard')
            lay = QVBoxLayout(card)
            lay.setContentsMargins(8, 8, 8, 10)
            lay.setSpacing(6)

            is_active = entry.key == cur.key
            thumb = RoundedImageWidget(radius=10, placeholder_color=entry.color, clickable=True)
            thumb.setFixedHeight(140)
            if is_active:
                thumb.set_badge('★ 当前')
            epix = QPixmap(str(self.library.file_for(entry.key)))
            if not epix.isNull():
                thumb.set_pixmap(epix)
            thumb.clicked.connect(lambda k=entry.key: self.library.select(k))
            lay.addWidget(thumb)

            t = QLabel(entry.title[:18] + ('…' if len(entry.title) > 18 else ''))
            t.setStyleSheet('font-weight: 600; font-size: 12px;')
            lay.addWidget(t)

            row = QHBoxLayout()
            row.setSpacing(5)
            if entry.artist:
                a_lbl = QLabel(entry.artist[:10])
                a_lbl.setObjectName('muted')
                row.addWidget(a_lbl, 1)
            else:
                row.addStretch()

            wid = entry.resolved_artwork_id
            if not entry.is_built_in and wid:
                is_bm = self.bookmark_state_fn('artwork', wid, False)
                bm_b = QPushButton('♥' if is_bm else '♡')
                bm_b.setObjectName('softAccent' if is_bm else 'ghost')
                bm_b.setFixedWidth(30)
                bm_b.setToolTip('已收藏' if is_bm else '收藏到 Pixiv')
                bm_b.clicked.connect(lambda _=False, e=entry: self.bookmark_entry_requested.emit(e))
                row.addWidget(bm_b)

            del_b = QPushButton('×')
            del_b.setObjectName('ghost')
            del_b.setFixedWidth(28)
            del_b.setToolTip('删除此条壁纸历史')
            del_b.clicked.connect(lambda _=False, k=entry.key, title=entry.title: self._delete_entry(k, title))
            row.addWidget(del_b)
            lay.addLayout(row)
            self.hist_grid.addWidget(card, idx // cols, idx % cols)
        _pad_grid_columns(self.hist_grid, len(hist), cols)

    def _delete_entry(self, key: str, title: str):
        if self.library.remove(key):
            self.notify.emit(f'已删除历史壁纸：{title}')


class CollectionView(QWidget):
    """Editorial Personal Pixiv Bookmarks gallery (Illustrations & Novels)."""

    open_artwork = Signal(object)
    open_novel = Signal(str)
    open_author = Signal(str, str)
    open_search = Signal()
    open_login = Signal()
    artworks_synced = Signal(list)
    novel_bookmark_toggled = Signal(object)
    notify = Signal(str)

    def __init__(self, gallery, media_cache, bookmark_state_fn, grid_columns: int = 4, parent=None):
        super().__init__(parent)
        self.gallery = gallery
        self.media_cache = media_cache
        self.bookmark_state_fn = bookmark_state_fn
        self.grid_columns = grid_columns
        self.tab = 0
        self.query = BookmarkQuery()

        self.works: list[PixivArtwork] = []
        self.next_offset = 0
        self.has_more = False
        self.loading = False

        self.novels: list[PixivNovel] = []
        self.novel_next_offset = 0
        self.novel_has_more = False
        self.loading_novels = False

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(12)

        # Frosted editorial header
        hdr_bar, hdr, self.status_label = _make_page_header('我的收藏', '点击「加载收藏」读取当前账号的 Pixiv 收藏')
        self.tab_seg = SegmentedControl(['插画壁纸', '小说收藏'], initial=0)
        self.tab_seg.changed.connect(self._switch_tab)
        hdr.addWidget(self.tab_seg)

        search_jump = QPushButton('全站搜索  ›')
        search_jump.setObjectName('softAccent')
        search_jump.clicked.connect(self.open_search.emit)
        hdr.addWidget(search_jump)
        root.addWidget(hdr_bar)

        # Compact filter glass bar
        bar, bar_lay = make_glass_card(margins=(14, 10, 14, 10), spacing=8)
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.scope_seg = SegmentedControl(['公开', '私密'], initial=0)
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText('收藏标签或本人 Pixiv 收藏页 HTTPS 链接（留空读取全部）')
        self.filter_input.returnPressed.connect(self.reload_current)
        load_btn = QPushButton('加载收藏')
        load_btn.setObjectName('primary')
        load_btn.clicked.connect(self.reload_current)
        row1.addWidget(self.scope_seg)
        row1.addWidget(self.filter_input, 1)
        row1.addWidget(load_btn)
        bar_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.local_search = QLineEdit()
        self.local_search.setPlaceholderText('在已加载作品中筛选标题、画师或标签…')
        self.local_search.textChanged.connect(self._render_grid)
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(['最近收藏', '最早收藏', '按标题', '竖图优先'])
        self.sort_combo.currentIndexChanged.connect(self._render_grid)
        row2.addWidget(self.local_search, 1)
        row2.addWidget(self.sort_combo)
        bar_lay.addLayout(row2)
        root.addWidget(bar)

        self.scroll, self.grid_host = _make_transparent_scroll()
        self.grid_layout = QVBoxLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 2, 6, 16)
        self.grid_layout.setSpacing(12)
        root.addWidget(self.scroll, 1)

    def set_grid_columns(self, cols: int):
        self.grid_columns = max(3, min(5, int(cols)))
        self._render_grid()

    def clear_state(self):
        self.works.clear()
        self.novels.clear()
        self.next_offset = 0
        self.novel_next_offset = 0
        self.has_more = False
        self.novel_has_more = False
        self.status_label.setText('已清除会话数据，请重新登录后加载')
        self._render_grid()

    def remove_artwork(self, artwork_id: str):
        before = len(self.works)
        self.works = [w for w in self.works if w.id != artwork_id]
        if len(self.works) != before:
            self._render_grid()

    def remove_novel(self, novel_id: str):
        before = len(self.novels)
        self.novels = [n for n in self.novels if n.id != novel_id]
        if len(self.novels) != before:
            self._render_grid()

    def _switch_tab(self, idx: int):
        self.tab = idx
        self.sort_combo.setVisible(idx == 0)
        if idx == 1 and not self.novels and not self.loading_novels:
            self.load_novels(reset=True)
        else:
            self._render_grid()

    def reload_current(self):
        if self.tab == 0:
            self.load_illusts(reset=True)
        else:
            self.load_novels(reset=True)

    def ensure_loaded(self):
        if self.tab == 0 and not self.works and not self.loading:
            self.load_illusts(reset=True)
        elif self.tab == 1 and not self.novels and not self.loading_novels:
            self.load_novels(reset=True)

    def load_illusts(self, reset: bool = True):
        if self.loading:
            return
        default_rest = 'hide' if self.scope_seg.current_index == 1 else 'show'
        if reset:
            try:
                self.query = BookmarkQuery.parse(self.filter_input.text(), default_rest)
            except ValueError as err:
                QMessageBox.warning(self, '筛选条件无效', str(err))
                return
            self.works.clear()
            self.next_offset = 0
            self.has_more = False
        self.loading = True
        self.status_label.setText('正在读取插画收藏…')

        def _done(page, err):
            self.loading = False
            if err or not page:
                self.status_label.setText(str(err or '收藏读取失败'))
                self._render_grid(error_text=str(err or '收藏读取失败'))
                return
            seen = {w.id for w in self.works}
            added = []
            for w in page['items']:
                if w.id not in seen:
                    seen.add(w.id)
                    self.works.append(w)
                    added.append(w.id)
            if added:
                self.artworks_synced.emit(added)
            self.next_offset = page['next_offset']
            self.has_more = page['has_more']
            self.status_label.setText(f'已加载 {len(self.works)} 件插画 · {self.query.scope_label}')
            self._render_grid()

        self.gallery.fetch_bookmarks(self.query, self.next_offset, _done)

    def load_novels(self, reset: bool = True):
        if self.loading_novels:
            return
        default_rest = 'hide' if self.scope_seg.current_index == 1 else 'show'
        if reset:
            self.query = BookmarkQuery(rest=default_rest, tag=self.filter_input.text().strip())
            self.novels.clear()
            self.novel_next_offset = 0
            self.novel_has_more = False
        self.loading_novels = True
        self.status_label.setText('正在读取小说收藏…')

        def _done(page, err):
            self.loading_novels = False
            if err or not page:
                self.status_label.setText(str(err or '小说收藏读取失败'))
                self._render_grid(error_text=str(err or '小说收藏读取失败'))
                return
            seen = {n.id for n in self.novels}
            for n in page['items']:
                if n.id not in seen:
                    seen.add(n.id)
                    self.novels.append(n)
            self.novel_next_offset = page['next_offset']
            self.novel_has_more = page['has_more']
            self.status_label.setText(f'已加载 {len(self.novels)} 篇小说 · {self.query.scope_label}')
            self._render_grid()

        self.gallery.fetch_novel_bookmarks(self.query, self.novel_next_offset, _done)

    def _render_grid(self, error_text: str = ''):
        _clear_layout(self.grid_layout)
        if error_text:
            err_card, el_v = make_glass_card(margins=(14, 12, 14, 12))
            el = QHBoxLayout()
            lbl = QLabel(error_text)
            lbl.setWordWrap(True)
            el.addWidget(lbl, 1)
            login_b = QPushButton('登录 Pixiv')
            login_b.setObjectName('primary')
            login_b.clicked.connect(self.open_login.emit)
            retry_b = QPushButton('重试')
            retry_b.clicked.connect(self.reload_current)
            el.addWidget(login_b)
            el.addWidget(retry_b)
            el_v.addLayout(el)
            self.grid_layout.addWidget(err_card)

        keywords = [k for k in self.local_search.text().strip().lower().split() if k]
        if self.tab == 0:
            items = list(self.works)
            if keywords:
                items = [
                    w for w in items
                    if all(k in ' '.join([w.title, w.artist, w.id, *w.tags]).lower() for k in keywords)
                ]
            sort_idx = self.sort_combo.currentIndex()
            if sort_idx == 1:
                items = list(reversed(items))
            elif sort_idx == 2:
                items.sort(key=lambda w: w.title.lower())
            elif sort_idx == 3:
                items.sort(key=lambda w: w.aspect_ratio)

            if not items and not self.loading:
                empty = QLabel('暂无已加载的插画收藏。登录 Pixiv 后点击「加载收藏」即可浏览。')
                empty.setObjectName('muted')
                self.grid_layout.addWidget(empty)
            else:
                host = QWidget()
                grid = QGridLayout(host)
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setSpacing(12)
                cols = self.grid_columns
                for idx, work in enumerate(items):
                    grid.addWidget(self._make_artwork_card(work), idx // cols, idx % cols)
                _pad_grid_columns(grid, len(items), cols)
                self.grid_layout.addWidget(host)
            if self.has_more and not self.loading:
                more = QPushButton(f'加载更多插画（已加载 {len(self.works)} 件）')
                more.setObjectName('softAccent')
                more.clicked.connect(lambda: self.load_illusts(reset=False))
                self.grid_layout.addWidget(more)
        else:
            items = list(self.novels)
            if keywords:
                items = [
                    n for n in items
                    if all(k in ' '.join([n.title, n.artist, n.id, *n.tags]).lower() for k in keywords)
                ]
            if not items and not self.loading_novels:
                empty = QLabel('暂无已收藏的小说，可在「全站搜索」或「作者主页」收藏小说。')
                empty.setObjectName('muted')
                self.grid_layout.addWidget(empty)
            else:
                for novel in items:
                    self.grid_layout.addWidget(self._make_novel_card(novel))
            if self.novel_has_more and not self.loading_novels:
                more = QPushButton(f'加载更多小说（已加载 {len(self.novels)} 篇）')
                more.setObjectName('softAccent')
                more.clicked.connect(lambda: self.load_novels(reset=False))
                self.grid_layout.addWidget(more)

        self.grid_layout.addStretch()

    def _make_artwork_card(self, work: PixivArtwork) -> QFrame:
        card = QFrame()
        card.setObjectName('glassCard')
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 8, 8, 10)
        lay.setSpacing(7)

        img = RoundedImageWidget(radius=12, placeholder_text='加载中…', clickable=True)
        img.setFixedHeight(210)
        img.clicked.connect(lambda w=work: self.open_artwork.emit(w))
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

        title = QLabel(work.title or f'作品 {work.id}')
        title.setStyleSheet('font-weight: 600; font-size: 13px;')
        lay.addWidget(title)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        author_b = QPushButton(work.artist[:16] if work.artist else 'Pixiv')
        author_b.setObjectName('ghost')
        author_b.setEnabled(bool(work.artist_id))
        author_b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        author_b.clicked.connect(lambda _=False, uid=work.artist_id, name=work.artist: self.open_author.emit(uid, name))
        foot.addWidget(author_b)
        foot.addStretch()
        lay.addLayout(foot)
        return card

    def _make_novel_card(self, novel: PixivNovel) -> QFrame:
        is_bm = self.bookmark_state_fn('novel', novel.id, novel.bookmarked)
        card = QFrame()
        card.setObjectName('glassCard')
        lay = QHBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)

        col = QVBoxLayout()
        col.setSpacing(4)
        title = QLabel(novel.title or f'小说 {novel.id}')
        title.setObjectName('sectionTitle')
        title.setWordWrap(True)
        meta = QLabel(f'{novel.artist or "Pixiv"}  ·  {novel.text_count} 字' + (f'  ·  {"  ".join("#" + x for x in novel.tags[:4])}' if novel.tags else ''))
        meta.setObjectName('muted')
        desc = QLabel(novel.description[:170] if novel.description else '（无简介）')
        desc.setObjectName('muted')
        desc.setWordWrap(True)
        col.addWidget(title)
        col.addWidget(meta)
        col.addWidget(desc)
        lay.addLayout(col, 1)

        btns = QVBoxLayout()
        btns.setSpacing(6)
        read_btn = QPushButton('阅读正文')
        read_btn.setObjectName('primary')
        read_btn.clicked.connect(lambda _=False, nid=novel.id: self.open_novel.emit(nid))
        author_btn = QPushButton('作者主页')
        author_btn.setObjectName('ghost')
        author_btn.setEnabled(bool(novel.artist_id))
        author_btn.clicked.connect(lambda _=False, uid=novel.artist_id, name=novel.artist: self.open_author.emit(uid, name))
        bm_btn = QPushButton('取消收藏' if is_bm else '收藏小说')
        bm_btn.setObjectName('softAccent' if is_bm else '')
        bm_btn.clicked.connect(lambda _=False, n=novel: self.novel_bookmark_toggled.emit(n))
        for b in (read_btn, author_btn, bm_btn):
            btns.addWidget(b)
        lay.addLayout(btns)
        return card


class SearchView(QWidget):
    """Multi-mode Pixiv Search: Wallpaper Tag Autocomplete & Search, Author Fuzzy Search, Novel Search."""

    open_artwork = Signal(object)
    open_author = Signal(str, str)
    open_novel = Signal(str)
    open_login = Signal()
    novel_bookmark_toggled = Signal(object)
    notify = Signal(str)

    def __init__(self, gallery, media_cache, bookmark_state_fn, grid_columns: int = 4, parent=None):
        super().__init__(parent)
        self.gallery = gallery
        self.media_cache = media_cache
        self.bookmark_state_fn = bookmark_state_fn
        self.grid_columns = grid_columns
        self.mode = 0
        self.selected_tags: list[str] = []
        self._suggest_seq = 0
        self._suggest_timer = QTimer(self)
        self._suggest_timer.setSingleShot(True)
        self._suggest_timer.setInterval(300)
        self._suggest_timer.timeout.connect(self._run_suggest)

        self._wallpaper_result: PixivWallpaperSearchResult | None = None
        self._authors: list[PixivAuthorSummary] = []
        self._author_page = 1
        self._author_has_more = False
        self._novels: list[PixivNovel] = []
        self._novel_page = 1
        self._novel_has_more = False
        self._searching = False

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(12)

        hdr_bar, hdr, self.status_label = _make_page_header(
            '全站探索',
            '支持 Pixiv 标签联想（最多选 10 个精确标签）、作者模糊搜索与小说阅读',
        )
        self.mode_seg = SegmentedControl(['壁纸标签', '作者搜索', '小说搜索'], initial=0)
        self.mode_seg.changed.connect(self._switch_mode)
        hdr.addWidget(self.mode_seg)
        root.addWidget(hdr_bar)

        bar, bar_lay = make_glass_card(margins=(14, 12, 14, 12), spacing=8)
        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.query_input = QLineEdit()
        self.query_input.setMinimumHeight(36)
        self.query_input.setPlaceholderText('输入 Pixiv 标签关键词联想，或直接回车搜索高清壁纸…')
        self.query_input.textChanged.connect(self._on_query_changed)
        self.query_input.returnPressed.connect(self.submit_search)
        self.search_btn = QPushButton('搜索')
        self.search_btn.setObjectName('primary')
        self.search_btn.setMinimumHeight(36)
        self.search_btn.clicked.connect(self.submit_search)
        clear_btn = QPushButton('清空')
        clear_btn.setObjectName('ghost')
        clear_btn.clicked.connect(self._clear_query)
        input_row.addWidget(self.query_input, 1)
        input_row.addWidget(self.search_btn)
        input_row.addWidget(clear_btn)
        bar_lay.addLayout(input_row)

        self.tags_host = QWidget()
        self.tags_flow = FlowLayout(self.tags_host, spacing=6)
        self.tags_host.setVisible(False)
        bar_lay.addWidget(self.tags_host)

        self.suggest_list = QListWidget()
        self.suggest_list.setMaximumHeight(175)
        self.suggest_list.setVisible(False)
        self.suggest_list.itemClicked.connect(self._on_suggestion_clicked)
        bar_lay.addWidget(self.suggest_list)
        root.addWidget(bar)

        self.scroll, self.results_host = _make_transparent_scroll()
        self.results_layout = QVBoxLayout(self.results_host)
        self.results_layout.setContentsMargins(0, 2, 6, 16)
        self.results_layout.setSpacing(12)
        root.addWidget(self.scroll, 1)
        self._render_results()

    def set_grid_columns(self, cols: int):
        self.grid_columns = max(3, min(5, int(cols)))
        self._render_results()

    def clear_state(self):
        self.selected_tags.clear()
        self._wallpaper_result = None
        self._authors.clear()
        self._novels.clear()
        self.suggest_list.setVisible(False)
        self._render_tag_chips()
        self._render_results()

    def _switch_mode(self, mode: int):
        self.mode = mode
        placeholders = [
            '输入 Pixiv 标签关键词联想，或直接回车搜索高清壁纸…',
            '输入画师/作者昵称关键词进行模糊搜索…',
            '输入关键词或标签搜索 Pixiv 小说…',
        ]
        self.query_input.setPlaceholderText(placeholders[mode])
        self.suggest_list.setVisible(False)
        self.tags_host.setVisible(mode == 0 and bool(self.selected_tags))
        self._render_results()

    def _clear_query(self):
        self.query_input.clear()
        self.suggest_list.setVisible(False)
        if self.mode == 0:
            self.selected_tags.clear()
            self._render_tag_chips()

    def _on_query_changed(self, text: str):
        self._suggest_seq += 1
        if self.mode != 0 or not text.strip():
            self._suggest_timer.stop()
            self.suggest_list.setVisible(False)
            return
        self._suggest_timer.start()

    def _run_suggest(self):
        word = self.query_input.text().strip()
        if self.mode != 0 or not word:
            return
        seq = self._suggest_seq

        def _done(items: list[PixivTagSuggestion], failure):
            if seq != self._suggest_seq or self.mode != 0:
                return
            self.suggest_list.clear()
            if failure is not None:
                self.status_label.setText(format_failure_message(failure))
                self.suggest_list.setVisible(False)
                return
            if not items:
                self.suggest_list.setVisible(False)
                return
            for sug in items:
                label = f'{sug.display_name}   ·   {sug.original_tag}' if sug.display_name else sug.original_tag
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, sug.original_tag)
                self.suggest_list.addItem(item)
            self.suggest_list.setVisible(True)

        self.gallery.suggest_tags(word, 10, _done)

    def _on_suggestion_clicked(self, item: QListWidgetItem):
        tag = item.data(Qt.ItemDataRole.UserRole)
        if tag and tag not in self.selected_tags and len(self.selected_tags) < MAX_TAGS:
            self.selected_tags.append(tag)
            self._render_tag_chips()
        self.query_input.clear()
        self.suggest_list.setVisible(False)

    def _render_tag_chips(self):
        while self.tags_flow.count():
            item = self.tags_flow.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.tags_host.setVisible(self.mode == 0 and bool(self.selected_tags))
        for tag in self.selected_tags:
            chip = QPushButton(f'#{tag}  ×')
            chip.setObjectName('tagChip')
            chip.clicked.connect(lambda _=False, t=tag: self._remove_tag(t))
            self.tags_flow.addWidget(chip)

    def _remove_tag(self, tag: str):
        self.selected_tags = [t for t in self.selected_tags if t != tag]
        self._render_tag_chips()

    def submit_search(self):
        self.suggest_list.setVisible(False)
        if self.mode == 0:
            self._search_wallpapers()
        elif self.mode == 1:
            self._search_authors(reset=True)
        else:
            self._search_novels(reset=True)

    def _search_wallpapers(self):
        raw = self.query_input.text().strip()
        if not self.selected_tags and not raw:
            self.notify.emit('请先输入关键词或选择 Pixiv 标签')
            return
        self._searching = True
        self.search_btn.setEnabled(False)
        self.status_label.setText('正在搜索高清壁纸候选（最多扫描 4 页）…')

        def _done(result: PixivWallpaperSearchResult):
            self._searching = False
            self.search_btn.setEnabled(True)
            self._wallpaper_result = result
            if result.failure is not None:
                self.status_label.setText(format_failure_message(result.failure))
            else:
                notes = {
                    PixivWallpaperSearchEnd.FULL: f'已精选 {len(result.items)} 件高清壁纸候选',
                    PixivWallpaperSearchEnd.EXHAUSTED: f'共找到 {len(result.items)} 件静态插画',
                    PixivWallpaperSearchEnd.PAGE_LIMIT: f'已扫描前 4 页，展示 {len(result.items)} 件作品',
                }
                self.status_label.setText(notes.get(result.end, f'共 {len(result.items)} 件作品'))
            self._render_results()

        self.gallery.search_wallpapers(list(self.selected_tags), '' if self.selected_tags else raw, _done)

    def _search_authors(self, reset: bool = True):
        q = self.query_input.text().strip()
        if not q:
            return
        target = 1 if reset else self._author_page + 1
        if reset:
            self._authors.clear()
            self._author_page = 1
            self._author_has_more = False
        self._searching = True
        self.search_btn.setEnabled(False)
        self.status_label.setText(f'正在模糊搜索作者「{q}」…')

        def _done(res, err):
            self._searching = False
            self.search_btn.setEnabled(True)
            if err or not res:
                self.status_label.setText(str(err or '作者搜索失败'))
                self._render_results(error_text=str(err or '作者搜索失败'))
                return
            seen = {a.user_id for a in self._authors}
            for a in res['items']:
                if a.user_id not in seen:
                    seen.add(a.user_id)
                    self._authors.append(a)
            self._author_page = target
            self._author_has_more = res['has_more']
            self.status_label.setText(f'找到 {len(self._authors)} 位作者')
            self._render_results()

        self.gallery.search_authors(q, target, _done)

    def _search_novels(self, reset: bool = True):
        q = self.query_input.text().strip()
        if not q:
            return
        target = 1 if reset else self._novel_page + 1
        if reset:
            self._novels.clear()
            self._novel_page = 1
            self._novel_has_more = False
        self._searching = True
        self.search_btn.setEnabled(False)
        self.status_label.setText(f'正在搜索小说「{q}」…')

        def _done(res, err):
            self._searching = False
            self.search_btn.setEnabled(True)
            if err or not res:
                self.status_label.setText(str(err or '小说搜索失败'))
                self._render_results(error_text=str(err or '小说搜索失败'))
                return
            seen = {n.id for n in self._novels}
            for n in res['items']:
                if n.id not in seen:
                    seen.add(n.id)
                    self._novels.append(n)
            self._novel_page = target
            self._novel_has_more = res['has_more']
            self.status_label.setText(f'找到 {len(self._novels)} 篇小说')
            self._render_results()

        self.gallery.search_novels(q, target, _done)

    def refresh_bookmark_badges(self):
        self._render_results()

    def _render_results(self, error_text: str = ''):
        _clear_layout(self.results_layout)
        if error_text:
            err_card, el_v = make_glass_card(margins=(14, 12, 14, 12))
            el = QHBoxLayout()
            el.addWidget(QLabel(error_text), 1)
            login_b = QPushButton('登录 Pixiv')
            login_b.setObjectName('primary')
            login_b.clicked.connect(self.open_login.emit)
            el.addWidget(login_b)
            el_v.addLayout(el)
            self.results_layout.addWidget(err_card)

        if self.mode == 0:
            res = self._wallpaper_result
            if res is None:
                tip = QLabel('输入关键词选择 Pixiv 原始标签，或直接回车进行模糊搜索；轻点作品卡片即可高清原图预览。')
                tip.setObjectName('muted')
                self.results_layout.addWidget(tip)
            else:
                if res.failure is not None:
                    banner, bv = make_glass_card(margins=(14, 10, 14, 10))
                    bl = QHBoxLayout()
                    prefix = f'已保留 {len(res.items)} 件作品 · ' if res.items else ''
                    bl.addWidget(QLabel(prefix + format_failure_message(res.failure)), 1)
                    b_retry = QPushButton('重试')
                    b_retry.setObjectName('softAccent')
                    b_retry.clicked.connect(self._search_wallpapers)
                    bl.addWidget(b_retry)
                    bv.addLayout(bl)
                    self.results_layout.addWidget(banner)
                if not res.items:
                    lbl = QLabel('未找到匹配的静态插画作品，可更换关键词或标签重试。')
                    lbl.setObjectName('muted')
                    self.results_layout.addWidget(lbl)
                else:
                    host = QWidget()
                    grid = QGridLayout(host)
                    grid.setContentsMargins(0, 0, 0, 0)
                    grid.setSpacing(12)
                    cols = self.grid_columns
                    for idx, cand in enumerate(res.items):
                        grid.addWidget(self._make_wallpaper_card(cand), idx // cols, idx % cols)
                    _pad_grid_columns(grid, len(res.items), cols)
                    self.results_layout.addWidget(host)
        elif self.mode == 1:
            if not self._authors:
                lbl = QLabel('输入作者昵称或关键词进行模糊搜索，进入主页查看全部壁纸与小说。')
                lbl.setObjectName('muted')
                self.results_layout.addWidget(lbl)
            else:
                for author in self._authors:
                    self.results_layout.addWidget(self._make_author_card(author))
                if self._author_has_more:
                    more = QPushButton('加载更多作者')
                    more.setObjectName('softAccent')
                    more.clicked.connect(lambda: self._search_authors(reset=False))
                    self.results_layout.addWidget(more)
        else:
            if not self._novels:
                lbl = QLabel('输入关键词搜索 Pixiv 小说，支持内置长文阅读与一键收藏。')
                lbl.setObjectName('muted')
                self.results_layout.addWidget(lbl)
            else:
                for novel in self._novels:
                    self.results_layout.addWidget(self._make_novel_card(novel))
                if self._novel_has_more:
                    more = QPushButton('加载更多小说')
                    more.setObjectName('softAccent')
                    more.clicked.connect(lambda: self._search_novels(reset=False))
                    self.results_layout.addWidget(more)

        self.results_layout.addStretch()

    def _make_wallpaper_card(self, cand: PixivWallpaperCandidate) -> QFrame:
        work = cand.artwork
        card = QFrame()
        card.setObjectName('glassCard')
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 8, 8, 10)
        lay.setSpacing(7)

        img = RoundedImageWidget(radius=12, placeholder_text='加载中…', clickable=True)
        img.setFixedHeight(210)
        if (cand.page_count or 1) > 1:
            img.set_badge(f'{cand.page_count}P')
        img.clicked.connect(lambda w=work: self.open_artwork.emit(w))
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

        title = QLabel(work.title or f'作品 {work.id}')
        title.setStyleSheet('font-weight: 600; font-size: 13px;')
        lay.addWidget(title)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        author_b = QPushButton(work.artist[:16] if work.artist else 'Pixiv')
        author_b.setObjectName('ghost')
        author_b.setEnabled(bool(work.artist_id))
        author_b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        author_b.clicked.connect(lambda _=False, uid=work.artist_id, name=work.artist: self.open_author.emit(uid, name))
        foot.addWidget(author_b)
        foot.addStretch()
        lay.addLayout(foot)
        return card

    def _make_author_card(self, author: PixivAuthorSummary) -> QFrame:
        card = QFrame()
        card.setObjectName('glassCard')
        lay = QHBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(14)

        avatar = RoundedImageWidget(placeholder_text='画师', circle=True)
        avatar.setFixedSize(56, 56)
        lay.addWidget(avatar)
        if author.avatar_url:
            def _set_av(pix, target=avatar):
                try:
                    if pix is not None and target.isVisible():
                        target.set_pixmap(pix)
                except RuntimeError:
                    pass
            self.media_cache.load_pixmap(author.avatar_url, _set_av)

        col = QVBoxLayout()
        col.setSpacing(3)
        name = QLabel(author.name or f'作者 {author.user_id}')
        name.setObjectName('sectionTitle')
        bio = QLabel(author.comment or f'ID {author.user_id} · 查看全部壁纸与小说')
        bio.setObjectName('muted')
        bio.setWordWrap(True)
        col.addWidget(name)
        col.addWidget(bio)
        lay.addLayout(col, 1)

        for sample_url in author.sample_thumbs[:3]:
            s_img = RoundedImageWidget(radius=8)
            s_img.setFixedSize(68, 68)
            lay.addWidget(s_img)
            def _set_s(pix, target=s_img):
                try:
                    if pix is not None and target.isVisible():
                        target.set_pixmap(pix)
                except RuntimeError:
                    pass
            self.media_cache.load_pixmap(sample_url, _set_s)

        open_b = QPushButton('查看主页  ›')
        open_b.setObjectName('primary')
        open_b.clicked.connect(lambda _=False, uid=author.user_id, n=author.name: self.open_author.emit(uid, n))
        lay.addWidget(open_b)
        return card

    def _make_novel_card(self, novel: PixivNovel) -> QFrame:
        is_bm = self.bookmark_state_fn('novel', novel.id, novel.bookmarked)
        card = QFrame()
        card.setObjectName('glassCard')
        lay = QHBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)

        col = QVBoxLayout()
        col.setSpacing(4)
        title = QLabel(novel.title or f'小说 {novel.id}')
        title.setObjectName('sectionTitle')
        title.setWordWrap(True)
        meta = QLabel(f'{novel.artist or "Pixiv"}  ·  {novel.text_count} 字' + (f'  ·  {"  ".join("#" + x for x in novel.tags[:4])}' if novel.tags else ''))
        meta.setObjectName('muted')
        desc = QLabel(novel.description[:170] if novel.description else '（无简介）')
        desc.setObjectName('muted')
        desc.setWordWrap(True)
        col.addWidget(title)
        col.addWidget(meta)
        col.addWidget(desc)
        lay.addLayout(col, 1)

        btns = QVBoxLayout()
        btns.setSpacing(6)
        read_b = QPushButton('阅读小说')
        read_b.setObjectName('primary')
        read_b.clicked.connect(lambda _=False, nid=novel.id: self.open_novel.emit(nid))
        author_b = QPushButton('作者主页')
        author_b.setObjectName('ghost')
        author_b.setEnabled(bool(novel.artist_id))
        author_b.clicked.connect(lambda _=False, uid=novel.artist_id, name=novel.artist: self.open_author.emit(uid, name))
        bm_b = QPushButton('取消收藏' if is_bm else '收藏小说')
        bm_b.setObjectName('softAccent' if is_bm else '')
        bm_b.clicked.connect(lambda _=False, n=novel: self.novel_bookmark_toggled.emit(n))
        for b in (read_b, author_b, bm_b):
            btns.addWidget(b)
        lay.addLayout(btns)
        return card


class SettingsView(QWidget):
    """Editorial v2.0 Settings screen with segmented controls and glass cards."""

    theme_changed = Signal(str)
    dynamic_tint_changed = Signal(bool)
    grid_columns_changed = Signal(int)
    rotation_changed = Signal(int)
    open_login = Signal()
    check_login = Signal()
    cancel_check_login = Signal()
    clear_login = Signal()
    open_proxy = Signal()
    clear_history = Signal()
    switch_legacy = Signal()

    def __init__(self, settings: dict, version: str, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.version = version
        self._theme_keys = ('light', 'dark', 'mist')
        self._col_values = (3, 4, 5)
        self._build_ui()

    def _build_ui(self):
        scroll, page = _make_transparent_scroll(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 6, 16)
        lay.setSpacing(14)

        hdr_bar, _, _ = _make_page_header('外观与设置', '材质层次、动态取色、定时轮换与本机连接配置')
        lay.addWidget(hdr_bar)

        # Card 1: Appearance
        app_card, al = make_glass_card('外观与材质', '即时生效', margins=(18, 16, 18, 16), spacing=12)
        t_row = QHBoxLayout()
        t_row.addWidget(QLabel('界面材质风格'))
        t_row.addStretch()
        cur_t = self._theme_keys.index(self.settings.get('theme_mode', 'light')) if self.settings.get('theme_mode') in self._theme_keys else 0
        self.theme_seg = SegmentedControl(['纸艺浅色', '深色石墨', '白雾玻璃'], initial=cur_t)
        self.theme_seg.changed.connect(lambda idx: self.theme_changed.emit(self._theme_keys[idx]))
        t_row.addWidget(self.theme_seg)
        al.addLayout(t_row)

        self.dynamic_cb = QCheckBox('壁纸环境动态取色（按当前壁纸主色生成 4.5:1 对比度强调色）')
        self.dynamic_cb.setChecked(bool(self.settings.get('dynamic_tint', True)))
        self.dynamic_cb.toggled.connect(self.dynamic_tint_changed.emit)
        al.addWidget(self.dynamic_cb)

        c_row = QHBoxLayout()
        c_row.addWidget(QLabel('收藏与搜索画廊列数'))
        c_row.addStretch()
        cur_c = self._col_values.index(self.settings.get('grid_columns', 4)) if self.settings.get('grid_columns') in self._col_values else 1
        self.cols_seg = SegmentedControl(['3 列', '4 列', '5 列'], initial=cur_c)
        self.cols_seg.changed.connect(lambda idx: self.grid_columns_changed.emit(self._col_values[idx]))
        c_row.addWidget(self.cols_seg)
        al.addLayout(c_row)
        lay.addWidget(app_card)

        # Card 2: Rotation
        rot_card, rl = make_glass_card('壁纸自动轮换', '基于本地壁纸历史', margins=(18, 16, 18, 16), spacing=10)
        r_row = QHBoxLayout()
        r_row.addWidget(QLabel('轮换间隔'))
        r_row.addStretch()
        cur_r = ROTATION_INTERVALS.index(self.settings.get('rotation_minutes', 0)) if self.settings.get('rotation_minutes') in ROTATION_INTERVALS else 0
        self.rot_seg = SegmentedControl([_rotation_label(m) for m in ROTATION_INTERVALS], initial=cur_r)
        self.rot_seg.changed.connect(lambda idx: self.rotation_changed.emit(ROTATION_INTERVALS[idx]))
        r_row.addWidget(self.rot_seg)
        rl.addLayout(r_row)
        self.rot_summary = QLabel('来源：本地壁纸历史（至少需要 2 张历史壁纸）')
        self.rot_summary.setObjectName('muted')
        rl.addWidget(self.rot_summary)
        lay.addWidget(rot_card)

        # Card 3: Account, Proxy & Data
        net_card, nl = make_glass_card('账号、代理与版本', margins=(18, 16, 18, 16), spacing=10)
        self.account_status = QLabel('登录状态：等待检查')
        self.account_status.setObjectName('muted')
        nl.addWidget(self.account_status)

        b_row = QHBoxLayout()
        b_row.setSpacing(8)
        b_login = QPushButton('登录 Pixiv')
        b_login.setObjectName('primary')
        b_login.clicked.connect(self.open_login.emit)
        self.check_login_btn = QPushButton('检查登录')
        self.check_login_btn.clicked.connect(self.check_login.emit)
        self.cancel_check_btn = QPushButton('中断检查')
        self.cancel_check_btn.setObjectName('danger')
        self.cancel_check_btn.setToolTip('立即中断正在进行的 Pixiv 登录状态检查')
        self.cancel_check_btn.setVisible(False)
        self.cancel_check_btn.clicked.connect(self.cancel_check_login.emit)
        b_proxy = QPushButton('代理设置')
        b_proxy.clicked.connect(self.open_proxy.emit)
        b_clear_login = QPushButton('清除登录')
        b_clear_login.setObjectName('danger')
        b_clear_login.clicked.connect(self.clear_login.emit)
        b_clear_hist = QPushButton('清除壁纸历史')
        b_clear_hist.setObjectName('danger')
        b_clear_hist.clicked.connect(self._confirm_clear)
        b_legacy = QPushButton('切换原 WPF 旧版')
        b_legacy.setObjectName('softAccent')
        b_legacy.clicked.connect(self.switch_legacy.emit)
        for b in (b_login, self.check_login_btn, self.cancel_check_btn, b_proxy, b_clear_login, b_clear_hist, b_legacy):
            b_row.addWidget(b)
        nl.addLayout(b_row)
        lay.addWidget(net_card)

        ver = QLabel(f'Pixiv 艺术馆 Windows 合一版 v{self.version}  ·  PySide6 Studio + Chromium + WPF')
        ver.setObjectName('subtle')
        lay.addWidget(ver)
        lay.addStretch()

    def sync_theme_mode(self, mode: str):
        if mode in self._theme_keys:
            self.theme_seg.set_index(self._theme_keys.index(mode), emit=False)

    def set_login_status(self, text: str):
        self.account_status.setText(f'当前状态：{text}')

    def set_checking_login(self, checking: bool):
        self.check_login_btn.setVisible(not checking)
        self.cancel_check_btn.setVisible(checking)

    def set_history_count(self, count: int, minutes: int):
        if minutes <= 0:
            self.rot_summary.setText(f'状态：已关闭 · 本地壁纸历史共 {count} 张')
        else:
            ready = '就绪' if count >= 2 else '需至少 2 张历史壁纸'
            self.rot_summary.setText(f'状态：已开启（{ready}）· 间隔：{_rotation_label(minutes)} · 本地历史 {count} 张')

    def _confirm_clear(self):
        if QMessageBox.question(self, '清除本地壁纸历史', '确定移除本机保存的 Pixiv 壁纸并恢复默认壁纸吗？') == QMessageBox.StandardButton.Yes:
            self.clear_history.emit()
