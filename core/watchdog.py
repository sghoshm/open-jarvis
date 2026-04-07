"""
JARVIS — Process Watchdog
Monitors the main JARVIS process and revives it on crash.
Run this as the top-level process so JARVIS self-heals.
"""

import sys
import os
import time
import subprocess
import threading
from pathlib import Path
from loguru import logger


class Watchdog:
    """
    Monitors a subprocess and restarts it on exit/crash.
    
    Usage (as standalone script):
        python -m core.watchdog
    
    Or integrated: watchdog wraps main.py and restarts it
    if it exits unexpectedly.
    """

    def __init__(
        self,
        command: list[str],
        cwd: str | Path,
        restart_delay_s: float = 5.0,
        max_restarts: int = 10,
        restart_window_s: float = 60.0,
    ):
        self.command = command
        self.cwd = str(cwd)
        self.restart_delay_s = restart_delay_s
        self.max_restarts = max_restarts
        self.restart_window_s = restart_window_s
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._restart_times: list[float] = []

    def _count_recent_restarts(self) -> int:
        now = time.time()
        self._restart_times = [
            t for t in self._restart_times
            if now - t < self.restart_window_s
        ]
        return len(self._restart_times)

    def run(self) -> None:
        logger.info(f"Watchdog started for: {' '.join(self.command)}")

        while not self._stop.is_set():
            logger.info("Starting JARVIS process...")
            self._proc = subprocess.Popen(
                self.command,
                cwd=self.cwd,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )

            retcode = self._proc.wait()

            if self._stop.is_set():
                break

            if retcode == 0:
                logger.info("JARVIS exited cleanly (code 0). Watchdog stopping.")
                break

            recent = self._count_recent_restarts()
            if recent >= self.max_restarts:
                logger.error(
                    f"JARVIS crashed {recent} times in {self.restart_window_s}s. "
                    "Watchdog giving up — check logs."
                )
                break

            self._restart_times.append(time.time())
            logger.warning(
                f"JARVIS exited with code {retcode}. "
                f"Restarting in {self.restart_delay_s}s "
                f"(attempt {recent + 1}/{self.max_restarts})..."
            )
            time.sleep(self.restart_delay_s)

        logger.info("Watchdog stopped.")

    def stop(self) -> None:
        self._stop.set()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()


def main() -> None:
    """Run JARVIS under watchdog supervision."""
    root = Path(__file__).parent.parent

    from loguru import logger
    logger.remove()
    logger.add(
        root / "data" / "logs" / "watchdog.log",
        rotation="5 MB",
        level="DEBUG",
    )
    logger.add(sys.stderr, level="INFO")

    python = sys.executable
    jarvis_main = str(root / "main.py")

    watchdog = Watchdog(
        command=[python, jarvis_main, "--mode", "daemon"],
        cwd=root,
        restart_delay_s=5.0,
        max_restarts=10,
        restart_window_s=120.0,
    )

    try:
        watchdog.run()
    except KeyboardInterrupt:
        watchdog.stop()
        print("\nWatchdog stopped by user.")


if __name__ == "__main__":
    main()
