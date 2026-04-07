"""
JARVIS Skill — Code Runner
Write and execute Python code in a sandboxed directory.
"""
import subprocess
import sys
import os
from pathlib import Path
from skills.registry import skill

SANDBOX = Path("data/sandbox")
SANDBOX.mkdir(parents=True, exist_ok=True)


@skill(
    name="run_python",
    description="Write and execute Python code, returns stdout/stderr output",
    params={"code": "Python code to execute"},
)
def run_python(code: str) -> str:
    """Execute Python in the sandbox directory with a 30s timeout."""
    script = SANDBOX / "_jarvis_exec.py"
    try:
        script.write_text(code, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True, text=True,
            timeout=30, cwd=str(SANDBOX),
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        output = result.stdout.strip()
        errors = result.stderr.strip()

        parts = []
        if output:
            parts.append(f"Output:\n{output}")
        if errors:
            parts.append(f"Stderr:\n{errors}")
        if not parts:
            parts.append("(no output)")

        combined = "\n".join(parts)
        if len(combined) > 3000:
            combined = combined[:3000] + "\n... [truncated]"
        return combined

    except subprocess.TimeoutExpired:
        return "[ERROR] Code timed out after 30 seconds"
    except Exception as e:
        return f"[ERROR] Execution failed: {e}"
    finally:
        try:
            script.unlink(missing_ok=True)
        except Exception:
            pass
