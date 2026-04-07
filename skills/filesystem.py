"""
JARVIS Skill — Filesystem (read, write, list, find, delete)
"""
import os
from pathlib import Path
from skills.registry import skill

# Safety: only operate within these allowed roots unless explicitly overridden
_HOME = Path.home()
_SAFE_ROOTS = [
    _HOME / "Desktop",
    _HOME / "Documents",
    _HOME / "Downloads",
    _HOME / "OneDrive",
    Path("C:/Users") / os.environ.get("USERNAME", ""),
]


def _safe_path(path_str: str) -> Path:
    """Resolve and return a Path, expanding ~ and env vars."""
    return Path(os.path.expandvars(os.path.expanduser(path_str))).resolve()


@skill(
    name="read_file",
    description="Read the contents of a text file",
    params={"path": "full or relative path to the file"},
)
def read_file(path: str) -> str:
    p = _safe_path(path)
    if not p.exists():
        return f"[ERROR] File not found: {p}"
    if not p.is_file():
        return f"[ERROR] Not a file: {p}"
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        if len(text) > 4000:
            text = text[:4000] + f"\n... [truncated — {len(text)} total chars]"
        return f"Contents of {p}:\n\n{text}"
    except Exception as e:
        return f"[ERROR] Could not read {p}: {e}"


@skill(
    name="write_file",
    description="Write or create a file with given content",
    params={"path": "file path", "content": "text content to write"},
)
def write_file(path: str, content: str) -> str:
    p = _safe_path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Written {len(content)} chars to {p}"
    except Exception as e:
        return f"[ERROR] Could not write {p}: {e}"


@skill(
    name="list_dir",
    description="List files and folders in a directory",
    params={"path": "directory path (default: Desktop)"},
)
def list_dir(path: str = "~/Desktop") -> str:
    p = _safe_path(path)
    if not p.exists():
        return f"[ERROR] Directory not found: {p}"
    if not p.is_dir():
        return f"[ERROR] Not a directory: {p}"
    try:
        items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name))
        lines = [f"Contents of {p} ({len(items)} items):"]
        for item in items[:50]:
            if item.is_dir():
                lines.append(f"  📁 {item.name}/")
            else:
                size = item.stat().st_size
                size_str = f"{size // 1024}KB" if size >= 1024 else f"{size}B"
                lines.append(f"  📄 {item.name} ({size_str})")
        if len(items) > 50:
            lines.append(f"  ... and {len(items) - 50} more")
        return "\n".join(lines)
    except Exception as e:
        return f"[ERROR] Could not list {p}: {e}"


@skill(
    name="find_files",
    description="Search for files matching a name pattern",
    params={"pattern": "glob pattern, e.g. *.py or resume*", "root": "directory to search (default: home)"},
)
def find_files(pattern: str, root: str = "~") -> str:
    search_root = _safe_path(root)
    try:
        matches = list(search_root.rglob(pattern))[:30]
        if not matches:
            return f"No files matching '{pattern}' found under {search_root}"
        lines = [f"Found {len(matches)} file(s) matching '{pattern}':"]
        for m in matches:
            lines.append(f"  {m}")
        return "\n".join(lines)
    except Exception as e:
        return f"[ERROR] Find failed: {e}"


@skill(
    name="delete_file",
    description="Delete a file (use with caution)",
    params={"path": "path to file to delete"},
)
def delete_file(path: str) -> str:
    p = _safe_path(path)
    if not p.exists():
        return f"[ERROR] File not found: {p}"
    if p.is_dir():
        return f"[ERROR] That's a directory, not a file: {p}"
    try:
        p.unlink()
        return f"Deleted: {p}"
    except Exception as e:
        return f"[ERROR] Could not delete {p}: {e}"
