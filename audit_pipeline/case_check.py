"""Shared mechanics of the one-call section checks (cc_scenario.py, hx_scenario.py).

A section check is: a prompt (patient note from case_note.py + the entries with ids + fixed questions), one call on
the base model, and code that turns the model's fixed-word answers into alerts. The model decides every alert; code
only maps its words to rule ids and merges alerts of one kind into one ("Duration is not written for 'Fever',
'Earpain'.").
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

SYSTEM = (
    "You are an expert prescription auditor for a general outpatient clinic in Bangladesh, checking another doctor's "
    "prescription while it is being written. You report only real problems a careful senior colleague would point "
    "out, and you never invent patient facts. Answer with JSON only."
)
STOP = '"end": true}'

# A problem found by the model: (kind, entry it is about, the model's own sentence or None for a fixed wording).
Problem = tuple[str, str, "str | None"]


def messages(task: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}]


def first_json(text: str) -> Any:
    start = text.find("{")
    if start < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[start:])[0]
    except ValueError:
        return None


def ids_in(value: Any, known: Mapping[str, str]) -> list[str]:
    """The ids in `value` (one id or a list) that name a real entry."""
    items = value if isinstance(value, list) else [value]
    return [str(i) for i in items if str(i) in known]


def merge(
    problems: list[Problem], *, section: str, rules: Mapping[str, str], templates: Mapping[str, str], high: set[str],
    titles: Mapping[str, str] | None = None, levels: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """One alert per kind of problem, naming every entry it applies to (in the doctor's order). A kind with a
    template gets that fixed wording; otherwise the model's sentences are joined. `titles` names a kind whose rule id
    the app has no title for (the app falls back to rule_name). `levels` gives a kind its own concern level (a "note"
    is shown softer than an error)."""
    groups: dict[str, dict[str, list[str]]] = {}
    for kind, entry, why in problems:
        g = groups.setdefault(kind, {"entries": [], "whys": []})
        if entry not in g["entries"]:
            g["entries"].append(entry)
        if why and why not in g["whys"]:
            g["whys"].append(why)
    out = []
    for kind, g in groups.items():
        quoted = ", ".join(f"'{e}'" for e in g["entries"])
        why = templates[kind].format(entries=quoted) if kind in templates else " ".join(g["whys"])
        out.append({
            "section": section,
            "rule_id": rules[kind],
            "rule_name": (titles or {}).get(kind, rules[kind]),  # the app shows it when it has no title for the id
            "why": why,
            "evidence": " | ".join(g["entries"]),
            "concern_level": (levels or {}).get(kind) or ("high" if kind in high else "moderate"),
            "confidence": "needs_review",
            "model_first": True,
        })
    return out


def ask(
    provider: Any, task: str, budget: int, prefix: str, parse: Callable[[str], list[dict[str, Any]] | None]
) -> tuple[list[dict[str, Any]], str] | None:
    """One call on the base model (adapter off), answer started with `prefix`; one retry on an unusable answer.
    None when both answers were unusable (the server then falls back to the two-layer check)."""
    for _attempt in range(2):
        text = provider.review(messages(task), budget, prefix=prefix, stop=STOP)
        findings = parse(text)
        if findings is not None:
            return findings, text
    return None
