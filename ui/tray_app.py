"""
JARVIS — System Tray Icon
PyQt6 QSystemTrayIcon with animated state indicators.
Color states:
  Gray   = Idle
  Blue   = Listening
  Green  = Processing
  Red    = Error
"""

import sys
import threading
from pathlib import Path
from typing import Optional, Callable
from loguru import logger

try:
    from PyQt6.QtWidgets import (
        QApplication, QSystemTrayIcon, QMenu, QWidget
    )
    from PyQt6.QtGui import (
        QIcon, QPixmap, QPainter, QColor, QBrush,
        QPen, QRadialGradient, QFont
    )
    from PyQt6.QtCore import Qt, QTimer, QSize, pyqtSignal, QObject
    QT_OK = True
except ImportError:
    QT_OK = False
    logger.warning("PyQt6 not installed. Tray icon disabled.")


# ── State colors ────────────────────────────────────────────────
STATE_COLORS = {
    "idle":       ("#4A4A6A", "#6A6A9A"),   # muted purple-gray
    "listening":  ("#1565C0", "#42A5F5"),   # blue
    "processing": ("#1B5E20", "#66BB6A"),   # green
    "speaking":   ("#0D47A1", "#29B6F6"),   # light blue
    "error":      ("#B71C1C", "#EF5350"),   # red
}


def _make_icon(state: str, size: int = 64) -> "QPixmap":
    """Draw a circular tray icon for the given state."""
    outer_color, inner_color = STATE_COLORS.get(state, STATE_COLORS["idle"])

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Radial gradient: inner bright, outer dark
    center = size / 2
    grad = QRadialGradient(center, center, center * 0.9)
    grad.setColorAt(0.0, QColor(inner_color))
    grad.setColorAt(1.0, QColor(outer_color))

    painter.setBrush(QBrush(grad))
    painter.setPen(QPen(QColor(outer_color).darker(150), 1.5))
    margin = 4
    painter.drawEllipse(margin, margin, size - 2 * margin, size - 2 * margin)

    # Draw "J" letter in center
    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Consolas", int(size * 0.35), QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "J")

    painter.end()
    return pixmap


class TraySignals(QObject):
    show_overlay = pyqtSignal()
    quit_requested = pyqtSignal()
    restart_requested = pyqtSignal()


class JarvisTray:
    """
    System tray icon for JARVIS.
    Must be created and managed on the Qt main thread.
    """

    STATE_TOOLTIPS = {
        "idle":       "JARVIS — Idle (say 'Hey Jarvis' or press Alt+Z)",
        "listening":  "JARVIS — Listening...",
        "processing": "JARVIS — Processing...",
        "speaking":   "JARVIS — Speaking...",
        "error":      "JARVIS — Error (check logs)",
    }

    def __init__(
        self,
        app: "QApplication",
        on_show_overlay: Optional[Callable] = None,
        on_quit: Optional[Callable] = None,
        on_restart: Optional[Callable] = None,
    ):
        if not QT_OK:
            raise RuntimeError("PyQt6 not installed.")

        self._app = app
        self._on_show_overlay = on_show_overlay
        self._on_quit = on_quit
        self._on_restart = on_restart
        self._state = "idle"

        # Cache icons for all states
        self._icons = {s: QIcon(_make_icon(s)) for s in STATE_COLORS}

        # Create tray icon
        self._tray = QSystemTrayIcon()
        self._tray.setIcon(self._icons["idle"])
        self._tray.setToolTip(self.STATE_TOOLTIPS["idle"])
        self._tray.setVisible(True)

        # Context menu
        self._menu = QMenu()
        self._build_menu()
        self._tray.setContextMenu(self._menu)

        # Double-click = show overlay
        self._tray.activated.connect(self._on_tray_activated)

        # Animation timer (pulsing for active states)
        self._anim_timer = QTimer()
        self._anim_timer.timeout.connect(self._animate)
        self._anim_step = 0

        logger.info("System tray icon initialized.")

    def _build_menu(self) -> None:
        self._menu.clear()

        # Status header (disabled, just label)
        status_action = self._menu.addAction("◉  JARVIS  [idle]")
        status_action.setEnabled(False)
        self._status_action = status_action

        self._menu.addSeparator()
        self._menu.addAction("Open Overlay (Alt+Z)", self._handle_overlay)
        self._menu.addSeparator()
        self._menu.addAction("View Logs", self._open_logs)
        self._menu.addAction("Restart JARVIS", self._handle_restart)
        self._menu.addSeparator()
        self._menu.addAction("Exit JARVIS", self._handle_quit)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._handle_overlay()

    def _handle_overlay(self) -> None:
        if self._on_show_overlay:
            self._on_show_overlay()

    def _handle_quit(self) -> None:
        self._tray.setVisible(False)
        if self._on_quit:
            self._on_quit()
        self._app.quit()

    def _handle_restart(self) -> None:
        if self._on_restart:
            self._on_restart()

    def _open_logs(self) -> None:
        import subprocess
        log_path = Path("data/logs/jarvis.log").resolve()
        subprocess.Popen(["notepad.exe", str(log_path)])

    def _animate(self) -> None:
        """Pulse icon brightness for active states."""
        self._anim_step = (self._anim_step + 1) % 20
        # Simple on/off blink every 10 frames
        icon = self._icons[self._state]
        if self._anim_step < 10:
            self._tray.setIcon(icon)
        else:
            self._tray.setIcon(self._icons["idle"])

    def set_state(self, state: str) -> None:
        """Update tray icon to reflect JARVIS state."""
        state = state.lower()
        if state not in STATE_COLORS:
            state = "idle"

        self._state = state
        self._tray.setIcon(self._icons[state])
        self._tray.setToolTip(self.STATE_TOOLTIPS.get(state, "JARVIS"))

        # Update menu status label
        if hasattr(self, "_status_action"):
            label_map = {
                "idle":       "◉  JARVIS  [idle]",
                "listening":  "🎤 JARVIS  [listening...]",
                "processing": "⚙  JARVIS  [processing...]",
                "speaking":   "🔊 JARVIS  [speaking...]",
                "error":      "✗  JARVIS  [error]",
            }
            self._status_action.setText(label_map.get(state, "JARVIS"))

        # Start/stop animation
        if state in ("listening", "speaking"):
            if not self._anim_timer.isActive():
                self._anim_timer.start(200)
        else:
            self._anim_timer.stop()
            self._tray.setIcon(self._icons[state])

    def notify(self, title: str, message: str, duration_ms: int = 3000) -> None:
        """Show a balloon/toast notification."""
        self._tray.showMessage(
            title, message,
            QSystemTrayIcon.MessageIcon.Information,
            duration_ms,
        )
