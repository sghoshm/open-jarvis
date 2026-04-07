"""
JARVIS — AGI ReAct Agent Daemon
Replaces the simple chatbot loop with: Think → Act → Observe → Repeat → Speak
"""
from __future__ import annotations

import time
import re
import queue
import threading
from enum import Enum, auto
from typing import Optional, Callable
from pathlib import Path
from loguru import logger


class JarvisState(Enum):
    IDLE        = auto()
    WAKE_DETECTED = auto()
    LISTENING   = auto()
    PROCESSING  = auto()
    ACTING      = auto()    # executing a tool
    SPEAKING    = auto()
    ERROR       = auto()


class JarvisDaemon:
    """
    Central AGI orchestrator for JARVIS.

    Implements the ReAct (Reasoning + Acting) agent loop:
      1. User input arrives
      2. LLM thinks — may emit ACTION: lines to call tools
      3. Execute all requested tools → inject results back
      4. LLM synthesizes final answer from results
      5. Speak final answer

    Max 5 tool-call iterations per query to prevent infinite loops.
    """

    MAX_REACT_ITERATIONS = 5

    def __init__(
        self,
        stt,
        tts,
        llm_engine,
        context,
        router,
        config: dict,
        skill_registry=None,
        memory=None,
        on_state_change: Optional[Callable[[JarvisState], None]] = None,
    ):
        self.stt    = stt
        self.tts    = tts
        self.llm    = llm_engine
        self.context = context
        self.router  = router
        self.config  = config
        self.memory  = memory          # EpisodicMemory instance or None
        self.on_state_change = on_state_change

        # Import skills lazily via the registry
        self._load_skills()

        self._state = JarvisState.IDLE
        self._stop_event = threading.Event()
        self._input_queue: queue.Queue = queue.Queue()
        self._response_buffer: list[str] = []
        self._first_sentence_spoken = False

        # Stats
        self._total_queries = 0
        self._session_start = time.time()

    # ── Skill Loading ────────────────────────────────────────────
    def _load_skills(self) -> None:
        """Import all skill modules so their @skill decorators register."""
        skill_modules = [
            "skills.web_search",
            "skills.sysinfo",
            "skills.filesystem",
            "skills.processes",
            "skills.code_runner",
        ]
        for mod in skill_modules:
            try:
                __import__(mod)
                logger.debug(f"Loaded skill module: {mod}")
            except Exception as e:
                logger.warning(f"Skill module {mod} failed to load: {e}")

        from skills.registry import list_skills
        logger.info(f"Skills available: {', '.join(list_skills())}")

    # ── State Machine ────────────────────────────────────────────
    @property
    def state(self) -> JarvisState:
        return self._state

    def _set_state(self, new_state: JarvisState) -> None:
        if self._state != new_state:
            logger.debug(f"State: {self._state.name} → {new_state.name}")
            self._state = new_state
            if self.on_state_change:
                try:
                    self.on_state_change(new_state)
                except Exception as e:
                    logger.error(f"State callback error: {e}")

    # ── Trigger Detection ────────────────────────────────────────
    def _check_triggers(self, text: str) -> Optional[str]:
        """Check for special hardcoded trigger phrases before hitting LLM."""
        from audio.sound_player import fetch_and_play_song

        clean = re.sub(r"[^a-z0-9\s']", "", text.lower().strip())
        COOK_TRIGGERS = {
            "let's cook", "lets cook", "let us cook",
            "let's get it", "cook mode", "suit up", "power up",
        }
        if any(t in clean for t in COOK_TRIGGERS):
            self._set_state(JarvisState.SPEAKING)
            fetch_and_play_song(
                query="Should I Stay or Should I Go The Clash official audio",
                filename="lets_cook.mp3",
                blocking=False,
                duration_s=30,
            )
            response = "Let's get it, Boss. All systems online."
            self.tts.speak_async(response)
            self.context.add_user_message(text)
            self.context.add_assistant_message(response)
            self._total_queries += 1
            self._set_state(JarvisState.IDLE)
            return response

        return None

    # ── ReAct Agent Loop ─────────────────────────────────────────
    def process_input(self, text: str) -> str:
        """
        Main entry point. Runs the full ReAct loop:
          Think → Act → Observe → (repeat up to MAX_REACT_ITERATIONS) → Speak
        """
        text = text.strip()
        if not text:
            return ""

        # Triggers bypass LLM entirely
        trigger = self._check_triggers(text)
        if trigger is not None:
            return trigger

        self._total_queries += 1
        self._set_state(JarvisState.PROCESSING)

        # Inject relevant episodic memories
        if self.memory:
            memories = self.memory.search(text)
            if memories:
                self.context.inject_context(memories)

        self.context.add_user_message(text)
        self._first_sentence_spoken = False

        model = self.router.route(text)
        final_response = ""

        from skills.registry import parse_actions, execute_action

        for iteration in range(self.MAX_REACT_ITERATIONS):
            messages = self.context.get_messages()
            self._response_buffer = []
            llm_output = ""

            try:
                for token in self.llm.generate_stream(
                    messages,
                    model=model,
                    on_token=lambda t: self._response_buffer.append(t),
                    on_sentence=self._on_sentence,
                ):
                    if self._stop_event.is_set():
                        break
                    llm_output += token
            except Exception as e:
                logger.error(f"LLM error on iteration {iteration}: {e}")
                final_response = "I hit an error processing that. Try again, Boss."
                break

            # Parse for tool calls
            actions = parse_actions(llm_output)

            if not actions:
                # No tool calls → this IS the final answer
                final_response = llm_output
                break

            # Execute all requested tools
            self._set_state(JarvisState.ACTING)
            tool_results = []
            for action in actions:
                name = action["name"]
                args = action["args"]
                logger.info(f"Tool call [{iteration+1}]: {name}({args})")
                result = execute_action(name, args)
                tool_results.append(f"[TOOL: {name}]\n{result}")
                logger.debug(f"Tool result: {result[:200]}")

            # Feed results back into context
            tool_block = "\n\n".join(tool_results)
            self.context.inject_context(
                f"[TOOL RESULTS — iteration {iteration+1}]\n{tool_block}\n"
                f"Now synthesize a concise final answer from these results."
            )
            self._set_state(JarvisState.PROCESSING)
            # Loop again — LLM will now answer using the tool results

        else:
            # Hit max iterations
            logger.warning("ReAct loop hit max iterations")
            final_response = llm_output or "I couldn't complete that in time, Boss."

        # Store in episodic memory
        if self.memory and final_response:
            self.memory.store(text, final_response)

        self.context.add_assistant_message(final_response)
        self._set_state(JarvisState.IDLE)
        return final_response

    def _on_sentence(self, sentence: str) -> None:
        """Called when LLM produces a sentence boundary — speaks it immediately."""
        if not self._stop_event.is_set() and sentence.strip():
            # Don't speak ACTION: lines — those are tool commands, not output
            if sentence.strip().startswith("ACTION:"):
                return
            if not self._first_sentence_spoken:
                self._first_sentence_spoken = True
                self._set_state(JarvisState.SPEAKING)
            self.tts.speak_async(sentence)

    def _speak_response(self, text: str) -> None:
        self._set_state(JarvisState.SPEAKING)
        self.tts.speak(text)
        self._set_state(JarvisState.IDLE)

    # ── Audio Input Path ─────────────────────────────────────────
    def process_audio(self, audio_bytes: bytes) -> str:
        self._set_state(JarvisState.LISTENING)
        result = self.stt.transcribe(audio_bytes)
        if not result or not result.text.strip():
            logger.debug("Empty transcription — ignoring.")
            self._set_state(JarvisState.IDLE)
            return ""

        IGNORE = {"thank you", "thanks", "you", ".", "bye", "goodbye", "see you", "", " "}
        if result.text.strip().lower() in IGNORE:
            self._set_state(JarvisState.IDLE)
            return ""

        logger.info(f"Heard: '{result.text}' (conf={result.confidence:.2f})")
        return self.process_input(result.text)

    # ── Control ──────────────────────────────────────────────────
    def stop(self) -> None:
        self._stop_event.set()
        self.tts.stop()

    def uptime(self) -> str:
        elapsed = time.time() - self._session_start
        h, rem = divmod(int(elapsed), 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def stats(self) -> dict:
        return {
            "uptime": self.uptime(),
            "total_queries": self._total_queries,
            "context_length": self.context.current_length,
            "state": self._state.name,
            "memories": self.memory.count if self.memory else 0,
        }
