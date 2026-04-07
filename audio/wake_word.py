"""
JARVIS — Wake Word Detection
Uses OpenWakeWord to detect "hey jarvis" with near-zero CPU overhead.
Runs in a background thread and signals the main daemon to start listening.
"""

import threading
import time
import queue
import numpy as np
from loguru import logger
from typing import Callable, Optional

try:
    import pyaudio
    PYAUDIO_OK = True
except ImportError:
    PYAUDIO_OK = False

try:
    from openwakeword.model import Model as OWWModel
    OWW_OK = True
except ImportError:
    OWW_OK = False
    logger.warning("openwakeword not installed. Wake word detection disabled.")


class WakeWordDetector:
    """
    Always-listening wake word detector using OpenWakeWord.
    
    Runs on a dedicated thread at very low CPU (< 1%).
    When "hey jarvis" is detected, fires the on_detected callback.
    
    Model: hey_jarvis (pre-trained, no API key, no fine-tuning needed)
    """

    SAMPLE_RATE = 16000
    CHUNK_SIZE = 1280          # ~80ms at 16kHz — OWW optimal chunk size
    FORMAT = pyaudio.paInt16 if PYAUDIO_OK else None
    CHANNELS = 1

    def __init__(self, config: dict, on_detected: Optional[Callable] = None):
        self.model_name = config.get("model", "hey_jarvis")
        self.threshold = config.get("threshold", 0.5)
        self.cooldown_s = config.get("cooldown_s", 2)
        self.on_detected = on_detected
        self.enabled = config.get("enabled", True)

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_trigger = 0.0
        self._oww_model: Optional["OWWModel"] = None

        self._detection_queue: queue.Queue = queue.Queue()

    def _load_model(self) -> bool:
        if not OWW_OK:
            logger.error("openwakeword not installed. Run: pip install openwakeword")
            return False
        try:
            logger.info(f"Loading OpenWakeWord model: {self.model_name}")

            # Auto-download models if not present (first-time setup)
            import openwakeword
            from pathlib import Path
            model_dir = Path(openwakeword.__file__).parent / "resources" / "models"
            model_file = model_dir / f"{self.model_name}_v0.1.onnx"
            if not model_file.exists():
                logger.info("Wake word model not found — downloading (one-time, ~10MB)...")
                try:
                    openwakeword.utils.download_models()
                    logger.info("Wake word models downloaded.")
                except Exception as dl_err:
                    logger.warning(f"Auto-download failed: {dl_err}. Trying direct load anyway...")

            self._oww_model = OWWModel(
                wakeword_models=[self.model_name],
                inference_framework="onnx",
            )
            logger.info(f"Wake word model loaded: '{self.model_name}'")
            return True
        except Exception as e:
            logger.error(f"Failed to load wake word model: {e}")
            logger.warning("Wake word detection disabled — JARVIS will still work via Alt+Z overlay.")
            return False

    def _listen_loop(self) -> None:
        if not PYAUDIO_OK:
            logger.error("pyaudio not available — wake word detection cannot start.")
            return

        if not self._load_model():
            return

        pa = pyaudio.PyAudio()
        stream = pa.open(
            format=self.FORMAT,
            channels=self.CHANNELS,
            rate=self.SAMPLE_RATE,
            input=True,
            frames_per_buffer=self.CHUNK_SIZE,
        )

        logger.info(
            f"Wake word detector running — say '{self.model_name.replace('_', ' ')}'"
        )

        try:
            while self._running:
                chunk = stream.read(self.CHUNK_SIZE, exception_on_overflow=False)
                audio_array = np.frombuffer(chunk, dtype=np.int16)

                # OWW expects float32 in [-1, 1]
                audio_float = audio_array.astype(np.float32) / 32768.0

                # Run inference
                try:
                    predictions = self._oww_model.predict(audio_float)
                except Exception as e:
                    logger.debug(f"OWW inference error: {e}")
                    continue

                # Check scores
                for model_name, score in predictions.items():
                    if score >= self.threshold:
                        now = time.time()
                        if now - self._last_trigger >= self.cooldown_s:
                            self._last_trigger = now
                            logger.info(
                                f"Wake word detected: '{model_name}' "
                                f"(score={score:.3f})"
                            )
                            self._detection_queue.put({
                                "model": model_name,
                                "score": score,
                                "timestamp": now,
                            })
                            if self.on_detected:
                                try:
                                    self.on_detected()
                                except Exception as e:
                                    logger.error(f"Wake word callback error: {e}")

        except Exception as e:
            logger.error(f"Wake word listener error: {e}")
        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()
            logger.info("Wake word detector stopped.")

    def start(self) -> None:
        if not self.enabled:
            logger.info("Wake word detection disabled in config.")
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._listen_loop,
            daemon=True,
            name="WakeWordDetector",
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    def wait_for_detection(self, timeout: Optional[float] = None) -> Optional[dict]:
        """Block until wake word detected, return detection info dict."""
        try:
            return self._detection_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    @property
    def is_running(self) -> bool:
        return self._running and (self._thread is not None) and self._thread.is_alive()
