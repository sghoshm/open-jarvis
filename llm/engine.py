"""
JARVIS — Ollama LLM Engine
Streams tokens from Ollama in real-time, feeding them to TTS
as complete sentences form (minimizes latency).
"""

import json
import time
import threading
from typing import Optional, Generator, Callable
import requests
from loguru import logger


class OllamaEngine:
    """
    Ollama REST API client with streaming support.
    
    Streams tokens from Ollama and can pipe completed sentences
    directly to TTS for low-latency voice response.
    
    Endpoint: http://localhost:11434/api/chat
    """

    # Sentence-ending punctuation for TTS streaming
    SENTENCE_TERMINATORS = {".", "!", "?", "\n"}
    # Min chars before we consider a TTS flush
    MIN_SENTENCE_CHARS = 30

    def __init__(self, config: dict):
        self.base_url = config.get("base_url", "http://localhost:11434")
        self.default_model = config.get("default_model", "llama3")
        self.timeout = config.get("timeout", 60)
        self.stream = config.get("stream", True)
        self._session = requests.Session()

    def is_ollama_running(self) -> bool:
        """Check if Ollama server is reachable."""
        try:
            r = self._session.get(f"{self.base_url}/api/tags", timeout=3)
            return r.status_code == 200
        except Exception:
            return False

    def list_models(self) -> list[str]:
        """Return list of models available in Ollama."""
        try:
            r = self._session.get(f"{self.base_url}/api/tags", timeout=5)
            data = r.json()
            return [m["name"] for m in data.get("models", [])]
        except Exception as e:
            logger.error(f"Failed to list models: {e}")
            return []

    def generate_stream(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        on_token: Optional[Callable[[str], None]] = None,
        on_sentence: Optional[Callable[[str], None]] = None,
    ) -> Generator[str, None, None]:
        """
        Stream tokens from Ollama.
        
        Args:
            messages: Chat history in OpenAI format [{role, content}, ...]
            model: Model name (uses default if None)
            on_token: Callback for each token as it arrives
            on_sentence: Callback when a sentence boundary is detected
                         (useful for piping directly to TTS)
                         
        Yields:
            Individual tokens as strings
        """
        model = model or self.default_model
        url = f"{self.base_url}/api/chat"

        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {
                "temperature": 0.7,
                "top_p": 0.9,
            },
        }

        logger.debug(f"Streaming from model '{model}'...")
        t_start = time.time()

        sentence_buffer = ""
        full_response = ""

        try:
            with self._session.post(
                url, json=payload, stream=True, timeout=self.timeout
            ) as response:
                response.raise_for_status()

                for line in response.iter_lines():
                    if not line:
                        continue

                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if data.get("done", False):
                        # Final flush
                        if sentence_buffer.strip() and on_sentence:
                            on_sentence(sentence_buffer.strip())
                        break

                    token = data.get("message", {}).get("content", "")
                    if not token:
                        continue

                    yield token
                    full_response += token
                    sentence_buffer += token

                    if on_token:
                        on_token(token)

                    # Detect sentence boundary for TTS streaming
                    if (
                        on_sentence
                        and len(sentence_buffer) >= self.MIN_SENTENCE_CHARS
                        and any(c in sentence_buffer for c in self.SENTENCE_TERMINATORS)
                    ):
                        # Find the last sentence terminator
                        last_term_idx = max(
                            sentence_buffer.rfind(c)
                            for c in self.SENTENCE_TERMINATORS
                            if c in sentence_buffer
                        )
                        if last_term_idx >= 0:
                            sentence = sentence_buffer[: last_term_idx + 1].strip()
                            sentence_buffer = sentence_buffer[last_term_idx + 1 :]
                            if sentence:
                                on_sentence(sentence)

        except requests.exceptions.ConnectionError:
            error_msg = (
                "Cannot connect to Ollama. "
                "Please ensure Ollama is running: ollama serve"
            )
            logger.error(error_msg)
            yield error_msg
        except requests.exceptions.Timeout:
            logger.error("Ollama request timed out.")
            yield "Sorry, the model timed out. Please try again."
        except Exception as e:
            logger.error(f"Ollama streaming error: {e}")
            yield f"Error: {e}"

        elapsed = time.time() - t_start
        tokens = len(full_response.split())
        logger.debug(f"Generated ~{tokens} tokens in {elapsed:.1f}s")

    def generate(
        self,
        messages: list[dict],
        model: Optional[str] = None,
    ) -> str:
        """
        Non-streaming generation. Returns complete response.
        Use generate_stream for voice interactions.
        """
        return "".join(self.generate_stream(messages, model=model))

    def check_model_available(self, model_name: str) -> bool:
        """Check if a specific model is already pulled in Ollama."""
        return any(
            m.startswith(model_name) for m in self.list_models()
        )
