"""Her answer, spoken while it is still being written.

Home Assistant hands every piece of text a chat agent writes to the voice, when the
voice can start before the text is complete. Those pieces are raw: emoji, "°C" and
asterisks would be read out, and an agent that failed halfway leaves half a sentence in
front of the next one's answer. Aloud sits in between: it passes on whole sentences,
cleaned, and knows whether anything was said yet.
"""

from __future__ import annotations

from collections.abc import Callable
import re
from typing import Any

from .speech import clean_for_speech

# The end of a sentence, with the space after it; not the "1." of a list.
_END = re.compile(r"(?<!\d)[.!?]+[)\"'”]*(?=\s)|\n")


class Sentences:
    """Pieces of text in, whole clean sentences out."""

    def __init__(self) -> None:
        self._rest = ""

    def feed(self, piece: str) -> str:
        self._rest += piece
        ends = list(_END.finditer(self._rest))
        if not ends:
            return ""
        cut = ends[-1].end()
        whole, self._rest = self._rest[:cut], self._rest[cut:]
        return self._clean(whole)

    def rest(self) -> str:
        whole, self._rest = self._rest, ""
        return self._clean(whole)

    @staticmethod
    def _clean(text: str) -> str:
        cleaned = clean_for_speech(text)
        return f"{cleaned} " if cleaned else ""


class Aloud:
    """Stands between a chat log and whoever listens to it, for one agent's answer."""

    def __init__(self, listener: Callable[[Any, dict], None] | None,
                 started: Callable[[], None] | None = None) -> None:
        self._listener = listener
        self._started = started  # called at the first sign of life
        self._alive = False
        self._role = ""
        self._sentences = Sentences()
        self.said = ""  # passed on to the voice so far

    def __call__(self, chat_log: Any, delta: dict) -> None:
        if not self._alive:
            self._alive = True
            if self._started:
                self._started()
        rest = dict(delta)
        if role := rest.get("role"):
            self.finish(chat_log)  # a new message: the last one is complete
            self._role = role
        content = rest.pop("content", None) if self._role == "assistant" else None
        if rest.get("tool_calls"):
            self._say(chat_log, self._sentences.feed(content or ""))
            content = None
            self.finish(chat_log)
        if rest and self._listener:
            self._listener(chat_log, rest)
        if content:
            self._say(chat_log, self._sentences.feed(content))

    def finish(self, chat_log: Any) -> None:
        self._say(chat_log, self._sentences.rest())

    def _say(self, chat_log: Any, text: str) -> None:
        if not text:
            return
        self.said += text
        if self._listener:
            self._listener(chat_log, {"content": text})
