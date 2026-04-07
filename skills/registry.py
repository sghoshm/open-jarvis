"""
JARVIS — Skill Registry
Decorator-based system for registering tools the ReAct agent can call.
"""
from __future__ import annotations

import re
from typing import Callable, Any
from loguru import logger


class SkillMeta:
    def __init__(self, name: str, description: str, params: dict[str, str], fn: Callable):
        self.name = name
        self.description = description
        self.params = params   # {param_name: description}
        self.fn = fn

    def __repr__(self):
        args = " | ".join(f"{k}=<{v}>" for k, v in self.params.items())
        return f"ACTION: {self.name} | {args}" if args else f"ACTION: {self.name}"


_REGISTRY: dict[str, SkillMeta] = {}


def skill(name: str, description: str, params: dict[str, str] | None = None):
    """Decorator to register a function as a JARVIS skill/tool."""
    def decorator(fn: Callable) -> Callable:
        _REGISTRY[name] = SkillMeta(name, description, params or {}, fn)
        logger.debug(f"Skill registered: {name}")
        return fn
    return decorator


def get_tool_manifest() -> str:
    """
    Generate the tool manifest string injected into the system prompt.
    Tells the LLM exactly how to call each tool.
    """
    lines = [
        "TOOLS — when you need real-time info or system access, output EXACTLY:",
        "  ACTION: <tool_name> | param1=value | param2=value",
        "  (Put the ACTION line on its own line. After ALL actions, stop; wait for results.)",
        "",
    ]
    for meta in _REGISTRY.values():
        if meta.params:
            args = " | ".join(f"{k}=<{v}>" for k, v in meta.params.items())
            lines.append(f"  ACTION: {meta.name} | {args}  — {meta.description}")
        else:
            lines.append(f"  ACTION: {meta.name}  — {meta.description}")
    lines.append("")
    lines.append("Only call tools when genuinely needed. Answer directly when you already know.")
    return "\n".join(lines)


def parse_actions(text: str) -> list[dict[str, Any]]:
    """
    Parse ACTION: lines from LLM output.
    Returns list of {name, args} dicts.
    """
    actions = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("ACTION:"):
            continue
        parts = [p.strip() for p in line[len("ACTION:"):].split("|")]
        if not parts:
            continue
        name = parts[0].strip()
        args = {}
        for part in parts[1:]:
            if "=" in part:
                k, _, v = part.partition("=")
                args[k.strip()] = v.strip()
        actions.append({"name": name, "args": args})
    return actions


def execute_action(name: str, args: dict[str, Any]) -> str:
    """Execute a registered skill by name. Returns string result."""
    if name not in _REGISTRY:
        return f"[ERROR] Unknown tool: {name}. Available: {', '.join(_REGISTRY)}"
    meta = _REGISTRY[name]
    try:
        result = meta.fn(**args)
        return str(result) if result is not None else "(done)"
    except TypeError as e:
        return f"[ERROR] Bad args for {name}: {e}"
    except Exception as e:
        logger.error(f"Skill {name} crashed: {e}")
        return f"[ERROR] {name} failed: {e}"


def list_skills() -> list[str]:
    return list(_REGISTRY.keys())
