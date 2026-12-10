"""Reusable gallery-grade Qt components: Rounded Cover Artwork, Hero Banner, Segmented Pills, Glass Cards."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget


class RoundedImageWidget(QWidget):
    """Crisp antialiased rounded-corner Cover image canvas with optional corner badge and hover glow."""

    clicked = Signal()

    def __init__(
        self,
        radius: int = 12,
        placeholder_color: str = '#252630',
        placeholder_text: str = '',
        clickable: bool = False,
        circle: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._radius = radius
        self._circle = circle
        self._placeholder_color = QColor(placeholder_color)
        self._placeholder_text = placeholder_text
        self._badge = ''
        self._clickable = clickable
        self._hovered = False
        if clickable:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_pixmap(self, pixmap: QPixmap | None):
        self._pixmap = pixmap
        self.update()

    def set_badge(self, text: str):
        self._badge = text
        self.update()

    def set_placeholder_color(self, hex_color: str):
        self._placeholder_color = QColor(hex_color)
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._clickable and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        if self._circle:
            path.addEllipse(rect)
        else:
            path.addRoundedRect(rect, self._radius, self._radius)

        painter.save()
        painter.setClipPath(path)
        painter.fillRect(rect, self._placeholder_color)

        if self._pixmap is not None and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            # Portrait-friendly upper-third focus so character faces are not cropped off
            y = int((self.height() - scaled.height()) * 0.25) if scaled.height() > self.height() else (self.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        elif self._placeholder_text:
            painter.setPen(QColor(220, 218, 224, 150))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._placeholder_text)

        if self._hovered and self._clickable:
            painter.fillRect(rect, QColor(255, 255, 255, 16))

        if self._badge:
            font = QFont(self.font())
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            bw = fm.horizontalAdvance(self._badge) + 16
            bh = 22
            brect = QRectF(self.width() - bw - 8, 8, bw, bh)
            bpath = QPainterPath()
            bpath.addRoundedRect(brect, 11, 11)
            painter.fillPath(bpath, QColor(14, 15, 20, 185))
            painter.setPen(QPen(QColor(255, 255, 255, 55), 0.8))
            painter.drawPath(bpath)
            painter.setPen(QColor(246, 243, 238))
            painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, self._badge)

        painter.restore()
        rim = QColor(255, 255, 255, 95 if (self._hovered and self._clickable) else 36)
        painter.setPen(QPen(rim, 1.0))
        painter.drawPath(path)
        painter.end()


class HeroBannerWidget(QWidget):
    """Full-bleed rounded hero artwork stage with bottom editorial gradient scrim."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._kicker = '当前壁纸'
        self._title = '未设置壁纸'
        self._subtitle = '轻点画面进入沉浸全屏预览'
        self._accent = QColor('#c59b78')
        self.setMinimumHeight(290)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def set_content(self, pixmap: QPixmap | None, title: str, subtitle: str, accent_hex: str):
        self._pixmap = pixmap
        self._title = title or '未设置壁纸'
        self._subtitle = subtitle
        self._accent = QColor(accent_hex)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)

        painter.save()
        painter.setClipPath(path)
        painter.fillRect(rect, QColor(18, 18, 24))

        if self._pixmap is not None and not self._pixmap.isNull():
            pw, ph = max(1, self._pixmap.width()), max(1, self._pixmap.height())
            ww, wh = max(1, self.width()), max(1, self.height())
            img_ratio = pw / float(ph)
            box_ratio = ww / float(wh)
            if img_ratio < box_ratio * 0.88:
                # Portrait/tall artwork inside wide banner: blurred ambient fill + full uncropped artwork
                tiny = self._pixmap.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                amb = tiny.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                painter.drawPixmap((ww - amb.width()) // 2, (wh - amb.height()) // 2, amb)
                painter.fillRect(rect, QColor(12, 13, 18, 96))
                fit = self._pixmap.scaled(
                    self.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                fx = (ww - fit.width()) // 2
                fy = (wh - fit.height()) // 2
                painter.drawPixmap(fx, fy, fit)
                painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
                painter.drawRect(QRectF(fx + 0.5, fy + 0.5, fit.width() - 1, fit.height() - 1))
            else:
                scaled = self._pixmap.scaled(
                    self.size(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                y = int((wh - scaled.height()) * 0.28) if scaled.height() > wh else (wh - scaled.height()) // 2
                painter.drawPixmap((ww - scaled.width()) // 2, y, scaled)

        # Bottom cinematic scrim for sharp text contrast
        scrim_h = min(155, self.height() * 0.58)
        scrim_rect = QRectF(0, self.height() - scrim_h, self.width(), scrim_h)
        grad = QLinearGradient(0, scrim_rect.top(), 0, scrim_rect.bottom())
        grad.setColorAt(0.0, QColor(10, 10, 14, 0))
        grad.setColorAt(0.45, QColor(10, 10, 14, 150))
        grad.setColorAt(1.0, QColor(10, 10, 14, 228))
        painter.fillRect(scrim_rect, grad)

        # Kicker
        k_font = QFont(self.font())
        k_font.setPointSize(9)
        k_font.setBold(True)
        painter.setFont(k_font)
        painter.setPen(self._accent)
        painter.drawText(QRectF(20, self.height() - 88, self.width() - 40, 20), Qt.AlignmentFlag.AlignLeft, self._kicker)

        # Title
        t_font = QFont(self.font())
        t_font.setPointSize(16)
        t_font.setBold(True)
        painter.setFont(t_font)
        painter.setPen(QColor(248, 245, 240))
        elided_title = painter.fontMetrics().elidedText(self._title, Qt.TextElideMode.ElideRight, self.width() - 40)
        painter.drawText(QRectF(20, self.height() - 66, self.width() - 40, 32), Qt.AlignmentFlag.AlignLeft, elided_title)

        # Subtitle
        s_font = QFont(self.font())
        s_font.setPointSize(9)
        painter.setFont(s_font)
        painter.setPen(QColor(214, 210, 204))
        elided_sub = painter.fontMetrics().elidedText(self._subtitle, Qt.TextElideMode.ElideRight, self.width() - 40)
        painter.drawText(QRectF(20, self.height() - 32, self.width() - 40, 22), Qt.AlignmentFlag.AlignLeft, elided_sub)

        painter.restore()
        painter.setPen(QPen(QColor(255, 255, 255, 58), 1.0))
        painter.drawPath(path)
        painter.end()


class SegmentedControl(QFrame):
    """Sleek pill-shaped segmented tab selector."""

    changed = Signal(int)

    def __init__(self, labels: list[str], initial: int = 0, parent=None):
        super().__init__(parent)
        self.setObjectName('segmentBar')
        self._index = initial
        self._buttons: list[QPushButton] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)
        for idx, text in enumerate(labels):
            btn = QPushButton(text)
            btn.setObjectName('segBtnActive' if idx == initial else 'segBtn')
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _=False, i=idx: self.set_index(i, emit=True))
            lay.addWidget(btn)
            self._buttons.append(btn)

    @property
    def current_index(self) -> int:
        return self._index

    def set_index(self, index: int, emit: bool = False):
        if not (0 <= index < len(self._buttons)):
            return
        changed = index != self._index
        self._index = index
        for idx, btn in enumerate(self._buttons):
            btn.setObjectName('segBtnActive' if idx == index else 'segBtn')
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if emit and changed:
            self.changed.emit(index)

    def set_label(self, index: int, text: str):
        if 0 <= index < len(self._buttons):
            self._buttons[index].setText(text)


def make_glass_card(title: str = '', subtitle: str = '', margins=(14, 12, 14, 12), spacing: int = 8) -> tuple[QFrame, QVBoxLayout]:
    """Creates a borderless frosted glass card with clean typographic header (replaces QGroupBox)."""
    card = QFrame()
    card.setObjectName('glassCard')
    lay = QVBoxLayout(card)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    if title:
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        t_lbl = QLabel(title)
        t_lbl.setObjectName('sectionTitle')
        header.addWidget(t_lbl)
        if subtitle:
            s_lbl = QLabel(subtitle)
            s_lbl.setObjectName('muted')
            header.addWidget(s_lbl)
        header.addStretch()
        lay.addLayout(header)
    return card, lay


class FlowLayout(QLayout):
    """Standard wrapping FlowLayout for tag chips and metadata badges."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            w = item.sizeHint().width()
            h = item.sizeHint().height()
            if x + w > effective.right() and line_height > 0:
                x = effective.x()
                y += line_height + self._spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item.sizeHint()))
            x += w + self._spacing
            line_height = max(line_height, h)
        return y + line_height - rect.y() + m.bottom()
