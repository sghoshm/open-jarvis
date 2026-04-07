# -*- coding: utf-8 -*-
"""
╔══════════════════════════════════════════════════════════════╗
║                        J.A.R.V.I.S                          ║
║        Just A Rather Very Intelligent System                 ║
║                   by Sumon — 2026                            ║
╚══════════════════════════════════════════════════════════════╝

Entry point. Run this to start JARVIS.

Usage:
    python main.py                  # default (voice + text CLI)
    python main.py --mode voice     # voice only
    python main.py --mode text      # text only (no mic)
    python main.py --mode daemon    # Phase 2: always-on service
    python main.py --check          # check system dependencies
"""

import sys
import os
import io
import time
import argparse
import threading
from pathlib import Path

# ── Force UTF-8 on Windows to support Rich box characters ──────
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass  # Python < 3.7 fallback

# ── Ensure project root is on path ─────────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

# ── Rich console for beautiful CLI output ──────────────────────
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.live import Live
from rich.spinner import Spinner
from rich.prompt import Prompt
from rich import print as rprint
from loguru import logger

console = Console()

# ── Logging setup ───────────────────────────────────────────────
def setup_logging(debug: bool = False) -> None:
    logger.remove()
    log_dir = ROOT / "data" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    level = "DEBUG" if debug else "INFO"
    logger.add(
        sys.stderr,
        level=level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}",
        colorize=True,
    )
    logger.add(
        log_dir / "jarvis.log",
        rotation="10 MB",
        retention=5,
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
    )


# ── Config loader ───────────────────────────────────────────────
def load_config() -> dict:
    import yaml
    config_path = ROOT / "config" / "settings.yaml"
    if not config_path.exists():
        console.print("[red]Error: config/settings.yaml not found![/red]")
        sys.exit(1)
    with open(config_path, "r") as f:
        return yaml.safe_load(f)


# ── Dependency checker ──────────────────────────────────────────
def check_dependencies() -> bool:
    console.print(Panel("[bold cyan]JARVIS — Dependency Check[/bold cyan]"))
    all_ok = True

    checks = [
        ("requests", "pip install requests"),
        ("yaml", "pip install pyyaml"),
        ("loguru", "pip install loguru"),
        ("rich", "pip install rich"),
        ("pyaudio", "pip install pyaudio"),
        ("webrtcvad", "pip install webrtcvad"),
        ("sounddevice", "pip install sounddevice"),
        ("pyttsx3", "pip install pyttsx3"),
    ]

    optional_checks = [
        ("faster_whisper", "pip install faster-whisper", "STT"),
        ("openwakeword", "pip install openwakeword", "Wake Word"),
        ("PyQt6", "pip install PyQt6", "Overlay UI"),
        ("chromadb", "pip install chromadb", "Long-term Memory"),
        ("psutil", "pip install psutil", "System Info"),
        ("win32api", "pip install pywin32", "Windows API"),
    ]

    for pkg, install_cmd in checks:
        try:
            __import__(pkg)
            console.print(f"  [green]✓[/green] {pkg}")
        except ImportError:
            console.print(f"  [red]✗[/red] {pkg} — Run: [yellow]{install_cmd}[/yellow]")
            all_ok = False

    console.print("\n[dim]Optional components:[/dim]")
    for pkg, install_cmd, label in optional_checks:
        try:
            __import__(pkg)
            console.print(f"  [green]✓[/green] {pkg} ({label})")
        except ImportError:
            console.print(f"  [yellow]○[/yellow] {pkg} ({label}) — Run: [dim]{install_cmd}[/dim]")

    # Check Ollama
    console.print("\n[dim]External services:[/dim]")
    try:
        import requests
        r = requests.get("http://localhost:11434/api/tags", timeout=3)
        if r.status_code == 200:
            models = [m["name"] for m in r.json().get("models", [])]
            console.print(f"  [green]✓[/green] Ollama running — Models: {', '.join(models) or 'none pulled'}")
            if not models:
                console.print("    [yellow]Run: ollama pull llama3[/yellow]")
        else:
            console.print("  [red]✗[/red] Ollama unreachable — Run: ollama serve")
            all_ok = False
    except Exception:
        console.print("  [red]✗[/red] Ollama not running — Install from https://ollama.com then run: ollama serve")
        all_ok = False

    return all_ok


# ── JARVIS Banner ───────────────────────────────────────────────
def print_banner() -> None:
    banner = Text()
    banner.append("\n  ╔══════════════════════════════════════╗\n", style="cyan")
    banner.append("  ║        J . A . R . V . I . S        ║\n", style="bold cyan")
    banner.append("  ║  Just A Rather Very Intelligent Sys  ║\n", style="cyan")
    banner.append("  ╚══════════════════════════════════════╝\n", style="cyan")
    console.print(banner)
    console.print("  [dim]Local AI Assistant — All systems online[/dim]\n")


# ── System initializer ──────────────────────────────────────────
def init_jarvis(config: dict):
    """Initialize all JARVIS subsystems."""
    from audio.stt import WhisperSTT
    from audio.tts import TTSEngine
    from llm.engine import OllamaEngine
    from llm.context import ContextManager
    from llm.router import ModelRouter
    from core.daemon import JarvisDaemon

    cfg = config.get("jarvis", {})
    llm_cfg = config.get("llm", {})
    stt_cfg = config.get("stt", {})
    tts_cfg = config.get("tts", {})
    audio_cfg = config.get("audio", {})

    # Inject user_name into LLM config for context
    llm_cfg["user_name"] = cfg.get("user_name", "Boss")

    console.print("[cyan]◉[/cyan] Initializing LLM engine...")
    llm = OllamaEngine(llm_cfg)
    if not llm.is_ollama_running():
        console.print(
            "[red]✗ Ollama is not running![/red]\n"
            "  → Start it with: [bold]ollama serve[/bold]\n"
            "  → Install from: https://ollama.com"
        )
        sys.exit(1)

    available_models = llm.list_models()
    console.print(f"[green]✓[/green] Ollama online — {len(available_models)} model(s) available")

    # Auto-select model if default not available
    if not llm.check_model_available(llm_cfg.get("default_model", "llama3")):
        if available_models:
            llm.default_model = available_models[0]
            console.print(
                f"[yellow]![/yellow] Default model not found. "
                f"Using: [bold]{llm.default_model}[/bold]"
            )
        else:
            console.print(
                "[red]✗ No models found in Ollama![/red]\n"
                "  → Run: [bold]ollama pull llama3[/bold]"
            )
            sys.exit(1)

    console.print("[cyan]◉[/cyan] Loading STT engine (Whisper)...")
    stt = WhisperSTT(stt_cfg)

    console.print("[cyan]◉[/cyan] Initializing TTS engine...")
    tts = TTSEngine(tts_cfg)

    console.print("[cyan]◉[/cyan] Building context manager...")
    context = ContextManager(llm_cfg)

    router = ModelRouter(llm_cfg)

    daemon = JarvisDaemon(
        stt=stt,
        tts=tts,
        llm_engine=llm,
        context=context,
        router=router,
        config=config,
    )

    console.print("[green]✓ All systems initialized.[/green]\n")
    return daemon


# ── Mode: Voice Loop ────────────────────────────────────────────
def run_voice_mode(daemon, config: dict) -> None:
    """Continuous voice interaction loop."""
    from audio.listener import AudioListener
    audio_cfg = config.get("audio", {})
    listener = AudioListener(audio_cfg)

    console.print(Panel(
        "[bold green]Voice Mode Active[/bold green]\n"
        "Say something to talk to JARVIS.\n"
        "[dim]Press Ctrl+C to exit.[/dim]",
        border_style="green"
    ))

    try:
        for audio_bytes in listener.stream_chunks():
            with console.status("[cyan]Transcribing...[/cyan]"):
                response = daemon.process_audio(audio_bytes)
            if response:
                console.print(f"\n[bold cyan]JARVIS:[/bold cyan] {response}\n")
    except KeyboardInterrupt:
        listener.stop()
        console.print("\n[yellow]Voice mode stopped.[/yellow]")


# ── Mode: Text Loop ─────────────────────────────────────────────
def run_text_mode(daemon) -> None:
    """Interactive text-only CLI loop."""
    console.print(Panel(
        "[bold blue]Text Mode Active[/bold blue]\n"
        "Type your commands below.\n"
        "[dim]Type 'exit' or press Ctrl+C to quit.[/dim]\n"
        "[dim]Type 'clear' to reset conversation.[/dim]\n"
        "[dim]Type 'stats' to see session stats.[/dim]",
        border_style="blue"
    ))

    while True:
        try:
            user_input = Prompt.ask("\n[bold white]You[/bold white]").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]Goodbye.[/yellow]")
            break

        if not user_input:
            continue

        if user_input.lower() in ("exit", "quit", "bye"):
            console.print("[yellow]JARVIS signing off. Goodbye.[/yellow]")
            daemon.tts.speak("Goodbye. Signing off.")
            break

        if user_input.lower() == "clear":
            daemon.context.clear()
            console.print("[dim]Context cleared.[/dim]")
            continue

        if user_input.lower() == "stats":
            stats = daemon.stats()
            console.print(Panel(
                "\n".join(f"[cyan]{k}:[/cyan] {v}" for k, v in stats.items()),
                title="JARVIS Stats",
                border_style="cyan"
            ))
            continue

        # Process through full pipeline
        with console.status("[cyan]JARVIS thinking...[/cyan]", spinner="dots"):
            response = daemon.process_input(user_input)

        console.print(f"\n[bold cyan]JARVIS:[/bold cyan] {response}\n")


# ── Mode: Mixed (Voice + Text) ──────────────────────────────────
def run_mixed_mode(daemon, config: dict) -> None:
    """
    Mixed mode: continuous voice listening in background,
    text input available in foreground.
    """
    from audio.listener import AudioListener
    audio_cfg = config.get("audio", {})
    listener = AudioListener(audio_cfg)

    console.print(Panel(
        "[bold magenta]JARVIS — Mixed Mode[/bold magenta]\n"
        "[green]●[/green] Voice listening active in background\n"
        "[blue]●[/blue] Type commands or just speak\n"
        "[dim]Commands: 'exit', 'clear', 'stats'[/dim]",
        border_style="magenta"
    ))

    def voice_thread():
        for audio_bytes in listener.stream_chunks():
            response = daemon.process_audio(audio_bytes)
            if response:
                console.print(f"\n  [dim cyan]🎤 JARVIS:[/dim cyan] {response}\n")

    t = threading.Thread(target=voice_thread, daemon=True)
    t.start()

    # Text input in main thread
    run_text_mode(daemon)
    listener.stop()


# ── Mode: Daemon (Always-On) ─────────────────────────────────────
def run_daemon_mode(daemon, config: dict) -> None:
    """
    Full always-on daemon mode.
    - System tray icon with state colors
    - Alt+Z glassmorphism overlay  
    - Wake word detection in background
    - Continuous voice listening on demand
    """
    try:
        from PyQt6.QtWidgets import QApplication
        from ui.tray_app import JarvisTray
        from ui.overlay import JarvisOverlay
        from core.hotkey import HotkeyManager
        from audio.wake_word import WakeWordDetector
        from audio.listener import AudioListener
    except ImportError as e:
        console.print(f"[red]Daemon mode requires PyQt6: pip install PyQt6[/red]\n{e}")
        console.print("[yellow]Falling back to mixed mode...[/yellow]")
        run_mixed_mode(daemon, config)
        return

    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # ── Overlay ──────────────────────────────────────────────────
    def on_overlay_submit(text: str) -> None:
        overlay.set_state_from_thread("processing...")
        response = daemon.process_input(text)
        # Stream tokens already handled via on_token callback
        overlay.set_state_from_thread("ready")

    def on_overlay_voice() -> None:
        audio_cfg = config.get("audio", {})
        listener = AudioListener(audio_cfg)
        overlay.set_state_from_thread("listening...")
        audio = listener.listen_once()
        listener._close_stream()
        if audio:
            overlay.set_state_from_thread("processing...")
            daemon.process_audio(audio)
        overlay.set_state_from_thread("ready")

    overlay = JarvisOverlay(
        config=config,
        on_submit=on_overlay_submit,
        on_voice=on_overlay_voice,
    )

    # ── Wire LLM tokens to overlay streaming display ─────────────
    from core.daemon import JarvisState

    def on_state_change(state: JarvisState) -> None:
        state_str = state.name.lower()
        tray.set_state(state_str)
        overlay.set_state_from_thread(
            {
                JarvisState.IDLE: "ready",
                JarvisState.LISTENING: "listening...",
                JarvisState.PROCESSING: "processing...",
                JarvisState.SPEAKING: "speaking...",
                JarvisState.ERROR: "error",
            }.get(state, "ready")
        )

    daemon.on_state_change = on_state_change

    # ── Tray icon ────────────────────────────────────────────────
    def on_quit() -> None:
        daemon.stop()
        app.quit()

    tray = JarvisTray(
        app=app,
        on_show_overlay=overlay.show_from_thread,
        on_quit=on_quit,
    )

    # ── Hotkeys ──────────────────────────────────────────────────
    hotkey_cfg = config.get("hotkey", {})
    hotkeys = HotkeyManager(hotkey_cfg)
    hotkeys.start(
        on_toggle_overlay=overlay.toggle_from_thread,  # thread-safe signal emit
        on_stop_speaking=daemon.tts.stop,
    )

    # ── Wake Word ────────────────────────────────────────────────
    ww_cfg = config.get("wake_word", {})

    def on_wake_word():
        tray.set_state("listening")
        overlay.show_from_thread()
        overlay.set_state_from_thread("listening...")
        # Trigger voice capture
        audio_cfg = config.get("audio", {})
        listener = AudioListener(audio_cfg)
        audio = listener.listen_once()
        listener._close_stream()
        if audio:
            daemon.process_audio(audio)

    wake_detector = WakeWordDetector(ww_cfg, on_detected=on_wake_word)
    wake_detector.start()

    # ── Qt event loop with proper Ctrl+C handling ────────────────
    import signal
    from PyQt6.QtCore import QTimer

    def _sigint_handler(*args):
        console.print("\n[yellow]Ctrl+C — JARVIS shutting down...[/yellow]")
        app.quit()

    signal.signal(signal.SIGINT, _sigint_handler)

    # 200ms heartbeat so Python can process SIGINT inside Qt loop
    _heartbeat = QTimer()
    _heartbeat.start(200)
    _heartbeat.timeout.connect(lambda: None)

    # ── Defer greeting until AFTER event loop starts ──────────────
    # Calling TTS before app.exec() causes "startTimer from another thread"
    # warnings because Qt hasn't initialised its thread infrastructure yet.
    user_name = config.get("jarvis", {}).get("user_name", "Boss")
    greeting = f"JARVIS online. Ready when you are, {user_name}."
    console.print(f"[bold cyan]JARVIS:[/bold cyan] {greeting}")
    tray.notify("JARVIS Online", f"Ready when you are, {user_name}.")

    def _on_start():
        daemon.tts.speak_async(greeting)

    QTimer.singleShot(500, _on_start)   # fires 500ms after app.exec()

    console.print(
        "[green]✓ Daemon mode active[/green]\n"
        "  [dim]Alt+Z → overlay | Say 'Hey Jarvis' → voice[/dim]\n"
        "  [dim]Right-click tray icon to exit[/dim]"
    )

    try:
        app.exec()
    finally:
        _heartbeat.stop()
        wake_detector.stop()
        hotkeys.stop()
        daemon.stop()
        console.print("[dim]JARVIS stopped.[/dim]")



# ── Main ─────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="JARVIS — Local AI Assistant",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--mode",
        choices=["voice", "text", "mixed", "daemon"],
        default="mixed",
        help="Interaction mode (default: mixed)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check system dependencies and exit",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--model",
        type=str,
        help="Override default LLM model",
    )

    args = parser.parse_args()
    setup_logging(debug=args.debug)

    if args.check:
        ok = check_dependencies()
        sys.exit(0 if ok else 1)

    print_banner()
    config = load_config()

    if args.model:
        config["llm"]["default_model"] = args.model
        console.print(f"[dim]Model override: {args.model}[/dim]")

    daemon = init_jarvis(config)

    # Welcome message
    user_name = config.get("jarvis", {}).get("user_name", "Boss")
    greeting = f"JARVIS online. Ready when you are, {user_name}."
    console.print(f"[bold cyan]JARVIS:[/bold cyan] {greeting}")
    daemon.tts.speak_async(greeting)

    if args.mode == "voice":
        run_voice_mode(daemon, config)
    elif args.mode == "text":
        run_text_mode(daemon)
    elif args.mode == "mixed":
        run_mixed_mode(daemon, config)
    elif args.mode == "daemon":
        run_daemon_mode(daemon, config)

    daemon.stop()


if __name__ == "__main__":
    main()
