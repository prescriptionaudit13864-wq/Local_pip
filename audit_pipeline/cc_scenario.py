"""Chief complaints checked as one case, in one base-model call, against the patient note (case_note.py).

The model answers fixed words per complaint (A1-A5), then for the case as a whole (A7 abnormal readings, A8 screening
typing errors, A6 anything else); code maps the words to the rule ids below and merges alerts of one kind into one.
  A1 invalid -> CC.1      A2 not possible for this patient -> CC.demo     A3 duration missing -> CC.3
  A3 duration not believable -> CC.time    A4 severity missing -> CC.2      A5 site or side missing -> CC.4
  A7 abnormal reading no complaint describes -> CC.hs    A8 screening value is a typing error -> CC.hs
  A6 other -> CC.other
Before any complaint is written (the app asks when screening is saved) only A8 is asked (audit_screening_values).
CC_CHECK=model in .env switches back to the two-layer check.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .case_check import STOP, Problem, ask, first_json, ids_in, merge, messages
from .case_note import abnormal_findings, impossible_readings, patient_note

TASK = """PATIENT NOTE (labels high/low/normal come from reference ranges):
{note}

CHIEF COMPLAINTS, one case (ids in brackets):
{complaints}

Judge each complaint as an experienced clinician, using your own medical knowledge; where a question states this
clinic's standard (from its physicians), follow it even if general practice would ask for more or less.
For EACH complaint id, in order, first write the facts, then decide:
A1  "known_as": the complaint as a standard medical term, judged exactly as written, or "unknown" if it is not a
    recognizable medical term or abbreviation in any language (do not guess what was meant). "term": "valid" for a
    symptom, a health concern, a bodily state the patient comes in with, or another reason for the visit (also a
    visit for follow up, paperwork or test results); "invalid" for a name, a number, an unknown word or something
    that is not a health matter. For an invalid entry write only its id, known_as and term.
A2  "part": the body part or organ the complaint is in, also when the symptom's own name contains it; "whole body"
    for a symptom of the whole body; "none" for a visit that is not about a symptom; "not written" for a pain,
    swelling, rash or discharge whose place is not said. "possible": can this complaint occur in this patient,
    given sex, age and that part? "no" only when the patient does not have that part. Unusual is still "yes".
    "paired": do people have more than one of that part, "yes" or "no". "one_sided": when paired, can this symptom be
    in just one of them, "yes" or "no"; "n/a" when not paired. "side": when paired and one-sided, the side written in this entry ("left",
    "right", "both" or which one), or "missing"; otherwise "not_needed".
A3  "duration_text": the duration or onset written in THIS entry only, or "none" (clinic standard: a duration in
    another entry does not count). "duration": "written", "missing", or "not_needed" for a visit that is not about
    a symptom. "believable": could this symptom really have lasted that long? Clinic standard: a duration far longer
    than this symptom usually lasts is usually a typing error: "no". "n/a" if none is written.
A4  "urgent": clinic standard: could how bad this symptom is decide whether the patient needs emergency care today?
    "no" for ordinary complaints and for any symptom present for weeks. "severity": when urgent, "written" if the
    entry says how bad, otherwise "missing"; "not_needed" when not urgent.

Then for the case as a whole. A complaint that today's readings do not confirm is not a problem.
{findings_task}{values_task}A6  "other": a specific problem with the complaints that would change care and is not reported above. Usually
    none.

Write "problem" (one short sentence) only when "possible" or "believable" is "no".
Answer with JSON only:
{{"complaints": [{{"id": "CC1", "known_as": "", "term": "valid|invalid", "part": "", "possible": "yes|no", "paired": "yes|no", "one_sided": "yes|no|n/a", "side": "left|right|both|...|missing|not_needed", "duration_text": "", "duration": "written|missing|not_needed", "believable": "yes|no|n/a", "urgent": "yes|no", "severity": "written|missing|not_needed", "problem": ""}}, {{"id": "CC2", "known_as": "unknown", "term": "invalid"}}, ... one for each of the {count} complaints],{findings_schema}{values_schema}
 "other": [{{"ids": ["CC1"], "reason": "one short sentence"}}],
 "end": true}}"""

_FINDINGS_TASK = """A7  ABNORMAL READINGS today: {findings}. For each reading, first "felt_as": the symptom a patient feels from
    it, or from what usually comes with it; then "described_by": the id of the complaint that states that symptom,
    or "none". Clinic standard: a complaint about an illness that could cause the reading is not enough.
"""
_FINDINGS_SCHEMA = '\n "findings": [{"id": "F1", "felt_as": "", "described_by": "CC1|none"}, ... one for each reading],'
_VALUES_TASK = """A8  VALUES no living patient can have: {values}. For each, "typo": "yes" if it is a typing error to
    correct, "no" if it could be a real reading.
"""
_VALUES_SCHEMA = '\n "values": [{"id": "V1", "typo": "yes|no"}, ... one for each value],'

_SCREENING_TASK = """PATIENT NOTE:
{note}

These screening values are outside what a living patient can have: {values}. For each, "typo": "yes" if it is a
typing error to correct, "no" if it could be a real reading.
Answer with JSON only:
{{"values": [{{"id": "V1", "typo": "yes|no"}}, ... one for each value], "end": true}}"""

_PREFIX = '{"complaints": ['
_CHOICES = {
    "possible": {"yes", "no"},
    "paired": {"yes", "no"},
    "one_sided": {"yes", "no", "n/a", "not_needed"},
    "believable": {"yes", "no", "n/a"},
    "duration": {"written", "missing", "not_needed"},
    "urgent": {"yes", "no"},
    "severity": {"written", "missing", "not_needed"},
}
_RULES = {
    "term": "CC.1", "demo": "CC.demo", "duration": "CC.3", "time": "CC.time", "severity": "CC.2", "site": "CC.4",
    "side": "CC.4", "hs": "CC.hs", "typo": "CC.hs", "other": "CC.other",
}
_TEMPLATES = {
    "term": "Non-medical terms, not clinical complaints: {entries}.",
    "duration": "Duration is not written for {entries}.",
    "severity": "Severity is not written for {entries}; it decides how urgent care is.",
    "site": "Where the symptom is, is not written for {entries}.",
    "side": "Which side (left, right or both) is not written for {entries}.",
    "hs": "Recorded today but no complaint describes it: {entries}.",
    "typo": "Screening value not possible, probably a typing error: {entries}. Please correct it.",
}


def complaint_entries(row: Mapping[str, Any]) -> list[str]:
    """One entry per complaint line the doctor wrote (a line may hold several symptoms sharing a duration)."""
    return [s.strip() for s in re.split(r"[\n;]", str(row.get("Chief_Complaint", "") or "")) if s.strip()]


def _listed(prefix: str, items: list[str]) -> str:
    return "; ".join(f"[{prefix}{i}] {text}" for i, text in enumerate(items, 1))


def build_task(row: Mapping[str, Any]) -> str:
    entries = complaint_entries(row)
    findings, values = abnormal_findings(row), impossible_readings(row)
    return TASK.format(
        note=patient_note(row, include_cc=False),
        complaints=_listed("CC", entries),
        count=len(entries),
        findings_task=_FINDINGS_TASK.format(findings=_listed("F", findings)) if findings else "",
        findings_schema=_FINDINGS_SCHEMA if findings else "",
        values_task=_VALUES_TASK.format(values=_listed("V", values)) if values else "",
        values_schema=_VALUES_SCHEMA if values else "",
    )


def build_messages(row: Mapping[str, Any]) -> list[dict[str, str]]:
    return messages(build_task(row))


def _numbered(items: Any, letter: str, count: int) -> list[tuple[int, Mapping[str, Any]]]:
    """(index, answer) for each answer whose id is F1, V2... within range; answers the model skipped raise nothing."""
    out = []
    for item in items or []:
        if isinstance(item, Mapping):
            m = re.fullmatch(rf"{letter}(\d+)", str(item.get("id", "")))
            if m and 0 < int(m[1]) <= count:
                out.append((int(m[1]) - 1, item))
    return out


def _typos(data: Mapping[str, Any], values: list[str]) -> list[Problem]:
    return [("typo", values[i], None) for i, item in _numbered(data.get("values"), "V", len(values))
            if str(item.get("typo", "")).strip().casefold() == "yes"]


def parse_answer(
    text: str, entries: list[str], readings: list[str] = (), values: list[str] = ()
) -> list[dict[str, Any]] | None:
    """Alerts from the model's decisions; None when the answer is unusable (the caller then retries or falls back)."""
    data = first_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("complaints"), list):
        return None
    by_id = {f"CC{i}": entry for i, entry in enumerate(entries, 1)}
    decided = {str(i.get("id")): i for i in data["complaints"] if isinstance(i, Mapping) and str(i.get("id")) in by_id}
    if set(decided) != set(by_id):
        return None  # a complaint was skipped: not a complete check
    problems: list[Problem] = []
    unclear: set[str] = set()
    flagged: set[str] = set()
    for cid, entry in by_id.items():
        item = decided[cid]
        term = str(item.get("term", "")).strip().casefold()
        if term not in {"valid", "invalid"}:
            return None
        if term == "invalid":
            unclear.add(cid)
            problems.append(("term", entry, None))  # A1 stops the other checks for this complaint only
            continue
        # Each decision follows the facts the model wrote for it (known name; part, paired, side found; the duration
        # as written; whether severity decides emergency care). A left-out answer raises nothing; an answer outside
        # the fixed words makes the whole answer unusable.
        v = {k: str(item.get(k, "")).strip().casefold() for k in _CHOICES}
        if any(value and value not in _CHOICES[k] for k, value in v.items()) or not v["possible"]:
            return None
        part = str(item.get("part", "")).strip().casefold()
        side = str(item.get("side", "")).strip().casefold()
        problem = str(item.get("problem") or "").strip()
        found: list[Problem] = []
        if v["possible"] == "no":
            found.append(("demo", entry, problem or f"'{entry}' cannot happen in this patient."))
        if v["duration"] == "missing":
            found.append(("duration", entry, None))
        elif v["believable"] == "no" and v["possible"] == "yes":  # moot for an impossible complaint
            found.append(("time", entry, problem or f"The duration written for '{entry}' is not believable."))
        if v["severity"] == "missing" and v["urgent"] != "no":
            found.append(("severity", entry, None))
        if part == "not written":
            found.append(("site", entry, None))
        elif side == "missing" and v["paired"] != "no" and v["one_sided"] != "no":
            found.append(("side", entry, None))
        if found:
            flagged.add(cid)
        problems += found
    # A7: a reading raises an alert only when the model names no real, clear complaint for it.
    clear = set(by_id) - unclear
    unexplained = [readings[i] for i, item in _numbered(data.get("findings"), "F", len(readings))
                   if str(item.get("described_by", "")).strip() not in clear]
    problems += [("hs", reading, None) for reading in unexplained]
    problems += _typos(data, list(values))
    # A6 must be new: not on an entry already flagged or non-medical, and not next to an unexplained reading (it
    # restated "very low SpO2 but only a cough").
    for item in data.get("other") or []:
        reason = str(item.get("reason", "")).strip() if isinstance(item, Mapping) else ""
        if reason and not unexplained:
            problems += [("other", by_id[c], reason) for c in ids_in(item.get("ids"), by_id) if c in clear - flagged]
    return merge(problems, section="CC", rules=_RULES, templates=_TEMPLATES, high={"demo"})


def audit_screening_values(provider: Any, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Screening written, no complaints yet: only A8, so a mistyped 999 F is shown before the screening is saved.
    No model call when no value is impossible."""
    values = impossible_readings(row)
    note = patient_note(row)
    if not values:
        return {"findings": [], "patient_note": note}

    def parse(text: str) -> list[dict[str, Any]] | None:
        data = first_json(text)
        if not isinstance(data, Mapping) or not isinstance(data.get("values"), list):
            return None
        return merge(_typos(data, values), section="CC", rules=_RULES, templates=_TEMPLATES, high=set())

    task = _SCREENING_TASK.format(note=note, values=_listed("V", values))
    answer = ask(provider, task, 60 + 25 * len(values), '{"values": [', parse)
    return None if answer is None else {"findings": answer[0], "patient_note": note, "raw": answer[1]}


def audit_complaints(provider: Any, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Runs the check; None when the model gave no usable answer twice (the server falls back to the old check)."""
    entries = complaint_entries(row)
    if not entries:
        return audit_screening_values(provider, row)
    readings, values = abnormal_findings(row), impossible_readings(row)
    budget = min(2400, 260 + 170 * len(entries) + 40 * (len(readings) + len(values)))
    answer = ask(provider, build_task(row), budget, _PREFIX, lambda t: parse_answer(t, entries, readings, values))
    return None if answer is None else {"findings": answer[0], "patient_note": patient_note(row), "raw": answer[1]}


__all__ = [
    "STOP", "audit_complaints", "audit_screening_values", "build_messages", "complaint_entries", "parse_answer",
    "patient_note",
]
