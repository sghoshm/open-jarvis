"""
JARVIS Skill — Process / App Control
Launch apps, kill processes, query what's running.
"""
import subprocess
import os
import psutil
from skills.registry import skill

# Map of common app names to their executables
APP_MAP = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "firefox": "firefox.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "spotify": "spotify.exe",
    "discord": "discord.exe",
    "vscode": "code.exe",
    "vs code": "code.exe",
    "visual studio code": "code.exe",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "powershell": "powershell.exe",
    "cmd": "cmd.exe",
    "task manager": "taskmgr.exe",
    "paint": "mspaint.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "outlook": "outlook.exe",
    "teams": "teams.exe",
    "obs": "obs64.exe",
    "vlc": "vlc.exe",
    "steam": "steam.exe",
}


@skill(
    name="open_app",
    description="Launch an application by name",
    params={"name": "app name, e.g. chrome, spotify, notepad, vscode"},
)
def open_app(name: str) -> str:
    exe = APP_MAP.get(name.lower(), name)
    try:
        subprocess.Popen(
            [exe],
            creationflags=subprocess.CREATE_NO_WINDOW,
            shell=True,
        )
        return f"Launched: {name}"
    except Exception as e:
        return f"[ERROR] Could not launch {name}: {e}"


@skill(
    name="kill_process",
    description="Kill a running process by name or PID",
    params={"target": "process name (e.g. notepad.exe) or PID number"},
)
def kill_process(target: str) -> str:
    killed = []
    errors = []

    # Try as PID first
    if target.isdigit():
        try:
            p = psutil.Process(int(target))
            name = p.name()
            p.terminate()
            killed.append(f"PID {target} ({name})")
        except Exception as e:
            errors.append(str(e))
    else:
        # Kill by name
        target_lower = target.lower().replace(".exe", "")
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if target_lower in proc.info["name"].lower():
                    proc.terminate()
                    killed.append(f"{proc.info['name']} (PID {proc.info['pid']})")
            except Exception:
                continue

    if killed:
        return f"Terminated: {', '.join(killed)}"
    elif errors:
        return f"[ERROR] {'; '.join(errors)}"
    else:
        return f"No process found matching: {target}"


@skill(
    name="run_powershell",
    description="Run a PowerShell command and return the output",
    params={"command": "PowerShell command to execute"},
)
def run_powershell(command: str) -> str:
    """Execute PowerShell with a timeout. Output truncated at 2000 chars."""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        output = (result.stdout + result.stderr).strip()
        if len(output) > 2000:
            output = output[:2000] + "\n... [truncated]"
        return output or "(no output)"
    except subprocess.TimeoutExpired:
        return "[ERROR] Command timed out after 30 seconds"
    except Exception as e:
        return f"[ERROR] PowerShell failed: {e}"
