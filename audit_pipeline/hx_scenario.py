"""Past history checked as one case, in one base-model call, against the patient note (case_note.py).

The note holds everything written before the past history (complaints, screening, examination, results); the
history entries are listed apart from it with ids, as the entries to judge. The model answers fixed words per entry
(B1-B4), then for the history as a whole (B5-B6); code maps the words to the clinic protocol's rule ids
(configs/protocol.yaml "Hx") and merges alerts of one kind into one.
  B1 not medical -> Hx.term.unclear     B2 timing cannot be true -> Hx.time.plausibility
  B3 not possible for this patient -> Hx.context.demo     B4 allergen, operation or which disease missing -> Hx.detail
  B5 same condition twice, or one entry denies another -> Hx.duplicate
  B6 contradicts today's note -> Hx.context.conflict
No open "any other problem" question: in tests it only repeated complaint problems (Dec 2026).
HX_CHECK=model in .env switches back to the two-layer check.
"""

from __future__ import annotations

import re
from datetime import date
from collections.abc import Mapping
from typing import Any

from .case_check import Problem, ask, first_json, ids_in, merge, messages
from .case_note import patient_note

TASK = """PATIENT NOTE (labels high/low/normal come from reference ranges), today {today}:
{note}

PAST HISTORY (ids in brackets):
{entries}

Check whether this past history is clinically valid for this patient and complete enough for safe care today.
Judge as an experienced clinician, using your own medical knowledge and this clinic's standard.
For EACH history id, in order:
B1  "term": "medical" if it names a condition, operation, allergy, medicine or habit, in any wording, language or
    shorthand, also a bare heading or a vague condition (B4 judges what it lacks). "not_medical" if it is a name,
    a number or not a health matter; for such an entry write only its id and term.
B2  "timing_believable": if a duration, onset or year is written, can it be true for this patient's age and today's
    date? "n/a" if none is written; a missing timing is not a problem. "of N weeks" or "for N years" is how long it
    has lasted up to today, not when it ended: "pregnancy of 14 weeks" means 14 weeks pregnant today.
B3  "possible": leaving the timing aside, can this history be true for this patient's sex, age and anatomy?
    Unusual is still "yes".
B4  "detail": clinic standard: only three details are asked for, and nothing more (no reaction, subtype, stage,
    duration or control). "missing_allergen" if an allergy does not name what the patient is allergic to;
    "missing_operation" if a surgery does not name the operation in any words; "missing_type" if a condition is
    too vague to tell which disease it is (a disease named in common words is enough);
    otherwise "complete".

Then for the history as a whole (usually none of these):
B5  "duplicates": ids that say the same thing twice in different words, or that contradict each other.
B6  "conflicts": an id that directly contradicts today's note, after allowing for illness that is resolved,
    treated or comes and goes; one short sentence why.

Write "problem" (one short sentence) only when "possible" or "timing_believable" is "no".
Answer with JSON only:
{{"history": [{{"id": "H1", "term": "medical|not_medical", "timing_believable": "yes|no|n/a", "possible": "yes|no", "detail": "complete|missing_allergen|missing_operation|missing_type", "problem": ""}}, {{"id": "H2", "term": "not_medical"}}, ... one for each of the {count} entries],
 "duplicates": [{{"ids": ["H1", "H2"]}}],
 "conflicts": [{{"id": "H1", "reason": "one short sentence"}}],
 "end": true}}"""

_PREFIX = '{"history": ['
_CHOICES = {
    "possible": {"yes", "no"},
    "timing_believable": {"yes", "no", "n/a"},
    "detail": {"complete", "missing_allergen", "missing_operation", "missing_type"},
}
_RULES = {
    "term": "Hx.term.unclear", "demo": "Hx.context.demo", "time": "Hx.time.plausibility",
    "missing_allergen": "Hx.detail", "missing_operation": "Hx.detail", "missing_type": "Hx.detail",
    "duplicate": "Hx.duplicate", "conflict": "Hx.context.conflict",
}
_TEMPLATES = {
    "term": "Not understandable as a medical history: {entries}.",
    "missing_allergen": "The allergy is written without what the patient is allergic to: {entries}.",
    "missing_operation": "The operation is not named: {entries}.",
    "missing_type": "Which condition it is, is not written: {entries}.",
    "duplicate": "The same condition is written twice or as both present and absent: {entries}.",
}


def history_entries(row: Mapping[str, Any]) -> list[str]:
    return [s.strip() for s in re.split(r"[\n;]", str(row.get("Past_History", "") or "")) if s.strip()]


def build_task(row: Mapping[str, Any]) -> str:
    entries = history_entries(row)
    return TASK.format(
        note=patient_note(row, exclude=("Past_History",)),
        today=str(row.get("Visit_Date") or "")[:10] or date.today().isoformat(),
        entries="; ".join(f"[H{i}] {text}" for i, text in enumerate(entries, 1)),
        count=len(entries),
    )


def build_messages(row: Mapping[str, Any]) -> list[dict[str, str]]:
    return messages(build_task(row))


def parse_answer(text: str, entries: list[str]) -> list[dict[str, Any]] | None:
    """Alerts from the model's decisions; None when the answer is unusable (the caller retries or falls back)."""
    data = first_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("history"), list):
        return None
    by_id = {f"H{i}": entry for i, entry in enumerate(entries, 1)}
    decided = {str(i.get("id")): i for i in data["history"] if isinstance(i, Mapping) and str(i.get("id")) in by_id}
    if set(decided) != set(by_id):
        return None  # an entry was skipped: not a complete check
    problems: list[Problem] = []
    flagged: set[str] = set()
    unclear: set[str] = set()
    for hid, entry in by_id.items():
        item = decided[hid]
        term = str(item.get("term", "")).strip().casefold()
        if term not in {"medical", "not_medical"}:
            return None
        if term == "not_medical":
            unclear.add(hid)
            problems.append(("term", entry, None))
            continue
        v = {k: str(item.get(k, "")).strip().casefold() for k in _CHOICES}
        if any(value not in _CHOICES[k] for k, value in v.items()):
            return None
        problem = str(item.get("problem") or "").strip()
        found: list[Problem] = []
        if v["possible"] == "no":
            found.append(("demo", entry, problem or f"'{entry}' cannot be true for this patient."))
        elif v["timing_believable"] == "no":  # moot for a history that cannot be true at all
            found.append(("time", entry, problem or f"The timing written for '{entry}' cannot be true."))
        if v["detail"] != "complete":
            found.append((v["detail"], entry, None))
        if found:
            flagged.add(hid)
        problems += found
    clear = set(by_id) - unclear
    for item in data.get("duplicates") or []:
        ids = list(dict.fromkeys(i for i in ids_in(item.get("ids") if isinstance(item, Mapping) else None, by_id)
                                 if i in clear))
        if len(ids) >= 2:
            problems += [("duplicate", by_id[i], None) for i in ids]
            flagged.update(ids)
    for item in data.get("conflicts") or []:  # B6: only on entries not already flagged
        reason = str(item.get("reason", "")).strip() if isinstance(item, Mapping) else ""
        for hid in ids_in(item.get("id"), by_id) if reason else []:
            if hid in clear - flagged:
                problems.append(("conflict", by_id[hid], reason))
                flagged.add(hid)
    return merge(problems, section="Hx", rules=_RULES, templates=_TEMPLATES, high={"demo"})


def audit_history(provider: Any, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Runs the check; None when the model gave no usable answer twice (the server falls back to the old check)."""
    entries = history_entries(row)
    note = patient_note(row)
    if not entries:
        return {"findings": [], "patient_note": note}
    answer = ask(provider, build_task(row), min(1600, 200 + 70 * len(entries)), _PREFIX,
                 lambda t: parse_answer(t, entries))
    return None if answer is None else {"findings": answer[0], "patient_note": note, "raw": answer[1]}


__all__ = ["audit_history", "build_messages", "history_entries", "parse_answer"]
