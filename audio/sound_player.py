"""
JARVIS — Sound Player
Plays the JARVIS startup theme (synthesized) and any audio file.
Also supports downloading and playing YouTube music via yt-dlp + ffplay.
"""

import threading
import os
import subprocess
import shutil
from pathlib import Path
from loguru import logger

import numpy as np

try:
    import sounddevice as sd
    SD_OK = True
except ImportError:
    SD_OK = False

SOUNDS_DIR = Path("data/sounds")
SOUNDS_DIR.mkdir(parents=True, exist_ok=True)


# ── Synthesized JARVIS Startup Theme ─────────────────────────────
def _generate_jarvis_theme(sr: int = 44100) -> np.ndarray:
    dur = 3.2
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)

    def env(start, end, attack=0.05, release=0.15):
        e = np.zeros_like(t)
        a_end = start + attack
        r_start = end - release
        mask_a = (t >= start) & (t < a_end)
        mask_s = (t >= a_end) & (t < r_start)
        mask_r = (t >= r_start) & (t < end)
        e[mask_a] = (t[mask_a] - start) / attack
        e[mask_s] = 1.0
        e[mask_r] = 1.0 - (t[mask_r] - r_start) / release
        return e

    audio = np.zeros_like(t)
    audio += 0.35 * np.sin(2 * np.pi * 60 * t) * env(0, 0.5, 0.02, 0.4)
    audio += 0.15 * np.sin(2 * np.pi * 120 * t) * env(0, 0.35, 0.01, 0.3)
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(len(t))
    audio += 0.08 * noise * env(0.05, 0.6, 0.1, 0.35)
    sweep_dur = 0.7
    s_start = 0.3
    mask_sw = (t >= s_start) & (t < s_start + sweep_dur)
    t_sw = t[mask_sw] - s_start
    fr = 180 + (900 - 180) * (t_sw / sweep_dur) ** 1.4
    phase = 2 * np.pi * np.cumsum(fr) / sr
    audio[mask_sw] += 0.28 * np.sin(phase) * (t_sw / sweep_dur)
    for freq, amp in [(880, 0.20), (1108, 0.16), (1320, 0.12), (1760, 0.08)]:
        audio += amp * np.sin(2 * np.pi * freq * t) * env(1.05, 1.65, 0.01, 0.5)
    for freq, start, length in [(440, 1.7, 0.18), (370, 1.85, 0.18), (330, 2.0, 0.18), (293, 2.15, 0.25)]:
        audio += 0.18 * np.sin(2 * np.pi * freq * t) * env(start, start + length, 0.015, 0.1)
    audio += 0.10 * np.sin(2 * np.pi * 80 * t) * env(2.1, 3.2, 0.3, 0.8)
    audio += 0.06 * np.sin(2 * np.pi * 160 * t) * env(2.1, 3.2, 0.3, 0.8)
    peak = np.max(np.abs(audio))
    if peak > 0:
        audio = audio / peak * 0.82
    audio = np.tanh(audio * 1.1) * 0.75
    return audio.astype(np.float32)


_THEME_CACHE: np.ndarray | None = None


def play_jarvis_theme(blocking: bool = False) -> None:
    """Play the synthesized JARVIS startup theme via sounddevice."""
    global _THEME_CACHE
    if not SD_OK:
        logger.warning("sounddevice not available — cannot play theme.")
        return

    def _play():
        global _THEME_CACHE
        try:
            if _THEME_CACHE is None:
                logger.debug("Generating JARVIS theme (first time)...")
                _THEME_CACHE = _generate_jarvis_theme()
            sd.play(_THEME_CACHE, samplerate=44100)
            sd.wait()
        except Exception as e:
            logger.error(f"Theme playback error: {e}")

    if blocking:
        _play()
    else:
        threading.Thread(target=_play, daemon=True, name="ThemePlayer").start()


def play_file(path: str | Path, blocking: bool = False) -> None:
    """Play any audio file via ffplay subprocess."""
    path = Path(path)
    if not path.exists():
        logger.warning(f"Sound file not found: {path}")
        return

    def _play():
        ffplay = _get_ffplay()
        if not ffplay:
            logger.error("ffplay not found")
            return
        try:
            subprocess.run(
                [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception as e:
            logger.error(f"play_file error: {e}")

    if blocking:
        _play()
    else:
        threading.Thread(target=_play, daemon=True, name="SoundPlayer").start()


# ── ffmpeg / ffplay path resolution ──────────────────────────────

def _get_ffmpeg() -> str | None:
    """Return ffmpeg.exe path, scanning WinGet and common install dirs."""
    import glob
    candidates = [
        shutil.which("ffmpeg"),
        *glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""),
            "Microsoft", "WinGet", "**", "ffmpeg.exe"), recursive=True),
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\tools\ffmpeg\bin\ffmpeg.exe",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    return None


def _get_ffplay() -> str | None:
    """Return ffplay.exe path (ships alongside ffmpeg)."""
    import glob
    candidates = [
        shutil.which("ffplay"),
        *glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""),
            "Microsoft", "WinGet", "**", "ffplay.exe"), recursive=True),
        r"C:\Program Files\ffmpeg\bin\ffplay.exe",
        r"C:\ffmpeg\bin\ffplay.exe",
        r"C:\tools\ffmpeg\bin\ffplay.exe",
    ]
    # Also derive from ffmpeg directory
    ffmpeg = _get_ffmpeg()
    if ffmpeg:
        candidates.append(str(Path(ffmpeg).parent / "ffplay.exe"))
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    return None


# ── YouTube Downloader ────────────────────────────────────────────

def _download_song(query: str, out_mp3: Path) -> bool:
    """Download best audio for `query` from YouTube as MP3 via yt-dlp + ffmpeg."""
    ffmpeg = _get_ffmpeg()
    if not ffmpeg:
        logger.error("ffmpeg not found — install with: winget install Gyan.FFmpeg")
        return False
    try:
        import yt_dlp
    except ImportError:
        logger.error("yt-dlp not installed. Run: pip install yt-dlp")
        return False

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    outtmpl = str(out_mp3.with_suffix(""))
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": str(Path(ffmpeg).parent),
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }
    logger.info(f"Downloading '{query}' from YouTube...")
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([f"ytsearch1:{query}"])
        if out_mp3.exists():
            logger.info(f"Downloaded OK → {out_mp3.name} ({out_mp3.stat().st_size // 1024} KB)")
            return True
        logger.error(f"Download finished but file missing: {out_mp3}")
        return False
    except Exception as e:
        logger.error(f"yt-dlp download failed: {e}")
        return False


# ── Music Player (ffplay subprocess — independent of pygame) ─────

_music_proc: subprocess.Popen | None = None


def fetch_and_play_song(
    query: str,
    filename: str,
    blocking: bool = False,
    stop_current: bool = True,
    on_waiting: callable = None,
    duration_s: float | None = None,
) -> None:
    """
    Fetch a song from YouTube (cached permanently) and play it via ffplay.

    Uses ffplay as a SEPARATE subprocess — completely independent of pygame,
    so EdgeTTS (which uses pygame.mixer.music) cannot overwrite the song.

    Args:
        duration_s:  Stop after N seconds (-t flag). None = full song.
    """
    global _music_proc

    def _run():
        global _music_proc

        # Kill any previous ffplay
        if stop_current and _music_proc and _music_proc.poll() is None:
            _music_proc.terminate()
            _music_proc = None

        mp3 = SOUNDS_DIR / filename

        # Download if not cached
        if not mp3.exists():
            if on_waiting:
                on_waiting("Pulling the track, give me a second Boss.")
            ok = _download_song(query, mp3)
            if not ok:
                logger.error(f"Could not download: {query}")
                return

        ffplay = _get_ffplay()
        if not ffplay:
            logger.error("ffplay not found — cannot play music.")
            return

        cmd = [
            ffplay,
            "-nodisp",            # no video window
            "-autoexit",          # exit when done
            "-loglevel", "quiet",
            "-volume", "80",      # 0-100
        ]
        if duration_s:
            cmd += ["-t", str(duration_s)]
        cmd.append(str(mp3))

        logger.info(
            f"Playing via ffplay: {mp3.name}"
            + (f" [{duration_s}s]" if duration_s else "")
        )

        try:
            _music_proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if blocking:
                _music_proc.wait()
        except Exception as e:
            logger.error(f"fetch_and_play_song error: {e}")

    if blocking:
        _run()
    else:
        threading.Thread(target=_run, daemon=True, name="MusicPlayer").start()


def stop_music() -> None:
    """Stop background music immediately by terminating ffplay."""
    global _music_proc
    if _music_proc and _music_proc.poll() is None:
        _music_proc.terminate()
        _music_proc = None
