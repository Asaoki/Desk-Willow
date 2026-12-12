import asyncio
import ctypes
from ctypes import wintypes
import math
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDesktopServices,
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
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_module import _DraggableHeader, _MorphOverlay

try:
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    HAS_WINRT_OCR = True
except ImportError:
    HAS_WINRT_OCR = False

try:
    import pytesseract

    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False

try:
    from PIL import Image as PILImage

    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import cv2
    import numpy as np

    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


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


def _draw_save_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(7.0, 2.4), QPointF(7.0, 8.6))
    p.drawLine(QPointF(4.4, 6.3), QPointF(7.0, 8.9))
    p.drawLine(QPointF(9.6, 6.3), QPointF(7.0, 8.9))
    tray = QPainterPath()
    tray.moveTo(2.4, 9.2)
    tray.lineTo(2.4, 10.7)
    tray.quadTo(2.4, 11.6, 3.3, 11.6)
    tray.lineTo(10.7, 11.6)
    tray.quadTo(11.6, 11.6, 11.6, 10.7)
    tray.lineTo(11.6, 9.2)
    p.drawPath(tray)


def _draw_open_external_icon(p: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    box = QPainterPath()
    box.moveTo(6.4, 3.0)
    box.lineTo(3.4, 3.0)
    box.quadTo(2.4, 3.0, 2.4, 4.0)
    box.lineTo(2.4, 10.6)
    box.quadTo(2.4, 11.6, 3.4, 11.6)
    box.lineTo(10.0, 11.6)
    box.quadTo(11.0, 11.6, 11.0, 10.6)
    box.lineTo(11.0, 7.6)
    p.drawPath(box)
    p.drawLine(QPointF(6.5, 7.5), QPointF(11.5, 2.5))
    p.drawLine(QPointF(8.3, 2.5), QPointF(11.5, 2.5))
    p.drawLine(QPointF(11.5, 2.5), QPointF(11.5, 5.7))


def _draw_stop_icon(p: QPainter, color: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(3.2, 3.2, 7.6, 7.6), 1.8, 1.8)


def _set_placeholder_color(widget: QWidget, color_hex: str) -> None:
    pal = widget.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(color_hex))
    widget.setPalette(pal)


def _capture_virtual_screens() -> tuple[QRect, list[tuple[QRect, QPixmap, QImage]]]:
    """Снимает все подключённые мониторы с сохранением HiDPI-плотности пикселей."""
    screens = QApplication.screens()
    if not screens:
        return QRect(), []

    virtual_rect = QRect()
    captured: list[tuple[QRect, QPixmap, QImage]] = []
    for scr in screens:
        geo = scr.geometry()
        virtual_rect = virtual_rect.united(geo)
        pix = scr.grabWindow(0)
        captured.append((geo, pix, pix.toImage()))
    return virtual_rect, captured


def _crop_from_captured(
    global_rect: QRect,
    captured: list[tuple[QRect, QPixmap, QImage]],
) -> QPixmap:
    for geo, pix, _img in captured:
        if geo.contains(global_rect):
            dpr = pix.devicePixelRatio() or 1.0
            rx = int(round((global_rect.x() - geo.x()) * dpr))
            ry = int(round((global_rect.y() - geo.y()) * dpr))
            rw = max(1, int(round(global_rect.width() * dpr)))
            rh = max(1, int(round(global_rect.height() * dpr)))
            cropped = pix.copy(rx, ry, rw, rh)
            cropped.setDevicePixelRatio(dpr)
            return cropped

    out = QPixmap(global_rect.size())
    out.fill(Qt.GlobalColor.black)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for geo, pix, _img in captured:
        inter = geo.intersected(global_rect)
        if not inter.isEmpty():
            dpr = pix.devicePixelRatio() or 1.0
            src = QRectF(
                (inter.x() - geo.x()) * dpr,
                (inter.y() - geo.y()) * dpr,
                inter.width() * dpr,
                inter.height() * dpr,
            )
            dst = QRectF(inter.translated(-global_rect.topLeft()))
            p.drawPixmap(dst, pix, src)
    p.end()
    return out


def _qimage_to_png_bytes(image: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def _qimage_to_pil(image: QImage):
    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    ptr = rgb.constBits()
    ptr.setsize(rgb.sizeInBytes())
    return PILImage.frombytes(
        "RGB",
        (rgb.width(), rgb.height()),
        bytes(ptr),
        "raw",
        "RGB",
        rgb.bytesPerLine(),
        1,
    )


def _qimage_to_bgr_array(image: QImage):
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = rgba.constBits()
    ptr.setsize(rgba.sizeInBytes())
    w, h = rgba.width(), rgba.height()
    stride_px = rgba.bytesPerLine() // 4
    arr = np.frombuffer(bytes(ptr), dtype=np.uint8).reshape((h, stride_px, 4))[:, :w, :3]
    return arr[:, :, ::-1].copy()


RECORD_QUALITY_PRESETS: dict[str, dict[str, int]] = {
    "low": {
        "mp4_fps": 20,
        "mp4_crf": 27,
        "mp4_max_w": 1280,
        "mp4_cv_quality": 75,
        "gif_fps": 10,
        "gif_max_w": 720,
        "gif_colors": 128,
    },
    "medium": {
        "mp4_fps": 30,
        "mp4_crf": 20,
        "mp4_max_w": 1920,
        "mp4_cv_quality": 90,
        "gif_fps": 15,
        "gif_max_w": 1080,
        "gif_colors": 192,
    },
    "high": {
        "mp4_fps": 30,
        "mp4_crf": 15,
        "mp4_max_w": 0,      
        "mp4_cv_quality": 100,
        "gif_fps": 20,
        "gif_max_w": 1440,
        "gif_colors": 256,
    },
}

_IS_WIN = sys.platform == "win32"
if _IS_WIN:
    _user32 = ctypes.windll.user32
    _gdi32 = ctypes.windll.gdi32
    _CURSOR_SHOWING = 0x00000001
    _DI_NORMAL = 0x0003
    _BI_RGB = 0

    class _POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class _CURSORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("hCursor", wintypes.HANDLE),
            ("ptScreenPos", _POINT),
        ]

    class _ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HBITMAP),
            ("hbmColor", wintypes.HBITMAP),
        ]

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", _BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 3),
        ]

    _user32.GetCursorInfo.argtypes = [ctypes.POINTER(_CURSORINFO)]
    _user32.GetCursorInfo.restype = wintypes.BOOL
    _user32.GetIconInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ICONINFO)]
    _user32.GetIconInfo.restype = wintypes.BOOL
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.ReleaseDC.restype = ctypes.c_int
    _user32.DrawIconEx.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
        wintypes.HBRUSH,
        wintypes.UINT,
    ]
    _user32.DrawIconEx.restype = wintypes.BOOL
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _gdi32.DeleteDC.restype = wintypes.BOOL
    _gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC,
        ctypes.POINTER(_BITMAPINFO),
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.HANDLE,
        wintypes.DWORD,
    ]
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteObject.restype = wintypes.BOOL


def _find_ffmpeg_exe() -> str | None:
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


def _qimage_to_rgb24_bytes(image: QImage, target_w: int, target_h: int) -> bytes:
    """Конвертирует QImage в плотный буфер RGB24 без выравнивающих байтов в строках."""
    work = image
    if work.width() != target_w or work.height() != target_h:
        work = work.scaled(
            target_w,
            target_h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    rgb = work.convertToFormat(QImage.Format.Format_RGB888)
    ptr = rgb.constBits()
    ptr.setsize(rgb.sizeInBytes())
    raw = bytes(ptr)
    row_bytes = target_w * 3
    bpl = rgb.bytesPerLine()
    if bpl == row_bytes:
        return raw[: row_bytes * target_h]
    return b"".join(raw[y * bpl : y * bpl + row_bytes] for y in range(target_h))


def _draw_cursor_on_image(image: QImage, record_rect: QRect, dpr: float) -> QImage:
    """Врисовывает реальный системный курсор Windows (с учётом формы и HiDPI) поверх кадра."""
    g_pos = QCursor.pos()
    if not record_rect.adjusted(-48, -48, 48, 48).contains(g_pos):
        return image

    cx = int(round((g_pos.x() - record_rect.x()) * dpr))
    cy = int(round((g_pos.y() - record_rect.y()) * dpr))

    if _IS_WIN:
        ci = _CURSORINFO()
        ci.cbSize = ctypes.sizeof(_CURSORINFO)
        if not _user32.GetCursorInfo(ctypes.byref(ci)):
            return image
        if not (ci.flags & _CURSOR_SHOWING) or not ci.hCursor:
            return image

        ii = _ICONINFO()
        hx, hy = 0, 0
        if _user32.GetIconInfo(ci.hCursor, ctypes.byref(ii)):
            hx = int(ii.xHotspot)
            hy = int(ii.yHotspot)
            if ii.hbmMask:
                _gdi32.DeleteObject(ii.hbmMask)
            if ii.hbmColor:
                _gdi32.DeleteObject(ii.hbmColor)

        patch_size = max(64, min(128, int(round(64 * max(1.0, dpr)))))
        draw_x = cx - hx
        draw_y = cy - hy

        x0 = max(0, draw_x)
        y0 = max(0, draw_y)
        x1 = min(image.width(), draw_x + patch_size)
        y1 = min(image.height(), draw_y + patch_size)
        if x1 <= x0 or y1 <= y0:
            return image

        pw = x1 - x0
        ph = y1 - y0
        sub = image.copy(x0, y0, pw, ph).convertToFormat(QImage.Format.Format_RGB32)
        ptr = sub.constBits()
        ptr.setsize(sub.sizeInBytes())
        src_bytes = bytes(ptr)

        screen_dc = _user32.GetDC(None)
        mem_dc = _gdi32.CreateCompatibleDC(screen_dc) if screen_dc else None
        hbmp = None
        old_bmp = None
        try:
            if not mem_dc:
                return image
            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = pw
            bmi.bmiHeader.biHeight = -ph  # top-down DIB
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = _BI_RGB

            bits_ptr = ctypes.c_void_p()
            hbmp = _gdi32.CreateDIBSection(
                mem_dc,
                ctypes.byref(bmi),
                0,
                ctypes.byref(bits_ptr),
                None,
                0,
            )
            if not hbmp or not bits_ptr.value:
                return image

            old_bmp = _gdi32.SelectObject(mem_dc, hbmp)
            ctypes.memmove(bits_ptr.value, src_bytes, pw * ph * 4)
            _user32.DrawIconEx(
                mem_dc,
                draw_x - x0,
                draw_y - y0,
                ci.hCursor,
                0,
                0,
                0,
                None,
                _DI_NORMAL,
            )

            out_bytes = ctypes.string_at(bits_ptr.value, pw * ph * 4)
            drawn_patch = QImage(out_bytes, pw, ph, pw * 4, QImage.Format.Format_RGB32).copy()

            if image.format() not in (
                QImage.Format.Format_RGB32,
                QImage.Format.Format_ARGB32,
                QImage.Format.Format_ARGB32_Premultiplied,
            ):
                image = image.convertToFormat(QImage.Format.Format_RGB32)

            p = QPainter(image)
            p.drawImage(x0, y0, drawn_patch)
            p.end()
            return image
        finally:
            if mem_dc and old_bmp:
                _gdi32.SelectObject(mem_dc, old_bmp)
            if hbmp:
                _gdi32.DeleteObject(hbmp)
            if mem_dc:
                _gdi32.DeleteDC(mem_dc)
            if screen_dc:
                _user32.ReleaseDC(None, screen_dc)

    return image


async def _winrt_ocr_async(png_bytes: bytes) -> str:
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png_bytes)
    await writer.store_async()
    await writer.flush_async()
    writer.detach_stream()
    stream.seek(0)

    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        langs = list(OcrEngine.available_recognizer_languages)
        if langs:
            engine = OcrEngine.try_create_from_language(langs[0])
    if engine is None:
        raise RuntimeError("В Windows не установлены языковые пакеты OCR.")

    result = await engine.recognize_async(bitmap)
    lines = [line.text for line in result.lines] if result and result.lines else []
    text = "\n".join(lines).strip()
    if not text and result and result.text:
        text = result.text.strip()
    return text


def _run_ocr_on_image(image: QImage) -> tuple[str, str]:
    work_img = image
    if work_img.width() < 260 or work_img.height() < 60:
        work_img = work_img.scaled(
            work_img.width() * 2,
            work_img.height() * 2,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    if HAS_WINRT_OCR:
        try:
            png_bytes = _qimage_to_png_bytes(work_img)
            loop = asyncio.new_event_loop()
            try:
                text = loop.run_until_complete(_winrt_ocr_async(png_bytes))
            finally:
                loop.close()
            return text, ""
        except Exception as exc:
            if not HAS_TESSERACT:
                return "", f"Ошибка Windows OCR: {exc}"

    if HAS_TESSERACT and HAS_PIL:
        try:
            pil_img = _qimage_to_pil(work_img)
            text = pytesseract.image_to_string(pil_img, lang="rus+eng").strip()
            return text, ""
        except Exception as exc:
            return "", f"Ошибка Tesseract: {exc}"

    return (
        "",
        "Установите OCR: pip install winrt-Windows.Media.Ocr winrt-Windows.Graphics.Imaging winrt-Windows.Globalization",
    )


class _ColorPickerOverlay(QWidget):
    color_picked = pyqtSignal(QColor)
    cancelled = pyqtSignal()

    LOUPE_RADIUS = 58
    GRID_CELLS = 11

    def __init__(self) -> None:
        super().__init__()
        self._virtual_rect, self._captured = _capture_virtual_screens()
        self._cursor_local = QPoint()
        self._current_color = QColor("#000000")

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(self._virtual_rect)

        g_pos = QCursor.pos()
        self._cursor_local = g_pos - self._virtual_rect.topLeft()
        self._update_color_at(g_pos)

    def _sample_pixel(self, global_pt: QPoint) -> QColor:
        for geo, pix, img in self._captured:
            if geo.contains(global_pt):
                dpr = pix.devicePixelRatio() or 1.0
                px = max(0, min(img.width() - 1, int((global_pt.x() - geo.x()) * dpr)))
                py = max(0, min(img.height() - 1, int((global_pt.y() - geo.y()) * dpr)))
                return img.pixelColor(px, py)
        return QColor("#000000")

    def _sample_patch(self, global_pt: QPoint) -> QImage:
        half = self.GRID_CELLS // 2
        patch = QImage(self.GRID_CELLS, self.GRID_CELLS, QImage.Format.Format_RGB32)
        patch.fill(QColor("#0F080C"))

        for geo, pix, img in self._captured:
            if geo.contains(global_pt):
                dpr = pix.devicePixelRatio() or 1.0
                cx = int((global_pt.x() - geo.x()) * dpr)
                cy = int((global_pt.y() - geo.y()) * dpr)
                for dy in range(-half, half + 1):
                    sy = cy + dy
                    if 0 <= sy < img.height():
                        for dx in range(-half, half + 1):
                            sx = cx + dx
                            if 0 <= sx < img.width():
                                patch.setPixelColor(dx + half, dy + half, img.pixelColor(sx, sy))
                return patch
        return patch

    def _update_color_at(self, global_pt: QPoint) -> None:
        self._current_color = self._sample_pixel(global_pt)

    def mouseMoveEvent(self, event) -> None:
        g_pos = event.globalPosition().toPoint()
        self._cursor_local = g_pos - self._virtual_rect.topLeft()
        self._update_color_at(g_pos)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            g_pos = event.globalPosition().toPoint()
            self._update_color_at(g_pos)
            self.hide()
            self.color_picked.emit(self._current_color)
            self.deleteLater()
        elif event.button() == Qt.MouseButton.RightButton:
            self._cancel()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()

    def _cancel(self) -> None:
        self.hide()
        self.cancelled.emit()
        self.deleteLater()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Замороженный снимок всех экранов
        for geo, pix, _img in self._captured:
            dst = QRectF(geo.translated(-self._virtual_rect.topLeft()))
            painter.drawPixmap(dst, pix, QRectF(0.0, 0.0, float(pix.width()), float(pix.height())))

        cx = float(self._cursor_local.x())
        cy = float(self._cursor_local.y())
        r = float(self.LOUPE_RADIUS)

        offset_x = 86.0 if (cx + 165.0 < self.width()) else -86.0
        offset_y = -78.0 if (cy - 155.0 > 0) else 88.0
        loupe_center = QPointF(cx + offset_x, cy + offset_y)
        loupe_rect = QRectF(loupe_center.x() - r, loupe_center.y() - r, r * 2.0, r * 2.0)

        shadow_grad = QRadialGradient(loupe_center + QPointF(0, 4), r + 14.0)
        shadow_grad.setColorAt(0.72, QColor(8, 0, 5, 175))
        shadow_grad.setColorAt(0.88, QColor(255, 46, 99, 42))
        shadow_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(shadow_grad))
        painter.drawEllipse(loupe_center + QPointF(0, 4), r + 14.0, r + 14.0)

        g_pos = self._cursor_local + self._virtual_rect.topLeft()
        patch = self._sample_patch(g_pos)

        painter.save()
        clip = QPainterPath()
        clip.addEllipse(loupe_rect)
        painter.setClipPath(clip)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(loupe_rect, patch)

        cell = (r * 2.0) / self.GRID_CELLS
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        for i in range(1, self.GRID_CELLS):
            x = loupe_rect.left() + i * cell
            y = loupe_rect.top() + i * cell
            painter.drawLine(QPointF(x, loupe_rect.top()), QPointF(x, loupe_rect.bottom()))
            painter.drawLine(QPointF(loupe_rect.left(), y), QPointF(loupe_rect.right(), y))

        half = self.GRID_CELLS // 2
        center_cell = QRectF(
            loupe_rect.left() + half * cell,
            loupe_rect.top() + half * cell,
            cell,
            cell,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#FFFFFF"), 2.1))
        painter.drawRect(center_cell)
        painter.setPen(QPen(QColor("#FF2E63"), 1.2))
        painter.drawRect(center_cell.adjusted(-1.0, -1.0, 1.0, 1.0))

        painter.setPen(QPen(QColor(255, 255, 255, 48), 1.2))
        painter.drawEllipse(loupe_rect.adjusted(1.5, 1.5, -1.5, -1.5))
        painter.restore()

        ring_grad = QLinearGradient(loupe_rect.topLeft(), loupe_rect.bottomRight())
        ring_grad.setColorAt(0.0, QColor("#FF78A1"))
        ring_grad.setColorAt(0.5, QColor("#FF2E63"))
        ring_grad.setColorAt(1.0, QColor("#9E1946"))
        painter.setPen(QPen(QBrush(ring_grad), 2.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(loupe_rect)

        hex_str = self._current_color.name().upper()
        pill_w, pill_h = 110.0, 28.0
        pill_rect = QRectF(
            loupe_center.x() - pill_w / 2.0,
            loupe_rect.bottom() + 9.0,
            pill_w,
            pill_h,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(8, 0, 5, 145))
        painter.drawRoundedRect(pill_rect.adjusted(-1, 2, 1, 4), 10.0, 10.0)

        painter.setBrush(QBrush(QColor(15, 8, 12, 244)))
        painter.setPen(QPen(QColor("#D9295D"), 1.15))
        painter.drawRoundedRect(pill_rect, 9.0, 9.0)

        swatch = QRectF(pill_rect.left() + 8.0, pill_rect.top() + 7.0, 14.0, 14.0)
        painter.setBrush(QBrush(self._current_color))
        painter.setPen(QPen(QColor(255, 255, 255, 175), 1.0))
        painter.drawRoundedRect(swatch, 4.0, 4.0)

        painter.setPen(QColor("#FFF4F8"))
        painter.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        painter.drawText(
            QRectF(swatch.right() + 7.0, pill_rect.top(), pill_rect.right() - swatch.right() - 8.0, pill_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            hex_str,
        )
        painter.end()


class _RegionSelectorOverlay(QWidget):
    region_selected = pyqtSignal(QRect, QPixmap)
    cancelled = pyqtSignal()

    def __init__(self, hint_text: str) -> None:
        super().__init__()
        self._hint_text = hint_text
        self._virtual_rect, self._captured = _capture_virtual_screens()
        self._start_pt: QPoint | None = None
        self._end_pt: QPoint | None = None
        self._selecting = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(self._virtual_rect)

    def _selection_local_rect(self) -> QRect:
        if self._start_pt is None or self._end_pt is None:
            return QRect()
        return QRect(self._start_pt, self._end_pt).normalized()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position().toPoint()
            self._start_pt = pt
            self._end_pt = pt
            self._selecting = True
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            self._cancel()

    def mouseMoveEvent(self, event) -> None:
        if self._selecting:
            self._end_pt = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._selecting:
            return
        self._selecting = False
        self._end_pt = event.position().toPoint()
        local_rect = self._selection_local_rect()

        if local_rect.width() < 8 or local_rect.height() < 8:
            self._cancel()
            return

        global_rect = local_rect.translated(self._virtual_rect.topLeft())
        cropped = _crop_from_captured(global_rect, self._captured)
        self.hide()
        self.region_selected.emit(global_rect, cropped)
        self.deleteLater()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()

    def _cancel(self) -> None:
        self.hide()
        self.cancelled.emit()
        self.deleteLater()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for geo, pix, _img in self._captured:
            dst = QRectF(geo.translated(-self._virtual_rect.topLeft()))
            painter.drawPixmap(dst, pix, QRectF(0.0, 0.0, float(pix.width()), float(pix.height())))

        sel = self._selection_local_rect()
        overlay_path = QPainterPath()
        overlay_path.addRect(QRectF(self.rect()))
        if self._selecting and sel.width() > 2 and sel.height() > 2:
            hole = QPainterPath()
            hole.addRect(QRectF(sel))
            overlay_path = overlay_path.subtracted(hole)

        painter.fillPath(overlay_path, QColor(12, 4, 8, 145))

        if self._selecting and sel.width() > 2 and sel.height() > 2:
            sel_f = QRectF(sel)

            painter.setPen(QPen(QColor(255, 46, 99, 65), 4.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(sel_f)

            painter.setPen(QPen(QColor("#FF366E"), 1.6))
            painter.drawRect(sel_f)

            arm = min(14.0, sel_f.width() / 3.0, sel_f.height() / 3.0)
            bracket_pen = QPen(QColor("#FFF4F8"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(bracket_pen)
            l, t, r, b = sel_f.left(), sel_f.top(), sel_f.right(), sel_f.bottom()
            for x, y, dx, dy in (
                (l, t, arm, arm),
                (r, t, -arm, arm),
                (l, b, arm, -arm),
                (r, b, -arm, -arm),
            ):
                painter.drawLine(QPointF(x, y), QPointF(x + dx, y))
                painter.drawLine(QPointF(x, y), QPointF(x, y + dy))

            dim_text = f"{sel.width()} × {sel.height()} px"
            font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(dim_text) + 18
            th = fm.height() + 9
            tx = max(8.0, min(sel_f.left(), self.width() - tw - 8.0))
            ty = sel_f.top() - th - 9.0 if sel_f.top() > th + 14.0 else sel_f.bottom() + 9.0
            pill = QRectF(tx, ty, float(tw), float(th))

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(8, 0, 5, 150))
            painter.drawRoundedRect(pill.adjusted(-1, 2, 1, 4), 8.0, 8.0)

            painter.setBrush(QBrush(QColor(15, 8, 12, 242)))
            painter.setPen(QPen(QColor("#D9295D"), 1.1))
            painter.drawRoundedRect(pill, 7.0, 7.0)
            painter.setPen(QColor("#FFF4F8"))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, dim_text)
        else:
            scr = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            scr_local = (scr.geometry() if scr else self._virtual_rect).translated(
                -self._virtual_rect.topLeft()
            )
            font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(self._hint_text) + 46
            th = fm.height() + 16
            pill = QRectF(
                scr_local.center().x() - tw / 2.0,
                scr_local.top() + 26.0,
                float(tw),
                float(th),
            )

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(8, 0, 5, 160))
            painter.drawRoundedRect(pill.adjusted(-2, 3, 2, 6), 12.0, 12.0)

            painter.setBrush(QBrush(QColor(15, 8, 12, 244)))
            painter.setPen(QPen(QColor("#E0295B"), 1.25))
            painter.drawRoundedRect(pill, 11.0, 11.0)

            dot_c = QPointF(pill.left() + 17.0, pill.center().y())
            halo = QRadialGradient(dot_c, 6.0)
            halo.setColorAt(0.0, QColor(255, 46, 99, 130))
            halo.setColorAt(1.0, QColor(255, 46, 99, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(dot_c, 6.0, 6.0)
            painter.setBrush(QColor("#FF3B74"))
            painter.drawEllipse(dot_c, 3.0, 3.0)

            painter.setPen(QColor("#FFEAF1"))
            painter.drawText(
                pill.adjusted(26.0, 0.0, -10.0, 0.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._hint_text,
            )

        painter.end()


class _RecordingBorderOverlay(QWidget):
    BORDER_W = 3

    def __init__(self, record_rect: QRect) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        pad = self.BORDER_W + 1
        self.setGeometry(record_rect.adjusted(-pad, -pad, pad, pad))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)

        pen = QPen(QColor("#FF366E"), 2.0, Qt.PenStyle.DashLine)
        pen.setDashPattern([5.0, 4.0])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)

        arm = min(12.0, rect.width() / 4.0, rect.height() / 4.0)
        corner_pen = QPen(QColor("#FF87AC"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(corner_pen)
        l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
        for x, y, dx, dy in (
            (l, t, arm, arm),
            (r, t, -arm, arm),
            (l, b, arm, -arm),
            (r, b, -arm, -arm),
        ):
            painter.drawLine(QPointF(x, y), QPointF(x + dx, y))
            painter.drawLine(QPointF(x, y), QPointF(x, y + dy))
        painter.end()


class _RecPulseDot(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._lit = True
        self.setFixedSize(14, 14)

    def set_lit(self, lit: bool) -> None:
        if self._lit != lit:
            self._lit = lit
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        painter.setPen(Qt.PenStyle.NoPen)

        if self._lit:
            halo = QRadialGradient(c, 6.8)
            halo.setColorAt(0.0, QColor(255, 46, 99, 150))
            halo.setColorAt(1.0, QColor(255, 46, 99, 0))
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(c, 6.8, 6.8)
            painter.setBrush(QColor("#FF2E63"))
            painter.drawEllipse(c, 3.6, 3.6)
        else:
            painter.setBrush(QColor("#6E1E37"))
            painter.drawEllipse(c, 3.2, 3.2)
        painter.end()


class _HudFrame(QFrame):
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 12.0, 12.0)

        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor("#12080D"))

        top_grad = QLinearGradient(0.0, 0.0, float(self.width()), 0.0)
        top_grad.setColorAt(0.0, QColor(158, 25, 70, 70))
        top_grad.setColorAt(0.5, QColor("#FF2E63"))
        top_grad.setColorAt(1.0, QColor(158, 25, 70, 70))
        painter.fillRect(QRectF(0.0, 0.0, float(self.width()), 1.8), QBrush(top_grad))
        painter.restore()

        painter.setPen(QPen(QColor("#A32852"), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        painter.end()


class _RecordingHud(QWidget):
    stop_requested = pyqtSignal()

    def __init__(self, fmt: str, record_rect: QRect) -> None:
        super().__init__()
        self._drag_offset: QPoint | None = None
        self._blink_on = True

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(228, 56)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        frame = _HudFrame()
        frame.setObjectName("hudFrame")
        outer.addWidget(frame)

        shadow = QGraphicsDropShadowEffect(frame)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(8, 0, 5, 195))
        frame.setGraphicsEffect(shadow)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(7)

        self._dot = _RecPulseDot()
        layout.addWidget(self._dot)

        self._fmt_lbl = QLabel(fmt.upper())
        self._fmt_lbl.setObjectName("hudFmt")
        layout.addWidget(self._fmt_lbl)

        self._time_lbl = QLabel("00:00")
        self._time_lbl.setObjectName("hudTime")
        layout.addWidget(self._time_lbl)

        layout.addStretch()

        self._stop_btn = QPushButton("Стоп")
        self._stop_btn.setObjectName("stopBtn")
        self._stop_btn.setIcon(_make_vector_icon(_draw_stop_icon, "#FFFFFF", "#B88A99", size=12))
        self._stop_btn.setIconSize(QSize(12, 12))
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.clicked.connect(self.stop_requested.emit)
        layout.addWidget(self._stop_btn)

        self.setStyleSheet(
            """
            #hudFrame {
                background: transparent;
                border: none;
            }
            #hudFmt {
                background-color: #2B0F1C;
                color: #FF87AC;
                border: 1px solid #521B32;
                border-radius: 6px;
                padding: 2px 6px;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 700;
            }
            #hudTime {
                color: #FFF4F8;
                font-family: "Consolas";
                font-size: 13px;
                font-weight: 700;
            }
            #stopBtn {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #D41B58, stop:1 #FF3B74
                );
                color: #FFFFFF;
                border: 1px solid rgba(255, 165, 195, 75);
                border-radius: 7px;
                padding: 5px 10px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 700;
            }
            #stopBtn:hover {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #EB2465, stop:1 #FF598C
                );
            }
            #stopBtn:disabled {
                background: #2C111E;
                color: #B87D92;
                border-color: #4A1C30;
            }
            """
        )

        scr = QApplication.screenAt(record_rect.center()) or QApplication.primaryScreen()
        geo = scr.availableGeometry() if scr else QRect(0, 0, 1920, 1080)
        x = max(geo.left() + 8, min(record_rect.center().x() - self.width() // 2, geo.right() - self.width() - 8))
        y_above = record_rect.top() - self.height() - 8
        y_below = record_rect.bottom() + 8
        if y_above >= geo.top() + 6:
            y = y_above
        elif y_below + self.height() <= geo.bottom() - 6:
            y = y_below
        else:
            y = geo.top() + 14
        self.move(x, y)

    def update_elapsed(self, seconds: float) -> None:
        total = int(seconds)
        self._time_lbl.setText(f"{total // 60:02d}:{total % 60:02d}")
        self._blink_on = not self._blink_on
        self._dot.set_lit(self._blink_on)

    def set_saving_state(self) -> None:
        self._stop_btn.setEnabled(False)
        self._stop_btn.setIcon(QIcon())
        self._stop_btn.setText("Сохранение...")
        self._dot.set_lit(False)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.stop_requested.emit()


class _ScreenRecorderSession(QWidget):
    finished = pyqtSignal(str, float, str)  # path, duration_sec, error_msg
    _encode_done = pyqtSignal(str, float, str)

    def __init__(
        self,
        record_rect: QRect,
        fmt: str,
        out_dir: Path,
        quality: str = "high",
        include_cursor: bool = True,
    ) -> None:
        super().__init__()
        self._rect = record_rect
        self._fmt = fmt.lower()  # "gif" | "mp4"
        self._out_dir = out_dir
        self._out_dir.mkdir(parents=True, exist_ok=True)
        self._preset = RECORD_QUALITY_PRESETS.get(quality, RECORD_QUALITY_PRESETS["high"])
        self._include_cursor = include_cursor

        self._screen = QApplication.screenAt(record_rect.center()) or QApplication.primaryScreen()
        self._fps = self._preset["gif_fps"] if self._fmt == "gif" else self._preset["mp4_fps"]
        self._frames: list[QImage] = []
        self._start_ts = 0.0
        self._stopped = False
        self._aborted = False

        self._border = _RecordingBorderOverlay(record_rect)
        self._hud = _RecordingHud(self._fmt, record_rect)
        self._hud.stop_requested.connect(self.stop)
        self._encode_done.connect(self._emit_and_cleanup, Qt.ConnectionType.QueuedConnection)

        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(max(16, int(round(1000.0 / self._fps))))
        self._capture_timer.timeout.connect(self._grab_frame)

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(300)
        self._ui_timer.timeout.connect(self._update_hud_clock)

    def start(self) -> None:
        self._start_ts = time.monotonic()
        self._border.show()
        self._hud.show()
        self._hud.raise_()
        self._grab_frame()
        self._capture_timer.start()
        self._ui_timer.start()

    def _grab_frame(self) -> None:
        if self._stopped or not self._screen:
            return
        geo = self._screen.geometry()
        lx = self._rect.x() - geo.x()
        ly = self._rect.y() - geo.y()
        pix = self._screen.grabWindow(0, lx, ly, self._rect.width(), self._rect.height())
        if not pix.isNull():
            img = pix.toImage()
            if self._include_cursor:
                dpr = pix.devicePixelRatio() or 1.0
                img = _draw_cursor_on_image(img, self._rect, dpr)
            self._frames.append(img)

    def _update_hud_clock(self) -> None:
        self._hud.update_elapsed(time.monotonic() - self._start_ts)

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._capture_timer.stop()
        self._ui_timer.stop()
        self._border.hide()
        self._hud.set_saving_state()

        duration = max(0.2, time.monotonic() - self._start_ts)
        frames = self._frames
        self._frames = []

        threading.Thread(
            target=self._encode_worker,
            args=(frames, duration),
            daemon=True,
        ).start()

    def abort(self) -> None:
        self._stopped = True
        self._aborted = True
        self._capture_timer.stop()
        self._ui_timer.stop()
        self._frames.clear()
        self._border.hide()
        self._border.close()
        self._border.deleteLater()
        self._hud.hide()
        self._hud.close()
        self._hud.deleteLater()

    @staticmethod
    def _compute_output_size(orig_w: int, orig_h: int, max_w: int, force_even: bool) -> tuple[int, int]:
        w, h = orig_w, orig_h
        if max_w > 0 and w > max_w:
            scale = max_w / float(w)
            w = max_w
            h = max(2, int(round(h * scale)))
        if force_even:
            w = max(2, w - (w % 2))
            h = max(2, h - (h % 2))
        return w, h

    def _encode_with_ffmpeg(
        self,
        ffmpeg_exe: str,
        frames: list[QImage],
        out_path: Path,
        real_fps: float,
    ) -> tuple[bool, str]:
        orig_w = frames[0].width()
        orig_h = frames[0].height()

        if self._fmt == "gif":
            w_out, h_out = self._compute_output_size(
                orig_w, orig_h, self._preset["gif_max_w"], force_even=False
            )
            colors = self._preset["gif_colors"]
            vf = (
                f"split[s0][s1];"
                f"[s0]palettegen=max_colors={colors}:stats_mode=diff[p];"
                f"[s1][p]paletteuse=dither=sierra2_4a"
            )
            cmd = [
                ffmpeg_exe,
                "-y",
                "-nostats",
                "-loglevel", "error",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-pix_fmt", "rgb24",
                "-s", f"{w_out}x{h_out}",
                "-r", f"{real_fps:.3f}",
                "-i", "-",
                "-vf", vf,
                "-loop", "0",
                str(out_path),
            ]
        else:
            w_out, h_out = self._compute_output_size(
                orig_w, orig_h, self._preset["mp4_max_w"], force_even=True
            )
            cmd = [
                ffmpeg_exe,
                "-y",
                "-nostats",
                "-loglevel", "error",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-pix_fmt", "rgb24",
                "-s", f"{w_out}x{h_out}",
                "-r", f"{real_fps:.3f}",
                "-i", "-",
                "-an",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", str(self._preset["mp4_crf"]),
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                str(out_path),
            ]

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if _IS_WIN else 0
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
        assert proc.stdin is not None
        try:
            for img in frames:
                proc.stdin.write(_qimage_to_rgb24_bytes(img, w_out, h_out))
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        rc = proc.wait()
        if rc == 0 and out_path.exists() and out_path.stat().st_size > 256:
            return True, ""
        err_tail = stderr_bytes.decode("utf-8", errors="replace").strip().splitlines()
        return False, (err_tail[-1] if err_tail else f"FFmpeg код {rc}")

    def _encode_worker(self, frames: list[QImage], duration: float) -> None:
        if not frames:
            self._finish_on_ui("", duration, "Не удалось захватить ни одного кадра.")
            return

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        real_fps = max(4.0, min(float(self._fps), len(frames) / duration))
        ffmpeg_exe = _find_ffmpeg_exe()

        try:
            if self._fmt == "gif":
                out_path = self._out_dir / f"record_{ts}.gif"
                if ffmpeg_exe:
                    ok, _err = self._encode_with_ffmpeg(ffmpeg_exe, frames, out_path, real_fps)
                    if ok:
                        self._finish_on_ui(str(out_path), duration, "")
                        return

                if not HAS_PIL:
                    self._finish_on_ui("", duration, "Для записи GIF установите imageio-ffmpeg или Pillow.")
                    return

                w_out, h_out = self._compute_output_size(
                    frames[0].width(), frames[0].height(), self._preset["gif_max_w"], force_even=False
                )
                colors = self._preset["gif_colors"]
                pil_frames = []
                for img in frames:
                    pil = _qimage_to_pil(img)
                    if pil.width != w_out or pil.height != h_out:
                        pil = pil.resize((w_out, h_out), PILImage.Resampling.LANCZOS)
                    pil_frames.append(
                        pil.quantize(
                            colors=colors,
                            method=PILImage.Quantize.FASTOCTREE,
                            dither=PILImage.Dither.FLOYDSTEINBERG,
                        )
                    )

                frame_ms = max(25, int(round(1000.0 / real_fps)))
                pil_frames[0].save(
                    str(out_path),
                    save_all=True,
                    append_images=pil_frames[1:],
                    duration=frame_ms,
                    loop=0,
                    optimize=True,
                )
                self._finish_on_ui(str(out_path), duration, "")
            else:
                out_path = self._out_dir / f"record_{ts}.mp4"
                if ffmpeg_exe:
                    ok, err = self._encode_with_ffmpeg(ffmpeg_exe, frames, out_path, real_fps)
                    if ok:
                        self._finish_on_ui(str(out_path), duration, "")
                        return
                    if not HAS_CV2:
                        self._finish_on_ui("", duration, f"Ошибка FFmpeg: {err}")
                        return

                if not HAS_CV2:
                    self._finish_on_ui(
                        "",
                        duration,
                        "Для записи MP4 установите imageio-ffmpeg: pip install imageio-ffmpeg",
                    )
                    return

                w_even, h_even = self._compute_output_size(
                    frames[0].width(), frames[0].height(), self._preset["mp4_max_w"], force_even=True
                )

                backends = []
                if _IS_WIN and hasattr(cv2, "CAP_MSMF"):
                    backends.append((cv2.CAP_MSMF, "H264"))
                backends.extend([(cv2.CAP_ANY, "avc1"), (cv2.CAP_ANY, "mp4v")])

                written = False
                for api_pref, code in backends:
                    fourcc = cv2.VideoWriter_fourcc(*code)
                    writer = cv2.VideoWriter(str(out_path), api_pref, fourcc, real_fps, (w_even, h_even))
                    if not writer.isOpened():
                        continue
                    if hasattr(cv2, "VIDEOWRITER_PROP_QUALITY"):
                        writer.set(cv2.VIDEOWRITER_PROP_QUALITY, float(self._preset["mp4_cv_quality"]))
                    for img in frames:
                        bgr = _qimage_to_bgr_array(img)
                        if bgr.shape[1] != w_even or bgr.shape[0] != h_even:
                            bgr = cv2.resize(bgr, (w_even, h_even), interpolation=cv2.INTER_AREA)
                        writer.write(bgr)
                    writer.release()
                    if out_path.exists() and out_path.stat().st_size > 1024:
                        written = True
                        break

                if written:
                    self._finish_on_ui(str(out_path), duration, "")
                else:
                    self._finish_on_ui("", duration, "Не удалось инициализировать кодек MP4. Установите imageio-ffmpeg.")
        except Exception as exc:
            self._finish_on_ui("", duration, f"Ошибка сохранения: {exc}")

    def _finish_on_ui(self, path: str, duration: float, error: str) -> None:
        self._encode_done.emit(path, duration, error)

    def _emit_and_cleanup(self, path: str, duration: float, error: str) -> None:
        self._border.hide()
        self._border.close()
        self._border.deleteLater()
        self._hud.hide()
        self._hud.close()
        self._hud.deleteLater()
        if not self._aborted:
            self.finished.emit(path, duration, error)
        self.deleteLater()


class _SearchRootFrame(QFrame):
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

        glow = QRadialGradient(QPointF(w * 0.25, 0.0), max(w, h) * 0.68)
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


class _SearchAccentDot(QWidget):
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


class _SearchCloseButton(QPushButton):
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


class _ColorSwatchWidget(QWidget):
    def __init__(self, size: int = 58) -> None:
        super().__init__()
        self._color = QColor("#FF2E63")
        self.setFixedSize(size, size)

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 11.0, 11.0)

        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(rect, self._color)

        sheen = QLinearGradient(0.0, 0.0, 0.0, float(self.height()) * 0.55)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 52))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(rect, QBrush(sheen))

        inner = QPainterPath()
        inner.addRoundedRect(rect.adjusted(1.0, 1.0, -1.0, -1.0), 10.0, 10.0)
        painter.setPen(QPen(QColor(255, 255, 255, 58), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(inner)
        painter.restore()

        painter.setPen(QPen(QColor("#8C2B4D"), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        painter.end()


class _EmptyStateIcon(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(36, 36)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        halo = QRadialGradient(QPointF(cx, cy), 17.0)
        halo.setColorAt(0.0, QColor(255, 46, 99, 36))
        halo.setColorAt(1.0, QColor(255, 46, 99, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(cx, cy), 17.0, 17.0)

        pen = QPen(QColor("#8C3B57"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for sx in (-1, 1):
            for sy in (-1, 1):
                painter.drawLine(QPointF(cx + sx * 10.5, cy + sy * 5.2), QPointF(cx + sx * 10.5, cy + sy * 10.5))
                painter.drawLine(QPointF(cx + sx * 10.5, cy + sy * 10.5), QPointF(cx + sx * 5.2, cy + sy * 10.5))

        painter.setBrush(QColor("#FF477E"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), 2.5, 2.5)
        painter.end()


class _ToolTileButton(QPushButton):
    def __init__(self, icon_kind: str, title: str, subtitle: str) -> None:
        super().__init__()
        self._icon_kind = icon_kind  # "picker" | "ocr" | "shot" | "record"
        self._title = title
        self._subtitle = subtitle
        self._hovered = False

        self.setFixedHeight(76)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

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

        bg = QLinearGradient(0.0, 0.0, w, h)
        if self.isDown():
            bg.setColorAt(0.0, QColor("#3D1226"))
            bg.setColorAt(1.0, QColor("#240B16"))
            border_color = QColor("#FF2E63")
            border_w = 1.2
        elif self._hovered:
            bg.setColorAt(0.0, QColor("#2B101D"))
            bg.setColorAt(1.0, QColor("#1A0A12"))
            border_color = QColor("#D9295D")
            border_w = 1.15
        else:
            bg.setColorAt(0.0, QColor("#1A0C13"))
            bg.setColorAt(1.0, QColor("#13090E"))
            border_color = QColor("#2E121F")
            border_w = 1.0

        painter.fillRect(rect, QBrush(bg))

        icon_center = QPointF(29.0, h / 2.0)
        glow = QRadialGradient(icon_center, 46.0)
        glow.setColorAt(0.0, QColor(255, 46, 99, 44 if self._hovered else 16))
        glow.setColorAt(1.0, QColor(255, 46, 99, 0))
        painter.fillRect(rect, QBrush(glow))

        painter.setPen(QPen(QColor(255, 195, 215, 36 if self._hovered else 18), 1.0))
        painter.drawLine(QPointF(14.0, 1.0), QPointF(w - 14.0, 1.0))
        painter.restore()

        painter.setPen(QPen(border_color, border_w))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        badge_grad = QLinearGradient(icon_center.x(), icon_center.y() - 16.0, icon_center.x(), icon_center.y() + 16.0)
        if self._hovered:
            badge_grad.setColorAt(0.0, QColor("#571835"))
            badge_grad.setColorAt(1.0, QColor("#361022"))
            badge_border = QColor("#FF477E")
        else:
            badge_grad.setColorAt(0.0, QColor("#2B0F1D"))
            badge_grad.setColorAt(1.0, QColor("#1D0A13"))
            badge_border = QColor("#4D1A30")

        painter.setBrush(QBrush(badge_grad))
        painter.setPen(QPen(badge_border, 1.05))
        painter.drawEllipse(icon_center, 16.5, 16.5)

        self._draw_icon(painter, icon_center, QColor("#FFFFFF") if self._hovered else QColor("#FF99B8"))

        tx = 54.0
        tw = w - tx - 14.0

        t_font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        painter.setFont(t_font)
        painter.setPen(QColor("#FFFFFF") if self._hovered else QColor("#FCE4EC"))
        painter.drawText(
            QRectF(tx, 17.0, tw, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._title,
        )

        s_font = QFont("Segoe UI", 8)
        painter.setFont(s_font)
        painter.setPen(QColor("#C78DA1") if self._hovered else QColor("#8C586B"))
        painter.drawText(
            QRectF(tx, 38.0, tw, 18.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._subtitle,
        )

        if self._hovered:
            ax = w - 12.0
            ay = h / 2.0
            painter.setPen(QPen(QColor(255, 120, 161, 170), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(ax - 3.0, ay - 3.2), QPointF(ax, ay))
            painter.drawLine(QPointF(ax - 3.0, ay + 3.2), QPointF(ax, ay))

        painter.end()

    def _draw_icon(self, painter: QPainter, c: QPointF, color: QColor) -> None:
        painter.save()
        painter.translate(c)
        pen = QPen(color, 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self._icon_kind == "picker":
            body = QPainterPath()
            body.moveTo(-6.2, 6.2)
            body.lineTo(-4.4, 2.2)
            body.lineTo(1.8, -4.0)
            body.lineTo(4.0, -1.8)
            body.lineTo(-2.2, 4.4)
            body.closeSubpath()
            painter.drawPath(body)
            painter.drawLine(QPointF(0.6, -5.2), QPointF(5.2, -0.6))
            painter.setBrush(QBrush(color))
            bulb = QPainterPath()
            bulb.addRoundedRect(QRectF(2.2, -6.5, 4.4, 4.4), 1.8, 1.8)
            painter.drawPath(bulb)

        elif self._icon_kind == "ocr":
            for sx in (-1, 1):
                for sy in (-1, 1):
                    painter.drawLine(QPointF(sx * 6.5, sy * 3.5), QPointF(sx * 6.5, sy * 6.5))
                    painter.drawLine(QPointF(sx * 6.5, sy * 6.5), QPointF(sx * 3.5, sy * 6.5))
            painter.drawLine(QPointF(-3.4, -2.0), QPointF(3.4, -2.0))
            painter.drawLine(QPointF(-3.4, 1.8), QPointF(1.8, 1.8))

        elif self._icon_kind == "shot":
            painter.drawRoundedRect(QRectF(-7.0, -4.0, 14.0, 9.6), 2.2, 2.2)
            painter.drawLine(QPointF(-2.6, -4.2), QPointF(-1.4, -6.2))
            painter.drawLine(QPointF(-1.4, -6.2), QPointF(1.4, -6.2))
            painter.drawLine(QPointF(1.4, -6.2), QPointF(2.6, -4.2))
            painter.drawEllipse(QPointF(0.0, 0.8), 2.8, 2.8)

        elif self._icon_kind == "record":
            painter.drawEllipse(QPointF(0.0, 0.0), 6.5, 6.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#FF2E63")))
            painter.drawEllipse(QPointF(0.0, 0.0), 3.4, 3.4)

        painter.restore()


class SearchWindow(QWidget):

    visibility_changed = pyqtSignal(bool)
    _ocr_done = pyqtSignal(str, str)

    SHADOW_MARGIN = 14
    ICON_MORPH_SIZE = 34

    def __init__(
        self,
        captures_dir: Path,
        anchor_provider: Callable[[], QPoint] | None = None,
        record_quality: str = "high",
        record_cursor: bool = True,
    ) -> None:
        super().__init__()
        self._captures_dir = captures_dir
        self._anchor_provider = anchor_provider
        self._record_quality = record_quality if record_quality in RECORD_QUALITY_PRESETS else "high"
        self._record_cursor = bool(record_cursor)

        self._logical_open = False
        self._is_animating = False
        self._record_fmt = "gif"  # "gif" | "mp4"

        self._recent_colors: list[QColor] = []
        self._last_color = QColor("#FF2E63")
        self._last_screenshot: QPixmap | None = None
        self._last_record_path: Path | None = None

        self._active_overlay: QWidget | None = None
        self._recorder: _ScreenRecorderSession | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(416, 472)

        self._morph = _MorphOverlay()
        self._ocr_done.connect(self._on_ocr_finished)

        self._build_ui()
        self._apply_styles()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        outer.setContentsMargins(m, m, m, m)

        self._root = _SearchRootFrame(self)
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

        dot = _SearchAccentDot()
        h_layout.addWidget(dot)

        title = QLabel("ПОИСК И ЭКРАН")
        title.setObjectName("headerTitle")
        h_layout.addWidget(title)

        h_layout.addStretch()

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("statusLabel")
        h_layout.addWidget(self._status_lbl)

        close_btn = _SearchCloseButton()
        close_btn.setObjectName("closeButton")
        close_btn.clicked.connect(self.close_animated)
        h_layout.addWidget(close_btn)

        root_layout.addWidget(header)

        content = QVBoxLayout()
        content.setContentsMargins(14, 12, 14, 14)
        content.setSpacing(10)
        root_layout.addLayout(content, stretch=1)

        grid = QGridLayout()
        grid.setSpacing(9)

        self._btn_picker = _ToolTileButton("picker", "Пипетка", "Цвет пикселя")
        self._btn_picker.clicked.connect(self._start_color_picker)
        grid.addWidget(self._btn_picker, 0, 0)

        self._btn_ocr = _ToolTileButton("ocr", "Текст (OCR)", "Скопировать с экрана")
        self._btn_ocr.clicked.connect(self._start_ocr_capture)
        grid.addWidget(self._btn_ocr, 0, 1)

        self._btn_shot = _ToolTileButton("shot", "Скриншот", "Область экрана")
        self._btn_shot.clicked.connect(self._start_screenshot_capture)
        grid.addWidget(self._btn_shot, 1, 0)

        self._btn_rec = _ToolTileButton("record", "Запись", "GIF или MP4 видео")
        self._btn_rec.clicked.connect(self._start_record_capture)
        grid.addWidget(self._btn_rec, 1, 1)

        content.addLayout(grid)

        opts_card = QFrame()
        opts_card.setObjectName("controlCard")
        opts_layout = QHBoxLayout(opts_card)
        opts_layout.setContentsMargins(12, 7, 10, 7)
        opts_layout.setSpacing(8)

        fmt_lbl = QLabel("Формат записи")
        fmt_lbl.setObjectName("subLabel")
        opts_layout.addWidget(fmt_lbl)

        seg_box = QFrame()
        seg_box.setObjectName("segmentBox")
        seg_lay = QHBoxLayout(seg_box)
        seg_lay.setContentsMargins(3, 3, 3, 3)
        seg_lay.setSpacing(3)

        self._fmt_gif_btn = QPushButton("GIF")
        self._fmt_gif_btn.setObjectName("fmtToggle")
        self._fmt_gif_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fmt_gif_btn.clicked.connect(lambda: self._set_record_format("gif"))
        seg_lay.addWidget(self._fmt_gif_btn)

        self._fmt_mp4_btn = QPushButton("MP4")
        self._fmt_mp4_btn.setObjectName("fmtToggle")
        self._fmt_mp4_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fmt_mp4_btn.clicked.connect(lambda: self._set_record_format("mp4"))
        seg_lay.addWidget(self._fmt_mp4_btn)

        opts_layout.addWidget(seg_box)
        opts_layout.addStretch()

        folder_btn = QPushButton("Папка")
        folder_btn.setObjectName("smallGhostBtn")
        folder_btn.setIcon(_make_vector_icon(_draw_folder_icon, "#DFA3B7", size=14))
        folder_btn.setIconSize(QSize(14, 14))
        folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        folder_btn.setToolTip("Открыть папку сохранённых записей и скриншотов")
        folder_btn.clicked.connect(self._open_captures_folder)
        opts_layout.addWidget(folder_btn)

        content.addWidget(opts_card)

        result_card = QFrame()
        result_card.setObjectName("resultCard")
        rc_layout = QVBoxLayout(result_card)
        rc_layout.setContentsMargins(12, 11, 12, 11)

        self._stack = QStackedWidget()
        rc_layout.addWidget(self._stack)

        self._stack.addWidget(self._build_empty_page())
        self._stack.addWidget(self._build_color_page())
        self._stack.addWidget(self._build_ocr_page())
        self._stack.addWidget(self._build_shot_page())
        self._stack.addWidget(self._build_record_page())

        content.addWidget(result_card, stretch=1)

        self._set_record_format("gif")

    def _build_empty_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)
        lay.addStretch()

        icon = _EmptyStateIcon()
        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignCenter)

        lbl = QLabel("Выберите инструмент выше")
        lbl.setObjectName("emptyTitle")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl)

        sub = QLabel("Esc или ПКМ — отмена выделения")
        sub.setObjectName("emptyHint")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(sub)

        lay.addStretch()
        return page

    def _build_color_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)

        self._color_swatch = _ColorSwatchWidget(58)
        top.addWidget(self._color_swatch)

        vals = QVBoxLayout()
        vals.setSpacing(6)

        copy_icon = _make_vector_icon(_draw_copy_icon, "#BA788E", size=13)

        self._hex_btn = QPushButton("#FF2E63")
        self._hex_btn.setObjectName("codeCopyBtn")
        self._hex_btn.setIcon(copy_icon)
        self._hex_btn.setIconSize(QSize(13, 13))
        self._hex_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hex_btn.clicked.connect(lambda: self._copy_text(self._last_color.name().upper(), "HEX скопирован"))
        vals.addWidget(self._hex_btn)

        self._rgb_btn = QPushButton("rgb(255, 46, 99)")
        self._rgb_btn.setObjectName("codeCopyBtn")
        self._rgb_btn.setIcon(copy_icon)
        self._rgb_btn.setIconSize(QSize(13, 13))
        self._rgb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rgb_btn.clicked.connect(self._copy_last_rgb)
        vals.addWidget(self._rgb_btn)

        top.addLayout(vals, stretch=1)
        lay.addLayout(top)

        lay.addStretch()

        hist_row = QHBoxLayout()
        hist_row.setSpacing(6)
        hist_lbl = QLabel("Недавние:")
        hist_lbl.setObjectName("subLabel")
        hist_row.addWidget(hist_lbl)

        self._swatch_buttons: list[QPushButton] = []
        for i in range(6):
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.hide()
            btn.clicked.connect(lambda _checked=False, idx=i: self._select_recent_color(idx))
            self._swatch_buttons.append(btn)
            hist_row.addWidget(btn)

        hist_row.addStretch()
        lay.addLayout(hist_row)
        return page

    def _build_ocr_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self._ocr_edit = QPlainTextEdit()
        self._ocr_edit.setObjectName("ocrEdit")
        self._ocr_edit.setPlaceholderText("Распознанный текст появится здесь...")
        _set_placeholder_color(self._ocr_edit, "#6B3E50")
        lay.addWidget(self._ocr_edit, stretch=1)

        row = QHBoxLayout()
        self._ocr_info = QLabel("")
        self._ocr_info.setObjectName("infoBadge")
        row.addWidget(self._ocr_info)
        row.addStretch()

        copy_btn = QPushButton("Копировать текст")
        copy_btn.setObjectName("primarySmallBtn")
        copy_btn.setIcon(_make_vector_icon(_draw_copy_icon, "#FFFFFF", size=13))
        copy_btn.setIconSize(QSize(13, 13))
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(lambda: self._copy_text(self._ocr_edit.toPlainText(), "Текст скопирован"))
        row.addWidget(copy_btn)
        lay.addLayout(row)
        return page

    def _build_shot_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        self._shot_preview = QLabel()
        self._shot_preview.setObjectName("shotPreview")
        self._shot_preview.setFixedSize(168, 110)
        self._shot_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._shot_preview)

        col = QVBoxLayout()
        col.setSpacing(7)
        self._shot_info = QLabel("")
        self._shot_info.setObjectName("subLabel")
        col.addWidget(self._shot_info)

        copy_btn = QPushButton("Копировать")
        copy_btn.setObjectName("smallGhostBtn")
        copy_btn.setIcon(_make_vector_icon(_draw_copy_icon, "#DFA3B7", size=13))
        copy_btn.setIconSize(QSize(13, 13))
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_last_screenshot)
        col.addWidget(copy_btn)

        save_btn = QPushButton("Сохранить на диск...")
        save_btn.setObjectName("primarySmallBtn")
        save_btn.setIcon(_make_vector_icon(_draw_save_icon, "#FFFFFF", size=13))
        save_btn.setIconSize(QSize(13, 13))
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_last_screenshot)
        col.addWidget(save_btn)

        col.addStretch()
        lay.addLayout(col, stretch=1)
        return page

    def _build_record_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        self._rec_title_lbl = QLabel("Запись сохранена")
        self._rec_title_lbl.setObjectName("resultTitle")
        lay.addWidget(self._rec_title_lbl)

        self._rec_path_lbl = QLabel("")
        self._rec_path_lbl.setObjectName("fileBadge")
        self._rec_path_lbl.setWordWrap(True)
        lay.addWidget(self._rec_path_lbl)

        lay.addStretch()

        row = QHBoxLayout()
        row.setSpacing(8)

        open_file_btn = QPushButton("Открыть файл")
        open_file_btn.setObjectName("primarySmallBtn")
        open_file_btn.setIcon(_make_vector_icon(_draw_open_external_icon, "#FFFFFF", size=13))
        open_file_btn.setIconSize(QSize(13, 13))
        open_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_file_btn.clicked.connect(self._open_last_record_file)
        row.addWidget(open_file_btn)

        open_dir_btn = QPushButton("Открыть папку")
        open_dir_btn.setObjectName("smallGhostBtn")
        open_dir_btn.setIcon(_make_vector_icon(_draw_folder_icon, "#DFA3B7", size=13))
        open_dir_btn.setIconSize(QSize(13, 13))
        open_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_dir_btn.clicked.connect(self._open_captures_folder)
        row.addWidget(open_dir_btn)
        row.addStretch()
        lay.addLayout(row)
        return page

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
            #controlCard, #resultCard {
                background: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #180B12, stop:1 #13090E
                );
                border: 1px solid #2D121E;
                border-radius: 12px;
            }
            #segmentBox {
                background-color: #10070C;
                border: 1px solid #2B111D;
                border-radius: 8px;
            }
            #subLabel {
                color: #9E667A;
                font-family: "Segoe UI";
                font-size: 11px;
            }
            #infoBadge {
                background-color: #1D0D15;
                color: #BA7D93;
                border: 1px solid #331523;
                border-radius: 6px;
                padding: 2px 8px;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 600;
            }
            #fileBadge {
                background-color: #160A10;
                color: #D49BAE;
                border: 1px solid #2E1320;
                border-radius: 7px;
                padding: 6px 9px;
                font-family: "Consolas";
                font-size: 11px;
            }
            #resultTitle {
                color: #FFF4F8;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 700;
            }
            #emptyTitle {
                color: #C7899E;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }
            #emptyHint {
                color: #78485A;
                font-family: "Segoe UI";
                font-size: 11px;
            }
            #fmtToggle {
                background-color: transparent;
                color: #9E687B;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 3px 11px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 700;
            }
            #fmtToggle:hover {
                color: #FFFFFF;
                background-color: rgba(255, 46, 99, 24);
            }
            #fmtToggle[active="true"] {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #D41B58, stop:1 #FF3B74
                );
                border: 1px solid rgba(255, 165, 195, 75);
                color: #FFFFFF;
            }
            #smallGhostBtn {
                background-color: #1B0C14;
                color: #E3A7BC;
                border: 1px solid #3D1727;
                border-radius: 8px;
                padding: 5px 11px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 500;
            }
            #smallGhostBtn:hover {
                background-color: #2C111E;
                border-color: #8A2B4C;
                color: #FFFFFF;
            }
            #smallGhostBtn:pressed {
                background-color: #451529;
                border-color: #FF2E63;
            }
            #primarySmallBtn {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #D41B58, stop:0.55 #F02868, stop:1 #FF457E
                );
                color: #FFFFFF;
                border: 1px solid rgba(255, 165, 195, 70);
                border-radius: 8px;
                padding: 6px 12px;
                font-family: "Segoe UI";
                font-size: 11px;
                font-weight: 600;
            }
            #primarySmallBtn:hover {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #E62262, stop:0.55 #FF3373, stop:1 #FF5E91
                );
                border: 1px solid rgba(255, 195, 215, 115);
            }
            #primarySmallBtn:pressed {
                background-color: #B31649;
            }
            #codeCopyBtn {
                background-color: #1A0B13;
                color: #FFE8F0;
                border: 1px solid #3D1727;
                border-radius: 8px;
                padding: 5px 10px;
                text-align: left;
                font-family: "Consolas";
                font-size: 12px;
                font-weight: 600;
            }
            #codeCopyBtn:hover {
                background-color: #2C111E;
                border-color: #E0295B;
                color: #FFFFFF;
            }
            #codeCopyBtn:pressed {
                background-color: #421529;
            }
            #ocrEdit {
                background-color: #11070C;
                color: #F5DCE5;
                border: 1px solid #2A121D;
                border-radius: 9px;
                padding: 8px 10px;
                font-family: "Segoe UI";
                font-size: 12px;
                selection-background-color: #FF2E63;
                selection-color: #FFFFFF;
            }
            #ocrEdit:focus {
                border: 1px solid #7D2343;
                background-color: #14090F;
            }
            #shotPreview {
                background-color: #0E060A;
                border: 1px solid #3D1727;
                border-radius: 9px;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 5px;
                margin: 4px 1px;
            }
            QScrollBar::handle:vertical {
                background: #471A2C;
                border-radius: 2px;
                min-height: 22px;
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

    def _set_record_format(self, fmt: str) -> None:
        self._record_fmt = fmt
        for btn, key in ((self._fmt_gif_btn, "gif"), (self._fmt_mp4_btn, "mp4")):
            btn.setProperty("active", fmt == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _run_with_hidden_panel(self, launcher: Callable[[], None]) -> None:
        """Скрывает панель на время выбора области, чтобы она не мешала захвату."""
        if self._active_overlay is not None or self._recorder is not None:
            return
        self.hide()
        QTimer.singleShot(140, launcher)

    def _restore_panel(self) -> None:
        self._active_overlay = None
        if self._logical_open:
            self.show()
            self.raise_()
            self.activateWindow()

    # 1. Пипетка
    def _start_color_picker(self) -> None:
        def _launch() -> None:
            picker = _ColorPickerOverlay()
            self._active_overlay = picker
            picker.color_picked.connect(self._on_color_picked)
            picker.cancelled.connect(self._restore_panel)
            picker.show()
            picker.raise_()
            picker.activateWindow()

        self._run_with_hidden_panel(_launch)

    def _on_color_picked(self, color: QColor) -> None:
        self._apply_color_result(color, add_to_history=True)
        self._copy_text(color.name().upper(), "HEX скопирован")
        self._restore_panel()

    def _apply_color_result(self, color: QColor, add_to_history: bool = False) -> None:
        self._last_color = QColor(color)
        hex_str = color.name().upper()
        rgb_str = f"rgb({color.red()}, {color.green()}, {color.blue()})"

        self._color_swatch.set_color(color)
        self._hex_btn.setText(f"  {hex_str}")
        self._rgb_btn.setText(f"  {rgb_str}")

        if add_to_history:
            self._recent_colors = [c for c in self._recent_colors if c.name().upper() != hex_str]
            self._recent_colors.insert(0, QColor(color))
            self._recent_colors = self._recent_colors[:6]
            self._refresh_recent_swatches()

        self._stack.setCurrentIndex(1)

    def _refresh_recent_swatches(self) -> None:
        for i, btn in enumerate(self._swatch_buttons):
            if i < len(self._recent_colors):
                c = self._recent_colors[i]
                btn.setStyleSheet(
                    f"QPushButton {{"
                    f"  background-color: {c.name()};"
                    f"  border: 1.5px solid rgba(255, 255, 255, 90);"
                    f"  border-radius: 7px;"
                    f"}}"
                    f"QPushButton:hover {{"
                    f"  border: 1.5px solid #FF5C8A;"
                    f"}}"
                )
                btn.setToolTip(c.name().upper())
                btn.show()
            else:
                btn.hide()

    def _select_recent_color(self, idx: int) -> None:
        if 0 <= idx < len(self._recent_colors):
            c = self._recent_colors[idx]
            self._apply_color_result(c, add_to_history=False)
            self._copy_text(c.name().upper(), "HEX скопирован")

    def _copy_last_rgb(self) -> None:
        c = self._last_color
        self._copy_text(f"rgb({c.red()}, {c.green()}, {c.blue()})", "RGB скопирован")

    def _start_ocr_capture(self) -> None:
        def _launch() -> None:
            sel = _RegionSelectorOverlay("Выделите область с текстом для распознавания")
            self._active_overlay = sel
            sel.region_selected.connect(self._on_ocr_region_selected)
            sel.cancelled.connect(self._restore_panel)
            sel.show()
            sel.raise_()
            sel.activateWindow()

        self._run_with_hidden_panel(_launch)

    def _on_ocr_region_selected(self, _rect: QRect, pixmap: QPixmap) -> None:
        self._restore_panel()
        self._stack.setCurrentIndex(2)
        self._ocr_edit.setPlainText("")
        self._ocr_info.setText("Распознавание...")
        self._status_lbl.setText("OCR...")

        image = pixmap.toImage()

        def _worker() -> None:
            text, err = _run_ocr_on_image(image)
            self._ocr_done.emit(text, err)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_ocr_finished(self, text: str, error: str) -> None:
        if error:
            self._ocr_edit.setPlainText(error)
            self._ocr_info.setText("Ошибка OCR")
            self._status_lbl.setText("Ошибка")
            return

        if not text:
            self._ocr_edit.setPlainText("")
            self._ocr_info.setText("Текст не найден")
            self._status_lbl.setText("Пусто")
            return

        self._ocr_edit.setPlainText(text)
        self._ocr_info.setText(f"Найдено символов: {len(text)}")
        self._copy_text(text, "Текст скопирован")

    def _start_screenshot_capture(self) -> None:
        def _launch() -> None:
            sel = _RegionSelectorOverlay("Выделите область для скриншота")
            self._active_overlay = sel
            sel.region_selected.connect(self._on_screenshot_selected)
            sel.cancelled.connect(self._restore_panel)
            sel.show()
            sel.raise_()
            sel.activateWindow()

        self._run_with_hidden_panel(_launch)

    def _on_screenshot_selected(self, _rect: QRect, pixmap: QPixmap) -> None:
        self._last_screenshot = pixmap
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setPixmap(pixmap)

        preview = pixmap.scaled(
            self._shot_preview.width() - 6,
            self._shot_preview.height() - 6,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._shot_preview.setPixmap(preview)
        self._shot_info.setText(f"{pixmap.width()} × {pixmap.height()} px\nСкопировано в буфер")
        self._stack.setCurrentIndex(3)
        self._status_lbl.setText("Скриншот в буфере")
        self._restore_panel()

    def _copy_last_screenshot(self) -> None:
        if not self._last_screenshot:
            return
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setPixmap(self._last_screenshot)
            self._status_lbl.setText("Скриншот скопирован")

    def _save_last_screenshot(self) -> None:
        if not self._last_screenshot:
            return
        self._captures_dir.mkdir(parents=True, exist_ok=True)
        default_file = self._captures_dir / f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить скриншот",
            str(default_file),
            "PNG изображение (*.png);;JPEG изображение (*.jpg *.jpeg);;WebP (*.webp)",
        )
        if not save_path:
            return
        target = Path(save_path)
        if not target.suffix:
            target = target.with_suffix(".png")
        if self._last_screenshot.save(str(target)):
            self._status_lbl.setText("Сохранено на диск")
        else:
            self._status_lbl.setText("Ошибка сохранения")

    def _start_record_capture(self) -> None:
        def _launch() -> None:
            hint = f"Выделите область для записи ({self._record_fmt.upper()})"
            sel = _RegionSelectorOverlay(hint)
            self._active_overlay = sel
            sel.region_selected.connect(self._on_record_region_selected)
            sel.cancelled.connect(self._restore_panel)
            sel.show()
            sel.raise_()
            sel.activateWindow()

        self._run_with_hidden_panel(_launch)

    def _on_record_region_selected(self, global_rect: QRect, _pixmap: QPixmap) -> None:
        self._active_overlay = None
        recorder = _ScreenRecorderSession(
            global_rect,
            self._record_fmt,
            self._captures_dir,
            quality=self._record_quality,
            include_cursor=self._record_cursor,
        )
        self._recorder = recorder
        recorder.finished.connect(self._on_recording_finished)
        recorder.start()

    def _on_recording_finished(self, path_str: str, duration: float, error: str) -> None:
        self._recorder = None
        self._stack.setCurrentIndex(4)

        if error or not path_str:
            self._last_record_path = None
            self._rec_title_lbl.setText("Не удалось записать")
            self._rec_path_lbl.setText(error or "Неизвестная ошибка")
            self._status_lbl.setText("Ошибка записи")
        else:
            p = Path(path_str)
            self._last_record_path = p
            size_kb = max(1, p.stat().st_size // 1024) if p.exists() else 0
            self._rec_title_lbl.setText(f"Сохранено ({duration:.1f} с · {size_kb} КБ)")
            self._rec_path_lbl.setText(p.name)
            self._status_lbl.setText("Запись готова")

        self._restore_panel()

    def _open_captures_folder(self) -> None:
        self._captures_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._captures_dir)))

    def _open_last_record_file(self) -> None:
        if self._last_record_path and self._last_record_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_record_path)))
        else:
            self._open_captures_folder()

    def _copy_text(self, text: str, status: str) -> None:
        clipboard = QApplication.clipboard()
        if clipboard and text:
            clipboard.setText(text)
            self._status_lbl.setText(status)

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
        if self._active_overlay is not None:
            self._active_overlay.close()
            self._active_overlay = None
        if self._recorder is not None:
            self._recorder.abort()
            self._recorder = None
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

    def set_captures_dir(self, captures_dir: Path) -> None:
        self._captures_dir = captures_dir

    def set_record_options(self, quality: str, include_cursor: bool) -> None:
        if quality in RECORD_QUALITY_PRESETS:
            self._record_quality = quality
        self._record_cursor = bool(include_cursor)