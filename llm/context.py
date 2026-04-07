"""
JARVIS — Conversation Context Manager
Maintains rolling conversation history with system prompt injection.
"""

import time
from collections import deque
from typing import Optional
from loguru import logger


class ContextManager:
    """
    Manages the LLM conversation context window.
    
    Maintains a rolling window of the last N message pairs,
    automatically injects the system prompt, and handles
    context overflow gracefully.
    """

    def __init__(self, config: dict):
        max_pairs = config.get("context_window", 20)
        self.max_messages = max_pairs * 2  # user + assistant pairs
        raw_prompt = config.get("system_prompt", "You are JARVIS, a helpful AI assistant.")
        user_name = config.get("user_name", "Boss")
        self.system_prompt = raw_prompt.replace("{user_name}", user_name)
        self._messages: deque = deque(maxlen=self.max_messages)
        self._message_count = 0

        logger.debug(
            f"ContextManager: window={max_pairs} pairs, "
            f"system prompt ({len(self.system_prompt)} chars)"
        )

    def add_user_message(self, text: str) -> None:
        """Add a user message to context."""
        self._messages.append({
            "role": "user",
            "content": text.strip(),
            "_timestamp": time.time(),
        })
        self._message_count += 1

    def add_assistant_message(self, text: str) -> None:
        """Add an assistant response to context."""
        self._messages.append({
            "role": "assistant",
            "content": text.strip(),
            "_timestamp": time.time(),
        })

    def get_messages(self, include_system: bool = True) -> list[dict]:
        """
        Get the full message list ready for Ollama.
        
        Returns:
            List of {role, content} dicts with system prompt prepended.
        """
        messages = []

        if include_system:
            messages.append({
                "role": "system",
                "content": self.system_prompt,
            })

        # Filter out internal _timestamp field
        for msg in self._messages:
            messages.append({
                "role": msg["role"],
                "content": msg["content"],
            })

        return messages

    def inject_context(self, extra: str) -> None:
        """
        Inject additional context as a system message.
        Use this for memory recall, tool results, etc.
        """
        self._messages.append({
            "role": "system",
            "content": extra,
            "_timestamp": time.time(),
        })

    def clear(self) -> None:
        """Clear all conversation history."""
        self._messages.clear()
        logger.info("Conversation context cleared.")

    @property
    def message_count(self) -> int:
        """Total messages received this session."""
        return self._message_count

    @property
    def current_length(self) -> int:
        """Current messages in context window."""
        return len(self._messages)

    def summary(self) -> str:
        """Human-readable context state."""
        return (
            f"Context: {self.current_length}/{self.max_messages} messages "
            f"({self._message_count} total this session)"
        )
