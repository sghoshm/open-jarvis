"""
JARVIS — Speech-to-Text Engine
Uses faster-whisper (CTranslate2 backend) for fast, accurate, 
local offline transcription.
"""

import io
import time
import tempfile
import numpy as np
import wave
from pathlib import Path
from loguru import logger
from typing import Optional, Tuple
from dataclasses import dataclass

try:
    from faster_whisper import WhisperModel
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False
    logger.warning("faster-whisper not installed. STT will be unavailable.")


@dataclass
class TranscriptionResult:
    text: str
    confidence: float
    language: str
    duration_s: float
    processing_time_s: float


class WhisperSTT:
    """
    Local speech-to-text using faster-whisper.
    
    Supports: tiny.en / base.en / medium.en / large-v3
    Device:   auto (CUDA if available, else CPU)
    """

    def __init__(self, config: dict):
        self.model_size = config.get("model", "base.en")
        self.device = config.get("device", "auto")
        self.compute_type = config.get("compute_type", "int8")
        self.language = config.get("language", "en")
        self.beam_size = config.get("beam_size", 5)
        self.vad_filter = config.get("vad_filter", True)
        self._model: Optional["WhisperModel"] = None

    def _load_model(self) -> None:
        if self._model is not None:
            return

        if not WHISPER_AVAILABLE:
            raise RuntimeError("faster-whisper is not installed.")

        logger.info(
            f"Loading Whisper model '{self.model_size}' "
            f"on {self.device} ({self.compute_type})..."
        )
        t = time.time()

        # Resolve device
        device = self.device
        if device == "auto":
            try:
                import torch
                device = "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:
                device = "cpu"

        self._model = WhisperModel(
            self.model_size,
            device=device,
            compute_type=self.compute_type,
        )
        logger.info(f"Whisper model loaded in {time.time() - t:.1f}s on {device}")

    def _pcm_to_float32(self, pcm_bytes: bytes, sample_rate: int = 16000) -> np.ndarray:
        """Convert raw PCM int16 bytes to float32 numpy array."""
        audio_int16 = np.frombuffer(pcm_bytes, dtype=np.int16)
        return audio_int16.astype(np.float32) / 32768.0

    def transcribe(
        self,
        audio: bytes,
        sample_rate: int = 16000,
    ) -> Optional[TranscriptionResult]:
        """
        Transcribe raw PCM audio bytes to text.
        
        Args:
            audio: Raw PCM bytes (16kHz, 16-bit, mono)
            sample_rate: Audio sample rate (must be 16000 for Whisper)
            
        Returns:
            TranscriptionResult or None if transcription failed
        """
        if not audio:
            return None

        self._load_model()

        t_start = time.time()

        # Convert to float32 numpy array
        audio_array = self._pcm_to_float32(audio, sample_rate)
        duration_s = len(audio_array) / sample_rate

        logger.debug(f"Transcribing {duration_s:.1f}s of audio...")

        try:
            segments, info = self._model.transcribe(
                audio_array,
                language=self.language if self.language != "auto" else None,
                beam_size=self.beam_size,
                vad_filter=self.vad_filter,
                vad_parameters=dict(
                    min_silence_duration_ms=500,
                    speech_pad_ms=200,
                ),
            )

            # Collect all segments
            text_parts = []
            total_confidence = 0.0
            segment_count = 0

            for seg in segments:
                text_parts.append(seg.text.strip())
                # avg_logprob is in log space; convert to approximate confidence
                confidence = min(1.0, max(0.0, np.exp(seg.avg_logprob)))
                total_confidence += confidence
                segment_count += 1

            if not text_parts:
                logger.debug("Whisper returned no segments.")
                return None

            text = " ".join(text_parts).strip()
            avg_confidence = total_confidence / segment_count if segment_count > 0 else 0.0
            processing_time = time.time() - t_start

            logger.info(
                f"Transcribed: '{text}' "
                f"(conf={avg_confidence:.2f}, "
                f"took {processing_time:.2f}s for {duration_s:.1f}s audio)"
            )

            return TranscriptionResult(
                text=text,
                confidence=avg_confidence,
                language=info.language,
                duration_s=duration_s,
                processing_time_s=processing_time,
            )

        except Exception as e:
            logger.error(f"Whisper transcription error: {e}")
            return None

    def transcribe_file(self, file_path: str | Path) -> Optional[TranscriptionResult]:
        """Transcribe an audio file (WAV, MP3, etc.)"""
        self._load_model()
        t_start = time.time()

        try:
            segments, info = self._model.transcribe(
                str(file_path),
                language=self.language if self.language != "auto" else None,
                beam_size=self.beam_size,
                vad_filter=self.vad_filter,
            )

            text = " ".join(seg.text.strip() for seg in segments).strip()
            processing_time = time.time() - t_start

            return TranscriptionResult(
                text=text,
                confidence=1.0,  # not available from file transcription easily
                language=info.language,
                duration_s=info.duration,
                processing_time_s=processing_time,
            )
        except Exception as e:
            logger.error(f"File transcription error: {e}")
            return None

    def unload(self) -> None:
        """Free model memory."""
        self._model = None
        logger.info("Whisper model unloaded.")
