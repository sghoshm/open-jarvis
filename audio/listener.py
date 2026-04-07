"""
JARVIS — Audio Listener
Captures microphone input with WebRTC VAD (Voice Activity Detection).
Returns complete speech utterances as raw PCM bytes.
"""

import io
import time
import threading
import collections
import numpy as np
import pyaudio
import webrtcvad
from loguru import logger
from typing import Optional, Generator


class AudioListener:
    """
    Always-on microphone listener with Voice Activity Detection.
    
    Streams audio from the default microphone, uses WebRTC VAD to 
    detect speech boundaries, and yields complete utterances as 
    PCM audio bytes ready for Whisper transcription.
    """

    SAMPLE_RATE = 16000      # Hz — required by VAD and Whisper
    CHANNELS = 1
    FORMAT = pyaudio.paInt16
    BYTES_PER_SAMPLE = 2

    def __init__(self, config: dict):
        self.config = config
        self.sample_rate = config.get("sample_rate", self.SAMPLE_RATE)
        self.chunk_ms = config.get("chunk_duration_ms", 30)  # 10, 20, or 30 ms
        self.vad_level = config.get("vad_aggressiveness", 2)  # 0-3
        self.silence_timeout_ms = config.get("silence_timeout_ms", 1200)
        self.max_recording_s = config.get("max_recording_s", 30)
        self.noise_gate_db = config.get("noise_gate_db", -40)

        # Chunk size in frames
        self.chunk_frames = int(self.sample_rate * self.chunk_ms / 1000)
        self.chunk_bytes = self.chunk_frames * self.BYTES_PER_SAMPLE

        # Silence detection: how many silent chunks = end of utterance
        self.silence_chunks = int(self.silence_timeout_ms / self.chunk_ms)

        self._vad = webrtcvad.Vad(self.vad_level)
        self._pa = None
        self._stream = None
        self._stop_event = threading.Event()
        self._listening = False

        logger.debug(
            f"AudioListener init: {self.chunk_ms}ms chunks, "
            f"VAD level {self.vad_level}, "
            f"silence after {self.silence_chunks} chunks"
        )

    def _rms_db(self, audio_chunk: bytes) -> float:
        """Compute RMS dB level of audio chunk."""
        samples = np.frombuffer(audio_chunk, dtype=np.int16).astype(np.float32)
        if len(samples) == 0:
            return -100.0
        rms = np.sqrt(np.mean(samples ** 2))
        if rms < 1:
            return -100.0
        return 20 * np.log10(rms / 32768.0)

    def _open_stream(self) -> None:
        self._pa = pyaudio.PyAudio()
        self._stream = self._pa.open(
            format=self.FORMAT,
            channels=self.CHANNELS,
            rate=self.sample_rate,
            input=True,
            frames_per_buffer=self.chunk_frames,
        )
        logger.info("Microphone stream opened.")

    def _close_stream(self) -> None:
        if self._stream:
            self._stream.stop_stream()
            self._stream.close()
        if self._pa:
            self._pa.terminate()
        logger.info("Microphone stream closed.")

    def listen_once(self) -> Optional[bytes]:
        """
        Block until a complete speech utterance is captured.
        Returns raw PCM bytes (16kHz, 16-bit, mono) or None on error.
        """
        if self._stream is None:
            self._open_stream()

        logger.debug("Waiting for speech...")

        # Ring buffer: keep pre-speech audio so we don't cut the beginning
        pre_buffer = collections.deque(maxlen=10)  # ~300ms of pre-speech
        voiced_frames = []
        silent_chunks = 0
        in_speech = False
        start_time = None

        try:
            while not self._stop_event.is_set():
                chunk = self._stream.read(self.chunk_frames, exception_on_overflow=False)

                # Noise gate
                if self._rms_db(chunk) < self.noise_gate_db:
                    if not in_speech:
                        pre_buffer.append(chunk)
                    continue

                # VAD decision
                try:
                    is_speech = self._vad.is_speech(chunk, self.sample_rate)
                except Exception:
                    is_speech = False

                if is_speech:
                    if not in_speech:
                        logger.debug("Speech started.")
                        in_speech = True
                        start_time = time.time()
                        # Include pre-speech buffer to avoid clipping start
                        voiced_frames.extend(pre_buffer)
                    voiced_frames.append(chunk)
                    silent_chunks = 0
                else:
                    if in_speech:
                        silent_chunks += 1
                        voiced_frames.append(chunk)  # keep trailing silence

                        if silent_chunks >= self.silence_chunks:
                            logger.debug(
                                f"Speech ended after "
                                f"{time.time() - start_time:.1f}s"
                            )
                            break

                        # Max recording safety
                        if time.time() - start_time > self.max_recording_s:
                            logger.warning("Max recording duration reached.")
                            break
                    else:
                        pre_buffer.append(chunk)

        except Exception as e:
            logger.error(f"Audio capture error: {e}")
            return None

        if not voiced_frames:
            return None

        return b"".join(voiced_frames)

    def stream_chunks(self) -> Generator[bytes, None, None]:
        """
        Generator that continuously yields speech utterances.
        Use this for always-on listening mode.
        """
        self._stop_event.clear()
        self._open_stream()
        self._listening = True
        logger.info("AudioListener: continuous streaming started.")

        try:
            while not self._stop_event.is_set():
                audio = self.listen_once()
                if audio and not self._stop_event.is_set():
                    yield audio
        finally:
            self._close_stream()
            self._listening = False
            logger.info("AudioListener: continuous streaming stopped.")

    def stop(self) -> None:
        """Signal the listener to stop."""
        self._stop_event.set()

    @property
    def is_listening(self) -> bool:
        return self._listening
