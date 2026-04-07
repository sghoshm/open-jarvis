"""
JARVIS — Alt+Z Glassmorphism Overlay
Frameless, always-on-top, translucent HUD overlay.

Design:
  - Dark glassmorphism panel with gradient border
  - Animated waveform when listening
  - Streaming text display as LLM generates
  - Three quick-action buttons: Voice | Clipboard | Screenshot
  - Fades in/out with smooth animation via setWindowOpacity()
  - Escape = dismiss, Enter = submit

NOTE: Uses setWindowOpacity() for fade — NOT QGraphicsOpacityEffect.
      On Windows, QGraphicsOpacityEffect + WA_TranslucentBackground
      causes the paintEvent background to be completely invisible.
"""

import math
import threading
from typing import Optional, Callable
from loguru import logger

try:
    from PyQt6.QtWidgets import (
        QApplication, QWidget, QVBoxLayout, QHBoxLayout,
        QLineEdit, QPushButton, QLabel,
    )
    from PyQt6.QtCore import (
        Qt, QTimer, QPropertyAnimation, QEasingCurve,
        pyqtSignal, QObject, QRectF,
    )
    from PyQt6.QtGui import (
        QPainter, QColor, QPen, QBrush, QFont,
        QLinearGradient, QPainterPath, QKeyEvent,
    )
    QT_OK = True
except ImportError:
    QT_OK = False


# ── Waveform Widget ──────────────────────────────────────────────
class WaveformWidget(QWidget):
    """Animated sine-wave audio visualizer shown while listening."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._phase = 0.0
        self._amplitude = 0.0
        self._target_amplitude = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        # Use a single-shot restart pattern to avoid cross-thread timer warnings
        self._timer.start(33)  # ~30 fps — always running, amplitude handles visibility

    def set_active(self, active: bool) -> None:
        self._target_amplitude = 1.0 if active else 0.0

    def _tick(self) -> None:
        try:
            self._phase += 0.18
            self._amplitude += (self._target_amplitude - self._amplitude) * 0.12
            self.update()
        except Exception:
            pass

    def paintEvent(self, event) -> None:
        if self._amplitude < 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx = h // 2
        num_bars = 28
        spacing = w / num_bars
        for i in range(num_bars):
            x = int(i * spacing + spacing / 2)
            bar_h = int(
                (math.sin(self._phase + i * 0.45) * 0.5 + 0.5)
                * cx * 0.85 * self._amplitude
                * (1.0 + 0.4 * math.sin(i * 0.9))
            )
            bar_h = max(2, bar_h)
            t = i / num_bars
            r = int(20 + 80 * t)
            g = int(180 - 20 * t)
            b = 255
            alpha = int(210 * self._amplitude)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(r, g, b, alpha)))
            painter.drawRoundedRect(x - 2, cx - bar_h, 4, bar_h * 2, 2, 2)
        painter.end()


# ── Response Display ─────────────────────────────────────────────
class ResponseDisplay(QLabel):
    """Streams response tokens with auto-truncation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumHeight(0)
        self.setMaximumHeight(110)
        self.setStyleSheet("""
            QLabel {
                color: #C8D8FF;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 13px;
                line-height: 1.5;
                background: transparent;
                border: none;
                padding: 2px 0;
            }
        """)
        self._full_text = ""

    def clear_response(self) -> None:
        self._full_text = ""
        self.setText("")
        self.setMaximumHeight(0)

    def append_token(self, token: str) -> None:
        self._full_text += token
        display = self._full_text[-500:] if len(self._full_text) > 500 else self._full_text
        self.setText(display)
        self.setMaximumHeight(110)

    def set_response(self, text: str) -> None:
        self._full_text = text
        display = text[-500:] if len(text) > 500 else text
        self.setText(display)
        self.setMaximumHeight(110)


# ── Overlay Signals (for cross-thread calls) ─────────────────────
class _OverlaySignals(QObject):
    show_sig     = pyqtSignal()
    hide_sig     = pyqtSignal()
    toggle_sig   = pyqtSignal()   # ← new: safe toggle from any thread
    token_sig    = pyqtSignal(str)
    state_sig    = pyqtSignal(str)
    response_sig = pyqtSignal(str)


# ── Main Overlay Window ──────────────────────────────────────────
class JarvisOverlay(QWidget):
    """
    Glassmorphism floating overlay window.

    Always-on-top, frameless, dark semi-transparent panel.
    Uses setWindowOpacity() for fade animation (NOT QGraphicsOpacityEffect).
    """

    def __init__(
        self,
        config: dict,
        on_submit:     Optional[Callable[[str], None]] = None,
        on_voice:      Optional[Callable] = None,
        on_clipboard:  Optional[Callable] = None,
        on_screenshot: Optional[Callable] = None,
    ):
        super().__init__()
        cfg = config.get("overlay", {})
        self._w          = cfg.get("width",    480)
        self._h          = cfg.get("height",   220)
        self._position   = cfg.get("position", "center")
        self._max_opacity= cfg.get("opacity",  0.95)
        self._on_submit     = on_submit
        self._on_voice      = on_voice
        self._on_clipboard  = on_clipboard
        self._on_screenshot = on_screenshot
        self._is_visible = False

        # ── Window flags FIRST, before any child widget creation ──
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self._w, self._h)
        self.setWindowOpacity(0.0)          # start fully transparent

        # ── Build child widgets ───────────────────────────────────
        self._build_ui()

        # ── Fade animation (windowOpacity, not QGraphicsOpacityEffect) ──
        self._fade = QPropertyAnimation(self, b"windowOpacity")
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.setDuration(160)

        # ── Thread-safe signals ───────────────────────────────────
        self._sig = _OverlaySignals()
        self._sig.show_sig.connect(self.show_animated)
        self._sig.hide_sig.connect(self.hide_animated)
        self._sig.toggle_sig.connect(self.toggle)     # ← runs toggle on Qt thread
        self._sig.token_sig.connect(self._response_display.append_token)
        self._sig.state_sig.connect(self._set_state_ui)
        self._sig.response_sig.connect(self._response_display.set_response)

        self.hide()

    # ── UI construction ──────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(8)

        # -- Header --
        hdr = QHBoxLayout()
        hdr.setSpacing(8)

        self._dot = QLabel("◉")
        self._dot.setFixedWidth(18)
        self._dot.setStyleSheet("color:#42A5F5; font-size:14px; font-weight:bold; background:transparent;")
        hdr.addWidget(self._dot)

        lbl = QLabel("J A R V I S")
        lbl.setStyleSheet(
            "color:#7EC8E3; font-family:Consolas; font-size:12px; "
            "font-weight:bold; letter-spacing:4px; background:transparent;"
        )
        hdr.addWidget(lbl)
        hdr.addStretch()

        self._state_label = QLabel("ready")
        self._state_label.setStyleSheet(
            "color:#37474F; font-family:Consolas; font-size:11px; background:transparent;"
        )
        hdr.addWidget(self._state_label)
        root.addLayout(hdr)

        # -- Waveform --
        self._waveform = WaveformWidget(self)
        root.addWidget(self._waveform)

        # -- Response area (hidden until there's content) --
        self._response_display = ResponseDisplay(self)
        self._response_display.clear_response()   # starts at height 0
        root.addWidget(self._response_display)

        # -- Input --
        self._input = QLineEdit()
        self._input.setPlaceholderText("Type or speak your command...")
        self._input.setStyleSheet("""
            QLineEdit {
                background: rgba(255,255,255, 0.07);
                border: 1px solid rgba(80,140,255, 0.30);
                border-radius: 8px;
                color: #E4EDFF;
                font-family: Consolas, monospace;
                font-size: 13px;
                padding: 7px 12px;
                selection-background-color: rgba(66,165,245,0.35);
            }
            QLineEdit:focus {
                border: 1px solid rgba(80,140,255, 0.65);
                background: rgba(255,255,255, 0.10);
            }
        """)
        self._input.returnPressed.connect(self._handle_submit)
        root.addWidget(self._input)

        # -- Quick action buttons --
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        btn_style = """
            QPushButton {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(80,140,255,0.20);
                border-radius: 6px;
                color: #546E8A;
                font-family: Consolas;
                font-size: 11px;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background: rgba(66,165,245,0.15);
                border: 1px solid rgba(66,165,245,0.45);
                color: #90CAF9;
            }
            QPushButton:pressed { background: rgba(66,165,245,0.28); }
        """
        for label, slot in [
            ("🎤 Voice",      self._handle_voice),
            ("📋 Clipboard",  self._handle_clipboard),
            ("📸 Screenshot", self._handle_screenshot),
        ]:
            b = QPushButton(label)
            b.setStyleSheet(btn_style)
            b.clicked.connect(slot)
            btn_row.addWidget(b)
        root.addLayout(btn_row)

    # ── Custom paint (glassmorphism) ─────────────────────────────
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        W, H = self.width(), self.height()
        radius = 14

        # Clipping path
        path = QPainterPath()
        path.addRoundedRect(0, 0, W, H, radius, radius)
        p.setClipPath(path)

        # ① Solid dark base — this is what was missing before
        p.fillPath(path, QColor(10, 15, 35, 242))

        # ② Top gradient wash
        top_grad = QLinearGradient(0, 0, 0, H * 0.5)
        top_grad.setColorAt(0.0, QColor(40, 70, 140, 35))
        top_grad.setColorAt(1.0, QColor(0,  0,   0,  0))
        p.fillPath(path, QBrush(top_grad))

        # ③ Border glow
        p.setClipping(False)
        border = QLinearGradient(0, 0, W, H)
        border.setColorAt(0.0, QColor(70, 130, 255, 100))
        border.setColorAt(0.5, QColor( 0, 180, 255,  45))
        border.setColorAt(1.0, QColor(70,  70, 180,  70))
        p.setPen(QPen(QBrush(border), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1.0, H - 1.0), float(radius), float(radius))

        # ④ Top accent line
        accent = QLinearGradient(0, 0, W, 0)
        accent.setColorAt(0.0, QColor(0,   0,   0, 0))
        accent.setColorAt(0.25,QColor(60, 140, 255, 200))
        accent.setColorAt(0.75,QColor(60, 140, 255, 200))
        accent.setColorAt(1.0, QColor(0,   0,   0, 0))
        p.setPen(QPen(QBrush(accent), 1.5))
        p.drawLine(radius, 1, W - radius, 1)

        p.end()

    # ── Window management ────────────────────────────────────────
    def _position_window(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        if self._position == "top-right":
            x, y = geo.right() - self._w - 20, geo.top() + 20
        elif self._position == "top-left":
            x, y = geo.left() + 20, geo.top() + 20
        else:  # center
            x = geo.center().x() - self._w // 2
            y = geo.center().y() - self._h // 2
        self.move(x, y)

    def show_animated(self) -> None:
        if self._is_visible:
            self.raise_()
            self._input.setFocus()
            return
        self._position_window()
        self._response_display.clear_response()
        self._input.clear()
        self._is_visible = True
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(self._max_opacity)
        self._fade.start()
        self._input.setFocus()
        self._set_state_ui("ready")

    def hide_animated(self) -> None:
        if not self._is_visible:
            return
        self._is_visible = False
        self._waveform.set_active(False)
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)

        def _done():
            self.hide()
            try:
                self._fade.finished.disconnect(_done)
            except Exception:
                pass

        self._fade.finished.connect(_done)
        self._fade.start()

    def toggle(self) -> None:
        if self._is_visible:
            self.hide_animated()
        else:
            self.show_animated()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide_animated()
        else:
            super().keyPressEvent(event)

    # ── Input handlers ───────────────────────────────────────────
    def _handle_submit(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self._response_display.clear_response()
        self._set_state_ui("processing...")
        if self._on_submit:
            threading.Thread(target=self._on_submit, args=(text,), daemon=True).start()

    def _handle_voice(self) -> None:
        self._set_state_ui("listening...")
        self._waveform.set_active(True)
        if self._on_voice:
            threading.Thread(target=self._on_voice, daemon=True).start()

    def _handle_clipboard(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self._input.setText(text[:300])
            self._input.setFocus()

    def _handle_screenshot(self) -> None:
        if self._on_screenshot:
            self.hide_animated()
            QTimer.singleShot(400, self._on_screenshot)

    # ── State UI ─────────────────────────────────────────────────
    def _set_state_ui(self, state: str) -> None:
        colors = {
            "ready":         ("#37474F", "#42A5F5"),
            "listening...":  ("#42A5F5", "#42A5F5"),
            "processing...": ("#66BB6A", "#66BB6A"),
            "speaking...":   ("#29B6F6", "#29B6F6"),
            "error":         ("#EF5350", "#EF5350"),
        }
        txt_c, dot_c = colors.get(state, ("#37474F", "#42A5F5"))
        self._state_label.setText(state)
        self._state_label.setStyleSheet(
            f"color:{txt_c}; font-family:Consolas; font-size:11px; background:transparent;"
        )
        self._dot.setStyleSheet(
            f"color:{dot_c}; font-size:14px; font-weight:bold; background:transparent;"
        )
        self._waveform.set_active("listen" in state)

    # ── Thread-safe public API ───────────────────────────────────
    def show_from_thread(self)           -> None: self._sig.show_sig.emit()
    def hide_from_thread(self)           -> None: self._sig.hide_sig.emit()
    def toggle_from_thread(self)         -> None: self._sig.toggle_sig.emit()   # ← use this from hotkeys
    def stream_token(self, t: str)       -> None: self._sig.token_sig.emit(t)
    def set_state_from_thread(self, s)   -> None: self._sig.state_sig.emit(s)
    def set_response_from_thread(self, t)-> None: self._sig.response_sig.emit(t)
