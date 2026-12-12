import ctypes
from ctypes import wintypes
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import (
    QAbstractNativeEventFilter,
    QEasingCurve,
    QEvent,
    QObject,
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
    QBrush,
    QColor,
    QDesktopServices,
    QFontMetrics,
    QIcon,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from notes_module import _DraggableHeader, _MorphOverlay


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


def _draw_folder_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(2.0, 4.2)
    path.quadTo(2.0, 3.0, 3.2, 3.0)
    path.lineTo(5.6, 3.0)
    path.lineTo(6.9, 4.5)
    path.lineTo(10.8, 4.5)
    path.quadTo(12.0, 4.5, 12.0, 5.7)
    path.lineTo(12.0, 10.2)
    path.quadTo(12.0, 11.4, 10.8, 11.4)
    path.lineTo(3.2, 11.4)
    path.quadTo(2.0, 11.4, 2.0, 10.2)
    path.closeSubpath()
    p.drawPath(path)


def _draw_reset_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(2.5, 2.5, 9.0, 9.0), 40 * 16, 285 * 16)
    p.drawLine(QPointF(2.5, 3.0), QPointF(2.5, 5.8))
    p.drawLine(QPointF(2.5, 5.8), QPointF(5.3, 5.8))


def _draw_power_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(7.0, 2.1), QPointF(7.0, 6.4))
    p.drawArc(QRectF(2.6, 3.1, 8.8, 8.8), 130 * 16, 280 * 16)


@dataclass
class AppSettings:
    hotkey: str = "Alt+Space"
    idle_timeout_sec: int = 30
    auto_close_sec: int = 5
    magnetic_snap: bool = True
    scale_percent: int = 100
    captures_dir: str = ""
    record_quality: str = "high"  # "low" | "medium" | "high"
    record_cursor: bool = True


class SettingsStorage:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> AppSettings:
        defaults = AppSettings()
        if not self.path.exists():
            return defaults
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return defaults
            quality = str(raw.get("record_quality", defaults.record_quality)).lower()
            if quality not in ("low", "medium", "high"):
                quality = defaults.record_quality
            return AppSettings(
                hotkey=str(raw.get("hotkey", defaults.hotkey)),
                idle_timeout_sec=max(0, min(120, int(raw.get("idle_timeout_sec", defaults.idle_timeout_sec)))),
                auto_close_sec=max(0, min(60, int(raw.get("auto_close_sec", defaults.auto_close_sec)))),
                magnetic_snap=bool(raw.get("magnetic_snap", defaults.magnetic_snap)),
                scale_percent=max(70, min(180, int(raw.get("scale_percent", defaults.scale_percent)))),
                captures_dir=str(raw.get("captures_dir", defaults.captures_dir)),
                record_quality=quality,
                record_cursor=bool(raw.get("record_cursor", defaults.record_cursor)),
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return defaults

    def save(self, settings: AppSettings) -> None:
        try:
            self.path.write_text(
                json.dumps(asdict(settings), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"[Settings] Не удалось сохранить {self.path}: {exc}")


_IS_WIN = sys.platform == "win32"
_WM_HOTKEY = 0x0312
_WM_KEYDOWN = 0x0100
_WM_KEYUP = 0x0101
_WM_CHAR = 0x0102
_WM_SYSKEYDOWN = 0x0104
_WM_SYSKEYUP = 0x0105
_WM_SYSCHAR = 0x0106

_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_WIN = 0x0008
_MOD_NOREPEAT = 0x4000

_WIN_MODIFIER_VKS = {
    0x10,
    0x11,
    0x12,
    0x5B,
    0x5C,
    0xA0,
    0xA1,
    0xA2,
    0xA3,
    0xA4,
    0xA5,
}

_NAME_TO_VK: dict[str, int] = {
    "Space": 0x20,
    "Tab": 0x09,
    "Enter": 0x0D,
    "Pause": 0x13,
    "PrintScreen": 0x2C,
    "ScrollLock": 0x91,
    "Insert": 0x2D,
    "Delete": 0x2E,
    "Home": 0x24,
    "End": 0x23,
    "PageUp": 0x21,
    "PageDown": 0x22,
    "Up": 0x26,
    "Down": 0x28,
    "Left": 0x25,
    "Right": 0x27,
    "`": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    "\\": 0xDC,
    "Num*": 0x6A,
    "Num+": 0x6B,
    "Num-": 0x6D,
    "Num.": 0x6E,
    "Num/": 0x6F,
}
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    _NAME_TO_VK[_ch] = ord(_ch)
for _d in "0123456789":
    _NAME_TO_VK[_d] = ord(_d)
for _n in range(10):
    _NAME_TO_VK[f"Num{_n}"] = 0x60 + _n
for _n in range(1, 13):
    _NAME_TO_VK[f"F{_n}"] = 0x6F + _n

_VK_TO_NAME: dict[int, str] = {vk: name for name, vk in _NAME_TO_VK.items()}

_STANDALONE_KEYS = {
    "Insert",
    "Pause",
    "ScrollLock",
    "PrintScreen",
    "Home",
    "End",
    "PageUp",
    "PageDown",
    "Num*",
    "Num+",
    "Num-",
    "Num.",
    "Num/",
    *(f"F{n}" for n in range(1, 13)),
    *(f"Num{n}" for n in range(10)),
}

_QT_KEY_TO_NAME: dict[int, str] = {
    int(Qt.Key.Key_Space): "Space",
    int(Qt.Key.Key_Tab): "Tab",
    int(Qt.Key.Key_Return): "Enter",
    int(Qt.Key.Key_Enter): "Enter",
    int(Qt.Key.Key_Pause): "Pause",
    int(Qt.Key.Key_Print): "PrintScreen",
    int(Qt.Key.Key_ScrollLock): "ScrollLock",
    int(Qt.Key.Key_Insert): "Insert",
    int(Qt.Key.Key_Delete): "Delete",
    int(Qt.Key.Key_Home): "Home",
    int(Qt.Key.Key_End): "End",
    int(Qt.Key.Key_PageUp): "PageUp",
    int(Qt.Key.Key_PageDown): "PageDown",
    int(Qt.Key.Key_Up): "Up",
    int(Qt.Key.Key_Down): "Down",
    int(Qt.Key.Key_Left): "Left",
    int(Qt.Key.Key_Right): "Right",
    int(Qt.Key.Key_QuoteLeft): "`",
}
for _n in range(1, 13):
    _QT_KEY_TO_NAME[int(getattr(Qt.Key, f"Key_F{_n}"))] = f"F{_n}"


def _parse_hotkey(combo: str) -> tuple[int, int] | None:
    """Разбирает строку вида 'Alt+Space' или 'Ctrl+Shift+O' в (modifiers, vk)."""
    parts = [p.strip() for p in combo.split("+") if p.strip()]
    if not parts:
        return None

    mods = 0
    key_name = ""
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= _MOD_CONTROL
        elif low == "alt":
            mods |= _MOD_ALT
        elif low == "shift":
            mods |= _MOD_SHIFT
        elif low in ("win", "meta", "super"):
            mods |= _MOD_WIN
        else:
            key_name = part

    if not key_name:
        return None

    vk = _NAME_TO_VK.get(key_name)
    if vk is None:
        vk = _NAME_TO_VK.get(key_name.upper())
    if vk is None:
        for k, v in _NAME_TO_VK.items():
            if k.lower() == key_name.lower():
                vk = v
                break
    if vk is None:
        return None
    return mods, vk


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback: Callable[[], None]) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, eventType, message):
        if _IS_WIN and eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == _WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeyManager(QObject):

    triggered = pyqtSignal()
    HOTKEY_ID = 0x574C

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._registered = False
        self._current_combo = ""
        self._filter = _WinHotkeyEventFilter(self.HOTKEY_ID, self._on_hotkey)

        app = QApplication.instance()
        if _IS_WIN and app is not None:
            app.installNativeEventFilter(self._filter)

    def _on_hotkey(self) -> None:
        self.triggered.emit()

    def set_hotkey(self, combo: str) -> tuple[bool, str]:
        """Возвращает (успех, текст_статуса)."""
        self.unregister()
        combo = combo.strip()
        if not combo:
            self._current_combo = ""
            return True, "Отключена"

        if not _IS_WIN:
            return False, "Только для Windows"

        parsed = _parse_hotkey(combo)
        if parsed is None:
            return False, "Неизвестная клавиша"

        mods, vk = parsed
        ok = bool(
            ctypes.windll.user32.RegisterHotKey(
                None,
                self.HOTKEY_ID,
                mods | _MOD_NOREPEAT,
                vk,
            )
        )
        if ok:
            self._registered = True
            self._current_combo = combo
            return True, "Активна"
        return False, "Занята системой"

    def unregister(self) -> None:
        if _IS_WIN and self._registered:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, self.HOTKEY_ID)
            except Exception:
                pass
        self._registered = False

    def shutdown(self) -> None:
        self.unregister()
        app = QApplication.instance()
        if _IS_WIN and app is not None:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass


class _SettingsRootFrame(QFrame):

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

        glow = QRadialGradient(QPointF(w * 0.25, 0.0), max(w, h) * 0.65)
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
        border_grad.setColorAt(0.38, QColor("#4F1A2F"))
        border_grad.setColorAt(1.0, QColor("#361220"))
        painter.setPen(QPen(QBrush(border_grad), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        painter.end()


class _SettingsAccentDot(QWidget):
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


class _SettingsCloseButton(QPushButton):
    def __init__(self, tooltip: str = "Закрыть (Esc)", size: int = 26) -> None:
        super().__init__()
        self._hovered = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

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


class _SettingsSlider(QSlider):
    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._hovered = False
        self._dimmed = False
        self.setFixedHeight(22)

    def set_dimmed(self, dimmed: bool) -> None:
        if self._dimmed != dimmed:
            self._dimmed = dimmed
            self.update()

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

        w = float(self.width())
        h = float(self.height())
        cy = h / 2.0
        margin = 9.0
        track_w = max(1.0, w - margin * 2.0)
        track_h = 5.0

        span = max(1, self.maximum() - self.minimum())
        ratio = max(0.0, min(1.0, (self.value() - self.minimum()) / float(span)))
        knob_x = margin + ratio * track_w

        groove_rect = QRectF(margin, cy - track_h / 2.0, track_w, track_h)
        painter.setPen(QPen(QColor("#361524"), 0.8))
        painter.setBrush(QColor("#240E18"))
        painter.drawRoundedRect(groove_rect, track_h / 2.0, track_h / 2.0)

        fill_w = knob_x - margin
        if fill_w > 0.5:
            fill_rect = QRectF(margin, cy - track_h / 2.0, fill_w, track_h)
            fill_grad = QLinearGradient(margin, 0.0, knob_x, 0.0)
            if self._dimmed:
                fill_grad.setColorAt(0.0, QColor("#572438"))
                fill_grad.setColorAt(1.0, QColor("#78324C"))
            else:
                fill_grad.setColorAt(0.0, QColor("#BA1749"))
                fill_grad.setColorAt(0.65, QColor("#F02868"))
                fill_grad.setColorAt(1.0, QColor("#FF6996"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill_grad))
            painter.drawRoundedRect(fill_rect, track_h / 2.0, track_h / 2.0)

        active = self._hovered or self.isSliderDown()
        if not self._dimmed:
            halo_r = 10.0 if active else 7.8
            halo = QRadialGradient(QPointF(knob_x, cy), halo_r)
            halo.setColorAt(0.0, QColor(255, 46, 99, 115 if active else 55))
            halo.setColorAt(1.0, QColor(255, 46, 99, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QPointF(knob_x, cy), halo_r, halo_r)

        knob_r = 6.0 if active else 5.3
        knob_border = QColor("#7A3E54") if self._dimmed else (QColor("#FF6B97") if active else QColor("#FF2E63"))
        knob_fill = QColor("#C9A0AF") if self._dimmed else QColor("#FFF5F8")
        painter.setPen(QPen(knob_border, 1.9))
        painter.setBrush(knob_fill)
        painter.drawEllipse(QPointF(knob_x, cy), knob_r, knob_r)
        painter.end()


class _ToggleSwitch(QWidget):
    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False) -> None:
        super().__init__()
        self._checked = checked
        self._hovered = False
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(46, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_step)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, emit_signal: bool = True) -> None:
        if self._checked == checked:
            return
        self._checked = checked
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
        if emit_signal:
            self.toggled.emit(checked)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def _on_anim_step(self, value: float) -> None:
        self._pos = float(value)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked, emit_signal=True)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        t = self._pos
        off_l, off_r = QColor("#240E18"), QColor("#1D0B14")
        on_l, on_r = QColor("#D41B58"), QColor("#FF457E")

        def _lerp(c1: QColor, c2: QColor, k: float) -> QColor:
            return QColor(
                int(c1.red() + (c2.red() - c1.red()) * k),
                int(c1.green() + (c2.green() - c1.green()) * k),
                int(c1.blue() + (c2.blue() - c1.blue()) * k),
            )

        track_rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        track_grad = QLinearGradient(track_rect.left(), 0.0, track_rect.right(), 0.0)
        track_grad.setColorAt(0.0, _lerp(off_l, on_l, t))
        track_grad.setColorAt(1.0, _lerp(off_r, on_r, t))

        border = QColor("#FF78A1") if (self._checked and self._hovered) else (
            QColor("#FF5C8A") if self._checked else (QColor("#6E2642") if self._hovered else QColor("#4A1A2E"))
        )

        painter.setBrush(QBrush(track_grad))
        painter.setPen(QPen(border, 1.05))
        painter.drawRoundedRect(track_rect, 11.0, 11.0)

        knob_d = 17.5
        knob_x = 3.25 + (self.width() - knob_d - 6.5) * t
        knob_y = (self.height() - knob_d) / 2.0
        knob_rect = QRectF(knob_x, knob_y, knob_d, knob_d)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(12, 0, 6, 85))
        painter.drawEllipse(knob_rect.translated(0.0, 1.0))

        painter.setBrush(QColor("#FFF5F8") if self._checked else QColor("#D9B2C0"))
        painter.drawEllipse(knob_rect)
        painter.end()


class _HotkeyNativeFilter(QAbstractNativeEventFilter):
    def __init__(self, handler: Callable[[int, int, int], bool]) -> None:
        super().__init__()
        self._handler = handler

    def nativeEventFilter(self, eventType, message):
        if _IS_WIN and eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message in (
                    _WM_KEYDOWN,
                    _WM_KEYUP,
                    _WM_CHAR,
                    _WM_SYSKEYDOWN,
                    _WM_SYSKEYUP,
                    _WM_SYSCHAR,
                ):
                    if self._handler(int(msg.message), int(msg.wParam), int(msg.lParam)):
                        return True, 0
            except Exception:
                pass
        return False, 0


class _HotkeyCaptureButton(QPushButton):
    hotkey_changed = pyqtSignal(str)
    recording_changed = pyqtSignal(bool)
    hint_emitted = pyqtSignal(str)

    _MODIFIER_KEYS = {
        int(Qt.Key.Key_Control),
        int(Qt.Key.Key_Shift),
        int(Qt.Key.Key_Alt),
        int(Qt.Key.Key_AltGr),
        int(Qt.Key.Key_Meta),
    }

    def __init__(self, initial: str = "") -> None:
        super().__init__()
        self._combo = initial
        self._recording = False
        self._captured_pending = False
        self._preview_text = ""
        self._native_filter: _HotkeyNativeFilter | None = None

        self.setObjectName("hotkeyBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(30)
        self.setMinimumWidth(136)
        self.clicked.connect(self._on_clicked)
        self._refresh_label()

    def set_combo(self, combo: str) -> None:
        if self._recording:
            self.cancel_recording()
        self._combo = combo.strip()
        self._refresh_label()

    def cancel_recording(self) -> None:
        if self._recording:
            self._finish_recording(None)

    def _refresh_label(self) -> None:
        self.setProperty("recording", self._recording)
        if self._recording:
            self.setText(self._preview_text or "Нажмите клавиши...")
        else:
            self.setText(self._combo if self._combo else "Не задана")
        self.style().unpolish(self)
        self.style().polish(self)

    def _on_clicked(self) -> None:
        if self._recording:
            self._finish_recording(None)
        else:
            self._start_recording()

    def _start_recording(self) -> None:
        if self._recording:
            return
        self._recording = True
        self._captured_pending = False
        self._preview_text = ""
        self._refresh_label()
        self.recording_changed.emit(True)

        win = self.window()
        if win is not None:
            win.raise_()
            win.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            if _IS_WIN:
                self._native_filter = _HotkeyNativeFilter(self._handle_native_key)
                app.installNativeEventFilter(self._native_filter)

        try:
            self.grabKeyboard()
        except Exception:
            pass

    def _teardown_capture(self) -> None:
        try:
            self.releaseKeyboard()
        except Exception:
            pass

        app = QApplication.instance()
        if app is not None:
            try:
                app.removeEventFilter(self)
            except Exception:
                pass
            if self._native_filter is not None:
                try:
                    app.removeNativeEventFilter(self._native_filter)
                except Exception:
                    pass
                self._native_filter = None

    def _finish_recording(self, new_combo: str | None) -> None:
        if not self._recording:
            return
        self._teardown_capture()
        self._recording = False
        self._captured_pending = False
        self._preview_text = ""
        if new_combo is not None:
            self._combo = new_combo
        self._refresh_label()
        self.recording_changed.emit(False)
        if new_combo is not None:
            self.hotkey_changed.emit(self._combo)

    def _schedule_finish(self, new_combo: str | None) -> None:
        if self._captured_pending:
            return
        self._captured_pending = True
        QTimer.singleShot(0, lambda c=new_combo: self._finish_recording(c))

    def _current_win_modifiers(self, extra_vk: int = 0, exclude_vk: int = 0, lparam: int = 0) -> list[str]:
        user32 = ctypes.windll.user32
        ctrl = bool(user32.GetKeyState(0x11) & 0x8000)
        alt = bool(user32.GetKeyState(0x12) & 0x8000) or bool((lparam >> 29) & 1)
        shift = bool(user32.GetKeyState(0x10) & 0x8000)
        win = bool((user32.GetKeyState(0x5B) & 0x8000) or (user32.GetKeyState(0x5C) & 0x8000))

        if extra_vk in (0x11, 0xA2, 0xA3):
            ctrl = True
        elif extra_vk in (0x12, 0xA4, 0xA5):
            alt = True
        elif extra_vk in (0x10, 0xA0, 0xA1):
            shift = True
        elif extra_vk in (0x5B, 0x5C):
            win = True

        if exclude_vk in (0x11, 0xA2, 0xA3):
            ctrl = False
        elif exclude_vk in (0x12, 0xA4, 0xA5):
            alt = False
        elif exclude_vk in (0x10, 0xA0, 0xA1):
            shift = False
        elif exclude_vk in (0x5B, 0x5C):
            win = False

        parts: list[str] = []
        if ctrl:
            parts.append("Ctrl")
        if alt:
            parts.append("Alt")
        if shift:
            parts.append("Shift")
        if win:
            parts.append("Win")
        return parts

    def _set_modifier_preview(self, parts: list[str]) -> None:
        new_text = (" + ".join(parts) + " + ...") if parts else ""
        if new_text != self._preview_text:
            self._preview_text = new_text
            if self._recording:
                self.setText(self._preview_text or "Нажмите клавиши...")

    def _handle_native_key(self, msg_id: int, wparam: int, lparam: int) -> bool:
        if not self._recording:
            return False

        if msg_id in (_WM_CHAR, _WM_SYSCHAR):
            return True

        if self._captured_pending:
            return True

        vk = wparam & 0xFF

        if msg_id in (_WM_KEYUP, _WM_SYSKEYUP):
            if vk in _WIN_MODIFIER_VKS:
                parts = self._current_win_modifiers(exclude_vk=vk)
                self._set_modifier_preview(parts)
            return True

        if vk == 0x1B:
            self._schedule_finish(None)
            return True

        if vk in _WIN_MODIFIER_VKS:
            parts = self._current_win_modifiers(extra_vk=vk, lparam=lparam)
            self._set_modifier_preview(parts)
            return True

        parts = self._current_win_modifiers(lparam=lparam)

        if vk == 0x08 and not parts:
            self._schedule_finish("")
            return True

        key_name = _VK_TO_NAME.get(vk)
        if not key_name:
            return True

        if not parts and key_name not in _STANDALONE_KEYS:
            QTimer.singleShot(0, lambda: self.hint_emitted.emit("Добавьте Ctrl, Alt или Shift"))
            return True

        parts.append(key_name)
        self._schedule_finish("+".join(parts))
        return True

    def _handle_qt_key_event(self, event: QKeyEvent) -> bool:
        if self._captured_pending:
            return True

        key = int(event.key())
        if key == int(Qt.Key.Key_Escape):
            self._finish_recording(None)
            return True

        mods = event.modifiers()
        parts: list[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")

        if key in self._MODIFIER_KEYS:
            self._set_modifier_preview(parts)
            return True

        if key == int(Qt.Key.Key_Backspace) and not parts:
            self._finish_recording("")
            return True

        key_name = _VK_TO_NAME.get(event.nativeVirtualKey())
        if not key_name:
            key_name = _QT_KEY_TO_NAME.get(key)
        if not key_name and 0x20 < key < 0x7F:
            cand = chr(key).upper()
            if cand in _NAME_TO_VK:
                key_name = cand

        if not key_name:
            return True

        if not parts and key_name not in _STANDALONE_KEYS:
            self.hint_emitted.emit("Добавьте Ctrl, Alt или Shift")
            return True

        parts.append(key_name)
        self._finish_recording("+".join(parts))
        return True

    def eventFilter(self, obj, event) -> bool:
        if not self._recording:
            return super().eventFilter(obj, event)

        et = event.type()
        if et == QEvent.Type.ShortcutOverride:
            event.accept()
            return True

        if et == QEvent.Type.KeyPress:
            if not _IS_WIN:
                return self._handle_qt_key_event(event)
            return True

        if et == QEvent.Type.KeyRelease:
            return True

        if et == QEvent.Type.MouseButtonPress:
            try:
                gpos = event.globalPosition().toPoint()
                inside_self = self.rect().contains(self.mapFromGlobal(gpos))
            except Exception:
                inside_self = False
            self._finish_recording(None)
            return inside_self

        if et in (QEvent.Type.WindowDeactivate, QEvent.Type.ApplicationDeactivate):
            self._finish_recording(None)
            return False

        return super().eventFilter(obj, event)

    def hideEvent(self, event) -> None:
        if self._recording:
            self._finish_recording(None)
        super().hideEvent(event)


class SettingsWindow(QWidget):
    visibility_changed = pyqtSignal(bool)
    settings_changed = pyqtSignal(object)  # AppSettings
    hotkey_recording_changed = pyqtSignal(bool)
    quit_requested = pyqtSignal()

    SHADOW_MARGIN = 14
    ICON_MORPH_SIZE = 34

    def __init__(
        self,
        project_dir: Path,
        storage: SettingsStorage,
        initial_settings: AppSettings,
        anchor_provider: Callable[[], QPoint] | None = None,
    ) -> None:
        super().__init__()
        self._project_dir = project_dir
        self._storage = storage
        self._settings = AppSettings(**asdict(initial_settings))
        self._anchor_provider = anchor_provider

        self._logical_open = False
        self._is_animating = False
        self._syncing_ui = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._morph = _MorphOverlay()

        self._build_ui()
        self._apply_styles()
        self._sync_ui_from_settings()

        self.setFixedWidth(442)
        self.adjustSize()
        self.setFixedSize(442, self.sizeHint().height())

    def set_hotkey_status(self, ok: bool, status_text: str) -> None:
        if not ok and status_text:
            self._set_header_status(status_text, error=True)
        elif self._status_lbl.property("error"):
            self._set_header_status("", error=False)

    def _set_header_status(self, text: str, error: bool = False) -> None:
        self._status_lbl.setText(text)
        if bool(self._status_lbl.property("error")) != error:
            self._status_lbl.setProperty("error", error)
            self._status_lbl.style().unpolish(self._status_lbl)
            self._status_lbl.style().polish(self._status_lbl)

    def _set_badge_dimmed(self, label: QLabel, dimmed: bool) -> None:
        flag = "true" if dimmed else "false"
        if label.property("dimmed") != flag:
            label.setProperty("dimmed", flag)
            label.style().unpolish(label)
            label.style().polish(label)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)

        self._root = _SettingsRootFrame(self)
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
        header.setFixedHeight(44)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(14, 2, 12, 0)
        h_layout.setSpacing(8)

        dot = _SettingsAccentDot()
        h_layout.addWidget(dot)

        title = QLabel("НАСТРОЙКИ")
        title.setObjectName("headerTitle")
        h_layout.addWidget(title)

        h_layout.addStretch()

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("statusLabel")
        h_layout.addWidget(self._status_lbl)

        close_btn = _SettingsCloseButton()
        close_btn.setObjectName("closeButton")
        close_btn.clicked.connect(self.close_animated)
        h_layout.addWidget(close_btn)

        root_layout.addWidget(header)

        content = QVBoxLayout()
        content.setContentsMargins(14, 12, 14, 14)
        content.setSpacing(9)
        root_layout.addLayout(content)

        hk_card = QFrame()
        hk_card.setObjectName("controlCard")
        hk_row = QHBoxLayout(hk_card)
        hk_row.setContentsMargins(13, 10, 12, 10)
        hk_row.setSpacing(8)

        hk_text = QVBoxLayout()
        hk_text.setSpacing(2)
        hk_title = QLabel("Глобальная горячая клавиша")
        hk_title.setObjectName("cardTitle")
        hk_sub = QLabel("Открыть / свернуть меню")
        hk_sub.setObjectName("cardSub")
        hk_text.addWidget(hk_title)
        hk_text.addWidget(hk_sub)
        hk_row.addLayout(hk_text, stretch=1)

        self._hotkey_btn = _HotkeyCaptureButton(self._settings.hotkey)
        self._hotkey_btn.hotkey_changed.connect(self._on_hotkey_changed)
        self._hotkey_btn.recording_changed.connect(self._on_hotkey_recording_changed)
        self._hotkey_btn.hint_emitted.connect(lambda msg: self._set_header_status(msg, error=False))
        hk_row.addWidget(self._hotkey_btn)

        clear_hk_btn = _SettingsCloseButton(tooltip="Отключить горячую клавишу", size=30)
        clear_hk_btn.clicked.connect(self._clear_hotkey)
        hk_row.addWidget(clear_hk_btn)

        content.addWidget(hk_card)

        timers_card = QFrame()
        timers_card.setObjectName("controlCard")
        tm_lay = QVBoxLayout(timers_card)
        tm_lay.setContentsMargins(13, 10, 13, 10)
        tm_lay.setSpacing(8)

        self._idle_slider, self._idle_val_lbl = self._build_slider_block(
            tm_lay,
            "Таймер затухания",
            "Полупрозрачность в покое (0 — выкл)",
            0,
            120,
            self._on_idle_changed,
        )

        div = QFrame()
        div.setObjectName("cardDivider")
        div.setFixedHeight(1)
        tm_lay.addWidget(div)

        self._autoclose_slider, self._autoclose_val_lbl = self._build_slider_block(
            tm_lay,
            "Автозакрытие меню",
            "Сворачивать меню без наведения (0 — выкл)",
            0,
            60,
            self._on_autoclose_changed,
        )
        content.addWidget(timers_card)

        behavior_card = QFrame()
        behavior_card.setObjectName("controlCard")
        bh_lay = QVBoxLayout(behavior_card)
        bh_lay.setContentsMargins(13, 10, 13, 10)
        bh_lay.setSpacing(8)

        snap_row = QHBoxLayout()
        snap_row.setSpacing(10)
        snap_text = QVBoxLayout()
        snap_text.setSpacing(2)
        snap_title = QLabel("Магнитное прилипание")
        snap_title.setObjectName("cardTitle")
        snap_sub = QLabel("Притягивать иконку к ближайшему краю экрана")
        snap_sub.setObjectName("cardSub")
        snap_text.addWidget(snap_title)
        snap_text.addWidget(snap_sub)
        snap_row.addLayout(snap_text, stretch=1)

        self._snap_toggle = _ToggleSwitch(checked=self._settings.magnetic_snap)
        self._snap_toggle.toggled.connect(self._on_snap_changed)
        snap_row.addWidget(self._snap_toggle)
        bh_lay.addLayout(snap_row)

        div2 = QFrame()
        div2.setObjectName("cardDivider")
        div2.setFixedHeight(1)
        bh_lay.addWidget(div2)

        self._scale_slider, self._scale_val_lbl = self._build_slider_block(
            bh_lay,
            "Масштаб оверлея",
            "Размер главной иконки и радиус меню",
            70,
            180,
            self._on_scale_changed,
            step=5,
        )
        content.addWidget(behavior_card)

        rec_card = QFrame()
        rec_card.setObjectName("controlCard")
        rec_lay = QVBoxLayout(rec_card)
        rec_lay.setContentsMargins(13, 10, 13, 10)
        rec_lay.setSpacing(9)

        q_row = QHBoxLayout()
        q_row.setSpacing(8)
        q_text = QVBoxLayout()
        q_text.setSpacing(1)
        q_title = QLabel("Качество записи")
        q_title.setObjectName("cardTitle")
        q_sub = QLabel("Чёткость и FPS для MP4 / GIF")
        q_sub.setObjectName("cardSub")
        q_text.addWidget(q_title)
        q_text.addWidget(q_sub)
        q_row.addLayout(q_text, stretch=1)

        seg_box = QFrame()
        seg_box.setObjectName("segmentBox")
        seg_lay = QHBoxLayout(seg_box)
        seg_lay.setContentsMargins(3, 3, 3, 3)
        seg_lay.setSpacing(3)

        self._quality_buttons: dict[str, QPushButton] = {}
        for key, label in (("low", "Низкое"), ("medium", "Среднее"), ("high", "Высокое")):
            btn = QPushButton(label)
            btn.setObjectName("segBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._on_quality_changed(k))
            seg_lay.addWidget(btn)
            self._quality_buttons[key] = btn

        q_row.addWidget(seg_box)
        rec_lay.addLayout(q_row)

        div3 = QFrame()
        div3.setObjectName("cardDivider")
        div3.setFixedHeight(1)
        rec_lay.addWidget(div3)

        cur_row = QHBoxLayout()
        cur_row.setSpacing(10)
        cur_text = QVBoxLayout()
        cur_text.setSpacing(1)
        cur_title = QLabel("Курсор на записи")
        cur_title.setObjectName("cardTitle")
        cur_sub = QLabel("Отображать указатель мыши в MP4 и GIF")
        cur_sub.setObjectName("cardSub")
        cur_text.addWidget(cur_title)
        cur_text.addWidget(cur_sub)
        cur_row.addLayout(cur_text, stretch=1)

        self._cursor_toggle = _ToggleSwitch(checked=self._settings.record_cursor)
        self._cursor_toggle.toggled.connect(self._on_cursor_changed)
        cur_row.addWidget(self._cursor_toggle)
        rec_lay.addLayout(cur_row)

        div4 = QFrame()
        div4.setObjectName("cardDivider")
        div4.setFixedHeight(1)
        rec_lay.addWidget(div4)

        dir_col = QVBoxLayout()
        dir_col.setSpacing(6)
        dir_title = QLabel("Папка для сохранения")
        dir_title.setObjectName("cardTitle")
        dir_col.addWidget(dir_title)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self._dir_path_lbl = QLabel("")
        self._dir_path_lbl.setObjectName("pathBox")
        dir_row.addWidget(self._dir_path_lbl, stretch=1)

        pick_dir_btn = QPushButton("Выбрать...")
        pick_dir_btn.setObjectName("ghostBtn")
        pick_dir_btn.setIcon(_make_vector_icon(_draw_folder_icon, "#DFA3B7", size=14))
        pick_dir_btn.setIconSize(QSize(14, 14))
        pick_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_dir_btn.clicked.connect(self._pick_captures_dir)
        dir_row.addWidget(pick_dir_btn)
        dir_col.addLayout(dir_row)
        rec_lay.addLayout(dir_col)

        content.addWidget(rec_card)

        sys_card = QFrame()
        sys_card.setObjectName("controlCard")
        sys_lay = QVBoxLayout(sys_card)
        sys_lay.setContentsMargins(13, 10, 13, 10)
        sys_lay.setSpacing(8)

        row_top = QHBoxLayout()
        row_top.setSpacing(8)

        open_dir_btn = QPushButton("Открыть папку")
        open_dir_btn.setObjectName("ghostBtn")
        open_dir_btn.setIcon(_make_vector_icon(_draw_folder_icon, "#DFA3B7", size=14))
        open_dir_btn.setIconSize(QSize(14, 14))
        open_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_dir_btn.setToolTip("Открыть папку проекта в Проводнике")
        open_dir_btn.clicked.connect(self._open_project_folder)
        row_top.addWidget(open_dir_btn, stretch=1)

        reset_btn = QPushButton("Сброс настроек")
        reset_btn.setObjectName("ghostBtn")
        reset_btn.setIcon(_make_vector_icon(_draw_reset_icon, "#DFA3B7", size=14))
        reset_btn.setIconSize(QSize(14, 14))
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(self._reset_defaults)
        row_top.addWidget(reset_btn, stretch=1)
        sys_lay.addLayout(row_top)

        exit_btn = QPushButton("Полный выход из приложения")
        exit_btn.setObjectName("dangerBtn")
        exit_btn.setIcon(_make_vector_icon(_draw_power_icon, "#FF6E92", size=14))
        exit_btn.setIconSize(QSize(14, 14))
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.quit_requested.emit)
        sys_lay.addWidget(exit_btn)

        content.addWidget(sys_card)

    def _build_slider_block(
        self,
        parent_layout: QVBoxLayout,
        title: str,
        subtitle: str,
        lo: int,
        hi: int,
        handler: Callable[[int], None],
        step: int = 1,
    ) -> tuple[_SettingsSlider, QLabel]:
        col = QVBoxLayout()
        col.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        t_lbl = QLabel(title)
        t_lbl.setObjectName("cardTitle")
        s_lbl = QLabel(subtitle)
        s_lbl.setObjectName("cardSub")
        text_col.addWidget(t_lbl)
        text_col.addWidget(s_lbl)
        top.addLayout(text_col, stretch=1)

        val_lbl = QLabel("")
        val_lbl.setObjectName("valueBadge")
        val_lbl.setMinimumWidth(46)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(val_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(top)

        slider = _SettingsSlider()
        slider.setObjectName("pinkSlider")
        slider.setRange(lo, hi)
        slider.setSingleStep(step)
        slider.setPageStep(step * 2)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        slider.valueChanged.connect(handler)
        col.addWidget(slider)

        parent_layout.addLayout(col)
        return slider, val_lbl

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
                color: #FF7BA3;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 500;
                margin-right: 4px;
            }
            #statusLabel[error="true"] {
                color: #FF5C7C;
                font-weight: 600;
            }
            #controlCard {
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #180B12, stop:1 #13090E
                );
                border: 1px solid #2D121E;
                border-radius: 12px;
            }
            #cardDivider {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 transparent, stop:0.18 #4A1A2E, stop:0.82 #4A1A2E, stop:1 transparent
                );
            }
            #cardTitle {
                color: #FCE6EE;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }
            #cardSub {
                color: #8F5B6E;
                font-family: "Segoe UI";
                font-size: 10px;
            }
            #segmentBox {
                background-color: #10070C;
                border: 1px solid #2B111D;
                border-radius: 8px;
            }
            #segBtn {
                background-color: transparent;
                color: #9E687B;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 4px 8px;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 700;
            }
            #segBtn:hover {
                color: #FFFFFF;
                background-color: rgba(255, 46, 99, 24);
            }
            #segBtn[active="true"] {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #D41B58, stop:1 #FF3B74
                );
                border: 1px solid rgba(255, 165, 195, 75);
                color: #FFFFFF;
            }
            #valueBadge {
                background-color: #1F0D16;
                color: #FF759F;
                border: 1px solid #3A1626;
                border-radius: 7px;
                padding: 3px 8px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 700;
            }
            #valueBadge[dimmed="true"] {
                background-color: #190B12;
                color: #804B5E;
                border-color: #2E131F;
            }
            #hotkeyBtn {
                background-color: #1C0C14;
                color: #FFF2F7;
                border: 1px solid #4A1B30;
                border-radius: 8px;
                padding: 0px 10px;
                font-family: "Consolas";
                font-size: 11px;
                font-weight: 700;
            }
            #hotkeyBtn:hover {
                border-color: #D9295D;
                background-color: #2B101D;
            }
            #hotkeyBtn[recording="true"] {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #4A132A, stop:1 #330E1F
                );
                border: 1.5px solid #FF2E63;
                color: #FFFFFF;
            }
            #pathBox {
                background-color: #10070C;
                color: #D9A5B8;
                border: 1px solid #2D121E;
                border-radius: 8px;
                padding: 6px 10px;
                font-family: "Consolas";
                font-size: 10px;
            }
            #ghostBtn {
                background-color: #1B0C14;
                color: #E3A7BC;
                border: 1px solid #3D1727;
                border-radius: 8px;
                padding: 6px 12px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 600;
            }
            #ghostBtn:hover {
                background-color: #2C111E;
                border-color: #8A2B4C;
                color: #FFFFFF;
            }
            #ghostBtn:pressed {
                background-color: #451529;
                border-color: #FF2E63;
            }
            #dangerBtn {
                background-color: rgba(255, 46, 99, 18);
                color: #FF6E92;
                border: 1px solid #6B1E38;
                border-radius: 8px;
                padding: 7px 12px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 700;
            }
            #dangerBtn:hover {
                background-color: #D41B52;
                border-color: #FF5488;
                color: #FFFFFF;
            }
            #dangerBtn:pressed {
                background-color: #AD1442;
            }
            """
        )

    def _effective_captures_dir(self) -> Path:
        raw = self._settings.captures_dir.strip()
        return Path(raw) if raw else (self._project_dir / "captures")

    def _update_dir_label(self) -> None:
        full_path = str(self._effective_captures_dir())
        fm = QFontMetrics(self._dir_path_lbl.font())
        self._dir_path_lbl.setText(fm.elidedText(full_path, Qt.TextElideMode.ElideMiddle, 240))
        self._dir_path_lbl.setToolTip(full_path)

    def _update_quality_buttons(self) -> None:
        cur = self._settings.record_quality
        for key, btn in self._quality_buttons.items():
            btn.setProperty("active", key == cur)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _sync_ui_from_settings(self) -> None:
        self._syncing_ui = True
        try:
            self._hotkey_btn.set_combo(self._settings.hotkey)

            idle_off = self._settings.idle_timeout_sec == 0
            self._idle_slider.setValue(self._settings.idle_timeout_sec)
            self._idle_slider.set_dimmed(idle_off)
            self._idle_val_lbl.setText("Выкл" if idle_off else f"{self._settings.idle_timeout_sec} с")
            self._set_badge_dimmed(self._idle_val_lbl, idle_off)

            ac_off = self._settings.auto_close_sec == 0
            self._autoclose_slider.setValue(self._settings.auto_close_sec)
            self._autoclose_slider.set_dimmed(ac_off)
            self._autoclose_val_lbl.setText("Выкл" if ac_off else f"{self._settings.auto_close_sec} с")
            self._set_badge_dimmed(self._autoclose_val_lbl, ac_off)

            self._snap_toggle.setChecked(self._settings.magnetic_snap, emit_signal=False)

            self._scale_slider.setValue(self._settings.scale_percent)
            self._scale_val_lbl.setText(f"{self._settings.scale_percent}%")

            self._update_quality_buttons()
            self._cursor_toggle.setChecked(self._settings.record_cursor, emit_signal=False)

            self._update_dir_label()
        finally:
            self._syncing_ui = False

    def _commit_settings(self, status: str = "Сохранено") -> None:
        self._storage.save(self._settings)
        self._set_header_status(status, error=False)
        self.settings_changed.emit(AppSettings(**asdict(self._settings)))

    def _on_hotkey_recording_changed(self, recording: bool) -> None:
        if recording:
            self._set_header_status("Ожидание клавиш...", error=False)
        elif self._status_lbl.text() in ("Ожидание клавиш...", "Добавьте Ctrl, Alt или Shift"):
            self._set_header_status("", error=False)
        self.hotkey_recording_changed.emit(recording)

    def _on_hotkey_changed(self, combo: str) -> None:
        if self._syncing_ui:
            return
        self._settings.hotkey = combo
        self._commit_settings("Клавиша обновлена" if combo else "Клавиша отключена")

    def _clear_hotkey(self) -> None:
        self._hotkey_btn.set_combo("")
        self._settings.hotkey = ""
        self._commit_settings("Клавиша отключена")

    def _on_idle_changed(self, value: int) -> None:
        is_off = value == 0
        self._idle_slider.set_dimmed(is_off)
        self._idle_val_lbl.setText("Выкл" if is_off else f"{value} с")
        self._set_badge_dimmed(self._idle_val_lbl, is_off)
        if self._syncing_ui:
            return
        self._settings.idle_timeout_sec = value
        self._commit_settings()

    def _on_autoclose_changed(self, value: int) -> None:
        is_off = value == 0
        self._autoclose_slider.set_dimmed(is_off)
        self._autoclose_val_lbl.setText("Выкл" if is_off else f"{value} с")
        self._set_badge_dimmed(self._autoclose_val_lbl, is_off)
        if self._syncing_ui:
            return
        self._settings.auto_close_sec = value
        self._commit_settings()

    def _on_snap_changed(self, checked: bool) -> None:
        if self._syncing_ui:
            return
        self._settings.magnetic_snap = checked
        self._commit_settings()

    def _on_scale_changed(self, value: int) -> None:
        snapped = int(round(value / 5.0) * 5)
        self._scale_val_lbl.setText(f"{snapped}%")
        if self._syncing_ui:
            return
        self._settings.scale_percent = snapped
        self._commit_settings()

    def _on_quality_changed(self, quality: str) -> None:
        if self._settings.record_quality == quality:
            return
        self._settings.record_quality = quality
        self._update_quality_buttons()
        if self._syncing_ui:
            return
        self._commit_settings("Качество обновлено")

    def _on_cursor_changed(self, checked: bool) -> None:
        if self._syncing_ui:
            return
        self._settings.record_cursor = checked
        self._commit_settings()

    def _pick_captures_dir(self) -> None:
        current = self._effective_captures_dir()
        current.mkdir(parents=True, exist_ok=True)
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Выберите папку для скриншотов и записей",
            str(current),
        )
        if not chosen:
            return
        self._settings.captures_dir = chosen
        self._update_dir_label()
        self._commit_settings("Папка обновлена")

    def _open_project_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._project_dir)))

    def _reset_defaults(self) -> None:
        self._settings = AppSettings()
        self._sync_ui_from_settings()
        self._commit_settings("Сброшено")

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
        self._hotkey_btn.cancel_recording()
        if not self._logical_open and not self.isVisible():
            return

        self._morph.cancel()
        self._logical_open = False
        self._is_animating = True
        self.visibility_changed.emit(False)

        pixmap = self._capture_card_pixmap()
        start_rect = self._card_rect_for_window_pos(self.pos())
        icon_center = self._anchor_provider() if self._anchor_provider else start_rect.center()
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
        self._hotkey_btn.cancel_recording()
        self._morph.cancel()
        self._logical_open = False
        self._is_animating = False
        self.hide()
        self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_animated()
        else:
            super().keyPressEvent(event)