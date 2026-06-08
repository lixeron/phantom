"""
LLM client for Phantom.
Wraps the Anthropic API to generate personality-matched response suggestions.
"""

import json
import logging

logger = logging.getLogger("phantom-ai")


class LLMClient:
    def __init__(self, provider: str, api_key: str, model: str, max_tokens: int = 1024):
        self.provider = provider
        self.api_key = api_key
        self.model = model
        self.max_tokens = max_tokens
        self._client = None
        self._setup()

    def _setup(self):
        if not self.api_key:
            logger.warning("LLM API key not set — suggestions disabled. Add api_key to ~/.phantom/phantom.toml")
            return

        if self.provider == "anthropic":
            try:
                import anthropic
                self._client = anthropic.Anthropic(api_key=self.api_key)
                logger.info(f"LLM ready: Anthropic / {self.model}")
            except ImportError:
                logger.error("anthropic package not installed — run: pip install anthropic")
            except Exception as e:
                logger.error(f"Anthropic client init failed: {e}")
        else:
            logger.error(f"Unsupported LLM provider: '{self.provider}' (supported: anthropic)")

    @property
    def is_ready(self) -> bool:
        return self._client is not None

    def generate_suggestions(self, system_prompt: str, user_message: str) -> list[str]:
        """Call the LLM synchronously and return up to 3 suggestion strings."""
        if not self._client:
            return []

        try:
            if self.provider == "anthropic":
                return self._anthropic_call(system_prompt, user_message)
        except Exception as e:
            logger.error(f"LLM generation failed: {e}")
        return []

    def _anthropic_call(self, system_prompt: str, user_message: str) -> list[str]:
        response = self._client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )

        raw = response.content[0].text.strip()

        # Strip markdown code fences if the model wrapped the JSON
        if raw.startswith("```"):
            start = raw.find("[")
            end = raw.rfind("]") + 1
            if start != -1 and end > start:
                raw = raw[start:end]

        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(s).strip() for s in parsed[:3] if s]
        return []
