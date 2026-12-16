"""Looked up before she is asked: one trip to the model instead of two.

"When is the next train?" takes a model two turns: one to decide to look, one to say
what it found. The question is plain enough to look it up straight away and send the
answer along. Only tools that read and change nothing, and only for a question; a
request ("remind me to catch the train") is left to the model. All her tools are still
there, so a wrong guess costs a few words.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

_LOGGER = logging.getLogger(__name__)
MOST = 2  # look-ups for one question
WITHIN = 4  # seconds for all of them: the question doesn't wait for a slow one
LONGEST = 2500  # characters of one result: more is for the model to ask for

# Something to do, not something to know.
_REQUEST = re.compile(
    r"\b(remind|remember|tell|let|set|add|put|turn|switch|play|print (?:me|a|an|my|the)|wake|start|stop|cancel|announce|"
    r"order|buy|make|move|delete|remove|note|write|send|schedule|plan|warn|if|unless)\b")
_TELL_ME = re.compile(r"\b(?:tell me|let me know) (?=about|what|when|how|if|whether|the)")
_ELSEWHERE = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend|week|month|year|yesterday)\b"
    r"|\bin (?!the\b|an?\b|my\b|here\b|\d)\w+")


def _forecast(said: str) -> dict[str, Any] | None:
    """Today or tomorrow, at home: that is all the forecast tool knows."""
    if _ELSEWHERE.search(said):
        return None
    return {"day": "tomorrow" if "tomorrow" in said else "today"}


def _events(said: str) -> dict[str, Any]:
    if "month" in said:
        return {"days": 31}
    return {"days": 1} if re.search(r"\b(today|tonight|tomorrow)\b", said) else {"days": 7}


def _plain(said: str) -> dict[str, Any]:
    return {}


READY: dict[str, tuple[re.Pattern[str], Callable[[str], dict[str, Any] | None]]] = {
    "next_train": (re.compile(r"\btrains?\b"), _plain),
    "bins": (re.compile(r"\b(bins?|trash|garbage|rubbish|recycling)\b"), _plain),
    "parcels": (re.compile(r"\b(parcels?|packages?|deliver(?:y|ies))\b"), _plain),
    "forecast": (re.compile(r"\b(weather|forecast|rain(?:ing|y)?|umbrella|sunny|snow(?:ing)?|need a (?:coat|jacket))\b"),
                 _forecast),
    "upcoming_events": (re.compile(r"\b(calendar|agenda|appointments?|my plans|any plans)\b"
                                   r"|what(?:'s| is| do i have)(?: happening| planned)? (?:on )?(?:for )?"
                                   r"(?:today|tomorrow|tonight|this week|this month)\b"), _events),
    "printer_status": (re.compile(r"\b(3d print(?:er)?|printer|(?:the|my) print(?:ing)?)\b"), _plain),
    "pets": (re.compile(r"^(?:has|have|did|is|are|was|were|when|who)\b.*\b(fed|feed|litter)\b"), _plain),
}


def wanted(text: str) -> list[tuple[str, dict[str, Any]]]:
    """The look-ups this question plainly asks for: tool and arguments."""
    said = _TELL_ME.sub("", text.lower().replace("’", "'").strip())
    if _REQUEST.search(said):
        return []
    found = []
    for name, (pattern, arguments) in READY.items():
        if pattern.search(said) and (args := arguments(said)) is not None:
            found.append((name, args))
    return found if len(found) <= MOST else []  # about everything at once: the model's to sort out


async def async_ready(hass: HomeAssistant, tools: list[llm.Tool], text: str,
                      llm_context: llm.LLMContext) -> str:
    """What was found, as lines for the model; empty when there is nothing to look up."""
    by_name = {t.name: t for t in tools}
    todo = [(by_name[name], args) for name, args in wanted(text) if name in by_name]
    if not todo:
        return ""

    async def one(tool: llm.Tool, args: dict[str, Any]) -> str:
        try:
            result = await tool.async_call(hass, llm.ToolInput(tool.name, args), llm_context)
        except Exception as err:  # noqa: BLE001 - the model can still use the tool itself
            _LOGGER.debug("Looking up %s in advance failed: %s", tool.name, err)
            return ""
        data = json.dumps(result.data, ensure_ascii=False, default=str)
        if result.error or len(data) > LONGEST:
            return ""
        return f"\nAlready looked up for this with {tool.name}, so don't call it again: {data}"

    tasks = [hass.async_create_task(one(*x), f"glados look-up {x[0].name}") for x in todo]
    done, late = await asyncio.wait(tasks, timeout=WITHIN)
    for task in late:
        task.cancel()
    return "".join(t.result() for t in tasks if t in done)
