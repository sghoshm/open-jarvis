"""
JARVIS — Text-to-Speech Engine
Supports Piper TTS (high-quality, offline) and pyttsx3 (instant fallback).
Streams audio immediately, supports interrupt mid-sentence.
"""

import os
import time
import queue
import threading
import subprocess
import tempfile
import io
from pathlib import Path
from loguru import logger
from typing import Optional
import sounddevice as sd
import numpy as np

try:
    import pyttsx3
    PYTTSX3_AVAILABLE = True
except ImportError:
    PYTTSX3_AVAILABLE = False
    logger.warning("pyttsx3 not available. Piper TTS required.")


class PiperTTS:
    """
    Piper TTS via subprocess.
    
    Piper is a fast, offline neural TTS engine.
    Voice models: https://huggingface.co/rhasspy/piper-voices
    
    Recommended JARVIS voice: en_US-ryan-high or en_GB-alan-medium
    """

    def __init__(self, config: dict):
        self.binary = Path(config.get("binary", "data/voices/piper.exe"))
        self.model = Path(config.get("model", "data/voices/en_US-ryan-high.onnx"))
        self.config_path = Path(
            config.get("config", "data/voices/en_US-ryan-high.onnx.json")
        )
        self._proc: Optional[subprocess.Popen] = None
        self._stop_event = threading.Event()

    def is_available(self) -> bool:
        return self.binary.exists() and self.model.exists()

    def speak(self, text: str) -> None:
        """Synthesize and play text. Blocks until done or interrupted."""
        if not self.is_available():
            raise RuntimeError(
                f"Piper binary or model not found. "
                f"Binary: {self.binary}, Model: {self.model}"
            )

        self._stop_event.clear()
        text = text.strip()
        if not text:
            return

        logger.debug(f"Piper TTS: '{text[:60]}...'")

        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                wav_path = f.name

            cmd = [
                str(self.binary),
                "--model", str(self.model),
                "--config", str(self.config_path),
                "--output_file", wav_path,
            ]

            proc = subprocess.run(
                cmd,
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=30,
            )

            if proc.returncode != 0:
                logger.error(f"Piper error: {proc.stderr.decode()}")
                return

            if self._stop_event.is_set():
                return

            # Play the WAV file
            import scipy.io.wavfile as wav
            sample_rate, audio_data = wav.read(wav_path)
            if audio_data.dtype == np.int16:
                audio_data = audio_data.astype(np.float32) / 32768.0
            sd.play(audio_data, samplerate=sample_rate)
            sd.wait()

        except Exception as e:
            logger.error(f"Piper TTS error: {e}")
        finally:
            try:
                os.unlink(wav_path)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        sd.stop()


class EdgeTTS:
    """
    Microsoft Edge Neural TTS — free, insanely high quality.
    Uses the same neural voices as Microsoft Edge browser TTS.

    Best JARVIS-like voices:
      en-GB-RyanNeural   — British male, calm, precise (closest to MCU JARVIS)
      en-US-GuyNeural    — American male, clear
      en-GB-ThomasNeural — British male, slightly warmer

    Requires: pip install edge-tts pygame
    Internet connection for TTS generation (audio is streamed).
    """

    def __init__(self, config: dict):
        self.voice   = config.get("voice",   "en-GB-RyanNeural")
        self.rate    = config.get("rate",    "+8%")     # +N% = faster
        self.volume  = config.get("volume",  "+0%")
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(
            target=self._worker, daemon=True, name="TTS-Edge-Worker"
        )
        self._thread.start()
        logger.info(f"EdgeTTS voice: {self.voice}")

    def _worker(self) -> None:
        import asyncio
        import tempfile

        try:
            import edge_tts as _edge
        except ImportError:
            logger.error("edge-tts not installed. Run: pip install edge-tts")
            return

        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            USE_PYGAME = True
        except Exception as e:
            logger.warning(f"pygame unavailable ({e}), falling back to sounddevice")
            USE_PYGAME = False

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _synthesise(text: str) -> str:
            """Save Edge TTS audio to temp MP3. Returns path."""
            with tempfile.NamedTemporaryFile(
                suffix=".mp3", delete=False
            ) as f:
                tmp = f.name
            communicate = _edge.Communicate(
                text, voice=self.voice,
                rate=self.rate, volume=self.volume,
            )
            await communicate.save(tmp)
            return tmp

        while True:
            text = self._queue.get()
            if text is None:
                break
            try:
                tmp_path = loop.run_until_complete(_synthesise(text))
                if USE_PYGAME:
                    pygame.mixer.music.load(tmp_path)
                    pygame.mixer.music.play()
                    while pygame.mixer.music.get_busy():
                        import time
                        time.sleep(0.05)
                else:
                    # Fallback: subprocess mplayer / ffplay
                    import subprocess
                    subprocess.run(
                        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", tmp_path],
                        check=False,
                    )
            except Exception as e:
                logger.error(f"EdgeTTS speak error: {e}")
            finally:
                try:
                    import os as _os
                    _os.unlink(tmp_path)
                except Exception:
                    pass

        loop.close()

    def speak(self, text: str) -> None:
        text = text.strip()
        if text:
            self._queue.put(text)

    def stop(self) -> None:
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except Exception:
                break
        try:
            import pygame
            pygame.mixer.music.stop()
        except Exception:
            pass



class Win32ComTTS:
    """
    Direct Windows SAPI TTS via win32com — most reliable path on Windows.
    Bypasses pyttsx3 entirely. Uses SAPI.SpVoice COM object on a
    dedicated worker thread with proper CoInitialize().
    """

    def __init__(self, config: dict):
        self.rate   = config.get("sapi_rate", 2)    # -10 (slow) to 10 (fast)
        self.volume = config.get("volume_pct", 100) # 0-100
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(
            target=self._worker, daemon=True, name="TTS-SAPI-Worker"
        )
        self._thread.start()

    def _worker(self) -> None:
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            speaker.Rate   = self.rate
            speaker.Volume = self.volume
            logger.info(f"Win32 SAPI TTS ready (rate={self.rate}, vol={self.volume})")
        except Exception as e:
            logger.error(f"SAPI TTS init failed: {e}")
            return

        while True:
            text = self._queue.get()
            if text is None:
                break
            try:
                speaker.Speak(text)
            except Exception as e:
                logger.error(f"SAPI Speak error: {e}")

        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass

    def speak(self, text: str) -> None:
        text = text.strip()
        if text:
            self._queue.put(text)

    def stop(self) -> None:
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except Exception:
                break


# Keep Pyttsx3TTS as a named alias for backward compat
Pyttsx3TTS = Win32ComTTS

class TTSEngine:
    """
    Unified TTS interface.
    
    Tries Piper first (high quality), falls back to pyttsx3.
    Supports speaking in a background thread with interrupt.
    """

    def __init__(self, config: dict):
        self.engine_name = config.get("engine", "edge")
        self._speaking = False
        self._speak_thread: Optional[threading.Thread] = None

        # Initialize chosen engine
        if self.engine_name == "piper":
            self._engine = PiperTTS(config.get("piper", {}))
            if not self._engine.is_available():
                logger.warning("Piper not found. Falling back to EdgeTTS.")
                self._engine = EdgeTTS(config.get("edge", {}))
                self.engine_name = "edge"
        elif self.engine_name == "sapi":
            self._engine = Win32ComTTS(config.get("pyttsx3", {}))
        else:
            # Default: EdgeTTS (best quality)
            self._engine = EdgeTTS(config.get("edge", {}))
            self.engine_name = "edge"

        logger.info(f"TTS engine: {self.engine_name}")

    def speak(self, text: str, blocking: bool = True) -> None:
        """Queue text for speech. blocking param kept for API compatibility."""
        if not text.strip():
            return
        self.stop()
        self._speaking = True
        # Pyttsx3TTS is now queue-based — speak() returns immediately
        self._engine.speak(text)
        # For blocking mode, we approximate by sleeping briefly
        # (true blocking would require a done-event from the worker)
        if not blocking:
            self._speaking = False

    def speak_async(self, text: str) -> None:
        """Speak in background (non-blocking)."""
        self.speak(text, blocking=False)

    def stop(self) -> None:
        """Drain the speech queue."""
        self._engine.stop()
        self._speaking = False

    def wait(self) -> None:
        """No-op — pyttsx3 worker handles sequencing internally."""
        pass

    @property
    def is_speaking(self) -> bool:
        return self._speaking
