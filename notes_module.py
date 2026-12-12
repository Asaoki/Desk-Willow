import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import (
    QEasingCurve,
    QMimeData,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QRadialGradient,
    QTextCursor,
    QTextDocument,
    QTextImageFormat,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizeGrip,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

ROLE_ID = Qt.ItemDataRole.UserRole
ROLE_TITLE = Qt.ItemDataRole.UserRole + 1
ROLE_PREVIEW = Qt.ItemDataRole.UserRole + 2
ROLE_DATE = Qt.ItemDataRole.UserRole + 3

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
IMG_SCHEME = "noteimg://"
IMG_PATTERN = re.compile(r"noteimg://([a-zA-Z0-9_.-]+)")


def _make_vector_icon(
    draw_fn: Callable[[QPainter, QColor], None],
    normal_color: str,
    disabled_color: str | None = None,
    size: int = 14,
) -> QIcon:
    icon = QIcon()
    dpr = 2.0

    def _render(color_hex: str) -> QPixmap:
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        draw_fn(p, QColor(color_hex))
        p.end()
        return pm

    icon.addPixmap(_render(normal_color), QIcon.Mode.Normal, QIcon.State.Off)
    if disabled_color:
        icon.addPixmap(_render(disabled_color), QIcon.Mode.Disabled, QIcon.State.Off)
    return icon


def _draw_search_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(5.8, 5.8), 3.7, 3.7)
    p.drawLine(QPointF(8.6, 8.6), QPointF(11.8, 11.8))


def _draw_plus_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(3.2, 7.0), QPointF(10.8, 7.0))
    p.drawLine(QPointF(7.0, 3.2), QPointF(7.0, 10.8))


def _draw_copy_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(5.2, 4.6, 6.2, 7.2), 1.5, 1.5)
    back = QPainterPath()
    back.moveTo(4.6, 9.4)
    back.lineTo(3.4, 9.4)
    back.quadTo(2.5, 9.4, 2.5, 8.5)
    back.lineTo(2.5, 3.1)
    back.quadTo(2.5, 2.2, 3.4, 2.2)
    back.lineTo(8.0, 2.2)
    back.quadTo(8.9, 2.2, 8.9, 3.1)
    back.lineTo(8.9, 4.0)
    p.drawPath(back)


def _draw_trash_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(2.4, 3.8), QPointF(11.6, 3.8))
    handle = QPainterPath()
    handle.moveTo(5.2, 3.8)
    handle.lineTo(5.2, 2.5)
    handle.quadTo(5.2, 2.1, 5.6, 2.1)
    handle.lineTo(8.4, 2.1)
    handle.quadTo(8.8, 2.1, 8.8, 2.5)
    handle.lineTo(8.8, 3.8)
    p.drawPath(handle)

    body = QPainterPath()
    body.moveTo(3.6, 3.8)
    body.lineTo(4.2, 10.9)
    body.quadTo(4.3, 11.7, 5.1, 11.7)
    body.lineTo(8.9, 11.7)
    body.quadTo(9.7, 11.7, 9.8, 10.9)
    body.lineTo(10.4, 3.8)
    p.drawPath(body)

    p.drawLine(QPointF(5.9, 5.9), QPointF(6.0, 9.4))
    p.drawLine(QPointF(8.1, 5.9), QPointF(8.0, 9.4))


def _set_placeholder_color(widget: QWidget, color_hex: str) -> None:
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(color_hex))
    widget.setPalette(pal)


@dataclass
class Note:
    id: str
    title: str
    content: str
    updated_at: str
    html: str = ""
    images: list[str] = field(default_factory=list)


class NotesStorage:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.images_dir = path.parent / "note_images"

    def ensure_images_dir(self) -> None:
        self.images_dir.mkdir(parents=True, exist_ok=True)

    def load(self) -> list[Note]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            notes: list[Note] = []
            for item in raw:
                if not isinstance(item, dict):
                    continue
                imgs = item.get("images", [])
                if not isinstance(imgs, list):
                    imgs = []
                notes.append(
                    Note(
                        id=str(item.get("id", uuid.uuid4())),
                        title=str(item.get("title", "")),
                        content=str(item.get("content", "")),
                        updated_at=str(item.get("updated_at", "")),
                        html=str(item.get("html", "")),
                        images=[str(x) for x in imgs if isinstance(x, str)],
                    )
                )
            return notes
        except (OSError, json.JSONDecodeError):
            return []

    def save(self, notes: list[Note]) -> None:
        data = [asdict(note) for note in notes]
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def save_image(self, image: QImage) -> str:
        self.ensure_images_dir()
        filename = f"{uuid.uuid4().hex}.png"
        target = self.images_dir / filename
        image.save(str(target), "PNG")
        return filename

    def save_image_file(self, src_path: Path) -> str | None:
        img = QImage(str(src_path))
        if img.isNull():
            return None
        self.ensure_images_dir()
        ext = src_path.suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
            ext = ".png"
        filename = f"{uuid.uuid4().hex}{ext}"
        target = self.images_dir / filename
        try:
            target.write_bytes(src_path.read_bytes())
        except OSError:
            if not img.save(str(target)):
                return None
        return filename

    def load_image(self, filename: str) -> QImage:
        path = self.images_dir / filename
        if not path.exists():
            return QImage()
        return QImage(str(path))

    def cleanup_unused_images(self, notes: list[Note]) -> None:
        if not self.images_dir.exists():
            return
        used: set[str] = set()
        for note in notes:
            used.update(note.images)
            if note.html:
                used.update(IMG_PATTERN.findall(note.html))

        for file_path in self.images_dir.iterdir():
            if file_path.is_file() and file_path.name not in used:
                try:
                    file_path.unlink()
                except OSError:
                    pass


class NoteCardDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return QSize(option.rect.width(), 68)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(option.rect).adjusted(2.0, 3.0, -2.0, -3.0)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        path = QPainterPath()
        path.addRoundedRect(rect, 10.0, 10.0)

        if selected:
            bg_grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            bg_grad.setColorAt(0.0, QColor("#321121"))
            bg_grad.setColorAt(0.55, QColor("#240D18"))
            bg_grad.setColorAt(1.0, QColor("#1B0A12"))
            painter.fillPath(path, QBrush(bg_grad))
            border_color = QColor("#E0295B")
            border_width = 1.15
        elif hovered:
            painter.fillPath(path, QBrush(QColor("#200E17")))
            border_color = QColor("#571F36")
            border_width = 1.0
        else:
            painter.fillPath(path, QBrush(QColor("#160B11")))
            border_color = QColor("#28111C")
            border_width = 1.0

        painter.setPen(QPen(border_color, border_width))
        painter.drawPath(path)

        if selected:
            glow_rect = QRectF(rect.left() + 1.5, rect.top() + 8.0, 6.0, rect.height() - 16.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 46, 99, 52))
            painter.drawRoundedRect(glow_rect, 3.0, 3.0)

            accent_rect = QRectF(rect.left() + 3.0, rect.top() + 10.0, 3.0, rect.height() - 20.0)
            bar_grad = QLinearGradient(accent_rect.topLeft(), accent_rect.bottomLeft())
            bar_grad.setColorAt(0.0, QColor("#FF6B97"))
            bar_grad.setColorAt(1.0, QColor("#FF245C"))
            painter.setBrush(QBrush(bar_grad))
            painter.drawRoundedRect(accent_rect, 1.5, 1.5)

        title = str(index.data(ROLE_TITLE) or "Без названия")
        preview = str(index.data(ROLE_PREVIEW) or "Пустая заметка")
        date_str = str(index.data(ROLE_DATE) or "")

        text_left = rect.left() + 13.0
        text_right = rect.right() - 10.0
        avail_w = max(20, int(text_right - text_left))

        title_font = QFont("Segoe UI", 9)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        fm_title = QFontMetrics(title_font)
        painter.setPen(QColor("#FFFFFF") if selected else QColor("#F7DCE6"))
        painter.drawText(
            QRectF(text_left, rect.top() + 8.0, avail_w, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm_title.elidedText(title, Qt.TextElideMode.ElideRight, avail_w),
        )

        prev_font = QFont("Segoe UI", 8)
        painter.setFont(prev_font)
        fm_prev = QFontMetrics(prev_font)
        painter.setPen(QColor("#CCA0B0") if selected else QColor("#8F6072"))
        painter.drawText(
            QRectF(text_left, rect.top() + 27.0, avail_w, 15.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm_prev.elidedText(preview, Qt.TextElideMode.ElideRight, avail_w),
        )

        date_font = QFont("Segoe UI", 7)
        date_font.setWeight(QFont.Weight.Medium if selected else QFont.Weight.Normal)
        painter.setFont(date_font)
        painter.setPen(QColor("#FF79A3") if selected else QColor("#663C4D"))
        painter.drawText(
            QRectF(text_left, rect.top() + 44.0, avail_w, 12.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            date_str,
        )

        painter.restore()


class _RootFrame(QFrame):
    RADIUS = 14.0

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)

        clip = QPainterPath()
        clip.addRoundedRect(rect, self.RADIUS, self.RADIUS)

        painter.save()
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor("#0F080C"))

        glow = QRadialGradient(QPointF(w * 0.28, 0.0), max(w, h) * 0.65)
        glow.setColorAt(0.0, QColor(255, 46, 99, 26))
        glow.setColorAt(0.45, QColor(180, 24, 72, 10))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, QBrush(glow))

        top_grad = QLinearGradient(0.0, 0.0, w, 0.0)
        top_grad.setColorAt(0.0, QColor(158, 25, 70, 80))
        top_grad.setColorAt(0.35, QColor("#FF2E63"))
        top_grad.setColorAt(0.68, QColor("#FF78A1"))
        top_grad.setColorAt(1.0, QColor(158, 25, 70, 70))
        painter.fillRect(QRectF(0.0, 0.0, w, 2.2), QBrush(top_grad))

        painter.restore()

        border_grad = QLinearGradient(0.0, 0.0, 0.0, h)
        border_grad.setColorAt(0.0, QColor("#7D2646"))
        border_grad.setColorAt(0.35, QColor("#4F1A2F"))
        border_grad.setColorAt(1.0, QColor("#361220"))
        painter.setPen(QPen(QBrush(border_grad), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        painter.end()


class _AccentDot(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(14, 14)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)

        halo = QRadialGradient(center, 6.8)
        halo.setColorAt(0.0, QColor(255, 59, 116, 120))
        halo.setColorAt(0.6, QColor(255, 46, 99, 36))
        halo.setColorAt(1.0, QColor(255, 46, 99, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(center, 6.8, 6.8)

        painter.setBrush(QColor("#FF366E"))
        painter.drawEllipse(center, 3.3, 3.3)
        painter.end()


class _CloseButton(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self._hovered = False
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Закрыть (Esc)")

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        if self.isDown():
            bg = QColor("#C91B4B")
            border = QColor("#FF6691")
            icon_color = QColor("#FFFFFF")
        elif self._hovered:
            bg = QColor("#FF2E63")
            border = QColor("#FF759F")
            icon_color = QColor("#FFFFFF")
        else:
            bg = QColor("#1F0D16")
            border = QColor("#3D1727")
            icon_color = QColor("#C7849B")

        painter.setBrush(QBrush(bg))
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 8.0, 8.0)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        d = 3.8
        pen = QPen(icon_color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        painter.end()


class _ResizeGrip(QSizeGrip):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._hovered = False
        self.setFixedSize(14, 14)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor("#FF5C8A") if self._hovered else QColor("#5E293D")
        pen = QPen(color, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(4.0, 11.5), QPointF(11.5, 4.0))
        painter.drawLine(QPointF(8.0, 11.5), QPointF(11.5, 8.0))
        painter.end()


class _PaperclipButton(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self._hovered = False
        self.setFixedSize(32, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Прикрепить изображение с диска")

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        if not self.isEnabled():
            bg = QColor(0, 0, 0, 0)
            border = QColor("#29111B")
            icon_color = QColor("#57303E")
        elif self.isDown():
            bg = QColor("#451529")
            border = QColor("#FF2E63")
            icon_color = QColor("#FFFFFF")
        elif self._hovered:
            bg = QColor("#2C111E")
            border = QColor("#8A2B4C")
            icon_color = QColor("#FFFFFF")
        else:
            bg = QColor("#1B0C14")
            border = QColor("#3D1727")
            icon_color = QColor("#DFA3B7")

        painter.setBrush(QBrush(bg))
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 8.0, 8.0)

        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.rotate(-45.0)
        pen = QPen(icon_color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        clip = QPainterPath()
        clip.moveTo(-3.8, -0.5)
        clip.lineTo(4.2, -0.5)
        clip.arcTo(QRectF(2.9, -0.5, 2.6, 2.6), 90.0, -180.0)
        clip.lineTo(-3.3, 2.1)
        clip.arcTo(QRectF(-5.5, -2.3, 4.4, 4.4), 270.0, -180.0)
        clip.lineTo(4.5, -2.3)
        painter.drawPath(clip)
        painter.end()


class NoteTextEdit(QTextEdit):
    image_pasted = pyqtSignal(QImage)
    image_file_dropped = pyqtSignal(Path)
    image_copy_requested = pyqtSignal(str)
    image_save_requested = pyqtSignal(str)
    image_delete_requested = pyqtSignal(int, int, str)
    viewport_resized = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptRichText(True)
        self.setTabStopDistance(28.0)

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        if source.hasImage():
            return True
        if source.hasUrls():
            for url in source.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTENSIONS:
                    return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        if source.hasImage():
            raw = source.imageData()
            img = raw.toImage() if isinstance(raw, QPixmap) else raw
            if isinstance(img, QImage) and not img.isNull():
                self.image_pasted.emit(img)
                return

        if source.hasUrls():
            handled_any = False
            for url in source.urls():
                if url.isLocalFile():
                    p = Path(url.toLocalFile())
                    if p.suffix.lower() in IMAGE_EXTENSIONS and p.exists():
                        self.image_file_dropped.emit(p)
                        handled_any = True
            if handled_any:
                return

        if source.hasText():
            self.insertPlainText(source.text())
            return

        super().insertFromMimeData(source)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.viewport_resized.emit()

    def _find_image_at_pos(self, pos: QPoint) -> tuple[int, int, str] | None:
        doc = self.document()
        cursor = self.cursorForPosition(pos)
        base_pos = cursor.position()

        candidates: list[tuple[int, int, str]] = []
        for start in (base_pos, base_pos - 1):
            if start < 0:
                continue
            probe = QTextCursor(doc)
            probe.setPosition(start)
            probe.setPosition(start + 1, QTextCursor.MoveMode.KeepAnchor)
            if probe.selectedText() == "\ufffc":
                fmt = probe.charFormat()
                if fmt.isImageFormat():
                    name = fmt.toImageFormat().name()
                    if name.startswith(IMG_SCHEME):
                        candidates.append((start, start + 1, name))

        if not candidates:
            return None

        click_pt = QPointF(pos)
        for start, end, name in candidates:
            c_start = QTextCursor(doc)
            c_start.setPosition(start)
            c_end = QTextCursor(doc)
            c_end.setPosition(end)

            r1 = self.cursorRect(c_start)
            r2 = self.cursorRect(c_end)

            if abs(r1.bottom() - r2.bottom()) < 6 and r2.left() > r1.left():
                img_rect = QRectF(
                    float(r1.left()),
                    float(r1.top()),
                    float(r2.left() - r1.left()),
                    float(r1.height()),
                )
            else:
                probe = QTextCursor(doc)
                probe.setPosition(start)
                probe.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                img_fmt = probe.charFormat().toImageFormat()
                w = img_fmt.width() or 40.0
                h = img_fmt.height() or float(r1.height())
                img_rect = QRectF(
                    float(r1.left()),
                    float(r1.bottom() - h),
                    float(w),
                    float(h),
                )

            if img_rect.adjusted(-6.0, -6.0, 6.0, 6.0).contains(click_pt):
                return (start, end, name)

        return None

    def _menu_stylesheet(self) -> str:
        return """
            QMenu {
                background-color: #160A10;
                color: #F8E1EA;
                border: 1px solid #632139;
                border-radius: 10px;
                padding: 5px;
                font-family: "Segoe UI";
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 18px 6px 14px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #3D1527;
                color: #FFFFFF;
            }
            QMenu::item:disabled {
                color: #633949;
            }
            QMenu::separator {
                height: 1px;
                background: #301320;
                margin: 5px 8px;
            }
        """

    def contextMenuEvent(self, event) -> None:
        hit = self._find_image_at_pos(event.pos())
        if hit is not None:
            start, end, res_name = hit
            filename = res_name[len(IMG_SCHEME) :]

            menu = QMenu(self)
            menu.setStyleSheet(self._menu_stylesheet())

            copy_act = QAction("Копировать", self)
            copy_act.triggered.connect(lambda: self.image_copy_requested.emit(filename))
            menu.addAction(copy_act)

            save_act = QAction("Сохранить на диск...", self)
            save_act.triggered.connect(lambda: self.image_save_requested.emit(filename))
            menu.addAction(save_act)

            menu.addSeparator()

            del_act = QAction("Удалить", self)
            del_act.triggered.connect(lambda: self.image_delete_requested.emit(start, end, filename))
            menu.addAction(del_act)

            menu.exec(event.globalPos())
            return

        menu = self.createStandardContextMenu()
        menu.setStyleSheet(self._menu_stylesheet())
        menu.exec(event.globalPos())


class _MorphOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._pixmap: QPixmap | None = None
        self._start_rect = QRectF()
        self._end_rect = QRectF()
        self._start_radius = 18.0
        self._end_radius = 14.0
        self._progress = 0.0
        self._opening = True
        self._on_finished: Callable[[], None] | None = None

        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._on_value_changed)
        self._anim.finished.connect(self._handle_finished)

    def start(
        self,
        pixmap: QPixmap,
        start_global: QRect,
        end_global: QRect,
        opening: bool,
        on_finished: Callable[[], None],
    ) -> None:
        self._anim.stop()
        self._pixmap = pixmap
        self._opening = opening
        self._on_finished = on_finished

        margin = 36
        bounds = start_global.united(end_global).adjusted(-margin, -margin, margin, margin)
        self.setGeometry(bounds)

        offset = bounds.topLeft()
        self._start_rect = QRectF(start_global.translated(-offset))
        self._end_rect = QRectF(end_global.translated(-offset))
        self._start_radius = min(start_global.width(), start_global.height()) / 2.0 if opening else 14.0
        self._end_radius = 14.0 if opening else min(end_global.width(), end_global.height()) / 2.0

        self._progress = 0.0
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(270 if opening else 195)
        self._anim.setEasingCurve(
            QEasingCurve.Type.OutQuart if opening else QEasingCurve.Type.InCubic
        )

        self.show()
        self.raise_()
        self._anim.start()

    def cancel(self) -> None:
        self._anim.stop()
        self._on_finished = None
        self.hide()

    def _on_value_changed(self, value: float) -> None:
        self._progress = float(value)
        self.update()

    def _handle_finished(self) -> None:
        cb = self._on_finished
        self._on_finished = None
        if cb:
            cb()

    def paintEvent(self, event) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return

        t = self._progress
        s, e = self._start_rect, self._end_rect

        cur_rect = QRectF(
            s.x() + (e.x() - s.x()) * t,
            s.y() + (e.y() - s.y()) * t,
            max(2.0, s.width() + (e.width() - s.width()) * t),
            max(2.0, s.height() + (e.height() - s.height()) * t),
        )
        cur_radius = self._start_radius + (self._end_radius - self._start_radius) * t

        shell_alpha = min(1.0, t * 2.4) if self._opening else max(0.0, 1.0 - t * 1.15)
        content_alpha = max(0.0, min(1.0, (t - 0.14) / 0.65)) if self._opening else max(0.0, 1.0 - t * 1.45)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        glow_strength = (1.0 - t) if self._opening else t
        if glow_strength > 0.02:
            outer_glow = cur_rect.adjusted(-7, -7, 7, 7)
            painter.setPen(QPen(QColor(255, 46, 99, int(45 * glow_strength * shell_alpha)), 6.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(outer_glow, cur_radius + 5, cur_radius + 5)

            inner_glow = cur_rect.adjusted(-3, -3, 3, 3)
            painter.setPen(QPen(QColor(255, 84, 136, int(95 * glow_strength * shell_alpha)), 2.5))
            painter.drawRoundedRect(inner_glow, cur_radius + 2, cur_radius + 2)

        painter.setOpacity(shell_alpha)
        clip = QPainterPath()
        clip.addRoundedRect(cur_rect, cur_radius, cur_radius)

        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(cur_rect, QColor("#0F080C"))

        if content_alpha > 0.01:
            painter.setOpacity(shell_alpha * content_alpha)
            src_rect = QRectF(0.0, 0.0, float(self._pixmap.width()), float(self._pixmap.height()))
            painter.drawPixmap(cur_rect, self._pixmap, src_rect)
        painter.restore()

        border_color = QColor(
            255,
            int(46 + 52 * (1.0 - glow_strength)),
            int(99 + 30 * (1.0 - glow_strength)),
            int(150 + 95 * glow_strength),
        )
        painter.setOpacity(shell_alpha)
        painter.setPen(QPen(border_color, 1.25))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        painter.end()


class _DraggableHeader(QFrame):
    def __init__(self, parent_window: QWidget) -> None:
        super().__init__(parent_window)
        self._win = parent_window
        self._drag_offset: QPoint | None = None

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pill_w = 34.0
        pill_h = 3.0
        pill_rect = QRectF((self.width() - pill_w) / 2.0, 5.0, pill_w, pill_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 130, 170, 38))
        painter.drawRoundedRect(pill_rect, 1.5, 1.5)
        painter.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self._win.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._win.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None


class NotesWindow(QWidget):
    visibility_changed = pyqtSignal(bool)

    SHADOW_MARGIN = 14
    ICON_MORPH_SIZE = 34

    def __init__(
        self,
        storage_path: Path,
        anchor_provider: Callable[[], QPoint] | None = None,
    ) -> None:
        super().__init__()
        self._storage = NotesStorage(storage_path)
        self._anchor_provider = anchor_provider
        self._notes: list[Note] = []
        self._current_id: str | None = None
        self._updating_ui = False
        self._logical_open = False
        self._is_animating = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(490, 350)
        self.resize(610, 430)

        self._morph = _MorphOverlay()

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(300)
        self._save_timer.timeout.connect(self._persist_notes)

        self._build_ui()
        self._apply_styles()
        self._load_initial_notes()

    @property
    def is_open(self) -> bool:
        return self._logical_open

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)

        self._root = _RootFrame(self)
        self._root.setObjectName("rootFrame")
        outer.addWidget(self._root)

        shadow = QGraphicsDropShadowEffect(self._root)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(8, 0, 5, 205))
        self._root.setGraphicsEffect(shadow)

        root_layout = QVBoxLayout(self._root)
        root_layout.setContentsMargins(1, 2, 1, 1)
        root_layout.setSpacing(0)

        header = _DraggableHeader(self)
        header.setObjectName("headerBar")
        header.setFixedHeight(46)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 2, 12, 0)
        header_layout.setSpacing(8)

        dot = _AccentDot()
        header_layout.addWidget(dot)

        title_lbl = QLabel("ЗАМЕТКИ")
        title_lbl.setObjectName("headerTitle")
        header_layout.addWidget(title_lbl)

        header_layout.addStretch()

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("statusLabel")
        header_layout.addWidget(self._status_lbl)

        close_btn = _CloseButton()
        close_btn.setObjectName("closeButton")
        close_btn.clicked.connect(self.close_animated)
        header_layout.addWidget(close_btn)

        root_layout.addWidget(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root_layout.addLayout(body, stretch=1)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(218)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(11, 12, 11, 12)
        side_layout.setSpacing(9)

        self._new_btn = QPushButton("Новая заметка")
        self._new_btn.setObjectName("newButton")
        self._new_btn.setIcon(_make_vector_icon(_draw_plus_icon, "#FFFFFF", size=14))
        self._new_btn.setIconSize(QSize(14, 14))
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_btn.clicked.connect(self._create_note)
        side_layout.addWidget(self._new_btn)

        self._search_edit = QLineEdit()
        self._search_edit.setObjectName("searchEdit")
        self._search_edit.setPlaceholderText("Поиск заметок...")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.addAction(
            _make_vector_icon(_draw_search_icon, "#8F5A6D", size=14),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        _set_placeholder_color(self._search_edit, "#754759")
        self._search_edit.textChanged.connect(self._apply_filter)
        side_layout.addWidget(self._search_edit)

        self._list = QListWidget()
        self._list.setObjectName("notesList")
        self._list.setItemDelegate(NoteCardDelegate(self._list))
        self._list.setMouseTracking(True)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        side_layout.addWidget(self._list, stretch=1)

        body.addWidget(sidebar)

        editor_frame = QFrame()
        editor_frame.setObjectName("editorFrame")
        ed_layout = QVBoxLayout(editor_frame)
        ed_layout.setContentsMargins(20, 14, 18, 12)
        ed_layout.setSpacing(7)

        self._title_edit = QLineEdit()
        self._title_edit.setObjectName("titleEdit")
        self._title_edit.setPlaceholderText("Заголовок заметки...")
        _set_placeholder_color(self._title_edit, "#6B3E50")
        self._title_edit.textChanged.connect(self._on_editor_changed)
        ed_layout.addWidget(self._title_edit)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(2, 0, 0, 2)
        self._date_lbl = QLabel("")
        self._date_lbl.setObjectName("metaLabel")
        meta_row.addWidget(self._date_lbl)
        meta_row.addStretch()
        self._stats_lbl = QLabel("")
        self._stats_lbl.setObjectName("statsBadge")
        self._stats_lbl.setVisible(False)
        meta_row.addWidget(self._stats_lbl)
        ed_layout.addLayout(meta_row)

        divider = QFrame()
        divider.setObjectName("editorDivider")
        divider.setFixedHeight(1)
        ed_layout.addWidget(divider)

        self._content_edit = NoteTextEdit()
        self._content_edit.setObjectName("contentEdit")
        self._content_edit.setPlaceholderText("Начните писать заметку или вставьте картинку (Ctrl+V)...")
        _set_placeholder_color(self._content_edit, "#693E4F")
        self._content_edit.textChanged.connect(self._on_editor_changed)
        self._content_edit.image_pasted.connect(self._insert_qimage)
        self._content_edit.image_file_dropped.connect(self._insert_image_from_file)
        self._content_edit.image_copy_requested.connect(self._copy_image_to_clipboard)
        self._content_edit.image_save_requested.connect(self._save_image_to_disk)
        self._content_edit.image_delete_requested.connect(self._delete_image_from_note)
        self._content_edit.viewport_resized.connect(self._rescale_document_images)
        ed_layout.addWidget(self._content_edit, stretch=1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 6, 0, 0)
        footer.setSpacing(8)

        self._copy_btn = QPushButton("Копировать")
        self._copy_btn.setObjectName("ghostButton")
        self._copy_btn.setFixedHeight(30)
        self._copy_btn.setIcon(_make_vector_icon(_draw_copy_icon, "#DFA3B7", "#57303E", size=14))
        self._copy_btn.setIconSize(QSize(14, 14))
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.clicked.connect(self._copy_current_note)
        footer.addWidget(self._copy_btn)

        self._attach_btn = _PaperclipButton()
        self._attach_btn.clicked.connect(self._pick_image_from_disk)
        footer.addWidget(self._attach_btn)

        footer.addStretch()

        self._delete_btn = QPushButton("Удалить")
        self._delete_btn.setObjectName("deleteButton")
        self._delete_btn.setFixedHeight(30)
        self._delete_btn.setIcon(_make_vector_icon(_draw_trash_icon, "#FF638B", "#57303E", size=14))
        self._delete_btn.setIconSize(QSize(14, 14))
        self._delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_btn.clicked.connect(self._delete_current_note)
        footer.addWidget(self._delete_btn)

        grip = _ResizeGrip(self)
        grip.setObjectName("sizeGrip")
        footer.addWidget(grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)

        ed_layout.addLayout(footer)
        body.addWidget(editor_frame, stretch=1)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            #rootFrame {
                background: transparent;
                border: none;
            }
            #headerBar {
                background-color: rgba(24, 10, 17, 190);
                border-top-left-radius: 13px;
                border-top-right-radius: 13px;
                border-bottom: 1px solid #2D121E;
            }
            #headerTitle {
                color: #FFE8F0;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 2.2px;
            }
            #statusLabel {
                color: #BA788E;
                font-family: "Segoe UI";
                font-size: 11px;
                margin-right: 4px;
            }
            #sidebar {
                background-color: rgba(19, 9, 14, 215);
                border-bottom-left-radius: 13px;
                border-right: 1px solid #2A111C;
            }
            #newButton {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #D41B58, stop:0.55 #F02868, stop:1 #FF457E
                );
                color: #FFFFFF;
                border: 1px solid rgba(255, 165, 195, 70);
                border-radius: 9px;
                padding: 8px 12px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }
            #newButton:hover {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #E62262, stop:0.55 #FF3373, stop:1 #FF5E91
                );
                border: 1px solid rgba(255, 195, 215, 115);
            }
            #newButton:pressed {
                background-color: #B31649;
                border: 1px solid #D92657;
            }
            #searchEdit {
                background-color: #190C13;
                color: #F8E0E9;
                border: 1px solid #331523;
                border-radius: 8px;
                padding: 6px 8px;
                font-family: "Segoe UI";
                font-size: 12px;
                selection-background-color: #FF2E63;
            }
            #searchEdit:hover {
                border: 1px solid #4A1C30;
            }
            #searchEdit:focus {
                border: 1px solid #D9295D;
                background-color: #1F0E17;
            }
            #notesList {
                background: transparent;
                border: none;
                outline: none;
            }
            #editorFrame {
                background-color: transparent;
                border-bottom-right-radius: 13px;
            }
            #titleEdit {
                background: transparent;
                color: #FFF4F8;
                border: none;
                padding: 3px 2px;
                font-family: "Segoe UI";
                font-size: 18px;
                font-weight: 700;
                selection-background-color: #FF2E63;
            }
            #metaLabel {
                color: #8A5468;
                font-family: "Segoe UI";
                font-size: 11px;
            }
            #statsBadge {
                background-color: #1A0C13;
                color: #BA7D93;
                border: 1px solid #301421;
                border-radius: 6px;
                padding: 2px 8px;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 600;
            }
            #editorDivider {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 #5E1E37, stop:0.6 #2D111D, stop:1 transparent
                );
            }
            #contentEdit {
                background-color: #140A0F;
                color: #F5DCE5;
                border: 1px solid #2A121D;
                border-radius: 11px;
                padding: 12px 14px;
                font-family: "Segoe UI";
                font-size: 13px;
                selection-background-color: #FF2E63;
                selection-color: #FFFFFF;
            }
            #contentEdit:hover {
                border: 1px solid #3B1727;
            }
            #contentEdit:focus {
                border: 1px solid #7D2343;
                background-color: #170B11;
            }
            #ghostButton {
                background-color: #1B0C14;
                color: #E3A7BC;
                border: 1px solid #3D1727;
                border-radius: 8px;
                padding: 0px 12px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 500;
            }
            #ghostButton:hover {
                background-color: #2C111E;
                border-color: #8A2B4C;
                color: #FFFFFF;
            }
            #ghostButton:pressed {
                background-color: #451529;
                border-color: #FF2E63;
            }
            #ghostButton:disabled {
                color: #57303E;
                border-color: #29111B;
                background-color: transparent;
            }
            #deleteButton {
                background-color: rgba(255, 46, 99, 14);
                color: #FF638B;
                border: 1px solid #5E1B33;
                border-radius: 8px;
                padding: 0px 12px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 500;
            }
            #deleteButton:hover {
                background-color: #D41B52;
                border-color: #FF5488;
                color: #FFFFFF;
            }
            #deleteButton:pressed {
                background-color: #AD1442;
            }
            #deleteButton:disabled {
                color: #57303E;
                border-color: #29111B;
                background: transparent;
            }
            #sizeGrip {
                background: transparent;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 5px;
                margin: 5px 1px;
            }
            QScrollBar::handle:vertical {
                background: #471A2C;
                border-radius: 2px;
                min-height: 26px;
            }
            QScrollBar::handle:vertical:hover {
                background: #FF3B74;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: transparent;
            }
            """
        )

    def _max_inline_image_width(self) -> float:
        vw = self._content_edit.viewport().width()
        return float(max(160, (vw if vw > 40 else 330) - 28))

    def _compute_display_size(self, image: QImage) -> tuple[float, float]:
        orig_w = float(max(1, image.width()))
        orig_h = float(max(1, image.height()))
        max_w = self._max_inline_image_width()
        disp_w = min(orig_w, max_w)
        disp_h = max(1.0, round(orig_h * (disp_w / orig_w)))
        return disp_w, disp_h

    def _register_image_resource(self, filename: str, image: QImage) -> None:
        doc = self._content_edit.document()
        doc.addResource(
            QTextDocument.ResourceType.ImageResource,
            QUrl(f"{IMG_SCHEME}{filename}"),
            image,
        )

    def _insert_registered_image(self, filename: str, image: QImage) -> None:
        if not self._current_id:
            return

        self._register_image_resource(filename, image)
        disp_w, disp_h = self._compute_display_size(image)

        img_fmt = QTextImageFormat()
        img_fmt.setName(f"{IMG_SCHEME}{filename}")
        img_fmt.setWidth(disp_w)
        img_fmt.setHeight(disp_h)

        cursor = self._content_edit.textCursor()
        cursor.beginEditBlock()
        cursor.insertImage(img_fmt)
        if not cursor.atEnd():
            probe = QTextCursor(cursor)
            probe.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 1)
            if probe.selectedText() not in ("\n", "\u2029"):
                cursor.insertText("\n")
        else:
            cursor.insertText("\n")
        cursor.endEditBlock()

        self._content_edit.setTextCursor(cursor)
        self._content_edit.setFocus()
        self._status_lbl.setText("Картинка добавлена")

    def _insert_qimage(self, image: QImage) -> None:
        if image.isNull() or not self._current_id:
            return
        filename = self._storage.save_image(image)
        self._insert_registered_image(filename, image)

    def _insert_image_from_file(self, path: Path) -> None:
        if not self._current_id:
            return
        filename = self._storage.save_image_file(path)
        if not filename:
            self._status_lbl.setText("Ошибка загрузки файла")
            return
        img = self._storage.load_image(filename)
        if img.isNull():
            return
        self._insert_registered_image(filename, img)

    def _pick_image_from_disk(self) -> None:
        if not self._current_id:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Выберите изображение",
            "",
            "Изображения (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;Все файлы (*.*)",
        )
        for p in paths:
            self._insert_image_from_file(Path(p))

    def _copy_image_to_clipboard(self, filename: str) -> None:
        img = self._storage.load_image(filename)
        if img.isNull():
            self._status_lbl.setText("Файл не найден")
            return
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setImage(img)
            self._status_lbl.setText("Картинка скопирована")

    def _save_image_to_disk(self, filename: str) -> None:
        img = self._storage.load_image(filename)
        if img.isNull():
            self._status_lbl.setText("Файл не найден")
            return

        default_name = f"note_image_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить изображение",
            default_name,
            "PNG изображение (*.png);;JPEG изображение (*.jpg *.jpeg);;WebP изображение (*.webp);;Все файлы (*.*)",
        )
        if not save_path:
            return

        target = Path(save_path)
        if not target.suffix:
            target = target.with_suffix(".png")

        if img.save(str(target)):
            self._status_lbl.setText("Сохранено на диск")
        else:
            self._status_lbl.setText("Не удалось сохранить")

    def _delete_image_from_note(self, start: int, end: int, _filename: str) -> None:
        doc = self._content_edit.document()
        cursor = QTextCursor(doc)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        if cursor.selectedText() == "\ufffc":
            cursor.removeSelectedText()
            self._status_lbl.setText("Картинка удалена")

    def _rescale_document_images(self) -> None:
        if not self._current_id:
            return
        doc = self._content_edit.document()
        text = doc.toPlainText()
        if "\ufffc" not in text:
            return

        was_updating = self._updating_ui
        self._updating_ui = True
        try:
            block = doc.begin()
            while block.isValid():
                it = block.begin()
                while not it.atEnd():
                    frag = it.fragment()
                    if frag.isValid():
                        fmt = frag.charFormat()
                        if fmt.isImageFormat():
                            img_fmt = fmt.toImageFormat()
                            name = img_fmt.name()
                            if name.startswith(IMG_SCHEME):
                                fname = name[len(IMG_SCHEME) :]
                                img = self._storage.load_image(fname)
                                if not img.isNull():
                                    new_w, new_h = self._compute_display_size(img)
                                    if abs((img_fmt.width() or 0.0) - new_w) > 1.5:
                                        img_fmt.setWidth(new_w)
                                        img_fmt.setHeight(new_h)
                                        c = QTextCursor(doc)
                                        c.setPosition(frag.position())
                                        c.setPosition(
                                            frag.position() + frag.length(),
                                            QTextCursor.MoveMode.KeepAnchor,
                                        )
                                        c.setCharFormat(img_fmt)
                    it += 1
                block = block.next()
        finally:
            self._updating_ui = was_updating

    def _extract_document_images(self) -> list[str]:
        found: list[str] = []
        doc = self._content_edit.document()
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isImageFormat():
                    name = frag.charFormat().toImageFormat().name()
                    if name.startswith(IMG_SCHEME):
                        fname = name[len(IMG_SCHEME) :]
                        if fname not in found:
                            found.append(fname)
                it += 1
            block = block.next()
        return found

    def _load_note_into_editor(self, note: Note) -> None:
        doc = self._content_edit.document()
        doc.clear()

        referenced = set(note.images)
        if note.html:
            referenced.update(IMG_PATTERN.findall(note.html))

        for fname in referenced:
            img = self._storage.load_image(fname)
            if not img.isNull():
                self._register_image_resource(fname, img)

        if note.html and referenced:
            self._content_edit.setHtml(note.html)
            self._rescale_document_images()
        else:
            self._content_edit.setPlainText(note.content)

    def _icon_rect_at(self, center: QPoint) -> QRect:
        s = self.ICON_MORPH_SIZE
        return QRect(center.x() - s // 2, center.y() - s // 2, s, s)

    def _card_rect_for_window_pos(self, win_pos: QPoint) -> QRect:
        m = self.SHADOW_MARGIN
        return QRect(
            win_pos.x() + m,
            win_pos.y() + m,
            self.width() - m * 2,
            self.height() - m * 2,
        )

    def _compute_target_window_pos(self, anchor_center: QPoint, open_right: bool) -> QPoint:
        screen = QApplication.screenAt(anchor_center) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None

        gap = 86
        x = anchor_center.x() + gap if open_right else anchor_center.x() - gap - self.width()
        y = anchor_center.y() - self.height() // 2

        if geo:
            x = max(geo.left() + 6, min(x, geo.right() - self.width() - 6))
            y = max(geo.top() + 6, min(y, geo.bottom() - self.height() - 6))

        return QPoint(x, y)

    def _capture_card_pixmap(self) -> QPixmap:
        self.ensurePolished()
        if self.layout():
            self.layout().activate()
        self._root.ensurePolished()
        if self._root.layout():
            self._root.layout().activate()
        return self._root.grab()

    def open_from_icon(self, icon_global_center: QPoint, open_right: bool) -> None:
        if self._logical_open and not self._is_animating:
            self.raise_()
            self.activateWindow()
            return

        self._morph.cancel()
        self._logical_open = True
        self._is_animating = True
        self.visibility_changed.emit(True)

        target_win_pos = self._compute_target_window_pos(icon_global_center, open_right)
        self.move(target_win_pos)

        pixmap = self._capture_card_pixmap()
        start_rect = self._icon_rect_at(icon_global_center)
        end_rect = self._card_rect_for_window_pos(target_win_pos)

        def _finish_open() -> None:
            self._is_animating = False
            if not self._logical_open:
                self._morph.hide()
                return
            self.move(target_win_pos)
            self.show()
            self.raise_()
            self.activateWindow()
            QTimer.singleShot(16, self._morph.hide)

        self._morph.start(pixmap, start_rect, end_rect, opening=True, on_finished=_finish_open)

    def close_animated(self) -> None:
        if not self._logical_open and not self.isVisible():
            return

        if self._save_timer.isActive():
            self._save_timer.stop()
            self._persist_notes()

        self._morph.cancel()
        self._logical_open = False
        self._is_animating = True
        self.visibility_changed.emit(False)

        pixmap = self._capture_card_pixmap()
        start_rect = self._card_rect_for_window_pos(self.pos())

        if self._anchor_provider:
            icon_center = self._anchor_provider()
        else:
            icon_center = start_rect.center()
        end_rect = self._icon_rect_at(icon_center)

        self.hide()

        def _finish_close() -> None:
            self._is_animating = False
            self._morph.hide()

        self._morph.start(pixmap, start_rect, end_rect, opening=False, on_finished=_finish_close)

    def toggle_from_icon(self, icon_global_center: QPoint, open_right: bool) -> None:
        if self._logical_open:
            self.close_animated()
        else:
            self.open_from_icon(icon_global_center, open_right)

    def force_close(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._persist_notes()
        self._morph.cancel()
        self._logical_open = False
        self._is_animating = False
        self.hide()
        self.close()

    def _now_str(self) -> str:
        return datetime.now().strftime("%d.%m.%Y · %H:%M")

    def _clean_plain_text(self, raw: str) -> str:
        return raw.replace("\ufffc", "")

    def _note_title(self, note: Note) -> str:
        title = note.title.strip()
        if title:
            return title
        clean = self._clean_plain_text(note.content)
        lines = [line.strip() for line in clean.splitlines() if line.strip()]
        if lines:
            return lines[0][:30]
        if note.images:
            return "Заметка с изображением"
        return "Без названия"

    def _note_preview(self, note: Note) -> str:
        clean = self._clean_plain_text(note.content)
        text = " ".join(clean.split())
        if text:
            return text
        if note.images:
            count = len(note.images)
            return "Изображение" if count == 1 else f"Изображения ({count})"
        return "Пустая заметка"

    def _populate_item(self, item: QListWidgetItem, note: Note) -> None:
        item.setData(ROLE_ID, note.id)
        item.setData(ROLE_TITLE, self._note_title(note))
        item.setData(ROLE_PREVIEW, self._note_preview(note))
        item.setData(ROLE_DATE, note.updated_at)

    def _update_stats(self, text: str, image_count: int = 0) -> None:
        clean = self._clean_plain_text(text)
        chars = len(clean.strip())
        words = len(clean.split())
        parts = [f"{chars} симв.", f"{words} сл."]
        if image_count > 0:
            parts.append(f"{image_count} изобр.")
        self._stats_lbl.setText(" · ".join(parts))
        self._stats_lbl.setVisible(True)

    def _load_initial_notes(self) -> None:
        self._notes = self._storage.load()
        if not self._notes:
            self._create_note()
            return

        self._rebuild_list()
        if self._list.count() > 0:
            self._list.setCurrentRow(0)

    def _rebuild_list(self, query: str = "") -> None:
        q = query.strip().lower()
        selected_id = self._current_id

        self._updating_ui = True
        self._list.clear()
        restore_row = -1

        for note in self._notes:
            clean_content = self._clean_plain_text(note.content).lower()
            if q and (q not in note.title.lower() and q not in clean_content):
                continue
            item = QListWidgetItem()
            self._populate_item(item, note)
            self._list.addItem(item)
            if note.id == selected_id:
                restore_row = self._list.count() - 1

        self._updating_ui = False

        if restore_row >= 0:
            self._list.setCurrentRow(restore_row)
        elif self._list.count() > 0:
            self._list.setCurrentRow(0)
        else:
            self._current_id = None
            self._set_editor_enabled(False)

    def _apply_filter(self, text: str) -> None:
        self._rebuild_list(query=text)

    def _find_note(self, note_id: str | None) -> Note | None:
        if not note_id:
            return None
        return next((n for n in self._notes if n.id == note_id), None)

    def _set_editor_enabled(self, enabled: bool) -> None:
        self._title_edit.setEnabled(enabled)
        self._content_edit.setEnabled(enabled)
        self._copy_btn.setEnabled(enabled)
        self._attach_btn.setEnabled(enabled)
        self._delete_btn.setEnabled(enabled)
        if not enabled:
            self._updating_ui = True
            self._title_edit.clear()
            self._content_edit.clear()
            self._date_lbl.setText("Нет выбранной заметки")
            self._stats_lbl.setText("")
            self._stats_lbl.setVisible(False)
            self._updating_ui = False

    def _create_note(self) -> None:
        if self._search_edit.text():
            self._search_edit.clear()

        note = Note(
            id=str(uuid.uuid4()),
            title="",
            content="",
            updated_at=self._now_str(),
            html="",
            images=[],
        )
        self._notes.insert(0, note)
        self._storage.save(self._notes)

        self._updating_ui = True
        item = QListWidgetItem()
        self._populate_item(item, note)
        self._list.insertItem(0, item)
        self._updating_ui = False

        self._list.setCurrentRow(0)
        self._title_edit.setFocus()
        self._status_lbl.setText("Создано")

    def _on_selection_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if self._updating_ui:
            return

        if self._save_timer.isActive():
            self._save_timer.stop()
            self._persist_notes()

        if current is None:
            self._current_id = None
            self._set_editor_enabled(False)
            return

        note = self._find_note(current.data(ROLE_ID))
        if note is None:
            self._current_id = None
            self._set_editor_enabled(False)
            return

        self._current_id = note.id
        self._set_editor_enabled(True)

        self._updating_ui = True
        self._title_edit.setText(note.title)
        self._load_note_into_editor(note)
        self._date_lbl.setText(f"Обновлено: {note.updated_at}")
        self._update_stats(note.content, len(note.images))
        self._updating_ui = False

    def _on_editor_changed(self) -> None:
        if self._updating_ui or not self._current_id:
            return

        note = self._find_note(self._current_id)
        if not note:
            return

        images = self._extract_document_images()
        raw_plain = self._content_edit.toPlainText()

        note.title = self._title_edit.text()
        note.content = self._clean_plain_text(raw_plain)
        note.images = images
        note.html = self._content_edit.toHtml() if images else ""
        note.updated_at = self._now_str()

        self._date_lbl.setText(f"Обновлено: {note.updated_at}")
        self._update_stats(note.content, len(images))

        current_item = self._list.currentItem()
        if current_item:
            self._populate_item(current_item, note)
            self._list.viewport().update()

        self._status_lbl.setText("Сохранение...")
        self._save_timer.start()

    def _persist_notes(self) -> None:
        self._storage.save(self._notes)
        self._storage.cleanup_unused_images(self._notes)
        self._status_lbl.setText("Сохранено")

    def _copy_current_note(self) -> None:
        note = self._find_note(self._current_id)
        if not note:
            return
        parts = [p for p in (note.title.strip(), note.content.strip()) if p]
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText("\n\n".join(parts))
            self._status_lbl.setText("Скопировано")

    def _delete_current_note(self) -> None:
        if not self._current_id:
            return

        row = self._list.currentRow()
        self._notes = [n for n in self._notes if n.id != self._current_id]
        self._storage.save(self._notes)
        self._storage.cleanup_unused_images(self._notes)

        self._updating_ui = True
        self._list.takeItem(row)
        self._updating_ui = False

        self._current_id = None
        if self._list.count() > 0:
            self._list.setCurrentRow(min(row, self._list.count() - 1))
        else:
            self._set_editor_enabled(False)
        self._status_lbl.setText("Удалено")

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_animated()
        else:
            super().keyPressEvent(event)