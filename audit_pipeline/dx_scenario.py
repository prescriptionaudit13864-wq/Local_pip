"""Diagnosis checked as one case, in one base-model call, against the patient's problem list (case_note.py).

Code builds the problem list from what the doctor entered, each with an id: complaints [C], screening and examination
findings [F], today's results [R] and results from earlier visits [P]. The diagnoses are listed apart, [D]. The
model writes its own view of the case first (from the problems alone, so it does not just agree with the doctor),
then judges each diagnosis (facts first, then the decision), then says which diagnosis explains each problem. Code
maps its words to the protocol's rule ids (configs/protocol.yaml "Dx") and merges alerts of one kind into one.
  D: not a recognisable diagnosis -> Dx.term.unclear     cannot apply to this patient -> Dx.demo
     the picked ICD code means something else -> Dx.code
     not supported, or spoken against, by a complaint -> Dx.cc.2 / by a finding -> Dx.hs.1 / by a result -> Dx.inv.1
  E: a complaint no diagnosis explains -> Dx.cc.1         an abnormal finding left out -> Dx.hs.2
     an abnormal result left out -> Dx.inv.1              an abnormal earlier result, still current, left out -> Dx.followup
     a likely condition the case points to that no diagnosis covers -> Dx.missed (not yet a protocol rule: shown
     only with DX_MISSED=1 in .env)
DX_CHECK=model in .env switches back to the two-layer check.
With knowledge (dx_knowledge.py), facts about each diagnosis' ICD code are added as [K] references.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import date
from functools import lru_cache
from typing import Any

from .case_check import Problem, ask, first_json, ids_in, merge, messages
from .case_note import _age_years, _exam_text, _readings, patient_note

TASK = """PATIENT NOTE (labels high/low/normal come from reference ranges), today {today}:
{note}
{prior}
THE PATIENT'S PROBLEMS (ids in brackets):
{problems}

DIAGNOSES WRITTEN TODAY (ids in brackets):
{diagnoses}
{knowledge}
Check whether the diagnosis is right for this patient, as an experienced clinician in Bangladesh using your own
medical knowledge; where a question states this clinic's standard, follow it.
{own_view_task}Then for EACH diagnosis id, in order, first write the facts, then decide:
D1  "known_as": the standard medical name of the diagnosis exactly as written, or "unknown" if you do not recognize it
    (do not guess what was meant). "term": "valid" when known, "invalid" when "unknown"; clinic standard: a likely
    typo or meaningless text is "invalid". For an invalid diagnosis write only its id, known_as and term.
D2  "certainty": "uncertain" if the doctor wrote it as not yet certain (suspected, probable, query, to rule out),
    otherwise "certain".
D3  "suits_patient": can this diagnosis be true for this patient's sex, age and anatomy? "no" only when it cannot.
    "own_view_rank": the number of the condition in your own view that this diagnosis names (1 = first), or 0.
{code_task}D4  "supported_by": the problem ids that point to this diagnosis. "against": the problem ids that speak against it
    (a finding or result that rules it out, or a problem it cannot cause), or []; a normal reading at this visit
    does not speak against a symptom the patient reports having had.
    "fits": clinic standard: "no" when nothing supports it or something speaks against it; an uncertain diagnosis
    needs only some support. Otherwise "yes". Judge the diagnosis as written; the code is judged only in D3b.
D5  "level_named": the severity, stage or complication the written name itself states (severe, complicated,
    with or without a named feature, stage), or "none" when the name states none; a type or subtype in the name
    (type 1, type 2, a species) is not a level. "level_shown": when a level is
    named, "yes" if the problems show the defining features of that level (the criteria in a reference fact when
    one gives them), "no" if they do not or show the opposite level; "n/a" when none is named. A sign that only
    suggests a defining feature (a fast pulse, dehydration) is not that feature: it must itself be written.
Then for EACH problem id, in order:
E1  "shows": what it shows, in a few words. "needs_explaining": "yes" for a symptom, an abnormal finding or an
    abnormal result; "no" for a normal value, a visit reason that is not a symptom, or an earlier result that today
    no longer reflects the patient. "covered_by": the diagnosis id that can cause, explain or name it, or "none";
    "n/a" when it does not need explaining.
Last, for the case as a whole:
E2  "missed": a disease from your own view (not one of the problems itself) that at least two problems point to
    strongly, that no diagnosis covers and that would change the patient's care today, with its ids; usually none.
Write "reason" (one short sentence) only when "suits_patient"{code_reason} or "fits" or "level_shown" is "no".
Answer with JSON only:
{{{own_view_schema}"diagnoses": [{{"id": "D1", "known_as": "", "term": "valid|invalid", "certainty": "certain|uncertain", "suits_patient": "yes|no", "own_view_rank": 0,{code_schema} "supported_by": [], "against": [], "fits": "yes|no", "level_named": "", "level_shown": "yes|no|n/a", "reason": ""}}, ... one for each of the {dcount} diagnoses],
 "problems": [{{"id": "C1", "shows": "", "needs_explaining": "yes|no", "covered_by": "D1|none|n/a"}}, ... one for each of the {pcount} problems],
 "missed": [{{"condition": "", "ids": [], "reason": "one short sentence"}}],
 "end": true}}"""

_CODE_TASK = """D3b "code_means": what the picked ICD-11 code stands for. "code_matches": "yes" if it names the same condition
    as the written diagnosis or a broader or narrower form of it, "no" if it names a different condition.
"""
_PREFIX = '{"own_view": ['
# A likely diagnosis the doctor did not write (Dx.missed) is shown only as a note, and only when a guideline fact backs
# it (the clinic's decision, Dec 2026): the model names the condition, code looks up that condition's facts the same
# way as for a written diagnosis, and a second short call asks whether a fact ties these problems to it.
BACKING_TASK = """THE PATIENT'S PROBLEMS:
{problems}

SUGGESTED CONDITION (not written by the doctor): {condition}

FACTS from guidelines and textbooks about it:
{facts}

Does a fact tie these problems to the suggested condition: its defining features, its criteria, or a result that
defines it, shown by the problems? A fact about treatment, spread or complications does not.
First write the facts, then decide:
"backed_by": the fact numbers that tie these problems to the condition, or []. "backed": "yes" or "no".
Answer with JSON only:
{{"backed_by": [], "backed": "yes|no", "end": true}}"""
_PREFIX_BACKING = '{"backed_by": ['
_PREFIX_AFTER_VIEW = '{"diagnoses": ['
# S1 inside the main call: the model reads the written diagnosis before it writes its "own" view and tends to copy it
# (a "Severe dengue" with no sign of severity came back as its own first choice). The view is asked first, in a call
# that does not show the diagnoses with DX_VIEW_CALL=1. Off by default: in the tests it cost 6 of 54 tuned and 6 of
# 42 held-out runs (a typo silently corrected, a wrong code also judged as a wrong diagnosis), and the severity
# question (D5) catches the "Severe dengue" case without it.
_OWN_VIEW_IN_CALL = """First, from the problems alone, as if no diagnosis were written:
S1  "own_view": up to 3 conditions this case most likely has, most likely first, each with the problem ids that
    point to it.
"""
VIEW_TASK = """PATIENT NOTE (labels high/low/normal come from reference ranges), today {today}:
{note}
{prior}
THE PATIENT'S PROBLEMS (ids in brackets):
{problems}

As an experienced clinician in Bangladesh, from these problems alone: up to 3 conditions this case most likely has,
most likely first, each with the problem ids that point to it. Name a severity, stage or complication only when the
problems show its defining features.
Answer with JSON only:
{{"own_view": [{{"condition": "", "ids": ["C1"]}}], "end": true}}"""
_RULES = {
    "term": "Dx.term.unclear", "demo": "Dx.demo", "code": "Dx.code", "cc2": "Dx.cc.2", "hs1": "Dx.hs.1",
    "inv": "Dx.inv.1", "cc1": "Dx.cc.1", "hs2": "Dx.hs.2", "followup": "Dx.followup", "missed": "Dx.missed",
}
_TEMPLATES = {
    "term": "Not a recognizable diagnosis; please check the spelling: {entries}.",
    "code": "The ICD-11 code picked does not match the diagnosis written: {entries}.",
    "cc1": "Not explained by the diagnosis: {entries}.",
    "hs2": "An abnormal finding the diagnosis does not account for: {entries}.",
    "followup": "An abnormal result from an earlier visit, still current, that the diagnosis does not account for: {entries}.",
}
_TITLES = {"missed": "A likely diagnosis is not written"}


# ---------------------------------------------------------------- the problem list and the diagnoses

def diagnosis_entries(row: Mapping[str, Any]) -> list[str]:
    """One diagnosis per line (a comma can be part of a name: "Diabetes mellitus, type 2")."""
    return [s.strip() for s in re.split(r"[\n;]", str(row.get("Diagnosis", "") or "")) if s.strip()]


@lru_cache(maxsize=4096)
def icd_title(code: str) -> str:
    from .icd11_terminology import DEFAULT_DATABASE

    with closing(sqlite3.connect(DEFAULT_DATABASE)) as con:
        found = con.execute("SELECT title FROM diagnoses WHERE code = ?", (code.strip().upper(),)).fetchone()
    return found[0] if found else ""


def diagnosis_codes(row: Mapping[str, Any], count: int) -> list[str]:
    codes = [s.strip().upper() for s in str(row.get("Diagnosis_ICD", "") or "").split("\n")]
    return (codes + [""] * count)[:count]


def _split_results(text: str) -> list[str]:
    return [p.strip() for p in re.split(r",\s*(?=[^,:]+:)|\n|;", text) if p.strip()]


def problem_list(row: Mapping[str, Any]) -> list[tuple[str, str]]:
    """[(id, text)]: complaints C, findings F, today's results R, earlier results P."""
    age = _age_years(row)
    sex = {"M": "male", "F": "female"}.get(str(row.get("Gender", "")), "")
    out: list[tuple[str, str]] = []
    complaints = [s.strip() for s in str(row.get("Chief_Complaint", "") or "").split("\n") if s.strip()]
    out += [(f"C{i}", c) for i, c in enumerate(complaints, 1)]
    findings = [shown for _n, _l, shown in _readings(str(row.get("Health_Screening", "") or ""), age, sex)]
    for field in ("On_Examination", "Systemic_Examination"):
        text = _exam_text(str(row.get(field, "") or ""))
        findings += [s.strip() for s in re.split(r",\s*(?![^()]*\))", text) if s.strip()]
    out += [(f"F{i}", f) for i, f in enumerate(findings, 1)]
    results = []
    for part in _split_results(str(row.get("Investigation_Results", "") or "")):
        shown = [s for _n, _l, s in _readings(part, age, sex)]
        results.append(shown[0] if shown else part)
    out += [(f"R{i}", r) for i, r in enumerate(results, 1)]
    earlier = []
    for line in str(row.get("Prior_Visits", "") or "").splitlines():
        when = re.match(r"-\s*([^;]+?\))", line)
        got = re.search(r"results:\s*(.+?)\.?\s*$", line)
        if got:
            earlier += [f"{r} (result from {when[1] if when else 'an earlier visit'})" for r in _split_results(got[1])]
    out += [(f"P{i}", p) for i, p in enumerate(earlier, 1)]
    return out


@lru_cache(maxsize=2048)
def _icd_search(text: str) -> list[dict[str, Any]]:
    from .icd11_terminology import ICD11Terminology

    return ICD11Terminology().search(text, 1)


def code_for_text(text: str) -> str:
    """The ICD-11 code to look knowledge up by, for a condition named in words (used only to find reference facts;
    the code check judges only a code the doctor picked)."""
    from . import dx_knowledge

    code = dx_knowledge.code_for_name(text)
    words = text.split()
    # the ICD search needs every word in the title: try the whole text, then without one word at a time
    # ("Dengue fever without warning signs" -> "Dengue without warning signs")
    for tried in [text] + [" ".join(words[:k] + words[k + 1:]) for k in range(len(words))] if not code else []:
        found = _icd_search(tried) if tried.strip() else []
        if found:
            return found[0]["code"]
    return code


def _patient(row: Mapping[str, Any]) -> tuple[float | None, str, str]:
    """(age, sex, the problems as one text) for picking reference facts."""
    sex = {"M": "male", "F": "female"}.get(str(row.get("Gender", "")), "")
    return _age_years(row), sex, " ".join(text for _pid, text in problem_list(row))


def _knowledge(row: Mapping[str, Any], entries: list[str], codes: list[str]) -> tuple[str, int]:
    from . import dx_knowledge

    age, sex, case = _patient(row)
    lines, n = [], 0
    for i, (entry, code) in enumerate(zip(entries, codes), 1):
        code = code or code_for_text(entry)
        if not code:
            continue
        for fact in dx_knowledge.facts_for(code, limit=3, age=age, name=entry, case=case, sex=sex):
            n += 1
            lines.append(f"[K{n}] about D{i}: {fact['fact_text']}")
    if not lines:
        return "", 0
    # the "needs a test to confirm" rule (finding 8): raises malaria and tuberculosis without a confirming result, but
    # in the pilot's live suite it also flagged clean UTI, asthma, diabetes and hyperlipidaemia; off unless
    # DX_CONFIRM_RULE=1
    rule = (" Only when a fact says this diagnosis cannot be made from symptoms and examination alone and must be "
            "confirmed by a test, and no such result is in the note, a diagnosis written as certain has nothing that "
            "confirms it: its fits is \"no\". Most diagnoses are made from symptoms and examination; a fact naming a "
            "test that confirms or helps does not make the test required. A diagnosis the patient's history already "
            "records as known is confirmed by that history."
            if os.environ.get("DX_CONFIRM_RULE", "0").strip() == "1" else "")
    return ("\nREFERENCE FACTS from guidelines and textbooks (Bangladesh guidelines first; a fact may not fit this "
            "patient, use it only when it is about this diagnosis)." + rule + "\n" + "\n".join(lines) + "\n"), n


def _own_view_text(view: list[Mapping[str, Any]]) -> str:
    lines = [f"{n}. {c.get('condition')} [{', '.join(str(i) for i in c.get('ids') or [])}]"
             for n, c in enumerate(view, 1) if str(c.get("condition") or "").strip()]
    return ("YOUR OWN VIEW of this case, written from the problems before you saw the diagnoses (use it for "
            "own_view_rank and missed):\n" + ("\n".join(lines) or "nothing likely") + "\n")


def build_view_task(row: Mapping[str, Any]) -> str:
    prior = str(row.get("Prior_Visits", "") or "").strip()
    return VIEW_TASK.format(
        note=patient_note(row, exclude=("Diagnosis", "Medication", "Advice")),
        today=str(row.get("Visit_Date") or "")[:10] or date.today().isoformat(),
        prior=f"\nEARLIER VISITS (last 90 days):\n{prior}\n" if prior else "",
        problems="; ".join(f"[{pid}] {text}" for pid, text in problem_list(row)) or "none written",
    )


def parse_view(text: str) -> list[dict[str, Any]] | None:
    data = first_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("own_view"), list):
        return None
    return [dict(c) for c in data["own_view"] if isinstance(c, Mapping)][:3]


def guideline_backing(provider: Any, row: Mapping[str, Any], condition: str, ids: list[str]) -> str:
    """The guideline fact that backs a suggested missed diagnosis, or "" (no fact found, or none ties the problems to
    it): the note is then not shown."""
    from . import dx_knowledge

    code = code_for_text(condition)
    if not code:
        return ""
    age, sex, case = _patient(row)
    facts = dx_knowledge.facts_for(code, limit=3, age=age, name=condition, case=case, sex=sex)
    if not facts:
        return ""
    texts = dict(problem_list(row))
    problems = "; ".join(f"[{i}] {texts[i]}" for i in ids if i in texts) or "; ".join(f"[{i}] {t}" for i, t in texts.items())

    def parse(text: str) -> list[dict[str, Any]] | None:
        data = first_json(text)
        if not isinstance(data, Mapping) or str(data.get("backed", "")).strip().casefold() not in {"yes", "no"}:
            return None
        if str(data["backed"]).strip().casefold() != "yes":
            return []
        used = []
        for n in data.get("backed_by") or []:
            try:
                used.append(facts[int(str(n).strip("[]K ")) - 1])
            except (ValueError, IndexError):
                pass
        return [{"fact": used[0]["fact_text"]}] if used else []

    answer = ask(provider, BACKING_TASK.format(
        problems=problems, condition=condition,
        facts="\n".join(f"[{n}] {f['fact_text']}" for n, f in enumerate(facts, 1))), 250, _PREFIX_BACKING, parse)
    return answer[0][0]["fact"] if answer and answer[0] else ""


def build_task(row: Mapping[str, Any], *, knowledge: bool = False, view: list[Mapping[str, Any]] | None = None) -> str:
    entries = diagnosis_entries(row)
    codes = diagnosis_codes(row, len(entries))
    problems = problem_list(row)
    prior = str(row.get("Prior_Visits", "") or "").strip()
    diagnoses = []
    for i, (entry, code) in enumerate(zip(entries, codes), 1):
        title = icd_title(code) if code else ""
        diagnoses.append(f"[D{i}] {entry}" + (f" (ICD-11 code picked: {code} {title})" if title else ""))
    with_code = any(codes)
    return TASK.format(
        note=patient_note(row, exclude=("Diagnosis", "Medication", "Advice")),
        today=str(row.get("Visit_Date") or "")[:10] or date.today().isoformat(),
        prior=f"\nEARLIER VISITS (last 90 days):\n{prior}\n" if prior else "",
        problems="; ".join(f"[{pid}] {text}" for pid, text in problems) or "none written",
        diagnoses="; ".join(diagnoses),
        knowledge=_knowledge(row, entries, codes)[0] if knowledge else "",
        code_task=_CODE_TASK if with_code else "",
        own_view_task=_OWN_VIEW_IN_CALL if view is None else _own_view_text(view),
        own_view_schema='"own_view": [{"condition": "", "ids": ["C1"]}],\n ' if view is None else "",
        code_reason=' or "code_matches"' if with_code else "",
        code_schema=' "code_means": "", "code_matches": "yes|no",' if with_code else "",
        dcount=len(entries), pcount=len(problems),
    )


def build_messages(row: Mapping[str, Any], *, knowledge: bool = False) -> list[dict[str, str]]:
    return messages(build_task(row, knowledge=knowledge))


# ---------------------------------------------------------------- the answer

_CHOICES = {"suits_patient": {"yes", "no"}, "fits": {"yes", "no"}, "code_matches": {"yes", "no"},
            "certainty": {"certain", "uncertain"}, "level_shown": {"yes", "no", "n/a"}}


def parse_answer(text: str, entries: list[str], codes: list[str], problems: list[tuple[str, str]],
                 view: list[Mapping[str, Any]] | None = None,
                 backing: Any = None) -> list[dict] | None:
    """Alerts from the model's decisions; None when the answer is unusable (the caller retries or falls back).
    view: the own view from the first call (None: it is in this answer).
    backing(condition, ids) -> the guideline fact behind a suggested missed diagnosis, or "" (DX_MISSED=note)."""
    data = first_json(text)
    if not isinstance(data, Mapping) or not isinstance(data.get("diagnoses"), list):
        return None
    if view is not None:
        data = {**data, "own_view": list(view)}
    by_id = {f"D{i}": e for i, e in enumerate(entries, 1)}
    decided: dict[str, dict[str, Any]] = {}
    for item in data["diagnoses"]:
        if isinstance(item, Mapping) and str(item.get("id")) in by_id:
            decided.setdefault(str(item["id"]), {}).update({k: v for k, v in item.items() if v not in ("", None)})
    if set(decided) != set(by_id):
        return None
    texts = dict(problems)
    problems_out: list[Problem] = []
    flagged: set[str] = set()  # problem ids already in an alert: not alerted again
    ranks: list[int] = []  # where each usable diagnosis stands in the model's own view (0: not in it)
    usable: set[str] = set()  # diagnoses that can explain a problem: recognisable and possible for this patient
    for did, entry in by_id.items():
        item = decided[did]
        term = str(item.get("term", "")).strip().casefold()
        if term not in {"valid", "invalid"}:
            return None
        if term == "invalid":
            problems_out.append(("term", entry, None))
            continue
        v = {k: str(item.get(k, "")).strip().casefold() for k in _CHOICES}
        if any(value and value not in _CHOICES[k] for k, value in v.items()) or not v["suits_patient"]:
            return None
        reason = str(item.get("reason") or "").strip()
        if v["suits_patient"] == "no":
            why = f"'{entry}' cannot be true for this patient" + (f": {reason.rstrip('.')}." if reason else ".")
            problems_out.append(("demo", entry, why))
            continue
        usable.add(did)
        code = codes[int(did[1:]) - 1]
        if code and v["code_matches"] == "no":
            problems_out.append(("code", f"{entry} ({code})", None))
        try:
            ranks.append(int(str(item.get("own_view_rank", "0")).strip() or 0))
        except ValueError:
            ranks.append(0)
        level = str(item.get("level_named") or "").strip()
        if (v["fits"] != "no" and v["level_shown"] == "no" and v["certainty"] == "certain"
                and level.casefold() not in {"", "none", "n/a"}):
            # the condition may be right but the level the doctor wrote (severe, with or without a feature) is not
            # what the case shows: a diagnosis the case does not support as written (Dx.cc.2)
            problems_out.append(("cc2", entry, reason or f"The case does not show what makes it '{level}'."))
        if v["fits"] == "no":
            # The protocol's split: a complaint the diagnosis does not account for -> Dx.cc.1; a finding against it
            # -> Dx.hs.1; a result against it -> Dx.inv.1; nothing at all supporting it -> Dx.cc.2.
            against = [i for i in ids_in(item.get("against") or [], texts)]
            flagged.update(against)
            for pid in against:
                if pid[0] == "C":
                    problems_out.append(("cc1", texts[pid], None))
            if any(i[0] == "F" for i in against):
                problems_out.append(("hs1", entry, reason or f"A finding speaks against '{entry}'."))
            if any(i[0] in "RP" for i in against):
                problems_out.append(("inv", entry, reason or f"A result speaks against '{entry}'."))
            # nothing supports it, or the case does not meet what it needs (nothing against it, yet it does not fit)
            if not ids_in(item.get("supported_by") or [], texts) or not against:
                problems_out.append(("cc2", entry, reason or f"Nothing in the case so far supports '{entry}'."))
    for item in data.get("problems") or [] if usable else []:
        if not isinstance(item, Mapping) or str(item.get("id")) not in texts:
            continue
        pid = str(item["id"])
        if str(item.get("needs_explaining", "")).strip().casefold() != "yes":
            continue
        covered = [d for d in ids_in(item.get("covered_by"), by_id) if d in usable]
        if covered or pid in flagged:
            continue
        flagged.add(pid)
        kind = {"C": "cc1", "F": "hs2", "R": "inv", "P": "followup"}[pid[0]]
        why = None if kind != "inv" else f"The diagnosis does not account for the result {texts[pid]}."
        problems_out.append((kind, texts[pid], why))
    if not usable:
        # No written diagnosis can be used (unrecognisable or impossible): the doctor rewrites it, so the problems it
        # leaves unexplained are not alerted on top.
        return merge(problems_out, section="Dx", rules=_RULES, templates=_TEMPLATES, high={"demo"}, titles=_TITLES)
    # Dx.missed (the clinic's decision, Dec 2026): a soft note, shown only when a guideline fact backs it
    # (DX_MISSED=note, the default); DX_MISSED=1 shows it without the backing check (tests), 0 hides it.
    missed_mode = os.getenv("DX_MISSED", "note").strip().casefold()
    if missed_mode not in {"1", "on", "yes", "true", "note"}:
        return merge(problems_out, section="Dx", rules=_RULES, templates=_TEMPLATES, high={"demo"}, titles=_TITLES)
    own = [str(c.get("condition") or "").strip().casefold() for c in data.get("own_view") or [] if isinstance(c, Mapping)]
    best = min([r for r in ranks if r > 0], default=0)  # the written diagnosis that stands highest in the own view
    for item in data.get("missed") or []:
        if not isinstance(item, Mapping):
            continue
        condition, reason = str(item.get("condition") or "").strip(), str(item.get("reason") or "").strip()
        ids = ids_in(item.get("ids") or [], texts)
        # Only a disease the model itself ranks above every written diagnosis (the doctor's own first choice is not
        # second-guessed), and not when its problems are already flagged as unexplained (the same issue twice).
        rank = next((i for i, c in enumerate(own, 1) if c and (c in condition.casefold() or condition.casefold() in c)), 0)
        # the question asks for at least two problems pointing to it; one symptom alone is not "strongly"
        if not (condition and reason and condition.casefold() not in {"none", "n/a"} and len(set(ids)) >= 2):
            continue
        if set(ids) & flagged or (best and (rank == 0 or rank > best)):
            continue
        if missed_mode == "note":
            fact = backing(condition, ids) if backing else ""
            if not fact:
                continue
            reason = f"{reason.rstrip('.')}. Guideline: {fact}"
        problems_out.append(("missed", condition, reason))
    return merge(problems_out, section="Dx", rules=_RULES, templates=_TEMPLATES, high={"demo"}, titles=_TITLES,
                 levels={"missed": "note"} if missed_mode == "note" else None)


def audit_diagnosis(provider: Any, row: Mapping[str, Any], *, knowledge: bool | None = None) -> dict[str, Any] | None:
    """Runs the check; None when the model gave no usable answer twice (the server falls back to the old check).
    knowledge None: the reference facts are given unless DX_KNOWLEDGE=0 (the pilot runs with them)."""
    if knowledge is None:
        knowledge = os.environ.get("DX_KNOWLEDGE", "1").strip() != "0"
    entries = diagnosis_entries(row)
    note = patient_note(row)
    if not entries:
        return {"findings": [], "patient_note": note}
    codes = diagnosis_codes(row, len(entries))
    problems = problem_list(row)
    budget = min(3000, 300 + 170 * len(entries) + 45 * len(problems))
    view = None
    if os.environ.get("DX_VIEW_CALL", "0").strip() == "1":
        got = ask(provider, build_view_task(row), 250, _PREFIX, parse_view)
        view = got[0] if got is not None else None  # no usable view: the one-call form
    answer = ask(provider, build_task(row, knowledge=knowledge, view=view), budget,
                 _PREFIX if view is None else _PREFIX_AFTER_VIEW,
                 lambda t: parse_answer(t, entries, codes, problems, view,
                                        lambda condition, ids: guideline_backing(provider, row, condition, ids)))
    return None if answer is None else {"findings": answer[0], "patient_note": note, "raw": answer[1],
                                        "own_view": view}


__all__ = ["audit_diagnosis", "build_messages", "diagnosis_entries", "parse_answer", "problem_list"]
