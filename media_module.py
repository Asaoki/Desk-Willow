import asyncio
import ctypes
import sys
import threading
from dataclasses import dataclass
from typing import Callable

from PyQt6.QtCore import (
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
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

HAS_SMTC = False
try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    )
    from winrt.windows.storage.streams import Buffer, InputStreamOptions

    HAS_SMTC = True
except ImportError:
    try:
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as MediaManager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
        )
        from winsdk.windows.storage.streams import Buffer, InputStreamOptions

        HAS_SMTC = True
    except ImportError:
        HAS_SMTC = False

HAS_PYCAW = False
try:
    from ctypes import POINTER, cast

    import comtypes
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    HAS_PYCAW = True
except ImportError:
    HAS_PYCAW = False


VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002


def _send_vk(vk_code: int) -> None:
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
    except Exception:
        pass


def _pretty_source_name(app_id: str) -> str:
    low = (app_id or "").lower()
    mapping = (
        ("spotify", "Spotify"),
        ("chrome", "Chrome"),
        ("msedge", "Edge"),
        ("firefox", "Firefox"),
        ("yandex", "Яндекс"),
        ("opera", "Opera"),
        ("brave", "Brave"),
        ("vivaldi", "Vivaldi"),
        ("vlc", "VLC"),
        ("foobar", "Foobar2000"),
        ("aimp", "AIMP"),
        ("telegram", "Telegram"),
        ("discord", "Discord"),
        ("mpv", "mpv"),
        ("music", "Плеер"),
    )
    for token, label in mapping:
        if token in low:
            return label

    cleaned = app_id.split("!")[0].split("\\")[-1]
    if cleaned.lower().endswith(".exe"):
        cleaned = cleaned[:-4]
    return cleaned[:16] if cleaned else "Система"


@dataclass
class MediaSnapshot:
    title: str = "Нет активного медиа"
    artist: str = "Включите Spotify или браузер"
    source_name: str = "Система"
    source_id: str = ""
    is_playing: bool = False
    has_session: bool = False
    session_count: int = 0
    thumbnail_bytes: bytes = b""
    smtc_available: bool = HAS_SMTC


class SystemVolumeController:
    def __init__(self) -> None:
        self._endpoint = None
        self._fallback_level = 50
        self._fallback_muted = False
        self._init_endpoint()

    def _init_endpoint(self) -> None:
        if not HAS_PYCAW or sys.platform != "win32":
            return
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        try:
            devices = AudioUtilities.GetSpeakers()
            if hasattr(devices, "EndpointVolume"):
                self._endpoint = devices.EndpointVolume
            else:
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                self._endpoint = cast(interface, POINTER(IAudioEndpointVolume))
        except Exception as exc:
            print(f"[Media] Не удалось подключиться к аудиовыходу: {exc}")
            self._endpoint = None

    @property
    def is_exact(self) -> bool:
        return self._endpoint is not None

    def get_state(self) -> tuple[int, bool]:
        if self._endpoint is not None:
            try:
                level = int(round(self._endpoint.GetMasterVolumeLevelScalar() * 100))
                muted = bool(self._endpoint.GetMute())
                return max(0, min(100, level)), muted
            except Exception:
                self._init_endpoint()
        return self._fallback_level, self._fallback_muted

    def set_volume(self, percent: int) -> None:
        percent = max(0, min(100, int(percent)))
        if self._endpoint is not None:
            try:
                self._endpoint.SetMasterVolumeLevelScalar(percent / 100.0, None)
                if percent > 0 and self._endpoint.GetMute():
                    self._endpoint.SetMute(0, None)
                return
            except Exception:
                self._init_endpoint()

        diff = percent - self._fallback_level
        steps = abs(diff) // 2
        if steps > 0:
            vk = VK_VOLUME_UP if diff > 0 else VK_VOLUME_DOWN
            for _ in range(min(steps, 15)):
                _send_vk(vk)
        self._fallback_level = percent

    def toggle_mute(self) -> bool:
        if self._endpoint is not None:
            try:
                new_muted = not bool(self._endpoint.GetMute())
                self._endpoint.SetMute(1 if new_muted else 0, None)
                return new_muted
            except Exception:
                self._init_endpoint()

        _send_vk(VK_VOLUME_MUTE)
        self._fallback_muted = not self._fallback_muted
        return self._fallback_muted


class _MediaBackend(QObject):
    snapshot_ready = pyqtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._pinned_source_id: str | None = None
        self._last_thumb_key: tuple[str, str, str] | None = None
        self._last_thumb_bytes: bytes = b""
        self._polling_enabled = False

        if HAS_SMTC and sys.platform == "win32":
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._poll_forever())
        except Exception:
            pass
        finally:
            try:
                self._loop.close()
            except Exception:
                pass

    def set_polling(self, enabled: bool) -> None:
        self._polling_enabled = enabled
        if enabled:
            self.request_refresh()

    def request_refresh(self) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._emit_snapshot(), self._loop)
        elif not HAS_SMTC:
            self.snapshot_ready.emit(
                MediaSnapshot(
                    title="Управление медиа",
                    artist="Spotify, браузер и плееры (VK-режим)",
                    source_name="Windows",
                    smtc_available=False,
                )
            )

    def send_command(self, cmd: str) -> None:
        if HAS_SMTC and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._exec_command(cmd), self._loop)
        else:
            self._send_fallback_key(cmd)

    def cycle_session(self) -> None:
        if HAS_SMTC and self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._cycle_session_async(), self._loop)

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)

    @staticmethod
    def _send_fallback_key(cmd: str) -> None:
        if cmd == "play_pause":
            _send_vk(VK_MEDIA_PLAY_PAUSE)
        elif cmd == "next":
            _send_vk(VK_MEDIA_NEXT_TRACK)
        elif cmd == "prev":
            _send_vk(VK_MEDIA_PREV_TRACK)

    async def _poll_forever(self) -> None:
        while not self._stop_event.is_set():
            if self._polling_enabled:
                await self._emit_snapshot()
                await asyncio.sleep(0.6)
            else:
                await asyncio.sleep(0.25)

    async def _get_target_session(self):
        manager = await MediaManager.request_async()
        sessions = list(manager.get_sessions())
        current = manager.get_current_session()

        if self._pinned_source_id:
            for s in sessions:
                if s.source_app_user_model_id == self._pinned_source_id:
                    return s, len(sessions)
            self._pinned_source_id = None

        if current is not None:
            return current, len(sessions)

        for s in sessions:
            try:
                if s.get_playback_info().playback_status == PlaybackStatus.PLAYING:
                    return s, len(sessions)
            except Exception:
                pass

        return (sessions[0] if sessions else None), len(sessions)

    async def _cycle_session_async(self) -> None:
        try:
            manager = await MediaManager.request_async()
            sessions = list(manager.get_sessions())
            if len(sessions) < 2:
                self._pinned_source_id = None
                return

            ids = [s.source_app_user_model_id for s in sessions]
            cur_id = self._pinned_source_id
            if not cur_id:
                cur = manager.get_current_session()
                cur_id = cur.source_app_user_model_id if cur else ids[0]

            next_idx = (ids.index(cur_id) + 1) % len(ids) if cur_id in ids else 0
            self._pinned_source_id = ids[next_idx]
            await self._emit_snapshot()
        except Exception:
            pass

    async def _exec_command(self, cmd: str) -> None:
        try:
            session, _ = await self._get_target_session()
            if session is not None:
                ok = False
                if cmd == "play_pause":
                    ok = await session.try_toggle_play_pause_async()
                elif cmd == "next":
                    ok = await session.try_skip_next_async()
                elif cmd == "prev":
                    ok = await session.try_skip_previous_async()

                if not ok:
                    self._send_fallback_key(cmd)
            else:
                self._send_fallback_key(cmd)
        except Exception:
            self._send_fallback_key(cmd)

        await asyncio.sleep(0.15)
        await self._emit_snapshot()

    async def _read_thumbnail(self, thumb_ref) -> bytes:
        if thumb_ref is None:
            return b""
        try:
            stream = await thumb_ref.open_read_async()
            size = int(stream.size)
            if size <= 0 or size > 5_000_000:
                return b""
            buf = Buffer(size)
            res = await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
            target = res if res is not None else buf
            try:
                return bytes(target)
            except TypeError:
                return bytes(bytearray(target))
        except Exception:
            return b""

    async def _emit_snapshot(self) -> None:
        try:
            session, count = await self._get_target_session()
            if session is None:
                self._last_thumb_key = None
                self._last_thumb_bytes = b""
                self.snapshot_ready.emit(MediaSnapshot(session_count=0))
                return

            source_id = session.source_app_user_model_id or ""
            playback = session.get_playback_info()
            is_playing = playback.playback_status == PlaybackStatus.PLAYING

            props = await session.try_get_media_properties_async()
            title = (props.title or "").strip() if props else ""
            artist = (props.artist or props.album_artist or "").strip() if props else ""

            thumb_key = (source_id, title, artist)
            if thumb_key != self._last_thumb_key:
                self._last_thumb_key = thumb_key
                thumb_ref = props.thumbnail if props else None
                self._last_thumb_bytes = await self._read_thumbnail(thumb_ref)

            snap = MediaSnapshot(
                title=title or "Без названия",
                artist=artist or _pretty_source_name(source_id),
                source_name=_pretty_source_name(source_id),
                source_id=source_id,
                is_playing=is_playing,
                has_session=True,
                session_count=count,
                thumbnail_bytes=self._last_thumb_bytes,
                smtc_available=True,
            )
            self.snapshot_ready.emit(snap)
        except Exception:
            self.snapshot_ready.emit(MediaSnapshot())


class _MediaRootFrame(QFrame):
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

        glow = QRadialGradient(QPointF(w * 0.25, 0.0), max(w, h) * 0.72)
        glow.setColorAt(0.0, QColor(255, 46, 99, 28))
        glow.setColorAt(0.45, QColor(180, 24, 72, 11))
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


class _MediaAccentDot(QWidget):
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


class _MediaCloseButton(QPushButton):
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


class _PlayerCard(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self._active_glow = False

    def set_active_glow(self, active: bool) -> None:
        if self._active_glow != active:
            self._active_glow = active
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 12.0, 12.0)

        painter.save()
        painter.setClipPath(path)

        bg = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        bg.setColorAt(0.0, QColor("#190B12"))
        bg.setColorAt(1.0, QColor("#13090E"))
        painter.fillRect(rect, QBrush(bg))

        glow = QRadialGradient(QPointF(44.0, 44.0), 110.0)
        glow.setColorAt(0.0, QColor(255, 46, 99, 36 if self._active_glow else 14))
        glow.setColorAt(1.0, QColor(255, 46, 99, 0))
        painter.fillRect(rect, QBrush(glow))

        painter.setPen(QPen(QColor(255, 190, 212, 22), 1.0))
        painter.drawLine(QPointF(14.0, 1.0), QPointF(self.width() - 14.0, 1.0))

        painter.restore()

        border_color = QColor("#4A1B2F") if self._active_glow else QColor("#2D121E")
        painter.setPen(QPen(border_color, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.end()


class _StatusDot(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._mode = "idle"
        self.setFixedSize(10, 10)

    def set_mode(self, mode: str) -> None:
        if self._mode != mode:
            self._mode = mode
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        painter.setPen(Qt.PenStyle.NoPen)

        if self._mode == "playing":
            halo = QRadialGradient(center, 5.0)
            halo.setColorAt(0.0, QColor(255, 71, 126, 130))
            halo.setColorAt(1.0, QColor(255, 71, 126, 0))
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(center, 5.0, 5.0)
            painter.setBrush(QColor("#FF477E"))
            painter.drawEllipse(center, 2.5, 2.5)
        elif self._mode == "paused":
            painter.setBrush(QColor("#B86B84"))
            painter.drawEllipse(center, 2.4, 2.4)
        else:
            painter.setBrush(QColor("#5C3242"))
            painter.drawEllipse(center, 2.2, 2.2)
        painter.end()


class _CoverArtWidget(QWidget):
    def __init__(self, size: int = 60) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self._pixmap: QPixmap | None = None
        self._playing = False

    def set_playing(self, playing: bool) -> None:
        if self._playing != playing:
            self._playing = playing
            self.update()

    def set_cover_bytes(self, data: bytes) -> None:
        if not data:
            self._pixmap = None
            self.update()
            return

        raw = QPixmap()
        if raw.loadFromData(data):
            dpr = self.devicePixelRatioF() or 1.0
            px = int(self.width() * dpr)
            scaled = raw.scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = max(0, (scaled.width() - px) // 2)
            y = max(0, (scaled.height() - px) // 2)
            cropped = scaled.copy(x, y, px, px)
            cropped.setDevicePixelRatio(dpr)
            self._pixmap = cropped
        else:
            self._pixmap = None
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 11.0, 11.0)

        painter.save()
        painter.setClipPath(clip)

        if self._pixmap and not self._pixmap.isNull():
            painter.drawPixmap(0, 0, self._pixmap)
        else:
            grad = QLinearGradient(0.0, 0.0, float(self.width()), float(self.height()))
            grad.setColorAt(0.0, QColor("#361223"))
            grad.setColorAt(0.55, QColor("#210B16"))
            grad.setColorAt(1.0, QColor("#15080F"))
            painter.fillRect(rect, grad)

            spot = QRadialGradient(QPointF(self.width() * 0.3, self.height() * 0.25), self.width() * 0.75)
            spot.setColorAt(0.0, QColor(255, 64, 122, 42))
            spot.setColorAt(1.0, QColor(255, 64, 122, 0))
            painter.fillRect(rect, QBrush(spot))

            cx, cy = self.width() / 2.0, self.height() / 2.0
            note_color = QColor("#FF6B97")
            pen = QPen(note_color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(QBrush(note_color))
            painter.drawEllipse(QPointF(cx - 5.6, cy + 6.8), 3.4, 2.6)
            painter.drawEllipse(QPointF(cx + 5.2, cy + 4.8), 3.4, 2.6)
            painter.drawLine(QPointF(cx - 2.4, cy + 6.2), QPointF(cx - 2.4, cy - 7.2))
            painter.drawLine(QPointF(cx + 8.4, cy + 4.2), QPointF(cx + 8.4, cy - 9.2))
            beam = QPen(note_color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(beam)
            painter.drawLine(QPointF(cx - 2.4, cy - 7.2), QPointF(cx + 8.4, cy - 9.2))

        inner_clip = QPainterPath()
        inner_clip.addRoundedRect(rect.adjusted(1.0, 1.0, -1.0, -1.0), 10.0, 10.0)
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(inner_clip)

        painter.restore()

        border_color = QColor("#B82B5A") if self._playing else QColor("#571E35")
        painter.setPen(QPen(border_color, 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        painter.end()


class _MediaControlButton(QPushButton):
    def __init__(self, kind: str, primary: bool = False) -> None:
        super().__init__()
        self._kind = kind
        self._primary = primary
        self._hovered = False

        size = 46 if primary else 34
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_kind(self, kind: str) -> None:
        if self._kind != kind:
            self._kind = kind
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

        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0

        if self._primary:
            rect = QRectF(3.0, 3.0, w - 6.0, h - 6.0)
            halo_alpha = 95 if self._hovered else 48
            halo = QRadialGradient(QPointF(cx, cy), w / 2.0)
            halo.setColorAt(0.62, QColor(255, 46, 99, halo_alpha))
            halo.setColorAt(1.0, QColor(255, 46, 99, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QRectF(0.0, 0.0, w, h))

            grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            if self.isDown():
                grad.setColorAt(0.0, QColor("#B31649"))
                grad.setColorAt(1.0, QColor("#D9235B"))
                border = QColor("#FF6691")
            elif self._hovered:
                grad.setColorAt(0.0, QColor("#FF578B"))
                grad.setColorAt(1.0, QColor("#E5225F"))
                border = QColor("#FF99B8")
            else:
                grad.setColorAt(0.0, QColor("#FF427B"))
                grad.setColorAt(1.0, QColor("#CF1953"))
                border = QColor("#FF78A1")

            painter.setBrush(QBrush(grad))
            painter.setPen(QPen(border, 1.1))
            painter.drawEllipse(rect)

            painter.setPen(QPen(QColor(255, 225, 236, 75), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(rect.adjusted(1.2, 1.2, -1.2, -1.2), 35 * 16, 110 * 16)

            icon_color = QColor("#FFFFFF")
        else:
            rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
            grad = QLinearGradient(0.0, 0.0, 0.0, h)
            if self.isDown():
                grad.setColorAt(0.0, QColor("#451529"))
                grad.setColorAt(1.0, QColor("#2E0E1C"))
                border = QColor("#FF2E63")
                icon_color = QColor("#FFFFFF")
            elif self._hovered:
                grad.setColorAt(0.0, QColor("#301220"))
                grad.setColorAt(1.0, QColor("#210C16"))
                border = QColor("#962D52")
                icon_color = QColor("#FFFFFF")
            else:
                grad.setColorAt(0.0, QColor("#210E17"))
                grad.setColorAt(1.0, QColor("#180A11"))
                border = QColor("#3F1829")
                icon_color = QColor("#EBB8C9")

            painter.setBrush(QBrush(grad))
            painter.setPen(QPen(border, 1.05))
            painter.drawEllipse(rect)

        painter.translate(cx, cy)

        if self._kind == "play":
            tri = QPainterPath()
            tri.moveTo(-3.8, -6.8)
            tri.lineTo(7.4, 0.0)
            tri.lineTo(-3.8, 6.8)
            tri.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(icon_color))
            painter.drawPath(tri)

        elif self._kind == "pause":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(icon_color))
            painter.drawRoundedRect(QRectF(-5.2, -6.5, 3.6, 13.0), 1.4, 1.4)
            painter.drawRoundedRect(QRectF(1.6, -6.5, 3.6, 13.0), 1.4, 1.4)

        elif self._kind == "prev":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(icon_color))
            painter.drawRoundedRect(QRectF(-6.2, -5.0, 2.0, 10.0), 1.0, 1.0)
            tri = QPainterPath()
            tri.moveTo(5.6, -5.0)
            tri.lineTo(-3.0, 0.0)
            tri.lineTo(5.6, 5.0)
            tri.closeSubpath()
            painter.drawPath(tri)

        elif self._kind == "next":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(icon_color))
            painter.drawRoundedRect(QRectF(4.2, -5.0, 2.0, 10.0), 1.0, 1.0)
            tri = QPainterPath()
            tri.moveTo(-5.6, -5.0)
            tri.lineTo(3.0, 0.0)
            tri.lineTo(-5.6, 5.0)
            tri.closeSubpath()
            painter.drawPath(tri)

        elif self._kind.startswith("vol_"):
            speaker = QPainterPath()
            speaker.moveTo(-6.6, -2.4)
            speaker.lineTo(-3.4, -2.4)
            speaker.lineTo(0.8, -5.6)
            speaker.lineTo(0.8, 5.6)
            speaker.lineTo(-3.4, 2.4)
            speaker.lineTo(-6.6, 2.4)
            speaker.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(icon_color))
            painter.drawPath(speaker)

            pen = QPen(icon_color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            if self._kind == "vol_mute":
                painter.setPen(QPen(QColor("#FF5480"), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(3.2, -2.5), QPointF(7.2, 2.5))
                painter.drawLine(QPointF(7.2, -2.5), QPointF(3.2, 2.5))
            elif self._kind == "vol_low":
                painter.drawArc(QRectF(-0.6, -3.3, 5.2, 6.6), -45 * 16, 90 * 16)
            else:
                painter.drawArc(QRectF(-0.6, -3.3, 5.2, 6.6), -45 * 16, 90 * 16)
                painter.drawArc(QRectF(-1.4, -5.5, 8.6, 11.0), -45 * 16, 90 * 16)

        painter.end()


class _VolumeSlider(QSlider):
    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._hovered = False
        self._muted = False
        self.setFixedHeight(24)

    def set_muted_style(self, muted: bool) -> None:
        if self._muted != muted:
            self._muted = muted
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
            if self._muted:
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
        if not self._muted:
            halo_r = 10.5 if active else 8.2
            halo = QRadialGradient(QPointF(knob_x, cy), halo_r)
            halo.setColorAt(0.0, QColor(255, 46, 99, 115 if active else 58))
            halo.setColorAt(1.0, QColor(255, 46, 99, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QPointF(knob_x, cy), halo_r, halo_r)

        knob_r = 6.2 if active else 5.5
        knob_border = QColor("#8F435D") if self._muted else (QColor("#FF6B97") if active else QColor("#FF2E63"))
        knob_fill = QColor("#D9B2BF") if self._muted else QColor("#FFF5F8")
        painter.setPen(QPen(knob_border, 2.0))
        painter.setBrush(knob_fill)
        painter.drawEllipse(QPointF(knob_x, cy), knob_r, knob_r)
        painter.end()


class MediaWindow(QWidget):
    visibility_changed = pyqtSignal(bool)

    SHADOW_MARGIN = 14
    ICON_MORPH_SIZE = 34

    def __init__(self, anchor_provider: Callable[[], QPoint] | None = None) -> None:
        super().__init__()
        self._anchor_provider = anchor_provider
        self._logical_open = False
        self._is_animating = False
        self._slider_dragging = False
        self._current_title = "Нет активного медиа"
        self._current_artist = "Включите Spotify или браузер"

        self._volume = SystemVolumeController()
        self._backend = _MediaBackend()
        self._backend.snapshot_ready.connect(self._on_snapshot_ready)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(374, 298)

        self._morph = _MorphOverlay()

        self._vol_timer = QTimer(self)
        self._vol_timer.setInterval(450)
        self._vol_timer.timeout.connect(self._sync_volume_ui)

        self._build_ui()
        self._apply_styles()
        self._sync_volume_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)

        self._root = _MediaRootFrame(self)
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

        dot = _MediaAccentDot()
        h_layout.addWidget(dot)

        title = QLabel("МЕДИА")
        title.setObjectName("headerTitle")
        h_layout.addWidget(title)

        self._source_btn = QPushButton("Система")
        self._source_btn.setObjectName("sourceBadge")
        self._source_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._source_btn.setToolTip("Нажмите, чтобы переключить источник медиа (Spotify / браузер)")
        self._source_btn.clicked.connect(self._backend.cycle_session)
        h_layout.addWidget(self._source_btn)

        h_layout.addStretch()

        close_btn = _MediaCloseButton()
        close_btn.setObjectName("closeButton")
        close_btn.clicked.connect(self.close_animated)
        h_layout.addWidget(close_btn)

        root_layout.addWidget(header)

        content = QVBoxLayout()
        content.setContentsMargins(14, 13, 14, 14)
        content.setSpacing(10)
        root_layout.addLayout(content, stretch=1)

        self._player_card = _PlayerCard()
        pc_layout = QVBoxLayout(self._player_card)
        pc_layout.setContentsMargins(13, 13, 13, 13)
        pc_layout.setSpacing(10)

        info_row = QHBoxLayout()
        info_row.setSpacing(12)

        self._cover = _CoverArtWidget(60)
        info_row.addWidget(self._cover)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        text_col.setContentsMargins(0, 1, 0, 1)

        self._track_lbl = QLabel(self._current_title)
        self._track_lbl.setObjectName("trackTitle")
        text_col.addWidget(self._track_lbl)

        self._artist_lbl = QLabel(self._current_artist)
        self._artist_lbl.setObjectName("trackArtist")
        text_col.addWidget(self._artist_lbl)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 2, 0, 0)
        status_row.setSpacing(5)

        self._status_dot = _StatusDot()
        status_row.addWidget(self._status_dot)

        self._status_lbl = QLabel("Ожидание")
        self._status_lbl.setObjectName("trackStatus")
        status_row.addWidget(self._status_lbl)
        status_row.addStretch()

        text_col.addLayout(status_row)

        info_row.addLayout(text_col, stretch=1)
        pc_layout.addLayout(info_row)

        card_divider = QFrame()
        card_divider.setObjectName("cardDivider")
        card_divider.setFixedHeight(1)
        pc_layout.addWidget(card_divider)

        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 1, 0, 0)
        controls_row.setSpacing(16)
        controls_row.addStretch()

        self._prev_btn = _MediaControlButton("prev")
        self._prev_btn.setToolTip("Предыдущий трек")
        self._prev_btn.clicked.connect(lambda: self._backend.send_command("prev"))
        controls_row.addWidget(self._prev_btn)

        self._play_btn = _MediaControlButton("play", primary=True)
        self._play_btn.setToolTip("Воспроизвести / Пауза")
        self._play_btn.clicked.connect(lambda: self._backend.send_command("play_pause"))
        controls_row.addWidget(self._play_btn)

        self._next_btn = _MediaControlButton("next")
        self._next_btn.setToolTip("Следующий трек")
        self._next_btn.clicked.connect(lambda: self._backend.send_command("next"))
        controls_row.addWidget(self._next_btn)

        controls_row.addStretch()
        pc_layout.addLayout(controls_row)

        content.addWidget(self._player_card)

        vol_card = QFrame()
        vol_card.setObjectName("volCard")
        vc_layout = QHBoxLayout(vol_card)
        vc_layout.setContentsMargins(12, 10, 12, 10)
        vc_layout.setSpacing(10)

        self._mute_btn = _MediaControlButton("vol_high")
        self._mute_btn.setToolTip("Выключить / включить звук")
        self._mute_btn.clicked.connect(self._on_mute_clicked)
        vc_layout.addWidget(self._mute_btn)

        self._vol_slider = _VolumeSlider()
        self._vol_slider.setObjectName("volSlider")
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(50)
        self._vol_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self._vol_slider.sliderPressed.connect(self._on_slider_pressed)
        self._vol_slider.sliderReleased.connect(self._on_slider_released)
        self._vol_slider.valueChanged.connect(self._on_slider_changed)
        vc_layout.addWidget(self._vol_slider, stretch=1)

        self._vol_lbl = QLabel("50%")
        self._vol_lbl.setObjectName("volValue")
        self._vol_lbl.setFixedWidth(44)
        self._vol_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vc_layout.addWidget(self._vol_lbl)

        content.addWidget(vol_card)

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
            #sourceBadge {
                background-color: #260E1A;
                color: #FF87AC;
                border: 1px solid #4F1B31;
                border-radius: 9px;
                padding: 2px 9px;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 600;
            }
            #sourceBadge:hover {
                background-color: #381426;
                border-color: #E0295B;
                color: #FFFFFF;
            }
            #sourceBadge:pressed {
                background-color: #4D1831;
            }
            #cardDivider {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 transparent, stop:0.2 #4A1A2E, stop:0.8 #4A1A2E, stop:1 transparent
                );
            }
            #volCard {
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #180B12, stop:1 #13090E
                );
                border: 1px solid #2D121E;
                border-radius: 12px;
            }
            #trackTitle {
                color: #FFF4F8;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 700;
            }
            #trackArtist {
                color: #BF889C;
                font-family: "Segoe UI";
                font-size: 11px;
            }
            #trackStatus {
                color: #9E687B;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 600;
            }
            #trackStatus[state="playing"] {
                color: #FF6B97;
            }
            #trackStatus[state="paused"] {
                color: #C7899E;
            }
            #trackStatus[state="idle"] {
                color: #7A4B5C;
            }
            #volValue {
                background-color: #1F0D16;
                color: #FF759F;
                border: 1px solid #3A1626;
                border-radius: 7px;
                padding: 3px 0px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 700;
            }
            #volValue[muted="true"] {
                background-color: #190B12;
                color: #804B5E;
                border-color: #2E131F;
            }
            """
        )

    def _set_status_visual(self, mode: str) -> None:
        self._status_dot.set_mode(mode)
        if self._status_lbl.property("state") != mode:
            self._status_lbl.setProperty("state", mode)
            self._status_lbl.style().unpolish(self._status_lbl)
            self._status_lbl.style().polish(self._status_lbl)

    def _set_vol_muted_visual(self, muted: bool) -> None:
        self._vol_slider.set_muted_style(muted)
        flag = "true" if muted else "false"
        if self._vol_lbl.property("muted") != flag:
            self._vol_lbl.setProperty("muted", flag)
            self._vol_lbl.style().unpolish(self._vol_lbl)
            self._vol_lbl.style().polish(self._vol_lbl)

    def _set_elided(self, label: QLabel, text: str, max_w: int = 216) -> None:
        fm = QFontMetrics(label.font())
        label.setText(fm.elidedText(text, Qt.TextElideMode.ElideRight, max_w))
        label.setToolTip(text)

    def _on_snapshot_ready(self, snap: MediaSnapshot) -> None:
        self._current_title = snap.title
        self._current_artist = snap.artist

        self._set_elided(self._track_lbl, snap.title)
        self._set_elided(self._artist_lbl, snap.artist)

        badge_text = snap.source_name
        if snap.session_count > 1:
            badge_text = f"{snap.source_name} ⇄"
        self._source_btn.setText(badge_text)

        is_actively_playing = False
        if not snap.smtc_available:
            self._status_lbl.setText("Режим медиа-клавиш")
            self._set_status_visual("idle")
            self._play_btn.set_kind("play")
        elif snap.has_session:
            is_actively_playing = snap.is_playing
            self._status_lbl.setText("Воспроизводится" if snap.is_playing else "На паузе")
            self._set_status_visual("playing" if snap.is_playing else "paused")
            self._play_btn.set_kind("pause" if snap.is_playing else "play")
        else:
            self._status_lbl.setText("Нет активного медиа")
            self._set_status_visual("idle")
            self._play_btn.set_kind("play")

        self._player_card.set_active_glow(is_actively_playing)
        self._cover.set_playing(is_actively_playing)
        self._cover.set_cover_bytes(snap.thumbnail_bytes)

    def _update_volume_icon(self, level: int, muted: bool) -> None:
        is_silent = muted or level == 0
        self._set_vol_muted_visual(is_silent)
        if is_silent:
            self._mute_btn.set_kind("vol_mute")
        elif level < 45:
            self._mute_btn.set_kind("vol_low")
        else:
            self._mute_btn.set_kind("vol_high")

    def _sync_volume_ui(self) -> None:
        if self._slider_dragging:
            return
        level, muted = self._volume.get_state()
        self._vol_slider.blockSignals(True)
        self._vol_slider.setValue(level)
        self._vol_slider.blockSignals(False)
        self._vol_lbl.setText("0%" if muted else f"{level}%")
        self._update_volume_icon(level, muted)

    def _on_slider_pressed(self) -> None:
        self._slider_dragging = True

    def _on_slider_released(self) -> None:
        self._slider_dragging = False
        self._volume.set_volume(self._vol_slider.value())
        self._sync_volume_ui()

    def _on_slider_changed(self, value: int) -> None:
        self._vol_lbl.setText(f"{value}%")
        self._update_volume_icon(value, value == 0)
        if self._volume.is_exact or not self._slider_dragging:
            self._volume.set_volume(value)

    def _on_mute_clicked(self) -> None:
        muted = self._volume.toggle_mute()
        level, _ = self._volume.get_state()
        self._vol_lbl.setText("0%" if muted else f"{level}%")
        self._update_volume_icon(level, muted)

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

        self._sync_volume_ui()
        self._vol_timer.start()
        self._backend.set_polling(True)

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

        self._vol_timer.stop()
        self._backend.set_polling(False)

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
        self._vol_timer.stop()
        self._backend.set_polling(False)
        self._backend.shutdown()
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