import ctypes
from ctypes import wintypes
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from media_module import MediaWindow
from notes_module import NotesWindow
from search_module import SearchWindow
from settings_module import AppSettings, GlobalHotkeyManager, SettingsStorage, SettingsWindow
from willow_module import WillowControlWindow


_IS_WIN = sys.platform == "win32"
_OWN_PID = os.getpid()

if _IS_WIN:
    _user32 = ctypes.windll.user32
    try:
        _dwmapi = ctypes.windll.dwmapi
    except OSError:
        _dwmapi = None

    _HWND_TOPMOST = wintypes.HWND(-1)
    _GW_HWNDPREV = 3
    _GWL_EXSTYLE = -20
    _WS_EX_TOPMOST = 0x00000008
    _SWP_NOSIZE = 0x0001
    _SWP_NOMOVE = 0x0002
    _SWP_NOACTIVATE = 0x0010
    _SWP_FLAGS = _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE
    _DWMWA_CLOAKED = 14

    _EVENT_SYSTEM_FOREGROUND = 0x0003
    _WINEVENT_OUTOFCONTEXT = 0x0000
    _WINEVENT_SKIPOWNPROCESS = 0x0002

    _WINEVENTPROC = ctypes.WINFUNCTYPE(
        None,
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.HWND,
        wintypes.LONG,
        wintypes.LONG,
        wintypes.DWORD,
        wintypes.DWORD,
    )

    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = wintypes.LONG
    _user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetWindow.restype = wintypes.HWND
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.SetWinEventHook.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HMODULE,
        _WINEVENTPROC,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    _user32.SetWinEventHook.restype = wintypes.HANDLE
    _user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    _user32.UnhookWinEvent.restype = wintypes.BOOL

    if _dwmapi is not None:
        _dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        _dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long


def _is_win_cloaked(hwnd) -> bool:
    if not _IS_WIN or _dwmapi is None or not hwnd:
        return False
    cloaked = wintypes.DWORD(0)
    hr = _dwmapi.DwmGetWindowAttribute(
        hwnd,
        _DWMWA_CLOAKED,
        ctypes.byref(cloaked),
        ctypes.sizeof(cloaked),
    )
    return hr == 0 and cloaked.value != 0


def _rects_intersect(a: wintypes.RECT, b: wintypes.RECT) -> bool:
    return not (
        a.right <= b.left
        or a.left >= b.right
        or a.bottom <= b.top
        or a.top >= b.bottom
    )


def _needs_topmost_restore(hwnd_int: int) -> bool:
    if not _IS_WIN or not hwnd_int:
        return False

    hwnd = wintypes.HWND(hwnd_int)
    ex_style = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
    if not (ex_style & _WS_EX_TOPMOST):
        return True

    my_rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(my_rect)):
        return False

    other_rect = wintypes.RECT()
    pid = wintypes.DWORD(0)
    cur = _user32.GetWindow(hwnd, _GW_HWNDPREV)
    steps = 0
    while cur and steps < 256:
        if _user32.IsWindowVisible(cur):
            _user32.GetWindowThreadProcessId(cur, ctypes.byref(pid))
            if pid.value != _OWN_PID:
                if _user32.GetWindowRect(cur, ctypes.byref(other_rect)):
                    if other_rect.right > other_rect.left and other_rect.bottom > other_rect.top:
                        if _rects_intersect(my_rect, other_rect) and not _is_win_cloaked(cur):
                            return True
        cur = _user32.GetWindow(cur, _GW_HWNDPREV)
        steps += 1
    return False


def _raise_topmost_no_activate(hwnd_int: int) -> None:
    if not _IS_WIN or not hwnd_int:
        return
    _user32.SetWindowPos(
        wintypes.HWND(hwnd_int),
        _HWND_TOPMOST,
        0,
        0,
        0,
        0,
        _SWP_FLAGS,
    )


class Config:

    BASE_DIR = Path(__file__).resolve().parent
    ICON_PATH = BASE_DIR / "icon.png"
    NOTES_PATH = BASE_DIR / "notes.json"
    WILLOW_DIR = BASE_DIR / "willow"
    CAPTURES_DIR = BASE_DIR / "captures"
    SETTINGS_PATH = BASE_DIR / "settings.json"

    BASE_MAIN_DIAMETER = 32
    BASE_SAT_DIAMETER = 36
    BASE_ORBIT_RADIUS = 64
    BASE_ICON_PADDING = 2

    IDLE_OPACITY = 0.32
    ACTIVE_OPACITY = 1.0
    DRAG_THRESHOLD = 6

    BG_MAIN = QColor(28, 12, 19, 245)
    BG_SAT = QColor(34, 14, 23, 240)
    BG_SAT_HOVER = QColor(68, 20, 39, 252)
    BG_SAT_ACTIVE = QColor(92, 22, 49, 252)

    BORDER_IDLE = QColor(255, 92, 138, 85)
    BORDER_HOVER = QColor(255, 72, 124, 210)
    BORDER_ACTIVE = QColor(255, 36, 94, 245)

    ICON_COLOR = QColor(255, 204, 220)
    ICON_HOVER_COLOR = QColor(255, 255, 255)
    TOOLTIP_BG = QColor(24, 10, 17, 242)
    TOOLTIP_TEXT = QColor(255, 220, 232)
    RING_GUIDE = QColor(255, 58, 114, 65)


@dataclass
class SatelliteItem:
    id: str
    label: str
    slot: str  # "top" | "bottom" | "side_top" | "side_mid" | "side_bot"
    hover_progress: float = 0.0


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def ease_out_back(t: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def ease_in_cubic(t: float) -> float:
    return t * t * t


class VectorIcons:

    @staticmethod
    def draw(
        painter: QPainter,
        icon_id: str,
        center: QPointF,
        color: QColor,
        bg_color: QColor,
        scale_factor: float = 1.0,
    ) -> None:
        painter.save()
        painter.translate(center)
        s = 0.86 * scale_factor
        painter.scale(s, s)

        pen = QPen(
            color,
            1.85,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if icon_id == "pencil":
            VectorIcons._draw_pencil(painter, color)
        elif icon_id == "settings":
            VectorIcons._draw_settings(painter, color, bg_color)
        elif icon_id == "play":
            VectorIcons._draw_play(painter, color)
        elif icon_id == "search":
            VectorIcons._draw_search(painter)
        elif icon_id == "person":
            VectorIcons._draw_person(painter)

        painter.restore()

    @staticmethod
    def _draw_pencil(painter: QPainter, color: QColor) -> None:
        body = QPainterPath()
        body.moveTo(-6.8, 6.8)
        body.lineTo(-4.8, 1.4)
        body.lineTo(3.2, -6.6)
        body.lineTo(6.6, -3.2)
        body.lineTo(-1.4, 4.8)
        body.closeSubpath()
        painter.drawPath(body)

        painter.drawLine(QPointF(1.2, -4.6), QPointF(4.6, -1.2))
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        tip = QPainterPath()
        tip.moveTo(-6.8, 6.8)
        tip.lineTo(-5.4, 3.2)
        tip.lineTo(-3.2, 5.4)
        tip.closeSubpath()
        painter.drawPath(tip)

    @staticmethod
    def _draw_settings(painter: QPainter, color: QColor, bg_color: QColor) -> None:
        tooth_pen = QPen(color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(tooth_pen)
        for i in range(8):
            angle = math.radians(i * 45)
            p1 = QPointF(math.cos(angle) * 5.6, math.sin(angle) * 5.6)
            p2 = QPointF(math.cos(angle) * 7.8, math.sin(angle) * 7.8)
            painter.drawLine(p1, p2)

        painter.setPen(QPen(color, 1.85))
        painter.setBrush(QBrush(bg_color))
        painter.drawEllipse(QPointF(0, 0), 5.1, 5.1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(0, 0), 2.1, 2.1)

    @staticmethod
    def _draw_play(painter: QPainter, color: QColor) -> None:
        tri = QPainterPath()
        tri.moveTo(-3.6, -5.8)
        tri.lineTo(6.2, 0.0)
        tri.lineTo(-3.6, 5.8)
        tri.closeSubpath()
        painter.setBrush(QBrush(color))
        painter.drawPath(tri)

    @staticmethod
    def _draw_search(painter: QPainter) -> None:
        painter.drawEllipse(QPointF(-1.5, -1.5), 5.1, 5.1)
        painter.drawLine(QPointF(2.4, 2.4), QPointF(7.0, 7.0))

    @staticmethod
    def _draw_person(painter: QPainter) -> None:
        painter.drawEllipse(QPointF(0.0, -3.8), 3.1, 3.1)
        shoulders = QPainterPath()
        shoulders.moveTo(-6.2, 6.8)
        shoulders.cubicTo(-6.2, 1.8, -3.2, 0.8, 0.0, 0.8)
        shoulders.cubicTo(3.2, 0.8, 6.2, 1.8, 6.2, 6.8)
        painter.drawPath(shoulders)


class OverlayCompanion(QWidget):
    def __init__(self) -> None:
        super().__init__()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._settings_storage = SettingsStorage(Config.SETTINGS_PATH)
        self._settings = self._settings_storage.load()

        self._scale = 1.0
        self._canvas_size = 240
        self._main_diameter = Config.BASE_MAIN_DIAMETER
        self._sat_diameter = Config.BASE_SAT_DIAMETER
        self._orbit_radius = Config.BASE_ORBIT_RADIUS
        self._icon_padding = Config.BASE_ICON_PADDING
        self._center = QPointF(self._canvas_size / 2, self._canvas_size / 2)
        self._main_pixmap: QPixmap | None = None

        self._idle_timeout_ms = self._settings.idle_timeout_sec * 1000
        self._auto_close_timeout_ms = self._settings.auto_close_sec * 1000
        self._magnetic_snap = self._settings.magnetic_snap

        self._snap_target_pos: QPointF | None = None
        self._snap_current_pos: QPointF | None = None

        self._apply_scale_geometry(self._settings.scale_percent, keep_center=False)

        self._hotkey_mgr = GlobalHotkeyManager(self)
        self._hotkey_mgr.triggered.connect(self._on_global_hotkey)

        self._notes_window = NotesWindow(
            Config.NOTES_PATH,
            anchor_provider=lambda: self._get_satellite_global_center("pencil"),
        )
        self._notes_window.visibility_changed.connect(
            lambda v: self._on_module_visibility_changed("pencil", v)
        )

        self._media_window = MediaWindow(
            anchor_provider=lambda: self._get_satellite_global_center("play"),
        )
        self._media_window.visibility_changed.connect(
            lambda v: self._on_module_visibility_changed("play", v)
        )

        initial_captures = (
            Path(self._settings.captures_dir)
            if self._settings.captures_dir.strip()
            else Config.CAPTURES_DIR
        )
        self._search_window = SearchWindow(
            initial_captures,
            anchor_provider=lambda: self._get_satellite_global_center("search"),
        )
        self._search_window.visibility_changed.connect(
            lambda v: self._on_module_visibility_changed("search", v)
        )

        self._willow_window = WillowControlWindow(
            Config.WILLOW_DIR,
            anchor_provider=lambda: self._get_satellite_global_center("person"),
        )
        self._willow_window.visibility_changed.connect(
            lambda v: self._on_module_visibility_changed("person", v)
        )

        self._settings_window = SettingsWindow(
            Config.BASE_DIR,
            self._settings_storage,
            self._settings,
            anchor_provider=lambda: self._get_satellite_global_center("settings"),
        )
        self._settings_window.visibility_changed.connect(
            lambda v: self._on_module_visibility_changed("settings", v)
        )
        self._settings_window.settings_changed.connect(self._apply_settings)
        self._settings_window.hotkey_recording_changed.connect(self._on_hotkey_recording)
        self._settings_window.quit_requested.connect(self._quit_app)

        self._active_modules: set[str] = set()

        self._satellites: list[SatelliteItem] = [
            SatelliteItem("pencil", "Заметки", "top"),
            SatelliteItem("play", "Медиа", "side_top"),
            SatelliteItem("search", "Поиск", "side_mid"),
            SatelliteItem("person", "Willow", "side_bot"),
            SatelliteItem("settings", "Настройки", "bottom"),
        ]

        self._is_open = False
        self._open_progress = 0.0
        self._side_current = 1.0
        self._side_target = 1.0
        self._main_hover = 0.0

        self._opacity_current = Config.ACTIVE_OPACITY
        self._opacity_target = Config.ACTIVE_OPACITY
        self._hovering_visual = False

        self._hovered_id: str | None = None
        self._pressed_id: str | None = None
        self._press_global_pos = QPoint()
        self._drag_offset = QPoint()
        self._is_dragging = False

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_animations)

        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._on_idle_timeout)

        self._auto_close_timer = QTimer(self)
        self._auto_close_timer.setSingleShot(True)
        self._auto_close_timer.timeout.connect(self._on_auto_close_timeout)

        self._place_initial_position()
        self._update_side_target(snap=True)
        self._apply_hotkey(self._settings.hotkey)
        self._schedule_idle_timers()

        self._fg_hook_handle = 0
        self._fg_hook_cb = None
        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(400)
        self._topmost_timer.timeout.connect(self._ensure_on_top)
        self._install_foreground_hook()
        self._topmost_timer.start()

        self._prewarm_queue: list[QWidget] = [
            self._notes_window,
            self._media_window,
            self._search_window,
            self._willow_window,
            self._settings_window,
        ]
        QTimer.singleShot(40, self._prewarm_next_module)

    def _install_foreground_hook(self) -> None:
        if not _IS_WIN or self._fg_hook_handle:
            return
        self._fg_hook_cb = _WINEVENTPROC(self._on_foreground_event)
        hook = _user32.SetWinEventHook(
            _EVENT_SYSTEM_FOREGROUND,
            _EVENT_SYSTEM_FOREGROUND,
            None,
            self._fg_hook_cb,
            0,
            0,
            _WINEVENT_OUTOFCONTEXT | _WINEVENT_SKIPOWNPROCESS,
        )
        self._fg_hook_handle = int(hook or 0)

    def _remove_foreground_hook(self) -> None:
        if _IS_WIN and self._fg_hook_handle:
            _user32.UnhookWinEvent(wintypes.HANDLE(self._fg_hook_handle))
        self._fg_hook_handle = 0
        self._fg_hook_cb = None

    def _on_foreground_event(
        self, _hook, _event, _hwnd, _id_object, _id_child, _thread_id, _event_time
    ) -> None:
        try:
            if self.isVisible():
                QTimer.singleShot(25, self._ensure_on_top)
        except Exception:
            pass

    def _ensure_on_top(self, force: bool = False) -> None:
        if not self.isVisible():
            return
        if QApplication.activePopupWidget() is not None or QApplication.activeModalWidget() is not None:
            return
        if getattr(self._search_window, "_active_overlay", None) is not None:
            return

        hwnd = int(self.winId())
        if force or _needs_topmost_restore(hwnd):
            _raise_topmost_no_activate(hwnd)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, lambda: self._ensure_on_top(force=True))

    def closeEvent(self, event) -> None:
        self._topmost_timer.stop()
        self._remove_foreground_hook()
        super().closeEvent(event)

    def _apply_scale_geometry(self, scale_percent: int, keep_center: bool = True) -> None:
        old_center = self._global_center() if keep_center else None

        self._scale = clamp(scale_percent / 100.0, 0.7, 1.8)
        self._main_diameter = max(20, int(round(Config.BASE_MAIN_DIAMETER * self._scale)))
        self._sat_diameter = max(24, int(round(Config.BASE_SAT_DIAMETER * self._scale)))
        self._orbit_radius = max(44, int(round(Config.BASE_ORBIT_RADIUS * self._scale)))
        self._icon_padding = max(1, int(round(Config.BASE_ICON_PADDING * self._scale)))

        self._canvas_size = max(
            220,
            int(math.ceil((self._orbit_radius + self._sat_diameter + 36) * 2)),
        )
        self.setFixedSize(self._canvas_size, self._canvas_size)
        self._center = QPointF(self._canvas_size / 2, self._canvas_size / 2)
        self._main_pixmap = self._load_main_icon()

        if old_center is not None:
            new_top_left = old_center - QPoint(int(self._center.x()), int(self._center.y()))
            self._move_clamped(new_top_left)
            if self._magnetic_snap:
                self._start_magnetic_snap(instant=True)

    def _apply_hotkey(self, combo: str) -> None:
        ok, status = self._hotkey_mgr.set_hotkey(combo)
        self._settings_window.set_hotkey_status(ok, status)

    def _on_hotkey_recording(self, recording: bool) -> None:
        if recording:
            self._hotkey_mgr.unregister()
        else:
            self._apply_hotkey(self._settings.hotkey)

    def _on_global_hotkey(self) -> None:
        self._toggle_menu()
        self._ensure_on_top(force=True)

    def _apply_settings(self, new_settings: AppSettings) -> None:
        prev = self._settings
        self._settings = new_settings

        if new_settings.hotkey != prev.hotkey:
            self._apply_hotkey(new_settings.hotkey)

        self._idle_timeout_ms = new_settings.idle_timeout_sec * 1000
        self._idle_timer.stop()
        if self._idle_timeout_ms == 0:
            self._opacity_target = Config.ACTIVE_OPACITY
            self._ensure_animating()
        elif not self._hovering_visual and not self._is_dragging:
            self._idle_timer.start(self._idle_timeout_ms)

        self._auto_close_timeout_ms = new_settings.auto_close_sec * 1000
        self._auto_close_timer.stop()
        if self._is_open and self._auto_close_timeout_ms > 0 and not self._hovering_visual:
            self._auto_close_timer.start(self._auto_close_timeout_ms)

        snap_turned_on = new_settings.magnetic_snap and not prev.magnetic_snap
        self._magnetic_snap = new_settings.magnetic_snap
        if not self._magnetic_snap:
            self._snap_target_pos = None
            self._snap_current_pos = None

        if new_settings.scale_percent != prev.scale_percent:
            self._apply_scale_geometry(new_settings.scale_percent, keep_center=True)
            self.update()

        if snap_turned_on and not self._is_dragging:
            self._start_magnetic_snap(instant=False)

        captures_path = (
            Path(new_settings.captures_dir)
            if new_settings.captures_dir.strip()
            else Config.CAPTURES_DIR
        )
        self._search_window.set_captures_dir(captures_path)

    def _load_main_icon(self) -> QPixmap | None:
        if not Config.ICON_PATH.exists():
            print(f"[Overlay] Файл не найден: {Config.ICON_PATH}. Используется заглушка.")
            return None

        raw = QPixmap(str(Config.ICON_PATH))
        if raw.isNull():
            print(f"[Overlay] Не удалось прочитать {Config.ICON_PATH}.")
            return None

        dpr = self.devicePixelRatioF() or 1.0
        inner_size = max(8, self._main_diameter - self._icon_padding * 2)
        px_size = int(inner_size * dpr)

        scaled = raw.scaled(
            px_size,
            px_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        return scaled

    def _place_initial_position(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        edge_margin = self._main_diameter // 2 + 8 if self._magnetic_snap else 56
        target_center = QPoint(geo.right() - edge_margin, geo.center().y())
        self.move(target_center - QPoint(int(self._center.x()), int(self._center.y())))

    def _global_center(self) -> QPoint:
        return self.pos() + QPoint(int(self._center.x()), int(self._center.y()))

    def _update_side_target(self, snap: bool = False) -> None:
        g_center = self._global_center()
        screen = QApplication.screenAt(g_center) or QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()

        new_side = 1.0 if g_center.x() < geo.center().x() else -1.0
        self._side_target = new_side
        if snap:
            self._side_current = new_side
        elif abs(self._side_current - self._side_target) > 0.001:
            self._ensure_animating()

    def _start_magnetic_snap(self, instant: bool = False) -> None:
        g_center = self._global_center()
        screen = QApplication.screenAt(g_center) or QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        margin = self._main_diameter // 2 + 8

        target_cx = (geo.left() + margin) if g_center.x() < geo.center().x() else (geo.right() - margin)
        target_cy = int(clamp(g_center.y(), geo.top() + margin, geo.bottom() - margin))
        target_pos = QPoint(target_cx, target_cy) - QPoint(int(self._center.x()), int(self._center.y()))

        if instant:
            self._snap_target_pos = None
            self._snap_current_pos = None
            self.move(target_pos)
            self._update_side_target(snap=not self._is_open)
            return

        self._snap_current_pos = QPointF(float(self.pos().x()), float(self.pos().y()))
        self._snap_target_pos = QPointF(float(target_pos.x()), float(target_pos.y()))
        self._ensure_animating()

    def _satellite_target_offset(self, slot: str) -> QPointF:
        r = float(self._orbit_radius)
        diag = r * math.cos(math.radians(45))

        if slot == "top":
            return QPointF(0.0, -r)
        if slot == "bottom":
            return QPointF(0.0, r)
        if slot == "side_top":
            return QPointF(self._side_current * diag, -diag)
        if slot == "side_mid":
            return QPointF(self._side_current * r, 0.0)
        if slot == "side_bot":
            return QPointF(self._side_current * diag, diag)
        return QPointF(0.0, 0.0)

    def _satellite_progress(self, index: int) -> float:
        stagger = 0.055
        max_delay = stagger * (len(self._satellites) - 1)
        delay = index * stagger
        local_t = clamp((self._open_progress - delay) / (1.0 - max_delay), 0.0, 1.0)
        return ease_out_back(local_t) if self._is_open else ease_in_cubic(local_t)

    def _satellite_center(self, index: int) -> QPointF:
        item = self._satellites[index]
        prog = self._satellite_progress(index)
        offset = self._satellite_target_offset(item.slot)
        return self._center + offset * prog

    def _on_idle_timeout(self) -> None:
        if self._idle_timeout_ms <= 0:
            return
        if not self._hovering_visual and not self._is_dragging:
            self._opacity_target = Config.IDLE_OPACITY
            self._ensure_animating()

    def _on_auto_close_timeout(self) -> None:
        if self._auto_close_timeout_ms <= 0:
            return
        if self._is_open and not self._hovering_visual and not self._is_dragging:
            self._toggle_menu(force=False)

    def _register_interaction(self) -> None:
        self._idle_timer.stop()
        self._auto_close_timer.stop()
        if self._opacity_target != Config.ACTIVE_OPACITY:
            self._opacity_target = Config.ACTIVE_OPACITY
            self._ensure_animating()

    def _schedule_idle_timers(self) -> None:
        if not self._hovering_visual and not self._is_dragging:
            if self._idle_timeout_ms > 0:
                self._idle_timer.start(self._idle_timeout_ms)
            if self._is_open and self._auto_close_timeout_ms > 0:
                self._auto_close_timer.start(self._auto_close_timeout_ms)

    def _ensure_animating(self) -> None:
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _tick_animations(self) -> None:
        active = False

        if self._snap_target_pos is not None and self._snap_current_pos is not None:
            dx = self._snap_target_pos.x() - self._snap_current_pos.x()
            dy = self._snap_target_pos.y() - self._snap_current_pos.y()
            if math.hypot(dx, dy) > 0.8:
                self._snap_current_pos = QPointF(
                    self._snap_current_pos.x() + dx * 0.24,
                    self._snap_current_pos.y() + dy * 0.24,
                )
                self.move(int(round(self._snap_current_pos.x())), int(round(self._snap_current_pos.y())))
                active = True
            else:
                self.move(int(round(self._snap_target_pos.x())), int(round(self._snap_target_pos.y())))
                self._snap_target_pos = None
                self._snap_current_pos = None
                self._update_side_target(snap=not self._is_open)

        open_target = 1.0 if self._is_open else 0.0
        speed = 0.095 if self._is_open else 0.12
        if abs(self._open_progress - open_target) > 0.002:
            if self._open_progress < open_target:
                self._open_progress = min(open_target, self._open_progress + speed)
            else:
                self._open_progress = max(open_target, self._open_progress - speed)
            active = True
        else:
            self._open_progress = open_target

        if abs(self._side_current - self._side_target) > 0.005:
            self._side_current += (self._side_target - self._side_current) * 0.22
            active = True
        else:
            self._side_current = self._side_target

        if abs(self._opacity_current - self._opacity_target) > 0.005:
            self._opacity_current += (self._opacity_target - self._opacity_current) * 0.14
            self.setWindowOpacity(self._opacity_current)
            active = True
        elif self._opacity_current != self._opacity_target:
            self._opacity_current = self._opacity_target
            self.setWindowOpacity(self._opacity_current)

        main_target = 1.0 if self._hovered_id == "main" else 0.0
        if abs(self._main_hover - main_target) > 0.01:
            self._main_hover += (main_target - self._main_hover) * 0.25
            active = True
        else:
            self._main_hover = main_target

        for sat in self._satellites:
            sat_target = 1.0 if self._hovered_id == sat.id else 0.0
            if abs(sat.hover_progress - sat_target) > 0.01:
                sat.hover_progress += (sat_target - sat.hover_progress) * 0.25
                active = True
            else:
                sat.hover_progress = sat_target

        self.update()
        if not active:
            self._anim_timer.stop()

    def _hit_test(self, pos: QPointF) -> str | None:
        if math.hypot(pos.x() - self._center.x(), pos.y() - self._center.y()) <= self._main_diameter / 2 + 3:
            return "main"

        if self._open_progress > 0.35:
            sat_r = self._sat_diameter / 2 + 2
            for idx, sat in enumerate(self._satellites):
                c = self._satellite_center(idx)
                if math.hypot(pos.x() - c.x(), pos.y() - c.y()) <= sat_r:
                    return sat.id
        return None

    def _set_hover_state(self, hit_id: str | None) -> None:
        was_hovering = self._hovering_visual
        self._hovering_visual = hit_id is not None

        if self._hovering_visual:
            self._register_interaction()
            if not self._is_dragging:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            if not self._is_dragging:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            if was_hovering:
                self._schedule_idle_timers()

        if hit_id != self._hovered_id:
            self._hovered_id = hit_id
            self._ensure_animating()

    def mouseMoveEvent(self, event) -> None:
        if self._pressed_id == "main" and (event.buttons() & Qt.MouseButton.LeftButton):
            global_pos = event.globalPosition().toPoint()
            if not self._is_dragging:
                if (global_pos - self._press_global_pos).manhattanLength() >= Config.DRAG_THRESHOLD:
                    self._is_dragging = True
                    self._snap_target_pos = None
                    self._snap_current_pos = None
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)

            if self._is_dragging:
                self._move_clamped(global_pos - self._drag_offset)
                self._update_side_target(snap=not self._is_open and self._open_progress < 0.05)
                self._register_interaction()
                return

        hit = self._hit_test(event.position())
        self._set_hover_state(hit)

    def _move_clamped(self, top_left: QPoint) -> None:
        center_offset = QPoint(int(self._center.x()), int(self._center.y()))
        desired_center = top_left + center_offset

        screen = QApplication.screenAt(desired_center) or QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            margin = self._main_diameter // 2 + 6
            clamped_x = int(clamp(desired_center.x(), geo.left() + margin, geo.right() - margin))
            clamped_y = int(clamp(desired_center.y(), geo.top() + margin, geo.bottom() - margin))
            self.move(QPoint(clamped_x, clamped_y) - center_offset)
        else:
            self.move(top_left)

    def mousePressEvent(self, event) -> None:
        hit = self._hit_test(event.position())
        if not hit:
            return

        self._register_interaction()

        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_id = hit
            self._press_global_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_global_pos - self.pos()
            self._is_dragging = False
            self.update()
        elif event.button() == Qt.MouseButton.RightButton and hit == "main":
            self._show_context_menu(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return

        hit = self._hit_test(event.position())

        if self._pressed_id == "main":
            if self._is_dragging:
                self._is_dragging = False
                self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor)
                if self._magnetic_snap:
                    self._start_magnetic_snap(instant=False)
            elif hit == "main":
                self._toggle_menu()
        elif self._pressed_id and self._pressed_id == hit:
            self._on_satellite_clicked(self._pressed_id)

        self._pressed_id = None
        self._set_hover_state(hit)
        if not self._hovering_visual and self._is_open and self._auto_close_timeout_ms > 0:
            if not self._auto_close_timer.isActive():
                self._auto_close_timer.start(self._auto_close_timeout_ms)
        self.update()

    def leaveEvent(self, event) -> None:
        if not self._is_dragging:
            self._set_hover_state(None)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self._is_open:
            self._toggle_menu(force=False)

    def _toggle_menu(self, force: bool | None = None) -> None:
        target = (not self._is_open) if force is None else force
        if target and self._open_progress < 0.05:
            self._update_side_target(snap=True)
        self._is_open = target

        if target:
            self._register_interaction()
            if not self._hovering_visual and not self._is_dragging and self._auto_close_timeout_ms > 0:
                self._auto_close_timer.start(self._auto_close_timeout_ms)
        else:
            self._auto_close_timer.stop()
            if not self._hovering_visual and not self._is_dragging and self._idle_timeout_ms > 0:
                self._idle_timer.start(self._idle_timeout_ms)

        self._ensure_animating()

    def _get_satellite_global_center(self, sat_id: str) -> QPoint:
        if self._open_progress > 0.2:
            for idx, sat in enumerate(self._satellites):
                if sat.id == sat_id:
                    c = self._satellite_center(idx)
                    return self.pos() + QPoint(int(c.x()), int(c.y()))
        return self._global_center()

    def _on_satellite_clicked(self, button_id: str) -> None:
        if button_id == "pencil":
            self._toggle_module(self._notes_window, "pencil")
        elif button_id == "play":
            self._toggle_module(self._media_window, "play")
        elif button_id == "search":
            self._toggle_module(self._search_window, "search")
        elif button_id == "person":
            self._toggle_module(self._willow_window, "person")
        elif button_id == "settings":
            self._toggle_module(self._settings_window, "settings")

    def _toggle_module(self, window, sat_id: str) -> None:
        self._update_side_target(snap=False)
        open_right = self._side_target > 0
        window.toggle_from_icon(self._get_satellite_global_center(sat_id), open_right)

    def _on_module_visibility_changed(self, module_id: str, visible: bool) -> None:
        if visible:
            self._active_modules.add(module_id)
        else:
            self._active_modules.discard(module_id)
        self.update()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #190B12;
                color: #FCE4EC;
                border: 1px solid #6E233B;
                border-radius: 8px;
                padding: 4px;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 16px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background-color: #4A182D;
            }
            """
        )
        if self._is_open:
            collapse_action = QAction("Свернуть меню", self)
            collapse_action.triggered.connect(lambda: self._toggle_menu(force=False))
            menu.addAction(collapse_action)

        settings_action = QAction("Настройки", self)
        settings_action.triggered.connect(lambda: self._toggle_module(self._settings_window, "settings"))
        menu.addAction(settings_action)

        exit_action = QAction("Закрыть оверлей", self)
        exit_action.triggered.connect(self._quit_app)
        menu.addAction(exit_action)
        menu.exec(global_pos)

    def _quit_app(self) -> None:
        self._topmost_timer.stop()
        self._remove_foreground_hook()
        self._hotkey_mgr.shutdown()
        self._notes_window.force_close()
        self._media_window.force_close()
        self._search_window.force_close()
        self._willow_window.force_close()
        self._settings_window.force_close()
        QApplication.quit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._open_progress > 0.05:
            self._draw_orbit_guide(painter)

        if self._open_progress > 0.01:
            for idx, sat in enumerate(self._satellites):
                self._draw_satellite(painter, idx, sat)

        self._draw_main_button(painter)

        if self._open_progress > 0.8 and self._hovered_id and self._hovered_id != "main":
            self._draw_hover_tooltip(painter, self._hovered_id)

        painter.end()

    def _draw_soft_shadow(self, painter: QPainter, center: QPointF, radius: float, alpha_mult: float = 1.0) -> None:
        grad = QRadialGradient(center + QPointF(0, 2), radius + 10)
        grad.setColorAt(0.0, QColor(12, 0, 6, int(125 * alpha_mult)))
        grad.setColorAt(0.65, QColor(12, 0, 6, int(55 * alpha_mult)))
        grad.setColorAt(1.0, QColor(12, 0, 6, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(center + QPointF(0, 2), radius + 10, radius + 10)

    def _draw_orbit_guide(self, painter: QPainter) -> None:
        painter.save()
        r = self._orbit_radius * clamp(self._open_progress, 0.0, 1.0)
        color = QColor(Config.RING_GUIDE)
        color.setAlpha(int(Config.RING_GUIDE.alpha() * self._open_progress))
        painter.setPen(QPen(color, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        rect = QRectF(self._center.x() - r, self._center.y() - r, r * 2, r * 2)
        start_angle = -90 * 16
        span_angle = int(180 * 16 * self._side_current)
        painter.drawArc(rect, start_angle, span_angle)
        painter.restore()

    def _draw_satellite(self, painter: QPainter, index: int, sat: SatelliteItem) -> None:
        prog = self._satellite_progress(index)
        alpha = clamp(self._open_progress * 1.4, 0.0, 1.0)
        if alpha <= 0.01:
            return

        center = self._satellite_center(index)
        press_scale = 0.92 if self._pressed_id == sat.id else 1.0
        scale = (0.55 + 0.45 * clamp(prog, 0.0, 1.15)) * (1.0 + 0.1 * sat.hover_progress) * press_scale
        radius = (self._sat_diameter / 2) * scale

        is_active = sat.id in self._active_modules

        painter.save()
        painter.setOpacity(alpha)

        self._draw_soft_shadow(painter, center, radius, alpha)

        base_bg = Config.BG_SAT_ACTIVE if is_active else Config.BG_SAT
        bg = self._lerp_color(base_bg, Config.BG_SAT_HOVER, sat.hover_progress)
        border = Config.BORDER_ACTIVE if is_active else self._lerp_color(
            Config.BORDER_IDLE, Config.BORDER_HOVER, sat.hover_progress
        )

        painter.setBrush(QBrush(bg))
        painter.setPen(QPen(border, 1.5 if is_active else 1.25))
        painter.drawEllipse(center, radius, radius)

        painter.save()
        painter.translate(center)
        painter.scale(scale, scale)
        icon_color = Config.ICON_HOVER_COLOR if is_active else self._lerp_color(
            Config.ICON_COLOR, Config.ICON_HOVER_COLOR, sat.hover_progress
        )
        icon_scale = self._sat_diameter / float(Config.BASE_SAT_DIAMETER)
        VectorIcons.draw(painter, sat.id, QPointF(0, 0), icon_color, bg, scale_factor=icon_scale)
        painter.restore()

        painter.restore()

    def _draw_main_button(self, painter: QPainter) -> None:
        press_scale = 0.92 if (self._pressed_id == "main" and not self._is_dragging) else 1.0
        hover_scale = 1.0 + 0.08 * self._main_hover
        radius = (self._main_diameter / 2) * hover_scale * press_scale

        self._draw_soft_shadow(painter, self._center, radius, 1.0)

        if self._open_progress > 0.01:
            glow = QColor(Config.BORDER_ACTIVE)
            glow.setAlpha(int(65 * self._open_progress))
            painter.setPen(QPen(glow, 3.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self._center, radius + 2.0, radius + 2.0)

        border = self._lerp_color(Config.BORDER_IDLE, Config.BORDER_HOVER, self._main_hover)
        if self._is_open:
            border = self._lerp_color(border, Config.BORDER_ACTIVE, self._open_progress)

        painter.setBrush(QBrush(Config.BG_MAIN))
        painter.setPen(QPen(border, 1.4))
        painter.drawEllipse(self._center, radius, radius)

        painter.save()
        clip = QPainterPath()
        clip.addEllipse(self._center, radius - 1.2, radius - 1.2)
        painter.setClipPath(clip)

        if self._main_pixmap:
            inner_size = max(8, self._main_diameter - self._icon_padding * 2) * hover_scale * press_scale
            target_rect = QRectF(
                self._center.x() - inner_size / 2,
                self._center.y() - inner_size / 2,
                inner_size,
                inner_size,
            )
            painter.drawPixmap(target_rect.toRect(), self._main_pixmap)
        else:
            painter.setPen(QPen(Config.BORDER_ACTIVE, 1.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(self._center, radius * 0.42, radius * 0.42)
            painter.setBrush(QBrush(Config.ICON_HOVER_COLOR))
            painter.drawEllipse(self._center, 2.0, 2.0)

        painter.restore()

    def _draw_hover_tooltip(self, painter: QPainter, sat_id: str) -> None:
        idx = next((i for i, s in enumerate(self._satellites) if s.id == sat_id), None)
        if idx is None:
            return
        sat = self._satellites[idx]
        if sat.hover_progress < 0.2:
            return

        c = self._satellite_center(idx)
        font = QFont("Segoe UI", 9)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)

        fm = painter.fontMetrics()
        pill_w = fm.horizontalAdvance(sat.label) + 16
        pill_h = fm.height() + 8

        offset_dist = int(self._sat_diameter * 0.78)
        offset_y = offset_dist if sat.slot == "bottom" else -offset_dist
        pill_rect = QRectF(c.x() - pill_w / 2, c.y() + offset_y - pill_h / 2, pill_w, pill_h)
        pill_rect.moveLeft(clamp(pill_rect.left(), 6.0, self._canvas_size - pill_w - 6.0))
        pill_rect.moveTop(clamp(pill_rect.top(), 6.0, self._canvas_size - pill_h - 6.0))

        painter.save()
        painter.setOpacity(sat.hover_progress)
        painter.setBrush(QBrush(Config.TOOLTIP_BG))
        painter.setPen(QPen(Config.BORDER_IDLE, 1.0))
        painter.drawRoundedRect(pill_rect, pill_h / 2, pill_h / 2)
        painter.setPen(Config.TOOLTIP_TEXT)
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, sat.label)
        painter.restore()

    @staticmethod
    def _lerp_color(a: QColor, b: QColor, t: float) -> QColor:
        t = clamp(t, 0.0, 1.0)
        return QColor(
            int(a.red() + (b.red() - a.red()) * t),
            int(a.green() + (b.green() - a.green()) * t),
            int(a.blue() + (b.blue() - a.blue()) * t),
            int(a.alpha() + (b.alpha() - a.alpha()) * t),
        )

    def _prewarm_next_module(self) -> None:
        if not self._prewarm_queue:
            return

        win = self._prewarm_queue.pop(0)
        self._prewarm_window(win)

        if self._prewarm_queue:
            QTimer.singleShot(30, self._prewarm_next_module)

    @staticmethod
    def _prewarm_window(win: QWidget) -> None:
        """Невидимо инициализирует HWND, QSS, шрифты, тень и слой морфинга до первого клика."""
        if getattr(win, "_logical_open", False) or win.isVisible():
            return

        old_pos = win.pos()
        was_no_activate = win.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        try:
            win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            win.setWindowOpacity(0.0)
            win.move(-10000, -10000)
            win.show()
            if hasattr(win, "_capture_card_pixmap"):
                win._capture_card_pixmap()
            win.repaint()
            win.hide()
            win.move(old_pos)
            win.setWindowOpacity(1.0)
            win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, was_no_activate)

            morph = getattr(win, "_morph", None)
            if morph is not None and not morph.isVisible():
                morph.setWindowOpacity(0.0)
                morph.setGeometry(-10000, -10000, 64, 64)
                morph.show()
                morph.repaint()
                morph.hide()
                morph.setWindowOpacity(1.0)
        except Exception as exc:
            print(f"[Overlay] Ошибка прогрева модуля: {exc}")


def main() -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    overlay = OverlayCompanion()
    overlay.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()