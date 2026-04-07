"""
JARVIS — LLM Model Router
Selects the optimal model based on detected task type.
"""

import re
from loguru import logger


class ModelRouter:
    """
    Routes user queries to the most suitable LLM model.
    
    Analyzes query content to choose between:
    - Fast model (phi3): Simple questions, quick commands
    - General model (llama3): Reasoning, conversation
    - Code model (deepseek-coder): Programming tasks
    - Vision model (llava): Image/screenshot analysis
    """

    CODE_PATTERNS = [
        r"\bcode\b", r"\bscript\b", r"\bprogram\b", r"\bfunction\b",
        r"\bpython\b", r"\bjavascript\b", r"\bpowershell\b",
        r"\bwrite.+code\b", r"\bdebug\b", r"\bfix.+error\b",
        r"\bimport\b", r"\bclass\b", r"\bdef\b",
    ]

    FAST_PATTERNS = [
        r"^what time", r"^what('s| is) (the time|today)", r"^open\b",
        r"^(run|launch|start|close|kill)\b", r"^volume\b",
        r"^(yes|no|ok|okay|cancel|stop)\b", r"^(thanks|thank you)\b",
    ]

    VISION_PATTERNS = [
        r"\b(screenshot|screen|image|picture|photo|look at|what('s| is) on)\b",
        r"\b(describe|analyze|read).+(screen|image|photo|picture)\b",
        r"\bwhat do you see\b",
    ]

    def __init__(self, config: dict):
        self.models = config.get("models", {})
        self.default = config.get("default_model", "llama3")

        self._code_re = [re.compile(p, re.IGNORECASE) for p in self.CODE_PATTERNS]
        self._fast_re = [re.compile(p, re.IGNORECASE) for p in self.FAST_PATTERNS]
        self._vision_re = [re.compile(p, re.IGNORECASE) for p in self.VISION_PATTERNS]

        logger.debug(f"ModelRouter: default={self.default}, models={self.models}")

    def route(self, query: str, has_image: bool = False) -> str:
        """
        Select the best model for this query.
        
        Args:
            query: User's input text
            has_image: Whether an image/screenshot is attached
            
        Returns:
            Model name string for Ollama
        """
        if has_image:
            model = self.models.get("vision", "llava")
            logger.debug(f"Router: vision task → {model}")
            return model

        if any(p.search(query) for p in self._code_re):
            model = self.models.get("code", self.default)
            logger.debug(f"Router: code task → {model}")
            return model

        if any(p.match(query) for p in self._fast_re):
            model = self.models.get("fast", self.default)
            logger.debug(f"Router: fast task → {model}")
            return model

        if any(p.search(query) for p in self._vision_re):
            model = self.models.get("vision", self.default)
            logger.debug(f"Router: vision task → {model}")
            return model

        logger.debug(f"Router: general task → {self.default}")
        return self.default
