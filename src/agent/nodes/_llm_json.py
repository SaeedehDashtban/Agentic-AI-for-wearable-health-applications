"""Parse the single JSON object an LLM was asked to return (tolerates code fences / prose)."""

from __future__ import annotations

import json
import re

FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json_object(reply: str) -> dict | None:
    candidates = [m.group(1) for m in FENCE.finditer(reply)] + [reply]
    for text in candidates:
        text = text.strip()
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            continue
        try:
            obj = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None
