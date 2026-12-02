"""Investigations checked as one case, in one base-model call, against the patient note (case_note.py).

The note holds the case so far (complaints, screening, examination, history, today's results and, once written, the
diagnosis) and the patient's earlier visits of the last 90 days (tests, results, diagnosis). The tests ordered today
are listed apart from it with ids. The model judges each test in order (C1-C4), then the case as a whole (C5); code
maps its words to the protocol's rule ids (configs/protocol.yaml "Inv") and merges alerts of one kind into one.
  C1 not a recognizable test -> Inv.term.unrecognized    C2 cannot apply to this patient -> Inv.demo
  C2 side of a paired body part not clear from the test or the note -> Inv.side
  C3 repeats a still-valid earlier test -> Inv.followup.redundant    C4 nothing in the case justifies it -> Inv.relevance
  C5 no test to confirm a diagnosis written as not yet certain -> Inv.dx
Not asked: the region's usual test (Inv.demo.2); without named diseases the model read it as any standard workup
(docs/prompt_findings.md).
INV_CHECK=model in .env switches back to the two-layer check.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from .case_check import Problem, ask, first_json, merge, messages
from .case_note import patient_note

TASK = """PATIENT NOTE (labels high/low/normal come from reference ranges), today {today}:
{note}
{prior}
TESTS ORDERED TODAY (ids in brackets):
{entries}

Check whether each test is justified by this patient's case so far, as an experienced clinician in Bangladesh using
your own medical knowledge; where a question states this clinic's standard, follow it.
For EACH test id, in order, first write the facts, then decide:
C1  "known_as": the standard name of the test this entry names exactly as written, or "unknown" if the written
    name is not one you recognize (do not guess what was meant). "term": "valid" when known, "invalid" when
    "unknown". Clinic standard: a likely typo, an unfamiliar abbreviation or meaningless text is "invalid"; for an
    invalid test write only its id, known_as and term.
C2  "part": the body part this test examines, in one or two words ("none" for a test of the blood, urine or the
    whole body). "paired": do people have more than one of that part, "yes" or "no".
    "side": when "paired" is "yes", the side written in the test or in the note ("left", "right", "both" or which
    one); naming the body part is not its side; "missing" if none is written. "not_needed" when "paired" is "no".
    "suits_patient": can this test, of that part, apply to this patient's sex and age? "no" only when it cannot.
{repeat_task}C4  "because": the entry in the case so far (a complaint, finding, history, result or diagnosis) that calls for this
    test, in a few words, or "nothing". "justified": "yes" or "no". Clinic standard: not justified only to confirm a
    finding recorded as normal or absent, or only to be thorough; monitoring a known disease and testing for what
    the complaints suggest are justified.

{missing_task}
Write "reason" (one short sentence) only when "suits_patient" or "justified" is "no"{repeat_reason}.
Answer with JSON only:
{{"tests": [{{"id": "T1", "known_as": "", "term": "valid|invalid", "part": "", "paired": "yes|no", "side": "left|right|both|...|missing|not_needed", "suits_patient": "yes|no",{repeat_schema} "because": "", "justified": "yes|no", "reason": ""}}, {{"id": "T2", "known_as": "unknown", "term": "invalid"}}, ... one for each of the {count} tests],{missing_schema}
 "end": true}}"""

_REPEAT_TASK = """C3  "last_done": the date of the same test at an earlier visit above, or "never". "repeat": "yes" if its result
    is still recent enough to use for this problem and nothing today says why it is repeated; otherwise "no".
"""

_MISSING_TASK = """Then for the case as a whole:
C5  "uncertain": the diagnosis the doctor wrote as not yet certain, or "none". "missing": clinic standard: only for
    that diagnosis, and only when no test ordered today or at an earlier visit can confirm or rule it out: the test
    that would. Never a test only to be cautious or for a settled diagnosis. Usually none.
"""
_MISSING_SCHEMA = '\n "uncertain": "none", "missing": [{"test": "test name", "reason": "one short sentence"}],'

_PREFIX = '{"tests": ['
_RULES = {
    "term": "Inv.term.unrecognized", "demo": "Inv.demo", "side": "Inv.side", "relevance": "Inv.relevance",
    "repeat": "Inv.followup.redundant", "confirm": "Inv.dx",
}
_TEMPLATES = {
    "term": "Not a recognizable test name; please check the spelling: {entries}.",
    "side": "Which side (left, right or both) is not written for {entries}.",
}
# Rule ids the protocol has no matching rule for get a plain title (Inv.demo.1 means "a test is missing").
_TITLES = {"demo": "Test does not suit this patient", "side": "Which side is not written"}


def test_entries(row: Mapping[str, Any]) -> list[str]:
    return [s.strip() for s in re.split(r"[\n;]|,\s*", str(row.get("Investigation", "") or "")) if s.strip()]


def build_task(row: Mapping[str, Any]) -> str:
    entries = test_entries(row)
    prior = str(row.get("Prior_Visits", "") or "").strip()
    return TASK.format(
        note=patient_note(row, exclude=("Investigation",)),
        today=str(row.get("Visit_Date") or "")[:10] or date.today().isoformat(),
        prior=f"\nEARLIER VISITS (last 90 days):\n{prior}\n" if prior else "",
        entries="; ".join(f"[T{i}] {text}" for i, text in enumerate(entries, 1)),
        count=len(entries),
        repeat_task=_REPEAT_TASK if prior else "",
        repeat_reason=' or "repeat" is "yes"' if prior else "",
        repeat_schema=' "last_done": "", "repeat": "yes|no",' if prior else "",
        # C5 needs a diagnosis to judge: before one is written (the usual order) it is not asked.
        missing_task=_MISSING_TASK if str(row.get("Diagnosis", "") or "").strip() else "",
        missing_schema=_MISSING_SCHEMA if str(row.get("Diagnosis", "") or "").strip() else "",
    )


def build_messages(row: Mapping[str, Any]) -> list[dict[str, str]]:
    return messages(build_task(row))


def parse_answer(text: str, entries: list[str], with_prior: bool) -> list[dict[str, Any]] | None:
    """Alerts from the model's decisions; None when the answer is unusable (the caller retries or falls back)."""
    data = first_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("tests"), list):
        return None
    by_id = {f"T{i}": entry for i, entry in enumerate(entries, 1)}
    decided: dict[str, dict[str, Any]] = {}
    for item in data["tests"]:  # one test written as two objects ("T1" twice) is read as one answer
        if isinstance(item, Mapping) and str(item.get("id")) in by_id:
            decided.setdefault(str(item["id"]), {}).update({k: v for k, v in item.items() if v not in ("", None)})
    if set(decided) != set(by_id):
        return None  # a test was skipped: not a complete check
    choices = {"suits_patient": {"yes", "no"}, "paired": {"yes", "no"}, "justified": {"yes", "no"}}
    if with_prior:
        choices["repeat"] = {"yes", "no"}
    problems: list[Problem] = []
    for tid, entry in by_id.items():
        item = decided[tid]
        term = str(item.get("term", "")).strip().casefold()
        if term not in {"valid", "invalid"}:
            return None
        if term == "invalid":
            problems.append(("term", entry, None))
            continue
        # An answer left out raises nothing (the model skips the rest once a test cannot apply to the patient); an
        # answer outside the fixed words makes the whole answer unusable.
        v = {k: str(item.get(k, "")).strip().casefold() for k in choices}
        if any(value and value not in choices[k] for k, value in v.items()):
            return None
        if not v["suits_patient"]:
            return None  # the first judgement of a valid test is required
        reason = str(item.get("reason") or "").strip()
        # Each decision follows the facts the model wrote for it (part, paired, side found; last done; because).
        # Asked straight away, it answered "not_needed" for "XR Ear" in a list of tests while knowing the ear is
        # paired.
        side = str(item.get("side", "")).strip().casefold()  # the side the model found, or "missing"
        if side == "missing" and v["paired"] != "no" and v["suits_patient"] == "yes":
            problems.append(("side", entry, None))
        if v["suits_patient"] == "no":
            problems.append(("demo", entry, reason or f"'{entry}' does not apply to this patient."))
        elif v.get("repeat") == "yes":
            problems.append(("repeat", entry, reason or f"'{entry}' was done recently and its result is still valid."))
        elif v["justified"] == "no":
            problems.append(("relevance", entry, reason or f"Nothing in the case so far explains '{entry}'."))
    ordered = {e.casefold() for e in entries}
    uncertain = str(data.get("uncertain", "") or "").strip().casefold()
    for item in (data.get("missing") or []) if uncertain not in {"none", "no", "n/a"} else []:
        if not isinstance(item, Mapping):
            continue
        test = str(item.get("test", "")).strip()
        reason = str(item.get("reason", "")).strip()
        if test and reason and test.casefold() not in ordered:
            problems.append(("confirm", test, reason))
    return merge(problems, section="Inv", rules=_RULES, templates=_TEMPLATES, high={"demo"}, titles=_TITLES)


def audit_investigations(provider: Any, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """Runs the check; None when the model gave no usable answer twice (the server falls back to the old check)."""
    entries = test_entries(row)
    note = patient_note(row)
    if not entries:
        return {"findings": [], "patient_note": note}
    with_prior = bool(str(row.get("Prior_Visits", "") or "").strip())
    answer = ask(provider, build_task(row), min(2400, 260 + 140 * len(entries)), _PREFIX,
                 lambda t: parse_answer(t, entries, with_prior))
    return None if answer is None else {"findings": answer[0], "patient_note": note, "raw": answer[1]}


__all__ = ["audit_investigations", "build_messages", "parse_answer", "test_entries"]
