"""Modern 3-layer glass theme tokens, stylesheet builder, and live-effect wallpaper canvas."""

from __future__ import annotations

import colorsys
import io
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from app_config import resource_path

DEFAULT_ACCENT = '#c59b78'


def _hex_to_rgb(color_hex: str) -> tuple[int, int, int]:
    cleaned = (color_hex or DEFAULT_ACCENT).lstrip('#')
    if len(cleaned) != 6:
        return (197, 155, 120)
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return (197, 155, 120)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f'#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}'


def _rel_luminance(rgb: tuple[int, int, int]) -> float:
    def _ch(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    return 0.2126 * _ch(rgb[0]) + 0.7152 * _ch(rgb[1]) + 0.0722 * _ch(rgb[2])


def _contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def contrast_corrected_accent(seed_hex: str, is_dark: bool) -> str:
    r, g, b = _hex_to_rgb(seed_hex)
    hue, _, _ = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    bg = (24, 25, 30) if is_dark else (248, 246, 242)
    sat = 0.36 if is_dark else 0.54
    val = 0.85 if is_dark else 0.48
    for _ in range(12):
        rr, gg, bb = colorsys.hsv_to_rgb(hue, sat, val)
        cand = (int(rr * 255), int(gg * 255), int(bb * 255))
        if _contrast_ratio(cand, bg) >= 4.5:
            return _rgb_to_hex(*cand)
        if is_dark:
            val = min(0.96, val + 0.03)
            sat = max(0.18, sat - 0.02)
        else:
            val = max(0.24, val - 0.04)
            sat = min(0.68, sat + 0.03)
    rr, gg, bb = colorsys.hsv_to_rgb(hue, sat, val)
    return _rgb_to_hex(int(rr * 255), int(gg * 255), int(bb * 255))


def theme_tokens(theme_mode: str = 'dark', accent_hex: str = DEFAULT_ACCENT, dynamic_tint: bool = True) -> dict:
    is_dark = theme_mode == 'dark'
    is_mist = theme_mode == 'mist'
    accent = contrast_corrected_accent(accent_hex, is_dark) if dynamic_tint else ('#c59b78' if is_dark else '#2b7bb9')
    ar, ag, ab = _hex_to_rgb(accent)
    on_accent = '#141210' if _rel_luminance((ar, ag, ab)) > 0.36 else '#fffcf8'
    accent_hover = (
        _rgb_to_hex(min(255, ar + 16), min(255, ag + 16), min(255, ab + 16))
        if is_dark
        else _rgb_to_hex(max(0, ar - 16), max(0, ag - 16), max(0, ab - 16))
    )

    if is_dark:
        return {
            'is_dark': True,
            'accent': accent,
            'accent_rgb': f'{ar}, {ag}, {ab}',
            'accent_hover': accent_hover,
            'on_accent': on_accent,
            'text': '#f3f0ea',
            'text_muted': '#a6a2ad',
            'text_subtle': '#7c7782',
            'rail_bg': 'rgba(18, 19, 24, 214)',
            'card_bg': 'rgba(24, 25, 31, 208)',
            'card_elevated': 'rgba(34, 36, 44, 224)',
            'pill_bg': 'rgba(22, 23, 29, 198)',
            'rim': 'rgba(255, 255, 255, 32)',
            'rim_strong': 'rgba(255, 255, 255, 52)',
            'input_bg': 'rgba(14, 15, 20, 215)',
            'btn_bg': 'rgba(40, 42, 52, 210)',
            'btn_hover': f'rgba({ar}, {ag}, {ab}, 54)',
            'row_alt': 'rgba(255, 255, 255, 9)',
            'danger': '#ff9684',
            'danger_soft': 'rgba(255, 150, 132, 34)',
            'danger_rim': 'rgba(255, 150, 132, 110)',
            'ok': '#6bd4a5',
            'ok_soft': 'rgba(107, 212, 165, 30)',
            'dialog_bg': '#121318',
            'scroll_handle': 'rgba(255, 255, 255, 58)',
        }
    if is_mist:
        return {
            'is_dark': False,
            'accent': accent,
            'accent_rgb': f'{ar}, {ag}, {ab}',
            'accent_hover': accent_hover,
            'on_accent': on_accent,
            'text': '#1c1e24',
            'text_muted': '#525864',
            'text_subtle': '#737985',
            'rail_bg': 'rgba(250, 249, 247, 194)',
            'card_bg': 'rgba(255, 255, 255, 178)',
            'card_elevated': 'rgba(255, 255, 255, 214)',
            'pill_bg': 'rgba(252, 251, 249, 198)',
            'rim': 'rgba(255, 255, 255, 228)',
            'rim_strong': 'rgba(20, 24, 34, 34)',
            'input_bg': 'rgba(255, 255, 255, 208)',
            'btn_bg': 'rgba(255, 255, 255, 206)',
            'btn_hover': f'rgba({ar}, {ag}, {ab}, 34)',
            'row_alt': 'rgba(20, 24, 34, 8)',
            'danger': '#a8382c',
            'danger_soft': 'rgba(168, 56, 44, 24)',
            'danger_rim': 'rgba(168, 56, 44, 96)',
            'ok': '#1f7a56',
            'ok_soft': 'rgba(31, 122, 86, 26)',
            'dialog_bg': '#f3f1ed',
            'scroll_handle': 'rgba(28, 30, 36, 56)',
        }
    # Warm Paper Light
    return {
        'is_dark': False,
        'accent': accent,
        'accent_rgb': f'{ar}, {ag}, {ab}',
        'accent_hover': accent_hover,
        'on_accent': on_accent,
        'text': '#1f232b',
        'text_muted': '#5a606c',
        'text_subtle': '#80858f',
        'rail_bg': 'rgba(251, 249, 245, 224)',
        'card_bg': 'rgba(252, 250, 246, 218)',
        'card_elevated': 'rgba(255, 255, 255, 238)',
        'pill_bg': 'rgba(252, 250, 246, 226)',
        'rim': 'rgba(255, 255, 255, 242)',
        'rim_strong': 'rgba(31, 35, 43, 28)',
        'input_bg': 'rgba(255, 255, 255, 232)',
        'btn_bg': 'rgba(255, 255, 255, 232)',
        'btn_hover': f'rgba({ar}, {ag}, {ab}, 32)',
        'row_alt': 'rgba(31, 35, 43, 8)',
        'danger': '#b23b32',
        'danger_soft': 'rgba(178, 59, 50, 24)',
        'danger_rim': 'rgba(178, 59, 50, 96)',
        'ok': '#1f7a56',
        'ok_soft': 'rgba(31, 122, 86, 24)',
        'dialog_bg': '#f4f1ec',
        'scroll_handle': 'rgba(31, 35, 43, 52)',
    }


def build_stylesheet(theme_mode: str = 'light', accent_hex: str = DEFAULT_ACCENT, dynamic_tint: bool = True) -> str:
    t = theme_tokens(theme_mode, accent_hex, dynamic_tint)
    ar = t['accent_rgb']
    return f'''
QWidget {{
    font-family: "Microsoft YaHei UI", "Segoe UI Variable", "Segoe UI Historic", "Segoe UI", sans-serif;
    font-size: 13px;
    color: {t['text']};
}}
QDialog {{
    background: {t['dialog_bg']};
}}
QLabel {{
    background: transparent;
}}
QLabel#brandTitle {{
    font-size: 17px;
    font-weight: 700;
    color: {t['text']};
    letter-spacing: -0.3px;
}}
QLabel#pageTitle {{
    font-size: 24px;
    font-weight: 700;
    color: {t['text']};
    letter-spacing: -0.5px;
}}
QLabel#sectionTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {t['text']};
}}
QLabel#muted {{
    color: {t['text_muted']};
    font-size: 12px;
}}
QLabel#subtle {{
    color: {t['text_subtle']};
    font-size: 11px;
}}
QLabel#accentLabel {{
    color: {t['accent']};
    font-weight: 600;
}}
QLabel#versionPill {{
    background: rgba({ar}, 38);
    color: {t['accent']};
    border: 1px solid rgba({ar}, 90);
    border-radius: 9px;
    padding: 1px 7px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#noticePill {{
    background: {t['pill_bg']};
    color: {t['text']};
    border: 1px solid rgba({ar}, 115);
    border-radius: 14px;
    padding: 4px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QLabel#statOk {{
    background: {t['ok_soft']};
    color: {t['ok']};
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QLabel#statMuted {{
    background: {t['card_elevated']};
    color: {t['text_muted']};
    border: 1px solid {t['rim_strong']};
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QLabel#statDanger {{
    background: {t['danger_soft']};
    color: {t['danger']};
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QFrame#topCapsule {{
    background: {t['pill_bg']};
    border: 1px solid {t['rim']};
    border-radius: 16px;
}}
QFrame#pageHeader {{
    background: {t['card_bg']};
    border: 1px solid {t['rim']};
    border-radius: 16px;
}}
QFrame#sideRail {{
    background: {t['rail_bg']};
    border: 1px solid {t['rim']};
    border-radius: 20px;
}}
QFrame#glassCard {{
    background: {t['card_bg']};
    border: 1px solid {t['rim']};
    border-radius: 18px;
}}
QFrame#subCard {{
    background: {t['card_elevated']};
    border: 1px solid {t['rim_strong']};
    border-radius: 14px;
}}
QFrame#segmentBar {{
    background: {t['input_bg']};
    border: 1px solid {t['rim_strong']};
    border-radius: 12px;
    padding: 2px;
}}
QFrame#dividerLine {{
    background: {t['rim_strong']};
    max-height: 1px;
    min-height: 1px;
}}
QPushButton {{
    background: {t['btn_bg']};
    border: 1px solid {t['rim_strong']};
    color: {t['text']};
    border-radius: 10px;
    padding: 6px 13px;
    min-height: 20px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: {t['btn_hover']};
    border-color: {t['accent']};
}}
QPushButton:pressed {{
    background: rgba({ar}, 78);
}}
QPushButton:disabled {{
    color: {t['text_subtle']};
    background: {t['input_bg']};
    border-color: {t['rim']};
}}
QPushButton#primary {{
    background: {t['accent']};
    color: {t['on_accent']};
    border: 1px solid {t['accent']};
    font-weight: 700;
}}
QPushButton#primary:hover {{
    background: {t['accent_hover']};
    border-color: {t['accent_hover']};
}}
QPushButton#primary:disabled {{
    background: rgba({ar}, 85);
    color: {t['on_accent']};
    border-color: transparent;
}}
QPushButton#softAccent {{
    background: rgba({ar}, 34);
    color: {t['accent']};
    border: 1px solid rgba({ar}, 92);
    font-weight: 600;
}}
QPushButton#softAccent:hover {{
    background: rgba({ar}, 56);
    border-color: {t['accent']};
}}
QPushButton#danger {{
    background: {t['danger_soft']};
    color: {t['danger']};
    border: 1px solid {t['danger_rim']};
    font-weight: 600;
}}
QPushButton#danger:hover {{
    background: rgba(224, 92, 82, 64);
}}
QPushButton#ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {t['text_muted']};
    border-radius: 9px;
    padding: 5px 10px;
}}
QPushButton#ghost:hover {{
    background: {t['btn_hover']};
    color: {t['text']};
}}
QPushButton#pillBtn {{
    background: {t['btn_bg']};
    border: 1px solid {t['rim_strong']};
    color: {t['text']};
    border-radius: 14px;
    padding: 4px 12px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#pillBtn:hover {{
    background: {t['btn_hover']};
    border-color: {t['accent']};
}}
QPushButton#navItem {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    padding: 9px 14px;
    text-align: left;
    color: {t['text_muted']};
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#navItem:hover {{
    background: {t['btn_hover']};
    color: {t['text']};
}}
QPushButton#navItemActive {{
    background: rgba({ar}, 46);
    border: 1px solid rgba({ar}, 115);
    border-radius: 12px;
    padding: 9px 14px;
    text-align: left;
    color: {t['accent']};
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#segBtn {{
    background: transparent;
    border: none;
    border-radius: 9px;
    padding: 5px 14px;
    min-height: 18px;
    color: {t['text_muted']};
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#segBtn:hover {{
    color: {t['text']};
}}
QPushButton#segBtnActive {{
    background: {t['accent']};
    border: none;
    border-radius: 9px;
    padding: 5px 14px;
    min-height: 18px;
    color: {t['on_accent']};
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#tagChip {{
    background: rgba({ar}, 36);
    color: {t['accent']};
    border: 1px solid rgba({ar}, 110);
    border-radius: 12px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#tagChip:hover {{
    background: rgba({ar}, 64);
}}
QLineEdit, QPlainTextEdit, QTextBrowser, QListWidget, QComboBox {{
    background: {t['input_bg']};
    border: 1px solid {t['rim_strong']};
    color: {t['text']};
    border-radius: 11px;
    padding: 7px 10px;
    selection-background-color: rgba({ar}, 110);
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
    border: 1.5px solid {t['accent']};
}}
QTableWidget {{
    background: {t['input_bg']};
    alternate-background-color: {t['row_alt']};
    border: 1px solid {t['rim_strong']};
    border-radius: 11px;
    gridline-color: transparent;
    selection-background-color: rgba({ar}, 78);
    selection-color: {t['text']};
}}
QTableWidget::item {{
    padding: 5px 8px;
}}
QHeaderView::section {{
    background: {t['card_elevated']};
    color: {t['text_muted']};
    padding: 7px 8px;
    border: none;
    border-bottom: 1px solid {t['rim_strong']};
    font-size: 12px;
    font-weight: 600;
}}
QRadioButton, QCheckBox {{
    background: transparent;
    spacing: 7px;
    padding: 3px 4px;
    color: {t['text']};
    font-weight: 500;
}}
QRadioButton::indicator, QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 8px;
    border: 1.5px solid {t['rim_strong']};
    background: {t['input_bg']};
}}
QCheckBox::indicator {{
    border-radius: 5px;
}}
QRadioButton::indicator:checked, QCheckBox::indicator:checked {{
    background: {t['accent']};
    border-color: {t['accent']};
}}
QProgressBar {{
    border: none;
    border-radius: 4px;
    background: {t['input_bg']};
    min-height: 8px;
    max-height: 8px;
}}
QProgressBar::chunk {{
    background: {t['accent']};
    border-radius: 4px;
}}
QSlider::groove:horizontal {{
    height: 6px;
    border-radius: 3px;
    background: {t['rim_strong']};
}}
QSlider::sub-page:horizontal {{
    height: 6px;
    border-radius: 3px;
    background: {t['accent']};
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
    background: {t['accent']};
    border: 2px solid {t['on_accent']};
}}
QSplitter::handle {{
    background: transparent;
    width: 12px;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QWidget#qt_scrollarea_viewport, QWidget#scrollPage {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 7px;
    margin: 2px 0;
}}
QScrollBar::handle:vertical {{
    background: {t['scroll_handle']};
    border-radius: 3px;
    min-height: 28px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 7px;
    margin: 0 2px;
}}
QScrollBar::handle:horizontal {{
    background: {t['scroll_handle']};
    border-radius: 3px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    width: 0px;
}}
'''


def _render_effects_pixmap(source_path: Path, effects: dict) -> QPixmap:
    brightness = int(effects.get('brightness', 100))
    blur = int(effects.get('blur', 0))
    if brightness == 100 and blur == 0:
        return QPixmap(str(source_path))
    try:
        from PIL import Image, ImageEnhance, ImageFilter
        with Image.open(source_path) as img:
            work = img.convert('RGB')
            max_side = 1600 if blur == 0 else 960
            if max(work.size) > max_side:
                work.thumbnail((max_side, max_side))
            if brightness != 100:
                work = ImageEnhance.Brightness(work).enhance(max(0.35, min(1.4, brightness / 100.0)))
            if blur > 0:
                work = work.filter(ImageFilter.GaussianBlur(radius=max(0.5, blur * 0.22)))
            buf = io.BytesIO()
            work.save(buf, format='PNG')
            pix = QPixmap()
            if pix.loadFromData(buf.getvalue()):
                return pix
    except Exception:
        pass
    return QPixmap(str(source_path))


def _render_ambient_pixmap(source_path: Path, fallback: QPixmap, effects: dict) -> QPixmap:
    """Builds a silky Mica-style blurred atmospheric glow from the current wallpaper."""
    brightness = int(effects.get('brightness', 100))
    extra_blur = int(effects.get('blur', 0))
    try:
        if source_path.is_file():
            from PIL import Image, ImageEnhance, ImageFilter
            with Image.open(source_path) as img:
                work = img.convert('RGB')
                work.thumbnail((220, 220))
                if brightness != 100:
                    factor = max(0.55, min(1.28, brightness / 100.0))
                    work = ImageEnhance.Brightness(work).enhance(factor)
                work = ImageEnhance.Color(work).enhance(1.12)
                radius = 22.0 + extra_blur * 0.14
                work = work.filter(ImageFilter.GaussianBlur(radius=radius))
                buf = io.BytesIO()
                work.save(buf, format='PNG')
                pix = QPixmap()
                if pix.loadFromData(buf.getvalue()):
                    return pix
    except Exception:
        pass
    if not fallback.isNull():
        return fallback.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return fallback


class ThemeWidget(QWidget):
    """Ambient Mica-glow workspace backdrop + full uncropped immersive wallpaper stage."""

    def __init__(self, parent=None, background='background.png'):
        super().__init__(parent)
        self._source_path: Path = resource_path(background)
        self.background = QPixmap(str(self._source_path))
        self.wallpaper_only = False
        self.theme_mode = 'light'
        self.effects = {'brightness': 100, 'blur': 0, 'shade': 0}
        self._processed = self.background
        self._ambient = _render_ambient_pixmap(self._source_path, self.background, self.effects)

    def set_background(self, name_or_path) -> bool:
        path = (
            Path(name_or_path)
            if isinstance(name_or_path, Path) or Path(str(name_or_path)).is_file()
            else resource_path(str(name_or_path))
        )
        image = QPixmap(str(path))
        if image.isNull():
            return False
        self._source_path = path
        self.background = image
        self._rebuild_processed()
        self.update()
        return True

    def set_theme_mode(self, mode: str):
        self.theme_mode = mode
        self.update()

    def set_effects(self, effects: dict):
        self.effects = {
            'brightness': max(35, min(140, int(effects.get('brightness', 100)))),
            'blur': max(0, min(100, int(effects.get('blur', 0)))),
            'shade': max(0, min(85, int(effects.get('shade', 0)))),
        }
        self._rebuild_processed()
        self.update()

    def _rebuild_processed(self):
        if self._source_path.is_file():
            self._processed = _render_effects_pixmap(self._source_path, self.effects)
        else:
            self._processed = self.background
        self._ambient = _render_ambient_pixmap(self._source_path, self.background, self.effects)

    def set_wallpaper_only(self, enabled: bool):
        self.wallpaper_only = enabled
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self.wallpaper_only or self.theme_mode == 'dark':
            painter.fillRect(self.rect(), QColor(14, 15, 20))
        else:
            painter.fillRect(self.rect(), QColor(244, 241, 236))

        ambient = self._ambient if not self._ambient.isNull() else self.background
        if not ambient.isNull():
            amb_img = ambient.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (self.width() - amb_img.width()) // 2,
                (self.height() - amb_img.height()) // 2,
                amb_img,
            )

        if self.wallpaper_only:
            # Soft dark studio veil over ambient side fill, then full uncropped artwork below top capsule
            painter.fillRect(self.rect(), QColor(10, 11, 16, 122))
            pix = self._processed if not self._processed.isNull() else self.background
            if not pix.isNull():
                top_pad = 72
                bottom_pad = 16
                side_pad = 24
                avail_w = max(120, self.width() - side_pad * 2)
                avail_h = max(120, self.height() - top_pad - bottom_pad)
                image = pix.scaled(
                    avail_w,
                    avail_h,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                ix = (self.width() - image.width()) // 2
                iy = top_pad + (avail_h - image.height()) // 2
                painter.drawPixmap(ix, iy, image)
            shade = int(self.effects.get('shade', 0))
            if shade > 0:
                painter.fillRect(self.rect(), QColor(0, 0, 0, int(255 * shade / 100.0)))
            return

        # Workspace mode: silky Mica ambient glow with clean theme wash (no cropped artwork fragments)
        shade = int(self.effects.get('shade', 0))
        if shade > 0:
            painter.fillRect(self.rect(), QColor(0, 0, 0, int(190 * shade / 100.0)))

        grad = QLinearGradient(0, 0, 0, self.height())
        if self.theme_mode == 'dark':
            grad.setColorAt(0.0, QColor(14, 15, 21, 184))
            grad.setColorAt(1.0, QColor(10, 11, 16, 218))
        elif self.theme_mode == 'mist':
            grad.setColorAt(0.0, QColor(250, 249, 247, 134))
            grad.setColorAt(1.0, QColor(244, 242, 239, 168))
        else:
            grad.setColorAt(0.0, QColor(248, 245, 240, 178))
            grad.setColorAt(1.0, QColor(240, 236, 229, 206))
        painter.fillRect(self.rect(), grad)
        painter.end()
