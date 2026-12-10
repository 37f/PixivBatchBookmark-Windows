"""Redesigned Pixiv Art Gallery Windows v2.0 desktop shell with frosted glass sidebar rail."""

import csv
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QRadioButton, QSizePolicy, QSplitter, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app_config import THEME_MODES, VERSION, WALLPAPERS, load_settings, resource_path, save_settings, user_data_dir
from pixiv.browser import BrowserSession
from pixiv.gallery import PixivGalleryService, PixivNovel
from pixiv.media_cache import MediaCache
from pixiv.parser import parse_ids
from pixiv.tag_search import PixivArtwork
from pixiv.wallpaper_library import AUTUMN, PINK, WallpaperEntry, WallpaperLibrary
from ui.components import RoundedImageWidget, make_glass_card
from ui.controller import BatchController
from ui.gallery_dialogs import ArtworkPreviewDialog, AuthorProfileDialog, NovelReaderDialog
from ui.gallery_views import CollectionView, HomeGalleryView, SearchView, SettingsView
from ui.theme import DEFAULT_ACCENT, ThemeWidget, build_stylesheet
from ui.version_switcher import VersionSwitcher

STYLE = build_stylesheet('light', DEFAULT_ACCENT, dynamic_tint=False)


class InputEdit(QPlainTextEdit):
    files_dropped = Signal(list)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.files_dropped.emit([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


def button(label, callback, name=''):
    result = QPushButton(label)
    result.setObjectName(name)
    result.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    result.clicked.connect(callback)
    return result


class MainWindow(QMainWindow):
    closed = Signal()

    def __init__(self, session=None, offline=False):
        super().__init__()
        self.setWindowTitle(f'Pixiv 艺术馆 Windows v{VERSION} · 合一版')
        self.setWindowIcon(QIcon(str(resource_path('icon.ico'))))
        self.resize(1220, 840)
        self.setMinimumSize(960, 720)
        self.settings = load_settings()
        self.ids = []
        self.data_dir = user_data_dir()
        self.library = WallpaperLibrary(self.data_dir)
        self.library.migrate_legacy(self.settings['wallpaper'])
        self.session = session or BrowserSession(self.data_dir, self)
        self.gallery = PixivGalleryService(self.session)
        self.media_cache = MediaCache(self)
        self.controller = BatchController(self.session, self)
        self.controller.interval_ms = self.settings['interval_ms']
        self.login_dialog = None
        self.version_switcher = None
        self._busy = False
        self._open_author_dialogs: list[AuthorProfileDialog] = []

        self.bookmarked_artwork_ids: set[str] = set()
        self.unbookmarked_artwork_ids: set[str] = set()
        self.bookmarked_novel_ids: set[str] = set()
        self.unbookmarked_novel_ids: set[str] = set()

        self._rotation_timer = QTimer(self)
        self._rotation_timer.timeout.connect(self._on_auto_rotate)

        self._make_ui()
        self.library.observe(self._on_wallpaper_library_changed)
        self._apply_theme_and_wallpaper()
        self._apply_rotation_schedule()

        self.version_switcher = VersionSwitcher(self)
        self.version_switcher.availability_changed.connect(self._refresh_version_button)
        self.version_switcher.failed.connect(self._version_error)
        self.session.login_changed.connect(self._login_changed)
        if hasattr(self.session, 'checking_changed'):
            self.session.checking_changed.connect(self._checking_changed)
        self.controller.item_done.connect(self._item_done)
        self.controller.progress.connect(self._progress)
        self.controller.state_changed.connect(self.task_label.setText)
        self.controller.finished.connect(self._finished)
        self._checking_login = bool(getattr(self.session, 'is_checking_login', False))
        self._checking_changed(self._checking_login)
        self._login_changed(
            self.session.logged_in,
            '已登录：' + self.session.user_name if self.session.logged_in else '尚未登录 · 点击登录',
        )
        self.log(f'Pixiv 艺术馆 Windows v{VERSION} 已就绪。')
        if offline:
            self.log('离线启动：可预览界面、壁纸与解析；点击登录后连接 Pixiv。')
        elif session is None:
            self.session.load_home()

    def _make_ui(self):
        central = ThemeWidget(background=self.settings['wallpaper'])
        central.set_theme_mode(self.settings.get('theme_mode', 'light'))
        central.set_effects(self.settings.get('effects', {}))
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(18, 14, 18, 16)
        outer.setSpacing(12)

        # Floating Glass Top Capsule (remains visible in immersive wallpaper-only mode)
        top_capsule = QFrame()
        top_capsule.setObjectName('topCapsule')
        top_lay = QHBoxLayout(top_capsule)
        top_lay.setContentsMargins(10, 6, 10, 6)
        top_lay.setSpacing(8)

        self.version_button = button('切换到旧版', self.switch_version, 'pillBtn')
        self.version_button.setToolTip('显示原 WPF 旧版，旧版可换回新版')
        top_lay.addWidget(self.version_button)
        top_lay.addStretch()

        self.notice_label = QLabel('')
        self.notice_label.setObjectName('noticePill')
        self.notice_label.setVisible(False)
        top_lay.addWidget(self.notice_label)
        top_lay.addStretch()

        self.quick_theme_button = button('主题：浅色', self._cycle_theme_mode, 'pillBtn')
        self.quick_theme_button.setToolTip('快速切换：纸艺浅色 / 深色石墨 / 白雾玻璃')
        self.wallpaper_switch_button = button('切换壁纸', self.cycle_wallpaper, 'pillBtn')
        self.wallpaper_switch_button.setToolTip('切换内置壁纸')
        self.wallpaper_button = button('看看兽娘麻麻˃ 𖥦 ˂ ', self.toggle_wallpaper, 'pillBtn')
        self.wallpaper_button.setToolTip('隐藏操作界面，完整展示壁纸；再次点击恢复')
        top_lay.addWidget(self.quick_theme_button)
        top_lay.addWidget(self.wallpaper_switch_button)
        top_lay.addWidget(self.wallpaper_button)
        outer.addWidget(top_capsule, 0, Qt.AlignmentFlag.AlignTop)

        # Main 2-column workspace: Left Frosted Glass Rail + Right Content Stage
        self.interface = QWidget()
        outer.addWidget(self.interface, 1)
        body = QHBoxLayout(self.interface)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)

        body.addWidget(self._build_sidebar_rail(), 0)

        self.stack = QStackedWidget()
        self.batch_page = self._build_batch_page()
        self.home_view = HomeGalleryView(self.library, self.settings.get('effects', {}), self.is_bookmarked_state)
        self.collection_view = CollectionView(
            self.gallery, self.media_cache, self.is_bookmarked_state,
            grid_columns=self.settings.get('grid_columns', 4),
        )
        self.search_view = SearchView(
            self.gallery, self.media_cache, self.is_bookmarked_state,
            grid_columns=self.settings.get('grid_columns', 4),
        )
        self.settings_view = SettingsView(self.settings, VERSION)

        for page in (self.batch_page, self.home_view, self.collection_view, self.search_view, self.settings_view):
            self.stack.addWidget(page)
        body.addWidget(self.stack, 1)

        self._wire_gallery_signals()
        self._set_busy(False)

    def _build_sidebar_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName('sideRail')
        rail.setFixedWidth(210)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(14, 16, 14, 14)
        lay.setSpacing(8)

        # Brand identity header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        icon_view = RoundedImageWidget(radius=12)
        icon_view.setFixedSize(42, 42)
        icon_view.set_pixmap(QPixmap(str(resource_path('icon.png'))))
        brand_row.addWidget(icon_view)

        b_col = QVBoxLayout()
        b_col.setSpacing(2)
        b_title = QLabel('Pixiv 艺术馆')
        b_title.setObjectName('brandTitle')
        b_badge = QLabel(f'v{VERSION} Studio')
        b_badge.setObjectName('versionPill')
        b_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        b_col.addWidget(b_title)
        b_col.addWidget(b_badge, 0, Qt.AlignmentFlag.AlignLeft)
        brand_row.addLayout(b_col, 1)
        lay.addLayout(brand_row)

        lay.addSpacing(4)
        div1 = QFrame()
        div1.setObjectName('dividerLine')
        lay.addWidget(div1)
        lay.addSpacing(2)

        # 5 spacious sidebar navigation items
        self.nav_buttons: list[QPushButton] = []
        nav_items = (
            ('☰   批量收藏', 0),
            ('❖   艺术馆首页', 1),
            ('♥   我的收藏', 2),
            ('⌕   全站搜索', 3),
            ('◈   外观与设置', 4),
        )
        for label, idx in nav_items:
            nb = button(label, lambda _=False, i=idx: self.switch_tab(i), 'navItemActive' if idx == 0 else 'navItem')
            nb.setMinimumHeight(38)
            lay.addWidget(nb)
            self.nav_buttons.append(nb)

        lay.addStretch(1)

        # Pinned Account & Connection sub-card inside sidebar
        acct = QFrame()
        acct.setObjectName('subCard')
        al = QVBoxLayout(acct)
        al.setContentsMargins(11, 10, 11, 10)
        al.setSpacing(7)

        self.login_label = QLabel('○ 尚未登录')
        self.login_label.setWordWrap(True)
        self.login_label.setStyleSheet('font-size: 12px; font-weight: 600;')
        al.addWidget(self.login_label)

        self.login_button = button('登录 Pixiv', self.show_login, 'primary')
        al.addWidget(self.login_button)

        mini_row = QHBoxLayout()
        mini_row.setSpacing(6)
        self.refresh_button = button('检查', self.session.check_login, 'pillBtn')
        self.cancel_check_button = button('中断检查', self.cancel_login_check, 'danger')
        self.cancel_check_button.setToolTip('立即中断正在进行的 Pixiv 登录状态检查')
        self.cancel_check_button.setVisible(False)
        self.clear_login_button = button('清除', self.clear_login, 'danger')
        mini_row.addWidget(self.refresh_button, 1)
        mini_row.addWidget(self.cancel_check_button, 1)
        mini_row.addWidget(self.clear_login_button, 1)
        al.addLayout(mini_row)

        self.proxy_button = button('代理与网络设置', self.proxy_settings, 'ghost')
        al.addWidget(self.proxy_button)
        lay.addWidget(acct)
        return rail

    def _build_batch_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left column: Input Card + Batch Action Card
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        input_card, input_lay = make_glass_card(margins=(14, 12, 14, 12), spacing=8)
        in_hdr = QHBoxLayout()
        in_title = QLabel('作品输入')
        in_title.setObjectName('sectionTitle')
        self.id_count = QLabel('待解析')
        self.id_count.setObjectName('versionPill')
        in_hdr.addWidget(in_title)
        in_hdr.addStretch()
        in_hdr.addWidget(self.id_count)
        input_lay.addLayout(in_hdr)

        hint = QLabel('支持作品链接、纯 ID 列表或 pixiv id：123 混合文本（支持拖入 TXT）')
        hint.setWordWrap(True)
        hint.setObjectName('muted')
        input_lay.addWidget(hint)

        self.input_edit = InputEdit()
        self.input_edit.setPlaceholderText('97003966\n103816477\n\n或粘贴 https://www.pixiv.net/artworks/97003966')
        self.input_edit.files_dropped.connect(self.import_files)
        self.input_edit.textChanged.connect(self._invalidate_ids)
        input_lay.addWidget(self.input_edit, 1)

        tools = QHBoxLayout()
        tools.setSpacing(6)
        self.parse_button = button('解析 ID', self.parse_input, 'softAccent')
        self.paste_button = button('粘贴', self.paste_input)
        self.import_button = button('导入 TXT', self.import_txt)
        self.clear_button = button('清空', self.input_edit.clear, 'ghost')
        for w in (self.parse_button, self.paste_button, self.import_button, self.clear_button):
            tools.addWidget(w)
        input_lay.addLayout(tools)
        left_layout.addWidget(input_card, 1)

        # Action Card (keeps all 4 buttons + mode radios + wrapping note cleanly inside card.rect() at 960x720)
        action_card, actions = make_glass_card('执行操作', margins=(14, 10, 14, 10), spacing=6)
        modes = QHBoxLayout()
        self.public_radio = QRadioButton('公开收藏')
        self.private_radio = QRadioButton('私密收藏')
        self.public_radio.setChecked(True)
        modes.addWidget(self.public_radio)
        modes.addWidget(self.private_radio)
        modes.addStretch()
        actions.addLayout(modes)

        quick_actions = QHBoxLayout()
        quick_actions.setSpacing(8)
        self.quick_public_button = button('快速公开收藏', lambda: self.start_batch('bookmark', private=False, quick=True), 'primary')
        self.quick_private_button = button('快速私密收藏', lambda: self.start_batch('bookmark', private=True, quick=True), 'primary')
        for w in (self.quick_public_button, self.quick_private_button):
            w.setToolTip('自动解析当前输入并立即开始，无需再次确认；保留核验和失败恢复')
            quick_actions.addWidget(w, 1)
        actions.addLayout(quick_actions)

        self.bookmark_button = button('开始批量收藏', lambda: self.start_batch('bookmark'), 'softAccent')
        self.remove_button = button('批量取消收藏', lambda: self.start_batch('remove'), 'danger')
        standard_actions = QHBoxLayout()
        standard_actions.setSpacing(8)
        standard_actions.addWidget(self.bookmark_button, 1)
        standard_actions.addWidget(self.remove_button, 1)
        actions.addLayout(standard_actions)

        note = QLabel('快捷按钮直接开始；同模式跳过。异模式先取消再重建；暂停/停止等待当前核验完成。')
        note.setObjectName('muted')
        note.setWordWrap(True)
        actions.addWidget(note)
        left_layout.addWidget(action_card)
        splitter.addWidget(left)

        # Right column: Progress & Results Card + Live Log Card
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        results_card, results_lay = make_glass_card(margins=(14, 12, 14, 12), spacing=8)
        res_hdr = QHBoxLayout()
        res_title = QLabel('进度与结果')
        res_title.setObjectName('sectionTitle')
        self.task_label = QLabel('等待开始')
        self.task_label.setObjectName('muted')
        res_hdr.addWidget(res_title)
        res_hdr.addStretch()
        res_hdr.addWidget(self.task_label)
        results_lay.addLayout(res_hdr)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        results_lay.addWidget(self.progress_bar)

        stat_row = QHBoxLayout()
        stat_row.setSpacing(6)
        self.stat_ok = QLabel('成功 0')
        self.stat_ok.setObjectName('statOk')
        self.stat_skip = QLabel('跳过 0')
        self.stat_skip.setObjectName('statMuted')
        self.stat_fail = QLabel('失败 0')
        self.stat_fail.setObjectName('statDanger')
        self.summary_label = QLabel('成功 0    跳过 0    失败 0')
        self.summary_label.setVisible(False)
        stat_row.addWidget(self.stat_ok)
        stat_row.addWidget(self.stat_skip)
        stat_row.addWidget(self.stat_fail)
        stat_row.addStretch()
        results_lay.addLayout(stat_row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['作品 ID', '结果', '说明'])
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        results_lay.addWidget(self.table, 1)

        task_tools = QHBoxLayout()
        task_tools.setSpacing(8)
        self.pause_button = button('暂停', self.pause)
        self.stop_button = button('停止', self.controller.stop, 'danger')
        self.export_button = button('导出 CSV', self.export_results, 'softAccent')
        task_tools.addWidget(self.pause_button)
        task_tools.addWidget(self.stop_button)
        task_tools.addStretch()
        task_tools.addWidget(self.export_button)
        results_lay.addLayout(task_tools)
        right_layout.addWidget(results_card, 3)

        log_card, log_lay = make_glass_card(margins=(14, 10, 14, 10), spacing=6)
        log_hdr = QHBoxLayout()
        l_title = QLabel('实时日志')
        l_title.setObjectName('sectionTitle')
        log_hdr.addWidget(l_title)
        log_hdr.addStretch()
        log_hdr.addWidget(button('保存日志', self.save_log, 'ghost'))
        log_lay.addLayout(log_hdr)

        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMaximumBlockCount(10000)
        log_lay.addWidget(self.log_edit, 1)
        right_layout.addWidget(log_card, 2)

        splitter.addWidget(right)
        splitter.setSizes([410, 560])
        layout.addWidget(splitter, 1)
        return page

    def _wire_gallery_signals(self):
        self.home_view.open_immersive.connect(self.toggle_wallpaper)
        self.home_view.open_collection.connect(lambda: self.switch_tab(2))
        self.home_view.open_author.connect(self.open_author_profile)
        self.home_view.effects_previewed.connect(self._preview_effects)
        self.home_view.effects_saved.connect(self._save_effects)
        self.home_view.bookmark_entry_requested.connect(self._bookmark_history_entry)
        self.home_view.notify.connect(self.show_notice)

        self.collection_view.open_artwork.connect(self.open_artwork_preview)
        self.collection_view.open_novel.connect(self.open_novel_reader)
        self.collection_view.open_author.connect(self.open_author_profile)
        self.collection_view.open_search.connect(lambda: self.switch_tab(3))
        self.collection_view.open_login.connect(self.show_login)
        self.collection_view.artworks_synced.connect(self._on_artworks_synced)
        self.collection_view.novel_bookmark_toggled.connect(self._toggle_novel_bookmark)
        self.collection_view.notify.connect(self.show_notice)

        self.search_view.open_artwork.connect(self.open_artwork_preview)
        self.search_view.open_author.connect(self.open_author_profile)
        self.search_view.open_novel.connect(self.open_novel_reader)
        self.search_view.open_login.connect(self.show_login)
        self.search_view.novel_bookmark_toggled.connect(self._toggle_novel_bookmark)
        self.search_view.notify.connect(self.show_notice)

        self.settings_view.theme_changed.connect(self._set_theme_mode)
        self.settings_view.dynamic_tint_changed.connect(self._set_dynamic_tint)
        self.settings_view.grid_columns_changed.connect(self._set_grid_columns)
        self.settings_view.rotation_changed.connect(self._set_rotation_minutes)
        self.settings_view.open_login.connect(self.show_login)
        self.settings_view.check_login.connect(self.session.check_login)
        self.settings_view.cancel_check_login.connect(self.cancel_login_check)
        self.settings_view.clear_login.connect(self.clear_login)
        self.settings_view.open_proxy.connect(self.proxy_settings)
        self.settings_view.clear_history.connect(self._clear_wallpaper_history)
        self.settings_view.switch_legacy.connect(self.switch_version)

    def switch_tab(self, index: int):
        if not (0 <= index < self.stack.count()):
            return
        self.stack.setCurrentIndex(index)
        for i, nb in enumerate(self.nav_buttons):
            nb.setObjectName('navItemActive' if i == index else 'navItem')
            nb.style().unpolish(nb)
            nb.style().polish(nb)
        if index == 1:
            self.home_view.refresh()
        elif index == 2 and self.session.logged_in:
            self.collection_view.ensure_loaded()
        elif index == 4:
            self.settings_view.set_history_count(len(self.library.history()), self.settings.get('rotation_minutes', 0))

    def show_notice(self, text: str):
        self.notice_label.setText(text)
        self.notice_label.setVisible(bool(text))
        QTimer.singleShot(3200, lambda t=text: self._hide_notice_if(t))

    def _hide_notice_if(self, text: str):
        if self.notice_label.text() == text:
            self.notice_label.setText('')
            self.notice_label.setVisible(False)

    def is_bookmarked_state(self, kind: str, item_id: str, default: bool) -> bool:
        if not item_id:
            return default
        if kind == 'artwork':
            if item_id in self.unbookmarked_artwork_ids:
                return False
            return (item_id in self.bookmarked_artwork_ids) or default
        if item_id in self.unbookmarked_novel_ids:
            return False
        return (item_id in self.bookmarked_novel_ids) or default

    def _update_artwork_bookmark(self, artwork_id: str, bookmarked: bool, _bm_id: str = ''):
        if not artwork_id:
            return
        if bookmarked:
            self.bookmarked_artwork_ids.add(artwork_id)
            self.unbookmarked_artwork_ids.discard(artwork_id)
        else:
            self.bookmarked_artwork_ids.discard(artwork_id)
            self.unbookmarked_artwork_ids.add(artwork_id)
            self.collection_view.remove_artwork(artwork_id)
        self.home_view.refresh()
        for dlg in list(self._open_author_dialogs):
            dlg.refresh_bookmark_badges()

    def _update_novel_bookmark(self, novel_id: str, bookmarked: bool, _bm_id: str = ''):
        if not novel_id:
            return
        if bookmarked:
            self.bookmarked_novel_ids.add(novel_id)
            self.unbookmarked_novel_ids.discard(novel_id)
        else:
            self.bookmarked_novel_ids.discard(novel_id)
            self.unbookmarked_novel_ids.add(novel_id)
            self.collection_view.remove_novel(novel_id)
        self.collection_view._render_grid()
        self.search_view.refresh_bookmark_badges()
        for dlg in list(self._open_author_dialogs):
            dlg.refresh_bookmark_badges()

    def _on_artworks_synced(self, ids: list):
        self.bookmarked_artwork_ids.update(ids)
        self.unbookmarked_artwork_ids.difference_update(ids)
        self.home_view.refresh()

    def _bookmark_history_entry(self, entry: WallpaperEntry):
        wid = entry.resolved_artwork_id
        if entry.is_built_in or not wid:
            self.show_notice('内置壁纸无需收藏到 Pixiv')
            return
        if self.is_bookmarked_state('artwork', wid, False):
            self.show_notice(f'已收藏：{entry.title}')
            return

        def _done(bm_id, err):
            if err:
                self.show_notice(str(err))
                return
            self._update_artwork_bookmark(wid, True, bm_id or '')
            self.show_notice(f'已收藏到 Pixiv：{entry.title}')

        self.gallery.bookmark_illust(wid, False, _done)

    def _toggle_artwork_bookmark_direct(self, artwork: PixivArtwork):
        cur = self.is_bookmarked_state('artwork', artwork.id, artwork.bookmarked)
        if cur:
            def _done(ok, err):
                if err or not ok:
                    self.show_notice(str(err or '取消收藏失败'))
                    return
                self._update_artwork_bookmark(artwork.id, False)
                self.show_notice('已取消作品收藏')

            self.gallery.unbookmark_illust(artwork.id, artwork.bookmark_id, _done)
        else:
            def _done(bm_id, err):
                if err:
                    self.show_notice(str(err))
                    return
                self._update_artwork_bookmark(artwork.id, True, bm_id or '')
                self.show_notice('已收藏作品')

            self.gallery.bookmark_illust(artwork.id, False, _done)

    def _toggle_novel_bookmark(self, novel: PixivNovel):
        cur = self.is_bookmarked_state('novel', novel.id, novel.bookmarked)
        if cur:
            def _done(ok, err):
                if err or not ok:
                    self.show_notice(str(err or '取消小说收藏失败'))
                    return
                self._update_novel_bookmark(novel.id, False)
                self.show_notice('已取消小说收藏')

            self.gallery.unbookmark_novel(novel.id, novel.bookmark_id, _done)
        else:
            def _done(bm_id, err):
                if err:
                    self.show_notice(str(err))
                    return
                self._update_novel_bookmark(novel.id, True, bm_id or '')
                self.show_notice('已收藏小说')

            self.gallery.bookmark_novel(novel.id, False, _done)

    def open_artwork_preview(self, artwork: PixivArtwork):
        is_bm = self.is_bookmarked_state('artwork', artwork.id, artwork.bookmarked)
        dlg = ArtworkPreviewDialog(artwork, self.gallery, self.media_cache, self.library, is_bm, self)
        dlg.wallpaper_applied.connect(lambda: self.show_notice(f'已设为壁纸：{artwork.title or artwork.id}'))
        dlg.open_author_requested.connect(self.open_author_profile)
        dlg.stage_batch_requested.connect(self.stage_artwork_id)
        dlg.bookmark_changed.connect(self._update_artwork_bookmark)
        dlg.exec()

    def open_author_profile(self, author_id: str, author_name: str):
        if not author_id:
            return
        dlg = AuthorProfileDialog(author_id, author_name, self.gallery, self.media_cache, self.is_bookmarked_state, self)
        self._open_author_dialogs.append(dlg)
        dlg.open_artwork_requested.connect(self.open_artwork_preview)
        dlg.open_novel_requested.connect(self.open_novel_reader)
        dlg.artwork_bookmark_toggled.connect(self._toggle_artwork_bookmark_direct)
        dlg.novel_bookmark_toggled.connect(self._toggle_novel_bookmark)
        dlg.finished.connect(lambda _=0, d=dlg: self._open_author_dialogs.remove(d) if d in self._open_author_dialogs else None)
        dlg.exec()

    def open_novel_reader(self, novel_id: str):
        if not novel_id:
            return
        is_bm = self.is_bookmarked_state('novel', novel_id, False)
        dlg = NovelReaderDialog(novel_id, self.gallery, is_bm, self)
        dlg.open_author_requested.connect(self.open_author_profile)
        dlg.bookmark_changed.connect(self._update_novel_bookmark)
        dlg.exec()

    def stage_artwork_id(self, illust_id: str) -> bool:
        if self._busy or self.controller.running:
            self.show_notice('批量任务正在执行，暂时无法加入队列')
            return False
        existing = parse_ids(self.input_edit.toPlainText())
        if illust_id not in existing:
            url = f'https://www.pixiv.net/artworks/{illust_id}'
            if self.input_edit.toPlainText().strip():
                self.input_edit.appendPlainText(url)
            else:
                self.input_edit.setPlainText(url)
        self.parse_input()
        self.switch_tab(0)
        self.show_notice(f'已加入待收藏队列：{illust_id}')
        return True

    # ------------------------------------------------------------------
    # Wallpaper, Effects, Theme & Auto-Rotation
    # ------------------------------------------------------------------

    def _on_wallpaper_library_changed(self):
        self._apply_theme_and_wallpaper()
        self.home_view.refresh()
        self.settings_view.set_history_count(len(self.library.history()), self.settings.get('rotation_minutes', 0))

    def _apply_theme_and_wallpaper(self):
        entry = self.library.current()
        path = self.library.file_for(entry.key)
        central = self.centralWidget()
        mode = self.settings.get('theme_mode', 'light')
        dynamic = bool(self.settings.get('dynamic_tint', True))
        central.set_theme_mode(mode)
        central.set_background(path)
        if self.login_dialog:
            self.login_theme.set_theme_mode(mode)
            self.login_theme.set_background(path)
        self.setStyleSheet(build_stylesheet(mode, entry.color, dynamic_tint=dynamic))
        mode_labels = {'light': '☀ 浅色', 'dark': '☾ 石墨', 'mist': '☁ 白雾'}
        self.quick_theme_button.setText(mode_labels.get(mode, '☀ 浅色'))
        self.settings_view.sync_theme_mode(mode)
        if entry.key == AUTUMN.key:
            self.settings['wallpaper'] = WALLPAPERS[0]
        elif entry.key == PINK.key:
            self.settings['wallpaper'] = WALLPAPERS[1]

    def _cycle_theme_mode(self):
        cur = self.settings.get('theme_mode', 'light')
        idx = THEME_MODES.index(cur) if cur in THEME_MODES else 0
        nxt = THEME_MODES[(idx + 1) % len(THEME_MODES)]
        self._set_theme_mode(nxt)
        names = {'light': '纸艺浅色', 'dark': '深色石墨', 'mist': '白雾玻璃'}
        self.show_notice(f'已切换材质：{names[nxt]}')

    def _preview_effects(self, fx: dict):
        self.centralWidget().set_effects(fx)

    def _save_effects(self, fx: dict):
        self.settings['effects'] = dict(fx)
        self.centralWidget().set_effects(fx)
        self._persist_settings()

    def _set_theme_mode(self, mode: str):
        self.settings['theme_mode'] = mode
        self._persist_settings()
        self._apply_theme_and_wallpaper()

    def _set_dynamic_tint(self, enabled: bool):
        self.settings['dynamic_tint'] = bool(enabled)
        self._persist_settings()
        self._apply_theme_and_wallpaper()

    def _set_grid_columns(self, cols: int):
        self.settings['grid_columns'] = cols
        self._persist_settings()
        self.collection_view.set_grid_columns(cols)
        self.search_view.set_grid_columns(cols)

    def _set_rotation_minutes(self, minutes: int):
        self.settings['rotation_minutes'] = minutes
        self._persist_settings()
        self._apply_rotation_schedule()
        self.settings_view.set_history_count(len(self.library.history()), minutes)
        self.show_notice('已关闭定时轮换' if minutes <= 0 else f'已开启定时轮换（每 {minutes} 分钟）')

    def _apply_rotation_schedule(self):
        minutes = int(self.settings.get('rotation_minutes', 0))
        if minutes > 0:
            self._rotation_timer.start(minutes * 60_000)
        else:
            self._rotation_timer.stop()

    def _on_auto_rotate(self):
        picked = self.library.shuffle(saved_only=True)
        if picked is not None:
            self.show_notice(f'自动轮换壁纸：{picked.title}')

    def _clear_wallpaper_history(self):
        self.library.clear()
        self.show_notice('已清除本地壁纸历史')

    def _persist_settings(self):
        try:
            save_settings(self.settings)
        except OSError as error:
            self.log('设置已应用，但保存失败：' + str(error))

    def toggle_wallpaper(self):
        central = self.centralWidget()
        showing = not central.wallpaper_only
        central.set_wallpaper_only(showing)
        self.interface.setVisible(not showing)
        self.wallpaper_button.setText('再见兽娘麻麻⊙﹏⊙' if showing else '看看兽娘麻麻˃ 𖥦 ˂ ')

    def cycle_wallpaper(self):
        entry = self.library.cycle_built_in()
        if not self.centralWidget().set_background(self.library.file_for(entry.key)):
            QMessageBox.warning(self, '壁纸加载失败', '无法读取壁纸图片，请完整解压程序包后重试。')
            return
        self._persist_settings()
        self.show_notice(f'已切换壁纸：{entry.title}')

    # ------------------------------------------------------------------
    # Legacy WPF Switcher & Login / Proxy / Batch Controls
    # ------------------------------------------------------------------

    def switch_version(self):
        if self.version_switcher:
            self.version_switcher.switch_to_legacy()

    def _refresh_version_button(self):
        pending = self.version_switcher is not None and self.version_switcher.pending
        blocked = self.version_switcher is not None and self.version_switcher.shutdown_blocked
        login_open = self.login_dialog is not None and self.login_dialog.isVisible()
        self.version_button.setEnabled(not self._busy and not pending and not blocked and not login_open)
        self.interface.setEnabled(not pending)
        for widget in (self.bookmark_button, self.remove_button,
                       self.quick_public_button, self.quick_private_button):
            widget.setEnabled(not self._busy and not pending and not blocked)

    def _version_error(self, message):
        self.log(message)
        QMessageBox.warning(self, '版本切换', message)

    def eventFilter(self, watched, event):
        if watched is self.login_dialog and event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            self._refresh_version_button()
        return super().eventFilter(watched, event)

    def log(self, text):
        self.log_edit.appendPlainText(f'[{datetime.now():%H:%M:%S}] {text}')

    def _invalidate_ids(self):
        self.ids = []
        self.id_count.setText('等待解析')

    def parse_input(self):
        self.ids = parse_ids(self.input_edit.toPlainText())
        self.id_count.setText(f'已识别 {len(self.ids)} 个')
        self.log(f'解析完成：{len(self.ids)} 个作品 ID（已去重）。')

    def paste_input(self):
        self.input_edit.insertPlainText(QApplication.clipboard().text())
        self.parse_input()

    def import_txt(self):
        paths, _ = QFileDialog.getOpenFileNames(self, '导入作品列表', '', '文本文件 (*.txt);;所有文件 (*)')
        if paths:
            self.import_files(paths)

    def import_files(self, paths):
        for value in paths:
            try:
                path = Path(value)
                if path.suffix.lower() != '.txt':
                    raise ValueError('请拖入 TXT 文件')
                if path.stat().st_size > 2 * 1024 * 1024:
                    raise ValueError('TXT 文件超过 2 MB，请分批导入')
                raw = path.read_bytes()
                if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
                    text = raw.decode('utf-16')
                else:
                    try:
                        text = raw.decode('utf-8-sig')
                    except UnicodeDecodeError:
                        text = raw.decode('gb18030')
                self.input_edit.appendPlainText(text)
                self.log(f'已导入 {path.name}')
            except (OSError, UnicodeError, ValueError) as error:
                QMessageBox.warning(self, '导入失败', str(error))
        self.parse_input()

    def _checking_changed(self, checking: bool):
        self._checking_login = bool(checking)
        self.refresh_button.setVisible(not self._checking_login)
        self.cancel_check_button.setVisible(self._checking_login)
        self.cancel_check_button.setEnabled(self._checking_login and not self._busy)
        self.settings_view.set_checking_login(self._checking_login)
        if hasattr(self, 'login_cancel_check_button') and self.login_cancel_check_button is not None:
            self.login_cancel_check_button.setVisible(self._checking_login)

    def cancel_login_check(self):
        if hasattr(self.session, 'cancel_login_check') and self.session.cancel_login_check():
            self.log('已手动中断登录状态检查。')
            self.show_notice('已中断登录检查')

    def _login_changed(self, logged_in, text):
        self.login_label.setText(('● ' if logged_in else '○ ') + text)
        is_dark = self.settings.get('theme_mode') == 'dark'
        ok_color = '#6bd4a5' if is_dark else '#1f7a56'
        warn_color = '#e0a96d' if is_dark else '#8a5d2e'
        self.login_label.setStyleSheet(f'color: {ok_color if logged_in else warn_color}; font-size: 12px; font-weight: 600;')
        self.settings_view.set_login_status(text)

    def show_login(self):
        if self.login_dialog is None:
            self.login_dialog = QDialog(self)
            self.login_dialog.installEventFilter(self)
            self.login_dialog.setWindowTitle('登录 Pixiv · 使用官方网站')
            self.login_dialog.resize(1060, 790)
            layout = QVBoxLayout(self.login_dialog)
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(10)
            theme = ThemeWidget(background=self.settings['wallpaper'])
            theme.set_theme_mode(self.settings.get('theme_mode', 'light'))
            theme.set_background(self.library.file_for(self.library.current().key))
            self.login_theme = theme
            theme_layout = QHBoxLayout(theme)
            theme_layout.setContentsMargins(14, 10, 14, 10)
            theme_layout.addWidget(QLabel('请在 Pixiv 官方网页完成登录，成功后点击「返回首页并检查」。'), 1)
            theme_layout.addWidget(button('打开登录页', self.session.open_login, 'pillBtn'))
            theme_layout.addWidget(button('返回首页并检查', self.session.load_home, 'primary'))
            self.login_cancel_check_button = button('中断检查', self.cancel_login_check, 'danger')
            self.login_cancel_check_button.setVisible(self._checking_login)
            theme_layout.addWidget(self.login_cancel_check_button)
            layout.addWidget(theme)
            layout.addWidget(self.session.view, 1)
            layout.addWidget(button('完成，返回主界面', self.login_dialog.hide, 'softAccent'))
        self.login_dialog.show()
        self.login_dialog.raise_()
        if not self.session.logged_in:
            self.session.open_login()

    def clear_login(self):
        if QMessageBox.question(self, '清除登录', '清除这台电脑保存的 Pixiv 登录 Cookie 与画廊缓存？') == QMessageBox.StandardButton.Yes:
            self.session.clear_login()
            self.gallery.clear_caches()
            self.media_cache.clear()
            self.bookmarked_artwork_ids.clear()
            self.unbookmarked_artwork_ids.clear()
            self.bookmarked_novel_ids.clear()
            self.unbookmarked_novel_ids.clear()
            self.collection_view.clear_state()
            self.search_view.clear_state()
            self.home_view.refresh()
            self.log('已请求清除登录 Cookie 及本地画廊缓存。')

    def proxy_settings(self):
        value, accepted = QInputDialog.getText(
            self,
            '代理设置',
            '留空使用系统网络；或填写本机代理，例如：\nhttp://127.0.0.1:7890 或 socks5://127.0.0.1:1080\n保存后重启软件生效。',
            text=self.settings['proxy'],
        )
        if not accepted:
            return
        value = value.strip()
        try:
            if value:
                parsed = urlparse(value)
                if (
                    parsed.scheme not in ('http', 'socks5')
                    or not parsed.hostname
                    or not parsed.port
                    or parsed.username
                    or parsed.password
                    or parsed.path not in ('', '/')
                    or parsed.query
                    or parsed.fragment
                ):
                    raise ValueError('使用 http://地址:端口 或 socks5://地址:端口；不支持账号密码。')
            self.settings['proxy'] = value
            save_settings(self.settings)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, '代理设置未保存', str(error))
            return
        self.log('代理设置已保存，重启软件后生效。')
        QMessageBox.information(self, '已保存', '请关闭并重新打开软件，使代理设置生效。')

    def start_batch(self, action, private=None, quick=False):
        if self._busy or self.controller.running:
            return
        if self.version_switcher and (self.version_switcher.pending or self.version_switcher.shutdown_blocked):
            return
        self.parse_input()
        if not self.ids:
            QMessageBox.information(self, '没有作品 ID', '请粘贴作品链接、数字列表或带 ID 标记的文本。')
            return
        if not self.session.logged_in:
            QMessageBox.information(self, '请先登录', '请先完成 Pixiv 登录并检查登录状态。')
            self.show_login()
            return
        target_private = self.private_radio.isChecked() if private is None else private
        if action == 'remove':
            confirm = QMessageBox.question(
                self,
                '批量取消收藏',
                f'将取消输入列表中 {len(self.ids)} 个作品的收藏。公开与私密均会取消，未收藏会跳过。\n确定开始？',
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return
        elif not quick and QMessageBox.question(
            self,
            '开始收藏',
            f'将处理 {len(self.ids)} 个作品，目标为{"私密" if target_private else "公开"}收藏。\n'
            '不同模式会先取消再重建，收藏时间和收藏 ID 会变化。\n确定开始？',
        ) != QMessageBox.StandardButton.Yes:
            return
        (self.private_radio if target_private else self.public_radio).setChecked(True)
        self.table.setRowCount(0)
        self._update_summary_badges(0, 0, 0)
        self._set_busy(True)
        self.log(
            f'开始任务：{len(self.ids)} 个作品，操作：'
            + ('取消收藏' if action == 'remove' else ('快速' if quick else '') + ('私密' if target_private else '公开') + '收藏')
        )
        self.controller.start(self.ids, action, target_private)

    def _update_summary_badges(self, ok_n: int, skip_n: int, fail_n: int):
        self.stat_ok.setText(f'成功 {ok_n}')
        self.stat_skip.setText(f'跳过 {skip_n}')
        self.stat_fail.setText(f'失败 {fail_n}')
        self.summary_label.setText(f'成功 {ok_n}    跳过 {skip_n}    失败 {fail_n}')

    def _set_busy(self, busy):
        self._busy = busy
        for widget in (
            self.input_edit, self.parse_button, self.paste_button, self.import_button,
            self.clear_button, self.bookmark_button, self.remove_button,
            self.quick_public_button, self.quick_private_button, self.public_radio,
            self.private_radio, self.login_button, self.refresh_button, self.cancel_check_button,
            self.clear_login_button, self.proxy_button,
        ):
            widget.setEnabled(not busy)
        if not busy:
            self.cancel_check_button.setEnabled(getattr(self, '_checking_login', False))
        self.pause_button.setEnabled(busy)
        self.stop_button.setEnabled(busy)
        self.export_button.setEnabled(not busy)
        if self.login_dialog:
            self.login_dialog.setEnabled(not busy)
        self._refresh_version_button()

    def pause(self):
        self.controller.toggle_pause()
        self.pause_button.setText('继续' if self.controller.paused else '暂停')

    def _progress(self, completed, total):
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(completed)
        self.progress_bar.setFormat(f'{completed} / {total}')

    def _item_done(self, result):
        labels = {'success': '成功', 'skipped': '跳过', 'failed': '失败'}
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, text in enumerate((result.illust_id, labels[result.status], result.message)):
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            self.table.setItem(row, column, item)
        self.table.scrollToBottom()
        counts = {key: sum(r.status == key for r in self.controller.results) for key in labels}
        self._update_summary_badges(counts['success'], counts['skipped'], counts['failed'])
        self.log(f'{result.illust_id} · {labels[result.status]} · {result.message}')

    def _finished(self):
        self._set_busy(False)
        self.pause_button.setText('暂停')
        remaining = len(self.controller.ids) - self.controller.index
        text = f'已停止，剩余 {remaining} 个作品未处理' if remaining else '任务完成'
        self.task_label.setText(text)
        self.log(text + '。' + self.summary_label.text())

    def export_results(self):
        if not self.controller.results:
            QMessageBox.information(self, '无结果', '请先执行任务。')
            return
        path, _ = QFileDialog.getSaveFileName(self, '导出结果', 'Pixiv结果.csv', 'CSV 文件 (*.csv)')
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8-sig', newline='') as handle:
                writer = csv.writer(handle)
                writer.writerow(['作品ID', '结果', '说明'])
                for result in self.controller.results:
                    values = [result.illust_id, result.status, result.message]
                    writer.writerow(["'" + value if value.startswith(('=', '+', '-', '@')) else value for value in values])
                for illust_id in self.controller.ids[len(self.controller.results):]:
                    writer.writerow([illust_id, 'unprocessed', '未处理'])
            self.log('结果已导出。')
        except OSError as error:
            QMessageBox.warning(self, '导出失败', str(error))

    def save_log(self):
        path, _ = QFileDialog.getSaveFileName(self, '保存日志', 'Pixiv日志.txt', '文本文件 (*.txt)')
        if path:
            try:
                Path(path).write_text(self.log_edit.toPlainText(), encoding='utf-8-sig')
            except OSError as error:
                QMessageBox.warning(self, '保存失败', str(error))

    def closeEvent(self, event):
        if self.controller.running:
            self.controller.stop()
            QMessageBox.information(self, '等待当前作品完成', '已请求停止。当前作品的核验/恢复结束后，请再关闭窗口。')
            event.ignore()
        else:
            if self.version_switcher and not self.version_switcher.request_close():
                event.ignore()
                return
            self._rotation_timer.stop()
            self.library.unobserve(self._on_wallpaper_library_changed)
            if self.login_dialog:
                self.login_dialog.hide()
            event.accept()
            self.closed.emit()
