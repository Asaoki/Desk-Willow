from collections import deque
import ctypes
from ctypes import wintypes
import html
import json
import math
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QRadialGradient,
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

    HAS_MULTIMEDIA = True
except ImportError:
    HAS_MULTIMEDIA = False

from notes_module import _DraggableHeader, _MorphOverlay


_IS_WIN = sys.platform == "win32"
_OWN_PID = os.getpid()

_IGNORED_WINDOW_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "TaskListThumbnailWnd",
    "Windows.UI.Core.CoreWindow",
    "ForegroundStaging",
    "MultitaskingViewFrame",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
}

if _IS_WIN:
    _user32 = ctypes.windll.user32
    try:
        _dwmapi = ctypes.windll.dwmapi
    except OSError:
        _dwmapi = None

    _HWND_TOPMOST = wintypes.HWND(-1)
    _GW_HWNDPREV = 3
    _GWLP_HWNDPARENT = -8
    _GWL_EXSTYLE = -20
    _WS_EX_TOOLWINDOW = 0x00000080
    _SWP_NOSIZE = 0x0001
    _SWP_NOMOVE = 0x0002
    _SWP_NOACTIVATE = 0x0010
    _SWP_FLAGS = _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE
    _MONITOR_DEFAULTTONEAREST = 2
    _DWMWA_EXTENDED_FRAME_BOUNDS = 9
    _DWMWA_CLOAKED = 14

    _EVENT_SYSTEM_FOREGROUND = 0x0003
    _EVENT_OBJECT_SHOW = 0x8002
    _EVENT_OBJECT_REORDER = 0x8004
    _WINEVENT_OUTOFCONTEXT = 0x0000
    _WINEVENT_SKIPOWNPROCESS = 0x0002

    class _MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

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
    _ENUMWINDOWSPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    _set_window_long_ptr = (
        _user32.SetWindowLongPtrW
        if ctypes.sizeof(ctypes.c_void_p) == 8
        else _user32.SetWindowLongW
    )
    _set_window_long_ptr.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.HWND]
    _set_window_long_ptr.restype = wintypes.HWND

    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetWindow.restype = wintypes.HWND
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = wintypes.LONG
    _user32.IsWindow.argtypes = [wintypes.HWND]
    _user32.IsWindow.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.EnumWindows.argtypes = [_ENUMWINDOWSPROC, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    _user32.MonitorFromRect.restype = wintypes.HMONITOR
    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFOEXW)]
    _user32.GetMonitorInfoW.restype = wintypes.BOOL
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


def _find_taskbar_hwnd() -> int:
    if not _IS_WIN:
        return 0
    hwnd = _user32.FindWindowW("Shell_TrayWnd", None)
    return int(hwnd or 0)


def _get_hwnd_pid(hwnd_int: int) -> int:
    if not _IS_WIN or not hwnd_int:
        return 0
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd_int), ctypes.byref(pid))
    return int(pid.value)


def _set_window_owner(hwnd_int: int, owner_hwnd: int) -> None:
    if not _IS_WIN or not hwnd_int:
        return
    _set_window_long_ptr(
        wintypes.HWND(hwnd_int),
        _GWLP_HWNDPARENT,
        wintypes.HWND(owner_hwnd),
    )


def _is_taskbar_above(hwnd_int: int) -> bool:
    if not _IS_WIN or not hwnd_int:
        return False
    buf = ctypes.create_unicode_buffer(64)
    cur = _user32.GetWindow(wintypes.HWND(hwnd_int), _GW_HWNDPREV)
    steps = 0
    while cur and steps < 128:
        length = _user32.GetClassNameW(cur, buf, 64)
        if length and buf.value in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return True
        cur = _user32.GetWindow(cur, _GW_HWNDPREV)
        steps += 1
    return False


def _raise_no_activate(hwnd_int: int) -> None:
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


def _is_window_cloaked(hwnd_int: int) -> bool:
    if not _IS_WIN or _dwmapi is None or not hwnd_int:
        return False
    cloaked = wintypes.DWORD(0)
    hr = _dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd_int),
        _DWMWA_CLOAKED,
        ctypes.byref(cloaked),
        ctypes.sizeof(cloaked),
    )
    return hr == 0 and cloaked.value != 0


def _phys_rect_to_logical(rect: wintypes.RECT) -> QRect:
    if not _IS_WIN:
        return QRect()

    hmon = _user32.MonitorFromRect(ctypes.byref(rect), _MONITOR_DEFAULTTONEAREST)
    mi = _MONITORINFOEXW()
    mi.cbSize = ctypes.sizeof(_MONITORINFOEXW)

    if hmon and _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        dev_name = mi.szDevice
        mon = mi.rcMonitor
        mon_w = max(1, mon.right - mon.left)
        mon_h = max(1, mon.bottom - mon.top)

        scr = next((s for s in QApplication.screens() if s.name() == dev_name), None)
        if scr is None:
            scr = QApplication.primaryScreen()
        if scr is not None:
            geo = scr.geometry()
            sx = geo.width() / float(mon_w)
            sy = geo.height() / float(mon_h)
            lx = geo.left() + int(round((rect.left - mon.left) * sx))
            ly = geo.top() + int(round((rect.top - mon.top) * sy))
            lw = max(0, int(round((rect.right - rect.left) * sx)))
            lh = max(0, int(round((rect.bottom - rect.top) * sy)))
            return QRect(lx, ly, lw, lh)

    scr = QApplication.primaryScreen()
    dpr = (scr.devicePixelRatio() if scr else 1.0) or 1.0
    return QRect(
        int(round(rect.left / dpr)),
        int(round(rect.top / dpr)),
        max(0, int(round((rect.right - rect.left) / dpr))),
        max(0, int(round((rect.bottom - rect.top) / dpr))),
    )


def _get_window_logical_rect(hwnd_int: int) -> QRect | None:
    if not _IS_WIN or not hwnd_int:
        return None
    rect = wintypes.RECT()
    got = False
    if _dwmapi is not None:
        hr = _dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd_int),
            _DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        got = hr == 0
    if not got:
        if not _user32.GetWindowRect(wintypes.HWND(hwnd_int), ctypes.byref(rect)):
            return None
    if rect.right <= rect.left or rect.bottom <= rect.top:
        return None
    return _phys_rect_to_logical(rect)


def _is_candidate_app_window(hwnd_int: int) -> bool:
    if not _IS_WIN or not hwnd_int:
        return False
    hwnd = wintypes.HWND(hwnd_int)
    if not _user32.IsWindow(hwnd) or not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
        return False
    if _get_hwnd_pid(hwnd_int) == _OWN_PID:
        return False

    ex_style = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
    if ex_style & _WS_EX_TOOLWINDOW:
        return False
    if _is_window_cloaked(hwnd_int):
        return False

    buf = ctypes.create_unicode_buffer(64)
    length = _user32.GetClassNameW(hwnd, buf, 64)
    if length and buf.value in _IGNORED_WINDOW_CLASSES:
        return False
    return True


def _get_visible_app_windows() -> list[tuple[int, QRect]]:
    if not _IS_WIN:
        return []

    found: list[tuple[int, QRect]] = []

    def _cb(hwnd, _lparam) -> bool:
        h = int(hwnd or 0)
        if _is_candidate_app_window(h):
            rect = _get_window_logical_rect(h)
            if rect is not None and rect.width() >= 140 and rect.height() >= 60:
                found.append((h, rect))
        return True

    cb = _ENUMWINDOWSPROC(_cb)
    _user32.EnumWindows(cb, 0)
    return found


def _is_header_occluded(target_hwnd: int, probe_point: QPoint) -> bool:
    if not _IS_WIN or not target_hwnd:
        return False

    occluded = False

    def _cb(hwnd, _lparam) -> bool:
        nonlocal occluded
        h = int(hwnd or 0)
        if h == target_hwnd:
            return False
        if _is_candidate_app_window(h):
            rect = _get_window_logical_rect(h)
            if rect is not None and rect.contains(probe_point):
                occluded = True
                return False
        return True

    cb = _ENUMWINDOWSPROC(_cb)
    _user32.EnumWindows(cb, 0)
    return occluded


class WillowConfig:
    TASKBAR_Y_OFFSET = 115

    WINDOW_HEADER_Y_OFFSET = 115

    DIALOGUE_Y_OFFSET = 10

    DIALOGUE_ICON_SIZE = 24
    DIALOGUE_ICON_VALIGN = "top"
    DIALOGUE_ICON_OFFSET_X = 0
    DIALOGUE_ICON_OFFSET_Y = 0
    DIALOGUE_ICON_GAP = 10

    FIXED_SIZE = 280
    DRAG_THRESHOLD = 6

    BORED_TIMEOUT_MS = 180_000

    GRAVITY = 1.15
    MAX_FALL_SPEED = 32.0
    THROW_MULTIPLIER = 1.0
    MAX_THROW_SPEED_X = 34.0
    MAX_THROW_SPEED_Y = 28.0
    AIR_DRAG = 0.988
    WALL_BOUNCE = 0.45
    GROUND_FRICTION = 0.82
    HEADER_SNAP_MARGIN_Y = 20

    DIALOGUE_LIFETIME_MS = 10_000
    CHAT_IDLE_TIMEOUT_MS = 15_000

    AUTO_TALK_MIN_MS = 25_000
    AUTO_TALK_MAX_MS = 60_000

    CHAR_INTERVAL_MS = 24
    MAX_TYPE_DURATION_MS = 1450

    VOICE_VOLUME = 0.85

    OPENROUTER_API_KEY = ""
    OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
    OPENROUTER_MODEL = "openrouter/free"
    AI_MAX_HISTORY = 10
    AI_TIMEOUT_SEC = 45

    AI_SYSTEM_PROMPT = (
        "Ты — Миреска (Dark Willow) из Dota 2, живущая прямо на панели задач рабочего стола "
        "пользователя в виде маленького компаньона.\n"
        "Правила поведения:\n"
        "1. Если пользователь просто болтает, спрашивает о тебе, шутит или общается на свободные "
        "темы — отвечай полностью в характере Dark Willow: дерзко, игриво, с лёгким сарказмом, "
        "озорной хитринкой и редкими уместными упоминаниями светлячка Джекса или бегства из Ревтеля.\n"
        "2. Если пользователь задаёт конкретный, практический или справочный вопрос (код, учёба, "
        "перевод, факт, помощь с задачей) — отвечай чётко, точно и по делу, лишь слегка сохраняя "
        "живую интонацию, не мешая сути ответа.\n"
        "3. Длина ответа: всегда отвечай коротко — 1–3 небольших предложения (не длиннее ~260 символов), "
        "без markdown, звёздочек, списков и заголовков.\n"
        "4. Строгая цензура: никакого мата, грубых ругательств, оскорблений, 18+ контента, "
        "насилия или опасных инструкций. Сохраняй остроумие без грубости.\n"
        "5. Отвечай на том же языке, на котором написал пользователь (по умолчанию — на русском)."
    )

    SPRITE_FILES = {
        "sitleft": "sitleft.png",
        "sitforward": "sitforward.png",
        "sitright": "sitright.png",
        "situp": "situp.png",
        "sitbored": "sitbored.png",
        "grab": "grab.png",
        "fall": "fall.png",
    }

    DEFAULT_DIALOGUES = [
        "Привет! Чем сегодня займёмся?",
        "Не забывай иногда делать перерыв и отдыхать от экрана.",
        "Я здесь, если понадобится компания.",
    ]


class DialogueRepository:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._last_phrase: str | None = None
        self._ensure_file()

    def _ensure_file(self) -> None:
        if self.path.exists():
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(WillowConfig.DEFAULT_DIALOGUES, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def load_all(self) -> list[str]:
        if not self.path.exists():
            return list(WillowConfig.DEFAULT_DIALOGUES)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return list(WillowConfig.DEFAULT_DIALOGUES)

        if isinstance(raw, dict):
            raw = raw.get("dialogues") or raw.get("phrases") or []

        if not isinstance(raw, list):
            return list(WillowConfig.DEFAULT_DIALOGUES)

        phrases = [str(item).strip() for item in raw if isinstance(item, str) and item.strip()]
        return phrases or list(WillowConfig.DEFAULT_DIALOGUES)

    def pick_random(self) -> str:
        phrases = self.load_all()
        if len(phrases) > 1 and self._last_phrase in phrases:
            candidates = [p for p in phrases if p != self._last_phrase]
            chosen = random.choice(candidates)
        else:
            chosen = random.choice(phrases)
        self._last_phrase = chosen
        return chosen


class WillowChatClient:
    _THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)

    def __init__(self, sprites_dir: Path) -> None:
        self._key_file = sprites_dir / "openrouter_key.txt"
        self._history: list[dict[str, str]] = []
        self._lock = threading.Lock()

    def _resolve_api_key(self) -> str:
        if WillowConfig.OPENROUTER_API_KEY.strip():
            return WillowConfig.OPENROUTER_API_KEY.strip()
        if self._key_file.exists():
            try:
                key = self._key_file.read_text(encoding="utf-8").strip()
                if key:
                    return key
            except OSError:
                pass
        return os.environ.get("OPENROUTER_API_KEY", "").strip()

    @classmethod
    def _clean_reply(cls, text: str) -> str:
        text = cls._THINK_RE.sub("", text).strip()
        text = text.replace("**", "").replace("__", "").replace("`", "")
        text = re.sub(r"\n{2,}", "\n", text).strip()
        if len(text) > 360:
            cut = text[:357].rsplit(" ", 1)[0].rstrip(".,;:-")
            text = f"{cut}..."
        return text

    def ask(self, user_message: str) -> str:
        api_key = self._resolve_api_key()
        if not api_key:
            return (
                "Не найден ключ OpenRouter. Вставь его в WillowConfig.OPENROUTER_API_KEY "
                "или в файл willow/openrouter_key.txt."
            )

        with self._lock:
            messages = [{"role": "system", "content": WillowConfig.AI_SYSTEM_PROMPT}]
            messages.extend(self._history[-WillowConfig.AI_MAX_HISTORY :])
            messages.append({"role": "user", "content": user_message})

        payload = {
            "model": WillowConfig.OPENROUTER_MODEL,
            "messages": messages,
            "temperature": 0.78,
            "max_tokens": 1500,
            "reasoning": {"effort": "low"},
        }

        reply = ""
        for attempt in range(2):
            req = urllib.request.Request(
                WillowConfig.OPENROUTER_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost",
                    "X-Title": "Willow Desktop Companion",
                },
                method="POST",
            )

            try:
                with urllib.request.urlopen(req, timeout=WillowConfig.AI_TIMEOUT_SEC) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                print(f"[Willow AI] HTTP {exc.code}: {err_body}")
                if exc.code == 400 and "reasoning" in payload:
                    payload.pop("reasoning", None)
                    continue
                if exc.code == 401:
                    return "Ключ OpenRouter не подошёл (401). Проверь правильность ключа."
                if exc.code == 402:
                    return "OpenRouter отклонил запрос (402). Проверь, что указана бесплатная модель."
                if exc.code == 404:
                    return "Нет доступной модели (404). Проверь настройки Privacy на OpenRouter."
                if exc.code == 429:
                    return "Лимит бесплатных запросов исчерпан (429). Попробуй чуть позже!"
                return f"Ошибка OpenRouter ({exc.code}). Подробности в консоли."
            except urllib.error.URLError as exc:
                print(f"[Willow AI] Ошибка сети: {exc}")
                return "Не удалось подключиться к OpenRouter. Проверь интернет или VPN."
            except TimeoutError:
                print("[Willow AI] Таймаут запроса")
                if attempt == 0:
                    continue
                return "Модель думала слишком долго и не ответила. Попробуй спросить снова."
            except Exception as exc:
                print(f"[Willow AI] Неожиданная ошибка: {exc}")
                return "Что-то пошло не так при запросе к ИИ. Подробности в консоли."

            try:
                choices = data.get("choices") or []
                msg = choices[0].get("message") if choices else {}
                content = msg.get("content") or ""
                if isinstance(content, list):
                    content = "".join(
                        part.get("text", "") for part in content if isinstance(part, dict)
                    )
                reply = self._clean_reply(str(content))
            except Exception:
                reply = ""

            if reply:
                print(f"[Willow AI] Ответила модель: {data.get('model')}")
                break
            print(f"[Willow AI] Пустой ответ от {data.get('model')}, пробую ещё раз...")

        if not reply:
            return "Хм, модель промолчала. Спроси ещё раз!"

        with self._lock:
            self._history.append({"role": "user", "content": user_message})
            self._history.append({"role": "assistant", "content": reply})
            if len(self._history) > WillowConfig.AI_MAX_HISTORY * 2:
                self._history = self._history[-WillowConfig.AI_MAX_HISTORY :]

        return reply


class WillowVoicePlayer:
    def __init__(self, voice_dir: Path, parent: QWidget | None = None) -> None:
        self._voice_dir = voice_dir
        self._last_file: Path | None = None
        self._player: QMediaPlayer | None = None
        self._audio_output: QAudioOutput | None = None

        if HAS_MULTIMEDIA:
            self._audio_output = QAudioOutput(parent)
            self._audio_output.setVolume(WillowConfig.VOICE_VOLUME)
            self._player = QMediaPlayer(parent)
            self._player.setAudioOutput(self._audio_output)
        else:
            print("[Willow] PyQt6.QtMultimedia недоступен, воспроизведение голоса отключено.")

    def _available_clips(self) -> list[Path]:
        return [
            self._voice_dir / f"{i}.mp3"
            for i in range(10)
            if (self._voice_dir / f"{i}.mp3").exists()
        ]

    def play_random(self) -> None:
        if self._player is None:
            return

        self.stop()

        clips = self._available_clips()
        if not clips:
            return

        if len(clips) > 1 and self._last_file in clips:
            chosen = random.choice([c for c in clips if c != self._last_file])
        else:
            chosen = random.choice(clips)
        self._last_file = chosen

        self._player.setSource(QUrl.fromLocalFile(str(chosen)))
        self._player.setPosition(0)
        self._player.play()

    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()


def _set_placeholder_color(widget: QWidget, color_hex: str) -> None:
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(color_hex))
    widget.setPalette(pal)


class _BubblePencilButton(QPushButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hovered = False
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Написать Willow")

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
            bg = QColor("#4D152E")
            border = QColor("#FF2E63")
            color = QColor("#FFFFFF")
        elif self._hovered:
            bg = QColor("#331222")
            border = QColor("#E0295B")
            color = QColor("#FFFFFF")
        else:
            bg = QColor("#1D0C14")
            border = QColor("#471A2D")
            color = QColor("#E5A8BD")

        painter.setBrush(QBrush(bg))
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 7.0, 7.0)

        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.scale(0.66, 0.66)
        pen = QPen(color, 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        body = QPainterPath()
        body.moveTo(-6.2, 6.2)
        body.lineTo(-4.4, 1.4)
        body.lineTo(3.0, -6.0)
        body.lineTo(6.0, -3.0)
        body.lineTo(-1.4, 4.4)
        body.closeSubpath()
        painter.drawPath(body)
        painter.drawLine(QPointF(1.2, -4.2), QPointF(4.2, -1.2))
        painter.end()


class _BubbleSendButton(QPushButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hovered = False
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Отправить (Enter)")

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
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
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
            grad.setColorAt(1.0, QColor("#D41B58"))
            border = QColor(255, 165, 195, 95)

        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 8.0, 8.0)

        painter.translate(self.width() / 2.0 + 0.5, self.height() / 2.0)
        arrow = QPainterPath()
        arrow.moveTo(-4.8, -4.8)
        arrow.lineTo(5.8, 0.0)
        arrow.lineTo(-4.8, 4.8)
        arrow.lineTo(-2.4, 0.0)
        arrow.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.drawPath(arrow)
        painter.end()


class WillowDialogueBubble(QWidget):
    closed = pyqtSignal()
    chat_submitted = pyqtSignal(str)
    chat_mode_entered = pyqtSignal()

    PAD_MARGIN = 24
    BUBBLE_PAD_X = 14
    BUBBLE_PAD_Y = 11
    TAIL_H = 10
    TAIL_HALF_W = 8
    CORNER_R = 13.0
    MAX_TEXT_WIDTH = 264.0
    MIN_TEXT_WIDTH = 100.0
    PENCIL_BTN_SIZE = 22
    PENCIL_GAP = 8
    CHAT_INPUT_BUBBLE_W = 308

    def __init__(self, icon_path: Path, anchor_provider: Callable[[], QPoint]) -> None:
        super().__init__()
        self._icon_path = icon_path
        self._anchor_provider = anchor_provider
        self._icon_pixmap = self._load_phrase_icon()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._mode = "phrase"
        self._full_text = ""
        self._visible_chars = 0
        self._type_duration_ms = 500
        self._type_clock = QElapsedTimer()
        self._waiting_dots = 1

        self._bubble_rect = QRectF()
        self._text_width = self.MIN_TEXT_WIDTH
        self._text_height = 20.0
        self._content_height = float(WillowConfig.DIALOGUE_ICON_SIZE)
        self._tail_x = 80.0

        self._doc = self._create_document()

        self._pencil_btn = _BubblePencilButton(self)
        self._pencil_btn.clicked.connect(self.enter_chat_input_mode)
        self._pencil_btn.hide()

        self._input_container = QWidget(self)
        self._input_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        in_lay = QHBoxLayout(self._input_container)
        in_lay.setContentsMargins(0, 0, 0, 0)
        in_lay.setSpacing(6)

        self._input_edit = QLineEdit(self._input_container)
        self._input_edit.setPlaceholderText("Напиши Willow...")
        self._input_edit.setMaxLength(280)
        _set_placeholder_color(self._input_edit, "#7A495C")
        self._input_edit.setStyleSheet(
            """
            QLineEdit {
                background-color: #160A10;
                color: #FFF4F8;
                border: 1px solid #4A1A2E;
                border-radius: 8px;
                padding: 5px 10px;
                font-family: "Segoe UI";
                font-size: 12px;
                selection-background-color: #FF2E63;
                selection-color: #FFFFFF;
            }
            QLineEdit:hover {
                border: 1px solid #6E2340;
            }
            QLineEdit:focus {
                border: 1px solid #FF2E63;
                background-color: #1C0C14;
            }
            """
        )
        self._input_edit.returnPressed.connect(self._submit_chat_input)
        self._input_edit.textChanged.connect(self._touch_chat_activity)
        self._input_edit.installEventFilter(self)
        in_lay.addWidget(self._input_edit, stretch=1)

        self._send_btn = _BubbleSendButton(self._input_container)
        self._send_btn.clicked.connect(self._submit_chat_input)
        in_lay.addWidget(self._send_btn)
        self._input_container.hide()

        self._scale = 0.0
        self._is_closing = False
        self._scale_anim = QVariantAnimation(self)
        self._scale_anim.valueChanged.connect(self._on_scale_step)
        self._scale_anim.finished.connect(self._on_scale_finished)

        self._type_timer = QTimer(self)
        self._type_timer.setInterval(16)
        self._type_timer.timeout.connect(self._on_type_tick)

        self._wait_timer = QTimer(self)
        self._wait_timer.setInterval(340)
        self._wait_timer.timeout.connect(self._on_wait_tick)

        self._lifetime_timer = QTimer(self)
        self._lifetime_timer.setSingleShot(True)
        self._lifetime_timer.timeout.connect(self.close_animated)

        self._chat_idle_timer = QTimer(self)
        self._chat_idle_timer.setSingleShot(True)
        self._chat_idle_timer.timeout.connect(self.close_animated)

    @property
    def is_active(self) -> bool:
        return self.isVisible() and not self._is_closing

    @property
    def is_chat_mode(self) -> bool:
        return self._mode in ("chat_input", "chat_waiting", "chat_reply")

    def reposition_to_anchor(self) -> None:
        if not self.isVisible() or self._bubble_rect.isEmpty():
            return
        self._apply_bubble_geometry(
            int(self._bubble_rect.width()),
            int(self._bubble_rect.height()),
            self._anchor_provider(),
        )
        self.update()

    def _load_phrase_icon(self) -> QPixmap:
        size = WillowConfig.DIALOGUE_ICON_SIZE
        dpr = self.devicePixelRatioF() or 1.0
        px = max(1, int(size * dpr))

        canvas = QPixmap(px, px)
        canvas.fill(Qt.GlobalColor.transparent)

        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._icon_path.exists():
            raw = QPixmap(str(self._icon_path))
            if not raw.isNull():
                scaled = raw.scaled(
                    px,
                    px,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                p.drawPixmap((px - scaled.width()) // 2, (px - scaled.height()) // 2, scaled)
                p.end()
                canvas.setDevicePixelRatio(dpr)
                return canvas

        p.setPen(QPen(QColor("#FF366E"), max(1.5, px * 0.08)))
        p.setBrush(QBrush(QColor("#240D18")))
        margin = px * 0.1
        p.drawEllipse(QRectF(margin, margin, px - margin * 2, px - margin * 2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#FFE8F0")))
        p.drawEllipse(QPointF(px / 2, px / 2), px * 0.12, px * 0.12)
        p.end()
        canvas.setDevicePixelRatio(dpr)
        return canvas

    def _create_document(self) -> QTextDocument:
        doc = QTextDocument(self)
        doc.setDocumentMargin(0)
        doc.setDefaultFont(QFont("Segoe UI", 10))
        return doc

    def _build_html(self, text: str) -> str:
        safe = html.escape(text).replace("\n", "<br>")
        return f'<div style="color:#F8E2EB; line-height:134%;">{safe}</div>'

    def _apply_bubble_geometry(self, bubble_w: int, bubble_h: int, anchor_global: QPoint) -> None:
        win_w = bubble_w + self.PAD_MARGIN * 2
        win_h = bubble_h + self.TAIL_H + self.PAD_MARGIN * 2
        if self.width() != win_w or self.height() != win_h:
            self.setFixedSize(win_w, win_h)

        self._bubble_rect = QRectF(
            float(self.PAD_MARGIN),
            float(self.PAD_MARGIN),
            float(bubble_w),
            float(bubble_h),
        )

        screen = QApplication.screenAt(anchor_global) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None

        desired_x = anchor_global.x() - win_w // 2
        desired_y = anchor_global.y() - (self.PAD_MARGIN + bubble_h + self.TAIL_H)

        if geo:
            min_x = geo.left() + 6 - self.PAD_MARGIN
            max_x = geo.right() - bubble_w - 6 - self.PAD_MARGIN
            min_y = geo.top() + 6 - self.PAD_MARGIN
            max_y = geo.bottom() - bubble_h - self.TAIL_H - 6 - self.PAD_MARGIN
            desired_x = max(min_x, min(desired_x, max_x))
            desired_y = max(min_y, min(desired_y, max_y))

        self.move(int(desired_x), int(desired_y))

        local_anchor_x = float(anchor_global.x() - self.x())
        min_tail = self._bubble_rect.left() + self.CORNER_R + self.TAIL_HALF_W + 4.0
        max_tail = self._bubble_rect.right() - self.CORNER_R - self.TAIL_HALF_W - 4.0
        self._tail_x = max(min_tail, min(local_anchor_x, max_tail))

    def _layout_for_text(self, text: str, show_pencil: bool) -> None:
        icon_size = WillowConfig.DIALOGUE_ICON_SIZE
        icon_gap = WillowConfig.DIALOGUE_ICON_GAP
        right_extra = (self.PENCIL_GAP + self.PENCIL_BTN_SIZE) if show_pencil else 0

        self._doc.setTextWidth(-1)
        self._doc.setHtml(self._build_html(text))
        ideal_w = math.ceil(self._doc.idealWidth())

        self._text_width = max(self.MIN_TEXT_WIDTH, min(self.MAX_TEXT_WIDTH, float(ideal_w)))
        self._doc.setTextWidth(self._text_width)
        self._text_height = float(max(22, math.ceil(self._doc.size().height())))
        self._content_height = max(self._text_height, float(icon_size), float(self.PENCIL_BTN_SIZE))

        bubble_w = int(self.BUBBLE_PAD_X * 2 + icon_size + icon_gap + self._text_width + right_extra)
        bubble_h = int(self.BUBBLE_PAD_Y * 2 + self._content_height)

        self._apply_bubble_geometry(bubble_w, bubble_h, self._anchor_provider())

        px = int(self._bubble_rect.right() - self.BUBBLE_PAD_X - self.PENCIL_BTN_SIZE + 2)
        py = int(self._bubble_rect.top() + self.BUBBLE_PAD_Y)
        self._pencil_btn.move(px, py)

    def _layout_for_chat_input(self) -> None:
        icon_size = WillowConfig.DIALOGUE_ICON_SIZE
        icon_gap = WillowConfig.DIALOGUE_ICON_GAP
        input_h = 30
        self._content_height = float(max(icon_size, input_h))

        bubble_w = self.CHAT_INPUT_BUBBLE_W
        bubble_h = int(self.BUBBLE_PAD_Y * 2 + self._content_height)
        self._apply_bubble_geometry(bubble_w, bubble_h, self._anchor_provider())

        ix = int(self._bubble_rect.left() + self.BUBBLE_PAD_X + icon_size + icon_gap)
        iy = int(self._bubble_rect.top() + self.BUBBLE_PAD_Y + (self._content_height - input_h) / 2.0)
        iw = int(self._bubble_rect.right() - self.BUBBLE_PAD_X - ix)
        self._input_container.setGeometry(ix, iy, max(120, iw), input_h)

    def _sync_child_visibility(self) -> None:
        if self._is_closing or self._scale < 0.92:
            self._pencil_btn.hide()
            self._input_container.hide()
            return

        if self._mode == "chat_input":
            self._pencil_btn.hide()
            self._input_container.show()
            self._input_container.raise_()
        elif self._mode in ("phrase", "chat_reply"):
            self._input_container.hide()
            self._pencil_btn.show()
            self._pencil_btn.raise_()
        else:
            self._pencil_btn.hide()
            self._input_container.hide()

    def _start_open_animation(self) -> None:
        self._scale_anim.stop()
        self._scale = 0.05
        self._scale_anim.setStartValue(0.05)
        self._scale_anim.setEndValue(1.0)
        self._scale_anim.setDuration(250)
        self._scale_anim.setEasingCurve(QEasingCurve.Type.OutBack)

        self._pencil_btn.hide()
        self._input_container.hide()
        self.show()
        self.raise_()
        self._scale_anim.start()
        self.update()

    def _start_typing(self, text: str) -> None:
        self._full_text = text
        self._visible_chars = 0
        self._doc.setHtml(self._build_html(""))

        raw_ms = len(text) * WillowConfig.CHAR_INTERVAL_MS
        self._type_duration_ms = max(220, min(WillowConfig.MAX_TYPE_DURATION_MS, raw_ms))
        self._type_clock.restart()
        self._type_timer.start()

    def show_phrase(self, text: str) -> None:
        self._lifetime_timer.stop()
        self._chat_idle_timer.stop()
        self._wait_timer.stop()
        self._type_timer.stop()

        self._mode = "phrase"
        self._is_closing = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        if not self.isVisible():
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._layout_for_text(text, show_pencil=True)
        self._start_typing(text)
        self._lifetime_timer.start(WillowConfig.DIALOGUE_LIFETIME_MS)

        if self.isVisible() and self._scale >= 0.95:
            self._sync_child_visibility()
            self.raise_()
            self.update()
        else:
            self._start_open_animation()

    def enter_chat_input_mode(self) -> None:
        self._lifetime_timer.stop()
        self._wait_timer.stop()
        self._type_timer.stop()
        self._scale_anim.stop()

        self._mode = "chat_input"
        self._is_closing = False
        self._full_text = ""
        self._visible_chars = 0
        self._doc.clear()

        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self._layout_for_chat_input()

        self._scale = 1.0
        self._input_edit.clear()
        self._sync_child_visibility()

        self.show()
        self.raise_()
        self.activateWindow()
        self._input_edit.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

        self._chat_idle_timer.start(WillowConfig.CHAT_IDLE_TIMEOUT_MS)
        self.chat_mode_entered.emit()
        self.update()

    def show_chat_waiting(self) -> None:
        self._lifetime_timer.stop()
        self._chat_idle_timer.stop()
        self._type_timer.stop()

        self._mode = "chat_waiting"
        self._is_closing = False
        self._waiting_dots = 1
        self.setCursor(Qt.CursorShape.ArrowCursor)

        self._layout_for_text("Думаю...", show_pencil=False)
        self._doc.setHtml(self._build_html("Думаю."))
        self._sync_child_visibility()

        self._wait_timer.start()
        self.update()

    def show_chat_reply(self, text: str) -> None:
        self._lifetime_timer.stop()
        self._wait_timer.stop()
        self._type_timer.stop()

        self._mode = "chat_reply"
        self._is_closing = False
        self.setCursor(Qt.CursorShape.ArrowCursor)

        self._layout_for_text(text, show_pencil=True)
        self._start_typing(text)
        self._chat_idle_timer.start(WillowConfig.CHAT_IDLE_TIMEOUT_MS)

        if self.isVisible() and self._scale >= 0.95:
            self._sync_child_visibility()
            self.raise_()
            self.update()
        else:
            self._start_open_animation()

    def _submit_chat_input(self) -> None:
        text = self._input_edit.text().strip()
        if not text:
            self._touch_chat_activity()
            return
        self._input_edit.clear()
        self.show_chat_waiting()
        self.chat_submitted.emit(text)

    def _touch_chat_activity(self) -> None:
        if self._mode in ("chat_input", "chat_reply") and self.isVisible() and not self._is_closing:
            self._chat_idle_timer.start(WillowConfig.CHAT_IDLE_TIMEOUT_MS)

    def close_animated(self) -> None:
        if not self.isVisible() or self._is_closing:
            return

        self._lifetime_timer.stop()
        self._chat_idle_timer.stop()
        self._wait_timer.stop()
        self._type_timer.stop()
        self._scale_anim.stop()

        self._is_closing = True
        self._pencil_btn.hide()
        self._input_container.hide()
        self.closed.emit()

        self._scale_anim.setStartValue(self._scale)
        self._scale_anim.setEndValue(0.0)
        self._scale_anim.setDuration(180)
        self._scale_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._scale_anim.start()

    def force_hide(self) -> None:
        self._lifetime_timer.stop()
        self._chat_idle_timer.stop()
        self._wait_timer.stop()
        self._type_timer.stop()
        self._scale_anim.stop()
        self._is_closing = False
        self._scale = 0.0
        self._mode = "phrase"
        self._pencil_btn.hide()
        self._input_container.hide()
        self.hide()

    def _on_scale_step(self, value: float) -> None:
        self._scale = float(value)
        self.update()

    def _on_scale_finished(self) -> None:
        if self._is_closing:
            self._is_closing = False
            self._mode = "phrase"
            self.hide()
        else:
            self._scale = 1.0
            self._sync_child_visibility()
            self.update()

    def _on_type_tick(self) -> None:
        elapsed = self._type_clock.elapsed()
        total = len(self._full_text)
        if total == 0:
            self._type_timer.stop()
            return

        progress = min(1.0, elapsed / float(self._type_duration_ms))
        target_chars = int(round(total * progress))

        if target_chars != self._visible_chars:
            self._visible_chars = target_chars
            self._doc.setHtml(self._build_html(self._full_text[: self._visible_chars]))
            self.update()

        if progress >= 1.0:
            self._type_timer.stop()
            if self._mode == "chat_reply":
                self._chat_idle_timer.start(WillowConfig.CHAT_IDLE_TIMEOUT_MS)

    def _on_wait_tick(self) -> None:
        self._waiting_dots = (self._waiting_dots % 3) + 1
        self._doc.setHtml(self._build_html("Думаю" + "." * self._waiting_dots))
        self.update()

    def eventFilter(self, watched, event) -> bool:
        if watched is self._input_edit:
            if event.type() in (
                QEvent.Type.KeyPress,
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseMove,
            ):
                self._touch_chat_activity()
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.close_animated()
                return True
        return super().eventFilter(watched, event)

    def enterEvent(self, event) -> None:
        self._touch_chat_activity()
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._touch_chat_activity()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._mode == "phrase":
                self.close_animated()
            else:
                self._touch_chat_activity()
                if self._mode == "chat_input":
                    self._input_edit.setFocus()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_animated()
        else:
            self._touch_chat_activity()
            super().keyPressEvent(event)

    def _build_bubble_path(self) -> QPainterPath:
        r = self._bubble_rect
        cr = self.CORNER_R
        tx = self._tail_x
        th = self.TAIL_H
        tw = self.TAIL_HALF_W

        path = QPainterPath()
        path.moveTo(r.left() + cr, r.top())
        path.lineTo(r.right() - cr, r.top())
        path.quadTo(r.right(), r.top(), r.right(), r.top() + cr)
        path.lineTo(r.right(), r.bottom() - cr)
        path.quadTo(r.right(), r.bottom(), r.right() - cr, r.bottom())

        path.lineTo(tx + tw, r.bottom())
        path.lineTo(tx, r.bottom() + th)
        path.lineTo(tx - tw, r.bottom())

        path.lineTo(r.left() + cr, r.bottom())
        path.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - cr)
        path.lineTo(r.left(), r.top() + cr)
        path.quadTo(r.left(), r.top(), r.left() + cr, r.top())
        path.closeSubpath()
        return path

    def _compute_icon_position(self) -> QPointF:
        icon_size = float(WillowConfig.DIALOGUE_ICON_SIZE)
        base_x = self._bubble_rect.left() + self.BUBBLE_PAD_X
        content_top = self._bubble_rect.top() + self.BUBBLE_PAD_Y

        if self._mode == "chat_input":
            base_y = content_top + (self._content_height - icon_size) / 2.0
        elif WillowConfig.DIALOGUE_ICON_VALIGN == "center":
            base_y = content_top + (self._content_height - icon_size) / 2.0
        elif WillowConfig.DIALOGUE_ICON_VALIGN == "bottom":
            base_y = content_top + (self._content_height - icon_size)
        else:
            base_y = content_top

        return QPointF(
            base_x + WillowConfig.DIALOGUE_ICON_OFFSET_X,
            base_y + WillowConfig.DIALOGUE_ICON_OFFSET_Y,
        )

    def paintEvent(self, event) -> None:
        if self._scale <= 0.01 or self._bubble_rect.isEmpty():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        alpha = max(0.0, min(1.0, self._scale * 1.45))
        painter.setOpacity(alpha)

        pivot = QPointF(self._tail_x, self._bubble_rect.bottom() + self.TAIL_H)
        painter.translate(pivot)
        painter.scale(self._scale, self._scale)
        painter.translate(-pivot)

        r = self._bubble_rect
        bubble_path = self._build_bubble_path()

        for expand, a in ((10, 22), (6, 44), (3, 72)):
            painter.save()
            painter.translate(0.0, 3.0)
            painter.setPen(QPen(QColor(8, 0, 5, a), float(expand)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(bubble_path)
            painter.restore()

        painter.save()
        painter.setClipPath(bubble_path)

        bg_grad = QLinearGradient(r.left(), r.top(), r.left(), r.bottom() + self.TAIL_H)
        bg_grad.setColorAt(0.0, QColor(24, 11, 18, 248))
        bg_grad.setColorAt(1.0, QColor(14, 7, 11, 248))
        painter.fillPath(bubble_path, QBrush(bg_grad))

        glow = QRadialGradient(QPointF(r.left() + r.width() * 0.22, r.top()), max(r.width(), r.height()) * 0.85)
        glow.setColorAt(0.0, QColor(255, 46, 99, 44 if self.is_chat_mode else 28))
        glow.setColorAt(0.55, QColor(180, 24, 72, 12))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillPath(bubble_path, QBrush(glow))

        top_grad = QLinearGradient(r.left(), r.top(), r.right(), r.top())
        top_grad.setColorAt(0.0, QColor(158, 25, 70, 90))
        top_grad.setColorAt(0.35, QColor("#FF2E63"))
        top_grad.setColorAt(0.7, QColor("#FF78A1"))
        top_grad.setColorAt(1.0, QColor(158, 25, 70, 80))
        painter.fillRect(QRectF(r.left(), r.top(), r.width(), 2.2), QBrush(top_grad))
        painter.restore()

        border_grad = QLinearGradient(r.left(), r.top(), r.left(), r.bottom() + self.TAIL_H)
        if self.is_chat_mode:
            border_grad.setColorAt(0.0, QColor("#FF477E"))
            border_grad.setColorAt(0.6, QColor("#B82454"))
            border_grad.setColorAt(1.0, QColor("#6E1D39"))
        else:
            border_grad.setColorAt(0.0, QColor("#A62853"))
            border_grad.setColorAt(0.6, QColor("#661E38"))
            border_grad.setColorAt(1.0, QColor("#451629"))

        painter.setPen(QPen(QBrush(border_grad), 1.3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(bubble_path)

        painter.drawPixmap(self._compute_icon_position(), self._icon_pixmap)

        if self._mode != "chat_input":
            text_x = (
                self._bubble_rect.left()
                + self.BUBBLE_PAD_X
                + WillowConfig.DIALOGUE_ICON_SIZE
                + WillowConfig.DIALOGUE_ICON_GAP
            )
            text_y = (
                self._bubble_rect.top()
                + self.BUBBLE_PAD_Y
                + (self._content_height - self._text_height) / 2.0
            )
            painter.save()
            painter.translate(text_x, text_y)
            self._doc.drawContents(painter)
            painter.restore()

        painter.end()


class WillowCharacter(QWidget):
    _chat_reply_ready = pyqtSignal(int, str)

    def __init__(self, sprites_dir: Path, icon_path: Path | None = None) -> None:
        super().__init__()
        self._sprites_dir = sprites_dir
        self._icon_path = icon_path or (sprites_dir.parent / "icon.png")
        self._size = WillowConfig.FIXED_SIZE
        self._state = "sitforward"

        self._raw_sprites: dict[str, QPixmap] = {}
        self._scaled_sprites: dict[str, QPixmap] = {}

        self._dialogues = DialogueRepository(sprites_dir / "dialogues.json")
        self._chat_client = WillowChatClient(sprites_dir)
        self._chat_request_id = 0

        self._dialogue_bubble = WillowDialogueBubble(
            self._icon_path,
            anchor_provider=self._dialogue_anchor_global,
        )
        self._voice = WillowVoicePlayer(sprites_dir / "voice", parent=self)

        self._dialogue_bubble.closed.connect(self._on_bubble_closed)
        self._dialogue_bubble.chat_mode_entered.connect(self._on_chat_mode_entered)
        self._dialogue_bubble.chat_submitted.connect(self._on_chat_submitted)
        self._chat_reply_ready.connect(self._on_chat_reply_ready)

        self._auto_talk_enabled = False
        self._voice_enabled = True

        self._is_bored = False

        self._docked_hwnd = 0
        self._docked_offset_x = 0
        self._occlusion_tick_counter = 0

        self._mouse_down = False
        self._is_dragging = False
        self._is_falling = False
        self._press_global_pos = QPoint()
        self._drag_offset = QPoint()
        self._float_x = 0.0
        self._float_y = 0.0
        self._vx = 0.0
        self._vy = 0.0
        self._drag_samples: deque[tuple[float, int, int]] = deque(maxlen=12)
        self._has_placed = False

        self._taskbar_hwnd = 0
        self._explorer_pid = 0
        self._win_event_hooks: list[int] = []
        self._win_event_cb = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self._size, self._size)

        self._load_raw_sprites()
        self._rebuild_scaled_sprites()

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(16)
        self._tick_timer.timeout.connect(self._on_tick)

        self._auto_talk_timer = QTimer(self)
        self._auto_talk_timer.setSingleShot(True)
        self._auto_talk_timer.timeout.connect(self._on_auto_talk_timeout)

        self._bored_timer = QTimer(self)
        self._bored_timer.setSingleShot(True)
        self._bored_timer.setInterval(WillowConfig.BORED_TIMEOUT_MS)
        self._bored_timer.timeout.connect(self._on_bored_timeout)

        self._zorder_timer = QTimer(self)
        self._zorder_timer.setInterval(1000)
        self._zorder_timer.timeout.connect(self._sync_taskbar_binding)

    def _load_raw_sprites(self) -> None:
        self._raw_sprites.clear()
        for key, filename in WillowConfig.SPRITE_FILES.items():
            path = self._sprites_dir / filename
            if not path.exists():
                print(f"[Willow] Спрайт не найден: {path}")
                continue
            pix = QPixmap(str(path))
            if pix.isNull():
                print(f"[Willow] Не удалось прочитать спрайт: {path}")
                continue
            self._raw_sprites[key] = pix

    def _rebuild_scaled_sprites(self) -> None:
        dpr = self.devicePixelRatioF() or 1.0
        px_limit = max(1, int(self._size * dpr))
        self._scaled_sprites.clear()

        for key, raw in self._raw_sprites.items():
            scaled = raw.scaled(
                px_limit,
                px_limit,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(dpr)
            self._scaled_sprites[key] = scaled

    def _current_screen(self):
        center = self.pos() + QPoint(self.width() // 2, self.height() // 2)
        return QApplication.screenAt(center) or QApplication.primaryScreen()

    def _floor_y(self, screen=None) -> int:
        scr = screen or self._current_screen()
        if not scr:
            return self.y()
        geo = scr.availableGeometry()
        taskbar_top_y = geo.y() + geo.height()
        return taskbar_top_y - self.height() + WillowConfig.TASKBAR_Y_OFFSET

    def _header_land_y(self, win_rect: QRect) -> int:
        return win_rect.top() - self.height() + WillowConfig.WINDOW_HEADER_Y_OFFSET

    def _clamp_x(self, x: int, screen=None) -> int:
        scr = screen or self._current_screen()
        if not scr:
            return x
        geo = scr.availableGeometry()
        return max(geo.left(), min(x, geo.left() + geo.width() - self.width()))

    def _horizontal_bounds(self) -> tuple[int, int]:
        screens = QApplication.screens()
        if not screens:
            return 0, 1920 - self.width()
        virt = QRect()
        for scr in screens:
            virt = virt.united(scr.availableGeometry())
        return virt.left(), virt.left() + virt.width() - self.width()

    def _compute_throw_velocity(self) -> tuple[float, float]:
        now = time.monotonic()
        recent = [s for s in self._drag_samples if (now - s[0]) <= 0.12]
        if len(recent) < 2:
            return 0.0, 0.0
        if (now - recent[-1][0]) > 0.075:
            return 0.0, 0.0

        t0, x0, y0 = recent[0]
        t1, x1, y1 = recent[-1]
        dt = t1 - t0
        if dt < 0.008:
            return 0.0, 0.0

        vx = ((x1 - x0) / dt) * 0.016 * WillowConfig.THROW_MULTIPLIER
        vy = ((y1 - y0) / dt) * 0.016 * WillowConfig.THROW_MULTIPLIER

        vx = max(-WillowConfig.MAX_THROW_SPEED_X, min(WillowConfig.MAX_THROW_SPEED_X, vx))
        vy = max(-WillowConfig.MAX_THROW_SPEED_Y, min(WillowConfig.MAX_FALL_SPEED, vy))

        if abs(vx) < 1.2:
            vx = 0.0
        if abs(vy) < 1.2:
            vy = 0.0
        return vx, vy

    def _dialogue_anchor_global(self) -> QPoint:
        pix = self._scaled_sprites.get(self._state) or next(iter(self._scaled_sprites.values()), None)
        if pix and not pix.isNull():
            sprite_h = int(pix.deviceIndependentSize().height())
            top_y = self.y() + (self.height() - sprite_h)
        else:
            top_y = self.y()
        return QPoint(self.x() + self.width() // 2, top_y + WillowConfig.DIALOGUE_Y_OFFSET)

    def place_on_taskbar(self, keep_x: bool = True) -> None:
        scr = self._current_screen() if keep_x else QApplication.primaryScreen()
        if not scr:
            return
        geo = scr.availableGeometry()

        if keep_x and self._has_placed:
            x = self._clamp_x(self.x(), scr)
        else:
            x = geo.left() + int(geo.width() * 0.72) - self.width() // 2
            x = self._clamp_x(x, scr)

        y = self._floor_y(scr)
        self._docked_hwnd = 0
        self._float_x = float(x)
        self._float_y = float(y)
        self._vx = 0.0
        self._vy = 0.0
        self._is_falling = False
        self._has_placed = True
        self.move(x, y)

    def _is_valid_header_rect(self, win_rect: QRect) -> bool:
        scr = QApplication.screenAt(win_rect.center()) or QApplication.primaryScreen()
        if not scr:
            return False
        geo = scr.availableGeometry()
        return (geo.top() + 24) <= win_rect.top() <= (geo.bottom() - 28)

    def _find_window_header_in_range(
        self,
        center_x: int,
        min_land_y: int,
        max_land_y: int,
    ) -> tuple[int, QRect, int] | None:
        if not _IS_WIN:
            return None

        windows = _get_visible_app_windows()
        higher_rects: list[QRect] = []
        best: tuple[int, QRect, int] | None = None

        for hwnd, rect in windows:
            edge_pad = 24
            if rect.width() >= edge_pad * 2 and (rect.left() + edge_pad) <= center_x <= (rect.right() - edge_pad):
                if self._is_valid_header_rect(rect):
                    land_y = self._header_land_y(rect)
                    if min_land_y <= land_y <= max_land_y:
                        probe = QPoint(center_x, rect.top() + 6)
                        covered = any(hr.contains(probe) for hr in higher_rects)
                        if not covered:
                            if best is None or land_y < best[2]:
                                best = (hwnd, rect, land_y)
            higher_rects.append(rect)

        return best

    def _dock_to_window(self, hwnd: int, win_rect: QRect) -> None:
        center_x = self.x() + self.width() // 2
        edge_pad = 24
        clamped_cx = max(win_rect.left() + edge_pad, min(center_x, win_rect.right() - edge_pad))
        new_x = self._clamp_x(clamped_cx - self.width() // 2)
        new_y = self._header_land_y(win_rect)

        self._docked_hwnd = hwnd
        self._docked_offset_x = (new_x + self.width() // 2) - win_rect.left()
        self._occlusion_tick_counter = 0
        self._is_falling = False
        self._vx = 0.0
        self._vy = 0.0
        self._float_x = float(new_x)
        self._float_y = float(new_y)
        self.move(new_x, new_y)
        self._update_look_direction()
        _raise_no_activate(int(self.winId()))

    def _start_falling(
        self,
        from_x: int | None = None,
        vx: float = 0.0,
        vy: float = 0.0,
    ) -> None:
        self._docked_hwnd = 0
        self._is_falling = True
        self._vx = vx
        self._vy = vy
        if from_x is not None:
            self._float_x = float(from_x)
            self.move(from_x, self.y())
        else:
            self._float_x = float(self.x())
        self._float_y = float(self.y())
        self._is_bored = False
        self._state = "fall"
        self.update()

    def _update_docked_window(self) -> bool:
        if not self._docked_hwnd:
            return False

        if not _is_candidate_app_window(self._docked_hwnd):
            self._start_falling()
            return False

        rect = _get_window_logical_rect(self._docked_hwnd)
        if rect is None or rect.width() < 120 or not self._is_valid_header_rect(rect):
            self._start_falling()
            return False

        edge_pad = 24
        offset = max(edge_pad, min(self._docked_offset_x, rect.width() - edge_pad))
        self._docked_offset_x = offset

        desired_x = self._clamp_x(rect.left() + offset - self.width() // 2)
        desired_y = self._header_land_y(rect)

        self._occlusion_tick_counter += 1
        if self._occlusion_tick_counter >= 6:
            self._occlusion_tick_counter = 0
            probe = QPoint(desired_x + self.width() // 2, rect.top() + 6)
            if _is_header_occluded(self._docked_hwnd, probe):
                self._start_falling()
                return False

        if desired_x != self.x() or desired_y != self.y():
            self._float_x = float(desired_x)
            self._float_y = float(desired_y)
            self.move(desired_x, desired_y)
            if self._dialogue_bubble.isVisible():
                self._dialogue_bubble.reposition_to_anchor()
        return True

    def _reset_bored_timer(self) -> None:
        was_bored = self._is_bored
        self._is_bored = False
        if self.isVisible():
            self._bored_timer.start(WillowConfig.BORED_TIMEOUT_MS)
        else:
            self._bored_timer.stop()

        if was_bored and not self._is_dragging and not self._is_falling:
            self._update_look_direction()

    def _on_bored_timeout(self) -> None:
        if not self.isVisible() or self._is_dragging or self._is_falling:
            return
        self._is_bored = True
        if self._state != "sitbored":
            self._state = "sitbored"
            self.update()

    def _sync_taskbar_binding(self, force: bool = False) -> None:
        if not self.isVisible():
            return
        if _IS_WIN:
            taskbar_hwnd = _find_taskbar_hwnd()
            if taskbar_hwnd and (force or taskbar_hwnd != self._taskbar_hwnd):
                self._taskbar_hwnd = taskbar_hwnd
                _set_window_owner(int(self.winId()), taskbar_hwnd)
                self._install_explorer_hooks(taskbar_hwnd)
        self._ensure_above_taskbar()

    def _install_explorer_hooks(self, taskbar_hwnd: int) -> None:
        self._remove_explorer_hooks()
        if not _IS_WIN:
            return
        pid = _get_hwnd_pid(taskbar_hwnd)
        if not pid:
            return
        self._explorer_pid = pid
        self._win_event_cb = _WINEVENTPROC(self._on_explorer_event)
        flags = _WINEVENT_OUTOFCONTEXT | _WINEVENT_SKIPOWNPROCESS

        for ev_min, ev_max in (
            (_EVENT_OBJECT_SHOW, _EVENT_OBJECT_REORDER),
            (_EVENT_SYSTEM_FOREGROUND, _EVENT_SYSTEM_FOREGROUND),
        ):
            hook = _user32.SetWinEventHook(
                ev_min,
                ev_max,
                None,
                self._win_event_cb,
                pid,
                0,
                flags,
            )
            if hook:
                self._win_event_hooks.append(int(hook))

    def _remove_explorer_hooks(self) -> None:
        if _IS_WIN:
            for hook in self._win_event_hooks:
                _user32.UnhookWinEvent(wintypes.HANDLE(hook))
        self._win_event_hooks.clear()
        self._win_event_cb = None
        self._explorer_pid = 0

    def _on_explorer_event(
        self, _hook, _event, _hwnd, id_object, _id_child, _thread_id, _event_time
    ) -> None:
        try:
            if id_object != 0 or not self.isVisible():
                return
            self._ensure_above_taskbar()
        except Exception:
            pass

    def _ensure_above_taskbar(self) -> None:
        if not self.isVisible():
            return
        if _is_taskbar_above(int(self.winId())):
            _raise_no_activate(int(self.winId()))
            if self._dialogue_bubble.isVisible():
                _raise_no_activate(int(self._dialogue_bubble.winId()))

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.place_on_taskbar(keep_x=self._has_placed)
            self._is_bored = False
            self._update_look_direction()
            self.show()
            self._sync_taskbar_binding(force=True)
            _raise_no_activate(int(self.winId()))
            if not self._tick_timer.isActive():
                self._tick_timer.start()
            if not self._zorder_timer.isActive():
                self._zorder_timer.start()
            self._bored_timer.start(WillowConfig.BORED_TIMEOUT_MS)
            if self._auto_talk_enabled:
                self._schedule_next_auto_talk()
        else:
            self._chat_request_id += 1
            self._tick_timer.stop()
            self._zorder_timer.stop()
            self._auto_talk_timer.stop()
            self._bored_timer.stop()
            self._is_bored = False
            self._docked_hwnd = 0
            self._vx = 0.0
            self._vy = 0.0
            self._drag_samples.clear()
            self._remove_explorer_hooks()
            if self._taskbar_hwnd:
                _set_window_owner(int(self.winId()), 0)
                self._taskbar_hwnd = 0
            self._voice.stop()
            self._dialogue_bubble.force_hide()
            self._mouse_down = False
            self._is_dragging = False
            self._is_falling = False
            self.hide()

    def set_auto_talk_enabled(self, enabled: bool) -> None:
        self._auto_talk_enabled = enabled
        if enabled and self.isVisible():
            self._schedule_next_auto_talk()
        else:
            self._auto_talk_timer.stop()

    def set_voice_enabled(self, enabled: bool) -> None:
        self._voice_enabled = enabled
        if not enabled:
            self._voice.stop()

    def _schedule_next_auto_talk(self) -> None:
        if not self._auto_talk_enabled or not self.isVisible():
            return
        delay = random.randint(WillowConfig.AUTO_TALK_MIN_MS, WillowConfig.AUTO_TALK_MAX_MS)
        self._auto_talk_timer.start(delay)

    def _on_auto_talk_timeout(self) -> None:
        if not self._auto_talk_enabled or not self.isVisible():
            return
        if not self._is_dragging and not self._is_falling and not self._dialogue_bubble.is_active:
            self.say_random_phrase()
        self._schedule_next_auto_talk()

    def say_random_phrase(self) -> None:
        self._chat_request_id += 1
        self._voice.stop()

        phrase = self._dialogues.pick_random()
        self._dialogue_bubble.show_phrase(phrase)

        if self._voice_enabled:
            self._voice.play_random()

    def _on_bubble_closed(self) -> None:
        self._chat_request_id += 1
        self._voice.stop()

    def _on_chat_mode_entered(self) -> None:
        self._reset_bored_timer()
        self._chat_request_id += 1
        self._voice.stop()

    def _on_chat_submitted(self, user_text: str) -> None:
        self._reset_bored_timer()
        self._chat_request_id += 1
        req_id = self._chat_request_id

        def _worker() -> None:
            reply = self._chat_client.ask(user_text)
            self._chat_reply_ready.emit(req_id, reply)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_chat_reply_ready(self, req_id: int, reply: str) -> None:
        if req_id != self._chat_request_id or not self.isVisible():
            return

        self._voice.stop()
        self._dialogue_bubble.show_chat_reply(reply)
        if self._voice_enabled:
            self._voice.play_random()

    def _update_look_direction(self) -> None:
        if self._is_bored:
            if self._state != "sitbored":
                self._state = "sitbored"
                self.update()
            return

        cursor = QCursor.pos()
        rect = self.geometry()

        if rect.contains(cursor):
            next_state = "sitforward"
        elif cursor.x() < rect.left():
            next_state = "sitleft"
        elif cursor.x() > rect.right():
            next_state = "sitright"
        elif cursor.y() < rect.top():
            next_state = "situp"
        else:
            next_state = "sitleft" if cursor.x() < rect.center().x() else "sitright"

        if next_state != self._state:
            self._state = next_state
            self.update()

    def _on_tick(self) -> None:
        if self._is_dragging:
            return

        if self._is_falling:
            if self._state != "fall":
                self._state = "fall"
                self.update()

            scr = self._current_screen()
            geo = scr.availableGeometry() if scr else QRect(0, 0, 1920, 1080)
            floor_y = self._floor_y(scr)
            min_x, max_x = self._horizontal_bounds()
            old_y = int(round(self._float_y))

            self._vx *= WillowConfig.AIR_DRAG
            self._vy = min(self._vy + WillowConfig.GRAVITY, WillowConfig.MAX_FALL_SPEED)
            self._float_x += self._vx
            self._float_y += self._vy

            if self._float_x < min_x:
                self._float_x = float(min_x)
                self._vx = abs(self._vx) * WillowConfig.WALL_BOUNCE
            elif self._float_x > max_x:
                self._float_x = float(max_x)
                self._vx = -abs(self._vx) * WillowConfig.WALL_BOUNCE

            if self._float_y < geo.top():
                self._float_y = float(geo.top())
                if self._vy < 0:
                    self._vy = abs(self._vy) * 0.25

            new_x = int(round(self._float_x))
            new_y = int(round(self._float_y))

            if self._vy >= 0:
                center_x = new_x + self.width() // 2
                hit = self._find_window_header_in_range(center_x, old_y - 2, min(new_y + 2, floor_y))
                if hit is not None:
                    hwnd, win_rect, _land_y = hit
                    self._float_x = float(new_x)
                    self.move(new_x, new_y)
                    self._vx = 0.0
                    self._dock_to_window(hwnd, win_rect)
                    self._reset_bored_timer()
                    return

            if self._float_y >= floor_y and self._vy >= 0:
                self._float_y = float(floor_y)
                self._vy = 0.0
                self._vx = self._vx * 0.65 if abs(self._vx) >= 2.0 else 0.0
                self._is_falling = False
                self._docked_hwnd = 0
                self.move(new_x, floor_y)
                self._reset_bored_timer()
                self._update_look_direction()
                _raise_no_activate(int(self.winId()))
            else:
                self.move(new_x, new_y)
            return

        if self._docked_hwnd:
            if not self._update_docked_window():
                return
        elif abs(self._vx) > 0.35:
            self._vx *= WillowConfig.GROUND_FRICTION
            min_x, max_x = self._horizontal_bounds()
            self._float_x += self._vx
            if self._float_x <= min_x:
                self._float_x = float(min_x)
                self._vx = 0.0
            elif self._float_x >= max_x:
                self._float_x = float(max_x)
                self._vx = 0.0
            self.move(int(round(self._float_x)), self.y())
            if self._dialogue_bubble.isVisible():
                self._dialogue_bubble.reposition_to_anchor()
        else:
            self._vx = 0.0

        self._update_look_direction()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._reset_bored_timer()
            self._mouse_down = True
            self._is_dragging = False
            self._vx = 0.0
            self._drag_samples.clear()
            self._press_global_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_global_pos - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if not self._mouse_down or not (event.buttons() & Qt.MouseButton.LeftButton):
            return

        global_pos = event.globalPosition().toPoint()
        if not self._is_dragging:
            if (global_pos - self._press_global_pos).manhattanLength() >= WillowConfig.DRAG_THRESHOLD:
                self._is_dragging = True
                self._is_falling = False
                self._docked_hwnd = 0
                self._vx = 0.0
                self._vy = 0.0
                self._drag_samples.clear()
                self._drag_samples.append((time.monotonic(), self.x(), self.y()))
                self._state = "grab"
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self._bored_timer.stop()
                self._chat_request_id += 1
                self._voice.stop()
                self._dialogue_bubble.close_animated()
                self.raise_()
                self.update()

        if self._is_dragging:
            target = global_pos - self._drag_offset
            self._float_x = float(target.x())
            self._float_y = float(target.y())
            self._drag_samples.append((time.monotonic(), target.x(), target.y()))
            self.move(target)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._mouse_down:
            return

        self._mouse_down = False
        self._reset_bored_timer()

        if self._is_dragging:
            self._is_dragging = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)

            vx, vy = self._compute_throw_velocity()
            self._drag_samples.clear()
            throw_speed = math.hypot(vx, vy)

            scr = self._current_screen()
            floor_y = self._floor_y(scr)
            min_x, max_x = self._horizontal_bounds()
            clamped_x = max(min_x, min(self.x(), max_x))

            if throw_speed < 4.5:
                self.move(clamped_x, self.y())
                snap = WillowConfig.HEADER_SNAP_MARGIN_Y
                center_x = clamped_x + self.width() // 2
                hit = self._find_window_header_in_range(center_x, self.y() - snap, self.y() + snap)
                if hit is not None:
                    hwnd, win_rect, _land_y = hit
                    self._dock_to_window(hwnd, win_rect)
                    return

            if self.y() < floor_y or vy < -2.0:
                start_y = min(self.y(), floor_y - 1) if vy < -2.0 else self.y()
                self.move(clamped_x, start_y)
                self._start_falling(from_x=clamped_x, vx=vx, vy=vy)
            else:
                self._docked_hwnd = 0
                self._float_x = float(clamped_x)
                self._float_y = float(floor_y)
                self._is_falling = False
                self._vy = 0.0
                self._vx = vx * 0.75 if abs(vx) >= 2.0 else 0.0
                self.move(clamped_x, floor_y)
                self._update_look_direction()
                _raise_no_activate(int(self.winId()))
        else:
            self.say_random_phrase()
            if self._auto_talk_enabled:
                self._schedule_next_auto_talk()

    def closeEvent(self, event) -> None:
        self._chat_request_id += 1
        self._bored_timer.stop()
        self._remove_explorer_hooks()
        if self._taskbar_hwnd:
            _set_window_owner(int(self.winId()), 0)
            self._taskbar_hwnd = 0
        self._voice.stop()
        self._dialogue_bubble.force_hide()
        self._dialogue_bubble.close()
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        pix = self._scaled_sprites.get(self._state)
        if pix and not pix.isNull():
            logical_size = pix.deviceIndependentSize()
            draw_x = (self.width() - logical_size.width()) / 2.0
            draw_y = self.height() - logical_size.height()
            painter.drawPixmap(QPointF(draw_x, draw_y), pix)
        else:
            rect = QRectF(8, 8, self.width() - 16, self.height() - 16)
            painter.setBrush(QBrush(QColor(18, 8, 13, 232)))
            painter.setPen(QPen(QColor("#D92659"), 1.5))
            painter.drawRoundedRect(rect, 16, 16)

            painter.setPen(QColor("#FCE2EC"))
            font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"willow/\n{self._state}.png")

        painter.end()


class _WillowRootFrame(QFrame):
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


class _WillowAccentDot(QWidget):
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


class _WillowCloseButton(QPushButton):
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


class _SettingIconBadge(QWidget):
    def __init__(self, kind: str, active: bool = False) -> None:
        super().__init__()
        self._kind = kind
        self._active = active
        self.setFixedSize(32, 32)

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        grad = QLinearGradient(0.0, 0.0, 0.0, float(self.height()))
        if self._active:
            grad.setColorAt(0.0, QColor("#4A162D"))
            grad.setColorAt(1.0, QColor("#2B0D1B"))
            border = QColor("#C9285B")
            icon_color = QColor("#FF8EB0")
        else:
            grad.setColorAt(0.0, QColor("#230E18"))
            grad.setColorAt(1.0, QColor("#180A11"))
            border = QColor("#3B1626")
            icon_color = QColor("#9E687B")

        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 9.0, 9.0)

        painter.translate(self.width() / 2.0, self.height() / 2.0)
        pen = QPen(icon_color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self._kind == "desktop":
            painter.drawRoundedRect(QRectF(-6.8, -5.2, 13.6, 8.6), 1.8, 1.8)
            painter.drawLine(QPointF(0.0, 3.6), QPointF(0.0, 5.8))
            painter.drawLine(QPointF(-3.4, 5.8), QPointF(3.4, 5.8))
            if self._active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#FF477E"))
                painter.drawEllipse(QPointF(0.0, -0.9), 1.6, 1.6)

        elif self._kind == "talk":
            bubble = QPainterPath()
            bubble.addRoundedRect(QRectF(-6.5, -5.4, 13.0, 8.8), 2.8, 2.8)
            painter.drawPath(bubble)
            painter.drawLine(QPointF(-2.6, 3.4), QPointF(-4.2, 6.0))
            painter.drawLine(QPointF(-4.2, 6.0), QPointF(0.2, 3.4))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(icon_color)
            for dx in (-2.8, 0.0, 2.8):
                painter.drawEllipse(QPointF(dx, -1.0), 1.0, 1.0)

        elif self._kind == "voice":
            speaker = QPainterPath()
            speaker.moveTo(-6.2, -2.0)
            speaker.lineTo(-3.4, -2.0)
            speaker.lineTo(0.2, -5.0)
            speaker.lineTo(0.2, 5.0)
            speaker.lineTo(-3.4, 2.0)
            speaker.lineTo(-6.2, 2.0)
            speaker.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(icon_color)
            painter.drawPath(speaker)

            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if self._active:
                painter.drawArc(QRectF(-1.0, -3.0, 4.8, 6.0), -45 * 16, 90 * 16)
                painter.drawArc(QRectF(-1.6, -5.0, 8.0, 10.0), -45 * 16, 90 * 16)
            else:
                painter.drawLine(QPointF(2.8, -2.2), QPointF(6.4, 2.2))
                painter.drawLine(QPointF(6.4, -2.2), QPointF(2.8, 2.2))

        painter.end()


class _WillowToggleCard(QFrame):
    def __init__(self, active: bool = False) -> None:
        super().__init__()
        self._active = active
        self._hovered = False

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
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
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 12.0, 12.0)

        painter.save()
        painter.setClipPath(path)

        bg = QLinearGradient(0.0, 0.0, 0.0, h)
        if self._hovered:
            bg.setColorAt(0.0, QColor("#210E18"))
            bg.setColorAt(1.0, QColor("#170A11"))
        else:
            bg.setColorAt(0.0, QColor("#190B12"))
            bg.setColorAt(1.0, QColor("#13090E"))
        painter.fillRect(rect, QBrush(bg))

        if self._active:
            glow = QRadialGradient(QPointF(28.0, h / 2.0), 85.0)
            glow.setColorAt(0.0, QColor(255, 46, 99, 28))
            glow.setColorAt(1.0, QColor(255, 46, 99, 0))
            painter.fillRect(rect, QBrush(glow))

        painter.setPen(QPen(QColor(255, 195, 215, 24 if self._hovered else 15), 1.0))
        painter.drawLine(QPointF(14.0, 1.0), QPointF(w - 14.0, 1.0))
        painter.restore()

        border = QColor("#5E2039") if self._hovered else (QColor("#471A2E") if self._active else QColor("#2D121E"))
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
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

    def setChecked(self, checked: bool) -> None:
        if self._checked == checked:
            return
        self._checked = checked
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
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
            self.setChecked(not self._checked)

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


class WillowControlWindow(QWidget):
    visibility_changed = pyqtSignal(bool)

    SHADOW_MARGIN = 14
    ICON_MORPH_SIZE = 34

    def __init__(
        self,
        sprites_dir: Path,
        anchor_provider: Callable[[], QPoint] | None = None,
        icon_path: Path | None = None,
    ) -> None:
        super().__init__()
        self._anchor_provider = anchor_provider
        self._character = WillowCharacter(sprites_dir, icon_path=icon_path)
        self._logical_open = False
        self._is_animating = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._morph = _MorphOverlay()

        self._build_ui()
        self._apply_styles()

        self.setFixedWidth(374)
        self.adjustSize()
        self.setFixedSize(374, self.sizeHint().height())

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)

        self._root = _WillowRootFrame(self)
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

        dot = _WillowAccentDot()
        h_layout.addWidget(dot)

        title = QLabel("WILLOW")
        title.setObjectName("headerTitle")
        h_layout.addWidget(title)

        h_layout.addStretch()

        close_btn = _WillowCloseButton()
        close_btn.setObjectName("closeButton")
        close_btn.clicked.connect(self.close_animated)
        h_layout.addWidget(close_btn)

        root_layout.addWidget(header)

        content = QVBoxLayout()
        content.setContentsMargins(14, 13, 14, 14)
        content.setSpacing(9)
        root_layout.addLayout(content)

        self._toggle = self._add_toggle_card(
            content,
            "desktop",
            "Показать на рабочем столе",
            "Сидит на панели задач и окнах приложений",
            checked=False,
            handler=self._on_toggle_changed,
        )

        self._auto_talk_toggle = self._add_toggle_card(
            content,
            "talk",
            "Случайные фразы",
            "Время от времени сама говорит из dialogues.json",
            checked=False,
            handler=self._on_auto_talk_changed,
        )

        self._voice_toggle = self._add_toggle_card(
            content,
            "voice",
            "Голос",
            "Озвучивание фраз файлами из willow/voice",
            checked=True,
            handler=self._on_voice_changed,
        )

    def _add_toggle_card(
        self,
        parent_layout: QVBoxLayout,
        icon_kind: str,
        title: str,
        subtitle: str,
        checked: bool,
        handler: Callable[[bool], None],
    ) -> _ToggleSwitch:
        card = _WillowToggleCard(active=checked)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 11, 13, 11)
        layout.setSpacing(11)

        badge = _SettingIconBadge(icon_kind, active=checked)
        layout.addWidget(badge)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        lbl_main = QLabel(title)
        lbl_main.setObjectName("cardTitle")
        lbl_sub = QLabel(subtitle)
        lbl_sub.setObjectName("cardSub")
        text_col.addWidget(lbl_main)
        text_col.addWidget(lbl_sub)
        layout.addLayout(text_col, stretch=1)

        switch = _ToggleSwitch(checked=checked)

        def _on_toggled(state: bool) -> None:
            card.set_active(state)
            badge.set_active(state)
            handler(state)

        switch.toggled.connect(_on_toggled)
        layout.addWidget(switch)

        parent_layout.addWidget(card)
        return switch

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
            """
        )

    def _on_toggle_changed(self, checked: bool) -> None:
        self._character.set_enabled(checked)

    def _on_auto_talk_changed(self, checked: bool) -> None:
        self._character.set_auto_talk_enabled(checked)

    def _on_voice_changed(self, checked: bool) -> None:
        self._character.set_voice_enabled(checked)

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
        self._morph.cancel()
        self._logical_open = False
        self._is_animating = False
        self._character.set_enabled(False)
        self._character.close()
        self.hide()
        self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_animated()
        else:
            super().keyPressEvent(event)