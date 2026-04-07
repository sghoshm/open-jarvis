# J.A.R.V.I.S
### Just A Rather Very Intelligent System

> A voice-first, always-on, system-level AI assistant for Windows. 100% local. No cloud. No compromises.

---

## Quick Start

### 1. Prerequisites (install once)

| Tool | Download |
|------|----------|
| Python 3.11+ | https://python.org/downloads |
| Ollama | https://ollama.com/download |
| Tesseract OCR | https://github.com/UB-Mannheim/tesseract/wiki |
| FFmpeg | `winget install ffmpeg` |

### 2. Install Python dependencies

```powershell
cd "C:\Users\sumon\OneDrive\Desktop\jarvis"
pip install -r requirements.txt
```

### 3. Start Ollama + pull a model

```powershell
# In a separate terminal — keep this running
ollama serve

# Pull your first model (in another terminal)
ollama pull llama3
```

> **Low VRAM?** Use `ollama pull phi3` (4GB) instead.

### 4. Run JARVIS

```powershell
# Text mode (no mic needed — great for first run)
python main.py --mode text

# Voice mode
python main.py --mode voice

# Mixed (voice + text CLI simultaneously)
python main.py --mode mixed

# Check all dependencies
python main.py --check
```

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│                  JARVIS SYSTEM                  │
├──────────────┬──────────────┬───────────────────┤
│  ALWAYS-ON   │   LOCAL LLM  │   SYSTEM ACCESS   │
│   SERVICE    │    ENGINE    │      LAYER        │
├──────────────┼──────────────┼───────────────────┤
│ Boot daemon  │  Ollama      │  Win32 API        │
│ Alt+Z hook   │  Whisper STT │  Registry, FS     │
│ Wake word    │  Piper TTS   │  Network, etc.    │
│ Tray icon    │  ChromaDB    │  Processes        │
└──────────────┴──────────────┴───────────────────┘
```

## Phases

| Phase | Status | Description |
|-------|--------|-------------|
| 1 — Foundation | ✅ | Voice loop (STT → LLM → TTS) |
| 2 — Always-On | 🔄 | Wake word + Windows Service |
| 3 — Alt+Z Overlay | 🔄 | Glassmorphism floating UI |
| 4 — System Tools | 🔄 | Full Windows control |
| 5 — Memory | 🔄 | ChromaDB vector memory |
| 6 — Agents | 🔄 | Browser, code, email |
| 7 — Proactive | 🔄 | Ambient monitoring |
| 8 — Polish | 🔄 | Full HUD dashboard |

## Config

All settings in `config/settings.yaml`. Key options:

```yaml
jarvis:
  user_name: "Boss"         # How JARVIS addresses you

llm:
  default_model: "llama3"   # Change to phi3 for low VRAM

stt:
  model: "base.en"          # tiny.en (fast) / medium.en (accurate)

tts:
  engine: "pyttsx3"         # pyttsx3 (instant) / piper (high quality)
```

## Interaction Modes

| Mode | Command |
|------|---------|
| Text only | `python main.py --mode text` |
| Voice only | `python main.py --mode voice` |
| Mixed | `python main.py --mode mixed` |
| Debug | `python main.py --debug` |
| Custom model | `python main.py --model phi3` |

## Voice Pipeline

```
Microphone → WebRTC VAD → Whisper STT
    → Model Router → Ollama LLM (streaming)
        → Sentence Detection → Piper TTS → Speaker
```

Latency target: **< 2 seconds** end-to-end

---

Built with: Python · Ollama · Whisper · Piper · PyQt6 · ChromaDB
